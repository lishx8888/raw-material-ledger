<script setup lang="ts">
import { useRouter } from 'vue-router'

const router = useRouter()
</script>

<template>
  <div class="page">
    <el-result icon="warning" title="无权访问该页面" sub-title="当前角色没有此页面的访问权限。前端路由仅用于改善体验，业务操作权限仍由后端校验。">
      <template #extra>
        <el-button type="primary" @click="router.replace('/dashboard')">返回工作台</el-button>
      </template>
    </el-result>
  </div>
</template>
