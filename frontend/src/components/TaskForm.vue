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