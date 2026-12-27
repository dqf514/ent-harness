<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { api, ApiError } from '../api/client'
import AttachmentPanel from '../components/AttachmentPanel.vue'
import Icon from '../components/Icon.vue'
import { today } from '../utils/datetime'
import { copyText, type ContextMenuItem } from '../utils/contextMenu'

interface Employee { id: string; employee_no: string; name: string; department_id: string; department_name: string; company_id: string; job_title: string; email: string; phone: string; status: string; hire_date: string; probation_end_date: string; account_active: boolean | null; username: string }
interface Contract { id: string; employee_id: string; contract_no: string; contract_type: string; start_date: string; end_date: string; status: string; display_status: string }
interface PeopleEvent { id: string; event_type: string; effective_date: string; reason: string; to_job_title: string; created_at: string }
interface Detail { employee: Employee; contracts: Contract[]; events: PeopleEvent[] }

const loading = ref(false), saving = ref(false), error = ref(''), toast = ref('')
const tab = ref<'employees' | 'contracts'>('employees')
const employees = ref<Employee[]>([]), contracts = ref<Contract[]>([]), detail = ref<Detail | null>(null)
const stats = ref({ active_employees: 0, probation: 0, offboarded_this_month: 0, contracts_expiring_30d: 0 })
const companies = ref<any[]>([]), q = ref(''), status = ref('')
const showCreate = ref(false), action = ref<'transfer' | 'contract' | 'offboard' | 'rehire' | null>(null)
const contractAttachmentId = ref('')
const employeeAttachmentOpen = ref(false)
const createForm = ref({ name: '', employee_no: '', company_id: '', department_id: '', create_account: true, username: '', password: '', email: '', phone: '', job_title: '', employment_type: 'full_time', hire_date: today(), probation_end_date: '' })
const actionForm = ref({ department_id: '', job_title: '', effective_date: today(), reason: '', contract_no: '', contract_type: 'labor', start_date: '', end_date: '', signed_date: '' })
const statusLabels: Record<string, string> = { probation: '试用期', active: '在职', offboarded: '已离职', suspended: '停职' }
const eventLabels: Record<string, string> = { onboard: '入职', transfer: '调岗', probation_pass: '转正', offboard: '离职', rehire: '重新入职', contract_signed: '签订合同', contract_terminated: '终止合同' }
const departments = computed(() => companies.value.find(c => c.id === createForm.value.company_id)?.departments || [])
const employeeNames = computed(() => Object.fromEntries(employees.value.map(e => [e.id, e.name])))

