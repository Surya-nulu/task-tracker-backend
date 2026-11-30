<script setup lang="ts">
import { ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import { authApi, errorMessage, setAccessToken } from '@/services/api'

const route = useRoute()
const router = useRouter()

const email = ref('')
const password = ref('')
const error = ref('')
const busy = ref(false)
const justRegistered = route.query.registered === '1'

async function onSubmit() {
  busy.value = true
  error.value = ''
  try {
    const { access_token } = await authApi.login({ email: email.value, password: password.value })
    setAccessToken(access_token)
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
      <h1>Sign in</h1>
      <p v-if="justRegistered" class="banner info">Account created. Sign in below.</p>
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