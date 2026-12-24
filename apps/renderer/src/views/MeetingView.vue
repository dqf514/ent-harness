<script setup lang="ts">
import { onMounted, ref } from 'vue'

import { api, ApiError } from '../api/client'
import Icon from '../components/Icon.vue'

interface Meeting {
  id: string
  meeting_code: string
  title: string
  description: string
  owner_id: string
  status: string
  scheduled_at: string
  duration_minutes: number
  room_name: string
  has_password: boolean
  recording_enabled: boolean
  created_at: string | null
}

interface Recording {
  id: string
  title: string
  file_url: string
  duration_seconds: number
  status: string
  transcript: string
  summary: string
  ai_status: string
  created_at: string | null
}

interface MeetingDetail {
  meeting: Meeting
  recordings: Recording[]
  invitations: { id: string; user_id: string | null; email: string }[]
}

interface JoinResult {
  meeting: Meeting
  role: string
  livekit_url: string
  room_name: string
  token: string | null
  livekit_configured: boolean
}

const statusLabel: Record<string, string> = { scheduled: '待开始', active: '进行中', ended: '已结束' }
const statusTone: Record<string, string> = { scheduled: 'chip-accent', active: 'chip-success', ended: 'chip-neutral' }

const meetings = ref<Meeting[]>([])
const loading = ref(false)
const error = ref('')
const toast = ref('')

const showCreate = ref(false)
const createForm = ref({
  title: '',
  description: '',
  scheduled_at: '',
  duration_minutes: 60,
  password: '',
  recording_enabled: false,
})
const saving = ref(false)

const detail = ref<MeetingDetail | null>(null)
const joinResult = ref<JoinResult | null>(null)
const joinPassword = ref('')
const joining = ref(false)

function notify(message: string): void {
  toast.value = message
  window.setTimeout(() => (toast.value = ''), 2200)
}

async function load(): Promise<void> {
  loading.value = true
  error.value = ''
  try {
    meetings.value = (await api<{ items: Meeting[] }>('/meeting/meetings')).items
  } catch (exc) {
    error.value = exc instanceof ApiError ? exc.message : '加载会议失败'
  } finally {
    loading.value = false
  }
}

async function createMeeting(): Promise<void> {
  if (!createForm.value.title.trim() || saving.value) return
  saving.value = true
  try {
    await api('/meeting/meetings', { method: 'POST', body: JSON.stringify(createForm.value) })
    showCreate.value = false
    createForm.value = { title: '', description: '', scheduled_at: '', duration_minutes: 60, password: '', recording_enabled: false }
    notify('会议已创建')
    await load()
  } catch (exc) {
    error.value = exc instanceof ApiError ? exc.message : '创建失败'
  } finally {
    saving.value = false
  }
}

async function openDetail(id: string): Promise<void> {
  try {
    detail.value = await api<MeetingDetail>(`/meeting/meetings/${id}`)
  } catch (exc) {
    error.value = exc instanceof ApiError ? exc.message : '加载失败'
  }
}

async function join(meeting: Meeting): Promise<void> {
  joining.value = true
  error.value = ''
  try {
    joinResult.value = await api<JoinResult>(`/meeting/meetings/${meeting.id}/join`, {
      method: 'POST',
      body: JSON.stringify({ password: joinPassword.value }),
    })
    joinPassword.value = ''
  } catch (exc) {
    error.value = exc instanceof ApiError ? exc.message : '加入会议失败'
  } finally {
    joining.value = false
  }
}

async function endMeeting(meeting: Meeting): Promise<void> {
  try {
    await api(`/meeting/meetings/${meeting.id}/end`, { method: 'POST' })
    notify('会议已结束')
    await load()
    if (detail.value?.meeting.id === meeting.id) await openDetail(meeting.id)
  } catch (exc) {
    error.value = exc instanceof ApiError ? exc.message : '操作失败'
  }
}

async function requestAi(recording: Recording): Promise<void> {
  try {
    await api(`/meeting/recordings/${recording.id}/ai`, { method: 'POST' })
    notify('AI 纪要任务已创建（待 dsh 会议分析 Agent 处理）')
    if (detail.value) await openDetail(detail.value.meeting.id)
  } catch (exc) {
    error.value = exc instanceof ApiError ? exc.message : '操作失败'
  }
}

function copyToken(): void {
  if (!joinResult.value?.token) return
  void navigator.clipboard?.writeText(joinResult.value.token)
  notify('令牌已复制')
}

function formatDate(value: string): string {
  return value ? value.slice(0, 16).replace('T', ' ') : '未指定时间'
}

