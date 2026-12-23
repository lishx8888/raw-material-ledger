<script setup lang="ts">
import { computed, ref } from 'vue'
import type { Component } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import {
  AlarmClock,
  ArrowDown,
  Box,
  Document,
  HomeFilled,
  Menu,
  OfficeBuilding,
  RefreshLeft,
  Search,
  Setting,
  ShoppingCart,
  SwitchButton,
  Upload,
  User,
} from '@element-plus/icons-vue'
import SideNavigation from '../components/SideNavigation.vue'
import { useIssueScope } from '../composables/useIssueScope'
import { useSupplierCategory } from '../composables/useSupplierCategory'
import { useAuthStore } from '../stores/auth'
import { roleLabel } from '../utils/labels'

const route = useRoute()
const router = useRouter()
const auth = useAuthStore()
const mobileNavigationOpen = ref(false)
const { scope: issueScope, setScope: setIssueScope, options: issueScopeOptions } = useIssueScope()
const {
  category: supplierCategory,
  setCategory: setSupplierCategory,
  options: supplierCategoryOptions,
} = useSupplierCategory()
const materialScopeRoutes = new Set(['inbounds', 'sampling', 'issues', 'returns', 'expiry', 'inventory'])
const showIssueScope = computed(() => materialScopeRoutes.has(String(route.name || '')))
const showSupplierScope = computed(() => route.name === 'suppliers')
const pageTitle = computed(() => route.meta.title || '原料台账')
const pageIcons: Record<string, Component> = {
  dashboard: HomeFilled,
  materials: Box,
  suppliers: OfficeBuilding,
  employees: User,
  inbounds: Upload,
  sampling: Search,
  issues: ShoppingCart,
  returns: RefreshLeft,
  inventory: Document,
  expiry: AlarmClock,
  settings: Setting,
}
const pageIcon = computed(() => pageIcons[String(route.name || '')] || Document)

async function logout() {
  auth.logout()
  await router.replace({ name: 'login' })
}
</script>

<template>
  <div class="app-shell">
    <a class="skip-link" href="#main-content">跳至主内容</a>

    <aside class="desktop-sidebar">
      <SideNavigation />
    </aside>

    <el-drawer
      v-model="mobileNavigationOpen"
      class="mobile-navigation-drawer"
      direction="ltr"
      size="248px"
      :with-header="false"
    >
      <SideNavigation @navigate="mobileNavigationOpen = false" />
    </el-drawer>

    <div class="app-workspace">
      <header class="topbar">
        <div class="topbar__context">
          <el-button
            class="mobile-menu-button"
            text
            :icon="Menu"
            aria-label="打开主导航"
            @click="mobileNavigationOpen = true"
          />
          <div class="topbar__title">
            <el-icon class="topbar__title-icon"><component :is="pageIcon" /></el-icon>
            <span class="topbar__eyebrow">{{ pageTitle }}</span>
          </div>
        </div>

        <div class="topbar__actions">
          <div v-if="showSupplierScope" class="topbar-type-switch" role="group" aria-label="供应商列表类别筛选">
            <button
              v-for="option in supplierCategoryOptions"
              :key="option.value"
              type="button"
              class="topbar-type-button"
              :class="{ 'is-active': supplierCategory === option.value }"
              :aria-pressed="supplierCategory === option.value"
              @click="setSupplierCategory(option.value)"
            >
              {{ option.label }}
            </button>
          </div>
          <div v-if="showIssueScope" class="topbar-type-switch" role="group" aria-label="物料类型">
            <button
              v-for="option in issueScopeOptions"
              :key="option.value"
              type="button"
              class="topbar-type-button"
              :class="{ 'is-active': issueScope === option.value }"
              :aria-pressed="issueScope === option.value"
              @click="setIssueScope(option.value)"
            >
              {{ option.label }}
            </button>
          </div>
          <el-dropdown trigger="click" @command="logout">
            <button class="user-menu-trigger" type="button" aria-label="打开当前用户菜单">
              <span class="user-avatar" aria-hidden="true"><el-icon><User /></el-icon></span>
              <span class="user-summary">
                <strong>{{ auth.user?.full_name }}</strong>
                <small>{{ roleLabel(auth.user?.role) }}</small>
              </span>
              <el-icon class="user-menu-arrow"><ArrowDown /></el-icon>
            </button>
            <template #dropdown>
              <el-dropdown-menu>
                <el-dropdown-item disabled>
                  {{ auth.user?.username }} · {{ roleLabel(auth.user?.role) }}
                </el-dropdown-item>
                <el-dropdown-item divided command="logout" :icon="SwitchButton">
                  退出登录
                </el-dropdown-item>
              </el-dropdown-menu>
            </template>
          </el-dropdown>
        </div>
      </header>

      <main id="main-content" class="app-main" tabindex="-1">
        <router-view />
      </main>
    </div>
  </div>
