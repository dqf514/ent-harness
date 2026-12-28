<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import { api, ApiError, getApiBase, getToken } from '../api/client'
import AiMessageActions from '../components/AiMessageActions.vue'
import ConfirmDialog from '../components/ConfirmDialog.vue'
import FilePreviewDialog from '../components/FilePreviewDialog.vue'
import Icon from '../components/Icon.vue'
import MarkdownContent from '../components/MarkdownContent.vue'
import ResearchActivity from '../components/ResearchActivity.vue'
import { buildResearchReport } from '../components/researchReport'
import { formatMessageTimestamp, today } from '../utils/datetime'
import { setOperationStatus } from '../stores/status'
import { preferencesState } from '../stores/preferences'

interface ModelItem { id: string; model_id: string; display_name: string; capability: string; provider: string; context_window: number; is_default: boolean; enabled: boolean; supports_vision?: boolean }
interface Conversation { id: string; title: string; model_id: string; preview: string; session_link_id: string | null; grants?: string[]; created_at: string; updated_at: string }
interface ApprovalItem { id: string; tool_name: string; title: string; summary: string; arguments: Record<string, unknown>; status: string; result?: Record<string, unknown>; error: string; created_at: string }
type WorkGoal = 'management' | 'sales' | 'knowledge' | 'web'
interface AttachmentItem { id: string; name: string; content_type: string; size: number; parse_status: string; parse_message: string; url?: string; source?: string }
interface Activity { id: string; type: 'thought' | 'tool' | 'web' | 'skill' | 'file'; title: string; detail: string; status: string; createdAt: number; rawInput?: unknown }
interface Message { id: string; conversation_id: string; role: 'user' | 'assistant'; content: string; status: string; goals: WorkGoal[]; attachments: AttachmentItem[]; activities: Activity[]; usage: Record<string, unknown>; feedback: number; elapsed_seconds: number; error: string; created_at: string; updated_at: string }
interface ConversationDetail { conversation: Conversation; messages: Message[]; artifacts?: ArtifactItem[] }
interface ArtifactItem { id: string; conversation_id: string; message_id: string | null; name: string; location: string; source_name: string; content_type: string; size: number; created_at: string; url: string }

const goalOptions: Array<{ id: WorkGoal; label: string; description: string; icon: string }> = [
  { id: 'management', label: '经营分析', description: '经营质量、现金回收与风险', icon: 'chart' },
  { id: 'sales', label: '销售研究', description: '合同执行、开票与逾期应收', icon: 'briefcase' },
  { id: 'knowledge', label: '知识研究', description: '检索制度并形成有依据的回答', icon: 'library' },
  { id: 'web', label: '联网研究', description: '网页获取、公开资料与来源引用', icon: 'search' },
]

const models = ref<ModelItem[]>([]), modelId = ref(''), currentModelName = ref('智能体')
const route = useRoute(), router = useRouter()
const agentName = computed(() => preferencesState.value.agentName || '智能体')
const conversations = ref<Conversation[]>([]), activeConversationId = ref(''), messages = ref<Message[]>([])
const historyOpen = ref(true), initialLoading = ref(true), selectedGoals = ref<WorkGoal[]>([])
const input = ref(''), starting = ref(false), stopping = ref(false), error = ref(''), listRef = ref<HTMLElement | null>(null)
const pendingAttachments = ref<AttachmentItem[]>([]), uploadInput = ref<HTMLInputElement | null>(null), uploading = ref(false), allowExternalModel = ref(false)
const filePreview = ref<{ url: string; name: string } | null>(null)
const agentStatus = ref({ web_fetch_enabled: false, web_search_enabled: false, web_search_provider: 'public-fallback', model_egress: 'local' })
const kbs = ref<Array<{ id: string; name: string }>>([]), selectedKb = ref(''), savingKnowledge = ref(false), savedMessageId = ref('')
const reportOpen = ref(false), reportUrl = ref('')
const conversationEditorOpen = ref(false), conversationTitle = ref(''), confirmDelete = ref(false), deleting = ref(false)
const artifacts = ref<ArtifactItem[]>([]), artifactBrowserOpen = ref(false), selectedArtifact = ref<ArtifactItem | null>(null), confirmArtifactDelete = ref(false), savedArtifactPaths = ref<Record<string, string>>({}), reportArtifactIds = ref<Record<string, string>>({})
const grantEditorOpen = ref(false), grantDraft = ref<string[]>([]), approvals = ref<ApprovalItem[]>([]), approvalBusy = ref('')
const grantModules = [{ id: 'profile', label: '个人资料' }, { id: 'crm', label: '客户与任务' }, { id: 'sales', label: '销售合同' }, { id: 'finance', label: '财务' }, { id: 'people', label: '员工档案' }, { id: 'inventory', label: '库存' }, { id: 'kb', label: '知识库' }, { id: 'datatable', label: '数据表' }, { id: 'workflow', label: '流程' }, { id: 'meeting', label: '会议' }, { id: 'chat', label: '聊天' }, { id: 'mail', label: '邮件' }, { id: 'iam', label: '组织权限' }, { id: 'ai', label: 'AI 配置' }, { id: 'agent', label: '个人记忆' }]
let pollSequence = 0

const generating = computed(() => starting.value || messages.value.some(message => message.status === 'running'))
const availableModels = computed(() => models.value.filter(model => model.enabled && ['chat', 'agent'].includes(model.capability)))
const messageStats = computed(() => {
  const assistants = messages.value.filter(message => message.role === 'assistant')
  const steps = assistants.reduce((sum, message) => sum + message.activities.length, 0)
  const totalTokens = assistants.reduce((sum, message) => sum + Number(message.usage.total_tokens || message.usage.used || 0), 0)
  const latest = [...assistants].reverse().find(message => Object.keys(message.usage || {}).length)
  const used = Number(latest?.usage.used || 0), size = Number(latest?.usage.size || 0)
  const contextPercent = size > 0 ? Math.min(100, Math.max(0, Math.round(used / size * 100))) : 0
  const elapsed = Number(latest?.elapsed_seconds || 0), completion = Number(latest?.usage.completion_tokens || 0)
  const speed = elapsed > 0 && completion > 0 ? Math.round(completion / elapsed) : null
  let cacheHit: number | null = null
  if (latest?.usage.cache_hit_rate !== undefined) cacheHit = Math.round(Number(latest.usage.cache_hit_rate) * 100)
  else if (Number(latest?.usage.prompt_tokens || 0) > 0 && latest?.usage.cached_tokens !== undefined) cacheHit = Math.round(Number(latest.usage.cached_tokens) / Number(latest.usage.prompt_tokens) * 100)
  return { rounds: assistants.length, steps, totalTokens, contextPercent, speed, cacheHit, elapsed }
})
function formatTokenCount(value: number): string {
  if (value >= 1_000_000) return `${(value / 1_000_000).toFixed(1)}M`
  if (value >= 1000) return `${(value / 1000).toFixed(1)}K`
  return String(Math.round(value))
}
const pendingApprovals = computed(() => approvals.value.filter(item => item.status === 'pending'))
const failedApprovals = computed(() => approvals.value.filter(item => item.status === 'failed').slice(0, 5))
watch(generating, running => setOperationStatus(running ? '智能体 正在理解、调用工具并保存进度…' : `当前会话 ${messages.value.length} 条消息 · 进度已持久保存`, running ? 'working' : 'success', running ? 0 : 4500))
watch(() => pendingAttachments.value.length, count => { if (count) setOperationStatus(`已准备 ${count} 个附件 · 发送后由当前模型处理`, 'info') })
watch(availableModels, items => { if (modelId.value && !items.some(model => model.model_id === modelId.value)) modelId.value = '' })
watch(() => messages.value.length, count => { if (!generating.value && count) setOperationStatus(`当前会话 ${count} 条消息 · 切换页面不会丢失`, 'info') })
const selectedGoalOptions = computed(() => goalOptions.filter(goal => selectedGoals.value.includes(goal.id)))
const composerPlaceholder = computed(() => selectedGoals.value.length
  ? `描述任务，将按「${selectedGoalOptions.value.map(goal => goal.label).join('、')}」开始工作…`
  : '询问 WorkSpace 内部数据，或输入任何消息…')

