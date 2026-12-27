<script setup lang="ts">
import { computed } from 'vue'
import Icon from './Icon.vue'

export interface UploadJob {
  id: string
  name: string
  size: number
  loaded: number
  status: 'queue' | 'uploading' | 'processing' | 'done' | 'error' | 'cancelled'
  error?: string
}
const props = defineProps<{ jobs: UploadJob[]; open: boolean }>()
const emit = defineEmits<{ 'update:open': [value: boolean]; stop: []; clear: []; retry: [job: UploadJob] }>()
const activeCount = computed(() => props.jobs.filter(job => ['queue', 'uploading', 'processing'].includes(job.status)).length)
const doneCount = computed(() => props.jobs.filter(job => job.status === 'done').length)
const failedCount = computed(() => props.jobs.filter(job => job.status === 'error').length)
const totalBytes = computed(() => props.jobs.reduce((sum, job) => sum + job.size, 0))
const loadedBytes = computed(() => props.jobs.reduce((sum, job) => sum + Math.min(job.loaded, job.size), 0))
const overallPercent = computed(() => totalBytes.value ? Math.min(100, Math.round(loadedBytes.value / totalBytes.value * 100)) : 0)
function bytes(value: number): string { return value >= 1024 ** 2 ? `${(value / 1024 ** 2).toFixed(1)} MB` : `${Math.max(1, Math.round(value / 1024))} KB` }
function percent(job: UploadJob): number { return job.size ? Math.min(100, Math.round(job.loaded / job.size * 100)) : 0 }
function status(job: UploadJob): string {
  if (job.status === 'uploading') return `上传中 ${percent(job)}%`
  if (job.status === 'processing') return '服务端解析与切片中…'
  if (job.status === 'done') return '已完成'
  if (job.status === 'error') return job.error || '上传失败'
  if (job.status === 'cancelled') return '已取消'
  return '等待上传'
}
</script>

<template>
  <div class="upload-progress">
    <button v-if="jobs.length && (activeCount || open)" class="upload-floating" :class="{ complete: !activeCount }" @click="emit('update:open', !open)"><Icon :name="activeCount ? 'loader' : 'check-circle'" :size="14" :class="{ spin: activeCount }" /><span>{{ activeCount ? `上传中 ${overallPercent}%` : '上传完成' }}</span><i><b :style="{ width: `${overallPercent}%` }" /></i></button>
    <section v-if="open && jobs.length" class="upload-panel">
      <header><div><b>上传进度</b><span>完成 {{ doneCount }} / {{ jobs.length }}<template v-if="failedCount"> · 失败 {{ failedCount }}</template></span></div><div><button class="btn btn-sm" :disabled="!activeCount" @click="emit('stop')">停止</button><button class="btn btn-sm" @click="emit('clear')">清除已完成</button><button class="icon-btn" @click="emit('update:open', false)"><Icon name="x" :size="14" /></button></div></header>
      <div class="overall"><div><i :style="{ width: `${overallPercent}%` }" /></div><span>{{ bytes(loadedBytes) }} / {{ bytes(totalBytes) }} · {{ overallPercent }}%</span></div>
      <div class="upload-job-list"><article v-for="job in jobs" :key="job.id" :class="job.status"><div class="job-main"><Icon :name="job.status === 'done' ? 'check-circle' : job.status === 'error' ? 'x' : job.status === 'queue' ? 'file-text' : 'loader'" :size="14" :class="{ spin: ['uploading', 'processing'].includes(job.status) }" /><span :title="job.name">{{ job.name }}</span><small>{{ bytes(job.size) }}</small><button v-if="job.status === 'error'" class="retry" @click="emit('retry', job)">重试</button></div><div class="job-meta"><span :title="job.error">{{ status(job) }}</span></div><div v-if="['uploading', 'processing'].includes(job.status)" class="job-progress" :class="{ processing: job.status === 'processing' }"><i :style="job.status === 'uploading' ? { width: `${percent(job)}%` } : {}" /></div></article></div>
    </section>
  </div>
</template>

<style scoped>
.upload-progress { position: fixed; z-index: 80; right: 24px; bottom: 42px; width: min(390px, calc(100vw - 32px)); }
.upload-floating { display: flex; align-items: center; gap: 8px; margin-left: auto; padding: 8px 12px; border: 1px solid var(--border); border-radius: var(--radius-full); background: var(--bg-surface); box-shadow: var(--shadow-md); color: var(--accent); font-size: 11px; }
.upload-floating.complete { color: var(--success); }
.upload-floating > i { width: 70px; height: 4px; overflow: hidden; border-radius: 4px; background: var(--bg-muted); }
.upload-floating > i > b { display: block; height: 100%; background: var(--accent); transition: width .2s; }
.upload-panel { overflow: hidden; margin-bottom: 8px; border: 1px solid var(--border); border-radius: var(--radius-lg); background: var(--bg-surface); box-shadow: var(--shadow-lg); }
.upload-panel > header { display: flex; align-items: flex-start; justify-content: space-between; gap: 8px; padding: 13px 14px; border-bottom: 1px solid var(--border-subtle); }
.upload-panel > header > div:first-child { display: flex; flex-direction: column; gap: 4px; }
.upload-panel > header > div:last-child { display: flex; align-items: center; gap: 5px; }
.upload-panel > header span { color: var(--text-tertiary); font-size: 9px; }
.overall { display: flex; align-items: center; gap: 10px; padding: 10px 14px; border-bottom: 1px solid var(--border-subtle); }
.overall > div { flex: 1; height: 6px; overflow: hidden; border-radius: 6px; background: var(--bg-muted); }
.overall i { display: block; height: 100%; background: var(--accent); transition: width .2s; }
.overall span { color: var(--text-tertiary); font-size: 9px; }
.upload-job-list { max-height: 330px; overflow-y: auto; padding: 6px 12px 10px; }
.upload-job-list article { padding: 8px 0; border-bottom: 1px solid var(--border-subtle); }
.job-main { display: flex; align-items: center; gap: 7px; }
.job-main > span { flex: 1; overflow: hidden; font-size: 10px; text-overflow: ellipsis; white-space: nowrap; }
.job-main > small { color: var(--text-tertiary); font-size: 9px; }
.job-meta { margin: 4px 0 0 21px; color: var(--text-tertiary); font-size: 9px; }
.job-progress { height: 4px; overflow: hidden; margin: 6px 0 0 21px; border-radius: 4px; background: var(--bg-muted); }
.job-progress i { display: block; height: 100%; background: var(--accent); transition: width .2s; }
.job-progress.processing i { width: 45%; animation: processing 1.2s ease-in-out infinite; }
article.done .job-main { color: var(--success); }
article.error .job-main { color: var(--danger); }
.retry { border: 0; background: transparent; color: var(--accent); font-size: 9px; }
.spin { animation: spin 1s linear infinite; }
@keyframes spin { to { transform: rotate(360deg); } }
@keyframes processing { from { transform: translateX(-100%); } to { transform: translateX(230%); } }
</style>
