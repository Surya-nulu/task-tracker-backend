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