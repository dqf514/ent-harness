<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'

import { api, ApiError } from '../api/client'
import AiMessageActions from '../components/AiMessageActions.vue'
import Icon from '../components/Icon.vue'
import MarkdownContent from '../components/MarkdownContent.vue'
import { preferencesState } from '../stores/preferences'

const props = withDefaults(defineProps<{ contextText?: string; contextKey?: string; contextLabel?: string }>(), { contextText: '', contextKey: '', contextLabel: '工作台' })
defineEmits<{ (e: 'close'): void }>()

interface Message {
  id?: string
  role: 'user' | 'assistant'
  text: string
  status?: string
  usage?: Record<string, unknown>
  createdAt?: string
  feedback?: number
}
interface ConversationMessage {
  id: string
  role: 'user' | 'assistant'
  content: string
  status: string
  usage: Record<string, unknown>
  feedback: number
  updated_at: string
}
interface ConversationDetail {
  conversation: { id: string }
  messages: ConversationMessage[]
}

const agentName = computed(() => preferencesState.value.agentName || '智能体')
const welcome = computed<Message>(() => ({
  role: 'assistant',
  text: `你好，我是${agentName.value}。可以查询待办与流程进度、检索知识库、查看客户与单据；写操作会先生成审批单，由你确认。`,
  createdAt: new Date().toISOString(),
}))
const messages = ref<Message[]>([welcome.value])
const suggestions = ['汇总今天的待办', '查一下客户「远山科技」的回款', '帮我起草一份采购申请']
const mailSuggestions = ['总结当前邮件并提取待办', '起草专业回复', '整理本账号未读邮件']
const approvals = ref<Array<{ id: string; title: string; tool_name: string; arguments: Record<string, unknown>; status: string; error: string }>>([]), approvalBusy = ref('')
const pendingApprovals = computed(() => approvals.value.filter(item => item.status === 'pending'))
const failedApprovals = computed(() => approvals.value.filter(item => item.status === 'failed').slice(0, 3))
const handledContext = ref('')
const input = ref(''), thinking = ref(false), conversationId = ref(''), listRef = ref<HTMLElement | null>(null)
let pollSequence = 0

