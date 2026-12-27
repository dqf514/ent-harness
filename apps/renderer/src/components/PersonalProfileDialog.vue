<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref } from 'vue'
import { api, ApiError } from '../api/client'
import Icon from './Icon.vue'
import { useSessionStore } from '../stores/session'

interface RoleItem { code: string; name: string; scope_type: string; scope_id: string | null }
interface BankAccount { id?: string | null; label: string; bank_name: string; account_name: string; account_number: string; is_primary: boolean }
interface EmergencyContact { id?: string | null; name: string; relationship: string; phone: string; is_primary: boolean }
interface Profile {
  display_name: string
  phone: string
  username: string
  email: string
  is_system_admin: boolean
  employee_linked: boolean
  roles: RoleItem[]
  bank_accounts: BankAccount[]
  emergency_contacts: EmergencyContact[]
}
type Tab = 'basic' | 'banks' | 'contacts' | 'roles'

const emit = defineEmits<{ close: []; saved: [] }>()
const session = useSessionStore()
const tab = ref<Tab>('basic'), loading = ref(true), saving = ref(false), error = ref('')
const profile = ref<Profile | null>(null)
const form = ref({ display_name: '', phone: '', bank_accounts: [] as BankAccount[], emergency_contacts: [] as EmergencyContact[] })
const scopeLabels: Record<string, string> = { global: '全局', company: '公司', department: '部门' }

function clone<T>(value: T): T { return JSON.parse(JSON.stringify(value)) }
async function load(): Promise<void> {
  loading.value = true
  error.value = ''
  try {
    profile.value = await api<Profile>('/iam/profile')
    form.value = clone({
      display_name: profile.value.display_name,
      phone: profile.value.phone,
      bank_accounts: profile.value.bank_accounts,
      emergency_contacts: profile.value.emergency_contacts,
    })
  } catch (exc) {
    error.value = exc instanceof ApiError ? exc.message : '个人资料加载失败'
  } finally { loading.value = false }
}
function addBank(): void {
  form.value.bank_accounts.push({ label: '', bank_name: '', account_name: form.value.display_name, account_number: '', is_primary: form.value.bank_accounts.length === 0 })
}
function addContact(): void {
  form.value.emergency_contacts.push({ name: '', relationship: '', phone: '', is_primary: form.value.emergency_contacts.length === 0 })
}
function setPrimary(items: Array<BankAccount | EmergencyContact>, index: number): void {
  items.forEach((item, itemIndex) => { item.is_primary = itemIndex === index })
}
async function save(): Promise<void> {
  saving.value = true
  error.value = ''
  try {
    await api<Profile>('/iam/profile', { method: 'PUT', body: JSON.stringify(form.value) })
    await session.loadMeta()
    emit('saved')
    emit('close')
  } catch (exc) {
    error.value = exc instanceof ApiError ? exc.message : '保存失败，请稍后重试'
  } finally { saving.value = false }
}
function close(): void { if (!saving.value) emit('close') }
function onKeydown(event: KeyboardEvent): void { if (event.key === 'Escape') close() }
onMounted(() => { void load(); window.addEventListener('keydown', onKeydown) })
onBeforeUnmount(() => window.removeEventListener('keydown', onKeydown))
</script>

