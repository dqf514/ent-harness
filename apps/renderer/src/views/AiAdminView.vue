<script setup lang="ts">
import { onMounted, ref } from 'vue'

import { api, ApiError } from '../api/client'
import Icon from '../components/Icon.vue'
import { setOperationStatus } from '../stores/status'

type Tab = 'overview' | 'providers' | 'models' | 'quotas'

interface Dashboard {
  requests: number
  total_tokens: number
  total_cost: number
  failed: number
  by_model: { model: string; requests: number; tokens: number; cost: number }[]
  by_user: { user_id: string; username: string; display_name: string; requests: number; tokens: number; cost: number }[]
}

interface UsageEvent {
  id: string
  user: string
  module: string
  model: string
  total_tokens: number
  cost: number
  latency_ms: number
  status: string
  error: string
  created_at: string | null
}

interface Provider {
  id: string
  name: string
  kind: string
  base_url: string
  api_key_masked: string
  has_key: boolean
  enabled: boolean
}

interface Model {
  id: string
  provider_id: string
  provider: string
  model_id: string
  display_name: string
  capability: string
  context_window: number
  input_price: number
  output_price: number
  enabled: boolean
  is_default: boolean
  supports_vision: boolean
}

interface Quota {
  id: string
  subject_type: string
  subject_id: string
  period: string
  token_limit: number
  cost_limit: number
  warn_ratio: number
  on_exceed: string
  enabled: boolean
}

const tabs: { id: Tab; label: string }[] = [
  { id: 'overview', label: '概览' },
  { id: 'providers', label: '供应商' },
  { id: 'models', label: '模型' },
  { id: 'quotas', label: '配额与限额' },
]

const tab = ref<Tab>('overview')
const forbidden = ref(false)
const error = ref('')
const toast = ref('')
const loading = ref(false)

const dashboard = ref<Dashboard | null>(null)
const usageEvents = ref<UsageEvent[]>([])
const providers = ref<Provider[]>([])
const models = ref<Model[]>([])
const quotas = ref<Quota[]>([])

const modal = ref<'' | 'provider' | 'model' | 'quota'>('')
const providerForm = ref({ name: '', base_url: '', api_key: '', kind: 'openai-compatible', enabled: true, clear_api_key: false })
const editingProviderId = ref(''), editingModelId = ref(''), editingQuotaId = ref(''), discovering = ref(false)
const discoveredModels = ref<Array<{ id: string; display_name: string; owned_by: string; context_window: number }>>([])
const selectedDiscovered = ref<string[]>([]), discoverCapability = ref('chat')
const modelForm = ref({
  provider_id: '',
  model_id: '',
  display_name: '',
  capability: 'chat',
  context_window: 32768,
  input_price: 0,
  output_price: 0,
  enabled: true,
  is_default: false,
  supports_vision: false,
})
const quotaForm = ref({
  subject_type: 'user',
  subject_id: '',
  period: 'monthly',
  token_limit: 100000,
  cost_limit: 0,
  on_exceed: 'deny',
  warn_ratio: 0.8,
  enabled: true,
})
const saving = ref(false)

const capabilities = [
  { value: 'chat', label: '聊天' },
  { value: 'agent', label: 'Agent（智能体 工作）' },
  { value: 'embed', label: 'Embedding（向量嵌入）' },
  { value: 'rerank', label: 'Rerank（重排序）' },
  { value: 'vision', label: '视觉理解' },
  { value: 'asr', label: '语音识别' },
  { value: 'tts', label: '语音合成' },
  { value: 'image', label: '图像生成' },
]
const subjectTypes = [
  { value: 'user', label: '用户' },
  { value: 'role', label: '角色' },
  { value: 'department', label: '部门' },
  { value: 'global', label: '全局默认' },
]

function notify(message: string): void {
  toast.value = message
  setOperationStatus(message, 'success')
  window.setTimeout(() => (toast.value = ''), 2200)
}

