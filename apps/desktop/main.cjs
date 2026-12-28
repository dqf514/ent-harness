const { app, BrowserWindow, shell, ipcMain, dialog } = require('electron')
const path = require('node:path')
const { createUpdateController } = require('./updater.cjs')
const { registerFileController } = require('./file-open.cjs')
const { loadPreferences, registerPreferences, getZoomFactor } = require('./preferences.cjs')
const { createTrayController } = require('./tray.cjs')

app.setAppUserModelId('com.entharness.desktop')

const DEV_URL = process.env.ENT_RENDERER_URL || 'http://localhost:5173'
const PROTOCOL = 'entharness'
let mainWindow = null
let rendererReady = false
let pendingDeepLink = null
let preferences = null
let trayController = null
let isQuitting = false
const updateController = createUpdateController(() => mainWindow)

function deepLinkFromArgv(argv) {
  return argv.find((value) => typeof value === 'string' && value.startsWith(`${PROTOCOL}://`))
}

function parseDeepLink(raw) {
  if (!raw) return null
  try {
    const url = new URL(raw)
    if (url.protocol !== `${PROTOCOL}:` || !['auth', 'connect'].includes(url.hostname)) return null
    const ticket = url.searchParams.get('ticket') || ''
    const api = url.searchParams.get('api') || ''
    if (!ticket.startsWith('ent_connect_')) return null
    if (api) {
      const server = new URL(api)
      if (!['http:', 'https:'].includes(server.protocol)) return null
    }
    return { ticket, api }
  } catch {
    return null
  }
}

function deliverDeepLink(raw) {
  const payload = parseDeepLink(raw)
  if (!payload) return
  pendingDeepLink = payload
  if (mainWindow) {
    if (mainWindow.isMinimized()) mainWindow.restore()
    mainWindow.show()
    mainWindow.focus()
  }
  if (rendererReady && mainWindow) {
    mainWindow.webContents.send('ent:deep-link', pendingDeepLink)
    pendingDeepLink = null
  }
}

function createWindow() {
  rendererReady = false
  const win = new BrowserWindow({
    width: 1440,
    height: 900,
    minWidth: 1180,
    minHeight: 720,
    show: false,
    backgroundColor: '#0b0e13',
    frame: false,
    autoHideMenuBar: true,
    title: 'WorkSpace',
    webPreferences: {
      preload: path.join(__dirname, 'preload.cjs'),
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true,
    },
  })
  mainWindow = win
  win.webContents.setZoomFactor(getZoomFactor())
  win.webContents.on('did-finish-load', () => { if (!win.isDestroyed()) win.webContents.setZoomFactor(getZoomFactor()) })

  win.webContents.session.setPermissionRequestHandler((webContents, permission, callback) => {
    const allowed = webContents === win.webContents && ['media', 'display-capture'].includes(permission)
    callback(allowed)
  })

  win.on('close', (event) => {
    if (isQuitting || !preferences) return
    if (preferences.closeBehavior === 'minimize') {
      event.preventDefault()
      win.hide()
    } else if (preferences.closeBehavior === 'ask') {
      event.preventDefault()
      const choice = dialog.showMessageBoxSync(win, {
        type: 'question', title: '关闭 WorkSpace', message: '要最小化到系统托盘，还是退出应用？',
        buttons: ['最小化到托盘', '退出应用', '取消'], defaultId: 0, cancelId: 2,
      })
      if (choice === 0) win.hide()
      else if (choice === 1) {
        isQuitting = true
        app.quit()
      }
    }
  })
  win.on('minimize', () => {
    if (preferences?.minimizeToTray) win.hide()
  })

  win.once('ready-to-show', () => win.show())
  win.webContents.on('did-finish-load', () => {
    rendererReady = true
    if (pendingDeepLink) {
      win.webContents.send('ent:deep-link', pendingDeepLink)
      pendingDeepLink = null
    }
  })
  win.on('closed', () => {
    rendererReady = false
    mainWindow = null
  })

  if (app.isPackaged) {
    win.loadFile(path.join(process.resourcesPath, 'renderer', 'index.html'))
  } else {
    win.loadURL(DEV_URL)
  }

  win.webContents.setWindowOpenHandler(({ url }) => {
    if (url.startsWith('https://') || url.startsWith('http://')) void shell.openExternal(url)
    return { action: 'deny' }
  })
}

ipcMain.handle('window:minimize', () => mainWindow?.minimize())
ipcMain.handle('window:maximize', () => {
  if (!mainWindow) return
  if (mainWindow.isMaximized()) mainWindow.unmaximize()
  else mainWindow.maximize()
})
ipcMain.handle('window:close', () => mainWindow?.close())
ipcMain.handle('window:quit', () => {
  isQuitting = true
  app.quit()
})
app.on('before-quit', () => {
  isQuitting = true
  trayController?.destroy()
})

const hasSingleInstance = app.requestSingleInstanceLock()
if (!hasSingleInstance) {
  app.quit()
} else {
  if (process.defaultApp && process.argv.length >= 2) {
    app.setAsDefaultProtocolClient(PROTOCOL, process.execPath, [path.resolve(process.argv[1])])
  } else {
    app.setAsDefaultProtocolClient(PROTOCOL)
  }

  app.on('second-instance', (_event, argv) => {
    deliverDeepLink(deepLinkFromArgv(argv))
    if (mainWindow) {
      if (mainWindow.isMinimized()) mainWindow.restore()
      mainWindow.show()
      mainWindow.focus()
    }
  })
  app.on('open-url', (event, url) => {
    event.preventDefault()
    deliverDeepLink(url)
  })

  app.whenReady().then(() => {
    preferences = loadPreferences()
    registerPreferences((updated) => {
      preferences = updated
      updateController.setAutoCheck(updated.autoCheckUpdates)
    })
    updateController.setAutoCheck(preferences.autoCheckUpdates)
    trayController = createTrayController(() => mainWindow, () => { void updateController.check() })
    registerFileController()
    createWindow()
    updateController.start()
    deliverDeepLink(deepLinkFromArgv(process.argv))
    app.on('activate', () => {
      if (BrowserWindow.getAllWindows().length === 0) createWindow()
    })
  })

  app.on('window-all-closed', () => {
    if (process.platform !== 'darwin') app.quit()
  })
}