function mapMessage(message: ConversationMessage): Message {
  return { id: message.id, role: message.role, text: message.content, status: message.status, usage: message.usage, createdAt: message.updated_at, feedback: message.feedback }
}
async function scrollToBottom(): Promise<void> {
  await nextTick()
  if (listRef.value) listRef.value.scrollTop = listRef.value.scrollHeight
}
function sleep(ms: number): Promise<void> { return new Promise(resolve => window.setTimeout(resolve, ms)) }
async function loadApprovals(): Promise<void> {
  if (!conversationId.value) { approvals.value = []; return }
  try {
    const result = await api<{ items: typeof approvals.value }>(`/agent/approvals?conversation_id=${conversationId.value}`)
    approvals.value = result.items
  } catch { approvals.value = [] }
}
async function pollConversation(sequence: number): Promise<void> {
  try {
    while (sequence === pollSequence) {
      const detail = await api<ConversationDetail>(`/agent/conversations/${conversationId.value}`)
      messages.value = detail.messages.length ? detail.messages.map(mapMessage) : [welcome.value]
      void scrollToBottom()
      if (!detail.messages.some(message => message.status === 'running')) { await loadApprovals(); break }
      await sleep(700)
    }
  } catch (exc) {
    if (sequence === pollSequence) messages.value.push({ role: 'assistant', text: exc instanceof ApiError ? exc.message : '会话进度读取失败', createdAt: new Date().toISOString() })
  } finally {
    if (sequence === pollSequence) thinking.value = false
  }
}
async function ensureConversation(): Promise<void> {
  if (conversationId.value) return
  const detail = await api<ConversationDetail>('/agent/conversations', { method: 'POST', body: JSON.stringify({}) })
  conversationId.value = detail.conversation.id
  messages.value = [welcome.value]
}
function send(text?: string): void {
  const content = (text ?? input.value).trim()
  if (!content || thinking.value) return
  thinking.value = true
  input.value = ''
  const sequence = ++pollSequence
  void (async () => {
    try {
      await ensureConversation()
      await api(`/agent/conversations/${conversationId.value}/turns`, { method: 'POST', body: JSON.stringify({ message: content, goals: [] }) })
      await pollConversation(sequence)
    } catch (exc) {
      thinking.value = false
      messages.value.push({ role: 'assistant', text: exc instanceof ApiError || exc instanceof Error ? exc.message : 'AI 助手调用失败', createdAt: new Date().toISOString() })
    }
  })()
}
async function rateMessage(message: Message, rating: number): Promise<void> {
  if (!message.id) { message.feedback = rating; return }
  const result = await api<{ feedback: number }>(`/agent/messages/${message.id}/feedback`, { method: 'POST', body: JSON.stringify({ rating }) })
  message.feedback = result.feedback
}
async function decideApproval(item: (typeof approvals.value)[number], approve: boolean): Promise<void> {
  if (approvalBusy.value) return
  approvalBusy.value = item.id
  try {
    await api(`/agent/approvals/${item.id}/decide`, { method: 'POST', body: JSON.stringify({ approve }) })
    approvals.value = approvals.value.filter(approval => approval.id !== item.id)
    messages.value.push({ role: 'assistant', text: approve ? `已执行：${item.title}` : `已拒绝：${item.title}`, createdAt: new Date().toISOString() })
  } catch (exc) {
    messages.value.push({ role: 'assistant', text: exc instanceof ApiError || exc instanceof Error ? exc.message : '操作确认失败', createdAt: new Date().toISOString() })
  } finally { approvalBusy.value = '' }
}
async function retryApproval(item: (typeof approvals.value)[number]): Promise<void> {
  if (approvalBusy.value) return
  approvalBusy.value = item.id
  try {
    const result = await api<{ status: string; error: string }>(`/agent/approvals/${item.id}/retry`, { method: 'POST' })
    approvals.value = approvals.value.filter(approval => approval.id !== item.id)
    messages.value.push({ role: 'assistant', text: result.status === 'approved' ? `重试成功：${item.title}` : `重试仍失败：${result.error}`, createdAt: new Date().toISOString() })
  } catch (exc) {
    messages.value.push({ role: 'assistant', text: exc instanceof ApiError || exc instanceof Error ? exc.message : '重试失败', createdAt: new Date().toISOString() })
  } finally { approvalBusy.value = '' }
}
onMounted(async () => {
  try {
    const result = await api<{ items: Array<{ id: string }> }>('/agent/conversations')
    if (result.items.length) {
      conversationId.value = result.items[0].id
      const detail = await api<ConversationDetail>(`/agent/conversations/${conversationId.value}`)
      messages.value = detail.messages.length ? detail.messages.map(mapMessage) : [welcome.value]
      if (detail.messages.some(message => message.status === 'running')) {
        thinking.value = true
        void pollConversation(++pollSequence)
      }
    } else await ensureConversation()
    void scrollToBottom()
    await loadApprovals()
    if (props.contextKey && props.contextText && handledContext.value !== props.contextKey) {
      handledContext.value = props.contextKey
      send(props.contextText)
    }
  } catch { /* 会话服务不可用时仍保留欢迎与输入区 */ }
})
watch(() => props.contextKey, key => {
  if (key && props.contextText && handledContext.value !== key) {
    handledContext.value = key
    send(props.contextText)
  }
})
onBeforeUnmount(() => { ++pollSequence })
</script>