async function loadAll(): Promise<void> {
  loading.value = true
  error.value = ''
  forbidden.value = false
  try {
    const [p, m] = await Promise.all([
      api<{ items: Provider[] }>('/ai/providers'),
      api<{ items: Model[] }>('/ai/models'),
    ])
    providers.value = p.items
    models.value = m.items
    if (!modelForm.value.provider_id && p.items.length) modelForm.value.provider_id = p.items[0].id
    try {
      dashboard.value = await api<Dashboard>('/ai/dashboard')
      usageEvents.value = (await api<{ items: UsageEvent[] }>('/ai/usage/events?limit=20')).items
      quotas.value = (await api<{ items: Quota[] }>('/ai/quotas')).items
    } catch (exc) {
      if (exc instanceof ApiError && exc.status === 403) forbidden.value = true
    }
  } catch (exc) {
    if (exc instanceof ApiError && exc.status === 403) forbidden.value = true
    else error.value = exc instanceof ApiError ? exc.message : '加载失败'
  } finally {
    loading.value = false
  }
}

function openProvider(provider?: Provider): void {
  editingProviderId.value = provider?.id || ''
  providerForm.value = provider
    ? { name: provider.name, base_url: provider.base_url, api_key: '', kind: provider.kind, enabled: provider.enabled, clear_api_key: false }
    : { name: '', base_url: '', api_key: '', kind: 'openai-compatible', enabled: true, clear_api_key: false }
  discoveredModels.value = []
  selectedDiscovered.value = []
  error.value = ''
  modal.value = 'provider'
}
function openModel(model?: Model): void {
  editingModelId.value = model?.id || ''
  modelForm.value = model
    ? { provider_id: model.provider_id, model_id: model.model_id, display_name: model.display_name, capability: model.capability, context_window: model.context_window, input_price: model.input_price, output_price: model.output_price, enabled: model.enabled, is_default: model.is_default, supports_vision: model.supports_vision }
    : { provider_id: providers.value[0]?.id || '', model_id: '', display_name: '', capability: 'chat', context_window: 32768, input_price: 0, output_price: 0, enabled: true, is_default: false, supports_vision: false }
  error.value = ''
  modal.value = 'model'
}
function closeModal(): void {
  modal.value = ''
  editingProviderId.value = ''
  editingModelId.value = ''
  editingQuotaId.value = ''
  discoveredModels.value = []
  selectedDiscovered.value = []
}
async function saveProvider(closeAfter = true): Promise<boolean> {
  if (!providerForm.value.name.trim() || !providerForm.value.base_url.trim() || saving.value) return false
  saving.value = true
  error.value = ''
  const wasEditing = Boolean(editingProviderId.value)
  try {
    const result = await api<Provider>(editingProviderId.value ? `/ai/providers/${editingProviderId.value}` : '/ai/providers', {
      method: editingProviderId.value ? 'PUT' : 'POST',
      body: JSON.stringify(providerForm.value),
    })
    editingProviderId.value = result.id
    providerForm.value.api_key = ''
    providerForm.value.clear_api_key = false
    notify(wasEditing ? '供应商已保存' : '供应商已添加')
    await loadAll()
    if (closeAfter) closeModal()
    return true
  } catch (exc) {
    error.value = exc instanceof ApiError ? exc.message : '保存失败'
    return false
  } finally {
    saving.value = false
  }
}
async function discoverModels(): Promise<void> {
  if (discovering.value) return
  if (!editingProviderId.value && !(await saveProvider(false))) return
  discovering.value = true
  error.value = ''
  try {
    const result = await api<{ items: typeof discoveredModels.value }>('/ai/providers/discover', {
      method: 'POST',
      body: JSON.stringify({ provider_id: editingProviderId.value || null, base_url: providerForm.value.base_url, api_key: providerForm.value.api_key }),
    })
    discoveredModels.value = result.items
    selectedDiscovered.value = result.items.length ? [result.items[0].id] : []
    notify(result.items.length ? `检测到 ${result.items.length} 个模型，请选择后注册` : '连接成功，但供应商未返回模型')
  } catch (exc) {
    error.value = exc instanceof ApiError ? exc.message : '模型清单检测失败'
  } finally {
    discovering.value = false
  }
}
async function importDiscovered(): Promise<void> {
  if (!editingProviderId.value || !selectedDiscovered.value.length || saving.value) return
  saving.value = true
  error.value = ''
  try {
    for (const id of selectedDiscovered.value) {
      const item = discoveredModels.value.find(model => model.id === id)
      if (!item || models.value.some(model => model.provider_id === editingProviderId.value && model.model_id === id)) continue
      await api('/ai/models', {
        method: 'POST',
        body: JSON.stringify({
          provider_id: editingProviderId.value,
          model_id: item.id,
          display_name: item.display_name,
          capability: discoverCapability.value,
          context_window: item.context_window || 32768,
          input_price: 0,
          output_price: 0,
          enabled: true,
          is_default: !models.value.some(model => model.capability === discoverCapability.value && model.is_default) && id === selectedDiscovered.value[0],
        }),
      })
    }
    notify(`已注册 ${selectedDiscovered.value.length} 个模型`)
    closeModal()
    await loadAll()
  } catch (exc) {
    error.value = exc instanceof ApiError ? exc.message : '批量注册失败'
  } finally {
    saving.value = false
  }
}

