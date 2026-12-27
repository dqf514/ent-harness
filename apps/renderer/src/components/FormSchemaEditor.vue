<script setup lang="ts">
import { onMounted, ref, watch } from 'vue'
import { api, ApiError } from '../api/client'
import DetailSchemaEditor from './DetailSchemaEditor.vue'
import Icon from './Icon.vue'
import { createExpenseDetailColumns, type FormField } from '../utils/form'

type Field = FormField
const props = defineProps<{ fields: Field[]; settings: Record<string, any> }>()
const emit = defineEmits<{ 'update:fields': [value: Field[]]; 'update:settings': [value: Record<string, any>]; 'apply-template': [template: any]; close: [] }>()
const tab = ref<'controls' | 'templates' | 'rules'>('controls'), maximized = ref(localStorage.getItem('ent.formdesigner.maximized') === '1')
const fields = ref<Field[]>(JSON.parse(JSON.stringify(props.fields))), settings = ref<Record<string, any>>({ ...props.settings })
const tables = ref<any[]>([]), users = ref<any[]>([]), companies = ref<any[]>([]), templates = ref<any[]>([]), tableFields = ref<Record<string, any[]>>({}), error = ref('')
const controlTypes = [
  ['text', '文本', 'T'], ['textarea', '多行文本', 'T≡'], ['number', '数字', '123'], ['money', '金额', '¥'],
  ['formula', '公式', 'ƒx'], ['date', '日期', '▣'], ['datetime', '日期时间', '▣'], ['duration', '时长', '◷'],
  ['select', '单选框', '◉'], ['multiselect', '多选框', '☷'], ['member', '成员', '♙'], ['department', '部门', '⌘'],
  ['location', '位置', '⌖'], ['attachment', '附件', '⌕'], ['related_instance', '关联申请单', '▤'], ['detail', '明细', '▦'],
  ['description', '说明文字', '▤'], ['phone', '手机号', '☎'], ['bank_account', '收款账户', '▭'],
]
const typeLabels = Object.fromEntries(controlTypes.map(([type, label]) => [type, label]))
const defaults = { visible_user_ids: [], submit_user_ids: [], allow_delegate: false, allow_edit_approver: false, allow_cancel: true, empty_assignee: 'fallback', fallback_user_id: '', repeat_approval: 'first_only', require_comment_approve: false, require_comment_reject: true, notify_publish: true, view_scope: 'related' }
settings.value = { ...defaults, ...settings.value }

watch(fields, value => emit('update:fields', JSON.parse(JSON.stringify(value))), { deep: true })
watch(settings, value => emit('update:settings', { ...value }), { deep: true })
watch(maximized, value => localStorage.setItem('ent.formdesigner.maximized', value ? '1' : '0'))
function addField(type: string): void {
  const key = `${type}_${Date.now().toString(36)}`
  const field: Field = { key, label: typeLabels[type] || '新字段', type, required: false, width: ['textarea', 'detail', 'attachment', 'description'].includes(type) ? 12 : 6 }
  if (type === 'select' || type === 'multiselect') field.data_source = { type: 'static', options: [] }
  if (type === 'member' || type === 'department' || type === 'related_instance') field.data_source = { type }
  if (type === 'description') field.content = '请输入说明文字'
  if (type === 'detail') Object.assign(field, { fields: createExpenseDetailColumns(), min_rows: 0, max_rows: 50, show_summary: true })
  fields.value.push(field)
}
function removeField(index: number): void { fields.value.splice(index, 1) }
function moveField(index: number, delta: number): void { const target = index + delta; if (target < 0 || target >= fields.value.length) return; [fields.value[index], fields.value[target]] = [fields.value[target], fields.value[index]] }
function source(field: Field): any {
  if (!field.data_source) field.data_source = field.type === 'select' || field.type === 'multiselect' ? { type: 'static', options: field.options || [] } : { type: field.type }
  return field.data_source
}
function sourceType(field: Field): string { return source(field).type || 'static' }
function setSourceType(field: Field, type: string): void {
  const previous = source(field)
  field.data_source = type === 'static' ? { type, options: previous.options || field.options || [] } : type === 'table' ? { type, table_id: '', value_field: 'code', label_field: 'name' } : { type }
  if (type === 'table') loadTableFields(field)
}
async function loadTableFields(field: Field): Promise<void> {
  const id = source(field).table_id
  if (!id) return
  try { const result = await api<{ table: { fields: any[] } }>(`/data-tables/${id}`); tableFields.value[id] = result.table.fields } catch (exc) { error.value = exc instanceof ApiError ? exc.message : '读取数据表字段失败' }
}
function optionsText(field: Field): string { return (source(field).options || []).join('\n') }
function setOptionsText(field: Field, value: string): void { source(field).options = value.split('\n').map(item => item.trim()).filter(Boolean) }
function applyTemplate(template: any): void { emit('apply-template', template) }
onMounted(async () => {
  try {
    const [tableResult, userResult, orgResult, templateResult] = await Promise.all([api<{ items: any[] }>('/data-tables'), api<{ items: any[] }>('/chat/users'), api<{ companies: any[] }>('/iam/org'), api<{ items: any[] }>('/workflow/templates/catalog')])
    tables.value = tableResult.items; users.value = userResult.items; companies.value = orgResult.companies; templates.value = templateResult.items
  } catch (exc) { error.value = exc instanceof ApiError ? exc.message : '表单设计资源加载失败' }
})
</script>

