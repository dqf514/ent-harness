<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, ref, watch } from 'vue'
import Icon from './Icon.vue'

interface AssigneeRule { type: 'user' | 'role' | 'tag' | 'initiator'; id?: string }
interface OptionItem { id: string; display_name?: string; name?: string; member_count?: number }
const props = withDefaults(defineProps<{
  assigneeIds?: string[]
  rules?: AssigneeRule[]
  users: OptionItem[]
  roles: OptionItem[]
  tags: OptionItem[]
  disabled?: boolean
  sequential?: boolean
}>(), { assigneeIds: () => [], rules: () => [], users: () => [], roles: () => [], tags: () => [], disabled: false, sequential: false })
const emit = defineEmits<{ save: [value: { assignee_ids: string[]; assignee_rules: AssigneeRule[] }] }>()
const pickerOpen = ref(false), activeTab = ref<AssigneeRule['type']>('user'), search = ref(''), searchRef = ref<HTMLInputElement | null>(null)
const draft = ref<AssigneeRule[]>([])
const tabs = [{ id: 'user', label: '人员', icon: 'users' }, { id: 'role', label: '角色', icon: 'shield-check' }, { id: 'tag', label: '标签', icon: 'bookmark' }, { id: 'initiator', label: '发起人', icon: 'user' }] as const
const typeLabels: Record<AssigneeRule['type'], string> = { user: '人员', role: '角色', tag: '标签', initiator: '动态' }
const normalized = computed(() => {
  const result: AssigneeRule[] = [], seen = new Set<string>()
  for (const rule of [...(props.rules || []), ...(props.assigneeIds || []).map(id => ({ type: 'user' as const, id }))]) {
    if (!['user', 'role', 'tag', 'initiator'].includes(rule.type)) continue
    const key = `${rule.type}:${rule.id || ''}`
    if (seen.has(key) || (rule.type !== 'initiator' && !rule.id)) continue
    seen.add(key); result.push({ type: rule.type, ...(rule.id ? { id: rule.id } : {}) })
  }
  return result
})
const sourceItems = computed(() => activeTab.value === 'user' ? props.users : activeTab.value === 'role' ? props.roles : activeTab.value === 'tag' ? props.tags : [])
const filteredItems = computed(() => {
  const query = search.value.trim().toLowerCase()
  return sourceItems.value.filter(item => !query || (item.display_name || item.name || '').toLowerCase().includes(query))
})
const selectedCount = computed(() => draft.value.length)
function option(rule: AssigneeRule): OptionItem | undefined {
  const items = rule.type === 'user' ? props.users : rule.type === 'role' ? props.roles : rule.type === 'tag' ? props.tags : []
  return items.find(item => item.id === rule.id)
}
function label(rule: AssigneeRule): string {
  if (rule.type === 'initiator') return '流程发起人'
  const item = option(rule)
  return item?.display_name || item?.name || '已失效来源'
}
function memberText(rule: AssigneeRule): string {
  if (!['role', 'tag'].includes(rule.type)) return ''
  const count = option(rule)?.member_count
  return count === undefined ? '' : `${count} 名启用成员`
}
function key(rule: AssigneeRule): string { return `${rule.type}:${rule.id || ''}` }
function selected(rule: AssigneeRule, list = draft.value): boolean { return list.some(item => key(item) === key(rule)) }
function commit(rules: AssigneeRule[]): void {
  emit('save', {
    assignee_rules: rules.map(rule => ({ type: rule.type, ...(rule.id ? { id: rule.id } : {}) })),
    assignee_ids: rules.filter(rule => rule.type === 'user' && rule.id).map(rule => rule.id!),
  })
}
function remove(rule: AssigneeRule): void { if (!props.disabled) commit(normalized.value.filter(item => key(item) !== key(rule))) }
function move(index: number, delta: number): void {
  const target = index + delta
  if (props.disabled || target < 0 || target >= normalized.value.length) return
  const next = [...normalized.value]; [next[index], next[target]] = [next[target], next[index]]; commit(next)
}
function open(): void {
  if (props.disabled) return
  draft.value = JSON.parse(JSON.stringify(normalized.value)); search.value = ''; activeTab.value = 'user'; pickerOpen.value = true
}
function close(): void { pickerOpen.value = false }
function toggle(rule: AssigneeRule): void {
  draft.value = selected(rule) ? draft.value.filter(item => key(item) !== key(rule)) : [...draft.value, rule]
}
function confirm(): void { commit(draft.value); close() }
function onKeydown(event: KeyboardEvent): void { if (event.key === 'Escape' && pickerOpen.value) close() }
watch(pickerOpen, async open => {
  if (open) { window.addEventListener('keydown', onKeydown); await nextTick(); searchRef.value?.focus() }
  else window.removeEventListener('keydown', onKeydown)
})
onBeforeUnmount(() => window.removeEventListener('keydown', onKeydown))
</script>

