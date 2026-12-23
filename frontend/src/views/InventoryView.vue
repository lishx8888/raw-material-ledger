<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { fetchMaterials } from '../api/resources'
import LedgerPanel from '../components/LedgerPanel.vue'
import type { Material } from '../types/api'
import { getErrorMessage } from '../utils/errors'

const materials = ref<Material[]>([])
const loading = ref(false)
const error = ref('')

async function loadMaterials() {
  if (loading.value) return
  loading.value = true
  error.value = ''
  try {
    materials.value = await fetchMaterials({ limit: 200 })
  } catch (reason) {
    error.value = getErrorMessage(reason, '原料选项加载失败')
  } finally {
    loading.value = false
  }
}

onMounted(loadMaterials)
</script>

<template>
  <div class="page">
    <div class="page-heading">
      <div class="page-heading__copy">
        <h1>库存台账</h1>
        <p>按单原料查看台账流水与库存剩余，日期从上到下由旧到新；导出 CSV 与页面格式一致。</p>
      </div>
    </div>
    <el-alert v-if="error" type="warning" :title="error" show-icon :closable="false" />
    <div v-if="loading" class="ledger-loading">正在加载原料选项…</div>
    <LedgerPanel v-else-if="materials.length" :materials="materials" />
    <el-empty v-else :image-size="64" description="暂无可查询的原料资料" />
  </div>
</template>

<style scoped>
.ledger-loading {
  padding: 24px;
  color: var(--text-muted);
  font-size: 13px;
  text-align: center;
}
</style>
