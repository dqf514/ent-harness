<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { api, ApiError } from '../api/client'
import AttachmentPanel from '../components/AttachmentPanel.vue'
import ConfirmDialog from '../components/ConfirmDialog.vue'
import Icon from '../components/Icon.vue'
import { today } from '../utils/datetime'
import { copyText, type ContextMenuItem } from '../utils/contextMenu'
import { setOperationStatus } from '../stores/status'

interface Contract { id: string; contract_no: string; customer_id: string; contact_id?: string | null; contact_name_snapshot?: string; opportunity_id?: string | null; title: string; amount: number; currency?: string; status: string; sign_date?: string; start_date: string; end_date: string; terms?: string; owner_id: string; created_by: string; invoiced: number; received: number; receivable: number }
interface Milestone { id: string; title: string; due_date: string; amount: number; status: string; evidence: string; overdue: boolean }
interface Invoice { id: string; invoice_no: string; contract_id: string; amount: number; tax_amount: number; invoice_date: string; due_date: string; status: string; received: number; outstanding: number; overdue: boolean }
interface Receipt { id: string; receipt_no: string; contract_id: string; amount: number; receipt_date: string; status: string; reference_no: string }
interface Detail { contract: Contract; milestones: Milestone[]; invoices: Invoice[]; receipts: Receipt[] }

const loading = ref(false), saving = ref(false), error = ref(''), toast = ref('')
const tab = ref<'contracts' | 'invoices' | 'receipts'>('contracts')
const contracts = ref<Contract[]>([]), invoices = ref<Invoice[]>([]), receipts = ref<Receipt[]>([]), customers = ref<any[]>([]), cashAccounts = ref<any[]>([])
const summary = ref({ contract_amount: 0, invoiced_amount: 0, received_amount: 0, receivable_amount: 0, overdue_amount: 0, active_contracts: 0, overdue_invoices: 0 })
const detail = ref<Detail | null>(null), action = ref<'contract' | 'milestone' | 'invoice' | 'receipt' | 'evidence' | 'reason' | null>(null)
const targetId = ref(''), reasonAction = ref<'void' | 'reverse' | 'terminate'>('void')
const attachmentTarget = ref<{ type: string; id: string; title: string } | null>(null)
const contractForm = ref({ contract_no: '', customer_id: '', contact_id: '', opportunity_id: '', title: '', amount: 0, start_date: '', end_date: '', sign_date: '', terms: '', submit: true })
const contractOpportunities = ref<any[]>([]), contractContacts = ref<any[]>([])
const milestoneForm = ref({ title: '', due_date: '', amount: 0, sort_order: 0 })
const invoiceForm = ref({ invoice_no: '', invoice_type: 'normal', amount: 0, tax_amount: 0, invoice_date: today(), due_date: '', buyer_tax_no: '' })
const receiptForm = ref({ receipt_no: '', cash_account_id: '', amount: 0, receipt_date: today(), method: 'bank', reference_no: '', invoice_id: '' })
const evidence = ref(''), reason = ref('')
const confirmDelete = ref<{ kind: 'contract' | 'milestone'; id: string; title: string } | null>(null), deleting = ref(false)
const statusLabels: Record<string, string> = { draft: '草稿', pending: '待审批', active: '执行中', completed: '已完成', terminated: '已终止', issued: '已开票', void: '已作废', confirmed: '已收款', reversed: '已冲销' }

