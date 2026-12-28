<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'

import { api, ApiError, getApiBase, getToken } from '../api/client'
import FilePreviewDialog from '../components/FilePreviewDialog.vue'
import UploadProgressPanel, { type UploadJob } from '../components/UploadProgressPanel.vue'
import ConfirmDialog from '../components/ConfirmDialog.vue'
import { copyText, type ContextMenuItem } from '../utils/contextMenu'
import Icon from '../components/Icon.vue'
import { setOperationStatus } from '../stores/status'

interface KB {
  id: string
  name: string
  description: string
  is_private: boolean
  visibility?: string
  allow_external_model?: boolean
  document_count: number
  created_at: string | null
}

interface DocItem {
  id: string
  title: string
  filename: string
  content_type: string
  size: number
  status: string
  error?: string
  ai_index?: boolean
  url?: string
  extraction_method?: string
  source_metadata?: { conversation_title?: string; sender_name?: string; uploaded_at?: string; source_kind?: string }
  created_at: string | null
}

interface SearchHit {
  chunk_id: string
  document_id: string
  document_title: string
  kb_id: string
  kb_name: string
  snippet: string
  hits: number
}

const kbs = ref<KB[]>([])
const selectedId = ref('')
const detail = ref<{ kb: KB; documents: DocItem[] } | null>(null)
const loading = ref(false)
const error = ref('')
const toast = ref('')

const searchQuery = ref('')
const searchResults = ref<SearchHit[]>([])
const searching = ref(false)
const searched = ref(false)

const showCreateKb = ref(false), editingKbId = ref('')
const kbForm = ref({ name: '', description: '', is_private: false, allow_external_model: false })
const showAddDoc = ref(false)
const docForm = ref({ title: '', content: '', filename: '' })
const docView = ref<{ id: string; title: string; text: string; url?: string; filename?: string; error?: string; ai_index: boolean; allow_external_model: boolean; original: boolean; source_metadata?: DocItem['source_metadata'] } | null>(null)
const confirmDelete = ref<{ title: string; message: string; kind: 'kb' | 'doc' } | null>(null), deleting = ref(false)
const uploadInput = ref<HTMLInputElement | null>(null)
const uploading = ref(false), aiIndex = ref(true), allowExternal = ref(false), preview = ref<{ url: string; name: string; docId?: string } | null>(null), dragActive = ref(false)
const uploadJobs = ref<UploadJob[]>([]), uploadPanelOpen = ref(false)
const uploadFilesById = new Map<string, File>(), uploadControllers = new Map<string, XMLHttpRequest>()
const saving = ref(false)

function notify(message: string): void {
  toast.value = message
  setOperationStatus(message, 'success')
  window.setTimeout(() => (toast.value = ''), 2200)
}

async function loadKbs(): Promise<void> {
  loading.value = true
  error.value = ''
  try {
    const res = await api<{ items: KB[] }>('/kb/kbs')
    kbs.value = res.items
    if (!selectedId.value && res.items.length) {
      await openKb(res.items[0].id)
    }
  } catch (exc) {
    error.value = exc instanceof ApiError ? exc.message : '加载知识库失败'
  } finally {
    loading.value = false
  }
}

async function openKb(id: string): Promise<void> {
  selectedId.value = id
  try {
    detail.value = await api<{ kb: KB; documents: DocItem[] }>(`/kb/kbs/${id}`)
  } catch (exc) {
    error.value = exc instanceof ApiError ? exc.message : '加载失败'
  }
}

function openKbForm(kb?: KB): void {
  editingKbId.value = kb?.id || ''
  kbForm.value = { name: kb?.name || '', description: kb?.description || '', is_private: kb ? kb.visibility === 'owner' || kb.is_private : false, allow_external_model: kb?.allow_external_model || false }
  showCreateKb.value = true
}

