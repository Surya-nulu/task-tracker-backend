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