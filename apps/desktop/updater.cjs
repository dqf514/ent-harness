const { app, ipcMain } = require('electron')
const { autoUpdater } = require('electron-updater')
const { configureServer, getServerConfig } = require('./server-config.cjs')

function createUpdateController(getWindow) {
  let status = { state: 'idle', version: app.getVersion(), updateVersion: null, percent: 0, transferred: 0, total: 0, message: '' }
  let checking = false
  let autoCheckEnabled = true
  const autoDownload = process.env.ENT_UPDATER_AUTO_DOWNLOAD !== 'false'
  autoUpdater.autoDownload = autoDownload
  autoUpdater.autoInstallOnAppQuit = false
  autoUpdater.allowDowngrade = false
  autoUpdater.disableDifferentialDownload = false

  function emit(patch) {
    status = { ...status, ...patch, version: app.getVersion() }
    const win = getWindow()
    if (win && !win.isDestroyed()) win.webContents.send('updates:event', status)
  }

  function configure(apiBase) {
    if (apiBase) configureServer(apiBase)
    const config = getServerConfig()
    autoUpdater.setFeedURL({ provider: 'generic', url: config.updateFeed, channel: 'latest' })
    emit({ updateFeed: config.updateFeed })
    return config
  }

  async function check() {
    if (!app.isPackaged) {
      emit({ state: 'unsupported', message: '开发模式不执行在线更新，请使用安装版客户端。' })
      return status
    }
    if (checking) return status
    checking = true
    configure()
    emit({ state: 'checking', message: '正在检查企业服务器上的新版本…', percent: 0 })
    try {
      await autoUpdater.checkForUpdates()
    } catch (error) {
      emit({ state: 'error', message: String(error?.message || error).slice(0, 500) })
    } finally {
      checking = false
    }
    return status
  }

  autoUpdater.on('update-available', (info) => {
    emit({ state: autoDownload ? 'downloading' : 'available', updateVersion: info.version, percent: 0, message: `发现新版本 ${info.version}` })
  })
  autoUpdater.on('update-not-available', () => {
    emit({ state: 'latest', updateVersion: null, percent: 0, message: '当前已是最新版本' })
  })
  autoUpdater.on('download-progress', (progress) => {
    emit({ state: 'downloading', percent: Number((progress.percent || 0).toFixed(1)), transferred: progress.transferred, total: progress.total })
  })
  autoUpdater.on('update-downloaded', (info) => {
    emit({ state: 'downloaded', updateVersion: info.version, percent: 100, message: '更新已下载并通过校验，可以重启安装' })
  })
  autoUpdater.on('error', (error) => {
    checking = false
    emit({ state: 'error', message: String(error?.message || error).slice(0, 500) })
  })

  ipcMain.handle('updates:configure', (_event, apiBase) => configure(apiBase))
  ipcMain.handle('updates:check', () => check())
  ipcMain.handle('updates:status', () => status)
  ipcMain.handle('updates:download', async () => {
    if (!app.isPackaged) return status
    configure()
    await autoUpdater.downloadUpdate()
    return status
  })
  ipcMain.handle('updates:install', () => {
    if (status.state === 'downloaded') autoUpdater.quitAndInstall(false, true)
  })

  function start() {
    configure()
    if (!app.isPackaged) return
    setTimeout(() => { if (autoCheckEnabled) void check() }, 5000)
    setInterval(() => { if (autoCheckEnabled) void check() }, 6 * 60 * 60 * 1000)
  }

  function setAutoCheck(enabled) {
    autoCheckEnabled = Boolean(enabled)
  }

  return { start, check, configure, setAutoCheck }
}

module.exports = { createUpdateController }
