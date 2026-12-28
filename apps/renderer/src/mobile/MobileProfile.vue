<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import Icon from '../components/Icon.vue'
import AvatarCropper from './AvatarCropper.vue'
import { api, ApiError, getApiBase, getToken } from '../api/client'
import { preferencesState, savePreferences } from '../stores/preferences'
import { useSessionStore } from '../stores/session'

interface Bank { id?: string | null; label: string; bank_name: string; account_name: string; account_number: string; is_primary: boolean }
interface Emergency { id?: string | null; name: string; relationship: string; phone: string; is_primary: boolean }
interface Profile { display_name: string; phone: string; username: string; email: string; avatar_url?: string; is_system_admin: boolean; employee_linked: boolean; roles: Array<{ code: string; name: string; scope_type: string }>; bank_accounts: Bank[]; emergency_contacts: Emergency[] }
type Section = '' | 'basic' | 'banks' | 'contacts' | 'roles'
const route = useRoute(), router = useRouter(), session = useSessionStore()
const profile = ref<Profile | null>(null), loading = ref(true), saving = ref(false), error = ref(''), notice = ref('')
const pickerOpen = ref(false), cropSource = ref(''), avatarSaving = ref(false)
const cameraInput = ref<HTMLInputElement | null>(null), galleryInput = ref<HTMLInputElement | null>(null)
const section = computed<Section>(() => {
  const value = String(route.query.section || '')
  return (['basic', 'banks', 'contacts', 'roles'].includes(value) ? value : '') as Section
})
const avatar = computed(() => profile.value?.avatar_url || preferencesState.value.avatar || '')
const sectionTitle = computed(() => ({ basic: '基本资料', banks: '银行账号', contacts: '紧急联系人', roles: '系统角色', '': '我的' })[section.value])
const scopeLabels: Record<string, string> = { global: '全局', company: '公司', department: '部门' }
function clone<T>(value: T): T { return JSON.parse(JSON.stringify(value)) }
async function load(): Promise<void> {
  loading.value = true; error.value = ''
  try { profile.value = await api<Profile>('/iam/profile') }
  catch (exc) { error.value = exc instanceof ApiError ? exc.message : '个人资料加载失败' } finally { loading.value = false }
}
async function openSection(value: Exclude<Section, ''>): Promise<void> { await router.push({ path: '/m/me', query: { section: value } }) }
function closeSection(): void { void router.replace({ path: '/m/me' }); void load() }
watch(() => route.query.section, value => { if (!value) void load() })
function payload(): Record<string, unknown> {
  return {
    display_name: profile.value?.display_name || '', phone: profile.value?.phone || '',
    bank_accounts: clone(profile.value?.bank_accounts || []), emergency_contacts: clone(profile.value?.emergency_contacts || []),
  }
}
async function save(): Promise<void> {
  if (!profile.value || saving.value) return
  saving.value = true; error.value = ''; notice.value = ''
  try {
    profile.value = await api<Profile>('/iam/profile', { method: 'PUT', body: JSON.stringify(payload()) })
    await session.loadMeta(); notice.value = '已保存'
  } catch (exc) { error.value = exc instanceof ApiError ? exc.message : '保存失败' } finally { saving.value = false }
}
function addBank(): void { profile.value?.bank_accounts.push({ label: '', bank_name: '', account_name: profile.value.display_name, account_number: '', is_primary: profile.value.bank_accounts.length === 0 }) }
function addContact(): void { profile.value?.emergency_contacts.push({ name: '', relationship: '', phone: '', is_primary: profile.value.emergency_contacts.length === 0 }) }
function setPrimary(items: Array<{ is_primary: boolean }>, index: number): void { items.forEach((item, i) => { item.is_primary = i === index }) }
function removeItem(items: unknown[], index: number, label: string): void { if (window.confirm(`确定移除此${label}吗？保存资料后生效。`)) items.splice(index, 1) }
function chooseFile(event: Event): void {
  const input = event.target as HTMLInputElement, file = input.files?.[0]
  input.value = ''; if (!file) return
  if (!['image/jpeg', 'image/png', 'image/webp'].includes(file.type)) { error.value = '请选择 JPG、PNG 或 WebP 图片'; return }
  const reader = new FileReader()
  reader.onload = () => { cropSource.value = String(reader.result || ''); pickerOpen.value = false }
  reader.readAsDataURL(file)
}
function fileBlobToDataUrl(blob: Blob): Promise<string> { return new Promise((resolve, reject) => { const reader = new FileReader(); reader.onload = () => resolve(String(reader.result)); reader.onerror = reject; reader.readAsDataURL(blob) }) }
async function onCropped(blob: Blob): Promise<void> {
  avatarSaving.value = true; error.value = ''
  try {
    const form = new FormData(); form.append('file', blob, 'avatar.jpg')
    const response = await fetch(`${getApiBase()}/iam/profile/avatar`, { method: 'POST', headers: { Authorization: `Bearer ${getToken()}` }, body: form })
    const data = await response.json().catch(() => ({}))
    if (!response.ok) throw new Error(data.message || '头像上传失败')
    profile.value = data as Profile
    const preview = await fileBlobToDataUrl(blob)
    await savePreferences({ avatar: preview })
    window.dispatchEvent(new CustomEvent('ent:avatar-updated', { detail: { avatar_url: data.avatar_url || '' } }))
    cropSource.value = ''; notice.value = '头像已更新'
  } catch (exc) { error.value = exc instanceof Error ? exc.message : '头像上传失败' } finally { avatarSaving.value = false }
}
async function removeAvatar(): Promise<void> {
  pickerOpen.value = false
  try {
    profile.value = await api<Profile>('/iam/profile/avatar', { method: 'DELETE' })
    await savePreferences({ avatar: '' })
    window.dispatchEvent(new CustomEvent('ent:avatar-updated', { detail: { avatar_url: '' } }))
  } catch (exc) { error.value = exc instanceof Error ? exc.message : '头像移除失败' }
}
function openFullWeb(): void { sessionStorage.setItem('ent.mobile.override', '1'); void router.push('/apps/ai') }
function logout(): void { if (window.confirm('确定退出当前账号吗？')) { session.logout(); void router.push('/login') } }
onMounted(load)
</script>

