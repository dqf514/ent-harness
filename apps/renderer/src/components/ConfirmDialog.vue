<script setup lang="ts">
import Icon from './Icon.vue'

withDefaults(defineProps<{
  title: string
  message: string
  confirmLabel?: string
  busy?: boolean
  danger?: boolean
}>(), { confirmLabel: '确认删除', busy: false, danger: true })

const emit = defineEmits<{ cancel: []; confirm: [] }>()
</script>

<template>
  <Teleport to="body">
    <div class="modal-backdrop confirm-backdrop" @mousedown.self="emit('cancel')">
      <section class="confirm-dialog" role="alertdialog" aria-modal="true" :aria-label="title">
        <span class="confirm-icon" :class="{ danger }"><Icon :name="danger ? 'trash' : 'check-circle'" :size="20" /></span>
        <h2>{{ title }}</h2>
        <p>{{ message }}</p>
        <div class="confirm-actions">
          <button class="btn" :disabled="busy" @click="emit('cancel')">取消</button>
          <button class="btn" :class="danger ? 'btn-danger' : 'btn-primary'" :disabled="busy" @click="emit('confirm')">{{ busy ? '处理中…' : confirmLabel }}</button>
        </div>
      </section>
    </div>
  </Teleport>
</template>

<style scoped>
.confirm-backdrop { z-index: 220; }
.confirm-dialog { width: min(430px, calc(100vw - 32px)); padding: 26px; border: 1px solid var(--border); border-radius: var(--radius-xl); background: var(--bg-surface); box-shadow: var(--shadow-lg); }
.confirm-icon { width: 42px; height: 42px; display: grid; place-items: center; margin-bottom: 16px; border-radius: 12px; background: var(--accent-soft); color: var(--accent); }
.confirm-icon.danger { background: var(--danger-soft); color: var(--danger); }
.confirm-dialog h2 { margin: 0 0 9px; font-size: 18px; }
.confirm-dialog p { margin: 0; color: var(--text-secondary); font-size: 12px; line-height: 1.8; white-space: pre-line; }
.confirm-actions { display: flex; justify-content: flex-end; gap: 8px; margin-top: 24px; }
.btn-danger { border-color: var(--danger); background: var(--danger); color: var(--accent-contrast); }
</style>
