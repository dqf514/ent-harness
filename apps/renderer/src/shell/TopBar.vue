<script setup lang="ts">
import { onMounted, ref, watch } from 'vue'
import { useRouter } from 'vue-router'

import Icon from '../components/Icon.vue'
import { useSessionStore } from '../stores/session'

const props = defineProps<{ title: string }>()
const emit = defineEmits<{ (e: 'open-palette'): void; (e: 'toggle-agent'): void }>()

const session = useSessionStore()
const router = useRouter()
const theme = ref<'light' | 'dark'>('light')

function applyTheme(): void {
  document.documentElement.dataset.theme = theme.value
  localStorage.setItem('ent.theme', theme.value)
}

function toggleTheme(): void {
  theme.value = theme.value === 'light' ? 'dark' : 'light'
  applyTheme()
}

onMounted(() => {
  const saved = localStorage.getItem('ent.theme') as 'light' | 'dark' | null
  if (saved) theme.value = saved
  else theme.value = window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light'
  applyTheme()
})

function logout(): void {
  session.logout()
  router.push('/login')
}

watch(
  [() => props.title, () => session.meta?.app.name],
  ([title, appName]) => { document.title = `${title} · ${appName || 'Ent Harness'}` },
  { immediate: true },
)
</script>

<template>
  <header class="topbar">
    <div class="topbar-title">{{ title }}</div>

    <button class="search-pill" @click="emit('open-palette')">
      <Icon name="search" :size="15" :stroke-width="1.9" />
      <span class="search-text">搜索客户、单号、文档，或执行命令…</span>
      <kbd class="kbd">Ctrl K</kbd>
    </button>

    <div class="topbar-right">
      <button class="icon-btn" title="切换主题" @click="toggleTheme">
        <Icon :name="theme === 'dark' ? 'sun' : 'moon'" :size="17" />
      </button>
      <button class="icon-btn" title="AI 助手" @click="emit('toggle-agent')">
        <Icon name="panel-right" :size="17" />
      </button>
      <button class="user" title="修改登录密码" @click="router.push('/password')">
        <span class="avatar">{{ session.initials }}</span>
        <span class="user-name">{{ session.displayName }}</span>
      </button>
      <button class="icon-btn" title="退出登录" @click="logout">
        <Icon name="log-out" :size="16" />
      </button>
    </div>
  </header>
</template>

<style scoped>
.topbar {
  height: var(--topbar-h);
  flex: none;
  display: flex;
  align-items: center;
  gap: var(--space-4);
  padding: 0 var(--space-4) 0 var(--space-5);
  background: var(--bg-surface);
  border-bottom: 1px solid var(--border);
  -webkit-app-region: drag;
}

.topbar-title {
  min-width: 96px;
  font-size: var(--text-md);
  font-weight: 600;
  letter-spacing: -0.005em;
}

.search-pill {
  -webkit-app-region: no-drag;
  flex: 1;
  max-width: 640px;
  margin: 0 auto;
  height: 32px;
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 0 10px;
  border-radius: var(--radius-md);
  border: 1px solid var(--border);
  background: var(--bg-subtle);
  color: var(--text-tertiary);
  transition: border-color var(--dur-fast) var(--ease-standard), background var(--dur-fast) var(--ease-standard);
}

.search-pill:hover {
  border-color: var(--border-strong);
  background: var(--bg-surface);
}

.search-text {
  flex: 1;
  text-align: left;
  font-size: var(--text-sm);
}

.kbd {
  font-family: var(--font-mono);
  font-size: 10px;
  padding: 2px 6px;
  border-radius: var(--radius-xs);
  border: 1px solid var(--border);
  background: var(--bg-surface);
  color: var(--text-tertiary);
}

.topbar-right {
  -webkit-app-region: no-drag;
  display: flex;
  align-items: center;
  gap: 4px;
}

.icon-btn {
  width: 30px;
  height: 30px;
  display: grid;
  place-items: center;
  border: none;
  border-radius: var(--radius-sm);
  background: transparent;
  color: var(--text-secondary);
}

.icon-btn:hover {
  background: var(--bg-hover);
  color: var(--text-primary);
}

.user {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 0 8px 0 6px;
  margin-left: 4px;
  border: 0;
  border-radius: var(--radius-md);
  background: transparent;
}

.avatar {
  width: 26px;
  height: 26px;
  border-radius: var(--radius-full);
  display: grid;
  place-items: center;
  background: var(--accent-soft);
  color: var(--accent);
  font-size: var(--text-sm);
  font-weight: 700;
}

.user-name {
  font-size: var(--text-sm);
  color: var(--text-secondary);
  max-width: 96px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
</style>
