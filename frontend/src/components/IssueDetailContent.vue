<script setup lang="ts">
import { computed } from 'vue'
import type { IssueRecord } from '../types/api'
import { formatDate, formatDateTime, formatWeight } from '../utils/format'
import { issueStatusLabel, issueTagType, packageStatusLabel, packageTagType } from '../utils/labels'
import { materialUnit } from '../utils/materials'
import WeightMetrics from './WeightMetrics.vue'

const props = defineProps<{ issue: IssueRecord }>()
const unit = computed(() => materialUnit(props.issue.material))
const returnUnit = computed(() => materialUnit(props.issue.return_order?.material || props.issue.material))
</script>

<template>
  <div class="issue-detail">
    <div class="detail-section__heading">
      <h3>领用单信息</h3>
      <el-tag :type="issue.pending_reentry ? 'warning' : issueTagType(issue.status)" effect="plain">{{ issue.pending_reentry ? '待补录' : issueStatusLabel(issue.status) }}</el-tag>
    </div>
    <el-alert v-if="issue.pending_reentry" type="warning" title="该领用已暂停生效，不计入库存；补齐正确的入库或取样后会自动恢复重算" show-icon :closable="false" style="margin-bottom: 16px" />
    <WeightMetrics :unit="unit" :items="[
      { label: '生产需求量 D', value: issue.requested_weight, tone: 'primary' },
      { label: '实际领取量 W', value: issue.actual_weight, tone: 'primary' },
      { label: '应退料量 R', value: issue.expected_return_weight, tone: 'warning' },
      { label: '已退料量', value: issue.returned_weight },
    ]" />
    <el-descriptions :column="2" border size="small" class="issue-descriptions">
      <el-descriptions-item label="领用单号" :span="2"><span class="numeric break-text">{{ issue.order_no }}</span></el-descriptions-item>
      <el-descriptions-item label="原料">{{ issue.material.code }} / {{ issue.material.name }}</el-descriptions-item>
      <el-descriptions-item label="领用人">{{ issue.applicant_name }}</el-descriptions-item>
      <el-descriptions-item label="过账人">{{ issue.issuer_name || '—' }}</el-descriptions-item>
      <el-descriptions-item label="领用时间"><span class="numeric">{{ formatDateTime(issue.issued_at) }}</span></el-descriptions-item>
      <el-descriptions-item label="创建时间"><span class="numeric">{{ formatDateTime(issue.created_at) }}</span></el-descriptions-item>
      <el-descriptions-item label="关闭时间"><span class="numeric">{{ formatDateTime(issue.closed_at) }}</span></el-descriptions-item>
      <el-descriptions-item label="备注" :span="2">{{ issue.remark || '—' }}</el-descriptions-item>
      <el-descriptions-item label="请求标识" :span="2"><span class="numeric break-text">{{ issue.request_id }}</span></el-descriptions-item>
    </el-descriptions>

    <section class="detail-section">
      <div class="detail-section__heading"><h3>包装领用顺序</h3><span class="muted-text">按实际消耗顺序排列，明细显示实际选中的同名原料编码与批次规格</span></div>
      <el-table :data="issue.packages" row-key="package_id" size="small" max-height="420">
        <el-table-column prop="sequence_no" label="顺序" width="64" align="center" />
        <el-table-column label="原料 / 规格" min-width="170">
          <template #default="{ row }">
            <span class="cell-primary">{{ row.material_code }} / {{ row.material_name }}</span>
            <span class="cell-secondary">{{ formatWeight(row.package_weight, unit) }} {{ unit }}/包</span>
          </template>
        </el-table-column>
        <el-table-column prop="lot_number" label="批次" min-width="136" />
        <el-table-column label="有效期" width="112"><template #default="{ row }"><span class="numeric">{{ formatDate(row.expiry_date) }}</span></template></el-table-column>
        <el-table-column label="包装" width="88"><template #default="{ row }">第 {{ row.package_no }} 包</template></el-table-column>
        <el-table-column :label="`领用数量（${unit}）`" width="136" align="right"><template #default="{ row }"><span class="weight-value">{{ formatWeight(row.weight, unit) }}</span></template></el-table-column>
        <el-table-column :label="`当前余量（${unit}）`" width="136" align="right"><template #default="{ row }"><span class="numeric">{{ formatWeight(row.current_weight, unit) }}</span></template></el-table-column>
        <el-table-column label="状态" width="92" align="center"><template #default="{ row }"><el-tag size="small" :type="packageTagType(row.status)" effect="plain">{{ packageStatusLabel(row.status) }}</el-tag></template></el-table-column>
        <el-table-column label="开封" width="76" align="center"><template #default="{ row }">{{ row.opened ? '已开封' : '未开封' }}</template></el-table-column>
        <template #empty><div class="empty-hint">暂无包装明细</div></template>
      </el-table>
    </section>

    <section class="detail-section">
      <div class="detail-section__heading"><h3>退料记录</h3></div>
      <template v-if="issue.return_order">
        <el-alert :type="issue.return_order.pending_reentry ? 'warning' : 'success'" :title="issue.return_order.pending_reentry ? `退料单 ${issue.return_order.order_no} 待补录，当前不计入库存` : `退料单 ${issue.return_order.order_no} 已完成，余料归入批次 ${issue.return_order.lot_number}`" show-icon :closable="false" />
        <el-descriptions :column="2" border size="small" class="issue-descriptions return-descriptions">
          <el-descriptions-item label="实际退料量"><span class="weight-value">{{ formatWeight(issue.return_order.return_weight, returnUnit) }} {{ returnUnit }}</span></el-descriptions-item>
          <el-descriptions-item label="退料时间"><span class="numeric">{{ formatDateTime(issue.return_order.returned_at) }}</span></el-descriptions-item>
          <el-descriptions-item label="退料人">
            <span>{{ issue.return_order.operator_name }}</span>
            <span v-if="issue.return_order.recorder_name && issue.return_order.recorder_name !== issue.return_order.operator_name" class="cell-secondary">录入：{{ issue.return_order.recorder_name }}</span>
          </el-descriptions-item>
          <el-descriptions-item label="归集批次">{{ issue.return_order.lot_number }}</el-descriptions-item>
          <el-descriptions-item label="余料包装">{{ issue.return_order.returned_package ? `第 ${issue.return_order.returned_package.package_no} 包` : '—' }}</el-descriptions-item>
          <el-descriptions-item label="余料状态">{{ issue.return_order.returned_package ? packageStatusLabel(issue.return_order.returned_package.status) : '—' }}</el-descriptions-item>
          <el-descriptions-item label="批次有效期"><span class="numeric">{{ formatDate(issue.return_order.expiry_date) }}</span></el-descriptions-item>
          <el-descriptions-item label="退料备注">{{ issue.return_order.remark || '—' }}</el-descriptions-item>
          <el-descriptions-item label="退料请求标识" :span="2"><span class="numeric break-text">{{ issue.return_order.request_id }}</span></el-descriptions-item>
        </el-descriptions>
      </template>
      <el-empty v-else :image-size="64" description="该领用单尚未完成退料" />
    </section>
  </div>
</template>

<style scoped>
.issue-descriptions { margin-top: 16px; }
.return-descriptions { margin-top: 12px; }
.break-text { overflow-wrap: anywhere; word-break: break-all; }
</style>