function sleep(ms: number): Promise<void> { return new Promise(resolve => window.setTimeout(resolve, ms)) }
async function scrollToBottom(): Promise<void> { await nextTick(); if (listRef.value) listRef.value.scrollTop = listRef.value.scrollHeight }
function showError(exc: unknown, fallback: string): void { error.value = exc instanceof ApiError || exc instanceof Error ? exc.message : fallback }
function toggleGoal(goal: WorkGoal): void {
  selectedGoals.value = selectedGoals.value.includes(goal) ? selectedGoals.value.filter(item => item !== goal) : [...selectedGoals.value, goal]
  error.value = ''
}
function usePrompt(text: string, goal?: WorkGoal): void { input.value = text; selectedGoals.value = goal ? [goal] : [] }
async function loadConversationList(): Promise<void> {
  const result = await api<{ items: Conversation[] }>('/agent/conversations')
  conversations.value = result.items
}
async function pollConversation(id: string, sequence: number): Promise<void> {
  try {
    while (sequence === pollSequence && activeConversationId.value === id) {
      const detail = await api<ConversationDetail>(`/agent/conversations/${id}`)
      messages.value = detail.messages
      artifacts.value = detail.artifacts || []
      if (!detail.messages.some(message => message.status === 'running')) await loadApprovals()
      await scrollToBottom()
      if (!detail.messages.some(message => message.status === 'running')) {
        await loadConversationList()
        break
      }
      await sleep(700)
    }
  } catch (exc) {
    if (sequence === pollSequence) showError(exc, '会话进度刷新失败')
  }
}
async function openConversation(id: string): Promise<void> {
  const sequence = ++pollSequence
  activeConversationId.value = id
  pendingAttachments.value = []
  error.value = ''
  try {
    const detail = await api<ConversationDetail>(`/agent/conversations/${id}`)
    messages.value = detail.messages
    artifacts.value = detail.artifacts || []
    void loadApprovals()
    await scrollToBottom()
    if (detail.messages.some(message => message.status === 'running')) void pollConversation(id, sequence)
  } catch (exc) { showError(exc, '会话加载失败') }
}
async function createConversation(): Promise<void> {
  ++pollSequence
  try {
    const detail = await api<ConversationDetail>('/agent/conversations', { method: 'POST', body: JSON.stringify({ model_id: modelId.value }) })
    conversations.value = [detail.conversation, ...conversations.value]
    activeConversationId.value = detail.conversation.id
    messages.value = []
    artifacts.value = []
    pendingAttachments.value = []
    input.value = ''
    selectedGoals.value = []
    savedMessageId.value = ''
    error.value = ''
  } catch (exc) { showError(exc, '新建会话失败') }
}
async function loadApprovals(): Promise<void> {
  if (!activeConversationId.value) { approvals.value = []; return }
  try {
    const result = await api<{ items: ApprovalItem[] }>(`/agent/approvals?conversation_id=${activeConversationId.value}`)
    approvals.value = result.items
  } catch { approvals.value = [] }
}
function openGrantEditor(): void {
  const current = conversations.value.find(item => item.id === activeConversationId.value)
  if (!current) return
  grantDraft.value = [...(current.grants || [])]
  grantEditorOpen.value = true
}
function toggleGrant(module: string, operation: 'create' | 'update'): void {
  const key = `${module}:${operation}`
  grantDraft.value = grantDraft.value.includes(key) ? grantDraft.value.filter(item => item !== key) : [...grantDraft.value, key]
}
function selectAllGrants(): void { grantDraft.value = grantModules.flatMap(module => [`${module.id}:create`, `${module.id}:update`]) }
function clearAllGrants(): void { grantDraft.value = [] }
async function saveGrants(): Promise<void> {
  if (!activeConversationId.value) return
  try {
    const updated = await api<Conversation>(`/agent/conversations/${activeConversationId.value}/grants`, { method: 'PUT', body: JSON.stringify({ grants: grantDraft.value }) })
    const current = conversations.value.find(item => item.id === updated.id)
    if (current) current.grants = updated.grants
    grantEditorOpen.value = false
    setOperationStatus(`本次会话已允许 ${updated.grants?.length || 0} 项中低风险操作；高风险和删除仍需逐条确认`, 'success', 6000)
  } catch (exc) { showError(exc, '会话授权保存失败') }
}
async function decideApproval(item: ApprovalItem, approve: boolean): Promise<void> {
  if (approvalBusy.value) return
  approvalBusy.value = item.id
  try {
    const result = await api<ApprovalItem>(`/agent/approvals/${item.id}/decide`, { method: 'POST', body: JSON.stringify({ approve }) })
    approvals.value = approvals.value.filter(approval => approval.id !== item.id)
    if (result.status === 'approved') setOperationStatus(`已执行：${item.title}`, 'success', 6500)
    else if (result.status === 'rejected') setOperationStatus(`已拒绝：${item.title}`, 'info')
    else setOperationStatus(`${item.title}执行失败：${result.error}`, 'danger', 8000)
    if (activeConversationId.value) await openConversation(activeConversationId.value)
  } catch (exc) { showError(exc, '操作确认失败') } finally { approvalBusy.value = '' }
}
async function retryApproval(item: ApprovalItem): Promise<void> {
  if (approvalBusy.value) return
  approvalBusy.value = item.id
  try {
    const result = await api<ApprovalItem>(`/agent/approvals/${item.id}/retry`, { method: 'POST' })
    approvals.value = approvals.value.filter(approval => approval.id !== item.id)
    if (result.status === 'approved') setOperationStatus(`重试成功：${item.title}`, 'success', 6500)
    else setOperationStatus(`重试仍失败：${result.error}`, 'danger', 8000)
    if (activeConversationId.value) await openConversation(activeConversationId.value)
  } catch (exc) { showError(exc, '重试失败') } finally { approvalBusy.value = '' }
}
function openConversationEditor(): void {
  const current = conversations.value.find(item => item.id === activeConversationId.value)
  if (!current) return
  conversationTitle.value = current.title
  conversationEditorOpen.value = true
}
async function renameConversation(): Promise<void> {
  if (!activeConversationId.value || !conversationTitle.value.trim()) return
  try {
    const updated = await api<Conversation>(`/agent/conversations/${activeConversationId.value}`, { method: 'PATCH', body: JSON.stringify({ title: conversationTitle.value }) })
    const current = conversations.value.find(item => item.id === updated.id)
    if (current) current.title = updated.title
    conversationEditorOpen.value = false
  } catch (exc) { showError(exc, '会话重命名失败') }
}
async function deleteConversation(): Promise<void> {
  if (!activeConversationId.value || deleting.value) return
  deleting.value = true
  const id = activeConversationId.value
  try {
    await api(`/agent/conversations/${id}`, { method: 'DELETE' })
    ++pollSequence
    confirmDelete.value = false
    conversationEditorOpen.value = false
    conversations.value = conversations.value.filter(item => item.id !== id)
    activeConversationId.value = ''
    messages.value = []
    artifacts.value = []
    pendingAttachments.value = []
    if (conversations.value.length) await openConversation(conversations.value[0].id)
    else await createConversation()
  } catch (exc) { confirmDelete.value = false; showError(exc, '会话删除失败') } finally { deleting.value = false }
}

