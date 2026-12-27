<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import Icon from './Icon.vue'
import { emptyCell, formulaValue, moneyText, type FormField } from '../utils/form'

const props = withDefaults(defineProps<{
  field: FormField
  modelValue: Record<string, any>[]
  attachments: Record<string, File[]>
  options: Record<string, Array<{ value: string; label: string }>>
}>(), { modelValue: () => [], attachments: () => ({}), options: () => ({}) })
const emit = defineEmits<{
  'update:modelValue': [value: Record<string, any>[]]
  'update:attachments': [value: Record<string, File[]>]
}>()
let sequence = 0
const rowIds = ref<string[]>([])
const columns = computed(() => props.field.fields || [])
const minRows = computed(() => Math.max(0, Number(props.field.min_rows || 0)))
const maxRows = computed(() => Math.max(minRows.value, Number(props.field.max_rows ?? 50)))
const summaries = computed(() => columns.value
  .filter(column => ['money', 'formula'].includes(column.type) && column.summary !== false)
  .map(column => ({
    key: column.key,
    label: column.label,
    total: props.modelValue.reduce((sum, row) => sum + (column.type === 'formula' ? formulaValue(column, row) : Number(row[column.key] || 0)), 0),
  })))

function newId(): string { sequence += 1; return `${Date.now().toString(36)}_${sequence}` }
function syncIds(length: number): void {
  while (rowIds.value.length < length) rowIds.value.push(newId())
  if (rowIds.value.length > length) rowIds.value = rowIds.value.slice(0, length)
}
watch(() => props.modelValue.length, syncIds, { immediate: true })
watch(() => props.field.key, () => { rowIds.value = []; syncIds(props.modelValue.length) })
watch(() => [props.field.required, minRows.value], () => {
  if (!props.modelValue.length && (props.field.required || minRows.value > 0)) addRow()
}, { immediate: true })
function newRow(): Record<string, any> {
  return Object.fromEntries(columns.value.map(column => [column.key, emptyCell(column)]))
}
function addRow(): void {
  if (props.modelValue.length >= maxRows.value) return
  rowIds.value.push(newId())
  emit('update:modelValue', [...props.modelValue, newRow()])
}
function removeRow(index: number): void {
  if (props.modelValue.length <= minRows.value) return
  const rowId = rowIds.value[index]
  rowIds.value.splice(index, 1)
  emit('update:modelValue', props.modelValue.filter((_row, rowIndex) => rowIndex !== index))
  const prefix = `${props.field.key}.${rowId}.`
  emit('update:attachments', Object.fromEntries(Object.entries(props.attachments).filter(([key]) => !key.startsWith(prefix))))
}
function setCell(index: number, key: string, value: unknown): void {
  emit('update:modelValue', props.modelValue.map((row, rowIndex) => rowIndex === index ? { ...row, [key]: value } : row))
}
function cellOptions(column: FormField): Array<{ value: string; label: string }> {
  const configured = props.options[`${props.field.key}.${column.key}`]
  if (configured) return configured
  return (column.options || column.data_source?.options || []).map((value: unknown) => ({ value: String(value), label: String(value) }))
}
function attachmentKey(index: number, column: FormField): string { return `${props.field.key}.${rowIds.value[index]}.${column.key}` }
function pendingFiles(index: number, column: FormField): File[] { return props.attachments[attachmentKey(index, column)] || [] }
function attachFiles(index: number, column: FormField, event: Event): void {
  const input = event.target as HTMLInputElement
  const files = Array.from(input.files || [])
  emit('update:attachments', { ...props.attachments, [attachmentKey(index, column)]: files })
  setCell(index, column.key, files.map(file => file.name))
  input.value = ''
}
</script>