<template>
  <aside class="agent">
    <div class="agent-head">
      <div class="agent-title">
        <span class="agent-mark"><Icon name="sparkles" :size="14" :stroke-width="2" /></span>
        <span>{{ agentName }}</span>
      </div>
      <button class="agent-close" title="收起" @click="$emit('close')">
        <Icon name="x" :size="16" />
      </button>
    </div>

    <div class="agent-context">
      <span class="chip chip-accent">当前上下文 · {{ props.contextLabel }}</span>
      <span class="agent-context-hint">{{ props.contextLabel === '邮件' ? '只处理当前账号邮件；发送和规则变更需确认' : '即将自动带入当前客户 / 单据' }}</span>
    </div>

    <div ref="listRef" class="agent-messages">
      <div v-for="(message, index) in messages" v-show="message.text" :key="index" class="msg" :class="message.role">
        <div class="msg-bubble"><MarkdownContent :content="message.text" /></div>
        <AiMessageActions v-if="message.role === 'assistant' && message.text && !(thinking && index === messages.length - 1)" :content="message.text" :usage="message.usage" :created-at="message.createdAt" :rating="message.feedback" compact @rate="rateMessage(message, $event)" />
      </div>
      <div v-if="thinking" class="msg assistant">
        <div class="msg-bubble typing"><span /><span /><span /></div>
      </div>

      <div v-if="messages.length === 1" class="suggestions">
        <button v-for="item in (props.contextLabel === '邮件' ? mailSuggestions : suggestions)" :key="item" class="suggestion" @click="send(item)">
          {{ item }}
        </button>
      </div>
    </div>

    <div v-if="pendingApprovals.length || failedApprovals.length" class="agent-approvals"><div v-for="item in pendingApprovals" :key="item.id"><b>{{ item.title }}</b><pre>{{ JSON.stringify(item.arguments, null, 2) }}</pre><span><button class="btn btn-sm" :disabled="approvalBusy === item.id" @click="decideApproval(item, false)">拒绝</button><button class="btn btn-primary btn-sm" :disabled="approvalBusy === item.id" @click="decideApproval(item, true)">允许执行</button></span></div><div v-for="item in failedApprovals" :key="item.id" class="approval-failed"><b>{{ item.title }} · 执行失败</b><p>{{ item.error }}</p><span><button class="btn btn-sm" :disabled="approvalBusy === item.id" @click="retryApproval(item)">重试执行</button></span></div></div>
    <div class="agent-composer">
      <input
        v-model="input"
        class="agent-input"
        placeholder="问问 AI，或让它帮你处理…"
        @keydown.enter.prevent="send()"
      />
      <button class="agent-send" :disabled="!input.trim() || thinking" title="发送" @click="send()">
        <Icon name="arrow-up" :size="16" :stroke-width="2.2" />
      </button>
    </div>
    <div class="agent-foot">写操作将生成审批单 · 每次调用计入个人额度</div>
  </aside>
</template>

<style scoped>
.agent {
  width: var(--agent-w);
  flex: none;
  display: flex;
  flex-direction: column;
  background: var(--bg-surface);
  border-left: 1px solid var(--border);
  min-height: 0;
}

.agent-head {
  height: var(--topbar-h);
  flex: none;
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 0 var(--space-3) 0 var(--space-4);
  border-bottom: 1px solid var(--border-subtle);
}

.agent-title {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: var(--text-md);
  font-weight: 600;
}

.agent-mark {
  width: 24px;
  height: 24px;
  display: grid;
  place-items: center;
  border-radius: var(--radius-sm);
  background: var(--accent-soft);
  color: var(--accent);
}

.agent-close {
  width: 28px;
  height: 28px;
  display: grid;
  place-items: center;
  border: none;
  border-radius: var(--radius-sm);
  background: transparent;
  color: var(--text-tertiary);
}

.agent-close:hover {
  background: var(--bg-hover);
  color: var(--text-primary);
}

.agent-context {
  flex: none;
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 10px var(--space-4);
  border-bottom: 1px solid var(--border-subtle);
}

