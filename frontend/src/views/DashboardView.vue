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