function notify(message: string) { toast.value = message; window.setTimeout(() => toast.value = '', 2400) }
function showError(exc: unknown) { error.value = exc instanceof ApiError ? exc.message : '操作失败，请稍后重试' }
async function load() {
  loading.value = true; error.value = ''
  try {
    const params = new URLSearchParams(); if (q.value) params.set('q', q.value); if (status.value) params.set('status', status.value)
    const [e, s, c] = await Promise.all([api<{ items: Employee[] }>(`/people/employees?${params}`), api<typeof stats.value>('/people/stats'), api<{ items: Contract[] }>('/people/contracts')])
    employees.value = e.items; stats.value = s; contracts.value = c.items
  } catch (exc) { showError(exc) } finally { loading.value = false }
}
async function openDetail(id: string) { try { detail.value = await api<Detail>(`/people/employees/${id}`) } catch (exc) { showError(exc) } }
async function createEmployee() {
  saving.value = true; error.value = ''
  try {
    const result = await api<Detail & { initial_password?: string }>('/people/employees', { method: 'POST', body: JSON.stringify(createForm.value) })
    showCreate.value = false; notify(result.initial_password ? `员工已创建，初始密码：${result.initial_password}` : '员工档案与任职已创建'); await load(); await openDetail(result.employee.id)
  } catch (exc) { showError(exc) } finally { saving.value = false }
}
function employeeMenu(employee: Employee): ContextMenuItem[] {
  const items: ContextMenuItem[] = [
    { id: 'open', label: '打开员工档案', icon: 'users', action: () => openDetail(employee.id) },
    { id: 'attachments', label: '员工附件', icon: 'paperclip', action: async () => { await openDetail(employee.id); employeeAttachmentOpen.value = true } },
    { id: 'copy', label: '复制员工编号', icon: 'copy', action: () => copyText(employee.employee_no) },
  ]
  if (employee.status !== 'offboarded') {
    items.push(
      { id: 'transfer', label: '办理调岗', icon: 'arrow-up-right', action: async () => { await openDetail(employee.id); openAction('transfer') } },
      { id: 'offboard', label: '办理离职', icon: 'log-out', danger: true, action: async () => { await openDetail(employee.id); openAction('offboard') } },
    )
  }
  return items
}
function openAction(kind: typeof action.value) {
  if (!detail.value || !kind) return
  action.value = kind; error.value = ''
  actionForm.value = { department_id: detail.value.employee.department_id, job_title: detail.value.employee.job_title, effective_date: today(), reason: '', contract_no: `LABOR-${detail.value.employee.employee_no}`, contract_type: 'labor', start_date: detail.value.employee.hire_date, end_date: '', signed_date: today() }
}
async function submitAction() {
  if (!detail.value || !action.value) return
  saving.value = true; error.value = ''
  const id = detail.value.employee.id
  try {
    if (action.value === 'transfer') await api(`/people/employees/${id}/transfer`, { method: 'POST', body: JSON.stringify(actionForm.value) })
    else if (action.value === 'offboard' || action.value === 'rehire') await api(`/people/employees/${id}/${action.value}`, { method: 'POST', body: JSON.stringify(actionForm.value) })
    else await api(`/people/employees/${id}/contracts`, { method: 'POST', body: JSON.stringify(actionForm.value) })
    notify('人事业务已办理并留痕'); action.value = null; await Promise.all([load(), openDetail(id)])
  } catch (exc) { showError(exc) } finally { saving.value = false }
}
async function passProbation() {
  if (!detail.value) return
  try { await api(`/people/employees/${detail.value.employee.id}/probation-pass`, { method: 'POST', body: JSON.stringify({ effective_date: today(), reason: '试用期考核通过' }) }); notify('已办理转正'); await Promise.all([load(), openDetail(detail.value.employee.id)]) } catch (exc) { showError(exc) }
}
onMounted(async () => { await load(); try { companies.value = (await api<{ companies: any[] }>('/iam/org')).companies; if (companies.value[0]) { createForm.value.company_id = companies.value[0].id; createForm.value.department_id = companies.value[0].departments[0]?.id || '' } } catch { /* 非组织管理员仅查看员工 */ } })
</script>

