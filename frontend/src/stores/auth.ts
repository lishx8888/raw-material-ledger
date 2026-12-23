import { defineStore } from 'pinia'
import { fetchCurrentUser, loginRequest } from '../api/auth'
import { TOKEN_STORAGE_KEY } from '../api/http'
import type { AuthenticatedUser, Permission, Role } from '../types/api'

let restoreTask: Promise<void> | null = null

export const useAuthStore = defineStore('auth', {
  state: () => ({
    token: localStorage.getItem(TOKEN_STORAGE_KEY) || '',
    user: null as AuthenticatedUser | null,
    initialized: false,
  }),
  getters: {
    isAuthenticated: (state) => Boolean(state.token && state.user),
  },
  actions: {
    async login(username: string, password: string): Promise<void> {
      this.clearSession()
      const token = await loginRequest(username.trim(), password)
      this.token = token.access_token
      localStorage.setItem(TOKEN_STORAGE_KEY, this.token)
      try {
        this.user = await fetchCurrentUser()
        this.initialized = true
      } catch (error) {
        this.clearSession()
        this.initialized = true
        throw error
      }
    },
    async restore(): Promise<void> {
      if (this.initialized) return
      if (restoreTask) return restoreTask
      restoreTask = (async () => {
        if (!this.token) {
          this.initialized = true
          return
        }
        try {
          this.user = await fetchCurrentUser()
        } catch {
          this.clearSession()
        } finally {
          this.initialized = true
          restoreTask = null
        }
      })()
      return restoreTask
    },
    hasRole(roles: Role[]): boolean {
      return this.user !== null && roles.includes(this.user.role)
    },
    hasPermission(permission: Permission): boolean {
      return this.user !== null && (this.user.permissions || []).includes(permission)
    },
    hasAnyPermission(permissions: Permission[]): boolean {
      return this.user !== null && permissions.some((item) => (this.user?.permissions || []).includes(item))
    },
    clearSession(): void {
      this.token = ''
      this.user = null
      localStorage.removeItem(TOKEN_STORAGE_KEY)
    },
    logout(): void {
      this.clearSession()
      this.initialized = true
    },
  },
})