function money(value: number) { return `¥ ${Number(value || 0).toLocaleString('zh-CN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}` }
function notify(message: string) { toast.value = message; setOperationStatus(message, 'success'); window.setTimeout(() => toast.value = '', 2400) }
function showError(exc: unknown) { error.value = exc instanceof ApiError ? exc.message : '操作失败，请稍后重试' }
async function load() {
  loading.value = true; error.value = ''
  try {
    const [s, c, i, r] = await Promise.all([api<typeof summary.value>('/sales/summary'), api<{ items: Contract[] }>('/sales/contracts'), api<{ items: Invoice[] }>('/sales/invoices'), api<{ items: Receipt[] }>('/sales/receipts')])
    summary.value = s; contracts.value = c.items; invoices.value = i.items; receipts.value = r.items
    if (detail.value) detail.value = await api<Detail>(`/sales/contracts/${detail.value.contract.id}`)
  } catch (exc) { showError(exc) } finally { loading.value = false }
}
async function openDetail(id: string) { try { detail.value = await api<Detail>(`/sales/contracts/${id}`) } catch (exc) { showError(exc) } }
function openAction(kind: typeof action.value, id = '') {
  action.value = kind; targetId.value = id; error.value = ''; evidence.value = ''; reason.value = ''
  if (kind === 'contract') {
    const contract = id ? detail.value?.contract.id === id ? detail.value.contract : contracts.value.find(item => item.id === id) : null
    contractForm.value = contract ? { contract_no: contract.contract_no, customer_id: contract.customer_id, contact_id: contract.contact_id || '', opportunity_id: contract.opportunity_id || '', title: contract.title, amount: contract.amount, start_date: contract.start_date, end_date: contract.end_date, sign_date: contract.sign_date || '', terms: contract.terms || '', submit: false } : { contract_no: '', customer_id: '', contact_id: '', opportunity_id: '', title: '', amount: 0, start_date: '', end_date: '', sign_date: '', terms: '', submit: true }
    contractOpportunities.value = []
    contractContacts.value = []
    if (contract) void loadContractOpportunities(true)
  }
  if (kind === 'milestone' && detail.value) {
    const milestone = id ? detail.value.milestones.find(item => item.id === id) : null
    milestoneForm.value = milestone ? { title: milestone.title, due_date: milestone.due_date, amount: milestone.amount, sort_order: 0 } : { title: '', due_date: detail.value.contract.end_date, amount: 0, sort_order: detail.value.milestones.length + 1 }
  }
  if (kind === 'invoice' && detail.value) invoiceForm.value = { invoice_no: '', invoice_type: 'normal', amount: detail.value.contract.amount - detail.value.contract.invoiced, tax_amount: 0, invoice_date: today(), due_date: detail.value.contract.end_date, buyer_tax_no: '' }
  if (kind === 'receipt' && detail.value) {
    const outstanding = detail.value.invoices.find(i => i.status === 'issued' && i.outstanding > 0)
    receiptForm.value = { receipt_no: '', cash_account_id: cashAccounts.value[0]?.id || '', amount: outstanding?.outstanding || 0, receipt_date: today(), method: 'bank', reference_no: '', invoice_id: outstanding?.id || '' }
  }
}
async function loadContractOpportunities(preserve = false) {
  const selected = contractForm.value.opportunity_id
  const selectedContact = contractForm.value.contact_id
  contractForm.value.opportunity_id = ''
  contractForm.value.contact_id = ''
  contractOpportunities.value = []
  contractContacts.value = []
  if (!contractForm.value.customer_id) return
  try {
    const result = await api<{ opportunities: any[]; contacts?: any[] }>(`/crm/customers/${contractForm.value.customer_id}`)
    contractOpportunities.value = result.opportunities.filter(item => item.stage !== 'lost' && (item.stage !== 'won' || item.id === selected))
    contractContacts.value = result.contacts || []
    if (preserve && contractOpportunities.value.some(item => item.id === selected)) contractForm.value.opportunity_id = selected
    if (preserve && contractContacts.value.some(item => item.id === selectedContact)) contractForm.value.contact_id = selectedContact
  } catch { /* 无 CRM 权限时仍可直接创建合同 */ }
}
async function createContract() {
  saving.value = true; error.value = ''
  try {
    const editing = Boolean(targetId.value)
    const result = await api<Detail>(editing ? `/sales/contracts/${targetId.value}` : '/sales/contracts', { method: editing ? 'PATCH' : 'POST', body: JSON.stringify(contractForm.value) })
    action.value = null; targetId.value = ''; notify(editing ? '草稿合同已更新' : '合同已创建'); await load(); await openDetail(result.contract.id)
  } catch (exc) { showError(exc) } finally { saving.value = false }
}
async function submitAction() {
  if (!action.value || (action.value !== 'reason' && !detail.value)) return
  saving.value = true; error.value = ''
  const contractId = detail.value?.contract.id || ''
  try {
    if (action.value === 'milestone') await api(targetId.value ? `/sales/milestones/${targetId.value}` : `/sales/contracts/${contractId}/milestones`, { method: targetId.value ? 'PATCH' : 'POST', body: JSON.stringify(milestoneForm.value) })
    else if (action.value === 'invoice') await api(`/sales/contracts/${contractId}/invoices`, { method: 'POST', body: JSON.stringify(invoiceForm.value) })
    else if (action.value === 'receipt') await api(`/sales/contracts/${contractId}/receipts`, { method: 'POST', body: JSON.stringify({ ...receiptForm.value, allocations: [{ invoice_id: receiptForm.value.invoice_id, amount: receiptForm.value.amount }] }) })
    else if (action.value === 'evidence') await api(`/sales/milestones/${targetId.value}/complete`, { method: 'POST', body: JSON.stringify({ evidence: evidence.value }) })
    else if (action.value === 'reason') {
      const path = reasonAction.value === 'void' ? `/sales/invoices/${targetId.value}/void` : reasonAction.value === 'reverse' ? `/sales/receipts/${targetId.value}/reverse` : `/sales/contracts/${contractId}/terminate`
      await api(path, { method: 'POST', body: JSON.stringify({ reason: reason.value, effective_date: today() }) })
    }
    notify('业务已办理并同步财务链路'); action.value = null; await load()
  } catch (exc) { showError(exc) } finally { saving.value = false }
}
function askDelete(kind: 'contract' | 'milestone'): void {
  const title = kind === 'contract' ? contractForm.value.title : milestoneForm.value.title
  confirmDelete.value = { kind, id: targetId.value, title }
}
async function removeRecord(): Promise<void> {
  if (!confirmDelete.value || deleting.value) return
  deleting.value = true
  const current = confirmDelete.value
  try {
    await api(current.kind === 'contract' ? `/sales/contracts/${current.id}` : `/sales/milestones/${current.id}`, { method: 'DELETE' })
    confirmDelete.value = null; action.value = null; targetId.value = ''
    if (current.kind === 'contract') detail.value = null
    notify(current.kind === 'contract' ? '草稿合同已删除' : '执行节点已删除')
    await load()
  } catch (exc) { confirmDelete.value = null; showError(exc) } finally { deleting.value = false }
}
function contractMenu(contract: Contract): ContextMenuItem[] {
  return [
    { id: 'open', label: '打开合同', icon: 'briefcase', action: () => openDetail(contract.id) },
    { id: 'attachments', label: '合同附件', icon: 'paperclip', action: async () => { await openDetail(contract.id); attachmentTarget.value = { type: 'sales_contract', id: contract.id, title: '合同附件' } } },
    { id: 'copy', label: '复制合同编号', icon: 'copy', action: () => copyText(contract.contract_no) },
    ...(contract.status === 'draft' ? [{ id: 'edit', label: '浏览与编辑草稿', icon: 'edit', action: () => openAction('contract', contract.id) }, { id: 'submit', label: '提交审批', icon: 'arrow-up-right', action: () => simpleAction(`/sales/contracts/${contract.id}/submit`, '合同已提交审批') }] : []),
    ...(contract.status === 'pending' ? [{ id: 'approve', label: '审批生效', icon: 'check-circle', action: () => simpleAction(`/sales/contracts/${contract.id}/approve`, '合同已生效') }] : []),
  ]
}
async function simpleAction(path: string, message: string) { try { await api(path, { method: 'POST' }); notify(message); await load() } catch (exc) { showError(exc) } }
function reasonFor(kind: 'void' | 'reverse' | 'terminate', id: string) { reasonAction.value = kind; openAction('reason', id) }
onMounted(async () => { await load(); try { customers.value = (await api<{ items: any[] }>('/crm/customers?limit=100')).items; cashAccounts.value = (await api<{ items: any[] }>('/finance/cash/accounts')).items } catch { /* 权限不足时不显示创建与收款 */ } })
</script>

