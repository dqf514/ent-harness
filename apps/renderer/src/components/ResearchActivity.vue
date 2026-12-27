<script setup lang="ts">
import { ref, watch } from 'vue'
import Icon from './Icon.vue'
import type { ResearchActivity } from './researchTypes'

const props = defineProps<{ activities: ResearchActivity[]; researching: boolean; elapsed: number }>()
const expanded = ref(''), collapsed = ref(!props.researching)
watch(() => props.researching, (running, previous) => {
  if (running) collapsed.value = false
  else if (previous) {
    collapsed.value = true
    expanded.value = ''
  }
})
function iconFor(activity: ResearchActivity): string {
  if (activity.type === 'thought') return 'sparkles'
  if (activity.type === 'skill') return 'cpu'
  if (activity.type === 'file') return 'file-text'
  if (activity.type === 'web') return 'search'
  if (activity.title.includes('reports')) return 'chart'
  if (activity.title.includes('sales')) return 'briefcase'
  if (activity.title.includes('people')) return 'users'
  if (activity.title.includes('kb_')) return 'library'
  return 'wrench'
}
function friendlyTitle(activity: ResearchActivity): string {
  if (activity.type === 'thought') return '思考'
  const title = activity.title.replace('mcp__ent__', '').replaceAll('_', ' ')
  if (activity.title === 'web_search') return '网页搜索'
  if (activity.title === 'web_fetch') return '网页获取'
  return title
}
function preview(activity: ResearchActivity): string {
  const text = activity.detail.replace(/\s+/g, ' ').trim()
  return text.length > 180 ? `${text.slice(0, 180)}…` : text
}
function statusLabel(status: string): string {
  return ({ in_progress: '执行中', completed: '完成', failed: '失败', pending: '等待' } as Record<string, string>)[status] || status
}
</script>

<template>
  <div class="activity-panel">
    <button class="activity-head" :title="collapsed ? '展开研究过程' : '折叠研究过程'" :aria-expanded="!collapsed" @click="collapsed = !collapsed"><span><Icon name="sparkles" :size="14" />研究过程</span><span class="activity-head-actions"><span v-if="researching" class="elapsed"><i />深度求索中，用时 {{ elapsed }} 秒…</span><span v-else>共 {{ activities.length }} 个步骤</span><span class="activity-collapse"><Icon name="chevron-down" :size="13" :class="{ rotated: collapsed }" /></span></span></button>
    <div v-if="!collapsed" class="activity-list">
      <div v-if="researching && !activities.length" class="activity-item activity-preparing">
        <span class="activity-icon"><Icon name="loader" :size="14" class="activity-spinner" /></span>
        <div class="activity-content preparing-content"><span class="activity-title"><b>正在理解任务并准备执行</b><i class="in_progress">进行中</i></span><span class="activity-preview">正在连接模型、读取会话上下文并准备内部工具；后续思考和调用步骤会在这里实时更新。</span></div>
      </div>
      <div v-for="activity in props.activities" :key="activity.id" class="activity-item" :class="activity.type">
        <span class="activity-icon"><Icon :name="iconFor(activity)" :size="14" /></span>
        <button class="activity-content" @click="expanded = expanded === activity.id ? '' : activity.id">
          <span class="activity-title"><b>{{ friendlyTitle(activity) }}</b><i :class="activity.status">{{ statusLabel(activity.status) }}</i></span>
          <span v-if="activity.detail" class="activity-preview">{{ preview(activity) }}</span>
          <span v-if="activity.rawInput && expanded !== activity.id" class="activity-input">{{ JSON.stringify(activity.rawInput).slice(0, 150) }}</span>
          <pre v-if="expanded === activity.id" class="activity-detail">{{ activity.detail || JSON.stringify(activity.rawInput, null, 2) }}</pre>
        </button>
      </div>
    </div>
  </div>
</template>

<style scoped>
.activity-panel { flex: none; max-height: 310px; overflow: hidden; border-bottom: 1px solid var(--border); background: var(--bg-subtle); }
.activity-head { display: flex; align-items: center; justify-content: space-between; width: 100%; padding: 10px 20px; border: 0; border-bottom: 1px solid var(--border-subtle); background: transparent; color: var(--text-tertiary); font-size: 10px; text-align: left; cursor: pointer; }
.activity-head:hover { background: var(--bg-hover); }
.activity-head > span:first-child { display: flex; align-items: center; gap: 6px; color: var(--accent); font-weight: 600; }
.activity-head-actions { display: flex; align-items: center; gap: 10px; }
.activity-collapse { display: inline-flex; align-items: center; gap: 3px; padding: 2px 5px; border: 0; border-radius: var(--radius-sm); background: transparent; color: var(--text-tertiary); font-size: 10px; }
.activity-collapse:hover { background: var(--bg-hover); color: var(--accent); }
.activity-collapse svg.rotated { transform: rotate(-90deg); }
.elapsed { display: flex; align-items: center; gap: 6px; color: var(--accent); }
.elapsed i { width: 5px; height: 5px; border-radius: 50%; background: var(--accent); animation: pulse 1.2s infinite; }
.activity-list { max-height: 270px; overflow-y: auto; padding: 8px 14px 12px 20px; }
.activity-item { position: relative; display: flex; gap: 9px; padding: 4px 0; }
.activity-item:not(:last-child):before { position: absolute; top: 26px; bottom: -6px; left: 11px; width: 1px; background: var(--border); content: ''; }
.activity-icon { position: relative; z-index: 1; width: 23px; height: 23px; display: grid; flex: none; place-items: center; border: 1px solid var(--border); border-radius: 6px; background: var(--bg-surface); color: var(--text-secondary); }
.activity-item.thought .activity-icon { color: var(--accent); }
.preparing-content { display: flex; flex-direction: column; }
.activity-spinner { animation: activity-spin 1.1s linear infinite; }
.activity-item.web .activity-icon { color: var(--success); }
.activity-content { flex: 1; min-width: 0; padding: 3px 5px; border: 0; background: transparent; text-align: left; }
.activity-title { display: flex; align-items: center; gap: 8px; }
.activity-title b { color: var(--text-secondary); font-size: 11px; font-weight: 600; }
.activity-title i { color: var(--text-tertiary); font-size: 9px; font-style: normal; }
.activity-title i.in_progress { color: var(--accent); }
.activity-title i.completed { color: var(--success); }
.activity-title i.failed { color: var(--danger); }
.activity-preview { display: block; margin-top: 4px; overflow: hidden; color: var(--text-tertiary); font-size: 10px; line-height: 1.6; text-overflow: ellipsis; white-space: nowrap; }
.activity-input { display: block; margin-top: 3px; overflow: hidden; color: var(--text-tertiary); font-family: var(--font-mono); font-size: 9px; text-overflow: ellipsis; white-space: nowrap; }
.activity-detail { max-height: 240px; overflow: auto; margin: 8px 0 4px; padding: 10px; border-radius: var(--radius-sm); background: var(--bg-surface); color: var(--text-secondary); font-family: var(--font-mono); font-size: 9px; line-height: 1.6; white-space: pre-wrap; word-break: break-word; }
@keyframes pulse { 50% { opacity: .35; } }
@keyframes activity-spin { to { transform: rotate(360deg); } }
</style>
