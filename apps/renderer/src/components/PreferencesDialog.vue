<script setup lang="ts">
import { onMounted, ref, watch } from 'vue'
import { api, ApiError } from '../api/client'
import Icon from '../components/Icon.vue'
import { useSessionStore } from '../stores/session'
import { applyPreferences, loadPreferences, preferencesState, previewAppearance, savePreferences, zoomFactorFor, type DesktopPreferences } from '../stores/preferences'
import { setOperationStatus } from '../stores/status'

const props = defineProps<{ initialTab?: string }>()
const emit = defineEmits<{ close: [] }>()
const session = useSessionStore(), tab = ref(props.initialTab || 'general'), saving = ref(false), error = ref(''), version = ref('0.7.2')
const local = ref<DesktopPreferences>({ ...preferencesState.value })
const memories = ref<any[]>([]), memoryText = ref(''), memoryLoading = ref(false), memoryEditing = ref<any>(null), memoryDraft = ref('')
const tabs = [{ id: 'general', label: '通用设置', icon: 'settings' }, { id: 'appearance', label: '外观与头像', icon: 'sun' }, { id: 'memory', label: '个人记忆', icon: 'sparkles' }, { id: 'about', label: '关于', icon: 'cpu' }]
watch(() => props.initialTab, value => { if (value) tab.value = value })
const originalAppearance = ref({ fontSize: preferencesState.value.fontSize, density: preferencesState.value.density, theme: preferencesState.value.theme })
async function save(): Promise<void> {
  saving.value = true; error.value = ''
  try {
    await savePreferences(local.value)
    originalAppearance.value = { fontSize: preferencesState.value.fontSize, density: preferencesState.value.density, theme: preferencesState.value.theme }
    setOperationStatus(`设置已保存，界面缩放 ${Math.round(zoomFactorFor(preferencesState.value.fontSize) * 100)}%`, 'success')
    emit('close')
  } catch (exc) { error.value = exc instanceof Error ? exc.message : '保存失败' } finally { saving.value = false }
}
function closeDialog(): void {
  Object.assign(preferencesState.value, originalAppearance.value)
  applyPreferences()
  emit('close')
}
async function chooseAvatar(): Promise<void> { if (window.entDesktop?.preferences) local.value.avatar = await window.entDesktop.preferences.selectAvatar() }
async function chooseArtifactDirectory(): Promise<void> { if (window.entDesktop?.preferences) local.value.artifactDirectory = await window.entDesktop.preferences.selectArtifactDirectory() }
async function openArtifactDirectory(): Promise<void> { try { await window.entDesktop?.openArtifactDirectory?.() } catch (exc) { error.value = exc instanceof Error ? exc.message : '成果目录打开失败' } }
async function loadMemories(): Promise<void> { memoryLoading.value = true; try { memories.value = (await api<{ items: any[] }>('/agent/memories')).items } catch (exc) { error.value = exc instanceof ApiError ? exc.message : '记忆加载失败' } finally { memoryLoading.value = false } }
async function addMemory(): Promise<void> { if (!memoryText.value.trim()) return; try { await api('/agent/memories', { method: 'POST', body: JSON.stringify({ content: memoryText.value }) }); memoryText.value = ''; await loadMemories() } catch (exc) { error.value = exc instanceof ApiError ? exc.message : '保存记忆失败' } }
async function togglePin(item: any): Promise<void> { await api(`/agent/memories/${item.id}`, { method: 'PATCH', body: JSON.stringify({ pinned: !item.pinned }) }); await loadMemories() }
async function forget(item: any): Promise<void> { if (!window.confirm('确定遗忘这条内容？')) return; await api(`/agent/memories/${item.id}`, { method: 'DELETE' }); memoryEditing.value = null; await loadMemories() }
function editMemory(item: any): void { memoryEditing.value = item; memoryDraft.value = item.content }
async function saveMemoryEdit(): Promise<void> { if (!memoryEditing.value || !memoryDraft.value.trim()) return; try { await api(`/agent/memories/${memoryEditing.value.id}`, { method: 'PATCH', body: JSON.stringify({ content: memoryDraft.value }) }); memoryEditing.value = null; await loadMemories() } catch (exc) { error.value = exc instanceof ApiError ? exc.message : '记忆保存失败' } }
function openUpdates(): void { closeDialog(); window.dispatchEvent(new CustomEvent('ent:open-updates')) }
onMounted(async () => {
  await loadPreferences(); local.value = { ...preferencesState.value }
  originalAppearance.value = { fontSize: preferencesState.value.fontSize, density: preferencesState.value.density, theme: preferencesState.value.theme }
  if (window.entDesktop?.updates) version.value = (await window.entDesktop.updates.status()).version
  if (tab.value === 'memory') await loadMemories()
})
watch(tab, value => { if (value === 'memory') void loadMemories() })
watch(() => [local.value.fontSize, local.value.density, local.value.theme], ([fontSize, density, theme]) => {
  previewAppearance({ fontSize: Number(fontSize), density: density as DesktopPreferences['density'], theme: theme as DesktopPreferences['theme'] })
})
</script>

