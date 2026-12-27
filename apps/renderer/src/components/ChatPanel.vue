<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'

import Icon from './Icon.vue'
import ConfirmDialog from './ConfirmDialog.vue'
import FilePreviewDialog from './FilePreviewDialog.vue'
import { useChatStore, type ChatMessage, type ChatUser } from '../stores/chat'
import { useSessionStore } from '../stores/session'
import { copyText, type ContextMenuItem } from '../utils/contextMenu'
import {
  dateSeparator,
  formatBytes,
  formatListTime,
  formatTime,
  renderChatHtml,
  sameDay,
} from '../utils/chatFormat'

const chat = useChatStore()
const session = useSessionStore()
const meId = computed(() => chat.meId || session.actor?.user_id || '')

const search = ref('')
const filter = ref<'all' | 'direct' | 'group' | 'unread'>('all')
const infoOpen = ref(false), confirmHide = ref(false), hiding = ref(false)
const composer = ref('')
const textareaRef = ref<HTMLTextAreaElement | null>(null)
const messagesRef = ref<HTMLElement | null>(null)
const replyTarget = ref<ChatMessage | null>(null)
const editingId = ref('')
const editText = ref('')
const emojiOpen = ref(false)
const uploadInput = ref<HTMLInputElement | null>(null)
const uploading = ref(false), dragActive = ref(false)
const previewImage = ref('')
const filePreview = ref<{ url: string; name: string } | null>(null)
const errorMsg = ref('')
let errorTimer: number | null = null

const showNew = ref(false)
const newMode = ref<'direct' | 'group'>('direct')
const newGroupName = ref('')
const newGroupDesc = ref('')
const pickerQuery = ref('')
const pickedIds = ref<string[]>([])
const creating = ref(false)

const mentionQuery = ref<string | null>(null)
const pendingMentions = ref<ChatUser[]>([])
const typingSentAt = ref(0)

const groupNameDraft = ref('')
const groupAddQuery = ref('')

const emojis = [
  '😀', '😄', '😂', '😊', '😉', '😍', '🤔', '👍', '👏', '🙏', '💪', '🎉',
  '❤️', '🔥', '✅', '❌', '⭐', '📌', '📎', '💡', '🚀', '😅', '😭', '😎',
]

const filters = [
  { id: 'all', label: '全部' },
  { id: 'direct', label: '单聊' },
  { id: 'group', label: '群聊' },
  { id: 'unread', label: '未读' },
] as const

const filteredConversations = computed(() => {
  let list = chat.conversations
  if (filter.value === 'direct') list = list.filter((c) => c.type === 'direct')
  else if (filter.value === 'group') list = list.filter((c) => c.type === 'group')
  else if (filter.value === 'unread') list = list.filter((c) => c.unread > 0)
  const q = search.value.trim().toLowerCase()
  if (q) list = list.filter((c) => `${c.name} ${c.last_message_preview}`.toLowerCase().includes(q))
  return list
})

const otherMembers = computed<ChatUser[]>(() =>
  (chat.active?.members || []).filter((m) => !m.is_self && m.id !== meId.value),
)

const mentionCandidates = computed(() => {
  if (mentionQuery.value === null) return []
  const q = mentionQuery.value.toLowerCase()
  return otherMembers.value
    .filter((m) => m.display_name.toLowerCase().includes(q) || m.username.toLowerCase().includes(q))
    .slice(0, 8)
})

const dirCandidates = computed(() => {
  const q = pickerQuery.value.trim().toLowerCase()
  return chat.directory.filter(
    (u) => !u.is_self && (!q || u.display_name.toLowerCase().includes(q) || u.username.toLowerCase().includes(q)),
  )
})

const groupAddCandidates = computed(() => {
  const inGroup = new Set((chat.active?.members || []).map((m) => m.id))
  const q = groupAddQuery.value.trim().toLowerCase()
  return chat.directory.filter(
    (u) => !inGroup.has(u.id) && (!q || u.display_name.toLowerCase().includes(q) || u.username.toLowerCase().includes(q)),
  )
})

const isOwner = computed(() => Boolean(chat.active && chat.active.owner_id === meId.value))
const otherMembersLabel = computed(() => {
  const others = (chat.active?.members || []).filter((m) => !m.is_self && m.id !== meId.value)
  return others.map((m) => m.display_name).join('、') || '暂无其他成员'
})
const showInfo = computed(() => infoOpen.value && Boolean(chat.active))

function showError(err: unknown): void {
  errorMsg.value = err instanceof Error ? err.message : String(err)
  if (errorTimer) window.clearTimeout(errorTimer)
  errorTimer = window.setTimeout(() => (errorMsg.value = ''), 3000)
}

function toneClass(name: string): string {
  let sum = 0
  for (const ch of name) sum += ch.charCodeAt(0)
  return `tone-${sum % 5}`
}

function mentionNamesFor(msg: ChatMessage): string[] {
  return (msg.mentions || [])
    .map((id) => chat.active?.members?.find((m) => m.id === id)?.display_name || '')
    .filter(Boolean)
}

function renderMsg(msg: ChatMessage): string {
  return renderChatHtml(msg.content, mentionNamesFor(msg))
}

function showDate(index: number): boolean {
  const current = chat.messages[index]
  const prev = index > 0 ? chat.messages[index - 1] : null
  return !prev || !sameDay(prev.created_at, current.created_at)
}

function readLabel(msg: ChatMessage): string {
  if (chat.active?.type === 'direct') return msg.read_count >= 1 ? '已读' : '未读'
  return msg.read_count > 0 ? `${msg.read_count} 人已读` : '未读'
}

async function scrollToBottom(): Promise<void> {
  await nextTick()
  if (messagesRef.value) messagesRef.value.scrollTop = messagesRef.value.scrollHeight
}

async function openConv(id: string): Promise<void> {
  replyTarget.value = null
  editingId.value = ''
  emojiOpen.value = false
  mentionQuery.value = null
  await chat.openConversation(id)
  infoOpen.value = false
  groupNameDraft.value = chat.active?.name || ''
  await scrollToBottom()
}

watch(
  () => chat.messages.length,
  (now, before) => {
    if (now > before && now - before <= 3) void scrollToBottom()
  },
)

function resizeTextarea(): void {
  const el = textareaRef.value
  if (!el) return
  el.style.height = 'auto'
  el.style.height = `${Math.min(el.scrollHeight, 140)}px`
}

function onInput(): void {
  resizeTextarea()
  const el = textareaRef.value
  const pos = el?.selectionStart ?? composer.value.length
  const before = composer.value.slice(0, pos)
  const match = /@([^\s@]*)$/.exec(before)
  mentionQuery.value = match ? match[1] : null
  if (composer.value.trim() && Date.now() - typingSentAt.value > 2500) {
    typingSentAt.value = Date.now()
    void chat.notifyTyping()
  }
}

