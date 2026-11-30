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