<template>
  <Teleport to="body"><div class="modal-backdrop" @mousedown.self="closeDialog()"><section class="preferences-modal"><header><h2>设置</h2><button class="icon-btn" @click="closeDialog"><Icon name="x" :size="16" /></button></header><div class="preferences-layout"><aside><button v-for="item in tabs" :key="item.id" :class="{ active: tab === item.id }" @click="tab = item.id"><Icon :name="item.icon" :size="15" />{{ item.label }}</button></aside><main>
    <div v-if="error" class="preferences-error">{{ error }}</div>
    <section v-if="tab === 'general'"><h3>常规</h3><div class="setting-group"><label class="setting-row"><span><b>开机时自动启动</b><small>登录 Windows 后自动启动 WorkSpace</small></span><input v-model="local.launchAtStartup" type="checkbox" /></label><label class="setting-row"><span><b>自动检查更新</b><small>启动时及每 6 小时检查企业更新源</small></span><input v-model="local.autoCheckUpdates" type="checkbox" /></label><label class="setting-row"><span><b>关闭窗口时</b><small>选择点击右上角关闭按钮的行为</small></span><select v-model="local.closeBehavior"><option value="quit">退出应用</option><option value="minimize">最小化到系统托盘</option><option value="ask">每次询问</option></select></label><label class="setting-row"><span><b>最小化时隐藏到系统托盘</b><small>可以从托盘菜单重新打开主界面</small></span><input v-model="local.minimizeToTray" type="checkbox" /></label></div><h3>智能体</h3><div class="setting-group"><label class="setting-row"><span><b>智能体名称</b><small>在对话中显示为你喜欢的名字，默认“智能体”</small></span><input v-model="local.agentName" class="agent-name-input" maxlength="24" placeholder="智能体" /></label></div><h3>成果文件</h3><div class="setting-group"><div class="setting-row"><span><b>个人工作目录</b><small>{{ local.artifactDirectory || '文档 / WorkSpace / 成果' }}<br />AI 报告和成果保存到这里，不再藏在临时目录中</small></span><div class="artifact-actions"><button class="btn btn-sm" @click="chooseArtifactDirectory">选择目录</button><button class="btn btn-sm" @click="openArtifactDirectory">打开目录</button></div></div></div><h3>更新</h3><div class="setting-group"><button class="setting-link" @click="openUpdates"><Icon name="package" :size="16" /><span><b>检查客户端更新</b><small>手动检查企业服务器上的新版本</small></span><Icon name="arrow-right" :size="14" /></button></div></section>
    <section v-else-if="tab === 'appearance'"><h3>外观</h3><div class="theme-options"><button :class="{ active: local.theme === 'light' }" @click="local.theme = 'light'"><Icon name="sun" :size="21" />浅色</button><button :class="{ active: local.theme === 'dark' }" @click="local.theme = 'dark'"><Icon name="moon" :size="21" />深色</button><button :class="{ active: local.theme === 'system' }" @click="local.theme = 'system'"><Icon name="panel-right" :size="21" />跟随系统</button></div><div class="setting-group"><label class="setting-row"><span><b>字号大小</b><small>实时缩放全界面文字与布局（14px 为标准 100%，拖动立即预览）</small></span><div class="font-control"><div class="font-presets"><button type="button" :class="{ active: local.fontSize === 14 }" data-testid="font-preset-standard" @click="local.fontSize = 14">标准</button><button type="button" :class="{ active: local.fontSize === 16 }" data-testid="font-preset-large" @click="local.fontSize = 16">大</button><button type="button" :class="{ active: local.fontSize === 18 }" data-testid="font-preset-xlarge" @click="local.fontSize = 18">特大</button></div><input v-model.number="local.fontSize" type="range" min="12" max="20" step="1" data-testid="font-size-range" /><b class="font-value" data-testid="font-size-value">{{ local.fontSize }}px · {{ Math.round(local.fontSize / 14 * 100) }}%</b></div></label><label class="setting-row"><span><b>界面密度</b><small>控制列表和控件的紧凑程度</small></span><select v-model="local.density"><option value="comfortable">舒适</option><option value="compact">紧凑</option></select></label></div><h3>个人头像</h3><div class="avatar-editor"><span class="avatar-preview"><img v-if="local.avatar" :src="local.avatar" alt="头像" /><i v-else>{{ session.initials }}</i></span><div><b>{{ session.displayName }}</b><p>选择 PNG、JPG 或 WebP 图片，最大 2MB</p><button class="btn btn-sm" @click="chooseAvatar">更换头像</button><button v-if="local.avatar" class="btn btn-sm btn-ghost" @click="local.avatar = ''">移除</button></div></div></section>
    <section v-else-if="tab === 'memory'"><h3>个人记忆</h3><p class="setting-description">智能体 会按当前问题检索这些资料。密码、Token 和证件信息禁止保存。</p><div class="memory-add"><input v-model="memoryText" placeholder="例如：我偏好中文管理简报" @keydown.enter="addMemory" /><button class="btn btn-primary btn-sm" @click="addMemory">记住</button></div><div v-if="memoryLoading" class="setting-description">正在整理记忆…</div><div v-else class="memory-list"><div v-for="item in memories" :key="item.id" class="memory-item"><span><b>{{ item.content }}</b><small>{{ item.kind }} · 使用 {{ item.access_count }} 次{{ item.pinned ? ' · 已置顶' : '' }}</small></span><button class="btn btn-sm" @click="togglePin(item)">{{ item.pinned ? '取消置顶' : '置顶' }}</button><button class="btn btn-sm" @click="editMemory(item)"><Icon name="edit" :size="13" />编辑</button></div><div v-if="!memories.length" class="setting-description">还没有长期记忆。可在对话中直接说“请记住：……”。</div></div><div v-if="memoryEditing" class="memory-editor"><h4>编辑个人记忆</h4><textarea v-model="memoryDraft" rows="4" /><div><button class="btn btn-danger danger-zone" @click="forget(memoryEditing)"><Icon name="trash" :size="13" />遗忘此内容</button><button class="btn" @click="memoryEditing = null">取消</button><button class="btn btn-primary" @click="saveMemoryEdit">保存</button></div></div></section>
    <section v-else><div class="about-preferences"><span class="about-mark">W</span><h3>WorkSpace</h3><p>AI 原生企业工作平台</p><div class="about-version">Windows 客户端 <b>{{ version }}</b></div><p>Electron · Vue 3 · FastAPI · 智能体</p><p>私有化部署 · 企业数据自主掌控</p><button class="btn" @click="openUpdates">检查更新</button></div></section>
  </main></div><footer><span>拖动滑块已实时预览，保存后重启也保持；未保存关闭会还原外观预览</span><div class="footer-buttons"><button class="btn" :disabled="saving" @click="closeDialog">取消</button><button class="btn btn-primary" :disabled="saving" data-testid="save-preferences" @click="save">{{ saving ? '保存中…' : '保存设置' }}</button></div></footer></section></div></Teleport>
