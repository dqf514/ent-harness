<script setup lang="ts">
import { onMounted, ref } from 'vue'

import { api, ApiError } from '../api/client'
import AttachmentPanel from '../components/AttachmentPanel.vue'
import ConfirmDialog from '../components/ConfirmDialog.vue'
import ContactManager from '../components/ContactManager.vue'
import Icon from '../components/Icon.vue'
import { copyText, type ContextMenuItem } from '../utils/contextMenu'
import { setOperationStatus } from '../stores/status'

interface Material {
  id: string
  code: string
  name: string
  spec: string
  unit: string
  stock_qty: number
  safety_stock: number
  unit_price: number
  is_active: boolean
}

interface Partner {
  id: string
  name: string
  partner_type: string
  contact_name: string
  phone: string
  email: string
  contact_count?: number
  is_active: boolean
}

interface Contract {
  id: string
  contract_no: string
  title: string
  partner_id?: string | null
  contact_id?: string | null
  contact_name_snapshot?: string
  amount: number
  status: string
  start_date: string
  end_date: string
}

interface Stats {
  materials: number
  low_stock: number
  contracts: number
  contract_amount: number
}

type Tab = 'materials' | 'partners' | 'contracts'

const tabs: { id: Tab; label: string }[] = [
  { id: 'materials', label: '物料' },
  { id: 'partners', label: '往来单位' },
  { id: 'contracts', label: '合同' },
]
const tab = ref<Tab>('materials')
const loading = ref(false)
const error = ref('')
const toast = ref('')

const stats = ref<Stats | null>(null)
const materials = ref<Material[]>([])
const partners = ref<Partner[]>([])
const contracts = ref<Contract[]>([])

const modal = ref<'' | 'material' | 'partner' | 'contract'>('')
const editingId = ref(''), editingStatus = ref(''), showInactive = ref(false), deleting = ref(false)
const confirmDelete = ref<{ title: string; message: string; path: string } | null>(null)
const attachmentTarget = ref<{ type: string; id: string; title: string } | null>(null)
const materialForm = ref({ code: '', name: '', spec: '', unit: '', stock_qty: 0, safety_stock: 0, unit_price: 0, is_active: true })
const partnerForm = ref({ name: '', partner_type: 'supplier', contact_name: '', phone: '', email: '', is_active: true })
const partnerContacts = ref<any[]>([])
const contractForm = ref({ contract_no: '', title: '', partner_id: '', contact_id: '', amount: 0, status: 'draft', start_date: '', end_date: '' })
const saving = ref(false)

const partnerTypeLabel: Record<string, string> = { supplier: '供应商', customer: '客户', both: '兼有' }
const contractStatusLabel: Record<string, string> = { draft: '草稿', active: '履行中', completed: '已完成', terminated: '已终止' }

function notify(message: string): void {
  toast.value = message
  setOperationStatus(message, 'success')
  window.setTimeout(() => (toast.value = ''), 2200)
}

async function load(): Promise<void> {
  loading.value = true
  error.value = ''
  try {
    const [s, m, p, c] = await Promise.all([
      api<Stats>('/inventory/stats'),
      api<{ items: Material[] }>(`/inventory/materials?include_inactive=${showInactive.value}`),
      api<{ items: Partner[] }>(`/inventory/partners?include_inactive=${showInactive.value}`),
      api<{ items: Contract[] }>('/inventory/contracts'),
    ])
    stats.value = s
    materials.value = m.items
    partners.value = p.items
    contracts.value = c.items
  } catch (exc) {
    error.value = exc instanceof ApiError ? exc.message : '加载失败'
  } finally {
    loading.value = false
  }
}

