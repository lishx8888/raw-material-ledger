<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { RefreshRight, Search } from '@element-plus/icons-vue'
import { fetchStockLots, fetchStockPackages, fetchStockSummary } from '../api/operations'
import { fetchMaterials } from '../api/resources'
import AsyncState from '../components/AsyncState.vue'
import LedgerPanel from '../components/LedgerPanel.vue'
import type { LotStatus, Material, PackageStatus, StockLot, StockPackage, StockSummary } from '../types/api'
import { getErrorMessage } from '../utils/errors'
import { formatDate, formatWeight } from '../utils/format'
import { lotStatusLabel, packageStatusLabel, packageTagType } from '../utils/labels'

type StockTab = 'summary' | 'lots' | 'packages' | 'ledger'
const activeTab = ref<StockTab>('summary')
const materials = ref<Material[]>([])
const summaryRows = ref<StockSummary[]>([])
const lotRows = ref<StockLot[]>([])
const packageRows = ref<StockPackage[]>([])
const loading = ref(false)
const error = ref('')
const materialError = ref('')
let sequence = 0
const filters = reactive({
  materialId: null as number | null,
  lotId: null as number | null,
  lotNumber: '',
  lotStatus: '' as '' | LotStatus,
  packageStatus: '' as '' | PackageStatus,
})
const currentCount = computed(() => activeTab.value === 'summary' ? summaryRows.value.length : activeTab.value === 'lots' ? lotRows.value.length : activeTab.value === 'packages' ? packageRows.value.length : 0)
const hasFilters = computed(() => Boolean(filters.materialId || filters.lotId || filters.lotNumber.trim() || filters.lotStatus || filters.packageStatus))

async function loadCurrent() {
  if (activeTab.value === 'ledger') return
  const tab = activeTab.value
  const current = ++sequence
  loading.value = true
  error.value = ''
  try {
    if (tab === 'summary') summaryRows.value = await fetchStockSummary(filters.materialId || undefined)
    else if (tab === 'lots') lotRows.value = await fetchStockLots({ material_id: filters.materialId || undefined, lot_id: filters.lotId || undefined, lot_number: filters.lotNumber.trim() || undefined, status: filters.lotStatus || undefined })
    else packageRows.value = await fetchStockPackages({ material_id: filters.materialId || undefined, lot_id: filters.lotId || undefined, lot_number: filters.lotNumber.trim() || undefined, status: filters.packageStatus || undefined })
  } catch (reason) {
    if (current === sequence) error.value = getErrorMessage(reason, '库存数据加载失败')
  } finally { if (current === sequence) loading.value = false }
}

function reset() {
  filters.materialId = null; filters.lotId = null; filters.lotNumber = ''; filters.lotStatus = ''; filters.packageStatus = ''
  void loadCurrent()
}
function changeTab() { error.value = ''; void loadCurrent() }

onMounted(async () => {
  void loadCurrent()
  try { materials.value = await fetchMaterials({ limit: 200 }) }
  catch (reason) { materialError.value = getErrorMessage(reason, '原料筛选选项加载失败') }
})
</script>

