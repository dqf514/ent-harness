<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRouter } from 'vue-router'

import Icon from '../components/Icon.vue'
import PersonalProfileDialog from '../components/PersonalProfileDialog.vue'
import { api, getApiBase, getServerAddress } from '../api/client'
import { setOperationStatus } from '../stores/status'
import { useSessionStore } from '../stores/session'
import { preferencesState } from '../stores/preferences'

const props = defineProps<{ title: string }>()
const emit = defineEmits<{ 'open-palette': [] }>()
const session = useSessionStore()
const router = useRouter()
const menuOpen = ref(false), profileOpen = ref(false)
const clientOpenBusy = ref(false), clientModalOpen = ref(false), clientDownloaded = ref(false), clientMessage = ref('')
const accountRef = ref<HTMLElement | null>(null)
interface DownloadItem { platform: string; arch: string; version: string; filename: string; url: string }
let windowsDownload: DownloadItem | null = null
const serverAvatar = ref('')
const avatarUrl = computed(() => serverAvatar.value || preferencesState.value.avatar)
const isDesktop = Boolean(window.entDesktop)
const mobileOverride = ref(sessionStorage.getItem('ent.mobile.override') === '1')
function backToMobile(): void { sessionStorage.removeItem('ent.mobile.override'); mobileOverride.value = false; void router.push('/m/workspace') }

function openProfile(): void {
  menuOpen.value = false
  profileOpen.value = true
}
function changePassword(): void {
  menuOpen.value = false
  void router.push('/password')
}
function logout(): void {
  menuOpen.value = false
  session.logout()
  void router.push('/login')
}

async function resolveWindowsDownload(): Promise<DownloadItem | null> {
  if (windowsDownload) return windowsDownload
  try {
    const site = await api<{ downloads: DownloadItem[] }>('/public/site')
    windowsDownload = site.downloads.find(item => item.platform === 'windows' && item.arch === 'x64') || null
  } catch { windowsDownload = null }
  return windowsDownload
}
function downloadInstallerUrl(item: DownloadItem): string {
  return /^https?:\/\//i.test(item.url) ? item.url : `${getServerAddress()}${item.url.startsWith('/') ? '' : '/'}${item.url}`
}
async function downloadInstaller(): Promise<void> {
  const item = await resolveWindowsDownload()
  if (!item) { clientMessage.value = '当前服务器尚未发布 Windows 安装包，请稍后再试。'; return }
  const anchor = document.createElement('a')
  anchor.href = downloadInstallerUrl(item); anchor.download = item.filename; anchor.rel = 'noopener'
  document.body.appendChild(anchor); anchor.click(); anchor.remove()
  clientDownloaded.value = true
  clientMessage.value = `已开始下载 ${item.filename}。浏览器安全策略不允许自动运行安装程序，请运行下载的安装包；安装完成后回到这里点击“重新尝试打开”，即可带入当前账号。`
}
async function openClientFromWeb(): Promise<void> {
  if (window.entDesktop || clientOpenBusy.value) return
  menuOpen.value = false; clientOpenBusy.value = true; clientModalOpen.value = true; clientDownloaded.value = false
  clientMessage.value = '正在使用当前账号申请一次性登录票据并唤起客户端，长期 Token 不会写入链接。'
  let appFocusedAway = false
  const onBlur = () => { appFocusedAway = true }
  window.addEventListener('blur', onBlur)
  try {
    const result = await api<{ ticket: string }>('/auth/client-handoff', { method: 'POST' })
    const apiUrl = new URL(getApiBase(), window.location.href).toString()
    const deepLink = `entharness://auth?${new URLSearchParams({ ticket: result.ticket, api: apiUrl }).toString()}`
    window.location.href = deepLink
    await new Promise(resolve => window.setTimeout(resolve, 2300))
    window.removeEventListener('blur', onBlur)
    if (!appFocusedAway && document.visibilityState === 'visible') {
      await downloadInstaller()
    } else {
      clientModalOpen.value = false
      setOperationStatus('已发送客户端打开请求（带入当前账号）', 'success')
    }
  } catch (exc) {
    window.removeEventListener('blur', onBlur)
    clientMessage.value = exc instanceof Error ? `暂时无法打开客户端：${exc.message}。你也可以先下载安装包。` : '暂时无法打开客户端，请先下载安装包。'
    await downloadInstaller().catch(() => undefined)
  } finally { clientOpenBusy.value = false }
}

function onPointerDown(event: PointerEvent): void {
  if (!accountRef.value?.contains(event.target as Node)) menuOpen.value = false
}
function onKeydown(event: KeyboardEvent): void { if (event.key === 'Escape') menuOpen.value = false }
async function loadServerAvatar(): Promise<void> {
  try { serverAvatar.value = (await api<{ avatar_url?: string }>('/iam/profile')).avatar_url || '' } catch { /* 保留本地偏好头像 */ }
}
function onAvatarUpdated(event: Event): void {
  const url = (event as CustomEvent<{ avatar_url?: string }>).detail?.avatar_url
  if (url !== undefined) serverAvatar.value = url
}

