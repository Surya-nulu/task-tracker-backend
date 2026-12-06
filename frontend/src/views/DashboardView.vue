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