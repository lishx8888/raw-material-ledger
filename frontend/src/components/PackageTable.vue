<script setup lang="ts">
import type { PackageInfo } from '../types/api'
import { formatWeight, subtractWeight } from '../utils/format'
import { packageStatusLabel, packageTagType } from '../utils/labels'

withDefaults(
  defineProps<{
    packages: PackageInfo[]
    unit?: string
    selectable?: boolean
    selectedPackageId?: number | null
    sampleWeight?: string | null
    disabledPackageIds?: number[]
    maxHeight?: number
  }>(),
  {
    unit: 'kg',
    selectable: false,
    selectedPackageId: null,
    sampleWeight: null,
    disabledPackageIds: () => [],
    maxHeight: 420,
  },
)

const emit = defineEmits<{ 'update:selectedPackageId': [value: number] }>()
</script>

<template>
  <el-table :data="packages" row-key="id" :max-height="maxHeight" size="small">
    <el-table-column v-if="selectable" label="选择" width="60" align="center" fixed="left">
      <template #default="{ row }">
        <input
          class="package-radio"
          type="radio"
          name="sample-package"
          :checked="selectedPackageId === row.id"
          :disabled="disabledPackageIds.includes(row.id)"
          :aria-label="`选择第${row.package_no}号包装`"
          @change="emit('update:selectedPackageId', row.id)"
        />
      </template>
    </el-table-column>
    <el-table-column prop="package_no" label="包装编号" width="92">
      <template #default="{ row }"><span class="numeric">第 {{ row.package_no }} 包</span></template>
    </el-table-column>
    <el-table-column :label="`初始重量（${unit}）`" width="136" align="right">
      <template #default="{ row }"><span class="numeric">{{ formatWeight(row.initial_weight, unit) }}</span></template>
    </el-table-column>
    <el-table-column :label="`当前余量（${unit}）`" width="136" align="right">
      <template #default="{ row }"><span class="weight-value">{{ formatWeight(row.current_weight, unit) }}</span></template>
    </el-table-column>
    <el-table-column v-if="selectable" :label="`预计取样后（${unit}）`" width="152" align="right">
      <template #default="{ row }">
        <span v-if="selectedPackageId === row.id" class="weight-value expected-weight">
          {{ formatWeight(subtractWeight(row.current_weight, sampleWeight), unit) }}
        </span>
        <span v-else class="muted-text">—</span>
      </template>
    </el-table-column>
    <el-table-column label="包装状态" width="100" align="center">
      <template #default="{ row }">
        <el-tag :type="packageTagType(row.status)" effect="plain" size="small">
          {{ packageStatusLabel(row.status) }}
        </el-tag>
      </template>
    </el-table-column>
    <el-table-column label="开封" width="72" align="center">
      <template #default="{ row }">{{ row.opened ? '已开封' : '未开封' }}</template>
    </el-table-column>
    <template #empty><div class="empty-hint">暂无包装明细</div></template>
  </el-table>
</template>

<style scoped>
.package-radio {
  width: 16px;
  height: 16px;
  margin: 0;
  accent-color: var(--color-primary);
  cursor: pointer;
}

.package-radio:disabled {
  cursor: not-allowed;
}

.expected-weight {
  color: var(--color-primary-dark);
}
</style>
