/// <reference types="vite/client" />

interface EntUpdateStatus {
  state: 'idle' | 'checking' | 'available' | 'downloading' | 'downloaded' | 'latest' | 'error' | 'unsupported'
  version: string
  updateVersion?: string | null
  percent: number
  transferred: number
  total: number
  message: string
  updateFeed?: string
}

interface EntDesktopBridge {
  platform: string
  apiBase?: string
  updates?: {
    configure: (apiBase: string) => Promise<unknown>
    check: () => Promise<EntUpdateStatus>
    status: () => Promise<EntUpdateStatus>
    download: () => Promise<EntUpdateStatus>
    install: () => Promise<void>
    onEvent: (callback: (status: EntUpdateStatus) => void) => () => void
  }
  onDeepLink?: (callback: (payload: { ticket: string; api: string }) => void) => void
  openFile?: (payload: { url: string; name: string; mode?: 'preview' | 'external' }) => Promise<{ kind: 'text' | 'html' | 'pdf' | 'image' | 'external'; name: string; url?: string; content?: string; mime?: string }>
  saveArtifact?: (payload: { url: string; name: string; mode?: 'save' | 'external' | 'folder' }) => Promise<{ path: string; directory: string; name: string }>
  openArtifactDirectory?: () => Promise<{ directory: string }>
  windowControls?: {
    minimize: () => Promise<void>
    maximize: () => Promise<void>
    close: () => Promise<void>
    quit: () => Promise<void>
  }
  preferences?: {
    get: () => Promise<any>
    save: (patch: any) => Promise<any>
    selectAvatar: () => Promise<string>
    selectArtifactDirectory: () => Promise<string>
  }
}

interface Window {
  entDesktop?: EntDesktopBridge
}

declare module '*.vue' {
  import type { DefineComponent } from 'vue'
  const component: DefineComponent<{}, {}, any>
  export default component
}
