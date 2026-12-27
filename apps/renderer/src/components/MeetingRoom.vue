<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, shallowRef } from 'vue'
import { ConnectionState, Room, RoomEvent, Track, type Participant, type RemoteParticipant } from 'livekit-client'
import Icon from './Icon.vue'
import LiveKitTrack from './LiveKitTrack.vue'

interface JoinInfo {
  meeting: { id: string; title: string; meeting_code: string }
  role: string
  livekit_url: string
  room_name: string
  token: string
  livekit_configured: boolean
}
interface MediaItem { sid: string; track: Track; participant: Participant; local: boolean }

const props = defineProps<{ join: JoinInfo }>()
const emit = defineEmits<{ leave: [] }>()
let room: Room | null = null
const connection = ref('connecting'), error = ref(''), mediaWarning = ref('')
const microphone = ref(false), camera = ref(false), screenShare = ref(false)
const videoTracks = shallowRef<MediaItem[]>([]), audioTracks = shallowRef<MediaItem[]>([])
const participants = ref<Participant[]>([]), speakingIds = ref<string[]>([])
const participantCount = computed(() => participants.value.length)
const connectionLabel = computed(() => connection.value === 'connected' ? '已连接' : connection.value === 'reconnecting' ? '正在重连' : connection.value === 'disconnected' ? '已断开' : '正在连接')

function upsertTrack(track: Track, participant: Participant, local: boolean): void {
  const item: MediaItem = { sid: track.sid || `${participant.identity}-${track.source}`, track, participant, local }
  const target = track.kind === Track.Kind.Video ? videoTracks : audioTracks
  target.value = [...target.value.filter(existing => existing.sid !== track.sid), item]
}
function removeTrack(track: Track): void {
  videoTracks.value = videoTracks.value.filter(item => item.sid !== track.sid)
  audioTracks.value = audioTracks.value.filter(item => item.sid !== track.sid)
}
function syncParticipants(): void {
  if (!room) return
  participants.value = [room.localParticipant, ...Array.from(room.remoteParticipants.values())]
}
function trackName(item: MediaItem): string {
  const name = item.participant.name || item.participant.identity
  return item.track.source === Track.Source.ScreenShare ? `${name} 的屏幕` : name
}
async function toggleMicrophone(): Promise<void> {
  if (!room) return
  const enabled = !microphone.value
  try { await room.localParticipant.setMicrophoneEnabled(enabled); microphone.value = enabled } catch (exc) { mediaWarning.value = `麦克风操作失败：${String(exc)}` }
}
async function toggleCamera(): Promise<void> {
  if (!room) return
  const enabled = !camera.value
  try { await room.localParticipant.setCameraEnabled(enabled); camera.value = enabled } catch (exc) { mediaWarning.value = `摄像头操作失败：${String(exc)}` }
}
async function toggleScreenShare(): Promise<void> {
  if (!room) return
  const enabled = !screenShare.value
  try { await room.localParticipant.setScreenShareEnabled(enabled); screenShare.value = enabled } catch (exc) { mediaWarning.value = `屏幕共享失败：${String(exc)}` }
}
async function leave(): Promise<void> {
  await room?.disconnect()
  emit('leave')
}
onMounted(async () => {
  connection.value = 'connecting'
  try {
    room = new Room({ adaptiveStream: true, dynacast: true })
    room.on(RoomEvent.TrackSubscribed, (track, _publication, participant: RemoteParticipant) => upsertTrack(track, participant, false))
    room.on(RoomEvent.TrackUnsubscribed, track => removeTrack(track))
    room.on(RoomEvent.LocalTrackPublished, publication => { if (publication.track) upsertTrack(publication.track, room!.localParticipant, true) })
    room.on(RoomEvent.LocalTrackUnpublished, publication => { if (publication.track) removeTrack(publication.track) })
    room.on(RoomEvent.ParticipantConnected, syncParticipants)
    room.on(RoomEvent.ParticipantDisconnected, syncParticipants)
    room.on(RoomEvent.ActiveSpeakersChanged, speakers => { speakingIds.value = speakers.map(item => item.identity) })
    room.on(RoomEvent.ConnectionStateChanged, state => {
      connection.value = state === ConnectionState.Connected ? 'connected' : state === ConnectionState.Reconnecting ? 'reconnecting' : state === ConnectionState.Disconnected ? 'disconnected' : 'connecting'
      syncParticipants()
    })
    await room.connect(props.join.livekit_url, props.join.token, { autoSubscribe: true })
    connection.value = 'connected'
    syncParticipants()
    try { await room.localParticipant.setMicrophoneEnabled(true); microphone.value = true } catch (exc) { mediaWarning.value = `麦克风未开启：${String(exc)}` }
    try { await room.localParticipant.setCameraEnabled(true); camera.value = true } catch (exc) { mediaWarning.value = `${mediaWarning.value}${mediaWarning.value ? '；' : ''}摄像头未开启：${String(exc)}` }
  } catch (exc) {
    connection.value = 'disconnected'
    error.value = `无法连接会议媒体服务：${exc instanceof Error ? exc.message : String(exc)}`
  }
})
onBeforeUnmount(() => { if (room) { room.removeAllListeners(); void room.disconnect(); room = null } })
</script>

