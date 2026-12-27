<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'

import { api, ApiError, type SetupStatus } from '../api/client'
import Icon from '../components/Icon.vue'
import { useSessionStore } from '../stores/session'
import { setTimeZone, TIME_ZONES } from '../utils/datetime'

interface DepartmentForm { name: string }
interface UserForm { username: string; display_name: string; email: string; password: string; send_invite: boolean }

const router = useRouter()
const session = useSessionStore()
const step = ref(1)
const status = ref<SetupStatus | null>(null)
const loading = ref(false)
const saving = ref(false)
const error = ref('')
const message = ref('')
const company = ref({ name: '', code: '', app_name: 'WorkSpace', public_base_url: '', display_name: '', email: '', new_password: '', timezone: 'Asia/Shanghai' })
const smtp = ref({ host: '', port: 587, security: 'starttls', username: '', password: '', from_email: '', from_name: '' })
const testRecipient = ref('')
const departments = ref<DepartmentForm[]>([{ name: '总部' }])
const users = ref<UserForm[]>([])
const finance = ref({ name: '默认账套', code: 'DEFAULT', currency: 'CNY', fiscal_year_start_month: 1, voucher_prefix: '记' })

const steps = [
  { id: 1, title: '企业信息', desc: '名称、品牌与可用域名' },
  { id: 2, title: '系统邮箱', desc: '通知与邀请邮件' },
  { id: 3, title: '组织与成员', desc: '部门、账号与角色' },
  { id: 4, title: '财务账套', desc: '币种、年度与凭证规则' },
  { id: 5, title: '完成检查', desc: '确认并进入工作台' },
]
const canContinue = computed(() => status.value?.is_admin !== false)
const summary = computed(() => status.value)
const appName = computed(() => company.value.app_name || 'WorkSpace')

function fieldError(exc: unknown): void {
  error.value = exc instanceof ApiError ? exc.message : '操作失败，请稍后重试'
}

async function load(): Promise<void> {
  loading.value = true
  error.value = ''
  try {
    const result = await api<SetupStatus>('/platform/setup/status')
    status.value = result
    company.value.name = result.company.name
    company.value.code = result.company.code
    company.value.app_name = result.company.app_name
    company.value.public_base_url = result.company.public_base_url
    company.value.timezone = result.company.timezone || 'Asia/Shanghai'
    company.value.display_name = session.actor?.display_name || ''
    testRecipient.value = session.actor?.username || ''
    if (result.account_set) {
      finance.value.name = result.account_set.name
      finance.value.code = result.account_set.code
      finance.value.currency = result.account_set.currency
      finance.value.voucher_prefix = result.account_set.voucher_prefix
    }
    const smtpResult: Record<string, any> = await api<Record<string, any>>('/platform/settings/smtp').catch(() => ({}))
    smtp.value.host = smtpResult.host || ''
    smtp.value.port = smtpResult.port || 587
    smtp.value.security = smtpResult.security || 'starttls'
    smtp.value.username = smtpResult.username || ''
    smtp.value.from_email = smtpResult.from_email || ''
    smtp.value.from_name = smtpResult.from_name || company.value.app_name
  } catch (exc) {
    fieldError(exc)
  } finally {
    loading.value = false
  }
}

async function saveCompany(): Promise<void> {
  if (!company.value.name.trim()) {
    error.value = '请填写企业名称'
    return
  }
  if (!/^https?:\/\/[^/]+/.test(company.value.public_base_url)) {
    error.value = '请填写完整可用域名，例如 https://ent.example.com'
    return
  }
  saving.value = true
  error.value = ''
  try {
    const result = await api<{ status: SetupStatus }>('/platform/setup/company', {
      method: 'POST', body: JSON.stringify(company.value),
    })
    status.value = result.status
    setTimeZone(company.value.timezone)
    message.value = '企业信息已保存'
    step.value = 2
  } catch (exc) {
    fieldError(exc)
  } finally {
    saving.value = false
  }
}

