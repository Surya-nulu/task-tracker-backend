import { createApp } from 'vue'
import { createPinia } from 'pinia'

import App from './App.vue'
import router from './router'
import { configureAuth } from './services/api'
import { useAuthStore } from './stores/auth'

const app = createApp(App)
const pinia = createPinia()
app.use(pinia)

const auth = useAuthStore(pinia)
configureAuth({
  getToken: () => auth.token,
  onUnauthorized: () => {
    auth.logout()
    const current = router.currentRoute.value
    // During the first navigation the guard performs the redirect itself.
    if (current.meta.requiresAuth) {
      void router.push({ name: 'login', query: { redirect: current.fullPath } })
    }
  },
})

// Pinia must be installed first: the guard uses the auth store on the very first navigation.
app.use(router)

app.mount('#app')