const DEFAULT_API_BASE = process.env.ENT_API_BASE || 'http://127.0.0.1:8000/api/v1'
let apiBase = DEFAULT_API_BASE

function normalizeApiBase(value) {
  const url = new URL(value || DEFAULT_API_BASE)
  if (!['http:', 'https:'].includes(url.protocol) || url.search || url.hash) {
    throw new Error('企业服务器地址无效')
  }
  const pathname = url.pathname.replace(/\/+$/, '')
  url.pathname = pathname.endsWith('/api/v1') ? pathname : `${pathname}/api/v1`
  return url.toString().replace(/\/+$/, '')
}

function configureServer(value) {
  apiBase = normalizeApiBase(value)
  return {
    apiBase,
    updateFeed: `${apiBase}/public/client-updates`,
    fileOrigin: new URL(apiBase).origin,
  }
}

function getServerConfig() {
  return configureServer(apiBase)
}

module.exports = { configureServer, getServerConfig }
