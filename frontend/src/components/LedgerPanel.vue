<script setup lang="ts">
import { computed, nextTick, onMounted, reactive, ref, watch } from 'vue'
import { Download, RefreshRight, Search } from '@element-plus/icons-vue'
import { ElMessage } from 'element-plus'
import dayjs from 'dayjs'
import { exportLedger, fetchLatestLedgerMaterial, fetchLedger } from '../api/operations'
import { fetchConfigs } from '../api/resources'
import { ISSUE_SCOPE_LABELS, useIssueScope } from '../composables/useIssueScope'
import type { IssueMaterialScope, LatestLedgerMaterial, LedgerEntry, LedgerFilters, Material, TransactionType } from '../types/api'
import { getBlobErrorMessage, getErrorMessage } from '../utils/errors'
import { formatWeight } from '../utils/format'
import { materialInScope, materialUnit } from '../utils/materials'
import AsyncState from './AsyncState.vue'
import TransactionVersionsDialog from './TransactionVersionsDialog.vue'

interface LedgerTableInstance {
  $el?: HTMLElement
  setScrollTop?: (top?: number) => void
}

interface LedgerDisplayRow {
  key: string
  entry: LedgerEntry
  date: string
  inbound: boolean
  quantity: string
  balance: string | null
  lot: string
  lotId: number | null
  materialName: string
  materialCode: string
  materialKey: string
  unit: string
  typeRank: number
  entryId: number
  order: number
}

const TRANSACTION_TYPE_RANK: Record<TransactionType, number> = {
  INBOUND: 0,
  SAMPLE: 1,
  ISSUE: 2,
  RETURN: 3,
  EXPIRED: 4,
}
const ACTION_TYPES: TransactionType[] = ['INBOUND', 'SAMPLE', 'ISSUE', 'RETURN', 'EXPIRED']
const ACTION_NAME_CONFIG_KEYS: Record<string, TransactionType> = {
  inbound_action_name: 'INBOUND',
  sample_action_name: 'SAMPLE',
  issue_action_name: 'ISSUE',
  return_action_name: 'RETURN',
  expired_action_name: 'EXPIRED',
}

