<script setup lang="ts">
import { onMounted, ref } from 'vue'

import { api, ApiError } from '../api/client'
import AttachmentPanel from '../components/AttachmentPanel.vue'
import ConfirmDialog from '../components/ConfirmDialog.vue'
import ContactManager from '../components/ContactManager.vue'
import Icon from '../components/Icon.vue'
import { copyText, type ContextMenuItem } from '../utils/contextMenu'
import { setOperationStatus } from '../stores/status'

interface Customer {
  id: string
  name: string
  industry: string
  contact_name: string
  contact_phone: string
  contact_email: string
  contact_count?: number
  status: string
  owner_id: string
  is_private: boolean
  tags: string[]
  notes: string
  created_at: string | null
  updated_at: string | null
}

interface FollowUp {
  id: string
  contact_id?: string | null
  contact_name_snapshot?: string
  content: string
  next_step: string
  created_at: string | null
}

interface Opportunity {
  id: string
  title: string
  amount: number
  stage: string
  expected_close_date: string
}

interface CustomerDetail {
  customer: Customer
  contacts: Array<{ id: string; name: string; job_title: string; department: string; phone: string; email: string; is_primary: boolean; is_active: boolean; notes: string; in_use: boolean }>
  followups: FollowUp[]
  opportunities: Opportunity[]
  tasks: { id: string; title: string; description?: string; status: string; due_date: string; source?: string }[]
  sales_contracts?: { id: string; contract_no: string; title: string; amount: number; status: string; end_date: string }[]
  sales_invoices?: { id: string; invoice_no: string; amount: number; status: string; due_date: string }[]
  sales_receipts?: { id: string; receipt_no: string; amount: number; status: string; receipt_date: string }[]
}

interface Stats {
  customers: number
  customers_by_status: Record<string, number>
  opportunities: number
  pipeline_amount: number
  open_tasks: number
}

const statusOptions = [
  { value: '', label: '全部' },
  { value: 'lead', label: '潜在客户' },
  { value: 'active', label: '合作中' },
  { value: 'inactive', label: '已流失' },
]
const statusLabel: Record<string, string> = { lead: '潜在客户', active: '合作中', inactive: '已流失' }
const statusTone: Record<string, string> = { lead: 'chip-accent', active: 'chip-success', inactive: 'chip-neutral' }
const stageLabels: Record<string, string> = { lead: '初步接洽', qualified: '已确认需求', proposal: '方案报价', negotiation: '商务谈判', won: '赢单', lost: '输单' }

const customers = ref<Customer[]>([])
const total = ref(0)
const q = ref('')
const status = ref('')
const loading = ref(false)
const error = ref('')
const stats = ref<Stats | null>(null)
const detail = ref<CustomerDetail | null>(null)
const detailLoading = ref(false)
const followupText = ref('')
const followupNext = ref('')
const followupContactId = ref('')
const opportunityForm = ref({ title: '', amount: 0, expected_close_date: '' })

const showCreate = ref(false), editingCustomerId = ref('')
const createForm = ref({
  name: '',
  industry: '',
  contact_name: '',
  contact_phone: '',
  contact_email: '',
  status: 'lead',
  is_private: false,
  notes: '',
})
const activityEditor = ref<'followup' | 'opportunity' | 'task' | null>(null), activityId = ref('')
const activityForm = ref({ content: '', next_step: '', contact_id: '', title: '', amount: 0, stage: 'lead', expected_close_date: '', description: '', due_date: '', status: 'open' })
const confirmDelete = ref<{ title: string; message: string; path: string; after: 'customer' | 'activity' } | null>(null), deleting = ref(false)
const saving = ref(false)
const toast = ref('')

function notify(message: string): void {
  toast.value = message
  setOperationStatus(message, 'success')
  window.setTimeout(() => (toast.value = ''), 2200)
}

async function load(): Promise<void> {
  loading.value = true
  error.value = ''
  try {
    const params = new URLSearchParams()
    if (q.value.trim()) params.set('q', q.value.trim())
    if (status.value) params.set('status', status.value)
    const res = await api<{ items: Customer[]; total: number }>(`/crm/customers?${params.toString()}`)
    customers.value = res.items
    total.value = res.total
  } catch (exc) {
    error.value = exc instanceof ApiError ? exc.message : '加载失败'
  } finally {
    loading.value = false
  }
}

async function loadStats(): Promise<void> {
  try {
    stats.value = await api<Stats>('/crm/stats')
  } catch {
    stats.value = null
  }
}

