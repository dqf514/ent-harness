<script setup lang="ts">
import { onMounted, ref } from 'vue'

import { api, ApiError } from '../api/client'
import Icon from '../components/Icon.vue'

interface Account {
  id: string
  code: string
  name: string
  category: string
  direction: string
}

interface VoucherLine {
  id: string
  line_no: number
  account_id: string
  account_code: string
  account_name: string
  summary: string
  debit: number
  credit: number
}

interface Voucher {
  id: string
  voucher_no: string
  voucher_date: string
  summary: string
  status: string
  total_debit: number
  total_credit: number
  lines: VoucherLine[]
  posted_at: string | null
}

interface TrialBalance {
  items: { code: string; name: string; direction: string; debit: number; credit: number; balance: number }[]
  total_debit: number
  total_credit: number
}

interface Stats {
  vouchers: number
  drafts: number
  posted: number
  posted_amount: number
}

type Tab = 'vouchers' | 'trial' | 'accounts'

const tabs: { id: Tab; label: string }[] = [
  { id: 'vouchers', label: '记账凭证' },
  { id: 'trial', label: '科目余额表' },
  { id: 'accounts', label: '会计科目' },
]
const tab = ref<Tab>('vouchers')
const loading = ref(false)
const error = ref('')
const toast = ref('')

const stats = ref<Stats | null>(null)
const accounts = ref<Account[]>([])
const vouchers = ref<Voucher[]>([])
const trial = ref<TrialBalance | null>(null)
const detail = ref<Voucher | null>(null)
const showCreate = ref(false)
const saving = ref(false)

const today = new Date().toISOString().slice(0, 10)
const form = ref({
  voucher_date: today,
  summary: '',
  lines: [
    { account_code: '', summary: '', debit: 0, credit: 0 },
    { account_code: '', summary: '', debit: 0, credit: 0 },
  ],
})

function notify(message: string): void {
  toast.value = message
  window.setTimeout(() => (toast.value = ''), 2200)
}

async function load(): Promise<void> {
  loading.value = true
  error.value = ''
  try {
    const [s, a, v] = await Promise.all([
      api<Stats>('/finance/stats'),
      api<{ items: Account[] }>('/finance/accounts'),
      api<{ items: Voucher[] }>('/finance/vouchers'),
    ])
    stats.value = s
    accounts.value = a.items
    vouchers.value = v.items
    trial.value = await api<TrialBalance>('/finance/reports/trial-balance')
  } catch (exc) {
    error.value = exc instanceof ApiError ? exc.message : '加载失败'
  } finally {
    loading.value = false
  }
}

function addLine(): void {
  form.value.lines.push({ account_code: '', summary: '', debit: 0, credit: 0 })
}

function removeLine(index: number): void {
  if (form.value.lines.length <= 2) return
  form.value.lines.splice(index, 1)
}

async function createVoucher(): Promise<void> {
  if (saving.value) return
  saving.value = true
  try {
    const created = await api<Voucher>('/finance/vouchers', {
      method: 'POST',
      body: JSON.stringify(form.value),
    })
    showCreate.value = false
    form.value = {
      voucher_date: today,
      summary: '',
      lines: [
        { account_code: '', summary: '', debit: 0, credit: 0 },
        { account_code: '', summary: '', debit: 0, credit: 0 },
      ],
    }
    detail.value = created
    notify('凭证草稿已创建')
    await load()
  } catch (exc) {
    error.value = exc instanceof ApiError ? exc.message : '保存失败'
  } finally {
    saving.value = false
  }
}

async function postVoucher(v: Voucher): Promise<void> {
  try {
    const updated = await api<Voucher>(`/finance/vouchers/${v.id}/post`, { method: 'POST' })
    detail.value = updated
    notify('凭证已过账')
    await load()
  } catch (exc) {
    error.value = exc instanceof ApiError ? exc.message : '过账失败'
  }
}

function money(value: number): string {
  return `¥ ${value.toLocaleString('zh-CN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`
}

onMounted(load)
</script>