const props = defineProps<{ materials: Material[] }>()
const { scope: materialScope } = useIssueScope()
const scopeLabel = computed(() => ISSUE_SCOPE_LABELS[materialScope.value])
const scopedMaterials = computed(() =>
  props.materials.filter((item) => materialInScope(item, materialScope.value)),
)
const loadedScope = ref<IssueMaterialScope | null>(null)
const tableRef = ref<LedgerTableInstance | null>(null)
const rows = ref<LedgerEntry[]>([])
const loading = ref(false)
const exporting = ref(false)
const error = ref('')
const exportError = ref('')
const versionsOpen = ref(false)
const selectedTransaction = ref<LedgerEntry | null>(null)
const actionLabels = reactive<Record<TransactionType, string>>({
  INBOUND: '入库',
  SAMPLE: '取样',
  ISSUE: '领料',
  RETURN: '退料',
  EXPIRED: '过期',
})
const latestMaterial = ref<LatestLedgerMaterial | null>(null)
const previewMaterialId = ref<number | null>(null)
const filters = reactive({
  dateRange: null as [string, string] | null,
  materialId: null as number | null,
  lotNumber: '',
  actionType: '' as '' | TransactionType,
  operatorId: null as number | null,
  operatorName: '',
  orderNo: '',
})
const hasOtherFilters = computed(() =>
  Boolean(filters.dateRange || filters.lotNumber.trim() || filters.actionType || filters.operatorId || filters.operatorName.trim() || filters.orderNo.trim()),
)
const ledgerMaterialOptions = computed(() => {
  const grouped = new Map<string, { id: number; name: string; codes: string[] }>()
  for (const material of scopedMaterials.value) {
    const key = material.name.trim().toLowerCase()
    const existing = grouped.get(key)
    if (existing) {
      if (!existing.codes.includes(material.code)) existing.codes.push(material.code)
      existing.id = Math.min(existing.id, material.id)
    } else {
      grouped.set(key, { id: material.id, name: material.name, codes: [material.code] })
    }
  }
  return [...grouped.entries()].map(([nameKey, group]) => ({
    id: group.id,
    nameKey,
    label: group.codes.length > 1
      ? `${group.name}（编码 ${group.codes.join('、')}）`
      : `${group.codes[0]} / ${group.name}`,
  }))
})
const selectedMaterialId = computed<number | null>(() => {
  const value = filters.materialId as unknown
  return typeof value === 'number' && value > 0 ? value : null
})
const loadedMode = ref<'preview' | 'single' | 'all'>('preview')
const loadedMaterialId = ref<number | null>(null)
const latestMaterialLabel = computed(() => {
  const latest = latestMaterial.value
  if (!latest) return ''
  const matched = ledgerMaterialOptions.value.find(
    (item) => item.nameKey === latest.material_name.trim().toLowerCase(),
  )
  return matched?.label || `${latest.material_code} / ${latest.material_name}`
})
const loadedMaterialLabel = computed(() => {
  if (loadedMode.value === 'single') {
    return ledgerMaterialOptions.value.find((item) => item.id === loadedMaterialId.value)?.label || ''
  }
  if (loadedMode.value === 'preview') {
    return latestMaterialLabel.value ? `最新操作原料：${latestMaterialLabel.value}` : '最新操作原料'
  }
  return `全部${scopeLabel.value}`
})
const emptyText = computed(() => {
  if (loadedMode.value === 'preview') return `当前类型（${scopeLabel.value}）暂无台账流水`
  if (loadedMode.value === 'all') return '当前筛选条件下没有台账流水'
  return '该原料暂无台账流水'
})

function buildFilters(
  effectiveMaterialId: number | null,
  scope: IssueMaterialScope = materialScope.value,
): LedgerFilters {
  return {
    date_from: filters.dateRange?.[0] || undefined,
    date_to: filters.dateRange?.[1] || undefined,
    material_id: effectiveMaterialId || undefined,
    material_scope: scope,
    lot_number: filters.lotNumber.trim() || undefined,
    action_type: filters.actionType || undefined,
    operator_id: filters.operatorId || undefined,
    operator_name: filters.operatorName.trim() || undefined,
    order_no: filters.orderNo.trim() || undefined,
  }
}

function currentFilters(): LedgerFilters {
  const selected = selectedMaterialId.value
  let effectiveMaterialId: number | null = selected
  if (selected === null && !hasOtherFilters.value) {
    effectiveMaterialId = previewMaterialId.value
  }
  return buildFilters(effectiveMaterialId)
}

function scrollTableToLatest() {
  const table = tableRef.value
  if (!table?.$el) return
  const bodyWrapper = table.$el.querySelector('.el-table__body-wrapper') as HTMLElement | null
  const scrollWrap = (bodyWrapper?.querySelector('.el-scrollbar__wrap') as HTMLElement | null) || bodyWrapper
  if (!scrollWrap) return
  const top = Math.max(bodyWrapper?.scrollHeight ?? 0, scrollWrap.scrollHeight)
  table.setScrollTop?.(top)
  if (bodyWrapper) bodyWrapper.scrollTop = top
  scrollWrap.scrollTop = top
}

async function scrollToLatestRow() {
  await nextTick()
  requestAnimationFrame(() => {
    scrollTableToLatest()
    requestAnimationFrame(() => scrollTableToLatest())
  })
}

async function loadActionLabels() {
  try {
    const configs = await fetchConfigs()
    for (const item of configs) {
      const type = ACTION_NAME_CONFIG_KEYS[item.key]
      if (type && item.value) actionLabels[type] = item.value
    }
  } catch {
    // 配置读取失败时保留默认操作显示名称
  }
}

