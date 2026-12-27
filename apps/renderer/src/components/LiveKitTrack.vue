<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { Track } from 'livekit-client'

const props = withDefaults(defineProps<{ track: Track; muted?: boolean }>(), { muted: false })
const mediaRef = ref<HTMLMediaElement | null>(null)
function attach(): void {
  if (mediaRef.value) props.track.attach(mediaRef.value)
}
function detach(): void { props.track.detach() }
onMounted(attach)
watch(() => props.track, (_next, previous) => { previous?.detach(); attach() })
onBeforeUnmount(detach)
</script>

<template>
  <video v-if="track.kind === Track.Kind.Video" ref="mediaRef" autoplay playsinline :muted="muted" />
  <audio v-else ref="mediaRef" autoplay />
</template>

<style scoped>
video { width: 100%; height: 100%; display: block; object-fit: cover; background: #080b12; }
audio { display: none; }
</style>