async function saveKb(): Promise<void> {
  if (!kbForm.value.name.trim() || saving.value) return
  saving.value = true
  try {
    const editing = Boolean(editingKbId.value)
    const payload = editing ? { name: kbForm.value.name, description: kbForm.value.description, visibility: kbForm.value.is_private ? 'owner' : 'team', allow_external_model: kbForm.value.allow_external_model } : kbForm.value
    const saved = await api<KB>(editing ? `/kb/kbs/${editingKbId.value}` : '/kb/kbs', { method: editing ? 'PATCH' : 'POST', body: JSON.stringify(payload) })
    showCreateKb.value = false
    editingKbId.value = ''
    await loadKbs()
    await openKb(saved.id)
    notify(editing ? '知识库设置已保存' : '知识库已创建')
  } catch (exc) {
    error.value = exc instanceof ApiError ? exc.message : '保存失败'
  } finally {
    saving.value = false
  }
}

async function addDoc(): Promise<void> {
  if (!docForm.value.title.trim() || !docForm.value.content.trim() || saving.value || !selectedId.value) return
  saving.value = true
  try {
    await api(`/kb/kbs/${selectedId.value}/documents`, {
      method: 'POST',
      body: JSON.stringify(docForm.value),
    })
    showAddDoc.value = false
    docForm.value = { title: '', content: '', filename: '' }
    await loadKbs()
    await openKb(selectedId.value)
    notify('文档已入库并切片')
  } catch (exc) {
    error.value = exc instanceof ApiError ? exc.message : '上传失败'
  } finally {
    saving.value = false
  }
}

async function uploadOne(job: UploadJob): Promise<void> {
  const file = uploadFilesById.get(job.id)
  if (!file || job.status === 'cancelled') return
  job.status = 'uploading'
  uploadPanelOpen.value = true
  await new Promise<void>((resolve) => {
    const xhr = new XMLHttpRequest()
    uploadControllers.set(job.id, xhr)
    xhr.open('POST', `${getApiBase()}/kb/kbs/${selectedId.value}/upload`)
    xhr.setRequestHeader('Authorization', `Bearer ${getToken()}`)
    xhr.upload.onprogress = event => { if (event.lengthComputable) job.loaded = Math.min(event.loaded, job.size) }
    xhr.upload.onload = () => { if (job.status === 'uploading') job.status = 'processing' }
    xhr.onload = () => {
      uploadControllers.delete(job.id)
      try {
        const data = JSON.parse(xhr.responseText || '{}')
        if (xhr.status >= 200 && xhr.status < 300) {
          job.loaded = job.size
          job.status = 'done'
        } else {
          job.status = 'error'
          job.error = data.message || `上传失败（${xhr.status}）`
        }
      } catch {
        job.status = 'error'
        job.error = '服务端返回格式无法识别'
      }
      resolve()
    }
    xhr.onerror = () => { uploadControllers.delete(job.id); job.status = 'error'; job.error = '网络连接失败'; resolve() }
    xhr.onabort = () => { uploadControllers.delete(job.id); job.status = 'cancelled'; resolve() }
    const form = new FormData()
    form.append('file', file)
    form.append('ai_index', String(aiIndex.value))
    form.append('allow_external_model', String(allowExternal.value))
    xhr.send(form)
  })
}

async function runUploadBatch(jobs: UploadJob[]): Promise<void> {
  if (!jobs.length) return
  uploading.value = true
  let cursor = 0
  async function worker(): Promise<void> {
    while (cursor < jobs.length) {
      const job = jobs[cursor++]
      if (job.status !== 'cancelled') await uploadOne(job)
    }
  }
  await Promise.all([worker(), worker()])
  uploading.value = false
  uploadControllers.clear()
  await loadKbs()
  await openKb(selectedId.value)
  const done = jobs.filter(job => job.status === 'done').length
  const failed = jobs.filter(job => job.status === 'error').length
  if (done) notify(`${done} 个文档已上传并处理${failed ? `，${failed} 个失败` : ''}`)
}

async function uploadDocuments(files: File[]): Promise<void> {
  if (!files.length || !selectedId.value || uploading.value) return
  const jobs = files.map((file, index): UploadJob => {
    const id = `${Date.now()}-${index}-${Math.random().toString(36).slice(2, 8)}`
    uploadFilesById.set(id, file)
    return { id, name: file.name, size: file.size, loaded: 0, status: 'queue' }
  })
  uploadJobs.value = [...uploadJobs.value, ...jobs]
  uploadPanelOpen.value = true
  await runUploadBatch(uploadJobs.value.slice(-jobs.length))
}

