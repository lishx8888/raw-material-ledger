<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { fetchTransactionVersions } from '../api/operations'
import type { LedgerEntry } from '../types/api'
import { getErrorMessage } from '../utils/errors'
import { formatDateTime, formatWeight } from '../utils/format'
import { materialUnit } from '../utils/materials'
import AsyncState from './AsyncState.vue'

const props = defineProps<{ modelValue: boolean; requestId: string; transactionNo: string }>()
const emit = defineEmits<{ 'update:modelValue': [value: boolean] }>()
const visible = computed({ get: () => props.modelValue, set: (value) => emit('update:modelValue', value) })
const rows = ref<LedgerEntry[]>([])
const loading = ref(false)
const error = ref('')

async function load() {
  if (!props.requestId || loading.value) return
  loading.value = true
  error.value = ''
  try { rows.value = await fetchTransactionVersions(props.requestId) }
  catch (reason) { error.value = getErrorMessage(reason, '流水版本链加载失败') }
  finally { loading.value = false }
}

watch(() => props.modelValue, (open) => {
  if (open) { rows.value = []; error.value = ''; void load() }
})
</script>

<template>
  <el-dialog v-model="visible" width="1080px" title="流水版本链" :close-on-click-modal="false">
    <el-alert type="info" title="默认台账只统计当前有效版本。此处展示自动重排前后的全部版本，旧版本不计入当前库存。" show-icon :closable="false" class="version-alert" />
    <div class="version-identity"><span>流水号：<strong class="numeric">{{ transactionNo }}</strong></span><span>请求标识：<strong class="numeric">{{ requestId }}</strong></span></div>
    <AsyncState :loading="loading" :error="error" :empty="!loading && !error && !rows.length" empty-text="未找到流水版本" loading-text="正在加载版本链…" @retry="load">
      <el-table :data="rows" row-key="id" size="small" stripe>
        <el-table-column type="expand">
          <template #default="{ row: entry }">
            <div class="version-packages">
              <el-table :data="entry.packages" size="small" border>
                <el-table-column prop="sequence_no" label="顺序" width="60" align="center" />
                <el-table-column prop="lot_number" label="批次" min-width="136" />
                <el-table-column label="包装" width="112"><template #default="{ row: item }">{{ item.package_no === null ? '无原包装' : `第 ${item.package_no} 包` }}</template></el-table-column>
                <el-table-column label="包装 ID" width="92" align="right"><template #default="{ row: item }">{{ item.package_id ?? '—' }}</template></el-table-column>
                <el-table-column :label="`初始重量（${materialUnit(entry.material)}）`" width="136" align="right"><template #default="{ row: item }">{{ formatWeight(item.initial_weight, materialUnit(entry.material)) }}</template></el-table-column>
                <el-table-column :label="`本版本数量（${materialUnit(entry.material)}）`" width="148" align="right"><template #default="{ row: item }"><span class="weight-value">{{ formatWeight(item.weight, materialUnit(entry.material)) }}</span></template></el-table-column>
              </el-table>
            </div>
          </template>
        </el-table-column>
        <el-table-column label="版本" width="82" align="center"><template #default="{ row }"><strong class="numeric">v{{ row.version_no }}</strong></template></el-table-column>
        <el-table-column label="状态" width="104" align="center"><template #default="{ row }"><el-tag :type="row.is_current ? 'success' : 'info'" effect="plain">{{ row.is_current ? '当前有效' : '历史版本' }}</el-tag></template></el-table-column>
        <el-table-column prop="action_name" label="动作" width="92" />
        <el-table-column label="数量 W / 流水量" width="184" align="right"><template #default="{ row }"><span class="weight-value">{{ formatWeight(row.quantity, materialUnit(row.material)) }} {{ materialUnit(row.material) }}</span></template></el-table-column>
        <el-table-column label="需求 D" width="142" align="right"><template #default="{ row }">{{ formatWeight(row.requested_weight, materialUnit(row.material)) }} {{ materialUnit(row.material) }}</template></el-table-column>
        <el-table-column label="应退 R" width="142" align="right"><template #default="{ row }">{{ formatWeight(row.expected_return_weight, materialUnit(row.material)) }} {{ materialUnit(row.material) }}</template></el-table-column>
        <el-table-column label="业务时间" width="164"><template #default="{ row }"><span class="numeric">{{ formatDateTime(row.occurred_at) }}</span></template></el-table-column>
        <el-table-column label="操作人" width="116">
          <template #default="{ row }">
            <span class="cell-primary">{{ row.operator_name }}</span>
            <span v-if="row.recorder_name && row.recorder_name !== row.operator_name" class="cell-secondary">录入：{{ row.recorder_name }}</span>
          </template>
        </el-table-column>
        <el-table-column label="重放批次" min-width="104"><template #default="{ row }"><span class="numeric">{{ row.replay_run_id ?? '原始记录' }}</span></template></el-table-column>
      </el-table>
    </AsyncState>
    <template #footer><span class="version-count">共 {{ rows.length }} 个版本，点击行首展开包装明细</span><el-button @click="visible = false">关闭</el-button></template>
  </el-dialog>
</template>

<style scoped>
.version-alert { margin-bottom: 12px; }
.version-identity { display: flex; flex-direction: column; gap: 4px; margin-bottom: 16px; color: var(--text-muted); font-size: 12px; }
.version-identity strong { color: var(--text-regular); overflow-wrap: anywhere; word-break: break-all; }
.version-packages { padding: 8px 16px 16px 48px; background: var(--surface-muted); }
.version-count { margin-right: 16px; color: var(--text-muted); font-size: 12px; }
</style>
