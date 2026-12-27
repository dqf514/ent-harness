<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { api, ApiError, getApiBase, getToken } from '../api/client'
import Icon from './Icon.vue'
import type { MailAttachment, MailMessage } from '../mail/types'

const props = defineProps<{ accountId: string; initial?: Partial<MailMessage> & { forward_from?: string } }>()
const emit = defineEmits<{ close: []; saved: []; sent: [] }>()
const draftId = ref(''), saving = ref(false), sending = ref(false), error = ref(''), uploadInput = ref<HTMLInputElement | null>(null)
const form = ref({ to: '', cc: '', bcc: '', subject: '', text_body: '' })
const attachments = ref<MailAttachment[]>([])
const recipientCount = computed(() => [form.value.to, form.value.cc, form.value.bcc].flatMap(value => value.split(/[,;，]/).filter(item => item.trim())).length)

watch(() => props.initial, initial => {
  draftId.value = initial?.id || ''
  form.value = {
    to: (initial?.to || []).join(', '), cc: (initial?.cc || []).join(', '), bcc: (initial?.bcc || []).join(', '),
    subject: initial?.subject || '', text_body: initial?.text_body || '',
  }
  attachments.value = initial?.attachments || []
  error.value = ''
}, { immediate: true })

function addresses(value: string): string[] { return value.split(/[,;，]/).map(item => item.trim()).filter(Boolean) }
async function save(): Promise<MailMessage | null> {
  if (saving.value) return null
  saving.value = true; error.value = ''
  try {
    const payload = { account_id: props.accountId, to: addresses(form.value.to), cc: addresses(form.value.cc), bcc: addresses(form.value.bcc), subject: form.value.subject, text_body: form.value.text_body, forward_from: props.initial?.forward_from || '' }
    const result = await api<MailMessage>(draftId.value ? `/mail/drafts/${draftId.value}` : '/mail/drafts', { method: draftId.value ? 'PATCH' : 'POST', body: JSON.stringify(payload) })
    draftId.value = result.id
    attachments.value = result.attachments || []
    emit('saved')
    return result
  } catch (exc) { error.value = exc instanceof ApiError ? exc.message : '草稿保存失败'; return null } finally { saving.value = false }
}
async function send(): Promise<void> {
  const saved = await save()
  if (!saved || sending.value) return
  if (!window.confirm(`确定通过当前账号发送给 ${recipientCount.value} 位收件人吗？`)) return
  sending.value = true
  try { await api(`/mail/drafts/${draftId.value}/send`, { method: 'POST' }); emit('sent'); emit('close') } catch (exc) { error.value = exc instanceof ApiError ? exc.message : '发送失败，草稿已保留' } finally { sending.value = false }
}
async function addFiles(event: Event): Promise<void> {
  const input = event.target as HTMLInputElement
  const files = Array.from(input.files || [])
  input.value = ''
  if (!files.length) return
  const saved = await save()
  if (!saved) return
  try {
    const data = new FormData(); files.forEach(file => data.append('files', file))
    const response = await fetch(`${getApiBase()}/mail/messages/${draftId.value}/attachments`, { method: 'POST', headers: { Authorization: `Bearer ${getToken()}` }, body: data })
    const result = await response.json().catch(() => ({}))
    if (!response.ok) throw new Error(result.message || '附件上传失败')
    attachments.value = result.attachments || []
  } catch (exc) { error.value = exc instanceof Error ? exc.message : '附件上传失败' }
}
async function removeAttachment(item: MailAttachment): Promise<void> {
  if (!window.confirm(`确定移除附件“${item.name}”吗？`)) return
  try { await api(`/mail/attachments/${item.id}`, { method: 'DELETE' }); attachments.value = attachments.value.filter(attachment => attachment.id !== item.id) } catch (exc) { error.value = exc instanceof ApiError ? exc.message : '附件移除失败' }
}
async function removeDraft(): Promise<void> {
  if (!draftId.value || !window.confirm('确定将该草稿移入“已删除”吗？')) return
  try { await api(`/mail/messages/${draftId.value}`, { method: 'DELETE' }); emit('saved'); emit('close') } catch (exc) { error.value = exc instanceof ApiError ? exc.message : '删除失败' }
}
</script>