onMounted(load)
</script>

<template>
  <div class="page">
    <div class="page-head">
      <div>
        <h1 class="page-title">会议</h1>
        <p class="page-subtitle">创建会议、等待入会、会后录制与 AI 纪要；媒体面由 LiveKit 提供</p>
      </div>
      <button class="btn btn-primary" @click="showCreate = true">
        <Icon name="video" :size="15" />
        新建会议
      </button>
    </div>

    <div v-if="error" class="alert">{{ error }}</div>

    <div v-if="loading" class="card state">加载中…</div>
    <div v-else-if="!meetings.length" class="card state">
      <div class="state-title">还没有会议</div>
      <div class="state-sub">点击右上角「新建会议」创建第一场会议</div>
    </div>
    <div v-else class="grid">
      <div v-for="m in meetings" :key="m.id" class="card meeting" @click="openDetail(m.id)">
        <div class="meeting-head">
          <div class="meeting-title">{{ m.title }}</div>
          <span class="chip" :class="statusTone[m.status] || 'chip-neutral'">{{ statusLabel[m.status] || m.status }}</span>
        </div>
        <div class="meeting-desc">{{ m.description || '暂无描述' }}</div>
        <div class="meeting-meta">
          <span class="mono code">{{ m.meeting_code }}</span>
          <span>{{ formatDate(m.scheduled_at) }}</span>
          <span>{{ m.duration_minutes }} 分钟</span>
          <span v-if="m.has_password" class="chip chip-warning">有密码</span>
          <span v-if="m.recording_enabled" class="chip chip-neutral">录制</span>
        </div>
        <div class="meeting-actions" @click.stop>
          <button v-if="m.status !== 'ended'" class="btn btn-primary btn-sm" :disabled="joining" @click="join(m)">
            <Icon name="video" :size="14" />
            进入会议
          </button>
          <button class="btn btn-sm" @click="openDetail(m.id)">详情</button>
          <button v-if="m.status !== 'ended'" class="btn btn-ghost btn-sm" @click="endMeeting(m)">结束</button>
        </div>
      </div>
    </div>

    <!-- 创建会议 -->
    <Teleport to="body">
      <div v-if="showCreate" class="modal-backdrop" @mousedown.self="showCreate = false">
        <div class="modal">
          <div class="modal-head">
            <h2>新建会议</h2>
            <button class="icon-btn" @click="showCreate = false"><Icon name="x" :size="16" /></button>
          </div>
          <div class="modal-body">
            <label class="field"><span>主题 *</span><input v-model="createForm.title" placeholder="例如：周会 / 客户沟通" /></label>
            <label class="field"><span>描述</span><textarea v-model="createForm.description" rows="2" /></label>
            <div class="two">
              <label class="field"><span>时间</span><input v-model="createForm.scheduled_at" type="datetime-local" /></label>
              <label class="field"><span>时长（分钟）</span><input v-model.number="createForm.duration_minutes" type="number" /></label>
            </div>
            <label class="field"><span>入会密码（可选）</span><input v-model="createForm.password" type="password" /></label>
            <label class="check"><input v-model="createForm.recording_enabled" type="checkbox" /> 允许录制</label>
          </div>
          <div class="modal-foot">
            <button class="btn" @click="showCreate = false">取消</button>
            <button class="btn btn-primary" :disabled="!createForm.title.trim() || saving" @click="createMeeting">
              {{ saving ? '创建中…' : '创建会议' }}
            </button>
          </div>
        </div>
      </div>
    </Teleport>

    <!-- 会议详情 -->
    <Teleport to="body">
      <div v-if="detail" class="modal-backdrop" @mousedown.self="detail = null">
        <div class="modal wide">
          <div class="modal-head">
            <h2>{{ detail.meeting.title }}</h2>
            <button class="icon-btn" @click="detail = null"><Icon name="x" :size="16" /></button>
          </div>
          <div class="detail-body">
            <div class="kv"><span>会议号</span><span class="mono">{{ detail.meeting.meeting_code }}</span></div>
            <div class="kv"><span>房间</span><span class="mono">{{ detail.meeting.room_name }}</span></div>
            <div class="kv"><span>状态</span><span>{{ statusLabel[detail.meeting.status] || detail.meeting.status }}</span></div>
            <div class="kv"><span>时间</span><span>{{ formatDate(detail.meeting.scheduled_at) }} · {{ detail.meeting.duration_minutes }} 分钟</span></div>
            <div class="kv"><span>描述</span><span>{{ detail.meeting.description || '—' }}</span></div>

            <div class="section-title">录制与 AI 纪要 <span class="faint">· {{ detail.recordings.length }}</span></div>
            <div v-if="!detail.recordings.length" class="empty-line">暂无录制</div>
            <div v-for="r in detail.recordings" :key="r.id" class="recording">
              <div class="recording-head">
                <div>
                  <div class="recording-title">{{ r.title || '会议录制' }}</div>
                  <div class="recording-meta">{{ r.status }} · {{ r.duration_seconds }} 秒 · AI：{{ r.ai_status }}</div>
                </div>
                <button class="btn btn-sm" :disabled="r.ai_status === 'pending'" @click="requestAi(r)">
                  <Icon name="sparkles" :size="14" />
                  {{ r.ai_status === 'done' ? '重新生成纪要' : r.ai_status === 'pending' ? 'AI 处理中…' : '生成 AI 纪要' }}
                </button>
              </div>
              <div v-if="r.summary" class="minutes">{{ r.summary }}</div>
              <div v-else-if="r.transcript" class="transcript">{{ r.transcript.slice(0, 240) }}{{ r.transcript.length > 240 ? '…' : '' }}</div>
            </div>
          </div>
        </div>
      </div>
    </Teleport>

    <!-- 入会信息 -->
    <Teleport to="body">
      <div v-if="joinResult" class="modal-backdrop" @mousedown.self="joinResult = null">
        <div class="modal">
          <div class="modal-head">
            <h2>进入会议 · {{ joinResult.meeting.title }}</h2>
            <button class="icon-btn" @click="joinResult = null"><Icon name="x" :size="16" /></button>
          </div>
          <div class="modal-body">
            <div class="kv"><span>会议号</span><span class="mono">{{ joinResult.meeting.meeting_code }}</span></div>
            <div class="kv"><span>角色</span><span>{{ joinResult.role === 'host' ? '主持人' : '参会人' }}</span></div>
            <div class="kv"><span>房间</span><span class="mono">{{ joinResult.room_name }}</span></div>
            <div v-if="joinResult.livekit_configured" class="kv"><span>媒体服务</span><span class="mono">{{ joinResult.livekit_url }}</span></div>
            <div v-else class="notice">
              LiveKit 尚未配置（LIVEKIT_API_KEY / LIVEKIT_API_SECRET）。配置后这里会签发入会令牌，并由独立会议窗口加载会议室。
            </div>
            <template v-if="joinResult.token">
              <div class="token-box">{{ joinResult.token.slice(0, 48) }}…</div>
              <button class="btn btn-sm" @click="copyToken">复制令牌</button>
            </template>
          </div>
          <div class="modal-foot">
            <button class="btn btn-primary" @click="joinResult = null">知道了</button>
          </div>
        </div>
      </div>
    </Teleport>

    <Transition name="toast">
      <div v-if="toast" class="toast">{{ toast }}</div>
    </Transition>
  </div>