</template>

<style scoped>
.preferences-modal { width: min(860px, 94vw); height: min(680px, 90vh); display: flex; flex-direction: column; overflow: hidden; border: 1px solid var(--border); border-radius: var(--radius-xl); background: var(--bg-surface); box-shadow: var(--shadow-lg); }
.preferences-modal > header { display: flex; align-items: center; justify-content: space-between; padding: 16px 20px; border-bottom: 1px solid var(--border); }
.preferences-modal h2 { margin: 0; font-size: 19px; }
.preferences-layout { flex: 1; display: grid; grid-template-columns: 190px 1fr; min-height: 0; }
.preferences-layout > aside { padding: 14px 10px; border-right: 1px solid var(--border-subtle); background: var(--bg-subtle); }
.preferences-layout > aside button { width: 100%; height: 36px; display: flex; align-items: center; gap: 8px; padding: 0 11px; border: 0; border-radius: var(--radius-md); background: transparent; color: var(--text-secondary); text-align: left; font-size: 12px; }
.preferences-layout > aside button.active { background: var(--accent-soft); color: var(--accent); }
.preferences-layout > main { overflow-y: auto; padding: 22px 26px; }
.preferences-layout h3 { margin: 0 0 13px; font-size: 15px; }
.setting-group { margin-bottom: 24px; padding: 0 15px; border: 1px solid var(--border); border-radius: var(--radius-lg); }
.setting-row { min-height: 64px; display: flex; align-items: center; justify-content: space-between; gap: 20px; border-bottom: 1px solid var(--border-subtle); }
.setting-row:last-child { border: 0; }
.setting-row > span { display: flex; flex-direction: column; gap: 5px; }
.setting-row b { font-size: 12px; font-weight: 550; }
.setting-row small { color: var(--text-tertiary); font-size: 10px; }
.setting-row select { min-width: 150px; height: 31px; border: 1px solid var(--border); border-radius: var(--radius-md); background: var(--bg-surface); color: var(--text-primary); }
.setting-row input[type="checkbox"] { width: 30px; height: 17px; accent-color: var(--accent); }
.setting-link { width: 100%; display: flex; align-items: center; gap: 10px; padding: 15px 0; border: 0; background: transparent; color: var(--accent); text-align: left; }
.setting-link > span { display: flex; flex: 1; flex-direction: column; gap: 4px; }
.setting-link small { color: var(--text-tertiary); font-size: 10px; }
.theme-options { display: grid; grid-template-columns: repeat(3, 1fr); gap: 10px; margin-bottom: 22px; }
.theme-options button { height: 86px; display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 8px; border: 1px solid var(--border); border-radius: var(--radius-lg); background: var(--bg-subtle); color: var(--text-secondary); }
.theme-options button.active { border-color: var(--accent); background: var(--accent-soft); color: var(--accent); }
.font-control { display: flex; align-items: center; gap: 10px; }
.font-control input { width: 150px; accent-color: var(--accent); }
.font-control b { min-width: 34px; font-size: 11px; }
.avatar-editor { display: flex; align-items: center; gap: 15px; }
.avatar-preview { width: 58px; height: 58px; display: grid; place-items: center; overflow: hidden; border-radius: 50%; background: var(--accent-soft); color: var(--accent); font-size: 22px; font-style: normal; font-weight: 650; }
.avatar-preview img { width: 100%; height: 100%; object-fit: cover; }
.avatar-editor p { margin: 5px 0 10px; color: var(--text-tertiary); font-size: 10px; }
.agent-name-input { width: 180px; height: 32px; padding: 0 9px; border: 1px solid var(--border); border-radius: var(--radius-md); background: var(--bg-surface); color: var(--text-primary); }
.artifact-actions { display: flex; gap: 7px; flex: none; }
.setting-row small { overflow-wrap: anywhere; }
.setting-description { color: var(--text-tertiary); font-size: 11px; line-height: 1.7; }
.memory-add { display: flex; gap: 8px; margin: 14px 0; }
.memory-add input { flex: 1; height: 35px; padding: 0 10px; border: 1px solid var(--border); border-radius: var(--radius-md); background: var(--bg-surface); color: var(--text-primary); }
.memory-item { display: flex; align-items: center; gap: 8px; padding: 12px 0; border-bottom: 1px solid var(--border-subtle); }
.memory-item > span { display: flex; flex: 1; flex-direction: column; gap: 5px; }
.memory-item b { font-size: 12px; font-weight: 500; }
.memory-item small { color: var(--text-tertiary); font-size: 10px; }
.memory-editor { margin-top: 16px; padding: 14px; border: 1px solid var(--border); border-radius: var(--radius-lg); background: var(--bg-subtle); }
.memory-editor h4 { margin: 0 0 10px; }
.memory-editor textarea { width: 100%; padding: 9px; border: 1px solid var(--border); border-radius: var(--radius-md); background: var(--bg-surface); color: var(--text-primary); resize: vertical; }
.memory-editor > div { display: flex; gap: 7px; margin-top: 12px; }
.danger-zone { margin-right: auto; }
.btn-danger { border-color: var(--danger); background: var(--danger-soft); color: var(--danger); }
.danger { color: var(--danger); }
.about-preferences { padding: 30px; text-align: center; }
.about-mark { width: 56px; height: 56px; display: grid; place-items: center; margin: 0 auto 16px; border-radius: 16px; background: var(--accent); color: var(--accent-contrast); font-size: 26px; font-weight: 700; }
.about-preferences p { color: var(--text-tertiary); font-size: 11px; }
.about-version { margin: 20px 0; color: var(--text-secondary); }
.preferences-modal > footer { display: flex; align-items: center; justify-content: space-between; padding: 12px 20px; border-top: 1px solid var(--border); }
.preferences-modal > footer > span { color: var(--text-tertiary); font-size: 10px; }
.font-control { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; justify-content: flex-end; }
.font-presets { display: flex; gap: 4px; }
.font-presets button { padding: 4px 9px; border: 1px solid var(--border); border-radius: 6px; background: var(--bg-surface); color: var(--text-secondary); font-size: 11px; }
.font-presets button.active { border-color: var(--accent); background: var(--accent-soft); color: var(--accent); }
.font-value { min-width: 98px; text-align: right; white-space: nowrap; }
.footer-buttons { display: flex; gap: 8px; }
.preferences-error { margin-bottom: 12px; padding: 9px; border-radius: var(--radius-md); background: var(--danger-soft); color: var(--danger); font-size: 11px; }
@media(max-width:720px) { .preferences-layout { grid-template-columns: 130px 1fr; }.preferences-layout > main { padding: 18px; } }
</style>
