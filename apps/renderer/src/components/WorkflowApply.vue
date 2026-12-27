<script setup lang="ts">
import { computed, ref } from 'vue'
import { api, ApiError, getApiBase, getToken } from '../api/client'
import DynamicForm from './DynamicForm.vue'
import Icon from './Icon.vue'
import { emptyCell } from '../utils/form'

interface Definition {
  id: string; name: string; description: string; category: string; status: string
  form_schema?: any[]; settings?: Record<string, any>
  graph: { nodes?: Array<{ id: string; type: string; config?: Record<string, any> }>; edges?: unknown[] }
}
const props = defineProps<{ definitions: Definition[]; assignableUsers: Array<{ id: string; display_name: string }> }>()
const emit = defineEmits<{ submitted: [detail: any, failedAttachments: string[]]; design: [] }>()
const selectedId = ref(''), title = ref(''), onBehalfOf = ref(''), amount = ref(0), submitting = ref(false), error = ref('')
const formData = ref<Record<string, any>>({}), attachments = ref<Record<string, File[]>>({})
const search = ref(''), viewMode = ref<'grid' | 'list'>(localStorage.getItem('workspace.workflow.apply.view') === 'list' ? 'list' : 'grid')
const favoriteIds = ref<string[]>(readIds('workspace.workflow.apply.favorites')), recentIds = ref<string[]>(readIds('workspace.workflow.apply.recent'))
let savedSnapshot = ''
function readIds(key: string): string[] { try { const value = JSON.parse(localStorage.getItem(key) || '[]'); return Array.isArray(value) ? value.filter(item => typeof item === 'string') : [] } catch { return [] } }
const published = computed(() => props.definitions.filter(item => item.status === 'published'))
const selected = computed(() => published.value.find(item => item.id === selectedId.value) || null)
const fields = computed(() => selected.value?.form_schema || [])
const filtered = computed(() => {
  const query = search.value.trim().toLowerCase()
  return published.value.filter(item => !query || `${item.name} ${item.description} ${item.category}`.toLowerCase().includes(query))
})
const groups = computed(() => {
  const map = new Map<string, Definition[]>()
  for (const item of filtered.value) { const category = item.category || '通用'; map.set(category, [...(map.get(category) || []), item]) }
  return [...map.entries()].map(([category, items]) => ({ category, items }))
})
const favorites = computed(() => favoriteIds.value.map(id => published.value.find(item => item.id === id)).filter((item): item is Definition => Boolean(item)).slice(0, 6))
const recent = computed(() => recentIds.value.filter(id => !favoriteIds.value.includes(id)).map(id => published.value.find(item => item.id === id)).filter((item): item is Definition => Boolean(item)).slice(0, 5))
const flowNodes = computed(() => (selected.value?.graph.nodes || []).filter(node => !['start', 'end'].includes(node.type)))
const isDirty = computed(() => savedSnapshot !== JSON.stringify({ title: title.value, formData: formData.value, onBehalfOf: onBehalfOf.value, amount: amount.value }))
function persistView(): void { localStorage.setItem('workspace.workflow.apply.view', viewMode.value) }
function toggleFavorite(item: Definition): void {
  favoriteIds.value = favoriteIds.value.includes(item.id) ? favoriteIds.value.filter(id => id !== item.id) : [item.id, ...favoriteIds.value].slice(0, 30)
  localStorage.setItem('workspace.workflow.apply.favorites', JSON.stringify(favoriteIds.value))
}
function initialize(item: Definition): void {
  const next: Record<string, any> = {}
  for (const field of item.form_schema || []) next[field.key] = ['detail', 'attachment', 'multiselect'].includes(field.type) ? [] : emptyCell(field)
  formData.value = next; attachments.value = {}; title.value = ''; onBehalfOf.value = ''; amount.value = 0; error.value = ''
  savedSnapshot = JSON.stringify({ title: title.value, formData: formData.value, onBehalfOf: onBehalfOf.value, amount: amount.value })
}
function open(item: Definition): void {
  selectedId.value = item.id; recentIds.value = [item.id, ...recentIds.value.filter(id => id !== item.id)].slice(0, 10)
  localStorage.setItem('workspace.workflow.apply.recent', JSON.stringify(recentIds.value)); initialize(item)
}
function back(): void {
  if (isDirty.value && !window.confirm('当前申请尚未提交，确定返回流程目录并放弃已填写内容吗？')) return
  selectedId.value = ''; error.value = ''
}
function categoryIcon(category: string): string {
  if (/财务|费用|报销/.test(category)) return 'wallet'
  if (/人事|员工/.test(category)) return 'users'
  if (/销售|客户/.test(category)) return 'briefcase'
  if (/库存|采购/.test(category)) return 'package'
  return 'clipboard-check'
}
function relationLabel(node: { config?: Record<string, any> }): string {
  const relation = node.config?.apv_rel
  return relation === 'and' ? '会签' : relation === 'sequential' ? '依次' : relation === 'or' ? '或签' : ''
}
async function uploadAttachments(instanceId: string): Promise<string[]> {
  const failures: string[] = []
  for (const [fieldKey, files] of Object.entries(attachments.value)) {
    if (!files.length) continue
    try {
      const body = new FormData(); files.forEach(file => body.append('files', file))
      body.append('category', `form_${fieldKey}`); body.append('visibility', 'resource'); body.append('ai_index', 'false')
      const response = await fetch(`${getApiBase()}/attachments/workflow_instance/${instanceId}`, { method: 'POST', headers: { Authorization: `Bearer ${getToken()}` }, body })
      if (!response.ok) failures.push(fieldKey)
    } catch { failures.push(fieldKey) }
  }
  return failures
}
async function submit(): Promise<void> {
  if (!selected.value || !title.value.trim() || submitting.value) return
  submitting.value = true; error.value = ''
  try {
    const detail = await api<any>('/workflow/instances', { method: 'POST', body: JSON.stringify({
      definition_id: selected.value.id, title: title.value.trim(),
      form_data: fields.value.length ? formData.value : { amount: Number(amount.value || 0) },
      on_behalf_of: onBehalfOf.value || null,
    }) })
    const failures = await uploadAttachments(detail.instance.id)
    selectedId.value = ''; emit('submitted', detail, failures)
  } catch (exc) { error.value = exc instanceof ApiError ? exc.message : '申请提交失败，请检查表单内容' } finally { submitting.value = false }
}
</script>

