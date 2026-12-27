<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { api, ApiError } from '../api/client'
import Icon from './Icon.vue'
import type { MailFolder, MailRule } from '../mail/types'

const props = defineProps<{ accountId: string; folders: MailFolder[] }>()
const emit = defineEmits<{ close: []; changed: [] }>()
const rules = ref<MailRule[]>([]), ruleId = ref(''), saving = ref(false), error = ref(''), notice = ref('')
const form = ref({ name: '', enabled: true, priority: 100, from_contains: '', subject_contains: '', contains: '', unread_only: true, has_attachments: false, mark_read: false, star: false, move_folder_id: '' })

async function load(): Promise<void> { try { rules.value = (await api<{ items: MailRule[] }>(`/mail/accounts/${props.accountId}/rules`)).items } catch (exc) { error.value = exc instanceof ApiError ? exc.message : '规则加载失败' } }
function edit(rule?: MailRule): void {
  ruleId.value = rule?.id || ''
  form.value = rule ? { name: rule.name, enabled: rule.enabled, priority: rule.priority, from_contains: String(rule.conditions.from_contains || ''), subject_contains: String(rule.conditions.subject_contains || ''), contains: String(rule.conditions.contains || ''), unread_only: rule.conditions.unread_only !== false, has_attachments: Boolean(rule.conditions.has_attachments), mark_read: Boolean(rule.actions.mark_read), star: Boolean(rule.actions.star), move_folder_id: String(rule.actions.move_folder_id || '') } : { name: '', enabled: true, priority: 100, from_contains: '', subject_contains: '', contains: '', unread_only: true, has_attachments: false, mark_read: false, star: false, move_folder_id: '' }
  error.value = ''
}
async function save(): Promise<void> {
  if (!form.value.name.trim() || saving.value) return
  saving.value = true; error.value = ''
  try {
    const payload = { account_id: props.accountId, name: form.value.name, enabled: form.value.enabled, priority: form.value.priority, conditions: { from_contains: form.value.from_contains, subject_contains: form.value.subject_contains, contains: form.value.contains, unread_only: form.value.unread_only, has_attachments: form.value.has_attachments }, actions: { mark_read: form.value.mark_read, star: form.value.star, ...(form.value.move_folder_id ? { move_folder_id: form.value.move_folder_id } : {}) } }
    await api(ruleId.value ? `/mail/rules/${ruleId.value}` : '/mail/rules', { method: ruleId.value ? 'PATCH' : 'POST', body: JSON.stringify(payload) })
    notice.value = '规则已保存'; await load(); emit('changed'); edit()
  } catch (exc) { error.value = exc instanceof ApiError ? exc.message : '规则保存失败' } finally { saving.value = false }
}
async function remove(): Promise<void> {
  if (!ruleId.value || !window.confirm('确定删除该自动整理规则吗？已整理的邮件不会自动恢复。')) return
  try { await api(`/mail/rules/${ruleId.value}`, { method: 'DELETE' }); await load(); emit('changed'); edit() } catch (exc) { error.value = exc instanceof ApiError ? exc.message : '删除失败' }
}
async function applyNow(): Promise<void> {
  if (!window.confirm('确定对当前账号最近 500 封邮件执行启用中的规则吗？邮件可能被打标签、标为已读或移动文件夹。')) return
  try { const result = await api<{ matched: number }>(`/mail/accounts/${props.accountId}/rules/apply`, { method: 'POST' }); notice.value = `已按规则整理 ${result.matched} 封邮件`; emit('changed') } catch (exc) { error.value = exc instanceof ApiError ? exc.message : '执行失败' }
}
onMounted(load)
</script>

