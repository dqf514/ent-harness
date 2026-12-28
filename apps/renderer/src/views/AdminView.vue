<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'

import { api, ApiError } from '../api/client'
import Icon from '../components/Icon.vue'
import AuditPanel from '../components/AuditPanel.vue'
import OrgPanel from '../components/OrgPanel.vue'
import RoleManagerPanel from '../components/RoleManagerPanel.vue'
import SystemSettingsPanel from '../components/SystemSettingsPanel.vue'
import UserTagsPanel from '../components/UserTagsPanel.vue'
import { useSessionStore } from '../stores/session'
import { copyText } from '../utils/contextMenu'

interface RoleItem {
  id: string
  code: string
  name: string
  description: string
  levels: Record<string, string>
  is_system: boolean
  is_active?: boolean
  member_count?: number
  reference_count?: number
}

interface Assignment {
  id: string
  role_code: string
  role_name: string
  scope_type: string
  scope_id: string | null
}

interface UserItem {
  id: string
  username: string
  display_name: string
  email: string | null
  job_title: string | null
  is_active: boolean
  is_system_admin: boolean
  must_change_password: boolean
  roles: Assignment[]
}

type Tab = 'roles' | 'matrix' | 'users' | 'tags' | 'org' | 'audit' | 'tokens' | 'settings'

interface PersonalToken {
  id: string
  name: string
  prefix: string
  expires_at: string | null
  last_used_at: string | null
  revoked: boolean
  created_at: string | null
}

const session = useSessionStore()
const tabs: { id: Tab; label: string }[] = [
  { id: 'roles', label: '角色管理' },
  { id: 'matrix', label: '权限矩阵对比' },
  { id: 'users', label: '用户' },
  { id: 'tags', label: '人员标签' },
  { id: 'org', label: '组织架构' },
  { id: 'audit', label: '审计日志' },
  { id: 'settings', label: '系统设置' },
  { id: 'tokens', label: '个人令牌' },
]
const tab = ref<Tab>('roles')
const forbidden = ref(false)
const error = ref('')
const toast = ref('')
const loading = ref(false)

const roles = ref<RoleItem[]>([])
const users = ref<UserItem[]>([])
const drafts = ref<Record<string, Record<string, string>>>({})
const assignChoice = ref<Record<string, string>>({})

const showCreateUser = ref(false)
const userForm = ref({ username: '', display_name: '', email: '', password: '', is_system_admin: false })
const saving = ref(false)
const resetTarget = ref<UserItem | null>(null)
const resetMode = ref<'generate' | 'manual'>('generate')
const resetPassword = ref(''), resetConfirmation = ref(''), resetResult = ref(''), resetSaving = ref(false)

const tokens = ref<PersonalToken[]>([])
const tokenName = ref('')
const newToken = ref('')

const levels = [
  { value: 'none', label: '无' },
  { value: 'read', label: '读' },
  { value: 'edit', label: '编辑' },
  { value: 'owner', label: '拥有' },
]

const domainLabels: Record<string, string> = {
  iam: '账号与权限',
  platform: '平台',
  crm: '客户关系',
  kb: '知识库',
  ai: 'AI 治理',
  agent: 'AI 助手',
  workflow: '流程',
  finance: '财务',
  inventory: '物料',
  people: '人事',
  sales: '销售经营',
  reports: '经营报告',
  meeting: '会议',
  data: '数据表',
}

const permissions = computed(() => session.meta?.permissions ?? [])
const groupedPermissions = computed(() => {
  const groups = new Map<string, typeof permissions.value>()
  for (const perm of permissions.value) {
    const list = groups.get(perm.domain) ?? []
    list.push(perm)
    groups.set(perm.domain, list)
  }
  return Array.from(groups.entries()).map(([domain, items]) => ({
    domain,
    label: domainLabels[domain] || domain,
    items,
  }))
})

function notify(message: string): void {
  toast.value = message
  window.setTimeout(() => (toast.value = ''), 2200)
}

function initDrafts(): void {
  const next: Record<string, Record<string, string>> = {}
  for (const role of roles.value) {
    const map: Record<string, string> = {}
    for (const perm of permissions.value) map[perm.key] = role.levels?.[perm.key] || 'none'
    next[role.id] = map
  }
  drafts.value = next
}