<template>
  <div class="schema-editor" :class="{ maximized }">
    <header class="schema-header"><div><h2>申请表单设计</h2><p>控件、选项数据源、模板与审批规则使用同一份版本快照</p></div><div class="schema-header-actions"><button class="btn btn-sm" @click="maximized = !maximized"><Icon name="panel-right" :size="14" />{{ maximized ? '还原窗口' : '最大化' }}</button><button class="icon-btn" title="关闭表单设计" @click="emit('close')"><Icon name="x" :size="16" /></button></div></header>
    <div class="schema-tabs"><button :class="{ active: tab === 'controls' }" @click="tab = 'controls'">控件库</button><button :class="{ active: tab === 'templates' }" @click="tab = 'templates'">模板设置</button><button :class="{ active: tab === 'rules' }" @click="tab = 'rules'">规则设置</button><span>{{ fields.length }} 个字段</span></div>
    <div v-if="error" class="schema-error">{{ error }}</div>
    <div v-if="tab === 'controls'" class="schema-workspace">
      <aside class="control-library"><h3>控件库</h3><div class="control-grid"><button v-for="[type, label, icon] in controlTypes" :key="type" @click="addField(type)"><span>{{ icon }}</span><small>{{ label }}</small></button></div><p>点击控件添加到表单。字段宽度按 12 栅格设置，可最大化编辑。</p></aside>
      <main class="field-canvas"><div v-if="!fields.length" class="field-empty">从左侧控件库添加第一个字段</div><article v-for="(field, index) in fields" :key="`${field.key}-${index}`" class="field-card" :class="`width-${field.width || 6}`"><div class="field-card-head"><span class="field-type">{{ typeLabels[field.type] || field.type }}</span><input v-model="field.label" class="field-label" placeholder="字段显示名" /><input v-model="field.key" class="field-key" placeholder="字段标识" /><select v-model="field.width" title="字段宽度"><option :value="3">1/4</option><option :value="4">1/3</option><option :value="6">1/2</option><option :value="12">整行</option></select><label class="field-required"><input v-model="field.required" type="checkbox" />必填</label><div class="field-order"><button @click="moveField(index, -1)">↑</button><button @click="moveField(index, 1)">↓</button><button class="danger" @click="removeField(index)">×</button></div></div><div class="field-config"><template v-if="['select', 'multiselect'].includes(field.type)"><label>选项来源<select :value="sourceType(field)" @change="setSourceType(field, ($event.target as HTMLSelectElement).value)"><option value="static">静态选项</option><option value="table">内部数据表</option><option value="member">企业成员</option><option value="department">组织部门</option></select></label><template v-if="sourceType(field) === 'static'"><label>静态选项（每行一项）<textarea :value="optionsText(field)" rows="3" @input="setOptionsText(field, ($event.target as HTMLTextAreaElement).value)" /></label></template><template v-else-if="sourceType(field) === 'table'"><label>数据表<select v-model="source(field).table_id" @change="loadTableFields(field)"><option value="">请选择</option><option v-for="table in tables" :value="table.id">{{ table.name }}</option></select></label><label>值字段<select v-model="source(field).value_field"><option v-for="item in tableFields[source(field).table_id] || []" :value="item.key">{{ item.label }}（{{ item.key }}）</option></select></label><label>显示字段<select v-model="source(field).label_field"><option v-for="item in tableFields[source(field).table_id] || []" :value="item.key">{{ item.label }}（{{ item.key }}）</option></select></label></template></template><label v-else-if="field.type === 'formula'">公式（仅支持字段、数字与 + - * /）<input v-model="field.expression" placeholder="例如：quantity * price" /></label><label v-else-if="field.type === 'description'">说明文字<textarea v-model="field.content" rows="2" /></label><DetailSchemaEditor v-else-if="field.type === 'detail'" :field="field" @update:field="Object.assign(field, $event)" /><label v-else-if="field.type === 'attachment'">允许格式（可选）<input v-model="field.accept" placeholder="例如：.pdf,.docx,.jpg,.png" /></label><label v-else-if="field.type === 'duration'">时长单位<select><option>天</option><option>小时</option></select></label></div></article></main>
    </div>
    <div v-else-if="tab === 'templates'" class="template-settings"><div class="template-intro"><h3>从常见企业审批开始</h3><p>模板会替换当前字段、流程节点与规则，请先保存当前设计。</p></div><div class="template-cards"><button v-for="template in templates" :key="template.id" @click="applyTemplate(template)"><span class="template-icon"><Icon name="clipboard-check" :size="20" /></span><b>{{ template.name }}</b><p>{{ template.description }}</p><small>{{ template.category }} · {{ template.form_schema.length }} 个字段</small><i>使用模板 →</i></button></div></div>
    <div v-else class="rules-settings"><section><h3>可见与提交</h3><div class="rule-grid"><label>可见成员（空为全部）<select v-model="settings.visible_user_ids" multiple><option v-for="user in users" :value="user.id">{{ user.display_name }}</option></select></label><label>允许提交成员（空为全部）<select v-model="settings.submit_user_ids" multiple><option v-for="user in users" :value="user.id">{{ user.display_name }}</option></select></label><label>查看范围<select v-model="settings.view_scope"><option value="related">申请人、审批人与管理员</option><option value="all">全员可查看</option></select></label><label class="rule-check"><input v-model="settings.allow_delegate" type="checkbox" />允许代他人提交申请</label></div></section><section><h3>审批人与异常处理</h3><div class="rule-grid"><label>审批人为空时<select v-model="settings.empty_assignee"><option value="fallback">转交给指定人员</option><option value="auto_approve">自动同意</option></select></label><label>异常回退人员<select v-model="settings.fallback_user_id"><option value="">申请人</option><option v-for="user in users" :value="user.id">{{ user.display_name }}</option></select></label><label>同一审批人重复审批<select v-model="settings.repeat_approval"><option value="first_only">仅首个节点需审批，其余自动同意</option><option value="all">每个节点都需要审批</option></select></label><label class="rule-check"><input v-model="settings.allow_edit_approver" type="checkbox" />提交时允许修改固定审批人</label></div></section><section><h3>操作约束</h3><div class="rule-checks"><label><input v-model="settings.allow_cancel" type="checkbox" />允许申请人撤销</label><label><input v-model="settings.require_comment_approve" type="checkbox" />通过时必须填写审批意见</label><label><input v-model="settings.require_comment_reject" type="checkbox" />驳回时必须填写审批意见</label><label><input v-model="settings.notify_publish" type="checkbox" />发布后通知可见成员</label></div></section></div>
  </div>