<template>
  <div class="detail-field">
    <div v-if="!modelValue.length" class="detail-empty"><Icon name="library" :size="20" /><span>暂无明细，点击“添加一行”录入费用或物品</span></div>
    <div v-else class="detail-table-wrap">
      <table class="detail-table">
        <thead><tr><th class="sequence-column">序号</th><th v-for="column in columns" :key="column.key">{{ column.label }}<i v-if="column.required"> *</i></th><th class="row-actions">操作</th></tr></thead>
        <tbody>
          <tr v-for="(row, rowIndex) in modelValue" :key="rowIds[rowIndex] || rowIndex">
            <td class="sequence-column"><span>{{ rowIndex + 1 }}</span></td>
            <td v-for="column in columns" :key="column.key" :class="`cell-${column.type}`">
              <input v-if="['text', 'location', 'phone', 'bank_account'].includes(column.type)" :value="row[column.key]" :type="column.type === 'phone' ? 'tel' : 'text'" :placeholder="column.label" @input="setCell(rowIndex, column.key, ($event.target as HTMLInputElement).value)" />
              <textarea v-else-if="column.type === 'textarea'" :value="row[column.key]" rows="2" @input="setCell(rowIndex, column.key, ($event.target as HTMLTextAreaElement).value)" />
              <input v-else-if="['number', 'money', 'duration'].includes(column.type)" :value="row[column.key]" type="number" step="0.01" @input="setCell(rowIndex, column.key, ($event.target as HTMLInputElement).value === '' ? null : Number(($event.target as HTMLInputElement).value))" />
              <input v-else-if="column.type === 'formula'" class="formula-cell" :value="moneyText(formulaValue(column, row))" readonly title="根据本行字段自动计算，提交时由服务器复核" />
              <input v-else-if="column.type === 'date'" :value="row[column.key]" type="date" @input="setCell(rowIndex, column.key, ($event.target as HTMLInputElement).value)" />
              <input v-else-if="column.type === 'datetime'" :value="row[column.key]" type="datetime-local" @input="setCell(rowIndex, column.key, ($event.target as HTMLInputElement).value)" />
              <select v-else-if="['select', 'member', 'department', 'related_instance'].includes(column.type)" :value="row[column.key]" @change="setCell(rowIndex, column.key, ($event.target as HTMLSelectElement).value)"><option value="">请选择</option><option v-for="option in cellOptions(column)" :key="option.value" :value="option.value">{{ option.label }}</option></select>
              <label v-else-if="column.type === 'boolean'" class="detail-check"><input :checked="Boolean(row[column.key])" type="checkbox" @change="setCell(rowIndex, column.key, ($event.target as HTMLInputElement).checked)" /></label>
              <div v-else-if="column.type === 'attachment'" class="detail-attachment">
                <label class="attachment-picker"><Icon name="paperclip" :size="13" /><span>{{ pendingFiles(rowIndex, column).length ? `${pendingFiles(rowIndex, column).length} 个文件` : '选择文件' }}</span><input type="file" multiple :accept="column.accept" @change="attachFiles(rowIndex, column, $event)" /></label>
                <small v-if="pendingFiles(rowIndex, column).length" :title="pendingFiles(rowIndex, column).map(file => file.name).join('、')">{{ pendingFiles(rowIndex, column).map(file => file.name).join('、') }}</small>
              </div>
              <input v-else :value="row[column.key]" @input="setCell(rowIndex, column.key, ($event.target as HTMLInputElement).value)" />
            </td>
            <td class="row-actions"><button type="button" class="icon-btn" title="删除此行" :disabled="modelValue.length <= minRows" @click="removeRow(rowIndex)"><Icon name="trash" :size="14" /></button></td>
          </tr>
        </tbody>
      </table>
    </div>
    <div class="detail-footer">
      <button type="button" class="btn btn-sm detail-add" :disabled="modelValue.length >= maxRows" @click="addRow"><Icon name="plus" :size="14" />添加一行</button>
      <span class="row-limit">{{ modelValue.length }} / {{ maxRows }} 行</span>
      <div v-if="field.show_summary !== false && summaries.length" class="detail-summaries"><span v-for="summary in summaries" :key="summary.key">{{ summary.label }}合计 <b>¥ {{ moneyText(summary.total) }}</b></span></div>
    </div>
  </div>
