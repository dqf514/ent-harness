<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref } from 'vue'
import { api, getApiBase, getToken } from '../api/client'
import Icon from '../components/Icon.vue'
import MarkdownContent from '../components/MarkdownContent.vue'
import ResearchActivity from '../components/ResearchActivity.vue'
import { formatMessageTimestamp } from '../utils/datetime'
import { preferencesState } from '../stores/preferences'
import { refreshMobileBadges } from './state'

interface Conversation { id: string; title: string; model_id: string; preview: string; updated_at: string }
interface ChatAttachment { id: string; name: string; content_type: string; size: number; parse_status?: string; parse_message?: string; url?: string }
interface Message { id: string; conversation_id: string; role: 'user' | 'assistant'; content: string; status: string; attachments: ChatAttachment[]; activities: any[]; usage: Record<string, unknown>; error?: string; elapsed_seconds: number; created_at: string; updated_at: string }
interface ModelItem { id: string; model_id: string; display_name: string; capability: string; enabled: boolean }
interface Detail { conversation: Conversation; messages: Message[] }

const agentName = computed(() => preferencesState.value.agentName || '智能体')
const conversations = ref<Conversation[]>([]), activeId = ref(''), messages = ref<Message[]>([])
const models = ref<ModelItem[]>([]), modelId = ref(''), input = ref(''), starting = ref(false), error = ref('')
const historyOpen = ref(false), historyQuery = ref(''), pendingFiles = ref<ChatAttachment[]>([]), uploading = ref(false)
const listRef = ref<HTMLElement | null>(null), textareaRef = ref<HTMLTextAreaElement | null>(null), fileInput = ref<HTMLInputElement | null>(null)
let pollSequence = 0
const activeTitle = computed(() => conversations.value.find(item => item.id === activeId.value)?.title || '工作台')
const generating = computed(() => starting.value || messages.value.some(message => message.status === 'running'))
const availableModels = computed(() => models.value.filter(model => model.enabled && ['chat', 'agent'].includes(model.capability)))
const filteredHistory = computed(() => conversations.value.filter(item => !historyQuery.value.trim() || `${item.title} ${item.preview}`.toLowerCase().includes(historyQuery.value.trim().toLowerCase())))
const suggestions = [{ icon: 'users', title: '我们目前有几名员工？', text: '直接读取内部组织数据' }, { icon: 'chart', title: '分析本月经营情况', text: '现金、合同与回款重点' }, { icon: 'library', title: '查询公司制度', text: '优先检索知识库来源' }, { icon: 'edit', title: '帮我写一份工作周报', text: '先问清楚再起草' }]
function sleep(ms: number): Promise<void> { return new Promise(resolve => window.setTimeout(resolve, ms)) }
async function scrollBottom(): Promise<void> { await nextTick(); if (listRef.value) listRef.value.scrollTop = listRef.value.scrollHeight }
function resizeInput(): void { const el = textareaRef.value; if (el) { el.style.height = 'auto'; el.style.height = `${Math.min(120, el.scrollHeight)}px` } }
async function loadHistory(): Promise<void> { conversations.value = (await api<{ items: Conversation[] }>('/agent/conversations')).items }
async function openConversation(id: string): Promise<void> {
  const sequence = ++pollSequence
  activeId.value = id; error.value = ''; pendingFiles.value = []; historyOpen.value = false
  try {
    const detail = await api<Detail>(`/agent/conversations/${id}`)
    if (sequence !== pollSequence) return
    messages.value = detail.messages; await scrollBottom()
    if (detail.messages.some(message => message.status === 'running')) void pollConversation(id, sequence)
  } catch (exc) { error.value = exc instanceof Error ? exc.message : '会话加载失败' }
}
async function pollConversation(id: string, sequence: number): Promise<void> {
  while (sequence === pollSequence && activeId.value === id) {
    await sleep(700)
    try {
      const detail = await api<Detail>(`/agent/conversations/${id}`)
      messages.value = detail.messages; await scrollBottom()
      if (!detail.messages.some(message => message.status === 'running')) { await loadHistory(); break }
    } catch { break }
  }
}
async function newConversation(): Promise<void> {
  ++pollSequence; activeId.value = ''; messages.value = []; pendingFiles.value = []; input.value = ''; error.value = ''; historyOpen.value = false
  await nextTick(); textareaRef.value?.focus()
}
async function ensureConversation(): Promise<string> {
  if (activeId.value) return activeId.value
  const detail = await api<{ conversation: Conversation; messages: Message[] }>('/agent/conversations', { method: 'POST', body: JSON.stringify({ model_id: modelId.value }) })
  conversations.value = [detail.conversation, ...conversations.value]
  activeId.value = detail.conversation.id
  return activeId.value
}
async function send(): Promise<void> {
  const text = input.value.trim()
  if ((!text && !pendingFiles.value.length) || generating.value || uploading.value) return
  starting.value = true; error.value = ''
  try {
    const id = await ensureConversation()
    await api(`/agent/conversations/${id}/turns`, { method: 'POST', body: JSON.stringify({ message: text, goals: [], attachment_ids: pendingFiles.value.map(item => item.id), model_id: modelId.value }) })
    input.value = ''; pendingFiles.value = []; if (textareaRef.value) textareaRef.value.style.height = ''
    await openConversation(id)
  } catch (exc) { error.value = exc instanceof Error ? exc.message : '发送失败' } finally { starting.value = false }
}
async function stop(): Promise<void> {
  if (!activeId.value) return
  await api(`/agent/conversations/${activeId.value}/stop`, { method: 'POST' })
}
async function uploadFiles(event: Event): Promise<void> {
  const inputEl = event.target as HTMLInputElement
  const files = Array.from(inputEl.files || []).slice(0, 10)
  inputEl.value = ''; if (!files.length || uploading.value) return
  uploading.value = true; error.value = ''
  try {
    const id = await ensureConversation(), form = new FormData()
    files.forEach(file => form.append('files', file)); form.append('allow_external_model', 'false')
    const response = await fetch(`${getApiBase()}/agent/conversations/${id}/attachments`, { method: 'POST', headers: { Authorization: `Bearer ${getToken()}` }, body: form })
    const data = await response.json().catch(() => ({}))
    if (!response.ok) throw new Error(data.message || '附件上传失败')
    pendingFiles.value = [...pendingFiles.value, ...(data.items || [])]
  } catch (exc) { error.value = exc instanceof Error ? exc.message : '附件上传失败' } finally { uploading.value = false }
}
onMounted(async () => {
  try { models.value = (await api<{ items: ModelItem[] }>('/ai/models')).items } catch { /* 模型列表失败由发送错误提示 */ }
  try { await loadHistory(); if (conversations.value.length) await openConversation(conversations.value[0].id) } catch (exc) { error.value = exc instanceof Error ? exc.message : '历史会话加载失败' }
  refreshMobileBadges()
})
onBeforeUnmount(() => { ++pollSequence })
</script>

