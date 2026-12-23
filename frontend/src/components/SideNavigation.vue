<script setup lang="ts">
import { computed } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import {
  AlarmClock,
  Box,
  Document,
  HomeFilled,
  OfficeBuilding,
  RefreshLeft,
  Search,
  Setting,
  ShoppingCart,
  Upload,
  User,
} from '@element-plus/icons-vue'
import { useAuthStore } from '../stores/auth'
import type { Permission } from '../types/api'

const emit = defineEmits<{ navigate: [] }>()
const route = useRoute()
const router = useRouter()
const auth = useAuthStore()

interface NavigationItem {
  path: string
  label: string
  icon: typeof HomeFilled
  permission?: Permission
  anyPermissions?: Permission[]
}

const primaryItems: NavigationItem[] = [
  { path: '/dashboard', label: '工作台', icon: HomeFilled, permission: 'view' },
  { path: '/materials', label: '原料资料', icon: Box, permission: 'view' },
  { path: '/suppliers', label: '供应商管理', icon: OfficeBuilding, permission: 'view' },
  { path: '/employees', label: '员工管理', icon: User, permission: 'view' },
  { path: '/inbounds', label: '入库管理', icon: Upload, permission: 'view' },
  { path: '/sampling', label: '取样管理', icon: Search, permission: 'view' },
]

const operationItems: NavigationItem[] = [
  { path: '/issues', label: '领用管理', icon: ShoppingCart, permission: 'view' },
  { path: '/returns', label: '退料管理', icon: RefreshLeft, permission: 'view' },
  { path: '/inventory', label: '库存台账', icon: Document, permission: 'view' },
  { path: '/expiry', label: '有效期管理', icon: AlarmClock, permission: 'view' },
]

const adminItems: NavigationItem[] = [
  {
    path: '/settings',
    label: '系统设置',
    icon: Setting,
    anyPermissions: ['user.manage', 'config.manage', 'initial_stock.create'],
  },
]

function visible(items: NavigationItem[]) {
  return items.filter((item) => {
    if (item.permission && !auth.hasPermission(item.permission)) return false
    if (item.anyPermissions && !auth.hasAnyPermission(item.anyPermissions)) return false
    return true
  })
}

const visiblePrimary = computed(() => visible(primaryItems))
const visibleOperations = computed(() => visible(operationItems))
const visibleAdmin = computed(() => visible(adminItems))

async function navigate(path: string) {
  await router.push(path)
  emit('navigate')
}
</script>

<template>
  <div class="side-navigation">
    <div class="brand-block">
      <div class="brand-mark" aria-hidden="true">原</div>
      <div>
        <strong>原料台账系统</strong>
        <span>批次与包装管理</span>
      </div>
    </div>

    <nav aria-label="主导航" class="navigation-groups">
      <el-menu :default-active="route.path" @select="navigate">
        <el-menu-item v-for="item in visiblePrimary" :key="item.path" :index="item.path">
          <el-icon><component :is="item.icon" /></el-icon>
          <span>{{ item.label }}</span>
        </el-menu-item>
      </el-menu>

      <div class="navigation-caption">业务与查询</div>
      <el-menu :default-active="route.path" @select="navigate">
        <el-menu-item v-for="item in visibleOperations" :key="item.path" :index="item.path">
          <el-icon><component :is="item.icon" /></el-icon>
          <span>{{ item.label }}</span>
        </el-menu-item>
      </el-menu>

      <template v-if="visibleAdmin.length">
        <div class="navigation-caption">管理</div>
        <el-menu :default-active="route.path" @select="navigate">
          <el-menu-item v-for="item in visibleAdmin" :key="item.path" :index="item.path">
            <el-icon><component :is="item.icon" /></el-icon>
            <span>{{ item.label }}</span>
          </el-menu-item>
        </el-menu>
      </template>
    </nav>

    <div class="sidebar-note">
      <span class="sidebar-note__line" aria-hidden="true"></span>
      <span>账实一致 · 全程可追溯</span>
    </div>
  </div>
</template>

<style scoped>
.side-navigation {
  display: flex;
  flex-direction: column;
  height: 100%;
  background: #fff;
}

.brand-block {
  display: flex;
  align-items: center;
  gap: 12px;
  min-height: 72px;
  padding: 16px 20px;
  border-bottom: 1px solid var(--border-color);
}

.brand-mark {
  display: grid;
  place-items: center;
  width: 36px;
  height: 36px;
  flex: 0 0 36px;
  border-radius: 4px;
  background: var(--color-primary);
  color: #fff;
  font-size: 19px;
  font-weight: 700;
}

.brand-block strong,
.brand-block span {
  display: block;
}

.brand-block strong {
  color: var(--text-strong);
  font-size: 16px;
  letter-spacing: 0.02em;
}

.brand-block span {
  margin-top: 4px;
  color: var(--text-muted);
  font-size: 12px;
}

.navigation-groups {
  flex: 1;
  overflow-y: auto;
  padding: 12px 8px;
}

.navigation-caption {
  padding: 16px 12px 4px;
  color: var(--text-muted);
  font-size: 12px;
  font-weight: 600;
}

.el-menu {
  border-right: 0;
}

.el-menu-item {
  height: 44px;
  margin: 4px 0;
  border-radius: 4px;
  color: var(--text-regular);
}

.el-menu-item.is-active {
  background: var(--color-primary-soft);
  color: var(--color-primary-dark);
  font-weight: 600;
}

.el-menu-item.is-active::before {
  position: absolute;
  inset: 8px auto 8px 0;
  width: 3px;
  border-radius: 2px;
  background: var(--color-primary);
  content: '';
}

.sidebar-note {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 16px 20px;
  border-top: 1px solid var(--border-color);
  color: var(--text-muted);
  font-size: 12px;
}

.sidebar-note__line {
  width: 16px;
  height: 2px;
  background: var(--color-primary);
}
</style>
