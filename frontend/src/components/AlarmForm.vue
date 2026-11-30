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