async function load() {
  if (loading.value) return
  const requestScope = materialScope.value
  loading.value = true
  error.value = ''
  try {
    const selected = selectedMaterialId.value
    let mode: 'preview' | 'single' | 'all'
    let effectiveMaterialId: number | null = selected
    if (selected !== null) {
      mode = 'single'
    } else if (!hasOtherFilters.value) {
      mode = 'preview'
      const latest = await fetchLatestLedgerMaterial(requestScope).catch(() => null)
      latestMaterial.value = latest
      if (latest) {
        const matched = ledgerMaterialOptions.value.find(
          (item) => item.nameKey === latest.material_name.trim().toLowerCase(),
        )
        previewMaterialId.value = matched?.id ?? (
          scopedMaterials.value.some((item) => item.id === latest.material_id)
            ? latest.material_id
            : null
        )
      } else {
        previewMaterialId.value = null
      }
      effectiveMaterialId = previewMaterialId.value
    } else {
      mode = 'all'
    }
    const result = await fetchLedger({
      ...buildFilters(effectiveMaterialId, requestScope),
      limit: 1000,
    })
    rows.value = result
    loadedMode.value = mode
    loadedMaterialId.value = effectiveMaterialId
    loadedScope.value = requestScope
  } catch (reason) {
    error.value = getErrorMessage(reason, '台账流水加载失败')
  } finally {
    loading.value = false
  }
  await scrollToLatestRow()
  if (loadedScope.value !== materialScope.value) void load()
}

watch(materialScope, () => {
  if (
    selectedMaterialId.value !== null
    && !ledgerMaterialOptions.value.some((item) => item.id === selectedMaterialId.value)
  ) {
    filters.materialId = null
  }
  latestMaterial.value = null
  previewMaterialId.value = null
  void load()
})

function reset() {
  filters.dateRange = null
  filters.lotNumber = ''
  filters.actionType = ''
  filters.operatorId = null
  filters.operatorName = ''
  filters.orderNo = ''
  filters.materialId = null
  void load()
}

function isInbound(row: LedgerEntry): boolean {
  return row.transaction_type === 'INBOUND' || row.transaction_type === 'RETURN'
}

function ledgerDate(value: string): string {
  return dayjs(value).format('YYYY/MM/DD')
}

function ledgerRemark(row: LedgerEntry): string {
  return row.action_name || actionLabels[row.transaction_type] || row.action_code
}

function lotSummary(row: LedgerEntry): string {
  return [...new Set(row.packages.map((item) => item.lot_number).filter(Boolean))].join('、') || '—'
}

function rowGroupKey(row: LedgerDisplayRow): string {
  return row.lotId !== null ? `lot:${row.lotId}` : `entry:${row.entryId}`
}

const rawDisplayRows = computed<LedgerDisplayRow[]>(() => {
  const result: LedgerDisplayRow[] = []
  for (const entry of rows.value) {
    const inbound = isInbound(entry)
    const date = ledgerDate(entry.occurred_at)
    const typeRank = TRANSACTION_TYPE_RANK[entry.transaction_type] ?? 9
    const lines = entry.lot_lines || []
    if (lines.length) {
      lines.forEach((line, index) => {
        result.push({
          key: lines.length > 1 ? `${entry.id}-${index}` : String(entry.id),
          entry,
          date,
          inbound,
          quantity: line.weight,
          balance: line.balance_weight,
          lot: line.lot_number,
          lotId: line.lot_id,
          materialName: entry.material.name,
          materialCode: entry.material.code,
          materialKey: entry.material.name.trim().toLowerCase(),
          unit: materialUnit(entry.material),
          typeRank,
          entryId: entry.id,
          order: index,
        })
      })
      continue
    }
    result.push({
      key: String(entry.id),
      entry,
      date,
      inbound,
      quantity: entry.quantity,
      balance: entry.balance_weight,
      lot: lotSummary(entry),
      lotId: null,
      materialName: entry.material.name,
      materialCode: entry.material.code,
      materialKey: entry.material.name.trim().toLowerCase(),
      unit: materialUnit(entry.material),
      typeRank,
      entryId: entry.id,
      order: 0,
    })
  }
  return result
})