<template>
  <section class="mobile-workspace">
    <header class="mw-header"><button class="mw-icon-btn" title="历史会话" data-testid="mobile-ai-history" @click="historyOpen = true"><Icon name="panel-right" :size="20" /></button><div class="mw-title"><b>{{ activeTitle }}</b><small>{{ agentName }} · AI 工作台</small></div><button class="mw-icon-btn" title="新对话" data-testid="mobile-ai-new" @click="newConversation"><Icon name="plus" :size="22" /></button></header>

    <div ref="listRef" class="mw-messages" :class="{ empty: !messages.length }">
      <div v-if="!messages.length" class="mw-greeting"><span class="mw-logo"><Icon name="sparkles" :size="28" /></span><h2>今天想聊什么？</h2><p>可以询问公司数据、查制度、写材料，或上传文档。</p><div class="mw-suggestions"><button v-for="item in suggestions" :key="item.title" @click="input = item.title"><Icon :name="item.icon" :size="17" /><span><b>{{ item.title }}</b><small>{{ item.text }}</small></span></button></div></div>
      <template v-else>
        <article v-for="message in messages" :key="message.id" class="mw-message" :class="message.role">
          <span v-if="message.role === 'assistant'" class="mw-ai-avatar"><Icon name="sparkles" :size="15" /></span>
          <div class="mw-message-body"><div v-if="message.attachments.length" class="mw-attachments"><span v-for="file in message.attachments" :key="file.id"><Icon name="paperclip" :size="12" />{{ file.name }}</span></div><ResearchActivity v-if="message.role === 'assistant' && (message.status === 'running' || message.activities.length)" :activities="message.activities" :researching="message.status === 'running'" :elapsed="message.elapsed_seconds" /><div class="mw-bubble" :class="{ error: message.status === 'failed' }"><MarkdownContent v-if="message.content" :content="message.content" /><div v-else-if="message.status === 'running'" class="mw-thinking"><i /><i /><i /> 正在思考…</div></div></div>
        </article>
      </template>
    </div>
    <div v-if="error" class="mw-error">{{ error }}</div>

    <div class="mw-composer-area">
      <div v-if="pendingFiles.length" class="mw-pending-files"><span v-for="file in pendingFiles" :key="file.id">{{ file.name }}<button @click="pendingFiles = pendingFiles.filter(item => item.id !== file.id)">×</button></span></div>
      <div class="mw-composer">
        <div class="mw-composer-top"><textarea ref="textareaRef" v-model="input" rows="1" placeholder="发消息或问公司数据…" data-testid="mobile-ai-input" @input="resizeInput" /></div>
        <div class="mw-composer-tools"><button class="mw-tool" :disabled="generating || uploading" title="上传文件" @click="fileInput?.click()"><Icon name="paperclip" :size="20" /></button><span v-if="uploading" class="mw-uploading">上传中…</span><span class="mw-spacer" /><select v-model="modelId" class="mw-model" aria-label="模型" data-testid="mobile-ai-model"><option value="">自动</option><option v-for="model in availableModels" :key="model.id" :value="model.model_id">{{ model.display_name }}</option></select><button v-if="generating" class="mw-send stop" title="停止生成" data-testid="mobile-ai-stop" @click="stop"><Icon name="square" :size="14" /></button><button v-else class="mw-send" :disabled="(!input.trim() && !pendingFiles.length) || uploading" title="发送" data-testid="mobile-ai-send" @click="send"><Icon name="arrow-up" :size="19" :stroke-width="2.3" /></button></div>
      </div>
      <input ref="fileInput" type="file" multiple accept=".pdf,image/*,.txt,.md,.docx,.xlsx,.pptx" hidden @change="uploadFiles" />
    </div>

    <Transition name="fade"><div v-if="historyOpen" class="mw-drawer-backdrop" @mousedown.self="historyOpen = false"><aside class="mw-history-drawer"><header><b>历史对话</b><button class="mw-icon-btn" @click="historyOpen = false"><Icon name="x" :size="18" /></button></header><div class="mw-history-search"><Icon name="search" :size="15" /><input v-model="historyQuery" placeholder="搜索历史对话" /></div><button class="mw-history-new" @click="newConversation"><Icon name="plus" :size="16" />新建对话</button><div class="mw-history-list"><button v-for="item in filteredHistory" :key="item.id" :class="{ active: item.id === activeId }" @click="openConversation(item.id)"><b>{{ item.title }}</b><span>{{ item.preview || '开始对话' }}</span><small>{{ formatMessageTimestamp(item.updated_at) }}</small></button><p v-if="!filteredHistory.length" class="mw-no-history">没有匹配的历史对话</p></div></aside></div></Transition>
  </section>
