<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { Download, RefreshRight, Search } from '@element-plus/icons-vue'
import { ElMessage } from 'element-plus'
import dayjs from 'dayjs'
import { exportLedger, fetchLedger } from '../api/operations'
import type { LedgerEntry, LedgerFilters, Material, TransactionType } from '../types/api'
import { getBlobErrorMessage, getErrorMessage } from '../utils/errors'
import { formatDateTime, formatWeight } from '../utils/format'
import AsyncState from './AsyncState.vue'
import TransactionVersionsDialog from './TransactionVersionsDialog.vue'

const props = defineProps<{ materials: Material[] }>()
const rows = ref<LedgerEntry[]>([])
const loading = ref(false)
const exporting = ref(false)
const error = ref('')
const exportError = ref('')
const versionsOpen = ref(false)
const selectedTransaction = ref<LedgerEntry | null>(null)
const filters = reactive({
  dateRange: null as [string, string] | null,
  materialId: null as number | null,
  lotNumber: '',
  actionType: '' as '' | TransactionType,
  operatorId: null as number | null,
  operatorName: '',
  orderNo: '',
})
const hasFilters = computed(() => Boolean(filters.dateRange || filters.materialId || filters.lotNumber.trim() || filters.actionType || filters.operatorId || filters.operatorName.trim() || filters.orderNo.trim()))

function currentFilters(): LedgerFilters {
  return {
    date_from: filters.dateRange?.[0] || undefined,
    date_to: filters.dateRange?.[1] || undefined,
    material_id: filters.materialId || undefined,
    lot_number: filters.lotNumber.trim() || undefined,
    action_type: filters.actionType || undefined,
    operator_id: filters.operatorId || undefined,
    operator_name: filters.operatorName.trim() || undefined,
    order_no: filters.orderNo.trim() || undefined,
  }
}

async function load() {
  if (loading.value) return
  loading.value = true
  error.value = ''
  try { rows.value = await fetchLedger({ ...currentFilters(), limit: 200 }) }
  catch (reason) { error.value = getErrorMessage(reason, '台账流水加载失败') }
  finally { loading.value = false }
}

function reset() {
  filters.dateRange = null; filters.materialId = null; filters.lotNumber = ''; filters.actionType = ''
  filters.operatorId = null; filters.operatorName = ''; filters.orderNo = ''
  void load()
}

function lotSummary(row: LedgerEntry) { return [...new Set(row.packages.map((item) => item.lot_number))].join('、') || '—' }
function actionTag(type: TransactionType) {
  if (type === 'INBOUND' || type === 'RETURN') return 'success'
  if (type === 'EXPIRED') return 'danger'
  if (type === 'SAMPLE') return 'warning'
  return 'primary'
}

function openVersions(row: LedgerEntry) {
  selectedTransaction.value = row
  versionsOpen.value = true
}

async function downloadCsv() {
  if (exporting.value) return
  exporting.value = true
  exportError.value = ''
  try {
    const response = await exportLedger(currentFilters())
    const disposition = String(response.headers['content-disposition'] || '')
    const filename = /filename="?([^";]+)"?/.exec(disposition)?.[1] || `ledger_${dayjs().format('YYYYMMDD')}.csv`
    const url = URL.createObjectURL(response.data)
    const anchor = document.createElement('a')
    anchor.href = url
    anchor.download = filename
    document.body.appendChild(anchor)
    anchor.click()
    anchor.remove()
    URL.revokeObjectURL(url)
    const count = String(response.headers['x-export-row-count'] || '')
    const truncated = String(response.headers['x-export-truncated'] || '') === 'true'
    if (truncated) ElMessage.warning(`CSV 已导出${count ? ` ${count} 行` : ''}，已达到后端导出上限，请缩小筛选范围`)
    else ElMessage.success(`CSV 导出成功${count ? `，共 ${count} 行` : ''}`)
  } catch (reason) {
    exportError.value = await getBlobErrorMessage(reason, 'CSV 导出失败')
  } finally { exporting.value = false }
}