async function saveSmtp(test = false): Promise<void> {
  saving.value = true
  error.value = ''
  message.value = ''
  try {
    await api('/platform/settings/smtp', { method: 'PUT', body: JSON.stringify(smtp.value) })
    const result = await api<SetupStatus>('/platform/setup/status')
    status.value = result
    if (test) {
      const testResult = await api<{ message: string }>('/platform/settings/smtp/test', {
        method: 'POST', body: JSON.stringify({ recipient: testRecipient.value }),
      })
      message.value = testResult.message
    } else {
      message.value = 'SMTP 配置已保存'
    }
  } catch (exc) {
    fieldError(exc)
  } finally {
    saving.value = false
  }
}

async function nextSmtp(): Promise<void> {
  if (smtp.value.host.trim()) {
    await saveSmtp(false)
    if (error.value) return
  }
  step.value = 3
}

async function saveOrganization(): Promise<void> {
  if (!departments.value.some((item) => item.name.trim())) {
    error.value = '至少保留一个部门'
    return
  }
  saving.value = true
  error.value = ''
  try {
    const result = await api<{ status: SetupStatus; invited: string[]; invite_skipped: string[] }>(
      '/platform/setup/organization',
      {
        method: 'POST',
        body: JSON.stringify({
          departments: departments.value.filter((item) => item.name.trim()),
          users: users.value.filter((item) => item.username.trim()),
        }),
      },
    )
    status.value = result.status
    message.value = `组织已保存；邀请成功 ${result.invited.length} 人${result.invite_skipped.length ? `，未发送 ${result.invite_skipped.length} 人` : ''}`
    step.value = 4
  } catch (exc) {
    fieldError(exc)
  } finally {
    saving.value = false
  }
}

async function saveFinance(): Promise<void> {
  saving.value = true
  error.value = ''
  try {
    const result = await api<{ status: SetupStatus }>('/platform/setup/finance', {
      method: 'POST', body: JSON.stringify(finance.value),
    })
    status.value = result.status
    message.value = '账套已启用，默认会计科目已初始化'
    step.value = 5
  } catch (exc) {
    fieldError(exc)
  } finally {
    saving.value = false
  }
}

async function complete(): Promise<void> {
  saving.value = true
  error.value = ''
  try {
    status.value = await api<SetupStatus>('/platform/setup/complete', { method: 'POST' })
    await session.loadMeta()
    message.value = '初始化完成，正在进入工作台…'
    window.setTimeout(() => router.replace('/'), 500)
  } catch (exc) {
    fieldError(exc)
  } finally {
    saving.value = false
  }
}

function addDepartment(): void {
  departments.value.push({ name: '' })
}

function addUser(): void {
  users.value.push({ username: '', display_name: '', email: '', password: '', send_invite: false })
}

function removeAt<T>(items: T[], index: number): void {
  items.splice(index, 1)
}

onMounted(load)
</script>