async function ensureConversation(): Promise<string> {
  if (activeConversationId.value) return activeConversationId.value
  await createConversation()
  return activeConversationId.value
}
async function send(): Promise<void> { await dispatchTurn([]) }
async function dispatchTurn(kbDocumentIds: string[]): Promise<void> {
  const text = input.value.trim()
  if ((!text && !pendingAttachments.value.length && !kbDocumentIds.length) || generating.value || uploading.value) return
  const conversationId = await ensureConversation()
  if (!conversationId) return
  starting.value = true
  error.value = ''
  try {
    await api(`/agent/conversations/${conversationId}/turns`, {
      method: 'POST',
      body: JSON.stringify({
        message: text,
        goals: selectedGoals.value,
        attachment_ids: pendingAttachments.value.map(item => item.id),
        kb_document_ids: kbDocumentIds,
        model_id: modelId.value,
      }),
    })
    input.value = ''
    pendingAttachments.value = []
    await openConversation(conversationId)
  } catch (exc) { showError(exc, '发送失败') } finally { starting.value = false }
}
async function stopGenerating(): Promise<void> {
  if (!activeConversationId.value || stopping.value) return
  stopping.value = true
  setOperationStatus('正在停止当前工作…', 'working', 0)
  try {
    await api(`/agent/conversations/${activeConversationId.value}/stop`, { method: 'POST' })
    await openConversation(activeConversationId.value)
    setOperationStatus('已停止；已完成的数据变更不会撤销', 'success')
  } catch (exc) { showError(exc, '停止失败') } finally { stopping.value = false }
}
async function uploadFiles(files: File[]): Promise<void> {
  if (!files.length || uploading.value) return
  const conversationId = await ensureConversation()
  if (!conversationId) return
  uploading.value = true
  error.value = ''
  try {
    const form = new FormData()
    files.slice(0, 10).forEach(file => form.append('files', file))
    form.append('allow_external_model', String(allowExternalModel.value))
    const response = await fetch(`${getApiBase()}/agent/conversations/${conversationId}/attachments`, {
      method: 'POST', headers: { Authorization: `Bearer ${getToken()}` }, body: form,
    })
    const data = await response.json().catch(() => ({}))
    if (!response.ok) throw new Error(data.message || '附件上传失败')
    pendingAttachments.value = [...pendingAttachments.value, ...(data.items || [])].slice(0, 10)
  } catch (exc) { showError(exc, '附件上传失败') } finally { uploading.value = false }
}
async function onFilesPicked(event: Event): Promise<void> {
  const target = event.target as HTMLInputElement
  await uploadFiles(Array.from(target.files || []))
  target.value = ''
}
async function onPaste(event: ClipboardEvent): Promise<void> {
  const images = Array.from(event.clipboardData?.files || []).filter(file => file.type.startsWith('image/'))
  if (!images.length) return
  event.preventDefault()
  const stamp = new Date().toISOString().replace(/[:.]/g, '-')
  await uploadFiles(images.map((file, index) => new File([file], `clipboard-${stamp}-${index + 1}.png`, { type: file.type || 'image/png' })))
}
async function onDrop(event: DragEvent): Promise<void> {
  event.preventDefault()
  await uploadFiles(Array.from(event.dataTransfer?.files || []))
}
async function removeAttachment(item: AttachmentItem): Promise<void> {
  try {
    await api(`/attachments/${item.id}`, { method: 'DELETE' })
    pendingAttachments.value = pendingAttachments.value.filter(attachment => attachment.id !== item.id)
  } catch (exc) { showError(exc, '移除附件失败') }
}
function messageArtifacts(messageId: string): ArtifactItem[] { return artifacts.value.filter(item => item.message_id === messageId) }
function previewArtifact(item: ArtifactItem): void { filePreview.value = { url: item.url, name: item.name } }
async function saveArtifact(item: ArtifactItem, mode: 'save' | 'external' | 'folder' = 'save'): Promise<void> {
  try {
    if (window.entDesktop?.saveArtifact) {
      const result = await window.entDesktop.saveArtifact({ url: item.url, name: item.name, mode })
      savedArtifactPaths.value[item.id] = result.path
      setOperationStatus(`${mode === 'folder' ? '已打开所在目录' : mode === 'external' ? '已外部打开' : '成果已保存'}：${result.path}`, 'success', 7000)
    } else {
      const link = document.createElement('a'); link.href = item.url; link.download = item.name; link.target = '_blank'; link.rel = 'noopener'; link.click()
    }
  } catch (exc) { showError(exc, '成果文件打开失败') }
}
async function openArtifactDirectory(): Promise<void> {
  try { await window.entDesktop?.openArtifactDirectory?.() } catch (exc) { showError(exc, '个人工作目录打开失败') }
}
async function openArtifactBrowser(): Promise<void> {
  if (artifactBrowserOpen.value) { artifactBrowserOpen.value = false; return }
  artifactBrowserOpen.value = true
  try {
    const result = await api<{ items: ArtifactItem[] }>('/agent/artifacts')
    artifacts.value = result.items
    selectedArtifact.value = selectedArtifact.value ? result.items.find(item => item.id === selectedArtifact.value?.id) || null : result.items[0] || null
  } catch (exc) { showError(exc, '成果清单加载失败') }
}
async function deleteArtifact(): Promise<void> {
  if (!selectedArtifact.value || deleting.value) return
  deleting.value = true
  const id = selectedArtifact.value.id
  try {
    await api(`/agent/artifacts/${id}`, { method: 'DELETE' })
    artifacts.value = artifacts.value.filter(item => item.id !== id)
    selectedArtifact.value = null
    confirmArtifactDelete.value = false
    setOperationStatus('成果文件已删除', 'success')
  } catch (exc) { confirmArtifactDelete.value = false; showError(exc, '成果删除失败') } finally { deleting.value = false }
}
function openAttachment(item: AttachmentItem): void { if (item.url) filePreview.value = { url: item.url, name: item.name } }
function formatSize(bytes: number): string { return bytes > 1024 * 1024 ? `${(bytes / 1024 / 1024).toFixed(1)} MB` : `${Math.max(1, Math.round(bytes / 1024))} KB` }
async function rateMessage(message: Message, rating: number): Promise<void> {
  try {
    const result = await api<{ feedback: number }>(`/agent/messages/${message.id}/feedback`, { method: 'POST', body: JSON.stringify({ rating }) })
    message.feedback = result.feedback
  } catch (exc) { showError(exc, '反馈保存失败') }
}
function topicFor(message: Message): string {
  const index = messages.value.findIndex(item => item.id === message.id)
  return messages.value.slice(0, index).reverse().find(item => item.role === 'user')?.content || '企业研究报告'
}
function closeReport(): void { reportOpen.value = false; if (reportUrl.value) { URL.revokeObjectURL(reportUrl.value); reportUrl.value = '' } }
async function ensureReportArtifact(message: Message, html: string): Promise<ArtifactItem> {
  const existingId = reportArtifactIds.value[message.id]
  const existing = artifacts.value.find(item => item.id === existingId)
  if (existing) return existing
  const artifact = await api<ArtifactItem>(`/agent/conversations/${message.conversation_id}/artifacts`, { method: 'POST', body: JSON.stringify({ message_id: message.id, filename: `research-${today()}-${message.id.slice(0, 6)}.html`, content: html }) })
  reportArtifactIds.value[message.id] = artifact.id
  if (!artifacts.value.some(item => item.id === artifact.id)) artifacts.value.unshift(artifact)
  return artifact
}
function openReport(message: Message): void {
  closeReport()
  const html = buildResearchReport(topicFor(message), message.content)
  reportUrl.value = URL.createObjectURL(new Blob([html], { type: 'text/html;charset=utf-8' }))
  reportOpen.value = true
  void ensureReportArtifact(message, html).then(() => setOperationStatus('HTML 报告已保存到 WorkSpace 成果，可预览或打开所在目录', 'success')).catch(exc => showError(exc, '报告成果保存失败'))
}
async function downloadReport(message: Message): Promise<void> {
  try {
    const html = buildResearchReport(topicFor(message), message.content)
    const artifact = await ensureReportArtifact(message, html)
    await saveArtifact(artifact, 'save')
  } catch (exc) { showError(exc, '报告保存失败') }
}
async function saveResearch(message: Message): Promise<void> {
  if (!selectedKb.value || !message.content) return
  savingKnowledge.value = true
  error.value = ''
  try {
    const topic = topicFor(message)
    await api(`/kb/kbs/${selectedKb.value}/documents`, { method: 'POST', body: JSON.stringify({ title: topic.slice(0, 120), content: `# ${topic}\n\n${message.content}\n\n---\n由 WorkSpace 智能体 全能工作台生成，请结合原始业务数据复核。`, content_type: 'text/markdown' }) })
    savedMessageId.value = message.id
  } catch (exc) { showError(exc, '保存研究文档失败') } finally { savingKnowledge.value = false }
}
onMounted(async () => {
  try {
    const result = await api<{ items: ModelItem[] }>('/ai/models')
    models.value = result.items
    const preferred = models.value.find(model => model.capability === 'chat' && model.enabled && model.is_default) || models.value.find(model => model.capability === 'chat' && model.enabled)
    if (preferred) { currentModelName.value = preferred.display_name }
  } catch (exc) { showError(exc, '加载模型失败') }
  try { agentStatus.value = await api<typeof agentStatus.value>('/agent/status') } catch { /* 保留状态 */ }
  try {
    kbs.value = (await api<{ items: Array<{ id: string; name: string }> }>('/kb/kbs')).items
    selectedKb.value = kbs.value[0]?.id || ''
  } catch { /* 无知识库权限不影响对话 */ }
  try {
    await loadConversationList()
    if (conversations.value.length) await openConversation(conversations.value[0].id)
    else await createConversation()
  } catch (exc) { showError(exc, '会话加载失败') } finally { initialLoading.value = false }
  await openKbImageFromQuery()
})