function stopUploads(): void {
  uploadJobs.value.forEach(job => { if (['queue', 'uploading', 'processing'].includes(job.status)) job.status = 'cancelled' })
  uploadControllers.forEach(xhr => xhr.abort())
  uploadControllers.clear()
  uploading.value = false
}

function clearFinishedUploads(): void {
  uploadJobs.value = uploadJobs.value.filter(job => !['done', 'cancelled'].includes(job.status))
  if (!uploadJobs.value.length) uploadPanelOpen.value = false
}

async function retryUpload(job: UploadJob): Promise<void> {
  if (uploading.value) return
  job.loaded = 0
  job.error = ''
  job.status = 'queue'
  await runUploadBatch([job])
}

async function uploadDocument(event: Event): Promise<void> {
  const input = event.target as HTMLInputElement
  const files = Array.from(input.files || [])
  input.value = ''
  await uploadDocuments(files)
}

function onDrop(event: DragEvent): void {
  dragActive.value = false
  void uploadDocuments(Array.from(event.dataTransfer?.files || []))
}

const router = useRouter()

function isImageName(name: string): boolean {
  return /\.(png|jpe?g|webp|bmp|gif|tiff?)$/i.test(name || '')
}

function openOriginal(doc: { id?: string; url?: string; title?: string; filename?: string }): void {
  if (!doc.url) return
  preview.value = { url: doc.url, name: doc.filename || doc.title || 'document', docId: doc.id }
}

function analyzeInAi(doc: { id: string }): void {
  preview.value = null
  docView.value = null
  void router.push({ path: '/apps/ai', query: { kb_image: doc.id } })
}