<template>
  <section class="mobile-profile-page">
    <template v-if="!section">
      <header class="mp-nav"><h1>我的</h1></header>
      <div class="mp-scroll">
        <div v-if="loading" class="mp-empty">正在加载资料…</div>
        <template v-else-if="profile">
          <button class="mp-user-card" data-testid="mobile-avatar-entry" @click="pickerOpen = true"><span class="mp-avatar"><img v-if="avatar" :src="avatar" alt="头像" /><template v-else>{{ profile.display_name.slice(0, 1) }}</template><i><Icon name="edit" :size="10" /></i></span><span class="mp-user-copy"><b>{{ profile.display_name }}</b><small>@{{ profile.username }} · {{ profile.email || '未设置邮箱' }}</small><em>{{ profile.is_system_admin ? '系统管理员' : (profile.roles[0]?.name || '企业成员') }}</em></span><Icon name="arrow-right" :size="16" /></button>
          <div v-if="notice" class="mp-notice">{{ notice }}</div><div v-if="error" class="mp-error">{{ error }}</div>
          <div class="mp-group"><button data-testid="mobile-edit-basic" @click="openSection('basic')"><span class="mp-row-icon"><Icon name="user" :size="18" /></span><span>基本资料</span><small>姓名、手机号</small><Icon name="arrow-right" :size="14" /></button><button data-testid="mobile-edit-banks" @click="openSection('banks')"><span class="mp-row-icon"><Icon name="wallet" :size="18" /></span><span>银行账号</span><small>{{ profile.bank_accounts.length }} 个</small><Icon name="arrow-right" :size="14" /></button><button data-testid="mobile-edit-contacts" @click="openSection('contacts')"><span class="mp-row-icon"><Icon name="phone" :size="18" /></span><span>紧急联系人</span><small>{{ profile.emergency_contacts.length }} 人</small><Icon name="arrow-right" :size="14" /></button><button @click="openSection('roles')"><span class="mp-row-icon"><Icon name="shield-check" :size="18" /></span><span>我的角色</span><small>{{ profile.roles.length }} 项</small><Icon name="arrow-right" :size="14" /></button></div>
          <div class="mp-group"><button @click="router.push('/password')"><span class="mp-row-icon"><Icon name="lock" :size="18" /></span><span>修改密码</span><Icon name="arrow-right" :size="14" /></button><button data-testid="open-full-web" @click="openFullWeb"><span class="mp-row-icon"><Icon name="layout-grid" :size="18" /></span><span>打开完整网页版</span><small>全功能</small><Icon name="arrow-right" :size="14" /></button></div>
          <button class="mp-logout" @click="logout">退出登录</button>
          <p class="mp-privacy">个人银行账号与联系方式仅本人可见 · 服务器安全存储头像</p>
        </template>
      </div>
    </template>

    <div v-else class="mp-subpage">
      <header class="mp-sub-head"><button class="mp-back" @click="closeSection"><Icon name="chevrons-left" :size="21" /></button><b>{{ sectionTitle }}</b><button v-if="section !== 'roles'" class="mp-save-top" :disabled="saving" @click="save">{{ saving ? '保存中…' : '保存' }}</button><span v-else class="mp-save-placeholder" /></header>
      <div class="mp-sub-body">
        <div v-if="error" class="mp-error">{{ error }}</div><div v-if="notice" class="mp-notice">{{ notice }}</div>
        <template v-if="profile">
          <template v-if="section === 'basic'">
            <div class="mp-form-card"><label><span>姓名</span><input v-model="profile.display_name" maxlength="128" data-testid="mobile-name-input" /></label><label><span>手机号</span><input v-model="profile.phone" type="tel" maxlength="32" data-testid="mobile-phone-input" /></label><label><span>登录账号</span><input :value="profile.username" readonly /></label><label><span>登录邮箱</span><input :value="profile.email || '未设置'" readonly /></label></div><p class="mp-tip">姓名和手机号会同步到关联的员工档案；邮箱由企业管理员维护。</p>
          </template>
          <template v-else-if="section === 'banks'">
            <p class="mp-tip">银行账号加密存储且仅本人可读。编辑后请点击右上角“保存”。</p><article v-for="(item, index) in profile.bank_accounts" :key="item.id || index" class="mp-repeat-card"><div class="mp-repeat-head"><b>{{ item.label || `银行账号 ${index + 1}` }}</b><label><input type="radio" :checked="item.is_primary" @change="setPrimary(profile.bank_accounts, index)" />默认</label><button class="mp-remove" @click="removeItem(profile.bank_accounts, index, '银行账号')">移除</button></div><label><span>用途标签</span><input v-model="item.label" placeholder="如工资卡、报销卡" /></label><label><span>银行名称 *</span><input v-model="item.bank_name" placeholder="开户银行" /></label><label><span>户名</span><input v-model="item.account_name" /></label><label><span>银行账号 *</span><input v-model="item.account_number" inputmode="numeric" maxlength="40" /></label></article><button class="mp-add-row" @click="addBank"><Icon name="plus" :size="16" />添加银行账号</button>
          </template>
          <template v-else-if="section === 'contacts'">
            <p class="mp-tip">紧急联系人仅本人维护，保存后立即生效。</p><article v-for="(item, index) in profile.emergency_contacts" :key="item.id || index" class="mp-repeat-card"><div class="mp-repeat-head"><b>{{ item.name || `联系人 ${index + 1}` }}</b><label><input type="radio" :checked="item.is_primary" @change="setPrimary(profile.emergency_contacts, index)" />默认</label><button class="mp-remove" @click="removeItem(profile.emergency_contacts, index, '紧急联系人')">移除</button></div><label><span>姓名 *</span><input v-model="item.name" /></label><label><span>关系</span><input v-model="item.relationship" placeholder="例如家人、朋友" /></label><label><span>联系电话 *</span><input v-model="item.phone" type="tel" /></label></article><button class="mp-add-row" @click="addContact"><Icon name="plus" :size="16" />添加紧急联系人</button>
          </template>
          <template v-else><div class="mp-role-card"><div v-if="profile.is_system_admin" class="mp-role-line"><Icon name="shield-check" :size="19" /><span><b>系统管理员</b><small>系统身份，仍受仅本人资料边界约束</small></span></div><div v-for="role in profile.roles" :key="role.code" class="mp-role-line"><Icon name="shield-check" :size="19" /><span><b>{{ role.name }}</b><small>{{ scopeLabels[role.scope_type] || role.scope_type }}范围</small></span></div><p v-if="!profile.roles.length && !profile.is_system_admin" class="mp-empty">暂未分配角色</p></div></template>
        </template>
      </div>
    </div>

    <div v-if="pickerOpen" class="mp-sheet-backdrop" @mousedown.self="pickerOpen = false"><section class="mp-avatar-sheet"><b>设置个人头像</b><button data-testid="choose-camera" @click="cameraInput?.click()"><Icon name="edit" :size="18" />拍照</button><button data-testid="choose-gallery" @click="galleryInput?.click()"><Icon name="image" :size="18" />从手机相册选择</button><button v-if="profile?.avatar_url" class="mp-sheet-danger" @click="removeAvatar">恢复默认头像</button><button class="mp-sheet-cancel" @click="pickerOpen = false">取消</button></section></div>
    <input ref="cameraInput" type="file" accept="image/*" capture="user" hidden @change="chooseFile" /><input ref="galleryInput" type="file" accept="image/*" hidden @change="chooseFile" />
    <AvatarCropper v-if="cropSource" :source="cropSource" :saving="avatarSaving" @cancel="cropSource = ''" @cropped="onCropped" />
  </section>
