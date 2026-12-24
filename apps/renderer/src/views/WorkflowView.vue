<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'

import { api, ApiError } from '../api/client'
import Icon from '../components/Icon.vue'
import FlowDesigner from '../components/FlowDesigner.vue'

interface WfDefinition {
  id: string
  name: string
  description: string
  category: string
  status: string
  graph: { nodes?: { id: string; type: string; config?: Record<string, unknown> }[]; edges?: unknown[] }
  created_at: string | null
}

interface WfTask {
  id: string
  instance_id: string
  node_id: string
  node_name: string
  assignee_id: string
  status: string
  decision: string
  comment: string
  created_at: string | null
  instance_title?: string
  display_no?: string
}

interface WfInstance {
  id: string
  display_no: string
  definition_id: string
  title: string
  status: string
  created_by: string
  created_at: string | null
  finished_at: string | null
}

interface WfDetail {
  instance: WfInstance
  definition_name: string
  tasks: WfTask[]
  timeline: { id: string; node_name: string; action: string; comment: string; created_at: string | null; actor_id: string }[]
}

interface Stats {
  my_instances: number
  my_todo: number
  definitions: number
}

interface FormSchemaField {
  key: string
  label: string
  type: string
  required?: boolean
  options?: string[]
}

type Tab = 'todo' | 'mine' | 'templates' | 'designer'

const tabs: { id: Tab; label: string }[] = [
  { id: 'todo', label: '待我审批' },
  { id: 'mine', label: '我的申请' },
  { id: 'designer', label: '流程设计' },
  { id: 'templates', label: '流程模板' },
]
const tab = ref<Tab>('todo')
const loading = ref(false)
const error = ref('')
const toast = ref('')

const stats = ref<Stats | null>(null)
const tasks = ref<WfTask[]>([])
const instances = ref<WfInstance[]>([])
const definitions = ref<WfDefinition[]>([])
const detail = ref<WfDetail | null>(null)

const decisionTarget = ref<WfTask | null>(null)
const decisionComment = ref('')
const showStart = ref(false)
const startForm = ref({ definition_id: '', title: '', amount: 0 })
const startFormData = ref<Record<string, any>>({})

const startDefinition = computed(() => definitions.value.find((d) => d.id === startForm.value.definition_id))
const startFields = computed<FormSchemaField[]>(() => ((startDefinition.value as any)?.form_schema || []) as FormSchemaField[])

watch(
  () => startForm.value.definition_id,
  () => {
    const next: Record<string, any> = {}
    for (const field of startFields.value) {
      next[field.key] = field.type === 'boolean' ? false : field.type === 'number' ? null : ''
    }
    startFormData.value = next
  },
)

const statusLabel: Record<string, string> = { running: '进行中', approved: '已通过', rejected: '已驳回', cancelled: '已撤销' }
const statusTone: Record<string, string> = { running: 'chip-accent', approved: 'chip-success', rejected: 'chip-danger', cancelled: 'chip-neutral' }
const actionLabel: Record<string, string> = { start: '发起', approve: '通过', approved: '通过', reject: '驳回', rejected: '驳回', condition: '条件', cc: '抄送' }

const publishedDefinitions = computed(() => definitions.value.filter((d) => d.status === 'published'))

function notify(message: string): void {
  toast.value = message
  window.setTimeout(() => (toast.value = ''), 2200)
}

async function loadAll(): Promise<void> {
  loading.value = true
  error.value = ''
  try {
    const [s, t, i, d] = await Promise.all([
      api<Stats>('/workflow/stats'),
      api<{ items: WfTask[] }>('/workflow/tasks?status=pending'),
      api<{ items: WfInstance[] }>('/workflow/instances?scope=mine'),
      api<{ items: WfDefinition[] }>('/workflow/definitions'),
    ])
    stats.value = s
    tasks.value = t.items
    instances.value = i.items
    definitions.value = d.items
  } catch (exc) {
    error.value = exc instanceof ApiError ? exc.message : '加载失败'
  } finally {
    loading.value = false
  }
}

