<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import Icon from '../components/Icon.vue'
import { api } from '../api/client'
import { useChatStore } from '../stores/chat'
import { useSessionStore } from '../stores/session'
import { mobileBadges } from './state'

const route = useRoute(), chat = useChatStore(), session = useSessionStore()
const tasksCount = ref(0)
const tabs = [
  { name: 'mobile-workspace', path: '/m/workspace', label: '工作台', icon: 'sparkles' },
  { name: 'mobile-messages', path: '/m/messages', label: '消息', icon: 'message-circle' },
  { name: 'mobile-approval', path: '/m/approval', label: '审批', icon: 'clipboard-check' },
  { name: 'mobile-me', path: '/m/me', label: '我的', icon: 'user' },
]
watch(() => chat.totalUnread, value => { mobileBadges.unread = value }, { immediate: true })
async function loadBadges(): Promise<void> {
  try {
    const result = await api<{ items: Array<{ assignee_id: string; status: string; decision: string }> }>('/workflow/tasks?status=pending')
    tasksCount.value = result.items.filter(item => item.assignee_id === session.actor?.user_id && item.status === 'pending').length
    mobileBadges.approvals = tasksCount.value
  } catch { /* 无流程权限时不显示角标 */ }
}
watch(() => route.path, () => { if (route.path !== '/m/approval') void loadBadges() })
onMounted(() => { void chat.init(); void loadBadges(); window.addEventListener('ent:mobile-badges-refresh', loadBadges) })
onBeforeUnmount(() => window.removeEventListener('ent:mobile-badges-refresh', loadBadges))
</script>

<template>
  <div class="mobile-shell">
    <main class="mobile-shell-content"><router-view /></main>
    <nav class="mobile-bottom-nav" aria-label="手机主导航">
      <RouterLink v-for="tab in tabs" :key="tab.path" :to="tab.path" class="mobile-tab" :class="{ active: route.path === tab.path }">
        <span class="mobile-tab-icon"><Icon :name="tab.icon" :size="21" :stroke-width="1.85" /><i v-if="tab.name === 'mobile-messages' && mobileBadges.unread" class="mobile-badge">{{ mobileBadges.unread > 99 ? '99+' : mobileBadges.unread }}</i><i v-else-if="tab.name === 'mobile-approval' && mobileBadges.approvals" class="mobile-badge">{{ mobileBadges.approvals > 99 ? '99+' : mobileBadges.approvals }}</i></span>
        <span>{{ tab.label }}</span>
      </RouterLink>
    </nav>
  </div>
</template>

<style scoped>
.mobile-shell { width: 100%; height: 100dvh; display: flex; flex-direction: column; overflow: hidden; background: var(--bg-canvas); color: var(--text-primary); overscroll-behavior: none; }
.mobile-shell-content { flex: 1; min-height: 0; overflow: hidden; }
.mobile-shell-content > * { height: 100%; }
.mobile-bottom-nav { position: relative; z-index: 30; flex: none; display: flex; align-items: stretch; height: calc(60px + env(safe-area-inset-bottom, 0px)); padding: 4px 8px env(safe-area-inset-bottom, 0px); border-top: 1px solid var(--border); background: color-mix(in srgb, var(--bg-surface) 94%, transparent); backdrop-filter: blur(18px) saturate(180%); }
.mobile-tab { position: relative; display: flex; flex: 1; min-width: 0; flex-direction: column; align-items: center; justify-content: center; gap: 2px; border-radius: var(--radius-md); color: var(--text-tertiary); font-size: 10px; font-weight: 500; text-decoration: none; }
.mobile-tab-icon { position: relative; display: grid; width: 46px; height: 27px; place-items: center; border-radius: var(--radius-full); transition: background .16s; }
.mobile-tab.active { color: var(--accent); font-weight: 650; }
.mobile-tab.active .mobile-tab-icon { background: var(--accent-soft); }
.mobile-badge { position: absolute; top: -3px; right: 1px; min-width: 16px; height: 16px; padding: 0 4px; border: 2px solid var(--bg-surface); border-radius: 10px; background: #ef4444; color: #fff; font-size: 9px; font-style: normal; line-height: 12px; text-align: center; }
</style>