<template>
  <div class="page">
    <div class="page-heading"><div class="page-heading__copy"><h1>库存台账</h1><p>按原料、批次和包装核对余额，并追溯每一条库存流水。</p></div><el-button v-if="activeTab !== 'ledger'" :icon="RefreshRight" :loading="loading" @click="loadCurrent">刷新</el-button></div>
    <el-alert v-if="materialError" type="warning" :title="materialError" show-icon :closable="false" />

    <el-tabs v-model="activeTab" class="inventory-tabs" @tab-change="changeTab">
      <el-tab-pane label="原料汇总" name="summary" /><el-tab-pane label="批次库存" name="lots" /><el-tab-pane label="包装库存" name="packages" /><el-tab-pane label="台账流水 / CSV" name="ledger" />
    </el-tabs>

    <template v-if="activeTab !== 'ledger'">
      <section class="toolbar" aria-label="库存筛选">
        <div class="toolbar__field"><label for="stock-material">原料</label><el-select id="stock-material" v-model="filters.materialId" clearable filterable placeholder="全部原料" style="width: 220px" @change="loadCurrent"><el-option v-for="item in materials" :key="item.id" :value="item.id" :label="`${item.code} / ${item.name}`" /></el-select></div>
        <template v-if="activeTab !== 'summary'">
          <div class="toolbar__field"><label for="stock-lot">批号</label><el-input id="stock-lot" v-model="filters.lotNumber" clearable placeholder="批次关键词" style="width: 168px" @keyup.enter="loadCurrent" @clear="loadCurrent" /></div>
          <div class="toolbar__field"><label for="stock-lot-id">批次 ID</label><el-input-number id="stock-lot-id" v-model="filters.lotId" :min="1" :precision="0" :controls="false" placeholder="选填" style="width: 120px" /></div>
          <div v-if="activeTab === 'lots'" class="toolbar__field"><label for="stock-lot-status">批次状态</label><el-select id="stock-lot-status" v-model="filters.lotStatus" style="width: 136px"><el-option label="全部状态" value="" /><el-option label="待取样" value="PENDING_SAMPLE" /><el-option label="可领用" value="ACTIVE" /><el-option label="已关闭" value="CLOSED" /></el-select></div>
          <div v-else class="toolbar__field"><label for="stock-package-status">包装状态</label><el-select id="stock-package-status" v-model="filters.packageStatus" style="width: 136px"><el-option label="全部状态" value="" /><el-option label="待取样" value="PENDING_SAMPLE" /><el-option label="可用" value="AVAILABLE" /><el-option label="已领出" value="ISSUED" /><el-option label="已空" value="EMPTY" /><el-option label="已过期" value="EXPIRED" /></el-select></div>
        </template>
        <el-button type="primary" :icon="Search" :loading="loading" @click="loadCurrent">查询</el-button><el-button :disabled="loading" @click="reset">重置</el-button>
      </section>
      <el-alert v-if="error && currentCount" type="error" :title="`刷新失败：${error}，保留上次成功数据。`" show-icon :closable="false" />
      <AsyncState :loading="loading && !currentCount" :error="currentCount ? '' : error" :empty="!loading && !error && !currentCount" empty-text="当前筛选条件下暂无库存数据" loading-text="正在汇总真实库存…" @retry="loadCurrent">
        <template #empty-action><el-button v-if="hasFilters" @click="reset">清除筛选</el-button></template>
        <section class="table-panel">
          <div class="table-panel__header"><span>{{ activeTab === 'summary' ? '原料库存分类汇总' : activeTab === 'lots' ? '批次库存余额' : '逐包装库存余额' }}</span><span>数量单位：kg</span></div>
          <el-table v-if="activeTab === 'summary'" v-loading="loading" :data="summaryRows" row-key="material.id" stripe>
            <el-table-column label="原料" min-width="180" fixed="left"><template #default="{ row }"><span class="cell-primary">{{ row.material.code }}</span><span class="cell-secondary">{{ row.material.name }}</span></template></el-table-column>
            <el-table-column label="可用重量" width="144" align="right"><template #default="{ row }"><span class="weight-value stock-available">{{ formatWeight(row.available_weight) }}</span></template></el-table-column>
            <el-table-column label="待取样重量" width="144" align="right"><template #default="{ row }"><span class="numeric">{{ formatWeight(row.pending_sample_weight) }}</span></template></el-table-column>
            <el-table-column label="已领未退重量" width="152" align="right"><template #default="{ row }"><span class="numeric">{{ formatWeight(row.issued_unreturned_weight) }}</span></template></el-table-column>
            <el-table-column label="过期重量" width="144" align="right"><template #default="{ row }"><span class="weight-value stock-expired">{{ formatWeight(row.expired_weight) }}</span></template></el-table-column>
            <el-table-column label="库存总重量" width="152" align="right"><template #default="{ row }"><span class="weight-value">{{ formatWeight(row.total_weight) }}</span></template></el-table-column>
            <el-table-column label="原料状态" width="96" align="center"><template #default="{ row }"><el-tag :type="row.material.is_active ? 'success' : 'info'" effect="plain">{{ row.material.is_active ? '启用' : '停用' }}</el-tag></template></el-table-column>
            <template #empty><div class="empty-hint">暂无原料库存</div></template>
          </el-table>
          <el-table v-else-if="activeTab === 'lots'" v-loading="loading" :data="lotRows" row-key="id" stripe>
            <el-table-column label="批次 / 原料" min-width="200" fixed="left"><template #default="{ row }"><span class="cell-primary">{{ row.lot_number }}</span><span class="cell-secondary">{{ row.material.code }} / {{ row.material.name }}</span></template></el-table-column>
            <el-table-column label="状态" width="96" align="center"><template #default="{ row }"><el-tag :type="row.status === 'ACTIVE' ? 'success' : row.status === 'PENDING_SAMPLE' ? 'warning' : 'info'" effect="plain">{{ lotStatusLabel(row.status) }}</el-tag></template></el-table-column>
            <el-table-column label="批次规格" width="136" align="right"><template #default="{ row }"><span class="numeric">{{ formatWeight(row.package_weight) }} kg/包</span></template></el-table-column>
            <el-table-column prop="package_count" label="包装数" width="80" align="right" />
            <el-table-column label="可用" width="128" align="right"><template #default="{ row }"><span class="weight-value stock-available">{{ formatWeight(row.available_weight) }}</span></template></el-table-column>
            <el-table-column label="待取样" width="128" align="right"><template #default="{ row }"><span class="numeric">{{ formatWeight(row.pending_sample_weight) }}</span></template></el-table-column>
            <el-table-column label="过期" width="128" align="right"><template #default="{ row }"><span class="weight-value stock-expired">{{ formatWeight(row.expired_weight) }}</span></template></el-table-column>
            <el-table-column label="批次库存" width="136" align="right"><template #default="{ row }"><span class="weight-value">{{ formatWeight(row.stock_weight) }}</span></template></el-table-column>
            <el-table-column label="有效期" width="112"><template #default="{ row }"><span class="numeric">{{ formatDate(row.expiry_date) }}</span></template></el-table-column>
            <el-table-column prop="supplier" label="供应商" min-width="136" show-overflow-tooltip><template #default="{ row }">{{ row.supplier || '—' }}</template></el-table-column>
            <template #empty><div class="empty-hint">暂无批次库存</div></template>
          </el-table>
          <el-table v-else v-loading="loading" :data="packageRows" row-key="id" stripe>
            <el-table-column label="包装 / 批次" min-width="176" fixed="left"><template #default="{ row }"><span class="cell-primary">第 {{ row.package_no }} 包</span><span class="cell-secondary">{{ row.lot_number }} · ID {{ row.id }}</span></template></el-table-column>
            <el-table-column label="原料" min-width="152"><template #default="{ row }"><span class="cell-primary">{{ row.material.code }}</span><span class="cell-secondary">{{ row.material.name }}</span></template></el-table-column>
            <el-table-column label="状态" width="96" align="center"><template #default="{ row }"><el-tag :type="packageTagType(row.status)" effect="plain">{{ packageStatusLabel(row.status) }}</el-tag></template></el-table-column>
            <el-table-column label="初始重量" width="136" align="right"><template #default="{ row }"><span class="numeric">{{ formatWeight(row.initial_weight) }}</span></template></el-table-column>
            <el-table-column label="当前余量" width="136" align="right"><template #default="{ row }"><span class="weight-value">{{ formatWeight(row.current_weight) }}</span></template></el-table-column>
            <el-table-column label="开封" width="88" align="center"><template #default="{ row }">{{ row.opened ? '已开封' : '未开封' }}</template></el-table-column>
            <el-table-column label="有效期" width="112"><template #default="{ row }"><span class="numeric">{{ formatDate(row.expiry_date) }}</span></template></el-table-column>
            <template #empty><div class="empty-hint">暂无包装库存</div></template>
          </el-table>
          <div class="table-panel__footer"><span>当前结果 {{ currentCount }} 条</span><span>所有重量保留三位小数，状态同时以中文显示</span></div>
        </section>
      </AsyncState>
    </template>
    <LedgerPanel v-else :materials="materials" />
  </div>
</template>

<style scoped>
.inventory-tabs { margin-bottom: -8px; }
.stock-available { color: var(--color-primary-dark); }
.stock-expired { color: var(--color-danger); }
</style>