async function openDetail(id: string): Promise<void> {
  try {
    detail.value = await api<WfDetail>(`/workflow/instances/${id}`)
  } catch (exc) {
    error.value = exc instanceof ApiError ? exc.message : '加载详情失败'
  }
}

function askDecision(task: WfTask): void {
  decisionTarget.value = task
  decisionComment.value = ''
}

async function decide(approve: boolean): Promise<void> {
  const task = decisionTarget.value
  if (!task) return
  try {
    await api(`/workflow/tasks/${task.id}/decide`, {
      method: 'POST',
      body: JSON.stringify({ approve, comment: decisionComment.value }),
    })
    decisionTarget.value = null
    notify(approve ? '已通过' : '已驳回')
    await loadAll()
  } catch (exc) {
    error.value = exc instanceof ApiError ? exc.message : '操作失败'
  }
}

async function startInstance(): Promise<void> {
  if (!startForm.value.definition_id || !startForm.value.title.trim()) return
  try {
    await api('/workflow/instances', {
      method: 'POST',
      body: JSON.stringify({
        definition_id: startForm.value.definition_id,
        title: startForm.value.title.trim(),
        form_data: startFields.value.length ? startFormData.value : { amount: Number(startForm.value.amount || 0) },
      }),
    })
    showStart.value = false
    startForm.value = { definition_id: '', title: '', amount: 0 }
    notify('申请已发起')
    tab.value = 'mine'
    await loadAll()
  } catch (exc) {
    error.value = exc instanceof ApiError ? exc.message : '发起失败'
  }
}

async function publish(def: WfDefinition): Promise<void> {
  try {
    await api(`/workflow/definitions/${def.id}`, { method: 'PUT', body: JSON.stringify({ status: 'published' }) })
    notify('模板已发布')
    await loadAll()
  } catch (exc) {
    error.value = exc instanceof ApiError ? exc.message : '发布失败'
  }
}

function formatTime(value: string | null): string {
  return value ? value.slice(0, 16).replace('T', ' ') : ''
}

onMounted(loadAll)
</script>