<template>
  <div class="assignee-selector">
    <div v-if="normalized.length" class="selected-sources">
      <div v-for="(rule, index) in normalized" :key="key(rule)" class="source-chip" :class="`source-${rule.type}`">
        <span class="source-type">{{ typeLabels[rule.type] }}</span>
        <span class="source-name" :title="label(rule)">{{ label(rule) }}</span>
        <small v-if="memberText(rule)">{{ memberText(rule) }}</small>
        <div v-if="sequential" class="source-order"><button type="button" title="上移" :disabled="disabled || index === 0" @click="move(index, -1)">↑</button><button type="button" title="下移" :disabled="disabled || index === normalized.length - 1" @click="move(index, 1)">↓</button></div>
        <button type="button" class="source-remove" title="移除" :disabled="disabled" @click="remove(rule)"><Icon name="x" :size="12" /></button>
      </div>
    </div>
    <button type="button" class="assignee-open" :disabled="disabled" data-testid="open-assignee-picker" @click="open"><Icon name="plus" :size="14" /><span>{{ normalized.length ? '添加或调整处理人' : '选择人员、角色或标签' }}</span><small>{{ normalized.length }} 项</small></button>
    <p class="assignee-help">{{ sequential ? '依次处理按以下来源顺序执行；角色和标签内部按姓名排序。' : '角色和标签在节点开始时展开，同一人员只生成一个任务；未选择时按空处理人规则执行。' }}</p>

    <Teleport to="body">
      <div v-if="pickerOpen" class="modal-backdrop assignee-backdrop" @mousedown.self="close">
        <section class="assignee-picker" role="dialog" aria-modal="true" aria-label="选择处理人">
          <header><div><h2>选择处理人</h2><p>可混合选择人员、角色、人员标签和发起人</p></div><button class="icon-btn" title="关闭" @click="close"><Icon name="x" :size="16" /></button></header>
          <div class="picker-layout">
            <aside><button v-for="item in tabs" :key="item.id" :class="{ active: activeTab === item.id }" @click="activeTab = item.id; search = ''"><Icon :name="item.icon" :size="15" /><span>{{ item.label }}</span><small>{{ item.id === 'user' ? users.length : item.id === 'role' ? roles.length : item.id === 'tag' ? tags.length : 1 }}</small></button></aside>
            <main>
              <div v-if="activeTab !== 'initiator'" class="picker-search"><Icon name="search" :size="15" /><input ref="searchRef" v-model="search" placeholder="按名称搜索" /></div>
              <div v-if="activeTab === 'initiator'" class="initiator-option"><button :class="{ selected: selected({ type: 'initiator' }) }" @click="toggle({ type: 'initiator' })"><span class="option-icon"><Icon name="user" :size="17" /></span><span><b>流程发起人</b><small>按实际提交或代提交人动态确定</small></span><Icon v-if="selected({ type: 'initiator' })" name="check-circle" :size="17" /></button></div>
              <div v-else class="picker-options">
                <button v-for="item in filteredItems" :key="item.id" :class="{ selected: selected({ type: activeTab, id: item.id }) }" :data-source-name="item.display_name || item.name" @click="toggle({ type: activeTab, id: item.id })">
                  <span class="option-check"><Icon v-if="selected({ type: activeTab, id: item.id })" name="check" :size="12" /></span>
                  <span class="option-name">{{ item.display_name || item.name }}</span>
                  <small v-if="activeTab !== 'user'" :class="{ empty: !item.member_count }">{{ item.member_count || 0 }} 名启用成员</small>
                </button>
                <div v-if="!filteredItems.length" class="picker-empty">{{ search ? '没有匹配的名称' : `暂无可选${tabs.find(item => item.id === activeTab)?.label}` }}</div>
              </div>
              <p v-if="activeTab === 'role' || activeTab === 'tag'" class="picker-note">节点开始时按当前成员生成任务；任务生成后再调整成员，不会改变历史待办。</p>
            </main>
            <aside class="draft-panel"><h3>已选 {{ selectedCount }} 项</h3><div v-for="rule in draft" :key="key(rule)" class="draft-item"><span>{{ typeLabels[rule.type] }}</span><b :title="label(rule)">{{ label(rule) }}</b><button title="移除" @click="toggle(rule)"><Icon name="x" :size="12" /></button></div><div v-if="!draft.length" class="picker-empty">尚未选择处理人</div></aside>
          </div>
          <footer><span>同一人员跨来源自动去重</span><div><button class="btn" @click="close">取消</button><button class="btn btn-primary" data-testid="confirm-assignees" @click="confirm">确认选择{{ selectedCount ? `（${selectedCount}）` : '' }}</button></div></footer>
        </section>
      </div>
    </Teleport>
  </div>