function onKeydown(event: KeyboardEvent): void {
  if (event.key === 'Enter' && !event.shiftKey && !event.isComposing) {
    event.preventDefault()
    void send()
  } else if (event.key === 'Escape') {
    mentionQuery.value = null
    emojiOpen.value = false
  }
}

function selectMention(user: ChatUser): void {
  const el = textareaRef.value
  const pos = el?.selectionStart ?? composer.value.length
  const before = composer.value.slice(0, pos)
  const after = composer.value.slice(pos)
  const start = before.lastIndexOf('@')
  const inserted = `@${user.display_name} `
  composer.value = before.slice(0, start) + inserted + after
  pendingMentions.value = [...pendingMentions.value.filter((u) => u.id !== user.id), user]
  mentionQuery.value = null
  void nextTick(() => {
    el?.focus()
    const cursor = before.slice(0, start).length + inserted.length
    el?.setSelectionRange(cursor, cursor)
    resizeTextarea()
  })
}

function insertEmoji(emoji: string): void {
  composer.value += emoji
  emojiOpen.value = false
  void nextTick(() => {
    textareaRef.value?.focus()
    resizeTextarea()
  })
}

async function send(): Promise<void> {
  const text = composer.value.trim()
  if (!text || !chat.activeId) return
  try {
    const mentions = pendingMentions.value
      .filter((u) => text.includes(`@${u.display_name}`))
      .map((u) => u.id)
    await chat.sendMessage({
      content: text,
      content_type: 'text',
      reply_to_id: replyTarget.value?.id || null,
      mentions,
    })
    composer.value = ''
    replyTarget.value = null
    pendingMentions.value = []
    mentionQuery.value = null
    emojiOpen.value = false
    resizeTextarea()
    await scrollToBottom()
  } catch (err) {
    showError(err)
  }
}

function setReply(msg: ChatMessage): void {
  replyTarget.value = msg
  editingId.value = ''
  void nextTick(() => textareaRef.value?.focus())
}

function startEdit(msg: ChatMessage): void {
  editingId.value = msg.id
  editText.value = msg.content
  replyTarget.value = null
}

async function saveEdit(): Promise<void> {
  const content = editText.value.trim()
  if (!editingId.value || !content) return
  try {
    await chat.editMessage(editingId.value, content)
    editingId.value = ''
  } catch (err) {
    showError(err)
  }
}

async function recall(msg: ChatMessage): Promise<void> {
  try {
    await chat.recallMessage(msg.id)
    if (replyTarget.value?.id === msg.id) replyTarget.value = null
  } catch (err) {
    showError(err)
  }
}

function scrollToMessage(id: string): void {
  const el = messagesRef.value?.querySelector(`[data-msg-id="${id}"]`)
  if (el) el.scrollIntoView({ behavior: 'smooth', block: 'center' })
}

function openAttachment(att: { url: string; name: string }, image = false): void {
  if (image && !window.entDesktop?.openFile) previewImage.value = att.url
  else filePreview.value = { url: att.url, name: att.name }
}

async function sendFiles(files: File[]): Promise<void> {
  if (!files.length) return
  uploading.value = true
  try {
    for (const file of files) {
      const att = await chat.uploadFile(file)
      await chat.sendMessage({
        content: '',
        content_type: att.type === 'image' ? 'image' : 'file',
        attachments: [att],
        reply_to_id: replyTarget.value?.id || null,
      })
    }
    replyTarget.value = null
    await scrollToBottom()
  } catch (err) {
    showError(err)
  } finally {
    uploading.value = false
  }
}

function onDrop(event: DragEvent): void {
  dragActive.value = false
  void sendFiles(Array.from(event.dataTransfer?.files || []))
}

async function onFilesPicked(event: Event): Promise<void> {
  const input = event.target as HTMLInputElement
  const files = Array.from(input.files || [])
  input.value = ''
  await sendFiles(files)
}

function openNewChat(): void {
  showNew.value = true
  newMode.value = 'direct'
  newGroupName.value = ''
  newGroupDesc.value = ''
  pickerQuery.value = ''
  pickedIds.value = []
}

function togglePick(id: string): void {
  if (newMode.value === 'direct') {
    pickedIds.value = [id]
  } else if (pickedIds.value.includes(id)) {
    pickedIds.value = pickedIds.value.filter((x) => x !== id)
  } else {
    pickedIds.value = [...pickedIds.value, id]
  }
}

function switchMode(mode: 'direct' | 'group'): void {
  newMode.value = mode
  pickedIds.value = []
}

async function createNew(): Promise<void> {
  if (creating.value || !pickedIds.value.length) return
  if (newMode.value === 'group' && !newGroupName.value.trim()) {
    showError(new Error('请填写群名称'))
    return
  }
  creating.value = true
  try {
    if (newMode.value === 'direct') {
      await chat.createDirect(pickedIds.value[0])
    } else {
      await chat.createGroup(newGroupName.value.trim(), pickedIds.value, newGroupDesc.value.trim())
    }
    showNew.value = false
    infoOpen.value = false
    groupNameDraft.value = chat.active?.name || ''
    await scrollToBottom()
  } catch (err) {
    showError(err)
  } finally {
    creating.value = false
  }
}

async function saveGroupName(): Promise<void> {
  const name = groupNameDraft.value.trim()
  if (!name || !chat.active || name === chat.active.name) return
  try {
    await chat.updateGroup({ name })
  } catch (err) {
    showError(err)
  }
}

async function addMember(u: ChatUser): Promise<void> {
  try {
    await chat.addMembers([u.id])
  } catch (err) {
    showError(err)
  }
}

async function removeMember(u: ChatUser): Promise<void> {
  const leaving = u.id === meId.value
  try {
    await chat.removeMember(u.id)
    if (leaving) {
      chat.activeId = ''
      chat.active = null
      chat.messages = []
      await chat.loadConversations()
    }
  } catch (err) {
    showError(err)
  }
}

async function hideConversation(): Promise<void> {
  if (hiding.value) return
  hiding.value = true
  try {
    await chat.hideActiveConversation()
    confirmHide.value = false
    infoOpen.value = false
  } catch (err) { showError(err) } finally { hiding.value = false }
}

