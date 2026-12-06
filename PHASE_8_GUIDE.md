# Phase 8 — Pinia + Router + Axios (implementation guide)

Everything needed to build Phase 8 yourself. Derived from `plan.md` lines 623–656, adapted to the
Phase 7 code in this repo (`services/api.ts`, `DashboardView.vue`, the six components).

**Goal:** real auth state that survives a refresh, Axios interceptors, route guards, task and alarm
CRUD from the dashboard through a Pinia store, and logout.

**Prerequisites:** Phase 7 committed and green. Postgres up, `alembic current` =
`d9a1c4ea1a97 (head)`, backend running on `:8000`. Every frontend command runs from
`c:\task-tracker-backend\frontend`.

---

## 0. Starting state and what changes

The backend is **not touched** in this phase.

| Path (under `frontend/src/`) | Action |
|---|---|
| `stores/auth.ts` | **create**: token (persisted), user, `register` / `login` / `logout` / `fetchMe` / `restoreSession` |
| `stores/tasks.ts` | **create**: tasks, missed alarms, every CRUD action, `applyAlarmTriggered` |
| `services/api.ts` | **modify**: delete `setAccessToken`; add `configureAuth` + two interceptors |
| `router/index.ts` | **replace**: route `meta` + `beforeEach` guard |
| `main.ts` | **replace**: connect the auth store to the interceptors |
| `App.vue` | **modify**: `<script>` + `<template>` only (signed-in nav, Log out). `<style>` unchanged |
| `views/LoginView.vue` | **replace**: uses the auth store, honours `?redirect=` |
| `views/RegisterView.vue` | **replace**: register, then sign in automatically |
| `views/DashboardView.vue` | **replace**: reads from the tasks store; no more "not signed in" banner |
| `components/*.vue`, `types/api.ts`, `utils/datetime.ts` | **no change** |

### How the pieces fit

```text
main.ts ── configureAuth({ getToken, onUnauthorized }) ──► services/api.ts
   │                                                         ├─ request:  Authorization: Bearer <token>
   │                                                         └─ response: 401 → onUnauthorized()
   │                                                              (except /auth/login, /auth/register)
   ├─ stores/auth.ts   token ⇄ localStorage, user from GET /auth/me
   │      └─ logout() also clears stores/tasks.ts
   ├─ router/index.ts  beforeEach: await restoreSession() → requiresAuth / guestOnly redirects
   └─ views ──► stores/tasks.ts ──► tasksApi / alarmsApi   (components unchanged)
```

`api.ts` never imports the router or a store. `main.ts` wires them together, so there is no
circular import.

### Deviations from `plan.md`

- **Interceptors get the token and the logout handler from `configureAuth`.** `api.ts` doesn't import
  the store or router directly, because `auth.ts` imports `api.ts` and that would be a cycle.
- **The 401 interceptor skips `/auth/login` and `/auth/register`.** A wrong password must show
  "Invalid email or password", not log you out.
