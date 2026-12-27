<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'

import { api, ApiError } from '../api/client'
import AttachmentPanel from '../components/AttachmentPanel.vue'
import Icon from '../components/Icon.vue'
import { copyText, type ContextMenuItem } from '../utils/contextMenu'
import { useSessionStore } from '../stores/session'
import { setOperationStatus } from '../stores/status'

interface DataField {
  key: string
  label: string
  type: 'text' | 'textarea' | 'number' | 'date' | 'datetime' | 'boolean' | 'select'
  required?: boolean
  options?: string[]
  description?: string
}

interface DataTable {
  id: string
  name: string
  description: string
  fields: DataField[]
  owner_id: string
  record_count: number
  created_at: string | null
}

interface DataRecord {
  id: string
  table_id: string
  data: Record<string, unknown>
  created_by: string
  created_at: string | null
  updated_at: string | null
}

const session = useSessionStore()
const tables = ref<DataTable[]>([])
const current = ref<DataTable | null>(null)
const records = ref<DataRecord[]>([])
const selectedId = ref('')
const loading = ref(false)
const detailLoading = ref(false)
const saving = ref(false)
const error = ref('')
const toast = ref('')
const search = ref('')

const tableModal = ref(false)
const recordModal = ref(false)
const attachmentRecordId = ref('')
const editingRecordId = ref('')
const tableForm = ref({ name: '', description: '', fields: [] as DataField[] })
const recordForm = ref<Record<string, any>>({})
const fieldDraft = ref<DataField>({ key: '', label: '', type: 'text', required: false, options: [] })

const canEditSchema = computed(() => {
  const actor = session.actor
  return Boolean(actor?.is_system_admin || ['edit', 'owner'].includes(actor?.permissions['data.schema'] || 'none'))
})
const canEditRecords = computed(() => {
  const actor = session.actor
  return Boolean(actor?.is_system_admin || ['edit', 'owner'].includes(actor?.permissions['data.records'] || 'none'))
})
const filteredTables = computed(() => {
  const q = search.value.trim().toLowerCase()
  return q ? tables.value.filter((t) => `${t.name} ${t.description}`.toLowerCase().includes(q)) : tables.value
})
const fieldTypes = [
  { value: 'text', label: '单行文本' },
  { value: 'textarea', label: '多行文本' },
  { value: 'number', label: '数字' },
  { value: 'date', label: '日期' },
  { value: 'datetime', label: '日期时间' },
  { value: 'boolean', label: '是 / 否' },
  { value: 'select', label: '下拉选项' },
]

function notify(message: string): void {
  toast.value = message
  setOperationStatus(message, 'success')
  window.setTimeout(() => (toast.value = ''), 2400)
}

async function loadTables(): Promise<void> {
  loading.value = true
  error.value = ''
  try {
    tables.value = (await api<{ items: DataTable[] }>('/data-tables')).items
    if (!selectedId.value && tables.value.length) await selectTable(tables.value[0].id)
  } catch (exc) {
    error.value = exc instanceof ApiError ? exc.message : '加载数据表失败'
  } finally {
    loading.value = false
  }
}

async function selectTable(id: string): Promise<void> {
  selectedId.value = id
  detailLoading.value = true
  try {
    const result = await api<{ table: DataTable; records: DataRecord[] }>(`/data-tables/${id}`)
    current.value = result.table
    records.value = result.records
  } catch (exc) {
    error.value = exc instanceof ApiError ? exc.message : '加载表详情失败'
  } finally {
    detailLoading.value = false
  }
}

function openTableModal(): void {
  if (current.value) {
    tableForm.value = {
      name: current.value.name,
      description: current.value.description,
      fields: JSON.parse(JSON.stringify(current.value.fields)),
    }
  } else {
    tableForm.value = { name: '', description: '', fields: [] }
  }
  fieldDraft.value = { key: '', label: '', type: 'text', required: false, options: [] }
  tableModal.value = true
}

function newTable(): void {
  current.value = null
  records.value = []
  selectedId.value = ''
  openTableModal()
}

