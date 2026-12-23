<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { deleteLot, fetchStockLots } from '../api/operations'
import type { StockLot } from '../types/api'
import { getErrorMessage } from '../utils/errors'
import { formatDate, formatDateTime, formatWeight } from '../utils/format'

const props = defineProps<{ materialId?: number; materialName?: string; refreshToken?: string | number; allowDelete?: boolean }>()
const emit = defineEmits<{ changed: [] }>()

const lots = ref<StockLot[]>([])
const loading = ref(false)
const error = ref('')
const removingLotId = ref<number | null>(null)
let sequence = 0

const sortedLots = computed(() =>
  [...lots.value]
    .filter((lot) => Number(lot.stock_weight) > 0)
    .sort((left, right) => {
      const leftTime = left.received_at || '9999-12-31T00:00:00'
      const rightTime = right.received_at || '9999-12-31T00:00:00'
      if (leftTime !== rightTime) return leftTime < rightTime ? -1 : 1
      return left.id - right.id
    }),
)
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

async function removeOrphanLot(lot: StockLot) {
  if (!props.allowDelete || !lot.pending_reentry) return
  try {
    await ElMessageBox.confirm(
      `将删除残留批次 ${lot.lot_number} 及其空包装记录（原入库单已删除）。仅当该批次没有取样、库存流水和退料记录时允许删除。`,
      '确认删除残留批次',
      { confirmButtonText: '物理删除', cancelButtonText: '取消', type: 'warning', confirmButtonClass: 'el-button--danger' },
    )
  } catch {
    return
  }
  removingLotId.value = lot.id
  try {
    const result = await deleteLot(lot.id)
    ElMessage.success(result.message)
    await load()
    emit('changed')
  } catch (reason) {
    ElMessage.error(getErrorMessage(reason, '删除残留批次失败'))
  } finally {
    removingLotId.value = null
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
      <span>{{ materialName ? '批号明细：仅显示库存余量不为 0 的批次，按入库时间先后列示。' : '批号明细：仅显示库存余量不为 0 的批次，按入库时间先后列示。' }}</span>
      <span v-if="!loading && !error" class="numeric">共 {{ sortedLots.length }} 个批次</span>
    </div>
    <el-alert v-if="error" type="error" :title="error" show-icon :closable="false">
      <el-button text type="primary" @click="load">重新加载</el-button>
    </el-alert>
    <div v-else v-loading="loading" class="lot-stock-panel__body">
      <el-table :data="sortedLots" row-key="id" size="small" stripe>
        <el-table-column label="批号" min-width="170" fixed="left">
          <template #default="{ row }">
            <span class="cell-primary">{{ row.lot_number }}</span>
            <span v-if="row.pending_reentry" class="cell-secondary">{{ row.pending_order_no ? `原入库单 ${row.pending_order_no} 已删除` : '原入库单已删除' }}</span>
          </template>
        </el-table-column>
        <el-table-column v-if="showMaterialCode" label="原料编码" width="104">
          <template #default="{ row }"><span class="cell-primary">{{ row.material.code }}</span></template>
        </el-table-column>
        <el-table-column label="包装规格（kg/包）" width="156" align="right">
          <template #default="{ row }">
            <span class="numeric">{{ formatWeight(row.package_weight) }} kg/包</span>
          </template>
        </el-table-column>
        <el-table-column prop="package_count" label="包装数量（包）" width="120" align="right" />
        <el-table-column label="入库时间" width="148">
          <template #default="{ row }">
            <span class="numeric">{{ row.received_at ? formatDateTime(row.received_at) : '未关联入库单' }}</span>
          </template>
        </el-table-column>
        <el-table-column label="生产日期 / 有效期" width="210">
          <template #default="{ row }">
            <span class="numeric">{{ formatDate(row.production_date) }} / {{ formatDate(row.expiry_date) }}</span>
          </template>
        </el-table-column>
        <el-table-column label="供应商" min-width="140" show-overflow-tooltip>
          <template #default="{ row }">{{ row.supplier || '—' }}</template>
        </el-table-column>
        <el-table-column v-if="allowDelete" label="操作" width="150" align="center" fixed="right">
          <template #default="{ row }">
            <el-button v-if="row.pending_reentry" text type="danger" :loading="removingLotId === row.id" @click="removeOrphanLot(row)">删除批次</el-button>
            <span v-else class="muted-text">请在入库管理删除</span>
          </template>
        </el-table-column>
        <template #empty><div class="empty-hint">{{ materialName ? '该原料名称下暂无库存余量不为 0 的批次' : '该原料暂无库存余量不为 0 的批次' }}</div></template>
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

</style>