<template>
  <div class="page">
    <div class="page-head"><div><h1 class="page-title">人事</h1><p class="page-subtitle">员工档案、入转调离、合同与账号权限联动，所有关键动作完整留痕</p></div><button class="btn btn-primary" @click="showCreate = true"><Icon name="plus" :size="15" />新建员工</button></div>
    <div v-if="error" class="alert">{{ error }}</div>
    <div class="stats-grid">
      <div class="card stat"><span>在职员工</span><strong>{{ stats.active_employees }}</strong><small>含试用期员工</small></div>
      <div class="card stat"><span>试用期</span><strong>{{ stats.probation }}</strong><small>需关注转正评估</small></div>
      <div class="card stat"><span>本月离职</span><strong>{{ stats.offboarded_this_month }}</strong><small>账号与令牌同步停用</small></div>
      <div class="card stat"><span>合同即将到期</span><strong>{{ stats.contracts_expiring_30d }}</strong><small>未来 30 天</small></div>
    </div>
    <div class="toolbar"><div class="tabs"><button :class="{ active: tab === 'employees' }" @click="tab = 'employees'">员工档案</button><button :class="{ active: tab === 'contracts' }" @click="tab = 'contracts'">劳动合同</button></div><div v-if="tab === 'employees'" class="filters"><input v-model="q" placeholder="姓名、编号或岗位" @keydown.enter="load" /><select v-model="status" @change="load"><option value="">全部状态</option><option value="probation">试用期</option><option value="active">在职</option><option value="offboarded">已离职</option></select><button class="btn btn-sm" @click="load">查询</button></div></div>
    <div v-if="loading" class="card state">加载中…</div>
    <section v-else-if="tab === 'employees'" class="card table-card">
      <div class="table employee-row table-head"><span>员工</span><span>部门 / 岗位</span><span>入职日期</span><span>状态</span><span>账号</span></div>
      <button v-for="employee in employees" :key="employee.id" class="table employee-row table-row" v-contextmenu="employeeMenu(employee)" @click="openDetail(employee.id)"><span class="person"><i>{{ employee.name.slice(0, 1) }}</i><span><b>{{ employee.name }}</b><small>{{ employee.employee_no }}</small></span></span><span><b>{{ employee.department_name }}</b><small>{{ employee.job_title || '未设置岗位' }}</small></span><span class="num">{{ employee.hire_date }}</span><span><i class="chip" :class="employee.status === 'active' ? 'chip-success' : employee.status === 'probation' ? 'chip-warning' : 'chip-neutral'">{{ statusLabels[employee.status] || employee.status }}</i></span><span><i class="account-dot" :class="{ off: employee.account_active === false }" />{{ employee.username || '未开通' }}</span></button>
      <div v-if="!employees.length" class="state">暂无员工档案，从新建员工开始</div>
    </section>
    <section v-else class="card table-card"><div class="table contract-row table-head"><span>合同编号</span><span>员工</span><span>类型</span><span>合同期间</span><span>状态</span></div><div v-for="contract in contracts" :key="contract.id" class="table contract-row table-row"><span class="mono">{{ contract.contract_no }}</span><span>{{ employeeNames[contract.employee_id] || '员工' }}</span><span>{{ contract.contract_type }}</span><span class="num">{{ contract.start_date }} 至 {{ contract.end_date }}</span><span><i class="chip" :class="contract.display_status === 'active' ? 'chip-success' : contract.display_status === 'expired' ? 'chip-warning' : 'chip-neutral'">{{ contract.display_status === 'active' ? '有效' : contract.display_status === 'expired' ? '已到期' : '已终止' }}</i></span></div><div v-if="!contracts.length" class="state">暂无劳动合同</div></section>

    <Teleport to="body"><div v-if="showCreate" class="modal-backdrop" @mousedown.self="showCreate = false"><div class="modal wide"><div class="modal-head"><h2>新建员工</h2><button class="icon-btn" @click="showCreate = false"><Icon name="x" /></button></div><div class="modal-body form-grid"><label>姓名 *<input v-model="createForm.name" /></label><label>员工编号<input v-model="createForm.employee_no" placeholder="留空自动生成" /></label><label>公司<select v-model="createForm.company_id"><option v-for="company in companies" :value="company.id">{{ company.name }}</option></select></label><label>主部门<select v-model="createForm.department_id"><option v-for="dept in departments" :value="dept.id">{{ dept.name }}</option></select></label><label>邮箱<input v-model="createForm.email" type="email" /></label><label>手机号<input v-model="createForm.phone" /></label><label>岗位<input v-model="createForm.job_title" /></label><label>用工类型<select v-model="createForm.employment_type"><option value="full_time">全职</option><option value="part_time">兼职</option><option value="intern">实习</option><option value="contractor">劳务</option></select></label><label>入职日期<input v-model="createForm.hire_date" type="date" /></label><label>试用期结束<input v-model="createForm.probation_end_date" type="date" /></label><label class="check full"><input v-model="createForm.create_account" type="checkbox" />同时创建登录账号并绑定普通成员角色</label><template v-if="createForm.create_account"><label>登录用户名 *<input v-model="createForm.username" /></label><label>初始密码<input v-model="createForm.password" type="password" placeholder="留空自动生成，首次登录需修改" /></label></template></div><div class="modal-foot"><button class="btn" @click="showCreate = false">取消</button><button class="btn btn-primary" :disabled="saving || !createForm.name" @click="createEmployee">创建员工</button></div></div></div></Teleport>

    <Teleport to="body"><div v-if="detail" class="modal-backdrop" @mousedown.self="detail = null"><div class="modal detail-modal"><div class="modal-head"><div><h2>{{ detail.employee.name }} <span class="chip chip-neutral">{{ statusLabels[detail.employee.status] }}</span></h2><p class="muted">{{ detail.employee.employee_no }} · {{ detail.employee.department_name }} · {{ detail.employee.job_title }}</p></div><button class="icon-btn" @click="detail = null"><Icon name="x" /></button></div><div class="detail-actions"><button v-if="detail.employee.status === 'probation'" class="btn btn-sm" @click="passProbation">办理转正</button><button v-if="detail.employee.status !== 'offboarded'" class="btn btn-sm" @click="openAction('transfer')">调岗</button><button v-if="detail.employee.status !== 'offboarded'" class="btn btn-sm" @click="openAction('contract')">签订合同</button><button class="btn btn-sm" @click="employeeAttachmentOpen = true">员工附件</button><button v-if="detail.employee.status !== 'offboarded'" class="btn btn-sm danger" @click="openAction('offboard')">办理离职</button><button v-else class="btn btn-sm" @click="openAction('rehire')">重新入职</button></div><div class="detail-body"><div class="info-grid"><div><span>邮箱</span><b>{{ detail.employee.email || '—' }}</b></div><div><span>电话</span><b>{{ detail.employee.phone || '—' }}</b></div><div><span>入职日期</span><b>{{ detail.employee.hire_date }}</b></div><div><span>账号状态</span><b>{{ detail.employee.account_active === null ? '未开通' : detail.employee.account_active ? '正常' : '已停用' }}</b></div></div><h3>人事事件</h3><div class="timeline"><div v-for="event in detail.events" :key="event.id"><i /><span><b>{{ eventLabels[event.event_type] || event.event_type }}</b><small>{{ event.effective_date }} · {{ event.reason }}</small></span></div></div><h3>劳动合同</h3><div v-for="contract in detail.contracts" :key="contract.id" class="contract-line"><span>{{ contract.contract_no }}</span><small>{{ contract.start_date }} 至 {{ contract.end_date }}</small><i class="chip" :class="contract.display_status === 'active' ? 'chip-success' : 'chip-neutral'">{{ contract.display_status === 'active' ? '有效' : contract.display_status === 'expired' ? '已到期' : '已终止' }}</i><button class="btn btn-sm" @click="contractAttachmentId = contract.id">附件</button></div></div></div></div></Teleport>

    <Teleport to="body"><div v-if="employeeAttachmentOpen && detail" class="modal-backdrop" @mousedown.self="employeeAttachmentOpen = false"><div class="modal wide"><div class="modal-head"><h2>{{ detail.employee.name }} · 员工附件</h2><button class="icon-btn" @click="employeeAttachmentOpen = false"><Icon name="x" /></button></div><div class="modal-body"><AttachmentPanel :resource-type="'people_employee'" :resource-id="detail.employee.id" title="员工档案附件" category="employee" /></div></div></div></Teleport>
    <Teleport to="body"><div v-if="contractAttachmentId" class="modal-backdrop" @mousedown.self="contractAttachmentId = ''"><div class="modal wide"><div class="modal-head"><h2>劳动合同附件</h2><button class="icon-btn" @click="contractAttachmentId = ''"><Icon name="x" /></button></div><div class="modal-body"><AttachmentPanel :resource-type="'people_contract'" :resource-id="contractAttachmentId" title="合同附件" category="labor_contract" /></div></div></div></Teleport>

    <Teleport to="body"><div v-if="action" class="modal-backdrop"><div class="modal"><div class="modal-head"><h2>{{ action === 'transfer' ? '办理调岗' : action === 'contract' ? '签订劳动合同' : action === 'offboard' ? '办理离职' : '重新入职' }}</h2><button class="icon-btn" @click="action = null"><Icon name="x" /></button></div><div class="modal-body form-grid"><template v-if="action === 'transfer'"><label>目标部门<select v-model="actionForm.department_id"><template v-for="company in companies" :key="company.id"><option v-for="dept in company.departments" :key="dept.id" :value="dept.id">{{ company.name }} / {{ dept.name }}</option></template></select></label><label>新岗位<input v-model="actionForm.job_title" /></label></template><template v-if="action === 'contract'"><label>合同编号<input v-model="actionForm.contract_no" /></label><label>合同类型<select v-model="actionForm.contract_type"><option value="labor">劳动合同</option><option value="service">劳务合同</option><option value="internship">实习协议</option></select></label><label>开始日期<input v-model="actionForm.start_date" type="date" /></label><label>结束日期<input v-model="actionForm.end_date" type="date" /></label><label>签订日期<input v-model="actionForm.signed_date" type="date" /></label></template><label>生效日期<input v-model="actionForm.effective_date" type="date" /></label><label class="full">原因或说明<textarea v-model="actionForm.reason" rows="3" :placeholder="action === 'offboard' ? '必填，记录离职原因' : '填写业务说明'" /></label></div><div class="modal-foot"><button class="btn" @click="action = null">取消</button><button class="btn btn-primary" :disabled="saving" @click="submitAction">确认办理</button></div></div></div></Teleport>
    <Transition name="toast"><div v-if="toast" class="toast">{{ toast }}</div></Transition>
  </div>