<template>
  <div class="setup-page">
    <header class="setup-header">
      <div class="setup-brand"><span class="brand-mark">{{ appName.slice(0, 1) }}</span><strong>{{ appName }}</strong></div>
      <span class="setup-caption">企业初始化向导</span>
    </header>

    <div v-if="loading" class="setup-loading">正在读取企业配置…</div>

    <template v-else-if="status">
      <div v-if="status.setup_completed" class="setup-completed card">
        <Icon name="check-circle" :size="36" />
        <h1>企业初始化已完成</h1>
        <p>{{ status.company.name }} 已配置完成，可以开始工作。</p>
        <button class="btn btn-primary" @click="router.replace('/')">进入工作台</button>
      </div>

      <div v-else-if="!canContinue" class="setup-completed card">
        <Icon name="lock" :size="34" />
        <h1>需要管理员完成初始化</h1>
        <p>当前账号不是系统管理员，请联系管理员完成企业、邮箱、组织和账套配置。</p>
      </div>

      <div v-else class="setup-layout">
        <aside class="setup-steps">
          <div
            v-for="item in steps"
            :key="item.id"
            class="setup-step"
            :class="{ active: step === item.id, done: step > item.id }"
            @click="item.id < step && (step = item.id)"
          >
            <span class="step-number">{{ step > item.id ? '✓' : item.id }}</span>
            <span><strong>{{ item.title }}</strong><small>{{ item.desc }}</small></span>
          </div>
          <div class="setup-note">初始化只创建配置与基础数据，不会清除已有业务数据。</div>
        </aside>

        <main class="setup-main card">
          <div class="setup-progress"><span :style="{ width: `${step * 20}%` }" /></div>

          <section v-if="step === 1" class="setup-section">
            <h1>先完善企业信息</h1>
            <p class="section-desc">域名会用于系统访问地址和后续通知邮件中的链接。</p>
            <div class="form-grid">
              <label class="field"><span>企业名称 *</span><input v-model="company.name" placeholder="例如：远山科技有限公司" /></label>
              <label class="field"><span>企业编码</span><input v-model="company.code" placeholder="例如：YS" /></label>
              <label class="field"><span>系统名称</span><input v-model="company.app_name" placeholder="例如：远山协同" /></label>
              <label class="field"><span>企业时区</span><select v-model="company.timezone"><option v-for="zone in TIME_ZONES" :key="zone.value" :value="zone.value">{{ zone.label }}</option></select></label>
              <label class="field full"><span>可用域名 *</span><input v-model="company.public_base_url" placeholder="https://ent.example.com" /></label>
              <label class="field"><span>管理员显示名</span><input v-model="company.display_name" /></label>
              <label class="field"><span>管理员邮箱</span><input v-model="company.email" type="email" placeholder="owner@example.com" /></label>
              <label class="field full"><span>修改管理员密码（可选，至少 8 位）</span><input v-model="company.new_password" type="password" autocomplete="new-password" /></label>
            </div>
          </section>

          <section v-else-if="step === 2" class="setup-section">
            <h1>配置系统邮箱</h1>
            <p class="section-desc">用于发送邀请、审批提醒和验证码。可以暂时跳过，之后再到管理端配置。</p>
            <div class="form-grid">
              <label class="field"><span>SMTP 服务器</span><input v-model="smtp.host" placeholder="smtp.example.com" /></label>
              <label class="field"><span>端口</span><input v-model.number="smtp.port" type="number" /></label>
              <label class="field"><span>加密方式</span><select v-model="smtp.security"><option value="starttls">STARTTLS</option><option value="ssl">SSL / TLS</option><option value="none">不加密</option></select></label>
              <label class="field"><span>SMTP 用户名</span><input v-model="smtp.username" autocomplete="off" /></label>
              <label class="field"><span>SMTP 密码</span><input v-model="smtp.password" type="password" autocomplete="new-password" placeholder="留空则保留已保存密码" /></label>
              <label class="field"><span>发件邮箱</span><input v-model="smtp.from_email" type="email" placeholder="notify@example.com" /></label>
              <label class="field full"><span>发件人名称</span><input v-model="smtp.from_name" /></label>
              <label class="field full"><span>测试邮件收件人</span><input v-model="testRecipient" type="email" placeholder="owner@example.com" /></label>
            </div>
            <button class="btn btn-sm" :disabled="saving || !smtp.host" @click="saveSmtp(true)">保存并发送测试邮件</button>
          </section>

          <section v-else-if="step === 3" class="setup-section">
            <h1>创建部门与成员</h1>
            <p class="section-desc">首个部门作为新成员的主部门；成员默认获得 member 角色。</p>
            <div class="subsection-head"><h3>部门</h3><button class="btn btn-sm" @click="addDepartment">+ 添加部门</button></div>
            <div v-for="(dept, index) in departments" :key="index" class="inline-row">
              <input v-model="dept.name" placeholder="例如：总部 / 研发中心" />
              <button class="icon-btn" :disabled="departments.length <= 1" @click="removeAt(departments, index)"><Icon name="x" :size="14" /></button>
            </div>
            <div class="subsection-head"><h3>初始成员</h3><button class="btn btn-sm" @click="addUser">+ 添加成员</button></div>
            <div v-for="(user, index) in users" :key="index" class="user-card">
              <div class="form-grid">
                <label class="field"><span>用户名 *</span><input v-model="user.username" placeholder="例如：zhangsan" /></label>
                <label class="field"><span>显示名</span><input v-model="user.display_name" placeholder="例如：张三" /></label>
                <label class="field"><span>邮箱</span><input v-model="user.email" type="email" /></label>
                <label class="field"><span>初始密码（留空自动生成）</span><input v-model="user.password" type="password" autocomplete="new-password" /></label>
              </div>
              <div class="user-card-foot">
                <label class="check"><input v-model="user.send_invite" type="checkbox" />通过系统邮箱发送邀请</label>
                <button class="btn btn-ghost btn-sm" @click="removeAt(users, index)">移除</button>
              </div>
            </div>
            <div v-if="!users.length" class="muted">可以暂不添加成员，初始化后再到用户管理中创建。</div>
          </section>

          <section v-else-if="step === 4" class="setup-section">
            <h1>初始化财务账套</h1>
            <p class="section-desc">创建账套并自动初始化默认会计科目，后续凭证会归属到当前账套。</p>
            <div class="form-grid">
              <label class="field"><span>账套名称 *</span><input v-model="finance.name" /></label>
              <label class="field"><span>账套编码 *</span><input v-model="finance.code" placeholder="DEFAULT" /></label>
              <label class="field"><span>记账币种</span><select v-model="finance.currency"><option>CNY</option><option>USD</option><option>HKD</option><option>EUR</option></select></label>
              <label class="field"><span>财务年度起始月</span><select v-model.number="finance.fiscal_year_start_month"><option v-for="month in 12" :key="month" :value="month">{{ month }} 月</option></select></label>
              <label class="field"><span>凭证号前缀</span><input v-model="finance.voucher_prefix" placeholder="记" /></label>
            </div>
          </section>

          <section v-else class="setup-section">
            <h1>确认并完成初始化</h1>
            <p class="section-desc">完成后即可进入工作台，所有设置后续仍可继续调整。</p>
            <div class="check-list">
              <div :class="{ ok: summary?.steps.company }"><Icon :name="summary?.steps.company ? 'check-circle' : 'x'" :size="17" />企业信息与可用域名</div>
              <div :class="{ ok: summary?.steps.smtp }"><Icon :name="summary?.steps.smtp ? 'check-circle' : 'x'" :size="17" />系统邮箱{{ summary?.steps.smtp ? '已配置' : '（可稍后配置）' }}</div>
              <div :class="{ ok: summary?.steps.organization }"><Icon :name="summary?.steps.organization ? 'check-circle' : 'x'" :size="17" />部门与成员（{{ summary?.department_count }} 个部门 / {{ summary?.user_count }} 个用户）</div>
              <div :class="{ ok: summary?.steps.finance }"><Icon :name="summary?.steps.finance ? 'check-circle' : 'x'" :size="17" />财务账套{{ summary?.account_set ? `：${summary.account_set.name}` : '' }}</div>
            </div>
          </section>

          <div v-if="message" class="setup-message">{{ message }}</div>
          <div v-if="error" class="setup-error">{{ error }}</div>

          <footer class="setup-actions">
            <button v-if="step > 1" class="btn" :disabled="saving" @click="step -= 1">上一步</button>
            <div class="action-spacer" />
            <button v-if="step === 1" class="btn btn-primary" :disabled="saving" @click="saveCompany">保存并继续</button>
            <template v-else-if="step === 2">
              <button class="btn" :disabled="saving" @click="step = 3">跳过，稍后配置</button>
              <button class="btn btn-primary" :disabled="saving" @click="nextSmtp">保存并继续</button>
            </template>
            <button v-else-if="step === 3" class="btn btn-primary" :disabled="saving" @click="saveOrganization">保存并继续</button>
            <button v-else-if="step === 4" class="btn btn-primary" :disabled="saving" @click="saveFinance">创建账套并继续</button>
            <button v-else class="btn btn-primary" :disabled="saving" @click="complete">完成初始化，进入工作台</button>
          </footer>
        </main>
      </div>
    </template>
  </div>