<template>
  <Teleport to="body">
    <div class="meeting-room-backdrop">
      <section class="meeting-room">
        <header class="room-head"><div><span class="room-logo"><Icon name="video" :size="17" /></span><div><h2>{{ join.meeting.title }}</h2><p>{{ join.meeting.meeting_code }} · {{ join.role === 'host' ? '主持人' : '参会人' }} · {{ participantCount }} 人</p></div></div><div class="room-connection" :class="connection"><i />{{ connectionLabel }}<button class="icon-btn" title="离开会议" @click="leave"><Icon name="x" :size="18" /></button></div></header>
        <div v-if="error" class="room-error"><Icon name="x" :size="20" /><div><b>暂时无法进入会议</b><p>{{ error }}</p><span>请确认 LiveKit、Redis 和网络端口已启动并可访问。</span></div><button class="btn" @click="leave">返回</button></div>
        <template v-else>
          <div v-if="mediaWarning" class="media-warning">{{ mediaWarning }}</div>
          <main class="video-stage">
            <div v-if="!videoTracks.length" class="waiting-media"><span><Icon name="users" :size="30" /></span><h3>{{ connection === 'connected' ? '等待参会人与视频画面' : '正在连接会议…' }}</h3><p>你已拥有独立会议身份，其他成员加入后会自动出现在这里。</p></div>
            <div v-else class="video-grid" :data-count="videoTracks.length">
              <article v-for="item in videoTracks" :key="item.sid" class="participant-tile" :class="{ speaking: speakingIds.includes(item.participant.identity), sharing: item.track.source === Track.Source.ScreenShare }">
                <LiveKitTrack :track="item.track" :muted="item.local" />
                <div class="participant-label"><Icon :name="item.track.source === Track.Source.ScreenShare ? 'panel-right' : 'video'" :size="12" /><span>{{ trackName(item) }}</span><i v-if="item.local">我</i></div>
              </article>
            </div>
            <div class="audio-tracks"><LiveKitTrack v-for="item in audioTracks" :key="item.sid" :track="item.track" /></div>
          </main>
          <footer class="room-controls">
            <div class="control-group"><button :class="{ off: !microphone }" @click="toggleMicrophone"><Icon :name="microphone ? 'check' : 'x'" :size="16" /><span>{{ microphone ? '静音' : '开启麦克风' }}</span></button><button :class="{ off: !camera }" @click="toggleCamera"><Icon name="video" :size="16" /><span>{{ camera ? '关闭摄像头' : '开启摄像头' }}</span></button><button :class="{ active: screenShare }" @click="toggleScreenShare"><Icon name="panel-right" :size="16" /><span>{{ screenShare ? '停止共享' : '共享屏幕' }}</span></button></div>
            <button class="leave-button" @click="leave"><Icon name="log-out" :size="16" />离开会议</button>
          </footer>
        </template>
      </section>
    </div>
  </Teleport>
</template>

