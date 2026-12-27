<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { api, ApiError } from '../api/client'
import Icon from './Icon.vue'
import { setOperationStatus } from '../stores/status'

interface Member { user_id: string; display_name: string; is_active: boolean }
interface Tag { id: string; name: string; description: string; is_active: boolean; member_count: number; members: Member[] }
interface User { id: string; display_name: string; username: string; is_active: boolean }
const tags = ref<Tag[]>([]), users = ref<User[]>([]), loading = ref(false), error = ref(''), search = ref(''), memberSearch = ref('')
const editorOpen = ref(false), editingId = ref(''), saving = ref(false), deleting = ref(false)
const form = ref({ name: '', description: '', is_active: true, member_ids: [] as string[] })
const filteredTags = computed(() => tags.value.filter(tag => !search.value.trim() || `${tag.name} ${tag.description}`.toLowerCase().includes(search.value.trim().toLowerCase())))
const filteredUsers = computed(() => users.value.filter(user => !memberSearch.value.trim() || user.display_name.toLowerCase().includes(memberSearch.value.trim().toLowerCase())))
const selectedMembers = computed(() => form.value.member_ids.map(id => users.value.find(user => user.id === id)).filter((user): user is User => Boolean(user)))
async function load(): Promise<void> {
  loading.value = true; error.value = ''
  try {
    const [tagResult, userResult] = await Promise.all([api<{ items: Tag[] }>('/iam/user-tags'), api<{ items: User[] }>('/iam/users')])
    tags.value = tagResult.items; users.value = userResult.items
  } catch (exc) { error.value = exc instanceof ApiError ? exc.message : '人员标签加载失败' } finally { loading.value = false }
}
function open(tag?: Tag): void {
  editingId.value = tag?.id || ''
  form.value = tag ? { name: tag.name, description: tag.description, is_active: tag.is_active, member_ids: tag.members.map(member => member.user_id) } : { name: '', description: '', is_active: true, member_ids: [] }
  memberSearch.value = ''; error.value = ''; editorOpen.value = true
}
function toggleMember(id: string): void {
  form.value.member_ids = form.value.member_ids.includes(id) ? form.value.member_ids.filter(item => item !== id) : [...form.value.member_ids, id]
}
async function save(): Promise<void> {
  if (!form.value.name.trim() || saving.value) return
  saving.value = true; error.value = ''
  try {
    await api(editingId.value ? `/iam/user-tags/${editingId.value}` : '/iam/user-tags', { method: editingId.value ? 'PUT' : 'POST', body: JSON.stringify(form.value) })
    editorOpen.value = false; setOperationStatus('人员标签与成员已保存', 'success'); await load()
  } catch (exc) { error.value = exc instanceof ApiError ? exc.message : '标签保存失败' } finally { saving.value = false }
}
async function remove(): Promise<void> {
  if (!editingId.value || deleting.value || !window.confirm('确定删除该人员标签？仅未被流程引用的标签可以删除；已有流程引用时请先停用。')) return
  deleting.value = true; error.value = ''
  try {
    await api(`/iam/user-tags/${editingId.value}`, { method: 'DELETE' }); editorOpen.value = false; setOperationStatus('未使用的人员标签已删除', 'success'); await load()
  } catch (exc) { error.value = exc instanceof ApiError ? exc.message : '标签删除失败' } finally { deleting.value = false }
}
onMounted(load)
</script>

