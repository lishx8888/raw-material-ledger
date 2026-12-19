<script setup lang="ts">
import { RefreshRight, WarningFilled } from '@element-plus/icons-vue'

withDefaults(
  defineProps<{
    loading?: boolean
    error?: string
    empty?: boolean
    loadingText?: string
    emptyText?: string
    emptyDescription?: string
  }>(),
  {
    loading: false,
    error: '',
    empty: false,
    loadingText: '正在加载数据…',
    emptyText: '暂无数据',
    emptyDescription: '',
  },
)

const emit = defineEmits<{ retry: [] }>()
</script>

<template>
  <div v-if="loading" class="async-state" role="status" aria-live="polite">
    <el-skeleton :rows="4" animated />
    <p>{{ loadingText }}</p>
  </div>
  <div v-else-if="error" class="async-state async-state--error" role="alert">
    <el-icon :size="28"><WarningFilled /></el-icon>
    <strong>数据加载失败</strong>
    <p>{{ error }}</p>
    <el-button :icon="RefreshRight" @click="emit('retry')">重新加载</el-button>
  </div>
  <el-empty v-else-if="empty" :description="emptyText">
    <p v-if="emptyDescription" class="empty-description">{{ emptyDescription }}</p>
    <slot name="empty-action" />
  </el-empty>
  <slot v-else />
</template>

<style scoped>
.async-state {
  padding: 24px;
  background: #fff;
}

.async-state p {
  margin: 12px 0 0;
  color: var(--text-muted);
}

.async-state--error {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 8px;
  min-height: 240px;
  justify-content: center;
  border: 1px solid #e6b8bc;
  color: var(--color-danger);
  text-align: center;
}

.async-state--error p {
  max-width: 560px;
  margin: 0 0 8px;
  overflow-wrap: anywhere;
}

.async-state--error strong {
  font-size: 16px;
}

.empty-description {
  margin: 4px 0 0;
  color: var(--text-muted);
  font-size: 12px;
}
</style>
