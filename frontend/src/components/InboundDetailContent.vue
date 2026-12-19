<script setup lang="ts">
import { computed } from 'vue'
import type { InboundDetail } from '../types/api'
import { formatDate, formatDateTime, formatWeight } from '../utils/format'
import {
  inboundStatusLabel,
  lotStatusLabel,
  packagingCountLabel,
  packagingCountTagType,
} from '../utils/labels'
import PackageTable from './PackageTable.vue'

const props = defineProps<{ detail: InboundDetail }>()
const sampledPackageNo = computed(() => {
  if (!props.detail.sample) return null
  return props.detail.packages.find((item) => item.id === props.detail.sample?.package_id)?.package_no ?? null
})
</script>

<template>
  <div class="inbound-detail-content">
    <section class="detail-section">
      <div class="detail-section__heading">
        <h3>单据与批次</h3>
        <el-tag :type="detail.status === 'COMPLETED' ? 'success' : 'warning'" effect="plain">
          {{ inboundStatusLabel(detail.status) }}
        </el-tag>
      </div>
      <el-descriptions :column="2" border size="small" class="detail-descriptions">
        <el-descriptions-item label="入库单号"><span class="numeric">{{ detail.order_no }}</span></el-descriptions-item>
        <el-descriptions-item label="入库时间"><span class="numeric">{{ formatDateTime(detail.received_at) }}</span></el-descriptions-item>
        <el-descriptions-item label="原料">{{ detail.material.code }} / {{ detail.material.name }}</el-descriptions-item>
        <el-descriptions-item label="包装类型">
          <el-tag :type="packagingCountTagType(detail.package_count)" effect="plain" size="small">
            {{ packagingCountLabel(detail.package_count) }}
          </el-tag>
          <span class="muted-text">（按包装数量：1 为单独包装，大于 1 为整包装）</span>
        </el-descriptions-item>
        <el-descriptions-item label="原料/包材批号">{{ detail.lot_number }}</el-descriptions-item>
        <el-descriptions-item label="批次状态">{{ lotStatusLabel(detail.lot_status) }}</el-descriptions-item>
        <el-descriptions-item label="供应商">{{ detail.supplier || '—' }}</el-descriptions-item>
        <el-descriptions-item label="生产日期">{{ formatDate(detail.production_date) }}</el-descriptions-item>
        <el-descriptions-item label="有效期">{{ formatDate(detail.expiry_date) }}</el-descriptions-item>
        <el-descriptions-item label="包装规格（kg/包）">
          <span class="weight-value">{{ formatWeight(detail.package_weight) }} kg/包</span>
        </el-descriptions-item>
        <el-descriptions-item label="包装数量">{{ detail.package_count }} 包</el-descriptions-item>
        <el-descriptions-item label="入库总重量">
          <span class="weight-value">{{ formatWeight(detail.total_weight) }} kg</span>
        </el-descriptions-item>
        <el-descriptions-item label="批次当前余量">
          <span class="weight-value">{{ formatWeight(detail.current_weight) }} kg</span>
        </el-descriptions-item>
        <el-descriptions-item label="入库操作人">{{ detail.operator_name }}</el-descriptions-item>
        <el-descriptions-item label="记录创建时间"><span class="numeric">{{ formatDateTime(detail.created_at) }}</span></el-descriptions-item>
        <el-descriptions-item label="备注" :span="2">{{ detail.remark || '—' }}</el-descriptions-item>
        <el-descriptions-item label="入库请求标识" :span="2">
          <span class="request-id numeric">{{ detail.request_id }}</span>
        </el-descriptions-item>
      </el-descriptions>
    </section>

    <section class="detail-section">
      <div class="detail-section__heading">
        <h3>包装明细</h3>
        <span class="muted-text">共 {{ detail.packages.length }} 包</span>
      </div>
      <PackageTable :packages="detail.packages" />
    </section>

    <section class="detail-section">
      <div class="detail-section__heading"><h3>取样信息</h3><el-tag v-if="detail.sample?.pending_reentry" type="warning">待补录</el-tag></div>
      <el-alert v-if="detail.sample?.pending_reentry" type="warning" title="该取样记录已暂停生效，补录入库后将自动恢复重算" show-icon :closable="false" />
      <el-descriptions v-if="detail.sample" :column="2" border size="small" class="detail-descriptions">
        <el-descriptions-item label="实际取样量">
          <span class="weight-value">{{ formatWeight(detail.sample.sample_weight) }} kg</span>
        </el-descriptions-item>
        <el-descriptions-item label="取样包装">
          {{ sampledPackageNo ? `第 ${sampledPackageNo} 包` : `包装 ID ${detail.sample.package_id}` }}
        </el-descriptions-item>
        <el-descriptions-item label="取样时间"><span class="numeric">{{ formatDateTime(detail.sample.sampled_at) }}</span></el-descriptions-item>
        <el-descriptions-item label="取样人">{{ detail.sample.operator_name }}</el-descriptions-item>
        <el-descriptions-item label="取样备注" :span="2">{{ detail.sample.remark || '—' }}</el-descriptions-item>
        <el-descriptions-item label="取样请求标识" :span="2">
          <span class="request-id numeric">{{ detail.sample.request_id }}</span>
        </el-descriptions-item>
      </el-descriptions>
      <el-empty v-else :image-size="64" description="该批次尚未取样" />
    </section>
  </div>
</template>

<style scoped>
.request-id {
  overflow-wrap: anywhere;
  word-break: break-all;
}

:deep(.detail-descriptions .el-descriptions__label) {
  width: 116px;
  color: var(--text-muted);
}

@media (max-width: 640px) {
  :deep(.detail-descriptions .el-descriptions__label) {
    width: 96px;
  }

  :deep(.detail-descriptions .el-descriptions__cell) {
    min-width: 0;
    overflow-wrap: anywhere;
  }
}
</style>
