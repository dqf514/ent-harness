<script setup lang="ts">
import { onMounted, ref } from 'vue'

import { api, ApiError } from '../api/client'
import Icon from '../components/Icon.vue'

interface Material {
  id: string
  code: string
  name: string
  spec: string
  unit: string
  stock_qty: number
  safety_stock: number
  unit_price: number
}

interface Partner {
  id: string
  name: string
  partner_type: string
  contact_name: string
  phone: string
  email: string
}

interface Contract {
  id: string
  contract_no: string
  title: string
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
const materialForm = ref({ code: '', name: '', spec: '', unit: '', stock_qty: 0, safety_stock: 0, unit_price: 0 })
const partnerForm = ref({ name: '', partner_type: 'supplier', contact_name: '', phone: '', email: '' })
const contractForm = ref({ contract_no: '', title: '', amount: 0, status: 'draft', start_date: '', end_date: '' })
const saving = ref(false)

const partnerTypeLabel: Record<string, string> = { supplier: '供应商', customer: '客户', both: '兼有' }
const contractStatusLabel: Record<string, string> = { draft: '草稿', active: '履行中', completed: '已完成', terminated: '已终止' }

function notify(message: string): void {
  toast.value = message
  window.setTimeout(() => (toast.value = ''), 2200)
}

async function load(): Promise<void> {
  loading.value = true
  error.value = ''
  try {
    const [s, m, p, c] = await Promise.all([
      api<Stats>('/inventory/stats'),
      api<{ items: Material[] }>('/inventory/materials'),
      api<{ items: Partner[] }>('/inventory/partners'),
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

async function save(): Promise<void> {
  if (saving.value) return
  saving.value = true
  try {
    if (modal.value === 'material') {
      await api('/inventory/materials', { method: 'POST', body: JSON.stringify(materialForm.value) })
      materialForm.value = { code: '', name: '', spec: '', unit: '', stock_qty: 0, safety_stock: 0, unit_price: 0 }
    } else if (modal.value === 'partner') {
      await api('/inventory/partners', { method: 'POST', body: JSON.stringify(partnerForm.value) })
      partnerForm.value = { name: '', partner_type: 'supplier', contact_name: '', phone: '', email: '' }
    } else {
      await api('/inventory/contracts', { method: 'POST', body: JSON.stringify(contractForm.value) })
      contractForm.value = { contract_no: '', title: '', amount: 0, status: 'draft', start_date: '', end_date: '' }
    }
    modal.value = ''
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

onMounted(load)
</script>

<template>
  <div class="page">
    <div class="page-head">
      <div>
        <h1 class="page-title">物料</h1>
        <p class="page-subtitle">物料档案与库存、往来单位、合同管理</p>
      </div>
      <button class="btn btn-primary" @click="modal = tab === 'materials' ? 'material' : tab === 'partners' ? 'partner' : 'contract'">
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
    </div>

    <div v-if="loading" class="card state">加载中…</div>

    <div v-else-if="tab === 'materials'" class="card">
      <div v-if="!materials.length" class="state">还没有物料</div>
      <div v-else class="table">
        <div class="row row-head">
          <div>物料</div><div>规格</div><div class="right">库存</div><div class="right">安全库存</div><div class="right">单价</div>
        </div>
        <div v-for="m in materials" :key="m.id" class="row">
          <div><span class="mono">{{ m.code }}</span> {{ m.name }}</div>
          <div class="faint">{{ [m.spec, m.unit].filter(Boolean).join(' · ') || '—' }}</div>
          <div class="right num">
            {{ m.stock_qty }}
            <span v-if="m.safety_stock > 0 && m.stock_qty <= m.safety_stock" class="chip chip-danger">低库存</span>
          </div>
          <div class="right num faint">{{ m.safety_stock }}</div>
          <div class="right num">{{ money(m.unit_price) }}</div>
        </div>
      </div>
    </div>

    <div v-else-if="tab === 'partners'" class="card">
      <div v-if="!partners.length" class="state">还没有往来单位</div>
      <div v-else class="table">
        <div class="row partner-row row-head">
          <div>名称</div><div>类型</div><div>联系人</div><div>电话</div><div>邮箱</div>
        </div>
        <div v-for="p in partners" :key="p.id" class="row partner-row">
          <div class="strong">{{ p.name }}</div>
          <div><span class="chip chip-neutral">{{ partnerTypeLabel[p.partner_type] || p.partner_type }}</span></div>
          <div>{{ p.contact_name || '—' }}</div>
          <div class="num">{{ p.phone || '—' }}</div>
          <div class="faint">{{ p.email || '—' }}</div>
        </div>
      </div>
    </div>

    <div v-else class="card">
      <div v-if="!contracts.length" class="state">还没有合同</div>
      <div v-else class="table">
        <div class="row row-head">
          <div>合同编号</div><div>名称</div><div class="right">金额</div><div>状态</div><div>期限</div>
        </div>
        <div v-for="c in contracts" :key="c.id" class="row">
          <div class="mono">{{ c.contract_no }}</div>
          <div>{{ c.title }}</div>
          <div class="right num">{{ money(c.amount) }}</div>
          <div><span class="chip chip-neutral">{{ contractStatusLabel[c.status] || c.status }}</span></div>
          <div class="faint">{{ c.start_date || '—' }} ~ {{ c.end_date || '—' }}</div>
        </div>
      </div>
    </div>

    <Teleport to="body">
      <div v-if="modal" class="modal-backdrop" @mousedown.self="modal = ''">
        <div class="modal">
          <div class="modal-head">
            <h2>{{ modal === 'material' ? '新增物料' : modal === 'partner' ? '新增往来单位' : '新增合同' }}</h2>
            <button class="icon-btn" @click="modal = ''"><Icon name="x" :size="16" /></button>
          </div>
          <div class="modal-body">
            <template v-if="modal === 'material'">
              <div class="two">
                <label class="field"><span>编码 *</span><input v-model="materialForm.code" /></label>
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
            </template>
            <template v-else>
              <div class="two">
                <label class="field"><span>合同编号 *</span><input v-model="contractForm.contract_no" /></label>
                <label class="field"><span>名称 *</span><input v-model="contractForm.title" /></label>
              </div>
              <div class="two">
                <label class="field"><span>金额</span><input v-model.number="contractForm.amount" type="number" step="0.01" /></label>
                <label class="field">
                  <span>状态</span>
                  <select v-model="contractForm.status">
                    <option value="draft">草稿</option>
                    <option value="active">履行中</option>
                    <option value="completed">已完成</option>
                  </select>
                </label>
              </div>
              <div class="two">
                <label class="field"><span>开始日期</span><input v-model="contractForm.start_date" type="date" /></label>
                <label class="field"><span>结束日期</span><input v-model="contractForm.end_date" type="date" /></label>
              </div>
            </template>
          </div>
          <div class="modal-foot">
            <button class="btn" @click="modal = ''">取消</button>
            <button class="btn btn-primary" :disabled="saving" @click="save">保存</button>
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
  grid-template-columns: 1.8fr 1.3fr 0.9fr 0.9fr 0.8fr;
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
</style>
