<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import { APPS } from '../apps'
import Icon from '../components/Icon.vue'
import { useChatStore } from '../stores/chat'
import { useSessionStore } from '../stores/session'

defineProps<{ agentOpen: boolean }>()
const emit = defineEmits<{ (e: 'toggle-agent'): void; (e: 'open-palette'): void }>()

const route = useRoute()
const router = useRouter()
const mainApps = APPS.filter((app) => !app.dock)
const dockApps = APPS.filter((app) => app.dock)
const chat = useChatStore()
const session = useSessionStore()
const appName = computed(() => session.meta?.app.name || 'Ent Harness')
const unread = computed(() => chat.totalUnread)

function badgeFor(app: (typeof APPS)[number]): number | undefined {
  if (app.id === 'inbox') return unread.value || undefined
  return app.badge
}

onMounted(() => {
  void chat.init()
})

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
</script>

<template>
  <aside class="rail" :class="{ collapsed }">
    <button class="brand" :title="collapsed ? appName : undefined" @click="router.push('/')">
      <span class="brand-mark">{{ appName.slice(0, 1) }}</span>
      <span v-if="!collapsed" class="brand-name">{{ appName }}</span>
    </button>

    <div v-if="!collapsed" class="section-label">应用</div>
    <nav class="rail-nav" aria-label="应用">
      <RouterLink
        v-for="app in mainApps"
        :key="app.id"
        :to="app.to"
        class="rail-item"
        :class="{ active: isActive(app.to) }"
        :title="collapsed ? app.name : undefined"
      >
        <Icon :name="app.icon" :size="18" />
        <span v-if="!collapsed" class="rail-label">{{ app.name }}</span>
        <span v-if="badgeFor(app)" class="rail-badge">{{ badgeFor(app) }}</span>
      </RouterLink>
    </nav>

    <div class="rail-spacer" />

    <div v-if="!collapsed" class="section-label">工具</div>
    <div class="rail-tools">
      <button
        class="rail-item"
        :class="{ active: agentOpen }"
        :title="collapsed ? 'AI 助手' : undefined"
        @click="emit('toggle-agent')"
      >
        <Icon name="sparkles" :size="18" />
        <span v-if="!collapsed" class="rail-label">AI 助手</span>
      </button>
      <button class="rail-item" :title="collapsed ? '命令面板 (Ctrl+K)' : undefined" @click="emit('open-palette')">
        <Icon name="command" :size="18" />
        <span v-if="!collapsed" class="rail-label">命令面板</span>
        <kbd v-if="!collapsed" class="rail-kbd">Ctrl K</kbd>
      </button>
    </div>

    <div v-if="!collapsed" class="section-label">管理</div>
    <nav class="rail-nav" aria-label="管理">
      <RouterLink
        v-for="app in dockApps"
        :key="app.id"
        :to="app.to"
        class="rail-item"
        :class="{ active: isActive(app.to) }"
        :title="collapsed ? app.name : undefined"
      >
        <Icon :name="app.icon" :size="18" />
        <span v-if="!collapsed" class="rail-label">{{ app.name }}</span>
      </RouterLink>
    </nav>

    <div class="rail-divider" />

    <button
      class="rail-item collapse-toggle"
      :title="collapsed ? '展开导航' : '收起导航'"
      @click="toggleCollapsed"
    >
      <Icon :name="collapsed ? 'chevrons-right' : 'chevrons-left'" :size="18" />
      <span v-if="!collapsed" class="rail-label">收起导航</span>
    </button>
  </aside>
</template>

<style scoped>
.rail {
  width: var(--sidebar-w);
  flex: none;
  display: flex;
  flex-direction: column;
  padding: 8px 10px 12px;
  background: var(--bg-surface);
  border-right: 1px solid var(--border-subtle);
  overflow: hidden;
  transition: width var(--dur-base) var(--ease-standard);
}

.rail.collapsed {
  width: var(--sidebar-w-collapsed);
  padding: 8px 10px 12px;
  align-items: center;
}

.brand {
  width: 100%;
  height: 40px;
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 0 4px;
  margin-bottom: 8px;
  border: none;
  border-radius: var(--radius-md);
  background: transparent;
  text-align: left;
  flex: none;
}

.rail.collapsed .brand {
  width: 40px;
  padding: 0;
  justify-content: center;
}

.brand:hover {
  background: var(--bg-hover);
}

.brand-mark {
  width: 32px;
  height: 32px;
  flex: none;
  border-radius: 9px;
  background: var(--accent);
  color: var(--accent-contrast);
  display: grid;
  place-items: center;
  font-size: 15px;
  font-weight: 750;
  letter-spacing: -0.04em;
}

.brand-name {
  font-size: var(--text-md);
  font-weight: 650;
  letter-spacing: -0.01em;
  color: var(--text-primary);
  white-space: nowrap;
}

.section-label {
  padding: 10px 10px 5px;
  font-size: var(--text-xs);
  font-weight: 600;
  letter-spacing: 0.04em;
  color: var(--text-tertiary);
  white-space: nowrap;
}

.rail-nav,
.rail-tools {
  display: flex;
  flex-direction: column;
  gap: 2px;
  width: 100%;
}

.rail-item {
  position: relative;
  height: 36px;
  width: 100%;
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 0 10px;
  border: none;
  border-radius: var(--radius-md);
  background: transparent;
  color: var(--text-secondary);
  font-size: var(--text-base);
  font-weight: 500;
  text-align: left;
  white-space: nowrap;
  transition: background var(--dur-fast) var(--ease-standard), color var(--dur-fast) var(--ease-standard);
}

.rail.collapsed .rail-item {
  width: 40px;
  padding: 0;
  justify-content: center;
}

.rail-item:hover {
  background: var(--bg-hover);
  color: var(--text-primary);
}

.rail-item.active {
  background: var(--accent-soft);
  color: var(--accent);
  font-weight: 600;
}

.rail-label {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
}

.rail-badge {
  min-width: 18px;
  height: 18px;
  padding: 0 5px;
  border-radius: var(--radius-full);
  background: var(--danger);
  color: #fff;
  font-size: 10px;
  font-weight: 700;
  line-height: 18px;
  text-align: center;
  flex: none;
}

.rail.collapsed .rail-badge {
  position: absolute;
  top: 3px;
  right: 3px;
  min-width: 15px;
  height: 15px;
  padding: 0 3px;
  line-height: 15px;
  font-size: 9px;
}

.rail-kbd {
  margin-left: auto;
  font-family: var(--font-mono);
  font-size: 10px;
  padding: 1px 5px;
  border-radius: var(--radius-xs);
  border: 1px solid var(--border);
  background: var(--bg-subtle);
  color: var(--text-tertiary);
  flex: none;
}

.rail-spacer {
  flex: 1;
  min-height: 12px;
}

.rail-divider {
  width: 100%;
  height: 1px;
  margin: 8px 0;
  background: var(--border-subtle);
  flex: none;
}

.collapse-toggle {
  color: var(--text-tertiary);
  flex: none;
}

.collapse-toggle:hover {
  color: var(--text-primary);
}
</style>