function setStatus(value: string): void {
  status.value = value
  void load()
}

async function openDetail(id: string): Promise<void> {
  detailLoading.value = true
  try {
    detail.value = await api<CustomerDetail>(`/crm/customers/${id}/360`)
  } catch (exc) {
    error.value = exc instanceof ApiError ? exc.message : '加载客户详情失败'
  } finally {
    detailLoading.value = false
  }
}

function openCustomerForm(customer?: Customer): void {
  editingCustomerId.value = customer?.id || ''
  createForm.value = customer ? {
    name: customer.name, industry: customer.industry, contact_name: customer.contact_name,
    contact_phone: customer.contact_phone, contact_email: customer.contact_email,
    status: customer.status, is_private: customer.is_private, notes: customer.notes,
  } : { name: '', industry: '', contact_name: '', contact_phone: '', contact_email: '', status: 'lead', is_private: false, notes: '' }
  showCreate.value = true
}

async function saveCustomer(): Promise<void> {
  if (!createForm.value.name.trim() || saving.value) return
  saving.value = true
  try {
    const editing = Boolean(editingCustomerId.value)
    await api<Customer>(editing ? `/crm/customers/${editingCustomerId.value}` : '/crm/customers', { method: editing ? 'PATCH' : 'POST', body: JSON.stringify(createForm.value) })
    showCreate.value = false
    editingCustomerId.value = ''
    notify(editing ? '客户资料已更新' : '客户已创建')
    await Promise.all([load(), loadStats()])
    if (editing && detail.value) await openDetail(detail.value.customer.id)
  } catch (exc) {
    error.value = exc instanceof ApiError ? exc.message : '保存失败'
  } finally {
    saving.value = false
  }
}

function openActivityEditor(kind: 'followup' | 'opportunity' | 'task', item: FollowUp | Opportunity | CustomerDetail['tasks'][number]): void {
  activityId.value = item.id
  activityEditor.value = kind
  if (kind === 'followup') {
    const row = item as FollowUp
    activityForm.value = { ...activityForm.value, content: row.content, next_step: row.next_step, contact_id: row.contact_id || '' }
  } else if (kind === 'opportunity') {
    const row = item as Opportunity
    activityForm.value = { ...activityForm.value, title: row.title, amount: row.amount, stage: row.stage, expected_close_date: row.expected_close_date }
  } else {
    const row = item as CustomerDetail['tasks'][number]
    activityForm.value = { ...activityForm.value, title: row.title, description: row.description || '', due_date: row.due_date, status: row.status }
  }
}

async function saveActivity(): Promise<void> {
  if (!activityEditor.value || saving.value) return
  saving.value = true
  try {
    const kind = activityEditor.value
    const path = kind === 'followup' ? `/crm/followups/${activityId.value}` : kind === 'opportunity' ? `/crm/opportunities/${activityId.value}` : `/crm/tasks/${activityId.value}`
    const payload = kind === 'followup' ? { content: activityForm.value.content, next_step: activityForm.value.next_step, contact_id: activityForm.value.contact_id || null } : kind === 'opportunity' ? { title: activityForm.value.title, amount: activityForm.value.amount, stage: activityForm.value.stage, expected_close_date: activityForm.value.expected_close_date } : { title: activityForm.value.title, description: activityForm.value.description, due_date: activityForm.value.due_date, status: activityForm.value.status }
    await api(path, { method: 'PATCH', body: JSON.stringify(payload) })
    activityEditor.value = null
    notify('记录已更新')
    if (detail.value) await openDetail(detail.value.customer.id)
    await loadStats()
  } catch (exc) { error.value = exc instanceof ApiError ? exc.message : '保存失败' } finally { saving.value = false }
}

function askDeleteCustomer(): void {
  if (!editingCustomerId.value) return
  confirmDelete.value = { title: '删除客户', message: `确定删除“${createForm.value.name}”吗？\n有跟进、商机、合同、发票、收款或附件时不能删除，建议将状态改为“已流失”。`, path: `/crm/customers/${editingCustomerId.value}`, after: 'customer' }
}