watch(
  [() => props.title, () => session.meta?.app.name],
  ([title, appName]) => { document.title = `${title} · ${appName || 'WorkSpace'}` },
  { immediate: true },
)
onMounted(() => {
  void loadServerAvatar()
  document.addEventListener('pointerdown', onPointerDown)
  window.addEventListener('keydown', onKeydown)
  window.addEventListener('ent:avatar-updated', onAvatarUpdated)
})
onBeforeUnmount(() => {
  document.removeEventListener('pointerdown', onPointerDown)
  window.removeEventListener('keydown', onKeydown)
  window.removeEventListener('ent:avatar-updated', onAvatarUpdated)
})
</script>

<template>
  <header class="topbar">
    <div class="topbar-title">{{ title }}<button v-if="mobileOverride" class="back-mobile-btn" @click="backToMobile">返回手机版</button></div>

    <button class="search-pill" @click="emit('open-palette')">
      <Icon name="search" :size="15" :stroke-width="1.9" />
      <span class="search-text">搜索客户、单号、文档，或执行命令…</span>
      <kbd class="kbd">Ctrl K</kbd>
    </button>

    <div ref="accountRef" class="topbar-right">
      <button class="user" title="个人账号" aria-haspopup="menu" :aria-expanded="menuOpen" @click="menuOpen = !menuOpen">
        <img v-if="avatarUrl" class="avatar avatar-image" :src="avatarUrl" alt="个人头像" />
        <span v-else class="avatar">{{ session.initials }}</span>
        <span class="user-name">{{ session.displayName }}</span>
        <Icon name="chevron-down" :size="12" />
      </button>
      <div v-if="menuOpen" class="account-menu" role="menu">
        <div class="account-summary"><b>{{ session.displayName }}</b><span>@{{ session.actor?.username }}</span></div>
        <button role="menuitem" @click="openProfile"><Icon name="users" :size="16" /><span><b>个人信息</b><small>联系方式、银行账号与角色</small></span></button>
        <button role="menuitem" @click="changePassword"><Icon name="lock" :size="16" /><span><b>修改密码</b><small>更新当前账号的登录密码</small></span></button>
        <button v-if="!isDesktop" role="menuitem" data-testid="open-desktop-client" :disabled="clientOpenBusy" @click="openClientFromWeb"><Icon name="monitor" :size="16" /><span><b>{{ clientOpenBusy ? '正在打开客户端…' : '打开客户端' }}</b><small>带入当前账号；未安装会自动下载</small></span></button>
        <div class="account-menu-separator" />
        <button class="logout-item" role="menuitem" @click="logout"><Icon name="log-out" :size="16" /><span><b>退出登录</b></span></button>
      </div>
    </div>
  </header>
  <PersonalProfileDialog v-if="profileOpen" @close="profileOpen = false" />
  <Teleport to="body">
    <div v-if="clientModalOpen" class="modal-backdrop client-modal-backdrop" @mousedown.self="!clientOpenBusy && (clientModalOpen = false)">
      <section class="client-open-modal" role="dialog" aria-modal="true" aria-label="打开 Windows 客户端">
        <header><div class="client-modal-icon"><Icon name="monitor" :size="20" /></div><div><h2>打开 Windows 客户端</h2><p>当前账号：{{ session.displayName }}</p></div><button class="icon-btn" :disabled="clientOpenBusy" title="关闭" @click="clientModalOpen = false"><Icon name="x" :size="16" /></button></header>
        <div class="client-modal-body"><p>{{ clientMessage }}</p><div v-if="clientDownloaded" class="client-step-tip"><b>安装后如何自动登录？</b><span>安装完成后回到本页点击“重新尝试打开”，系统会重新签发短期票据，不会把密码或长期 Token 放进链接。</span></div></div>
        <footer><button class="btn" :disabled="clientOpenBusy" @click="downloadInstaller">下载 Windows 安装包</button><span /><button class="btn" :disabled="clientOpenBusy" @click="clientModalOpen = false">稍后</button><button class="btn btn-primary" :disabled="clientOpenBusy" data-testid="retry-open-client" @click="openClientFromWeb">{{ clientOpenBusy ? '正在打开…' : '重新尝试打开' }}</button></footer>
      </section>
    </div>
  </Teleport>
</template>

