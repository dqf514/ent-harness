<script setup lang="ts">
import { ref, watch } from 'vue'
import { api, ApiError } from '../api/client'
import ConfirmDialog from './ConfirmDialog.vue'
import Icon from './Icon.vue'
import { setOperationStatus } from '../stores/status'

interface Contact {
  id: string; name: string; job_title: string; department: string; phone: string; email: string
  is_primary: boolean; is_active: boolean; notes: string; in_use: boolean
}
const props = withDefaults(defineProps<{ contacts: Contact[]; basePath: string; itemPath: string; title?: string }>(), { title: '联系人' })
const emit = defineEmits<{ refresh: [] }>()
const editorOpen = ref(false), editingId = ref(''), saving = ref(false), error = ref(''), confirmDelete = ref(false), deleting = ref(false)
const form = ref({ name: '', job_title: '', department: '', phone: '', email: '', is_primary: false, is_active: true, notes: '' })
watch(() => form.value.is_active, active => { if (!active) form.value.is_primary = false })
function open(contact?: Contact): void {
  editingId.value = contact?.id || ''
  form.value = contact ? { name: contact.name, job_title: contact.job_title, department: contact.department, phone: contact.phone, email: contact.email, is_primary: contact.is_primary, is_active: contact.is_active, notes: contact.notes } : { name: '', job_title: '', department: '', phone: '', email: '', is_primary: false, is_active: true, notes: '' }
  error.value = ''; editorOpen.value = true
}
async function save(): Promise<void> {
  if (!form.value.name.trim() || saving.value) return
  saving.value = true; error.value = ''
  try {
    await api(editingId.value ? `${props.itemPath}/${editingId.value}` : props.basePath, { method: editingId.value ? 'PATCH' : 'POST', body: JSON.stringify(form.value) })
    editorOpen.value = false; setOperationStatus(editingId.value ? '联系人已更新' : '联系人已添加', 'success'); emit('refresh')
  } catch (exc) { error.value = exc instanceof ApiError ? exc.message : '联系人保存失败' } finally { saving.value = false }
}
async function makePrimary(contact: Contact): Promise<void> {
  if (saving.value) return
  saving.value = true; error.value = ''
  try {
    await api(`${props.itemPath}/${contact.id}`, { method: 'PATCH', body: JSON.stringify({ is_primary: true }) })
    setOperationStatus(`已将 ${contact.name} 设为主要联系人`, 'success'); emit('refresh')
  } catch (exc) { error.value = exc instanceof ApiError ? exc.message : '主要联系人设置失败' } finally { saving.value = false }
}
async function remove(): Promise<void> {
  if (!editingId.value || deleting.value) return
  deleting.value = true
  try {
    await api(`${props.itemPath}/${editingId.value}`, { method: 'DELETE' })
    confirmDelete.value = false; editorOpen.value = false; setOperationStatus('未引用联系人已删除', 'success'); emit('refresh')
  } catch (exc) { confirmDelete.value = false; error.value = exc instanceof ApiError ? exc.message : '联系人删除失败' } finally { deleting.value = false }
}
</script>