function askDeleteActivity(): void {
  if (!activityEditor.value) return
  const label = activityEditor.value === 'followup' ? '跟进记录' : activityEditor.value === 'opportunity' ? '商机' : '任务'
  const path = activityEditor.value === 'followup' ? `/crm/followups/${activityId.value}` : activityEditor.value === 'opportunity' ? `/crm/opportunities/${activityId.value}` : `/crm/tasks/${activityId.value}`
  confirmDelete.value = { title: `删除${label}`, message: `确定删除这条${label}吗？\n被合同引用的商机和流程生成的任务不能删除。`, path, after: 'activity' }
}

async function removeRecord(): Promise<void> {
  if (!confirmDelete.value || deleting.value) return
  deleting.value = true
  const action = confirmDelete.value
  try {
    await api(action.path, { method: 'DELETE' })
    confirmDelete.value = null
    if (action.after === 'customer') {
      showCreate.value = false; editingCustomerId.value = ''; detail.value = null
      await Promise.all([load(), loadStats()])
    } else {
      activityEditor.value = null
      if (detail.value) await openDetail(detail.value.customer.id)
      await loadStats()
    }
    notify('记录已删除')
  } catch (exc) { confirmDelete.value = null; error.value = exc instanceof ApiError ? exc.message : '删除失败' } finally { deleting.value = false }
}

async function addFollowup(): Promise<void> {
  if (!detail.value || !followupText.value.trim()) return
  try {
    await api(`/crm/customers/${detail.value.customer.id}/followups`, {
      method: 'POST',
      body: JSON.stringify({ content: followupText.value.trim(), next_step: followupNext.value.trim(), contact_id: followupContactId.value || null }),
    })
    followupText.value = ''
    followupNext.value = ''
    followupContactId.value = ''
    await openDetail(detail.value.customer.id)
    notify('跟进已记录')
  } catch (exc) {
    error.value = exc instanceof ApiError ? exc.message : '记录失败'
  }
}

async function addOpportunity(): Promise<void> {
  if (!detail.value || !opportunityForm.value.title.trim() || opportunityForm.value.amount <= 0) return
  try {
    await api(`/crm/customers/${detail.value.customer.id}/opportunities`, {
      method: 'POST', body: JSON.stringify({ ...opportunityForm.value, stage: 'lead' }),
    })
    opportunityForm.value = { title: '', amount: 0, expected_close_date: '' }
    notify('商机已创建，可在销售合同中关联')
    await openDetail(detail.value.customer.id)
    await loadStats()
  } catch (exc) {
    error.value = exc instanceof ApiError ? exc.message : '创建商机失败'
  }
}

function customerMenu(customer: Customer): ContextMenuItem[] {
  return [
    { id: 'open', label: '打开客户 360', icon: 'users', action: () => openDetail(customer.id) },
    { id: 'edit', label: '浏览与编辑客户', icon: 'edit', action: () => openCustomerForm(customer) },
    { id: 'followup', label: '记录跟进', icon: 'edit', action: async () => { await openDetail(customer.id); followupText.value = '' } },
    { id: 'copy', label: '复制客户名称', icon: 'copy', action: () => copyText(customer.name) },
  ]
}

function money(value: number): string {
  return `¥ ${Math.round(value).toLocaleString('zh-CN')}`
}

onMounted(() => {
  void load()
  void loadStats()
})
</script>