</template>

<style scoped>
.alert {
  margin-bottom: var(--space-4);
  padding: 8px 12px;
  border-radius: var(--radius-sm);
  background: var(--danger-soft);
  color: var(--danger);
  font-size: var(--text-sm);
}

.grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(360px, 1fr));
  gap: var(--space-4);
}

.meeting {
  padding: var(--space-5);
  display: flex;
  flex-direction: column;
  gap: 10px;
  cursor: pointer;
  transition: border-color var(--dur-fast) var(--ease-standard), box-shadow var(--dur-fast) var(--ease-standard);
}

.meeting:hover {
  border-color: var(--border-strong);
  box-shadow: var(--shadow-md);
}

.meeting-head {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  gap: 10px;
}

.meeting-title {
  font-size: var(--text-md);
  font-weight: 650;
}

.meeting-desc {
  color: var(--text-secondary);
  font-size: var(--text-sm);
  line-height: 1.55;
  min-height: 20px;
}

.meeting-meta {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
  font-size: var(--text-xs);
  color: var(--text-tertiary);
}

.code {
  padding: 2px 6px;
  border-radius: var(--radius-xs);
  background: var(--bg-muted);
  color: var(--text-secondary);
  font-size: var(--text-xs);
}

.meeting-actions {
  display: flex;
  gap: 6px;
  margin-top: 4px;
}

.state {
  padding: 56px 20px;
  text-align: center;
  color: var(--text-tertiary);
  font-size: var(--text-sm);
}

.state-title {
  font-weight: 600;
  color: var(--text-primary);
  font-size: var(--text-md);
}

.state-sub {
  margin-top: 4px;
}