<template>
  <div class="apply-workspace">
    <template v-if="!selected">
      <div class="catalog-hero"><div><h2>发起申请</h2><p>选择需要办理的业务，按流程指引填写并提交审批。</p></div><div class="catalog-tools"><label><Icon name="search" :size="15" /><input v-model="search" placeholder="搜索流程名称、分类或用途" /></label><span class="view-switch"><button :class="{ active: viewMode === 'grid' }" title="卡片视图" @click="viewMode = 'grid'; persistView()"><Icon name="layout-grid" :size="15" /></button><button :class="{ active: viewMode === 'list' }" title="列表视图" @click="viewMode = 'list'; persistView()"><Icon name="library" :size="15" /></button></span></div></div>
      <div v-if="!search && (favorites.length || recent.length)" class="catalog-shortcuts"><section v-if="favorites.length"><h3><Icon name="star" :size="14" />常用流程</h3><div><button v-for="item in favorites" :key="item.id" @click="open(item)"><Icon :name="categoryIcon(item.category)" :size="15" />{{ item.name }}</button></div></section><section v-if="recent.length"><h3><Icon name="clock" :size="14" />最近使用</h3><div><button v-for="item in recent" :key="item.id" @click="open(item)"><Icon :name="categoryIcon(item.category)" :size="15" />{{ item.name }}</button></div></section></div>
      <div v-if="!published.length" class="catalog-empty"><Icon name="git-branch" :size="30" /><h3>暂无可发起的流程</h3><p>流程模板发布后，会按分类显示在这里。</p><button class="btn btn-primary" @click="emit('design')">前往流程设计</button></div>
      <div v-else-if="!groups.length" class="catalog-empty"><Icon name="search" :size="28" /><h3>没有匹配的流程</h3><p>尝试搜索其他名称或清空搜索条件。</p><button class="btn" @click="search = ''">清空搜索</button></div>
      <section v-for="group in groups" :key="group.category" class="catalog-group"><header><h3>{{ group.category }}</h3><span>{{ group.items.length }}</span><i /></header><div :class="viewMode === 'grid' ? 'process-grid' : 'process-list'"><article v-for="item in group.items" :key="item.id" class="process-card"><button class="process-main" data-testid="apply-process" @click="open(item)"><span class="process-icon"><Icon :name="categoryIcon(item.category)" :size="22" /></span><span class="process-copy"><b>{{ item.name }}</b><small>{{ item.description || '按流程填写申请并提交审批' }}</small><i>{{ item.form_schema?.length || 0 }} 个表单项 · {{ (item.graph.nodes || []).length }} 个节点</i></span><Icon name="arrow-right" :size="15" /></button><button class="favorite-button" :class="{ active: favoriteIds.includes(item.id) }" :title="favoriteIds.includes(item.id) ? '取消常用' : '设为常用'" @click="toggleFavorite(item)"><Icon name="star" :size="15" /></button></article></div></section>
    </template>

    <template v-else>
      <div class="apply-form-head"><button class="btn btn-ghost" @click="back"><Icon name="arrow-left" :size="15" />返回流程目录</button><div><span class="process-icon"><Icon :name="categoryIcon(selected.category)" :size="20" /></span><span><h2>{{ selected.name }}</h2><p>{{ selected.description || '请完整填写申请内容，提交后将按流程进入审批。' }}</p></span></div><button class="btn btn-primary" :disabled="submitting || !title.trim()" data-testid="submit-application" @click="submit"><Icon name="arrow-up" :size="14" />{{ submitting ? '正在提交…' : '提交申请' }}</button></div>
      <div v-if="error" class="apply-error">{{ error }}</div>
      <div class="apply-form-layout">
        <main class="apply-form-card"><div class="form-section-head"><h3>申请内容</h3><span>带 * 为必填项，明细金额由系统复核</span></div><div class="apply-basic"><label><span>申请标题 *</span><input v-model="title" maxlength="300" placeholder="例如：12 月差旅报销" /></label><label v-if="selected.settings?.allow_delegate"><span>代他人提交（可选）</span><select v-model="onBehalfOf"><option value="">不代提，由本人提交</option><option v-for="user in assignableUsers" :key="user.id" :value="user.id">{{ user.display_name }}</option></select></label><label v-if="!fields.length"><span>金额</span><input v-model.number="amount" type="number" /></label></div><DynamicForm v-if="fields.length" :key="selected.id" :definition="selected" v-model:model-value="formData" v-model:attachments="attachments" /><div class="apply-bottom-actions"><button class="btn" @click="back">取消</button><button class="btn btn-primary" :disabled="submitting || !title.trim()" @click="submit">{{ submitting ? '正在提交…' : '提交申请' }}</button></div></main>
        <aside class="apply-flow-card"><span class="flow-eyebrow">流程预览</span><h3>{{ selected.name }}</h3><div class="flow-meta"><span><b>{{ fields.length }}</b>表单项</span><span><b>{{ flowNodes.length }}</b>处理节点</span></div><div class="flow-node-list"><div class="flow-node-item"><span class="flow-dot start" /><div><b>发起申请</b><small>提交后进入流程</small></div></div><div v-for="node in flowNodes" :key="node.id" class="flow-node-item"><span class="flow-dot" :class="node.type" /><div><b>{{ node.config?.title || node.id }}</b><small>{{ node.type === 'condition' ? '按申请内容选择分支' : node.type === 'cc' ? '自动抄送并继续' : relationLabel(node) || (node.type === 'handler' ? '办理' : '审批') }}</small></div></div><div class="flow-node-item"><span class="flow-dot end" /><div><b>流程完成</b><small>审批记录与附件完整保留</small></div></div></div><p class="flow-note"><Icon name="shield-check" :size="13" />实际路径按条件分支执行；处理人、表单和规则使用本次提交时的版本快照。</p></aside>
      </div>
    </template>
  </div>