</template>

<style scoped>
.mobile-profile-page { position: relative; display: flex; flex-direction: column; overflow: hidden; background: #f4f6f9; }
.mp-nav { display: flex; flex: none; align-items: center; min-height: calc(56px + env(safe-area-inset-top, 0px)); padding: env(safe-area-inset-top, 0px) 18px 0; background: #fff; }
.mp-nav h1 { margin: 0; font-size: 20px; }
.mp-scroll { flex: 1; min-height: 0; overflow-y: auto; padding: 11px 12px 24px; }
.mp-user-card { display: flex; align-items: center; gap: 14px; width: 100%; margin-bottom: 16px; padding: 20px 16px; border: 0; border-radius: 15px; background: #fff; text-align: left; }
.mp-avatar { position: relative; display: grid; flex: none; width: 64px; height: 64px; place-items: center; overflow: visible; border-radius: 50%; background: var(--accent-soft); color: var(--accent); font-size: 24px; font-weight: 700; }
.mp-avatar img { width: 100%; height: 100%; border-radius: 50%; object-fit: cover; }
.mp-avatar i { position: absolute; right: -1px; bottom: 0; display: grid; width: 21px; height: 21px; place-items: center; border: 2px solid #fff; border-radius: 50%; background: var(--accent); color: #fff; }
.mp-user-copy { display: flex; flex: 1; min-width: 0; flex-direction: column; gap: 5px; }
.mp-user-copy b { font-size: 19px; }
.mp-user-copy small { overflow: hidden; color: var(--text-tertiary); font-size: 11px; text-overflow: ellipsis; white-space: nowrap; }
.mp-user-copy em { width: max-content; margin-top: 2px; padding: 2px 7px; border-radius: 5px; background: var(--accent-soft); color: var(--accent); font-size: 10px; font-style: normal; }
.mp-group { overflow: hidden; margin-bottom: 14px; border-radius: 13px; background: #fff; }
.mp-group > button { display: flex; align-items: center; gap: 11px; width: 100%; min-height: 52px; padding: 0 14px; border: 0; border-bottom: 1px solid #f1f2f4; background: #fff; text-align: left; }
.mp-group > button:last-child { border-bottom: 0; }
.mp-group > button > span:nth-child(2) { font-size: 14px; }
.mp-group > button > small { flex: 1; color: var(--text-tertiary); font-size: 11px; text-align: right; }
.mp-group > button > .ent-icon:last-child { color: #b5bcc8; }
.mp-row-icon { display: grid; width: 28px; height: 28px; place-items: center; border-radius: 7px; background: var(--accent-soft); color: var(--accent); }
.mp-logout { width: 100%; height: 48px; margin-top: 4px; border: 0; border-radius: 13px; background: #fff; color: #ef4444; font-size: 14px; }
.mp-privacy { margin: 16px 0; color: var(--text-tertiary); font-size: 10px; text-align: center; }
.mp-subpage { position: fixed; inset: 0; z-index: 110; display: flex; flex-direction: column; background: #f4f6f9; }
.mp-sub-head { display: flex; align-items: center; justify-content: space-between; min-height: calc(54px + env(safe-area-inset-top, 0px)); padding: env(safe-area-inset-top, 0px) 12px 0; border-bottom: 1px solid #e8ebef; background: #fff; }
.mp-sub-head > b { font-size: 16px; }
.mp-back { display: grid; width: 36px; height: 36px; place-items: center; border: 0; background: transparent; }
.mp-save-top { width: 62px; height: 30px; border: 0; border-radius: 7px; background: var(--accent); color: #fff; font-size: 12px; }
.mp-save-placeholder { width: 62px; }
.mp-sub-body { flex: 1; min-height: 0; overflow-y: auto; padding: 12px; }
.mp-form-card,.mp-repeat-card,.mp-role-card { margin-bottom: 10px; padding: 14px; border-radius: 12px; background: #fff; }
.mp-form-card label,.mp-repeat-card > label { display: flex; flex-direction: column; gap: 6px; margin-bottom: 13px; color: var(--text-secondary); font-size: 11px; }
.mp-form-card label:last-child,.mp-repeat-card > label:last-child { margin-bottom: 0; }
.mp-form-card input,.mp-repeat-card input { width: 100%; height: 42px; padding: 0 10px; border: 1px solid var(--border); border-radius: 8px; background: #fff; color: var(--text-primary); font-size: 14px; box-sizing: border-box; }
.mp-form-card input[readonly] { background: var(--bg-subtle); color: var(--text-tertiary); }
.mp-tip { margin: 2px 3px 11px; color: var(--text-tertiary); font-size: 11px; line-height: 1.6; }
.mp-repeat-head { display: flex; align-items: center; gap: 9px; margin-bottom: 12px; padding-bottom: 10px; border-bottom: 1px solid #f0f2f5; }
.mp-repeat-head b { flex: 1; font-size: 13px; }
.mp-repeat-head label { display: flex; align-items: center; gap: 3px; color: var(--text-tertiary); font-size: 11px; }
.mp-remove { border: 0; background: transparent; color: #ef4444; font-size: 11px; }
.mp-add-row { display: flex; align-items: center; justify-content: center; gap: 5px; width: 100%; height: 45px; border: 1px dashed var(--border-strong); border-radius: 12px; background: transparent; color: var(--accent); font-size: 13px; }
.mp-role-line { display: flex; align-items: center; gap: 11px; padding: 11px 0; color: var(--accent); }
.mp-role-line > span { display: flex; flex-direction: column; gap: 4px; }
.mp-role-line b { color: var(--text-primary); font-size: 13px; }
.mp-role-line small { color: var(--text-tertiary); font-size: 10px; }
.mp-sheet-backdrop { position: fixed; inset: 0; z-index: 250; display: flex; align-items: flex-end; background: rgb(0 0 0 / 38%); }
.mp-avatar-sheet { width: 100%; padding: 16px 14px calc(16px + env(safe-area-inset-bottom, 0px)); border-radius: 20px 20px 0 0; background: var(--bg-surface); }
.mp-avatar-sheet > b { display: block; margin-bottom: 10px; text-align: center; font-size: 14px; }
.mp-avatar-sheet > button { display: flex; align-items: center; justify-content: center; gap: 8px; width: 100%; height: 48px; margin-bottom: 8px; border: 0; border-radius: 11px; background: var(--bg-subtle); color: var(--text-primary); font-size: 14px; }
.mp-avatar-sheet .mp-sheet-danger { color: #ef4444; }
.mp-avatar-sheet .mp-sheet-cancel { background: transparent; color: var(--text-secondary); }
.mp-error { margin: 8px 0; padding: 9px 10px; border-radius: 9px; background: var(--danger-soft); color: var(--danger); font-size: 11px; }
.mp-notice { margin: 0 0 10px; padding: 9px 10px; border-radius: 9px; background: var(--accent-soft); color: var(--accent); font-size: 11px; text-align: center; }
.mp-empty { padding: 40px; color: var(--text-tertiary); font-size: 12px; text-align: center; }
</style>