async function removeProvider(id: string): Promise<void> {
  if (!window.confirm('确定删除该供应商吗？仍有模型时系统会拒绝删除。')) return
  try {
    await api(`/ai/providers/${id}`, { method: 'DELETE' })
    notify('已删除')
    closeModal()
    await loadAll()
  } catch (exc) {
    error.value = exc instanceof ApiError ? exc.message : '删除失败'
  }
}

async function saveModel(): Promise<void> {
  if (!modelForm.value.provider_id || !modelForm.value.model_id.trim() || saving.value) return
  saving.value = true
  error.value = ''
  try {
    await api(editingModelId.value ? `/ai/models/${editingModelId.value}` : '/ai/models', {
      method: editingModelId.value ? 'PATCH' : 'POST',
      body: JSON.stringify(modelForm.value),
    })
    notify(editingModelId.value ? '模型已更新' : '模型已注册')
    closeModal()
    await loadAll()
  } catch (exc) {
    error.value = exc instanceof ApiError ? exc.message : '保存失败'
  } finally {
    saving.value = false
  }
}

async function removeModel(id: string): Promise<void> {
  if (!window.confirm('确定删除该模型吗？历史用量记录会保留。')) return
  try {
    await api(`/ai/models/${id}`, { method: 'DELETE' })
    notify('已删除')
    closeModal()
    await loadAll()
  } catch (exc) {
    error.value = exc instanceof ApiError ? exc.message : '删除失败'
  }
}

async function toggleModel(m: Model): Promise<void> {
  try {
    await api(`/ai/models/${m.id}`, { method: 'PATCH', body: JSON.stringify({ enabled: !m.enabled }) })
    await loadAll()
  } catch (exc) {
    error.value = exc instanceof ApiError ? exc.message : '更新失败'
  }
}

function openQuota(quota?: Quota): void {
  editingQuotaId.value = quota?.id || ''
  quotaForm.value = quota ? { subject_type: quota.subject_type, subject_id: quota.subject_id, period: quota.period, token_limit: quota.token_limit, cost_limit: quota.cost_limit, on_exceed: quota.on_exceed, warn_ratio: quota.warn_ratio, enabled: quota.enabled } : { subject_type: 'user', subject_id: '', period: 'monthly', token_limit: 100000, cost_limit: 0, on_exceed: 'deny', warn_ratio: 0.8, enabled: true }
  modal.value = 'quota'
}
async function saveQuota(): Promise<void> {
  if (!quotaForm.value.subject_id.trim() && quotaForm.value.subject_type !== 'global') {
    error.value = '请填写对象 ID（用户/角色/部门）'
    return
  }
  if (saving.value) return
  saving.value = true
  try {
    const body = {
      ...quotaForm.value,
      subject_id: quotaForm.value.subject_type === 'global' ? '*' : quotaForm.value.subject_id.trim(),
    }
    await api(editingQuotaId.value ? `/ai/quotas/${editingQuotaId.value}` : '/ai/quotas', { method: editingQuotaId.value ? 'PUT' : 'POST', body: JSON.stringify(body) })
    closeModal()
    quotaForm.value = {
      subject_type: 'user',
      subject_id: '',
      period: 'monthly',
      token_limit: 100000,
      cost_limit: 0,
      on_exceed: 'deny',
      warn_ratio: 0.8,
      enabled: true,
    }
    notify('配额策略已保存')
    await loadAll()
  } catch (exc) {
    error.value = exc instanceof ApiError ? exc.message : '保存失败'
  } finally {
    saving.value = false
  }
}

