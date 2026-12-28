<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { api, ApiError } from '../api/client'
import ConfirmDialog from './ConfirmDialog.vue'
import Icon from './Icon.vue'
import { setOperationStatus } from '../stores/status'
import { useSessionStore } from '../stores/session'

interface RoleItem {
  id: string
  code: string
  name: string
  description: string
  levels: Record<string, string>
  is_system: boolean
  is_active: boolean
  member_count: number
  reference_count: number
}
interface Assignment { id: string; role_code: string; role_name: string; scope_type: string; scope_id: string | null }
interface UserItem { id: string; username: string; display_name: string; is_active: boolean; roles: Assignment[] }
interface Company { id: string; name: string }

const emit = defineEmits<{ changed: [] }>()
const session = useSessionStore()
const roles = ref<RoleItem[]>([]), users = ref<UserItem[]>([]), companies = ref<Company[]>([])
const loading = ref(false), listError = ref(''), search = ref(''), filter = ref<'all' | 'active' | 'inactive' | 'custom' | 'system'>('all')

const editorOpen = ref(false), editingId = ref(''), editorTab = ref<'permissions' | 'members'>('permissions')
const form = ref({ code: '', name: '', description: '', is_active: true, levels: {} as Record<string, string> })
const originalLevels = ref<Record<string, string>>({}), memberDraft = ref<string[]>([]), originalMemberIds = ref<string[]>([])
const permSearch = ref(''), domainFilter = ref(''), memberSearch = ref('')
const saving = ref(false), memberSaving = ref(false), deleting = ref(false), error = ref(''), localNotice = ref('')
const confirmDelete = ref(false)

const levels = [
  { value: 'none', label: '无权限' },
  { value: 'read', label: '只读' },
  { value: 'edit', label: '编辑' },
  { value: 'owner', label: '管理（拥有）' },
]
const domainLabels: Record<string, string> = {
  iam: '账号与权限', platform: '平台治理', crm: '客户关系', kb: '知识库', ai: 'AI 治理', agent: 'AI 助手',
  workflow: '流程审批', finance: '财务', inventory: '库存与往来', people: '人事', sales: '销售经营',
  reports: '经营报告', meeting: '会议', data: '数据表', chat: '消息', mail: '邮件',
}
const permissions = computed(() => session.meta?.permissions ?? [])
const isSystemAdminActor = computed(() => Boolean(session.actor?.is_system_admin))
const editingRole = computed(() => roles.value.find(item => item.id === editingId.value) || null)
const isProtectedSuperRole = computed(() => editingRole.value?.code === 'system_admin')
const roleLocked = computed(() => isProtectedSuperRole.value)

const domainOptions = computed(() => {
  const present = Array.from(new Set(permissions.value.map(item => item.domain)))
  return present.map(domain => ({ domain, label: domainLabels[domain] || domain }))
})
const groupedPermissions = computed(() => {
  const q = permSearch.value.trim().toLowerCase()
  const groups = new Map<string, typeof permissions.value>()
  for (const perm of permissions.value) {
    if (domainFilter.value && perm.domain !== domainFilter.value) continue
    if (q && !`${perm.title} ${perm.key}`.toLowerCase().includes(q)) continue
    const list = groups.get(perm.domain) ?? []
    list.push(perm)
    groups.set(perm.domain, list)
  }
  return Array.from(groups.entries()).map(([domain, items]) => ({ domain, label: domainLabels[domain] || domain, items }))
})

