<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import Icon from '../components/Icon.vue'
import FormDataDisplay from '../components/FormDataDisplay.vue'
import WorkflowApply from '../components/WorkflowApply.vue'
import { api, ApiError } from '../api/client'
import { useSessionStore } from '../stores/session'
import { refreshMobileBadges } from './state'

interface TaskRow { id: string; instance_id: string; node_id: string; node_name: string; assignee_id: string; status: string; decision: string; comment?: string; created_at: string | null; instance_title?: string; display_no?: string }
interface Instance { id: string; display_no: string; definition_id: string; title: string; status: string; created_by: string; created_at: string | null; form_data?: Record<string, any>; form_schema_snapshot?: any[]; definition_settings?: Record<string, any>; current_node_ids?: string[] }
interface Detail { instance: Instance; definition_name: string; tasks: Array<TaskRow & { completed_at?: string | null }>; timeline: Array<{ id: string; node_name: string; action: string; actor_id: string; comment: string; created_at: string | null }> }
type Tab = 'todo' | 'mine' | 'done' | 'cc'
const route = useRoute(), router = useRouter(), session = useSessionStore()
const tab = ref<Tab>('todo'), loading = ref(true), error = ref(''), acting = ref(false)
const todos = ref<TaskRow[]>([]), doneTasks = ref<TaskRow[]>([]), ccTasks = ref<TaskRow[]>([]), mineInstances = ref<Instance[]>([]), definitions = ref<any[]>([]), users = ref<Array<{ id: string; display_name: string }>>([])
const detail = ref<Detail | null>(null), detailLoading = ref(false), keyword = ref('')
const actionMode = ref<'approve' | 'reject' | null>(null), comment = ref(''), actionError = ref('')
const addSignOpen = ref(false), addSignUser = ref(''), addSignMode = ref<'before' | 'after'>('before'), assignable = ref<Array<{ id: string; display_name: string }>>([])
const applyOpen = computed(() => route.query.apply === '1')
const detailId = computed(() => String(route.query.instance || ''))
const isMineTab = computed(() => tab.value === 'mine')
const myId = computed(() => session.actor?.user_id || '')
const todoCount = computed(() => todos.value.length)
const statusLabels: Record<string, string> = { running: '审批中', approved: '已通过', rejected: '已驳回', cancelled: '已撤销' }
const taskStatusLabels: Record<string, string> = { approved: '已同意', rejected: '已驳回', cc: '抄送' }
const formFields = computed(() => detail.value?.instance.form_schema_snapshot || [])
const currentTask = computed(() => {
  const tasks = detail.value?.tasks || []
  return tasks.find(item => item.id === String(route.query.task || '') && item.status === 'pending')
    || tasks.find(item => item.assignee_id === myId.value && item.status === 'pending')
    || null
})
const canCancel = computed(() => detail.value?.instance.status === 'running' && detail.value.instance.created_by === myId.value)
const canResubmit = computed(() => ['rejected', 'cancelled'].includes(detail.value?.instance.status || '') && detail.value?.instance.created_by === myId.value && detail.value.instance.definition_settings?.allow_resubmit !== false)
const approvalCards = computed(() => {
  const q = keyword.value.trim().toLowerCase()
  const tasks = tab.value === 'todo' ? todos.value : tab.value === 'done' ? doneTasks.value : tab.value === 'cc' ? ccTasks.value : []
  const items = isMineTab.value
    ? mineInstances.value.map(item => ({ key: item.id, instanceId: item.id, taskId: '', title: item.title, statusClass: item.status, statusText: statusLabels[item.status] || item.status, meta: `申请单 ${item.display_no}`, time: timeText(item.created_at) }))
    : tasks.map(item => ({ key: item.id, instanceId: item.instance_id, taskId: item.id, title: item.instance_title || '流程申请', statusClass: item.decision, statusText: tab.value === 'todo' ? '待处理' : (taskStatusLabels[item.decision] || '已处理'), meta: `${item.display_no || '审批单'} · 节点：${item.node_name}`, time: timeText(item.created_at) }))
  return items.filter(item => !q || `${item.title} ${item.meta}`.toLowerCase().includes(q))
})
function userName(id: string): string { return users.value.find(user => user.id === id)?.display_name || '成员' }
function timeText(value: string | null | undefined): string { return value ? value.slice(5, 16).replace('T', ' ') : '' }
async function load(): Promise<void> {
  loading.value = true; error.value = ''
  try {
    const [p, d, c, m, defs, people] = await Promise.all([
      api<{ items: TaskRow[] }>('/workflow/tasks?status=pending'),
      api<{ items: TaskRow[] }>('/workflow/tasks?status=done'),
      api<{ items: TaskRow[] }>('/workflow/tasks?status=cc'),
      api<{ items: Instance[] }>('/workflow/instances?scope=mine'),
      api<{ items: any[] }>('/workflow/definitions'),
      api<{ items: Array<{ id: string; display_name: string }> }>('/workflow/assignable-users'),
    ])
    todos.value = p.items.filter(item => item.assignee_id === myId.value && item.status === 'pending')
    doneTasks.value = d.items.filter(item => item.assignee_id === myId.value && item.status === 'done' && item.decision !== 'cc')
    ccTasks.value = c.items.filter(item => item.assignee_id === myId.value && item.decision === 'cc')
    mineInstances.value = m.items; definitions.value = defs.items; users.value = people.items
    refreshMobileBadges()
  } catch (exc) { error.value = exc instanceof ApiError ? exc.message : '审批列表加载失败' } finally { loading.value = false }
}
async function openInstance(id: string, taskId = ''): Promise<void> {
  await router.push({ path: '/m/approval', query: { instance: id, ...(taskId ? { task: taskId } : {}) } })
  await loadDetail(id)
}
async function loadDetail(id: string): Promise<void> {
  detailLoading.value = true; error.value = ''; actionMode.value = null; addSignOpen.value = false
  try { detail.value = await api<Detail>(`/workflow/instances/${id}`) }
  catch (exc) { detail.value = null; error.value = exc instanceof ApiError ? exc.message : '审批详情加载失败' } finally { detailLoading.value = false }
}
function closeDetail(): void { detail.value = null; actionMode.value = null; addSignOpen.value = false; void router.replace({ path: '/m/approval' }) }
watch(() => route.query.instance, id => { if (id) void loadDetail(String(id)); else { detail.value = null; actionMode.value = null; addSignOpen.value = false } })
function openAction(mode: 'approve' | 'reject'): void { actionMode.value = mode; comment.value = mode === 'approve' ? '同意' : ''; actionError.value = '' }
function commentRequired(approve: boolean): boolean {
  const settings = detail.value?.instance.definition_settings || {}
  return approve ? Boolean(settings.require_comment_approve) : settings.require_comment_reject !== false
}
async function submitDecision(): Promise<void> {
  const task = currentTask.value
  if (!task || !actionMode.value || acting.value) return
  const approve = actionMode.value === 'approve'
  if (commentRequired(approve) && !comment.value.trim()) { actionError.value = approve ? '请填写审批意见' : '驳回时必须填写原因'; return }
  acting.value = true; actionError.value = ''
  try {
    await api(`/workflow/tasks/${task.id}/decide`, { method: 'POST', body: JSON.stringify({ approve, comment: comment.value.trim() }) })
    actionMode.value = null; await Promise.all([loadDetail(detail.value!.instance.id), load()])
  } catch (exc) { actionError.value = exc instanceof ApiError ? exc.message : '审批提交失败' } finally { acting.value = false }
}
async function openAddSign(): Promise<void> {
  actionMode.value = null; addSignOpen.value = true; addSignUser.value = ''; assignable.value = (await api<{ items: typeof assignable.value }>('/workflow/assignable-users')).items
}
async function submitAddSign(): Promise<void> {
  if (!currentTask.value || !addSignUser.value || acting.value) return
  acting.value = true
  try {
    await api(`/workflow/tasks/${currentTask.value.id}/add-sign`, { method: 'POST', body: JSON.stringify({ user_id: addSignUser.value, mode: addSignMode.value }) })
    addSignOpen.value = false; await loadDetail(detail.value!.instance.id)
  } catch (exc) { error.value = exc instanceof ApiError ? exc.message : '加签失败' } finally { acting.value = false }
}
async function cancelInstance(): Promise<void> {
  if (!detail.value || !window.confirm('确定撤销这项申请吗？所有待办任务将关闭。')) return
  await api(`/workflow/instances/${detail.value.instance.id}/cancel`, { method: 'POST', body: JSON.stringify({ reason: '手机端申请人主动撤销' }) })
  await Promise.all([loadDetail(detail.value.instance.id), load()])
}
async function resubmit(): Promise<void> {
  if (!detail.value || acting.value) return
  acting.value = true
  try {
    const result = await api<Detail>(`/workflow/instances/${detail.value.instance.id}/resubmit`, { method: 'POST', body: JSON.stringify({ title: detail.value.instance.title, form_data: detail.value.instance.form_data || {} }) })
    await router.replace({ path: '/m/approval', query: { instance: result.instance.id } }); detail.value = result; await load()
  } catch (exc) { error.value = exc instanceof ApiError ? exc.message : '重新提交失败' } finally { acting.value = false }
}
async function startApply(): Promise<void> { await router.push({ path: '/m/approval', query: { apply: '1' } }) }
function closeApply(): void { void router.replace({ path: '/m/approval' }); void load() }
async function onSubmitted(result: any): Promise<void> { tab.value = 'mine'; closeApply(); await load(); if (result?.instance?.id) await openInstance(result.instance.id) }
onMounted(async () => { await load(); if (detailId.value) await loadDetail(detailId.value) })
</script>