<template>
  <div class="page">
    <div class="page-head">
      <div>
        <h1 class="page-title">客户</h1>
        <p class="page-subtitle">客户、跟进、商机与任务统一在一个视图里；AI 助手可查询，写操作走审批</p>
      </div>
      <button class="btn btn-primary" @click="openCustomerForm()">
        <Icon name="users" :size="15" />
        新建客户
      </button>
    </div>

    <div v-if="stats" class="stats">
      <div class="card stat">
        <div class="stat-label">客户总数</div>
        <div class="stat-value num">{{ stats.customers }}</div>
        <div class="stat-hint">合作中 {{ stats.customers_by_status.active ?? 0 }} · 潜在 {{ stats.customers_by_status.lead ?? 0 }}</div>
      </div>
      <div class="card stat">
        <div class="stat-label">商机金额</div>
        <div class="stat-value num">{{ money(stats.pipeline_amount) }}</div>
        <div class="stat-hint">{{ stats.opportunities }} 个商机</div>
      </div>
      <div class="card stat">
        <div class="stat-label">待办任务</div>
        <div class="stat-value num">{{ stats.open_tasks }}</div>
        <div class="stat-hint">今日到期优先处理</div>
      </div>
    </div>

    <div class="card">
      <div class="toolbar">
        <div class="search">
          <Icon name="search" :size="15" class="search-icon" />
          <input v-model="q" placeholder="搜索客户名称、联系人、电话…" @keydown.enter="load" />
        </div>
        <button class="btn btn-sm" @click="load">搜索</button>
        <div class="filters">
          <button
            v-for="item in statusOptions"
            :key="item.value"
            class="filter"
            :class="{ active: status === item.value }"
            @click="setStatus(item.value)"
          >
            {{ item.label }}
          </button>
        </div>
        <div class="toolbar-count faint num">共 {{ total }} 家</div>
      </div>

      <div v-if="error" class="alert">{{ error }}</div>

      <div v-if="loading" class="state">加载中…</div>
      <div v-else-if="!customers.length" class="state">
        <div class="state-title">没有找到客户</div>
        <div class="state-sub">换个关键词，或新建第一个客户</div>
      </div>
      <div v-else class="table">
        <div class="row row-head">
          <div>客户</div>
          <div>联系人</div>
          <div>状态</div>
          <div>标签</div>
          <div class="right">操作</div>
        </div>
        <button v-for="c in customers" :key="c.id" class="row row-data" v-contextmenu="customerMenu(c)" @click="openDetail(c.id)">
          <div class="name-cell">
            <span class="avatar">{{ c.name.slice(0, 1) }}</span>
            <span class="name-main">
              <span class="name">{{ c.name }}</span>
              <span class="sub">{{ c.industry || '未分类' }} · {{ c.is_private ? '私有' : '团队共享' }}</span>
            </span>
          </div>
          <div>
            <div>{{ c.contact_name || '—' }}<span v-if="(c.contact_count || 0) > 1" class="contact-count">共 {{ c.contact_count }} 人</span></div>
            <div class="sub">{{ c.contact_phone || c.contact_email || '' }}</div>
          </div>
          <div><span class="chip" :class="statusTone[c.status] || 'chip-neutral'">{{ statusLabel[c.status] || c.status }}</span></div>
          <div class="tags">
            <span v-for="tag in c.tags" :key="tag" class="chip chip-neutral">{{ tag }}</span>
            <span v-if="!c.tags.length" class="faint">—</span>
          </div>
          <div class="right">
            <span class="link">查看详情</span>
          </div>
        </button>
      </div>
    </div>

    <!-- 客户详情抽屉 -->
    <Teleport to="body">
      <div v-if="detail || detailLoading" class="drawer-backdrop" @mousedown.self="detail = null">
        <aside class="drawer">
          <template v-if="detail">
            <div class="drawer-head">
              <div>
                <div class="drawer-title">{{ detail.customer.name }}</div>
                <div class="drawer-sub">
                  {{ detail.customer.industry || '未分类' }} ·
                  <span class="chip" :class="statusTone[detail.customer.status] || 'chip-neutral'">
                    {{ statusLabel[detail.customer.status] || detail.customer.status }}
                  </span>
                </div>
              </div>
              <div class="drawer-actions"><button class="btn btn-sm" @click="openCustomerForm(detail.customer)"><Icon name="edit" :size="13" />编辑客户</button><button class="icon-btn" @click="detail = null"><Icon name="x" :size="16" /></button></div>
            </div>
            <div class="drawer-body">
              <section class="block">
                <div class="block-title">基本信息</div>
                <div class="kv"><span>联系人</span><span>{{ detail.customer.contact_name || '—' }}</span></div>
                <div class="kv"><span>电话</span><span class="num">{{ detail.customer.contact_phone || '—' }}</span></div>
                <div class="kv"><span>邮箱</span><span>{{ detail.customer.contact_email || '—' }}</span></div>
                <div class="kv"><span>备注</span><span>{{ detail.customer.notes || '—' }}</span></div>
              </section>

              <section class="block">
                <ContactManager :contacts="detail.contacts" :base-path="`/crm/customers/${detail.customer.id}/contacts`" item-path="/crm/contacts" title="全部联系人" @refresh="openDetail(detail.customer.id)" />
              </section>

              <section class="block">
                <div class="block-title">跟进记录 <span class="faint">· {{ detail.followups.length }}</span></div>
                <div class="composer">
                  <label class="followup-contact"><span>对接联系人</span><select v-model="followupContactId"><option value="">未指定</option><option v-for="contact in detail.contacts.filter(item => item.is_active)" :key="contact.id" :value="contact.id">{{ contact.name }}<template v-if="contact.job_title"> · {{ contact.job_title }}</template></option></select></label>
                  <textarea v-model="followupText" rows="2" placeholder="记录一次沟通…" />
                  <div class="composer-row">
                    <input v-model="followupNext" placeholder="下一步（可选）" />
                    <button class="btn btn-primary btn-sm" :disabled="!followupText.trim()" @click="addFollowup">添加跟进</button>
                  </div>
                </div>
                <div v-if="!detail.followups.length" class="empty-line">还没有跟进记录</div>
                <div v-for="f in detail.followups" :key="f.id" class="timeline">
                  <div class="dot" />
                  <button class="timeline-content" @click="openActivityEditor('followup', f)">
                    <div class="timeline-text">{{ f.content }}</div>
                    <div v-if="f.contact_name_snapshot" class="timeline-next">对接人：{{ f.contact_name_snapshot }}</div>
                    <div v-if="f.next_step" class="timeline-next">下一步：{{ f.next_step }}</div>
                    <div class="timeline-time">{{ f.created_at?.slice(0, 16).replace('T', ' ') }} · 点击编辑</div>
                  </button>
                </div>
              </section>

              <section class="block">
                <div class="block-title">商机 <span class="faint">· {{ detail.opportunities.length }}</span></div>
                <div class="composer opportunity-form">
                  <input v-model="opportunityForm.title" placeholder="商机名称" />
                  <div class="composer-row"><input v-model.number="opportunityForm.amount" type="number" min="0" placeholder="预计金额" /><input v-model="opportunityForm.expected_close_date" type="date" /><button class="btn btn-sm" @click="addOpportunity">新增</button></div>
                </div>
                <div v-if="!detail.opportunities.length" class="empty-line">暂无商机</div>
                <button v-for="o in detail.opportunities" :key="o.id" class="mini-row record-link" @click="openActivityEditor('opportunity', o)">
                  <span>{{ o.title }}<small class="faint">{{ stageLabels[o.stage] || o.stage }} · 点击编辑</small></span>
                  <span class="num">{{ money(o.amount) }}</span>
                </button>
              </section>

              <section v-if="detail.sales_contracts?.length" class="block">
                <div class="block-title">销售合同与履约 <span class="faint">· {{ detail.sales_contracts.length }}</span></div>
                <div v-for="contract in detail.sales_contracts" :key="contract.id" class="mini-row">
                  <span>{{ contract.title }}<small class="faint">{{ contract.contract_no }} · {{ contract.status }}</small></span>
                  <span class="num">{{ money(contract.amount) }}</span>
                </div>
              </section>
              <section v-if="detail.sales_invoices?.length" class="block">
                <div class="block-title">发票 <span class="faint">· {{ detail.sales_invoices.length }}</span></div>
                <div v-for="invoice in detail.sales_invoices" :key="invoice.id" class="mini-row">
                  <span>{{ invoice.invoice_no }}<small class="faint">到期 {{ invoice.due_date }}</small></span>
                  <span class="num">{{ money(invoice.amount) }}</span>
                </div>
              </section>
              <section v-if="detail.sales_receipts?.length" class="block">
                <div class="block-title">收款 <span class="faint">· {{ detail.sales_receipts.length }}</span></div>
                <div v-for="receipt in detail.sales_receipts" :key="receipt.id" class="mini-row">
                  <span>{{ receipt.receipt_no }}<small class="faint">{{ receipt.receipt_date }}</small></span>
                  <span class="num">{{ money(receipt.amount) }}</span>
                </div>
              </section>

              <section class="block">
                <div class="block-title">任务 <span class="faint">· {{ detail.tasks.length }}</span></div>
                <div v-if="!detail.tasks.length" class="empty-line">暂无任务</div>
                <button v-for="t in detail.tasks" :key="t.id" class="mini-row record-link" @click="openActivityEditor('task', t)">
                  <span :class="{ done: t.status === 'done' }">{{ t.title }}<small class="faint">{{ t.source === 'manual' || !t.source ? '手动任务' : '流程任务' }} · 点击编辑</small></span>
                  <span class="faint">{{ t.status === 'done' ? '已完成' : t.due_date || '无截止' }}</span>
                </button>
              </section>
              <AttachmentPanel :resource-type="'crm_customer'" :resource-id="detail.customer.id" title="客户附件" category="customer" />
            </div>
          </template>
          <div v-else class="state">加载中…</div>
        </aside>
      </div>
    </Teleport>

    <!-- 新建客户弹窗 -->
    <Teleport to="body">
      <div v-if="showCreate" class="modal-backdrop" @mousedown.self="showCreate = false">
        <div class="modal">
          <div class="modal-head">
            <h2>{{ editingCustomerId ? '浏览与编辑客户' : '新建客户' }}</h2>
            <button class="icon-btn" @click="showCreate = false"><Icon name="x" :size="16" /></button>
          </div>
          <div class="modal-body">
            <label class="field"><span>客户名称 *</span><input v-model="createForm.name" placeholder="例如：远山科技" /></label>
            <div class="two">
              <label class="field"><span>行业</span><input v-model="createForm.industry" placeholder="软件 / 制造…" /></label>
              <label class="field">
                <span>状态</span>
                <select v-model="createForm.status">
                  <option value="lead">潜在客户</option>
                  <option value="active">合作中</option>
                  <option value="inactive">已流失</option>
                </select>
              </label>
            </div>
            <div class="two">
              <label class="field"><span>主要联系人</span><input v-model="createForm.contact_name" /></label>
              <label class="field"><span>电话</span><input v-model="createForm.contact_phone" /></label>
            </div>
            <label class="field"><span>邮箱</span><input v-model="createForm.contact_email" type="email" /></label>
            <label class="field"><span>备注</span><textarea v-model="createForm.notes" rows="2" /></label>
            <label class="check"><input v-model="createForm.is_private" type="checkbox" /> 私有客户（仅负责人可见）</label>
          </div>
          <div class="modal-foot record-actions">
            <button v-if="editingCustomerId" class="btn btn-danger danger-zone" @click="askDeleteCustomer"><Icon name="trash" :size="13" />删除客户</button>
            <button class="btn" @click="showCreate = false">取消</button>
            <button class="btn btn-primary" :disabled="!createForm.name.trim() || saving" @click="saveCustomer">
              {{ saving ? '保存中…' : editingCustomerId ? '保存修改' : '创建客户' }}
            </button>
          </div>
        </div>
      </div>
    </Teleport>

    <Teleport to="body">
      <div v-if="activityEditor" class="modal-backdrop" @mousedown.self="activityEditor = null">
        <div class="modal">
          <div class="modal-head"><h2>编辑{{ activityEditor === 'followup' ? '跟进记录' : activityEditor === 'opportunity' ? '商机' : '任务' }}</h2><button class="icon-btn" @click="activityEditor = null"><Icon name="x" :size="16" /></button></div>
          <div class="modal-body">
            <template v-if="activityEditor === 'followup'"><label class="field"><span>对接联系人</span><select v-model="activityForm.contact_id"><option value="">未指定</option><option v-for="contact in detail?.contacts.filter(item => item.is_active || item.id === activityForm.contact_id)" :key="contact.id" :value="contact.id">{{ contact.name }}<template v-if="!contact.is_active">（已停用）</template></option></select></label><label class="field"><span>沟通内容</span><textarea v-model="activityForm.content" rows="5" /></label><label class="field"><span>下一步</span><textarea v-model="activityForm.next_step" rows="2" /></label></template>
            <template v-else-if="activityEditor === 'opportunity'"><label class="field"><span>商机名称</span><input v-model="activityForm.title" /></label><div class="two"><label class="field"><span>预计金额</span><input v-model.number="activityForm.amount" type="number" min="0" /></label><label class="field"><span>预计成交日</span><input v-model="activityForm.expected_close_date" type="date" /></label></div><label class="field"><span>商机阶段</span><select v-model="activityForm.stage"><option v-for="(label, value) in stageLabels" :key="value" :value="value">{{ label }}</option></select></label></template>
            <template v-else><label class="field"><span>任务标题</span><input v-model="activityForm.title" /></label><label class="field"><span>任务说明</span><textarea v-model="activityForm.description" rows="3" /></label><div class="two"><label class="field"><span>截止日期</span><input v-model="activityForm.due_date" type="date" /></label><label class="field"><span>状态</span><select v-model="activityForm.status"><option value="open">待处理</option><option value="done">已完成</option></select></label></div></template>
          </div>
          <div class="modal-foot record-actions"><button class="btn btn-danger danger-zone" @click="askDeleteActivity"><Icon name="trash" :size="13" />删除</button><button class="btn" @click="activityEditor = null">取消</button><button class="btn btn-primary" :disabled="saving" @click="saveActivity">保存修改</button></div>
        </div>
      </div>
    </Teleport>

    <ConfirmDialog v-if="confirmDelete" :title="confirmDelete.title" :message="confirmDelete.message" :busy="deleting" @cancel="confirmDelete = null" @confirm="removeRecord" />

    <Transition name="toast">
      <div v-if="toast" class="toast">{{ toast }}</div>
    </Transition>
  </div>