async function openKbImageFromQuery(): Promise<void> {
  const raw = String(route.query.kb_image || '').trim()
  const ids = raw.split(',').map(item => item.trim()).filter(Boolean).slice(0, 4)
  if (!ids.length) return
  setOperationStatus('正在从知识库调取照片并交给 AI 分析…', 'working', 0)
  try {
    await createConversation()
    input.value = '请仔细分析我从知识库选取的照片：描述画面场景、主体细节和图中文字（如有），并指出值得注意的信息。'
    await dispatchTurn(ids)
    await router.replace({ path: '/apps/ai' })
    setOperationStatus('已从知识库调取照片，AI 分析完成后自动展示', 'success')
  } catch (exc) {
    showError(exc, '知识库照片分析发起失败')
  }
}
onBeforeUnmount(() => { ++pollSequence; if (reportUrl.value) URL.revokeObjectURL(reportUrl.value) })
</script>

<template>
  <div class="ai-workspace">
    <aside v-if="historyOpen" class="history-panel">
      <div class="history-head"><div><Icon name="sparkles" :size="16" /><b>工作台</b></div><button class="icon-btn" title="新会话" @click="createConversation"><Icon name="plus" :size="16" /></button></div>
      <div class="history-list">
        <button v-for="item in conversations" :key="item.id" class="history-item" :class="{ active: activeConversationId === item.id }" @click="openConversation(item.id)"><b>{{ item.title }}</b><span>{{ item.preview || '开始一段新对话' }}</span><time>{{ formatMessageTimestamp(item.updated_at) }}</time></button>
        <div v-if="!conversations.length" class="history-empty">还没有历史会话</div>
      </div>
      <div class="history-foot"><Icon name="shield-check" :size="13" /><span>智能体 + AI 助手 · 仅当前账号的会话与附件</span></div>
    </aside>

    <div class="workspace-main">
      <header class="workspace-head">
        <div class="workspace-title"><button class="icon-btn history-toggle" title="会话历史" @click="historyOpen = !historyOpen"><Icon name="panel-right" :size="16" /></button><div><h1>工作台</h1><p>智能体 工作能力与 AI 助手能力融合的全能工作台</p></div></div>
        <div class="workspace-actions"><button class="btn btn-sm" @click="openArtifactBrowser"><Icon name="folder" :size="13" />成果{{ artifacts.length ? ` ${artifacts.length}` : '' }}</button><button class="btn btn-sm" :disabled="!activeConversationId" @click="openConversationEditor"><Icon name="edit" :size="13" />会话设置</button></div>
      </header>
      <div v-if="initialLoading" class="conversation-loading">正在恢复你的会话…</div>
      <section v-else class="conversation-stage" :class="{ empty: !messages.length }">
        <div v-if="!messages.length" class="empty-intro">
          <span class="empty-mark"><Icon name="sparkles" :size="25" /></span><h2>今天想一起完成什么？</h2><p>直接问内部数据、上传附件，或勾选工作目标让 智能体 完成任务。</p>
          <div class="prompt-suggestions"><button @click="usePrompt('我们目前有几名员工？')">我们目前有几名员工？</button><button @click="usePrompt('分析本月企业经营情况，重点关注现金回收与风险', 'management')">分析本月经营情况</button><button @click="usePrompt('检索公司制度库，说明采购审批要求', 'knowledge')">检索采购审批制度</button></div>
        </div>
        <div v-else ref="listRef" class="message-list">
          <article v-for="message in messages" :key="message.id" class="message" :class="message.role">
            <span class="message-avatar"><Icon :name="message.role === 'assistant' ? 'sparkles' : 'users'" :size="15" /></span>
            <div class="message-content">
              <div class="message-meta"><b>{{ message.role === 'assistant' ? agentName : '我' }}</b><span v-if="message.goals.length">智能体 · {{ message.goals.map(goal => goalOptions.find(item => item.id === goal)?.label).join(' + ') }}</span><span v-else-if="message.role === 'assistant'">{{ currentModelName }}</span></div>
              <div v-if="message.attachments.length" class="message-attachments"><button v-for="item in message.attachments" :key="item.id" @click="openAttachment(item)"><img v-if="item.content_type.startsWith('image/') && item.url" :src="item.url" :alt="item.name" /><Icon v-else name="file-text" :size="17" /><span><b>{{ item.name }}</b><small>{{ item.source === 'kb' ? '知识库照片' : formatSize(item.size) }}</small></span></button></div>
              <ResearchActivity v-if="message.status === 'running' || message.activities.length" :activities="message.activities" :researching="message.status === 'running'" :elapsed="message.elapsed_seconds" />
              <div class="message-bubble"><MarkdownContent v-if="message.content" :content="message.content" /><div v-else-if="message.status === 'running'" class="typing"><span /><span /><span /><small>智能体 正在理解、调用工具并保存进度…</small></div><div v-else-if="message.status === 'stopped'" class="stopped-note">本次工作已停止</div></div>
              <div v-if="messageArtifacts(message.id).length" class="generated-artifacts"><article v-for="artifact in messageArtifacts(message.id)" :key="artifact.id"><span class="artifact-icon"><Icon name="file-text" :size="18" /></span><div class="artifact-main"><b>{{ artifact.name }}</b><span>{{ artifact.location }} · {{ formatSize(artifact.size) }}</span><small v-if="savedArtifactPaths[artifact.id]" :title="savedArtifactPaths[artifact.id]">已保存：{{ savedArtifactPaths[artifact.id] }}</small></div><div class="artifact-actions"><button class="btn btn-sm btn-primary" @click="previewArtifact(artifact)">预览</button><button class="btn btn-sm" @click="saveArtifact(artifact, 'external')">外部打开</button><button class="btn btn-sm" @click="saveArtifact(artifact, 'folder')">所在目录</button></div></article></div>
              <div v-if="message.role === 'assistant' && message.goals.length && message.content && message.status === 'done'" class="research-actions"><button class="btn btn-sm" @click="openReport(message)"><Icon name="file-text" :size="13" />HTML 报告</button><button class="btn btn-sm" @click="downloadReport(message)">下载</button><select v-model="selectedKb" aria-label="保存到知识库"><option value="">选择知识库</option><option v-for="kb in kbs" :key="kb.id" :value="kb.id">{{ kb.name }}</option></select><button class="btn btn-sm" :disabled="savingKnowledge || !selectedKb || savedMessageId === message.id" @click="saveResearch(message)">{{ savedMessageId === message.id ? '已保存' : '存入知识库' }}</button></div>
              <AiMessageActions v-if="message.role === 'assistant' && message.content && message.status !== 'running'" :content="message.content" :usage="message.usage" :created-at="message.updated_at" :rating="message.feedback" @rate="rateMessage(message, $event)" />
            </div>
          </article>
        </div>

        <section v-if="pendingApprovals.length || failedApprovals.length" class="approval-center"><div class="approval-title"><Icon name="shield-check" :size="15" /><b>待确认操作</b><span>核对真实参数后再允许；执行只使用你的原有权限</span></div><article v-for="item in pendingApprovals" :key="item.id"><div><b>{{ item.title }}</b><small>{{ item.tool_name }}</small></div><pre>{{ JSON.stringify(item.arguments, null, 2) }}</pre><footer><button class="btn btn-sm" :disabled="approvalBusy === item.id" @click="decideApproval(item, false)">拒绝</button><button class="btn btn-primary btn-sm" :disabled="approvalBusy === item.id" @click="decideApproval(item, true)">允许执行</button></footer></article><article v-for="item in failedApprovals" :key="item.id" class="approval-failed"><div><b>{{ item.title }} · 执行失败</b><small>可重试，不会自动重复执行</small></div><p>{{ item.error }}</p><footer><button class="btn btn-sm" :disabled="approvalBusy === item.id" @click="retryApproval(item)">重试执行</button></footer></article></section>
        <section class="unified-composer" aria-label="工作台统一对话框" @dragover.prevent @drop="onDrop">
          <div class="work-goals"><button class="free-chat" :class="{ active: !selectedGoals.length }" :disabled="generating" @click="selectedGoals = []"><Icon name="cpu" :size="13" />自由对话</button><span class="goal-divider" /><span class="goal-label">工作目标</span><label v-for="goal in goalOptions" :key="goal.id" class="goal-chip" :class="{ active: selectedGoals.includes(goal.id) }" :title="goal.description"><input type="checkbox" :checked="selectedGoals.includes(goal.id)" :disabled="generating" @change="toggleGoal(goal.id)" /><Icon :name="goal.icon" :size="13" />{{ goal.label }}</label></div>
          <div v-if="pendingAttachments.length" class="pending-attachments"><div v-for="item in pendingAttachments" :key="item.id" class="pending-file"><img v-if="item.content_type.startsWith('image/') && item.url" :src="item.url" :alt="item.name" /><Icon v-else name="file-text" :size="17" /><span><b>{{ item.name }}</b><small>{{ item.parse_status === 'ready' ? '已解析' : '原件已保存' }} · {{ formatSize(item.size) }}</small></span><button class="icon-btn" title="移除" @click="removeAttachment(item)"><Icon name="x" :size="13" /></button></div><label v-if="agentStatus.model_egress === 'external'" class="egress-choice"><input v-model="allowExternalModel" type="checkbox" />允许外部模型读取后续上传附件</label></div>
          <textarea v-model="input" rows="3" :placeholder="composerPlaceholder" :disabled="generating" @keydown.enter.exact.prevent="send" @keydown.ctrl.enter.prevent="send" @paste="onPaste" />
          <div class="composer-foot"><div class="composer-tools"><button class="grant-launcher" :disabled="!activeConversationId" @click="openGrantEditor"><Icon name="shield-check" :size="14" />{{ conversations.find(item => item.id === activeConversationId)?.grants?.length ? `授权 ${conversations.find(item => item.id === activeConversationId)?.grants?.length} 项` : '会话授权' }}<Icon name="chevron-down" :size="11" /></button><input ref="uploadInput" type="file" multiple accept=".pdf,image/*,.txt,.md,.csv,.json,.docx,.xlsx,.xls,.pptx" hidden @change="onFilesPicked" /><button class="icon-btn attachment-button" title="添加 PDF、图片或文档" :disabled="generating || uploading" @click="uploadInput?.click()"><Icon name="paperclip" :size="16" /></button><span>{{ uploading ? '正在上传并解析附件…' : '可粘贴图片 · Enter 发送 · Shift+Enter 换行' }}</span></div><div class="composer-actions"><span v-if="availableModels.length <= 1" class="auto-hint" :class="{ empty: !availableModels.length }">{{ availableModels.length ? '仅 1 个可用模型' : '无可用模型' }}</span><select v-model="modelId" class="model-select" :disabled="generating || stopping" aria-label="选择模型" title="自动模式下，首个不可用模型会在安全时点自动切换"><option value="">自动</option><option v-for="model in availableModels" :key="model.id" :value="model.model_id">{{ model.display_name }}{{ model.supports_vision ? '（视觉）' : '' }}</option></select><button class="btn send-button" :class="generating ? 'btn-danger stop-button' : 'btn-primary'" :disabled="stopping || uploading || (!generating && !input.trim() && !pendingAttachments.length)" @click="generating ? stopGenerating() : send()"><Icon :name="generating ? 'square' : selectedGoals.length ? 'sparkles' : 'arrow-up'" :size="15" />{{ stopping ? '停止中…' : generating ? '停止' : selectedGoals.length ? '开始工作' : '发送' }}</button></div></div><div class="composer-metrics"><span><Icon name="chart" :size="12" />{{ messageStats.rounds }} 轮 {{ messageStats.steps }} 步<template v-if="messageStats.speed"> · {{ messageStats.speed }} tok/s</template><template v-else-if="messageStats.elapsed"> · {{ messageStats.elapsed }}s</template></span><span><Icon name="cpu" :size="12" />{{ formatTokenCount(messageStats.totalTokens) }} tok · {{ messageStats.cacheHit === null ? '缓存未统计' : `缓存命中 ${messageStats.cacheHit}%` }}</span><span class="context-meter" :title="`上下文已用 ${messageStats.contextPercent}%`"><i :style="{ '--context-percent': `${messageStats.contextPercent * 3.6}deg` }" />{{ messageStats.contextPercent }}%</span></div>
        </section>
        <div v-if="error" class="workspace-error">{{ error }}</div>
        <div v-if="selectedGoals.includes('web')" class="web-note" :class="{ ready: agentStatus.web_search_enabled }">网页获取 {{ agentStatus.web_fetch_enabled ? '已启用' : '未启用' }} · 网页搜索 {{ agentStatus.web_search_enabled ? `已连接（${agentStatus.web_search_provider === 'deepseek' ? 'DeepSeek' : '公共搜索'}）` : '未配置，将仅获取明确提供的 URL' }}</div>
      </section>
    </div>

    <Teleport to="body"><div v-if="conversationEditorOpen" class="modal-backdrop" @mousedown.self="conversationEditorOpen = false"><section class="modal conversation-editor"><div class="modal-head"><h2>会话设置</h2><button class="icon-btn" @click="conversationEditorOpen = false"><Icon name="x" :size="16" /></button></div><div class="modal-body"><label class="field"><span>会话名称</span><input v-model="conversationTitle" maxlength="200" @keydown.enter="renameConversation" /></label><p class="muted">会话仅当前账号可见。删除会同时清理本会话消息和附件，不会影响其他会话。</p></div><div class="modal-foot record-actions"><button class="btn btn-danger danger-zone" :disabled="generating" @click="confirmDelete = true"><Icon name="trash" :size="13" />删除会话</button><button class="btn" @click="conversationEditorOpen = false">取消</button><button class="btn btn-primary" :disabled="!conversationTitle.trim()" @click="renameConversation">保存名称</button></div></section></div></Teleport>
    <ConfirmDialog v-if="confirmDelete" title="删除 AI 会话" message="确定删除当前会话及其全部消息和附件吗？此操作不可撤销。" :busy="deleting" @cancel="confirmDelete = false" @confirm="deleteConversation" />
    <Teleport to="body"><div v-if="grantEditorOpen" class="modal-backdrop" @mousedown.self="grantEditorOpen = false"><section class="modal grant-modal"><div class="modal-head"><div><h2>本次对话操作授权</h2><p>仅当前会话有效，不修改你的角色权限</p></div><button class="icon-btn" @click="grantEditorOpen = false"><Icon name="x" :size="16" /></button></div><div class="modal-body"><div class="grant-boundary"><Icon name="shield-check" :size="16" /><span>实际执行范围 = 你的原有权限 ∩ 下方会话授权 ∩ 对象权限。未勾选时，新增/编辑也会逐条请求确认。</span><div class="grant-bulk"><button class="btn btn-sm" @click="selectAllGrants">全选</button><button class="btn btn-sm" @click="clearAllGrants">全不选</button></div></div><div class="grant-grid"><div v-for="module in grantModules" :key="module.id"><b>{{ module.label }}</b><label><input type="checkbox" :checked="grantDraft.includes(`${module.id}:create`)" @change="toggleGrant(module.id, 'create')" />允许本次对话新增</label><label><input type="checkbox" :checked="grantDraft.includes(`${module.id}:update`)" @change="toggleGrant(module.id, 'update')" />允许本次对话编辑</label></div></div><p class="grant-warning">删除、过账、冲销、离职、财务及其他高风险操作不支持会话级放行，每次都必须单独确认。仅本人资料仍不能授权给其他用户或管理员。</p></div><div class="modal-foot"><button class="btn" @click="grantEditorOpen = false">取消</button><button class="btn btn-primary" @click="saveGrants">保存本次授权</button></div></section></div></Teleport>
    <aside v-if="artifactBrowserOpen" class="artifacts-panel"><header><div><Icon name="folder" :size="16" /><b>成果</b><span>{{ artifacts.length }}</span></div><button class="icon-btn" title="收起成果栏" @click="artifactBrowserOpen = false"><Icon name="panel-right" :size="15" /></button></header><div class="artifacts-panel-tools"><button class="btn btn-sm" @click="openArtifactDirectory"><Icon name="folder" :size="13" />打开个人工作目录</button></div><div class="artifacts-panel-list"><button v-for="item in artifacts" :key="item.id" :class="{ active: selectedArtifact?.id === item.id }" @click="selectedArtifact = item"><Icon name="file-text" :size="15" /><span><b>{{ item.name }}</b><small>{{ formatMessageTimestamp(item.created_at) }} · {{ formatSize(item.size) }}</small></span></button><div v-if="!artifacts.length" class="artifact-empty">还没有成果文件。生成 HTML 报告或让 智能体 创建文档后会出现在这里。</div></div><section v-if="selectedArtifact" class="artifact-panel-detail"><h3>{{ selectedArtifact.name }}</h3><p>{{ selectedArtifact.location }}</p><small v-if="savedArtifactPaths[selectedArtifact.id]" class="saved-path">本机位置：{{ savedArtifactPaths[selectedArtifact.id] }}</small><div class="artifact-detail-actions"><button class="btn btn-primary btn-sm" @click="previewArtifact(selectedArtifact)">安全预览</button><button class="btn btn-sm" @click="saveArtifact(selectedArtifact, 'external')">外部打开</button><button class="btn btn-sm" @click="saveArtifact(selectedArtifact, 'folder')">所在目录</button></div><div class="artifact-danger"><button class="btn btn-danger btn-sm" @click="confirmArtifactDelete = true"><Icon name="trash" :size="13" />删除成果</button></div></section></aside>
    <ConfirmDialog v-if="confirmArtifactDelete" title="删除成果文件" :message="`确定删除“${selectedArtifact?.name || ''}”吗？服务器中的成果文件将被移除，已经手动复制到其他位置的本机文件不受影响。`" :busy="deleting" @cancel="confirmArtifactDelete = false" @confirm="deleteArtifact" />
    <FilePreviewDialog :file="filePreview" @close="filePreview = null" />
    <Teleport to="body"><div v-if="reportOpen" class="modal-backdrop report-backdrop" @mousedown.self="closeReport"><section class="report-preview"><header><div><Icon name="file-text" :size="17" /><b>HTML 研究报告</b><span>沙箱安全预览</span></div><button class="icon-btn" title="关闭" @click="closeReport"><Icon name="x" :size="16" /></button></header><iframe :src="reportUrl" sandbox="" title="研究报告预览" /></section></div></Teleport>
  </div>