</template>

<style scoped>
.stats-grid{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:14px;margin-bottom:18px}.stat{padding:18px 20px;display:flex;flex-direction:column;gap:6px}.stat>span{color:var(--text-secondary);font-size:12px}.stat strong{font-size:28px;letter-spacing:-.04em}.stat small{color:var(--text-tertiary);font-size:11px}.toolbar{display:flex;align-items:center;justify-content:space-between;gap:12px;margin-bottom:14px}.tabs{display:flex;gap:5px}.tabs button{padding:7px 14px;border:1px solid var(--border);border-radius:var(--radius-full);background:var(--bg-surface);color:var(--text-secondary)}.tabs button.active{border-color:var(--accent);background:var(--accent-soft);color:var(--accent)}.filters{display:flex;gap:7px}.filters input,.filters select{height:32px;padding:0 10px;border:1px solid var(--border);border-radius:var(--radius-md);background:var(--bg-surface);color:var(--text-primary)}.table-card{overflow:hidden}.table{display:grid;align-items:center;gap:16px;padding:13px 18px}.employee-row{grid-template-columns:1.3fr 1.2fr .7fr .55fr .65fr}.contract-row{grid-template-columns:1fr 1fr .6fr 1.4fr .6fr}.table-head{border-bottom:1px solid var(--border);background:var(--bg-subtle);color:var(--text-tertiary);font-size:11px}.table-row{width:100%;border:0;border-bottom:1px solid var(--border-subtle);background:transparent;color:var(--text-secondary);text-align:left;font-size:12px}.table-row:hover{background:var(--bg-hover)}.table-row>span{display:flex;flex-direction:column;gap:4px}.table-row small{color:var(--text-tertiary);font-size:10px}.person{flex-direction:row!important;align-items:center;gap:10px}.person>i{width:32px;height:32px;display:grid;place-items:center;border-radius:50%;background:var(--accent-soft);color:var(--accent);font-style:normal;font-weight:650}.person>span{display:flex;flex-direction:column;gap:3px}.account-dot{width:6px;height:6px;display:inline-block;margin-right:5px;border-radius:50%;background:var(--success)}.account-dot.off{background:var(--text-tertiary)}.form-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:14px}.form-grid label{display:flex;flex-direction:column;gap:6px;color:var(--text-secondary);font-size:12px}.form-grid input,.form-grid select,.form-grid textarea{min-height:38px;padding:8px 10px;border:1px solid var(--border);border-radius:var(--radius-md);background:var(--bg-surface);color:var(--text-primary)}.form-grid .full{grid-column:1/-1}.form-grid .check{flex-direction:row;align-items:center}.detail-modal{width:min(760px,94vw);max-height:90vh;overflow:auto}.detail-actions{display:flex;gap:7px;padding:0 22px 16px;border-bottom:1px solid var(--border)}.danger{color:var(--danger)}.detail-body{padding:20px 22px}.info-grid{display:grid;grid-template-columns:repeat(2,1fr);gap:14px;margin-bottom:22px}.info-grid>div{display:flex;flex-direction:column;gap:4px}.info-grid span{color:var(--text-tertiary);font-size:11px}.info-grid b{font-size:12px}.detail-body h3{margin:22px 0 12px;font-size:14px}.timeline>div{display:flex;gap:12px;padding:9px 0}.timeline i{width:8px;height:8px;margin-top:5px;border:2px solid var(--accent);border-radius:50%}.timeline span{display:flex;flex-direction:column;gap:4px}.timeline small{color:var(--text-tertiary)}.contract-line{display:flex;align-items:center;gap:12px;padding:10px 0;border-bottom:1px solid var(--border-subtle)}.contract-line small{flex:1;color:var(--text-tertiary)}.state{padding:40px;text-align:center;color:var(--text-tertiary)}.alert{margin-bottom:14px;padding:10px 12px;border-radius:var(--radius-md);background:var(--danger-soft);color:var(--danger)}.muted{margin:5px 0 0;color:var(--text-tertiary);font-size:12px}.toast{position:fixed;z-index:100;bottom:25px;left:50%;transform:translateX(-50%);padding:10px 18px;border-radius:var(--radius-full);background:var(--text-primary);color:var(--bg-surface)}@media(max-width:1100px){.stats-grid{grid-template-columns:repeat(2,1fr)}.employee-row{grid-template-columns:1.3fr 1fr .7fr .6fr}.employee-row>span:nth-child(3){display:none}.toolbar{align-items:flex-start;flex-direction:column}}
</style>