<template>
  <section class="contact-manager">
    <div class="contact-manager-head"><div><h3>{{ title }} <span>{{ contacts.length }}</span></h3><p>可维护多位联系人，主要联系人用于客户列表和旧业务摘要。</p></div><button class="btn btn-sm" data-testid="add-contact" @click="open()"><Icon name="plus" :size="14" />添加联系人</button></div>
    <div v-if="error" class="contact-error">{{ error }}</div>
    <div v-if="!contacts.length" class="contact-empty"><Icon name="users" :size="20" /><span>还没有联系人，添加第一位后将自动设为主要联系人。</span></div>
    <div v-else class="contact-list">
      <article v-for="contact in contacts" :key="contact.id" :class="{ inactive: !contact.is_active }">
        <button class="contact-main" @click="open(contact)">
          <span class="contact-avatar">{{ contact.name.slice(0, 1) }}</span>
          <span class="contact-copy"><span class="contact-name">{{ contact.name }}<i v-if="contact.is_primary" class="chip chip-accent">主要</i><i v-if="!contact.is_active" class="chip chip-neutral">已停用</i></span><small>{{ [contact.job_title, contact.department].filter(Boolean).join(' · ') || '未填写职务与部门' }}</small><span class="contact-channels"><span v-if="contact.phone">{{ contact.phone }}</span><span v-if="contact.email">{{ contact.email }}</span><span v-if="!contact.phone && !contact.email">未填写电话或邮箱</span></span></span>
        </button>
        <div class="contact-actions"><button v-if="contact.is_active && !contact.is_primary" class="btn btn-ghost btn-sm" :disabled="saving" @click="makePrimary(contact)">设为主要</button><button class="icon-btn" title="浏览与编辑" @click="open(contact)"><Icon name="edit" :size="14" /></button></div>
      </article>
    </div>

    <Teleport to="body">
      <div v-if="editorOpen" class="modal-backdrop contact-backdrop" @mousedown.self="editorOpen = false">
        <section class="contact-editor">
          <header><div><h2>{{ editingId ? '浏览与编辑联系人' : '添加联系人' }}</h2><p>历史跟进和合同保留当时的联系人姓名，不受后续编辑影响。</p></div><button class="icon-btn" @click="editorOpen = false"><Icon name="x" :size="16" /></button></header>
          <div class="contact-editor-body">
            <div v-if="error" class="contact-error">{{ error }}</div>
            <div class="contact-form-grid">
              <label><span>姓名 *</span><input v-model="form.name" maxlength="100" placeholder="联系人姓名" /></label>
              <label><span>职务</span><input v-model="form.job_title" maxlength="100" placeholder="例如：财务经理" /></label>
              <label><span>部门</span><input v-model="form.department" maxlength="100" placeholder="例如：财务部" /></label>
              <label><span>电话</span><input v-model="form.phone" maxlength="50" placeholder="手机或座机" /></label>
              <label class="full"><span>邮箱</span><input v-model="form.email" type="email" maxlength="200" placeholder="name@company.com" /></label>
              <label class="full"><span>备注</span><textarea v-model="form.notes" rows="2" maxlength="2000" placeholder="负责事项、偏好联系方式等" /></label>
            </div>
            <div class="contact-flags"><label><input v-model="form.is_primary" type="checkbox" :disabled="!form.is_active" />设为主要联系人</label><label><input v-model="form.is_active" type="checkbox" />启用联系人</label></div>
            <p class="contact-rule-hint">停用主要联系人会自动选择下一位启用联系人；被业务引用的联系人只能停用。</p>
          </div>
          <footer><button v-if="editingId && !contacts.find(item => item.id === editingId)?.in_use" class="btn contact-delete" @click="confirmDelete = true"><Icon name="trash" :size="13" />删除联系人</button><span v-else class="contact-reference">{{ editingId ? '已有业务引用，只能停用' : '' }}</span><div><button class="btn" @click="editorOpen = false">取消</button><button class="btn btn-primary" :disabled="saving || !form.name.trim()" @click="save">{{ saving ? '保存中…' : '保存联系人' }}</button></div></footer>
        </section>
      </div>
    </Teleport>
    <ConfirmDialog v-if="confirmDelete" title="删除联系人" message="确定删除这位联系人吗？仅未参与跟进或合同的联系人可以删除，此操作不可撤销。" :busy="deleting" @cancel="confirmDelete = false" @confirm="remove" />
  </section>
</template>