function isDirty(role: RoleItem): boolean {
  const draft = drafts.value[role.id] || {}
  // 只比较权限目录中的 key；角色上不在目录里的历史 key 在保存时原样保留
  for (const perm of permissions.value) {
    if ((draft[perm.key] || 'none') !== (role.levels?.[perm.key] || 'none')) return true
  }
  return false
}

const dirtyRoles = computed(() => roles.value.filter((r) => isDirty(r)))

async function saveMatrix(): Promise<void> {
  if (saving.value || !dirtyRoles.value.length) return
  saving.value = true
  try {
    for (const role of dirtyRoles.value) {
      const draft = drafts.value[role.id] || {}
      const clean: Record<string, string> = {}
      const catalogKeys = new Set(permissions.value.map((p) => p.key))
      for (const [key, value] of Object.entries(role.levels || {})) {
        if (!catalogKeys.has(key) && value && value !== 'none') clean[key] = value
      }
      for (const [key, value] of Object.entries(draft)) {
        if (value && value !== 'none') clean[key] = value
      }
      await api(`/iam/roles/${role.id}`, {
        method: 'PUT',
        body: JSON.stringify({ name: role.name, description: role.description, levels: clean }),
      })
    }
    notify('权限矩阵已保存，立即生效')
    await loadRoles()
  } catch (exc) {
    error.value = exc instanceof ApiError ? exc.message : '保存失败'
  } finally {
    saving.value = false
  }
}

async function loadRoles(): Promise<void> {
  roles.value = (await api<{ items: RoleItem[] }>('/iam/roles')).items
  initDrafts()
}

async function loadUsers(): Promise<void> {
  users.value = (await api<{ items: UserItem[] }>('/iam/users')).items
  const next: Record<string, string> = {}
  for (const user of users.value) {
    const taken = new Set(user.roles.map((r) => r.role_code))
    const option = roles.value.find((r) => !taken.has(r.code))
    next[user.id] = option?.code || ''
  }
  assignChoice.value = next
}

async function loadTokens(): Promise<void> {
  try {
    tokens.value = (await api<{ items: PersonalToken[] }>('/iam/tokens')).items
  } catch {
    tokens.value = []
  }
}

async function createToken(): Promise<void> {
  try {
    const res = await api<{ token: string }>('/iam/tokens', {
      method: 'POST',
      body: JSON.stringify({ name: tokenName.value || '个人令牌', expires_days: 90 }),
    })
    newToken.value = res.token
    tokenName.value = ''
    notify('令牌已创建，请立即保存（只显示一次）')
    await loadTokens()
  } catch (exc) {
    error.value = exc instanceof ApiError ? exc.message : '创建失败'
  }
}

async function revokeToken(id: string): Promise<void> {
  try {
    await api(`/iam/tokens/${id}`, { method: 'DELETE' })
    notify('令牌已吊销')
    await loadTokens()
  } catch (exc) {
    error.value = exc instanceof ApiError ? exc.message : '吊销失败'
  }
}

async function loadAll(): Promise<void> {
  loading.value = true
  error.value = ''
  forbidden.value = false
  try {
    await loadRoles()
    await loadUsers()
    await loadTokens()
  } catch (exc) {
    if (exc instanceof ApiError && exc.status === 403) forbidden.value = true
    else error.value = exc instanceof ApiError ? exc.message : '加载失败'
  } finally {
    loading.value = false
  }
}

async function assignRole(user: UserItem): Promise<void> {
  const code = assignChoice.value[user.id]
  if (!code) return
  try {
    await api(`/iam/users/${user.id}/roles`, {
      method: 'POST',
      body: JSON.stringify({ role_code: code, scope_type: 'global' }),
    })
    notify('角色已分配')
    await loadUsers()
  } catch (exc) {
    error.value = exc instanceof ApiError ? exc.message : '分配失败'
  }
}

async function removeRole(user: UserItem, assignment: Assignment): Promise<void> {
  try {
    await api(`/iam/users/${user.id}/roles/${assignment.id}`, { method: 'DELETE' })
    notify('已移除角色')
    await loadUsers()
  } catch (exc) {
    error.value = exc instanceof ApiError ? exc.message : '移除失败'
  }
}