function sourceLabel(doc: { source_metadata?: DocItem['source_metadata'] }): string {
  const source = doc.source_metadata
  if (!source?.conversation_title) return ''
  const sender = source.sender_name ? `${source.sender_name} 发送` : ''
  const date = source.uploaded_at ? new Date(source.uploaded_at).toLocaleString('zh-CN', { month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit' }) : ''
  return `来自「${source.conversation_title}」${sender ? ` · ${sender}` : ''}${date ? ` · ${date}` : ''}`
}

function documentMenu(doc: DocItem): ContextMenuItem[] {
  return [
    { id: 'text', label: '查看提取正文', icon: 'file-text', action: () => viewDoc(doc.id) },
    ...(doc.url ? [{ id: 'original', label: '打开原始文档', icon: 'arrow-up-right', action: () => openOriginal(doc) }] : []),
    ...(isImageName(doc.filename || doc.title) ? [{ id: 'analyze', label: '用 AI 分析照片', icon: 'sparkles', action: () => analyzeInAi(doc) }] : []),
    { id: 'copy', label: '复制文档标题', icon: 'copy', action: () => copyText(doc.title) },
  ]
}
async function viewDoc(id: string): Promise<void> {
  try {
    const doc = await api<{ id: string; title: string; text_content: string; url?: string; filename?: string; error?: string; ai_index: boolean; allow_external_model: boolean; source_metadata?: DocItem['source_metadata'] }>(`/kb/documents/${id}`)
    docView.value = { id: doc.id, title: doc.title, text: doc.text_content, url: doc.url, filename: doc.filename, error: doc.error, ai_index: doc.ai_index, allow_external_model: doc.allow_external_model, original: Boolean(doc.url), source_metadata: doc.source_metadata }
  } catch (exc) {
    error.value = exc instanceof ApiError ? exc.message : '读取失败'
  }
}

async function saveDocument(): Promise<void> {
  if (!docView.value || saving.value) return
  saving.value = true
  try {
    const current = docView.value
    await api(`/kb/documents/${current.id}`, { method: 'PATCH', body: JSON.stringify({ title: current.title, ...(current.original ? {} : { content: current.text }), ai_index: current.ai_index, allow_external_model: current.allow_external_model }) })
    docView.value = null
    await loadKbs(); await openKb(selectedId.value)
    notify('文档与 AI 策略已更新')
  } catch (exc) { error.value = exc instanceof ApiError ? exc.message : '保存失败' } finally { saving.value = false }
}

function askDeleteKb(): void {
  if (!editingKbId.value) return
  confirmDelete.value = { title: '删除知识库', message: `确定删除“${kbForm.value.name}”及其中全部文档和检索切片吗？\n原始文件也会删除，此操作不可撤销。`, kind: 'kb' }
}

function askDeleteDocument(): void {
  if (!docView.value) return
  confirmDelete.value = { title: '删除文档', message: `确定删除“${docView.value.title}”及其检索切片吗？\n原始文件也会删除，此操作不可撤销。`, kind: 'doc' }
}

async function removeRecord(): Promise<void> {
  if (!confirmDelete.value || deleting.value) return
  deleting.value = true
  const kind = confirmDelete.value.kind
  const id = kind === 'kb' ? editingKbId.value : docView.value?.id
  try {
    if (!id) return
    await api(`/kb/${kind === 'kb' ? 'kbs' : 'documents'}/${id}`, { method: 'DELETE' })
    confirmDelete.value = null
    if (kind === 'kb') {
      showCreateKb.value = false; editingKbId.value = ''; selectedId.value = ''; detail.value = null
      await loadKbs()
    } else {
      docView.value = null
      await loadKbs(); await openKb(selectedId.value)
    }
    notify(kind === 'kb' ? '知识库已删除' : '文档已删除')
  } catch (exc) { confirmDelete.value = null; error.value = exc instanceof ApiError ? exc.message : '删除失败' } finally { deleting.value = false }
}

async function doSearch(): Promise<void> {
  const keyword = searchQuery.value.trim()
  if (!keyword) {
    searched.value = false
    searchResults.value = []
    return
  }
  searching.value = true
  try {
    const params = new URLSearchParams({ q: keyword, limit: '10' })
    const res = await api<{ items: SearchHit[] }>(`/kb/search?${params.toString()}`)
    searchResults.value = res.items
    searched.value = true
  } catch (exc) {
    error.value = exc instanceof ApiError ? exc.message : '检索失败'
  } finally {
    searching.value = false
  }
}

function clearSearch(): void {
  searchQuery.value = ''
  searchResults.value = []
  searched.value = false
}

onMounted(loadKbs)
</script>

<template>
  <div class="page">
    <div class="page-head">
      <div>
        <h1 class="page-title">知识库</h1>
        <p class="page-subtitle">文档切片入库、关键词检索；同一份内容也是 AI 助手与 Agent 工具的知识来源</p>
      </div>
      <button class="btn btn-primary" @click="openKbForm()">
        <Icon name="library" :size="15" />
        新建知识库
      </button>
    </div>

    <div class="search-bar card">
      <Icon name="search" :size="17" class="search-icon" />
      <input
        v-model="searchQuery"
        class="search-input"
        placeholder="在全部知识库中检索，例如：住宿标准、合同模板…"
        @keydown.enter="doSearch"
      />
      <button v-if="searched" class="btn btn-ghost btn-sm" @click="clearSearch">清空</button>
      <button class="btn btn-primary btn-sm" :disabled="!searchQuery.trim() || searching" @click="doSearch">
        {{ searching ? '检索中…' : '检索' }}
      </button>
    </div>

    <div v-if="error" class="alert">{{ error }}</div>

    <div v-if="searched" class="card results">
      <div class="card-head">
        <h2 class="card-title">检索结果</h2>
        <span class="chip chip-neutral">{{ searchResults.length }} 条</span>
      </div>
      <div v-if="!searchResults.length" class="empty">没有命中的切片，换个关键词试试</div>
      <div v-for="hit in searchResults" :key="hit.chunk_id" class="hit" @click="viewDoc(hit.document_id)">
        <div class="hit-head">
          <span class="hit-title">{{ hit.document_title }}</span>
          <span class="chip chip-accent">{{ hit.kb_name }}</span>
          <span class="faint hit-hits num">命中 {{ hit.hits }} 次</span>
        </div>
        <div class="hit-snippet">{{ hit.snippet }}</div>
      </div>
    </div>

    <div class="layout">
      <aside class="card kb-list">
        <div class="card-head">
          <h2 class="card-title">知识库</h2>
          <span class="faint num">{{ kbs.length }}</span>
        </div>
        <div v-if="loading" class="empty">加载中…</div>
        <div v-else-if="!kbs.length" class="empty">还没有知识库</div>
        <button
          v-for="kb in kbs"
          :key="kb.id"
          class="kb-item"
          :class="{ active: kb.id === selectedId }"
          @click="openKb(kb.id)"
        >
          <span class="kb-icon"><Icon name="library" :size="16" /></span>
          <span class="kb-main">
            <span class="kb-name">{{ kb.name }}</span>
            <span class="kb-meta">{{ kb.document_count }} 篇文档 · {{ kb.is_private ? '私有' : '团队共享' }}</span>
          </span>
        </button>
      </aside>

      <section class="card kb-detail" :class="{ 'drag-active': dragActive }" @dragover.prevent="dragActive = true" @dragleave.prevent="dragActive = false" @drop.prevent="onDrop">
        <div v-if="dragActive" class="kb-drop">释放以上传多个文档</div>
        <template v-if="detail">
          <div class="detail-head">
            <div>
              <div class="detail-title">{{ detail.kb.name }}</div>
              <div class="detail-desc">{{ detail.kb.description || '暂无描述' }}</div>
            </div>
            <div class="detail-actions"><button class="btn btn-sm" @click="openKbForm(detail.kb)"><Icon name="edit" :size="14" />知识库设置</button><button class="btn btn-primary btn-sm" :disabled="uploading" @click="uploadInput?.click()"><Icon name="paperclip" :size="14" />{{ uploading ? '上传解析中…' : '上传文档' }}</button><button class="btn btn-sm" @click="showAddDoc = true"><Icon name="file-text" :size="14" />粘贴文本</button><input ref="uploadInput" type="file" multiple hidden accept=".pdf,.doc,.docx,.xls,.xlsx,.xlsm,.ppt,.pptx,.png,.jpg,.jpeg,.webp,.tif,.tiff,.html,.htm,.md,.txt,.csv,.json,.yml,.yaml,.xml,.log,.py,.js,.ts,.sql" @change="uploadDocument" /></div>
          </div>
          <div class="upload-policy"><label><input v-model="aiIndex" type="checkbox" />允许 AI 检索新上传文档</label><label v-if="aiIndex"><input v-model="allowExternal" type="checkbox" />允许发送给外部模型</label><span>支持 Office、PDF、图片、HTML、Markdown 与文本，单文件最大 50MB</span></div>
          <div v-if="!detail.documents.length" class="empty tall">这个知识库还没有文档，点击右上角添加</div>
          <div v-else class="doc-list">
            <button v-for="doc in detail.documents" :key="doc.id" class="doc-row" v-contextmenu="documentMenu(doc)" @click="viewDoc(doc.id)">
              <span class="doc-icon"><Icon name="file-text" :size="16" /></span>
              <span class="doc-main">
                <span class="doc-title">{{ doc.title }}</span>
                <span class="doc-meta">{{ (doc.size / 1024).toFixed(1) }} KB · {{ doc.status === 'ready' ? '已解析' : doc.status === 'partial' ? '部分可检索' : doc.status === 'failed' ? '解析失败' : '解析中' }}<span v-if="doc.ai_index"> · AI 可检索</span> · {{ doc.created_at?.slice(0, 10) }}</span>
                <span v-if="sourceLabel(doc)" class="doc-source">{{ sourceLabel(doc) }}</span>
                <span v-if="doc.error" class="doc-error">{{ doc.error }}</span>
              </span>
              <button v-if="isImageName(doc.filename || doc.title)" class="btn btn-sm kb-ai-btn" title="交给 AI 看图分析" data-testid="kb-doc-analyze" @click.stop="analyzeInAi(doc)">AI 分析</button>
              <button v-if="doc.url" class="btn btn-sm" title="打开原始文档" @click.stop="openOriginal(doc)">原件</button>
              <Icon name="arrow-up-right" :size="14" class="faint" />
            </button>
          </div>
        </template>
        <div v-else class="empty tall">从左侧选择一个知识库</div>
      </section>
    </div>

    <!-- 新建知识库 -->
    <Teleport to="body">
      <div v-if="showCreateKb" class="modal-backdrop" @mousedown.self="showCreateKb = false">
        <div class="modal">
          <div class="modal-head">
            <h2>{{ editingKbId ? '浏览与编辑知识库' : '新建知识库' }}</h2>
            <button class="icon-btn" @click="showCreateKb = false"><Icon name="x" :size="16" /></button>
          </div>
          <div class="modal-body">
            <label class="field"><span>名称 *</span><input v-model="kbForm.name" placeholder="例如：公司制度库" /></label>
            <label class="field"><span>描述</span><textarea v-model="kbForm.description" rows="2" /></label>
            <label class="check"><input v-model="kbForm.is_private" type="checkbox" /> 私有知识库（仅自己可见，系统管理员也不能绕过）</label>
            <label class="check"><input v-model="kbForm.allow_external_model" type="checkbox" /> 允许将获准文档发送给外部模型</label>
          </div>
          <div class="modal-foot record-actions">
            <button v-if="editingKbId" class="btn btn-danger danger-zone" @click="askDeleteKb"><Icon name="trash" :size="13" />删除知识库</button>
            <button class="btn" @click="showCreateKb = false">取消</button>
            <button class="btn btn-primary" :disabled="!kbForm.name.trim() || saving" @click="saveKb">{{ editingKbId ? '保存设置' : '创建' }}</button>
          </div>
        </div>
      </div>
    </Teleport>

    <!-- 添加文档 -->
    <Teleport to="body">
      <div v-if="showAddDoc" class="modal-backdrop" @mousedown.self="showAddDoc = false">
        <div class="modal wide">
          <div class="modal-head">
            <h2>添加文档</h2>
            <button class="icon-btn" @click="showAddDoc = false"><Icon name="x" :size="16" /></button>
          </div>
          <div class="modal-body">
            <label class="field"><span>标题 *</span><input v-model="docForm.title" placeholder="文档标题" /></label>
            <label class="field">
              <span>正文 *</span>
              <textarea v-model="docForm.content" rows="10" placeholder="粘贴文本内容（Markdown / 纯文本）" />
            </label>
          </div>
          <div class="modal-foot">
            <button class="btn" @click="showAddDoc = false">取消</button>
            <button class="btn btn-primary" :disabled="!docForm.title.trim() || !docForm.content.trim() || saving" @click="addDoc">
              {{ saving ? '入库中…' : '入库并切片' }}
            </button>
          </div>
        </div>
      </div>
    </Teleport>

    <!-- 文档正文 -->
    <Teleport to="body">
      <div v-if="docView" class="modal-backdrop" @mousedown.self="docView = null">
        <div class="modal wide">
          <div class="modal-head">
            <div><h2>{{ docView.title }}</h2><small v-if="sourceLabel(docView)" class="doc-source">{{ sourceLabel(docView) }}</small></div>
            <div><button v-if="isImageName(docView.filename || docView.title)" class="btn btn-sm btn-primary" @click="analyzeInAi(docView)"><Icon name="sparkles" :size="13" />用 AI 分析照片</button><button v-if="docView.url" class="btn btn-sm" @click="openOriginal(docView)">打开原件</button><button class="icon-btn" @click="docView = null"><Icon name="x" :size="16" /></button></div>
          </div>
          <div class="modal-body document-editor">
            <label class="field"><span>文档标题</span><input v-model="docView.title" /></label>
            <div v-if="docView.error" class="doc-error modal-parse-error">{{ docView.error }}</div>
            <label class="field"><span>{{ docView.original ? '提取正文（原始文件不可直接改写）' : '文档正文' }}</span><textarea v-model="docView.text" rows="14" :disabled="docView.original" :placeholder="docView.original ? '该文档未提取到正文，请打开原件查看。' : '输入文档正文'" /></label>
            <div class="document-policy"><label class="check"><input v-model="docView.ai_index" type="checkbox" />允许 AI 检索</label><label class="check"><input v-model="docView.allow_external_model" type="checkbox" />允许发送给外部模型</label></div>
          </div>
          <div class="modal-foot record-actions"><button class="btn btn-danger danger-zone" @click="askDeleteDocument"><Icon name="trash" :size="13" />删除文档</button><button class="btn" @click="docView = null">取消</button><button class="btn btn-primary" :disabled="saving || !docView.title.trim() || (!docView.original && !docView.text.trim())" @click="saveDocument">保存修改</button></div>
        </div>
      </div>
    </Teleport>

    <ConfirmDialog v-if="confirmDelete" :title="confirmDelete.title" :message="confirmDelete.message" :busy="deleting" @cancel="confirmDelete = null" @confirm="removeRecord" />
    <UploadProgressPanel v-model:open="uploadPanelOpen" :jobs="uploadJobs" @stop="stopUploads" @clear="clearFinishedUploads" @retry="retryUpload" />
    <FilePreviewDialog :file="preview" @close="preview = null" @ask-ai="id => analyzeInAi({ id })" />
    <Transition name="toast">
      <div v-if="toast" class="toast">{{ toast }}</div>
    </Transition>
  </div>
</template>

<style scoped>
.kb-detail { position: relative; }
.kb-detail.drag-active { outline: 2px dashed var(--accent); outline-offset: 3px; }
.kb-drop { position: absolute; inset: 0; z-index: 10; display: grid; place-items: center; border-radius: var(--radius-lg); background: var(--accent-soft); color: var(--accent); font-size: 14px; pointer-events: none; }
.detail-actions { display: flex; flex-wrap: wrap; gap: 7px; }
.record-actions { position: sticky; bottom: 0; background: var(--bg-surface); }
.danger-zone { margin-right: auto; }
.btn-danger { border-color: var(--danger); background: var(--danger-soft); color: var(--danger); }
.document-editor { display: flex; flex-direction: column; gap: 13px; }
.document-editor textarea { width: 100%; resize: vertical; padding: 12px; border: 1px solid var(--border); border-radius: var(--radius-md); background: var(--bg-surface); color: var(--text-primary); font: 12px/1.8 var(--font-mono); }
.document-editor input { min-height: 36px; padding: 7px 10px; border: 1px solid var(--border); border-radius: var(--radius-md); background: var(--bg-surface); color: var(--text-primary); }
.document-policy { display: flex; flex-wrap: wrap; gap: 18px; color: var(--text-secondary); font-size: var(--text-sm); }
.upload-policy { display: flex; align-items: center; flex-wrap: wrap; gap: 14px; padding: 10px 18px; border-bottom: 1px solid var(--border-subtle); background: var(--bg-subtle); color: var(--text-secondary); font-size: 11px; }
.upload-policy label { display: flex; align-items: center; gap: 5px; }
.upload-policy > span { margin-left: auto; color: var(--text-tertiary); font-size: 10px; }
.doc-source { display: block; margin-top: 3px; color: var(--accent); font-size: 9px; }
.doc-error { display: block; margin-top: 4px; color: var(--warning); font-size: 10px; }
.modal-parse-error { margin: 14px 18px 0; padding: 10px; border-radius: var(--radius-md); background: var(--warning-soft); }
.search-bar {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 10px 14px;
  margin-bottom: var(--space-4);
}

.search-icon {
  color: var(--text-tertiary);
}

.search-input {
  flex: 1;
  border: none;
  outline: none;
  background: transparent;
  font-size: var(--text-md);
  height: 32px;
}

.alert {
  margin-bottom: var(--space-4);
  padding: 8px 12px;
  border-radius: var(--radius-sm);
  background: var(--danger-soft);
  color: var(--danger);
  font-size: var(--text-sm);
}

.layout {
  display: grid;
  grid-template-columns: minmax(260px, 320px) minmax(0, 1fr);
  gap: var(--space-4);
  align-items: start;
}

.kb-list {
  overflow: hidden;
}

.kb-item {
  display: flex;
  align-items: center;
  gap: 10px;
  width: 100%;
  padding: 11px var(--space-4);
  border: none;
  border-bottom: 1px solid var(--border-subtle);
  background: transparent;
  text-align: left;
}

.kb-item:hover {
  background: var(--bg-hover);
}

.kb-item.active {
  background: var(--accent-soft);
}

.kb-icon {
  width: 30px;
  height: 30px;
  display: grid;
  place-items: center;
  border-radius: var(--radius-sm);
  background: var(--bg-muted);
  color: var(--text-secondary);
  flex: none;
}

.kb-item.active .kb-icon {
  background: var(--bg-surface);
  color: var(--accent);
}

.kb-main {
  display: flex;
  flex-direction: column;
  min-width: 0;
}

.kb-name {
  font-weight: 600;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.kb-meta {
  font-size: var(--text-xs);
  color: var(--text-tertiary);
}

.detail-head {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  gap: 16px;
  padding: var(--space-4) var(--space-5);
  border-bottom: 1px solid var(--border-subtle);
}

.detail-title {
  font-size: var(--text-lg);
  font-weight: 650;
}

.detail-desc {
  margin-top: 3px;
  color: var(--text-secondary);
  font-size: var(--text-sm);
}

.kb-ai-btn { color: var(--accent); border-color: var(--accent-soft); flex: none; }
.doc-list {
  padding: 6px;
}

@media (min-width: 1500px) {
  .doc-list {
    display: grid;
    grid-template-columns: repeat(auto-fill, minmax(380px, 1fr));
    gap: 6px;
  }

  .doc-row {
    border: 1px solid var(--border-subtle);
  }
}

.doc-row {
  display: flex;
  align-items: center;
  gap: 12px;
  width: 100%;
  padding: 10px 12px;
  border: none;
  border-radius: var(--radius-md);
  background: transparent;
  text-align: left;
}

.doc-row:hover {
  background: var(--bg-hover);
}

.doc-icon {
  width: 32px;
  height: 32px;
  display: grid;
  place-items: center;
  border-radius: var(--radius-sm);
  background: var(--bg-muted);
  color: var(--text-secondary);
  flex: none;
}

.doc-main {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
}

.doc-title {
  font-weight: 550;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.doc-meta {
  font-size: var(--text-xs);
  color: var(--text-tertiary);
}

.results {
  margin-bottom: var(--space-4);
}

.hit {
  padding: 12px var(--space-5);
  border-bottom: 1px solid var(--border-subtle);
  cursor: pointer;
}

.hit:hover {
  background: var(--bg-hover);
}

.hit:last-child {
  border-bottom: none;
}

.hit-head {
  display: flex;
  align-items: center;
  gap: 8px;
}

.hit-title {
  font-weight: 600;
}

.hit-hits {
  margin-left: auto;
  font-size: var(--text-xs);
}

.hit-snippet {
  margin-top: 6px;
  color: var(--text-secondary);
  line-height: 1.65;
  white-space: pre-wrap;
}

.empty {
  padding: 28px 20px;
  text-align: center;
  color: var(--text-tertiary);
  font-size: var(--text-sm);
}

.empty.tall {
  padding: 72px 20px;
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
  width: min(460px, 100%);
  background: var(--bg-surface);
  border-radius: var(--radius-lg);
  border: 1px solid var(--border);
  box-shadow: var(--shadow-lg);
  animation: pop-in var(--dur-base) var(--ease-standard);
}

.modal.wide {
  width: min(720px, 100%);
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

.modal-body {
  padding: var(--space-5);
  display: flex;
  flex-direction: column;
  gap: 14px;
}

.field {
  display: flex;
  flex-direction: column;
  gap: 6px;
  font-size: var(--text-sm);
  color: var(--text-secondary);
}

.field input,
.field textarea {
  border: 1px solid var(--border);
  border-radius: var(--radius-sm);
  background: var(--bg-surface);
  padding: 8px 10px;
  font-size: var(--text-base);
  color: var(--text-primary);
  font-family: inherit;
  resize: vertical;
}

.field input:focus,
.field textarea:focus {
  outline: none;
  border-color: var(--accent);
  box-shadow: 0 0 0 3px var(--accent-soft);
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

.doc-text {
  padding: var(--space-5);
  max-height: 60vh;
  overflow-y: auto;
  white-space: pre-wrap;
  line-height: 1.75;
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

@media (max-width: 1100px) {
  .layout {
    grid-template-columns: 1fr;
  }
}
</style>
