<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { RefreshRight, Search } from '@element-plus/icons-vue'
import { fetchIssuablePackages } from '../api/operations'
import AsyncState from '../components/AsyncState.vue'
import type { IssuablePackage, LotStatus } from '../types/api'
import { getErrorMessage } from '../utils/errors'
import { formatDate, formatDateTime, formatWeight, sumWeights } from '../utils/format'
import { materialNameKey } from '../utils/materials'

const packages = ref<IssuablePackage[]>([])
const loading = ref(false)
const loadError = ref('')
const keyword = ref('')
const appliedKeyword = ref('')
const refreshedAt = ref('')
const hasFilters = computed(() => Boolean(appliedKeyword.value.trim()))

interface QueueDisplayRow {
  key: string
  material_id: number
  material_code: string
  material_name: string
  supplier: string | null
  unit: string
  received_at: string | null
  expiry_date: string | null
  package_weight: string
  lot_status: LotStatus
  lot_number: string
  packageRange: string
  current_weight: string
  opened: boolean
  isLastReturned: boolean
  packageCount: number
}

interface MaterialSummaryRow {
  key: string
  material_name: string
  material_codes: string
  unit: string
  total_weight: string
  last_return_weight: string | null
  last_return_lot_number: string | null
  last_return_expiry_date: string | null
  package_total: number
  packages: QueueDisplayRow[]
}

const rows = computed(() => {
  const word = appliedKeyword.value.trim().toLowerCase()
  if (!word) return packages.value
  return packages.value.filter((row) =>
    [row.material_name, row.material_code, row.supplier || '', row.lot_number]
      .some((value) => value.toLowerCase().includes(word)),
  )
})

function packageRange(packages: IssuablePackage[]): string {
  const first = packages[0]
  if (packages.length === 1) return `第 ${first.package_no} 包`
  const numbers = packages.map((item) => item.package_no)
  const rangeStart = numbers[0]
  const rangeEnd = numbers[numbers.length - 1]
  const continuous = numbers.length === rangeEnd - rangeStart + 1
  const rangeText = continuous
    ? `${rangeStart}–${rangeEnd}`
    : `${numbers.slice(0, 4).join('、')}${numbers.length > 4 ? ' 等' : ''}`
  return `第 ${rangeText} 包`
}

const displayRows = computed<QueueDisplayRow[]>(() => {
  const merged: { source: IssuablePackage; packages: IssuablePackage[] }[] = []
  for (const item of rows.value) {
    const last = merged[merged.length - 1]
    if (
      !item.opened
      && last
      && !last.source.opened
      && last.source.lot_id === item.lot_id
      && last.source.material_id === item.material_id
    ) {
      last.packages.push(item)
    } else {
      merged.push({ source: item, packages: [item] })
    }
  }
  return merged.map((group) => {
    const first = group.source
    const count = group.packages.length
    return {
      key: first.opened
        ? `pkg-${first.package_id}`
        : `lot-${first.lot_id}-unopened-${first.package_id}-${count}`,
      material_id: first.material_id,
      material_code: first.material_code,
      material_name: first.material_name,
      supplier: first.supplier,
      unit: first.unit,
      received_at: first.received_at,
      expiry_date: first.expiry_date,
      package_weight: first.package_weight,
      lot_status: first.lot_status,
      lot_number: first.lot_number,
      packageRange: packageRange(group.packages),
      current_weight: first.opened
        ? first.current_weight
        : (sumWeights(group.packages.map((item) => item.current_weight)) ?? '0.000'),
      opened: first.opened,
      isLastReturned: group.packages.some((item) => item.is_last_returned),
      packageCount: count,
    }
  })
})

