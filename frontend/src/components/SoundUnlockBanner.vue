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