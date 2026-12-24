export interface Actor {
  user_id: string
  username: string
  display_name: string
  is_system_admin: boolean
  company_ids: string[]
  department_ids: string[]
  role_codes: string[]
  permissions: Record<string, string>
  must_change_password: boolean
}

export interface LoginResult {
  access_token: string
  token_type: string
  remember_me?: boolean
  actor: Actor
}

export interface LoginOptions {
  login_mode?: 'username' | 'email'
  captcha_id?: string
  captcha_answer?: string
  remember_me?: boolean
}

export interface ModuleManifest {
  name: string
  title: string
  description: string
  icon: string
  order: number
  menus: unknown[]
}

export interface PermissionManifest {
  key: string
  title: string
  domain: string
  description: string
}

export interface ToolManifest {
  name: string
  title: string
  description: string
  permission: string
  approval: string
  risk: string
  parameters: Record<string, unknown>
}

export interface SetupStatus {
  setup_completed: boolean
  is_admin: boolean
  steps: { company: boolean; smtp: boolean; organization: boolean; finance: boolean }
  company: { id: string | null; name: string; code: string; app_name: string; public_base_url: string }
  smtp_configured: boolean
  department_count: number
  user_count: number
  account_set: { id: string; name: string; code: string; currency: string; voucher_prefix: string } | null
}

export interface PlatformMeta {
  app: { name: string; env: string }
  modules: ModuleManifest[]
  permissions: PermissionManifest[]
  tools: ToolManifest[]
  actor: Actor
  setup?: SetupStatus
}

export const API_BASE = (import.meta.env.VITE_API_BASE as string | undefined) ?? '/api/v1'
const TOKEN_KEY = 'ent.token'

export class ApiError extends Error {
  code: string
  status: number

  constructor(message: string, code: string, status: number) {
    super(message)
    this.code = code
    this.status = status
  }
}

let token: string | null = localStorage.getItem(TOKEN_KEY) || sessionStorage.getItem(TOKEN_KEY)

export function setToken(value: string | null, persistent = true): void {
  token = value
  localStorage.removeItem(TOKEN_KEY)
  sessionStorage.removeItem(TOKEN_KEY)
  if (value) {
    if (persistent) localStorage.setItem(TOKEN_KEY, value)
    else sessionStorage.setItem(TOKEN_KEY, value)
  }
}

export function getToken(): string | null {
  return token
}

export async function api<T>(path: string, options: RequestInit = {}): Promise<T> {
  const headers = new Headers(options.headers)
  if (!headers.has('Content-Type')) headers.set('Content-Type', 'application/json')
  if (token) headers.set('Authorization', `Bearer ${token}`)

  let response: Response
  try {
    response = await fetch(`${API_BASE}${path}`, { ...options, headers })
  } catch {
    throw new ApiError('无法连接到服务，请检查后端是否启动', 'network_error', 0)
  }

  const data = await response.json().catch(() => ({}))
  if (!response.ok) {
    throw new ApiError(data.message || `请求失败（${response.status}）`, data.code || 'error', response.status)
  }
  return data as T
}