function messageMenu(msg: ChatMessage): ContextMenuItem[] {
  return [
    { id: 'reply', label: '回复', icon: 'corner-down-left', action: () => setReply(msg) },
    { id: 'copy', label: '复制文本', icon: 'copy', disabled: !msg.content, action: () => copyText(msg.content) },
    ...(msg.attachments.length ? [{ id: 'attachments', label: '打开附件', icon: 'paperclip', children: msg.attachments.map(att => ({ id: att.url, label: att.name, icon: 'file-text', action: () => openAttachment(att) })) }] : []),
    ...(msg.sender_id === meId.value && msg.content_type === 'text' && !msg.deleted ? [{ id: 'edit', label: '编辑消息', icon: 'edit', action: () => startEdit(msg) }] : []),
    ...((msg.sender_id === meId.value || isOwner.value) && !msg.deleted ? [{ id: 'recall', label: '撤回消息', icon: 'trash', danger: true, action: () => recall(msg) }] : []),
  ]
}

function conversationMenu(conv: any): ContextMenuItem[] {
  return [
    { id: 'open', label: '打开会话', icon: 'inbox', action: () => openConv(conv.id) },
    { id: 'info', label: '会话信息', icon: 'panel-right', action: () => { openConv(conv.id); infoOpen.value = true } },
    { id: 'copy', label: '复制会话名称', icon: 'copy', action: () => copyText(conv.name) },
  ]
}

function replySnippet(msg: ChatMessage): string {
  if (!msg.reply) return ''
  if (msg.reply.deleted) return '消息已撤回'
  if (msg.reply.content_type === 'image') return '[图片]'
  if (msg.reply.content_type === 'file') return '[文件]'
  return msg.reply.content
}

onMounted(async () => {
  await chat.init()
  if (!chat.activeId && chat.conversations.length) {
    await openConv(chat.conversations[0].id)
  } else if (chat.activeId) {
    await scrollToBottom()
  }
})

onBeforeUnmount(() => {
  if (errorTimer) window.clearTimeout(errorTimer)
})
</script>