<template>
  <div class="user-tags-panel">
    <div class="tag-toolbar"><div class="tag-search"><Icon name="search" :size="15" /><input v-model="search" placeholder="搜索标签名称或说明" /></div><button class="btn btn-primary" data-testid="create-user-tag" @click="open()"><Icon name="plus" :size="14" />新建人员标签</button></div>
    <div class="tag-intro"><Icon name="users" :size="16" /><span>标签用于跨部门分组，可在流程审批、办理和抄送节点中按组选择；成员调整不会改变已经生成的历史待办。</span></div>
    <div v-if="loading" class="state">正在加载人员标签…</div>
    <div v-else-if="!filteredTags.length" class="state">{{ search ? '没有匹配的标签' : '还没有人员标签，点击右上角创建' }}</div>
    <div v-else class="tag-grid">
      <button v-for="tag in filteredTags" :key="tag.id" class="tag-card" @click="open(tag)">
        <span class="tag-card-icon"><Icon name="bookmark" :size="18" /></span>
        <span class="tag-card-main"><b>{{ tag.name }}</b><small>{{ tag.description || '暂无说明' }}</small><span class="tag-member-preview">{{ tag.members.slice(0, 4).map(member => member.display_name).join('、') || '暂未关联成员' }}<i v-if="tag.members.length > 4"> 等</i></span></span>
        <span class="tag-card-meta"><span class="chip" :class="tag.is_active ? 'chip-success' : 'chip-neutral'">{{ tag.is_active ? '启用' : '已停用' }}</span><b>{{ tag.member_count }} 人</b><Icon name="arrow-right" :size="14" /></span>
      </button>
    </div>

    <Teleport to="body">
      <div v-if="editorOpen" class="modal-backdrop tag-backdrop" @mousedown.self="editorOpen = false">
        <section class="tag-editor">
          <header><div><h2>{{ editingId ? '编辑人员标签' : '新建人员标签' }}</h2><p>一个标签可以关联一人或多人，流程中可设置或签、会签或依次处理。</p></div><button class="icon-btn" @click="editorOpen = false"><Icon name="x" :size="16" /></button></header>
          <div class="tag-editor-body">
            <div v-if="error" class="tag-error">{{ error }}</div>
            <div class="tag-fields"><label><span>标签名称 *</span><input v-model="form.name" maxlength="128" placeholder="例如：财务复核组" /></label><label><span>用途说明</span><textarea v-model="form.description" rows="2" maxlength="512" placeholder="说明适用流程或成员范围" /></label><label class="tag-active"><input v-model="form.is_active" type="checkbox" />启用该标签（停用后不再用于新节点）</label></div>
            <div class="member-editor"><div class="member-head"><h3>标签成员 <span>{{ form.member_ids.length }}</span></h3><div class="tag-search"><Icon name="search" :size="14" /><input v-model="memberSearch" placeholder="按姓名搜索" /></div></div><div v-if="selectedMembers.length" class="selected-members"><span v-for="member in selectedMembers" :key="member.id">{{ member.display_name }}<i v-if="!member.is_active">（已停用）</i><button title="移除" @click="toggleMember(member.id)"><Icon name="x" :size="11" /></button></span></div><div class="member-list"><label v-for="user in filteredUsers" :key="user.id" :class="{ selected: form.member_ids.includes(user.id) }"><input type="checkbox" :checked="form.member_ids.includes(user.id)" @change="toggleMember(user.id)" /><span>{{ user.display_name }}</span><small v-if="!user.is_active">已停用</small></label></div></div>
          </div>
          <footer><button v-if="editingId" class="btn tag-delete" :disabled="deleting" @click="remove"><Icon name="trash" :size="13" />{{ deleting ? '删除中…' : '删除标签' }}</button><span v-else></span><div><button class="btn" @click="editorOpen = false">取消</button><button class="btn btn-primary" :disabled="saving || !form.name.trim()" @click="save">{{ saving ? '保存中…' : '保存标签' }}</button></div></footer>
        </section>
      </div>
    </Teleport>
  </div>
</template>

