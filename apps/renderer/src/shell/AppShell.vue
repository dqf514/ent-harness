<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { useRoute } from 'vue-router'

import { findApp } from '../apps'
import AgentPanel from './AgentPanel.vue'
import AppRail from './AppRail.vue'
import StatusBar from './StatusBar.vue'
import DesktopTitleBar from './DesktopTitleBar.vue'
import CommandPalette from './CommandPalette.vue'
import TopBar from './TopBar.vue'
import UpdateCenter from '../components/UpdateCenter.vue'
import PreferencesDialog from '../components/PreferencesDialog.vue'
import { loadPreferences } from '../stores/preferences'

const route = useRoute()
const agentOpen = ref(false)
const paletteOpen = ref(false)
const updateOpen = ref(false)
const preferencesOpen = ref(false)
const preferencesTab = ref('general')

const title = computed(() => {
  if (route.meta.title && route.name !== 'app') return route.meta.title as string
  const appId = route.params.appId as string | undefined
  return (appId && findApp(appId)?.name) || '应用'
})

function onKeydown(event: KeyboardEvent): void {
  if ((event.metaKey || event.ctrlKey) && event.key === ',') {
    event.preventDefault()
    preferencesTab.value = 'general'
    preferencesOpen.value = true
  } else if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === 'k') {
    event.preventDefault()
    paletteOpen.value = !paletteOpen.value
  } else if (event.key === 'Escape') {
    paletteOpen.value = false
  }
}

function onOpenUpdates(): void { updateOpen.value = true }

onMounted(() => {
  void loadPreferences()
  window.addEventListener('keydown', onKeydown)
  window.addEventListener('ent:open-updates', onOpenUpdates)
})
onBeforeUnmount(() => {
  window.removeEventListener('keydown', onKeydown)
  window.removeEventListener('ent:open-updates', onOpenUpdates)
})
</script>

<template>
  <div class="desktop-frame">
    <DesktopTitleBar @open-preferences="preferencesTab = $event; preferencesOpen = true" />
    <div class="shell">
      <AppRail />
      <div class="shell-main">
        <TopBar :title="title" @open-palette="paletteOpen = true" />
        <div class="shell-body">
          <main class="shell-content">
            <router-view />
          </main>
          <AgentPanel v-if="agentOpen" @close="agentOpen = false" />
        </div>
        <StatusBar :title="title" :agent-open="agentOpen" @toggle-agent="agentOpen = !agentOpen" />
      </div>
      <CommandPalette v-if="paletteOpen" @close="paletteOpen = false" />
      <UpdateCenter v-if="updateOpen" @close="updateOpen = false" />
      <PreferencesDialog v-if="preferencesOpen" :initial-tab="preferencesTab" @close="preferencesOpen = false" />
    </div>
  </div>
</template>

<style scoped>
.desktop-frame {
  display: flex;
  flex-direction: column;
  height: 100vh;
  overflow: hidden;
}

.shell {
  display: flex;
  flex: 1;
  min-height: 0;
  overflow: hidden;
  background: var(--bg-canvas);
}

.shell-main {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
}

.shell-body {
  flex: 1;
  min-height: 0;
  display: flex;
}

.shell-content {
  flex: 1;
  min-width: 0;
  min-height: 0;
  overflow-y: auto;
  width: 100%;
  display: flex;
  flex-direction: column;
}

.shell-content > * {
  min-height: 0;
}
</style>
