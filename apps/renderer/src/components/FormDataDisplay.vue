<script setup lang="ts">
import { moneyText, type FormField } from '../utils/form'

const props = defineProps<{ fields: FormField[]; values: Record<string, any> }>()
function display(value: unknown, field?: FormField): string {
  if (value === null || value === undefined || value === '' || (Array.isArray(value) && !value.length)) return '—'
  if (field?.type === 'boolean') return value ? '是' : '否'
  if (field?.type === 'money') return `¥ ${moneyText(value)}`
  if (field?.type === 'formula') return moneyText(value)
  if (Array.isArray(value)) return value.map(item => typeof item === 'object' && item ? ((item as any).name || JSON.stringify(item)) : String(item)).join('、')
  if (typeof value === 'object') return JSON.stringify(value)
  return String(value)
}
function detailRows(field: FormField): Record<string, any>[] { const value = props.values[field.key]; return Array.isArray(value) ? value : [] }
</script>

<template>
  <div class="form-data-display">
    <template v-if="fields.length">
      <section v-for="field in fields" :key="field.key" :class="{ 'full-row': ['detail', 'textarea', 'description'].includes(field.type) }">
        <template v-if="field.type === 'detail'">
          <h4>{{ field.label }}</h4>
          <div v-if="detailRows(field).length" class="readonly-detail-wrap"><table><thead><tr><th>序号</th><th v-for="column in field.fields || []" :key="column.key">{{ column.label }}</th></tr></thead><tbody><tr v-for="(row, index) in detailRows(field)" :key="index"><td>{{ index + 1 }}</td><td v-for="column in field.fields || []" :key="column.key">{{ display(row[column.key], column) }}</td></tr></tbody></table></div>
          <p v-else class="empty-value">暂无明细</p>
        </template>
        <template v-else-if="field.type === 'description'"><div class="readonly-description">{{ field.content || field.label }}</div></template>
        <template v-else><h4>{{ field.label }}</h4><p>{{ display(values[field.key], field) }}</p></template>
      </section>
    </template>
    <template v-else><section v-for="(value, key) in values" :key="key"><h4>{{ key }}</h4><p>{{ display(value) }}</p></section></template>
  </div>
</template>

<style scoped>
.form-data-display { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 0 22px; }
.form-data-display section { min-width: 0; padding: 9px 0; border-bottom: 1px dashed var(--border-subtle); }
.form-data-display .full-row { grid-column: 1/-1; }
.form-data-display h4 { margin: 0 0 5px; color: var(--text-tertiary); font-size: 10px; font-weight: 500; }
.form-data-display p { margin: 0; color: var(--text-primary); font-size: 12px; line-height: 1.65; white-space: pre-wrap; word-break: break-word; }
.readonly-detail-wrap { max-width: 100%; overflow-x: auto; border: 1px solid var(--border-subtle); border-radius: var(--radius-md); }
.readonly-detail-wrap table { width: 100%; min-width: 560px; border-collapse: collapse; }
.readonly-detail-wrap th,.readonly-detail-wrap td { padding: 8px 10px; border-bottom: 1px solid var(--border-subtle); font-size: 10px; text-align: left; }
.readonly-detail-wrap th { background: var(--bg-subtle); color: var(--text-secondary); }
.readonly-detail-wrap td { color: var(--text-primary); }
.readonly-detail-wrap tr:last-child td { border-bottom: 0; }
.empty-value { color: var(--text-tertiary)!important; }
.readonly-description { padding: 10px; border-radius: var(--radius-md); background: var(--bg-subtle); color: var(--text-secondary); font-size: 11px; line-height: 1.7; }
@media(max-width:640px) { .form-data-display { grid-template-columns: 1fr; } }
</style>
