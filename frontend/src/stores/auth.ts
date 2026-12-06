import { defineStore } from 'pinia'
import { computed, ref } from 'vue'

import { authApi, isUnauthorized } from '@/services/api'
import { useTasksStore } from '@/stores/tasks'
import type { UserRead } from '@/types/api'

// localStorage is readable by any script on the page, so an XSS bug could steal the token.
// httpOnly cookies are the production upgrade (Phase 18).
const TOKEN_KEY = 'task_alarm.access_token'

export const useAuthStore = defineStore('auth', () => {
  const token = ref<string | null>(localStorage.getItem(TOKEN_KEY))
  const user = ref<UserRead | null>(null)

  const isAuthenticated = computed(() => token.value !== null && user.value !== null)

  function setToken(value: string | null) {
    token.value = value
    if (value) localStorage.setItem(TOKEN_KEY, value)
    else localStorage.removeItem(TOKEN_KEY)
  }

  async function fetchMe() {
    user.value = await authApi.me()
  }

  async function login(email: string, password: string) {
    const { access_token } = await authApi.login({ email, password })
    setToken(access_token)
    try {
      await fetchMe()
    } catch (err) {
      logout()
      throw err
    }
  }

  async function register(email: string, password: string) {
    await authApi.register({ email, password })
    await login(email, password)
  }

  function logout() {
    setToken(null)
    user.value = null
    useTasksStore().reset()
    // Phase 14: disconnect the WebSocket here.
  }

  let restoring: Promise<void> | null = null

  /** Loads the user for a stored token. The router guard awaits this before every navigation. */
  function restoreSession(): Promise<void> {
    if (!token.value || user.value) return Promise.resolve()
    restoring ??= fetchMe()
      .catch((err: unknown) => {
        // Only a rejected token is discarded; on a network error the next navigation retries.
        if (isUnauthorized(err)) logout()
      })
      .finally(() => {
        restoring = null
      })
    return restoring
  }

  return { token, user, isAuthenticated, fetchMe, login, register, logout, restoreSession }
})