function addField(): void {
  const draft = fieldDraft.value
  const key = draft.key.trim()
  const label = (draft.label || key).trim()
  if (!key || !label) {
    error.value = '请填写字段标识与显示名称'
    return
  }
  if (tableForm.value.fields.some((f) => f.key === key)) {
    error.value = `字段标识 ${key} 已存在`
    return
  }
  tableForm.value.fields.push({
    ...draft,
    key,
    label,
    options: draft.type === 'select' ? [...(draft.options || [])] : undefined,
  })
  fieldDraft.value = { key: '', label: '', type: 'text', required: false, options: [] }
  error.value = ''
}

function removeField(index: number): void {
  tableForm.value.fields.splice(index, 1)
}

function moveField(index: number, direction: number): void {
  const target = index + direction
  if (target < 0 || target >= tableForm.value.fields.length) return
  const fields = tableForm.value.fields
  ;[fields[index], fields[target]] = [fields[target], fields[index]]
}

async function saveTable(): Promise<void> {
  if (!tableForm.value.name.trim() || saving.value) return
  saving.value = true
  try {
    const result = current.value
      ? await api<DataTable>(`/data-tables/${current.value.id}`, { method: 'PUT', body: JSON.stringify(tableForm.value) })
      : await api<DataTable>('/data-tables', { method: 'POST', body: JSON.stringify(tableForm.value) })
    tableModal.value = false
    notify('数据表与字段结构已保存')
    await loadTables()
    await selectTable(result.id)
  } catch (exc) {
    error.value = exc instanceof ApiError ? exc.message : '保存失败'
  } finally {
    saving.value = false
  }
}

async function deleteTable(): Promise<void> {
  if (!current.value || !window.confirm(`确定删除「${current.value.name}」及全部记录吗？`)) return
  try {
    await api(`/data-tables/${current.value.id}`, { method: 'DELETE' })
    current.value = null
    selectedId.value = ''
    records.value = []
    notify('数据表已删除')
    await loadTables()
  } catch (exc) {
    error.value = exc instanceof ApiError ? exc.message : '删除失败'
  }
}

function openRecordModal(record?: DataRecord): void {
  editingRecordId.value = record?.id || ''
  recordForm.value = {}
  for (const field of current.value?.fields || []) {
    recordForm.value[field.key] = record?.data[field.key] ?? (field.type === 'boolean' ? false : field.type === 'number' ? null : '')
  }
  recordModal.value = true
}

function inputType(field: DataField): string {
  if (field.type === 'number') return 'number'
  if (field.type === 'date') return 'date'
  if (field.type === 'datetime') return 'datetime-local'
  return 'text'
}

function fieldOptionsText(field: DataField): string {
  return (field.options || []).join('、')
}

async function saveRecord(): Promise<void> {
  if (!current.value || saving.value) return
  saving.value = true
  try {
    const payload = { data: recordForm.value }
    if (editingRecordId.value) {
      await api(`/data-tables/${current.value.id}/records/${editingRecordId.value}`, {
        method: 'PATCH',
        body: JSON.stringify(payload),
      })
    } else {
      await api(`/data-tables/${current.value.id}/records`, { method: 'POST', body: JSON.stringify(payload) })
    }
    recordModal.value = false
    notify('记录已保存')
    await selectTable(current.value.id)
    await loadTables()
  } catch (exc) {
    error.value = exc instanceof ApiError ? exc.message : '保存记录失败'
  } finally {
    saving.value = false
  }
}

function recordMenu(record: DataRecord): ContextMenuItem[] {
  return [
    { id: 'attachments', label: '记录附件', icon: 'paperclip', action: () => { attachmentRecordId.value = record.id } },
    { id: 'copy', label: '复制记录 ID', icon: 'copy', action: () => copyText(record.id) },
    ...(canEditRecords.value ? [
      { id: 'edit', label: '编辑记录', icon: 'edit', action: () => openRecordModal(record) },
    ] : []),
  ]
}
async function deleteRecord(record: DataRecord): Promise<void> {
  if (!current.value || !window.confirm('确定删除这条记录吗？')) return
  try {
    await api(`/data-tables/${current.value.id}/records/${record.id}`, { method: 'DELETE' })
    notify('记录已删除')
    recordModal.value = false
    editingRecordId.value = ''
    await selectTable(current.value.id)
  } catch (exc) {
    error.value = exc instanceof ApiError ? exc.message : '删除失败'
  }
}

