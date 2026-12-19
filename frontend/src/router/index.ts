import { createRouter, createWebHistory } from 'vue-router'
import AppLayout from '../layouts/AppLayout.vue'
import { useAuthStore } from '../stores/auth'
import type { Role } from '../types/api'

declare module 'vue-router' {
  interface RouteMeta {
    title?: string
    description?: string
    requiresAuth?: boolean
    roles?: Role[]
  }
}

const router = createRouter({
  history: createWebHistory(),
  routes: [
    {
      path: '/login',
      name: 'login',
      component: () => import('../views/LoginView.vue'),
      meta: { title: '登录' },
    },
    {
      path: '/',
      component: AppLayout,
      meta: { requiresAuth: true },
      children: [
        { path: '', redirect: '/dashboard' },
        {
          path: 'dashboard',
          name: 'dashboard',
          component: () => import('../views/DashboardView.vue'),
          meta: { title: '工作台', description: '搜索并查看全部原料信息与库存重量' },
        },
        {
          path: 'materials',
          name: 'materials',
          component: () => import('../views/MaterialsView.vue'),
          meta: { title: '原料资料', description: '维护原料编码、类型和入库默认值' },
        },
        {
          path: 'inbounds',
          name: 'inbounds',
          component: () => import('../views/InboundsView.vue'),
          meta: { title: '入库管理', description: '按单批次登记入库并追溯包装明细' },
        },
        {
          path: 'sampling',
          name: 'sampling',
          component: () => import('../views/SamplingView.vue'),
          meta: { title: '取样管理', description: '从待取样批次选择一个包装完成取样' },
        },
        {
          path: 'issues',
          name: 'issues',
          component: () => import('../views/IssuesView.vue'),
          meta: { title: '领用管理', description: '按需求量试算包装组合并确认领用' },
        },
        {
          path: 'returns',
          name: 'returns',
          component: () => import('../views/ReturnsView.vue'),
          meta: { title: '退料管理', description: '关联原领用单完成余料退回' },
        },
        {
          path: 'inventory',
          name: 'inventory',
          component: () => import('../views/InventoryView.vue'),
          meta: { title: '库存台账', description: '原料、批次、包装库存与不可变流水查询' },
        },
        {
          path: 'expiry',
          name: 'expiry',
          component: () => import('../views/ExpiryView.vue'),
          meta: { title: '有效期管理', description: '临期提醒与过期库存确认处理' },
        },
        {
          path: 'settings',
          name: 'settings',
          component: () => import('../views/SettingsView.vue'),
          meta: { title: '系统设置', description: '系统参数、用户权限与上线期初库存', roles: ['ADMIN'] },
        },
        {
          path: 'forbidden',
          name: 'forbidden',
          component: () => import('../views/ForbiddenView.vue'),
          meta: { title: '无权访问' },
        },
      ],
    },
    {
      path: '/:pathMatch(.*)*',
      name: 'not-found',
      component: () => import('../views/NotFoundView.vue'),
      meta: { title: '页面不存在' },
    },
  ],
})

router.beforeEach(async (to) => {
  const auth = useAuthStore()
  if (to.matched.some((record) => record.meta.requiresAuth)) await auth.restore()

  if (to.name === 'login') {
    return auth.isAuthenticated ? { name: 'dashboard' } : true
  }

  if (to.matched.some((record) => record.meta.requiresAuth) && !auth.isAuthenticated) {
    return { name: 'login', query: { redirect: to.fullPath } }
  }

  const restricted = to.matched.find((record) => record.meta.roles?.length)
  if (restricted?.meta.roles && !auth.hasRole(restricted.meta.roles)) {
    return { name: 'forbidden', query: { from: to.fullPath } }
  }
  return true
})

router.afterEach((to) => {
  document.title = `${to.meta.title || '页面'} · 原料台账系统`
})

export default router