<template>
  <div class="chat-shell" :class="{ 'drag-active': dragActive }" @dragover.prevent="dragActive = true" @dragleave.prevent="dragActive = false" @drop.prevent="onDrop">
    <div v-if="dragActive" class="chat-drop-overlay">释放以发送多个附件</div>
    <!-- 会话列表 -->
    <aside class="conv-panel">
      <div class="conv-head">
        <div class="conv-search">
          <Icon name="search" :size="15" class="search-icon" />
          <input v-model="search" placeholder="搜索会话" />
        </div>
        <button class="new-btn" title="发起聊天" @click="openNewChat">
          <Icon name="sparkles" :size="15" />
        </button>
      </div>
      <div class="conv-filters">
        <button
          v-for="f in filters"
          :key="f.id"
          class="filter-chip"
          :class="{ active: filter === f.id }"
          @click="filter = f.id"
        >
          {{ f.label }}
        </button>
      </div>
      <div class="conv-list">
        <div v-if="!filteredConversations.length" class="conv-empty">
          {{ chat.conversations.length ? '没有匹配的会话' : '还没有会话，点击右上角发起聊天' }}
        </div>
        <button
          v-for="conv in filteredConversations"
          :key="conv.id"
          class="conv-item"
          :class="{ active: conv.id === chat.activeId }"
          @click="openConv(conv.id)"
          v-contextmenu="conversationMenu(conv)"
        >
          <span class="avatar" :class="[toneClass(conv.name), { group: conv.type === 'group' }]">
            {{ conv.name.slice(0, 1) }}
          </span>
          <span class="conv-main">
            <span class="conv-top">
              <span class="conv-name">{{ conv.name }}</span>
              <span class="conv-time">{{ formatListTime(conv.last_message_at) }}</span>
            </span>
            <span class="conv-bottom">
              <span class="conv-preview">{{ conv.last_message_preview || '暂无消息' }}</span>
              <span v-if="conv.unread" class="unread-badge">{{ conv.unread > 99 ? '99+' : conv.unread }}</span>
            </span>
          </span>
        </button>
      </div>
    </aside>

    <!-- 主会话区 -->
    <section class="thread">
      <template v-if="chat.active">
        <header class="thread-head">
          <div class="thread-title">
            <span class="avatar sm" :class="[toneClass(chat.active.name), { group: chat.active.type === 'group' }]">
              {{ chat.active.name.slice(0, 1) }}
            </span>
            <div class="thread-title-main">
              <div class="thread-name">
                {{ chat.active.name }}
                <span v-if="chat.active.type === 'group'" class="chip chip-neutral">群聊 · {{ chat.active.member_count }} 人</span>
              </div>
              <div class="thread-sub">
                <template v-if="chat.typingInActive">
                  <span class="typing-text">{{ chat.typingInActive }} 正在输入…</span>
                </template>
                <template v-else-if="chat.active.type === 'group'">
                  {{ chat.active.description || '群聊' }}
                </template>
                <template v-else>
                  {{ otherMembersLabel }}
                </template>
              </div>
            </div>
          </div>
          <div class="thread-actions">
            <button class="icon-btn" :class="{ active: infoOpen }" title="会话信息" @click="infoOpen = !infoOpen">
              <Icon name="panel-right" :size="17" />
            </button>
          </div>
        </header>

        <div ref="messagesRef" class="messages">
          <div v-if="chat.hasMore" class="load-more">
            <button class="btn btn-sm" :disabled="chat.loadingMessages" @click="chat.loadOlder()">
              {{ chat.loadingMessages ? '加载中…' : '加载更早的消息' }}
            </button>
          </div>
          <div v-if="!chat.messages.length && !chat.loadingMessages" class="thread-empty">还没有消息，说点什么吧</div>

          <template v-for="(msg, index) in chat.messages" :key="msg.id">
            <div v-if="showDate(index)" class="date-sep">
              <span>{{ dateSeparator(msg.created_at) }}</span>
            </div>
            <div v-if="msg.content_type === 'system'" class="sys-msg">{{ msg.content }}</div>
            <div v-else class="msg-row" :class="{ mine: msg.sender_id === meId }" :data-msg-id="msg.id" v-contextmenu="messageMenu(msg)">
              <span
                v-if="msg.sender_id !== meId"
                class="msg-avatar"
                :class="toneClass(msg.sender_name)"
              >{{ msg.sender_initials }}</span>
              <div class="msg-col">
                <div class="msg-meta">
                  <span v-if="msg.sender_id !== meId" class="msg-sender">{{ msg.sender_name }}</span>
                  <span class="msg-time">{{ formatTime(msg.created_at) }}</span>
                </div>

                <div
                  v-if="msg.reply"
                  class="msg-reply"
                  :class="{ deleted: msg.reply.deleted }"
                  @click="scrollToMessage(msg.reply.id)"
                >
                  <span class="reply-sender">{{ msg.reply.sender_name }}</span>
                  <span class="reply-text">{{ replySnippet(msg) }}</span>
                </div>

                <div v-if="editingId === msg.id" class="msg-edit">
                  <textarea v-model="editText" rows="2" @keydown.enter.exact.prevent="saveEdit" />
                  <div class="edit-actions">
                    <button class="btn btn-sm" @click="editingId = ''">取消</button>
                    <button class="btn btn-primary btn-sm" @click="saveEdit">保存</button>
                  </div>
                </div>
                <template v-else>
                  <div v-if="msg.deleted" class="msg-bubble deleted">此消息已撤回</div>
                  <template v-else>
                    <template v-if="msg.content_type === 'image'">
                      <div class="msg-images">
                        <img
                          v-for="att in msg.attachments"
                          :key="att.url"
                          :src="att.url"
                          :alt="att.name"
                          class="msg-image"
                          @click="openAttachment(att, true)"
                        />
                      </div>
                      <div v-if="msg.content" class="msg-bubble" v-html="renderMsg(msg)" />
                    </template>
                    <div v-else-if="msg.content_type === 'file'" class="file-card">
                      <span class="file-icon"><Icon name="file-text" :size="18" /></span>
                      <span class="file-info">
                        <span class="file-name">{{ msg.attachments[0]?.name }}</span>
                        <span class="file-size">{{ formatBytes(msg.attachments[0]?.size || 0) }}</span>
                      </span>
                      <button class="file-dl" @click="openAttachment(msg.attachments[0])">打开</button>
                    </div>
                    <div v-else class="msg-bubble" v-html="renderMsg(msg)" />
                  </template>
                  <div class="msg-foot">
                    <span v-if="msg.edited_at && !msg.deleted" class="edited">已编辑</span>
                    <span v-if="msg.sender_id === meId && !msg.deleted" class="read-status">{{ readLabel(msg) }}</span>
                  </div>
                </template>

                <div class="msg-actions">
                  <button title="回复" @click="setReply(msg)">回复</button>
                  <button
                    v-if="msg.sender_id === meId && !msg.deleted && msg.content_type === 'text'"
                    title="编辑"
                    @click="startEdit(msg)"
                  >
                    编辑
                  </button>
                  <button
                    v-if="(msg.sender_id === meId || isOwner) && !msg.deleted"
                    title="撤回"
                    @click="recall(msg)"
                  >
                    撤回
                  </button>
                </div>
              </div>
            </div>
          </template>
        </div>

        <div class="composer">
          <div v-if="replyTarget" class="reply-bar">
            <span class="reply-bar-text">回复 {{ replyTarget.sender_name }}：{{ replyTarget.deleted ? '消息已撤回' : replyTarget.content.slice(0, 60) }}</span>
            <button class="icon-btn sm" @click="replyTarget = null"><Icon name="x" :size="14" /></button>
          </div>
          <div class="composer-box">
            <div class="composer-tools">
              <button class="tool-btn" :class="{ active: emojiOpen }" title="表情" @click="emojiOpen = !emojiOpen">
                <Icon name="smile" :size="18" />
              </button>
              <button class="tool-btn" title="发送图片或文件" :disabled="uploading" @click="uploadInput?.click()">
                <Icon name="paperclip" :size="18" />
              </button>
              <span v-if="uploading" class="uploading">上传中…</span>
            </div>
            <textarea
              ref="textareaRef"
              v-model="composer"
              class="composer-input"
              rows="1"
              :placeholder="`发送给 ${chat.active.name}（Enter 发送，Shift+Enter 换行）`"
              @input="onInput"
              @keydown="onKeydown"
            />
            <button class="send-btn" :disabled="!composer.trim() || uploading" title="发送" @click="send">
              <Icon name="arrow-up" :size="17" :stroke-width="2.2" />
            </button>
          </div>
          <div v-if="emojiOpen" class="emoji-panel">
            <button v-for="e in emojis" :key="e" class="emoji" @click="insertEmoji(e)">{{ e }}</button>
          </div>
          <div v-if="mentionQuery !== null && mentionCandidates.length" class="mention-panel">
            <button v-for="u in mentionCandidates" :key="u.id" class="mention-item" @click="selectMention(u)">
              <span class="avatar xs" :class="toneClass(u.display_name)">{{ u.initials }}</span>
              <span>{{ u.display_name }}</span>
              <span class="faint">@{{ u.username }}</span>
            </button>
          </div>
        </div>
        <input ref="uploadInput" type="file" multiple class="hidden-input" @change="onFilesPicked" />
      </template>
      <div v-else class="thread-empty big">
        <span class="empty-mark"><Icon name="inbox" :size="26" /></span>
        <div class="empty-title">选择一个会话开始聊天</div>
        <div class="empty-sub">支持单聊、群聊、图片与文件、回复引用、@提及、已读状态与消息撤回</div>
      </div>
    </section>

    <!-- 会话信息 -->
    <aside v-if="showInfo && chat.active" class="info-panel">
      <div class="info-head">
        <span class="info-title">会话信息</span>
        <button class="icon-btn sm" @click="infoOpen = false"><Icon name="x" :size="15" /></button>
      </div>
      <div class="info-body">
        <div class="info-profile">
          <span class="avatar lg" :class="[toneClass(chat.active.name), { group: chat.active.type === 'group' }]">
            {{ chat.active.name.slice(0, 1) }}
          </span>
          <div class="info-name">{{ chat.active.name }}</div>
          <div class="info-sub">
            {{ chat.active.type === 'group' ? `群聊 · ${chat.active.member_count} 人` : '单聊' }}
          </div>
        </div>

        <template v-if="chat.active.type === 'group'">
          <div class="info-block">
            <div class="info-label">群名称</div>
            <div class="info-edit">
              <input v-model="groupNameDraft" :disabled="!isOwner" @keydown.enter="saveGroupName" />
              <button v-if="isOwner" class="btn btn-sm" @click="saveGroupName">保存</button>
            </div>
          </div>
          <div class="info-block">
            <div class="info-label">群成员 · {{ chat.active.member_count }}</div>
            <div class="member-list">
              <div v-for="m in chat.active.members" :key="m.id" class="member-row">
                <span class="avatar xs" :class="toneClass(m.display_name)">{{ m.initials }}</span>
                <span class="member-name">{{ m.display_name }}</span>
                <span v-if="m.role === 'owner'" class="chip chip-accent">群主</span>
                <button
                  v-if="(isOwner || m.id === meId) && m.id !== meId"
                  class="member-remove"
                  title="移出群聊"
                  @click="removeMember(m)"
                >
                  <Icon name="x" :size="13" />
                </button>
                <button v-if="m.id === meId" class="btn btn-ghost btn-sm" @click="removeMember(m)">退出</button>
              </div>
            </div>
          </div>
          <div class="info-block">
            <div class="info-label">添加成员</div>
            <input v-model="groupAddQuery" class="info-search" placeholder="搜索用户" />
            <div class="add-list">
              <div v-for="u in groupAddCandidates.slice(0, 6)" :key="u.id" class="member-row">
                <span class="avatar xs" :class="toneClass(u.display_name)">{{ u.initials }}</span>
                <span class="member-name">{{ u.display_name }}</span>
                <button class="btn btn-sm" @click="addMember(u)">添加</button>
              </div>
              <div v-if="!groupAddCandidates.length" class="faint small">没有可添加的成员</div>
            </div>
          </div>
        </template>
        <template v-else>
          <div class="info-block">
            <div class="info-label">参与者</div>
            <div class="member-list">
              <div v-for="m in chat.active.members" :key="m.id" class="member-row">
                <span class="avatar xs" :class="toneClass(m.display_name)">{{ m.initials }}</span>
                <span class="member-name">{{ m.display_name }}<span v-if="m.is_self" class="faint">（我）</span></span>
              </div>
            </div>
          </div>
        </template>
      </div>
      <div class="info-danger-zone"><button class="btn btn-danger" @click="confirmHide = true"><Icon name="trash" :size="13" />从我的列表删除</button><p>仅隐藏当前账号的会话入口，不删除其他成员的消息；收到新消息时会重新出现。</p></div>
    </aside>
    <Teleport to="body">
      <div v-if="showNew" class="modal-backdrop" @mousedown.self="showNew = false">
        <div class="modal">
          <div class="modal-head">
            <h2>发起聊天</h2>
            <button class="icon-btn sm" @click="showNew = false"><Icon name="x" :size="16" /></button>
          </div>
          <div class="modal-body">
            <div class="mode-tabs">
              <button class="mode-tab" :class="{ active: newMode === 'direct' }" @click="switchMode('direct')">单聊</button>
              <button class="mode-tab" :class="{ active: newMode === 'group' }" @click="switchMode('group')">群聊</button>
            </div>
            <template v-if="newMode === 'group'">
              <label class="field"><span>群名称 *</span><input v-model="newGroupName" placeholder="例如：项目讨论组" /></label>
              <label class="field"><span>群描述</span><input v-model="newGroupDesc" placeholder="可选" /></label>
            </template>
            <div class="picker-search">
              <Icon name="search" :size="14" />
              <input v-model="pickerQuery" placeholder="搜索用户" />
            </div>
            <div class="picker-list">
              <button
                v-for="u in dirCandidates"
                :key="u.id"
                class="picker-row"
                :class="{ picked: pickedIds.includes(u.id) }"
                @click="togglePick(u.id)"
              >
                <span class="avatar xs" :class="toneClass(u.display_name)">{{ u.initials }}</span>
                <span class="picker-name">{{ u.display_name }}</span>
                <span class="faint small">@{{ u.username }}</span>
                <span class="picker-check"><Icon v-if="pickedIds.includes(u.id)" name="check" :size="14" /></span>
              </button>
              <div v-if="!dirCandidates.length" class="faint small pad">没有匹配的用户</div>
            </div>
            <div v-if="pickedIds.length" class="picked-summary">
              已选 {{ pickedIds.length }} 人
            </div>
          </div>
          <div class="modal-foot">
            <button class="btn" @click="showNew = false">取消</button>
            <button class="btn btn-primary" :disabled="!pickedIds.length || creating" @click="createNew">
              {{ creating ? '创建中…' : '开始聊天' }}
            </button>
          </div>
        </div>
      </div>
    </Teleport>

    <ConfirmDialog v-if="confirmHide" title="从我的列表删除会话" message="只会隐藏当前账号的会话入口，不会删除其他成员的消息。收到新消息时会话会重新出现。" confirm-label="确认移除" :busy="hiding" @cancel="confirmHide = false" @confirm="hideConversation" />
    <FilePreviewDialog :file="filePreview" @close="filePreview = null" />

    <Teleport to="body">
      <div v-if="previewImage" class="img-preview" @click="previewImage = ''">
        <img :src="previewImage" alt="预览" />
      </div>
    </Teleport>

    <Transition name="toast">
      <div v-if="errorMsg" class="chat-error-toast">{{ errorMsg }}</div>
    </Transition>
  </div>