</template>

<style scoped>
.ai-workspace { height: 100%; min-height: 0; display: flex; gap: 16px; overflow: hidden; padding: 16px 20px 14px; }
.history-panel { width: 232px; flex: none; display: flex; flex-direction: column; min-height: 0; border: 1px solid var(--border); border-radius: var(--radius-lg); background: var(--bg-surface); }
.history-head { display: flex; align-items: center; justify-content: space-between; padding: 12px 12px 10px 15px; border-bottom: 1px solid var(--border-subtle); }
.history-head > div { display: flex; align-items: center; gap: 7px; color: var(--accent); font-size: 13px; }
.history-list { flex: 1; min-height: 0; overflow-y: auto; padding: 7px; }
.history-item { position: relative; width: 100%; display: flex; flex-direction: column; gap: 5px; margin-bottom: 3px; padding: 10px 11px; border: 0; border-radius: var(--radius-md); background: transparent; color: var(--text-secondary); text-align: left; }
.history-item:hover { background: var(--bg-hover); }
.history-item.active { background: var(--accent-soft); color: var(--accent); }
.history-item b { overflow: hidden; font-size: 11px; font-weight: 600; text-overflow: ellipsis; white-space: nowrap; }
.history-item span { overflow: hidden; color: var(--text-tertiary); font-size: 10px; text-overflow: ellipsis; white-space: nowrap; }
.history-item time { color: var(--text-tertiary); font-size: 9px; }
.history-empty { padding: 28px 10px; color: var(--text-tertiary); text-align: center; font-size: 11px; }
.history-foot { display: flex; align-items: flex-start; gap: 6px; padding: 11px 13px; border-top: 1px solid var(--border-subtle); color: var(--text-tertiary); font-size: 9px; line-height: 1.6; }
.history-foot svg { flex: none; margin-top: 1px; }
.workspace-main { flex: 1; min-width: 0; min-height: 0; display: flex; flex-direction: column; }
.workspace-head { width: min(1600px, 100%); flex: none; display: flex; align-items: center; justify-content: space-between; gap: 16px; margin: 0 auto 10px; }
.workspace-title { display: flex; align-items: center; gap: 7px; }
.workspace-title h1 { margin: 0; font-size: 20px; letter-spacing: -.02em; }
.workspace-title p { margin: 4px 0 0; color: var(--text-tertiary); font-size: 10px; }
.history-toggle { color: var(--text-tertiary); }
.workspace-actions { display: flex; align-items: center; gap: 8px; }
.conversation-editor { width: min(480px, calc(100vw - 32px)); }
.record-actions { position: sticky; bottom: 0; background: var(--bg-surface); }
.danger-zone { margin-right: auto; }
.btn-danger { border-color: var(--danger); background: var(--danger-soft); color: var(--danger); }
.muted { color: var(--text-tertiary); font-size: 11px; line-height: 1.7; }
.agent-badge { display: inline-flex; align-items: center; gap: 5px; padding: 6px 10px; border-radius: var(--radius-full); background: var(--accent-soft); color: var(--accent); font-size: 10px; }
.conversation-loading { flex: 1; display: grid; place-items: center; color: var(--text-tertiary); font-size: 12px; }
.conversation-stage { width: min(1600px, 100%); flex: 1; min-height: 0; display: flex; flex-direction: column; margin: 0 auto; }
.conversation-stage.empty { justify-content: center; padding-bottom: 5vh; }
.empty-intro { flex: none; text-align: center; }
.empty-mark { width: 50px; height: 50px; display: grid; place-items: center; margin: 0 auto 14px; border-radius: 15px; background: var(--accent-soft); color: var(--accent); }
.empty-intro h2 { margin: 0; font-size: 24px; letter-spacing: -.025em; }
.empty-intro > p { margin: 9px auto 0; max-width: 580px; color: var(--text-tertiary); font-size: 12px; line-height: 1.7; }
.prompt-suggestions { display: flex; flex-wrap: wrap; justify-content: center; gap: 7px; margin-top: 16px; }
.prompt-suggestions button { padding: 7px 11px; border: 1px solid var(--border); border-radius: var(--radius-full); background: var(--bg-surface); color: var(--text-secondary); font-size: 11px; }
.prompt-suggestions button:hover { border-color: var(--accent); color: var(--accent); }
.message-list { flex: 1; min-height: 0; overflow-y: auto; padding: 4px 5px 16px; scroll-behavior: smooth; }
.message { display: flex; align-items: flex-start; gap: 10px; margin-bottom: 20px; }
.message-avatar { width: 29px; height: 29px; display: grid; flex: none; place-items: center; margin-top: 2px; border-radius: 9px; background: var(--accent-soft); color: var(--accent); }
.message.user .message-avatar { background: var(--bg-subtle); color: var(--text-secondary); }
.message-content { min-width: 0; flex: 1; }
.message-meta { display: flex; align-items: center; gap: 8px; margin: 0 0 6px 2px; }
.message-meta b { font-size: 11px; font-weight: 600; }
.message-meta span { color: var(--text-tertiary); font-size: 10px; }
.message-bubble { display: inline-block; max-width: min(88%, 1100px); padding: 11px 14px; border: 1px solid var(--border-subtle); border-radius: var(--radius-lg); background: var(--bg-subtle); }
.message.user { flex-direction: row-reverse; }
.message.user .message-content { display: flex; flex-direction: column; align-items: flex-end; }
.message.user .message-meta { flex-direction: row-reverse; }
.message.user .message-bubble { background: var(--accent); border-color: transparent; color: var(--accent-contrast); }
.message.user .markdown-content,.message.user .markdown-content :deep(h1),.message.user .markdown-content :deep(h2),.message.user .markdown-content :deep(h3),.message.user .markdown-content :deep(h4),.message.user .markdown-content :deep(strong) { color: var(--accent-contrast); }
.message.user .markdown-content :deep(code) { background: rgb(255 255 255 / 16%); color: var(--accent-contrast); }
.message.user .markdown-content :deep(th),.message.user .markdown-content :deep(td) { border-color: rgb(255 255 255 / 28%); }
.message.user .markdown-content :deep(th) { background: rgb(255 255 255 / 12%); }
.message.user .markdown-content :deep(a) { color: var(--accent-contrast); text-decoration: underline; }
.message-text { color: var(--text-primary); font-size: 13px; line-height: 1.85; white-space: pre-wrap; word-break: break-word; }
.stopped-note { color: var(--text-tertiary); font-size: 11px; }
.message-attachments,.pending-attachments { display: flex; flex-wrap: wrap; gap: 7px; margin-bottom: 8px; }
.message-attachments > button,.pending-file { display: flex; align-items: center; gap: 8px; max-width: 270px; padding: 7px 9px; border: 1px solid var(--border); border-radius: var(--radius-md); background: var(--bg-surface); color: var(--text-secondary); text-align: left; }
.message-attachments img,.pending-file img { width: 32px; height: 32px; flex: none; border-radius: var(--radius-sm); object-fit: cover; }
.message-attachments span,.pending-file span { min-width: 0; display: flex; flex-direction: column; gap: 3px; }
.message-attachments b,.pending-file b { overflow: hidden; font-size: 10px; text-overflow: ellipsis; white-space: nowrap; }
.message-attachments small,.pending-file small { color: var(--text-tertiary); font-size: 9px; }
.pending-file { position: relative; padding-right: 30px; }
.pending-file > .icon-btn { position: absolute; top: 4px; right: 4px; width: 22px; height: 22px; }
.egress-choice { display: flex; align-items: center; gap: 5px; width: 100%; color: var(--text-tertiary); font-size: 10px; }
.typing { display: flex; align-items: center; gap: 4px; min-height: 24px; }
.typing > span { width: 5px; height: 5px; border-radius: 50%; background: var(--text-tertiary); animation: blink 1.2s infinite; }
.typing > span:nth-child(2) { animation-delay: .15s; }
.typing > span:nth-child(3) { animation-delay: .3s; }
.typing small { margin-left: 6px; color: var(--text-tertiary); font-size: 10px; }
.research-actions { display: flex; flex-wrap: wrap; align-items: center; gap: 7px; margin-top: 8px; }
.research-actions select { height: 30px; max-width: 190px; border: 1px solid var(--border); border-radius: var(--radius-md); background: var(--bg-surface); color: var(--text-secondary); font-size: 10px; }
.unified-composer { flex: none; margin: 10px 0 4px; padding: 12px 14px 10px; border: 1px solid var(--border-strong); border-radius: var(--radius-xl); background: var(--bg-surface); box-shadow: 0 8px 28px rgb(22 35 60 / 8%); }
.empty .unified-composer { margin-top: 22px; }
.unified-composer:focus-within { border-color: var(--accent); box-shadow: 0 0 0 3px var(--accent-soft), 0 8px 28px rgb(22 35 60 / 8%); }
.work-goals { display: flex; flex-wrap: wrap; align-items: center; gap: 6px; margin-bottom: 8px; }
.free-chat,.goal-chip { display: inline-flex; align-items: center; gap: 5px; min-height: 27px; padding: 0 8px; border: 1px solid transparent; border-radius: var(--radius-full); background: transparent; color: var(--text-tertiary); font-size: 10px; }
.free-chat { border: 0; }
.free-chat.active { background: var(--accent-soft); color: var(--accent); }
.goal-chip { border-color: var(--border); cursor: pointer; }
.goal-chip.active { border-color: var(--accent); background: var(--accent-soft); color: var(--accent); }
.goal-chip input { width: 12px; height: 12px; margin: 0; accent-color: var(--accent); }
.goal-label { color: var(--text-tertiary); font-size: 10px; }
.goal-divider { width: 1px; height: 16px; margin: 0 2px; background: var(--border); }
.unified-composer textarea { width: 100%; min-height: 76px; max-height: 150px; overflow-y: auto; resize: none; padding: 8px 4px; border: 0; outline: 0; background: transparent; color: var(--text-primary); font-family: var(--font-sans); font-size: 13px; line-height: 1.7; }
.unified-composer textarea::placeholder { color: var(--text-tertiary); }
.composer-foot { display: flex; align-items: center; justify-content: space-between; gap: 12px; margin-top: 5px; }
.composer-tools { display: flex; align-items: center; gap: 7px; color: var(--text-tertiary); font-size: 10px; }
.attachment-button { width: 28px; height: 28px; display: grid; place-items: center; border: 0; border-radius: var(--radius-md); background: transparent; color: var(--text-tertiary); }
.attachment-button:hover { background: var(--bg-hover); color: var(--accent); }
.grant-launcher { display: inline-flex; align-items: center; gap: 5px; height: 28px; padding: 0 7px; border: 0; border-radius: var(--radius-md); background: transparent; color: var(--text-secondary); font-size: 10px; }
.grant-launcher:hover { background: var(--bg-hover); color: var(--accent); }
.grant-bulk { display: flex; gap: 5px; margin-left: auto; flex: none; }
.composer-actions { display: flex; align-items: center; gap: 8px; flex: none; }
.auto-hint { color: var(--warning); font-size: 9px; white-space: nowrap; }
.auto-hint.empty { color: var(--danger); }
.model-select { width: 150px; height: 34px; padding: 0 9px; border: 1px solid var(--border); border-radius: var(--radius-md); background: var(--bg-surface); color: var(--text-secondary); font-size: 11px; }
.stop-button { min-width: 86px; }
.stop-button svg { fill: currentColor; }
.send-button { display: inline-flex; align-items: center; gap: 5px; min-width: 86px; justify-content: center; }
.composer-metrics { display: flex; align-items: center; justify-content: flex-end; flex-wrap: wrap; gap: 18px; margin-top: 9px; padding-top: 8px; border-top: 1px solid var(--border-subtle); color: var(--text-tertiary); font-size: 9px; }
.composer-metrics > span { display: inline-flex; align-items: center; gap: 5px; }
.context-meter i { width: 13px; height: 13px; display: inline-block; border-radius: 50%; background: conic-gradient(var(--accent) var(--context-percent), var(--bg-muted) 0); -webkit-mask: radial-gradient(farthest-side, transparent calc(100% - 3px), #000 0); mask: radial-gradient(farthest-side, transparent calc(100% - 3px), #000 0); }
.workspace-error { flex: none; margin-top: 7px; padding: 9px 11px; border-radius: var(--radius-md); background: var(--danger-soft); color: var(--danger); font-size: 11px; }
.web-note { flex: none; margin: 4px 5px 0; color: var(--text-tertiary); font-size: 10px; }
.web-note.ready { color: var(--success); }
.approval-center { flex: none; max-height: 310px; overflow-y: auto; margin: 8px 0; padding: 12px; border: 1px solid var(--warning); border-radius: var(--radius-lg); background: var(--warning-soft); }
.approval-title { display: flex; align-items: center; gap: 7px; margin-bottom: 9px; color: var(--warning); }
.approval-title span { margin-left: auto; color: var(--text-tertiary); font-size: 9px; }
.approval-center article { margin-top: 8px; padding: 12px; border: 1px solid var(--border); border-radius: var(--radius-md); background: var(--bg-surface); }
.approval-center article > div { display: flex; align-items: center; justify-content: space-between; gap: 10px; }
.approval-center article small { color: var(--text-tertiary); font-family: var(--font-mono); font-size: 9px; }
.approval-center pre { max-height: 160px; overflow: auto; margin: 10px 0; padding: 9px; border-radius: var(--radius-sm); background: var(--bg-subtle); color: var(--text-secondary); font: 10px/1.6 var(--font-mono); white-space: pre-wrap; word-break: break-word; }
.approval-center article.approval-failed { border-color: var(--danger); background: var(--danger-soft); }
.approval-failed p { color: var(--danger); font-size: 10px; line-height: 1.6; word-break: break-word; }
.approval-center footer { display: flex; justify-content: flex-end; gap: 7px; }
.grant-modal { width: min(720px, 94vw); max-height: 88vh; overflow: auto; }
.grant-modal .modal-head p { margin: 4px 0 0; color: var(--text-tertiary); font-size: 10px; }
.grant-boundary { display: flex; align-items: flex-start; gap: 8px; padding: 11px; border-radius: var(--radius-md); background: var(--accent-soft); color: var(--accent); font-size: 11px; line-height: 1.7; }
.grant-boundary svg { flex: none; margin-top: 2px; }
.grant-grid { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 9px; margin-top: 14px; }
.grant-grid > div { display: flex; flex-direction: column; gap: 8px; padding: 11px; border: 1px solid var(--border); border-radius: var(--radius-md); }
.grant-grid b { margin-bottom: 2px; font-size: 11px; }
.grant-grid label { display: flex; align-items: center; gap: 6px; color: var(--text-secondary); font-size: 10px; }
.grant-warning { margin: 14px 0 0; color: var(--warning); font-size: 10px; line-height: 1.8; }
.generated-artifacts { display: flex; flex-direction: column; gap: 8px; margin: 10px 0; }
.generated-artifacts article { display: flex; align-items: center; gap: 10px; max-width: 760px; padding: 11px 12px; border: 1px solid var(--border); border-radius: var(--radius-lg); background: var(--bg-surface); }
.artifact-icon { width: 34px; height: 34px; display: grid; place-items: center; flex: none; border-radius: 9px; background: var(--accent-soft); color: var(--accent); }
.artifact-main { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 4px; }
.artifact-main b { overflow: hidden; font-size: 12px; text-overflow: ellipsis; white-space: nowrap; }
.artifact-main span,.artifact-main small { overflow: hidden; color: var(--text-tertiary); font-size: 9px; text-overflow: ellipsis; white-space: nowrap; }
.artifact-main small { color: var(--success); }
.artifact-actions { display: flex; gap: 5px; flex: none; }
.artifacts-panel { width: 330px; flex: none; min-height: 0; display: flex; flex-direction: column; border: 1px solid var(--border); border-radius: var(--radius-lg); background: var(--bg-surface); }
.artifacts-panel > header { display: flex; align-items: center; justify-content: space-between; padding: 12px 12px 10px 14px; border-bottom: 1px solid var(--border-subtle); }
.artifacts-panel > header > div { display: flex; align-items: center; gap: 7px; color: var(--accent); }
.artifacts-panel > header span { color: var(--text-tertiary); font-size: 10px; }
.artifacts-panel-tools { padding: 9px 10px; border-bottom: 1px solid var(--border-subtle); }
.artifacts-panel-tools .btn { width: 100%; }
.artifacts-panel-list { flex: 1; min-height: 80px; overflow-y: auto; padding: 7px; }
.artifacts-panel-list > button { width: 100%; display: flex; align-items: center; gap: 8px; padding: 9px; border: 0; border-radius: var(--radius-md); background: transparent; color: var(--text-secondary); text-align: left; }
.artifacts-panel-list > button.active { background: var(--accent-soft); color: var(--accent); }
.artifacts-panel-list > button span { min-width: 0; display: flex; flex-direction: column; gap: 4px; }
.artifacts-panel-list > button b { overflow: hidden; font-size: 10px; text-overflow: ellipsis; white-space: nowrap; }
.artifacts-panel-list > button small { color: var(--text-tertiary); font-size: 9px; }
.artifact-panel-detail { flex: none; padding: 14px; border-top: 1px solid var(--border); background: var(--bg-subtle); }
.artifact-panel-detail h3 { margin: 0 0 6px; overflow-wrap: anywhere; font-size: 13px; }
.artifact-panel-detail > p { margin: 0 0 10px; color: var(--text-tertiary); font-size: 9px; }
.artifact-panel-detail .artifact-danger { position: static; margin-top: 14px; padding-top: 10px; }
.artifact-browser { width: min(940px, 95vw); height: min(650px, 88vh); display: flex; flex-direction: column; overflow: hidden; border: 1px solid var(--border); border-radius: var(--radius-xl); background: var(--bg-surface); box-shadow: var(--shadow-lg); }
.artifact-browser .modal-head > div { display: flex; align-items: center; gap: 8px; }
.artifact-browser .modal-head p { margin: 4px 0 0; color: var(--text-tertiary); font-size: 10px; }
.artifact-browser-body { flex: 1; min-height: 0; display: grid; grid-template-columns: 320px 1fr; }
.artifact-browser-body > aside { overflow-y: auto; padding: 8px; border-right: 1px solid var(--border); background: var(--bg-subtle); }
.artifact-browser-body > aside > button { width: 100%; display: flex; align-items: center; gap: 9px; padding: 11px; border: 0; border-radius: var(--radius-md); background: transparent; color: var(--text-secondary); text-align: left; }
.artifact-browser-body > aside > button.active { background: var(--accent-soft); color: var(--accent); }
.artifact-browser-body > aside > button span { min-width: 0; display: flex; flex-direction: column; gap: 4px; }
.artifact-browser-body > aside > button b { overflow: hidden; font-size: 11px; text-overflow: ellipsis; white-space: nowrap; }
.artifact-browser-body > aside > button small { color: var(--text-tertiary); font-size: 9px; }
.artifact-browser-body > main { position: relative; overflow-y: auto; padding: 38px; }
.artifact-detail-icon { width: 58px; height: 58px; display: grid; place-items: center; border-radius: 16px; background: var(--accent-soft); color: var(--accent); }
.artifact-browser-body h3 { margin: 20px 0 8px; font-size: 20px; word-break: break-word; }
.artifact-browser-body main > p { color: var(--text-tertiary); font-size: 11px; }
.artifact-browser-body dl { margin: 24px 0; border-top: 1px solid var(--border-subtle); }
.artifact-browser-body dl > div { display: flex; justify-content: space-between; gap: 20px; padding: 10px 0; border-bottom: 1px solid var(--border-subtle); font-size: 11px; }
.artifact-browser-body dt { color: var(--text-tertiary); }
.artifact-browser-body dd { margin: 0; text-align: right; word-break: break-word; }
.saved-path { display: block; color: var(--success); line-height: 1.7; word-break: break-all; }
.artifact-detail-actions { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 24px; }
.artifact-danger { position: absolute; right: 24px; bottom: 20px; left: 24px; display: flex; padding-top: 14px; border-top: 1px solid var(--border-subtle); }
.artifact-empty { display: grid; place-items: center; padding: 45px 20px; color: var(--text-tertiary); font-size: 11px; line-height: 1.8; text-align: center; }
.report-backdrop { z-index: 100; }
.report-preview { width: min(1080px, 96vw); height: 92vh; display: flex; flex-direction: column; overflow: hidden; border: 1px solid var(--border); border-radius: var(--radius-xl); background: var(--bg-surface); box-shadow: var(--shadow-lg); }
.report-preview > header { display: flex; align-items: center; justify-content: space-between; padding: 12px 16px; border-bottom: 1px solid var(--border); }
.report-preview > header > div { display: flex; align-items: center; gap: 8px; }
.report-preview > header span { color: var(--text-tertiary); font-size: 11px; }
.report-preview iframe { flex: 1; width: 100%; border: 0; background: #f3f5f9; }
@keyframes blink { 0%,80%,100% { opacity: .3; } 40% { opacity: 1; } }
@media (max-width: 1000px) { .history-panel { width: 200px; }.ai-workspace { gap: 12px; padding: 14px 12px 10px; }.workspace-title p { display: none; } }
@media (max-width: 800px) { .history-panel { position: absolute; z-index: 35; top: 48px; bottom: 12px; left: 12px; width: 240px; box-shadow: var(--shadow-lg); }.artifacts-panel { position: absolute; z-index: 35; top: 48px; right: 12px; bottom: 12px; width: min(330px, calc(100vw - 24px)); box-shadow: var(--shadow-lg); }.goal-label,.goal-divider { display: none; }.message-bubble { max-width: 96%; }.composer-tools > span { max-width: 55vw; } }
</style>