const filteredRoles = computed(() => {
  const q = search.value.trim().toLowerCase()
  return roles.value.filter(role => {
    if (filter.value === 'active' && !role.is_active) return false
    if (filter.value === 'inactive' && role.is_active) return false
    if (filter.value === 'custom' && role.is_system) return false
    if (filter.value === 'system' && !role.is_system) return false
    return !q || `${role.name} ${role.code} ${role.description}`.toLowerCase().includes(q)
  })
})
const activeMembers = computed(() => users.value.filter(user => memberDraft.value.includes(user.id)))
const filteredUsers = computed(() => {
  const q = memberSearch.value.trim().toLowerCase()
  return users.value.filter(user => !q || `${user.display_name} ${user.username}`.toLowerCase().includes(q))
})
const nonGlobalAssignments = computed(() => {
  if (!editingRole.value) return []
  const code = editingRole.value.code
  return users.value.flatMap(user => user.roles.filter(item => item.role_code === code && item.scope_type !== 'global').map(a => ({ user, assignment: a })))
})
const memberDirty = computed(() =>
  memberDraft.value.length !== originalMemberIds.value.length ||
  memberDraft.value.some(id => !originalMemberIds.value.includes(id)),
)

function myLevel(key: string): string {
  if (isSystemAdminActor.value) return 'owner'
  return session.actor?.permissions?.[key] || 'none'
}
function levelAllowed(key: string, level: string): boolean {
  const rank: Record<string, number> = { none: 0, read: 1, edit: 2, owner: 3 }
  return rank[level] <= rank[myLevel(key)]
}
function scopeText(assignment: Assignment): string {
  if (assignment.scope_type === 'global') return '全局'
  const label = assignment.scope_type === 'company' ? '公司' : '部门'
  const company = companies.value.find(item => item.id === assignment.scope_id)
  return company ? `${label}：${company.name}` : `${label}范围`
}
function grantedCount(role: RoleItem): number {
  return Object.values(role.levels || {}).filter(value => value && value !== 'none').length
}

async function load(): Promise<void> {
  loading.value = true; listError.value = ''
  try {
    const [roleRes, userRes] = await Promise.all([
      api<{ items: RoleItem[] }>('/iam/roles'),
      api<{ items: UserItem[] }>('/iam/users'),
    ])
    roles.value = roleRes.items; users.value = userRes.items
    try {
      const org = await api<{ companies?: Company[] }>('/iam/org')
      companies.value = org.companies || []
    } catch { companies.value = [] }
  } catch (exc) {
    listError.value = exc instanceof ApiError ? exc.message : '角色列表加载失败'
  } finally { loading.value = false }
}

function syncMembersFromRole(role?: RoleItem | null): void {
  const ids = role
    ? users.value.filter(user => user.roles.some(a => a.role_code === role.code && a.scope_type === 'global')).map(user => user.id)
    : []
  memberDraft.value = [...ids]; originalMemberIds.value = [...ids]
}

function openCreate(): void {
  editingId.value = ''
  form.value = { code: '', name: '', description: '', is_active: true, levels: {} }
  originalLevels.value = {}
  permSearch.value = ''; domainFilter.value = ''; memberSearch.value = ''
  editorTab.value = 'permissions'; error.value = ''; localNotice.value = ''
  syncMembersFromRole(null)
  editorOpen.value = true
}

function openEdit(role: RoleItem): void {
  editingId.value = role.id
  const next: Record<string, string> = {}
  for (const perm of permissions.value) next[perm.key] = role.levels?.[perm.key] || 'none'
  for (const [key, value] of Object.entries(role.levels || {})) if (!(key in next) && value !== 'none') next[key] = value
  form.value = { code: role.code, name: role.name, description: role.description || '', is_active: role.is_active !== false, levels: next }
  originalLevels.value = { ...(role.levels || {}) }
  permSearch.value = ''; domainFilter.value = ''; memberSearch.value = ''
  editorTab.value = 'permissions'; error.value = ''; localNotice.value = ''
  syncMembersFromRole(role)
  editorOpen.value = true
}

function setDomainLevel(domain: string, level: string): void {
  for (const perm of permissions.value.filter(item => item.domain === domain)) {
    if (levelAllowed(perm.key, level)) form.value.levels[perm.key] = level
  }
}