<template>
  <Teleport to="body">
    <div class="modal-backdrop" @mousedown.self="close">
      <section class="profile-modal" role="dialog" aria-modal="true" aria-label="个人信息">
        <header class="profile-header">
          <div class="profile-identity"><span class="profile-avatar">{{ session.initials }}</span><div><h2>个人信息</h2><p>管理只属于你自己的资料与联系方式</p></div></div>
          <button class="icon-btn" title="关闭" :disabled="saving" @click="close"><Icon name="x" :size="17" /></button>
        </header>
        <div v-if="error" class="profile-error">{{ error }}</div>
        <div v-if="loading" class="profile-loading">正在读取个人资料…</div>
        <div v-else-if="profile" class="profile-layout">
          <aside class="profile-nav">
            <button :class="{ active: tab === 'basic' }" @click="tab = 'basic'"><Icon name="users" :size="16" />基本资料</button>
            <button :class="{ active: tab === 'banks' }" @click="tab = 'banks'"><Icon name="wallet" :size="16" />银行账号<span>{{ form.bank_accounts.length }}</span></button>
            <button :class="{ active: tab === 'contacts' }" @click="tab = 'contacts'"><Icon name="phone" :size="16" />紧急联系人<span>{{ form.emergency_contacts.length }}</span></button>
            <button :class="{ active: tab === 'roles' }" @click="tab = 'roles'"><Icon name="shield-check" :size="16" />系统角色<span>{{ profile.roles.length }}</span></button>
          </aside>
          <main class="profile-content">
            <section v-if="tab === 'basic'">
              <div class="section-heading"><h3>基本资料</h3><p>姓名和手机号会同步到与当前账号关联的员工档案。</p></div>
              <div class="profile-form-grid">
                <label><span>姓名</span><input v-model="form.display_name" maxlength="128" placeholder="你的姓名" /></label>
                <label><span>手机号</span><input v-model="form.phone" type="tel" maxlength="32" placeholder="用于本人联系" /></label>
                <label><span>登录账号</span><input :value="profile.username" readonly /></label>
                <label><span>登录邮箱</span><input :value="profile.email || '未设置'" readonly /></label>
              </div>
              <div class="profile-note"><Icon name="shield-check" :size="15" /><span>{{ profile.employee_linked ? '当前账号已关联员工档案，公司职位和工号仍由人事流程统一维护。' : '当前账号未关联员工档案。公司职位和工号不属于个人资料。' }}</span></div>
              <div class="profile-note"><Icon name="lock" :size="15" /><span>邮箱作为登录身份，如需变更，请由管理员按企业身份流程处理。</span></div>
            </section>

            <section v-else-if="tab === 'banks'">
              <div class="section-heading with-action"><div><h3>个人银行账号</h3><p>账号加密存储，仅本人可读取和编辑。</p></div><button class="btn btn-sm" @click="addBank"><Icon name="plus" :size="14" />添加账号</button></div>
              <div v-if="!form.bank_accounts.length" class="profile-empty"><Icon name="wallet" :size="24" /><b>还没有银行账号</b><span>可添加工资卡、报销卡等本人账户。</span><button class="btn btn-sm" @click="addBank">添加第一个账号</button></div>
              <article v-for="(item, index) in form.bank_accounts" :key="item.id || index" class="repeat-card">
                <div class="repeat-head"><b>{{ item.label || `银行账号 ${index + 1}` }}</b><label class="primary-choice"><input type="radio" name="primary-bank" :checked="item.is_primary" @change="setPrimary(form.bank_accounts, index)" />默认账号</label><button class="icon-btn danger" title="移除此账号" @click="form.bank_accounts.splice(index, 1)"><Icon name="trash" :size="14" /></button></div>
                <div class="profile-form-grid">
                  <label><span>用途标签</span><input v-model="item.label" maxlength="64" placeholder="例如：工资卡、报销卡" /></label>
                  <label><span>银行名称 *</span><input v-model="item.bank_name" maxlength="128" placeholder="开户银行" /></label>
                  <label><span>户名</span><input v-model="item.account_name" maxlength="128" placeholder="默认为本人姓名" /></label>
                  <label><span>银行账号 *</span><input v-model="item.account_number" inputmode="numeric" autocomplete="off" maxlength="40" placeholder="6–32 位数字" /></label>
                </div>
              </article>
            </section>

            <section v-else-if="tab === 'contacts'">
              <div class="section-heading with-action"><div><h3>紧急联系人</h3><p>仅在确有紧急联系需要时使用。</p></div><button class="btn btn-sm" @click="addContact"><Icon name="plus" :size="14" />添加联系人</button></div>
              <div v-if="!form.emergency_contacts.length" class="profile-empty"><Icon name="users" :size="24" /><b>还没有紧急联系人</b><span>可添加多位联系人，并设置一位默认联系人。</span><button class="btn btn-sm" @click="addContact">添加第一位联系人</button></div>
              <article v-for="(item, index) in form.emergency_contacts" :key="item.id || index" class="repeat-card">
                <div class="repeat-head"><b>{{ item.name || `联系人 ${index + 1}` }}</b><label class="primary-choice"><input type="radio" name="primary-contact" :checked="item.is_primary" @change="setPrimary(form.emergency_contacts, index)" />默认联系人</label><button class="icon-btn danger" title="移除此联系人" @click="form.emergency_contacts.splice(index, 1)"><Icon name="trash" :size="14" /></button></div>
                <div class="profile-form-grid contact-grid">
                  <label><span>姓名 *</span><input v-model="item.name" maxlength="128" placeholder="联系人姓名" /></label>
                  <label><span>关系</span><input v-model="item.relationship" maxlength="64" placeholder="例如：家人、朋友" /></label>
                  <label><span>手机号 *</span><input v-model="item.phone" type="tel" maxlength="32" placeholder="紧急联系电话" /></label>
                </div>
              </article>
            </section>

            <section v-else>
              <div class="section-heading"><h3>系统分配角色</h3><p>角色与权限由企业管理员分配，本人只能查看，不能在此修改。</p></div>
              <div v-if="profile.is_system_admin" class="role-row"><span class="role-icon"><Icon name="shield-check" :size="16" /></span><div><b>系统管理员</b><small>拥有系统管理身份，仍受仅本人数据边界约束</small></div><i>系统身份</i></div>
              <div v-for="role in profile.roles" :key="`${role.code}-${role.scope_type}-${role.scope_id || ''}`" class="role-row"><span class="role-icon"><Icon name="users" :size="16" /></span><div><b>{{ role.name }}</b><small>{{ role.code }}</small></div><i>{{ scopeLabels[role.scope_type] || role.scope_type }}</i></div>
              <div v-if="!profile.roles.length && !profile.is_system_admin" class="profile-empty">暂未分配角色，请联系企业管理员。</div>
            </section>
          </main>
        </div>
        <footer class="profile-footer"><span><Icon name="lock" :size="12" />个人敏感资料不向其他用户或 AI 工具开放</span><div><button class="btn" :disabled="saving" @click="close">取消</button><button class="btn btn-primary" :disabled="loading || saving || !form.display_name.trim()" @click="save">{{ saving ? '保存中…' : '保存修改' }}</button></div></footer>
      </section>
    </div>
  </Teleport>