async function removeQuota(id: string): Promise<void> {
  if (!window.confirm('确定删除该配额策略吗？')) return
  try {
    await api(`/ai/quotas/${id}`, { method: 'DELETE' })
    notify('已删除')
    closeModal()
    await loadAll()
  } catch (exc) {
    error.value = exc instanceof ApiError ? exc.message : '删除失败'
  }
}

function capabilityLabel(value: string): string {
  return capabilities.find(item => item.value === value)?.label || value
}

function subjectLabel(type: string): string {
  return subjectTypes.find((s) => s.value === type)?.label || type
}

onMounted(loadAll)
</script>

<template>
  <div class="page">
    <div class="page-head">
      <div>
        <h1 class="page-title">AI 管理</h1>
        <p class="page-subtitle">供应商与模型、配额与限额、用量与成本——所有 AI 调用的统一治理面板</p>
      </div>
      <div class="head-actions">
        <button v-if="tab === 'providers'" class="btn btn-primary" @click="openProvider()">添加供应商</button>
        <button v-if="tab === 'models'" class="btn btn-primary" @click="openModel()">注册模型</button>
        <button v-if="tab === 'quotas'" class="btn btn-primary" @click="openQuota()">新增配额</button>
      </div>
    </div>

    <div class="tabs">
      <button v-for="t in tabs" :key="t.id" class="tab" :class="{ active: tab === t.id }" @click="tab = t.id">
        {{ t.label }}
      </button>
    </div>

    <div v-if="forbidden" class="card notice">
      <Icon name="lock" :size="18" />
      <div>
        <div class="notice-title">当前角色无权访问 AI 管理</div>
        <div class="notice-sub">需要 ai.providers / ai.models / ai.quota / ai.usage 权限，请联系系统管理员在「管理 → 角色权限矩阵」中授权。</div>
      </div>
    </div>

    <template v-else>
      <div v-if="error" class="alert">{{ error }}</div>

      <!-- 概览 -->
      <template v-if="tab === 'overview'">
        <div v-if="loading" class="card state">加载中…</div>
        <template v-else-if="dashboard">
          <div class="stats">
            <div class="card stat">
              <div class="stat-label">累计调用</div>
              <div class="stat-value num">{{ dashboard.requests.toLocaleString() }}</div>
              <div class="stat-hint">失败 {{ dashboard.failed }} 次</div>
            </div>
            <div class="card stat">
              <div class="stat-label">累计 Tokens</div>
              <div class="stat-value num">{{ dashboard.total_tokens.toLocaleString() }}</div>
              <div class="stat-hint">输入 + 输出</div>
            </div>
            <div class="card stat">
              <div class="stat-label">累计成本</div>
              <div class="stat-value num">¥ {{ dashboard.total_cost.toFixed(3) }}</div>
              <div class="stat-hint">按模型单价估算</div>
            </div>
          </div>

          <div class="grid">
            <div class="card">
              <div class="card-head"><h2 class="card-title">按模型</h2></div>
              <div v-if="!dashboard.by_model.length" class="state">暂无调用记录</div>
              <div v-for="row in dashboard.by_model" :key="row.model" class="table-row">
                <span class="mono">{{ row.model }}</span>
                <span class="num">{{ row.requests }} 次</span>
                <span class="num">{{ row.tokens.toLocaleString() }} tokens</span>
                <span class="num">¥ {{ row.cost.toFixed(4) }}</span>
              </div>
            </div>
            <div class="card">
              <div class="card-head"><h2 class="card-title">按用户（Top）</h2></div>
              <div v-if="!dashboard.by_user.length" class="state">暂无调用记录</div>
              <div v-for="row in dashboard.by_user" :key="row.user_id" class="table-row">
                <span>{{ row.display_name }} <span class="faint">@{{ row.username }}</span></span>
                <span class="num">{{ row.requests }} 次</span>
                <span class="num">{{ row.tokens.toLocaleString() }} tokens</span>
                <span class="num">¥ {{ row.cost.toFixed(4) }}</span>
              </div>
            </div>
          </div>

          <div class="card events-card">
            <div class="card-head"><h2 class="card-title">最近调用明细</h2></div>
            <div v-if="!usageEvents.length" class="state">暂无调用记录</div>
            <div v-for="e in usageEvents" :key="e.id" class="event-row">
              <span>{{ e.user }}</span>
              <span class="mono">{{ e.model || '—' }}</span>
              <span class="num">{{ e.total_tokens.toLocaleString() }} tokens</span>
              <span class="num">¥ {{ e.cost.toFixed(4) }}</span>
              <span class="num">{{ e.latency_ms }} ms</span>
              <span class="chip" :class="e.status === 'success' ? 'chip-success' : 'chip-danger'">{{ e.status === 'success' ? '成功' : '失败' }}</span>
              <span class="faint">{{ e.created_at?.slice(0, 16).replace('T', ' ') }}</span>
            </div>
          </div>
        </template>
      </template>

      <!-- 供应商 -->
      <div v-if="tab === 'providers'" class="card">
        <div v-if="!providers.length" class="state">还没有供应商，点击右上角「添加供应商」</div>
        <div v-for="p in providers" :key="p.id" class="list-row">
          <div class="row-main">
            <div class="row-title">{{ p.name }} <span class="chip chip-neutral">{{ p.kind }}</span></div>
            <div class="row-sub mono">{{ p.base_url }}</div>
          </div>
          <div class="row-side">
            <span class="faint mono">{{ p.api_key_masked || '未配置 Key' }}</span>
            <span class="chip" :class="p.enabled ? 'chip-success' : 'chip-neutral'">{{ p.enabled ? '启用' : '停用' }}</span>
            <button class="btn btn-sm" @click="openProvider(p)"><Icon name="edit" :size="13" />编辑</button>
          </div>
        </div>
      </div>

      <!-- 模型 -->
      <div v-if="tab === 'models'" class="card">
        <div v-if="!models.length" class="state">还没有注册模型</div>
        <div v-for="m in models" :key="m.id" class="list-row">
          <div class="row-main">
            <div class="row-title">
              {{ m.display_name }}
              <span class="chip chip-accent">{{ capabilityLabel(m.capability) }}</span>
              <span v-if="m.supports_vision" class="chip chip-success">支持图片</span>
              <span v-if="m.is_default" class="chip chip-success">默认</span>
              <span v-if="!m.enabled" class="chip chip-neutral">停用</span>
            </div>
            <div class="row-sub mono">{{ m.model_id }} · {{ m.provider }} · 上下文 {{ m.context_window.toLocaleString() }}</div>
          </div>
          <div class="row-side">
            <span class="faint num">入 ¥{{ m.input_price }} / 出 ¥{{ m.output_price }} 每百万</span>
            <button class="btn btn-sm" @click="openModel(m)"><Icon name="edit" :size="13" />编辑</button>
            <button class="btn btn-sm" @click="toggleModel(m)">{{ m.enabled ? '停用' : '启用' }}</button>
          </div>
        </div>
      </div>

      <!-- 配额 -->
      <div v-if="tab === 'quotas'" class="card">
        <div v-if="!quotas.length" class="state">暂无配额策略。未配置时默认不限制。</div>
        <div v-for="q in quotas" :key="q.id" class="list-row">
          <div class="row-main">
            <div class="row-title">
              {{ subjectLabel(q.subject_type) }}
              <span class="chip chip-neutral">{{ q.period === 'daily' ? '每日' : '每月' }}</span>
              <span class="chip" :class="q.on_exceed === 'deny' ? 'chip-danger' : 'chip-warning'">
                {{ q.on_exceed === 'deny' ? '超限拒绝' : '超限告警' }}
              </span>
            </div>
            <div class="row-sub mono">{{ q.subject_id }}</div>
          </div>
          <div class="row-side">
            <span class="num">{{ q.token_limit ? `${q.token_limit.toLocaleString()} tokens` : '不限 token' }}</span>
            <span class="num">{{ q.cost_limit ? `¥ ${q.cost_limit}` : '不限金额' }}</span>
            <button class="btn btn-sm" @click="openQuota(q)"><Icon name="edit" :size="13" />编辑</button>
          </div>
        </div>
      </div>
    </template>

    <!-- 弹窗 -->
    <Teleport to="body">
      <div v-if="modal" class="modal-backdrop" @mousedown.self="closeModal">
        <div class="modal provider-modal">
          <template v-if="modal === 'provider'">
            <div class="modal-head"><h2>{{ editingProviderId ? '编辑供应商' : '添加供应商' }}</h2><button class="icon-btn" @click="closeModal"><Icon name="x" :size="16" /></button></div>
            <div class="modal-body">
              <label class="field"><span>名称 *</span><input v-model="providerForm.name" placeholder="例如：DeepSeek" /></label>
              <label class="field"><span>Base URL *</span><input v-model="providerForm.base_url" placeholder="https://api.deepseek.com/v1" /></label>
              <label class="field"><span>API Key</span><input v-model="providerForm.api_key" type="password" :placeholder="editingProviderId ? '留空保持已有密钥；输入新值则替换' : '将加密存储；本地模型可留空'" /></label>
              <label class="check"><input v-model="providerForm.enabled" type="checkbox" /> 启用该供应商</label>
              <label v-if="editingProviderId && !providerForm.api_key" class="check"><input v-model="providerForm.clear_api_key" type="checkbox" /> 清除已保存的 API Key</label>
              <div class="discovery-block">
                <div class="discovery-head"><div><b>自动检测模型</b><span>使用当前地址和已保存密钥请求 /models</span></div><button class="btn btn-sm" :disabled="discovering || saving" @click="discoverModels"><Icon name="search" :size="13" />{{ discovering ? '正在检测…' : '检测模型清单' }}</button></div>
                <div v-if="discoveredModels.length" class="discovery-results">
                  <label class="field"><span>所选模型的用途</span><select v-model="discoverCapability"><option v-for="c in capabilities" :key="c.value" :value="c.value">{{ c.label }}</option></select></label>
                  <div class="discovery-list"><label v-for="item in discoveredModels" :key="item.id"><input v-model="selectedDiscovered" type="checkbox" :value="item.id" /><span><b>{{ item.display_name }}</b><small>{{ item.id }}<template v-if="item.owned_by"> · {{ item.owned_by }}</template></small></span></label></div>
                  <button class="btn btn-primary" :disabled="!selectedDiscovered.length || saving" @click="importDiscovered">注册所选模型（{{ selectedDiscovered.length }}）</button>
                </div>
              </div>
            </div>
            <div class="modal-foot record-actions">
              <button v-if="editingProviderId" class="btn btn-danger danger-zone" @click="removeProvider(editingProviderId)"><Icon name="trash" :size="13" />删除供应商</button>
              <button class="btn" @click="closeModal">取消</button>
              <button class="btn btn-primary" :disabled="saving" @click="saveProvider()">保存</button>
            </div>
          </template>

          <template v-else-if="modal === 'model'">
            <div class="modal-head"><h2>{{ editingModelId ? '编辑模型' : '注册模型' }}</h2><button class="icon-btn" @click="closeModal"><Icon name="x" :size="16" /></button></div>
            <div class="modal-body">
              <label class="field">
                <span>供应商 *</span>
                <select v-model="modelForm.provider_id">
                  <option v-for="p in providers" :key="p.id" :value="p.id">{{ p.name }}</option>
                </select>
              </label>
              <div class="two">
                <label class="field"><span>模型 ID *</span><input v-model="modelForm.model_id" placeholder="deepseek-chat" /></label>
                <label class="field"><span>显示名</span><input v-model="modelForm.display_name" placeholder="DeepSeek Chat" /></label>
              </div>
              <div class="two">
                <label class="field">
                  <span>能力</span>
                  <select v-model="modelForm.capability">
                    <option v-for="c in capabilities" :key="c.value" :value="c.value">{{ c.label }}</option>
                  </select>
                </label>
                <label class="field"><span>上下文窗口</span><select v-model.number="modelForm.context_window"><option :value="32768">32K tokens</option><option :value="65536">64K tokens</option><option :value="131072">128K tokens</option><option :value="262144">256K tokens</option><option :value="524288">512K tokens</option><option :value="1048576">1M tokens</option><option v-if="![32768, 65536, 131072, 262144, 524288, 1048576].includes(modelForm.context_window)" :value="modelForm.context_window">{{ modelForm.context_window.toLocaleString() }} tokens（当前值）</option></select></label>
              </div>
              <div class="two">
                <label class="field"><span>输入价（元/百万 token）</span><input v-model.number="modelForm.input_price" type="number" step="0.01" /></label>
                <label class="field"><span>输出价（元/百万 token）</span><input v-model.number="modelForm.output_price" type="number" step="0.01" /></label>
              </div>
              <label class="check"><input v-model="modelForm.supports_vision" type="checkbox" /> 支持图片输入（用于聊天 / Agent 的截图和图像理解）</label>
              <label class="check"><input v-model="modelForm.enabled" type="checkbox" /> 启用该模型</label>
              <label class="check"><input v-model="modelForm.is_default" type="checkbox" /> 设为该能力默认模型</label>
            </div>
            <div class="modal-foot record-actions">
              <button v-if="editingModelId" class="btn btn-danger danger-zone" @click="removeModel(editingModelId)"><Icon name="trash" :size="13" />删除模型</button>
              <button class="btn" @click="closeModal">取消</button>
              <button class="btn btn-primary" :disabled="saving" @click="saveModel">保存</button>
            </div>
          </template>

          <template v-else>
            <div class="modal-head"><h2>{{ editingQuotaId ? '编辑配额' : '新增配额' }}</h2><button class="icon-btn" @click="closeModal"><Icon name="x" :size="16" /></button></div>
            <div class="modal-body">
              <div class="two">
                <label class="field">
                  <span>对象类型</span>
                  <select v-model="quotaForm.subject_type">
                    <option v-for="s in subjectTypes" :key="s.value" :value="s.value">{{ s.label }}</option>
                  </select>
                </label>
                <label class="field">
                  <span>周期</span>
                  <select v-model="quotaForm.period">
                    <option value="daily">每日</option>
                    <option value="monthly">每月</option>
                  </select>
                </label>
              </div>
              <label class="field" v-if="quotaForm.subject_type !== 'global'">
                <span>对象 ID（用户 ID / 角色 code / 部门 ID）</span>
                <input v-model="quotaForm.subject_id" placeholder="例如 admin 的 user_id 或 crm_manager" />
              </label>
              <div class="two">
                <label class="field"><span>Token 上限（0 = 不限）</span><input v-model.number="quotaForm.token_limit" type="number" /></label>
                <label class="field"><span>金额上限（0 = 不限）</span><input v-model.number="quotaForm.cost_limit" type="number" step="0.1" /></label>
              </div>
              <label class="field">
                <span>超限行为</span>
                <select v-model="quotaForm.on_exceed">
                  <option value="deny">拒绝调用</option>
                  <option value="warn">仅告警放行</option>
                </select>
              </label>
              <label class="check"><input v-model="quotaForm.enabled" type="checkbox" /> 启用该配额策略</label>
            </div>
            <div class="modal-foot record-actions">
              <button v-if="editingQuotaId" class="btn btn-danger danger-zone" @click="removeQuota(editingQuotaId)"><Icon name="trash" :size="13" />删除配额</button>
              <button class="btn" @click="closeModal">取消</button>
              <button class="btn btn-primary" :disabled="saving" @click="saveQuota">保存</button>
            </div>
          </template>
        </div>
      </div>
    </Teleport>

    <Transition name="toast">
      <div v-if="toast" class="toast">{{ toast }}</div>
    </Transition>
  </div>