function toggleMember(id: string): void {
  memberDraft.value = memberDraft.value.includes(id)
    ? memberDraft.value.filter(item => item !== id)
    : [...memberDraft.value, id]
}

async function saveMembers(role: RoleItem): Promise<void> {
  if (!memberDirty.value || memberSaving.value) return
  memberSaving.value = true
  try {
    const after = new Set(memberDraft.value)
    for (const user of users.value) {
      const binding = user.roles.find(a => a.role_code === role.code && a.scope_type === 'global')
      if (after.has(user.id) && !binding) {
        await api(`/iam/users/${user.id}/roles`, { method: 'POST', body: JSON.stringify({ role_code: role.code, scope_type: 'global' }) })
      } else if (!after.has(user.id) && binding) {
        await api(`/iam/users/${user.id}/roles/${binding.id}`, { method: 'DELETE' })
      }
    }
  } finally { memberSaving.value = false }
}

async function removeScopedBinding(user: UserItem, assignment: Assignment): Promise<void> {
  if (!window.confirm(`确定移除 ${user.display_name} 的这条${scopeText(assignment)}角色授权吗？`)) return
  error.value = ''
  try {
    await api(`/iam/users/${user.id}/roles/${assignment.id}`, { method: 'DELETE' })
    await load(); syncMembersFromRole(editingRole.value)
  } catch (exc) { error.value = exc instanceof ApiError ? exc.message : '移除失败' }
}

async function save(): Promise<void> {
  if (saving.value) return
  error.value = ''; localNotice.value = ''
  if (!form.value.name.trim()) { error.value = '请填写角色名称'; editorTab.value = 'permissions'; return }
  if (!editingId.value && !/^[a-z][a-z0-9_]{1,63}$/.test(form.value.code.trim())) {
    error.value = '角色标识需以小写字母开头，仅含小写字母、数字和下划线（2-64 位）'; editorTab.value = 'permissions'; return
  }
  saving.value = true
  try {
    const clean: Record<string, string> = {}
    for (const [key, value] of Object.entries(form.value.levels)) if (value && value !== 'none') clean[key] = value
    let saved: RoleItem
    if (editingId.value) {
      saved = await api<RoleItem>(`/iam/roles/${editingId.value}`, {
        method: 'PUT',
        body: JSON.stringify({
          name: form.value.name.trim(), description: form.value.description.trim(), levels: clean,
          ...(editingRole.value?.is_system ? {} : { is_active: form.value.is_active }),
        }),
      })
    } else {
      saved = await api<RoleItem>('/iam/roles', {
        method: 'POST',
        body: JSON.stringify({
          code: form.value.code.trim(), name: form.value.name.trim(), description: form.value.description.trim(), levels: clean,
        }),
      })
    }
    await saveMembers(saved)
    await load()
    editingId.value = saved.id
    originalLevels.value = { ...clean }
    form.value.code = saved.code; form.value.is_active = saved.is_active
    await session.loadMeta().catch(() => undefined)
    syncMembersFromRole(saved)
    setOperationStatus(`角色“${saved.name}”已保存`, 'success')
    emit('changed')
    localNotice.value = '已保存，权限立即生效。可继续配置成员或直接关闭。'
  } catch (exc) {
    error.value = exc instanceof ApiError ? exc.message : '角色保存失败'
  } finally { saving.value = false }
}

async function remove(): Promise<void> {
  if (!editingId.value || deleting.value) return
  deleting.value = true; error.value = ''
  try {
    await api(`/iam/roles/${editingId.value}`, { method: 'DELETE' })
    confirmDelete.value = false; editorOpen.value = false
    await session.loadMeta().catch(() => undefined)
    await load(); emit('changed')
    setOperationStatus('未使用的自定义角色已删除', 'success')
  } catch (exc) {
    confirmDelete.value = false
    error.value = `${exc instanceof ApiError ? exc.message : '角色删除失败'}。如角色仍被成员或流程使用，可在基本信息中关闭“启用该角色”并保存。`
  } finally { deleting.value = false }
}