</template>

<style scoped>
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

.toolbar {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 12px var(--space-5);
  border-bottom: 1px solid var(--border-subtle);
  flex-wrap: wrap;
}

.search {
  display: flex;
  align-items: center;
  gap: 7px;
  height: 32px;
  width: 280px;
  padding: 0 10px;
  border: 1px solid var(--border);
  border-radius: var(--radius-md);
  background: var(--bg-subtle);
}

.search:focus-within {
  border-color: var(--accent);
  background: var(--bg-surface);
}

.search-icon {
  color: var(--text-tertiary);
}

.search input {
  flex: 1;
  min-width: 0;
  border: none;
  outline: none;
  background: transparent;
  font-size: var(--text-base);
}

.filters {
  display: flex;
  gap: 4px;
}

.filter {
  height: 28px;
  padding: 0 10px;
  border-radius: var(--radius-full);
  border: 1px solid var(--border);
  background: var(--bg-surface);
  color: var(--text-secondary);
  font-size: var(--text-sm);
}

.filter.active {
  background: var(--accent-soft);
  border-color: transparent;
  color: var(--accent);
  font-weight: 600;
}

.toolbar-count {
  margin-left: auto;
  font-size: var(--text-sm);
}

.table {
  display: flex;
  flex-direction: column;
}

