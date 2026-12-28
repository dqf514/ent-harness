const { app, BrowserWindow, dialog, ipcMain, nativeTheme } = require('electron')
const fs = require('node:fs')
const path = require('node:path')

const DEFAULTS = {
  launchAtStartup: false,
  closeBehavior: 'quit',
  minimizeToTray: true,
  autoCheckUpdates: true,
  theme: 'system',
  fontSize: 14,
  density: 'comfortable',
  avatar: '',
  agentName: '智能体',
  artifactDirectory: '',
}
let current = { ...DEFAULTS }
let onChanged = () => {}

function filePath() {
  return path.join(app.getPath('userData'), 'ent-preferences.json')
}

function loadPreferences() {
  try {
    current = { ...DEFAULTS, ...JSON.parse(fs.readFileSync(filePath(), 'utf8')) }
  } catch { /* 首次启动使用默认值 */ }
  applyPreferences()
  return current
}

function getZoomFactor() {
  const size = Number(current.fontSize) || 14
  return Math.max(0.8, Math.min(1.6, Number((size / 14).toFixed(3))))
}

function applyZoomToWindows() {
  const factor = getZoomFactor()
  for (const win of BrowserWindow.getAllWindows()) {
    if (!win.isDestroyed()) win.webContents.setZoomFactor(factor)
  }
}

function applyPreferences() {
  nativeTheme.themeSource = ['light', 'dark', 'system'].includes(current.theme) ? current.theme : 'system'
  if (app.isPackaged) app.setLoginItemSettings({ openAtLogin: Boolean(current.launchAtStartup) })
  applyZoomToWindows()
  onChanged(current)
}

function savePreferences(patch) {
  current = { ...current, ...patch }
  current.closeBehavior = ['quit', 'minimize', 'ask'].includes(current.closeBehavior) ? current.closeBehavior : 'quit'
  current.fontSize = Math.max(12, Math.min(20, Number(current.fontSize) || 14))
  current.density = ['comfortable', 'compact'].includes(current.density) ? current.density : 'comfortable'
  current.launchAtStartup = Boolean(current.launchAtStartup)
  current.minimizeToTray = Boolean(current.minimizeToTray)
  current.autoCheckUpdates = Boolean(current.autoCheckUpdates)
  current.avatar = typeof current.avatar === 'string' && current.avatar.length < 3_000_000 ? current.avatar : ''
  current.agentName = typeof current.agentName === 'string' && current.agentName.trim() ? current.agentName.trim().slice(0, 24) : '智能体'
  current.artifactDirectory = typeof current.artifactDirectory === 'string' && current.artifactDirectory.length < 500 && !current.artifactDirectory.includes('\0') ? current.artifactDirectory : ''
  fs.mkdirSync(path.dirname(filePath()), { recursive: true })
  fs.writeFileSync(filePath(), JSON.stringify(current, null, 2))
  applyPreferences()
  return current
}

function getArtifactDirectory() {
  return current.artifactDirectory || path.join(app.getPath('documents'), 'WorkSpace', '成果')
}

function registerPreferences(onPreferenceChanged) {
  onChanged = onPreferenceChanged
  ipcMain.handle('preferences:get', () => current)
  ipcMain.handle('preferences:save', (_event, patch) => savePreferences(patch || {}))
  ipcMain.handle('preferences:artifact-directory', async () => {
    const result = await dialog.showOpenDialog({ title: '选择 WorkSpace 成果保存目录', defaultPath: getArtifactDirectory(), properties: ['openDirectory', 'createDirectory'] })
    if (result.canceled || !result.filePaths[0]) return current.artifactDirectory
    return savePreferences({ artifactDirectory: result.filePaths[0] }).artifactDirectory
  })
  ipcMain.handle('preferences:avatar', async () => {
    const result = await dialog.showOpenDialog({
      title: '选择个人头像',
      properties: ['openFile'],
      filters: [{ name: '图片', extensions: ['png', 'jpg', 'jpeg', 'webp'] }],
    })
    if (result.canceled || !result.filePaths[0]) return current.avatar
    const file = result.filePaths[0]
    if (fs.statSync(file).size > 2 * 1024 * 1024) throw new Error('头像图片不能超过 2MB')
    const mime = file.toLowerCase().endsWith('.jpg') || file.toLowerCase().endsWith('.jpeg') ? 'image/jpeg' : file.toLowerCase().endsWith('.webp') ? 'image/webp' : 'image/png'
    return `data:${mime};base64,${fs.readFileSync(file).toString('base64')}`
  })
}

module.exports = { loadPreferences, savePreferences, registerPreferences, getArtifactDirectory, getZoomFactor, DEFAULTS }
