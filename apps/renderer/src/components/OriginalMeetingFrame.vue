<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { api, ApiError } from '../api/client'
import Icon from './Icon.vue'

const src = ref(''), loading = ref(true), error = ref('')
async function load(): Promise<void> {
  loading.value = true
  error.value = ''
  try {
    const result = await api<{ ticket: string; entry_url: string }>('/meeting/sso/ticket')
    src.value = `${result.entry_url}?ticket=${encodeURIComponent(result.ticket)}`
  } catch (exc) {
    error.value = exc instanceof ApiError ? exc.message : '会议应用连接失败'
  } finally { loading.value = false }
}
onMounted(load)
</script>

<template>
  <div class="meeting-embed">
    <div v-if="loading" class="meeting-state"><Icon name="loader" :size="24" class="spin" /><h2>正在进入会议空间</h2><p>正在通过企业统一身份安全登录，不需要重复输入密码。</p></div>
    <div v-else-if="error" class="meeting-state"><Icon name="video" :size="28" /><h2>会议应用暂时不可用</h2><p>{{ error }}</p><button class="btn btn-primary" @click="load">重新连接</button></div>
    <iframe v-else :src="src" title="WorkSpace 视频会议" allow="camera; microphone; display-capture; autoplay; fullscreen" sandbox="allow-scripts allow-same-origin allow-forms allow-popups allow-downloads allow-modals allow-presentation" />
  </div>
</template>

<style scoped>
.meeting-embed { width: 100%; height: 100%; min-height: 0; overflow: hidden; background: var(--bg-surface); }
.meeting-embed iframe { width: 100%; height: 100%; display: block; border: 0; }
.meeting-state { height: 100%; display: flex; flex-direction: column; align-items: center; justify-content: center; padding: 32px; color: var(--text-tertiary); text-align: center; }
.meeting-state h2 { margin: 16px 0 8px; color: var(--text-primary); font-size: 18px; }
.meeting-state p { max-width: 520px; margin: 0 0 16px; font-size: 12px; line-height: 1.7; }
</style>
