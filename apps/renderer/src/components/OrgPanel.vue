<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'

import { api, ApiError } from '../api/client'
import Icon from './Icon.vue'
import { useSessionStore } from '../stores/session'

interface Department {
  id: string
  company_id: string
  parent_id: string | null
  name: string
  sort_order: number
  is_active: boolean
}

interface Company {
  id: string
  code: string | null
  name: string
  is_active: boolean
  departments: Department[]
}

interface Membership {
  id: string
  user_id: string
  user_name: string
  username: string
  company_id: string
  department_id: string
  is_primary: boolean
}

interface UserItem {
  id: string
  username: string
  display_name: string
  is_active: boolean
}

interface TreeRow extends Department {
  depth: number
  childCount: number
}

const session = useSessionStore()
const companies = ref<Company[]>([])
const memberships = ref<Membership[]>([])
const users = ref<UserItem[]>([])
const selectedCompanyId = ref('')
const selectedDeptId = ref('')
const expanded = ref<Set<string>>(new Set())
const loading = ref(false)
const saving = ref(false)
const error = ref('')
const toast = ref('')

const modal = ref<'company' | 'dept' | 'member' | null>(null)
const editDeptId = ref(''), editCompanyId = ref(''), companyActive = ref(true)
const form = ref({ name: '', code: '', parentId: '', userId: '', isPrimary: false })

const canEdit = computed(() => {
  const actor = session.actor
  return Boolean(actor?.is_system_admin || ['edit', 'owner'].includes(actor?.permissions['iam.org'] || 'none'))
})

const selectedCompany = computed(() => companies.value.find((c) => c.id === selectedCompanyId.value) || null)
const selectedDept = computed(() => {
  for (const company of companies.value) {
    const dept = company.departments.find((d) => d.id === selectedDeptId.value)
    if (dept) return dept
  }
  return null
})
const selectedMembers = computed(() => memberships.value.filter((m) => m.department_id === selectedDeptId.value))
const selectedDeptName = computed(() => selectedDept.value?.name || selectedCompany.value?.name || '未选择组织')
const assignableUsers = computed(() => {
  const existing = new Set(memberships.value.filter((m) => m.department_id === selectedDeptId.value).map((m) => m.user_id))
  return users.value.filter((u) => u.is_active && !existing.has(u.id))
})

const treeRows = computed<TreeRow[]>(() => {
  if (!selectedCompany.value) return []
  const depts = selectedCompany.value.departments
  const result: TreeRow[] = []
  function visit(parentId: string | null, depth: number) {
    const children = depts
      .filter((d) => (d.parent_id || null) === parentId)
      .sort((a, b) => a.sort_order - b.sort_order || a.name.localeCompare(b.name, 'zh-CN'))
    for (const dept of children) {
      const childCount = depts.filter((d) => d.parent_id === dept.id).length
      result.push({ ...dept, depth, childCount })
      if (expanded.value.has(dept.id)) visit(dept.id, depth + 1)
    }
  }
  visit(null, 0)
  return result
})

function notify(message: string): void {
  toast.value = message
  window.setTimeout(() => (toast.value = ''), 2600)
}

async function load(): Promise<void> {
  loading.value = true
  error.value = ''
  try {
    const [orgRes, userRes] = await Promise.all([
      api<{ companies: Company[]; memberships: Membership[] }>('/iam/org'),
      api<{ items: UserItem[] }>('/iam/users'),
    ])
    companies.value = orgRes.companies
    memberships.value = orgRes.memberships
    users.value = userRes.items
    if (!selectedCompanyId.value && companies.value.length) selectedCompanyId.value = companies.value[0].id
    if (companies.value.length && !companies.value.some((c) => c.id === selectedCompanyId.value)) {
      selectedCompanyId.value = companies.value[0].id
    }
    if (selectedDeptId.value && !selectedDept.value) selectedDeptId.value = ''
  } catch (exc) {
    error.value = exc instanceof ApiError ? exc.message : '加载组织架构失败'
  } finally {
    loading.value = false
  }
}

function selectCompany(id: string): void {
  selectedCompanyId.value = id
  selectedDeptId.value = ''
}

