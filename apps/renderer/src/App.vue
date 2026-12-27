<template>
  <div :class="{ 'standalone-frame': standaloneTitlebar }">
    <DesktopTitleBar v-if="standaloneTitlebar" window-only />
    <div class="standalone-content"><router-view /></div>
  </div>
  <ContextMenuHost />
</template>

<script setup lang="ts">
import { computed } from 'vue'
import { useRoute } from 'vue-router'
import ContextMenuHost from './components/ContextMenuHost.vue'
import DesktopTitleBar from './shell/DesktopTitleBar.vue'

const route = useRoute()
const standaloneTitlebar = computed(() => Boolean(window.entDesktop) && ['login', 'forgot-password', 'client-connect', 'password'].includes(String(route.name)))
</script>

<style scoped>
.standalone-frame { height: 100vh; display: flex; flex-direction: column; overflow: hidden; }
.standalone-content { flex: 1; min-height: 0; overflow: auto; }
.standalone-content > * { min-height: 100% !important; }
</style>
