<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import ConfigPanel from '../components/ConfigPanel.vue'
import InitialStockPanel from '../components/InitialStockPanel.vue'
import UserPanel from '../components/UserPanel.vue'
import { useAuthStore } from '../stores/auth'

type SettingsTab = 'configs' | 'users' | 'initial'
const auth = useAuthStore()
const canConfig = computed(() => auth.hasPermission('config.manage'))
const canUsers = computed(() => auth.hasPermission('user.manage'))
const canInitial = computed(() => auth.hasPermission('initial_stock.create'))
const availableTabs = computed<Array<{ name: SettingsTab; label: string }>>(() => [
  ...(canConfig.value ? [{ name: 'configs' as const, label: '系统配置' }] : []),
  ...(canUsers.value ? [{ name: 'users' as const, label: '用户管理' }] : []),
  ...(canInitial.value ? [{ name: 'initial' as const, label: '期初库存' }] : []),
])
const activeTab = ref<SettingsTab>(availableTabs.value[0]?.name || 'configs')
watch(availableTabs, (tabs) => {
  if (!tabs.some((tab) => tab.name === activeTab.value)) {
    activeTab.value = tabs[0]?.name || 'configs'
  }
})
</script>

<template>
  <div class="page">
    <div class="page-heading"><div class="page-heading__copy"><h1>系统设置</h1><p>按权限开放系统配置、用户管理与期初库存；配置写入、账号权限和期初初始化均由后端再次校验。</p></div></div>
    <el-empty v-if="!availableTabs.length" :image-size="64" description="当前账号没有系统配置、用户管理或期初初始化权限" />
    <el-tabs v-else v-model="activeTab" class="settings-tabs">
      <el-tab-pane v-if="canConfig" label="系统配置" name="configs"><ConfigPanel v-if="activeTab === 'configs'" /></el-tab-pane>
      <el-tab-pane v-if="canUsers" label="用户管理" name="users"><UserPanel v-if="activeTab === 'users'" /></el-tab-pane>
      <el-tab-pane v-if="canInitial" label="期初库存" name="initial"><InitialStockPanel v-if="activeTab === 'initial'" /></el-tab-pane>
    </el-tabs>
  </div>
</template>

<style scoped>.settings-tabs { margin-top: -8px; }</style>