</template>

<style scoped>
.apply-workspace { min-width: 0; }
.catalog-hero { display: flex; align-items: flex-end; justify-content: space-between; gap: 20px; margin-bottom: 18px; }
.catalog-hero h2,.apply-form-head h2 { margin: 0; font-size: 21px; }
.catalog-hero p,.apply-form-head p { margin: 5px 0 0; color: var(--text-tertiary); font-size: 12px; }
.catalog-tools { display: flex; align-items: center; gap: 8px; }
.catalog-tools > label { display: flex; align-items: center; gap: 7px; width: 300px; height: 36px; padding: 0 10px; border: 1px solid var(--border); border-radius: var(--radius-md); background: var(--bg-surface); color: var(--text-tertiary); }
.catalog-tools input { flex: 1; min-width: 0; border: 0; outline: 0; background: transparent; color: var(--text-primary); }
.view-switch { display: flex; padding: 3px; border: 1px solid var(--border); border-radius: var(--radius-md); background: var(--bg-surface); }
.view-switch button { display: grid; width: 28px; height: 27px; place-items: center; border: 0; border-radius: var(--radius-sm); background: transparent; color: var(--text-tertiary); }
.view-switch button.active { background: var(--accent-soft); color: var(--accent); }
.catalog-shortcuts { display: flex; flex-direction: column; gap: 10px; margin-bottom: 22px; padding: 12px 14px; border: 1px solid var(--border); border-radius: var(--radius-lg); background: var(--bg-surface); }
.catalog-shortcuts section { display: flex; align-items: center; gap: 14px; }
.catalog-shortcuts h3 { display: flex; align-items: center; gap: 5px; width: 74px; flex: none; margin: 0; color: var(--text-tertiary); font-size: 10px; font-weight: 500; }
.catalog-shortcuts section > div { display: flex; flex-wrap: wrap; gap: 6px; }
.catalog-shortcuts section button { display: flex; align-items: center; gap: 6px; padding: 5px 9px; border: 1px solid var(--border-subtle); border-radius: var(--radius-full); background: var(--bg-subtle); color: var(--text-secondary); font-size: 10px; }
.catalog-shortcuts section button:hover { border-color: var(--accent); color: var(--accent); }
.catalog-group { margin-bottom: 22px; }
.catalog-group > header { display: flex; align-items: center; gap: 8px; margin-bottom: 10px; }
.catalog-group h3 { margin: 0; font-size: 14px; }
.catalog-group header span { display: grid; min-width: 19px; height: 19px; place-items: center; border-radius: var(--radius-full); background: var(--bg-muted); color: var(--text-tertiary); font-size: 9px; }
.catalog-group header i { flex: 1; height: 1px; background: var(--border-subtle); }
.process-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(245px, 1fr)); gap: 11px; }
.process-list { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 8px; }
.process-card { position: relative; min-width: 0; border: 1px solid var(--border); border-radius: var(--radius-lg); background: var(--bg-surface); transition: border-color .15s, box-shadow .15s, transform .15s; }
.process-card:hover { border-color: var(--accent); box-shadow: var(--shadow-sm); transform: translateY(-1px); }
.process-main { display: flex; align-items: flex-start; gap: 12px; width: 100%; min-height: 126px; padding: 17px 15px; border: 0; border-radius: inherit; background: transparent; color: var(--text-primary); text-align: left; }
.process-icon { display: grid; flex: none; width: 40px; height: 40px; place-items: center; border-radius: 12px; background: var(--accent-soft); color: var(--accent); }
.process-copy { display: flex; flex: 1; min-width: 0; flex-direction: column; gap: 6px; }
.process-copy b { padding-right: 20px; font-size: 13px; }
.process-copy small { display: -webkit-box; overflow: hidden; color: var(--text-secondary); font-size: 10px; line-height: 1.5; -webkit-line-clamp: 2; -webkit-box-orient: vertical; }
.process-copy i { margin-top: auto; color: var(--text-tertiary); font-size: 9px; font-style: normal; }
.process-main > .ent-icon:last-child { align-self: center; color: var(--text-tertiary); }
.favorite-button { position: absolute; top: 10px; right: 9px; display: grid; width: 25px; height: 25px; place-items: center; border: 0; border-radius: var(--radius-sm); background: transparent; color: var(--text-tertiary); opacity: .45; }
.favorite-button.active,.process-card:hover .favorite-button { color: var(--warning); opacity: 1; }
.process-list .process-main { min-height: 86px; align-items: center; }
.process-list .process-copy i { margin-top: 0; }
.catalog-empty { padding: 70px 20px; border: 1px dashed var(--border); border-radius: var(--radius-lg); color: var(--text-tertiary); text-align: center; }
.catalog-empty .ent-icon { color: var(--accent); }
.catalog-empty h3 { margin: 12px 0 6px; color: var(--text-primary); }
.catalog-empty p { margin: 0 0 16px; }
.apply-form-head { display: flex; align-items: center; justify-content: space-between; gap: 18px; margin-bottom: 16px; }
.apply-form-head > div { display: flex; flex: 1; align-items: center; gap: 12px; min-width: 0; }
.apply-form-layout { display: grid; grid-template-columns: minmax(0, 1fr) 275px; align-items: start; gap: 14px; }
.apply-form-card,.apply-flow-card { border: 1px solid var(--border); border-radius: var(--radius-lg); background: var(--bg-surface); }
.apply-form-card { min-width: 0; padding: 18px; }
.form-section-head { display: flex; align-items: center; justify-content: space-between; margin-bottom: 16px; padding-bottom: 12px; border-bottom: 1px solid var(--border-subtle); }
.form-section-head h3 { margin: 0; font-size: 14px; }
.form-section-head span { color: var(--text-tertiary); font-size: 10px; }
.apply-basic { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 12px; margin-bottom: 16px; }
.apply-basic > label { display: flex; flex-direction: column; gap: 6px; color: var(--text-secondary); font-size: 11px; }
.apply-basic > label:first-child { grid-column: 1/-1; }
.apply-basic input,.apply-basic select { min-height: 38px; padding: 8px 10px; border: 1px solid var(--border); border-radius: var(--radius-md); background: var(--bg-surface); color: var(--text-primary); }
.apply-bottom-actions { display: flex; justify-content: flex-end; gap: 8px; margin-top: 20px; padding-top: 14px; border-top: 1px solid var(--border-subtle); }
.apply-flow-card { position: sticky; top: 12px; padding: 17px; }
.flow-eyebrow { color: var(--accent); font-size: 10px; font-weight: 600; }
.apply-flow-card h3 { margin: 6px 0 12px; font-size: 14px; }
.flow-meta { display: grid; grid-template-columns: 1fr 1fr; gap: 8px; margin-bottom: 16px; }
.flow-meta span { display: flex; flex-direction: column; gap: 3px; padding: 9px; border-radius: var(--radius-md); background: var(--bg-subtle); color: var(--text-tertiary); font-size: 9px; }
.flow-meta b { color: var(--text-primary); font-size: 16px; }
.flow-node-list { display: flex; flex-direction: column; }
.flow-node-item { position: relative; display: flex; gap: 10px; min-height: 54px; }
.flow-node-item:not(:last-child)::after { position: absolute; top: 16px; bottom: -2px; left: 5px; width: 1px; background: var(--border); content: ''; }
.flow-dot { z-index: 1; width: 11px; height: 11px; flex: none; margin-top: 3px; border: 2px solid var(--bg-surface); border-radius: 50%; background: var(--accent); box-shadow: 0 0 0 1px var(--accent); }
.flow-dot.start { background: var(--success); box-shadow: 0 0 0 1px var(--success); }
.flow-dot.end { background: var(--text-tertiary); box-shadow: 0 0 0 1px var(--text-tertiary); }
.flow-dot.condition { background: var(--warning); box-shadow: 0 0 0 1px var(--warning); }
.flow-node-item > div { display: flex; flex-direction: column; gap: 3px; }
.flow-node-item b { font-size: 11px; }
.flow-node-item small { color: var(--text-tertiary); font-size: 9px; }
.flow-note { display: flex; align-items: flex-start; gap: 6px; margin: 10px 0 0; padding: 10px; border-radius: var(--radius-md); background: var(--bg-subtle); color: var(--text-tertiary); font-size: 9px; line-height: 1.6; }
.apply-error { margin-bottom: 12px; padding: 10px 12px; border-radius: var(--radius-md); background: var(--danger-soft); color: var(--danger); font-size: 11px; }
@media(max-width:1050px) { .apply-form-layout { grid-template-columns: 1fr; }.apply-flow-card { position: static; }.flow-node-list { display: grid; grid-template-columns: repeat(3, 1fr); gap: 10px; }.flow-node-item::after { display: none; } }
@media(max-width:720px) { .catalog-hero,.apply-form-head { align-items: flex-start; flex-direction: column; }.catalog-tools { width: 100%; }.catalog-tools > label { flex: 1; width: auto; }.process-list { grid-template-columns: 1fr; }.apply-form-head > div { order: -1; }.apply-basic { grid-template-columns: 1fr; }.flow-node-list { grid-template-columns: 1fr; } }
</style>