</template>

<style scoped>
.danger-zone { margin-right: auto; }
.btn-danger { border-color: var(--danger); background: var(--danger-soft); color: var(--danger); }
.record-actions { position: sticky; bottom: 0; background: var(--bg-surface); }
.head-actions {
  display: flex;
  gap: 8px;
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

.alert {
  margin-bottom: var(--space-4);
  padding: 8px 12px;
  border-radius: var(--radius-sm);
  background: var(--danger-soft);
  color: var(--danger);
  font-size: var(--text-sm);
}

.notice {
  display: flex;
  gap: 12px;
  align-items: flex-start;
  padding: var(--space-5);
  color: var(--text-secondary);
}

.notice-title {
  font-weight: 600;
  color: var(--text-primary);
}

.notice-sub {
  margin-top: 3px;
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

.grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: var(--space-4);
}

.table-row {
  display: grid;
  grid-template-columns: 1.4fr 0.6fr 0.9fr 0.7fr;
  gap: 10px;
  padding: 10px var(--space-5);
  border-bottom: 1px solid var(--border-subtle);
  font-size: var(--text-sm);
  align-items: center;
}

.table-row:last-child {
  border-bottom: none;
}

.events-card {
  margin-top: var(--space-4);
}

.event-row {
  display: grid;
  grid-template-columns: 0.9fr 1.3fr 1fr 0.7fr 0.7fr 0.6fr 1.1fr;
  gap: 8px;
  align-items: center;
  padding: 9px var(--space-5);
  border-bottom: 1px solid var(--border-subtle);
  font-size: var(--text-sm);
}

.event-row:last-child {
  border-bottom: none;
}

.mono {
  font-family: var(--font-mono);
  font-size: var(--text-xs);
}

.list-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  padding: 14px var(--space-5);
  border-bottom: 1px solid var(--border-subtle);
}