<template>
  <div class="page">
    <div class="page-head"><div><h1 class="page-title">销售经营</h1><p class="page-subtitle">合同、执行、开票、收款与应收闭环，业务单据自动生成待审核财务凭证</p></div><button class="btn btn-primary" @click="openAction('contract')"><Icon name="plus" :size="15" />新建合同</button></div>
    <div v-if="error" class="alert">{{ error }}</div>
    <div class="stats-grid"><div class="card stat"><span>合同金额</span><strong>{{ money(summary.contract_amount) }}</strong><small>执行中 {{ summary.active_contracts }} 份</small></div><div class="card stat"><span>累计开票</span><strong>{{ money(summary.invoiced_amount) }}</strong><small>合同开票进度</small></div><div class="card stat"><span>累计收款</span><strong>{{ money(summary.received_amount) }}</strong><small>已按发票核销</small></div><div class="card stat" :class="{ risk: summary.receivable_amount > 0 }"><span>应收余额</span><strong>{{ money(summary.receivable_amount) }}</strong><small>逾期 {{ money(summary.overdue_amount) }} · {{ summary.overdue_invoices }} 张</small></div></div>
    <div class="tabs"><button :class="{ active: tab === 'contracts' }" @click="tab = 'contracts'">销售合同</button><button :class="{ active: tab === 'invoices' }" @click="tab = 'invoices'">发票与应收</button><button :class="{ active: tab === 'receipts' }" @click="tab = 'receipts'">收款记录</button></div>
    <div v-if="loading" class="card state">加载中…</div>
    <section v-else-if="tab === 'contracts'" class="card table-card"><div class="table contract-row table-head"><span>合同</span><span>合同金额</span><span>开票 / 收款</span><span>应收余额</span><span>状态</span></div><button v-for="contract in contracts" :key="contract.id" class="table contract-row table-row" v-contextmenu="contractMenu(contract)" @click="openDetail(contract.id)"><span><b>{{ contract.title }}</b><small>{{ contract.contract_no }} · {{ contract.start_date }} 至 {{ contract.end_date }}</small></span><span class="num strong">{{ money(contract.amount) }}</span><span><b>{{ money(contract.invoiced) }} / {{ money(contract.received) }}</b><span class="progress"><i :style="{ width: `${Math.min(100, contract.amount ? contract.received / contract.amount * 100 : 0)}%` }" /></span></span><span class="num" :class="{ danger: contract.receivable > 0 }">{{ money(contract.receivable) }}</span><span><i class="chip" :class="contract.status === 'active' ? 'chip-accent' : contract.status === 'completed' ? 'chip-success' : 'chip-neutral'">{{ statusLabels[contract.status] }}</i></span></button><div v-if="!contracts.length" class="state">暂无销售合同</div></section>
    <section v-else-if="tab === 'invoices'" class="card table-card"><div class="table invoice-row table-head"><span>发票号码</span><span>开票金额</span><span>到期日</span><span>未收余额</span><span>操作</span></div><div v-for="invoice in invoices" :key="invoice.id" class="table invoice-row table-row"><span><b class="mono">{{ invoice.invoice_no }}</b><small>{{ invoice.status === 'issued' ? '正常发票' : '已作废' }}</small></span><span class="num">{{ money(invoice.amount) }}</span><span :class="{ danger: invoice.overdue }">{{ invoice.due_date }}<small v-if="invoice.overdue">已逾期</small></span><span class="num">{{ money(invoice.outstanding) }}</span><span><button v-if="invoice.status === 'issued' && !invoice.received" class="btn btn-sm btn-ghost" @click="reasonFor('void', invoice.id)">作废</button><button v-else class="btn btn-sm" @click="openDetail(invoice.contract_id)">查看</button></span></div><div v-if="!invoices.length" class="state">暂无发票</div></section>
    <section v-else class="card table-card"><div class="table receipt-row table-head"><span>收款单号</span><span>收款金额</span><span>收款日期</span><span>状态</span><span>操作</span></div><div v-for="receipt in receipts" :key="receipt.id" class="table receipt-row table-row"><span><b class="mono">{{ receipt.receipt_no }}</b><small>{{ receipt.reference_no || '无银行流水号' }}</small></span><span class="num strong">{{ money(receipt.amount) }}</span><span>{{ receipt.receipt_date }}</span><span><i class="chip" :class="receipt.status === 'confirmed' ? 'chip-success' : 'chip-neutral'">{{ statusLabels[receipt.status] }}</i></span><span><button v-if="receipt.status === 'confirmed'" class="btn btn-sm btn-ghost" @click="reasonFor('reverse', receipt.id)">冲销</button><button v-else class="btn btn-sm" @click="openDetail(receipt.contract_id)">查看</button></span></div><div v-if="!receipts.length" class="state">暂无收款记录</div></section>

    <Teleport to="body"><div v-if="detail" class="modal-backdrop" @mousedown.self="detail = null"><div class="modal sales-detail"><div class="modal-head"><div><h2>{{ detail.contract.title }}</h2><p class="muted">{{ detail.contract.contract_no }} · <span class="chip chip-accent">{{ statusLabels[detail.contract.status] }}</span><template v-if="detail.contract.contact_name_snapshot"> · 对接人 {{ detail.contract.contact_name_snapshot }}</template></p></div><button class="icon-btn" @click="detail = null"><Icon name="x" /></button></div><div class="detail-actions"><button v-if="detail.contract.status === 'draft'" class="btn btn-sm" @click="openAction('contract', detail.contract.id)">编辑草稿</button><button v-if="detail.contract.status === 'draft'" class="btn btn-sm" @click="simpleAction(`/sales/contracts/${detail.contract.id}/submit`, '合同已提交审批')">提交审批</button><button v-if="detail.contract.status === 'pending'" class="btn btn-sm" @click="simpleAction(`/sales/contracts/${detail.contract.id}/withdraw`, '合同已撤回为草稿')">撤回编辑</button><button v-if="detail.contract.status === 'pending'" class="btn btn-sm btn-primary" @click="simpleAction(`/sales/contracts/${detail.contract.id}/approve`, '合同已生效')">审批生效</button><template v-if="detail.contract.status === 'active'"><button class="btn btn-sm" @click="openAction('milestone')">添加执行节点</button><button class="btn btn-sm" @click="openAction('invoice')">开具发票</button><button class="btn btn-sm" @click="openAction('receipt')">登记收款</button><button class="btn btn-sm" @click="simpleAction(`/sales/contracts/${detail.contract.id}/complete`, '合同已完成')">完成合同</button><button class="btn btn-sm danger" @click="reasonFor('terminate', detail.contract.id)">终止</button></template><button class="btn btn-sm" @click="attachmentTarget = { type: 'sales_contract', id: detail.contract.id, title: '合同附件' }">合同附件</button></div><div class="amount-grid"><div><span>合同金额</span><b>{{ money(detail.contract.amount) }}</b></div><div><span>已开票</span><b>{{ money(detail.contract.invoiced) }}</b></div><div><span>已收款</span><b>{{ money(detail.contract.received) }}</b></div><div><span>应收余额</span><b :class="{ danger: detail.contract.receivable > 0 }">{{ money(detail.contract.receivable) }}</b></div></div><div class="detail-body"><section><h3>执行里程碑 <span>{{ detail.milestones.filter(m => m.status === 'completed').length }}/{{ detail.milestones.length }}</span></h3><div v-for="milestone in detail.milestones" :key="milestone.id" class="milestone"><i :class="{ done: milestone.status === 'completed' }" /><span><b>{{ milestone.title }}</b><small>到期 {{ milestone.due_date }} · {{ money(milestone.amount) }}<em v-if="milestone.evidence"> · {{ milestone.evidence }}</em></small></span><button v-if="milestone.status !== 'completed'" class="btn btn-sm" @click="openAction('milestone', milestone.id)">编辑</button><button v-if="milestone.status !== 'completed'" class="btn btn-sm" @click="openAction('evidence', milestone.id)">确认完成</button><i v-else class="chip chip-success">已完成</i></div></section><section><h3>发票与收款</h3><div class="document-grid"><div><div v-for="invoice in detail?.invoices" :key="invoice.id" class="document-line"><span>{{ invoice.invoice_no }}</span><b>{{ money(invoice.amount) }}</b><small>未收 {{ money(invoice.outstanding) }}</small><button class="btn btn-sm" @click="attachmentTarget = { type: 'sales_invoice', id: invoice.id, title: `发票附件 · ${invoice.invoice_no}` }">附件</button></div><p v-if="!detail?.invoices.length" class="muted">尚未开票</p></div><div><div v-for="receipt in detail.receipts" :key="receipt.id" class="document-line"><span>{{ receipt.receipt_no }}</span><b>{{ money(receipt.amount) }}</b><small>{{ statusLabels[receipt.status] }}</small><button class="btn btn-sm" @click="attachmentTarget = { type: 'sales_receipt', id: receipt.id, title: `收款附件 · ${receipt.receipt_no}` }">附件</button></div><p v-if="!detail.receipts.length" class="muted">尚未收款</p></div></div></section></div></div></div></Teleport>

    <Teleport to="body"><div v-if="attachmentTarget" class="modal-backdrop" @mousedown.self="attachmentTarget = null"><div class="modal wide"><div class="modal-head"><h2>{{ attachmentTarget.title }}</h2><button class="icon-btn" @click="attachmentTarget = null"><Icon name="x" /></button></div><div class="modal-body"><AttachmentPanel :resource-type="attachmentTarget.type" :resource-id="attachmentTarget.id" :title="attachmentTarget.title" :category="attachmentTarget.type" /></div></div></div></Teleport>

    <Teleport to="body"><div v-if="action" class="modal-backdrop"><div class="modal" :class="{ wide: action === 'contract' }"><div class="modal-head"><h2>{{ action === 'contract' ? (targetId ? '浏览与编辑草稿合同' : '新建销售合同') : action === 'milestone' ? (targetId ? '编辑执行节点' : '添加执行节点') : action === 'invoice' ? '开具发票' : action === 'receipt' ? '登记并核销收款' : action === 'evidence' ? '确认执行完成' : '填写业务原因' }}</h2><button class="icon-btn" @click="action = null"><Icon name="x" /></button></div><div class="modal-body form-grid"><template v-if="action === 'contract'"><label>合同编号 *<input v-model="contractForm.contract_no" /></label><label>客户 *<select v-model="contractForm.customer_id" @change="loadContractOpportunities()"><option value="">请选择客户</option><option v-for="customer in customers" :value="customer.id">{{ customer.name }}</option></select></label><label>合同联系人<select v-model="contractForm.contact_id"><option value="">未指定</option><option v-for="contact in contractContacts.filter(item => item.is_active || item.id === contractForm.contact_id)" :key="contact.id" :value="contact.id">{{ contact.name }}<template v-if="contact.job_title"> · {{ contact.job_title }}</template><template v-if="!contact.is_active">（已停用）</template></option></select></label><label v-if="contractOpportunities.length">关联商机<select v-model="contractForm.opportunity_id"><option value="">不关联</option><option v-for="opportunity in contractOpportunities" :value="opportunity.id">{{ opportunity.title }} · {{ money(opportunity.amount) }}</option></select></label><label class="full">合同名称 *<input v-model="contractForm.title" /></label><label>合同金额 *<input v-model.number="contractForm.amount" type="number" min="0.01" /></label><label>签订日期<input v-model="contractForm.sign_date" type="date" /></label><label>开始日期<input v-model="contractForm.start_date" type="date" /></label><label>结束日期<input v-model="contractForm.end_date" type="date" /></label><label class="full">主要条款<textarea v-model="contractForm.terms" rows="3" /></label><label class="check full"><input v-model="contractForm.submit" type="checkbox" />保存后立即提交审批</label></template><template v-else-if="action === 'milestone'"><label class="full">节点名称<input v-model="milestoneForm.title" /></label><label>到期日期<input v-model="milestoneForm.due_date" type="date" /></label><label>执行金额<input v-model.number="milestoneForm.amount" type="number" min="0" /></label></template><template v-else-if="action === 'invoice'"><label>发票号码<input v-model="invoiceForm.invoice_no" /></label><label>发票类型<select v-model="invoiceForm.invoice_type"><option value="normal">普通发票</option><option value="special">专用发票</option><option value="receipt">收据</option></select></label><label>价税合计<input v-model.number="invoiceForm.amount" type="number" min="0.01" /></label><label>税额<input v-model.number="invoiceForm.tax_amount" type="number" min="0" /></label><label>开票日期<input v-model="invoiceForm.invoice_date" type="date" /></label><label>应收日期<input v-model="invoiceForm.due_date" type="date" /></label><label class="full">购买方税号<input v-model="invoiceForm.buyer_tax_no" /></label></template><template v-else-if="action === 'receipt'"><label>收款单号<input v-model="receiptForm.receipt_no" /></label><label>资金账户<select v-model="receiptForm.cash_account_id"><option v-for="account in cashAccounts" :value="account.id">{{ account.name }}</option></select></label><label>核销发票<select v-model="receiptForm.invoice_id" @change="receiptForm.amount = detail?.invoices.find(i => i.id === receiptForm.invoice_id)?.outstanding || 0"><option v-for="invoice in detail?.invoices.filter(i => i.status === 'issued' && i.outstanding > 0)" :value="invoice.id">{{ invoice.invoice_no }} · 未收 {{ money(invoice.outstanding) }}</option></select></label><label>本次收款<input v-model.number="receiptForm.amount" type="number" min="0.01" /></label><label>收款日期<input v-model="receiptForm.receipt_date" type="date" /></label><label>银行流水号<input v-model="receiptForm.reference_no" /></label></template><template v-else-if="action === 'evidence'"><label class="full">完成证据或验收说明<textarea v-model="evidence" rows="4" placeholder="记录验收单、交付链接或完成说明" /></label></template><template v-else><label class="full">业务原因<textarea v-model="reason" rows="4" placeholder="必填，原始单据与原因将永久留痕" /></label></template></div><div class="modal-foot record-actions"><button v-if="targetId && (action === 'contract' || action === 'milestone')" class="btn btn-danger danger-zone" @click="askDelete(action)"><Icon name="trash" :size="13" />删除</button><button class="btn" @click="action = null">取消</button><button class="btn btn-primary" :disabled="saving" @click="action === 'contract' ? createContract() : submitAction()">确认提交</button></div></div></div></Teleport>
    <ConfirmDialog v-if="confirmDelete" :title="confirmDelete.kind === 'contract' ? '删除草稿合同' : '删除执行节点'" :message="`确定删除“${confirmDelete.title}”吗？已产生业务单据或验收证据时系统会拒绝删除。`" :busy="deleting" @cancel="confirmDelete = null" @confirm="removeRecord" />
    <Transition name="toast"><div v-if="toast" class="toast">{{ toast }}</div></Transition>
  </div>