.row {
  display: grid;
  grid-template-columns: 2.2fr 1.4fr 0.9fr 1.2fr 0.7fr;
  gap: 12px;
  align-items: center;
  padding: 11px var(--space-5);
  border-bottom: 1px solid var(--border-subtle);
  text-align: left;
}

.row-head {
  font-size: var(--text-xs);
  color: var(--text-tertiary);
  font-weight: 600;
  text-transform: uppercase;
  letter-spacing: 0.03em;
  background: var(--bg-subtle);
}

.row-data {
  border-left: none;
  border-right: none;
  border-top: none;
  background: transparent;
  width: 100%;
}

.row-data:hover {
  background: var(--bg-hover);
}

.row:last-child {
  border-bottom: none;
}

.name-cell {
  display: flex;
  align-items: center;
  gap: 10px;
  min-width: 0;
}

.avatar {
  width: 30px;
  height: 30px;
  flex: none;
  display: grid;
  place-items: center;
  border-radius: var(--radius-md);
  background: var(--accent-soft);
  color: var(--accent);
  font-weight: 700;
  font-size: var(--text-sm);
}

.name-main {
  display: flex;
  flex-direction: column;
  min-width: 0;
}

.name {
  font-weight: 600;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.sub {
  font-size: var(--text-xs);
  color: var(--text-tertiary);
  margin-top: 1px;
}

.followup-contact { display: flex; flex-direction: column; gap: 5px; color: var(--text-tertiary); font-size: 10px; }
.followup-contact select { min-height: 32px; padding: 5px 8px; border: 1px solid var(--border); border-radius: var(--radius-md); background: var(--bg-surface); color: var(--text-primary); }
.contact-count { margin-left: 7px; color: var(--text-tertiary); font-size: 10px; font-weight: 400; }

.tags {
  display: flex;
  gap: 4px;
  flex-wrap: wrap;
}

.right {
  text-align: right;
}

.link {
  color: var(--accent);
  font-size: var(--text-sm);
  font-weight: 500;
}

.state {
  padding: 56px 24px;
  text-align: center;
  color: var(--text-tertiary);
}

.state-title {
  color: var(--text-primary);
  font-weight: 600;
  font-size: var(--text-md);
}

.state-sub {
  margin-top: 4px;
  font-size: var(--text-sm);
}

.alert {
  margin: 12px var(--space-5) 0;
  padding: 8px 12px;
  border-radius: var(--radius-sm);
  background: var(--danger-soft);
  color: var(--danger);
  font-size: var(--text-sm);
}

/* drawer */
.drawer-backdrop,
.modal-backdrop {
  position: fixed;
  inset: 0;
  z-index: 60;
  background: var(--bg-overlay);
  display: flex;
}

.drawer-backdrop {
  justify-content: flex-end;
}

.drawer {
  width: min(540px, 100vw);
  height: 100%;
  background: var(--bg-surface);
  border-left: 1px solid var(--border);
  box-shadow: var(--shadow-lg);
  display: flex;
  flex-direction: column;
  animation: slide-in var(--dur-base) var(--ease-standard);
}

.drawer-head {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  gap: 12px;
  padding: var(--space-5);
  border-bottom: 1px solid var(--border-subtle);
}

.drawer-title {
  font-size: var(--text-lg);
  font-weight: 650;
}

.drawer-sub {
  margin-top: 4px;
  font-size: var(--text-sm);
  color: var(--text-secondary);
  display: flex;
  align-items: center;
  gap: 6px;
}

.drawer-body {
  flex: 1;
  overflow-y: auto;
  padding: var(--space-5);
  display: flex;
  flex-direction: column;
  gap: 22px;
}

.block-title {
  font-size: var(--text-sm);
  font-weight: 600;
  color: var(--text-secondary);
  margin-bottom: 10px;
}

.kv {
  display: flex;
  justify-content: space-between;
  gap: 16px;
  padding: 6px 0;
  border-bottom: 1px dashed var(--border-subtle);
}

.kv span:first-child {
  color: var(--text-tertiary);
}

.kv span:last-child {
  text-align: right;
  max-width: 70%;
  word-break: break-word;
}

.composer {
  border: 1px solid var(--border);
  border-radius: var(--radius-md);
  padding: 8px;
  background: var(--bg-subtle);
  margin-bottom: 12px;
}

.composer textarea {
  width: 100%;
  border: none;
  outline: none;
  resize: vertical;
  background: transparent;
  font-size: var(--text-base);
}

.composer-row {
  display: flex;
  gap: 8px;
  margin-top: 6px;
}

.composer-row input {
  flex: 1;
  height: 28px;
  padding: 0 8px;
  border: 1px solid var(--border);
  border-radius: var(--radius-sm);
  background: var(--bg-surface);
  font-size: var(--text-sm);
}

.timeline {
  display: flex;
  gap: 10px;
  padding: 8px 0;
}

.dot {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: var(--accent);
  margin-top: 6px;
  flex: none;
}

.timeline-text {
  line-height: 1.55;
}

.timeline-next {
  margin-top: 2px;
  font-size: var(--text-sm);
  color: var(--accent);
}

.timeline-time {
  margin-top: 2px;
  font-size: var(--text-xs);
  color: var(--text-tertiary);
}

.drawer-actions { display: flex; align-items: center; gap: 7px; }
.timeline-content { flex: 1; min-width: 0; padding: 0; border: 0; background: transparent; color: var(--text-primary); text-align: left; }
.timeline-content:hover .timeline-text { color: var(--accent); }
.record-link { width: 100%; border: 0; background: transparent; color: var(--text-primary); text-align: left; }
.record-link:hover { background: var(--bg-hover); }
.record-link > span:first-child { display: flex; flex-direction: column; gap: 3px; }
.record-link small { font-size: var(--text-xs); }
.danger-zone { margin-right: auto; }
.btn-danger { border-color: var(--danger); background: var(--danger-soft); color: var(--danger); }

.empty-line {
  color: var(--text-tertiary);
  font-size: var(--text-sm);
  padding: 6px 0;
}

.mini-row {
  display: flex;
  justify-content: space-between;
  gap: 12px;
  padding: 7px 0;
  border-bottom: 1px dashed var(--border-subtle);
  font-size: var(--text-base);
}

.done {
  text-decoration: line-through;
  color: var(--text-tertiary);
}

/* modal */
.modal-backdrop {
  align-items: center;
  justify-content: center;
  padding: 24px;
}

.modal {
  width: min(520px, 100%);
  background: var(--bg-surface);
  border-radius: var(--radius-lg);
  border: 1px solid var(--border);
  box-shadow: var(--shadow-lg);
  animation: pop-in var(--dur-base) var(--ease-standard);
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
}

.field input:focus,
.field select:focus,
.field textarea:focus {
  outline: none;
  border-color: var(--accent);
  box-shadow: 0 0 0 3px var(--accent-soft);
}

.two {
  display: flex;
  gap: 12px;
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

@keyframes slide-in {
  from {
    transform: translateX(24px);
    opacity: 0;
  }
}

@keyframes pop-in {
  from {
    transform: translateY(6px) scale(0.985);
    opacity: 0;
  }
}
</style>
