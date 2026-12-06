import axios from 'axios'

import type {
  AlarmCreate,
  AlarmRead,
  AlarmUpdate,
  ApiError,
  HealthResponse,
  ListTasksParams,
  LoginRequest,
  MissedAlarm,
  RegisterRequest,
  TaskCreate,
  TaskRead,
  TaskUpdate,
  TokenResponse,
  UserRead,
  Uuid,
} from '@/types/api'

// Relative base URL: Vite's dev proxy (and nginx in Phase 16) forwards /api to FastAPI,
// so the browser only ever talks to its own origin and CORS never comes into play.
export const api = axios.create({ baseURL: '/api', timeout: 10_000 })
interface AuthHooks {
  getToken: () => string | null
  onUnauthorized: () => void
}

// Filled in by main.ts. api.ts must not import the auth store or the router: both import api.ts.
let authHooks: AuthHooks = { getToken: () => null, onUnauthorized: () => {} }

export function configureAuth(hooks: AuthHooks): void {
  authHooks = hooks
}

// A 401 from these means "wrong credentials", not "session expired".
const NO_LOGOUT_ON_401 = ['/auth/login', '/auth/register']

api.interceptors.request.use((config) => {
  const token = authHooks.getToken()
  if (token) config.headers.Authorization = `Bearer ${token}`
  return config
})

api.interceptors.response.use(
  (response) => response,
  (error: unknown) => {
    if (
      axios.isAxiosError(error) &&
      error.response?.status === 401 &&
      !NO_LOGOUT_ON_401.includes(error.config?.url ?? '')
    ) {
      authHooks.onUnauthorized()
    }
    return Promise.reject(error)
  },
)

/** Turns any thrown value into one line a user can read. */
export function errorMessage(err: unknown): string {
  if (axios.isAxiosError<ApiError>(err)) {
    if (!err.response) return 'Cannot reach the server. Is the backend running?'
    const body = err.response.data
    if (body?.errors?.length) return body.errors.map((e) => e.msg).join('; ')
    if (body?.detail) return body.detail
    return `Request failed (HTTP ${err.response.status})`
  }
  return err instanceof Error ? err.message : 'Unexpected error'
}

export function isUnauthorized(err: unknown): boolean {
  return axios.isAxiosError(err) && err.response?.status === 401
}

export const healthApi = {
  check: () => api.get<HealthResponse>('/health').then((r) => r.data),
}

export const authApi = {
  register: (body: RegisterRequest) =>
    api.post<UserRead>('/auth/register', body).then((r) => r.data),
  login: (body: LoginRequest) => api.post<TokenResponse>('/auth/login', body).then((r) => r.data),
  me: () => api.get<UserRead>('/auth/me').then((r) => r.data),
}

export const tasksApi = {
  /** Returns the page plus the X-Total-Count header (total before limit/offset). */
  list: async (params: ListTasksParams = {}) => {
    const r = await api.get<TaskRead[]>('/tasks', { params })
    return { items: r.data, total: Number(r.headers['x-total-count'] ?? r.data.length) }
  },
  get: (id: Uuid) => api.get<TaskRead>(`/tasks/${id}`).then((r) => r.data),
  create: (body: TaskCreate) => api.post<TaskRead>('/tasks', body).then((r) => r.data),
  update: (id: Uuid, body: TaskUpdate) =>
    api.put<TaskRead>(`/tasks/${id}`, body).then((r) => r.data),
  complete: (id: Uuid) => api.patch<TaskRead>(`/tasks/${id}/complete`).then((r) => r.data),
  remove: (id: Uuid) => api.delete<void>(`/tasks/${id}`).then(() => undefined),
}

export const alarmsApi = {
  list: (taskId: Uuid) => api.get<AlarmRead[]>(`/tasks/${taskId}/alarms`).then((r) => r.data),
  create: (taskId: Uuid, body: AlarmCreate) =>
    api.post<AlarmRead>(`/tasks/${taskId}/alarms`, body).then((r) => r.data),
  update: (alarmId: Uuid, body: AlarmUpdate) =>
    api.put<AlarmRead>(`/alarms/${alarmId}`, body).then((r) => r.data),
  remove: (alarmId: Uuid) => api.delete<void>(`/alarms/${alarmId}`).then(() => undefined),
  missed: () => api.get<MissedAlarm[]>('/alarms/missed').then((r) => r.data),
  ack: (alarmId: Uuid) => api.post<AlarmRead>(`/alarms/${alarmId}/ack`).then((r) => r.data),
}