- **Register signs you in automatically** (the plan's expected output: "Register → auto-login →
  dashboard"). The Phase 7 `?registered=1` banner goes away.
- **The login page honours `?redirect=`.** If you open `/dashboard` while signed out, you come back
  to it after signing in. Only paths that start with a single `/` are accepted.
- **A network error during session restore keeps the token.** Only a 401 clears it. A backend that
  is briefly down sends you to `/login` without throwing away a still-valid session.
- **Status changes resync missed alarms.** `GET /alarms/missed` only lists alarms on *pending* tasks,
  so completing a task removes its entries locally, and reopening one re-fetches them.

---

## 1. Packages, `requirements.txt`, `.env`, Alembic

- **npm:** nothing to install. `pinia`, `vue-router` and `axios` are already in `package.json`.
- **Python / `requirements.txt`:** no change.
- **Alembic:** none. `python -m alembic current` stays `d9a1c4ea1a97 (head)`.
- **`backend/.env` / `.env.example`:** no change. `ACCESS_TOKEN_EXPIRE_MINUTES=60` stays. You set it
  to `1` temporarily in test 9.6 only.
- **`frontend/.env.example`:** no change (`API_PROXY_TARGET` only). No `VITE_*` variables. The token
  is runtime state, not configuration.

Confirm the starting point:

```powershell
cd c:\task-tracker-backend\frontend
npm ls pinia vue-router axios      # all three listed, no "missing"
npm run type-check                 # Phase 7 baseline passes
```

---

## 2. `src/stores/auth.ts` — create

```ts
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
```

---

## 3. `src/stores/tasks.ts` — create

Every mutation updates local state from the server's response. Nothing changes before the API
confirms it, and there's no re-fetch of the whole list after each action.

```ts
import { defineStore } from 'pinia'
import { ref } from 'vue'

import { alarmsApi, tasksApi } from '@/services/api'
import type {
  AlarmCreate,
  AlarmRead,
  AlarmTriggeredEvent,
  ListTasksParams,
  MissedAlarm,
  TaskCreate,
  TaskRead,
  TaskUpdate,
  Uuid,
} from '@/types/api'

export const useTasksStore = defineStore('tasks', () => {
  const tasks = ref<TaskRead[]>([])
  const total = ref(0)
  const missedAlarms = ref<MissedAlarm[]>([])

  const findTask = (id: Uuid) => tasks.value.find((t) => t.id === id)

  function replaceTask(task: TaskRead) {
    const index = tasks.value.findIndex((t) => t.id === task.id)
    if (index !== -1) tasks.value[index] = task
  }

  function replaceAlarm(alarm: AlarmRead) {
    const task = findTask(alarm.task_id)
    if (task) task.alarms = task.alarms.map((a) => (a.id === alarm.id ? alarm : a))
  }

  function dropMissed(predicate: (m: MissedAlarm) => boolean) {
    missedAlarms.value = missedAlarms.value.filter((m) => !predicate(m))
  }

  // /alarms/missed only lists alarms on pending tasks.
  async function syncMissedAfterStatusChange(task: TaskRead) {
    if (task.status === 'completed') dropMissed((m) => m.task_id === task.id)
    else await fetchMissed()
  }

  async function fetchTasks(params: ListTasksParams = { limit: 100 }) {
    const page = await tasksApi.list(params)
    tasks.value = page.items
    total.value = page.total
  }

  async function fetchMissed() {
    missedAlarms.value = await alarmsApi.missed()
  }

  async function createTask(body: TaskCreate) {
    const task = await tasksApi.create(body)
    tasks.value.unshift(task)
    total.value++
    return task
  }

  async function updateTask(id: Uuid, body: TaskUpdate) {
    const previousStatus = findTask(id)?.status
    const task = await tasksApi.update(id, body)
    replaceTask(task)
    if (task.status !== previousStatus) await syncMissedAfterStatusChange(task)
    return task
  }

  async function completeTask(id: Uuid) {
    const task = await tasksApi.complete(id)
    replaceTask(task)
    await syncMissedAfterStatusChange(task)
    return task
  }

  async function deleteTask(id: Uuid) {
    await tasksApi.remove(id)
    tasks.value = tasks.value.filter((t) => t.id !== id)
    total.value = Math.max(0, total.value - 1)
    dropMissed((m) => m.task_id === id)
  }

  async function createAlarm(taskId: Uuid, body: AlarmCreate) {
    const alarm = await alarmsApi.create(taskId, body)
    findTask(taskId)?.alarms.push(alarm)
    return alarm
  }

  async function deleteAlarm(alarmId: Uuid) {
    await alarmsApi.remove(alarmId)
    const task = tasks.value.find((t) => t.alarms.some((a) => a.id === alarmId))
    if (task) task.alarms = task.alarms.filter((a) => a.id !== alarmId)
    dropMissed((m) => m.alarm_id === alarmId)
  }

  async function ackAlarm(alarmId: Uuid) {
    const alarm = await alarmsApi.ack(alarmId)
    replaceAlarm(alarm)
    dropMissed((m) => m.alarm_id === alarmId)
    return alarm
  }

  /** Phase 14 calls this for each `alarm_triggered` WebSocket event. */
  function applyAlarmTriggered(event: AlarmTriggeredEvent) {
    const task = findTask(event.task_id)
    if (task) {
      task.alarms = task.alarms.map((a) =>
        a.id === event.alarm_id ? { ...a, is_triggered: true, triggered_at: event.triggered_at } : a,
      )
    }
    if (!missedAlarms.value.some((m) => m.alarm_id === event.alarm_id)) {
      missedAlarms.value.unshift({
        alarm_id: event.alarm_id,
        task_id: event.task_id,
        title: event.title,
        trigger_at: event.trigger_at,
        triggered_at: event.triggered_at,
      })
    }
  }

  function reset() {
    tasks.value = []
    total.value = 0
    missedAlarms.value = []
  }

  return {
    tasks,
    total,
    missedAlarms,
    fetchTasks,
    fetchMissed,
    createTask,
    updateTask,
    completeTask,
    deleteTask,
    createAlarm,
    deleteAlarm,
    ackAlarm,
    applyAlarmTriggered,
    reset,
  }
})
```

---

## 4. `src/services/api.ts` — modify

Two edits. Everything from `errorMessage` down (`isUnauthorized`, `healthApi`, `authApi`,
`tasksApi`, `alarmsApi`) stays exactly as it is.

**4a.** Delete the whole Phase 7 block:

```ts
// Phase 7 only: keeps the token in memory so the dashboard works after logging in
// (lost on page refresh). Phase 8 replaces this with the auth store + interceptors.
export function setAccessToken(token: string | null): void {
  ...
}
```

**4b.** Directly below the `export const api = axios.create(...)` line, add:

```ts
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
```

The interceptor re-throws the error, so the view that made the call still sees it.

---

## 5. `src/router/index.ts` — replace

```ts
import { createRouter, createWebHistory } from 'vue-router'

import { useAuthStore } from '@/stores/auth'

declare module 'vue-router' {
  interface RouteMeta {
    requiresAuth?: boolean
    /** Signed-in users are sent to the dashboard instead. */
    guestOnly?: boolean
  }
}

const router = createRouter({
  history: createWebHistory(import.meta.env.BASE_URL),
  routes: [
    { path: '/', redirect: '/dashboard' },
    {
      path: '/login',
      name: 'login',
      component: () => import('@/views/LoginView.vue'),
      meta: { guestOnly: true },
    },
    {
      path: '/register',
      name: 'register',
      component: () => import('@/views/RegisterView.vue'),
      meta: { guestOnly: true },
    },
    {
      path: '/dashboard',
      name: 'dashboard',
      component: () => import('@/views/DashboardView.vue'),
      meta: { requiresAuth: true },
    },
    { path: '/:pathMatch(.*)*', redirect: '/dashboard' },
  ],
})

router.beforeEach(async (to) => {
  const auth = useAuthStore()
  // Awaited, or a refresh on /dashboard redirects to /login before the stored token is checked.
  await auth.restoreSession()

  if (to.meta.requiresAuth && !auth.isAuthenticated) {
    return { name: 'login', query: { redirect: to.fullPath } }
  }
  if (to.meta.guestOnly && auth.isAuthenticated) {
    return { name: 'dashboard' }
  }
  return true
})

export default router
```

---

## 6. `src/main.ts` — replace

```ts
import { createApp } from 'vue'
import { createPinia } from 'pinia'

import App from './App.vue'
import router from './router'
import { configureAuth } from './services/api'
import { useAuthStore } from './stores/auth'

const app = createApp(App)
const pinia = createPinia()
app.use(pinia)

const auth = useAuthStore(pinia)
configureAuth({
  getToken: () => auth.token,
  onUnauthorized: () => {
    auth.logout()
    const current = router.currentRoute.value
    // During the first navigation the guard performs the redirect itself.
    if (current.meta.requiresAuth) {
      void router.push({ name: 'login', query: { redirect: current.fullPath } })
    }
  },
})

// Pinia must be installed first: the guard uses the auth store on the very first navigation.
app.use(router)

app.mount('#app')
```

---

## 7. `src/App.vue` — replace `<script>` and `<template>`

Keep the existing `<style>` block exactly as it is.

```vue
<script setup lang="ts">
import { storeToRefs } from 'pinia'
import { RouterLink, RouterView, useRouter } from 'vue-router'

import { useAuthStore } from '@/stores/auth'

const auth = useAuthStore()
const { user, isAuthenticated } = storeToRefs(auth)
const router = useRouter()

async function onLogout() {
  auth.logout()
  await router.push({ name: 'login' })
}
</script>

<template>
  <header class="topbar">
    <strong>Task &amp; Alarm</strong>
    <nav class="inline">
      <template v-if="isAuthenticated">
        <RouterLink to="/dashboard">Dashboard</RouterLink>
        <span>{{ user?.email }}</span>
        <button @click="onLogout">Log out</button>
      </template>
      <template v-else>
        <RouterLink to="/login">Sign in</RouterLink>
        <RouterLink to="/register">Register</RouterLink>
      </template>
    </nav>
  </header>
  <div class="container">
    <RouterView />
  </div>
</template>
```

---

## 8. Views

### 8a. `src/views/LoginView.vue` — replace

```vue
<script setup lang="ts">
import { ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import { errorMessage } from '@/services/api'
import { useAuthStore } from '@/stores/auth'

const route = useRoute()
const router = useRouter()
const auth = useAuthStore()

const email = ref('')
const password = ref('')
const error = ref('')
const busy = ref(false)

// Only in-app paths: "//evil.example" would be treated as another origin.
function redirectTarget(): string {
  const target = route.query.redirect
  return typeof target === 'string' && target.startsWith('/') && !target.startsWith('//')
    ? target
    : '/dashboard'
}

async function onSubmit() {
  busy.value = true
  error.value = ''
  try {
    await auth.login(email.value, password.value)
    await router.push(redirectTarget())
  } catch (err) {
    error.value = errorMessage(err)
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <main class="narrow">
    <form class="card stack" @submit.prevent="onSubmit">
      <h1>Sign in</h1>
      <p v-if="error" class="banner error" role="alert">{{ error }}</p>
      <label>
        Email
        <input v-model="email" type="email" required autocomplete="email" />
      </label>
      <label>
        Password
        <input v-model="password" type="password" required autocomplete="current-password" />
      </label>
      <button type="submit" :disabled="busy">{{ busy ? 'Signing in…' : 'Sign in' }}</button>
      <p class="muted">No account? <RouterLink to="/register">Register</RouterLink></p>
    </form>
  </main>
</template>
```

### 8b. `src/views/RegisterView.vue` — replace

```vue
<script setup lang="ts">
import { ref } from 'vue'
import { useRouter } from 'vue-router'

import { errorMessage } from '@/services/api'
import { useAuthStore } from '@/stores/auth'

const router = useRouter()
const auth = useAuthStore()

const email = ref('')
const password = ref('')
const error = ref('')
const busy = ref(false)

async function onSubmit() {
  busy.value = true
  error.value = ''
  try {
    await auth.register(email.value, password.value)
    await router.push({ name: 'dashboard' })
  } catch (err) {
    error.value = errorMessage(err)
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <main class="narrow">
    <form class="card stack" @submit.prevent="onSubmit">
      <h1>Create an account</h1>
      <p v-if="error" class="banner error" role="alert">{{ error }}</p>
      <label>
        Email
        <input v-model="email" type="email" required autocomplete="email" />
      </label>
      <label>
        Password (8–64 characters)
        <input
          v-model="password"
          type="password"
          required
          minlength="8"
          maxlength="64"
          autocomplete="new-password"
        />
      </label>
      <button type="submit" :disabled="busy">{{ busy ? 'Creating…' : 'Register' }}</button>
      <p class="muted">Already registered? <RouterLink to="/login">Sign in</RouterLink></p>
    </form>
  </main>
</template>
```

### 8c. `src/views/DashboardView.vue` — replace

The component props and events are unchanged. Only the data source moves to the store.

```vue
<script setup lang="ts">
import { storeToRefs } from 'pinia'
import { onMounted, ref } from 'vue'

import MissedAlarmsBanner from '@/components/MissedAlarmsBanner.vue'
import SoundUnlockBanner from '@/components/SoundUnlockBanner.vue'
import TaskForm from '@/components/TaskForm.vue'
import TaskList from '@/components/TaskList.vue'
import { errorMessage } from '@/services/api'
import { useTasksStore } from '@/stores/tasks'
import type { AlarmCreate, TaskCreate, Uuid } from '@/types/api'

const store = useTasksStore()
const { tasks, total, missedAlarms } = storeToRefs(store)

const error = ref('')
const busy = ref(false)
// Bumped after a successful create; re-mounting TaskForm clears it, while a failed
// create keeps what the user typed.
const taskFormKey = ref(0)
// Phase 15 replaces this with useAlarmSound().unlock().
const soundLocked = ref(true)

async function run(action: () => Promise<unknown>, onSuccess?: () => void) {
  busy.value = true
  error.value = ''
  try {
    await action()
    onSuccess?.()
  } catch (err) {
    error.value = errorMessage(err)
  } finally {
    busy.value = false
  }
}

const load = () => run(() => Promise.all([store.fetchTasks(), store.fetchMissed()]))
const createTask = (payload: TaskCreate) =>
  run(() => store.createTask(payload), () => taskFormKey.value++)
const completeTask = (id: Uuid) => run(() => store.completeTask(id))
const reopenTask = (id: Uuid) => run(() => store.updateTask(id, { status: 'pending' }))
const renameTask = (id: Uuid, title: string) => run(() => store.updateTask(id, { title }))
const removeTask = (id: Uuid) => run(() => store.deleteTask(id))
const addAlarm = (taskId: Uuid, payload: AlarmCreate) =>
  run(() => store.createAlarm(taskId, payload))
const removeAlarm = (alarmId: Uuid) => run(() => store.deleteAlarm(alarmId))
const ackAlarm = (alarmId: Uuid) => run(() => store.ackAlarm(alarmId))

onMounted(load)
</script>

<template>
  <main class="stack">
    <SoundUnlockBanner :visible="soundLocked" @unlock="soundLocked = false" />
    <p v-if="error" class="banner error" role="alert">{{ error }}</p>
    <MissedAlarmsBanner :alarms="missedAlarms" :disabled="busy" @ack="ackAlarm" />
    <TaskForm :key="taskFormKey" :disabled="busy" @submit="createTask" />
    <h2>
      Tasks <small class="muted">({{ total }})</small>
    </h2>
    <TaskList
      :tasks="tasks"
      :disabled="busy"
      @complete="completeTask"
      @reopen="reopenTask"
      @rename="renameTask"
      @remove="removeTask"
      @add-alarm="addAlarm"
      @remove-alarm="removeAlarm"
    />
  </main>
</template>
```

Check that nothing still uses the deleted function:

```powershell
Select-String -Path src\**\*.ts, src\**\*.vue -Pattern setAccessToken    # no output
```

---

## 9. Run and verify

**Window 1, backend:**

```powershell
docker compose -f c:\task-tracker-backend\docker-compose.yml up -d
cd c:\task-tracker-backend\backend
.\.venv\Scripts\Activate.ps1
python -m alembic current          # d9a1c4ea1a97 (head)
uvicorn app.main:app --reload --port 8000
```

**Window 2, frontend:**

```powershell
cd c:\task-tracker-backend\frontend
npm run dev                        # ➜ Local: http://localhost:5173/
```

### 9.1 Type-check and lint

```powershell
npm run type-check
npm run lint
```

Both exit `0` with no error lines (`$LASTEXITCODE` → `0`).

### 9.2 Proxy still works

```powershell
curl.exe -s http://localhost:5173/api/health
curl.exe -s -w "`nHTTP %{http_code}`n" http://localhost:5173/api/tasks
```

```text
{"status":"ok","database":"ok"}
{"detail":"Not authenticated","code":"unauthorized"}
HTTP 401
```

### 9.3 Guards (signed out)

Start in a fresh state: DevTools (F12) → **Application** → **Local Storage** →
`http://localhost:5173` → delete `task_alarm.access_token` if present, then reload.

| Action | Expect |
|---|---|
| Open `/dashboard` | URL becomes `/login?redirect=/dashboard` (the slash may show as `%2F`) |
| Open `/` or `/nope` | Same: `/dashboard` → `/login?redirect=…` |
| Top bar | **Sign in**, **Register** (no Dashboard, no Log out) |
| Network tab | No `GET /api/tasks` was sent; the guard blocked the route first |

### 9.4 Register, auto sign-in, refresh, logout

| Action | Expect |
|---|---|
| `/register` → `ui8@x.com` / `password123` | Lands on `/dashboard`. Top bar shows `ui8@x.com` and **Log out** |
| Network tab | `POST /auth/register` 201 → `POST /auth/login` 200 → `GET /auth/me` 200 → `GET /tasks?limit=100` + `GET /alarms/missed` |
| Any `/api/tasks` request → **Headers** | `Authorization: Bearer eyJ…` |
| Application → Local Storage | `task_alarm.access_token` holds the JWT |
| **F5** on `/dashboard` | Stays on the dashboard, still signed in (`GET /auth/me` 200, then the data) |
| Visit `/login` while signed in | Redirected to `/dashboard` |
| **Log out** | Lands on `/login`; the storage key is gone; top bar shows Sign in / Register |
| Browser **Back** to `/dashboard` | Redirected to `/login?redirect=/dashboard` |
| `/register` with `ui8@x.com` again | Red **Email already registered**; still on `/register` |
| `/login` with a wrong password | Red **Invalid email or password**; **not** redirected, storage untouched |
| Open `/dashboard` signed out, then sign in | You come back to `/dashboard` (the `redirect` query) |

### 9.5 CRUD through the store

Signed in as `ui8@x.com`:

| Action | Expect |
|---|---|
| Add task "Store test", due tomorrow 17:30 | Card at the top; **Tasks (1)**; form clears |
| Network after the create | Only `POST /api/tasks`; **no** follow-up `GET /api/tasks` (local update) |
| **Rename** | Title updates; only `PUT /api/tasks/{id}` |
| **Add alarm** (default now + 5 min) | Blue **scheduled** row; only `POST /api/tasks/{id}/alarms` |
| **remove** on the alarm | Row disappears; only `DELETE /api/alarms/{id}` |
| **Complete**, then **Reopen** | Badge flips; reopen also sends `GET /api/alarms/missed` |
| Add a second task, then **Delete** it | Card gone; count drops; only `DELETE /api/tasks/{id}` |
| **F5** | Everything above is still there (it came from the server) |

Cross-check in Swagger (http://127.0.0.1:8000/docs): log in as `ui8@x.com`, **Authorize**, then
`GET /api/tasks`. You should see the same tasks, titles, statuses and alarms.

### 9.6 Missed alarms

Add an alarm in the UI, then fire it by hand (the worker does this from Phase 10):

```powershell
docker exec task_tracker_db psql -U postgres -d task_tracker -c "UPDATE alarms SET is_triggered = true, triggered_at = now() FROM tasks, users WHERE alarms.task_id = tasks.id AND tasks.user_id = users.id AND users.email = 'ui8@x.com' AND NOT alarms.is_triggered;"
```

Press **F5**. Unlike Phase 7, the session survives the refresh.

| Action | Expect |
|---|---|
| After F5 | Yellow **Missed alarms (1)**; the alarm's badge is red **fired** |
| **Dismiss** | Banner gone; badge green **acknowledged**; only `POST /api/alarms/{id}/ack` |
| Fire another alarm (repeat the SQL), F5, then **Complete** that task | Banner entry disappears without a re-fetch |
| **Reopen** it | Entry comes back (from `GET /api/alarms/missed`) |

### 9.7 Expired and invalid tokens

**Bad token on boot.** In the DevTools Console:

```js
localStorage.setItem('task_alarm.access_token', 'garbage')
```

Press F5. You land on `/login?redirect=/dashboard`, and the key is removed.

**Expiry mid-session:**

1. In `backend/.env`, set `ACCESS_TOKEN_EXPIRE_MINUTES=1`. Restart uvicorn (`Ctrl+C`, then run it
   again; `--reload` doesn't watch `.env`).
2. Sign in and wait a little over a minute.
3. Click **Complete** on any task.
4. Expect `PATCH` → 401, then redirect to `/login?redirect=/dashboard` with the storage key cleared.
5. Set `ACCESS_TOKEN_EXPIRE_MINUTES=60` again and restart uvicorn.

**Backend down on boot:** stop uvicorn and press F5 on `/dashboard`. You land on `/login`, but
`task_alarm.access_token` is **still** in storage. Start uvicorn again and open `/dashboard`. You're
signed in without typing the password.

### 9.8 User isolation

**Log out**, register `ui8b@x.com`, and check the dashboard. It shows **Tasks (0)** and none of the
first user's data, even for a moment (the tasks store was reset on logout).

### 9.9 Backend untouched

```powershell
cd c:\task-tracker-backend
git status --short backend      # no output (.env is git-ignored)
cd backend; python -m alembic check; cd ..
```

`alembic check` → `No new upgrade operations detected.`

### 9.10 Clean up

```powershell
docker exec task_tracker_db psql -U postgres -d task_tracker -c "DELETE FROM users WHERE email LIKE '%@x.com';"
```

---

## 10. Commit

```powershell
cd c:\task-tracker-backend
git add frontend PHASE_8_GUIDE.md
git status --short     # 2 new stores + 6 modified files under frontend/src; no node_modules/dist
git commit -m "feat(phase8): Pinia auth + tasks stores, axios interceptors, route guards, logout"
```

---

## 11. Common errors

| Symptom | Cause / fix |
|---|---|
| Refresh on `/dashboard` always goes to `/login` | Guard doesn't `await auth.restoreSession()`, or `isAuthenticated` is checked before it resolves. |
| Infinite redirect / "Maximum call stack" | A guard redirects to a route that redirects back. `/login` must be `guestOnly`, never `requiresAuth`. |
| Wrong password logs you out or reloads the page | `/auth/login` missing from `NO_LOGOUT_ON_401`. |
| `getActivePinia()` was called but there was no active Pinia | A store was used before `app.use(pinia)`. Install Pinia before the router in `main.ts`. |
| Requests have no `Authorization` header | `configureAuth` not called in `main.ts`, or it was called after the first request. |
| `ReferenceError: Cannot access 'useAuthStore' before initialization` | Circular import. `api.ts` must not import a store or the router. |
| Previous user's tasks flash after switching accounts | `logout()` doesn't call `useTasksStore().reset()`. |
| Missed banner keeps an entry for a completed task | `completeTask` / `updateTask` not calling `syncMissedAfterStatusChange`. |
| `vue-tsc`: `Property 'requiresAuth' does not exist on type 'RouteMeta'` | The `declare module 'vue-router'` block is missing from `router/index.ts`. |
| `vue-tsc`: `Object is possibly 'undefined'` | `noUncheckedIndexedAccess`. Use `find()` / `?.` as the store does, not `arr[i].x`. |
| Token-expiry test never expires | `.env` changed but uvicorn not restarted. |
| `/api/...` returns 404 HTML on `:5173` | Proxy not applied: restart `npm run dev` (Phase 7 issue). |

---

## 12. Security considerations

- **Storage tradeoff:** `localStorage` survives refreshes but any injected script can read it. The
  mitigation for now is no `v-html` and everything rendered with `{{ }}`. httpOnly cookies are the
  production upgrade in Phase 18.
- **Token never in URLs.** It only travels in the `Authorization` header. The `?redirect=` query
  holds a path, never a token.
- **Open-redirect guard:** `redirectTarget()` only accepts paths starting with a single `/`.
- **401 handled in one place**, the response interceptor. Logout clears the token, the user and
  all task data.
- **Guards are UX, not security.** The API still rejects every request without a valid token. The
  guard only stops the app from showing a page it can't load.

---

## 13. Phase 8 completion checklist

From `plan.md` lines 651–653, plus the checks above.

- [ ] `npm run type-check` and `npm run lint` pass; `setAccessToken` is gone
- [ ] Signed-out `/dashboard` (and `/`, unknown paths) → `/login?redirect=/dashboard`; signed-in `/login` and `/register` → `/dashboard`
- [ ] Register → auto sign-in → dashboard; wrong password shows the error without logging out
- [ ] Every API call carries `Authorization: Bearer …`; any 401 (except login/register) → logout + `/login`
- [ ] Refresh keeps the session; Log out clears the storage key, the user and the task list
- [ ] Bad stored token → `/login` with the key removed; expired token mid-session → `/login`
- [ ] Create, rename, complete, reopen and delete tasks, and add and remove alarms, from the dashboard, with no full-list re-fetch, confirmed in Swagger
- [ ] Missed-alarm banner: appears after a manual trigger, Dismiss acknowledges, completing the task clears it
- [ ] Second user sees only their own data
- [ ] `stores/tasks.ts` exposes `applyAlarmTriggered` for Phase 14
- [ ] Backend unchanged (`git status backend` clean, `alembic check` clean); committed

**Gate (from `plan.md`):** REST API + Vue dashboard fully working before touching Redis/Celery
(Phase 9).