</template>

<style scoped>
.profile-modal { width: min(880px, 94vw); height: min(720px, 90vh); display: flex; flex-direction: column; overflow: hidden; border: 1px solid var(--border); border-radius: var(--radius-xl); background: var(--bg-surface); box-shadow: var(--shadow-lg); }
.profile-header { display: flex; align-items: center; justify-content: space-between; padding: 18px 22px; border-bottom: 1px solid var(--border); }
.profile-identity { display: flex; align-items: center; gap: 12px; }
.profile-avatar { width: 40px; height: 40px; display: grid; place-items: center; border-radius: 50%; background: var(--accent-soft); color: var(--accent); font-size: 15px; font-weight: 700; }
.profile-header h2 { margin: 0; font-size: 18px; }
.profile-header p { margin: 4px 0 0; color: var(--text-tertiary); font-size: 11px; }
.profile-layout { flex: 1; display: grid; grid-template-columns: 190px minmax(0, 1fr); min-height: 0; }
.profile-nav { padding: 14px 10px; border-right: 1px solid var(--border-subtle); background: var(--bg-subtle); }
.profile-nav button { width: 100%; min-height: 39px; display: flex; align-items: center; gap: 9px; margin-bottom: 3px; padding: 0 11px; border: 0; border-radius: var(--radius-md); background: transparent; color: var(--text-secondary); text-align: left; font-size: 12px; }
.profile-nav button:hover { background: var(--bg-hover); }
.profile-nav button.active { background: var(--accent-soft); color: var(--accent); font-weight: 600; }
.profile-nav button > span { margin-left: auto; min-width: 20px; padding: 1px 5px; border-radius: var(--radius-full); background: var(--bg-muted); color: var(--text-tertiary); text-align: center; font-size: 10px; }
.profile-content { min-height: 0; overflow-y: auto; padding: 22px 24px 28px; }
.section-heading { margin-bottom: 20px; }
.section-heading.with-action { display: flex; align-items: flex-start; justify-content: space-between; gap: 12px; }
.section-heading h3 { margin: 0; font-size: 16px; }
.section-heading p { margin: 6px 0 0; color: var(--text-tertiary); font-size: 11px; line-height: 1.6; }
.section-heading .btn { display: inline-flex; align-items: center; gap: 5px; }
.profile-form-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 15px; }
.profile-form-grid label { display: flex; flex-direction: column; gap: 7px; color: var(--text-secondary); font-size: 11px; }
.profile-form-grid input { width: 100%; height: 39px; padding: 0 11px; border: 1px solid var(--border); border-radius: var(--radius-md); outline: 0; background: var(--bg-surface); color: var(--text-primary); }
.profile-form-grid input:focus { border-color: var(--accent); box-shadow: 0 0 0 3px var(--accent-soft); }
.profile-form-grid input[readonly] { background: var(--bg-subtle); color: var(--text-tertiary); }
.profile-note { display: flex; align-items: flex-start; gap: 8px; margin-top: 16px; padding: 11px 12px; border-radius: var(--radius-md); background: var(--bg-subtle); color: var(--text-tertiary); font-size: 11px; line-height: 1.7; }
.profile-note svg { flex: none; margin-top: 1px; color: var(--accent); }
.repeat-card { margin-bottom: 12px; padding: 14px; border: 1px solid var(--border); border-radius: var(--radius-lg); background: var(--bg-surface); }
.repeat-head { display: flex; align-items: center; gap: 12px; margin-bottom: 14px; }
.repeat-head > b { flex: 1; font-size: 12px; }
.primary-choice { display: flex; align-items: center; gap: 5px; color: var(--text-tertiary); font-size: 10px; }
.primary-choice input { accent-color: var(--accent); }
.danger { color: var(--danger); }
.contact-grid { grid-template-columns: 1fr 1fr 1.25fr; }
.profile-empty { min-height: 210px; display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 9px; border: 1px dashed var(--border-strong); border-radius: var(--radius-lg); color: var(--text-tertiary); text-align: center; font-size: 11px; }
.profile-empty b { color: var(--text-secondary); font-size: 13px; }
.profile-empty .btn { margin-top: 5px; }
.role-row { display: flex; align-items: center; gap: 12px; padding: 14px 4px; border-bottom: 1px solid var(--border-subtle); }
.role-icon { width: 34px; height: 34px; display: grid; place-items: center; border-radius: var(--radius-md); background: var(--accent-soft); color: var(--accent); }
.role-row > div { flex: 1; display: flex; flex-direction: column; gap: 4px; }
.role-row b { font-size: 12px; }
.role-row small { color: var(--text-tertiary); font-size: 10px; }
.role-row > i { padding: 3px 8px; border-radius: var(--radius-full); background: var(--bg-subtle); color: var(--text-tertiary); font-size: 10px; font-style: normal; }
.profile-footer { display: flex; align-items: center; justify-content: space-between; gap: 15px; padding: 13px 22px; border-top: 1px solid var(--border); }
.profile-footer > span { display: flex; align-items: center; gap: 5px; color: var(--text-tertiary); font-size: 10px; }
.profile-footer > div { display: flex; gap: 8px; }
.profile-error { margin: 12px 22px 0; padding: 9px 11px; border-radius: var(--radius-md); background: var(--danger-soft); color: var(--danger); font-size: 11px; }
.profile-loading { flex: 1; display: grid; place-items: center; color: var(--text-tertiary); font-size: 12px; }
@media (max-width: 760px) { .profile-layout { grid-template-columns: 140px minmax(0, 1fr); }.profile-content { padding: 18px; }.profile-form-grid,.contact-grid { grid-template-columns: 1fr; }.profile-footer > span { display: none; }.profile-footer { justify-content: flex-end; } }
</style>
