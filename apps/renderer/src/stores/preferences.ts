import { reactive } from 'vue'

export interface DesktopPreferences {
  launchAtStartup: boolean
  closeBehavior: 'quit' | 'minimize' | 'ask'
  minimizeToTray: boolean
  autoCheckUpdates: boolean
  theme: 'light' | 'dark' | 'system'
  fontSize: number
  density: 'comfortable' | 'compact'
  avatar: string
  agentName: string
  artifactDirectory: string
}

const DEFAULTS: DesktopPreferences = { launchAtStartup: false, closeBehavior: 'quit', minimizeToTray: true, autoCheckUpdates: true, theme: 'system', fontSize: 14, density: 'comfortable', avatar: '', agentName: '智能体', artifactDirectory: '' }
export const preferencesState = reactive<{ value: DesktopPreferences; loaded: boolean }>({ value: { ...DEFAULTS }, loaded: false })

export function applyPreferences(): void {
  const value = preferencesState.value
  const systemDark = window.matchMedia('(prefers-color-scheme: dark)').matches
  document.documentElement.dataset.theme = value.theme === 'system' ? (systemDark ? 'dark' : 'light') : value.theme
  document.documentElement.dataset.density = value.density
  document.documentElement.style.fontSize = `${value.fontSize}px`
}

export async function loadPreferences(): Promise<void> {
  if (window.entDesktop?.preferences) preferencesState.value = await window.entDesktop.preferences.get()
  preferencesState.loaded = true
  applyPreferences()
}

export async function savePreferences(patch: Partial<DesktopPreferences>): Promise<void> {
  // Electron IPC 使用结构化克隆，不能传输 Vue 的响应式 Proxy。
  const payload = { ...patch }
  Object.assign(preferencesState.value, payload)
  if (window.entDesktop?.preferences) preferencesState.value = await window.entDesktop.preferences.save(payload)
  else localStorage.setItem('ent.preferences', JSON.stringify(preferencesState.value))
  applyPreferences()
}