</template>

<style scoped>
.chat-drop-overlay { position: absolute; inset: 0; z-index: 40; display: grid; place-items: center; border: 2px dashed var(--accent); border-radius: var(--radius-lg); background: var(--accent-soft); color: var(--accent); font-size: 15px; pointer-events: none; }

.chat-shell {
  position: relative;
  flex: 1;
  min-height: 0;
  display: flex;
  background: var(--bg-surface);
  border: 1px solid var(--border);
  border-radius: var(--radius-lg);
  overflow: hidden;
}

/* -------- conversation list -------- */
.conv-panel {
  width: 300px;
  flex: none;
  display: flex;
  flex-direction: column;
  border-right: 1px solid var(--border-subtle);
  background: var(--bg-surface);
}

.conv-head {
  display: flex;
  gap: 8px;
  padding: 12px 12px 8px;
  align-items: center;
}

.conv-search {
  flex: 1;
  display: flex;
  align-items: center;
  gap: 6px;
  height: 32px;
  padding: 0 10px;
  border: 1px solid var(--border);
  border-radius: var(--radius-md);
  background: var(--bg-subtle);
}

.conv-search:focus-within {
  border-color: var(--accent);
  background: var(--bg-surface);
}

.search-icon {
  color: var(--text-tertiary);
}

.conv-search input {
  flex: 1;
  min-width: 0;
  border: none;
  outline: none;
  background: transparent;
  font-size: var(--text-base);
}

.new-btn {
  width: 32px;
  height: 32px;
  flex: none;
  display: grid;
  place-items: center;
  border: none;
  border-radius: var(--radius-md);
  background: var(--accent);
  color: var(--accent-contrast);
}

.new-btn:hover {
  background: var(--accent-hover);
}

.conv-filters {
  display: flex;
  gap: 4px;
  padding: 0 12px 8px;
  border-bottom: 1px solid var(--border-subtle);
}

.filter-chip {
  height: 24px;
  padding: 0 9px;
  border-radius: var(--radius-full);
  border: 1px solid var(--border);
  background: var(--bg-surface);
  color: var(--text-secondary);
  font-size: var(--text-xs);
}

.filter-chip.active {
  background: var(--accent-soft);
  border-color: transparent;
  color: var(--accent);
  font-weight: 600;
}

.conv-list {
  flex: 1;
  overflow-y: auto;
  padding: 6px;
}

.conv-empty {
  padding: 40px 16px;
  text-align: center;
  color: var(--text-tertiary);
  font-size: var(--text-sm);
}

.conv-item {
  width: 100%;
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 9px 10px;
  border: none;
  border-radius: var(--radius-md);
  background: transparent;
  text-align: left;
  margin-bottom: 2px;
}

