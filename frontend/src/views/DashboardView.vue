<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { RefreshRight, Search } from '@element-plus/icons-vue'
import { fetchStockSummary } from '../api/operations'
import { fetchMaterials } from '../api/resources'
import AsyncState from '../components/AsyncState.vue'
import MaterialLotStockTable from '../components/MaterialLotStockTable.vue'
import type { Material, StockSummary } from '../types/api'
import { getErrorMessage } from '../utils/errors'
import { formatDateTime, formatWeight, sumWeights } from '../utils/format'

interface MaterialRow {
  id: number
  name: string
  members: Material[]
  codes: string
  specText: string
  specNoteText: string
  supplierText: string
  unitText: string
  statusText: string
  statusTag: 'success' | 'warning' | 'info'
  available: string | null
  pending: string | null
  issued: string | null
  expired: string | null
  total: string | null
}

const materials = ref<Material[]>([])
const summaries = ref<StockSummary[]>([])
const loading = ref(false)
const loadError = ref('')
const keyword = ref('')
const activeFilter = ref<'' | 'true' | 'false'>('')
const refreshedAt = ref('')
const expandedKeys = ref<string[]>([])
const hasFilters = computed(() => Boolean(keyword.value.trim() || activeFilter.value))

function rowKey(row: MaterialRow) {
  return String(row.id)
}

function handleExpandChange(_row: MaterialRow, expandedRows: MaterialRow[]) {
  expandedKeys.value = expandedRows.map((item) => String(item.id))
}

function uniqueText(values: Array<string | null | undefined>): string[] {
  return [...new Set(values.map((value) => (value || '').trim()).filter(Boolean))]
}

const rows = computed<MaterialRow[]>(() => {
  const byMemberId = new Map<number, StockSummary>()
  for (const summary of summaries.value) {
    const members = summary.members?.length ? summary.members : [summary.material]
    for (const member of members) byMemberId.set(member.id, summary)
  }
  const seen = new Set<number>()
  const result: MaterialRow[] = []
  for (const material of materials.value) {
    const summary = byMemberId.get(material.id)
    if (!summary || seen.has(summary.material.id)) continue
    seen.add(summary.material.id)
    const members = summary.members?.length ? summary.members : [summary.material]
    const specParts = uniqueText(members.map((item) => (
      item.default_package_weight ? `${formatWeight(item.default_package_weight)} kg/包` : '未设置'
    )))
    const activeCount = members.filter((item) => item.is_active).length
    result.push({
      id: summary.material.id,
      name: summary.material.name,
      members,
      codes: members.map((item) => item.code).join('、'),
      specText: specParts.join(' / ') || '—',
      specNoteText: uniqueText(members.map((item) => item.specification)).join(' / ') || '—',
      supplierText: uniqueText(members.map((item) => item.supplier)).join(' / ') || '—',
      unitText: uniqueText(members.map((item) => item.unit)).join(' / ') || '—',
      statusText: activeCount === members.length ? '启用' : activeCount > 0 ? '部分启用' : '停用',
      statusTag: activeCount === members.length ? 'success' : activeCount > 0 ? 'warning' : 'info',
      available: summary.available_weight,
      pending: summary.pending_sample_weight,
      issued: summary.issued_unreturned_weight,
      expired: summary.expired_weight,
      total: summary.total_weight,
    })
  }
  return result
})
const totalAvailable = computed(() => sumWeights(rows.value.map((row) => row.available ?? '0.000')))

async function loadMaterials() {
  if (loading.value) return
  loading.value = true
  loadError.value = ''
  try {
    const [list, summary] = await Promise.all([
      fetchMaterials({
        keyword: keyword.value.trim() || undefined,
        is_active: activeFilter.value === '' ? undefined : activeFilter.value === 'true',
        limit: 200,
      }),
      fetchStockSummary({ group_by: 'name' }),
    ])
    materials.value = list
    summaries.value = summary
    // 搜索时自动展开匹配到的原料名称组，直接显示同名各编码不同批次的库存明细
    expandedKeys.value =
      keyword.value.trim() && rows.value.length <= 20 ? rows.value.map((item) => String(item.id)) : []
    refreshedAt.value = formatDateTime(new Date().toISOString())
  } catch (error) {
    loadError.value = getErrorMessage(error, '原料信息加载失败')
  } finally {
    loading.value = false
  }
}

function resetFilters() {
  keyword.value = ''
  activeFilter.value = ''
  void loadMaterials()
}

onMounted(loadMaterials)
</script>

