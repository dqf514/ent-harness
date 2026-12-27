<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import { APPS, APP_SECTIONS, PERMISSION_HINTS, type AppSection } from '../apps'
import Icon from '../components/Icon.vue'
import { useChatStore } from '../stores/chat'
import { useSessionStore } from '../stores/session'
import { copyText, type ContextMenuItem } from '../utils/contextMenu'

const route = useRoute()
const router = useRouter()
const chat = useChatStore()
const session = useSessionStore()
const appName = computed(() => session.meta?.app.name || 'WorkSpace')
const unread = computed(() => chat.totalUnread)
const visibleApps = computed(() => APPS.filter(app => {
  const permission = PERMISSION_HINTS[app.id]
  return !permission || session.actor?.is_system_admin || Boolean(session.actor?.permissions?.[permission] && session.actor.permissions[permission] !== 'none')
}))
const mainGroups = computed(() => {
  const groups: Array<{ section: AppSection; apps: typeof APPS }> = []
  for (const app of visibleApps.value.filter(item => !item.dock)) {
    let group = groups.find(item => item.section === app.section)
    if (!group) { group = { section: app.section, apps: [] }; groups.push(group) }
    group.apps.push(app)
  }
  return groups
})
const dockApps = computed(() => visibleApps.value.filter(app => app.dock))

function badgeFor(app: (typeof APPS)[number]): number | undefined {
  if (app.id === 'inbox') return unread.value || undefined
  return app.badge
}

onMounted(() => { void chat.init() })

const COLLAPSE_KEY = 'ent.nav.collapsed'
const collapsed = ref(localStorage.getItem(COLLAPSE_KEY) === '1')
function toggleCollapsed(): void {
  collapsed.value = !collapsed.value
  localStorage.setItem(COLLAPSE_KEY, collapsed.value ? '1' : '0')
}
function isActive(to: string): boolean {
  if (to === '/') return route.path === '/'
  return route.path === to || route.path.startsWith(`${to}/`)
}
function appMenu(app: (typeof APPS)[number]): ContextMenuItem[] {
  return [
    { id: 'open', label: `打开${app.name}`, icon: app.icon, action: () => router.push(app.to) },
    { id: 'copy', label: '复制应用名称', icon: 'copy', action: () => copyText(app.name) },
    { id: 'collapse', label: collapsed.value ? '展开导航' : '收起导航', icon: collapsed.value ? 'chevrons-right' : 'chevrons-left', action: toggleCollapsed },
    { id: 'updates', label: '客户端在线更新', icon: 'package', action: () => window.dispatchEvent(new CustomEvent('ent:open-updates')) },
  ]
}
</script>

<template>
  <aside class="rail" :class="{ collapsed }">
    <button class="brand" :title="collapsed ? appName : undefined" @click="router.push('/apps/ai')">
      <span class="brand-mark">{{ appName.slice(0, 1) }}</span>
      <span v-if="!collapsed" class="brand-name">{{ appName }}</span>
    </button>

    <nav class="rail-nav main-nav" aria-label="应用">
      <section v-for="group in mainGroups" :key="group.section" class="nav-group">
        <div v-if="!collapsed" class="section-label">{{ APP_SECTIONS[group.section] }}</div>
        <RouterLink v-for="app in group.apps" :key="app.id" :to="app.to" class="rail-item" :class="{ active: isActive(app.to) }" :title="collapsed ? app.name : undefined" v-contextmenu="appMenu(app)">
          <Icon :name="app.icon" :size="18" />
          <span v-if="!collapsed" class="rail-label">{{ app.name }}</span>
          <span v-if="badgeFor(app)" class="rail-badge">{{ badgeFor(app) }}</span>
        </RouterLink>
      </section>
    </nav>

    <div class="rail-spacer" />
    <nav v-if="dockApps.length" class="rail-nav dock-nav" aria-label="平台管理">
      <div v-if="!collapsed" class="section-label">{{ APP_SECTIONS.management }}</div>
      <RouterLink v-for="app in dockApps" :key="app.id" :to="app.to" class="rail-item" :class="{ active: isActive(app.to) }" :title="collapsed ? app.name : undefined" v-contextmenu="appMenu(app)">
        <Icon :name="app.icon" :size="18" />
        <span v-if="!collapsed" class="rail-label">{{ app.name }}</span>
      </RouterLink>
    </nav>
    <div class="rail-divider" />
    <button class="rail-item collapse-toggle" :title="collapsed ? '展开导航' : '收起导航'" @click="toggleCollapsed">
      <Icon :name="collapsed ? 'chevrons-right' : 'chevrons-left'" :size="18" />
      <span v-if="!collapsed" class="rail-label">收起导航</span>
    </button>
  </aside>