async function deleteEditingRecord(): Promise<void> {
  const record = records.value.find(item => item.id === editingRecordId.value)
  if (record) await deleteRecord(record)
}

function displayValue(value: unknown, field: DataField): string {
  if (value === null || value === undefined || value === '') return '—'
  if (field.type === 'boolean') return value ? '是' : '否'
  if (field.type === 'datetime' && typeof value === 'string') return value.replace('T', ' ').slice(0, 16)
  return String(value)
}

onMounted(loadTables)
</script>

<template>
  <div class="page data-page">
    <div class="page-head">
      <div>
        <h1 class="page-title">数据表</h1>
        <p class="page-subtitle">自定义业务数据结构与记录；字段变更和历史数据使用状态均有保护</p>
      </div>
      <button v-if="canEditSchema" class="btn btn-primary btn-sm" @click="newTable">
        <Icon name="plus" :size="14" />
        新建数据表
      </button>
    </div>

    <div v-if="error" class="alert">{{ error }}</div>

    <div class="data-layout">
      <aside class="card table-list">
        <div class="table-search"><Icon name="search" :size="15" /><input v-model="search" placeholder="搜索数据表" /></div>
        <div v-if="loading" class="state">加载中…</div>
        <button
          v-for="table in filteredTables"
          :key="table.id"
          class="table-item"
          :class="{ active: table.id === selectedId }"
          @click="selectTable(table.id)"
        >
          <span class="table-icon"><Icon name="grid" :size="16" /></span>
          <span class="table-main">
            <span class="table-name">{{ table.name }}</span>
            <span class="table-meta">{{ table.fields.length }} 个字段 · {{ table.record_count }} 条记录</span>
          </span>
        </button>
        <div v-if="!loading && !filteredTables.length" class="state">暂无数据表</div>
      </aside>

      <section class="table-detail">
        <template v-if="current">
          <div class="card detail-head">
            <div>
              <h2 class="detail-title">{{ current.name }}</h2>
              <p class="detail-desc">{{ current.description || '暂无描述' }}</p>
            </div>
            <div class="detail-actions">
              <button v-if="canEditSchema" class="btn btn-sm" @click="openTableModal"><Icon name="edit" :size="14" />编辑结构</button>
              <button v-if="canEditRecords" class="btn btn-primary btn-sm" @click="openRecordModal()"><Icon name="plus" :size="14" />新增记录</button>
            </div>
          </div>

          <div class="card schema-card">
            <div class="card-head"><h3 class="card-title">字段结构</h3><span class="faint">{{ current.fields.length }} 个字段</span></div>
            <div class="schema-fields">
              <span v-for="field in current.fields" :key="field.key" class="schema-field">
                <strong>{{ field.label }}</strong>
                <span class="mono">{{ field.key }}</span>
                <span class="chip chip-neutral">{{ fieldTypes.find((t) => t.value === field.type)?.label }}</span>
                <span v-if="field.required" class="required">必填</span>
                <span v-if="field.options?.length" class="field-options">{{ fieldOptionsText(field) }}</span>
              </span>
              <span v-if="!current.fields.length" class="faint">尚未定义字段，可点击「编辑结构」添加</span>
            </div>
          </div>

          <div class="card records-card">
            <div class="card-head"><h3 class="card-title">记录</h3><span class="faint">{{ records.length }} 条</span></div>
            <div v-if="detailLoading" class="state">加载中…</div>
            <div v-else-if="!records.length" class="state">暂无记录，点击「新增记录」创建第一条</div>
            <div v-else class="records-scroll">
              <table class="records-table">
                <thead>
                  <tr>
                    <th v-for="field in current.fields" :key="field.key">{{ field.label }}<span v-if="field.required" class="required">*</span></th>
                    <th>创建时间</th>
                    <th class="action-col">操作</th>
                  </tr>
                </thead>
                <tbody>
                  <tr v-for="record in records" :key="record.id" v-contextmenu="recordMenu(record)">
                    <td v-for="field in current.fields" :key="field.key">{{ displayValue(record.data[field.key], field) }}</td>
                    <td class="muted">{{ record.created_at?.slice(0, 16).replace('T', ' ') }}</td>
                    <td class="record-actions">
                      <button class="icon-btn small" title="附件" @click="attachmentRecordId = record.id"><Icon name="paperclip" :size="14" /></button>
                      <button v-if="canEditRecords" class="icon-btn small" title="编辑" @click="openRecordModal(record)"><Icon name="edit" :size="14" /></button>
                    </td>
                  </tr>
                </tbody>
              </table>
            </div>
          </div>
        </template>
        <div v-else class="card state detail-empty">
          <Icon name="grid" :size="32" />
          <p>选择左侧数据表，或新建一个业务数据表</p>
        </div>
      </section>
    </div>

    <Teleport to="body">
      <div v-if="tableModal" class="modal-backdrop" @mousedown.self="tableModal = false">
        <div class="modal table-modal">
          <div class="modal-head">
            <h2>{{ current ? '编辑数据结构' : '新建数据表' }}</h2>
            <button class="icon-btn" @click="tableModal = false"><Icon name="x" :size="16" /></button>
          </div>
          <div class="modal-body">
            <label class="field"><span>数据表名称 *</span><input v-model="tableForm.name" /></label>
            <label class="field"><span>描述</span><textarea v-model="tableForm.description" rows="2" /></label>
            <div class="field-editor">
              <div class="field-editor-head"><strong>字段（{{ tableForm.fields.length }}）</strong></div>
              <div v-for="(field, index) in tableForm.fields" :key="field.key" class="field-row">
                <span class="field-label">{{ field.label }}<span class="mono">{{ field.key }}</span></span>
                <span class="chip chip-neutral">{{ fieldTypes.find((t) => t.value === field.type)?.label }}</span>
                <span v-if="field.required" class="required">必填</span>
                <button class="icon-btn small" title="上移" @click="moveField(index, -1)">↑</button>
                <button class="icon-btn small" title="下移" @click="moveField(index, 1)">↓</button>
                <button class="icon-btn small danger-hover" title="删除" @click="removeField(index)"><Icon name="x" :size="14" /></button>
              </div>
              <div class="new-field-grid">
                <input v-model="fieldDraft.label" placeholder="显示名，如：合同金额" />
                <input v-model="fieldDraft.key" placeholder="字段标识，如：amount" />
                <select v-model="fieldDraft.type">
                  <option v-for="type in fieldTypes" :key="type.value" :value="type.value">{{ type.label }}</option>
                </select>
                <label class="check"><input v-model="fieldDraft.required" type="checkbox" />必填</label>
                <input
                  v-if="fieldDraft.type === 'select'"
                  :value="(fieldDraft.options || []).join(',')"
                  placeholder="选项，逗号分隔，如：A,B,C"
                  @input="fieldDraft.options = ($event.target as HTMLInputElement).value.split(',').map((s) => s.trim()).filter(Boolean)"
                />
                <button class="btn btn-sm" @click="addField"><Icon name="plus" :size="14" />添加字段</button>
              </div>
            </div>
          </div>
          <div class="modal-foot record-modal-actions">
            <button v-if="current" class="btn btn-danger danger-zone" @click="deleteTable"><Icon name="trash" :size="13" />删除数据表</button>
            <button class="btn" @click="tableModal = false">取消</button>
            <button class="btn btn-primary" :disabled="saving || !tableForm.name.trim()" @click="saveTable">保存结构</button>
          </div>
        </div>
      </div>
    </Teleport>

    <Teleport to="body">
      <div v-if="recordModal && current" class="modal-backdrop" @mousedown.self="recordModal = false">
        <div class="modal record-modal">
          <div class="modal-head">
            <h2>{{ editingRecordId ? '编辑记录' : '新增记录' }} · {{ current.name }}</h2>
            <button class="icon-btn" @click="recordModal = false"><Icon name="x" :size="16" /></button>
          </div>
          <div class="modal-body record-form">
            <label v-for="field in current.fields" :key="field.key" class="field">
              <span>{{ field.label }}<span v-if="field.required" class="required"> *</span><span class="mono faint">{{ field.key }}</span></span>
              <textarea v-if="field.type === 'textarea'" v-model="recordForm[field.key]" rows="3" />
              <select v-else-if="field.type === 'select'" v-model="recordForm[field.key]">
                <option value="">请选择</option>
                <option v-for="option in field.options" :key="option" :value="option">{{ option }}</option>
              </select>
              <label v-else-if="field.type === 'boolean'" class="check"><input v-model="recordForm[field.key]" type="checkbox" />是</label>
              <input v-else v-model.number="recordForm[field.key]" :type="inputType(field)" />
            </label>
            <div v-if="!current.fields.length" class="state">请先保存至少一个字段，再录入记录</div>
          </div>
          <div class="modal-foot record-modal-actions">
            <button v-if="editingRecordId" class="btn btn-danger danger-zone" @click="deleteEditingRecord"><Icon name="trash" :size="13" />删除记录</button>
            <button class="btn" @click="recordModal = false">取消</button>
            <button class="btn btn-primary" :disabled="saving || !current.fields.length" @click="saveRecord">保存记录</button>
          </div>
        </div>
      </div>
    </Teleport>

    <Teleport to="body"><div v-if="attachmentRecordId" class="modal-backdrop" @mousedown.self="attachmentRecordId = ''"><div class="modal wide"><div class="modal-head"><h2>记录附件</h2><button class="icon-btn" @click="attachmentRecordId = ''"><Icon name="x" /></button></div><div class="modal-body"><AttachmentPanel :resource-type="'data_record'" :resource-id="attachmentRecordId" title="数据记录附件" category="data_record" /></div></div></div></Teleport>
    <Transition name="toast"><div v-if="toast" class="toast">{{ toast }}</div></Transition>
  </div>
