<script setup lang="ts">
import { ref, watch } from 'vue'
import { api, ApiError } from '../api/client'
import Icon from './Icon.vue'
import type { MailFolder } from '../mail/types'

const props = defineProps<{ accountId: string; folders: MailFolder[]; folder: MailFolder | null; parentId?: string }>()
const emit = defineEmits<{ close: []; saved: [] }>()
const name = ref(''), parentId = ref(''), saving = ref(false), error = ref('')
watch(() => props.folder, folder => { name.value = folder?.name || ''; parentId.value = folder?.parent_id || props.parentId || '' }, { immediate: true })
function label(folder: MailFolder): string {
  let depth = 0, current = folder
  while (current.parent_id && depth < 8) { depth += 1; current = props.folders.find(item => item.id === current.parent_id) || current }
  return `${'　'.repeat(depth)}${folder.name}`
}
async function save(): Promise<void> {
  if (!name.value.trim() || saving.value) return
  saving.value = true; error.value = ''
  try {
    await api(props.folder ? `/mail/folders/${props.folder.id}` : `/mail/accounts/${props.accountId}/folders`, { method: props.folder ? 'PATCH' : 'POST', body: JSON.stringify({ name: name.value, parent_id: parentId.value || null }) })
    emit('saved'); emit('close')
  } catch (exc) { error.value = exc instanceof ApiError ? exc.message : '保存失败' } finally { saving.value = false }
}
async function remove(): Promise<void> {
  if (!props.folder || !window.confirm(`确定删除文件夹“${props.folder.name}”吗？有邮件或子文件夹时系统会拒绝删除。`)) return
  try { await api(`/mail/folders/${props.folder.id}`, { method: 'DELETE' }); emit('saved'); emit('close') } catch (exc) { error.value = exc instanceof ApiError ? exc.message : '删除失败' }
}
</script>

<template>
  <Teleport to="body"><div class="modal-backdrop" @mousedown.self="emit('close')"><section class="modal folder-modal"><div class="modal-head"><h2>{{ folder ? '编辑邮件文件夹' : '新建邮件文件夹' }}</h2><button class="icon-btn" @click="emit('close')"><Icon name="x" :size="16" /></button></div><div class="modal-body"><label>文件夹名称<input v-model="name" maxlength="128" placeholder="例如：重要客户" /></label><label>上级文件夹<select v-model="parentId"><option value="">根目录</option><option v-for="item in folders.filter(item => item.id !== folder?.id)" :key="item.id" :value="item.id">{{ label(item) }}</option></select></label><p class="folder-note">支持多层级整理。系统文件夹固定保留；有邮件或子文件夹的目录不能删除。</p><div v-if="error" class="form-error">{{ error }}</div></div><div class="modal-foot record-actions"><button v-if="folder" class="btn btn-danger danger-zone" @click="remove"><Icon name="trash" :size="13" />删除文件夹</button><button class="btn" @click="emit('close')">取消</button><button class="btn btn-primary" :disabled="saving || !name.trim()" @click="save">保存</button></div></section></div></Teleport>
</template>

<style scoped>
.folder-modal { width: min(460px, 94vw); }
.folder-modal .modal-body { display: flex; flex-direction: column; gap: 13px; }
.folder-modal label { display: flex; flex-direction: column; gap: 6px; color: var(--text-secondary); font-size: 12px; }
.folder-modal input,.folder-modal select { min-height: 37px; padding: 8px 10px; border: 1px solid var(--border); border-radius: var(--radius-md); background: var(--bg-surface); color: var(--text-primary); }
.folder-note { margin: 0; color: var(--text-tertiary); font-size: 10px; line-height: 1.7; }
.form-error { padding: 9px; border-radius: var(--radius-md); background: var(--danger-soft); color: var(--danger); font-size: 11px; }
.danger-zone { margin-right: auto; }
.btn-danger { border-color: var(--danger); background: var(--danger-soft); color: var(--danger); }
.record-actions { position: sticky; bottom: 0; background: var(--bg-surface); }
</style>