<template>
  <div class="page">
    <div class="page-head">
      <div>
        <h1 class="page-title">流程</h1>
        <p class="page-subtitle">审批流程：条件分支、或签 / 会签 / 依次，申请与待办在一处处理</p>
      </div>
      <div class="head-actions">
        <button class="btn" @click="showStart = true">
          <Icon name="git-branch" :size="15" />
          发起申请
        </button>
        <button class="btn btn-primary" @click="tab = 'designer'">
          新建流程模板
        </button>
      </div>
    </div>

    <div v-if="error" class="alert">{{ error }}</div>

    <div v-if="stats" class="stats">
      <div class="card stat">
        <div class="stat-label">待我审批</div>
        <div class="stat-value num">{{ stats.my_todo }}</div>
        <div class="stat-hint">需要你处理的流程任务</div>
      </div>
      <div class="card stat">
        <div class="stat-label">我的申请</div>
        <div class="stat-value num">{{ stats.my_instances }}</div>
        <div class="stat-hint">我发起的流程</div>
      </div>
      <div class="card stat">
        <div class="stat-label">流程模板</div>
        <div class="stat-value num">{{ stats.definitions }}</div>
        <div class="stat-hint">已发布 {{ publishedDefinitions.length }} 个</div>
      </div>
    </div>

    <div class="tabs">
      <button v-for="item in tabs" :key="item.id" class="tab" :class="{ active: tab === item.id }" @click="tab = item.id">
        {{ item.label }}
      </button>
    </div>

    <div v-if="loading" class="card state">加载中…</div>

    <!-- 待我审批 -->
    <div v-else-if="tab === 'todo'" class="card">
      <div v-if="!tasks.length" class="state">
        <div class="state-title">没有待处理的审批</div>
        <div class="state-sub">新的审批任务会出现在这里</div>
      </div>
      <div v-for="task in tasks" :key="task.id" class="task-row">
        <span class="task-icon"><Icon name="clipboard-check" :size="18" /></span>
        <div class="task-main" @click="openDetail(task.instance_id)">
          <div class="task-title">{{ task.instance_title || '流程申请' }} <span class="faint mono">{{ task.display_no }}</span></div>
          <div class="task-meta">{{ task.node_name }} · {{ formatTime(task.created_at) }}</div>
        </div>
        <div class="task-actions">
          <button class="btn btn-primary btn-sm" @click="askDecision(task)">处理</button>
        </div>
      </div>
    </div>

    <!-- 可视化流程设计器 -->
    <div v-else-if="tab === 'designer'" class="designer-tab">
      <FlowDesigner @saved="loadAll" />
    </div>

    <!-- 我的申请 -->
    <div v-else-if="tab === 'mine'" class="card">
      <div v-if="!instances.length" class="state">
        <div class="state-title">还没有发起的申请</div>
        <div class="state-sub">点击右上角「发起申请」创建第一条</div>
      </div>
      <button v-for="inst in instances" :key="inst.id" class="inst-row" @click="openDetail(inst.id)">
        <span class="inst-no mono">{{ inst.display_no }}</span>
        <span class="inst-title">{{ inst.title }}</span>
        <span class="chip" :class="statusTone[inst.status] || 'chip-neutral'">{{ statusLabel[inst.status] || inst.status }}</span>
        <span class="faint inst-time">{{ formatTime(inst.created_at) }}</span>
      </button>
    </div>

    <!-- 模板 -->
    <div v-else class="card">
      <div v-if="!definitions.length" class="state">
        <div class="state-title">还没有流程模板</div>
        <div class="state-sub">新建模板并发布后即可发起申请</div>
      </div>
      <div v-for="def in definitions" :key="def.id" class="def-row">
        <div>
          <div class="def-title">
            {{ def.name }}
            <span class="chip" :class="def.status === 'published' ? 'chip-success' : 'chip-neutral'">
              {{ def.status === 'published' ? '已发布' : '草稿' }}
            </span>
          </div>
          <div class="def-meta">{{ def.description || '暂无描述' }} · {{ (def.graph.nodes || []).length }} 个节点</div>
        </div>
        <button v-if="def.status !== 'published'" class="btn btn-sm" @click="publish(def)">发布</button>
      </div>
    </div>

    <!-- 审批弹窗 -->
    <Teleport to="body">
      <div v-if="decisionTarget" class="modal-backdrop" @mousedown.self="decisionTarget = null">
        <div class="modal">
          <div class="modal-head">
            <h2>处理审批 · {{ decisionTarget.node_name }}</h2>
            <button class="icon-btn" @click="decisionTarget = null"><Icon name="x" :size="16" /></button>
          </div>
          <div class="modal-body">
            <div class="kv"><span>申请</span><span>{{ decisionTarget.instance_title }}</span></div>
            <div class="kv"><span>单号</span><span class="mono">{{ decisionTarget.display_no }}</span></div>
            <label class="field"><span>审批意见</span><textarea v-model="decisionComment" rows="3" placeholder="可选" /></label>
          </div>
          <div class="modal-foot">
            <button class="btn" @click="decisionTarget = null">取消</button>
            <button class="btn btn-danger-outline" @click="decide(false)">驳回</button>
            <button class="btn btn-primary" @click="decide(true)">通过</button>
          </div>
        </div>
      </div>
    </Teleport>

    <!-- 发起申请 -->
    <Teleport to="body">
      <div v-if="showStart" class="modal-backdrop" @mousedown.self="showStart = false">
        <div class="modal">
          <div class="modal-head">
            <h2>发起申请</h2>
            <button class="icon-btn" @click="showStart = false"><Icon name="x" :size="16" /></button>
          </div>
          <div class="modal-body">
            <label class="field">
              <span>流程模板</span>
              <select v-model="startForm.definition_id">
                <option v-if="!publishedDefinitions.length" value="">暂无已发布模板，请先在「流程模板」发布</option>
                <option v-for="d in publishedDefinitions" :key="d.id" :value="d.id">{{ d.name }}</option>
              </select>
            </label>
            <label class="field"><span>申请标题 *</span><input v-model="startForm.title" placeholder="例如：12 月差旅报销" /></label>
            <label v-if="!startFields.length" class="field">
              <span>金额（用于条件分支与审批人）</span>
              <input v-model.number="startForm.amount" type="number" placeholder="0" />
            </label>
            <template v-for="field in startFields" :key="field.key">
              <label class="field">
                <span>{{ field.label }}<span v-if="field.required"> *</span></span>
                <textarea v-if="field.type === 'textarea'" v-model="startFormData[field.key]" rows="3" />
                <select v-else-if="field.type === 'select'" v-model="startFormData[field.key]">
                  <option value="">请选择</option>
                  <option v-for="option in field.options" :key="option" :value="option">{{ option }}</option>
                </select>
                <label v-else-if="field.type === 'boolean'" class="check"><input v-model="startFormData[field.key]" type="checkbox" />是</label>
                <input
                  v-else
                  v-model="startFormData[field.key]"
                  :type="field.type === 'number' ? 'number' : field.type === 'date' ? 'date' : field.type === 'datetime' ? 'datetime-local' : 'text'"
                  :required="field.required"
                />
              </label>
            </template>
          </div>
          <div class="modal-foot">
            <button class="btn" @click="showStart = false">取消</button>
            <button class="btn btn-primary" :disabled="!startForm.definition_id || !startForm.title.trim()" @click="startInstance">
              提交申请
            </button>
          </div>
        </div>
      </div>
    </Teleport>

    <!-- 流程详情 -->
    <Teleport to="body">
      <div v-if="detail" class="modal-backdrop" @mousedown.self="detail = null">
        <div class="modal wide">
          <div class="modal-head">
            <h2>{{ detail.instance.title }} <span class="faint mono">{{ detail.instance.display_no }}</span></h2>
            <button class="icon-btn" @click="detail = null"><Icon name="x" :size="16" /></button>
          </div>
          <div class="detail-body">
            <div class="kv"><span>模板</span><span>{{ detail.definition_name }}</span></div>
            <div class="kv"><span>状态</span><span class="chip" :class="statusTone[detail.instance.status] || 'chip-neutral'">{{ statusLabel[detail.instance.status] || detail.instance.status }}</span></div>
            <div class="section-title">审批记录</div>
            <div v-for="t in detail.tasks" :key="t.id" class="detail-task">
              <span>{{ t.node_name }}</span>
              <span class="chip" :class="t.decision === 'approved' ? 'chip-success' : t.decision === 'rejected' ? 'chip-danger' : 'chip-neutral'">
                {{ t.decision === 'approved' ? '通过' : t.decision === 'rejected' ? '驳回' : t.status === 'pending' ? '待处理' : '已跳过' }}
              </span>
              <span class="faint">{{ t.comment }}</span>
            </div>
            <div class="section-title">时间线</div>
            <div v-for="e in detail.timeline" :key="e.id" class="timeline">
              <span class="dot" />
              <span>{{ e.node_name || '流程' }} · {{ actionLabel[e.action] || e.action }}</span>
              <span class="faint">{{ e.comment }}</span>
              <span class="faint time">{{ formatTime(e.created_at) }}</span>
            </div>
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
/* 设计器需要固定可视高度，内容区不再按正文自然高度撑开 */
.designer-tab {
  height: calc(100vh - 250px);
  min-height: 660px;
}