const displayRows = computed<LedgerDisplayRow[]>(() => {
  const items = rawDisplayRows.value
  const firstByGroup = new Map<string, [number, number, number]>()
  for (const row of items) {
    const key = rowGroupKey(row)
    const candidate: [number, number, number] = [
      Date.parse(row.entry.occurred_at),
      row.typeRank,
      row.entryId,
    ]
    const existing = firstByGroup.get(key)
    if (
      !existing ||
      candidate[0] < existing[0] ||
      (candidate[0] === existing[0] && (
        candidate[1] < existing[1] ||
        (candidate[1] === existing[1] && candidate[2] < existing[2])
      ))
    ) {
      firstByGroup.set(key, candidate)
    }
  }
  return [...items].sort((left, right) => {
    if (left.materialKey !== right.materialKey) {
      return left.materialKey < right.materialKey ? -1 : 1
    }
    const leftGroup = rowGroupKey(left)
    const rightGroup = rowGroupKey(right)
    const leftFirst = firstByGroup.get(leftGroup)!
    const rightFirst = firstByGroup.get(rightGroup)!
    if (leftFirst[0] !== rightFirst[0]) return leftFirst[0] - rightFirst[0]
    if (leftFirst[1] !== rightFirst[1]) return leftFirst[1] - rightFirst[1]
    if (leftFirst[2] !== rightFirst[2]) return leftFirst[2] - rightFirst[2]
    if (leftGroup !== rightGroup) return leftGroup < rightGroup ? -1 : 1
    const leftTime = Date.parse(left.entry.occurred_at)
    const rightTime = Date.parse(right.entry.occurred_at)
    if (leftTime !== rightTime) return leftTime - rightTime
    if (left.typeRank !== right.typeRank) return left.typeRank - right.typeRank
    if (left.entryId !== right.entryId) return left.entryId - right.entryId
    return left.order - right.order
  })
})

const displayUnits = computed(() => [...new Set(displayRows.value.map((row) => row.unit))])
const singleUnit = computed(() => (displayUnits.value.length === 1 ? displayUnits.value[0] : ''))
const mixedUnits = computed(() => displayUnits.value.length > 1)
function quantityHeader(label: string): string {
  return singleUnit.value ? `${label} ${singleUnit.value}` : label
}
function formatLedgerAmount(value: string | null, unit: string): string {
  if (value === null) return '—'
  const text = formatWeight(value, unit)
  return mixedUnits.value ? `${text} ${unit}` : text
}

function ledgerRowClassName({ row, rowIndex }: { row: LedgerDisplayRow; rowIndex: number }) {
  if (rowIndex === 0) return 'ledger-lot-start'
  const previous = displayRows.value[rowIndex - 1]
  return previous && rowGroupKey(previous) !== rowGroupKey(row) ? 'ledger-lot-start' : ''
}

function openVersionsFromDisplay(row: LedgerDisplayRow) {
  openVersions(row.entry)
}

function remarkTitle(row: LedgerEntry): string | undefined {
  return row.remark ? `${ledgerRemark(row)}｜${row.remark}` : undefined
}

function operatorTitle(row: LedgerEntry): string | undefined {
  return row.recorder_name && row.recorder_name !== row.operator_name
    ? `录入：${row.recorder_name}`
    : undefined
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
    const utf8Filename = /filename\*=UTF-8''([^;]+)/i.exec(disposition)?.[1]
    let decodedFilename = ''
    if (utf8Filename) {
      try {
        decodedFilename = decodeURIComponent(utf8Filename.trim().replace(/^"|"$/g, ''))
      } catch {
        decodedFilename = ''
      }
    }
    const filename = decodedFilename
      || /filename="?([^";]+)"?/i.exec(disposition)?.[1]
      || `ledger_${dayjs().format('YYYYMMDD')}.csv`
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
  } finally {
    exporting.value = false
  }
}