async function loadPartnerContacts(partnerId: string): Promise<void> {
  if (!partnerId) { partnerContacts.value = []; return }
  try { partnerContacts.value = (await api<{ items: any[] }>(`/inventory/partners/${partnerId}/contacts`)).items }
  catch (exc) { error.value = exc instanceof ApiError ? exc.message : '联系人加载失败' }
}
async function refreshPartnerContacts(): Promise<void> {
  await Promise.all([loadPartnerContacts(editingId.value), load()])
}
function onPartnerChange(): void {
  contractForm.value.contact_id = ''
  void loadPartnerContacts(contractForm.value.partner_id)
}

function openCreate(): void {
  editingId.value = ''
  editingStatus.value = ''
  materialForm.value = { code: '', name: '', spec: '', unit: '', stock_qty: 0, safety_stock: 0, unit_price: 0, is_active: true }
  partnerForm.value = { name: '', partner_type: 'supplier', contact_name: '', phone: '', email: '', is_active: true }
  contractForm.value = { contract_no: '', title: '', partner_id: '', contact_id: '', amount: 0, status: 'draft', start_date: '', end_date: '' }
  partnerContacts.value = []
  modal.value = tab.value === 'materials' ? 'material' : tab.value === 'partners' ? 'partner' : 'contract'
}

function openEdit(type: 'material' | 'partner' | 'contract', item: Material | Partner | Contract): void {
  editingId.value = item.id
  error.value = ''
  if (type === 'material') {
    const row = item as Material
    editingStatus.value = row.is_active ? 'active' : 'inactive'
    materialForm.value = { code: row.code, name: row.name, spec: row.spec, unit: row.unit, stock_qty: row.stock_qty, safety_stock: row.safety_stock, unit_price: row.unit_price, is_active: row.is_active }
  } else if (type === 'partner') {
    const row = item as Partner
    editingStatus.value = row.is_active ? 'active' : 'inactive'
    partnerForm.value = { name: row.name, partner_type: row.partner_type, contact_name: row.contact_name, phone: row.phone, email: row.email, is_active: row.is_active }
    void loadPartnerContacts(row.id)
  } else {
    const row = item as Contract
    editingStatus.value = row.status
    contractForm.value = { contract_no: row.contract_no, title: row.title, partner_id: row.partner_id || '', contact_id: row.contact_id || '', amount: row.amount, status: row.status, start_date: row.start_date, end_date: row.end_date }
    void loadPartnerContacts(row.partner_id || '')
  }
  modal.value = type
}

function requestDelete(): void {
  if (!editingId.value || !modal.value) return
  const kind = modal.value
  const label = kind === 'material' ? materialForm.value.name : kind === 'partner' ? partnerForm.value.name : contractForm.value.title
  confirmDelete.value = {
    title: `删除${kind === 'material' ? '物料' : kind === 'partner' ? '往来单位' : '合同'}`,
    message: `确定删除“${label}”吗？\n存在业务引用或附件时系统会拒绝删除，请改用停用或状态流转。`,
    path: `/inventory/${kind === 'material' ? 'materials' : kind === 'partner' ? 'partners' : 'contracts'}/${editingId.value}`,
  }
}

async function removeRecord(): Promise<void> {
  if (!confirmDelete.value || deleting.value) return
  deleting.value = true
  try {
    await api(confirmDelete.value.path, { method: 'DELETE' })
    confirmDelete.value = null
    modal.value = ''
    editingId.value = ''
    notify('记录已删除')
    await load()
  } catch (exc) {
    confirmDelete.value = null
    error.value = exc instanceof ApiError ? exc.message : '删除失败'
  } finally { deleting.value = false }
}

