<script setup lang="ts">
import { computed, ref } from 'vue'
import Icon from './Icon.vue'
import { createExpenseDetailColumns, type FormField } from '../utils/form'

const props = defineProps<{ field: FormField }>()
const emit = defineEmits<{ 'update:field': [value: FormField] }>()
const columnType = ref('text')
const columns = computed(() => props.field.fields || [])
const catalog = [
  ['text', '文本框'], ['textarea', '多行文本'], ['select', '下拉框'], ['number', '数量 / 数字'],
  ['money', '单价 / 金额'], ['formula', '行内公式'], ['date', '日期'], ['datetime', '日期时间'],
  ['boolean', '开关'], ['member', '成员'], ['department', '部门'], ['attachment', '附件'],
  ['phone', '手机号'], ['bank_account', '收款账户'], ['location', '地点'],
]
const labels = Object.fromEntries(catalog)
function update(patch: Partial<FormField>): void { emit('update:field', { ...props.field, ...patch }) }
function updateColumns(next: FormField[]): void { update({ fields: next }) }
function addColumn(): void {
  const index = columns.value.length + 1
  const key = `${columnType.value}_${index}`
  const column: FormField = { key, label: labels[columnType.value] || '新列', type: columnType.value, required: false }
  if (columnType.value === 'select') column.options = ['选项一', '选项二']
  if (columnType.value === 'formula') { column.expression = 'quantity * price'; column.precision = 2; column.summary = true }
  if (columnType.value === 'money') column.summary = true
  updateColumns([...columns.value, column])
}
function removeColumn(index: number): void {
  if (columns.value.length <= 1 || !window.confirm(`确认删除明细列“${columns.value[index].label}”？已发布的历史申请快照不受影响。`)) return
  updateColumns(columns.value.filter((_column, columnIndex) => columnIndex !== index))
}
function moveColumn(index: number, delta: number): void {
  const target = index + delta
  if (target < 0 || target >= columns.value.length) return
  const next = [...columns.value]
  ;[next[index], next[target]] = [next[target], next[index]]
  updateColumns(next)
}
function expenseTemplate(): void {
  if (columns.value.length && !window.confirm('使用费用清单模板会替换当前明细列，是否继续？')) return
  update({ fields: createExpenseDetailColumns(), required: true, show_summary: true, min_rows: 1, max_rows: props.field.max_rows ?? 50, width: 12 })
}
function optionsText(column: FormField): string { return (column.options || column.data_source?.options || []).join('\n') }
function setOptions(column: FormField, value: string): void { column.options = value.split('\n').map(item => item.trim()).filter(Boolean) }
</script>

<template>
  <div class="detail-schema">
    <div class="detail-schema-toolbar">
      <div><b>明细列与行规则</b><small>序号在填写时自动生成；公式按每一行计算，金额列可在底部汇总。</small></div>
      <button type="button" class="btn btn-sm" @click="expenseTemplate"><Icon name="clipboard-check" :size="14" />费用清单模板</button>
    </div>
    <div class="detail-rule-grid">
      <label>最少行数<input :value="field.min_rows ?? 0" type="number" min="0" max="200" @input="update({ min_rows: Number(($event.target as HTMLInputElement).value) })" /></label>
      <label>最多行数<input :value="field.max_rows ?? 50" type="number" min="1" max="200" @input="update({ max_rows: Number(($event.target as HTMLInputElement).value) })" /></label>
      <label class="summary-check"><input :checked="field.show_summary !== false" type="checkbox" @change="update({ show_summary: ($event.target as HTMLInputElement).checked })" />显示金额汇总</label>
    </div>
    <div class="detail-column-list">
      <article v-for="(column, index) in columns" :key="`${column.key}-${index}`" class="detail-column-card">
        <div class="detail-column-main">
          <span class="column-index">{{ index + 1 }}</span>
          <label>显示名称<input v-model="column.label" placeholder="例如：费用项目" /></label>
          <label>字段 key<input v-model="column.key" class="mono" placeholder="例如：name" /></label>
          <label>控件类型<select v-model="column.type"><option v-for="[type, label] in catalog" :key="type" :value="type">{{ label }}</option></select></label>
          <label class="column-check"><input v-model="column.required" type="checkbox" />必填</label>
          <label v-if="['money', 'formula'].includes(column.type)" class="column-check"><input v-model="column.summary" type="checkbox" />汇总</label>
          <div class="column-actions"><button type="button" title="上移" :disabled="index === 0" @click="moveColumn(index, -1)">↑</button><button type="button" title="下移" :disabled="index === columns.length - 1" @click="moveColumn(index, 1)">↓</button><button type="button" class="danger" title="删除列" @click="removeColumn(index)"><Icon name="trash" :size="13" /></button></div>
        </div>
        <div v-if="column.type === 'select'" class="column-extra"><label>下拉选项（每行一项）<textarea :value="optionsText(column)" rows="2" placeholder="差旅费&#10;办公费&#10;业务招待费" @input="setOptions(column, ($event.target as HTMLTextAreaElement).value)" /></label></div>
        <div v-else-if="column.type === 'formula'" class="column-extra formula-extra"><label>本行公式<input v-model="column.expression" placeholder="quantity * price" /></label><label>小数位<input v-model.number="column.precision" type="number" min="0" max="8" /></label><span>只读自动计算；可引用同一行的数量、单价等字段，服务端提交时重新计算。</span></div>
        <div v-else-if="column.type === 'attachment'" class="column-extra"><label>允许格式<input v-model="column.accept" placeholder=".pdf,image/*" /></label></div>
      </article>
    </div>
    <div class="add-column"><select v-model="columnType"><option v-for="[type, label] in catalog" :key="type" :value="type">{{ label }}</option></select><button type="button" class="btn btn-sm" @click="addColumn"><Icon name="plus" :size="14" />添加明细列</button></div>
    <div class="detail-preview-hint"><span>填写时固定包含</span><b>自动序号</b><Icon name="arrow-right" :size="12" /><span v-for="column in columns.slice(0, 5)" :key="column.key">{{ column.label }}</span><span v-if="columns.length > 5">等 {{ columns.length }} 列</span></div>
  </div>
