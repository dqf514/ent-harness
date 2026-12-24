const { app, BrowserWindow, shell } = require('electron')
const path = require('node:path')

const DEV_URL = process.env.ENT_RENDERER_URL || 'http://localhost:5173'

function createWindow() {
  const win = new BrowserWindow({
    width: 1440,
    height: 900,
    minWidth: 1180,
    minHeight: 720,
    show: false,
    backgroundColor: '#0b0e13',
    autoHideMenuBar: true,
    title: 'Ent Harness',
    webPreferences: {
      preload: path.join(__dirname, 'preload.cjs'),
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true,
    },
  })

  win.once('ready-to-show', () => win.show())

  if (app.isPackaged) {
    win.loadFile(path.join(__dirname, '../renderer/dist/index.html'))
  } else {
    win.loadURL(DEV_URL)
  }

  win.webContents.setWindowOpenHandler(({ url }) => {
    shell.openExternal(url)
    return { action: 'deny' }
  })
}

app.whenReady().then(() => {
  createWindow()
  app.on('activate', () => {
    if (BrowserWindow.getAllWindows().length === 0) createWindow()
  })
})

app.on('window-all-closed', () => {
  if (process.platform !== 'darwin') app.quit()
})