</template>

<style scoped>
.setup-page { min-height: 100vh; overflow-y: auto; background: var(--bg-canvas); padding: 0 32px 40px; }
.setup-header { display: flex; align-items: center; gap: 16px; height: 72px; }
.setup-brand { display: flex; align-items: center; gap: 10px; font-size: 17px; }
.brand-mark { display: grid; place-items: center; width: 32px; height: 32px; border-radius: 9px; background: var(--accent); color: white; font-weight: 700; }
.setup-caption { color: var(--text-secondary); font-size: 13px; }
.setup-loading { padding: 100px 0; text-align: center; color: var(--text-secondary); }
.setup-completed { max-width: 560px; margin: 12vh auto 0; padding: 48px; text-align: center; }
.setup-completed svg { color: var(--accent); }
.setup-completed h1 { margin: 18px 0 8px; font-size: 24px; }
.setup-completed p { margin-bottom: 24px; color: var(--text-secondary); }
.setup-layout { display: grid; grid-template-columns: 240px minmax(0, 780px); gap: 32px; max-width: 1080px; margin: 16px auto 0; }
.setup-steps { padding-top: 8px; }
.setup-step { display: flex; align-items: flex-start; gap: 12px; margin-bottom: 20px; color: var(--text-secondary); cursor: default; }
.step-number { display: grid; place-items: center; width: 26px; height: 26px; flex: none; border: 1px solid var(--border-strong); border-radius: 50%; font-size: 12px; }
.setup-step strong { display: block; color: var(--text-primary); font-size: 14px; }
.setup-step small { display: block; margin-top: 3px; color: var(--text-tertiary); font-size: 11px; }
.setup-step.active .step-number { border-color: var(--accent); background: var(--accent); color: white; }
.setup-step.done .step-number { border-color: var(--success); background: var(--success-soft); color: var(--success); }
.setup-note { margin-top: 36px; border-top: 1px solid var(--border-subtle); padding-top: 18px; color: var(--text-tertiary); font-size: 11px; line-height: 1.7; }
.setup-main { position: relative; overflow: hidden; }
.setup-progress { height: 3px; background: var(--accent-soft); }
.setup-progress span { display: block; height: 100%; background: var(--accent); transition: width 180ms ease; }
.setup-section { padding: 28px 32px 10px; }
.setup-section h1 { margin: 0; font-size: 24px; letter-spacing: -0.02em; }
.section-desc { margin: 8px 0 24px; color: var(--text-secondary); font-size: 13px; }
.form-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 14px; }
.field { display: flex; flex-direction: column; gap: 6px; color: var(--text-secondary); font-size: 12px; }
.field.full { grid-column: 1 / -1; }
.field input, .field select, .inline-row input { width: 100%; border: 1px solid var(--border); border-radius: var(--radius-md); background: var(--bg-surface); padding: 9px 11px; color: var(--text-primary); font-size: 13px; outline: none; }
.field input:focus, .field select:focus, .inline-row input:focus { border-color: var(--accent); box-shadow: 0 0 0 3px var(--accent-soft); }
.subsection-head { display: flex; align-items: center; justify-content: space-between; margin: 18px 0 10px; }
.subsection-head h3 { margin: 0; font-size: 14px; }
.inline-row { display: flex; gap: 8px; margin-bottom: 8px; }
.inline-row input { flex: 1; }
.user-card { margin-bottom: 12px; border: 1px solid var(--border-subtle); border-radius: var(--radius-lg); background: var(--bg-subtle); padding: 14px; }
.user-card-foot { display: flex; align-items: center; justify-content: space-between; margin-top: 12px; }
.check { display: inline-flex; align-items: center; gap: 6px; color: var(--text-secondary); font-size: 12px; }
.muted { padding: 12px 0; color: var(--text-tertiary); font-size: 12px; }
.check-list { display: flex; flex-direction: column; gap: 12px; }
.check-list > div { display: flex; align-items: center; gap: 9px; border: 1px solid var(--border-subtle); border-radius: var(--radius-md); padding: 13px 14px; color: var(--text-secondary); }
.check-list > div.ok { border-color: var(--success); background: var(--success-soft); color: var(--success); }
.setup-message { margin: 12px 32px 0; border-radius: var(--radius-md); background: var(--success-soft); padding: 10px 12px; color: var(--success); font-size: 12px; }
.setup-error { margin: 12px 32px 0; border-radius: var(--radius-md); background: var(--danger-soft); padding: 10px 12px; color: var(--danger); font-size: 12px; }
.setup-actions { display: flex; align-items: center; gap: 10px; margin-top: 24px; border-top: 1px solid var(--border-subtle); padding: 18px 32px; }
.action-spacer { flex: 1; }
@media (max-width: 900px) { .setup-page { padding: 0 16px 28px; } .setup-layout { grid-template-columns: 1fr; } .setup-steps { display: none; } .form-grid { grid-template-columns: 1fr; } .setup-section { padding: 24px 20px 8px; } }
</style>
