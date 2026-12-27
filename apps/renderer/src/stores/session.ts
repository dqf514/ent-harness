import { defineStore } from 'pinia'

import { api, ApiError, getToken, setToken, type Actor, type LoginOptions, type LoginResult, type PlatformMeta } from '../api/client'
import { setTimeZone } from '../utils/datetime'

interface SessionState {
  token: string | null
  actor: Actor | null
  meta: PlatformMeta | null
  restoring: boolean
}

export const useSessionStore = defineStore('session', {
  state: (): SessionState => ({
    token: getToken(),
    actor: null,
    meta: null,
    restoring: false,
  }),
  getters: {
    isAuthenticated: (state): boolean => Boolean(state.token && state.actor),
    displayName: (state): string => state.actor?.display_name || state.actor?.username || '',
    initials: (state): string => {
      const name = state.actor?.display_name || state.actor?.username || 'W'
      return name.trim().slice(0, 1).toUpperCase()
    },
  },
  actions: {
    async login(username: string, password: string, options: LoginOptions = {}): Promise<void> {
      const result = await api<LoginResult>('/auth/login', {
        method: 'POST',
        body: JSON.stringify({ username, password, ...options }),
      })
      await this.establish(result, Boolean(options.remember_me))
    },
    async establish(result: LoginResult, persistent = true): Promise<void> {
      setToken(result.access_token, persistent)
      this.token = result.access_token
      this.actor = result.actor
      await this.loadMeta()
    },
    async loadMeta(): Promise<void> {
      this.meta = await api<PlatformMeta>('/platform/meta')
      this.actor = this.meta.actor
      if (this.meta.setup?.company.timezone) setTimeZone(this.meta.setup.company.timezone)
    },
    async restore(): Promise<void> {
      if (!getToken()) return
      this.restoring = true
      try {
        await this.loadMeta()
        this.token = getToken()
      } catch (exc) {
        if (exc instanceof ApiError && exc.status === 401) setToken(null)
        this.token = getToken()
        this.actor = null
        this.meta = null
      } finally {
        this.restoring = false
      }
    },
    logout(): void {
      setToken(null)
      this.token = null
      this.actor = null
      this.meta = null
    },
  },
})