<template>
  <section class="mobile-approval-page">
    <header class="ma-nav"><div><h1>审批</h1><p>移动办公 · 快速处理</p></div><button class="ma-start-btn" data-testid="mobile-start-approval" @click="startApply"><Icon name="plus" :size="15" />发起</button></header>
    <div class="ma-segments"><button :class="{ active: tab === 'todo' }" @click="tab = 'todo'">待审批<span v-if="todoCount" class="ma-count">{{ todoCount }}</span></button><button :class="{ active: tab === 'mine' }" @click="tab = 'mine'">我发起</button><button :class="{ active: tab === 'done' }" @click="tab = 'done'">已办理</button><button :class="{ active: tab === 'cc' }" @click="tab = 'cc'">抄送我</button></div>
    <div class="ma-search"><Icon name="search" :size="14" /><input v-model="keyword" placeholder="搜索申请标题或单号" /></div>
    <div v-if="error && !detailId" class="ma-error">{{ error }} <button @click="load">重试</button></div>
    <div class="ma-list">
      <div v-if="loading" class="ma-empty">正在加载审批…</div>
      <div v-else-if="!approvalCards.length" class="ma-empty"><span class="ma-empty-icon"><Icon name="clipboard-check" :size="27" /></span><b>{{ tab === 'todo' ? '太棒了，没有待审批事项' : '暂无相关审批记录' }}</b><p>新的流程任务会实时出现在这里</p></div>
      <button v-for="card in approvalCards" :key="card.key" class="ma-card" data-testid="approval-card" @click="openInstance(card.instanceId, card.taskId)">
        <div class="ma-card-top"><b>{{ card.title }}</b><span class="ma-status" :class="card.statusClass">{{ card.statusText }}</span></div>
        <div class="ma-card-meta"><span>{{ card.meta }}</span></div>
        <div class="ma-card-foot"><span>{{ card.time }}</span><Icon name="arrow-right" :size="14" /></div>
      </button>
    </div>

    <div v-if="detailId" class="ma-detail">
      <header class="ma-detail-head"><button class="ma-back" data-testid="mobile-approval-back" @click="closeDetail"><Icon name="chevrons-left" :size="21" /></button><b>审批详情</b><span class="ma-status" :class="detail?.instance.status">{{ detail ? statusLabels[detail.instance.status] : '' }}</span></header>
      <div v-if="detailLoading" class="ma-empty">正在读取申请内容…</div>
      <div v-else-if="error" class="ma-error detail-error">{{ error }}<button @click="loadDetail(detailId)">重试</button></div>
      <div v-else-if="detail" class="ma-detail-body">
        <section class="ma-summary-card"><span class="ma-summary-icon"><Icon name="clipboard-check" :size="20" /></span><div><h2>{{ detail.instance.title }}</h2><p>{{ detail.definition_name }} · 申请人 {{ userName(detail.instance.created_by) }}</p><small>{{ detail.instance.display_no }}</small></div></section>
        <section class="ma-section"><h3>申请内容</h3><FormDataDisplay :fields="formFields" :values="detail.instance.form_data || {}" /></section>
        <section class="ma-section"><h3>审批进度</h3><div class="ma-timeline"><div class="ma-timeline-item done"><i /><div><b>发起申请</b><p>{{ userName(detail.instance.created_by) }} · {{ timeText(detail.instance.created_at) }}</p></div></div><div v-for="task in detail.tasks.filter(item => item.decision !== 'cc')" :key="task.id" class="ma-timeline-item" :class="{ current: task.status === 'pending' }"><i /><div><b>{{ task.node_name }} · {{ taskStatusLabels[task.decision] || (task.status === 'pending' ? '待处理' : task.status === 'skipped' ? '已跳过' : '待加签') }}</b><p>{{ userName(task.assignee_id) }}<template v-if="task.comment"> · {{ task.comment }}</template></p></div></div></div></section>
      </div>
      <div v-if="detail && currentTask && !actionMode && !addSignOpen" class="ma-actions"><button class="ma-more-action" data-testid="mobile-add-sign" @click="openAddSign">加签</button><button class="ma-reject" data-testid="mobile-reject" @click="openAction('reject')">驳回</button><button class="ma-approve" data-testid="mobile-approve" @click="openAction('approve')">{{ currentTask.node_name.includes('办理') ? '办理完成' : '同意' }}</button></div>
      <div v-else-if="detail && (canCancel || canResubmit)" class="ma-actions"><button v-if="canCancel" class="ma-cancel-full" @click="cancelInstance">撤销申请</button><button v-if="canResubmit" class="ma-approve" :disabled="acting" @click="resubmit">重新提交</button></div>
    </div>

    <div v-if="actionMode" class="ma-sheet-backdrop" @mousedown.self="actionMode = null"><section class="ma-sheet"><div class="ma-sheet-handle" /><h3>{{ actionMode === 'approve' ? '确认同意' : '驳回申请' }}</h3><p>节点：{{ currentTask?.node_name }}</p><div class="ma-quick-comments"><button v-for="text in (actionMode === 'approve' ? ['同意', '已核实', '同意办理'] : ['请补充材料', '信息有误', '暂不同意'])" :key="text" @click="comment = text">{{ text }}</button></div><textarea v-model="comment" rows="4" :placeholder="actionMode === 'reject' ? '请填写驳回原因（必填）' : '填写审批意见'" data-testid="approval-comment" /><div v-if="actionError" class="ma-error">{{ actionError }}</div><div class="ma-sheet-buttons"><button class="btn" @click="actionMode = null">取消</button><button class="btn btn-primary" :class="{ 'ma-danger-btn': actionMode === 'reject' }" :disabled="acting || (commentRequired(actionMode === 'approve') && !comment.trim())" data-testid="confirm-approval-action" @click="submitDecision">{{ acting ? '提交中…' : (actionMode === 'approve' ? '确认同意' : '确认驳回') }}</button></div></section></div>

    <div v-if="addSignOpen" class="ma-sheet-backdrop" @mousedown.self="addSignOpen = false"><section class="ma-sheet"><div class="ma-sheet-handle" /><h3>添加会签人</h3><div class="ma-mode-tabs"><button :class="{ active: addSignMode === 'before' }" @click="addSignMode = 'before'">先由加签人处理</button><button :class="{ active: addSignMode === 'after' }" @click="addSignMode = 'after'">我处理后加签</button></div><select v-model="addSignUser" class="ma-user-select"><option value="">请选择加签人</option><option v-for="user in assignable.filter(item => item.id !== myId)" :key="user.id" :value="user.id">{{ user.display_name }}</option></select><div class="ma-sheet-buttons"><button class="btn" @click="addSignOpen = false">取消</button><button class="btn btn-primary" :disabled="!addSignUser || acting" @click="submitAddSign">确认加签</button></div></section></div>

    <div v-if="applyOpen" class="ma-apply-page">
      <header class="ma-detail-head"><button class="ma-back" aria-label="返回审批" @click="closeApply"><Icon name="chevrons-left" :size="21" /></button><b>发起审批</b><span class="ma-head-placeholder" /></header>
      <div class="ma-apply-body"><WorkflowApply :definitions="definitions" :assignable-users="users" @submitted="onSubmitted" @design="error = '流程模板请在电脑端设计中创建与发布'" /></div>
    </div>
  </section>