</template>

<style scoped>
.detail-field { width: 100%; min-width: 0; }
.detail-empty { display: flex; align-items: center; justify-content: center; gap: 8px; min-height: 84px; border: 1px dashed var(--border); border-radius: var(--radius-md); background: var(--bg-subtle); color: var(--text-tertiary); font-size: 12px; }
.detail-table-wrap { max-width: 100%; overflow-x: auto; border: 1px solid var(--border); border-radius: var(--radius-md); }
.detail-table { width: 100%; min-width: 760px; border-collapse: collapse; table-layout: auto; }
.detail-table th { height: 36px; padding: 0 9px; border-bottom: 1px solid var(--border); background: var(--bg-subtle); color: var(--text-secondary); font-size: 11px; font-weight: 600; text-align: left; white-space: nowrap; }
.detail-table th i { color: var(--danger); font-style: normal; }
.detail-table td { min-width: 128px; padding: 7px; border-bottom: 1px solid var(--border-subtle); vertical-align: middle; }
.detail-table tr:last-child td { border-bottom: 0; }
.detail-table tbody tr:hover { background: var(--bg-subtle); }
.detail-table .sequence-column { width: 52px; min-width: 52px; text-align: center; }
.sequence-column span { display: inline-grid; width: 24px; height: 24px; place-items: center; border-radius: 50%; background: var(--bg-muted); color: var(--text-tertiary); font-size: 10px; font-variant-numeric: tabular-nums; }
.detail-table .row-actions { width: 54px; min-width: 54px; text-align: center; }
.detail-table input,.detail-table select,.detail-table textarea { width: 100%; min-width: 0; min-height: 32px; padding: 5px 7px; border: 1px solid var(--border); border-radius: var(--radius-sm); outline: 0; background: var(--bg-surface); color: var(--text-primary); font-size: 11px; }
.detail-table input:focus,.detail-table select:focus,.detail-table textarea:focus { border-color: var(--accent); box-shadow: 0 0 0 2px var(--accent-soft); }
.detail-table .formula-cell { background: var(--accent-soft); color: var(--accent); font-weight: 650; text-align: right; font-variant-numeric: tabular-nums; }
.cell-amount,.cell-price,.cell-quantity { min-width: 110px; }
.detail-check { display: flex; justify-content: center; }
.detail-check input { width: 16px; min-height: 16px; }
.detail-attachment { min-width: 130px; }
.attachment-picker { position: relative; display: flex; align-items: center; justify-content: center; gap: 4px; min-height: 30px; overflow: hidden; border: 1px dashed var(--border-strong); border-radius: var(--radius-sm); color: var(--accent); font-size: 10px; cursor: pointer; }
.attachment-picker input { position: absolute; inset: 0; opacity: 0; cursor: pointer; }
.detail-attachment small { display: block; margin-top: 3px; overflow: hidden; color: var(--text-tertiary); font-size: 9px; text-overflow: ellipsis; white-space: nowrap; }
.detail-footer { display: flex; align-items: center; gap: 10px; margin-top: 9px; }
.detail-add { border-style: dashed; }
.row-limit { color: var(--text-tertiary); font-size: 10px; }
.detail-summaries { display: flex; flex: 1; flex-wrap: wrap; justify-content: flex-end; gap: 8px 18px; color: var(--text-secondary); font-size: 11px; }
.detail-summaries b { margin-left: 5px; color: var(--accent); font-size: 13px; font-variant-numeric: tabular-nums; }
@media(max-width:760px) { .detail-footer { flex-wrap: wrap; }.detail-summaries { width: 100%; justify-content: flex-start; } }
</style>
