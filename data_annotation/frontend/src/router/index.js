import { createRouter, createWebHistory } from 'vue-router'

const routes = [
  {
    path: '/',
    redirect: '/projects'
  },
  {
    path: '/login',
    name: 'Login',
    component: () => import('../views/Login.vue'),
    meta: { noAuth: true }
  },
  {
    path: '/projects',
    name: 'ProjectList',
    component: () => import('../views/ProjectList.vue')
  },
  {
    path: '/project/:id',
    name: 'ProjectDetail',
    component: () => import('../views/ProjectDetail.vue')
  },
  {
    path: '/project/:id/annotate',
    name: 'ImageAnnotate',
    component: () => import('../views/ImageAnnotate.vue')
  },
  {
    path: '/project/:id/review',
    name: 'ReviewWorkbench',
    component: () => import('../views/ReviewWorkbench.vue')
  },
  {
    path: '/project/:id/review/annotate',
    name: 'ReviewAnnotate',
    component: () => import('../views/ImageAnnotate.vue')
  },
  {
    path: '/dashboard',
    name: 'Dashboard',
    component: () => import('../views/Dashboard.vue'),
    meta: { roles: ['admin'] }
  }
]

const router = createRouter({
  history: createWebHistory('/data_annotation/'),
  routes
})

router.beforeEach((to, from, next) => {
  const token = localStorage.getItem('token')

  if (to.meta.noAuth) {
    // 登录页：已登录则跳过
    if (token) {
      next('/projects')
    } else {
      next()
    }
    return
  }

  if (!token) {
    next('/login')
    return
  }

  // 角色权限检查
  if (to.meta.roles) {
    const user = JSON.parse(localStorage.getItem('user') || '{}')
    if (!to.meta.roles.includes(user.role)) {
      next('/projects')
      return
    }
  }

  next()
})

export default router