async function save(): Promise<void> {
  if (saving.value) return
  saving.value = true
  try {
    const editing = Boolean(editingId.value)
    if (modal.value === 'material') {
      await api(editing ? `/inventory/materials/${editingId.value}` : '/inventory/materials', { method: editing ? 'PATCH' : 'POST', body: JSON.stringify(materialForm.value) })
    } else if (modal.value === 'partner') {
      await api(editing ? `/inventory/partners/${editingId.value}` : '/inventory/partners', { method: editing ? 'PATCH' : 'POST', body: JSON.stringify(partnerForm.value) })
    } else {
      const payload = { ...contractForm.value, partner_id: contractForm.value.partner_id || null, contact_id: contractForm.value.contact_id || null }
      await api(editing ? `/inventory/contracts/${editingId.value}` : '/inventory/contracts', { method: editing ? 'PATCH' : 'POST', body: JSON.stringify(payload) })
    }
    modal.value = ''
    editingId.value = ''
    notify('已保存')
    await load()
  } catch (exc) {
    error.value = exc instanceof ApiError ? exc.message : '保存失败'
  } finally {
    saving.value = false
  }
}

function money(value: number): string {
  return `¥ ${value.toLocaleString('zh-CN', { minimumFractionDigits: 2 })}`
}

function inventoryMenu(type: string, item: Material | Partner | Contract): ContextMenuItem[] {
  const kind = type === 'inventory_material' ? 'material' : type === 'inventory_partner' ? 'partner' : 'contract'
  const title = `${kind === 'material' ? '物料' : kind === 'partner' ? '往来单位' : '合同'}附件 · ${kind === 'contract' ? (item as Contract).title : (item as Material | Partner).name}`
  const code = kind === 'partner' ? (item as Partner).name : kind === 'material' ? (item as Material).code : (item as Contract).contract_no
  return [
    { id: 'edit', label: '浏览与编辑', icon: 'edit', action: () => openEdit(kind, item) },
    { id: 'attachments', label: '打开附件', icon: 'paperclip', action: () => { attachmentTarget.value = { type, id: item.id, title } } },
    { id: 'copy', label: '复制编号', icon: 'copy', action: () => copyText(code) },
  ]
}

onMounted(load)
</script>