</template>

<style scoped>
.detail-schema { margin-top: 10px; padding-top: 12px; border-top: 1px dashed var(--border); }
.detail-schema-toolbar { display: flex; align-items: center; justify-content: space-between; gap: 12px; }
.detail-schema-toolbar > div { display: flex; flex-direction: column; gap: 4px; }
.detail-schema-toolbar b { font-size: 12px; }
.detail-schema-toolbar small { color: var(--text-tertiary); font-size: 10px; }
.detail-rule-grid { display: grid; grid-template-columns: 120px 120px 1fr; gap: 10px; margin: 12px 0; }
.detail-rule-grid > label { display: flex; flex-direction: column; gap: 5px; color: var(--text-secondary); font-size: 10px; }
.detail-rule-grid .summary-check { flex-direction: row; align-items: center; justify-content: flex-end; }
.detail-column-list { display: flex; flex-direction: column; gap: 8px; }
.detail-column-card { padding: 9px; border: 1px solid var(--border-subtle); border-radius: var(--radius-md); background: var(--bg-subtle); }
.detail-column-main { display: grid; grid-template-columns: 24px minmax(120px, 1fr) minmax(120px, 1fr) 140px auto auto auto; align-items: end; gap: 8px; }
.column-index { display: grid; width: 22px; height: 30px; place-items: center; color: var(--text-tertiary); font-size: 10px; }
.detail-column-main > label,.column-extra > label { display: flex; flex-direction: column; gap: 4px; color: var(--text-secondary); font-size: 9px; }
.detail-column-main input,.detail-column-main select,.column-extra input,.column-extra textarea,.add-column select { width: 100%; min-height: 30px; padding: 5px 7px; border: 1px solid var(--border); border-radius: var(--radius-sm); background: var(--bg-surface); color: var(--text-primary); }
.detail-column-main .column-check { flex-direction: row; align-items: center; height: 30px; white-space: nowrap; }
.column-check input { width: auto; min-height: auto; }
.column-actions { display: flex; align-items: center; height: 30px; }
.column-actions button { width: 25px; height: 26px; padding: 0; border: 0; background: transparent; color: var(--text-tertiary); }
.column-actions button:disabled { opacity: .3; }
.column-actions .danger { color: var(--danger); }
.column-extra { margin: 8px 0 0 32px; }
.formula-extra { display: grid; grid-template-columns: minmax(180px, 1fr) 90px minmax(180px, 1.3fr); align-items: end; gap: 8px; }
.formula-extra > span { padding-bottom: 7px; color: var(--text-tertiary); font-size: 9px; line-height: 1.5; }
.mono { font-family: var(--font-mono); }
.add-column { display: flex; gap: 8px; margin-top: 10px; }
.add-column select { width: 180px; }
.detail-preview-hint { display: flex; align-items: center; gap: 7px; margin-top: 10px; overflow: hidden; color: var(--text-tertiary); font-size: 9px; white-space: nowrap; }
.detail-preview-hint b { color: var(--accent); }
@media(max-width:1100px) { .detail-column-main { grid-template-columns: 24px 1fr 1fr 130px; }.column-actions { grid-column: 2/-1; justify-content: flex-end; }.formula-extra { grid-template-columns: 1fr 90px; }.formula-extra > span { grid-column: 1/-1; } }
</style>