onMounted(load)
</script>

<template>
  <div class="ledger-panel">
    <section class="toolbar ledger-toolbar" aria-label="台账流水筛选">
      <div class="toolbar__field"><label for="ledger-date-start">发生日期</label><el-date-picker :id="['ledger-date-start', 'ledger-date-end']" v-model="filters.dateRange" type="daterange" value-format="YYYY-MM-DD" start-placeholder="开始日期" end-placeholder="结束日期" range-separator="至" style="width: 248px" /></div>
      <div class="toolbar__field"><label for="ledger-material">原料</label><el-select id="ledger-material" v-model="filters.materialId" clearable filterable placeholder="全部原料" style="width: 188px"><el-option v-for="item in props.materials" :key="item.id" :value="item.id" :label="`${item.code} / ${item.name}`" /></el-select></div>
      <div class="toolbar__field"><label for="ledger-lot">批号</label><el-input id="ledger-lot" v-model="filters.lotNumber" clearable placeholder="批次关键词" style="width: 144px" /></div>
      <div class="toolbar__field"><label for="ledger-action">动作类型</label><el-select id="ledger-action" v-model="filters.actionType" style="width: 128px"><el-option label="全部动作" value="" /><el-option label="原料入库" value="INBOUND" /><el-option label="取样" value="SAMPLE" /><el-option label="领用" value="ISSUE" /><el-option label="退料" value="RETURN" /><el-option label="过期" value="EXPIRED" /></el-select></div>
      <div class="toolbar__field"><label for="ledger-operator">操作人姓名</label><el-input id="ledger-operator" v-model="filters.operatorName" clearable placeholder="姓名关键词" style="width: 136px" /></div>
      <div class="toolbar__field"><label for="ledger-operator-id">操作人 ID</label><el-input-number id="ledger-operator-id" v-model="filters.operatorId" :min="1" :precision="0" :controls="false" placeholder="选填" style="width: 112px" /></div>
      <div class="toolbar__field"><label for="ledger-order">关联单号</label><el-input id="ledger-order" v-model="filters.orderNo" clearable placeholder="入库/领用/退料单号" style="width: 192px" @keyup.enter="load" /></div>
      <el-button type="primary" :icon="Search" :loading="loading" @click="load">查询</el-button><el-button :disabled="loading" @click="reset">重置</el-button>
      <el-button type="primary" plain :icon="Download" :loading="exporting" @click="downloadCsv">{{ exporting ? '正在导出…' : '导出当前筛选 CSV' }}</el-button>
    </section>
    <el-alert v-if="exportError" type="error" :title="exportError" show-icon :closable="false" />
    <el-alert v-if="error && rows.length" type="error" :title="`刷新失败：${error}，保留上次成功数据。`" show-icon :closable="false" />

    <AsyncState :loading="loading && !rows.length" :error="rows.length ? '' : error" :empty="!loading && !error && !rows.length" :empty-text="hasFilters ? '当前筛选条件下没有台账流水' : '暂无台账流水'" loading-text="正在加载库存流水…" @retry="load">
      <template #empty-action><el-button v-if="hasFilters" @click="reset">清除筛选</el-button></template>
      <section class="table-panel">
        <div class="table-panel__header"><span>当前有效库存流水（版本化）</span><el-button text :icon="RefreshRight" :loading="loading" @click="load">刷新</el-button></div>
        <el-table v-loading="loading" :data="rows" row-key="transaction_no" stripe>
          <el-table-column type="expand">
            <template #default="{ row }">
              <div class="ledger-expand">
                <div class="ledger-expand__meta"><span>流水号：<strong class="numeric">{{ row.transaction_no }}</strong></span><span>请求标识：<strong class="numeric">{{ row.request_id }}</strong></span><el-button class="version-link" text type="primary" @click="openVersions(row)">查看完整版本链</el-button></div>
                <el-table :data="row.packages" size="small" border>
                  <el-table-column prop="sequence_no" label="顺序" width="64" align="center" />
                  <el-table-column prop="lot_number" label="批次" min-width="144" />
                  <el-table-column label="批次 ID" prop="lot_id" width="88" align="right" />
                  <el-table-column label="包装" width="112"><template #default="{ row: item }">{{ item.package_no === null ? '无原包装' : `第 ${item.package_no} 包` }}</template></el-table-column>
                  <el-table-column label="包装 ID" width="104" align="right"><template #default="{ row: item }">{{ item.package_id ?? '—' }}</template></el-table-column>
                  <el-table-column label="数量（kg）" width="136" align="right"><template #default="{ row: item }"><span class="weight-value">{{ formatWeight(item.weight) }}</span></template></el-table-column>
                  <template #empty><div class="empty-hint">此流水无包装明细</div></template>
                </el-table>
              </div>
            </template>
          </el-table-column>
          <el-table-column label="动作" width="120"><template #default="{ row }"><el-tag :type="actionTag(row.transaction_type)" effect="plain">{{ row.action_name }}</el-tag><span class="cell-secondary numeric">{{ row.action_code }}</span></template></el-table-column>
          <el-table-column label="版本" width="76" align="center"><template #default="{ row }"><span class="numeric">v{{ row.version_no }}</span></template></el-table-column>
          <el-table-column label="原料" min-width="152"><template #default="{ row }"><span class="cell-primary">{{ row.material.code }}</span><span class="cell-secondary">{{ row.material.name }}</span></template></el-table-column>
          <el-table-column label="数量（kg）" width="132" align="right"><template #default="{ row }"><span class="weight-value">{{ formatWeight(row.quantity) }}</span></template></el-table-column>
          <el-table-column label="批次明细" min-width="160" show-overflow-tooltip><template #default="{ row }">{{ lotSummary(row) }}</template></el-table-column>
          <el-table-column label="包装数" width="80" align="right"><template #default="{ row }">{{ row.packages.length }}</template></el-table-column>
          <el-table-column prop="operator_name" label="操作人" width="104" />
          <el-table-column label="发生时间" width="164"><template #default="{ row }"><span class="numeric">{{ formatDateTime(row.occurred_at) }}</span></template></el-table-column>
          <el-table-column label="关联单号" min-width="180" show-overflow-tooltip><template #default="{ row }"><span class="numeric">{{ row.related_order_no || '—' }}</span></template></el-table-column>
          <el-table-column label="备注" min-width="160" show-overflow-tooltip><template #default="{ row }">{{ row.remark || '—' }}</template></el-table-column>
          <template #empty><div class="empty-hint">暂无台账流水</div></template>
        </el-table>
        <div class="table-panel__footer"><span>当前加载 {{ rows.length }} 条，点击行首展开多批次/包装明细</span><span>{{ rows.length >= 200 ? '已达单次查询上限，请缩小筛选范围' : 'CSV 由后端按当前全部筛选条件生成' }}</span></div>
      </section>
    </AsyncState>
    <TransactionVersionsDialog v-model="versionsOpen" :request-id="selectedTransaction?.request_id || ''" :transaction-no="selectedTransaction?.transaction_no || ''" />
  </div>
</template>

<style scoped>
.ledger-panel { display: flex; flex-direction: column; gap: 16px; }
.ledger-toolbar { align-items: flex-end; }
.ledger-expand { padding: 8px 16px 16px 48px; background: var(--surface-muted); }
.ledger-expand__meta { display: flex; flex-direction: column; gap: 4px; margin-bottom: 8px; color: var(--text-muted); font-size: 12px; }
.ledger-expand__meta strong { color: var(--text-regular); overflow-wrap: anywhere; word-break: break-all; }
.version-link { align-self: flex-start; margin-top: 4px; padding-left: 0; }
@media (max-width: 640px) { .ledger-expand { padding: 8px; } }
</style>
