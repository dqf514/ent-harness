import { defineStore } from 'pinia'

import { api, getApiBase, getToken } from '../api/client'
import { useSessionStore } from './session'

export interface ChatUser {
  id: string
  username: string
  display_name: string
  initials: string
  is_self?: boolean
  role?: string
  last_read_at?: string | null
}

export interface ChatAttachment {
  url: string
  name: string
  size: number
  mime: string
  type: 'image' | 'file'
  stored?: string
}

export interface ReplyPreview {
  id: string
  sender_name: string
  content: string
  content_type: string
  deleted: boolean
}

export interface ChatMessage {
  id: string
  conversation_id: string
  sender_id: string | null
  sender_name: string
  sender_initials: string
  content: string
  content_type: 'text' | 'image' | 'file' | 'system'
  reply_to_id: string | null
  reply: ReplyPreview | null
  mentions: string[]
  attachments: ChatAttachment[]
  edited_at: string | null
  deleted: boolean
  read_count: number
  created_at: string | null
}

export interface Conversation {
  id: string
  type: 'direct' | 'group'
  name: string
  description: string
  owner_id: string
  direct_key: string | null
  member_count: number
  my_role: string
  unread: number
  last_message_at: string | null
  last_message_preview: string
  last_message_sender?: string
  is_pinned?: boolean
  last_read_at: string | null
  members?: ChatUser[]
  created_at: string | null
}

interface ChatState {
  conversations: Conversation[]
  activeId: string
  active: Conversation | null
  messages: ChatMessage[]
  hasMore: boolean
  hasMoreAfter: boolean
  loadingMessages: boolean
  directory: ChatUser[]
  typing: Record<string, { name: string; at: number }>
  ws: WebSocket | null
  wsConnected: boolean
  wsRetry: number | null
  initialized: boolean
  meId: string
}