.agent-context-hint {
  font-size: var(--text-xs);
  color: var(--text-tertiary);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.agent-messages {
  flex: 1;
  overflow-y: auto;
  padding: var(--space-4);
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.msg {
  display: flex;
}

.msg.assistant { flex-direction: column; align-items: flex-start; }

.msg.user {
  justify-content: flex-end;
}

.msg-bubble {
  max-width: 88%;
  padding: 9px 12px;
  border-radius: var(--radius-lg);
  background: var(--bg-subtle);
  border: 1px solid var(--border-subtle);
  color: var(--text-primary);
  font-size: var(--text-base);
  line-height: var(--leading-relaxed);
  white-space: pre-wrap;
}

.msg.user .msg-bubble {
  background: var(--accent);
  border-color: var(--accent);
  color: var(--accent-contrast);
}

.typing {
  display: inline-flex;
  gap: 4px;
  align-items: center;
  height: 32px;
}

.typing span {
  width: 5px;
  height: 5px;
  border-radius: 50%;
  background: var(--text-tertiary);
  animation: blink 1.2s infinite ease-in-out;
}

.typing span:nth-child(2) {
  animation-delay: 0.15s;
}

.typing span:nth-child(3) {
  animation-delay: 0.3s;
}

.suggestions {
  display: flex;
  flex-direction: column;
  gap: 6px;
  margin-top: 4px;
}

.suggestion {
  text-align: left;
  padding: 9px 12px;
  border-radius: var(--radius-md);
  border: 1px solid var(--border);
  background: var(--bg-surface);
  color: var(--text-secondary);
  font-size: var(--text-sm);
  transition: border-color var(--dur-fast) var(--ease-standard), color var(--dur-fast) var(--ease-standard);
}

.suggestion:hover {
  border-color: var(--accent);
  color: var(--accent);
}

.agent-approvals { flex: none; max-height: 230px; overflow-y: auto; padding: 8px; border-top: 1px solid var(--border); background: var(--warning-soft); }
.agent-approvals > div { margin-bottom: 7px; padding: 9px; border: 1px solid var(--border); border-radius: var(--radius-md); background: var(--bg-surface); }
.agent-approvals b { font-size: 11px; }
.agent-approvals pre { max-height: 90px; overflow: auto; margin: 7px 0; color: var(--text-tertiary); font: 9px/1.5 var(--font-mono); white-space: pre-wrap; }
.agent-approvals span { display: flex; justify-content: flex-end; gap: 6px; }
.agent-approvals .approval-failed { border-color: var(--danger); background: var(--danger-soft); }
.approval-failed p { color: var(--danger); font-size: 9px; line-height: 1.5; word-break: break-word; }
.agent-composer {
  flex: none;
  display: flex;
  align-items: center;
  gap: 8px;
  margin: 0 var(--space-3);
  padding: 6px 6px 6px 12px;
  border: 1px solid var(--border);
  border-radius: var(--radius-lg);
  background: var(--bg-subtle);
}

.agent-composer:focus-within {
  border-color: var(--accent);
  background: var(--bg-surface);
  box-shadow: 0 0 0 3px var(--accent-soft);
}

.agent-input {
  flex: 1;
  min-width: 0;
  border: none;
  outline: none;
  background: transparent;
  font-size: var(--text-base);
}

.agent-send {
  width: 30px;
  height: 30px;
  display: grid;
  place-items: center;
  border: none;
  border-radius: var(--radius-md);
  background: var(--accent);
  color: var(--accent-contrast);
}

.agent-send:disabled {
  background: var(--bg-muted);
  color: var(--text-disabled);
  cursor: not-allowed;
}

.agent-foot {
  flex: none;
  padding: 8px var(--space-4) 12px;
  font-size: var(--text-xs);
  color: var(--text-tertiary);
  text-align: center;
}

@keyframes blink {
  0%,
  80%,
  100% {
    opacity: 0.3;
  }
  40% {
    opacity: 1;
  }
}
</style>