.list-row:last-child {
  border-bottom: none;
}

.row-title {
  display: flex;
  align-items: center;
  gap: 6px;
  font-weight: 600;
  flex-wrap: wrap;
}

.row-sub {
  margin-top: 3px;
  color: var(--text-tertiary);
  font-size: var(--text-xs);
}

.row-side {
  display: flex;
  align-items: center;
  gap: 10px;
  flex: none;
}

.state {
  padding: 48px 20px;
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
  width: min(520px, 100%);
  background: var(--bg-surface);
  border-radius: var(--radius-lg);
  border: 1px solid var(--border);
  box-shadow: var(--shadow-lg);
  animation: pop-in var(--dur-base) var(--ease-standard);
}

.provider-modal { width: min(680px, 100%); max-height: 90vh; overflow-y: auto; }
.discovery-block { padding: 12px; border: 1px solid var(--border); border-radius: var(--radius-lg); background: var(--bg-subtle); }
.discovery-head { display: flex; align-items: center; justify-content: space-between; gap: 12px; }
.discovery-head > div { display: flex; flex-direction: column; gap: 4px; }
.discovery-head b { font-size: var(--text-sm); }
.discovery-head span { color: var(--text-tertiary); font-size: var(--text-xs); }
.discovery-head .btn { display: inline-flex; align-items: center; gap: 5px; }
.discovery-results { display: flex; flex-direction: column; gap: 12px; margin-top: 14px; padding-top: 14px; border-top: 1px solid var(--border-subtle); }
.discovery-list { max-height: 240px; overflow-y: auto; display: flex; flex-direction: column; gap: 4px; }
.discovery-list > label { display: flex; align-items: center; gap: 9px; padding: 8px; border-radius: var(--radius-md); background: var(--bg-surface); }
.discovery-list > label > span { min-width: 0; display: flex; flex-direction: column; gap: 3px; }
.discovery-list b { overflow: hidden; font-size: var(--text-sm); text-overflow: ellipsis; white-space: nowrap; }
.discovery-list small { overflow: hidden; color: var(--text-tertiary); font-size: var(--text-xs); text-overflow: ellipsis; white-space: nowrap; }
.discovery-list input { accent-color: var(--accent); }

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

@keyframes pop-in {
  from {
    transform: translateY(6px) scale(0.985);
    opacity: 0;
  }
}

@media (max-width: 1100px) {
  .grid {
    grid-template-columns: 1fr;
  }
  .stats {
    grid-template-columns: 1fr;
  }
}
</style>