<template>
  <div class="page">
    <div class="page-head">
      <div>
        <h1 class="page-title">物料</h1>
        <p class="page-subtitle">物料档案与库存、往来单位、合同管理</p>
      </div>
      <button class="btn btn-primary" @click="openCreate">
        <Icon name="package" :size="15" />
        {{ tab === 'materials' ? '新增物料' : tab === 'partners' ? '新增往来单位' : '新增合同' }}
      </button>
    </div>

    <div v-if="error" class="alert">{{ error }}</div>

    <div v-if="stats" class="stats">
      <div class="card stat">
        <div class="stat-label">物料数量</div>
        <div class="stat-value num">{{ stats.materials }}</div>
        <div class="stat-hint">低于安全库存 {{ stats.low_stock }} 项</div>
      </div>
      <div class="card stat">
        <div class="stat-label">合同数量</div>
        <div class="stat-value num">{{ stats.contracts }}</div>
        <div class="stat-hint">合同总额 {{ money(stats.contract_amount) }}</div>
      </div>
    </div>

    <div class="tabs">
      <button v-for="item in tabs" :key="item.id" class="tab" :class="{ active: tab === item.id }" @click="tab = item.id">
        {{ item.label }}
      </button>
      <label v-if="tab !== 'contracts'" class="archive-filter"><input v-model="showInactive" type="checkbox" @change="load" />显示已停用档案</label>
    </div>

    <div v-if="loading" class="card state">加载中…</div>

    <div v-else-if="tab === 'materials'" class="card">
      <div v-if="!materials.length" class="state">还没有物料</div>
      <div v-else class="table">
        <div class="row row-head">
          <div>物料</div><div>规格</div><div class="right">库存</div><div class="right">安全库存</div><div class="right">单价</div><div>操作</div>
        </div>
        <div v-for="m in materials" :key="m.id" class="row" v-contextmenu="inventoryMenu('inventory_material', m)">
          <div><span class="mono">{{ m.code }}</span> {{ m.name }} <span v-if="!m.is_active" class="chip chip-neutral">已停用</span></div>
          <div class="faint">{{ [m.spec, m.unit].filter(Boolean).join(' · ') || '—' }}</div>
          <div class="right num">
            {{ m.stock_qty }}
            <span v-if="m.safety_stock > 0 && m.stock_qty <= m.safety_stock" class="chip chip-danger">低库存</span>
          </div>
          <div class="right num faint">{{ m.safety_stock }}</div>
          <div class="right num">{{ money(m.unit_price) }}</div>
          <div class="row-actions"><button class="btn btn-sm" @click="openEdit('material', m)">浏览与编辑</button><button class="btn btn-sm" @click="attachmentTarget = { type: 'inventory_material', id: m.id, title: `物料附件 · ${m.name}` }">附件</button></div>
        </div>
      </div>
    </div>

    <div v-else-if="tab === 'partners'" class="card">
      <div v-if="!partners.length" class="state">还没有往来单位</div>
      <div v-else class="table">
        <div class="row partner-row row-head">
          <div>名称</div><div>类型</div><div>联系人</div><div>电话</div><div>邮箱</div><div>操作</div>
        </div>
        <div v-for="p in partners" :key="p.id" class="row partner-row" v-contextmenu="inventoryMenu('inventory_partner', p)">
          <div class="strong">{{ p.name }} <span v-if="!p.is_active" class="chip chip-neutral">已停用</span></div>
          <div><span class="chip chip-neutral">{{ partnerTypeLabel[p.partner_type] || p.partner_type }}</span></div>
          <div>{{ p.contact_name || '—' }}<span v-if="(p.contact_count || 0) > 1" class="contact-count">共 {{ p.contact_count }} 人</span></div>
          <div class="num">{{ p.phone || '—' }}</div>
          <div class="faint">{{ p.email || '—' }}</div>
          <div class="row-actions"><button class="btn btn-sm" @click="openEdit('partner', p)">浏览与编辑</button><button class="btn btn-sm" @click="attachmentTarget = { type: 'inventory_partner', id: p.id, title: `往来单位附件 · ${p.name}` }">附件</button></div>
        </div>
      </div>
    </div>

    <div v-else class="card">
      <div v-if="!contracts.length" class="state">还没有合同</div>
      <div v-else class="table">
        <div class="row row-head">
          <div>合同编号</div><div>名称</div><div class="right">金额</div><div>状态</div><div>期限</div><div>操作</div>
        </div>
        <div v-for="c in contracts" :key="c.id" class="row" v-contextmenu="inventoryMenu('inventory_contract', c)">
          <div class="mono">{{ c.contract_no }}</div>
          <div>{{ c.title }}</div>
          <div class="right num">{{ money(c.amount) }}</div>
          <div><span class="chip chip-neutral">{{ contractStatusLabel[c.status] || c.status }}</span></div>
          <div class="faint">{{ c.start_date || '—' }} ~ {{ c.end_date || '—' }}</div>
          <div class="row-actions"><button class="btn btn-sm" @click="openEdit('contract', c)">浏览与编辑</button><button class="btn btn-sm" @click="attachmentTarget = { type: 'inventory_contract', id: c.id, title: `合同附件 · ${c.contract_no}` }">附件</button></div>
        </div>
      </div>
    </div>

    <Teleport to="body"><div v-if="attachmentTarget" class="modal-backdrop" @mousedown.self="attachmentTarget = null"><div class="modal wide"><div class="modal-head"><h2>{{ attachmentTarget.title }}</h2><button class="icon-btn" @click="attachmentTarget = null"><Icon name="x" /></button></div><div class="modal-body"><AttachmentPanel :resource-type="attachmentTarget.type" :resource-id="attachmentTarget.id" :title="attachmentTarget.title" :category="attachmentTarget.type" /></div></div></div></Teleport>

    <Teleport to="body">
      <div v-if="modal" class="modal-backdrop" @mousedown.self="modal = ''">
        <div class="modal" :class="{ wide: modal === 'partner' && editingId }">
          <div class="modal-head">
            <h2>{{ editingId ? '浏览与编辑' : '新增' }}{{ modal === 'material' ? '物料' : modal === 'partner' ? '往来单位' : '合同' }}</h2>
            <button class="icon-btn" @click="modal = ''"><Icon name="x" :size="16" /></button>
          </div>
          <div class="modal-body">
            <template v-if="modal === 'material'">
              <div class="two">
                <label class="field"><span>编码 *</span><input v-model="materialForm.code" :disabled="!!editingId" /></label>
                <label class="field"><span>名称 *</span><input v-model="materialForm.name" /></label>
              </div>
              <div class="two">
                <label class="field"><span>规格</span><input v-model="materialForm.spec" /></label>
                <label class="field"><span>单位</span><input v-model="materialForm.unit" /></label>
              </div>
              <div class="three">
                <label class="field"><span>库存</span><input v-model.number="materialForm.stock_qty" type="number" /></label>
                <label class="field"><span>安全库存</span><input v-model.number="materialForm.safety_stock" type="number" /></label>
                <label class="field"><span>单价</span><input v-model.number="materialForm.unit_price" type="number" step="0.01" /></label>
              </div>
              <label v-if="editingId" class="check"><input v-model="materialForm.is_active" type="checkbox" />启用物料（取消勾选即停用，保留业务档案）</label>
            </template>
            <template v-else-if="modal === 'partner'">
              <label class="field"><span>名称 *</span><input v-model="partnerForm.name" /></label>
              <label class="field">
                <span>类型</span>
                <select v-model="partnerForm.partner_type">
                  <option value="supplier">供应商</option>
                  <option value="customer">客户</option>
                  <option value="both">兼有</option>
                </select>
              </label>
              <div class="two">
                <label class="field"><span>联系人</span><input v-model="partnerForm.contact_name" /></label>
                <label class="field"><span>电话</span><input v-model="partnerForm.phone" /></label>
              </div>
              <label class="field"><span>邮箱</span><input v-model="partnerForm.email" type="email" /></label>
              <label v-if="editingId" class="check"><input v-model="partnerForm.is_active" type="checkbox" />启用往来单位（取消勾选即停用）</label>
              <ContactManager v-if="editingId" :contacts="partnerContacts" :base-path="`/inventory/partners/${editingId}/contacts`" item-path="/inventory/contacts" title="全部联系人" @refresh="refreshPartnerContacts" />
              <p v-else class="muted">保存往来单位后，可继续添加采购、销售、财务等多位联系人。</p>
            </template>
            <template v-else>
              <div class="two">
                <label class="field"><span>合同编号 *</span><input v-model="contractForm.contract_no" :disabled="editingStatus !== '' && editingStatus !== 'draft'" /></label>
                <label class="field"><span>名称 *</span><input v-model="contractForm.title" :disabled="editingStatus !== '' && editingStatus !== 'draft'" /></label>
              </div>
              <div class="two">
                <label class="field"><span>金额</span><input v-model.number="contractForm.amount" type="number" step="0.01" :disabled="editingStatus !== '' && editingStatus !== 'draft'" /></label>
                <label class="field">
                  <span>状态</span>
                  <select v-model="contractForm.status" :disabled="editingStatus === 'completed' || editingStatus === 'terminated'">
                    <option v-if="!editingId || editingStatus === 'draft'" value="draft">草稿</option>
                    <option v-if="!editingId || editingStatus === 'draft'" value="active">履行中</option>
                    <option v-if="editingStatus === 'active'" value="active">履行中</option>
                    <option v-if="editingStatus === 'active'" value="completed">已完成</option>
                    <option v-if="editingStatus === 'active'" value="terminated">已终止</option>
                    <option v-if="editingStatus === 'completed'" value="completed">已完成</option>
                    <option v-if="editingStatus === 'terminated'" value="terminated">已终止</option>
                  </select>
                </label>
              </div>
              <label class="field"><span>往来单位</span><select v-model="contractForm.partner_id" :disabled="editingStatus !== '' && editingStatus !== 'draft'" @change="onPartnerChange"><option value="">不关联</option><option v-for="partner in partners" :key="partner.id" :value="partner.id">{{ partner.name }}</option></select></label>
              <label class="field"><span>合同联系人</span><select v-model="contractForm.contact_id" :disabled="!contractForm.partner_id || (editingStatus !== '' && editingStatus !== 'draft')"><option value="">未指定</option><option v-for="contact in partnerContacts.filter(item => item.is_active || item.id === contractForm.contact_id)" :key="contact.id" :value="contact.id">{{ contact.name }}<template v-if="contact.job_title"> · {{ contact.job_title }}</template><template v-if="!contact.is_active">（已停用）</template></option></select></label>
              <div class="two">
                <label class="field"><span>开始日期</span><input v-model="contractForm.start_date" type="date" :disabled="editingStatus !== '' && editingStatus !== 'draft'" /></label>
                <label class="field"><span>结束日期</span><input v-model="contractForm.end_date" type="date" :disabled="editingStatus !== '' && editingStatus !== 'draft'" /></label>
              </div>
            </template>
          </div>
          <div class="modal-foot record-actions">
            <button v-if="editingId && (modal !== 'contract' || editingStatus === 'draft') && !(modal === 'material' && materialForm.stock_qty)" class="btn btn-danger danger-zone" @click="requestDelete"><Icon name="trash" :size="14" />删除</button>
            <span v-else-if="editingId" class="action-hint danger-zone">有库存或非草稿记录请使用停用 / 状态流转</span>
            <button class="btn" @click="modal = ''">取消</button>
            <button class="btn btn-primary" :disabled="saving" @click="save">保存</button>
          </div>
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
  grid-template-columns: repeat(2, minmax(0, 1fr));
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

