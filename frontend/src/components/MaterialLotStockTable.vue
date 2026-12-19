<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { fetchStockLots } from '../api/operations'
import type { StockLot } from '../types/api'
import { getErrorMessage } from '../utils/errors'
import { formatDate, formatDateTime, formatWeight, sumWeights } from '../utils/format'
import { lotStatusLabel, packagingCountLabel, packagingCountTagType } from '../utils/labels'

const props = defineProps<{ materialId?: number; materialName?: string; refreshToken?: string | number }>()

const lots = ref<StockLot[]>([])
const loading = ref(false)
const error = ref('')
let sequence = 0

const sortedLots = computed(() =>
  [...lots.value].sort((left, right) => {
    const leftTime = left.received_at || '9999-12-31T00:00:00'
    const rightTime = right.received_at || '9999-12-31T00:00:00'
    if (leftTime !== rightTime) return leftTime < rightTime ? -1 : 1
    return left.id - right.id
  }),
)
const totalStock = computed(() => sumWeights(sortedLots.value.map((lot) => lot.stock_weight)))
const activeLotCount = computed(() => sortedLots.value.filter((lot) => lot.status === 'ACTIVE').length)
const showMaterialCode = computed(() => new Set(sortedLots.value.map((lot) => lot.material.code)).size > 1)

async function load() {
  const current = ++sequence
  loading.value = true
  error.value = ''
  try {
    const result = await fetchStockLots({ material_id: props.materialId, material_name: props.materialName })
    if (current === sequence) lots.value = result
  } catch (reason) {
    if (current === sequence) error.value = getErrorMessage(reason, '批号明细加载失败')
  } finally {
    if (current === sequence) loading.value = false
  }
}

watch(
  () => [props.materialId, props.materialName, props.refreshToken],
  () => {
    void load()
  },
  { immediate: true },
)
</script>

<template>
  <div class="lot-stock-panel">
    <div class="lot-stock-panel__head">
      <span>{{ materialName ? '批号明细：相同原料名称下各编码的批次按入库时间先后列示，库存合计统一计入上方原料行。' : '批号明细：同一原料下各批次按入库时间先后列示，库存合计仍计入上方原料行。' }}</span>
      <span v-if="!loading && !error" class="numeric">
        共 {{ sortedLots.length }} 个批次<template v-if="activeLotCount">（可领用 {{ activeLotCount }} 个）</template>，批次库存合计 {{ formatWeight(totalStock) }} kg
      </span>
    </div>
    <el-alert v-if="error" type="error" :title="error" show-icon :closable="false">
      <el-button text type="primary" @click="load">重新加载</el-button>
    </el-alert>
    <div v-else v-loading="loading" class="lot-stock-panel__body">
      <el-table :data="sortedLots" row-key="id" size="small" stripe>
        <el-table-column label="批号" min-width="124" fixed="left">
          <template #default="{ row }"><span class="cell-primary">{{ row.lot_number }}</span></template>
        </el-table-column>
        <el-table-column v-if="showMaterialCode" label="原料编码" width="104">
          <template #default="{ row }"><span class="cell-primary">{{ row.material.code }}</span></template>
        </el-table-column>
        <el-table-column label="包装类型" width="100" align="center">
          <template #default="{ row }">
            <el-tag :type="packagingCountTagType(row.package_count)" effect="plain" size="small">
              {{ packagingCountLabel(row.package_count) }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="批次状态" width="92" align="center">
          <template #default="{ row }">
            <el-tag :type="row.status === 'ACTIVE' ? 'success' : row.status === 'PENDING_SAMPLE' ? 'warning' : 'info'" effect="plain" size="small">
              {{ lotStatusLabel(row.status) }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="包装规格（kg/包）" width="156" align="right">
          <template #default="{ row }">
            <span class="numeric">{{ formatWeight(row.package_weight) }} kg/包</span>
          </template>
        </el-table-column>
        <el-table-column prop="package_count" label="包装数量" width="88" align="right" />
        <el-table-column label="入库时间" width="148">
          <template #default="{ row }">
            <span class="numeric">{{ row.received_at ? formatDateTime(row.received_at) : '未关联入库单' }}</span>
          </template>
        </el-table-column>
        <el-table-column label="有效期" width="104">
          <template #default="{ row }"><span class="numeric">{{ formatDate(row.expiry_date) }}</span></template>
        </el-table-column>
        <el-table-column label="可用（kg）" width="108" align="right">
          <template #default="{ row }"><span class="numeric weight-available">{{ formatWeight(row.available_weight) }}</span></template>
        </el-table-column>
        <el-table-column label="待取样（kg）" width="112" align="right">
          <template #default="{ row }"><span class="numeric">{{ formatWeight(row.pending_sample_weight) }}</span></template>
        </el-table-column>
        <el-table-column label="过期（kg）" width="100" align="right">
          <template #default="{ row }"><span class="numeric">{{ formatWeight(row.expired_weight) }}</span></template>
        </el-table-column>
        <el-table-column label="批次库存（kg）" width="120" align="right">
          <template #default="{ row }"><span class="numeric weight-total">{{ formatWeight(row.stock_weight) }}</span></template>
        </el-table-column>
        <el-table-column label="供应商" min-width="120" show-overflow-tooltip>
          <template #default="{ row }">{{ row.supplier || '—' }}</template>
        </el-table-column>
        <template #empty><div class="empty-hint">{{ materialName ? '该原料名称下暂无批次库存记录' : '该原料暂无批次库存记录' }}</div></template>
      </el-table>
    </div>
  </div>
</template>

<style scoped>
.lot-stock-panel {
  padding: 8px 16px 12px;
}

.lot-stock-panel__head {
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  gap: 4px 16px;
  margin-bottom: 8px;
  color: var(--text-muted);
  font-size: 12px;
}

.weight-available {
  color: var(--color-primary-dark);
  font-weight: 600;
}

.weight-total {
  font-weight: 600;
}
</style>