async function createUser(): Promise<void> {
  if (!userForm.value.username.trim() || userForm.value.password.length < 8 || saving.value) return
  saving.value = true
  try {
    await api('/iam/users', { method: 'POST', body: JSON.stringify(userForm.value) })
    showCreateUser.value = false
    userForm.value = { username: '', display_name: '', email: '', password: '', is_system_admin: false }
    notify('用户已创建')
    await loadUsers()
  } catch (exc) {
    error.value = exc instanceof ApiError ? exc.message : '创建失败'
  } finally {
    saving.value = false
  }
}

function openReset(user: UserItem): void {
  resetTarget.value = user
  resetMode.value = 'generate'
  resetPassword.value = ''
  resetConfirmation.value = ''
  resetResult.value = ''
  error.value = ''
}
function closeReset(): void {
  resetTarget.value = null
  resetResult.value = ''
  resetPassword.value = ''
  resetConfirmation.value = ''
}
async function resetUserPassword(): Promise<void> {
  if (!resetTarget.value || resetSaving.value) return
  if (resetMode.value === 'manual') {
    if (resetPassword.value.length < 8 || !/[A-Za-z]/.test(resetPassword.value) || !/\d/.test(resetPassword.value)) {
      error.value = '临时密码需至少 8 位，并同时包含字母和数字'
      return
    }
    if (resetPassword.value !== resetConfirmation.value) {
      error.value = '两次输入的临时密码不一致'
      return
    }
  }
  resetSaving.value = true
  error.value = ''
  try {
    const result = await api<{ generated: boolean; temporary_password: string | null }>(`/iam/users/${resetTarget.value.id}/password-reset`, {
      method: 'POST',
      body: JSON.stringify(resetMode.value === 'generate' ? {} : { new_password: resetPassword.value }),
    })
    resetResult.value = result.temporary_password || ''
    if (!result.generated) {
      notify('临时密码已设置，用户下次登录需修改')
      closeReset()
    }
    await loadUsers()
  } catch (exc) {
    error.value = exc instanceof ApiError ? exc.message : '重置密码失败'
  } finally {
    resetSaving.value = false
  }
}
async function copyResetPassword(): Promise<void> {
  await copyText(resetResult.value)
  notify('临时密码已复制')
}

function scopeLabel(scope: string): string {
  return scope === 'global' ? '全局' : scope === 'company' ? '公司' : scope === 'department' ? '部门' : scope
}

onMounted(loadAll)
</script>