.table {
  display: flex;
  flex-direction: column;
}

.row {
  display: grid;
  grid-template-columns: 1.8fr 1.3fr 0.9fr 0.9fr 0.8fr 190px;
  gap: 12px;
  align-items: center;
  padding: 11px var(--space-5);
  border-bottom: 1px solid var(--border-subtle);
  font-size: var(--text-sm);
}

.row-head {
  font-size: var(--text-xs);
  color: var(--text-tertiary);
  font-weight: 600;
  text-transform: uppercase;
  letter-spacing: 0.03em;
  background: var(--bg-subtle);
}

.right {
  text-align: right;
}

.strong {
  font-weight: 600;
}

.row-actions { display: flex; gap: 6px; justify-content: flex-end; }
.archive-filter { display: flex; align-items: center; gap: 6px; margin-left: auto; color: var(--text-tertiary); font-size: var(--text-xs); }
.check { display: flex; align-items: center; gap: 7px; color: var(--text-secondary); font-size: var(--text-sm); }
.danger-zone { margin-right: auto; }
.action-hint { color: var(--text-tertiary); font-size: var(--text-xs); }
.btn-danger { border-color: var(--danger); color: var(--danger); background: var(--danger-soft); }

.state {
  padding: 56px 20px;
  text-align: center;
  color: var(--text-tertiary);
  font-size: var(--text-sm);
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
  width: min(500px, 100%);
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
  gap: 12px;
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
.field select {
  border: 1px solid var(--border);
  border-radius: var(--radius-sm);
  background: var(--bg-surface);
  padding: 7px 10px;
  font-size: var(--text-base);
  color: var(--text-primary);
}

.field input:focus,
.field select:focus {
  outline: none;
  border-color: var(--accent);
  box-shadow: 0 0 0 3px var(--accent-soft);
}

.two {
  display: flex;
  gap: 12px;
}

.three {
  display: flex;
  gap: 12px;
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

@keyframes pop-in {
  from {
    transform: translateY(6px) scale(0.985);
    opacity: 0;
  }
}
.contact-count { margin-left: 6px; color: var(--text-tertiary); font-size: 10px; font-weight: 400; }
</style>
