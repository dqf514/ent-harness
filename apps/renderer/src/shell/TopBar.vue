<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRouter } from 'vue-router'

import Icon from '../components/Icon.vue'
import PersonalProfileDialog from '../components/PersonalProfileDialog.vue'
import { useSessionStore } from '../stores/session'
import { preferencesState } from '../stores/preferences'

const props = defineProps<{ title: string }>()
const emit = defineEmits<{ 'open-palette': [] }>()
const session = useSessionStore()
const router = useRouter()
const menuOpen = ref(false), profileOpen = ref(false)
const accountRef = ref<HTMLElement | null>(null)
const avatarUrl = computed(() => preferencesState.value.avatar)

function openProfile(): void {
  menuOpen.value = false
  profileOpen.value = true
}
function changePassword(): void {
  menuOpen.value = false
  void router.push('/password')
}
function logout(): void {
  menuOpen.value = false
  session.logout()
  void router.push('/login')
}
function onPointerDown(event: PointerEvent): void {
  if (!accountRef.value?.contains(event.target as Node)) menuOpen.value = false
}
function onKeydown(event: KeyboardEvent): void { if (event.key === 'Escape') menuOpen.value = false }

watch(
  [() => props.title, () => session.meta?.app.name],
  ([title, appName]) => { document.title = `${title} · ${appName || 'WorkSpace'}` },
  { immediate: true },
)
onMounted(() => {
  document.addEventListener('pointerdown', onPointerDown)
  window.addEventListener('keydown', onKeydown)
})
onBeforeUnmount(() => {
  document.removeEventListener('pointerdown', onPointerDown)
  window.removeEventListener('keydown', onKeydown)
})
</script>

<template>
  <header class="topbar">
    <div class="topbar-title">{{ title }}</div>

    <button class="search-pill" @click="emit('open-palette')">
      <Icon name="search" :size="15" :stroke-width="1.9" />
      <span class="search-text">搜索客户、单号、文档，或执行命令…</span>
      <kbd class="kbd">Ctrl K</kbd>
    </button>

    <div ref="accountRef" class="topbar-right">
      <button class="user" title="个人账号" aria-haspopup="menu" :aria-expanded="menuOpen" @click="menuOpen = !menuOpen">
        <img v-if="avatarUrl" class="avatar avatar-image" :src="avatarUrl" alt="个人头像" />
        <span v-else class="avatar">{{ session.initials }}</span>
        <span class="user-name">{{ session.displayName }}</span>
        <Icon name="chevron-down" :size="12" />
      </button>
      <div v-if="menuOpen" class="account-menu" role="menu">
        <div class="account-summary"><b>{{ session.displayName }}</b><span>@{{ session.actor?.username }}</span></div>
        <button role="menuitem" @click="openProfile"><Icon name="users" :size="16" /><span><b>个人信息</b><small>联系方式、银行账号与角色</small></span></button>
        <button role="menuitem" @click="changePassword"><Icon name="lock" :size="16" /><span><b>修改密码</b><small>更新当前账号的登录密码</small></span></button>
        <div class="account-menu-separator" />
        <button class="logout-item" role="menuitem" @click="logout"><Icon name="log-out" :size="16" /><span><b>退出登录</b></span></button>
      </div>
    </div>
  </header>
  <PersonalProfileDialog v-if="profileOpen" @close="profileOpen = false" />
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
.topbar-title { min-width: 96px; font-size: var(--text-md); font-weight: 600; letter-spacing: -0.005em; }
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
.search-pill:hover { border-color: var(--border-strong); background: var(--bg-surface); }
.search-text { flex: 1; text-align: left; font-size: var(--text-sm); }
.kbd { font-family: var(--font-mono); font-size: 10px; padding: 2px 6px; border-radius: var(--radius-xs); border: 1px solid var(--border); background: var(--bg-surface); color: var(--text-tertiary); }
.topbar-right { position: relative; -webkit-app-region: no-drag; display: flex; align-items: center; }
.user { height: 36px; display: flex; align-items: center; gap: 8px; padding: 0 9px 0 5px; margin-left: 4px; border: 0; border-radius: var(--radius-md); background: transparent; color: var(--text-tertiary); }
.user:hover,.user[aria-expanded="true"] { background: var(--bg-hover); color: var(--accent); }
.avatar { width: 27px; height: 27px; border-radius: var(--radius-full); display: grid; place-items: center; background: var(--accent-soft); color: var(--accent); font-size: var(--text-sm); font-weight: 700; }
.avatar-image { object-fit: cover; }
.user-name { max-width: 120px; overflow: hidden; color: var(--text-secondary); font-size: var(--text-sm); text-overflow: ellipsis; white-space: nowrap; }
.account-menu { position: absolute; z-index: 90; top: 43px; right: 0; width: 246px; padding: 6px; border: 1px solid var(--border-strong); border-radius: var(--radius-lg); background: var(--bg-surface); box-shadow: var(--shadow-lg); }
.account-summary { display: flex; flex-direction: column; gap: 4px; margin: 0 5px 5px; padding: 9px 9px 11px; border-bottom: 1px solid var(--border-subtle); }
.account-summary b { font-size: 12px; }
.account-summary span { color: var(--text-tertiary); font-size: 10px; }
.account-menu > button { width: 100%; min-height: 48px; display: flex; align-items: center; gap: 10px; padding: 8px 10px; border: 0; border-radius: var(--radius-md); background: transparent; color: var(--text-secondary); text-align: left; }
.account-menu > button:hover,.account-menu > button:focus { outline: 0; background: var(--accent-soft); color: var(--accent); }
.account-menu > button > span { display: flex; flex-direction: column; gap: 4px; }
.account-menu > button b { font-size: 12px; font-weight: 550; }
.account-menu > button small { color: var(--text-tertiary); font-size: 10px; }
.account-menu > button.logout-item { min-height: 38px; color: var(--danger); }
.account-menu > button.logout-item:hover { background: var(--danger-soft); }
.account-menu-separator { height: 1px; margin: 5px 7px; background: var(--border-subtle); }
</style>