</template>

<style scoped>
.app-shell {
  height: 100vh;
  overflow: hidden;
}

.desktop-sidebar {
  position: fixed;
  inset: 0 auto 0 0;
  z-index: var(--z-sticky);
  width: 224px;
  border-right: 1px solid var(--border-color);
}

.app-workspace {
  display: flex;
  flex-direction: column;
  min-width: 0;
  height: 100vh;
  margin-left: 224px;
  overflow: hidden;
}

.topbar {
  position: relative;
  flex: 0 0 auto;
  z-index: var(--z-sticky);
  display: flex;
  align-items: center;
  justify-content: space-between;
  min-height: 64px;
  padding: 8px 24px;
  border-bottom: 1px solid var(--border-color);
  background: #fff;
}

.topbar__context {
  display: flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
}

.topbar__title {
  display: flex;
  align-items: center;
  gap: 10px;
  min-width: 0;
}

.topbar__title-icon {
  display: grid;
  place-items: center;
  width: 28px;
  height: 28px;
  flex: 0 0 28px;
  border-radius: 4px;
  background: var(--color-primary-soft);
  color: var(--color-primary-dark);
  font-size: 16px;
}

.topbar__eyebrow {
  display: block;
  overflow: hidden;
  color: var(--text-strong);
  font-size: 16px;
  font-weight: 650;
  letter-spacing: 0.02em;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.mobile-menu-button {
  display: none;
}

.topbar__actions {
  display: flex;
  align-items: center;
  gap: 16px;
  margin-left: auto;
}

.topbar-type-switch {
  display: inline-flex;
  gap: 2px;
  padding: 3px;
  border: 1px solid var(--border-color);
  border-radius: 6px;
  background: var(--surface-muted);
}

.topbar-type-button {
  min-width: 78px;
  padding: 7px 14px;
  border: 0;
  border-radius: 4px;
  background: transparent;
  color: var(--text-regular);
  cursor: pointer;
  font-size: 13px;
  line-height: 1.2;
  transition: background 0.15s ease, color 0.15s ease;
}

.topbar-type-button:hover {
  background: #fff;
  color: var(--color-primary-dark);
}

.topbar-type-button.is-active {
  background: var(--color-primary);
  color: #fff;
  font-weight: 650;
}

.user-menu-trigger {
  display: flex;
  align-items: center;
  gap: 8px;
  min-height: 44px;
  padding: 4px 8px;
  border: 0;
  border-radius: 4px;
  background: transparent;
  color: var(--text-regular);
  cursor: pointer;
  text-align: left;
}

.user-menu-trigger:hover {
  background: var(--surface-muted);
}

.user-avatar {
  display: grid;
  place-items: center;
  width: 32px;
  height: 32px;
  border: 1px solid var(--border-color);
  border-radius: 4px;
  background: var(--surface-muted);
  color: var(--color-primary);
}

.user-summary strong,
.user-summary small {
  display: block;
}

.user-summary strong {
  color: var(--text-strong);
  font-size: 13px;
}

.user-summary small {
  margin-top: 2px;
  color: var(--text-muted);
  font-size: 11px;
}

.user-menu-arrow {
  color: var(--text-muted);
}

.app-main {
  display: flex;
  flex: 1 1 auto;
  flex-direction: column;
  min-width: 0;
  min-height: 0;
  padding: 16px 24px;
  overflow: hidden;
}

@media (max-width: 960px) {
  .topbar__actions {
    gap: 8px;
  }

  .topbar-type-button {
    min-width: 0;
    padding: 6px 9px;
    font-size: 12px;
  }

  .desktop-sidebar {
    display: none;
  }

  .app-workspace {
    margin-left: 0;
  }

  .mobile-menu-button {
    display: inline-flex;
  }
}

@media (max-width: 640px) {
  .topbar {
    padding: 8px 12px;
  }

  .user-summary small,
  .user-menu-arrow {
    display: none;
  }

  .user-summary strong {
    max-width: 88px;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  .app-main {
    padding: 16px 12px 24px;
  }
}
</style>