function selectDept(dept: TreeRow): void {
  selectedDeptId.value = dept.id
  if (dept.childCount) {
    const next = new Set(expanded.value)
    next.add(dept.id)
    expanded.value = next
  }
}

function toggleExpand(id: string): void {
  const next = new Set(expanded.value)
  if (next.has(id)) next.delete(id)
  else next.add(id)
  expanded.value = next
}

function openCompanyModal(company?: Company): void {
  editCompanyId.value = company?.id || ''
  companyActive.value = company?.is_active ?? true
  form.value = { name: company?.name || '', code: company?.code || '', parentId: '', userId: '', isPrimary: false }
  modal.value = 'company'
}

function openDeptModal(dept?: Department): void {
  editDeptId.value = dept?.id || ''
  form.value = {
    name: dept?.name || '',
    code: '',
    parentId: dept?.parent_id || selectedDeptId.value || '',
    userId: '',
    isPrimary: false,
  }
  modal.value = 'dept'
}

function openMemberModal(): void {
  form.value = { name: '', code: '', parentId: '', userId: '', isPrimary: false }
  modal.value = 'member'
}

async function saveModal(): Promise<void> {
  if (saving.value) return
  saving.value = true
  error.value = ''
  try {
    if (modal.value === 'company') {
      await api(editCompanyId.value ? `/iam/org/companies/${editCompanyId.value}` : '/iam/org/companies', {
        method: editCompanyId.value ? 'PUT' : 'POST',
        body: JSON.stringify({ name: form.value.name, code: form.value.code, is_active: companyActive.value }),
      })
    } else if (modal.value === 'dept') {
      const body = {
        name: form.value.name,
        parent_id: form.value.parentId || null,
        sort_order: 0,
        is_active: true,
      }
      if (editDeptId.value) {
        await api(`/iam/org/departments/${editDeptId.value}`, { method: 'PUT', body: JSON.stringify(body) })
      } else {
        await api('/iam/org/departments', {
          method: 'POST',
          body: JSON.stringify({ ...body, company_id: selectedCompanyId.value }),
        })
      }
    } else {
      await api('/iam/org/memberships', {
        method: 'POST',
        body: JSON.stringify({
          company_id: selectedCompanyId.value,
          department_id: selectedDeptId.value,
          user_id: form.value.userId,
          is_primary: form.value.isPrimary,
        }),
      })
    }
    modal.value = null
    notify('组织架构已更新')
    await load()
  } catch (exc) {
    error.value = exc instanceof ApiError ? exc.message : '保存失败'
  } finally {
    saving.value = false
  }
}

async function deleteCompany(company: Company): Promise<void> {
  if (!window.confirm(`确定删除「${company.name}」吗？若仍有部门或人员，系统会阻止删除。`)) return
  try {
    await api(`/iam/org/companies/${company.id}`, { method: 'DELETE' })
    notify('公司已删除')
    modal.value = null
    await load()
  } catch (exc) {
    error.value = exc instanceof ApiError ? exc.message : '删除失败'
  }
}

async function deleteDept(dept: Department): Promise<void> {
  if (!window.confirm(`确定删除部门「${dept.name}」吗？`)) return
  try {
    await api(`/iam/org/departments/${dept.id}`, { method: 'DELETE' })
    if (selectedDeptId.value === dept.id) selectedDeptId.value = ''
    notify('部门已删除')
    modal.value = null
    await load()
  } catch (exc) {
    error.value = exc instanceof ApiError ? exc.message : '删除失败'
  }
}

async function deleteEditingCompany(): Promise<void> {
  const company = companies.value.find(item => item.id === editCompanyId.value)
  if (company) await deleteCompany(company)
}
async function deleteEditingDept(): Promise<void> {
  const dept = selectedCompany.value?.departments.find(item => item.id === editDeptId.value)
  if (dept) await deleteDept(dept)
}

async function removeMember(member: Membership): Promise<void> {
  try {
    await api(`/iam/org/memberships/${member.id}`, { method: 'DELETE' })
    notify(`已移除 ${member.user_name || member.username}`)
    await load()
  } catch (exc) {
    error.value = exc instanceof ApiError ? exc.message : '移除失败'
  }
}

