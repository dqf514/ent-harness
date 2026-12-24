<script setup lang="ts">
import { onMounted, ref } from 'vue'

import { api, ApiError } from '../api/client'
import Icon from '../components/Icon.vue'

interface Customer {
  id: string
  name: string
  industry: string
  contact_name: string
  contact_phone: string
  contact_email: string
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
  followups: FollowUp[]
  opportunities: Opportunity[]
  tasks: { id: string; title: string; status: string; due_date: string }[]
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

const showCreate = ref(false)
const createForm = ref({
  name: '',
  industry: '',
  contact_name: '',
  contact_phone: '',
  status: 'lead',
  is_private: false,
  notes: '',
})
const saving = ref(false)
const toast = ref('')

function notify(message: string): void {
  toast.value = message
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
    detail.value = await api<CustomerDetail>(`/crm/customers/${id}`)
  } catch (exc) {
    error.value = exc instanceof ApiError ? exc.message : '加载客户详情失败'
  } finally {
    detailLoading.value = false
  }
}

async function createCustomer(): Promise<void> {
  if (!createForm.value.name.trim() || saving.value) return
  saving.value = true
  try {
    await api<Customer>('/crm/customers', { method: 'POST', body: JSON.stringify(createForm.value) })
    showCreate.value = false
    createForm.value = { name: '', industry: '', contact_name: '', contact_phone: '', status: 'lead', is_private: false, notes: '' }
    notify('客户已创建')
    await Promise.all([load(), loadStats()])
  } catch (exc) {
    error.value = exc instanceof ApiError ? exc.message : '创建失败'
  } finally {
    saving.value = false
  }
}

async function addFollowup(): Promise<void> {
  if (!detail.value || !followupText.value.trim()) return
  try {
    await api(`/crm/customers/${detail.value.customer.id}/followups`, {
      method: 'POST',
      body: JSON.stringify({ content: followupText.value.trim(), next_step: followupNext.value.trim() }),
    })
    followupText.value = ''
    followupNext.value = ''
    await openDetail(detail.value.customer.id)
    notify('跟进已记录')
  } catch (exc) {
    error.value = exc instanceof ApiError ? exc.message : '记录失败'
  }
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
      <button class="btn btn-primary" @click="showCreate = true">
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
        <button v-for="c in customers" :key="c.id" class="row row-data" @click="openDetail(c.id)">
          <div class="name-cell">
            <span class="avatar">{{ c.name.slice(0, 1) }}</span>
            <span class="name-main">
              <span class="name">{{ c.name }}</span>
              <span class="sub">{{ c.industry || '未分类' }} · {{ c.is_private ? '私有' : '团队共享' }}</span>
            </span>
          </div>
          <div>
            <div>{{ c.contact_name || '—' }}</div>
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
              <button class="icon-btn" @click="detail = null"><Icon name="x" :size="16" /></button>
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
                <div class="block-title">跟进记录 <span class="faint">· {{ detail.followups.length }}</span></div>
                <div class="composer">
                  <textarea v-model="followupText" rows="2" placeholder="记录一次沟通…" />
                  <div class="composer-row">
                    <input v-model="followupNext" placeholder="下一步（可选）" />
                    <button class="btn btn-primary btn-sm" :disabled="!followupText.trim()" @click="addFollowup">添加跟进</button>
                  </div>
                </div>
                <div v-if="!detail.followups.length" class="empty-line">还没有跟进记录</div>
                <div v-for="f in detail.followups" :key="f.id" class="timeline">
                  <div class="dot" />
                  <div>
                    <div class="timeline-text">{{ f.content }}</div>
                    <div v-if="f.next_step" class="timeline-next">下一步：{{ f.next_step }}</div>
                    <div class="timeline-time">{{ f.created_at?.slice(0, 16).replace('T', ' ') }}</div>
                  </div>
                </div>
              </section>

              <section class="block">
                <div class="block-title">商机 <span class="faint">· {{ detail.opportunities.length }}</span></div>
                <div v-if="!detail.opportunities.length" class="empty-line">暂无商机</div>
                <div v-for="o in detail.opportunities" :key="o.id" class="mini-row">
                  <span>{{ o.title }}</span>
                  <span class="num">{{ money(o.amount) }}</span>
                </div>
              </section>

              <section class="block">
                <div class="block-title">任务 <span class="faint">· {{ detail.tasks.length }}</span></div>
                <div v-if="!detail.tasks.length" class="empty-line">暂无任务</div>
                <div v-for="t in detail.tasks" :key="t.id" class="mini-row">
                  <span :class="{ done: t.status === 'done' }">{{ t.title }}</span>
                  <span class="faint">{{ t.status === 'done' ? '已完成' : t.due_date || '无截止' }}</span>
                </div>
              </section>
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
            <h2>新建客户</h2>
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
              <label class="field"><span>联系人</span><input v-model="createForm.contact_name" /></label>
              <label class="field"><span>电话</span><input v-model="createForm.contact_phone" /></label>
            </div>
            <label class="field"><span>备注</span><textarea v-model="createForm.notes" rows="2" /></label>
            <label class="check"><input v-model="createForm.is_private" type="checkbox" /> 私有客户（仅负责人可见）</label>
          </div>
          <div class="modal-foot">
            <button class="btn" @click="showCreate = false">取消</button>
            <button class="btn btn-primary" :disabled="!createForm.name.trim() || saving" @click="createCustomer">
              {{ saving ? '创建中…' : '创建客户' }}
            </button>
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