export const useChatStore = defineStore('chat', {
  state: (): ChatState => ({
    conversations: [],
    activeId: '',
    active: null,
    messages: [],
    hasMore: false,
    hasMoreAfter: false,
    loadingMessages: false,
    directory: [],
    typing: {},
    ws: null,
    wsConnected: false,
    wsRetry: null,
    initialized: false,
    meId: '',
  }),
  getters: {
    totalUnread: (state): number => state.conversations.reduce((sum, c) => sum + (c.unread || 0), 0),
    activeOther: (state): ChatUser | undefined => {
      if (!state.active || state.active.type !== 'direct') return undefined
      const me = state.active.members?.find((m) => m.is_self)
      return state.active.members?.find((m) => m.id !== me?.id)
    },
    typingInActive: (state): string => {
      const t = state.typing[state.activeId]
      if (!t) return ''
      if (Date.now() - t.at > 3500) return ''
      return t.name
    },
  },
  actions: {
    async init(): Promise<void> {
      this.meId = useSessionStore().actor?.user_id || ''
      if (this.initialized) {
        await this.loadConversations()
        return
      }
      this.initialized = true
      await Promise.all([this.loadDirectory(), this.loadConversations()])
      this.connectWs()
    },
    async loadDirectory(): Promise<void> {
      try {
        const res = await api<{ items: ChatUser[] }>('/chat/users')
        this.directory = res.items
      } catch {
        this.directory = []
      }
    },
    async loadConversations(q = ''): Promise<void> {
      try {
        const query = q.trim() ? `?q=${encodeURIComponent(q.trim())}` : ''
        const res = await api<{ items: Conversation[] }>(`/chat/conversations${query}`)
        this.conversations = res.items
        this.sortConversations()
      } catch {
        /* 静默：页面会展示空态 */
      }
    },
    async openConversation(id: string): Promise<void> {
      this.activeId = id
      this.messages = []
      this.hasMore = false
      this.hasMoreAfter = false
      this.loadingMessages = true
      try {
        const [detail, history] = await Promise.all([
          api<Conversation>(`/chat/conversations/${id}`),
          api<{ items: ChatMessage[]; has_more: boolean }>(`/chat/conversations/${id}/messages?limit=50`),
        ])
        this.active = detail
        this.messages = history.items
        this.hasMore = history.has_more
        this.recomputeReadCounts()
        await this.markRead()
      } catch {
        this.active = null
      } finally {
        this.loadingMessages = false
      }
    },
    async loadOlder(): Promise<void> {
      if (!this.activeId || !this.messages.length || !this.hasMore || this.loadingMessages) return
      this.loadingMessages = true
      try {
        const before = encodeURIComponent(this.messages[0].created_at || '')
        const res = await api<{ items: ChatMessage[]; has_more: boolean }>(
          `/chat/conversations/${this.activeId}/messages?limit=50&before=${before}`,
        )
        this.messages = [...res.items, ...this.messages]
        this.hasMore = res.has_more
        this.recomputeReadCounts()
      } finally {
        this.loadingMessages = false
      }
    },
    async loadAround(messageId: string): Promise<boolean> {
      if (!this.activeId || this.loadingMessages) return false
      const conversationId = this.activeId
      this.loadingMessages = true
      try {
        const context = await api<{ items: ChatMessage[]; has_more_before: boolean; has_more_after: boolean }>(`/chat/conversations/${conversationId}/messages/around/${messageId}`)
        if (this.activeId !== conversationId) return false
        this.messages = context.items
        this.hasMore = context.has_more_before
        this.hasMoreAfter = context.has_more_after
        this.recomputeReadCounts()
        return context.items.some(item => item.id === messageId)
      } catch {
        return false
      } finally {
        this.loadingMessages = false
      }
    },
    async jumpLatest(): Promise<void> {
      if (this.activeId) await this.openConversation(this.activeId)
    },
    async togglePin(conversation: Conversation): Promise<boolean> {
      const current = this.conversations.find(item => item.id === conversation.id) || conversation
      const result = await api<{ is_pinned: boolean }>(`/chat/conversations/${current.id}/pin`, { method: 'PUT', body: JSON.stringify({ pinned: !current.is_pinned }) })
      current.is_pinned = result.is_pinned
      if (this.active?.id === conversation.id) this.active.is_pinned = result.is_pinned
      this.sortConversations()
      return result.is_pinned
    },
    sortConversations(): void {
      this.conversations.sort((a, b) => {
        const pinned = Number(Boolean(b.is_pinned)) - Number(Boolean(a.is_pinned))
        if (pinned) return pinned
        const time = (value: string | null) => value ? new Date(value).getTime() || 0 : 0
        return time(b.last_message_at || b.created_at) - time(a.last_message_at || a.created_at)
      })
    },
    async markRead(): Promise<void> {
      if (!this.activeId) return
      const id = this.activeId
      try {
        await api(`/chat/conversations/${id}/read`, { method: 'POST' })
      } catch {
        return
      }
      const conv = this.conversations.find((c) => c.id === id)
      if (conv) conv.unread = 0
      if (this.active?.id === id) {
        const now = new Date().toISOString()
        this.active.last_read_at = now
        const me = this.active.members?.find((m) => m.is_self || m.id === this.meId)
        if (me) me.last_read_at = now
      }
    },
    async sendMessage(payload: {
      content?: string
      content_type?: string
      reply_to_id?: string | null
      mentions?: string[]
      attachments?: ChatAttachment[]
    }): Promise<ChatMessage | null> {
      if (!this.activeId) return null
      const cid = this.activeId
      const body = {
        content: payload.content || '',
        content_type: payload.content_type || 'text',
        reply_to_id: payload.reply_to_id || null,
        mentions: payload.mentions || [],
        attachments: payload.attachments || [],
      }
      const msg = await api<ChatMessage>(`/chat/conversations/${cid}/messages`, {
        method: 'POST',
        body: JSON.stringify(body),
      })
      if (this.activeId === cid) {
        this.upsertMessage(msg)
      }
      const conv = this.conversations.find((c) => c.id === cid)
      if (conv) {
        conv.last_message_at = msg.created_at
        conv.last_message_preview = previewOf(msg)
        conv.last_message_sender = msg.sender_name
      }
      this.bumpConversation(cid)
      return msg
    },
    bumpConversation(_id: string): void {
      this.sortConversations()
    },
    upsertMessage(msg: ChatMessage): void {
      const idx = this.messages.findIndex((m) => m.id === msg.id)
      if (idx >= 0) {
        this.messages.splice(idx, 1, { ...this.messages[idx], ...msg })
      } else {
        // 按时间有序插入
        const t = msg.created_at ? new Date(msg.created_at).getTime() : Date.now()
        let pos = this.messages.length
        for (let i = 0; i < this.messages.length; i += 1) {
          const cur = this.messages[i].created_at ? new Date(this.messages[i].created_at as string).getTime() : 0
          if (cur > t) {
            pos = i
            break
          }
        }
        this.messages.splice(pos, 0, msg)
      }
    },
    recomputeReadCounts(): void {
      const members = this.active?.members || []
      const toTime = (v: string | null | undefined): number => (v ? new Date(v).getTime() : 0)
      for (const msg of this.messages) {
        const created = toTime(msg.created_at)
        msg.read_count = members.filter(
          (m) => m.id !== msg.sender_id && toTime(m.last_read_at) >= created && created > 0,
        ).length
      }
    },
    async recallMessage(id: string): Promise<void> {
      await api(`/chat/messages/${id}`, { method: 'DELETE' })
      const msg = this.messages.find((m) => m.id === id)
      if (msg) {
        msg.deleted = true
        msg.content = ''
        await this.loadConversations()
      }
    },
    async editMessage(id: string, content: string): Promise<void> {
      const updated = await api<ChatMessage>(`/chat/messages/${id}`, {
        method: 'PATCH',
        body: JSON.stringify({ content }),
      })
      this.upsertMessage(updated)
      await this.loadConversations()
    },
    async uploadFile(file: File): Promise<ChatAttachment> {
      const form = new FormData()
      form.append('file', file)
      const response = await fetch(`${getApiBase()}/chat/upload`, {
        method: 'POST',
        headers: { Authorization: `Bearer ${getToken() || ''}` },
        body: form,
      })
      const data = await response.json().catch(() => ({}))
      if (!response.ok) {
        throw new Error(data.message || `上传失败（${response.status}）`)
      }
      return data as ChatAttachment
    },
    async notifyTyping(): Promise<void> {
      if (!this.activeId) return
      try {
        await api(`/chat/conversations/${this.activeId}/typing`, { method: 'POST' })
      } catch {
        /* ignore */
      }
    },
    async createDirect(userId: string): Promise<Conversation> {
      const conv = await api<Conversation>('/chat/conversations/direct', {
        method: 'POST',
        body: JSON.stringify({ user_id: userId }),
      })
      await this.loadConversations()
      await this.openConversation(conv.id)
      return conv
    },
    async createGroup(name: string, memberIds: string[], description = ''): Promise<Conversation> {
      const conv = await api<Conversation>('/chat/conversations/group', {
        method: 'POST',
        body: JSON.stringify({ name, description, member_ids: memberIds }),
      })
      await this.loadConversations()
      await this.openConversation(conv.id)
      return conv
    },
    async refreshActive(): Promise<void> {
      if (!this.activeId) return
      try {
        const detail = await api<Conversation>(`/chat/conversations/${this.activeId}`)
        this.active = detail
        this.recomputeReadCounts()
      } catch {
        /* ignore */
      }
    },
    async updateGroup(payload: { name?: string; description?: string }): Promise<void> {
      if (!this.activeId) return
      const detail = await api<Conversation>(`/chat/conversations/${this.activeId}`, {
        method: 'PATCH',
        body: JSON.stringify(payload),
      })
      this.active = detail
      const conv = this.conversations.find((c) => c.id === detail.id)
      if (conv) conv.name = detail.name
    },
    async addMembers(userIds: string[]): Promise<void> {
      if (!this.activeId) return
      const detail = await api<Conversation>(`/chat/conversations/${this.activeId}/members`, {
        method: 'POST',
        body: JSON.stringify({ user_ids: userIds }),
      })
      this.active = detail
      this.recomputeReadCounts()
    },
    async removeMember(userId: string): Promise<void> {
      if (!this.activeId) return
      const conversationId = this.activeId
      const detail = await api<Conversation | { left: boolean; conversation_id: string }>(`/chat/conversations/${conversationId}/members/${userId}`, {
        method: 'DELETE',
      })
      if ('left' in detail) {
        this.activeId = ''
        this.active = null
        this.messages = []
        await this.loadConversations()
        return
      }
      this.active = detail
      this.recomputeReadCounts()
    },
    async hideActiveConversation(): Promise<void> {
      if (!this.activeId) return
      const conversationId = this.activeId
      await api(`/chat/conversations/${conversationId}`, { method: 'DELETE' })
      this.activeId = ''
      this.active = null
      this.messages = []
      await this.loadConversations()
    },
    connectWs(): void {
      if (this.ws && (this.ws.readyState === WebSocket.OPEN || this.ws.readyState === WebSocket.CONNECTING)) return
      const token = getToken()
      if (!token) return
      const base = new URL(getApiBase(), window.location.href)
      base.protocol = base.protocol === 'https:' ? 'wss:' : 'ws:'
      base.pathname = `${base.pathname.replace(/\/$/, '')}/realtime`
      base.search = `token=${encodeURIComponent(token)}`
      const url = base.toString()
      try {
        const ws = new WebSocket(url)
        this.ws = ws
        ws.onopen = () => {
          this.wsConnected = true
        }
        ws.onmessage = (event) => {
          try {
            this.handleWsEvent(JSON.parse(event.data))
          } catch {
            /* ignore malformed */
          }
        }
        ws.onclose = () => {
          this.wsConnected = false
          this.ws = null
          if (getToken()) {
            if (this.wsRetry) window.clearTimeout(this.wsRetry)
            this.wsRetry = window.setTimeout(() => this.connectWs(), 3000)
          }
        }
        ws.onerror = () => {
          ws.close()
        }
      } catch {
        /* ignore */
      }
    },
    handleWsEvent(event: { type?: string; [key: string]: unknown }): void {
      const type = event.type
      if (type === 'chat.message') {
        const convId = String(event.conversation_id || '')
        const msg = event.message as ChatMessage
        if (!msg) return
        if (convId === this.activeId) {
          this.upsertMessage(msg)
          if (msg.sender_id !== this.meId) {
            void this.markRead()
          }
        }
        const conv = this.conversations.find((c) => c.id === convId)
        if (conv) {
          conv.last_message_at = msg.created_at
          conv.last_message_preview = previewOf(msg)
        conv.last_message_sender = msg.sender_name
          if (convId !== this.activeId && msg.sender_id !== this.meId) {
            conv.unread = (conv.unread || 0) + 1
          }
          this.bumpConversation(convId)
        } else {
          void this.loadConversations()
        }
      } else if (type === 'chat.read') {
        const convId = String(event.conversation_id || '')
        if (convId === this.activeId && this.active?.members) {
          const member = this.active.members.find((m) => m.id === event.user_id)
          if (member) member.last_read_at = String(event.last_read_at || '')
          this.recomputeReadCounts()
        }
      } else if (type === 'chat.message.updated') {
        const convId = String(event.conversation_id || '')
        const patch = event.message as Partial<ChatMessage>
        if (!patch?.id) return
        if (convId === this.activeId) {
          const idx = this.messages.findIndex((m) => m.id === patch.id)
          if (idx >= 0) {
            if (patch.content !== undefined && patch.created_at) {
              this.messages.splice(idx, 1, patch as ChatMessage)
            } else {
              this.messages.splice(idx, 1, { ...this.messages[idx], ...patch })
            }
          }
        }
        const conv = this.conversations.find((c) => c.id === convId)
        if (conv) void this.loadConversations()
      } else if (type === 'chat.typing') {
        const convId = String(event.conversation_id || '')
        if (convId === this.activeId) {
          this.typing = { ...this.typing, [convId]: { name: String(event.name || '对方'), at: Date.now() } }
        }
      } else if (type === 'chat.conversation') {
        void this.loadConversations()
        if (String(event.conversation_id || '') === this.activeId) {
          void this.refreshActive()
        }
      }
    },
  },
})

function previewOf(msg: ChatMessage): string {
  if (msg.deleted) return '[消息已撤回]'
  if (msg.content_type === 'image') return '[图片]'
  if (msg.content_type === 'file') return `[文件] ${msg.attachments?.[0]?.name || ''}`
  if (msg.content_type === 'system') return msg.content.slice(0, 120)
  return msg.content.replace(/\n/g, ' ').slice(0, 120)
}