async function setPrimary(member: Membership): Promise<void> {
  try {
    await api(`/iam/org/memberships/${member.id}/primary`, { method: 'PUT' })
    notify('已设为主部门')
    await load()
  } catch (exc) {
    error.value = exc instanceof ApiError ? exc.message : '设置失败'
  }
}

onMounted(load)
</script>

<template>
  <div class="org-page">
    <div class="org-topbar">
      <div>
        <h2 class="org-title">组织架构</h2>
        <p class="org-desc">公司、部门树与任职关系统一管理；成员权限按公司 / 部门作用域解析</p>
      </div>
      <button v-if="canEdit" class="btn btn-primary btn-sm" @click="openCompanyModal()">
        <Icon name="plus" :size="14" />
        新建公司
      </button>
    </div>

    <div v-if="error" class="alert">{{ error }}</div>
    <div v-if="loading" class="card state">加载中…</div>

    <div v-else class="org-layout">
      <div class="card company-list">
        <div class="card-head"><h3 class="card-title">公司</h3><span class="faint">{{ companies.length }}</span></div>
        <button
          v-for="company in companies"
          :key="company.id"
          class="company-item"
          :class="{ active: company.id === selectedCompanyId }"
          @click="selectCompany(company.id)"
        >
          <span class="company-icon"><Icon name="building" :size="16" /></span>
          <span class="company-main">
            <span class="company-name">{{ company.name }}</span>
            <span class="company-meta">{{ company.departments.length }} 个部门</span>
          </span>
          <button v-if="canEdit" class="icon-btn small" title="编辑公司" @click.stop="openCompanyModal(company)">
            <Icon name="edit" :size="14" />
          </button>
        </button>
        <div v-if="!companies.length" class="state small">还没有公司，点击右上角创建</div>
      </div>

      <div class="card dept-panel">
        <div class="card-head">
          <h3 class="card-title">{{ selectedCompany?.name || '部门树' }}</h3>
          <button v-if="canEdit && selectedCompany" class="btn btn-sm" @click="openDeptModal()">
            <Icon name="plus" :size="14" />
            新建部门
          </button>
        </div>
        <div v-if="!treeRows.length" class="state small">暂无部门</div>
        <div v-for="row in treeRows" :key="row.id" class="dept-row" :class="{ selected: row.id === selectedDeptId }">
          <span class="dept-indent" :style="{ width: `${row.depth * 20}px` }" />
          <button
            v-if="row.childCount"
            class="expand-btn"
            :title="expanded.has(row.id) ? '收起' : '展开'"
            @click.stop="toggleExpand(row.id)"
          >
            <Icon :name="expanded.has(row.id) ? 'chevron-down' : 'chevron-right'" :size="14" />
          </button>
          <span v-else class="expand-placeholder" />
          <button class="dept-select" @click="selectDept(row)">
            <Icon name="folder" :size="16" />
            <span>{{ row.name }}</span>
            <span v-if="row.childCount" class="faint">（{{ row.childCount }}）</span>
          </button>
          <div v-if="canEdit" class="dept-actions">
            <button class="icon-btn small" title="新建子部门" @click="openDeptModal()"><Icon name="plus" :size="14" /></button>
            <button class="icon-btn small" title="编辑部门" @click="openDeptModal(row)"><Icon name="edit" :size="14" /></button>
          </div>
        </div>
      </div>

      <div class="card member-panel">
        <div class="card-head">
          <h3 class="card-title">{{ selectedDeptName }} · 成员</h3>
          <button v-if="canEdit && selectedDept" class="btn btn-sm" :disabled="!assignableUsers.length" @click="openMemberModal">
            <Icon name="plus" :size="14" />
            添加成员
          </button>
        </div>
        <div v-if="!selectedDept" class="state small">选择左侧部门后查看与维护成员</div>
        <template v-else>
          <div v-if="!selectedMembers.length" class="state small">该部门暂无成员</div>
          <div v-for="member in selectedMembers" :key="member.id" class="member-row">
            <span class="member-avatar">{{ (member.user_name || member.username).slice(0, 1) }}</span>
            <div class="member-main">
              <div class="member-name">
                {{ member.user_name || member.username }}
                <span v-if="member.is_primary" class="chip chip-accent">主部门</span>
              </div>
              <div class="member-sub">@{{ member.username }}</div>
            </div>
            <button v-if="canEdit && !member.is_primary" class="btn btn-ghost btn-sm" @click="setPrimary(member)">设为主部门</button>
            <button v-if="canEdit" class="icon-btn small danger-hover" title="移除成员" @click="removeMember(member)">
              <Icon name="x" :size="14" />
            </button>
          </div>
        </template>
      </div>
    </div>

    <Teleport to="body">
      <div v-if="modal" class="modal-backdrop" @mousedown.self="modal = null">
        <div class="modal">
          <div class="modal-head">
            <h2>{{ modal === 'company' ? (editCompanyId ? '编辑公司' : '新建公司') : editDeptId ? '编辑部门' : modal === 'dept' ? '新建部门' : '添加部门成员' }}</h2>
            <button class="icon-btn" @click="modal = null"><Icon name="x" :size="16" /></button>
          </div>
          <div class="modal-body">
            <template v-if="modal === 'company'">
              <label class="field"><span>公司名称 *</span><input v-model="form.name" placeholder="例如：远华科技" /></label>
              <label class="field"><span>公司编码</span><input v-model="form.code" placeholder="可选" /></label>
              <label v-if="editCompanyId" class="check"><input v-model="companyActive" type="checkbox" />启用公司</label>
            </template>
            <template v-else-if="modal === 'dept'">
              <label class="field"><span>部门名称 *</span><input v-model="form.name" placeholder="例如：研发中心" /></label>
              <label class="field">
                <span>父部门</span>
                <select v-model="form.parentId">
                  <option value="">作为一级部门</option>
                  <option v-for="row in treeRows.filter((r) => r.id !== editDeptId)" :key="row.id" :value="row.id">
                    {{ '　'.repeat(row.depth) + row.name }}
                  </option>
                </select>
              </label>
            </template>
            <template v-else>
              <label class="field">
                <span>选择用户 *</span>
                <select v-model="form.userId">
                  <option value="">请选择</option>
                  <option v-for="user in assignableUsers" :key="user.id" :value="user.id">{{ user.display_name }}（@{{ user.username }}）</option>
                </select>
              </label>
              <label class="check"><input v-model="form.isPrimary" type="checkbox" /> 设为该用户的主部门</label>
            </template>
          </div>
          <div class="modal-foot record-actions">
            <button v-if="modal === 'company' && editCompanyId" class="btn btn-danger danger-zone" @click="deleteEditingCompany"><Icon name="trash" :size="13" />删除公司</button>
            <button v-if="modal === 'dept' && editDeptId" class="btn btn-danger danger-zone" @click="deleteEditingDept"><Icon name="trash" :size="13" />删除部门</button>
            <button class="btn" @click="modal = null">取消</button>
            <button class="btn btn-primary" :disabled="saving || (modal === 'member' && !form.userId) || (modal !== 'member' && !form.name.trim())" @click="saveModal">
              {{ saving ? '保存中…' : '保存' }}
            </button>
          </div>
        </div>
      </div>
    </Teleport>

    <Transition name="toast"><div v-if="toast" class="toast">{{ toast }}</div></Transition>
  </div>
