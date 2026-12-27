<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import Icon from './Icon.vue'
import { copyText } from '../utils/contextMenu'
import { formatMessageTimestamp } from '../utils/datetime'

const props = withDefaults(defineProps<{
  content: string
  usage?: Record<string, unknown>
  createdAt?: string | null
  rating?: number
  compact?: boolean
}>(), { usage: () => ({}), createdAt: null, rating: 0, compact: false })
const emit = defineEmits<{ rate: [rating: number] }>()
const copied = ref(false), localRating = ref(props.rating)
let copiedTimer: number | undefined
watch(() => props.rating, value => { localRating.value = value })
const tokenLabel = computed(() => {
  const value = props.usage || {}
  const used = Number(value.used ?? value.total_tokens ?? value.totalTokens ?? 0)
  if (!used) return ''
  return `${used >= 1000 ? `${(used / 1000).toFixed(1).replace(/\.0$/, '')}K` : used} tok`
})
const timestamp = computed(() => formatMessageTimestamp(props.createdAt))
async function copy(): Promise<void> {
  await copyText(props.content)
  copied.value = true
  if (copiedTimer) window.clearTimeout(copiedTimer)
  copiedTimer = window.setTimeout(() => { copied.value = false }, 1500)
}
async function share(): Promise<void> {
  if (navigator.share) {
    try { await navigator.share({ title: 'WorkSpace AI 回复', text: props.content }); return } catch (exc) { if (exc instanceof DOMException && exc.name === 'AbortError') return }
  }
  await copy()
}
function rate(value: number): void {
  localRating.value = localRating.value === value ? 0 : value
  emit('rate', localRating.value)
}
</script>

<template>
  <div class="message-actions" :class="{ compact }">
    <button :title="copied ? '已复制' : '复制回复'" @click="copy"><Icon :name="copied ? 'check' : 'copy'" :size="14" /><span v-if="copied" class="action-text">已复制</span></button>
    <button title="回答有帮助" :class="{ active: localRating === 1 }" @click="rate(1)"><Icon name="thumbs-up" :size="14" /></button>
    <button title="回答需要改进" :class="{ active: localRating === -1 }" @click="rate(-1)"><Icon name="thumbs-down" :size="14" /></button>
    <button title="分享回复" @click="share"><Icon name="share-2" :size="14" /></button>
    <span v-if="tokenLabel" class="token-usage" title="本次会话当前上下文 Token 用量"><Icon name="database" :size="13" />用量 {{ tokenLabel }}</span>
    <time v-if="timestamp" :datetime="createdAt || undefined">{{ timestamp }}</time>
  </div>
</template>

<style scoped>
.message-actions { display: flex; align-items: center; gap: 3px; margin-top: 7px; color: var(--text-tertiary); }
.message-actions button { width: 27px; height: 27px; display: inline-flex; align-items: center; justify-content: center; gap: 4px; border: 0; border-radius: var(--radius-sm); background: transparent; color: var(--text-tertiary); }
.message-actions button:hover { background: var(--bg-hover); color: var(--text-primary); }
.message-actions button.active { background: var(--accent-soft); color: var(--accent); }
.message-actions button:has(.action-text) { width: auto; padding: 0 7px; }
.action-text { font-size: 10px; }
.token-usage { display: inline-flex; align-items: center; gap: 4px; margin-left: 9px; font-size: 10px; white-space: nowrap; }
.message-actions time { margin-left: 8px; font-size: 10px; white-space: nowrap; }
.message-actions.compact .token-usage { margin-left: 5px; }
.message-actions.compact time { margin-left: auto; }
@media (max-width: 640px) { .message-actions { flex-wrap: wrap; }.message-actions time { margin-left: 4px; } }
</style>
