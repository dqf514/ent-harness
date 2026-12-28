<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'

const props = withDefaults(defineProps<{ source: string; saving?: boolean }>(), { saving: false })
const emit = defineEmits<{ cancel: []; cropped: [blob: Blob] }>()
const SIZE = 280
const imageEl = ref<HTMLImageElement | null>(null)
const natural = ref({ width: 0, height: 0 }), zoom = ref(1), offsetX = ref(0), offsetY = ref(0), localError = ref('')
let dragging: { pointerId: number; startX: number; startY: number; offsetX: number; offsetY: number } | null = null
const baseScale = computed(() => natural.value.width ? Math.max(SIZE / natural.value.width, SIZE / natural.value.height) : 1)
const baseWidth = computed(() => natural.value.width * baseScale.value), baseHeight = computed(() => natural.value.height * baseScale.value)
const displayScale = computed(() => baseScale.value * zoom.value)
function clampOffsets(): void {
  const maxX = Math.max(0, (baseWidth.value * zoom.value - SIZE) / 2), maxY = Math.max(0, (baseHeight.value * zoom.value - SIZE) / 2)
  offsetX.value = Math.min(maxX, Math.max(-maxX, offsetX.value)); offsetY.value = Math.min(maxY, Math.max(-maxY, offsetY.value))
}
watch(zoom, clampOffsets)
const imageStyle = computed(() => ({
  width: `${baseWidth.value}px`, height: `${baseHeight.value}px`,
  transform: `translate(calc(-50% + ${offsetX.value}px), calc(-50% + ${offsetY.value}px)) scale(${zoom.value})`,
}))
function pointerDown(event: PointerEvent): void {
  if ((event.target as HTMLElement).closest('.crop-zoom-control')) return
  dragging = { pointerId: event.pointerId, startX: event.clientX, startY: event.clientY, offsetX: offsetX.value, offsetY: offsetY.value }
  ;(event.currentTarget as HTMLElement).setPointerCapture(event.pointerId)
}
function pointerMove(event: PointerEvent): void {
  if (!dragging || dragging.pointerId !== event.pointerId) return
  offsetX.value = dragging.offsetX + (event.clientX - dragging.startX)
  offsetY.value = dragging.offsetY + (event.clientY - dragging.startY)
  clampOffsets()
}
function pointerUp(event: PointerEvent): void { if (dragging?.pointerId === event.pointerId) dragging = null }
function onWheel(event: WheelEvent): void {
  zoom.value = Math.min(3, Math.max(1, Number((zoom.value - event.deltaY * 0.0015).toFixed(2))))
}
function confirm(): void {
  const canvas = document.createElement('canvas')
  canvas.width = 512; canvas.height = 512
  const ctx = canvas.getContext('2d'), image = imageEl.value
  if (!ctx || !image || !natural.value.width) { localError.value = '图片尚未加载完成'; return }
  const shownWidth = natural.value.width * displayScale.value, shownHeight = natural.value.height * displayScale.value
  const left = SIZE / 2 - shownWidth / 2 + offsetX.value, top = SIZE / 2 - shownHeight / 2 + offsetY.value
  const sx = -left / displayScale.value, sy = -top / displayScale.value, side = SIZE / displayScale.value
  ctx.fillStyle = '#fff'; ctx.fillRect(0, 0, 512, 512)
  ctx.drawImage(image, sx, sy, side, side, 0, 0, 512, 512)
  canvas.toBlob(blob => { if (blob) emit('cropped', blob); else localError.value = '图片处理失败，请重试' }, 'image/jpeg', 0.9)
}
</script>

<template>
  <Teleport to="body">
    <div class="avatar-cropper" role="dialog" aria-modal="true" aria-label="裁切头像">
      <header><button class="crop-text-btn" :disabled="saving" @click="emit('cancel')">取消</button><b>调整头像</b><button class="crop-confirm" :disabled="saving || !natural.width" data-testid="confirm-avatar-crop" @click="confirm">{{ saving ? '上传中…' : '确定' }}</button></header>
      <main><p class="crop-hint">拖动图片调整位置，下方滑块缩放</p><div class="crop-stage" :style="{ width: `${SIZE}px`, height: `${SIZE}px` }" data-testid="avatar-crop-stage" @pointerdown="pointerDown" @pointermove="pointerMove" @pointerup="pointerUp" @pointercancel="pointerUp" @wheel.prevent="onWheel"><img ref="imageEl" :src="source" :style="imageStyle" alt="待裁切头像" draggable="false" @load="natural = { width: ($event.target as HTMLImageElement).naturalWidth, height: ($event.target as HTMLImageElement).naturalHeight }; clampOffsets()" /><div class="crop-ring" /></div><label class="crop-zoom-control"><span>−</span><input v-model.number="zoom" type="range" min="1" max="3" step="0.01" aria-label="头像缩放" data-testid="avatar-zoom" /><span>＋</span><b>{{ zoom.toFixed(1) }}×</b></label><p v-if="localError" class="crop-error">{{ localError }}</p></main>
    </div>
  </Teleport>
</template>

<style scoped>
.avatar-cropper { position: fixed; inset: 0; z-index: 420; display: flex; flex-direction: column; background: #111827; color: #fff; }
.avatar-cropper > header { display: flex; align-items: center; justify-content: space-between; min-height: calc(56px + env(safe-area-inset-top, 0px)); padding: env(safe-area-inset-top, 0px) 16px 0; }
.avatar-cropper header b { font-size: 16px; }
.crop-text-btn,.crop-confirm { min-width: 60px; height: 36px; border: 0; border-radius: 8px; background: transparent; color: #fff; font-size: 14px; }
.crop-confirm { background: var(--accent); font-weight: 600; }
.crop-confirm:disabled,.crop-text-btn:disabled { opacity: .5; }
.avatar-cropper main { flex: 1; display: flex; flex-direction: column; align-items: center; justify-content: center; padding-bottom: calc(28px + env(safe-area-inset-bottom, 0px)); }
.crop-hint { margin: 0 0 24px; color: #cbd5e1; font-size: 13px; }
.crop-stage { position: relative; overflow: hidden; touch-action: none; user-select: none; cursor: grab; }
.crop-stage:active { cursor: grabbing; }
.crop-stage img { position: absolute; left: 50%; top: 50%; max-width: none; user-select: none; pointer-events: none; }
.crop-ring { position: absolute; inset: 0; border: 2px solid #fff; border-radius: 50%; box-shadow: 0 0 0 999px rgb(0 0 0 / 62%); pointer-events: none; }
.crop-zoom-control { display: flex; align-items: center; gap: 10px; width: min(300px, 84vw); margin-top: 28px; color: #cbd5e1; font-size: 15px; }
.crop-zoom-control input { flex: 1; accent-color: var(--accent); }
.crop-zoom-control b { min-width: 34px; font-size: 12px; }
.crop-error { color: #fca5a5; font-size: 12px; }
</style>
