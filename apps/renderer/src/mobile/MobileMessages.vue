<script setup lang="ts">
import { computed, nextTick, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import Icon from '../components/Icon.vue'
import FilePreviewDialog from '../components/FilePreviewDialog.vue'
import { copyText } from '../utils/contextMenu'
import { formatBytes, formatListTime, formatTime, renderChatHtml, dateSeparator, sameDay } from '../utils/chatFormat'
import { useChatStore, type ChatAttachment, type ChatMessage, type ChatUser } from '../stores/chat'
import { refreshMobileBadges } from './state'

const chat = useChatStore(), route = useRoute(), router = useRouter()
const search = ref(''), filter = ref<'all' | 'unread' | 'group'>('all'), loading = ref(true), error = ref('')
const pickerOpen = ref(false), pickerMode = ref<'direct' | 'group'>('direct'), pickerQuery = ref(''), pickerIds = ref<string[]>([]), groupName = ref(''), creating = ref(false)
const input = ref(''), sending = ref(false), uploading = ref(false), emojiOpen = ref(false), replyTarget = ref<ChatMessage | null>(null), selectedId = ref(''), editingText = ref(''), editingId = ref('')
const messagesRef = ref<HTMLElement | null>(null), fileInput = ref<HTMLInputElement | null>(null), previewImage = ref(''), previewFile = ref<{ url: string; name: string } | null>(null), moreOpen = ref(false)
const emojis = ['😀', '😂', '😊', '👍', '🙏', '❤️', '👌', '🎉', '收到', '好的', '谢谢']
const roomOpen = computed(() => Boolean(route.query.conversation))
const activeMessages = computed(() => chat.messages)
const filteredConversations = computed(() => {
  const q = search.value.trim().toLowerCase()
  return chat.conversations.filter(conv => {
    if (filter.value === 'unread' && !conv.unread) return false
    if (filter.value === 'group' && conv.type !== 'group') return false
    return !q || `${conv.name} ${conv.last_message_preview} ${conv.last_message_sender || ''}`.toLowerCase().includes(q)
  })
})
const pickerUsers = computed(() => chat.directory.filter(user => !user.is_self && (!pickerQuery.value.trim() || user.display_name.toLowerCase().includes(pickerQuery.value.trim().toLowerCase()))))
const selectedMessage = computed(() => activeMessages.value.find(message => message.id === selectedId.value) || null)
function scrollBottom(): void { void nextTick(() => { if (messagesRef.value) messagesRef.value.scrollTop = messagesRef.value.scrollHeight }) }
function showDate(index: number): boolean { return index === 0 || !sameDay(activeMessages.value[index - 1].created_at, activeMessages.value[index].created_at) }
function mentionNames(): string[] { return chat.active?.members?.map(member => member.display_name) || [] }
function previewOf(conv: { type: string; last_message_preview: string; last_message_sender?: string }): string { return conv.type === 'group' && conv.last_message_sender ? `${conv.last_message_sender}：${conv.last_message_preview}` : (conv.last_message_preview || '暂无消息') }
async function loadRoom(id: string): Promise<void> {
  error.value = ''; selectedId.value = ''; replyTarget.value = null
  try { await chat.openConversation(id); scrollBottom(); refreshMobileBadges() }
  catch (exc) { error.value = exc instanceof Error ? exc.message : '聊天加载失败' }
}
async function openRoom(id: string): Promise<void> {
  if (route.query.conversation !== id) await router.push({ path: '/m/messages', query: { conversation: id } })
  await loadRoom(id)
}
function closeRoom(): void { moreOpen.value = false; void router.replace({ path: '/m/messages' }) }
watch(() => route.query.conversation, id => {
  if (id && String(id) !== chat.activeId) void loadRoom(String(id))
  if (!id) { selectedId.value = ''; moreOpen.value = false; void chat.loadConversations() }
})
function openPicker(): void { pickerOpen.value = true; pickerMode.value = 'direct'; pickerIds.value = []; pickerQuery.value = ''; groupName.value = '' }
function togglePick(id: string): void { pickerIds.value = pickerIds.value.includes(id) ? pickerIds.value.filter(item => item !== id) : [...pickerIds.value, id] }
async function startNewChat(user?: ChatUser): Promise<void> {
  if (creating.value) return
  if (pickerMode.value === 'direct' && user) pickerIds.value = [user.id]
  if (!pickerIds.value.length || (pickerMode.value === 'group' && !groupName.value.trim())) { error.value = '请选择成员并填写群名称'; return }
  creating.value = true; error.value = ''
  try {
    if (pickerMode.value === 'direct') await chat.createDirect(pickerIds.value[0])
    else await chat.createGroup(groupName.value.trim(), pickerIds.value)
    pickerOpen.value = false
    if (chat.activeId) await openRoom(chat.activeId)
  } catch (exc) { error.value = exc instanceof Error ? exc.message : '发起聊天失败' } finally { creating.value = false }
}
async function send(): Promise<void> {
  if (!input.value.trim() || sending.value || !chat.activeId) return
  sending.value = true; error.value = ''
  try {
    const mentions = (chat.active?.members || []).filter(member => input.value.includes(`@${member.display_name}`)).map(member => member.id)
    await chat.sendMessage({ content: input.value.trim(), reply_to_id: replyTarget.value?.id || null, mentions })
    input.value = ''; replyTarget.value = null; emojiOpen.value = false; scrollBottom()
  } catch (exc) { error.value = exc instanceof Error ? exc.message : '发送失败' } finally { sending.value = false }
}
async function uploadFiles(event: Event): Promise<void> {
  const inputEl = event.target as HTMLInputElement, files = Array.from(inputEl.files || [])
  inputEl.value = ''; if (!files.length || uploading.value) return
  uploading.value = true; error.value = ''
  try {
    for (const file of files) {
      const attachment = await chat.uploadFile(file)
      await chat.sendMessage({ content: '', content_type: attachment.type, attachments: [attachment], reply_to_id: replyTarget.value?.id || null })
    }
    scrollBottom()
  } catch (exc) { error.value = exc instanceof Error ? exc.message : '附件发送失败' } finally { uploading.value = false }
}
function openAttachment(att: ChatAttachment | undefined, image = false): void {
  if (!att) return
  if (image) previewImage.value = att.url
  else previewFile.value = { url: att.url, name: att.name }
}
async function messageAction(action: string): Promise<void> {
  const message = selectedMessage.value
  if (!message) return
  try {
    if (action === 'reply') { replyTarget.value = message; selectedId.value = '' }
    else if (action === 'copy') { await copyText(message.content); selectedId.value = '' }
    else if (action === 'recall') { await chat.recallMessage(message.id); selectedId.value = '' }
    else if (action === 'edit') { editingId.value = message.id; editingText.value = message.content; selectedId.value = '' }
  } catch (exc) { error.value = exc instanceof Error ? exc.message : '操作失败' }
}
async function saveEdit(): Promise<void> {
  if (!editingId.value || !editingText.value.trim()) return
  await chat.editMessage(editingId.value, editingText.value.trim()); editingId.value = ''
}
async function toggleActivePin(): Promise<void> {
  const conv = chat.conversations.find(item => item.id === chat.activeId)
  if (!conv) return
  await chat.togglePin(conv); moreOpen.value = false
}
onMounted(async () => {
  loading.value = true
  try { await chat.init(); refreshMobileBadges(); if (route.query.conversation) await loadRoom(String(route.query.conversation)) }
  catch (exc) { error.value = exc instanceof Error ? exc.message : '消息加载失败' } finally { loading.value = false }
})
</script>

<template>
  <section class="mobile-chat-page">
    <template v-if="!roomOpen">
      <header class="mc-nav"><h1>消息</h1><button class="mc-nav-btn" title="发起聊天" data-testid="mobile-new-chat" @click="openPicker"><Icon name="plus" :size="22" /></button></header>
      <div class="mc-search"><Icon name="search" :size="15" /><input v-model="search" placeholder="搜索" /><button v-if="search" @click="search = ''">×</button></div>
      <div class="mc-segments"><button :class="{ active: filter === 'all' }" @click="filter = 'all'">全部</button><button :class="{ active: filter === 'unread' }" @click="filter = 'unread'">未读<template v-if="chat.totalUnread"> {{ chat.totalUnread }}</template></button><button :class="{ active: filter === 'group' }" @click="filter = 'group'">群聊</button></div>
      <div v-if="error" class="mc-error">{{ error }}</div>
      <div class="mc-conversation-list">
        <div v-if="loading" class="mc-empty">正在加载消息…</div>
        <div v-else-if="!filteredConversations.length" class="mc-empty"><Icon name="message-circle" :size="34" /><p>{{ search || filter !== 'all' ? '没有匹配的会话' : '还没有聊天，点击右上角发起' }}</p></div>
        <button v-for="conv in filteredConversations" :key="conv.id" class="mc-conv-row" :class="{ pinned: conv.is_pinned }" :data-conversation-id="conv.id" @click="openRoom(conv.id)">
          <span class="mc-avatar">{{ conv.name.slice(0, 1) }}<i v-if="conv.unread" class="mc-unread">{{ conv.unread > 99 ? '99+' : conv.unread }}</i></span>
          <span class="mc-conv-main"><span class="mc-conv-top"><b>{{ conv.name }}<small v-if="conv.type === 'group'">（{{ conv.member_count }}）</small></b><time>{{ formatListTime(conv.last_message_at) }}</time></span><span class="mc-conv-bottom"><span class="mc-preview">{{ previewOf(conv) }}</span><Icon v-if="conv.is_pinned" name="bookmark" :size="12" class="mc-pin" /></span></span>
        </button>
      </div>
    </template>

    <div v-else class="mc-room">
      <header class="mc-room-head"><button class="mc-back" aria-label="返回消息列表" data-testid="mobile-chat-back" @click="closeRoom"><Icon name="chevrons-left" :size="21" /></button><div class="mc-room-title"><b>{{ chat.active?.name }}</b><small v-if="chat.active?.type === 'group'">{{ chat.active.member_count }} 人</small></div><button class="mc-nav-btn" title="会话操作" @click="moreOpen = !moreOpen"><Icon name="sliders" :size="19" /></button></header>
      <div v-if="moreOpen" class="mc-more-menu"><button @click="toggleActivePin">{{ chat.conversations.find(item => item.id === chat.activeId)?.is_pinned ? '取消置顶' : '置顶会话' }}</button><button @click="moreOpen = false; loadRoom(chat.activeId)">刷新消息</button></div>
      <div ref="messagesRef" class="mc-messages">
        <div v-if="chat.hasMore" class="mc-load-more"><button @click="chat.loadOlder()">{{ chat.loadingMessages ? '加载中…' : '查看更早的消息' }}</button></div>
        <div v-if="!activeMessages.length && !chat.loadingMessages" class="mc-empty">还没有消息，发出第一条问候吧</div>
        <template v-for="(message, index) in activeMessages" :key="message.id">
          <div v-if="showDate(index)" class="mc-date">{{ dateSeparator(message.created_at) }}</div>
          <div v-if="message.content_type === 'system'" class="mc-system">{{ message.content }}</div>
          <div v-else class="mc-msg" :class="{ mine: message.sender_id === chat.meId }">
            <span class="mc-msg-avatar">{{ message.sender_initials || message.sender_name.slice(0, 1) }}</span>
            <div class="mc-msg-body"><span v-if="chat.active?.type === 'group' && message.sender_id !== chat.meId" class="mc-sender-name">{{ message.sender_name }}</span><div v-if="message.reply" class="mc-reply-preview">{{ message.reply.sender_name }}：{{ message.reply.deleted ? '消息已撤回' : (message.reply.content || '附件').slice(0, 60) }}</div><div v-if="message.content_type === 'image'" class="mc-image-wrap" @click="openAttachment(message.attachments[0], true)"><img v-for="att in message.attachments" :key="att.url" :src="att.url" :alt="att.name" /></div><div v-else-if="message.content_type === 'file'" class="mc-file-bubble" @click="openAttachment(message.attachments[0])"><Icon name="file-text" :size="25" /><span><b>{{ message.attachments[0]?.name }}</b><small>{{ formatBytes(message.attachments[0]?.size || 0) }}</small></span></div><div v-else class="mc-bubble" :class="{ deleted: message.deleted, selected: selectedId === message.id }" :data-msg-id="message.id" v-html="message.deleted ? '此消息已撤回' : renderChatHtml(message.content, mentionNames())" @click="selectedId = selectedId === message.id ? '' : message.id" /><div class="mc-msg-time">{{ formatTime(message.created_at) }}</div></div>
          </div>
        </template>
      </div>
      <div v-if="selectedMessage" class="mc-msg-actions"><button @click="messageAction('reply')">回复</button><button v-if="selectedMessage.content" @click="messageAction('copy')">复制</button><button v-if="selectedMessage.content_type === 'text' && selectedMessage.sender_id === chat.meId && !selectedMessage.deleted" @click="messageAction('edit')">编辑</button><button v-if="selectedMessage.sender_id === chat.meId && !selectedMessage.deleted" class="danger" @click="messageAction('recall')">撤回</button></div>
      <div v-if="editingId" class="mc-edit-box"><input v-model="editingText" @keydown.enter.prevent="saveEdit" /><button @click="editingId = ''">取消</button><button class="primary" @click="saveEdit">保存</button></div>
      <div v-if="replyTarget" class="mc-reply-bar"><span>回复 {{ replyTarget.sender_name }}：{{ replyTarget.content.slice(0, 40) }}</span><button @click="replyTarget = null">×</button></div>
      <div v-if="error" class="mc-error room-error">{{ error }}</div>
      <div class="mc-composer"><div class="mc-input-row"><button class="mc-composer-icon" title="表情" @click="emojiOpen = !emojiOpen"><Icon name="smile" :size="22" /></button><textarea v-model="input" rows="1" placeholder="输入消息" data-testid="mobile-chat-input" @focus="emojiOpen = false" /><button class="mc-composer-icon" title="发送图片或文件" :disabled="uploading" @click="fileInput?.click()"><Icon name="paperclip" :size="21" /></button><button v-if="input.trim()" class="mc-send-text" :disabled="sending || uploading" data-testid="mobile-chat-send" @click="send">发送</button></div><div v-if="emojiOpen" class="mc-emoji-grid"><button v-for="emoji in emojis" :key="emoji" @click="input += emoji">{{ emoji }}</button></div></div>
      <input ref="fileInput" type="file" multiple hidden @change="uploadFiles" />
    </div>

    <div v-if="pickerOpen" class="mc-subpage">
      <header class="mc-room-head"><button class="mc-back" @click="pickerOpen = false"><Icon name="chevrons-left" :size="21" /></button><div class="mc-room-title"><b>发起聊天</b><small>选择联系人开始单聊或建群</small></div><button v-if="pickerMode === 'group'" class="mc-text-btn" :disabled="creating || pickerIds.length === 0 || !groupName.trim()" @click="startNewChat()">完成({{ pickerIds.length }})</button></header>
      <div class="mc-picker-tabs"><button :class="{ active: pickerMode === 'direct' }" @click="pickerMode = 'direct'; pickerIds = []">单聊</button><button :class="{ active: pickerMode === 'group' }" @click="pickerMode = 'group'; pickerIds = []">群聊</button></div>
      <input v-if="pickerMode === 'group'" v-model="groupName" class="mc-group-name" placeholder="群名称 *（例如：项目协作群）" />
      <div class="mc-search picker-search"><Icon name="search" :size="15" /><input v-model="pickerQuery" placeholder="搜索姓名" /></div>
      <div class="mc-member-list"><button v-for="user in pickerUsers" :key="user.id" @click="pickerMode === 'direct' ? startNewChat(user) : togglePick(user.id)"><span class="mc-picker-avatar">{{ user.display_name.slice(0, 1) }}</span><b>{{ user.display_name }}</b><i v-if="pickerMode === 'group'" class="mc-check" :class="{ checked: pickerIds.includes(user.id) }">{{ pickerIds.includes(user.id) ? '✓' : '' }}</i></button><p v-if="!pickerUsers.length" class="mc-empty">没有匹配的成员</p></div>
    </div>

    <div v-if="previewImage" class="mc-image-preview" @click="previewImage = ''"><img :src="previewImage" alt="图片预览" /></div>
    <FilePreviewDialog :file="previewFile" @close="previewFile = null" />
  </section>
</template>

<style scoped>
.mobile-chat-page { position: relative; display: flex; flex-direction: column; overflow: hidden; background: #f5f6f8; }
.mc-nav { display: flex; flex: none; align-items: center; justify-content: space-between; min-height: calc(54px + env(safe-area-inset-top, 0px)); padding: env(safe-area-inset-top, 0px) 16px 0; background: #fff; }
.mc-nav h1 { margin: 0; font-size: 19px; }
.mc-nav-btn,.mc-back { display: grid; width: 38px; height: 38px; place-items: center; border: 0; border-radius: 50%; background: transparent; color: var(--text-primary); }
.mc-search { display: flex; align-items: center; gap: 7px; flex: none; height: 36px; margin: 4px 12px 8px; padding: 0 10px; border-radius: 10px; background: #e9edf2; color: #8a94a3; }
.mc-search input { flex: 1; min-width: 0; border: 0; outline: 0; background: transparent; color: var(--text-primary); font-size: 13px; }
.mc-search button { border: 0; background: transparent; color: var(--text-tertiary); }
.mc-segments { display: flex; flex: none; gap: 18px; padding: 0 16px; border-bottom: 1px solid #eceef1; background: #fff; }
.mc-segments button { height: 34px; border: 0; border-bottom: 2px solid transparent; background: transparent; color: #6b7280; font-size: 13px; }
.mc-segments button.active { border-bottom-color: var(--accent); color: var(--accent); font-weight: 600; }
.mc-conversation-list { flex: 1; min-height: 0; overflow-y: auto; background: #fff; }
.mc-conv-row { display: flex; align-items: center; gap: 11px; width: 100%; min-height: 68px; padding: 9px 13px; border: 0; border-bottom: 1px solid #f0f1f3; background: #fff; text-align: left; }
.mc-conv-row:active { background: #f2f3f5; }
.mc-conv-row.pinned { background: #f5f6f8; }
.mc-avatar { position: relative; display: grid; flex: none; width: 46px; height: 46px; place-items: center; border-radius: 8px; background: var(--accent-soft); color: var(--accent); font-size: 17px; font-weight: 650; }
.mc-unread { position: absolute; top: -5px; right: -6px; min-width: 18px; height: 18px; padding: 0 4px; border: 1.5px solid #fff; border-radius: 10px; background: #ef4444; color: #fff; font-size: 10px; font-style: normal; line-height: 15px; text-align: center; }
.mc-conv-main { flex: 1; min-width: 0; }
.mc-conv-top,.mc-conv-bottom { display: flex; align-items: center; justify-content: space-between; gap: 8px; }
.mc-conv-top b { min-width: 0; overflow: hidden; font-size: 15px; font-weight: 550; text-overflow: ellipsis; white-space: nowrap; }
.mc-conv-top b small { color: var(--text-tertiary); font-size: 11px; font-weight: 400; }
.mc-conv-top time { flex: none; color: #9ca3af; font-size: 11px; }
.mc-conv-bottom { margin-top: 6px; }
.mc-preview { min-width: 0; overflow: hidden; color: #8a94a3; font-size: 12px; text-overflow: ellipsis; white-space: nowrap; }
.mc-pin { flex: none; color: var(--accent); }
.mc-empty { padding: 48px 20px; color: var(--text-tertiary); font-size: 13px; text-align: center; }
.mc-empty .ent-icon { color: #cbd5e1; }
.mc-error { margin: 6px 12px; padding: 8px 10px; border-radius: 8px; background: var(--danger-soft); color: var(--danger); font-size: 11px; }
.mc-room,.mc-subpage { position: fixed; inset: 0; z-index: 110; display: flex; flex-direction: column; overflow: hidden; background: #f2f3f5; }
.mc-room-head { display: flex; flex: none; align-items: center; justify-content: space-between; min-height: calc(54px + env(safe-area-inset-top, 0px)); padding: env(safe-area-inset-top, 0px) 10px 0; border-bottom: 1px solid #e8eaed; background: #f8f9fb; }
.mc-room-title { min-width: 0; text-align: center; }
.mc-room-title b { display: block; max-width: 230px; overflow: hidden; font-size: 16px; text-overflow: ellipsis; white-space: nowrap; }
.mc-room-title small { display: block; color: var(--text-tertiary); font-size: 10px; font-weight: 400; }
.mc-more-menu { position: absolute; z-index: 20; top: calc(52px + env(safe-area-inset-top, 0px)); right: 10px; overflow: hidden; border: 1px solid var(--border); border-radius: 10px; background: var(--bg-surface); box-shadow: var(--shadow-lg); }
.mc-more-menu button { display: block; width: 150px; padding: 11px 14px; border: 0; background: transparent; color: var(--text-primary); font-size: 13px; text-align: left; }
.mc-messages { flex: 1; min-height: 0; overflow-y: auto; padding: 12px 12px 10px; overscroll-behavior: contain; }
.mc-load-more { margin-bottom: 10px; text-align: center; }
.mc-load-more button { padding: 5px 12px; border: 0; border-radius: 12px; background: #e4e7ec; color: #64748b; font-size: 11px; }
.mc-date { width: max-content; margin: 10px auto; padding: 3px 8px; border-radius: 5px; background: #dfe3e8; color: #fff; font-size: 10px; }
.mc-system { width: max-content; max-width: 90%; margin: 8px auto; color: #8a94a3; font-size: 10px; text-align: center; }
.mc-msg { display: flex; align-items: flex-start; gap: 8px; margin-bottom: 13px; }
.mc-msg.mine { flex-direction: row-reverse; }
.mc-msg-avatar { display: grid; flex: none; width: 36px; height: 36px; place-items: center; border-radius: 6px; background: #dbeafe; color: #2563eb; font-size: 13px; font-weight: 600; }
.mc-msg.mine .mc-msg-avatar { background: #dcfce7; color: #16a34a; }
.mc-msg-body { display: flex; max-width: 72%; flex-direction: column; align-items: flex-start; }
.mc-msg.mine .mc-msg-body { align-items: flex-end; }
.mc-sender-name { margin-bottom: 4px; color: #8a94a3; font-size: 10px; }
.mc-bubble { position: relative; padding: 9px 11px; border-radius: 6px; background: #fff; color: #1f2937; font-size: 14px; line-height: 1.5; word-break: break-word; box-shadow: 0 1px 1px rgb(0 0 0 / 3%); }
.mc-bubble.deleted { color: #9ca3af; font-size: 11px; }
.mc-bubble.selected { box-shadow: 0 0 0 2px var(--accent-soft); }
.mc-msg.mine .mc-bubble:not(.deleted) { background: #95ec69; color: #1a2e18; }
.mc-bubble :deep(.md-link) { color: var(--accent); }
.mc-msg-time { margin-top: 3px; color: #b0b7c3; font-size: 9px; }
.mc-reply-preview { margin-bottom: 3px; padding: 5px 8px; border-radius: 5px; background: #e7e9ed; color: #6b7280; font-size: 10px; }
.mc-image-wrap img { max-width: 210px; max-height: 230px; border-radius: 6px; object-fit: cover; }
.mc-file-bubble { display: flex; align-items: center; gap: 10px; min-width: 210px; padding: 11px; border-radius: 6px; background: #fff; color: var(--accent); }
.mc-file-bubble > span { display: flex; flex-direction: column; gap: 5px; min-width: 0; }
.mc-file-bubble b { max-width: 180px; overflow: hidden; color: #1f2937; font-size: 13px; text-overflow: ellipsis; white-space: nowrap; }
.mc-file-bubble small { color: #9ca3af; font-size: 10px; }
.mc-msg-actions { display: flex; gap: 3px; margin: 0 10px 6px; overflow: hidden; border-radius: 10px; background: #222831; box-shadow: var(--shadow-md); }
.mc-msg-actions button { flex: 1; padding: 9px 7px; border: 0; background: transparent; color: #fff; font-size: 12px; white-space: nowrap; }
.mc-msg-actions .danger { color: #fca5a5; }
.mc-edit-box { display: flex; gap: 6px; padding: 6px 10px; background: #fff; }
.mc-edit-box input { flex: 1; padding: 8px; border: 1px solid var(--border); border-radius: 8px; }
.mc-edit-box button { border: 0; background: transparent; font-size: 12px; }
.mc-edit-box .primary { color: var(--accent); font-weight: 600; }
.mc-reply-bar { display: flex; justify-content: space-between; gap: 8px; padding: 7px 12px; border-top: 1px solid #eceef1; background: #f8f9fb; color: #6b7280; font-size: 11px; }
.mc-reply-bar button { border: 0; background: transparent; font-size: 16px; }
.room-error { margin: 0 10px 4px; }
.mc-composer { position: relative; flex: none; padding: 6px 8px calc(8px + env(safe-area-inset-bottom, 0px)); border-top: 1px solid #e5e7eb; background: #f8f9fb; }
.mc-input-row { display: flex; align-items: flex-end; gap: 6px; }
.mc-composer-icon { display: grid; flex: none; width: 34px; height: 36px; place-items: center; border: 0; background: transparent; color: #4b5563; }
.mc-input-row textarea { flex: 1; min-width: 0; max-height: 100px; min-height: 36px; padding: 8px 10px; resize: none; border: 1px solid #e5e7eb; border-radius: 7px; outline: 0; background: #fff; font-size: 14px; line-height: 1.35; }
.mc-send-text { flex: none; height: 34px; padding: 0 12px; border: 0; border-radius: 6px; background: #07c160; color: #fff; font-size: 13px; font-weight: 600; }
.mc-emoji-grid { display: flex; flex-wrap: wrap; gap: 6px; padding: 10px 4px 2px; }
.mc-emoji-grid button { min-width: 40px; height: 32px; border: 0; border-radius: 7px; background: #fff; font-size: 16px; }
.mc-picker-tabs { display: flex; gap: 12px; padding: 8px 16px; }
.mc-picker-tabs button { padding: 7px 18px; border: 0; border-radius: 16px; background: #e8ebef; color: #4b5563; }
.mc-picker-tabs button.active { background: var(--accent-soft); color: var(--accent); font-weight: 600; }
.mc-group-name { margin: 2px 14px 4px; padding: 11px; border: 0; border-radius: 10px; font-size: 14px; }
.picker-search { margin-top: 6px; }
.mc-member-list { flex: 1; overflow-y: auto; background: #fff; }
.mc-member-list > button { display: flex; align-items: center; gap: 12px; width: 100%; padding: 10px 14px; border: 0; border-bottom: 1px solid #f1f2f4; background: #fff; text-align: left; }
.mc-picker-avatar { display: grid; width: 38px; height: 38px; place-items: center; border-radius: 7px; background: var(--accent-soft); color: var(--accent); }
.mc-member-list b { flex: 1; font-size: 14px; font-weight: 500; }
.mc-check { display: grid; width: 21px; height: 21px; place-items: center; border: 1.5px solid #cbd5e1; border-radius: 50%; font-style: normal; }
.mc-check.checked { border-color: #07c160; background: #07c160; color: #fff; }
.mc-text-btn { border: 0; background: transparent; color: var(--accent); font-size: 14px; font-weight: 600; }
.mc-text-btn:disabled { color: var(--text-tertiary); }
.mc-image-preview { position: fixed; inset: 0; z-index: 350; display: grid; place-items: center; padding: 16px; background: rgb(0 0 0 / 90%); }
.mc-image-preview img { max-width: 100%; max-height: 100%; object-fit: contain; }
</style>