</template>

<style scoped>
.mobile-approval-page { position: relative; display: flex; flex-direction: column; overflow: hidden; background: #f4f6f9; }
.ma-nav { display: flex; flex: none; align-items: center; justify-content: space-between; min-height: calc(64px + env(safe-area-inset-top, 0px)); padding: env(safe-area-inset-top, 0px) 16px 4px; background: #fff; }
.ma-nav h1 { margin: 0; font-size: 21px; }
.ma-nav p { margin: 2px 0 0; color: var(--text-tertiary); font-size: 10px; }
.ma-start-btn { display: flex; align-items: center; gap: 4px; height: 34px; padding: 0 13px; border: 0; border-radius: 18px; background: var(--accent); color: var(--accent-contrast); font-size: 13px; font-weight: 600; }
.ma-segments { display: flex; flex: none; gap: 20px; padding: 0 16px; background: #fff; border-bottom: 1px solid #eceef1; }
.ma-segments button { position: relative; display: flex; align-items: center; gap: 4px; height: 40px; padding: 0 2px; border: 0; border-bottom: 2px solid transparent; background: transparent; color: #6b7280; font-size: 13px; }
.ma-segments button.active { border-bottom-color: var(--accent); color: var(--accent); font-weight: 650; }
.ma-count { min-width: 17px; height: 17px; padding: 0 4px; border-radius: 9px; background: #ef4444; color: #fff; font-size: 10px; line-height: 17px; text-align: center; }
.ma-search { display: flex; align-items: center; gap: 6px; flex: none; height: 33px; margin: 8px 12px; padding: 0 10px; border-radius: 9px; background: #e8ebef; color: #9ca3af; }
.ma-search input { flex: 1; border: 0; outline: 0; background: transparent; font-size: 12px; }
.ma-list { flex: 1; min-height: 0; overflow-y: auto; padding: 0 11px 16px; }
.ma-card { display: flex; flex-direction: column; gap: 8px; width: 100%; margin-bottom: 9px; padding: 14px; border: 1px solid #edf0f4; border-radius: 13px; background: #fff; box-shadow: 0 2px 7px rgb(15 23 42 / 3%); text-align: left; }
.ma-card:active { background: #f8fafc; }
.ma-card-top { display: flex; align-items: flex-start; justify-content: space-between; gap: 10px; }
.ma-card-top b { font-size: 15px; line-height: 1.4; }
.ma-card-meta { display: flex; flex-wrap: wrap; gap: 4px 12px; color: #8a94a3; font-size: 11px; }
.ma-card-foot { display: flex; align-items: center; justify-content: space-between; color: #b0b7c3; font-size: 10px; }
.ma-status { flex: none; padding: 3px 7px; border-radius: 5px; background: var(--bg-muted); color: var(--text-secondary); font-size: 10px; font-weight: 600; }
.ma-status.running { background: var(--accent-soft); color: var(--accent); }
.ma-status.approved { background: #dcfce7; color: #16a34a; }
.ma-status.rejected { background: #fee2e2; color: #dc2626; }
.ma-empty { display: flex; flex-direction: column; align-items: center; padding: 64px 20px; color: var(--text-tertiary); font-size: 13px; text-align: center; }
.ma-empty-icon { display: grid; width: 58px; height: 58px; margin-bottom: 12px; place-items: center; border-radius: 50%; background: var(--accent-soft); color: var(--accent); }
.ma-empty b { color: var(--text-secondary); font-size: 14px; }
.ma-empty p { margin: 7px 0 0; font-size: 11px; }
.ma-error { margin: 8px 12px; padding: 9px 11px; border-radius: 9px; background: var(--danger-soft); color: var(--danger); font-size: 11px; }
.ma-error button { margin-left: 8px; border: 0; background: transparent; color: inherit; font-weight: 600; }
.ma-detail,.ma-apply-page { position: fixed; inset: 0; z-index: 110; display: flex; flex-direction: column; overflow: hidden; background: #f4f6f9; }
.ma-detail-head { display: flex; flex: none; align-items: center; justify-content: space-between; min-height: calc(54px + env(safe-area-inset-top, 0px)); padding: env(safe-area-inset-top, 0px) 12px 0; border-bottom: 1px solid #e8ebef; background: #fff; }
.ma-detail-head > b { font-size: 16px; }
.ma-back { display: grid; width: 36px; height: 36px; place-items: center; border: 0; background: transparent; color: var(--text-primary); }
.ma-head-placeholder { width: 36px; }
.ma-detail-body { flex: 1; min-height: 0; overflow-y: auto; padding: 11px 11px 90px; }
.ma-summary-card { display: flex; align-items: flex-start; gap: 11px; margin-bottom: 10px; padding: 15px; border-radius: 13px; background: #fff; }
.ma-summary-icon { display: grid; flex: none; width: 38px; height: 38px; place-items: center; border-radius: 10px; background: var(--accent-soft); color: var(--accent); }
.ma-summary-card h2 { margin: 0 0 5px; font-size: 16px; line-height: 1.4; }
.ma-summary-card p { margin: 0 0 4px; color: var(--text-secondary); font-size: 11px; }
.ma-summary-card small { color: var(--text-tertiary); font-size: 10px; }
.ma-section { margin-bottom: 10px; padding: 14px; border-radius: 13px; background: #fff; }
.ma-section h3 { margin: 0 0 10px; padding-bottom: 10px; border-bottom: 1px solid #f0f2f5; font-size: 14px; }
.ma-section :deep(.form-data-display) { grid-template-columns: 1fr; }
.ma-section :deep(.form-data-display section) { padding: 8px 0; }
.ma-section :deep(.form-data-display h4) { font-size: 11px; }
.ma-section :deep(.form-data-display p) { font-size: 13px; }
.ma-timeline-item { position: relative; display: flex; gap: 11px; padding-bottom: 16px; }
.ma-timeline-item:last-child { padding-bottom: 0; }
.ma-timeline-item i { position: relative; z-index: 1; flex: none; width: 12px; height: 12px; margin-top: 3px; border: 2px solid #cbd5e1; border-radius: 50%; background: #fff; }
.ma-timeline-item.done i { border-color: #22c55e; background: #22c55e; }
.ma-timeline-item.current i { border-color: var(--accent); box-shadow: 0 0 0 4px var(--accent-soft); }
.ma-timeline-item:not(:last-child)::after { position: absolute; top: 14px; bottom: 0; left: 5px; width: 1px; background: #e5e7eb; content: ''; }
.ma-timeline-item b { font-size: 12px; font-weight: 600; }
.ma-timeline-item p { margin: 3px 0 0; color: var(--text-tertiary); font-size: 11px; }
.ma-actions { position: absolute; bottom: 0; left: 0; right: 0; display: flex; gap: 9px; padding: 10px 12px calc(10px + env(safe-area-inset-bottom, 0px)); border-top: 1px solid #e8ebef; background: #fff; }
.ma-actions button { height: 42px; flex: 1; border: 1px solid var(--border); border-radius: 9px; background: #fff; font-size: 14px; font-weight: 600; }
.ma-actions .ma-more-action { flex: .7; }
.ma-actions .ma-reject { border-color: #fecaca; color: #ef4444; }
.ma-actions .ma-approve { border-color: var(--accent); background: var(--accent); color: var(--accent-contrast); }
.ma-cancel-full { border-color: #fca5a5 !important; color: #dc2626; }
.ma-sheet-backdrop { position: fixed; inset: 0; z-index: 240; display: flex; align-items: flex-end; background: rgb(0 0 0 / 40%); }
.ma-sheet { width: 100%; max-height: 86dvh; overflow-y: auto; padding: 8px 18px calc(18px + env(safe-area-inset-bottom, 0px)); border-radius: 20px 20px 0 0; background: var(--bg-surface); }
.ma-sheet-handle { width: 38px; height: 4px; margin: 0 auto 12px; border-radius: 3px; background: #d1d5db; }
.ma-sheet h3 { margin: 0 0 5px; font-size: 17px; }
.ma-sheet > p { margin: 0 0 12px; color: var(--text-tertiary); font-size: 12px; }
.ma-quick-comments { display: flex; flex-wrap: wrap; gap: 7px; margin-bottom: 10px; }
.ma-quick-comments button { padding: 6px 10px; border: 0; border-radius: 15px; background: var(--bg-subtle); color: var(--text-secondary); font-size: 12px; }
.ma-sheet textarea,.ma-user-select { width: 100%; padding: 11px; border: 1px solid var(--border); border-radius: 10px; background: var(--bg-subtle); font-size: 14px; box-sizing: border-box; }
.ma-mode-tabs { display: grid; grid-template-columns: 1fr 1fr; gap: 8px; margin: 14px 0 12px; }
.ma-mode-tabs button { padding: 10px; border: 1px solid var(--border); border-radius: 9px; background: var(--bg-surface); font-size: 12px; }
.ma-mode-tabs button.active { border-color: var(--accent); background: var(--accent-soft); color: var(--accent); }
.ma-sheet-buttons { display: grid; grid-template-columns: 1fr 2fr; gap: 10px; margin-top: 16px; }
.ma-sheet-buttons .btn { height: 43px; }
.ma-danger-btn { background: #ef4444 !important; border-color: #ef4444 !important; color: #fff !important; }
.ma-apply-body { flex: 1; min-height: 0; overflow-y: auto; padding: 12px; }
.ma-apply-body :deep(.stats),.ma-apply-body :deep(.catalog-shortcuts) { display: none; }
.ma-apply-body :deep(.catalog-hero) { flex-direction: column; align-items: stretch; gap: 10px; }
.ma-apply-body :deep(.catalog-tools),.ma-apply-body :deep(.catalog-tools > label) { width: 100%; }
.ma-apply-body :deep(.process-grid) { grid-template-columns: 1fr; }
.ma-apply-body :deep(.apply-form-head) { flex-wrap: wrap; }
.ma-apply-body :deep(.apply-form-card) { padding: 13px; }
.ma-apply-body :deep(.dynamic-field input),.ma-apply-body :deep(.dynamic-field select),.ma-apply-body :deep(.dynamic-field textarea) { min-height: 43px; }
.ma-apply-body :deep(.apply-flow-card) { display: none; }
</style>