.conv-item:hover {
  background: var(--bg-hover);
}

.conv-item.active {
  background: var(--accent-soft);
}

.conv-main {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 3px;
}

.conv-top,
.conv-bottom {
  display: flex;
  align-items: center;
  gap: 8px;
}

.conv-name {
  flex: 1;
  min-width: 0;
  font-weight: 600;
  font-size: var(--text-base);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.conv-time {
  flex: none;
  font-size: var(--text-xs);
  color: var(--text-tertiary);
}

.conv-preview {
  flex: 1;
  min-width: 0;
  font-size: var(--text-sm);
  color: var(--text-tertiary);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.unread-badge {
  flex: none;
  min-width: 18px;
  height: 18px;
  padding: 0 5px;
  border-radius: var(--radius-full);
  background: var(--danger);
  color: #fff;
  font-size: 10px;
  font-weight: 700;
  line-height: 18px;
  text-align: center;
}

.avatar {
  width: 36px;
  height: 36px;
  flex: none;
  display: grid;
  place-items: center;
  border-radius: var(--radius-md);
  font-weight: 700;
  font-size: var(--text-base);
}

.avatar.sm {
  width: 30px;
  height: 30px;
  font-size: var(--text-sm);
}

.avatar.xs {
  width: 24px;
  height: 24px;
  font-size: var(--text-xs);
  border-radius: var(--radius-sm);
}

.avatar.lg {
  width: 56px;
  height: 56px;
  font-size: 22px;
  border-radius: var(--radius-lg);
}

.avatar.group {
  border-radius: var(--radius-full);
}

.tone-0 {
  background: var(--accent-soft);
  color: var(--accent);
}

.tone-1 {
  background: var(--success-soft);
  color: var(--success);
}

.tone-2 {
  background: var(--warning-soft);
  color: var(--warning);
}

.tone-3 {
  background: var(--info-soft);
  color: var(--info);
}

.tone-4 {
  background: var(--danger-soft);
  color: var(--danger);
}

/* -------- thread -------- */
.thread {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  background: var(--bg-canvas);
}

.thread-head {
  height: 56px;
  flex: none;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 0 16px;
  background: var(--bg-surface);
  border-bottom: 1px solid var(--border-subtle);
}

.thread-title {
  display: flex;
  align-items: center;
  gap: 10px;
  min-width: 0;
}

.thread-title-main {
  min-width: 0;
}

.thread-name {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: var(--text-md);
  font-weight: 650;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.thread-sub {
  margin-top: 1px;
  font-size: var(--text-xs);
  color: var(--text-tertiary);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
  max-width: 520px;
}

.typing-text {
  color: var(--accent);
}

.thread-actions {
  display: flex;
  gap: 4px;
}

.icon-btn {
  width: 30px;
  height: 30px;
  display: grid;
  place-items: center;
  border: none;
  border-radius: var(--radius-sm);
  background: transparent;
  color: var(--text-tertiary);
}

.icon-btn.sm {
  width: 24px;
  height: 24px;
}

.icon-btn:hover,
.icon-btn.active {
  background: var(--bg-hover);
  color: var(--text-primary);
}

.messages {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  padding: 16px 20px 8px;
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.load-more {
  text-align: center;
  padding: 4px 0 10px;
}

.thread-empty {
  margin: auto;
  text-align: center;
  color: var(--text-tertiary);
  font-size: var(--text-sm);
}

.thread-empty.big {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 6px;
}

.empty-mark {
  width: 56px;
  height: 56px;
  display: grid;
  place-items: center;
  border-radius: var(--radius-xl);
  background: var(--bg-muted);
  color: var(--text-tertiary);
  margin-bottom: 6px;
}

.empty-title {
  font-size: var(--text-md);
  font-weight: 600;
  color: var(--text-primary);
}

.empty-sub {
  font-size: var(--text-sm);
  color: var(--text-tertiary);
}

.date-sep {
  display: flex;
  justify-content: center;
  padding: 8px 0 6px;
}

.date-sep span {
  font-size: var(--text-xs);
  color: var(--text-tertiary);
  background: var(--bg-muted);
  padding: 2px 10px;
  border-radius: var(--radius-full);
}

.sys-msg {
  align-self: center;
  font-size: var(--text-xs);
  color: var(--text-tertiary);
  background: var(--bg-muted);
  padding: 3px 10px;
  border-radius: var(--radius-full);
  margin: 4px 0;
}

.msg-row {
  display: flex;
  align-items: flex-start;
  gap: 8px;
  max-width: 72%;
  margin-bottom: 6px;
}

.msg-row.mine {
  align-self: flex-end;
  flex-direction: row-reverse;
}

.msg-avatar {
  width: 30px;
  height: 30px;
  flex: none;
  display: grid;
  place-items: center;
  border-radius: var(--radius-md);
  background: var(--bg-muted);
  color: var(--text-secondary);
  font-size: var(--text-xs);
  font-weight: 700;
  margin-top: 18px;
}

.msg-col {
  min-width: 0;
  display: flex;
  flex-direction: column;
  align-items: flex-start;
}

.msg-row.mine .msg-col {
  align-items: flex-end;
}

.msg-meta {
  display: flex;
  align-items: center;
  gap: 6px;
  min-height: 16px;
  margin-bottom: 2px;
  font-size: var(--text-xs);
  color: var(--text-tertiary);
}

.msg-sender {
  color: var(--text-secondary);
  font-weight: 500;
}

.msg-reply {
  display: flex;
  flex-direction: column;
  gap: 1px;
  max-width: 100%;
  padding: 5px 10px;
  margin-bottom: 4px;
  border-left: 2px solid var(--accent);
  border-radius: var(--radius-xs);
  background: var(--bg-muted);
  font-size: var(--text-xs);
  cursor: pointer;
}

.msg-reply.deleted {
  opacity: 0.7;
}

.reply-sender {
  font-weight: 600;
  color: var(--text-secondary);
}

.reply-text {
  color: var(--text-tertiary);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  max-width: 420px;
}

.msg-bubble {
  padding: 8px 12px;
  border-radius: var(--radius-lg);
  background: var(--bg-surface);
  border: 1px solid var(--border-subtle);
  font-size: var(--text-md);
  line-height: 1.6;
  word-break: break-word;
  white-space: normal;
}

.msg-row.mine .msg-bubble {
  background: var(--accent);
  border-color: var(--accent);
  color: var(--accent-contrast);
}

.msg-bubble.deleted {
  background: var(--bg-muted);
  border-color: transparent;
  color: var(--text-tertiary);
  font-style: italic;
  font-size: var(--text-sm);
}

.msg-bubble :deep(.md-code) {
  margin: 6px 0;
  padding: 8px 10px;
  border-radius: var(--radius-sm);
  background: rgba(15, 23, 42, 0.08);
  font-family: var(--font-mono);
  font-size: var(--text-sm);
  white-space: pre-wrap;
  overflow-x: auto;
}

.msg-row.mine .msg-bubble :deep(.md-code) {
  background: rgba(255, 255, 255, 0.18);
}

.msg-bubble :deep(.md-inline) {
  font-family: var(--font-mono);
  font-size: 0.92em;
  padding: 0 4px;
  border-radius: var(--radius-xs);
  background: rgba(15, 23, 42, 0.08);
}

.msg-row.mine .msg-bubble :deep(.md-inline) {
  background: rgba(255, 255, 255, 0.2);
}

.msg-bubble :deep(.md-link) {
  text-decoration: underline;
  text-underline-offset: 2px;
}

.msg-bubble :deep(.md-mention) {
  color: var(--accent);
  font-weight: 600;
}

.msg-row.mine .msg-bubble :deep(.md-mention) {
  color: var(--accent-contrast);
  text-decoration: underline;
}

.msg-images {
  display: flex;
  flex-direction: column;
  gap: 6px;
  align-items: flex-start;
}

.msg-row.mine .msg-images {
  align-items: flex-end;
}

.msg-image {
  max-width: 320px;
  max-height: 240px;
  border-radius: var(--radius-md);
  border: 1px solid var(--border-subtle);
  cursor: zoom-in;
  object-fit: cover;
}

.file-card {
  display: flex;
  align-items: center;
  gap: 10px;
  min-width: 240px;
  padding: 10px 12px;
  border-radius: var(--radius-lg);
  background: var(--bg-surface);
  border: 1px solid var(--border);
}

.msg-row.mine .file-card {
  background: var(--accent);
  border-color: var(--accent);
  color: var(--accent-contrast);
}

.file-icon {
  width: 34px;
  height: 34px;
  display: grid;
  place-items: center;
  border-radius: var(--radius-md);
  background: var(--accent-soft);
  color: var(--accent);
  flex: none;
}

.file-info {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
}

.file-name {
  font-weight: 600;
  font-size: var(--text-sm);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.file-size {
  font-size: var(--text-xs);
  opacity: 0.75;
}

.file-dl {
  flex: none;
  padding: 4px 10px;
  border: 1px solid var(--border);
  border-radius: var(--radius-sm);
  background: var(--bg-surface);
  color: var(--accent);
  font-size: var(--text-xs);
  font-weight: 600;
  cursor: pointer;
}

.msg-row.mine .file-dl {
  border-color: transparent;
  background: var(--accent-contrast);
  color: var(--accent);
}

.file-dl:hover { filter: brightness(0.96); }

.msg-foot {
  display: flex;
  gap: 8px;
  margin-top: 2px;
  min-height: 14px;
  font-size: 10px;
  color: var(--text-tertiary);
}

.msg-actions {
  display: flex;
  gap: 2px;
  margin-top: 2px;
  opacity: 0;
  transition: opacity var(--dur-fast) var(--ease-standard);
}

.msg-row:hover .msg-actions {
  opacity: 1;
}

.msg-actions button {
  border: none;
  background: transparent;
  color: var(--text-tertiary);
  font-size: var(--text-xs);
  padding: 2px 6px;
  border-radius: var(--radius-xs);
}

.msg-actions button:hover {
  background: var(--bg-hover);
  color: var(--text-primary);
}

.msg-edit {
  width: min(560px, 100%);
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.msg-edit textarea {
  width: 100%;
  border: 1px solid var(--accent);
  border-radius: var(--radius-md);
  padding: 8px 10px;
  font-size: var(--text-md);
  font-family: inherit;
  background: var(--bg-surface);
  color: var(--text-primary);
  resize: vertical;
}

.edit-actions {
  display: flex;
  justify-content: flex-end;
  gap: 6px;
}

/* -------- composer -------- */
.composer {
  position: relative;
  flex: none;
  padding: 8px 16px 12px;
  background: var(--bg-surface);
  border-top: 1px solid var(--border-subtle);
}

.reply-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  margin-bottom: 6px;
  padding: 5px 10px;
  border-radius: var(--radius-sm);
  background: var(--bg-muted);
  font-size: var(--text-xs);
  color: var(--text-secondary);
}

.reply-bar-text {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.composer-box {
  display: flex;
  align-items: flex-end;
  gap: 8px;
  border: 1px solid var(--border);
  border-radius: var(--radius-lg);
  background: var(--bg-subtle);
  padding: 6px 8px 6px 10px;
}

.composer-box:focus-within {
  border-color: var(--accent);
  background: var(--bg-surface);
  box-shadow: 0 0 0 3px var(--accent-soft);
}

.composer-tools {
  display: flex;
  align-items: center;
  gap: 2px;
  padding-bottom: 3px;
}

.tool-btn {
  width: 28px;
  height: 28px;
  display: grid;
  place-items: center;
  border: none;
  border-radius: var(--radius-sm);
  background: transparent;
  color: var(--text-tertiary);
}

.tool-btn:hover,
.tool-btn.active {
  background: var(--bg-hover);
  color: var(--text-primary);
}

.uploading {
  font-size: var(--text-xs);
  color: var(--text-tertiary);
  margin-left: 4px;
}

.composer-input {
  flex: 1;
  min-width: 0;
  border: none;
  outline: none;
  background: transparent;
  resize: none;
  font-size: var(--text-md);
  font-family: inherit;
  line-height: 1.55;
  max-height: 140px;
  padding: 5px 0;
}

.send-btn {
  width: 32px;
  height: 32px;
  flex: none;
  display: grid;
  place-items: center;
  border: none;
  border-radius: var(--radius-md);
  background: var(--accent);
  color: var(--accent-contrast);
}

.send-btn:disabled {
  background: var(--bg-muted);
  color: var(--text-disabled);
  cursor: not-allowed;
}

.emoji-panel {
  position: absolute;
  left: 16px;
  bottom: 74px;
  z-index: 10;
  display: grid;
  grid-template-columns: repeat(8, 30px);
  gap: 2px;
  padding: 8px;
  background: var(--bg-surface);
  border: 1px solid var(--border);
  border-radius: var(--radius-md);
  box-shadow: var(--shadow-md);
}

.emoji {
  width: 30px;
  height: 30px;
  border: none;
  background: transparent;
  border-radius: var(--radius-sm);
  font-size: 17px;
}

.emoji:hover {
  background: var(--bg-hover);
}

.mention-panel {
  position: absolute;
  left: 16px;
  bottom: 74px;
  z-index: 11;
  width: 240px;
  max-height: 240px;
  overflow-y: auto;
  padding: 6px;
  background: var(--bg-surface);
  border: 1px solid var(--border);
  border-radius: var(--radius-md);
  box-shadow: var(--shadow-md);
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.mention-item {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 6px 8px;
  border: none;
  border-radius: var(--radius-sm);
  background: transparent;
  text-align: left;
  font-size: var(--text-sm);
}

.mention-item:hover {
  background: var(--bg-hover);
}

.hidden-input {
  display: none;
}

.info-danger-zone { flex: none; padding: 14px 16px; border-top: 1px solid var(--border); background: var(--bg-surface); }
.info-danger-zone .btn { width: 100%; }
.info-danger-zone p { margin: 8px 0 0; color: var(--text-tertiary); font-size: 10px; line-height: 1.6; }
.btn-danger { border-color: var(--danger); background: var(--danger-soft); color: var(--danger); }

/* -------- info panel -------- */
.info-panel {
  width: 300px;
  flex: none;
  display: flex;
  flex-direction: column;
  border-left: 1px solid var(--border-subtle);
  background: var(--bg-surface);
}

.info-head {
  height: 56px;
  flex: none;
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 0 12px 0 16px;
  border-bottom: 1px solid var(--border-subtle);
}

.info-title {
  font-size: var(--text-md);
  font-weight: 600;
}

.info-body {
  flex: 1;
  overflow-y: auto;
  padding: 16px;
  display: flex;
  flex-direction: column;
  gap: 18px;
}

.info-profile {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 6px;
  text-align: center;
}

.info-name {
  font-size: var(--text-md);
  font-weight: 650;
  margin-top: 4px;
}

.info-sub {
  font-size: var(--text-xs);
  color: var(--text-tertiary);
}

.info-block {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.info-label {
  font-size: var(--text-xs);
  font-weight: 600;
  color: var(--text-tertiary);
  letter-spacing: 0.03em;
}

.info-edit {
  display: flex;
  gap: 6px;
}

.info-edit input,
.info-search,
.search-input {
  flex: 1;
  min-width: 0;
  height: 30px;
  border: 1px solid var(--border);
  border-radius: var(--radius-sm);
  padding: 0 8px;
  background: var(--bg-surface);
  font-size: var(--text-sm);
  color: var(--text-primary);
}

.info-edit input:disabled {
  background: var(--bg-subtle);
  color: var(--text-secondary);
}

.member-list,
.add-list {
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.member-row {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 5px 4px;
  border-radius: var(--radius-sm);
  font-size: var(--text-sm);
}

.member-row:hover {
  background: var(--bg-hover);
}

.member-name {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.member-remove {
  width: 22px;
  height: 22px;
  display: grid;
  place-items: center;
  border: none;
  border-radius: var(--radius-xs);
  background: transparent;
  color: var(--text-tertiary);
}

.member-remove:hover {
  background: var(--danger-soft);
  color: var(--danger);
}

.faint {
  color: var(--text-tertiary);
}

.small {
  font-size: var(--text-xs);
}

.pad {
  padding: 8px 4px;
}

/* -------- modal -------- */
.modal-backdrop {
  position: fixed;
  inset: 0;
  z-index: 80;
  background: var(--bg-overlay);
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 24px;
}

.modal {
  width: min(460px, 100%);
  max-height: 86vh;
  display: flex;
  flex-direction: column;
  background: var(--bg-surface);
  border: 1px solid var(--border);
  border-radius: var(--radius-lg);
  box-shadow: var(--shadow-lg);
  animation: pop-in var(--dur-base) var(--ease-standard);
}

.modal-head {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 14px 18px;
  border-bottom: 1px solid var(--border-subtle);
}

.modal-head h2 {
  margin: 0;
  font-size: var(--text-lg);
  font-weight: 650;
}

.modal-body {
  padding: 16px 18px;
  display: flex;
  flex-direction: column;
  gap: 12px;
  overflow-y: auto;
}

.modal-foot {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
  padding: 12px 18px;
  border-top: 1px solid var(--border-subtle);
}

.mode-tabs {
  display: flex;
  gap: 4px;
}

.mode-tab {
  height: 30px;
  padding: 0 14px;
  border-radius: var(--radius-full);
  border: 1px solid var(--border);
  background: var(--bg-surface);
  color: var(--text-secondary);
  font-size: var(--text-sm);
}

.mode-tab.active {
  background: var(--accent-soft);
  border-color: transparent;
  color: var(--accent);
  font-weight: 600;
}

.field {
  display: flex;
  flex-direction: column;
  gap: 5px;
  font-size: var(--text-sm);
  color: var(--text-secondary);
}

.field input {
  border: 1px solid var(--border);
  border-radius: var(--radius-sm);
  padding: 7px 10px;
  font-size: var(--text-base);
  background: var(--bg-surface);
  color: var(--text-primary);
}

.picker-search {
  display: flex;
  align-items: center;
  gap: 6px;
  height: 32px;
  padding: 0 10px;
  border: 1px solid var(--border);
  border-radius: var(--radius-md);
  background: var(--bg-subtle);
  color: var(--text-tertiary);
}

.picker-search input {
  flex: 1;
  border: none;
  outline: none;
  background: transparent;
  font-size: var(--text-sm);
}

.picker-list {
  max-height: 240px;
  overflow-y: auto;
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.picker-row {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 7px 8px;
  border: 1px solid transparent;
  border-radius: var(--radius-md);
  background: transparent;
  text-align: left;
  font-size: var(--text-sm);
}

.picker-row:hover {
  background: var(--bg-hover);
}

.picker-row.picked {
  background: var(--accent-soft);
  border-color: var(--accent);
}

.picker-name {
  font-weight: 500;
}

.picker-check {
  margin-left: auto;
  color: var(--accent);
  display: grid;
  place-items: center;
  width: 16px;
}

.picked-summary {
  font-size: var(--text-sm);
  color: var(--text-secondary);
}

.img-preview {
  position: fixed;
  inset: 0;
  z-index: 90;
  background: rgba(5, 8, 12, 0.82);
  display: grid;
  place-items: center;
  padding: 32px;
  cursor: zoom-out;
}

.img-preview img {
  max-width: 92vw;
  max-height: 90vh;
  border-radius: var(--radius-md);
  box-shadow: var(--shadow-lg);
}

.chat-error-toast {
  position: fixed;
  left: 50%;
  bottom: 28px;
  transform: translateX(-50%);
  padding: 9px 16px;
  border-radius: var(--radius-full);
  background: var(--danger);
  color: #fff;
  font-size: var(--text-sm);
  box-shadow: var(--shadow-lg);
  z-index: 95;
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

@media (max-width: 1100px) {
  .conv-panel {
    width: 230px;
  }
  .msg-row {
    max-width: 86%;
  }
}
</style>
