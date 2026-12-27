<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'

import { api, ApiError, type SetupStatus } from '../api/client'
import Icon from './Icon.vue'
import { useSessionStore } from '../stores/session'
import { setTimeZone, TIME_ZONES } from '../utils/datetime'

interface AccountSet {
  id: string
  name: string
  code: string
  currency: string
  fiscal_year_start_month: number
  voucher_prefix: string
  is_current: boolean
}

const router = useRouter()
const session = useSessionStore()
const tab = ref<'brand' | 'smtp' | 'finance'>('brand')
const status = ref<SetupStatus | null>(null)
const accountSets = ref<AccountSet[]>([])
const brand = ref({ name: '', code: '', app_name: '', public_base_url: '', timezone: 'Asia/Shanghai' })
const smtp = ref({ host: '', port: 587, security: 'starttls', username: '', password: '', from_email: '', from_name: '' })
const finance = ref({ name: '', code: '', currency: 'CNY', fiscal_year_start_month: 1, voucher_prefix: '记' })
const testRecipient = ref('')
const loading = ref(false)
const saving = ref(false)
const error = ref('')
const toast = ref('')

function notify(message: string): void {
  toast.value = message
  window.setTimeout(() => (toast.value = ''), 2600)
}

function showError(exc: unknown): void {
  error.value = exc instanceof ApiError ? exc.message : '操作失败'
}

async function load(): Promise<void> {
  loading.value = true
  error.value = ''
  try {
    const [setupResult, smtpResult, accountSetResult] = await Promise.all([
      api<SetupStatus>('/platform/setup/status'),
      api<Record<string, any>>('/platform/settings/smtp'),
      api<{ items: AccountSet[] }>('/finance/account-sets'),
    ])
    status.value = setupResult
    brand.value = {
      name: setupResult.company.name,
      code: setupResult.company.code,
      app_name: setupResult.company.app_name,
      public_base_url: setupResult.company.public_base_url,
      timezone: setupResult.company.timezone || 'Asia/Shanghai',
    }
    smtp.value = {
      host: smtpResult.host || '', port: smtpResult.port || 587, security: smtpResult.security || 'starttls',
      username: smtpResult.username || '', password: '', from_email: smtpResult.from_email || '', from_name: smtpResult.from_name || '',
    }
    accountSets.value = accountSetResult.items
  } catch (exc) {
    showError(exc)
  } finally {
    loading.value = false
  }
}

async function saveBrand(): Promise<void> {
  saving.value = true
  error.value = ''
  try {
    await api('/platform/setup/company', { method: 'POST', body: JSON.stringify(brand.value) })
    setTimeZone(brand.value.timezone)
    await session.loadMeta()
    notify('域名与企业信息已保存')
    await load()
  } catch (exc) {
    showError(exc)
  } finally {
    saving.value = false
  }
}

async function saveSmtp(test = false): Promise<void> {
  saving.value = true
  error.value = ''
  try {
    await api('/platform/settings/smtp', { method: 'PUT', body: JSON.stringify(smtp.value) })
    if (test) {
      const result = await api<{ message: string }>('/platform/settings/smtp/test', {
        method: 'POST', body: JSON.stringify({ recipient: testRecipient.value }),
      })
      notify(result.message)
    } else {
      notify('SMTP 配置已保存')
    }
    smtp.value.password = ''
  } catch (exc) {
    showError(exc)
  } finally {
    saving.value = false
  }
}

async function createAccountSet(): Promise<void> {
  if (!finance.value.name.trim() || !finance.value.code.trim()) {
    error.value = '请填写账套名称和编码'
    return
  }
  saving.value = true
  error.value = ''
  try {
    await api('/finance/account-sets', { method: 'POST', body: JSON.stringify(finance.value) })
    notify('账套已创建并启用')
    finance.value = { name: '', code: '', currency: 'CNY', fiscal_year_start_month: 1, voucher_prefix: '记' }
    await load()
  } catch (exc) {
    showError(exc)
  } finally {
    saving.value = false
  }
}

async function activateAccountSet(id: string): Promise<void> {
  try {
    await api(`/finance/account-sets/${id}/activate`, { method: 'POST' })
    notify('当前账套已切换')
    await load()
  } catch (exc) {
    showError(exc)
  }
}

async function resetSetup(): Promise<void> {
  if (!window.confirm('仅重置初始化向导状态，不会删除任何业务数据。确定继续吗？')) return
  try {
    await api('/platform/setup/reset', { method: 'POST' })
    await session.loadMeta()
    router.push('/setup')
  } catch (exc) {
    showError(exc)
  }
}

onMounted(load)
</script>

