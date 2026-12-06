<script setup lang="ts">
import { ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import { errorMessage } from '@/services/api'
import { useAuthStore } from '@/stores/auth'

const route = useRoute()
const router = useRouter()
const auth = useAuthStore()

const email = ref('')
const password = ref('')
const error = ref('')
const busy = ref(false)

// Only in-app paths: "//evil.example" would be treated as another origin.
function redirectTarget(): string {
  const target = route.query.redirect
  return typeof target === 'string' && target.startsWith('/') && !target.startsWith('//')
    ? target
    : '/dashboard'
}

async function onSubmit() {
  busy.value = true
  error.value = ''
  try {
    await auth.login(email.value, password.value)
    await router.push(redirectTarget())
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
      <h1>Sign in</h1>
      <p v-if="error" class="banner error" role="alert">{{ error }}</p>
      <label>
        Email
        <input v-model="email" type="email" required autocomplete="email" />
      </label>
      <label>
        Password
        <input v-model="password" type="password" required autocomplete="current-password" />
      </label>
      <button type="submit" :disabled="busy">{{ busy ? 'Signing in…' : 'Sign in' }}</button>
      <p class="muted">No account? <RouterLink to="/register">Register</RouterLink></p>
    </form>
  </main>
</template>