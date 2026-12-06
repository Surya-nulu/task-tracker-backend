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
  status: 'ok' | 'error'
  database: 'ok' | 'error'
  redis: 'ok' | 'error'
}