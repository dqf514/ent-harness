<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { getServerAddress } from '../api/client'
import Icon from './Icon.vue'

const emit = defineEmits<{ close: [] }>()
const state = ref<EntUpdateStatus>({ state: 'idle', version: '', percent: 0, transferred: 0, total: 0, message: '' })
let unsubscribe: (() => void) | undefined
const title = computed(() => state.value.state === 'downloaded' ? '新版本已就绪' : state.value.state === 'latest' ? '当前已是最新版本' : '客户端在线更新')
const stateText = computed(() => {
  if (state.value.state === 'checking') return '正在检查新版本…'
  if (state.value.state === 'downloading') return `正在下载 ${state.value.updateVersion || '更新'} · ${state.value.percent.toFixed(1)}%`
  if (state.value.state === 'available') return `发现新版本 ${state.value.updateVersion}`
  if (state.value.state === 'downloaded') return `${state.value.updateVersion} 已通过完整性校验`
  if (state.value.state === 'latest') return '没有需要安装的更新'
  if (state.value.state === 'error') return '暂时无法完成在线更新'
  return '从企业服务器安全获取更新'
})
function formatBytes(value: number): string {
  return value ? `${(value / 1024 / 1024).toFixed(1)} MB` : '0 MB'
}
async function check(): Promise<void> { if (window.entDesktop?.updates) state.value = await window.entDesktop.updates.check() }
async function download(): Promise<void> { if (window.entDesktop?.updates) state.value = await window.entDesktop.updates.download() }
async function install(): Promise<void> { await window.entDesktop?.updates?.install() }
function openDownloadPage(): void { window.open(`${getServerAddress()}/`, '_blank', 'noopener') }
onMounted(async () => {
  unsubscribe = window.entDesktop?.updates?.onEvent((next) => { state.value = next })
  if (window.entDesktop?.updates) state.value = await window.entDesktop.updates.status()
})
onBeforeUnmount(() => unsubscribe?.())
</script>

<template>
  <Teleport to="body">
    <div class="modal-backdrop" @mousedown.self="emit('close')">
      <section class="update-modal">
        <button class="icon-btn update-close" @click="emit('close')"><Icon name="x" :size="16" /></button>
        <div class="update-mark" :class="state.state"><Icon :name="state.state === 'downloaded' ? 'check-circle' : state.state === 'error' ? 'x' : 'arrow-up'" :size="24" /></div>
        <h2>{{ title }}</h2>
        <p class="update-state">{{ stateText }}</p>
        <p v-if="state.message && state.state !== 'checking'" class="update-message">{{ state.message }}</p>
        <div v-if="['downloading', 'downloaded'].includes(state.state)" class="update-progress"><div><i :style="{ width: `${state.percent}%` }" /></div><span>{{ formatBytes(state.transferred) }} / {{ formatBytes(state.total) }}</span></div>
        <div class="update-version"><span>当前版本 <b>{{ state.version || '0.6.4' }}</b></span><span v-if="state.updateVersion">新版本 <b>{{ state.updateVersion }}</b></span></div>
        <div class="update-actions">
          <button v-if="state.state === 'downloaded'" class="btn btn-primary" @click="install">重启并安装更新</button>
          <button v-else-if="state.state === 'available'" class="btn btn-primary" @click="download">下载更新</button>
          <button v-else-if="!['checking', 'downloading'].includes(state.state)" class="btn btn-primary" @click="check">重新检查</button>
          <button v-if="state.state === 'error'" class="btn" @click="openDownloadPage">前往官网下载</button>
          <button class="btn btn-ghost" @click="emit('close')">{{ state.state === 'downloaded' ? '稍后重启' : '关闭' }}</button>
        </div>
        <div class="update-trust"><Icon name="shield-check" :size="13" />企业更新源 · SHA-512 完整性校验 · 下载完成后才安装</div>
      </section>
    </div>
  </Teleport>
</template>

<style scoped>
.update-modal { position: relative; width: min(450px, 100%); padding: 32px 34px 24px; border: 1px solid var(--border); border-radius: var(--radius-xl); background: var(--bg-surface); box-shadow: var(--shadow-lg); text-align: center; }
.update-close { position: absolute; top: 14px; right: 14px; }
.update-mark { width: 54px; height: 54px; display: grid; place-items: center; margin: 0 auto 18px; border-radius: 16px; background: var(--accent-soft); color: var(--accent); }
.update-mark.downloaded { background: var(--success-soft); color: var(--success); }
.update-mark.error { background: var(--danger-soft); color: var(--danger); }
.update-modal h2 { margin: 0 0 9px; font-size: 21px; }
.update-state { margin: 0; color: var(--text-secondary); font-size: 13px; }
.update-message { margin: 12px auto 0; max-width: 350px; color: var(--text-tertiary); font-size: 11px; line-height: 1.6; word-break: break-word; }
.update-progress { margin: 22px 0 14px; }
.update-progress > div { height: 6px; overflow: hidden; border-radius: 6px; background: var(--bg-muted); }
.update-progress i { display: block; height: 100%; border-radius: 6px; background: var(--accent); transition: width .2s; }
.update-progress span { display: block; margin-top: 7px; color: var(--text-tertiary); font-size: 10px; }
.update-version { display: flex; justify-content: center; gap: 24px; margin: 20px 0; color: var(--text-tertiary); font-size: 11px; }
.update-version b { margin-left: 5px; color: var(--text-primary); }
.update-actions { display: flex; flex-direction: column; gap: 8px; }
.update-actions .btn { width: 100%; }
.update-trust { display: flex; align-items: center; justify-content: center; gap: 5px; margin-top: 22px; color: var(--text-tertiary); font-size: 10px; }
</style>
