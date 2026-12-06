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