</template>

<style scoped>
.schema-editor { width: min(1120px, 96vw); height: min(82vh, 900px); display: flex; flex-direction: column; overflow: hidden; border: 1px solid var(--border); border-radius: var(--radius-xl); background: var(--bg-surface); box-shadow: var(--shadow-lg); }
.schema-editor.maximized { position: fixed; inset: 0; z-index: 200; width: 100vw; height: 100vh; max-width: none; max-height: none; border: 0; border-radius: 0; }
.schema-header { display: flex; align-items: center; justify-content: space-between; padding: 16px 20px; border-bottom: 1px solid var(--border); }
.schema-header-actions { display: flex; align-items: center; gap: 8px; }
.schema-header h2 { margin: 0; font-size: 18px; }
.schema-header p { margin: 4px 0 0; color: var(--text-tertiary); font-size: 11px; }
.schema-tabs { display: flex; gap: 4px; padding: 8px 20px; border-bottom: 1px solid var(--border-subtle); }
.schema-tabs button { padding: 7px 13px; border: 0; border-radius: var(--radius-md); background: transparent; color: var(--text-secondary); }
.schema-tabs button.active { background: var(--accent-soft); color: var(--accent); }
.schema-tabs > span { margin-left: auto; align-self: center; color: var(--text-tertiary); font-size: 11px; }
.schema-workspace { flex: 1; display: grid; grid-template-columns: 230px minmax(0, 1fr); min-height: 0; }
.control-library { padding: 16px 14px; overflow-y: auto; border-right: 1px solid var(--border); background: var(--bg-subtle); }
.control-library h3 { margin: 0 0 12px; font-size: 13px; }
.control-grid { display: grid; grid-template-columns: repeat(3, 1fr); gap: 7px; }
.control-grid button { height: 64px; display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 6px; border: 1px solid transparent; border-radius: var(--radius-md); background: transparent; color: var(--text-secondary); }
.control-grid button:hover { border-color: var(--border); background: var(--bg-surface); color: var(--accent); }
.control-grid button > span { font-size: 18px; }
.control-grid small { font-size: 10px; }
.control-library > p { margin-top: 18px; color: var(--text-tertiary); font-size: 10px; line-height: 1.7; }
.field-canvas { display: grid; grid-template-columns: repeat(12, minmax(0, 1fr)); align-content: start; gap: 10px; overflow-y: auto; padding: 14px; }
.field-card { grid-column: span 12; padding: 11px; border: 1px solid var(--border); border-radius: var(--radius-md); background: var(--bg-surface); }
.field-card.width-3 { grid-column: span 3; }
.field-card.width-4 { grid-column: span 4; }
.field-card.width-6 { grid-column: span 6; }
.field-card.width-12 { grid-column: span 12; }
.field-card-head { display: flex; align-items: center; gap: 7px; }
.field-type { flex: none; padding: 3px 6px; border-radius: var(--radius-sm); background: var(--accent-soft); color: var(--accent); font-size: 10px; }
.field-label { flex: 1; min-width: 90px; font-weight: 600; }
.field-key { width: 135px; color: var(--text-tertiary); font-family: var(--font-mono); font-size: 10px; }
.field-label,.field-key,.field-card-head select { height: 29px; padding: 0 7px; border: 1px solid var(--border); border-radius: var(--radius-sm); background: var(--bg-surface); color: var(--text-primary); }
.field-required { display: flex; align-items: center; gap: 3px; color: var(--text-secondary); font-size: 10px; }
.field-order { display: flex; }
.field-order button { width: 24px; height: 26px; border: 0; background: transparent; color: var(--text-tertiary); }
.field-order .danger { color: var(--danger); }
.field-config { margin-top: 10px; padding-top: 10px; border-top: 1px dashed var(--border); }
.field-config label { display: flex; flex-direction: column; gap: 5px; margin-top: 7px; color: var(--text-secondary); font-size: 10px; }
.field-config input,.field-config select,.field-config textarea { width: 100%; padding: 7px; border: 1px solid var(--border); border-radius: var(--radius-sm); background: var(--bg-surface); color: var(--text-primary); }
.field-empty { grid-column: 1/-1; padding: 80px 20px; color: var(--text-tertiary); text-align: center; }
.template-settings,.rules-settings { flex: 1; overflow-y: auto; padding: 22px; }
.template-intro h3,.rules-settings h3 { margin: 0 0 6px; font-size: 15px; }
.template-intro p,.rules-settings p { color: var(--text-tertiary); font-size: 11px; }
.template-cards { display: grid; grid-template-columns: repeat(auto-fill, minmax(230px, 1fr)); gap: 12px; margin-top: 20px; }
.template-cards > button { position: relative; min-height: 160px; padding: 18px; border: 1px solid var(--border); border-radius: var(--radius-lg); background: var(--bg-surface); text-align: left; }
.template-cards > button:hover { border-color: var(--accent); box-shadow: var(--shadow-sm); }
.template-icon { display: inline-grid; width: 34px; height: 34px; place-items: center; margin-bottom: 12px; border-radius: 10px; background: var(--accent-soft); color: var(--accent); }
.template-cards b { display: block; margin-bottom: 7px; }
.template-cards p { min-height: 36px; margin: 0 0 10px; color: var(--text-secondary); font-size: 11px; line-height: 1.6; }
.template-cards small { color: var(--text-tertiary); font-size: 10px; }
.template-cards i { position: absolute; right: 16px; bottom: 15px; color: var(--accent); font-size: 10px; font-style: normal; }
.rules-settings section { margin-bottom: 24px; padding-bottom: 18px; border-bottom: 1px solid var(--border-subtle); }
.rule-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 16px 28px; margin-top: 15px; }
.rule-grid > label { display: flex; flex-direction: column; gap: 7px; color: var(--text-secondary); font-size: 12px; }
.rule-grid select { min-height: 35px; padding: 6px 9px; border: 1px solid var(--border); border-radius: var(--radius-md); background: var(--bg-surface); color: var(--text-primary); }
.rule-grid select[multiple] { height: 110px; }
.rule-check,.rule-checks label { display: flex; align-items: center; flex-direction: row!important; gap: 7px; color: var(--text-secondary); font-size: 12px; }
.rule-checks { display: grid; grid-template-columns: repeat(2, 1fr); gap: 14px; margin-top: 15px; }
.schema-error { margin: 10px 20px 0; padding: 9px; border-radius: var(--radius-md); background: var(--danger-soft); color: var(--danger); font-size: 11px; }
@media(max-width:900px) { .schema-workspace { grid-template-columns: 180px minmax(0,1fr); }.field-card.width-3,.field-card.width-4,.field-card.width-6 { grid-column: span 12; }.rule-grid { grid-template-columns: 1fr; }.field-card-head { flex-wrap: wrap; } }
</style>