<template>
  <div class="page">
    <div class="page-head">
      <div>
        <h1 class="page-title">管理</h1>
        <p class="page-subtitle">账号、组织与角色权限矩阵——全平台唯一的授权来源</p>
      </div>
      <div class="head-actions">
        <button v-if="tab === 'users'" class="btn btn-primary" @click="showCreateUser = true">
          <Icon name="users" :size="15" />
          新建用户
        </button>
        <template v-if="tab === 'matrix'">
          <button class="btn" @click="tab = 'roles'">管理自定义角色</button>
          <span v-if="dirtyRoles.length" class="chip chip-warning">{{ dirtyRoles.length }} 个角色有改动</span>
          <button class="btn btn-primary" :disabled="!dirtyRoles.length || saving" @click="saveMatrix">
            {{ saving ? '保存中…' : '保存修改' }}
          </button>
        </template>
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
        <div class="notice-title">当前角色无权访问管理</div>
        <div class="notice-sub">需要 iam.users / iam.roles / iam.org 权限，请联系系统管理员授权。</div>
      </div>
    </div>

    <template v-else>
      <div v-if="error" class="alert">{{ error }}</div>

      <!-- 角色管理（自定义增删改、成员分配） -->
      <RoleManagerPanel v-if="tab === 'roles'" @changed="loadRoles(); loadUsers()" />

      <!-- 权限矩阵 -->
      <div v-if="tab === 'matrix'" class="card matrix-card">
        <div v-if="loading" class="state">加载中…</div>
        <template v-else>
          <div class="matrix-wrap">
            <table class="matrix">
              <thead>
                <tr>
                  <th class="perm-col">权限</th>
                  <th v-for="role in roles" :key="role.id" class="role-col">
                    <div class="role-name">{{ role.name }}<span v-if="role.is_active === false" class="role-inactive-tag">（停用）</span></div>
                    <div class="role-code">{{ role.code }}</div>
                  </th>
                </tr>
              </thead>
              <tbody>
                <template v-for="group in groupedPermissions" :key="group.domain">
                  <tr class="group-row">
                    <td :colspan="roles.length + 1">{{ group.label }}</td>
                  </tr>
                  <tr v-for="perm in group.items" :key="perm.key">
                    <td class="perm-col">
                      <div class="perm-title">{{ perm.title }}</div>
                      <div class="perm-key">{{ perm.key }}</div>
                    </td>
                    <td v-for="role in roles" :key="role.id" class="cell">
                      <select
                        v-if="role.code !== 'system_admin'"
                        v-model="drafts[role.id][perm.key]"
                        class="level-select"
                        :class="drafts[role.id][perm.key]"
                      >
                        <option v-for="lv in levels" :key="lv.value" :value="lv.value">{{ lv.label }}</option>
                      </select>
                      <span v-else class="chip chip-success">全部</span>
                    </td>
                  </tr>
                </template>
              </tbody>
            </table>
          </div>
          <div class="matrix-foot">
            系统管理员（system_admin）拥有全部权限，不可编辑。权限级别：无 &lt; 读 &lt; 编辑 &lt; 拥有。
          </div>
        </template>
      </div>

      <!-- 用户 -->
      <div v-if="tab === 'users'" class="card">
        <div v-if="loading" class="state">加载中…</div>
        <div v-else-if="!users.length" class="state">还没有用户</div>
        <div v-for="user in users" :key="user.id" class="user-row">
          <div class="user-main">
            <span class="avatar">{{ (user.display_name || user.username).slice(0, 1) }}</span>
            <div>
              <div class="user-title">
                {{ user.display_name || user.username }}
                <span class="faint">@{{ user.username }}</span>
                <span v-if="user.is_system_admin" class="chip chip-accent">系统管理员</span>
                <span v-if="!user.is_active" class="chip chip-neutral">已停用</span>
                <span v-if="user.must_change_password" class="chip chip-warning">首次登录需改密</span>
              </div>
              <div class="user-sub">{{ user.email || '未填写邮箱' }}</div>
            </div>
          </div>
          <div class="user-roles">
            <span v-for="a in user.roles" :key="a.id" class="chip chip-neutral role-chip">
              {{ a.role_name }} · {{ scopeLabel(a.scope_type) }}
              <button class="chip-x" title="移除" @click="removeRole(user, a)">×</button>
            </span>
            <select v-model="assignChoice[user.id]" class="small-select">
              <option v-for="role in roles.filter((r) => r.is_active !== false && !user.roles.some((a) => a.role_code === r.code))" :key="role.id" :value="role.code">
                {{ role.name }}
              </option>
            </select>
            <button class="btn btn-sm" :disabled="!assignChoice[user.id]" @click="assignRole(user)">分配</button>
            <button v-if="session.actor?.is_system_admin && user.id !== session.actor.user_id && user.is_active" class="btn btn-ghost btn-sm" @click="openReset(user)"><Icon name="lock" :size="13" />重置密码</button>
          </div>
        </div>
      </div>

      <!-- 人员标签 -->
      <UserTagsPanel v-if="tab === 'tags'" />

      <!-- 组织 -->
      <OrgPanel v-if="tab === 'org'" />

      <!-- 系统设置 -->
      <SystemSettingsPanel v-if="tab === 'settings'" />

      <!-- 内审证据链 -->
      <AuditPanel v-if="tab === 'audit'" />

      <!-- 个人令牌 -->
      <div v-if="tab === 'tokens'" class="card">
        <div class="token-create">
          <input v-model="tokenName" placeholder="令牌名称（例如：CLI / 外部集成）" @keydown.enter="createToken" />
          <button class="btn btn-primary btn-sm" @click="createToken">生成个人令牌</button>
        </div>
        <div v-if="newToken" class="token-reveal">
          <div class="token-label">新令牌（仅显示一次，请立即复制保存）</div>
          <div class="token-value mono">{{ newToken }}</div>
        </div>
        <div v-if="!tokens.length" class="state">还没有个人令牌</div>
        <div v-for="t in tokens" :key="t.id" class="token-row">
          <div>
            <div class="user-title">{{ t.name }} <span class="faint mono">{{ t.prefix }}…</span></div>
            <div class="user-sub">
              创建于 {{ t.created_at?.slice(0, 10) }} · 过期 {{ t.expires_at?.slice(0, 10) || '永不过期' }}
              {{ t.last_used_at ? ' · 最近使用 ' + t.last_used_at.slice(0, 16).replace('T', ' ') : '' }}
            </div>
          </div>
          <div class="user-roles">
            <span class="chip" :class="t.revoked ? 'chip-neutral' : 'chip-success'">{{ t.revoked ? '已吊销' : '有效' }}</span>
            <button v-if="!t.revoked" class="btn btn-ghost btn-sm" @click="revokeToken(t.id)">吊销</button>
          </div>
        </div>
      </div>
    </template>

    <!-- 新建用户 -->
    <Teleport to="body">
      <div v-if="showCreateUser" class="modal-backdrop" @mousedown.self="showCreateUser = false">
        <div class="modal">
          <div class="modal-head">
            <h2>新建用户</h2>
            <button class="icon-btn" @click="showCreateUser = false"><Icon name="x" :size="16" /></button>
          </div>
          <div class="modal-body">
            <div class="two">
              <label class="field"><span>用户名 *</span><input v-model="userForm.username" /></label>
              <label class="field"><span>显示名</span><input v-model="userForm.display_name" /></label>
            </div>
            <label class="field"><span>邮箱</span><input v-model="userForm.email" type="email" /></label>
            <label class="field"><span>初始密码 *（至少 8 位）</span><input v-model="userForm.password" type="password" /></label>
            <label class="check"><input v-model="userForm.is_system_admin" type="checkbox" /> 设为系统管理员</label>
          </div>
          <div class="modal-foot">
            <button class="btn" @click="showCreateUser = false">取消</button>
            <button class="btn btn-primary" :disabled="saving" @click="createUser">创建</button>
          </div>
        </div>
      </div>
    </Teleport>

    <!-- 管理员重置密码 -->
    <Teleport to="body">
      <div v-if="resetTarget" class="modal-backdrop" @mousedown.self="closeReset">
        <div class="modal reset-password-modal">
          <div class="modal-head"><div><h2>重置密码</h2><p class="reset-user">为 {{ resetTarget.display_name || resetTarget.username }}（@{{ resetTarget.username }}）设置临时密码</p></div><button class="icon-btn" :disabled="resetSaving" @click="closeReset"><Icon name="x" :size="16" /></button></div>
          <div v-if="resetResult" class="reset-success">
            <span class="reset-success-icon"><Icon name="check-circle" :size="24" /></span>
            <h3>临时密码已生成</h3>
            <p>请通过安全渠道交给用户。密码仅在此窗口显示，关闭后无法再次查看。</p>
            <div class="temporary-password"><code>{{ resetResult }}</code><button class="btn btn-sm" @click="copyResetPassword"><Icon name="copy" :size="14" />复制</button></div>
            <div class="reset-warning"><Icon name="shield-check" :size="15" />用户下次登录必须修改密码，旧登录状态和个人令牌已失效。</div>
            <div class="modal-foot"><button class="btn btn-primary" @click="closeReset">完成</button></div>
          </div>
          <template v-else>
            <div class="modal-body">
              <div v-if="error" class="reset-error">{{ error }}</div>
              <div class="reset-modes"><button :class="{ active: resetMode === 'generate' }" @click="resetMode = 'generate'">自动生成临时密码</button><button :class="{ active: resetMode === 'manual' }" @click="resetMode = 'manual'">手动设置</button></div>
              <div v-if="resetMode === 'generate'" class="reset-description"><Icon name="shield-check" :size="18" /><div><b>由系统生成高强度临时密码</b><p>生成后仅显示一次。用户的旧登录状态、个人令牌和未使用身份凭证将立即失效。</p></div></div>
              <div v-else class="manual-password"><label class="field"><span>临时密码 *</span><input v-model="resetPassword" type="password" autocomplete="new-password" placeholder="至少 8 位，包含字母和数字" /></label><label class="field"><span>确认临时密码 *</span><input v-model="resetConfirmation" type="password" autocomplete="new-password" /></label></div>
              <div class="reset-notice">重置后用户仍可正常登录，但必须立即设置自己的新密码。此操作不会恢复已停用账号。</div>
            </div>
            <div class="modal-foot"><button class="btn" :disabled="resetSaving" @click="closeReset">取消</button><button class="btn btn-primary" :disabled="resetSaving" @click="resetUserPassword">{{ resetSaving ? '正在重置…' : '确认重置' }}</button></div>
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
.head-actions {
  display: flex;
  align-items: center;
  gap: 10px;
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

.matrix-card {
  overflow: hidden;
}

.matrix-wrap {
  overflow: auto;
  max-height: calc(100vh - 260px);
}

.matrix {
  width: 100%;
  border-collapse: separate;
  border-spacing: 0;
  font-size: var(--text-sm);
}

.matrix thead th {
  position: sticky;
  top: 0;
  z-index: 2;
  background: var(--bg-subtle);
  border-bottom: 1px solid var(--border);
  padding: 10px 12px;
  text-align: left;
  font-weight: 600;
}

.matrix th.perm-col,
.matrix td.perm-col {
  position: sticky;
  left: 0;
  z-index: 1;
  background: var(--bg-surface);
  min-width: 190px;
  border-right: 1px solid var(--border-subtle);
}

.matrix thead th.perm-col {
  z-index: 3;
  background: var(--bg-subtle);
}

.role-col {
  min-width: 118px;
}

.role-name {
  font-size: var(--text-sm);
}
.role-inactive-tag {
  color: var(--text-tertiary);
  font-size: 10px;
}

.role-code {
  font-family: var(--font-mono);
  font-size: 10px;
  color: var(--text-tertiary);
  font-weight: 400;
}

.perm-col {
  padding: 9px 14px;
}

.perm-title {
  font-weight: 550;
}

.perm-key {
  font-family: var(--font-mono);
  font-size: 10px;
  color: var(--text-tertiary);
}

.cell {
  padding: 6px 10px;
  border-bottom: 1px solid var(--border-subtle);
}

.group-row td {
  background: var(--bg-subtle);
  color: var(--text-secondary);
  font-weight: 600;
  font-size: var(--text-xs);
  letter-spacing: 0.04em;
  padding: 8px 14px;
  border-bottom: 1px solid var(--border-subtle);
  position: sticky;
  left: 0;
}

.level-select {
  width: 100%;
  height: 28px;
  border: 1px solid var(--border);
  border-radius: var(--radius-sm);
  background: var(--bg-surface);
  font-size: var(--text-sm);
  color: var(--text-tertiary);
  padding: 0 4px;
}

.level-select.read {
  color: var(--info);
  border-color: var(--info);
  background: var(--info-soft);
}

.level-select.edit {
  color: var(--accent);
  border-color: var(--accent);
  background: var(--accent-soft);
}

.level-select.owner {
  color: var(--success);
  border-color: var(--success);
  background: var(--success-soft);
}

.matrix-foot {
  padding: 12px var(--space-5);
  border-top: 1px solid var(--border-subtle);
  color: var(--text-tertiary);
  font-size: var(--text-xs);
  background: var(--bg-subtle);
}

.user-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  padding: 13px var(--space-5);
  border-bottom: 1px solid var(--border-subtle);
}

