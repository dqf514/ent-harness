<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { useRoute } from 'vue-router'

import { findApp } from '../apps'
import AgentPanel from './AgentPanel.vue'
import AppRail from './AppRail.vue'
import CommandPalette from './CommandPalette.vue'
import TopBar from './TopBar.vue'

const route = useRoute()
const agentOpen = ref(true)
const paletteOpen = ref(false)

const title = computed(() => {
  if (route.meta.title && route.name !== 'app') return route.meta.title as string
  const appId = route.params.appId as string | undefined
  return (appId && findApp(appId)?.name) || '应用'
})

function onKeydown(event: KeyboardEvent): void {
  if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === 'k') {
    event.preventDefault()
    paletteOpen.value = !paletteOpen.value
  } else if (event.key === 'Escape') {
    paletteOpen.value = false
  }
}

onMounted(() => window.addEventListener('keydown', onKeydown))
onBeforeUnmount(() => window.removeEventListener('keydown', onKeydown))
</script>

<template>
  <div class="shell">
    <AppRail :agent-open="agentOpen" @toggle-agent="agentOpen = !agentOpen" @open-palette="paletteOpen = true" />
    <div class="shell-main">
      <TopBar :title="title" @open-palette="paletteOpen = true" @toggle-agent="agentOpen = !agentOpen" />
      <div class="shell-body">
        <main class="shell-content">
          <router-view />
        </main>
        <AgentPanel v-if="agentOpen" @close="agentOpen = false" />
      </div>
    </div>
    <CommandPalette v-if="paletteOpen" @close="paletteOpen = false" />
  </div>
</template>

<style scoped>
.shell {
  display: flex;
  height: 100vh;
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