</template>

<style scoped>
.record-modal-actions { position: sticky; bottom: 0; background: var(--bg-surface); }
.danger-zone { margin-right: auto; }
.btn-danger { border-color: var(--danger); background: var(--danger-soft); color: var(--danger); }
.data-layout { display: grid; grid-template-columns: 250px minmax(0, 1fr); gap: 16px; align-items: start; }
.table-list { padding: 8px; }
.table-search { display: flex; align-items: center; gap: 7px; padding: 4px 8px 12px; color: var(--text-tertiary); }
.table-search input { width: 100%; border: 0; border-bottom: 1px solid var(--border); background: transparent; padding: 6px 0; color: var(--text-primary); outline: none; }
.table-item { display: flex; align-items: center; gap: 9px; width: 100%; border: 0; border-radius: var(--radius-md); background: transparent; padding: 10px 8px; text-align: left; color: var(--text-secondary); }
.table-item:hover { background: var(--bg-hover); }
.table-item.active { background: var(--accent-soft); color: var(--accent); }
.table-icon { display: grid; place-items: center; width: 28px; height: 28px; flex: none; border-radius: var(--radius-md); background: var(--bg-muted); }
.table-main { display: flex; flex: 1; flex-direction: column; min-width: 0; }
.table-name { font-weight: 600; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.table-meta { color: var(--text-tertiary); font-size: var(--text-xs); }
.table-detail { display: flex; flex-direction: column; gap: 14px; min-width: 0; }
.detail-head { display: flex; align-items: center; justify-content: space-between; gap: 14px; padding: 18px 20px; }
.detail-title { margin: 0; font-size: var(--text-xl); }
.detail-desc { margin: 5px 0 0; color: var(--text-secondary); font-size: var(--text-sm); }
.detail-actions { display: flex; flex-wrap: wrap; gap: 7px; }
.detail-actions .danger { color: var(--danger); }
.schema-fields { display: flex; flex-wrap: wrap; gap: 8px; padding: 12px 16px 16px; }
.schema-field { display: inline-flex; align-items: center; flex-wrap: wrap; gap: 6px; border: 1px solid var(--border-subtle); border-radius: var(--radius-md); background: var(--bg-subtle); padding: 7px 9px; font-size: var(--text-sm); }
.schema-field .mono, .mono { color: var(--text-tertiary); font-family: ui-monospace, monospace; font-size: 11px; }
.field-options { color: var(--text-tertiary); font-size: 11px; }
.required { color: var(--danger); font-size: 11px; }
.records-scroll { overflow: auto; }
.records-table { width: 100%; min-width: 700px; border-collapse: collapse; font-size: var(--text-sm); }
.records-table th { position: sticky; top: 0; background: var(--bg-subtle); color: var(--text-secondary); text-align: left; font-weight: 550; white-space: nowrap; }
.records-table th, .records-table td { padding: 10px 12px; border-bottom: 1px solid var(--border-subtle); }
.records-table td { max-width: 280px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.records-table tbody tr:hover { background: var(--bg-hover); }
.action-col { width: 80px; }
.record-actions { display: flex; gap: 4px; }
.icon-btn.small { width: 26px; height: 26px; }
.danger-hover:hover { color: var(--danger); }
.state { padding: 36px 16px; text-align: center; color: var(--text-tertiary); }
.detail-empty { min-height: 380px; display: grid; place-items: center; align-content: center; gap: 12px; }
.alert { margin-bottom: 14px; padding: 9px 12px; border-radius: var(--radius-md); background: var(--danger-soft); color: var(--danger); }
.modal-backdrop { position: fixed; inset: 0; z-index: 80; display: grid; place-items: center; padding: 20px; background: rgb(0 0 0 / 35%); }
.modal { width: min(620px, 100%); max-height: 88vh; overflow: auto; border: 1px solid var(--border); border-radius: var(--radius-xl); background: var(--bg-surface); box-shadow: var(--shadow-lg); }
.table-modal { width: min(760px, 100%); }
.modal-head, .modal-foot { display: flex; align-items: center; justify-content: space-between; padding: 16px 18px; }
.modal-head { border-bottom: 1px solid var(--border-subtle); }
.modal-head h2 { margin: 0; font-size: var(--text-lg); }
.modal-body { display: flex; flex-direction: column; gap: 14px; padding: 18px; }
.modal-foot { justify-content: flex-end; gap: 8px; border-top: 1px solid var(--border-subtle); }
.field { display: flex; flex-direction: column; gap: 6px; color: var(--text-secondary); font-size: var(--text-sm); }
.field input, .field select, .field textarea { width: 100%; border: 1px solid var(--border); border-radius: var(--radius-md); background: var(--bg-surface); padding: 8px 10px; color: var(--text-primary); font-family: inherit; font-size: var(--text-sm); }
.field-editor { border: 1px solid var(--border-subtle); border-radius: var(--radius-lg); padding: 12px; }
.field-editor-head { margin-bottom: 8px; }
.field-row { display: flex; align-items: center; gap: 7px; border-bottom: 1px solid var(--border-subtle); padding: 7px 0; }
.field-label { display: flex; flex: 1; gap: 8px; }
.new-field-grid { display: grid; grid-template-columns: 1.1fr 1fr 120px auto; gap: 8px; margin-top: 12px; }
.new-field-grid > input, .new-field-grid > select { min-width: 0; border: 1px solid var(--border); border-radius: var(--radius-md); background: var(--bg-surface); padding: 7px 9px; color: var(--text-primary); }
.new-field-grid > input:last-of-type, .new-field-grid > button { grid-column: 1 / -1; }
.check { display: inline-flex; align-items: center; gap: 6px; font-size: var(--text-sm); color: var(--text-secondary); }
.record-form { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 14px; }
.record-form .field:has(textarea) { grid-column: 1 / -1; }
.toast { position: fixed; z-index: 100; bottom: 24px; left: 50%; transform: translateX(-50%); border-radius: var(--radius-full); background: var(--text-primary); padding: 8px 18px; color: var(--bg-surface); box-shadow: var(--shadow-md); }
@media (max-width: 1100px) { .data-layout { grid-template-columns: 1fr; } .table-list { display: flex; flex-wrap: wrap; gap: 6px; } .table-search { width: 100%; } .record-form { grid-template-columns: 1fr; } }
</style>