const summaryRows = computed<MaterialSummaryRow[]>(() => {
  const grouped = new Map<string, QueueDisplayRow[]>()
  for (const row of displayRows.value) {
    const key = materialNameKey(row.material_name)
    const existing = grouped.get(key)
    if (existing) existing.push(row)
    else grouped.set(key, [row])
  }
  return [...grouped.entries()].map(([key, group]) => {
    const first = group[0]
    const groupPackages = rows.value.filter(
      (item) => materialNameKey(item.material_name) === key,
    )
    const codes = [...new Set(groupPackages.map((item) => item.material_code))]
    const returnSource = groupPackages[0]
    return {
      key,
      material_name: first.material_name,
      material_codes: codes.join('、'),
      unit: first.unit,
      total_weight: sumWeights(group.map((item) => item.current_weight)) ?? '0.000',
      last_return_weight: returnSource?.last_return_weight ?? null,
      last_return_lot_number: returnSource?.last_return_lot_number ?? null,
      last_return_expiry_date: returnSource?.last_return_expiry_date ?? null,
      package_total: group.reduce((total, item) => total + item.packageCount, 0),
      packages: group,
    }
  })
})

async function load() {
  if (loading.value) return
  loading.value = true
  loadError.value = ''
  appliedKeyword.value = keyword.value.trim()
  try {
    packages.value = await fetchIssuablePackages()
    refreshedAt.value = formatDateTime(new Date().toISOString())
  } catch (error) {
    loadError.value = getErrorMessage(error, '可领用包装加载失败')
  } finally {
    loading.value = false
  }
}

function resetFilters() {
  keyword.value = ''
  appliedKeyword.value = ''
  void load()
}

onMounted(load)
</script>

<template>
  <div class="page">
    <div class="page-heading">
      <div class="page-heading__copy">
        <h1>工作台</h1>
        <p>默认按原料汇总当前可领用库存总量与最近一次有效退料的数量、批号、有效期；鼠标停留在原料上可查看按先进先出排列的包装明细。</p>
      </div>
      <div class="page-heading__actions">
        <span v-if="refreshedAt" class="refresh-time numeric">更新于 {{ refreshedAt }}</span>
        <el-button :icon="RefreshRight" :loading="loading" @click="load">刷新</el-button>
      </div>
    </div>

    <section class="toolbar" aria-label="可领用原料搜索">
      <div class="toolbar__field">
        <label for="workspace-keyword">关键词</label>
        <el-input
          id="workspace-keyword"
          v-model="keyword"
          clearable
          placeholder="原料名称、编码、供应商或批号"
          style="width: 300px"
          @keyup.enter="load"
          @clear="load"
        />
      </div>
      <el-button type="primary" :icon="Search" :loading="loading" @click="load">搜索</el-button>
      <el-button :disabled="loading" @click="resetFilters">重置</el-button>
    </section>

    <el-alert
      v-if="loadError && packages.length"
      type="error"
      :title="`刷新失败：${loadError}，当前保留上次成功数据。`"
      show-icon
      :closable="false"
    />

    <AsyncState
      :loading="loading && !packages.length"
      :error="packages.length ? '' : loadError"
      :empty="!loading && !loadError && !summaryRows.length"
      :empty-text="hasFilters ? '没有符合筛选条件的可领用原料' : '当前没有可领用的原料包装'"
      :empty-description="hasFilters ? '可调整关键词后重新搜索。' : '已完成取样、未过期且状态可用的包装会汇总到这里。'"
      loading-text="正在按原料汇总可领用库存…"
      @retry="load"
    >
      <template #empty-action>
        <el-button v-if="hasFilters" @click="resetFilters">清除筛选</el-button>
      </template>

      <section class="table-panel" aria-label="原料库存汇总">
        <div class="table-panel__header">
          <span>原料库存汇总（按原料名称归并）</span>
          <el-button text :icon="RefreshRight" :loading="loading" @click="load">刷新</el-button>
        </div>
        <el-table v-loading="loading" :data="summaryRows" row-key="key" stripe class="summary-table">
          <el-table-column label="原料名称 / 编码" min-width="200" fixed="left">
            <template #default="{ row }">
              <el-popover trigger="hover" placement="right-start" :width="800" :show-after="150" :hide-after="0">
                <template #reference>
                  <span class="material-trigger">
                    <span class="cell-primary">{{ row.material_name }}</span>
                    <span class="cell-secondary">编码：{{ row.material_codes }}</span>
                  </span>
                </template>
                <div class="detail-popover">
                  <div class="detail-popover__title">
                    <span>{{ row.material_name }} · 包装明细</span>
                    <span class="muted-text">总包数：{{ row.package_total }} 包</span>
                  </div>
                  <div v-for="item in row.packages" :key="item.key" class="detail-popover__row">
                    <span class="detail-cell cell-primary numeric" :title="item.lot_number">{{ item.lot_number }}</span>
                    <span class="detail-cell detail-package numeric" :title="item.packageRange">{{ item.packageRange }}</span>
                    <span class="detail-cell detail-opening">{{ item.opened ? '已开封' : '未开封' }}</span>
                    <span class="detail-cell detail-last-return">
                      <el-tag v-if="item.isLastReturned" type="warning" effect="plain" size="small">上次退料</el-tag>
                    </span>
                    <span class="detail-cell detail-meta numeric">有效期 {{ formatDate(item.expiry_date) }}</span>
                    <span class="detail-cell detail-meta numeric">{{ formatWeight(item.package_weight, item.unit) }} {{ item.unit }}/包</span>
                    <strong class="detail-cell detail-weight numeric">{{ formatWeight(item.current_weight, item.unit) }} {{ item.unit }}</strong>
                  </div>
                </div>
              </el-popover>
            </template>
          </el-table-column>
          <el-table-column label="总包装数（包）" width="124" align="right">
            <template #default="{ row }">
              <span class="numeric">{{ row.package_total }}</span>
            </template>
          </el-table-column>
          <el-table-column label="库存总数量" width="166" align="right">
            <template #default="{ row }">
              <span class="weight-value numeric total-weight">{{ formatWeight(row.total_weight, row.unit) }} {{ row.unit }}</span>
            </template>
          </el-table-column>
          <el-table-column label="上次退料数量" width="166" align="right">
            <template #default="{ row }">
              <span class="numeric">{{ row.last_return_weight === null ? '—' : `${formatWeight(row.last_return_weight, row.unit)} ${row.unit}` }}</span>
            </template>
          </el-table-column>
          <el-table-column label="上次退料批号" min-width="150" show-overflow-tooltip>
            <template #default="{ row }">
              <span class="cell-primary numeric">{{ row.last_return_lot_number || '—' }}</span>
            </template>
          </el-table-column>
          <el-table-column label="上次退料有效期" width="140">
            <template #default="{ row }">
              <span class="numeric">{{ formatDate(row.last_return_expiry_date) }}</span>
            </template>
          </el-table-column>
          <template #empty><div class="empty-hint">当前没有可领用原料</div></template>
        </el-table>
        <div class="table-panel__footer">
          <span>当前显示 {{ summaryRows.length }} 种原料，共 {{ displayRows.length }} 行包装明细</span>
          <span>库存总数量为可领用包装余量合计；上次退料取最近一次有效退料</span>
        </div>
      </section>
    </AsyncState>
  </div>