.head-actions {
  display: flex;
  gap: 8px;
}

.alert {
  margin-bottom: var(--space-4);
  padding: 8px 12px;
  border-radius: var(--radius-sm);
  background: var(--danger-soft);
  color: var(--danger);
  font-size: var(--text-sm);
}

.stats {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: var(--space-4);
  margin-bottom: var(--space-4);
}

.stat {
  padding: var(--space-4) var(--space-5);
}

.stat-label {
  font-size: var(--text-sm);
  color: var(--text-secondary);
}

.stat-value {
  font-size: 24px;
  font-weight: 650;
  letter-spacing: -0.02em;
  margin: 4px 0 2px;
}

.stat-hint {
  font-size: var(--text-xs);
  color: var(--text-tertiary);
}

.tabs {
  display: flex;
  gap: 4px;
  margin-bottom: var(--space-4);
}

.tab {
  height: 30px;
  padding: 0 12px;
  border-radius: var(--radius-full);
  border: 1px solid var(--border);
  background: var(--bg-surface);
  color: var(--text-secondary);
  font-size: var(--text-sm);
  font-weight: 500;
}

.tab.active {
  background: var(--accent-soft);
  border-color: transparent;
  color: var(--accent);
}

.task-row,
.def-row {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 13px var(--space-5);
  border-bottom: 1px solid var(--border-subtle);
}