onMounted(load)
</script>

<template>
  <div class="role-manager">
    <div class="role-toolbar">
      <div class="role-toolbar-left">
        <label class="role-search"><Icon name="search" :size="15" /><input v-model="search" placeholder="搜索角色名称、标识或说明" /></label>
        <select v-model="filter" class="role-filter">
          <option value="all">全部角色</option><option value="active">仅启用</option><option value="inactive">已停用</option>
          <option value="custom">自定义角色</option><option value="system">内置角色</option>
        </select>
      </div>
      <button class="btn btn-primary" data-testid="create-role" @click="openCreate"><Icon name="plus" :size="14" />新建自定义角色</button>
    </div>
    <div class="role-intro"><Icon name="shield-check" :size="16" /><span>角色支持自定义新增、改名、权限配置与成员分配。内置角色不可删除；自定义角色无成员绑定和流程引用时可删除，否则建议停用。非超级管理员不能授出超出自身的权限。</span></div>
    <div v-if="listError" class="role-error">{{ listError }} <button class="btn btn-sm" @click="load">重试</button></div>
    <div v-if="loading" class="role-state">正在加载角色…</div>
    <div v-else-if="!filteredRoles.length" class="role-state">{{ search ? '没有匹配的角色' : '暂无角色' }}</div>
    <div v-else class="role-grid">
      <button v-for="role in filteredRoles" :key="role.id" class="role-card" :data-role-code="role.code" @click="openEdit(role)">
        <span class="role-card-icon"><Icon name="shield-check" :size="18" /></span>
        <span class="role-card-body">
          <span class="role-card-title"><b>{{ role.name }}</b><span class="chip" :class="role.is_system ? 'chip-neutral' : 'chip-accent'">{{ role.is_system ? '内置' : '自定义' }}</span><span v-if="!role.is_active" class="chip chip-warning">已停用</span></span>
          <span class="role-code mono">{{ role.code }}</span>
          <small class="role-desc">{{ role.description || '暂无说明' }}</small>
          <span class="role-stats"><span>成员 {{ role.member_count }} 人</span><span>授权 {{ grantedCount(role) }} 项</span><span v-if="role.reference_count">流程引用 {{ role.reference_count }}</span></span>
        </span>
        <Icon name="arrow-right" :size="15" class="role-open-arrow" />
      </button>
    </div>

    <Teleport to="body">
      <div v-if="editorOpen" class="modal-backdrop role-modal-backdrop" @mousedown.self="editorOpen = false">
        <section class="role-editor" role="dialog" aria-modal="true" :aria-label="editingId ? '编辑角色' : '新建角色'">
          <header class="role-editor-head">
            <div><h2>{{ editingId ? '编辑角色' : '新建自定义角色' }}</h2><p>{{ editingId ? `${form.code} · 成员与流程按角色实时生效` : '创建自定义角色标识与权限，保存后可继续添加成员' }}</p></div>
            <button class="icon-btn" title="关闭" @click="editorOpen = false"><Icon name="x" :size="16" /></button>
          </header>

          <div v-if="editingId" class="role-editor-tabs">
            <button :class="{ active: editorTab === 'permissions' }" @click="editorTab = 'permissions'">基本信息与权限</button>
            <button :class="{ active: editorTab === 'members' }" data-testid="role-members-tab" @click="editorTab = 'members'">角色成员（{{ memberDraft.length + nonGlobalAssignments.length }}）<i v-if="memberDirty" class="dirty-dot" /></button>
          </div>

          <div class="role-editor-body">
            <div v-if="error" class="role-error">{{ error }}</div>
            <div v-if="localNotice" class="role-notice">{{ localNotice }}</div>

            <div v-show="editorTab === 'permissions'">
              <div class="role-fields">
                <label><span>角色名称 *</span><input v-model="form.name" maxlength="128" :disabled="roleLocked" placeholder="例如：大区销售总监、内审专员" data-testid="role-name-input" /></label>
                <label><span>角色标识 code</span><input v-model="form.code" maxlength="64" :disabled="Boolean(editingId)" placeholder="例如：sales_director" class="mono" data-testid="role-code-input" /><small v-if="editingId">创建后不可修改</small></label>
                <label class="full"><span>角色说明</span><textarea v-model="form.description" rows="2" maxlength="512" placeholder="说明该角色的岗位职责与适用范围" /></label>
                <label v-if="!editingRole?.is_system" class="active-line full"><input v-model="form.is_active" type="checkbox" data-testid="role-active-input" />启用该角色（停用后成员立即失去此角色权限，流程不再按此角色分配新任务，历史待办不变）</label>
              </div>
              <p v-if="isProtectedSuperRole" class="lock-hint"><Icon name="lock" :size="14" />系统管理员角色为保留标识，名称和权限固定不可改；超级管理员身份由账号的“系统管理员”标记控制。</p>
              <p v-else-if="!isSystemAdminActor" class="lock-hint">你只能授予自己拥有的权限级别；超出你权限的选项已禁用。</p>

              <div class="perm-toolbar">
                <div class="role-perm-filters">
                  <label class="role-search small"><Icon name="search" :size="14" /><input v-model="permSearch" placeholder="搜索权限名称或 key" /></label>
                  <select v-model="domainFilter" class="role-filter">
                    <option value="">全部模块（{{ permissions.length }}）</option>
                    <option v-for="item in domainOptions" :key="item.domain" :value="item.domain">{{ item.label }}</option>
                  </select>
                </div>
                <span class="perm-legend">无权限 &lt; 只读 &lt; 编辑 &lt; 管理（拥有）</span>
              </div>
              <div class="perm-groups">
                <section v-for="group in groupedPermissions" :key="group.domain" class="perm-group">
                  <div class="perm-group-head">
                    <b>{{ group.label }} <small>{{ group.items.length }}</small></b>
                    <div v-if="!roleLocked" class="perm-group-actions"><button class="link-btn" @click="setDomainLevel(group.domain, 'read')">本组只读</button><button class="link-btn muted" @click="setDomainLevel(group.domain, 'none')">清空本组</button></div>
                  </div>
                  <div v-for="perm in group.items" :key="perm.key" class="perm-row">
                    <div class="perm-copy"><b>{{ perm.title }}</b><small class="mono">{{ perm.key }}</small></div>
                    <select v-model="form.levels[perm.key]" :disabled="roleLocked" class="level-select" :class="form.levels[perm.key] || 'none'" :data-perm-key="perm.key">
                      <option v-for="lv in levels" :key="lv.value" :value="lv.value" :disabled="!levelAllowed(perm.key, lv.value)">{{ lv.label }}</option>
                    </select>
                  </div>
                </section>
                <div v-if="!groupedPermissions.length" class="role-state small">没有匹配的权限项</div>
              </div>
            </div>

            <div v-if="editorTab === 'members'" class="member-panel">
              <p class="member-tip">勾选成员后点击底部“保存角色”统一生效。此处管理全局范围绑定；公司/部门范围的历史绑定在下方单独列出。</p>
              <label class="role-search member-search"><Icon name="search" :size="14" /><input v-model="memberSearch" placeholder="按姓名或账号搜索成员" /></label>
              <div v-if="activeMembers.length" class="member-chips"><span v-for="user in activeMembers" :key="user.id">{{ user.display_name }}<button title="移除" @click="toggleMember(user.id)"><Icon name="x" :size="11" /></button></span></div>
              <div class="member-grid">
                <label v-for="user in filteredUsers" :key="user.id" :class="{ selected: memberDraft.includes(user.id) }">
                  <input type="checkbox" :checked="memberDraft.includes(user.id)" @change="toggleMember(user.id)" />
                  <span><b>{{ user.display_name }}</b><small>@{{ user.username }}{{ user.is_active ? '' : ' · 已停用' }}</small></span>
                </label>
              </div>
              <template v-if="nonGlobalAssignments.length">
                <h4 class="scoped-title">按公司/部门范围绑定的成员（{{ nonGlobalAssignments.length }}）</h4>
                <div v-for="item in nonGlobalAssignments" :key="item.assignment.id" class="scoped-row">
                  <span>{{ item.user.display_name }} · {{ scopeText(item.assignment) }}</span>
                  <button class="btn btn-sm" @click="removeScopedBinding(item.user, item.assignment)">移除</button>
                </div>
              </template>
            </div>
          </div>

          <footer class="role-editor-foot">
            <div class="role-foot-left">
              <button v-if="editingId && !editingRole?.is_system" class="btn role-delete-btn" :disabled="deleting || saving" data-testid="delete-role" @click="confirmDelete = true"><Icon name="trash" :size="14" />删除角色</button>
              <span v-if="editingId && !editingRole?.is_system && (editingRole?.member_count || editingRole?.reference_count)" class="foot-hint">当前仍被使用，建议优先停用</span>
            </div>
            <div class="role-foot-right">
              <button class="btn" :disabled="saving" @click="editorOpen = false">关闭</button>
              <button class="btn btn-primary" :disabled="saving || memberSaving" data-testid="save-role" @click="save">{{ saving || memberSaving ? '保存中…' : '保存角色' }}</button>
            </div>
          </footer>
        </section>
      </div>
    </Teleport>

    <ConfirmDialog
      v-if="confirmDelete && editingRole"
      title="删除自定义角色"
      :message="`确定永久删除角色“${editingRole.name}”（${editingRole.code}）吗？\n仅没有成员绑定且未被流程引用的角色可以删除；删除不可撤销，操作将记录审计日志。`"
      :busy="deleting"
      @cancel="confirmDelete = false"
      @confirm="remove"
    />
  </div>