</template>

<style scoped>
.rail { width: var(--sidebar-w); flex: none; display: flex; flex-direction: column; padding: 8px 10px 12px; background: var(--bg-surface); border-right: 1px solid var(--border-subtle); overflow: hidden; transition: width var(--dur-base) var(--ease-standard); }
.rail.collapsed { width: var(--sidebar-w-collapsed); padding: 8px 10px 12px; align-items: center; }
.brand { width: 100%; height: 40px; display: flex; align-items: center; gap: 10px; padding: 0 4px; margin-bottom: 8px; border: none; border-radius: var(--radius-md); background: transparent; text-align: left; flex: none; }
.rail.collapsed .brand { width: 40px; padding: 0; justify-content: center; }
.brand:hover { background: var(--bg-hover); }
.brand-mark { width: 32px; height: 32px; flex: none; display: grid; place-items: center; border-radius: 9px; background: var(--accent); color: var(--accent-contrast); font-size: 15px; font-weight: 750; letter-spacing: -.04em; }
.brand-name { color: var(--text-primary); font-size: var(--text-md); font-weight: 650; letter-spacing: -.01em; white-space: nowrap; }
.main-nav { flex: 1; min-height: 0; overflow-y: auto; scrollbar-width: thin; }
.nav-group + .nav-group { margin-top: 7px; padding-top: 5px; border-top: 1px solid var(--border-subtle); }
.rail.collapsed .nav-group + .nav-group { margin-top: 5px; padding-top: 5px; }
.section-label { padding: 8px 10px 5px; color: var(--text-tertiary); font-size: 10px; font-weight: 600; letter-spacing: .05em; white-space: nowrap; }
.rail-nav { width: 100%; }
.rail-item { position: relative; width: 100%; height: 35px; display: flex; align-items: center; gap: 10px; margin: 2px 0; padding: 0 10px; border: none; border-radius: var(--radius-md); background: transparent; color: var(--text-secondary); font-size: var(--text-base); font-weight: 500; text-align: left; white-space: nowrap; transition: background var(--dur-fast) var(--ease-standard), color var(--dur-fast) var(--ease-standard); }
.rail.collapsed .rail-item { width: 40px; padding: 0; justify-content: center; }
.rail-item:hover { background: var(--bg-hover); color: var(--text-primary); }
.rail-item.active { background: var(--accent-soft); color: var(--accent); font-weight: 600; }
.rail-label { flex: 1; min-width: 0; overflow: hidden; text-overflow: ellipsis; }
.rail-badge { min-width: 18px; height: 18px; padding: 0 5px; border-radius: var(--radius-full); background: var(--danger); color: #fff; font-size: 10px; font-weight: 700; line-height: 18px; text-align: center; flex: none; }
.rail.collapsed .rail-badge { position: absolute; top: 3px; right: 3px; min-width: 15px; height: 15px; padding: 0 3px; line-height: 15px; font-size: 9px; }
.rail-spacer { flex: none; min-height: 10px; }
.dock-nav { flex: none; padding-top: 5px; border-top: 1px solid var(--border-subtle); }
.rail-divider { width: 100%; height: 1px; margin: 8px 0; background: var(--border-subtle); flex: none; }
.collapse-toggle { color: var(--text-tertiary); flex: none; }
.collapse-toggle:hover { color: var(--text-primary); }
</style>