<template>
  <Teleport to="body"><div class="modal-backdrop" @mousedown.self="emit('close')"><section class="compose-modal"><header><div><Icon name="edit" :size="17" /><b>{{ draftId ? '编辑邮件草稿' : '写邮件' }}</b></div><button class="icon-btn" @click="emit('close')"><Icon name="x" :size="16" /></button></header><div class="compose-body">
    <div v-if="error" class="form-error">{{ error }}</div>
    <label>收件人<input v-model="form.to" placeholder="name@example.com；多个地址用逗号分隔" /></label>
    <div class="two"><label>抄送<input v-model="form.cc" placeholder="可选" /></label><label>密送<input v-model="form.bcc" placeholder="可选" /></label></div>
    <label>主题<input v-model="form.subject" placeholder="邮件主题" /></label>
    <label class="compose-content">正文<textarea v-model="form.text_body" rows="16" placeholder="输入邮件正文。智能体 起草的内容也可以在这里继续修改。" /></label>
    <div class="compose-attachments"><div><button class="btn btn-sm" @click="uploadInput?.click()"><Icon name="paperclip" :size="13" />添加附件</button><input ref="uploadInput" type="file" multiple hidden @change="addFiles" /><span>单个最大 25MB</span></div><div v-for="item in attachments" :key="item.id" class="compose-attachment"><Icon name="file-text" :size="14" /><span>{{ item.name }}<small>{{ (item.size / 1024).toFixed(1) }} KB</small></span><button class="icon-btn" title="移除附件" @click="removeAttachment(item)"><Icon name="x" :size="13" /></button></div></div>
  </div><footer class="compose-footer"><button v-if="draftId" class="btn btn-danger danger-zone" @click="removeDraft"><Icon name="trash" :size="13" />删除草稿</button><button class="btn" :disabled="saving || sending" @click="save">{{ saving ? '保存中…' : '保存草稿' }}</button><button class="btn btn-primary" :disabled="saving || sending || !form.to.trim()" @click="send"><Icon name="arrow-up-right" :size="14" />{{ sending ? '发送中…' : '发送' }}</button></footer></section></div></Teleport>
</template>

<style scoped>
.compose-modal { width: min(860px, 96vw); height: min(850px, 94vh); display: flex; flex-direction: column; overflow: hidden; border: 1px solid var(--border); border-radius: var(--radius-xl); background: var(--bg-surface); box-shadow: var(--shadow-lg); }
.compose-modal > header { display: flex; align-items: center; justify-content: space-between; padding: 14px 18px; border-bottom: 1px solid var(--border); }
.compose-modal > header > div { display: flex; align-items: center; gap: 8px; }
.compose-body { flex: 1; min-height: 0; overflow-y: auto; display: flex; flex-direction: column; gap: 10px; padding: 16px 20px; }
.compose-body label { display: flex; flex-direction: column; gap: 5px; color: var(--text-secondary); font-size: 11px; }
.compose-body input,.compose-body textarea { width: 100%; padding: 8px 10px; border: 1px solid var(--border); border-radius: var(--radius-md); background: var(--bg-surface); color: var(--text-primary); }
.compose-body .two { display: grid; grid-template-columns: 1fr 1fr; gap: 12px; }
.compose-content { flex: 1; min-height: 250px; }
.compose-content textarea { flex: 1; resize: vertical; line-height: 1.8; }
.compose-attachments { display: flex; flex-wrap: wrap; gap: 7px; }
.compose-attachments > div:first-child { width: 100%; display: flex; align-items: center; gap: 8px; }
.compose-attachments > div:first-child span { color: var(--text-tertiary); font-size: 9px; }
.compose-attachment { display: flex; align-items: center; gap: 6px; padding: 5px 7px; border: 1px solid var(--border); border-radius: var(--radius-md); }
.compose-attachment > span { display: flex; flex-direction: column; font-size: 10px; }
.compose-attachment small { color: var(--text-tertiary); }
.compose-footer { flex: none; display: flex; justify-content: flex-end; gap: 8px; padding: 12px 20px; border-top: 1px solid var(--border); background: var(--bg-surface); }
.danger-zone { margin-right: auto; }
.btn-danger { border-color: var(--danger); background: var(--danger-soft); color: var(--danger); }
.form-error { padding: 9px; border-radius: var(--radius-md); background: var(--danger-soft); color: var(--danger); font-size: 11px; }
</style>
