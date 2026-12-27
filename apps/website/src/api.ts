const API_BASE = (import.meta.env.VITE_API_BASE as string | undefined) || '/api/v1'
const TOKEN_KEY = 'ent.token'

export interface Actor {
  user_id: string
  username: string
  display_name: string
  is_system_admin: boolean
  must_change_password: boolean
}

export interface AuthResult {
  access_token: string
  remember_me?: boolean
  actor: Actor
}

export interface DownloadItem {
  platform: string
  arch: string
  version: string
  filename: string
  size: number
  sha256: string
  url: string
}

export interface SiteInfo {
  product: string
  company_name: string
  registration_available: boolean
  workspace_url: string
  client_protocol: string
  downloads: DownloadItem[]
}

export class ApiError extends Error {
  constructor(message: string, public status: number, public code: string) {
    super(message)
  }
}

export function getToken(): string | null {
  return localStorage.getItem(TOKEN_KEY) || sessionStorage.getItem(TOKEN_KEY)
}

export function setToken(value: string | null, persistent = true): void {
  localStorage.removeItem(TOKEN_KEY)
  sessionStorage.removeItem(TOKEN_KEY)
  if (value) (persistent ? localStorage : sessionStorage).setItem(TOKEN_KEY, value)
}

export async function api<T>(path: string, options: RequestInit = {}): Promise<T> {
  const headers = new Headers(options.headers)
  if (!headers.has('Content-Type')) headers.set('Content-Type', 'application/json')
  const token = getToken()
  if (token) headers.set('Authorization', `Bearer ${token}`)
  let response: Response
  try {
    response = await fetch(`${API_BASE}${path}`, { ...options, headers })
  } catch {
    throw new ApiError('暂时无法连接服务，请稍后重试', 0, 'network_error')
  }
  const data = await response.json().catch(() => ({}))
  if (!response.ok) throw new ApiError(data.message || `请求失败（${response.status}）`, response.status, data.code || 'error')
  return data as T
}