<template>
  <div class="settings-panel">
    <div class="settings-tabs">
      <button :class="{ active: tab === 'brand' }" @click="tab = 'brand'">域名与品牌</button>
      <button :class="{ active: tab === 'smtp' }" @click="tab = 'smtp'">系统邮箱</button>
      <button :class="{ active: tab === 'finance' }" @click="tab = 'finance'">财务账套</button>
    </div>
    <div v-if="error" class="alert">{{ error }}</div>
    <div v-if="loading" class="state">加载中…</div>

    <section v-else-if="tab === 'brand'" class="card settings-card">
      <h2>域名与品牌</h2>
      <p class="muted">公开访问地址用于通知邮件中的系统链接，域名保存后立即生效。</p>
      <div class="form-grid">
        <label class="field"><span>企业名称</span><input v-model="brand.name" /></label>
        <label class="field"><span>企业编码</span><input v-model="brand.code" /></label>
        <label class="field"><span>系统名称</span><input v-model="brand.app_name" /></label>
        <label class="field"><span>企业时区</span><select v-model="brand.timezone"><option v-for="zone in TIME_ZONES" :key="zone.value" :value="zone.value">{{ zone.label }}</option></select></label>
        <label class="field full"><span>可用域名</span><input v-model="brand.public_base_url" placeholder="https://ent.example.com" /></label>
      </div>
      <div class="card-actions">
        <button class="btn btn-primary" :disabled="saving" @click="saveBrand">保存设置</button>
        <button class="btn btn-ghost" @click="resetSetup">重新演示初始化</button>
      </div>
    </section>

    <section v-else-if="tab === 'smtp'" class="card settings-card">
      <h2>系统邮箱</h2>
      <p class="muted">用于邀请、审批提醒和验证码。密码加密保存，留空表示不修改原密码。</p>
      <div class="form-grid">
        <label class="field"><span>SMTP 服务器</span><input v-model="smtp.host" /></label>
        <label class="field"><span>端口</span><input v-model.number="smtp.port" type="number" /></label>
        <label class="field"><span>加密方式</span><select v-model="smtp.security"><option value="starttls">STARTTLS</option><option value="ssl">SSL / TLS</option><option value="none">不加密</option></select></label>
        <label class="field"><span>SMTP 用户名</span><input v-model="smtp.username" autocomplete="off" /></label>
        <label class="field"><span>SMTP 密码</span><input v-model="smtp.password" type="password" autocomplete="new-password" /></label>
        <label class="field"><span>发件邮箱</span><input v-model="smtp.from_email" type="email" /></label>
        <label class="field full"><span>发件人名称</span><input v-model="smtp.from_name" /></label>
        <label class="field full"><span>测试邮件收件人</span><input v-model="testRecipient" type="email" placeholder="owner@example.com" /></label>
      </div>
      <div class="card-actions">
        <button class="btn" :disabled="saving" @click="saveSmtp(false)">保存配置</button>
        <button class="btn btn-primary" :disabled="saving || !smtp.host" @click="saveSmtp(true)">保存并发送测试邮件</button>
      </div>
    </section>

    <section v-else class="settings-finance">
      <div class="card settings-card">
        <h2>新建账套</h2>
        <div class="form-grid">
          <label class="field"><span>账套名称 *</span><input v-model="finance.name" /></label>
          <label class="field"><span>账套编码 *</span><input v-model="finance.code" /></label>
          <label class="field"><span>币种</span><select v-model="finance.currency"><option>CNY</option><option>USD</option><option>HKD</option><option>EUR</option></select></label>
          <label class="field"><span>财务年度起始月</span><select v-model.number="finance.fiscal_year_start_month"><option v-for="m in 12" :key="m" :value="m">{{ m }} 月</option></select></label>
          <label class="field"><span>凭证号前缀</span><input v-model="finance.voucher_prefix" /></label>
        </div>
        <div class="card-actions"><button class="btn btn-primary" :disabled="saving" @click="createAccountSet">创建并启用账套</button></div>
      </div>
      <div class="card settings-card">
        <h2>已有账套</h2>
        <div v-for="accountSet in accountSets" :key="accountSet.id" class="account-set-row">
          <div>
            <strong>{{ accountSet.name }}</strong>
            <span class="muted">{{ accountSet.code }} · {{ accountSet.currency }} · 年度起始 {{ accountSet.fiscal_year_start_month }} 月 · 前缀 {{ accountSet.voucher_prefix }}</span>
          </div>
          <span v-if="accountSet.is_current" class="chip chip-success">当前账套</span>
          <button v-else class="btn btn-sm" @click="activateAccountSet(accountSet.id)">启用</button>
        </div>
        <div v-if="!accountSets.length" class="state">尚未创建账套</div>
      </div>
    </section>

    <Transition name="toast"><div v-if="toast" class="toast">{{ toast }}</div></Transition>
  </div>
</template>

<style scoped>
.settings-tabs { display: flex; gap: 5px; margin-bottom: 14px; }
.settings-tabs button { border: 1px solid var(--border); border-radius: var(--radius-full); background: var(--bg-surface); padding: 6px 13px; color: var(--text-secondary); font-size: 12px; }
.settings-tabs button.active { border-color: var(--accent); background: var(--accent-soft); color: var(--accent); }
.settings-card { padding: 22px; margin-bottom: 14px; }
.settings-card h2 { margin: 0 0 6px; font-size: 18px; }
.muted { color: var(--text-secondary); font-size: 12px; }
.form-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 14px; margin-top: 18px; }
.field { display: flex; flex-direction: column; gap: 6px; color: var(--text-secondary); font-size: 12px; }
.field.full { grid-column: 1 / -1; }
.field input, .field select { border: 1px solid var(--border); border-radius: var(--radius-md); background: var(--bg-surface); padding: 8px 10px; color: var(--text-primary); }
.card-actions { display: flex; gap: 8px; margin-top: 20px; }
.account-set-row { display: flex; align-items: center; justify-content: space-between; gap: 12px; border-bottom: 1px solid var(--border-subtle); padding: 12px 0; }
.account-set-row > div { display: flex; flex-direction: column; gap: 4px; }
.alert { margin-bottom: 14px; border-radius: var(--radius-md); background: var(--danger-soft); padding: 9px 12px; color: var(--danger); }
.state { padding: 32px; text-align: center; color: var(--text-tertiary); }
.toast { position: fixed; z-index: 90; bottom: 24px; left: 50%; transform: translateX(-50%); border-radius: var(--radius-full); background: var(--text-primary); padding: 8px 18px; color: var(--bg-surface); box-shadow: var(--shadow-md); }
@media (max-width: 800px) { .form-grid { grid-template-columns: 1fr; } }
</style>
