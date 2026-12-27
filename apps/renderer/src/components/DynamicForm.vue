<script setup lang="ts">
import { ref, watch } from 'vue'
import { api } from '../api/client'
import DetailField from './DetailField.vue'
import { formulaValue } from '../utils/form'

const props = defineProps<{ definition: any; modelValue: Record<string, any>; attachments: Record<string, File[]> }>()
const emit = defineEmits<{ 'update:modelValue': [value: Record<string, any>]; 'update:attachments': [value: Record<string, File[]>] }>()
const fields = ref<any[]>(props.definition?.form_schema || []), options = ref<Record<string, { value: string; label: string }[]>>({})
const values = ref<Record<string, any>>({ ...props.modelValue })

watch(() => props.definition?.id, async () => {
  fields.value = props.definition?.form_schema || []
  const next: Record<string, any> = {}
  for (const field of fields.value) next[field.key] = field.type === 'boolean' ? false : field.type === 'multiselect' || field.type === 'detail' || field.type === 'attachment' ? [] : field.type === 'number' || field.type === 'money' || field.type === 'duration' ? null : ''
  values.value = next
  emit('update:modelValue', { ...next })
  if (fields.value.length) options.value = await api<Record<string, any[]>>('/workflow/data-options', { method: 'POST', body: JSON.stringify(fields.value) })
}, { immediate: true })
watch(values, value => emit('update:modelValue', { ...value }), { deep: true })
function fieldOptions(field: any): { value: string; label: string }[] {
  if (options.value[field.key]) return options.value[field.key]
  return (field.options || field.data_source?.options || []).map((value: any) => ({ value: String(value), label: String(value) }))
}
function toggleMulti(field: any, option: string): void {
  const current = Array.isArray(values.value[field.key]) ? [...values.value[field.key]] : []
  values.value[field.key] = current.includes(option) ? current.filter(item => item !== option) : [...current, option]
}
function attachFiles(field: any, event: Event): void {
  const input = event.target as HTMLInputElement
  const files = Array.from(input.files || [])
  emit('update:attachments', { ...props.attachments, [field.key]: files })
  values.value[field.key] = files.map(file => file.name)
}
function updateAttachments(value: Record<string, File[]>): void { emit('update:attachments', value) }
</script>

<template>
  <div class="dynamic-form">
    <template v-for="field in fields" :key="field.key">
      <div v-if="field.type === 'description'" class="form-description" :style="{ gridColumn: `span ${field.width || 12}` }">{{ field.content || field.label }}</div>
      <div v-else class="dynamic-field" :style="{ gridColumn: `span ${field.width || 6}` }"><span class="dynamic-label">{{ field.label }}<i v-if="field.required"> *</i><small v-if="field.type === 'formula'">自动计算</small></span>
        <textarea v-if="field.type === 'textarea'" v-model="values[field.key]" rows="3" :required="field.required" />
        <input v-else-if="['text', 'location', 'bank_account'].includes(field.type)" v-model="values[field.key]" :required="field.required" />
        <input v-else-if="field.type === 'phone'" v-model="values[field.key]" type="tel" :required="field.required" />
        <input v-else-if="['number', 'money', 'duration'].includes(field.type)" v-model.number="values[field.key]" type="number" step="0.01" :required="field.required" />
        <input v-else-if="field.type === 'formula'" :value="formulaValue(field, values)" readonly />
        <input v-else-if="field.type === 'date'" v-model="values[field.key]" type="date" :required="field.required" />
        <input v-else-if="field.type === 'datetime'" v-model="values[field.key]" type="datetime-local" :required="field.required" />
        <select v-else-if="field.type === 'select'" v-model="values[field.key]" :required="field.required"><option value="">请选择</option><option v-for="option in fieldOptions(field)" :key="option.value" :value="option.value">{{ option.label }}</option></select>
        <label v-else-if="field.type === 'boolean'" class="check"><input v-model="values[field.key]" type="checkbox" />{{ field.label }}</label>
        <div v-else-if="field.type === 'multiselect'" class="multi-options"><label v-for="option in fieldOptions(field)" :key="option.value"><input type="checkbox" :checked="(values[field.key] || []).includes(option.value)" @change="toggleMulti(field, option.value)" />{{ option.label }}</label></div>
        <select v-else-if="['member', 'department', 'related_instance'].includes(field.type)" v-model="values[field.key]" :required="field.required"><option value="">请选择</option><option v-for="option in fieldOptions(field)" :key="option.value" :value="option.value">{{ option.label }}</option></select>
        <div v-else-if="field.type === 'attachment'" class="attachment-input"><input type="file" multiple :accept="field.accept" @change="attachFiles(field, $event)" /><small v-if="(values[field.key] || []).length">已选择 {{ values[field.key].length }} 个文件</small></div>
        <DetailField v-else-if="field.type === 'detail'" :field="field" :model-value="values[field.key] || []" :attachments="attachments" :options="options" @update:model-value="values[field.key] = $event" @update:attachments="updateAttachments" />
        <input v-else v-model="values[field.key]" />
      </div>
    </template>
  </div>
</template>

<style scoped>
.dynamic-form { display: grid; grid-template-columns: repeat(12, minmax(0, 1fr)); gap: 14px; }
.dynamic-field { display: flex; flex-direction: column; gap: 7px; min-width: 0; }
.dynamic-label { display: flex; align-items: center; gap: 5px; color: var(--text-secondary); font-size: 12px; }
.dynamic-label i { color: var(--danger); font-style: normal; }
.dynamic-label small { margin-left: auto; color: var(--text-tertiary); font-size: 10px; }
.dynamic-field input,.dynamic-field select,.dynamic-field textarea { width: 100%; min-height: 38px; padding: 8px 10px; border: 1px solid var(--border); border-radius: var(--radius-md); outline: 0; background: var(--bg-surface); color: var(--text-primary); }
.dynamic-field input:focus,.dynamic-field select:focus,.dynamic-field textarea:focus { border-color: var(--accent); box-shadow: 0 0 0 3px var(--accent-soft); }
.form-description { padding: 12px; border-radius: var(--radius-md); background: var(--bg-subtle); color: var(--text-secondary); font-size: 12px; line-height: 1.7; }
.check { display: flex; align-items: center; gap: 6px; }
.multi-options { display: flex; flex-wrap: wrap; gap: 8px; }
.multi-options label { display: flex; align-items: center; gap: 4px; color: var(--text-secondary); font-size: 11px; }
.attachment-input { display: flex; flex-direction: column; gap: 5px; }
.attachment-input small { color: var(--accent); }
.detail-editor { display: flex; flex-direction: column; gap: 9px; }
.detail-row { display: flex; align-items: flex-end; gap: 8px; padding: 9px; border-radius: var(--radius-md); background: var(--bg-subtle); }
.detail-row label { display: flex; flex: 1; flex-direction: column; gap: 4px; color: var(--text-tertiary); font-size: 10px; }
@media(max-width:760px) { .dynamic-field { grid-column: span 12 !important; } }
</style>