.task-row:last-child,
.def-row:last-child,
.inst-row:last-child {
  border-bottom: none;
}

.task-icon {
  width: 34px;
  height: 34px;
  flex: none;
  display: grid;
  place-items: center;
  border-radius: var(--radius-md);
  background: var(--accent-soft);
  color: var(--accent);
}

.task-main {
  flex: 1;
  min-width: 0;
  cursor: pointer;
}

.task-title {
  font-weight: 600;
}

.task-meta {
  margin-top: 2px;
  font-size: var(--text-xs);
  color: var(--text-tertiary);
}

.inst-row {
  display: flex;
  align-items: center;
  gap: 12px;
  width: 100%;
  padding: 12px var(--space-5);
  border: none;
  border-bottom: 1px solid var(--border-subtle);
  background: transparent;
  text-align: left;
}

.inst-row:hover {
  background: var(--bg-hover);
}

.inst-no {
  color: var(--text-tertiary);
  font-size: var(--text-xs);
  width: 120px;
  flex: none;
}

.inst-title {
  flex: 1;
  font-weight: 550;
}

.inst-time {
  width: 110px;
  text-align: right;
  font-size: var(--text-xs);
}

.def-title {
  display: flex;
  align-items: center;
  gap: 8px;
  font-weight: 600;
}

.def-meta {
  margin-top: 2px;
  font-size: var(--text-xs);
  color: var(--text-tertiary);
}

.def-row > div:first-child {
  flex: 1;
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
  width: min(680px, 100%);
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
.field select,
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
.field select:focus,
.field textarea:focus {
  outline: none;
  border-color: var(--accent);
  box-shadow: 0 0 0 3px var(--accent-soft);
}

.mono-input {
  font-family: var(--font-mono) !important;
  font-size: var(--text-xs) !important;
}

.two {
  display: flex;
  gap: 12px;
}

.hint {
  font-size: var(--text-xs);
  color: var(--text-tertiary);
}

.modal-foot {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
  padding: var(--space-4) var(--space-5);
  border-top: 1px solid var(--border-subtle);
}

.btn-danger-outline {
  color: var(--danger);
  border-color: var(--danger);
  background: transparent;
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

.detail-task {
  display: flex;
  align-items: center;
  gap: 10px;
  font-size: var(--text-sm);
}

.timeline {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: var(--text-sm);
  color: var(--text-secondary);
}

.dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: var(--accent);
  flex: none;
}

.time {
  margin-left: auto;
  font-size: var(--text-xs);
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
