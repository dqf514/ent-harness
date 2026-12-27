const { contextBridge, ipcRenderer } = require('electron')

contextBridge.exposeInMainWorld('entDesktop', {
  platform: process.platform,
  apiBase: process.env.ENT_API_BASE || 'http://127.0.0.1:8000/api/v1',
  onDeepLink: (callback) => {
    const listener = (_event, payload) => callback(payload)
    ipcRenderer.on('ent:deep-link', listener)
    return () => ipcRenderer.removeListener('ent:deep-link', listener)
  },
  updates: {
    configure: (apiBase) => ipcRenderer.invoke('updates:configure', apiBase),
    check: () => ipcRenderer.invoke('updates:check'),
    status: () => ipcRenderer.invoke('updates:status'),
    download: () => ipcRenderer.invoke('updates:download'),
    install: () => ipcRenderer.invoke('updates:install'),
    onEvent: (callback) => {
      const listener = (_event, payload) => callback(payload)
      ipcRenderer.on('updates:event', listener)
      return () => ipcRenderer.removeListener('updates:event', listener)
    },
  },
  openFile: (payload) => ipcRenderer.invoke('files:open', payload),
  saveArtifact: (payload) => ipcRenderer.invoke('files:save-artifact', payload),
  openArtifactDirectory: () => ipcRenderer.invoke('files:open-artifact-directory'),
  windowControls: {
    minimize: () => ipcRenderer.invoke('window:minimize'),
    maximize: () => ipcRenderer.invoke('window:maximize'),
    close: () => ipcRenderer.invoke('window:close'),
    quit: () => ipcRenderer.invoke('window:quit'),
  },
  preferences: {
    get: () => ipcRenderer.invoke('preferences:get'),
    save: (patch) => ipcRenderer.invoke('preferences:save', patch),
    selectAvatar: () => ipcRenderer.invoke('preferences:avatar'),
    selectArtifactDirectory: () => ipcRenderer.invoke('preferences:artifact-directory'),
  },
  versions: {
    electron: process.versions.electron,
    chrome: process.versions.chrome,
    node: process.versions.node,
  },
})