<template>
  <div class="page">
    <div class="page-head">
      <div>
        <h1 class="page-title">财务</h1>
        <p class="page-subtitle">会计科目、记账凭证、过账与试算平衡表；凭证草稿校验借贷平衡后才允许过账</p>
      </div>
      <button class="btn btn-primary" @click="showCreate = true">
        <Icon name="wallet" :size="15" />
        新建凭证
      </button>
    </div>

    <div v-if="error" class="alert">{{ error }}</div>

    <div v-if="stats" class="stats">
      <div class="card stat">
        <div class="stat-label">凭证总数</div>
        <div class="stat-value num">{{ stats.vouchers }}</div>
        <div class="stat-hint">草稿 {{ stats.drafts }} · 已过账 {{ stats.posted }}</div>
      </div>
      <div class="card stat">
        <div class="stat-label">已过账金额</div>
        <div class="stat-value num">{{ money(stats.posted_amount) }}</div>
        <div class="stat-hint">按借方发生额合计</div>
      </div>
    </div>

    <div class="tabs">
      <button v-for="item in tabs" :key="item.id" class="tab" :class="{ active: tab === item.id }" @click="tab = item.id">
        {{ item.label }}
      </button>
    </div>

    <div v-if="loading" class="card state">加载中…</div>

    <!-- 凭证 -->
    <div v-else-if="tab === 'vouchers'" class="card">
      <div v-if="!vouchers.length" class="state">
        <div class="state-title">还没有凭证</div>
        <div class="state-sub">点击右上角「新建凭证」录入第一张</div>
      </div>
      <div v-else class="table">
        <div class="row row-head">
          <div>凭证号</div>
          <div>日期</div>
          <div>摘要</div>
          <div class="right">借方合计</div>
          <div>状态</div>
        </div>
        <button v-for="v in vouchers" :key="v.id" class="row row-data" @click="detail = v">
          <div class="mono">{{ v.voucher_no }}</div>
          <div class="num">{{ v.voucher_date }}</div>
          <div>{{ v.summary || '—' }}</div>
          <div class="right num">{{ money(v.total_debit) }}</div>
          <div>
            <span class="chip" :class="v.status === 'posted' ? 'chip-success' : 'chip-neutral'">
              {{ v.status === 'posted' ? '已过账' : '草稿' }}
            </span>
          </div>
        </button>
      </div>
    </div>

    <!-- 试算平衡 -->
    <div v-else-if="tab === 'trial'" class="card">
      <div v-if="!trial" class="state">暂无数据</div>
      <div v-else class="table">
        <div class="row trial-row row-head">
          <div>科目</div>
          <div class="right">借方发生</div>
          <div class="right">贷方发生</div>
          <div class="right">余额</div>
        </div>
        <div v-if="!trial.items.length" class="state">暂无已过账凭证</div>
        <div v-for="item in trial.items" :key="item.code" class="row trial-row">
          <div><span class="mono">{{ item.code }}</span> {{ item.name }}</div>
          <div class="right num">{{ item.debit.toFixed(2) }}</div>
          <div class="right num">{{ item.credit.toFixed(2) }}</div>
          <div class="right num strong">{{ item.balance.toFixed(2) }}</div>
        </div>
        <div v-if="trial.items.length" class="row trial-row total-row">
          <div>合计</div>
          <div class="right num">{{ trial.total_debit.toFixed(2) }}</div>
          <div class="right num">{{ trial.total_credit.toFixed(2) }}</div>
          <div class="right"></div>
        </div>
      </div>
    </div>

    <!-- 科目 -->
    <div v-else class="card">
      <div v-for="a in accounts" :key="a.id" class="account-row">
        <span class="mono code">{{ a.code }}</span>
        <span class="name">{{ a.name }}</span>
        <span class="chip chip-neutral">{{ a.category }}</span>
        <span class="faint">{{ a.direction === 'debit' ? '借方' : '贷方' }}</span>
      </div>
    </div>

    <!-- 新建凭证 -->
    <Teleport to="body">
      <div v-if="showCreate" class="modal-backdrop" @mousedown.self="showCreate = false">
        <div class="modal wide">
          <div class="modal-head">
            <h2>新建记账凭证</h2>
            <button class="icon-btn" @click="showCreate = false"><Icon name="x" :size="16" /></button>
          </div>
          <div class="modal-body">
            <div class="two">
              <label class="field"><span>日期 *</span><input v-model="form.voucher_date" type="date" /></label>
              <label class="field"><span>摘要</span><input v-model="form.summary" placeholder="凭证摘要" /></label>
            </div>
            <div class="lines">
              <div v-for="(line, index) in form.lines" :key="index" class="line">
                <select v-model="line.account_code" class="acc-select">
                  <option value="">选择科目…</option>
                  <option v-for="a in accounts" :key="a.id" :value="a.code">{{ a.code }} {{ a.name }}</option>
                </select>
                <input v-model="line.summary" class="line-summary" placeholder="分录摘要" />
                <input v-model.number="line.debit" type="number" step="0.01" class="amt" placeholder="借方" />
                <input v-model.number="line.credit" type="number" step="0.01" class="amt" placeholder="贷方" />
                <button class="icon-btn" title="删除行" @click="removeLine(index)"><Icon name="x" :size="14" /></button>
              </div>
              <button class="btn btn-sm" @click="addLine">+ 添加分录</button>
            </div>
            <div class="balance-hint">
              借方合计 {{ form.lines.reduce((s, l) => s + Number(l.debit || 0), 0).toFixed(2) }} ·
              贷方合计 {{ form.lines.reduce((s, l) => s + Number(l.credit || 0), 0).toFixed(2) }}
            </div>
          </div>
          <div class="modal-foot">
            <button class="btn" @click="showCreate = false">取消</button>
            <button class="btn btn-primary" :disabled="saving" @click="createVoucher">{{ saving ? '保存中…' : '保存草稿' }}</button>
          </div>
        </div>
      </div>
    </Teleport>

    <!-- 凭证详情 -->
    <Teleport to="body">
      <div v-if="detail" class="modal-backdrop" @mousedown.self="detail = null">
        <div class="modal wide">
          <div class="modal-head">
            <h2>{{ detail.voucher_no }}</h2>
            <button class="icon-btn" @click="detail = null"><Icon name="x" :size="16" /></button>
          </div>
          <div class="modal-body">
            <div class="kv"><span>日期</span><span>{{ detail.voucher_date }}</span></div>
            <div class="kv"><span>摘要</span><span>{{ detail.summary || '—' }}</span></div>
            <div class="kv"><span>状态</span><span>{{ detail.status === 'posted' ? '已过账' : '草稿' }}</span></div>
            <table class="voucher-table">
              <thead>
                <tr><th>科目</th><th>摘要</th><th class="right">借方</th><th class="right">贷方</th></tr>
              </thead>
              <tbody>
                <tr v-for="l in detail.lines" :key="l.id">
                  <td><span class="mono">{{ l.account_code }}</span> {{ l.account_name }}</td>
                  <td>{{ l.summary || '—' }}</td>
                  <td class="right num">{{ l.debit ? l.debit.toFixed(2) : '' }}</td>
                  <td class="right num">{{ l.credit ? l.credit.toFixed(2) : '' }}</td>
                </tr>
              </tbody>
            </table>
          </div>
          <div class="modal-foot">
            <button class="btn" @click="detail = null">关闭</button>
            <button v-if="detail.status === 'draft'" class="btn btn-primary" @click="postVoucher(detail)">过账</button>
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
  overflow-x: auto;
}