</template>

<style scoped>
.role-manager { min-height: 320px; }
.role-toolbar { display: flex; align-items: center; justify-content: space-between; gap: 12px; flex-wrap: wrap; margin-bottom: 12px; }
.role-toolbar-left,.role-perm-filters { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
.role-search { display: flex; align-items: center; gap: 7px; width: 300px; height: 36px; padding: 0 10px; border: 1px solid var(--border); border-radius: var(--radius-md); background: var(--bg-surface); color: var(--text-tertiary); }
.role-search.small { width: 240px; height: 32px; }
.role-search input { flex: 1; min-width: 0; border: 0; outline: 0; background: transparent; color: var(--text-primary); font-size: 12px; }
.role-filter { height: 36px; padding: 0 9px; border: 1px solid var(--border); border-radius: var(--radius-md); background: var(--bg-surface); color: var(--text-secondary); font-size: 12px; }
.role-intro { display: flex; align-items: flex-start; gap: 8px; margin-bottom: 16px; padding: 10px 12px; border-radius: var(--radius-md); background: var(--accent-soft); color: var(--text-secondary); font-size: 11px; line-height: 1.6; }
.role-intro .ent-icon { flex: none; color: var(--accent); margin-top: 1px; }
.role-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(320px, 1fr)); gap: 10px; }
.role-card { display: flex; align-items: flex-start; gap: 12px; min-width: 0; padding: 14px; border: 1px solid var(--border); border-radius: var(--radius-lg); background: var(--bg-surface); text-align: left; transition: border-color var(--dur-fast), box-shadow var(--dur-fast); }
.role-card:hover { border-color: var(--accent); box-shadow: var(--shadow-sm); }
.role-card-icon { display: grid; flex: none; width: 38px; height: 38px; place-items: center; border-radius: var(--radius-md); background: var(--accent-soft); color: var(--accent); }
.role-card-body { display: flex; flex: 1; min-width: 0; flex-direction: column; gap: 4px; }
.role-card-title { display: flex; align-items: center; flex-wrap: wrap; gap: 6px; }
.role-card-title b { font-size: 13px; }
.role-code { color: var(--text-tertiary); font-size: 10px; }
.role-desc { overflow: hidden; color: var(--text-secondary); font-size: 11px; text-overflow: ellipsis; white-space: nowrap; }
.role-stats { display: flex; gap: 12px; margin-top: 3px; color: var(--text-tertiary); font-size: 10px; }
.role-open-arrow { flex: none; align-self: center; color: var(--text-tertiary); }
.role-state { padding: 44px 20px; color: var(--text-tertiary); font-size: 12px; text-align: center; }
.role-state.small { padding: 20px; }
.role-error { margin-bottom: 12px; padding: 9px 11px; border-radius: var(--radius-md); background: var(--danger-soft); color: var(--danger); font-size: 11px; line-height: 1.6; }
.role-notice { margin-bottom: 12px; padding: 9px 11px; border-radius: var(--radius-md); background: var(--accent-soft); color: var(--accent); font-size: 11px; }
.role-modal-backdrop { z-index: 180; }
.role-editor { display: flex; width: min(880px, 95vw); max-height: 88vh; flex-direction: column; overflow: hidden; border: 1px solid var(--border); border-radius: var(--radius-xl); background: var(--bg-surface); box-shadow: var(--shadow-lg); }
.role-editor-head { display: flex; justify-content: space-between; flex: none; padding: 16px 20px 12px; }
.role-editor-head h2 { margin: 0; font-size: 18px; }
.role-editor-head p { margin: 5px 0 0; color: var(--text-tertiary); font-size: 11px; }
.role-editor-tabs { display: flex; gap: 18px; flex: none; padding: 0 20px; border-bottom: 1px solid var(--border); }
.role-editor-tabs button { position: relative; display: flex; align-items: center; gap: 5px; padding: 9px 2px; border: 0; border-bottom: 2px solid transparent; background: transparent; color: var(--text-secondary); font-size: 12px; }
.role-editor-tabs button.active { border-bottom-color: var(--accent); color: var(--accent); font-weight: 600; }
.dirty-dot { width: 6px; height: 6px; border-radius: 50%; background: var(--warning, #f59e0b); }
.role-editor-body { flex: 1; min-height: 0; overflow-y: auto; padding: 16px 20px; }
.role-fields { display: grid; grid-template-columns: 1fr 1fr; gap: 12px 16px; margin-bottom: 14px; }
.role-fields label { display: flex; flex-direction: column; gap: 5px; color: var(--text-secondary); font-size: 11px; }
.role-fields label.full { grid-column: 1 / -1; }
.role-fields input:not([type="checkbox"]),.role-fields textarea { width: 100%; box-sizing: border-box; padding: 8px 10px; border: 1px solid var(--border); border-radius: var(--radius-md); background: var(--bg-surface); color: var(--text-primary); font-size: 13px; }
.role-fields input:disabled { background: var(--bg-subtle); color: var(--text-tertiary); }
.role-fields small { color: var(--text-tertiary); font-size: 10px; }
.role-fields .active-line { flex-direction: row; align-items: center; color: var(--text-secondary); line-height: 1.5; }
.lock-hint { display: flex; align-items: center; gap: 6px; margin: 0 0 12px; padding: 8px 10px; border-radius: var(--radius-md); background: var(--bg-subtle); color: var(--text-secondary); font-size: 11px; }
.perm-toolbar { display: flex; align-items: center; justify-content: space-between; gap: 10px; flex-wrap: wrap; margin-bottom: 10px; }
.perm-toolbar .role-filter { height: 32px; }
.perm-legend { color: var(--text-tertiary); font-size: 10px; }
.perm-groups { display: flex; flex-direction: column; gap: 12px; }
.perm-group { overflow: hidden; border: 1px solid var(--border-subtle); border-radius: var(--radius-lg); }
.perm-group-head { display: flex; align-items: center; justify-content: space-between; padding: 9px 12px; border-bottom: 1px solid var(--border-subtle); background: var(--bg-subtle); font-size: 12px; }
.perm-group-head small { margin-left: 4px; color: var(--text-tertiary); font-weight: 400; }
.perm-group-actions { display: flex; gap: 12px; }
.link-btn { border: 0; background: transparent; color: var(--accent); font-size: 11px; }
.link-btn.muted { color: var(--text-tertiary); }
.perm-row { display: flex; align-items: center; justify-content: space-between; gap: 12px; padding: 8px 12px; border-bottom: 1px dashed var(--border-subtle); }
.perm-row:last-child { border-bottom: 0; }
.perm-copy { display: flex; flex-direction: column; gap: 2px; min-width: 0; }
.perm-copy b { font-size: 12px; font-weight: 500; }
.perm-copy small { color: var(--text-tertiary); font-size: 10px; }
.level-select { width: 132px; height: 30px; padding: 0 8px; border: 1px solid var(--border); border-radius: var(--radius-sm); background: var(--bg-surface); color: var(--text-secondary); font-size: 11px; }
.level-select.read { color: var(--accent); border-color: var(--accent-soft); }
.level-select.edit,.level-select.owner { color: var(--accent); border-color: var(--accent); background: var(--accent-soft); }
.member-tip { margin: 0 0 10px; color: var(--text-tertiary); font-size: 11px; }
.member-search { width: 100%; margin-bottom: 10px; }
.member-chips { display: flex; flex-wrap: wrap; gap: 5px; margin-bottom: 10px; }
.member-chips > span { display: inline-flex; align-items: center; gap: 4px; padding: 4px 8px; border-radius: var(--radius-full); background: var(--accent-soft); color: var(--accent); font-size: 10px; }
.member-chips button { display: grid; padding: 0; border: 0; background: transparent; color: inherit; }
.member-grid { display: grid; grid-template-columns: repeat(3, 1fr); gap: 6px; max-height: 320px; overflow-y: auto; padding: 6px; border: 1px solid var(--border-subtle); border-radius: var(--radius-md); }
.member-grid label { display: flex; align-items: center; gap: 8px; padding: 8px; border-radius: var(--radius-sm); cursor: pointer; }
.member-grid label.selected { background: var(--accent-soft); }
.member-grid label > span { display: flex; flex-direction: column; gap: 2px; min-width: 0; }
.member-grid label b { font-size: 12px; font-weight: 500; }
.member-grid label small { color: var(--text-tertiary); font-size: 10px; }
.scoped-title { margin: 16px 0 8px; font-size: 12px; }
.scoped-row { display: flex; align-items: center; justify-content: space-between; padding: 7px 0; border-bottom: 1px solid var(--border-subtle); font-size: 12px; }
.role-editor-foot { display: flex; align-items: center; justify-content: space-between; gap: 12px; flex: none; padding: 12px 20px; border-top: 1px solid var(--border); background: var(--bg-surface); }
.role-foot-left,.role-foot-right { display: flex; align-items: center; gap: 10px; }
.foot-hint { color: var(--text-tertiary); font-size: 10px; }
.role-delete-btn { border-color: var(--danger); color: var(--danger); }
.role-delete-btn:hover { background: var(--danger-soft); }
.mono { font-family: var(--font-mono); }
@media (max-width: 720px) { .role-fields,.member-grid { grid-template-columns: 1fr 1fr; } .role-fields label.full { grid-column: 1 / -1; } .role-grid { grid-template-columns: 1fr; } }
</style>
