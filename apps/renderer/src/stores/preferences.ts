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

export function zoomFactorFor(fontSize: number): number {
  const size = Number(fontSize)
  const safe = Number.isFinite(size) ? size : 14
  return Math.max(0.8, Math.min(1.6, Number((safe / 14).toFixed(3))))
}

export function applyPreferences(): void {
  const value = preferencesState.value
  const systemDark = window.matchMedia('(prefers-color-scheme: dark)').matches
  document.documentElement.dataset.theme = value.theme === 'system' ? (systemDark ? 'dark' : 'light') : value.theme
  document.documentElement.dataset.density = value.density
  document.documentElement.style.fontSize = `${value.fontSize}px`
  // 桌面客户端由主进程 webContents.setZoomFactor 原生缩放；网页端使用 CSS zoom，避免双重缩放。
  if (!window.entDesktop) {
    document.documentElement.style.zoom = value.fontSize === 14 ? '' : String(zoomFactorFor(value.fontSize))
  }
}

export function previewAppearance(patch: Partial<Pick<DesktopPreferences, 'fontSize' | 'density' | 'theme'>>): void {
  Object.assign(preferencesState.value, patch)
  applyPreferences()
}

function clampPreferences(input: Partial<DesktopPreferences>): DesktopPreferences {
  const merged = { ...DEFAULTS, ...input }
  merged.fontSize = Math.max(12, Math.min(20, Number(merged.fontSize) || 14))
  return merged
}

export async function loadPreferences(): Promise<void> {
  if (window.entDesktop?.preferences) {
    preferencesState.value = await window.entDesktop.preferences.get()
  } else {
    try {
      const raw = localStorage.getItem('ent.preferences')
      if (raw) preferencesState.value = clampPreferences(JSON.parse(raw))
    } catch { preferencesState.value = { ...DEFAULTS } }
  }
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
