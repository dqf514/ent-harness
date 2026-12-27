<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref } from 'vue'
import Icon from '../components/Icon.vue'

const props = withDefaults(defineProps<{ windowOnly?: boolean }>(), { windowOnly: false })
const emit = defineEmits<{ 'open-preferences': [tab: string] }>()
const menuOpen = ref(false)
const isDesktop = Boolean(window.entDesktop)
function minimize(): void { void window.entDesktop?.windowControls?.minimize() }
function maximize(): void { void window.entDesktop?.windowControls?.maximize() }
function close(): void { void window.entDesktop?.windowControls?.close() }
function action(type: string): void {
  menuOpen.value = false
  if (type === 'quit') void window.entDesktop?.windowControls?.quit()
  else if (type === 'updates') window.dispatchEvent(new CustomEvent('ent:open-updates'))
  else emit('open-preferences', type)
}
function onClick(event: MouseEvent): void { if (!(event.target as HTMLElement).closest('.desktop-app-menu')) menuOpen.value = false }
onMounted(() => window.addEventListener('click', onClick))
onBeforeUnmount(() => window.removeEventListener('click', onClick))
</script>

<template>
  <div v-if="isDesktop" class="desktop-titlebar">
    <div v-if="!props.windowOnly" class="desktop-app-menu">
      <button class="app-trigger" :class="{ active: menuOpen }" @click="menuOpen = !menuOpen"><span class="app-logo">W</span><span>应用</span><Icon name="chevron-down" :size="12" /></button>
      <div v-if="menuOpen" class="app-menu-popover">
        <button @click="action('about')"><Icon name="cpu" :size="15" />关于 WorkSpace</button>
        <button @click="action('general')"><Icon name="settings" :size="15" />设置…<kbd>Ctrl+,</kbd></button>
        <button @click="action('updates')"><Icon name="package" :size="15" />检查更新…</button>
        <div class="menu-separator" />
        <button class="danger" @click="action('quit')"><Icon name="log-out" :size="15" />退出</button>
      </div>
    </div>
    <div class="desktop-title">WorkSpace</div>
    <div class="window-controls">
      <button title="最小化" @click="minimize">—</button>
      <button title="最大化 / 还原" @click="maximize">□</button>
      <button class="window-close" title="关闭" @click="close">×</button>
    </div>
  </div>
</template>

<style scoped>
.desktop-titlebar { position: relative; z-index: 70; height: 34px; display: flex; flex: none; align-items: center; border-bottom: 1px solid var(--border-subtle); background: var(--bg-surface); -webkit-app-region: drag; user-select: none; }
.desktop-app-menu { position: relative; -webkit-app-region: no-drag; }
.app-trigger { height: 34px; display: flex; align-items: center; gap: 6px; padding: 0 11px; border: 0; background: transparent; color: var(--text-secondary); font-size: 12px; }
.app-trigger:hover,.app-trigger.active { background: var(--bg-hover); color: var(--accent); }
.app-logo { width: 18px; height: 18px; display: grid; place-items: center; border-radius: 5px; background: var(--accent); color: var(--accent-contrast); font-size: 10px; font-weight: 700; }
.app-menu-popover { position: absolute; top: 34px; left: 4px; width: 240px; padding: 5px; border: 1px solid var(--border-strong); border-radius: 10px; background: var(--bg-surface); box-shadow: var(--shadow-lg); }
.app-menu-popover button { width: 100%; height: 34px; display: flex; align-items: center; gap: 9px; padding: 0 9px; border: 0; border-radius: 6px; background: transparent; color: var(--text-primary); text-align: left; font-size: 12px; }
.app-menu-popover button:hover { background: var(--accent-soft); color: var(--accent); }
.app-menu-popover button.danger { color: var(--danger); }
.app-menu-popover kbd { margin-left: auto; color: var(--text-tertiary); font-size: 10px; }
.menu-separator { height: 1px; margin: 5px 7px; background: var(--border-subtle); }
.desktop-title { position: absolute; left: 50%; color: var(--text-tertiary); font-size: 11px; transform: translateX(-50%); pointer-events: none; }
.window-controls { display: flex; margin-left: auto; height: 34px; -webkit-app-region: no-drag; }
.window-controls button { width: 44px; height: 34px; border: 0; background: transparent; color: var(--text-secondary); font-family: "Segoe UI", sans-serif; font-size: 16px; }
.window-controls button:hover { background: var(--bg-hover); color: var(--text-primary); }
.window-controls .window-close:hover { background: #c42b1c; color: #fff; }
</style>
