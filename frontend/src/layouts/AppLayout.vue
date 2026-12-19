<script setup lang="ts">
import { computed, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ArrowDown, Menu, SwitchButton, User } from '@element-plus/icons-vue'
import SideNavigation from '../components/SideNavigation.vue'
import { useAuthStore } from '../stores/auth'
import { roleLabel } from '../utils/labels'

const route = useRoute()
const router = useRouter()
const auth = useAuthStore()
const mobileNavigationOpen = ref(false)
const pageTitle = computed(() => route.meta.title || '原料台账')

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
          <div>
            <span class="topbar__eyebrow">原料管理 / 业务台账</span>
            <strong>{{ pageTitle }}</strong>
          </div>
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
      </header>

      <main id="main-content" class="app-main" tabindex="-1">
        <router-view />
      </main>
    </div>
  </div>
</template>

<style scoped>
.app-shell {
  min-height: 100vh;
}

.desktop-sidebar {
  position: fixed;
  inset: 0 auto 0 0;
  z-index: var(--z-sticky);
  width: 224px;
  border-right: 1px solid var(--border-color);
}

.app-workspace {
  min-width: 0;
  min-height: 100vh;
  margin-left: 224px;
}

.topbar {
  position: sticky;
  top: 0;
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

.topbar__context strong,
.topbar__eyebrow {
  display: block;
}

.topbar__context strong {
  margin-top: 2px;
  color: var(--text-strong);
  font-size: 17px;
}

.topbar__eyebrow {
  color: var(--text-muted);
  font-size: 11px;
  letter-spacing: 0.04em;
}

.mobile-menu-button {
  display: none;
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
  min-width: 0;
  padding: 24px;
}

@media (max-width: 960px) {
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

  .topbar__eyebrow,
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