<style scoped>
.topbar {
  height: var(--topbar-h);
  flex: none;
  display: flex;
  align-items: center;
  gap: var(--space-4);
  padding: 0 var(--space-4) 0 var(--space-5);
  background: var(--bg-surface);
  border-bottom: 1px solid var(--border);
  -webkit-app-region: drag;
}
.topbar-title { min-width: 96px; display: flex; align-items: center; gap: 10px; font-size: var(--text-md); font-weight: 600; letter-spacing: -0.005em; }
.back-mobile-btn { padding: 5px 8px; border: 1px solid var(--accent-soft); border-radius: 7px; background: var(--accent-soft); color: var(--accent); font-size: 11px; font-weight: 500; }
.search-pill {
  -webkit-app-region: no-drag;
  flex: 1;
  max-width: 640px;
  margin: 0 auto;
  height: 32px;
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 0 10px;
  border-radius: var(--radius-md);
  border: 1px solid var(--border);
  background: var(--bg-subtle);
  color: var(--text-tertiary);
  transition: border-color var(--dur-fast) var(--ease-standard), background var(--dur-fast) var(--ease-standard);
}
.search-pill:hover { border-color: var(--border-strong); background: var(--bg-surface); }
.search-text { flex: 1; text-align: left; font-size: var(--text-sm); }
.kbd { font-family: var(--font-mono); font-size: 10px; padding: 2px 6px; border-radius: var(--radius-xs); border: 1px solid var(--border); background: var(--bg-surface); color: var(--text-tertiary); }
.topbar-right { position: relative; -webkit-app-region: no-drag; display: flex; align-items: center; }
.user { height: 36px; display: flex; align-items: center; gap: 8px; padding: 0 9px 0 5px; margin-left: 4px; border: 0; border-radius: var(--radius-md); background: transparent; color: var(--text-tertiary); }
.user:hover,.user[aria-expanded="true"] { background: var(--bg-hover); color: var(--accent); }
.avatar { width: 27px; height: 27px; border-radius: var(--radius-full); display: grid; place-items: center; background: var(--accent-soft); color: var(--accent); font-size: var(--text-sm); font-weight: 700; }
.avatar-image { object-fit: cover; }
.user-name { max-width: 120px; overflow: hidden; color: var(--text-secondary); font-size: var(--text-sm); text-overflow: ellipsis; white-space: nowrap; }
.account-menu { position: absolute; z-index: 90; top: 43px; right: 0; width: 246px; padding: 6px; border: 1px solid var(--border-strong); border-radius: var(--radius-lg); background: var(--bg-surface); box-shadow: var(--shadow-lg); }
.account-summary { display: flex; flex-direction: column; gap: 4px; margin: 0 5px 5px; padding: 9px 9px 11px; border-bottom: 1px solid var(--border-subtle); }
.account-summary b { font-size: 12px; }
.account-summary span { color: var(--text-tertiary); font-size: 10px; }
.account-menu > button { width: 100%; min-height: 48px; display: flex; align-items: center; gap: 10px; padding: 8px 10px; border: 0; border-radius: var(--radius-md); background: transparent; color: var(--text-secondary); text-align: left; }
.account-menu > button:hover,.account-menu > button:focus { outline: 0; background: var(--accent-soft); color: var(--accent); }
.account-menu > button > span { display: flex; flex-direction: column; gap: 4px; }
.account-menu > button b { font-size: 12px; font-weight: 550; }
.account-menu > button small { color: var(--text-tertiary); font-size: 10px; }
.account-menu > button.logout-item { min-height: 38px; color: var(--danger); }
.account-menu > button.logout-item:hover { background: var(--danger-soft); }
.account-menu-separator { height: 1px; margin: 5px 7px; background: var(--border-subtle); }
.client-modal-backdrop { z-index: 220; }
.client-open-modal { width: min(510px, 94vw); overflow: hidden; border: 1px solid var(--border); border-radius: var(--radius-xl); background: var(--bg-surface); box-shadow: var(--shadow-lg); }
.client-open-modal > header { display: flex; align-items: center; gap: 12px; padding: 18px 20px; border-bottom: 1px solid var(--border); }
.client-modal-icon { display: grid; flex: none; width: 40px; height: 40px; place-items: center; border-radius: 11px; background: var(--accent-soft); color: var(--accent); }
.client-open-modal header > div:nth-child(2) { flex: 1; }
.client-open-modal h2 { margin: 0; font-size: 17px; }
.client-open-modal header p { margin: 4px 0 0; color: var(--text-tertiary); font-size: 11px; }
.client-modal-body { padding: 18px 20px; color: var(--text-secondary); font-size: 12px; line-height: 1.7; }
.client-modal-body > p { margin: 0; }
.client-step-tip { display: flex; flex-direction: column; gap: 4px; margin-top: 14px; padding: 10px 12px; border-radius: var(--radius-md); background: var(--accent-soft); color: var(--text-secondary); font-size: 11px; }
.client-step-tip b { color: var(--accent); }
.client-open-modal > footer { display: flex; align-items: center; gap: 8px; padding: 12px 20px; border-top: 1px solid var(--border); }
.client-open-modal > footer > span { flex: 1; }
</style>