<style scoped>
.contact-manager { min-width: 0; }
.contact-manager-head { display: flex; align-items: center; justify-content: space-between; gap: 12px; margin-bottom: 10px; }
.contact-manager-head h3 { margin: 0; font-size: 13px; }
.contact-manager-head h3 span { color: var(--accent); }
.contact-manager-head p { margin: 4px 0 0; color: var(--text-tertiary); font-size: 10px; }
.contact-empty { display: flex; align-items: center; justify-content: center; gap: 8px; padding: 20px; border: 1px dashed var(--border); border-radius: var(--radius-md); color: var(--text-tertiary); font-size: 11px; }
.contact-list { display: flex; flex-direction: column; gap: 6px; }
.contact-list article { display: flex; align-items: center; gap: 8px; min-width: 0; padding: 8px 9px; border: 1px solid var(--border-subtle); border-radius: var(--radius-md); background: var(--bg-surface); }
.contact-list article.inactive { opacity: .62; background: var(--bg-subtle); }
.contact-main { display: flex; flex: 1; align-items: center; gap: 10px; min-width: 0; padding: 0; border: 0; background: transparent; color: var(--text-primary); text-align: left; }
.contact-avatar { display: grid; flex: none; width: 32px; height: 32px; place-items: center; border-radius: 50%; background: var(--accent-soft); color: var(--accent); font-size: 12px; font-weight: 650; }
.contact-copy { display: flex; flex: 1; min-width: 0; flex-direction: column; gap: 3px; }
.contact-name { display: flex; align-items: center; gap: 6px; font-size: 12px; font-weight: 600; }
.contact-name i { font-style: normal; font-weight: 500; }
.contact-copy small { overflow: hidden; color: var(--text-tertiary); font-size: 10px; text-overflow: ellipsis; white-space: nowrap; }
.contact-channels { display: flex; flex-wrap: wrap; gap: 4px 12px; color: var(--text-secondary); font-size: 10px; }
.contact-actions { display: flex; flex: none; align-items: center; gap: 4px; }
.contact-backdrop { z-index: 180; }
.contact-editor { display: flex; width: min(650px, 94vw); max-height: 88vh; flex-direction: column; overflow: hidden; border: 1px solid var(--border); border-radius: var(--radius-xl); background: var(--bg-surface); box-shadow: var(--shadow-lg); }
.contact-editor > header { display: flex; justify-content: space-between; padding: 17px 20px; border-bottom: 1px solid var(--border); }
.contact-editor h2 { margin: 0; font-size: 18px; }
.contact-editor header p { margin: 4px 0 0; color: var(--text-tertiary); font-size: 10px; }
.contact-editor-body { overflow-y: auto; padding: 18px 20px; }
.contact-form-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 12px; }
.contact-form-grid label { display: flex; flex-direction: column; gap: 6px; color: var(--text-secondary); font-size: 11px; }
.contact-form-grid .full { grid-column: 1/-1; }
.contact-form-grid input,.contact-form-grid textarea { width: 100%; padding: 8px 10px; border: 1px solid var(--border); border-radius: var(--radius-md); background: var(--bg-surface); color: var(--text-primary); }
.contact-flags { display: flex; gap: 20px; margin-top: 14px; }
.contact-flags label { display: flex; align-items: center; gap: 6px; color: var(--text-secondary); font-size: 11px; }
.contact-rule-hint { margin: 10px 0 0; color: var(--text-tertiary); font-size: 10px; line-height: 1.6; }
.contact-editor > footer { display: flex; align-items: center; justify-content: space-between; gap: 10px; padding: 12px 20px; border-top: 1px solid var(--border); }
.contact-editor > footer > div { display: flex; gap: 8px; }
.contact-delete { border-color: var(--danger); color: var(--danger); }
.contact-reference { color: var(--text-tertiary); font-size: 10px; }
.contact-error { margin-bottom: 9px; padding: 8px 10px; border-radius: var(--radius-md); background: var(--danger-soft); color: var(--danger); font-size: 11px; }
@media(max-width:560px) { .contact-form-grid { grid-template-columns: 1fr; }.contact-form-grid .full { grid-column: auto; }.contact-actions .btn { display: none; } }
</style>