.row {
  display: grid;
  grid-template-columns: 1.1fr 0.9fr 2fr 1fr 0.8fr;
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
  width: 100%;
  border: none;
  background: transparent;
}

.row-data:hover {
  background: var(--bg-hover);
}

.trial-row {
  grid-template-columns: 2fr 1fr 1fr 1fr;
  padding: 10px var(--space-5);
  border-bottom: 1px solid var(--border-subtle);
  font-size: var(--text-sm);
}

.total-row {
  font-weight: 650;
  background: var(--bg-subtle);
}

.right {
  text-align: right;
}

.strong {
  font-weight: 650;
}

.account-row {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 10px var(--space-5);
  border-bottom: 1px solid var(--border-subtle);
}

.code {
  width: 56px;
  color: var(--text-tertiary);
  font-size: var(--text-xs);
}

.name {
  flex: 1;
  font-weight: 550;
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
  max-height: 88vh;
  display: flex;
  flex-direction: column;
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

.field input {
  border: 1px solid var(--border);
  border-radius: var(--radius-sm);
  background: var(--bg-surface);
  padding: 7px 10px;
  font-size: var(--text-base);
  color: var(--text-primary);
}

.field input:focus {
  outline: none;
  border-color: var(--accent);
  box-shadow: 0 0 0 3px var(--accent-soft);
}

.two {
  display: flex;
  gap: 12px;
}

.lines {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.line {
  display: flex;
  gap: 6px;
  align-items: center;
}

.acc-select {
  flex: 1.4;
  min-width: 0;
  height: 30px;
  border: 1px solid var(--border);
  border-radius: var(--radius-sm);
  background: var(--bg-surface);
  font-size: var(--text-sm);
}

.line-summary {
  flex: 1.2;
  min-width: 0;
  height: 30px;
  border: 1px solid var(--border);
  border-radius: var(--radius-sm);
  padding: 0 8px;
  font-size: var(--text-sm);
}

.amt {
  width: 84px;
  height: 30px;
  border: 1px solid var(--border);
  border-radius: var(--radius-sm);
  padding: 0 8px;
  font-size: var(--text-sm);
  text-align: right;
}

.balance-hint {
  font-size: var(--text-sm);
  color: var(--text-secondary);
  font-variant-numeric: tabular-nums;
}

.voucher-table {
  width: 100%;
  border-collapse: collapse;
  font-size: var(--text-sm);
}

.voucher-table th,
.voucher-table td {
  padding: 8px 10px;
  border-bottom: 1px solid var(--border-subtle);
  text-align: left;
}

.voucher-table th {
  color: var(--text-tertiary);
  font-size: var(--text-xs);
}

.voucher-table .right {
  text-align: right;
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
  flex: none;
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