</template>

<style scoped>
.record-actions { position: sticky; bottom: 0; background: var(--bg-surface); }
.danger-zone { margin-right: auto; }
.btn-danger { border-color: var(--danger); background: var(--danger-soft); color: var(--danger); }
.org-page { display: flex; flex-direction: column; gap: 14px; }
.org-topbar { display: flex; align-items: flex-end; justify-content: space-between; gap: 16px; }
.org-title { margin: 0; font-size: var(--text-lg); }
.org-desc { margin: 4px 0 0; color: var(--text-secondary); font-size: var(--text-sm); }
.org-layout { display: grid; grid-template-columns: 220px minmax(320px, 1.15fr) minmax(300px, 1fr); gap: 14px; align-items: start; }
.company-list, .dept-panel, .member-panel { min-height: 220px; }
.company-item { display: flex; align-items: center; gap: 8px; width: 100%; border: 0; background: transparent; padding: 10px 12px; text-align: left; color: var(--text-secondary); }
.company-item:hover { background: var(--bg-hover); }
.company-item.active { background: var(--accent-soft); color: var(--accent); }
.company-icon { display: grid; place-items: center; width: 28px; height: 28px; border-radius: var(--radius-md); background: var(--bg-muted); flex: none; }
.company-main { display: flex; flex: 1; flex-direction: column; min-width: 0; }
.company-name { font-weight: 600; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.company-meta { font-size: var(--text-xs); color: var(--text-tertiary); }
.dept-row { display: flex; align-items: center; gap: 2px; min-height: 36px; padding-right: 8px; border-bottom: 1px solid var(--border-subtle); }
.dept-row.selected { background: var(--accent-soft); color: var(--accent); }
.dept-select { display: flex; flex: 1; align-items: center; gap: 7px; min-width: 0; border: 0; background: transparent; padding: 8px 4px; text-align: left; color: inherit; font-size: var(--text-sm); }
.dept-select span:first-of-type { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.dept-actions { display: none; align-items: center; }
.dept-row:hover .dept-actions { display: flex; }
.dept-indent { flex: none; }
.expand-btn, .expand-placeholder { display: grid; place-items: center; width: 22px; height: 22px; flex: none; }
.expand-btn { border: 0; background: transparent; color: var(--text-tertiary); }
.icon-btn.small { width: 26px; height: 26px; }
.danger-hover:hover { color: var(--danger); }
.member-row { display: flex; align-items: center; gap: 10px; padding: 10px 12px; border-bottom: 1px solid var(--border-subtle); }
.member-avatar { display: grid; place-items: center; width: 30px; height: 30px; flex: none; border-radius: 50%; background: var(--accent-soft); color: var(--accent); font-weight: 650; }
.member-main { flex: 1; min-width: 0; }
.member-name { display: flex; align-items: center; gap: 6px; font-weight: 550; }
.member-sub { color: var(--text-tertiary); font-size: var(--text-xs); }
.state { padding: 40px 16px; text-align: center; color: var(--text-tertiary); }
.state.small { padding: 28px 12px; font-size: var(--text-sm); }
.alert { padding: 9px 12px; border-radius: var(--radius-md); background: var(--danger-soft); color: var(--danger); }
.modal-backdrop { position: fixed; inset: 0; z-index: 80; display: grid; place-items: center; padding: 20px; background: rgb(0 0 0 / 35%); }
.modal { width: min(460px, 100%); border: 1px solid var(--border); border-radius: var(--radius-xl); background: var(--bg-surface); box-shadow: var(--shadow-lg); }
.modal-head, .modal-foot { display: flex; align-items: center; justify-content: space-between; padding: 16px 18px; }
.modal-head { border-bottom: 1px solid var(--border-subtle); }
.modal-head h2 { margin: 0; font-size: var(--text-lg); }
.modal-body { display: flex; flex-direction: column; gap: 14px; padding: 18px; }
.modal-foot { justify-content: flex-end; gap: 8px; border-top: 1px solid var(--border-subtle); }
.field { display: flex; flex-direction: column; gap: 6px; color: var(--text-secondary); font-size: var(--text-sm); }
.field input, .field select { width: 100%; border: 1px solid var(--border); border-radius: var(--radius-md); background: var(--bg-surface); padding: 8px 10px; color: var(--text-primary); font-size: var(--text-sm); }
.check { display: flex; align-items: center; gap: 7px; color: var(--text-secondary); font-size: var(--text-sm); }
.toast { position: fixed; z-index: 100; bottom: 24px; left: 50%; transform: translateX(-50%); border: 1px solid var(--border); border-radius: var(--radius-full); background: var(--text-primary); padding: 8px 18px; color: var(--bg-surface); box-shadow: var(--shadow-md); }
@media (max-width: 1200px) { .org-layout { grid-template-columns: 190px minmax(280px, 1fr); } .member-panel { grid-column: 1 / -1; } }
</style>