</template>

<style scoped>
.mobile-workspace { display: flex; flex-direction: column; overflow: hidden; background: var(--bg-surface); }
.mw-header { display: flex; flex: none; align-items: center; justify-content: space-between; min-height: calc(56px + env(safe-area-inset-top, 0px)); padding: env(safe-area-inset-top, 0px) 10px 0; border-bottom: 1px solid var(--border-subtle); background: var(--bg-surface); }
.mw-icon-btn { display: grid; width: 40px; height: 40px; place-items: center; border: 0; border-radius: 50%; background: transparent; color: var(--text-primary); }
.mw-title { min-width: 0; text-align: center; }
.mw-title b { display: block; max-width: 230px; overflow: hidden; font-size: 15px; text-overflow: ellipsis; white-space: nowrap; }
.mw-title small { color: var(--text-tertiary); font-size: 10px; }
.mw-messages { flex: 1; min-height: 0; overflow-y: auto; padding: 18px 14px 20px; background: var(--bg-surface); overscroll-behavior: contain; }
.mw-messages.empty { display: flex; align-items: center; justify-content: center; padding: 20px; }
.mw-greeting { width: 100%; max-width: 380px; text-align: center; }
.mw-logo { display: grid; width: 56px; height: 56px; margin: 0 auto 14px; place-items: center; border-radius: 18px; background: var(--accent-soft); color: var(--accent); }
.mw-greeting h2 { margin: 0; font-size: 23px; letter-spacing: -.02em; }
.mw-greeting > p { margin: 8px 0 26px; color: var(--text-tertiary); font-size: 13px; }
.mw-suggestions { display: grid; grid-template-columns: 1fr 1fr; gap: 9px; text-align: left; }
.mw-suggestions button { display: flex; align-items: flex-start; gap: 8px; min-height: 86px; padding: 13px 11px; border: 1px solid var(--border-subtle); border-radius: 14px; background: var(--bg-subtle); color: var(--accent); text-align: left; }
.mw-suggestions button span { display: flex; flex-direction: column; gap: 6px; }
.mw-suggestions b { color: var(--text-primary); font-size: 12px; line-height: 1.4; }
.mw-suggestions small { color: var(--text-tertiary); font-size: 10px; line-height: 1.35; }
.mw-message { display: flex; align-items: flex-start; gap: 9px; max-width: 100%; margin-bottom: 18px; }
.mw-message.user { flex-direction: row-reverse; }
.mw-ai-avatar { display: grid; flex: none; width: 28px; height: 28px; place-items: center; border-radius: 50%; background: var(--accent-soft); color: var(--accent); }
.mw-message-body { min-width: 0; max-width: 82%; }
.mw-message.user .mw-message-body { display: flex; flex-direction: column; align-items: flex-end; }
.mw-bubble { padding: 3px 2px; color: var(--text-primary); font-size: 14px; line-height: 1.7; word-break: break-word; }
.mw-message.user .mw-bubble { padding: 10px 14px; border-radius: 18px 18px 4px 18px; background: var(--accent); color: var(--accent-contrast); font-size: 15px; }
.mw-message.user .mw-bubble :deep(.markdown-content),.mw-message.user .mw-bubble :deep(p) { color: var(--accent-contrast); }
.mw-bubble.error { color: var(--danger); }
.mw-attachments { display: flex; flex-direction: column; gap: 4px; margin-bottom: 6px; }
.mw-attachments span { display: inline-flex; align-items: center; gap: 4px; color: var(--text-tertiary); font-size: 10px; }
.mw-thinking { display: flex; align-items: center; gap: 4px; color: var(--text-tertiary); font-size: 12px; }
.mw-thinking i { width: 5px; height: 5px; border-radius: 50%; background: var(--accent); animation: pulse 1s infinite; }
.mw-thinking i:nth-child(2) { animation-delay: .2s; }.mw-thinking i:nth-child(3) { animation-delay: .4s; }
.mw-error { margin: 0 14px 6px; padding: 8px 10px; border-radius: 10px; background: var(--danger-soft); color: var(--danger); font-size: 11px; }
.mw-composer-area { flex: none; padding: 6px 10px 8px; background: var(--bg-surface); }
.mw-composer { padding: 10px 11px 8px; border: 1px solid var(--border-strong); border-radius: 22px; background: var(--bg-subtle); box-shadow: 0 4px 16px rgb(0 0 0 / 5%); }
.mw-composer-top textarea { display: block; width: 100%; min-height: 28px; max-height: 120px; resize: none; border: 0; outline: 0; background: transparent; color: var(--text-primary); font-size: 15px; line-height: 1.5; }
.mw-composer-tools { display: flex; align-items: center; gap: 8px; margin-top: 4px; }
.mw-tool { display: grid; width: 32px; height: 32px; place-items: center; border: 0; border-radius: 50%; background: transparent; color: var(--text-secondary); }
.mw-spacer { flex: 1; }
.mw-uploading { color: var(--text-tertiary); font-size: 10px; }
.mw-model { max-width: 118px; height: 30px; padding: 0 6px; border: 0; border-radius: 8px; background: var(--bg-muted); color: var(--text-secondary); font-size: 11px; }
.mw-send { display: grid; width: 32px; height: 32px; place-items: center; border: 0; border-radius: 50%; background: var(--accent); color: var(--accent-contrast); }
.mw-send:disabled { background: var(--bg-muted); color: var(--text-tertiary); }
.mw-send.stop { background: #ef4444; }
.mw-pending-files { display: flex; gap: 6px; overflow-x: auto; padding: 0 2px 6px; }
.mw-pending-files > span { flex: none; padding: 4px 7px; border-radius: 8px; background: var(--bg-muted); color: var(--text-secondary); font-size: 10px; }
.mw-pending-files button { margin-left: 4px; border: 0; background: transparent; color: var(--text-tertiary); }
.mw-drawer-backdrop { position: fixed; inset: 0; z-index: 120; background: rgb(0 0 0 / 32%); }
.mw-history-drawer { display: flex; width: min(320px, 84vw); height: 100%; flex-direction: column; padding-top: env(safe-area-inset-top, 0px); background: var(--bg-surface); box-shadow: var(--shadow-lg); }
.mw-history-drawer header { display: flex; align-items: center; justify-content: space-between; padding: 12px 14px 8px 18px; }
.mw-history-drawer header b { font-size: 17px; }
.mw-history-search { display: flex; align-items: center; gap: 7px; height: 36px; margin: 4px 14px 8px; padding: 0 10px; border-radius: 10px; background: var(--bg-subtle); color: var(--text-tertiary); }
.mw-history-search input { flex: 1; min-width: 0; border: 0; outline: 0; background: transparent; font-size: 13px; }
.mw-history-new { display: flex; align-items: center; gap: 7px; margin: 2px 14px 8px; padding: 10px; border: 1px solid var(--border); border-radius: 10px; background: transparent; color: var(--accent); font-size: 13px; }
.mw-history-list { flex: 1; overflow-y: auto; padding: 4px 8px 20px; }
.mw-history-list button { display: flex; flex-direction: column; gap: 4px; width: 100%; padding: 11px; border: 0; border-radius: 10px; background: transparent; text-align: left; }
.mw-history-list button.active,.mw-history-list button:hover { background: var(--accent-soft); }
.mw-history-list b { overflow: hidden; font-size: 13px; text-overflow: ellipsis; white-space: nowrap; }
.mw-history-list span { overflow: hidden; color: var(--text-tertiary); font-size: 11px; text-overflow: ellipsis; white-space: nowrap; }
.mw-history-list small { color: var(--text-tertiary); font-size: 9px; }
.mw-no-history { padding: 30px; color: var(--text-tertiary); font-size: 12px; text-align: center; }
@keyframes pulse { 50% { opacity: .3; } }
</style>
