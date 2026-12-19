<script setup lang="ts">
import { ref } from 'vue'
import ConfigPanel from '../components/ConfigPanel.vue'
import InitialStockPanel from '../components/InitialStockPanel.vue'
import UserPanel from '../components/UserPanel.vue'

const activeTab = ref<'configs' | 'users' | 'initial'>('configs')
</script>

<template>
  <div class="page">
    <div class="page-heading"><div class="page-heading__copy"><h1>系统设置</h1><p>仅限系统管理员访问；配置、账号权限和期初初始化均由后端再次校验。</p></div></div>
    <el-alert type="warning" title="期初库存只用于上线初始化，不是日常入库入口；请先在独立核对完成后录入真实包装余量。" show-icon :closable="false" />
    <el-tabs v-model="activeTab" class="settings-tabs">
      <el-tab-pane label="系统配置" name="configs"><ConfigPanel v-if="activeTab === 'configs'" /></el-tab-pane>
      <el-tab-pane label="用户管理" name="users"><UserPanel v-if="activeTab === 'users'" /></el-tab-pane>
      <el-tab-pane label="期初库存" name="initial"><InitialStockPanel v-if="activeTab === 'initial'" /></el-tab-pane>
    </el-tabs>
  </div>
</template>

<style scoped>.settings-tabs { margin-top: -8px; }</style>
