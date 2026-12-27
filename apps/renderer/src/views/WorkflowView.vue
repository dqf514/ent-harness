<script setup lang="ts">
import { computed, nextTick, onMounted, ref } from 'vue'

import { api, ApiError } from '../api/client'
import AttachmentPanel from '../components/AttachmentPanel.vue'
import FormDataDisplay from '../components/FormDataDisplay.vue'
import Icon from '../components/Icon.vue'
import FlowDesigner from '../components/FlowDesigner.vue'
import WorkflowApply from '../components/WorkflowApply.vue'

interface WfDefinition {
  id: string
  name: string
  description: string
  category: string
  status: string
  settings?: { allow_delegate?: boolean }
  form_schema?: any[]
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
  definition_version?: number
  created_at: string | null
  finished_at: string | null
  form_data?: Record<string, unknown>
  form_schema_snapshot?: any[]
  definition_settings?: { allow_delegate?: boolean; require_comment_approve?: boolean; require_comment_reject?: boolean; allow_resubmit?: boolean }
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

type Tab = 'apply' | 'todo' | 'mine' | 'cc' | 'templates' | 'designer'

const tabs: { id: Tab; label: string }[] = [
  { id: 'apply', label: '发起申请' },
  { id: 'todo', label: '待我审批' },
  { id: 'mine', label: '我的申请' },
  { id: 'cc', label: '抄送我的' },
  { id: 'designer', label: '流程设计' },
  { id: 'templates', label: '流程模板' },
]
const tab = ref<Tab>('todo')
const designerRef = ref<{ newDefinition: () => void } | null>(null)
async function openNewFlow(): Promise<void> {
  tab.value = 'designer'
  await nextTick()
  designerRef.value?.newDefinition()
}
const loading = ref(false)
const error = ref('')
const toast = ref('')

const stats = ref<Stats | null>(null)
const tasks = ref<WfTask[]>([])
const ccTasks = ref<WfTask[]>([])
const instances = ref<WfInstance[]>([])
const assignableUsers = ref<{ id: string; username: string; display_name: string }[]>([])
const addSignUserId = ref(''), addSignMode = ref<'before' | 'after'>('before')
const definitions = ref<WfDefinition[]>([])
const detail = ref<WfDetail | null>(null)

const decisionTarget = ref<WfTask | null>(null)
const decisionComment = ref('')

const statusLabel: Record<string, string> = { running: '进行中', approved: '已通过', rejected: '已驳回', cancelled: '已撤销' }
const statusTone: Record<string, string> = { running: 'chip-accent', approved: 'chip-success', rejected: 'chip-danger', cancelled: 'chip-neutral' }
const actionLabel: Record<string, string> = { start: '发起', approve: '通过', approved: '通过', reject: '驳回', rejected: '驳回', condition: '条件', cc: '抄送', cancelled: '撤销' }

const publishedDefinitions = computed(() => definitions.value.filter((d) => d.status === 'published'))
const detailFormFields = computed(() => detail.value?.instance.form_schema_snapshot?.length
  ? detail.value.instance.form_schema_snapshot
  : definitions.value.find(item => item.id === detail.value?.instance.definition_id)?.form_schema || [])

function notify(message: string): void {
  toast.value = message
  window.setTimeout(() => (toast.value = ''), 2200)
}

async function loadAll(): Promise<void> {
  loading.value = true
  error.value = ''
  try {
    const [s, t, i, d, c] = await Promise.all([
      api<Stats>('/workflow/stats'),
      api<{ items: WfTask[] }>('/workflow/tasks?status=pending'),
      api<{ items: WfInstance[] }>('/workflow/instances?scope=mine'),
      api<{ items: WfDefinition[] }>('/workflow/definitions'),
      api<{ items: WfTask[] }>('/workflow/tasks?status=cc'),
    ])
    stats.value = s
    tasks.value = t.items
    instances.value = i.items
    definitions.value = d.items
    ccTasks.value = c.items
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

async function askDecision(task: WfTask): Promise<void> {
  decisionTarget.value = task
  decisionComment.value = ''
  addSignUserId.value = ''
  if (detail.value?.instance.id !== task.instance_id) await openDetail(task.instance_id)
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

async function addSign(): Promise<void> {
  if (!decisionTarget.value || !addSignUserId.value) return
  try {
    await api(`/workflow/tasks/${decisionTarget.value.id}/add-sign`, { method: 'POST', body: JSON.stringify({ user_id: addSignUserId.value, mode: addSignMode.value }) })
    decisionTarget.value = null
    addSignUserId.value = ''
    notify('加签人已添加，流程将按顺序继续')
    await loadAll()
  } catch (exc) { error.value = exc instanceof ApiError ? exc.message : '加签失败' }
}

async function resubmit(): Promise<void> {
  if (!detail.value) return
  try {
    const result = await api<WfDetail>(`/workflow/instances/${detail.value.instance.id}/resubmit`, { method: 'POST', body: JSON.stringify({ title: detail.value.instance.title, form_data: detail.value.instance.form_data || {} }) })
    detail.value = result
    tab.value = 'mine'
    notify('已重新提交，原申请记录保留')
    await loadAll()
  } catch (exc) { error.value = exc instanceof ApiError ? exc.message : '重新提交失败' }
}

function userName(id: string): string { return assignableUsers.value.find(user => user.id === id)?.display_name || id }
function commentRequired(approve: boolean): boolean {
  const settings = detail.value?.instance.definition_settings || {}
  return approve ? Boolean(settings.require_comment_approve) : settings.require_comment_reject !== false
}

async function onSubmitted(result: WfDetail, failedAttachments: string[]): Promise<void> {
  detail.value = result
  tab.value = 'mine'
  notify(failedAttachments.length ? `申请已创建，${failedAttachments.length} 组附件上传失败，请在详情中补充` : '申请已发起')
  await loadAll()
}

async function cancelInstance(): Promise<void> {
  if (!detail.value || !window.confirm('确认撤销该申请？所有待办将同步关闭。')) return
  try {
    await api(`/workflow/instances/${detail.value.instance.id}/cancel`, {
      method: 'POST', body: JSON.stringify({ reason: '申请人主动撤销' }),
    })
    notify('申请已撤销')
    detail.value = null
    await loadAll()
  } catch (exc) {
    error.value = exc instanceof ApiError ? exc.message : '撤销失败'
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

onMounted(async () => {
  await loadAll()
  try { assignableUsers.value = (await api<{ items: typeof assignableUsers.value }>('/workflow/assignable-users')).items } catch { /* 不影响流程列表 */ }
})
</script>

<template>
  <div class="page">
    <div class="page-head">
      <div>
        <h1 class="page-title">流程</h1>
        <p class="page-subtitle">审批流程：条件分支、或签 / 会签 / 依次，申请与待办在一处处理</p>
      </div>
      <div class="head-actions">
        <button class="btn" @click="tab = 'apply'">
          <Icon name="git-branch" :size="15" />
          发起申请
        </button>
        <button class="btn btn-primary" @click="openNewFlow">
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

    <!-- 发起申请：流程目录与独立填表工作区 -->
    <WorkflowApply v-if="tab === 'apply'" :definitions="definitions" :assignable-users="assignableUsers" @submitted="onSubmitted" @design="openNewFlow" />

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
      <FlowDesigner ref="designerRef" @saved="loadAll" />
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

    <!-- 抄送我的 -->
    <div v-else-if="tab === 'cc'" class="card">
      <div v-if="!ccTasks.length" class="state"><div class="state-title">没有抄送给你的流程</div><div class="state-sub">抄送节点只通知，不需要审批</div></div>
      <div v-for="task in ccTasks" :key="task.id" class="task-row">
        <span class="task-icon"><Icon name="inbox" :size="18" /></span>
        <div class="task-main" @click="openDetail(task.instance_id)"><div class="task-title">{{ task.instance_title || '流程申请' }} <span class="faint mono">{{ task.display_no }}</span></div><div class="task-meta">{{ task.node_name }} · 抄送 · {{ formatTime(task.created_at) }}</div></div>
        <button class="btn btn-sm" @click="openDetail(task.instance_id)">查看</button>
      </div>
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
      <div v-if="decisionTarget" class="modal-backdrop decision-backdrop" @mousedown.self="decisionTarget = null">
        <div class="modal">
          <div class="modal-head">
            <h2>处理审批 · {{ decisionTarget.node_name }}</h2>
            <button class="icon-btn" @click="decisionTarget = null"><Icon name="x" :size="16" /></button>
          </div>
          <div class="modal-body">
            <div class="kv"><span>申请</span><span>{{ decisionTarget.instance_title }}</span></div>
            <div class="kv"><span>单号</span><span class="mono">{{ decisionTarget.display_no }}</span></div>
            <label class="field"><span>审批意见{{ commentRequired(true) ? '（通过时必填）' : '' }}</span><textarea v-model="decisionComment" rows="3" :placeholder="commentRequired(false) ? '驳回时必须说明原因' : '可选'" /></label>
            <div class="add-sign-box"><div class="section-title">需要其他人一起处理？</div><div class="add-sign-row"><select v-model="addSignUserId"><option value="">选择加签人</option><option v-for="user in assignableUsers" :key="user.id" :value="user.id">{{ user.display_name }}</option></select><select v-model="addSignMode"><option value="before">先由加签人处理</option><option value="after">我处理后加签人处理</option></select><button class="btn btn-sm" :disabled="!addSignUserId" @click="addSign">确认加签</button></div></div>
          </div>
          <div class="modal-foot">
            <button class="btn" @click="decisionTarget = null">取消</button>
            <button class="btn btn-danger-outline" :disabled="commentRequired(false) && !decisionComment.trim()" @click="decide(false)">驳回</button>
            <button class="btn btn-primary" :disabled="commentRequired(true) && !decisionComment.trim()" @click="decide(true)">通过</button>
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
            <div class="kv"><span>模板</span><span>{{ detail.definition_name }} <span class="faint">v{{ detail.instance.definition_version || 1 }}（发起时快照）</span></span></div>
            <div class="kv"><span>状态</span><span class="chip" :class="statusTone[detail.instance.status] || 'chip-neutral'">{{ statusLabel[detail.instance.status] || detail.instance.status }}</span></div>
            <div class="section-title">申请内容</div><FormDataDisplay :fields="detailFormFields" :values="detail.instance.form_data || {}" />
            <div class="section-title">审批记录</div>
            <div v-for="t in detail.tasks" :key="t.id" class="detail-task">
              <span>{{ t.node_name }} · {{ userName(t.assignee_id) }}</span>
              <span class="chip" :class="t.decision === 'approved' ? 'chip-success' : t.decision === 'rejected' ? 'chip-danger' : 'chip-neutral'">
                {{ t.decision === 'approved' ? '通过' : t.decision === 'rejected' ? '驳回' : t.decision === 'cc' ? '抄送' : t.status === 'pending' ? '待处理' : t.status === 'waiting' ? '待加签处理' : '已跳过' }}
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
            <AttachmentPanel :resource-type="'workflow_instance'" :resource-id="detail.instance.id" title="申请附件" category="workflow" />
          </div>
          <div v-if="detail.instance.status === 'running'" class="modal-foot"><button class="btn btn-ghost" @click="cancelInstance">撤销申请</button></div><div v-else-if="['rejected', 'cancelled'].includes(detail.instance.status) && detail.instance.definition_settings?.allow_resubmit !== false" class="modal-foot"><button class="btn btn-primary" @click="resubmit">重新提交</button></div>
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

.modal-backdrop.decision-backdrop { z-index: 140; }
.add-sign-box { margin-top: 14px; padding: 12px; border-radius: var(--radius-md); background: var(--bg-subtle); }
.add-sign-row { display: grid; grid-template-columns: 1fr 1fr auto; gap: 8px; align-items: center; }
.add-sign-row select { min-height: 34px; padding: 6px 8px; border: 1px solid var(--border); border-radius: var(--radius-md); background: var(--bg-surface); color: var(--text-primary); }
.form-data-grid { margin-bottom: 14px; padding: 10px 12px; border: 1px solid var(--border-subtle); border-radius: var(--radius-md); background: var(--bg-subtle); }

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