<style scoped>
.meeting-room-backdrop { position: fixed; inset: 0; z-index: 110; padding: 18px; background: rgb(4 8 16 / 88%); backdrop-filter: blur(12px); }
.meeting-room { width: 100%; height: 100%; display: flex; flex-direction: column; overflow: hidden; border: 1px solid rgb(255 255 255 / 10%); border-radius: var(--radius-xl); background: #0d111b; color: #e8ecf5; box-shadow: 0 30px 90px rgb(0 0 0 / 45%); }
.room-head { flex: none; display: flex; align-items: center; justify-content: space-between; padding: 13px 16px; border-bottom: 1px solid rgb(255 255 255 / 8%); }
.room-head > div:first-child { display: flex; align-items: center; gap: 11px; }
.room-logo { width: 34px; height: 34px; display: grid; place-items: center; border-radius: 10px; background: rgb(99 129 255 / 18%); color: #8da5ff; }
.room-head h2 { margin: 0; font-size: 15px; }
.room-head p { margin: 4px 0 0; color: #8993a8; font-size: 10px; }
.room-connection { display: flex; align-items: center; gap: 6px; color: #9aa5b9; font-size: 11px; }
.room-connection i { width: 6px; height: 6px; border-radius: 50%; background: #d7a848; }
.room-connection.connected i { background: #4ac38b; }
.room-connection.disconnected i { background: #e26969; }
.room-connection .icon-btn { margin-left: 10px; color: #9aa5b9; }
.video-stage { position: relative; flex: 1; min-height: 0; overflow: auto; padding: 12px; }
.video-grid { height: 100%; display: grid; grid-template-columns: repeat(auto-fit, minmax(min(360px, 100%), 1fr)); grid-auto-rows: minmax(220px, 1fr); gap: 10px; }
.video-grid[data-count="1"] { grid-template-columns: 1fr; }
.video-grid[data-count="2"] { grid-template-columns: repeat(2, minmax(0, 1fr)); }
.participant-tile { position: relative; min-height: 220px; overflow: hidden; border: 2px solid transparent; border-radius: 12px; background: #080b12; }
.participant-tile.speaking { border-color: #6c8cff; }
.participant-tile.sharing { grid-column: 1 / -1; }
.participant-label { position: absolute; right: 10px; bottom: 9px; left: 10px; display: flex; align-items: center; gap: 6px; padding: 6px 8px; border-radius: 7px; background: rgb(5 9 16 / 72%); color: #eef2fa; font-size: 11px; backdrop-filter: blur(6px); }
.participant-label i { margin-left: auto; color: #9aa5b9; font-size: 9px; font-style: normal; }
.waiting-media { height: 100%; display: flex; flex-direction: column; align-items: center; justify-content: center; color: #8993a8; text-align: center; }
.waiting-media > span { width: 62px; height: 62px; display: grid; place-items: center; border-radius: 18px; background: rgb(99 129 255 / 12%); color: #8da5ff; }
.waiting-media h3 { margin: 18px 0 7px; color: #e8ecf5; font-size: 17px; }
.waiting-media p { margin: 0; font-size: 11px; }
.room-controls { flex: none; display: flex; align-items: center; justify-content: space-between; gap: 12px; padding: 12px 16px; border-top: 1px solid rgb(255 255 255 / 8%); background: #101622; }
.control-group { display: flex; gap: 8px; }
.control-group button,.leave-button { min-height: 38px; display: inline-flex; align-items: center; justify-content: center; gap: 7px; padding: 0 13px; border: 1px solid rgb(255 255 255 / 10%); border-radius: 9px; background: rgb(255 255 255 / 5%); color: #dce3f0; font-size: 11px; }
.control-group button:hover { background: rgb(255 255 255 / 10%); }
.control-group button.off { color: #98a2b6; }
.control-group button.active { border-color: #6c8cff; background: rgb(99 129 255 / 18%); color: #a9bbff; }
.leave-button { border-color: rgb(230 90 90 / 30%); background: rgb(200 55 65 / 16%); color: #ff9a9a; }
.leave-button:hover { background: rgb(200 55 65 / 28%); }
.room-error { flex: 1; display: flex; align-items: center; justify-content: center; gap: 15px; padding: 30px; color: #e98989; }
.room-error > div { max-width: 600px; }
.room-error b { color: #f1f3f7; }
.room-error p { color: #e98989; line-height: 1.7; }
.room-error span { color: #8993a8; font-size: 11px; }
.media-warning { padding: 8px 14px; border-bottom: 1px solid rgb(255 255 255 / 7%); background: rgb(202 148 45 / 12%); color: #e3bd72; font-size: 10px; }
.audio-tracks { display: none; }
@media (max-width: 800px) { .meeting-room-backdrop { padding: 0; }.meeting-room { border-radius: 0; }.video-grid,.video-grid[data-count="2"] { grid-template-columns: 1fr; grid-auto-rows: minmax(220px, 45vh); }.control-group button span { display: none; }.control-group button { width: 40px; padding: 0; } }
</style>