</template>

<style scoped>
.refresh-time {
  color: var(--text-muted);
  font-size: 11px;
}

.return-tag {
  margin-left: 6px;
}

.material-trigger {
  display: flex;
  flex-direction: column;
  min-width: 0;
}

.material-trigger:hover .cell-primary {
  color: var(--color-primary);
}

.total-weight {
  font-size: 15px;
}

.detail-popover {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.detail-popover__title {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 8px;
  margin-bottom: 2px;
  color: var(--text-strong);
  font-size: 13px;
  font-weight: 650;
}

.detail-popover__row {
  display: grid;
  grid-template-columns: 170px 96px 64px 70px 112px 104px minmax(88px, 1fr);
  align-items: center;
  gap: 8px;
  padding: 5px 8px;
  border: 1px solid var(--border-color);
  border-left: 3px solid var(--color-primary);
  border-radius: 4px;
  background: #fff;
  font-size: 11px;
}

.detail-cell {
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.detail-cell.cell-primary {
  display: block;
  font-size: 12px;
}

.detail-package {
  color: var(--text-regular);
  font-size: 12px;
}

.detail-opening {
  color: var(--text-regular);
}

.detail-last-return {
  display: flex;
  align-items: center;
  overflow: visible;
}

.detail-meta {
  color: var(--text-muted);
}

.detail-weight {
  color: var(--color-primary-dark);
  font-size: 14px;
  text-align: right;
}
</style>