<template>
  <div class="page">
    <div class="page-heading">
      <div class="page-heading__copy">
        <h1>工作台</h1>
        <p>搜索并查看全部原料的基础信息与各状态库存重量；同名不同编码的原料按名称统一统计；搜索时自动展开匹配原料的批号明细，也可点击行首箭头手动展开。</p>
      </div>
      <div class="page-heading__actions">
        <span v-if="refreshedAt" class="refresh-time numeric">更新于 {{ refreshedAt }}</span>
        <el-button :icon="RefreshRight" :loading="loading" @click="loadMaterials">刷新</el-button>
      </div>
    </div>

    <section class="toolbar" aria-label="原料搜索">
      <div class="toolbar__field">
        <label for="workspace-keyword">关键词</label>
        <el-input
          id="workspace-keyword"
          v-model="keyword"
          clearable
          placeholder="编码、名称、规格、供应商或批号"
          style="width: 280px"
          @keyup.enter="loadMaterials"
          @clear="loadMaterials"
        />
      </div>
      <div class="toolbar__field">
        <label for="workspace-active">启停状态</label>
        <el-select id="workspace-active" v-model="activeFilter" style="width: 140px" @change="loadMaterials">
          <el-option label="全部状态" value="" />
          <el-option label="仅启用" value="true" />
          <el-option label="仅停用" value="false" />
        </el-select>
      </div>
      <el-button type="primary" :icon="Search" :loading="loading" @click="loadMaterials">搜索</el-button>
      <el-button :disabled="loading" @click="resetFilters">重置</el-button>
    </section>

    <el-alert
      v-if="loadError && materials.length"
      type="error"
      :title="`刷新失败：${loadError}，当前保留上次成功数据。`"
      show-icon
      :closable="false"
    />

    <AsyncState
      :loading="loading && !materials.length"
      :error="materials.length ? '' : loadError"
      :empty="!loading && !loadError && !materials.length"
      :empty-text="hasFilters ? '没有符合筛选条件的原料' : '暂无原料资料'"
      :empty-description="hasFilters ? '可调整关键词或启停状态后重新搜索。' : '由系统管理员创建原料后，才能登记入库。'"
      loading-text="正在加载原料信息…"
      @retry="loadMaterials"
    >
      <template #empty-action>
        <el-button v-if="hasFilters" @click="resetFilters">清除筛选</el-button>
      </template>

      <section class="table-panel" aria-label="全部原料信息">
        <div class="table-panel__header">
          <span>原料信息（按原料名称统一统计）</span>
          <el-button text :icon="RefreshRight" :loading="loading" @click="loadMaterials">刷新</el-button>
        </div>
        <el-table
          v-loading="loading"
          :data="rows"
          :row-key="rowKey"
          :expand-row-keys="expandedKeys"
          stripe
          @expand-change="handleExpandChange"
        >
          <el-table-column type="expand" width="44">
            <template #default="{ row }">
              <MaterialLotStockTable :material-name="row.name" :refresh-token="refreshedAt" />
            </template>
          </el-table-column>
          <el-table-column label="原料名称 / 编码" min-width="210" fixed="left">
            <template #default="{ row }">
              <span class="cell-primary">{{ row.name }}</span>
              <span class="cell-secondary">编码：{{ row.codes }}</span>
              <span v-if="row.members.length > 1" class="cell-secondary">同名 {{ row.members.length }} 个编码</span>
            </template>
          </el-table-column>
          <el-table-column label="默认包装规格" width="188" align="right">
            <template #default="{ row }">
              <span :class="row.specText === '—' ? 'muted-text' : 'weight-value'">{{ row.specText }}</span>
            </template>
          </el-table-column>
          <el-table-column label="默认规格说明" min-width="150" show-overflow-tooltip>
            <template #default="{ row }">
              <span :class="row.specNoteText === '—' ? 'muted-text' : ''">{{ row.specNoteText }}</span>
            </template>
          </el-table-column>
          <el-table-column label="默认供应商" min-width="150" show-overflow-tooltip>
            <template #default="{ row }">{{ row.supplierText }}</template>
          </el-table-column>
          <el-table-column label="单位" width="84" align="center">
            <template #default="{ row }">{{ row.unitText }}</template>
          </el-table-column>
          <el-table-column label="状态" width="96" align="center">
            <template #default="{ row }">
              <el-tag :type="row.statusTag" effect="plain">{{ row.statusText }}</el-tag>
            </template>
          </el-table-column>
          <el-table-column label="可用重量(kg)" width="128" align="right">
            <template #default="{ row }"><span class="numeric weight-value">{{ formatWeight(row.available) }}</span></template>
          </el-table-column>
          <el-table-column label="待取样(kg)" width="112" align="right">
            <template #default="{ row }"><span class="numeric">{{ formatWeight(row.pending) }}</span></template>
          </el-table-column>
          <el-table-column label="已领未退(kg)" width="124" align="right">
            <template #default="{ row }"><span class="numeric">{{ formatWeight(row.issued) }}</span></template>
          </el-table-column>
          <el-table-column label="过期重量(kg)" width="120" align="right">
            <template #default="{ row }"><span class="numeric">{{ formatWeight(row.expired) }}</span></template>
          </el-table-column>
          <el-table-column label="合计重量(kg)" width="124" align="right">
            <template #default="{ row }"><span class="numeric">{{ formatWeight(row.total) }}</span></template>
          </el-table-column>
          <template #empty><div class="empty-hint">暂无原料数据</div></template>
        </el-table>
        <div class="table-panel__footer">
          <span>当前结果 {{ rows.length }} 条</span>
          <span class="numeric">可用重量合计 {{ formatWeight(totalAvailable) }} kg</span>
          <span v-if="rows.length >= 200">已达单次查询上限，请缩小筛选范围</span>
          <span v-else>同名不同编码按名称合并统计；展开可查看各编码批次的包装规格与包装数量明细</span>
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
</style>