</template>

<style scoped>
.selected-sources { display: flex; flex-direction: column; gap: 6px; }
.source-chip { display: flex; align-items: center; gap: 5px; min-width: 0; min-height: 31px; padding: 4px 5px 4px 7px; border: 1px solid var(--border-subtle); border-radius: var(--radius-md); background: var(--bg-subtle); }
.source-type { flex: none; padding: 2px 4px; border-radius: 4px; background: var(--accent-soft); color: var(--accent); font-size: 9px; }
.source-tag .source-type { background: var(--success-soft); color: var(--success); }
.source-initiator .source-type { background: var(--warning-soft); color: var(--warning); }
.source-name { flex: 1; min-width: 0; overflow: hidden; color: var(--text-primary); font-size: 11px; text-overflow: ellipsis; white-space: nowrap; }
.source-chip small { flex: none; color: var(--text-tertiary); font-size: 8px; white-space: nowrap; }
.source-remove { display: grid; flex: none; width: 20px; height: 20px; place-items: center; border: 0; border-radius: 4px; background: transparent; color: var(--text-tertiary); }
.source-remove:hover { background: var(--danger-soft); color: var(--danger); }
.source-order { display: flex; }
.source-order button { width: 18px; padding: 0; border: 0; background: transparent; color: var(--text-tertiary); }
.source-order button:disabled { opacity: .25; }
.assignee-open { display: flex; align-items: center; justify-content: center; gap: 6px; width: 100%; min-height: 34px; margin-top: 7px; border: 1px dashed var(--border-strong); border-radius: var(--radius-md); background: transparent; color: var(--accent); font-size: 11px; }
.assignee-open small { color: var(--text-tertiary); }
.assignee-help { margin: 7px 0 0; color: var(--text-tertiary); font-size: 9px; line-height: 1.6; }
.assignee-backdrop { z-index: 220; }
.assignee-picker { display: flex; width: min(860px, 94vw); height: min(620px, 86vh); flex-direction: column; overflow: hidden; border: 1px solid var(--border); border-radius: var(--radius-xl); background: var(--bg-surface); box-shadow: var(--shadow-lg); }
.assignee-picker > header { display: flex; align-items: center; justify-content: space-between; padding: 17px 20px; border-bottom: 1px solid var(--border); }
.assignee-picker h2 { margin: 0; font-size: 18px; }
.assignee-picker header p { margin: 4px 0 0; color: var(--text-tertiary); font-size: 11px; }
.picker-layout { display: grid; grid-template-columns: 130px minmax(0, 1fr) 230px; flex: 1; min-height: 0; }
.picker-layout > aside { padding: 12px 9px; border-right: 1px solid var(--border-subtle); background: var(--bg-subtle); }
.picker-layout > aside > button { display: flex; align-items: center; gap: 8px; width: 100%; height: 37px; padding: 0 10px; border: 0; border-radius: var(--radius-md); background: transparent; color: var(--text-secondary); text-align: left; }
.picker-layout > aside > button.active { background: var(--accent-soft); color: var(--accent); }
.picker-layout > aside > button small { margin-left: auto; color: var(--text-tertiary); }
.picker-layout > main { min-width: 0; overflow-y: auto; padding: 14px; }
.picker-search { display: flex; align-items: center; gap: 7px; height: 36px; margin-bottom: 10px; padding: 0 10px; border: 1px solid var(--border); border-radius: var(--radius-md); color: var(--text-tertiary); }
.picker-search input { flex: 1; border: 0; outline: 0; background: transparent; color: var(--text-primary); }
.picker-options { display: flex; flex-direction: column; gap: 4px; }
.picker-options > button,.initiator-option > button { display: flex; align-items: center; gap: 10px; width: 100%; min-height: 43px; padding: 7px 10px; border: 1px solid transparent; border-radius: var(--radius-md); background: transparent; color: var(--text-primary); text-align: left; }
.picker-options > button:hover,.initiator-option > button:hover { background: var(--bg-subtle); }
.picker-options > button.selected,.initiator-option > button.selected { border-color: var(--accent); background: var(--accent-soft); }
.option-check { display: grid; flex: none; width: 17px; height: 17px; place-items: center; border: 1px solid var(--border-strong); border-radius: 5px; color: var(--accent-contrast); }
.selected .option-check { border-color: var(--accent); background: var(--accent); }
.option-name { flex: 1; min-width: 0; overflow: hidden; font-size: 12px; text-overflow: ellipsis; white-space: nowrap; }
.picker-options small { color: var(--text-tertiary); font-size: 10px; white-space: nowrap; }
.picker-options small.empty { color: var(--warning); }
.option-icon { display: grid; width: 30px; height: 30px; place-items: center; border-radius: var(--radius-md); background: var(--accent-soft); color: var(--accent); }
.initiator-option button > span:nth-child(2) { display: flex; flex: 1; flex-direction: column; gap: 3px; }
.initiator-option small { color: var(--text-tertiary); }
.picker-note { margin: 12px 4px; color: var(--text-tertiary); font-size: 10px; line-height: 1.6; }
.picker-layout > .draft-panel { overflow-y: auto; border-right: 0; border-left: 1px solid var(--border-subtle); background: var(--bg-surface); }
.draft-panel h3 { margin: 3px 5px 10px; font-size: 12px; }
.draft-item { display: flex; align-items: center; gap: 6px; padding: 7px 5px; border-bottom: 1px solid var(--border-subtle); }
.draft-item > span { color: var(--accent); font-size: 9px; }
.draft-item b { flex: 1; min-width: 0; overflow: hidden; font-size: 11px; font-weight: 500; text-overflow: ellipsis; white-space: nowrap; }
.draft-item button { border: 0; background: transparent; color: var(--text-tertiary); }
.picker-empty { padding: 36px 10px; color: var(--text-tertiary); font-size: 11px; text-align: center; }
.assignee-picker > footer { display: flex; align-items: center; justify-content: space-between; padding: 12px 20px; border-top: 1px solid var(--border); }
.assignee-picker > footer > span { color: var(--text-tertiary); font-size: 10px; }
.assignee-picker > footer > div { display: flex; gap: 8px; }
@media(max-width:760px) { .picker-layout { grid-template-columns: 96px minmax(0, 1fr); }.draft-panel { display: none; } }
</style>