.modal-backdrop {
  position: fixed;
  inset: 0;
  z-index: 60;
  background: var(--bg-overlay);
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 24px;
}

.modal {
  width: min(480px, 100%);
  background: var(--bg-surface);
  border-radius: var(--radius-lg);
  border: 1px solid var(--border);
  box-shadow: var(--shadow-lg);
  animation: pop-in var(--dur-base) var(--ease-standard);
  max-height: 85vh;
  display: flex;
  flex-direction: column;
}

.modal.wide {
  width: min(640px, 100%);
}

.modal-head {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: var(--space-4) var(--space-5);
  border-bottom: 1px solid var(--border-subtle);
}

.modal-head h2 {
  margin: 0;
  font-size: var(--text-lg);
  font-weight: 650;
}

.modal-body,
.detail-body {
  padding: var(--space-5);
  display: flex;
  flex-direction: column;
  gap: 12px;
  overflow-y: auto;
}

.field {
  display: flex;
  flex-direction: column;
  gap: 6px;
  font-size: var(--text-sm);
  color: var(--text-secondary);
  flex: 1;
}

.field input,
.field textarea {
  border: 1px solid var(--border);
  border-radius: var(--radius-sm);
  background: var(--bg-surface);
  padding: 7px 10px;
  font-size: var(--text-base);
  color: var(--text-primary);
  font-family: inherit;
}

.field input:focus,
.field textarea:focus {
  outline: none;
  border-color: var(--accent);
  box-shadow: 0 0 0 3px var(--accent-soft);
}

.two {
  display: flex;
  gap: 12px;
}

.check {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: var(--text-sm);
  color: var(--text-secondary);
}

.modal-foot {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
  padding: var(--space-4) var(--space-5);
  border-top: 1px solid var(--border-subtle);
}

.kv {
  display: flex;
  justify-content: space-between;
  gap: 16px;
  padding: 6px 0;
  border-bottom: 1px dashed var(--border-subtle);
  font-size: var(--text-sm);
}

.kv span:first-child {
  color: var(--text-tertiary);
}

.section-title {
  margin-top: 8px;
  font-size: var(--text-sm);
  font-weight: 600;
  color: var(--text-secondary);
}

.recording {
  border: 1px solid var(--border-subtle);
  border-radius: var(--radius-md);
  padding: 12px 14px;
}

.recording-head {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  gap: 12px;
}

.recording-title {
  font-weight: 600;
}

.recording-meta {
  font-size: var(--text-xs);
  color: var(--text-tertiary);
  margin-top: 2px;
}

.minutes {
  margin-top: 10px;
  padding: 10px 12px;
  border-radius: var(--radius-sm);
  background: var(--accent-soft);
  color: var(--text-primary);
  white-space: pre-wrap;
  line-height: 1.65;
  font-size: var(--text-sm);
}

.transcript {
  margin-top: 10px;
  color: var(--text-secondary);
  font-size: var(--text-sm);
  line-height: 1.6;
}

.empty-line {
  color: var(--text-tertiary);
  font-size: var(--text-sm);
}

.notice {
  padding: 10px 12px;
  border-radius: var(--radius-sm);
  background: var(--warning-soft);
  color: var(--warning);
  font-size: var(--text-sm);
  line-height: 1.6;
}

.token-box {
  font-family: var(--font-mono);
  font-size: var(--text-xs);
  padding: 8px 10px;
  border-radius: var(--radius-sm);
  background: var(--bg-muted);
  word-break: break-all;
}

.icon-btn {
  width: 28px;
  height: 28px;
  display: grid;
  place-items: center;
  border: none;
  border-radius: var(--radius-sm);
  background: transparent;
  color: var(--text-tertiary);
}

.icon-btn:hover {
  background: var(--bg-hover);
  color: var(--text-primary);
}

.toast {
  position: fixed;
  left: 50%;
  bottom: 28px;
  transform: translateX(-50%);
  padding: 9px 16px;
  border-radius: var(--radius-full);
  background: var(--text-primary);
  color: var(--bg-surface);
  font-size: var(--text-sm);
  box-shadow: var(--shadow-lg);
  z-index: 70;
}

.toast-enter-active,
.toast-leave-active {
  transition: opacity var(--dur-base) var(--ease-standard), transform var(--dur-base) var(--ease-standard);
}

.toast-enter-from,
.toast-leave-to {
  opacity: 0;
  transform: translate(-50%, 6px);
}

@keyframes pop-in {
  from {
    transform: translateY(6px) scale(0.985);
    opacity: 0;
  }
}
</style>