onMounted(() => {
  void loadActionLabels()
  void load()
})
</script>

<template>
  <div class="ledger-panel">
    <section class="toolbar ledger-toolbar" aria-label="台账流水筛选">
      <div class="toolbar__field">
        <label for="ledger-material">物料</label>
        <el-select
          id="ledger-material"
          v-model="filters.materialId"
          filterable
          clearable
          :placeholder="`全部${scopeLabel}（不选则按批号/单号跨类型查询）`"
          style="width: 280px"
          @change="load"
        >
          <el-option v-for="item in ledgerMaterialOptions" :key="item.id" :value="item.id" :label="item.label" />
        </el-select>
      </div>
      <div class="toolbar__field">
        <label for="ledger-date-start">发生日期</label>
        <el-date-picker
          :id="['ledger-date-start', 'ledger-date-end']"
          v-model="filters.dateRange"
          type="daterange"
          value-format="YYYY-MM-DD"
          start-placeholder="开始日期"
          end-placeholder="结束日期"
          range-separator="至"
          style="width: 248px"
        />
      </div>
      <div class="toolbar__field">
        <label for="ledger-lot">批号</label>
        <el-input id="ledger-lot" v-model="filters.lotNumber" clearable placeholder="批次关键词" style="width: 144px" />
      </div>
      <div class="toolbar__field">
        <label for="ledger-action">动作类型</label>
        <el-select id="ledger-action" v-model="filters.actionType" style="width: 140px">
          <el-option label="全部动作" value="" />
          <el-option v-for="type in ACTION_TYPES" :key="type" :value="type" :label="actionLabels[type]" />
        </el-select>
      </div>
      <div class="toolbar__field">
        <label for="ledger-operator">操作者姓名</label>
        <el-input id="ledger-operator" v-model="filters.operatorName" clearable placeholder="姓名关键词" style="width: 132px" />
      </div>
      <div class="toolbar__field">
        <label for="ledger-operator-id">操作者 ID</label>
        <el-input-number id="ledger-operator-id" v-model="filters.operatorId" :min="1" :precision="0" :controls="false" placeholder="选填" style="width: 110px" />
      </div>
      <div class="toolbar__field">
        <label for="ledger-order">关联单号</label>
        <el-input id="ledger-order" v-model="filters.orderNo" clearable placeholder="入库/领用/退料单号" style="width: 180px" @keyup.enter="load" />
      </div>
      <el-button type="primary" :icon="Search" :loading="loading" @click="load">查询</el-button>
      <el-button :disabled="loading" @click="reset">重置</el-button>
      <el-button type="primary" plain :icon="Download" :loading="exporting" @click="downloadCsv">
        {{ exporting ? '正在导出…' : '导出台账 CSV' }}
      </el-button>
    </section>
    <el-alert v-if="exportError" type="error" :title="exportError" show-icon :closable="false" />
    <el-alert v-if="error && rows.length" type="error" :title="`刷新失败：${error}，保留上次成功数据。`" show-icon :closable="false" />

    <AsyncState
      :loading="loading && !rows.length"
      :error="rows.length ? '' : error"
      :empty="!loading && !error && !rows.length"
      :empty-text="emptyText"
      loading-text="正在加载库存流水…"
      @retry="load"
    >
      <template #empty-action>
        <el-button v-if="hasOtherFilters" :disabled="loading" @click="reset">清除筛选</el-button>
      </template>
      <section class="table-panel">
        <div class="table-panel__header">
          <span>台账流水{{ loadedMaterialLabel ? ` · ${loadedMaterialLabel}` : '' }}</span>
          <el-button text :icon="RefreshRight" :loading="loading" @click="load">刷新</el-button>
        </div>
        <el-table
          ref="tableRef"
          v-loading="loading"
          :data="displayRows"
          row-key="key"
          stripe
          class="ledger-table"
          :row-class-name="ledgerRowClassName"
          @row-dblclick="openVersionsFromDisplay"
        >
          <el-table-column label="入库时间" width="116">
            <template #default="{ row }">
              <span v-if="row.inbound" class="numeric">{{ row.date }}</span>
            </template>
          </el-table-column>
          <el-table-column :label="quantityHeader('入库数量')" width="130" align="right">
            <template #default="{ row }">
              <span v-if="row.inbound" class="weight-value numeric">{{ formatLedgerAmount(row.quantity, row.unit) }}</span>
            </template>
          </el-table-column>
          <el-table-column label="出库时间" width="116">
            <template #default="{ row }">
              <span v-if="!row.inbound" class="numeric">{{ row.date }}</span>
            </template>
          </el-table-column>
          <el-table-column :label="quantityHeader('出库数量')" width="130" align="right">
            <template #default="{ row }">
              <span v-if="!row.inbound" class="weight-value numeric">{{ formatLedgerAmount(row.quantity, row.unit) }}</span>
            </template>
          </el-table-column>
          <el-table-column :label="quantityHeader('库存剩余')" width="136" align="right">
            <template #default="{ row }">
              <span class="weight-value numeric">{{ formatLedgerAmount(row.balance, row.unit) }}</span>
            </template>
          </el-table-column>
          <el-table-column label="操作者" width="112" show-overflow-tooltip>
            <template #default="{ row }">
              <span :title="operatorTitle(row.entry)">{{ row.entry.operator_name }}</span>
            </template>
          </el-table-column>
          <el-table-column label="备注" min-width="120" show-overflow-tooltip>
            <template #default="{ row }">
              <span :title="remarkTitle(row.entry)">{{ ledgerRemark(row.entry) }}</span>
            </template>
          </el-table-column>
          <el-table-column label="批号" min-width="160" show-overflow-tooltip>
            <template #default="{ row }">
              <span class="numeric">{{ row.lot }}</span>
            </template>
          </el-table-column>
          <el-table-column v-if="loadedMode === 'all'" label="原料 / 包材" min-width="150" show-overflow-tooltip>
            <template #default="{ row }">
              <span class="cell-primary">{{ row.materialName }}</span>
              <span class="cell-secondary">{{ row.materialCode }}</span>
            </template>
          </el-table-column>
          <template #empty><div class="empty-hint">暂无台账流水</div></template>
        </el-table>
        <div class="table-panel__footer">
          <span>
            当前显示 {{ displayRows.length }} 条（多批次领用按批次拆分数量），按批次完整分组、批内按日期从旧到新排列{{ rows.length >= 1000 ? '（已达单次查询上限，请缩小日期范围或直接导出）' : '' }}
          </span>
          <span>不选择物料可按批号/单号在当前类型内跨物料查询；CSV 批号后包含原料名称，文件名包含类型与物料名称</span>
        </div>
      </section>
    </AsyncState>
    <TransactionVersionsDialog v-model="versionsOpen" :request-id="selectedTransaction?.request_id || ''" :transaction-no="selectedTransaction?.transaction_no || ''" />
  </div>
</template>

<style scoped>
.ledger-panel {
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.ledger-toolbar {
  align-items: flex-end;
}

.ledger-table :deep(.cell) {
  padding: 0 10px;
}

.ledger-table :deep(.el-table__row) {
  cursor: default;
}

.ledger-table :deep(.el-table__row.ledger-lot-start > td) {
  border-top: 2px solid var(--el-border-color, #dcdfe6);
}

@media (max-width: 640px) {
  .ledger-toolbar {
    align-items: stretch;
  }
}
</style>