.user-row:last-child {
  border-bottom: none;
}

.user-main {
  display: flex;
  align-items: center;
  gap: 12px;
  min-width: 0;
}

.avatar {
  width: 32px;
  height: 32px;
  flex: none;
  display: grid;
  place-items: center;
  border-radius: var(--radius-full);
  background: var(--accent-soft);
  color: var(--accent);
  font-weight: 700;
  font-size: var(--text-sm);
}

.user-title {
  display: flex;
  align-items: center;
  gap: 8px;
  font-weight: 600;
  flex-wrap: wrap;
}

.user-sub {
  margin-top: 2px;
  font-size: var(--text-xs);
  color: var(--text-tertiary);
}

.user-roles {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
  justify-content: flex-end;
  flex: 1;
}

.role-chip {
  gap: 4px;
}

.chip-x {
  border: none;
  background: transparent;
  color: var(--text-tertiary);
  font-size: 13px;
  line-height: 1;
  padding: 0 1px;
  cursor: pointer;
}

.chip-x:hover {
  color: var(--danger);
}

.small-select {
  height: 28px;
  border: 1px solid var(--border);
  border-radius: var(--radius-sm);
  background: var(--bg-surface);
  font-size: var(--text-sm);
  padding: 0 6px;
}

.org-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(360px, 1fr));
  gap: var(--space-4);
}

