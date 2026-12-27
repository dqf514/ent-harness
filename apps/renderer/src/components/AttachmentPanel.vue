<script setup lang="ts">
import { onMounted, ref, watch } from 'vue'
import { api, ApiError, getApiBase, getToken } from '../api/client'
import FilePreviewDialog from './FilePreviewDialog.vue'
import Icon from './Icon.vue'
import { copyText, type ContextMenuItem } from '../utils/contextMenu'

const props = withDefaults(defineProps<{ resourceType: string; resourceId: string; title?: string; category?: string }>(), { title: '附件', category: 'general' })
const items = ref<any[]>([]), files = ref<File[]>([]), loading = ref(false), uploading = ref(false), error = ref('')
const description = ref(''), visibility = ref('resource'), aiIndex = ref(false), allowExternal = ref(false), preview = ref<{ url: string; name: string } | null>(null), previewItem = ref<any>(null)
const inputRef = ref<HTMLInputElement | null>(null), dragActive = ref(false)
const visibilityLabels: Record<string, string> = { owner: '仅本人', resource: '业务授权', team: '团队内部' }
const statusLabels: Record<string, string> = { ready: '已解析', partial: '部分可检索', pending: '解析中', failed: '解析失败' }

async function load(): Promise<void> {
  if (!props.resourceId) return
  loading.value = true; error.value = ''
  try { items.value = (await api<{ items: any[] }>(`/attachments/${props.resourceType}/${props.resourceId}`)).items } catch (exc) { error.value = exc instanceof ApiError ? exc.message : '附件加载失败' } finally { loading.value = false }
}
function pickFiles(event: Event): void {
  const input = event.target as HTMLInputElement
  files.value = [...files.value, ...Array.from(input.files || [])]
  input.value = ''
}
function onDrop(event: DragEvent): void {
  dragActive.value = false
  files.value = [...files.value, ...Array.from(event.dataTransfer?.files || [])]
}
function removePending(index: number): void { files.value.splice(index, 1) }
function formatSize(bytes: number): string { return bytes > 1024 * 1024 ? `${(bytes / 1024 / 1024).toFixed(1)} MB` : `${(bytes / 1024).toFixed(1)} KB` }
async function upload(): Promise<void> {
  if (!files.value.length || uploading.value) return
  uploading.value = true; error.value = ''
  try {
    const form = new FormData()
    files.value.forEach(file => form.append('files', file))
    form.append('category', props.category)
    form.append('description', description.value)
    form.append('visibility', visibility.value)
    form.append('ai_index', String(aiIndex.value))
    form.append('allow_external_model', String(allowExternal.value))
    const response = await fetch(`${getApiBase()}/attachments/${props.resourceType}/${props.resourceId}`, { method: 'POST', headers: { Authorization: `Bearer ${getToken()}` }, body: form })
    const data = await response.json().catch(() => ({}))
    if (!response.ok) throw new Error(data.message || '附件上传失败')
    files.value = []; description.value = ''; aiIndex.value = false; allowExternal.value = false
    await load()
  } catch (exc) { error.value = exc instanceof Error ? exc.message : '附件上传失败' } finally { uploading.value = false }
}
function open(item: any): void {
  previewItem.value = item
  preview.value = { url: item.url, name: item.name }
}
async function openExternal(item: any): Promise<void> {
  if (window.entDesktop?.openFile) await window.entDesktop.openFile({ url: item.url, name: item.name, mode: 'external' })
  else window.open(item.url, '_blank', 'noopener')
}
function attachmentMenu(item: any): ContextMenuItem[] {
  return [
    { id: 'open', label: '应用内打开', icon: 'arrow-up-right', action: () => open(item) },
    { id: 'external', label: window.entDesktop?.openFile ? '外部程序打开' : '新标签页打开', icon: 'arrow-up-right', action: () => openExternal(item) },
    { id: 'copy', label: '复制文件名', icon: 'copy', action: () => copyText(item.name) },
  ]
}
async function remove(item: any): Promise<void> {
  if (!window.confirm(`确定删除附件“${item.name}”？`)) return
  preview.value = null
  previewItem.value = null
  try { await api(`/attachments/${item.id}`, { method: 'DELETE' }); await load() } catch (exc) { error.value = exc instanceof ApiError ? exc.message : '删除失败' }
}
watch(() => props.resourceId, load)
onMounted(load)
</script>

