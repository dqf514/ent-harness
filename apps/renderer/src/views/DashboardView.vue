<script setup lang="ts">
import { computed } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import Icon from '../components/Icon.vue'
import ReportsView from './ReportsView.vue'
import SalesView from './SalesView.vue'
import WorkbenchView from './WorkbenchView.vue'

const route = useRoute(), router = useRouter()
const tabs = [{ id: 'overview', label: '工作台', icon: 'layout-grid' }, { id: 'reports', label: '经营报告', icon: 'chart' }, { id: 'sales', label: '销售经营', icon: 'briefcase' }] as const
const active = computed(() => tabs.some(tab => tab.id === route.query.tab) ? String(route.query.tab) : 'overview')
function select(id: string): void { void router.replace({ path: '/apps/dashboard', query: id === 'overview' ? {} : { tab: id } }) }
</script>

<template>
  <div class="dashboard-shell">
    <nav class="dashboard-tabs" aria-label="看板视图">
      <div><Icon name="chart" :size="17" /><b>企业看板</b><span>工作、经营与销售统一视图</span></div>
      <button v-for="tab in tabs" :key="tab.id" :class="{ active: active === tab.id }" @click="select(tab.id)"><Icon :name="tab.icon" :size="14" />{{ tab.label }}</button>
    </nav>
    <div class="dashboard-body">
      <WorkbenchView v-if="active === 'overview'" />
      <ReportsView v-else-if="active === 'reports'" />
      <SalesView v-else />
    </div>
  </div>
</template>

<style scoped>
.dashboard-shell { flex: 1; min-height: 0; display: flex; flex-direction: column; }
.dashboard-tabs { flex: none; display: flex; align-items: center; gap: 6px; padding: 12px 20px; border-bottom: 1px solid var(--border); background: var(--bg-surface); }
.dashboard-tabs > div { display: flex; align-items: center; gap: 8px; margin-right: auto; color: var(--accent); }
.dashboard-tabs > div b { color: var(--text-primary); font-size: 15px; }
.dashboard-tabs > div span { margin-left: 4px; color: var(--text-tertiary); font-size: 10px; }
.dashboard-tabs > button { display: flex; align-items: center; gap: 6px; height: 31px; padding: 0 12px; border: 1px solid transparent; border-radius: var(--radius-full); background: transparent; color: var(--text-secondary); font-size: 12px; }
.dashboard-tabs > button.active { border-color: var(--border); background: var(--accent-soft); color: var(--accent); }
.dashboard-body { flex: 1; min-height: 0; overflow: auto; display: flex; flex-direction: column; }
@media(max-width:800px) { .dashboard-tabs > div span { display: none; }.dashboard-tabs { padding: 10px 12px; } }
</style>
