const { app, ipcMain, net, protocol, shell } = require('electron')
const fs = require('node:fs/promises')
const path = require('node:path')
const crypto = require('node:crypto')
const { getServerConfig } = require('./server-config.cjs')
const { getArtifactDirectory } = require('./preferences.cjs')

const TEXT_EXTENSIONS = new Set(['txt', 'md', 'json', 'csv', 'log', 'yml', 'yaml', 'xml', 'js', 'ts', 'py', 'css', 'html', 'htm', 'sql'])
const IMAGE_EXTENSIONS = new Set(['png', 'jpg', 'jpeg', 'gif', 'webp', 'bmp', 'svg'])
const MAX_FILE_BYTES = 50 * 1024 * 1024
const MAX_TEXT_BYTES = 2 * 1024 * 1024
const previews = new Map()

protocol.registerSchemesAsPrivileged([
  { scheme: 'ent-file', privileges: { standard: true, secure: true, supportFetchAPI: true, stream: true, bypassCSP: false } },
])

function safeName(value) {
  const cleaned = String(value || 'file').replace(/[<>:"/\\|?*]/g, '_').replace(/[\x00-\x1f]/g, '').trim()
  return (cleaned || 'file').slice(0, 140)
}

function extension(name) {
  return path.extname(name).slice(1).toLowerCase()
}

function registerFileController() {
  protocol.registerFileProtocol('ent-file', (request, callback) => {
    const id = new URL(request.url).hostname
    const record = previews.get(id)
    if (!record) {
      callback({ error: -6 })
      return
    }
    callback(record.path)
  })

  ipcMain.handle('files:open', async (_event, payload) => {
    const config = getServerConfig()
    const name = safeName(payload?.name)
    const url = new URL(String(payload?.url || ''), config.apiBase)
    const allowedPath = url.pathname.includes('/chat/files/') || url.pathname.includes('/attachments/file/') || url.pathname.includes('/agent/artifacts/') || url.pathname.includes('/mail/attachments/') || (url.pathname.includes('/kb/documents/') && url.pathname.endsWith('/file'))
    if (!['http:', 'https:'].includes(url.protocol) || url.origin !== config.fileOrigin || !allowedPath) {
      throw new Error('只允许打开当前企业服务器中的授权文档')
    }
    const response = await net.fetch(url, { redirect: 'error', headers: { 'User-Agent': 'Ent-Harness-Desktop/0.2' } })
    if (!response.ok) throw new Error(`文件读取失败（HTTP ${response.status}）`)
    const length = Number(response.headers.get('content-length') || 0)
    if (length > MAX_FILE_BYTES) throw new Error('文件超过 50MB 客户端预览限制')
    const ext = extension(name)
    const isText = TEXT_EXTENSIONS.has(ext)
    if (isText && payload?.mode !== 'external') {
      const text = await response.text()
      if (Buffer.byteLength(text, 'utf8') > MAX_TEXT_BYTES) throw new Error('文本文件超过 2MB 预览限制，请选择外部程序打开')
      if (ext === 'html' || ext === 'htm') return { kind: 'html', name, content: text, mime: 'text/html' }
      return { kind: 'text', name, content: text, mime: response.headers.get('content-type') || 'text/plain' }
    }

    const buffer = Buffer.from(await response.arrayBuffer())
    if (buffer.length > MAX_FILE_BYTES) throw new Error('文件超过 50MB 客户端预览限制')
    const directory = path.join(app.getPath('temp'), 'ent-files', crypto.randomUUID())
    await fs.mkdir(directory, { recursive: true })
    const filePath = path.join(directory, name)
    await fs.writeFile(filePath, buffer, { flag: 'wx' })
    if (payload?.mode === 'external' || (!isText && ext !== 'pdf' && !IMAGE_EXTENSIONS.has(ext))) {
      const error = await shell.openPath(filePath)
      if (error) throw new Error(error)
      return { kind: 'external', name }
    }
    const id = crypto.randomUUID()
    previews.set(id, { path: filePath, createdAt: Date.now() })
    return { kind: ext === 'pdf' ? 'pdf' : 'image', name, url: `ent-file://${id}/${encodeURIComponent(name)}` }
  })
  ipcMain.handle('files:save-artifact', async (_event, payload) => {
    const config = getServerConfig()
    const name = safeName(payload?.name)
    const url = new URL(String(payload?.url || ''), config.apiBase)
    if (!['http:', 'https:'].includes(url.protocol) || url.origin !== config.fileOrigin || !url.pathname.includes('/agent/artifacts/')) {
      throw new Error('只允许保存当前企业服务器中的授权成果文件')
    }
    const response = await net.fetch(url, { redirect: 'error', headers: { 'User-Agent': 'WorkSpace-Desktop/0.5' } })
    if (!response.ok) throw new Error(`成果读取失败（HTTP ${response.status}）`)
    const buffer = Buffer.from(await response.arrayBuffer())
    if (buffer.length > MAX_FILE_BYTES) throw new Error('成果文件超过 50MB 客户端限制')
    const directory = getArtifactDirectory()
    await fs.mkdir(directory, { recursive: true })
    const ext = path.extname(name), stem = path.basename(name, ext)
    let filePath = path.join(directory, name)
    for (let index = 2; index < 1000; index += 1) {
      try { await fs.access(filePath); filePath = path.join(directory, `${stem}-${index}${ext}`) } catch { break }
    }
    await fs.writeFile(filePath, buffer, { flag: 'wx' })
    const mode = payload?.mode || 'save'
    if (mode === 'external') {
      const error = await shell.openPath(filePath)
      if (error) throw new Error(error)
    } else if (mode === 'folder') shell.showItemInFolder(filePath)
    return { path: filePath, directory, name: path.basename(filePath) }
  })

  ipcMain.handle('files:open-artifact-directory', async () => {
    const directory = getArtifactDirectory()
    await fs.mkdir(directory, { recursive: true })
    const error = await shell.openPath(directory)
    if (error) throw new Error(error)
    return { directory }
  })
}

module.exports = { registerFileController }