</template>

<style scoped>
.danger-zone{margin-right:auto}.record-actions{position:sticky;bottom:0;background:var(--bg-surface)}.btn-danger{border-color:var(--danger);background:var(--danger-soft);color:var(--danger)}
.stats-grid{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:14px;margin-bottom:18px}.stat{padding:18px 20px;display:flex;flex-direction:column;gap:7px}.stat>span{color:var(--text-secondary);font-size:12px}.stat strong{font-size:23px;letter-spacing:-.035em}.stat small{color:var(--text-tertiary);font-size:11px}.stat.risk{border-color:var(--warning)}.tabs{display:flex;gap:5px;margin-bottom:14px}.tabs button{padding:7px 14px;border:1px solid var(--border);border-radius:var(--radius-full);background:var(--bg-surface);color:var(--text-secondary)}.tabs button.active{border-color:var(--accent);background:var(--accent-soft);color:var(--accent)}.table-card{overflow:hidden}.table{display:grid;align-items:center;gap:16px;padding:13px 18px}.contract-row{grid-template-columns:1.5fr .8fr 1fr .7fr .55fr}.invoice-row,.receipt-row{grid-template-columns:1.1fr .7fr .7fr .7fr .45fr}.table-head{border-bottom:1px solid var(--border);background:var(--bg-subtle);color:var(--text-tertiary);font-size:11px}.table-row{width:100%;border:0;border-bottom:1px solid var(--border-subtle);background:transparent;color:var(--text-secondary);text-align:left;font-size:12px}.table-row:hover{background:var(--bg-hover)}.table-row>span{display:flex;flex-direction:column;gap:5px}.table-row small{color:var(--text-tertiary);font-size:10px}.progress{width:100%;height:3px;margin-top:4px;overflow:hidden;border-radius:3px;background:var(--bg-muted)}.progress i{display:block;height:100%;background:var(--accent)}.danger{color:var(--danger)!important}.strong{font-weight:650}.state{padding:42px;text-align:center;color:var(--text-tertiary)}.sales-detail{width:min(920px,95vw);max-height:92vh;overflow:auto}.detail-actions{display:flex;flex-wrap:wrap;gap:7px;padding:0 22px 16px}.amount-grid{display:grid;grid-template-columns:repeat(4,1fr);margin:0 22px;border:1px solid var(--border);border-radius:var(--radius-md);background:var(--bg-subtle)}.amount-grid>div{display:flex;flex-direction:column;gap:6px;padding:14px;border-right:1px solid var(--border)}.amount-grid>div:last-child{border:0}.amount-grid span{color:var(--text-tertiary);font-size:11px}.amount-grid b{font-size:14px}.detail-body{padding:6px 22px 22px}.detail-body section{margin-top:22px}.detail-body h3{display:flex;justify-content:space-between;margin:0 0 10px;font-size:14px}.detail-body h3 span{color:var(--text-tertiary);font-size:11px}.milestone{display:flex;align-items:center;gap:12px;padding:11px 0;border-bottom:1px solid var(--border-subtle)}.milestone>i:first-child{width:9px;height:9px;border:2px solid var(--warning);border-radius:50%}.milestone>i.done{border-color:var(--success);background:var(--success)}.milestone>span{display:flex;flex:1;flex-direction:column;gap:4px}.milestone small{color:var(--text-tertiary)}.milestone em{font-style:normal}.document-grid{display:grid;grid-template-columns:1fr 1fr;gap:20px}.document-line{display:grid;grid-template-columns:1fr auto;gap:4px;padding:10px 0;border-bottom:1px solid var(--border-subtle)}.document-line small{grid-column:1/-1;color:var(--text-tertiary)}.form-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:14px}.form-grid label{display:flex;flex-direction:column;gap:6px;color:var(--text-secondary);font-size:12px}.form-grid input,.form-grid select,.form-grid textarea{min-height:38px;padding:8px 10px;border:1px solid var(--border);border-radius:var(--radius-md);background:var(--bg-surface);color:var(--text-primary)}.form-grid .full{grid-column:1/-1}.form-grid .check{flex-direction:row;align-items:center}.alert{margin-bottom:14px;padding:10px 12px;border-radius:var(--radius-md);background:var(--danger-soft);color:var(--danger)}.muted{color:var(--text-tertiary);font-size:12px}.toast{position:fixed;z-index:100;bottom:25px;left:50%;transform:translateX(-50%);padding:10px 18px;border-radius:var(--radius-full);background:var(--text-primary);color:var(--bg-surface)}@media(max-width:1100px){.stats-grid{grid-template-columns:repeat(2,1fr)}.contract-row{grid-template-columns:1.5fr .8fr 1fr .6fr}.contract-row>span:nth-child(4){display:none}.amount-grid{grid-template-columns:repeat(2,1fr)}}
</style>
