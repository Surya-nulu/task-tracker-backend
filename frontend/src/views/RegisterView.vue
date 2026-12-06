<script setup lang="ts">
import { ref } from 'vue'
import { useRouter } from 'vue-router'

import { errorMessage } from '@/services/api'
import { useAuthStore } from '@/stores/auth'

const router = useRouter()
const auth = useAuthStore()

const email = ref('')
const password = ref('')
const error = ref('')
const busy = ref(false)

async function onSubmit() {
  busy.value = true
  error.value = ''
  try {
    await auth.register(email.value, password.value)
    await router.push({ name: 'dashboard' })
  } catch (err) {
    error.value = errorMessage(err)
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <main class="narrow">
    <form class="card stack" @submit.prevent="onSubmit">
      <h1>Create an account</h1>
      <p v-if="error" class="banner error" role="alert">{{ error }}</p>
      <label>
        Email
        <input v-model="email" type="email" required autocomplete="email" />
      </label>
      <label>
        Password (8–64 characters)
        <input
          v-model="password"
          type="password"
          required
          minlength="8"
          maxlength="64"
          autocomplete="new-password"
        />
      </label>
      <button type="submit" :disabled="busy">{{ busy ? 'Creating…' : 'Register' }}</button>
      <p class="muted">Already registered? <RouterLink to="/login">Sign in</RouterLink></p>
    </form>
  </main>
</template>