.dept {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 8px 0;
  border-bottom: 1px dashed var(--border-subtle);
  color: var(--text-secondary);
}

.dept:last-child {
  border-bottom: none;
}

.token-create {
  display: flex;
  gap: 8px;
  padding: var(--space-4) var(--space-5);
  border-bottom: 1px solid var(--border-subtle);
}

.token-create input {
  flex: 1;
  max-width: 360px;
  height: var(--control-h);
  border: 1px solid var(--border);
  border-radius: var(--radius-sm);
  padding: 0 10px;
  background: var(--bg-surface);
  font-size: var(--text-base);
}

.token-create input:focus {
  outline: none;
  border-color: var(--accent);
  box-shadow: 0 0 0 3px var(--accent-soft);
}

.token-reveal {
  margin: var(--space-4) var(--space-5) 0;
  padding: 12px 14px;
  border-radius: var(--radius-md);
  background: var(--accent-soft);
}

.token-label {
  font-size: var(--text-xs);
  color: var(--text-secondary);
  margin-bottom: 6px;
}

.token-value {
  font-size: var(--text-xs);
  word-break: break-all;
  color: var(--text-primary);
}

.token-row {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 16px;
  padding: 13px var(--space-5);
  border-bottom: 1px solid var(--border-subtle);
}