<style scoped>
.user-tags-panel { min-height: 300px; }
.tag-toolbar { display: flex; align-items: center; justify-content: space-between; gap: 12px; margin-bottom: 12px; }
.tag-search { display: flex; align-items: center; gap: 7px; width: min(360px, 100%); height: 36px; padding: 0 10px; border: 1px solid var(--border); border-radius: var(--radius-md); background: var(--bg-surface); color: var(--text-tertiary); }
.tag-search input { flex: 1; min-width: 0; border: 0; outline: 0; background: transparent; color: var(--text-primary); }
.tag-intro { display: flex; align-items: center; gap: 8px; margin-bottom: 16px; padding: 10px 12px; border-radius: var(--radius-md); background: var(--accent-soft); color: var(--text-secondary); font-size: 11px; }
.tag-intro .ent-icon { color: var(--accent); }
.tag-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(320px, 1fr)); gap: 10px; }
.tag-card { display: flex; align-items: center; gap: 12px; min-width: 0; padding: 14px; border: 1px solid var(--border); border-radius: var(--radius-lg); background: var(--bg-surface); text-align: left; }
.tag-card:hover { border-color: var(--accent); box-shadow: var(--shadow-sm); }
.tag-card-icon { display: grid; flex: none; width: 38px; height: 38px; place-items: center; border-radius: var(--radius-md); background: var(--accent-soft); color: var(--accent); }
.tag-card-main { display: flex; flex: 1; min-width: 0; flex-direction: column; gap: 4px; }
.tag-card-main b { font-size: 13px; }
.tag-card-main small { overflow: hidden; color: var(--text-tertiary); font-size: 10px; text-overflow: ellipsis; white-space: nowrap; }
.tag-member-preview { overflow: hidden; color: var(--text-secondary); font-size: 10px; text-overflow: ellipsis; white-space: nowrap; }
.tag-member-preview i { font-style: normal; }
.tag-card-meta { display: flex; align-items: center; gap: 8px; color: var(--text-tertiary); }
.tag-card-meta > b { color: var(--text-secondary); font-size: 11px; white-space: nowrap; }
.tag-backdrop { z-index: 180; }
.tag-editor { display: flex; width: min(720px, 94vw); max-height: 86vh; flex-direction: column; overflow: hidden; border: 1px solid var(--border); border-radius: var(--radius-xl); background: var(--bg-surface); box-shadow: var(--shadow-lg); }
.tag-editor > header { display: flex; justify-content: space-between; padding: 17px 20px; border-bottom: 1px solid var(--border); }
.tag-editor h2 { margin: 0; font-size: 18px; }
.tag-editor header p { margin: 5px 0 0; color: var(--text-tertiary); font-size: 11px; }
.tag-editor-body { overflow-y: auto; padding: 18px 20px; }
.tag-fields { display: grid; grid-template-columns: 1fr 1fr; gap: 12px; }
.tag-fields > label { display: flex; flex-direction: column; gap: 6px; color: var(--text-secondary); font-size: 11px; }
.tag-fields input,.tag-fields textarea { padding: 8px 10px; border: 1px solid var(--border); border-radius: var(--radius-md); background: var(--bg-surface); color: var(--text-primary); }
.tag-fields .tag-active { grid-column: 1/-1; flex-direction: row; align-items: center; }
.member-editor { margin-top: 18px; }
.member-head { display: flex; align-items: center; justify-content: space-between; gap: 12px; }
.member-head h3 { margin: 0; font-size: 13px; }
.member-head h3 span { color: var(--accent); }
.member-head .tag-search { width: 240px; height: 32px; }
.selected-members { display: flex; flex-wrap: wrap; gap: 5px; margin-top: 10px; }
.selected-members > span { display: inline-flex; align-items: center; gap: 4px; padding: 4px 7px; border-radius: var(--radius-full); background: var(--accent-soft); color: var(--accent); font-size: 10px; }
.selected-members i { color: var(--text-tertiary); font-style: normal; }
.selected-members button { display: grid; padding: 0; border: 0; background: transparent; color: inherit; }
.member-list { display: grid; grid-template-columns: repeat(3, 1fr); gap: 5px; max-height: 210px; margin-top: 10px; overflow-y: auto; padding: 6px; border: 1px solid var(--border-subtle); border-radius: var(--radius-md); }
.member-list > label { display: flex; align-items: center; gap: 7px; min-width: 0; padding: 7px; border-radius: var(--radius-sm); color: var(--text-primary); font-size: 11px; }
.member-list > label.selected { background: var(--accent-soft); }
.member-list > label span { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.member-list > label small { margin-left: auto; color: var(--text-tertiary); font-size: 9px; }
.tag-editor > footer { display: flex; align-items: center; justify-content: space-between; padding: 12px 20px; border-top: 1px solid var(--border); }
.tag-editor > footer > div { display: flex; gap: 8px; }
.tag-delete { border-color: var(--danger); color: var(--danger); }
.tag-error { margin-bottom: 12px; padding: 9px; border-radius: var(--radius-md); background: var(--danger-soft); color: var(--danger); font-size: 11px; }
.state { padding: 50px 20px; color: var(--text-tertiary); text-align: center; }
@media(max-width:680px) { .tag-fields { grid-template-columns: 1fr; }.tag-fields .tag-active { grid-column: auto; }.member-list { grid-template-columns: repeat(2, 1fr); } }
</style>
