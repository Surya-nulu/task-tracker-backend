import { createRouter, createWebHistory } from 'vue-router'

// Lazy-loaded views: each becomes its own chunk, loaded on first visit.
// Phase 8 adds meta.requiresAuth and a beforeEach guard.
const router = createRouter({
  history: createWebHistory(import.meta.env.BASE_URL),
  routes: [
    { path: '/', redirect: '/dashboard' },
    { path: '/login', name: 'login', component: () => import('@/views/LoginView.vue') },
    { path: '/register', name: 'register', component: () => import('@/views/RegisterView.vue') },
    { path: '/dashboard', name: 'dashboard', component: () => import('@/views/DashboardView.vue') },
    { path: '/:pathMatch(.*)*', redirect: '/dashboard' },
  ],
})

export default router