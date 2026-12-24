<script setup lang="ts">
import { onMounted, ref } from 'vue'

import { api, ApiError } from '../api/client'
import Icon from '../components/Icon.vue'

interface KB {
  id: string
  name: string
  description: string
  is_private: boolean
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

const showCreateKb = ref(false)
const kbForm = ref({ name: '', description: '', is_private: false })
const showAddDoc = ref(false)
const docForm = ref({ title: '', content: '', filename: '' })
const docView = ref<{ title: string; text: string } | null>(null)
const saving = ref(false)

function notify(message: string): void {
  toast.value = message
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

async function createKb(): Promise<void> {
  if (!kbForm.value.name.trim() || saving.value) return
  saving.value = true
  try {
    const created = await api<KB>('/kb/kbs', { method: 'POST', body: JSON.stringify(kbForm.value) })
    showCreateKb.value = false
    kbForm.value = { name: '', description: '', is_private: false }
    await loadKbs()
    await openKb(created.id)
    notify('知识库已创建')
  } catch (exc) {
    error.value = exc instanceof ApiError ? exc.message : '创建失败'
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

async function viewDoc(id: string): Promise<void> {
  try {
    const doc = await api<{ title: string; text_content: string }>(`/kb/documents/${id}`)
    docView.value = { title: doc.title, text: doc.text_content }
  } catch (exc) {
    error.value = exc instanceof ApiError ? exc.message : '读取失败'
  }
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
      <button class="btn btn-primary" @click="showCreateKb = true">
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

      <section class="card kb-detail">
        <template v-if="detail">
          <div class="detail-head">
            <div>
              <div class="detail-title">{{ detail.kb.name }}</div>
              <div class="detail-desc">{{ detail.kb.description || '暂无描述' }}</div>
            </div>
            <button class="btn btn-primary btn-sm" @click="showAddDoc = true">
              <Icon name="file-text" :size="14" />
              添加文档
            </button>
          </div>
          <div v-if="!detail.documents.length" class="empty tall">这个知识库还没有文档，点击右上角添加</div>
          <div v-else class="doc-list">
            <button v-for="doc in detail.documents" :key="doc.id" class="doc-row" @click="viewDoc(doc.id)">
              <span class="doc-icon"><Icon name="file-text" :size="16" /></span>
              <span class="doc-main">
                <span class="doc-title">{{ doc.title }}</span>
                <span class="doc-meta">{{ (doc.size / 1024).toFixed(1) }} KB · {{ doc.status === 'ready' ? '已就绪' : doc.status }} · {{ doc.created_at?.slice(0, 10) }}</span>
              </span>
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
            <h2>新建知识库</h2>
            <button class="icon-btn" @click="showCreateKb = false"><Icon name="x" :size="16" /></button>
          </div>
          <div class="modal-body">
            <label class="field"><span>名称 *</span><input v-model="kbForm.name" placeholder="例如：公司制度库" /></label>
            <label class="field"><span>描述</span><textarea v-model="kbForm.description" rows="2" /></label>
            <label class="check"><input v-model="kbForm.is_private" type="checkbox" /> 私有知识库（仅自己可见）</label>
          </div>
          <div class="modal-foot">
            <button class="btn" @click="showCreateKb = false">取消</button>
            <button class="btn btn-primary" :disabled="!kbForm.name.trim() || saving" @click="createKb">创建</button>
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
            <h2>{{ docView.title }}</h2>
            <button class="icon-btn" @click="docView = null"><Icon name="x" :size="16" /></button>
          </div>
          <div class="doc-text">{{ docView.text }}</div>
        </div>
      </div>
    </Teleport>

    <Transition name="toast">
      <div v-if="toast" class="toast">{{ toast }}</div>
    </Transition>
  </div>
</template>

<style scoped>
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
