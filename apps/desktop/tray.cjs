const { app, Tray, Menu, nativeImage } = require('electron')
const path = require('node:path')

function createTrayController(getWindow, onUpdates) {
  if (process.platform !== 'win32') return { destroy: () => {} }
  const icon = nativeImage.createFromPath(path.join(__dirname, 'build', 'icon.png')).resize({ width: 20, height: 20 })
  const tray = new Tray(icon)
  tray.setToolTip('WorkSpace 企业工作平台')
  function show() {
    const win = getWindow()
    if (!win) return
    if (win.isMinimized()) win.restore()
    win.show()
    win.focus()
  }
  tray.on('click', show)
  tray.on('right-click', () => {
    tray.popUpContextMenu(Menu.buildFromTemplate([
      { label: '显示主界面', click: show },
      { label: '客户端在线更新', click: onUpdates },
      { type: 'separator' },
      { label: '退出 WorkSpace', click: () => app.quit() },
    ]))
  })
  return { destroy: () => tray.destroy(), show }
}

module.exports = { createTrayController }
