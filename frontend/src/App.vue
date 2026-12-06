<script setup lang="ts">
import { storeToRefs } from 'pinia'
import { RouterLink, RouterView, useRouter } from 'vue-router'

import { useAuthStore } from '@/stores/auth'

const auth = useAuthStore()
const { user, isAuthenticated } = storeToRefs(auth)
const router = useRouter()

async function onLogout() {
  auth.logout()
  await router.push({ name: 'login' })
}
</script>

<template>
  <header class="topbar">
    <strong>Task &amp; Alarm</strong>
    <nav class="inline">
      <template v-if="isAuthenticated">
        <RouterLink to="/dashboard">Dashboard</RouterLink>
        <span>{{ user?.email }}</span>
        <button @click="onLogout">Log out</button>
      </template>
      <template v-else>
        <RouterLink to="/login">Sign in</RouterLink>
        <RouterLink to="/register">Register</RouterLink>
      </template>
    </nav>
  </header>
  <div class="container">
    <RouterView />
  </div>
</template>

<style>
:root {
  font-family: system-ui, sans-serif;
  line-height: 1.5;
  color: #1f2328;
  background: #f6f8fa;
}
* { box-sizing: border-box; }
body { margin: 0; }
h1, h2, h3, h4, p { margin: 0; }
input, textarea, button { font: inherit; }
input, textarea { width: 100%; padding: 0.4rem 0.5rem; border: 1px solid #d0d7de; border-radius: 6px; }
button { padding: 0.35rem 0.8rem; border: 1px solid #d0d7de; border-radius: 6px; background: #fff; cursor: pointer; }
button:disabled { opacity: 0.5; cursor: not-allowed; }
button.danger { color: #cf222e; }
button.link { border: none; background: none; padding: 0; text-decoration: underline; }

.topbar { display: flex; justify-content: space-between; align-items: center; padding: 0.75rem 1.5rem; background: #24292f; color: #fff; }
.topbar a { color: #fff; }
.topbar a.router-link-active { text-decoration: underline; }
.container { max-width: 760px; margin: 1.5rem auto; padding: 0 1rem; }
.narrow { max-width: 380px; margin: 0 auto; }

.card { background: #fff; border: 1px solid #d0d7de; border-radius: 8px; padding: 1rem; }
.card.done h3 { text-decoration: line-through; color: #57606a; }
.stack { display: flex; flex-direction: column; gap: 0.75rem; }
.inline { display: flex; flex-wrap: wrap; align-items: center; gap: 0.5rem; }
.inline input { width: auto; }
.row { display: flex; justify-content: space-between; gap: 1rem; }
.plain { list-style: none; margin: 0; padding: 0; }
.muted { color: #57606a; }
label { display: flex; flex-direction: column; gap: 0.25rem; font-weight: 500; }

.badge { font-size: 0.75rem; padding: 0.1rem 0.5rem; border-radius: 999px; background: #eaeef2; height: fit-content; }
.badge.completed, .badge.acknowledged { background: #dafbe1; }
.badge.fired { background: #ffebe9; }
.badge.scheduled { background: #ddf4ff; }

.banner { padding: 0.75rem 1rem; border-radius: 8px; border: 1px solid; }
.banner.info { background: #ddf4ff; border-color: #54aeff; }
.banner.warn { background: #fff8c5; border-color: #d4a72c; }
.banner.error { background: #ffebe9; border-color: #ff8182; }
</style>