# Phase 7 — Vue 3 frontend (implementation guide)

Everything needed to build Phase 7 yourself. Derived from `plan.md` lines 587–620, adapted to this
repo (UUID ids, the Phase 2 error envelope, Phase 5's alarm routes, Windows PowerShell).

**Goal:** a Vite + Vue 3 + TypeScript app in `frontend/` with the three views and six components,
calling the real API through a dev proxy. No mocks. State management, persistent sessions and route
guards are Phase 8.

**Prerequisites:** Phase 6 committed and green, backend running on `:8000`
(`uvicorn app.main:app --reload --port 8000` from `backend\`), Postgres up. Node `24.12+` (you have
`v24.12.0`) and npm `11` (you have `11.6.2`).

---

## 0. Starting state and what changes

The backend is **not touched** in this phase.

| Path (under `c:\task-tracker-backend\`) | Action |
|---|---|
| `frontend/` | **scaffold** — `create-vue@3.24.0`: TS, Router, Pinia, ESLint, `--bare` |
| `frontend/package.json` | **modify** — via `npm install axios` |
| `frontend/vite.config.ts` | **replace** — dev proxy for `/api` and `/ws` |
| `frontend/.env.example` | **create** — documents `API_PROXY_TARGET` |
| `frontend/index.html` | **modify** — page title |
| `frontend/src/App.vue` | **replace** — top bar, `<RouterView />`, global CSS |
| `frontend/src/router/index.ts` | **replace** — `/login`, `/register`, `/dashboard` |
| `frontend/src/stores/counter.ts` | **delete** — scaffold demo; Phase 8 adds the real stores |
| `frontend/src/types/api.ts` | **create** — mirrors the Pydantic schemas |
| `frontend/src/services/api.ts` | **create** — axios instance + typed endpoint functions |
| `frontend/src/utils/datetime.ts` | **create** — `toIsoUtc`, `formatLocal`, `nowLocalInput` |
| `frontend/src/views/{LoginView,RegisterView,DashboardView}.vue` | **create** |
| `frontend/src/components/{TaskList,TaskItem,TaskForm,AlarmForm,MissedAlarmsBanner,SoundUnlockBanner}.vue` | **create** |
| `backend/**`, `requirements.txt`, `backend/.env`, Alembic | **no change** |

### How the pieces fit

```text
DashboardView  (container: calls services/api.ts, owns the data, re-fetches after every change)
 ├─ SoundUnlockBanner   props: visible          emits: unlock          (wired up in Phase 15)
 ├─ MissedAlarmsBanner  props: alarms           emits: ack
 ├─ TaskForm            —                       emits: submit(TaskCreate)
 └─ TaskList            props: tasks            re-emits TaskItem's events
     └─ TaskItem        props: task             emits: complete, reopen, rename, remove,
         └─ AlarmForm   —                              addAlarm(taskId, AlarmCreate), removeAlarm
```

Components are presentational: props in, events out, no API calls. That's what lets Phase 8 swap
`DashboardView`'s data source for a Pinia store without touching a single component.

### Deviations from `plan.md`

- **The token is kept in memory after login** (`setAccessToken` sets axios's default header). The
  plan says the dashboard stays at 401 until Phase 8; with this, you can also exercise every
  component against real data in Phase 7. It's lost on refresh, and there's no persistence,
  interceptor or guard. Those stay in Phase 8, which deletes `setAccessToken`.
- **Views call the API directly** (thin containers). Phase 8 moves those calls into stores.
- **The proxy targets `127.0.0.1:8000`, not `localhost:8000`.** Node can resolve `localhost` to IPv6
  `::1`, where uvicorn isn't listening. The target can be overridden (`API_PROXY_TARGET`) for the
  Docker option in section 11 and for Compose in Phase 16.
- **`--bare` scaffold** (no demo components to delete), with versions pinned by `create-vue@3.24.0`:
  Vue 3.5, Vue Router 5, Pinia 4, Vite 8, TypeScript 6.
- **Types include the request bodies** (`TaskCreate`, `TaskUpdate`, `AlarmCreate`, …) and `ApiError`
  as well as the plan's read types.

> **This machine's Application Control policy** (the one that blocks `pip.exe`) also blocks Vite 8's
> native bundler, `rolldown-binding.win32-x64-msvc.node`. In a test scaffold on this PC,
> `npm install`, `npm run type-check` and `npm run lint` all worked, but `npm run dev` and
> `npm run build` failed with `An Application Control policy has blocked this file`. Try it in
> section 9. If you hit it, see section 11.

---

## 1. Packages, `requirements.txt`, Alembic

- **Python / `requirements.txt`:** no change.
- **Alembic:** none. `python -m alembic current` stays `d9a1c4ea1a97 (head)`.
- **npm:** one runtime dependency, `axios`. Everything else comes from the scaffold, and
  `package-lock.json` pins it.

The warning `npm warn Unknown env config "devdir"` comes from your global npm config and is harmless.

**Editor:** install **Vue - Official** (`Vue.volar`) and **ESLint** (`dbaeumer.vscode-eslint`) from
Cursor's Extensions panel; the scaffold's `.vscode/extensions.json` recommends them.

---

## 2. Scaffold and install

```powershell
cd c:\task-tracker-backend
npm create vue@3.24.0 frontend -- --ts --router --pinia --eslint --bare
cd frontend
npm install
npm install axios
Remove-Item src\stores\counter.ts
```

Expected: `Scaffolding project in C:\task-tracker-backend\frontend... Done.`, then
`found 0 vulnerabilities` after each install.

If PowerShell says *running scripts is disabled on this system*, use `npm.cmd` instead of `npm`.

The scaffold creates, among others: `package.json`, `vite.config.ts`, `tsconfig*.json`,
`eslint.config.ts`, `.oxlintrc.json`, `env.d.ts`, `index.html`, `.gitignore` (already ignores
`node_modules`, `dist`, `*.local`), `src/main.ts`, `src/App.vue`, `src/router/index.ts`.
**`src/main.ts` needs no change.** It already installs Pinia and the router.

Create the folders for the new files:

```powershell
New-Item -ItemType Directory -Force src\types, src\services, src\utils, src\views, src\components | Out-Null
```

---

## 3. Environment values

**Backend `.env` / `.env.example`:** no change. `CORS_ORIGINS=["http://localhost:5173"]` is already
there. With the proxy, the browser never makes a cross-origin call, so CORS isn't exercised in dev.

**Frontend:** no `VITE_*` variables. The API base is the relative `/api`, and nothing secret
belongs in frontend code (anything `VITE_*` is bundled into the browser). One optional, Node-only
setting for the dev proxy.

`frontend/.env.example` (create, commit):

```dotenv
# Where Vite's dev proxy forwards /api and /ws. Read only by vite.config.ts (no VITE_ prefix),
# so it never reaches browser code. Default: http://127.0.0.1:8000
# To override locally, copy to .env.local (git-ignored by *.local).
API_PROXY_TARGET=http://127.0.0.1:8000
```

---

## 4. `frontend/vite.config.ts` — replace

```ts
import { fileURLToPath, URL } from 'node:url'

import { defineConfig, loadEnv } from 'vite'
import vue from '@vitejs/plugin-vue'
import vueDevTools from 'vite-plugin-vue-devtools'

// https://vite.dev/config/
export default defineConfig(({ mode }) => {
  // '' = load every variable, not only VITE_*. API_PROXY_TARGET is read here, in Node,
  // and never reaches browser code.
  const env = loadEnv(mode, process.cwd(), '')
  // 127.0.0.1, not localhost: uvicorn listens on IPv4 only, and Node may resolve
  // localhost to ::1 first.
  const apiTarget = env.API_PROXY_TARGET || 'http://127.0.0.1:8000'

  return {
    plugins: [vue(), vueDevTools()],
    resolve: {
      alias: {
        '@': fileURLToPath(new URL('./src', import.meta.url)),
      },
    },
    server: {
      port: 5173,
      // Fail instead of silently moving to 5174, which CORS_ORIGINS doesn't list.
      strictPort: true,
      // Same shape as nginx in Phase 16: the browser calls its own origin, Vite forwards.
      proxy: {
        '/api': { target: apiTarget },
        '/ws': { target: apiTarget.replace(/^http/, 'ws'), ws: true },
      },
    },
  }
})
```

No path rewrite: the backend already serves everything under `/api` (`API_PREFIX`). `/ws` has no
backend route until Phase 13; the rule is there so nothing changes then.

---

## 5. `frontend/index.html` — one edit

```html
    <title>Task &amp; Alarm</title>
```

---

## 6. Shared code

### 6.1 `src/types/api.ts`

```ts
// Mirrors the backend's Pydantic schemas field-for-field (backend/app/schemas/*.py).
// When a schema changes there, change it here in the same commit.

/** UUID string, e.g. "34869e9e-555b-4734-ac65-c07ac42a7650". */
export type Uuid = string

/** ISO 8601 datetime. Responses are always UTC ("…Z"); requests must include an offset. */
export type IsoDateTime = string

// --- auth (schemas/auth.py) -------------------------------------------------

export interface RegisterRequest {
  email: string
  password: string
}

export type LoginRequest = RegisterRequest

export interface TokenResponse {
  access_token: string
  token_type: 'bearer'
  expires_in: number
}

export interface UserRead {
  id: Uuid
  email: string
  created_at: IsoDateTime
}

// --- tasks (schemas/task.py) ------------------------------------------------

export type TaskStatus = 'pending' | 'completed'

export interface TaskCreate {
  title: string
  description?: string | null
  due_at?: IsoDateTime | null
}

/** Partial update: omit a field to leave it unchanged; null clears description / due_at. */
export interface TaskUpdate {
  title?: string
  description?: string | null
  due_at?: IsoDateTime | null
  status?: TaskStatus
}

export interface TaskRead {
  id: Uuid
  user_id: Uuid
  title: string
  description: string | null
  status: TaskStatus
  due_at: IsoDateTime | null
  created_at: IsoDateTime
  updated_at: IsoDateTime
  alarms: AlarmRead[]
}

export interface ListTasksParams {
  status?: TaskStatus
  limit?: number
  offset?: number
}

// --- alarms (schemas/alarm.py) ----------------------------------------------

export interface AlarmCreate {
  trigger_at: IsoDateTime
}

export type AlarmUpdate = AlarmCreate

export interface AlarmRead {
  id: Uuid
  task_id: Uuid
  trigger_at: IsoDateTime
  is_triggered: boolean
  triggered_at: IsoDateTime | null
  acknowledged_at: IsoDateTime | null
  created_at: IsoDateTime
}

export interface MissedAlarm {
  alarm_id: Uuid
  task_id: Uuid
  title: string
  trigger_at: IsoDateTime
  triggered_at: IsoDateTime
}

// --- realtime (schemas/events.py, added in Phase 12) ------------------------

export interface AlarmTriggeredEvent {
  event: 'alarm_triggered'
  alarm_id: Uuid
  task_id: Uuid
  user_id: Uuid
  title: string
  trigger_at: IsoDateTime
  triggered_at: IsoDateTime
}

// --- errors and health (schemas/common.py, routers/health.py) ---------------

export interface ValidationErrorItem {
  type: string
  loc: (string | number)[]
  msg: string
  input?: unknown
}

/** Body of every non-2xx response. `errors` is present only on 422. */
export interface ApiError {
  detail: string
  code: string
  errors?: ValidationErrorItem[]
}

export interface HealthResponse {
  status: string
  database: string
}
```

Field-for-field check against the backend:

| TS type | Pydantic source | Nullable fields (`\| null`) |
|---|---|---|
| `UserRead` | `schemas/auth.py::UserRead` | — |
| `TokenResponse` | `schemas/auth.py::TokenResponse` | — |
| `TaskRead` | `schemas/task.py::TaskRead` | `description`, `due_at` |
| `AlarmRead` | `schemas/alarm.py::AlarmRead` | `triggered_at`, `acknowledged_at` |
| `MissedAlarm` | `schemas/alarm.py::MissedAlarm` | — |
| `AlarmTriggeredEvent` | `plan.md` Phase 12 event schema | — |

### 6.2 `src/services/api.ts`

```ts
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

// Phase 7 only: keeps the token in memory so the dashboard works after logging in
// (lost on page refresh). Phase 8 replaces this with the auth store + interceptors.
export function setAccessToken(token: string | null): void {
  if (token) {
    api.defaults.headers.common['Authorization'] = `Bearer ${token}`
  } else {
    delete api.defaults.headers.common['Authorization']
  }
}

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
```

`errorMessage` relies on the Phase 2 envelope: 422 → joins `errors[].msg`; everything else →
`detail` (e.g. `Email already registered`, `Invalid email or password`).

### 6.3 `src/utils/datetime.ts`

```ts
// The API speaks UTC ISO strings; <input type="datetime-local"> speaks the user's wall-clock
// time with no offset ("2026-11-28T17:30"). These helpers are the only place that converts.

const pad = (n: number): string => String(n).padStart(2, '0')

/**
 * datetime-local value → UTC ISO string with "Z", e.g. "2026-11-28T17:30" in IST →
 * "2026-11-28T12:00:00.000Z". Returns null for an empty input (the field was left blank).
 */
export function toIsoUtc(localInput: string): string | null {
  if (!localInput) return null
  // A date-time string without an offset is parsed as local time (ECMAScript spec).
  const date = new Date(localInput)
  if (Number.isNaN(date.getTime())) throw new Error(`Invalid datetime-local value: ${localInput}`)
  return date.toISOString()
}

/** UTC ISO string from the API → the user's local date and time, e.g. "28 Nov 2026, 5:30 pm". */
export function formatLocal(iso: string | null | undefined): string {
  if (!iso) return '—'
  return new Intl.DateTimeFormat(undefined, { dateStyle: 'medium', timeStyle: 'short' }).format(
    new Date(iso),
  )
}

/** "Now + N minutes" as a datetime-local value, for defaults and the `min` attribute. */
export function nowLocalInput(offsetMinutes = 0): string {
  const d = new Date(Date.now() + offsetMinutes * 60_000)
  return (
    `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}` +
    `T${pad(d.getHours())}:${pad(d.getMinutes())}`
  )
}
```

`datetime-local` gives `""` when left blank. `toIsoUtc` returns `null` for that, which is exactly
what `TaskCreate.due_at` expects for "no due date".

---

## 7. Components (`src/components/`)

### 7.1 `TaskForm.vue`

```vue
<script setup lang="ts">
import { ref } from 'vue'

import type { TaskCreate } from '@/types/api'
import { toIsoUtc } from '@/utils/datetime'

defineProps<{ disabled?: boolean }>()
const emit = defineEmits<{ submit: [payload: TaskCreate] }>()

const title = ref('')
const description = ref('')
const dueLocal = ref('')

function onSubmit() {
  emit('submit', {
    title: title.value,
    description: description.value.trim() || null,
    due_at: toIsoUtc(dueLocal.value),
  })
}
</script>

<template>
  <form class="card stack" @submit.prevent="onSubmit">
    <h2>New task</h2>
    <label>
      Title
      <input v-model="title" required maxlength="200" placeholder="Complete project report" />
    </label>
    <label>
      Description
      <textarea v-model="description" maxlength="2000" rows="2" placeholder="Optional" />
    </label>
    <label>
      Due (your local time)
      <input v-model="dueLocal" type="datetime-local" />
    </label>
    <button type="submit" :disabled="disabled">Add task</button>
  </form>
</template>
```

The form doesn't clear itself. `DashboardView` re-mounts it (`:key`) only after a successful
create, so a failed request keeps what you typed.

### 7.2 `AlarmForm.vue`

```vue
<script setup lang="ts">
import { ref } from 'vue'

import type { AlarmCreate } from '@/types/api'
import { nowLocalInput, toIsoUtc } from '@/utils/datetime'

defineProps<{ disabled?: boolean }>()
const emit = defineEmits<{ submit: [payload: AlarmCreate] }>()

const min = nowLocalInput()
const triggerLocal = ref(nowLocalInput(5))

function onSubmit() {
  const triggerAt = toIsoUtc(triggerLocal.value)
  if (triggerAt) emit('submit', { trigger_at: triggerAt })
}
</script>

<template>
  <form class="inline" @submit.prevent="onSubmit">
    <input
      v-model="triggerLocal"
      type="datetime-local"
      required
      :min="min"
      aria-label="Alarm time (your local time)"
    />
    <button type="submit" :disabled="disabled">Add alarm</button>
  </form>
</template>
```

### 7.3 `TaskItem.vue`

```vue
<script setup lang="ts">
import { computed } from 'vue'

import AlarmForm from '@/components/AlarmForm.vue'
import type { AlarmCreate, AlarmRead, TaskRead, Uuid } from '@/types/api'
import { formatLocal } from '@/utils/datetime'

const props = defineProps<{ task: TaskRead; disabled?: boolean }>()
const emit = defineEmits<{
  complete: [taskId: Uuid]
  reopen: [taskId: Uuid]
  rename: [taskId: Uuid, title: string]
  remove: [taskId: Uuid]
  addAlarm: [taskId: Uuid, payload: AlarmCreate]
  removeAlarm: [alarmId: Uuid]
}>()

const done = computed(() => props.task.status === 'completed')
// UTC ISO strings sort correctly as plain strings.
const alarms = computed(() =>
  [...props.task.alarms].sort((a, b) => a.trigger_at.localeCompare(b.trigger_at)),
)

function alarmState(alarm: AlarmRead): string {
  if (alarm.acknowledged_at) return 'acknowledged'
  if (alarm.is_triggered) return 'fired'
  return 'scheduled'
}

function onRename() {
  const title = window.prompt('New title', props.task.title)?.trim()
  if (title && title !== props.task.title) emit('rename', props.task.id, title)
}

function onRemove() {
  if (window.confirm(`Delete "${props.task.title}" and its alarms?`)) emit('remove', props.task.id)
}
</script>

<template>
  <li class="card" :class="{ done }">
    <div class="row">
      <div>
        <h3>{{ task.title }}</h3>
        <p v-if="task.description" class="muted">{{ task.description }}</p>
        <p class="muted">Due: {{ formatLocal(task.due_at) }}</p>
      </div>
      <span class="badge" :class="task.status">{{ task.status }}</span>
    </div>

    <div class="inline">
      <button v-if="!done" :disabled="disabled" @click="emit('complete', task.id)">Complete</button>
      <button v-else :disabled="disabled" @click="emit('reopen', task.id)">Reopen</button>
      <button :disabled="disabled" @click="onRename">Rename</button>
      <button class="danger" :disabled="disabled" @click="onRemove">Delete</button>
    </div>

    <h4>Alarms</h4>
    <ul v-if="alarms.length" class="plain">
      <li v-for="alarm in alarms" :key="alarm.id" class="inline">
        {{ formatLocal(alarm.trigger_at) }}
        <span class="badge" :class="alarmState(alarm)">{{ alarmState(alarm) }}</span>
        <button class="link danger" :disabled="disabled" @click="emit('removeAlarm', alarm.id)">
          remove
        </button>
      </li>
    </ul>
    <p v-else class="muted">No alarms.</p>
    <!-- Keyed on the alarm count: the form resets only after an alarm was actually added. -->
    <AlarmForm
      :key="task.alarms.length"
      :disabled="disabled"
      @submit="(payload) => emit('addAlarm', task.id, payload)"
    />
  </li>
</template>
```

### 7.4 `TaskList.vue`

```vue
<script setup lang="ts">
import TaskItem from '@/components/TaskItem.vue'
import type { AlarmCreate, TaskRead, Uuid } from '@/types/api'

defineProps<{ tasks: TaskRead[]; disabled?: boolean }>()
const emit = defineEmits<{
  complete: [taskId: Uuid]
  reopen: [taskId: Uuid]
  rename: [taskId: Uuid, title: string]
  remove: [taskId: Uuid]
  addAlarm: [taskId: Uuid, payload: AlarmCreate]
  removeAlarm: [alarmId: Uuid]
}>()
</script>

<template>
  <p v-if="!tasks.length" class="card muted">No tasks yet.</p>
  <ul v-else class="plain stack">
    <TaskItem
      v-for="task in tasks"
      :key="task.id"
      :task="task"
      :disabled="disabled"
      @complete="(id) => emit('complete', id)"
      @reopen="(id) => emit('reopen', id)"
      @rename="(id, title) => emit('rename', id, title)"
      @remove="(id) => emit('remove', id)"
      @add-alarm="(id, payload) => emit('addAlarm', id, payload)"
      @remove-alarm="(id) => emit('removeAlarm', id)"
    />
  </ul>
</template>
```

### 7.5 `MissedAlarmsBanner.vue`

```vue
<script setup lang="ts">
import type { MissedAlarm, Uuid } from '@/types/api'
import { formatLocal } from '@/utils/datetime'

defineProps<{ alarms: MissedAlarm[]; disabled?: boolean }>()
const emit = defineEmits<{ ack: [alarmId: Uuid] }>()
</script>

<template>
  <section v-if="alarms.length" class="banner warn" role="alert">
    <strong>Missed alarms ({{ alarms.length }})</strong>
    <ul class="plain">
      <li v-for="alarm in alarms" :key="alarm.alarm_id" class="inline">
        {{ alarm.title }}: fired {{ formatLocal(alarm.triggered_at) }}
        <button :disabled="disabled" @click="emit('ack', alarm.alarm_id)">Dismiss</button>
      </li>
    </ul>
  </section>
</template>
```

### 7.6 `SoundUnlockBanner.vue`

Presentational only. Phase 15 connects `unlock` to `useAlarmSound().unlock()`.

```vue
<script setup lang="ts">
defineProps<{ visible: boolean }>()
const emit = defineEmits<{ unlock: [] }>()
</script>

<template>
  <section v-if="visible" class="banner info">
    Browsers keep alarm sounds muted until you interact with the page.
    <button @click="emit('unlock')">Enable alarm sound</button>
  </section>
</template>
```

---

## 8. Views, router, App

### 8.1 `src/views/LoginView.vue`

```vue
<script setup lang="ts">
import { ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import { authApi, errorMessage, setAccessToken } from '@/services/api'

const route = useRoute()
const router = useRouter()

const email = ref('')
const password = ref('')
const error = ref('')
const busy = ref(false)
const justRegistered = route.query.registered === '1'

async function onSubmit() {
  busy.value = true
  error.value = ''
  try {
    const { access_token } = await authApi.login({ email: email.value, password: password.value })
    setAccessToken(access_token)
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
      <h1>Sign in</h1>
      <p v-if="justRegistered" class="banner info">Account created. Sign in below.</p>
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

### 8.2 `src/views/RegisterView.vue`

```vue
<script setup lang="ts">
import { ref } from 'vue'
import { useRouter } from 'vue-router'

import { authApi, errorMessage } from '@/services/api'

const router = useRouter()

const email = ref('')
const password = ref('')
const error = ref('')
const busy = ref(false)

async function onSubmit() {
  busy.value = true
  error.value = ''
  try {
    await authApi.register({ email: email.value, password: password.value })
    await router.push({ name: 'login', query: { registered: '1' } })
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

Phase 8 changes this to register → auto-login → dashboard.

### 8.3 `src/views/DashboardView.vue`

```vue
<script setup lang="ts">
import { onMounted, ref } from 'vue'

import MissedAlarmsBanner from '@/components/MissedAlarmsBanner.vue'
import SoundUnlockBanner from '@/components/SoundUnlockBanner.vue'
import TaskForm from '@/components/TaskForm.vue'
import TaskList from '@/components/TaskList.vue'
import { alarmsApi, errorMessage, isUnauthorized, tasksApi } from '@/services/api'
import type { AlarmCreate, MissedAlarm, TaskCreate, TaskRead, Uuid } from '@/types/api'

const tasks = ref<TaskRead[]>([])
const total = ref(0)
const missed = ref<MissedAlarm[]>([])
const error = ref('')
const signedOut = ref(false)
const busy = ref(false)
// Bumped after a successful create; re-mounting TaskForm clears it, while a failed
// create keeps what the user typed.
const taskFormKey = ref(0)
// Phase 15 replaces this with useAlarmSound().unlock().
const soundLocked = ref(true)

async function load() {
  try {
    const [page, missedAlarms] = await Promise.all([
      tasksApi.list({ limit: 100 }),
      alarmsApi.missed(),
    ])
    tasks.value = page.items
    total.value = page.total
    missed.value = missedAlarms
    signedOut.value = false
  } catch (err) {
    tasks.value = []
    total.value = 0
    missed.value = []
    signedOut.value = isUnauthorized(err)
    if (!signedOut.value) error.value = errorMessage(err)
  }
}

// Every mutation re-fetches, so the server stays the single source of truth.
// Phase 8 moves this into a Pinia store.
async function run(action: () => Promise<unknown>, onSuccess?: () => void) {
  busy.value = true
  error.value = ''
  try {
    await action()
    onSuccess?.()
    await load()
  } catch (err) {
    error.value = errorMessage(err)
  } finally {
    busy.value = false
  }
}

const createTask = (payload: TaskCreate) =>
  run(() => tasksApi.create(payload), () => taskFormKey.value++)
const completeTask = (id: Uuid) => run(() => tasksApi.complete(id))
const reopenTask = (id: Uuid) => run(() => tasksApi.update(id, { status: 'pending' }))
const renameTask = (id: Uuid, title: string) => run(() => tasksApi.update(id, { title }))
const removeTask = (id: Uuid) => run(() => tasksApi.remove(id))
const addAlarm = (taskId: Uuid, payload: AlarmCreate) =>
  run(() => alarmsApi.create(taskId, payload))
const removeAlarm = (alarmId: Uuid) => run(() => alarmsApi.remove(alarmId))
const ackAlarm = (alarmId: Uuid) => run(() => alarmsApi.ack(alarmId))

onMounted(load)
</script>

<template>
  <main class="stack">
    <SoundUnlockBanner :visible="soundLocked" @unlock="soundLocked = false" />
    <p v-if="signedOut" class="banner info">
      You're not signed in. <RouterLink to="/login">Sign in</RouterLink> first. Until Phase 8 the
      session lives in memory, so a page refresh signs you out.
    </p>
    <p v-if="error" class="banner error" role="alert">{{ error }}</p>
    <MissedAlarmsBanner :alarms="missed" :disabled="busy" @ack="ackAlarm" />
    <TaskForm :key="taskFormKey" :disabled="busy || signedOut" @submit="createTask" />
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

### 8.4 `src/router/index.ts` — replace

```ts
import { createRouter, createWebHistory } from 'vue-router'

// Lazy-loaded views: each becomes its own chunk, loaded on first visit.
// Phase 8 adds meta.requiresAuth and a beforeEach guard.
const router = createRouter({
  history: createWebHistory(import.meta.env.BASE_URL),
  routes: [
    { path: '/', redirect: '/dashboard' },
    { path: '/login', name: 'login', component: () => import('@/views/LoginView.vue') },
    { path: '/register', name: 'register', component: () => import('@/views/RegisterView.vue') },
    { path: '/dashboard', name: 'dashboard', component: () => import('@/views/DashboardView.vue') },
    { path: '/:pathMatch(.*)*', redirect: '/dashboard' },
  ],
})

export default router
```

### 8.5 `src/App.vue` — replace

```vue
<script setup lang="ts">
import { RouterLink, RouterView } from 'vue-router'
</script>

<template>
  <header class="topbar">
    <strong>Task &amp; Alarm</strong>
    <nav class="inline">
      <RouterLink to="/dashboard">Dashboard</RouterLink>
      <RouterLink to="/login">Sign in</RouterLink>
      <RouterLink to="/register">Register</RouterLink>
    </nav>
  </header>
  <div class="container">
    <RouterView />
  </div>
</template>

<style>
:root {
  font-family: system-ui, sans-serif;
  line-height: 1.5;
  color: #1f2328;
  background: #f6f8fa;
}
* { box-sizing: border-box; }
body { margin: 0; }
h1, h2, h3, h4, p { margin: 0; }
input, textarea, button { font: inherit; }
input, textarea { width: 100%; padding: 0.4rem 0.5rem; border: 1px solid #d0d7de; border-radius: 6px; }
button { padding: 0.35rem 0.8rem; border: 1px solid #d0d7de; border-radius: 6px; background: #fff; cursor: pointer; }
button:disabled { opacity: 0.5; cursor: not-allowed; }
button.danger { color: #cf222e; }
button.link { border: none; background: none; padding: 0; text-decoration: underline; }

.topbar { display: flex; justify-content: space-between; align-items: center; padding: 0.75rem 1.5rem; background: #24292f; color: #fff; }
.topbar a { color: #fff; }
.topbar a.router-link-active { text-decoration: underline; }
.container { max-width: 760px; margin: 1.5rem auto; padding: 0 1rem; }
.narrow { max-width: 380px; margin: 0 auto; }

.card { background: #fff; border: 1px solid #d0d7de; border-radius: 8px; padding: 1rem; }
.card.done h3 { text-decoration: line-through; color: #57606a; }
.stack { display: flex; flex-direction: column; gap: 0.75rem; }
.inline { display: flex; flex-wrap: wrap; align-items: center; gap: 0.5rem; }
.inline input { width: auto; }
.row { display: flex; justify-content: space-between; gap: 1rem; }
.plain { list-style: none; margin: 0; padding: 0; }
.muted { color: #57606a; }
label { display: flex; flex-direction: column; gap: 0.25rem; font-weight: 500; }

.badge { font-size: 0.75rem; padding: 0.1rem 0.5rem; border-radius: 999px; background: #eaeef2; height: fit-content; }
.badge.completed, .badge.acknowledged { background: #dafbe1; }
.badge.fired { background: #ffebe9; }
.badge.scheduled { background: #ddf4ff; }

.banner { padding: 0.75rem 1rem; border-radius: 8px; border: 1px solid; }
.banner.info { background: #ddf4ff; border-color: #54aeff; }
.banner.warn { background: #fff8c5; border-color: #d4a72c; }
.banner.error { background: #ffebe9; border-color: #ff8182; }
</style>
```

---

## 9. Run

Window 1 (backend, if not already running):

```powershell
cd c:\task-tracker-backend\backend
.\.venv\Scripts\Activate.ps1
uvicorn app.main:app --reload --port 8000
```

Window 2 (frontend):

```powershell
cd c:\task-tracker-backend\frontend
npm run dev
```

Expected:

```text
  VITE v8.x  ready in … ms

  ➜  Local:   http://localhost:5173/
```

If instead you see `Cannot find native binding` … `An Application Control policy has blocked this
file`, go to section 11.

Restart `npm run dev` after any edit to `vite.config.ts` or `.env*`. Component edits hot-reload.

---

## 10. Verification

Run 10.1 anywhere. 10.2 onward needs both servers running.

### 10.1 Type-check and lint (no browser needed)

```powershell
cd c:\task-tracker-backend\frontend
npm run type-check
npm run lint
```

Both finish with no error lines and exit code 0 (`$LASTEXITCODE` → `0`). `lint` runs oxlint then
ESLint with `--fix`; afterwards, `git diff` should show nothing unexpected.

### 10.2 The datetime helpers

`datetime.ts` has no imports, so Node 24 can run it directly (it strips the TypeScript types):

```powershell
$env:TZ = 'Asia/Kolkata'
node --input-type=module -e "import { toIsoUtc, formatLocal, nowLocalInput } from './src/utils/datetime.ts'; console.log(toIsoUtc('2026-11-28T17:30')); console.log(JSON.stringify(toIsoUtc(''))); console.log(formatLocal('2026-11-28T12:00:00Z')); console.log(formatLocal(null)); console.log(/^\d{4}-\d\d-\d\dT\d\d:\d\d$/.test(nowLocalInput(5)))"
Remove-Item Env:TZ
```

Expected (verified on this machine):

```text
2026-11-28T12:00:00.000Z
null
28 Nov 2026, 5:30 pm
—
true
```

`17:30` IST → `12:00Z` (the `Z` suffix), blank → `null`, and the UTC time is shown back as your
wall-clock time.

### 10.3 The proxy works

```powershell
curl.exe -s http://localhost:5173/api/health
curl.exe -s -w "`nHTTP %{http_code}`n" http://localhost:5173/api/tasks
```

```text
{"status":"ok","database":"ok"}
{"detail":"Not authenticated","code":"unauthorized"}
HTTP 401
```

Port 5173 answered with FastAPI's JSON, so the proxy is forwarding. A 404 HTML page instead means the
proxy isn't applied (restart Vite).

### 10.4 Routes render

Open http://localhost:5173.

| URL | Expect |
|---|---|
| `/` | redirects to `/dashboard` |
| `/dashboard` (not signed in) | blue "You're not signed in" banner, "Enable alarm sound" banner, disabled task form, **Tasks (0)**, "No tasks yet." |
| `/login` | Sign-in form |
| `/register` | Create-account form |
| `/nope` | redirects to `/dashboard` |

DevTools (F12) → **Network**: on `/dashboard`, `GET /api/tasks?limit=100` and
`GET /api/alarms/missed` both return **401**. That's expected until you sign in. **Console**: no
errors.

### 10.5 Register and sign in

1. `/register` → `ui@x.com` / `password123` → **Register** → lands on `/login` with "Account
   created".
2. `/register` again with the same email → red banner **Email already registered**.
3. `/login` with a wrong password → **Invalid email or password**.
4. `/login` with `password123` → lands on `/dashboard`, no "not signed in" banner, task form enabled.

Network tab: every request goes to `http://localhost:5173/api/...` and there are **no** `OPTIONS`
preflight requests, so no CORS was involved.

### 10.6 Tasks and alarms against real data

| Action | Expect |
|---|---|
| Add task "UI test", due = tomorrow 17:30 | Card appears; "Due: … 5:30 pm" in your local format; **Tasks (1)**; form clears |
| Network → that `POST /api/tasks` → Payload | `due_at` ends in `Z` and is your local time converted to UTC (IST: 12:00Z) |
| Add task with a blank due date | Payload `"due_at": null`; card shows "Due: —" |
| **Add alarm** on a card (default = now + 5 min) | Alarm row with a blue **scheduled** badge; alarm form resets |
| **Rename** → new title | Title updates |
| **Complete** | Badge **completed**, title struck through, button becomes **Reopen** |
| **Reopen** | Back to **pending** |
| **remove** on the alarm | Alarm row disappears |
| **Delete** → confirm | Card gone; **Tasks** count drops |
| Click **Enable alarm sound** | Banner disappears (real audio unlock is Phase 15) |

Cross-check one change in Swagger (http://127.0.0.1:8000/docs) as `ui@x.com`: same tasks, same
alarms.

### 10.7 Missed-alarm banner

Add an alarm to a task in the UI, then mark it fired by hand (the worker does this from Phase 10):

```powershell
docker exec task_tracker_db psql -U postgres -d task_tracker -c "UPDATE alarms SET is_triggered = true, triggered_at = now() FROM tasks, users WHERE alarms.task_id = tasks.id AND tasks.user_id = users.id AND users.email = 'ui@x.com' AND NOT alarms.is_triggered;"
```

The dashboard only re-fetches on load, and a browser refresh would sign you out. So click
**Register** in the top bar, then **Dashboard** (this re-mounts the view and keeps the in-memory
token):

- Yellow **Missed alarms (1)** banner: "UI test: fired <local time>".
- The alarm's badge is red **fired**.
- **Dismiss** → banner disappears; badge turns green **acknowledged**.

### 10.8 Refresh signs you out (expected in Phase 7)

Press `F5` on `/dashboard` → the "You're not signed in" banner returns and the requests are 401.
Phase 8 persists the session.

### 10.9 Production build (optional)

```powershell
npm run build
```

Expected: type-check passes, then Vite writes `dist/` with `index.html` and separate JS chunks for
the three views. `dist/` is git-ignored. Subject to the same policy issue as `npm run dev`.

### 10.10 Backend untouched

```powershell
cd c:\task-tracker-backend
git status --short backend      # no output
cd backend; python -m alembic check; cd ..
```

### 10.11 Clean up

```powershell
docker exec task_tracker_db psql -U postgres -d task_tracker -c "DELETE FROM users WHERE email LIKE '%@x.com';"
```

---

## 11. If Vite is blocked by Application Control

**Symptom:** `npm run dev` or `npm run build` fails with
`Cannot find native binding` → `An Application Control policy has blocked this file` →
`…\node_modules\@rolldown\binding-win32-x64-msvc\rolldown-binding.win32-x64-msvc.node`.

**Cause:** Vite 8 bundles with rolldown, which ships as a native `.node` binary. Your machine's
policy refuses to load it, just as it refuses `pip.exe`. Reinstalling doesn't help (the error text
suggests that, but it's misleading here). Don't try to work around the policy itself.

**Options:**

1. **Ask IT for an exception** for `node_modules\@rolldown\binding-win32-x64-msvc\*.node`, or for
   the `c:\task-tracker-backend` folder. This is the cleanest fix; everything above then works
   as written.
2. **Run Vite in a Linux container.** Your Docker Desktop already runs Postgres. The container uses
   Linux binaries, and the policy governs Windows executables. *Not tested on this machine.*

   Start the backend so the container can reach it:

   ```powershell
   cd c:\task-tracker-backend\backend
   uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
   ```

   Then, from `frontend\`:

   ```powershell
   docker run --rm -it -p 5173:5173 `
     -v "${PWD}:/app" -v task_tracker_frontend_node_modules:/app/node_modules -w /app `
     -e API_PROXY_TARGET=http://host.docker.internal:8000 `
     node:24 sh -c "npm ci && npm run dev -- --host 0.0.0.0"
   ```

   - The named volume keeps Linux `node_modules` separate from your Windows ones.
   - `API_PROXY_TARGET` points the proxy at the host's uvicorn (this is why it's configurable).
   - If hot reload misses edits on the Windows bind mount, add `-e CHOKIDAR_USEPOLLING=true`.
   - Phase 16 makes this permanent via `docker-compose.override.yml`.

`npm run type-check`, `npm run lint` and the `node` datetime check (10.1–10.2) run natively either
way. They passed on this machine.

---

## 12. Commit

```powershell
cd c:\task-tracker-backend
git add frontend
git status --short     # frontend/ files incl. package-lock.json and .env.example;
                       # NOT node_modules/, dist/, .env.local
git commit -m "feat(phase7): Vue 3 frontend scaffold, views, components, typed API client"
```

---

## 13. Common errors

| Symptom | Cause / fix |
|---|---|
| `/api/...` on `:5173` returns 404 HTML | Proxy not applied. Restart `npm run dev` after editing `vite.config.ts`. |
| Proxy error `ECONNREFUSED ::1:8000` | Target is `localhost`; use `http://127.0.0.1:8000`. |
| Proxy error `ECONNREFUSED 127.0.0.1:8000` | Backend not running. |
| `Port 5173 is already in use` | Another Vite is running; stop it. (`strictPort` refuses 5174 on purpose.) |
| Every dashboard call 401 after logging in | You refreshed: the Phase 7 token is in memory only. Sign in again. |
| `due_at` sent without `Z` → 422 `timezone_aware` | Sent the raw `datetime-local` value; convert with `toIsoUtc`. |
| `toIsoUtc` throws `Invalid datetime-local value` | Called with a non-empty but malformed string. Blank is fine (`null`). |
| Times shown in UTC | Rendered `due_at` directly; wrap in `formatLocal()`. |
| Alarm form shows the browser's "must be ≥ …" tooltip | `min` blocks past times client-side; the API also rejects them (422). |
| `vue-tsc`: `Object is possibly 'undefined'` on `arr[0]` | Scaffold enables `noUncheckedIndexedAccess`. Check before using, or use `?.`. |
| ESLint `vue/multi-word-component-names` | Component named with one word; keep two-word names (`TaskList`, not `List`). |
| `running scripts is disabled on this system` | PowerShell execution policy. Use `npm.cmd`. |
| `An Application Control policy has blocked this file` | Section 11. |

---

## 14. Security considerations

- **No secrets in the frontend.** No `VITE_*` variables. `API_PROXY_TARGET` is read only by
  `vite.config.ts` in Node and is never bundled.
- **Relative API base (`/api`).** Same-origin in dev (proxy) and prod (nginx, Phase 16), so CORS
  stays a dev-only fallback.
- **The token is held in memory only** in Phase 7. It's never put in the URL or `localStorage`. Phase 8
  introduces `localStorage` and explains the XSS tradeoff.
- **Rendering is escaped.** Every value is rendered with `{{ }}` and there's no `v-html`, so task
  titles can't inject markup.
- **The client-side checks (`required`, `minlength`, `min`) are UX only.** The API enforces every
  rule again.

---

## 15. Phase 7 completion checklist

From `plan.md` lines 616–619, plus the checks above.

- [ ] `frontend/` scaffolded with TS + Router + Pinia + ESLint; `axios` installed; demo store removed
- [ ] Proxy works: `curl.exe -s http://localhost:5173/api/health` → `{"status":"ok","database":"ok"}`
- [ ] `/api/tasks` through the proxy → 401 envelope; no CORS preflights in the Network tab
- [ ] All 3 views and 6 components exist; `npm run type-check` and `npm run lint` pass
- [ ] `src/types/api.ts` mirrors `UserRead`, `TokenResponse`, `TaskRead`, `TaskStatus`, `AlarmRead`, `MissedAlarm`, `AlarmTriggeredEvent` field-for-field
- [ ] `toIsoUtc('2026-11-28T17:30')` → `…Z` string; blank → `null`; `formatLocal` shows wall-clock time
- [ ] `/login`, `/register`, `/dashboard` render; unknown paths redirect; signed-out dashboard shows "No tasks yet" with 401s
- [ ] Register / login errors show the API's messages
- [ ] After login: create (with/without due date), rename, complete, reopen, delete tasks; add/remove alarms
- [ ] Missed-alarm banner appears after a manual trigger and clears on Dismiss
- [ ] Backend unchanged (`git status backend` clean); committed without `node_modules`

**Gate:** do not start Phase 8 until every box is ticked.

---

## 16. What Phase 8 builds on

For context only.
- **`stores/auth.ts`** replaces `setAccessToken`: the token goes in `localStorage`, the user comes
  from `fetchMe()`, and a request interceptor adds `Authorization`.
- **`stores/tasks.ts`** takes over `DashboardView`'s `load()` / `run()` logic and calls the same
  `tasksApi` / `alarmsApi` functions. The components don't change.
- **The router** adds `meta.requiresAuth` on `/dashboard` and a `beforeEach` guard. A **401
  interceptor** logs out and redirects to `/login`, excluding `/auth/login` itself.