<template>
  <Teleport to="body"><div class="modal-backdrop" @mousedown.self="emit('close')"><section class="rules-modal"><div class="modal-head"><div><h2>自动邮件整理规则</h2><p>新同步邮件自动执行，也可手动应用到最近邮件</p></div><div><button class="btn btn-sm" @click="applyNow">立即应用规则</button><button class="icon-btn" @click="emit('close')"><Icon name="x" :size="16" /></button></div></div><div class="rules-body"><aside><button class="btn btn-primary btn-sm" @click="edit()"><Icon name="plus" :size="13" />新建规则</button><button v-for="rule in rules" :key="rule.id" :class="{ active: ruleId === rule.id }" @click="edit(rule)"><b>{{ rule.name }}</b><span>{{ rule.enabled ? '已启用' : '已停用' }} · 优先级 {{ rule.priority }}</span></button><p v-if="!rules.length">还没有自动整理规则</p></aside><main><div v-if="error" class="form-error">{{ error }}</div><div v-if="notice" class="form-notice">{{ notice }}</div><div class="two"><label>规则名称<input v-model="form.name" placeholder="例如：发票自动归档" /></label><label>优先级（越小越先执行）<input v-model.number="form.priority" type="number" /></label></div><label class="check"><input v-model="form.enabled" type="checkbox" />启用规则</label><h3>满足以下条件</h3><div class="two"><label>发件人包含<input v-model="form.from_contains" placeholder="billing@example.com" /></label><label>主题包含<input v-model="form.subject_contains" placeholder="发票 / 合同" /></label></div><label>主题或摘要包含<input v-model="form.contains" placeholder="可选关键词" /></label><div class="checks"><label class="check"><input v-model="form.unread_only" type="checkbox" />仅未读邮件</label><label class="check"><input v-model="form.has_attachments" type="checkbox" />必须有附件</label></div><h3>执行动作</h3><div class="checks"><label class="check"><input v-model="form.mark_read" type="checkbox" />标记为已读</label><label class="check"><input v-model="form.star" type="checkbox" />添加星标</label></div><label>移动到文件夹<select v-model="form.move_folder_id"><option value="">不移动</option><option v-for="folder in folders" :key="folder.id" :value="folder.id">{{ folder.name }}</option></select></label><div class="rule-footer"><button v-if="ruleId" class="btn btn-danger danger-zone" @click="remove"><Icon name="trash" :size="13" />删除规则</button><button class="btn" @click="edit()">清空</button><button class="btn btn-primary" :disabled="saving || !form.name.trim()" @click="save">保存规则</button></div></main></div></section></div></Teleport>
</template>

<style scoped>
.rules-modal { width: min(920px, 95vw); height: min(680px, 90vh); display: flex; flex-direction: column; overflow: hidden; border: 1px solid var(--border); border-radius: var(--radius-xl); background: var(--bg-surface); box-shadow: var(--shadow-lg); }
.rules-modal .modal-head > div { display: flex; align-items: center; gap: 8px; }
.rules-modal .modal-head p { margin: 4px 0 0; color: var(--text-tertiary); font-size: 10px; }
.rules-body { flex: 1; min-height: 0; display: grid; grid-template-columns: 240px 1fr; }
.rules-body > aside { overflow-y: auto; padding: 12px; border-right: 1px solid var(--border); background: var(--bg-subtle); }
.rules-body > aside > button:not(.btn) { width: 100%; display: flex; flex-direction: column; gap: 4px; margin-top: 6px; padding: 10px; border: 0; border-radius: var(--radius-md); background: transparent; color: var(--text-primary); text-align: left; }
.rules-body > aside > button.active { background: var(--accent-soft); color: var(--accent); }
.rules-body > aside span,.rules-body > aside p { color: var(--text-tertiary); font-size: 10px; }
.rules-body > main { overflow-y: auto; display: flex; flex-direction: column; gap: 12px; padding: 18px 22px; }
.rules-body main label { display: flex; flex-direction: column; gap: 6px; color: var(--text-secondary); font-size: 11px; }
.rules-body input,.rules-body select { min-height: 36px; padding: 7px 9px; border: 1px solid var(--border); border-radius: var(--radius-md); background: var(--bg-surface); color: var(--text-primary); }
.rules-body .two { display: grid; grid-template-columns: 1fr 1fr; gap: 12px; }
.rules-body h3 { margin: 8px 0 0; font-size: 12px; }
.rules-body .checks { display: flex; gap: 20px; }
.rules-body .check { flex-direction: row; align-items: center; }
.rule-footer { display: flex; justify-content: flex-end; gap: 8px; margin-top: auto; padding-top: 14px; border-top: 1px solid var(--border); }
.danger-zone { margin-right: auto; }
.btn-danger { border-color: var(--danger); background: var(--danger-soft); color: var(--danger); }
.form-error { padding: 9px; border-radius: var(--radius-md); background: var(--danger-soft); color: var(--danger); font-size: 11px; }
.form-notice { padding: 9px; border-radius: var(--radius-md); background: var(--success-soft); color: var(--success); font-size: 11px; }
</style>