.token-row:last-child {
  border-bottom: none;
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
  width: min(460px, 100%);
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

.reset-password-modal { width: min(520px, 100%); }
.reset-user { margin: 5px 0 0; color: var(--text-tertiary); font-size: var(--text-xs); }
.reset-modes { display: grid; grid-template-columns: 1fr 1fr; gap: 4px; padding: 4px; border-radius: var(--radius-md); background: var(--bg-subtle); }
.reset-modes button { height: 34px; border: 0; border-radius: var(--radius-sm); background: transparent; color: var(--text-secondary); font-size: var(--text-sm); }
.reset-modes button.active { background: var(--bg-surface); color: var(--accent); box-shadow: var(--shadow-sm); }
.reset-description { display: flex; align-items: flex-start; gap: 11px; padding: 16px; border: 1px solid var(--border); border-radius: var(--radius-lg); }
.reset-description svg { flex: none; color: var(--accent); }
.reset-description b { font-size: var(--text-sm); }
.reset-description p { margin: 6px 0 0; color: var(--text-tertiary); font-size: var(--text-xs); line-height: 1.7; }
.manual-password { display: flex; flex-direction: column; gap: 13px; }
.reset-notice { padding: 10px 12px; border-radius: var(--radius-md); background: var(--bg-subtle); color: var(--text-tertiary); font-size: var(--text-xs); line-height: 1.7; }
.reset-error { padding: 9px 11px; border-radius: var(--radius-md); background: var(--danger-soft); color: var(--danger); font-size: var(--text-xs); }
.reset-success { padding: 28px var(--space-5) 0; text-align: center; }
.reset-success-icon { width: 48px; height: 48px; display: grid; place-items: center; margin: 0 auto 13px; border-radius: 50%; background: var(--success-soft); color: var(--success); }
.reset-success h3 { margin: 0; font-size: var(--text-lg); }
.reset-success > p { margin: 9px auto 18px; max-width: 390px; color: var(--text-tertiary); font-size: var(--text-xs); line-height: 1.7; }
.temporary-password { display: flex; align-items: center; gap: 10px; padding: 10px 11px 10px 15px; border: 1px solid var(--accent); border-radius: var(--radius-md); background: var(--accent-soft); }
.temporary-password code { flex: 1; overflow-wrap: anywhere; color: var(--accent); text-align: left; font-size: 14px; font-weight: 650; }
.temporary-password .btn { display: inline-flex; align-items: center; gap: 5px; }
.reset-warning { display: flex; align-items: center; gap: 7px; margin: 15px 0 22px; padding: 10px 12px; border-radius: var(--radius-md); background: var(--bg-subtle); color: var(--text-secondary); text-align: left; font-size: var(--text-xs); line-height: 1.6; }
.reset-warning svg { flex: none; color: var(--accent); }

@keyframes pop-in {
  from {
    transform: translateY(6px) scale(0.985);
    opacity: 0;
  }
}
</style>