<template>
  <section class="attachment-panel" :class="{ 'drag-active': dragActive }" @dragover.prevent="dragActive = true" @dragleave.prevent="dragActive = false" @drop.prevent="onDrop">
    <div class="attachment-head"><div><Icon name="paperclip" :size="15" /><b>{{ title }}</b><span>{{ items.length }} 个文件</span></div><button class="btn btn-sm" @click="inputRef?.click()"><Icon name="plus" :size="13" />添加附件</button><input ref="inputRef" type="file" multiple hidden @change="pickFiles" /></div>
    <div v-if="dragActive" class="attachment-drop">释放以添加多个附件</div>
    <div v-if="files.length" class="upload-box">
      <div class="pending-files"><span v-for="(file, index) in files" :key="`${file.name}-${index}`">{{ file.name }}<small>{{ formatSize(file.size) }}</small><button title="移除" @click="removePending(index)">×</button></span></div>
      <textarea v-model="description" rows="2" placeholder="附件说明（可选）" />
      <div class="policy-grid"><label>可见范围<select v-model="visibility"><option value="resource">所属业务授权用户</option><option value="owner">仅本人可见</option><option value="team">团队内部用户</option></select></label><label class="policy-check"><input v-model="aiIndex" type="checkbox" />允许 AI 检索此附件</label><label v-if="aiIndex" class="policy-check"><input v-model="allowExternal" type="checkbox" />允许发送给外部模型</label></div>
      <div class="upload-actions"><span>原件与提取文本使用相同权限；未开放 AI 索引时不会进入研究检索。</span><button class="btn btn-primary btn-sm" :disabled="uploading" @click="upload">{{ uploading ? '上传并解析中…' : `上传 ${files.length} 个附件` }}</button></div>
    </div>
    <div v-if="error" class="attachment-error">{{ error }}</div>
    <div v-if="loading" class="attachment-empty">附件加载中…</div>
    <div v-else-if="!items.length" class="attachment-empty">暂无附件，可一次选择多个文件上传</div>
    <div v-else class="attachment-list"><div v-for="item in items" :key="item.id" class="attachment-row" v-contextmenu="attachmentMenu(item)"><span class="attachment-icon"><Icon name="file-text" :size="16" /></span><div class="attachment-info"><div><b>{{ item.name }}</b><span class="chip" :class="item.parse_status === 'ready' ? 'chip-success' : item.parse_status === 'failed' ? 'chip-danger' : 'chip-neutral'">{{ statusLabels[item.parse_status] || item.parse_status }}</span><span v-if="item.ai_index" class="chip chip-accent">AI 可检索</span></div><p>{{ formatSize(item.size) }} · {{ visibilityLabels[item.visibility] }} · {{ item.uploaded_by_name || item.uploaded_by }}<span v-if="item.allow_external_model"> · 允许外部模型</span></p><small v-if="item.parse_message">{{ item.parse_message }}</small></div><div class="attachment-actions"><button class="btn btn-sm" @click="open(item)">打开</button></div></div></div>
    <FilePreviewDialog :file="preview" allow-delete @close="preview = null" @delete="remove(previewItem)" />
  </section>
</template>

<style scoped>
.attachment-panel { position: relative; margin-top: 16px; border-top: 1px solid var(--border-subtle); padding-top: 16px; }
.attachment-panel.drag-active { outline: 2px dashed var(--accent); outline-offset: 5px; border-radius: var(--radius-md); }
.attachment-drop { position: absolute; z-index: 2; inset: 0; display: grid; place-items: center; border-radius: var(--radius-md); background: var(--accent-soft); color: var(--accent); font-size: 12px; pointer-events: none; }
.attachment-head { display: flex; align-items: center; justify-content: space-between; margin-bottom: 12px; }
.attachment-head > div { display: flex; align-items: center; gap: 7px; }
.attachment-head > div > span { color: var(--text-tertiary); font-size: 10px; }
.upload-box { margin-bottom: 14px; padding: 13px; border: 1px dashed var(--border-strong); border-radius: var(--radius-md); background: var(--bg-subtle); }
.pending-files { display: flex; flex-wrap: wrap; gap: 6px; margin-bottom: 10px; }
.pending-files > span { display: flex; align-items: center; gap: 5px; padding: 4px 7px; border-radius: var(--radius-sm); background: var(--bg-surface); font-size: 10px; }
.pending-files small { color: var(--text-tertiary); }
.pending-files button { padding: 0 2px; border: 0; background: transparent; color: var(--text-tertiary); }
.upload-box textarea { width: 100%; padding: 8px; border: 1px solid var(--border); border-radius: var(--radius-md); background: var(--bg-surface); color: var(--text-primary); }
.policy-grid { display: flex; align-items: center; flex-wrap: wrap; gap: 14px; margin: 10px 0; }
.policy-grid > label:first-child { display: flex; align-items: center; gap: 7px; color: var(--text-secondary); font-size: 11px; }
.policy-grid select { height: 29px; border: 1px solid var(--border); border-radius: var(--radius-sm); background: var(--bg-surface); color: var(--text-primary); }
.policy-check { display: flex; align-items: center; gap: 5px; color: var(--text-secondary); font-size: 11px; }
.upload-actions { display: flex; align-items: center; justify-content: space-between; gap: 12px; }
.upload-actions > span { max-width: 70%; color: var(--text-tertiary); font-size: 10px; line-height: 1.5; }
.attachment-row { display: flex; align-items: center; gap: 10px; padding: 10px 0; border-bottom: 1px solid var(--border-subtle); }
.attachment-icon { width: 30px; height: 30px; display: grid; flex: none; place-items: center; border-radius: 8px; background: var(--accent-soft); color: var(--accent); }
.attachment-info { flex: 1; min-width: 0; }
.attachment-info > div { display: flex; align-items: center; flex-wrap: wrap; gap: 6px; }
.attachment-info b { overflow: hidden; font-size: 12px; text-overflow: ellipsis; white-space: nowrap; }
.attachment-info p { margin: 4px 0 0; color: var(--text-tertiary); font-size: 10px; }
.attachment-info small { display: block; margin-top: 4px; color: var(--warning); font-size: 10px; }
.attachment-actions { display: flex; align-items: center; gap: 4px; }
.attachment-empty { padding: 18px; color: var(--text-tertiary); font-size: 11px; text-align: center; }
.attachment-error { margin-bottom: 10px; padding: 8px 10px; border-radius: var(--radius-sm); background: var(--danger-soft); color: var(--danger); font-size: 11px; }
</style>
