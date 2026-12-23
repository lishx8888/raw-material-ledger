<script setup lang="ts">
import type { IssueRecord } from '../types/api'
import { formatDateTime, formatWeight } from '../utils/format'
import { issueStatusLabel, issueTagType } from '../utils/labels'
import { materialUnit } from '../utils/materials'

defineProps<{ rows: IssueRecord[]; loading?: boolean; height?: string | number; lotMode?: boolean }>()
const emit = defineEmits<{ detail: [row: IssueRecord] }>()

function lotSummary(row: IssueRecord): string {
  return [...new Set(row.packages.map((item) => item.lot_number))].join('、') || '—'
}
function materialCodes(row: IssueRecord): string {
  const codes = [...new Set(row.packages.map((item) => item.material_code).filter(Boolean))]
  return codes.length ? codes.join('、') : row.material.code
}
</script>

<template>
  <el-table v-loading="loading" :data="rows" row-key="id" stripe :height="height">
    <el-table-column v-if="!lotMode" label="领用单号" min-width="176" fixed="left" show-overflow-tooltip>
      <template #default="{ row }"><span class="cell-primary numeric">{{ row.order_no }}</span><span class="cell-secondary">{{ formatDateTime(row.issued_at || row.created_at) }}</span></template>
    </el-table-column>
    <el-table-column label="原料名称 / 编码" min-width="146" :fixed="lotMode ? 'left' : undefined" show-overflow-tooltip><template #default="{ row }"><span class="cell-primary">{{ row.material.name }}</span><span class="cell-secondary">编码：{{ materialCodes(row) }}</span></template></el-table-column>
    <el-table-column v-if="lotMode" label="批号" min-width="140" show-overflow-tooltip>
      <template #default="{ row }"><span class="cell-primary numeric">{{ lotSummary(row) }}</span><span class="cell-secondary numeric">{{ formatDateTime(row.issued_at || row.created_at) }}</span></template>
    </el-table-column>
    <el-table-column label="状态" width="88" align="center"><template #default="{ row }"><el-tag :type="row.pending_reentry ? 'warning' : issueTagType(row.status)" effect="plain">{{ row.pending_reentry ? '待补录' : issueStatusLabel(row.status) }}</el-tag></template></el-table-column>
    <el-table-column label="需求 D" width="124" align="right"><template #default="{ row }"><span class="numeric">{{ formatWeight(row.requested_weight, materialUnit(row.material)) }} {{ materialUnit(row.material) }}</span></template></el-table-column>
    <el-table-column label="领取 W" width="124" align="right"><template #default="{ row }"><span class="weight-value">{{ formatWeight(row.actual_weight, materialUnit(row.material)) }} {{ materialUnit(row.material) }}</span></template></el-table-column>
    <el-table-column label="应退 R" width="124" align="right"><template #default="{ row }"><span class="weight-value">{{ formatWeight(row.expected_return_weight, materialUnit(row.material)) }} {{ materialUnit(row.material) }}</span></template></el-table-column>
    <el-table-column label="已退" width="112" align="right"><template #default="{ row }"><span class="numeric">{{ formatWeight(row.returned_weight, materialUnit(row.material)) }} {{ materialUnit(row.material) }}</span></template></el-table-column>
    <el-table-column v-if="!lotMode" label="批次明细" min-width="140" show-overflow-tooltip><template #default="{ row }">{{ lotSummary(row) }}</template></el-table-column>
    <el-table-column prop="applicant_name" label="领用人" width="96" />
    <el-table-column label="操作" width="212" fixed="right" align="center">
      <template #default="{ row }"><div class="inline-actions"><slot name="actions" :row="row"><el-button text type="primary" @click="emit('detail', row)">详情</el-button></slot></div></template>
    </el-table-column>
    <template #empty><div class="empty-hint">暂无领用记录</div></template>
  </el-table>
</template>
