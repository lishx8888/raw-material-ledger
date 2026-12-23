<script setup lang="ts">
import { computed } from 'vue'
import type { ReturnOrder } from '../types/api'
import { formatDate, formatDateTime, formatWeight } from '../utils/format'
import { packageStatusLabel, packageTagType } from '../utils/labels'
import { materialUnit } from '../utils/materials'

const props = defineProps<{ returnOrder: ReturnOrder }>()
const unit = computed(() => materialUnit(props.returnOrder.material))
</script>

<template>
  <div class="return-detail">
    <div class="detail-section__heading">
      <h3>退料信息</h3>
      <el-tag :type="returnOrder.pending_reentry ? 'warning' : 'success'" effect="plain">
        {{ returnOrder.pending_reentry ? '待补录' : '已完成' }}
      </el-tag>
    </div>
    <el-alert
      class="result-alert"
      :type="returnOrder.pending_reentry ? 'warning' : 'success'"
      :title="returnOrder.pending_reentry ? `退料单 ${returnOrder.order_no} 待补录，当前不计入库存` : `退料单 ${returnOrder.order_no} 已完成，余料归入批次 ${returnOrder.lot_number}`"
      show-icon
      :closable="false"
    />
    <el-descriptions :column="2" border size="small" class="return-descriptions">
      <el-descriptions-item label="退料单号">
        <span class="numeric break-text">{{ returnOrder.order_no }}</span>
      </el-descriptions-item>
      <el-descriptions-item label="退料时间">
        <span class="numeric">{{ formatDateTime(returnOrder.returned_at) }}</span>
      </el-descriptions-item>
      <el-descriptions-item label="原料">{{ returnOrder.material.code }} / {{ returnOrder.material.name }}</el-descriptions-item>
      <el-descriptions-item label="实际退料量">
        <span class="weight-value">{{ formatWeight(returnOrder.return_weight, unit) }} {{ unit }}</span>
      </el-descriptions-item>
      <el-descriptions-item label="退料人">
        <span>{{ returnOrder.operator_name }}</span>
        <span v-if="returnOrder.recorder_name && returnOrder.recorder_name !== returnOrder.operator_name" class="cell-secondary">录入：{{ returnOrder.recorder_name }}</span>
      </el-descriptions-item>
      <el-descriptions-item label="归集批次">{{ returnOrder.lot_number }}</el-descriptions-item>
      <el-descriptions-item label="余料包装">
        {{ returnOrder.returned_package ? `第 ${returnOrder.returned_package.package_no} 包` : '—' }}
      </el-descriptions-item>
      <el-descriptions-item label="余料状态">
        <el-tag
          v-if="returnOrder.returned_package"
          size="small"
          :type="packageTagType(returnOrder.returned_package.status)"
          effect="plain"
        >
          {{ packageStatusLabel(returnOrder.returned_package.status) }}
        </el-tag>
        <span v-else>—</span>
      </el-descriptions-item>
      <el-descriptions-item label="余料当前余量">
        <span v-if="returnOrder.returned_package" class="numeric">{{ formatWeight(returnOrder.returned_package.current_weight, unit) }} {{ unit }}</span>
        <span v-else>—</span>
      </el-descriptions-item>
      <el-descriptions-item label="批次有效期">
        <span class="numeric">{{ formatDate(returnOrder.expiry_date) }}</span>
      </el-descriptions-item>
      <el-descriptions-item label="退料备注" :span="2">{{ returnOrder.remark || '—' }}</el-descriptions-item>
      <el-descriptions-item label="退料请求标识" :span="2">
        <span class="numeric break-text">{{ returnOrder.request_id }}</span>
      </el-descriptions-item>
    </el-descriptions>
  </div>
</template>

<style scoped>
.break-text {
  overflow-wrap: anywhere;
  word-break: break-all;
}

:deep(.return-descriptions .el-descriptions__label) {
  width: 112px;
  color: var(--text-muted);
}

@media (max-width: 640px) {
  :deep(.return-descriptions .el-descriptions__label) {
    width: 92px;
  }

  :deep(.return-descriptions .el-descriptions__cell) {
    min-width: 0;
    overflow-wrap: anywhere;
  }
}
</style>
