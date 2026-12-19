<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { RefreshRight } from '@element-plus/icons-vue'
import { fetchExpiryLots } from '../api/operations'
import AsyncState from '../components/AsyncState.vue'
import ExpireDialog from '../components/ExpireDialog.vue'
import { useAuthStore } from '../stores/auth'
import type { ExpiryLot, ExpiryStatus, LotDetail } from '../types/api'
import { getErrorMessage } from '../utils/errors'
import { addWeight, formatDate, formatWeight } from '../utils/format'
import { expiryStatusLabel, expiryTagType, lotStatusLabel } from '../utils/labels'

const auth = useAuthStore()
const rows = ref<ExpiryLot[]>([])
const loading = ref(false)
const error = ref('')
const statusFilter = ref<'' | ExpiryStatus>('')
const keyword = ref('')
const dialogOpen = ref(false)
const selected = ref<ExpiryLot | null>(null)
const lastResult = ref<LotDetail | null>(null)
const canProcess = computed(() => auth.hasRole(['ADMIN', 'WAREHOUSE']))
const filteredRows = computed(() => rows.value.filter((item) => {
  const statusMatches = !statusFilter.value || item.expiry_status === statusFilter.value
  const key = keyword.value.trim().toLowerCase()
  const keywordMatches = !key || item.lot.lot_number.toLowerCase().includes(key) || item.lot.material.code.toLowerCase().includes(key) || item.lot.material.name.toLowerCase().includes(key)
  return statusMatches && keywordMatches
}))

async function load() {
  if (loading.value) return
  loading.value = true
  error.value = ''
  try { rows.value = await fetchExpiryLots() }
  catch (reason) { error.value = getErrorMessage(reason, '有效期批次加载失败') }
  finally { loading.value = false }
}

function daysText(days: number) { return days > 0 ? `距到期 ${days} 天` : days === 0 ? '今天到期' : `已过期 ${Math.abs(days)} 天` }
function processWeight(item: ExpiryLot) { return addWeight(item.lot.available_weight, item.lot.pending_sample_weight) }
function openProcess(item: ExpiryLot) { if (!canProcess.value || item.expiry_status !== 'EXPIRED_PENDING') return; selected.value = item; dialogOpen.value = true }
function processed(result: LotDetail) { lastResult.value = result; void load() }

onMounted(load)
</script>

<template>
  <div class="page">
    <div class="page-heading"><div class="page-heading__copy"><h1>有效期管理</h1><p>到期日当天仍可使用，次日才视为过期；过期库存需人工确认，不代表实物已销毁。</p></div><div class="page-heading__actions"><span v-if="!canProcess" class="permission-note">当前角色仅可查看，不能执行过期处理</span><el-button :icon="RefreshRight" :loading="loading" @click="load">刷新</el-button></div></div>
    <el-alert type="info" title="临近过期仅作提醒；已过期待处理批次由 ADMIN/WAREHOUSE 确认后生成 EXPIRED 流水，已处理记录保留用于追溯。" show-icon :closable="false" />
    <el-alert v-if="lastResult" type="success" :title="`批次 ${lastResult.lot_number} 已完成过期处理，后端返回批次当前余量 ${formatWeight(lastResult.current_weight)} kg，状态 ${lotStatusLabel(lastResult.status)}。`" show-icon :closable="false" />

    <section class="toolbar" aria-label="有效期批次筛选">
      <div class="toolbar__field"><label for="expiry-status">预警状态</label><el-select id="expiry-status" v-model="statusFilter" style="width: 168px"><el-option label="全部状态" value="" /><el-option label="临近过期" value="EXPIRING" /><el-option label="已过期待处理" value="EXPIRED_PENDING" /><el-option label="已过期已处理" value="EXPIRED_PROCESSED" /></el-select></div>
      <div class="toolbar__field"><label for="expiry-keyword">批次或原料</label><el-input id="expiry-keyword" v-model="keyword" clearable placeholder="输入关键词" style="width: 220px" /></div>
    </section>
    <el-alert v-if="error && rows.length" type="error" :title="`刷新失败：${error}，保留上次成功数据。`" show-icon :closable="false" />

    <AsyncState :loading="loading && !rows.length" :error="rows.length ? '' : error" :empty="!loading && !error && !filteredRows.length" :empty-text="rows.length ? '没有符合筛选条件的有效期批次' : '暂无临期或过期批次'" loading-text="正在检查批次有效期…" @retry="load">
      <section class="table-panel">
        <div class="table-panel__header"><span>临期与过期批次</span><span>可处理数量 = 可用 + 待取样</span></div>
        <el-table v-loading="loading" :data="filteredRows" row-key="lot.id" stripe>
          <el-table-column label="批次 / 原料" min-width="200" fixed="left"><template #default="{ row }"><span class="cell-primary">{{ row.lot.lot_number }}</span><span class="cell-secondary">{{ row.lot.material.code }} / {{ row.lot.material.name }}</span></template></el-table-column>
          <el-table-column label="预警状态" width="136" align="center"><template #default="{ row }"><el-tag :type="expiryTagType(row.expiry_status)" effect="plain">{{ expiryStatusLabel(row.expiry_status) }}</el-tag></template></el-table-column>
          <el-table-column label="有效期 / 到期天数" width="176"><template #default="{ row }"><span class="cell-primary numeric">{{ formatDate(row.lot.expiry_date) }}</span><span class="cell-secondary">{{ daysText(row.days_to_expiry) }}</span></template></el-table-column>
          <el-table-column label="可用库存" width="128" align="right"><template #default="{ row }"><span class="numeric">{{ formatWeight(row.lot.available_weight) }}</span></template></el-table-column>
          <el-table-column label="待取样" width="128" align="right"><template #default="{ row }"><span class="numeric">{{ formatWeight(row.lot.pending_sample_weight) }}</span></template></el-table-column>
          <el-table-column label="已过期库存" width="136" align="right"><template #default="{ row }"><span class="weight-value expired-value">{{ formatWeight(row.lot.expired_weight) }}</span></template></el-table-column>
          <el-table-column label="批次库存" width="136" align="right"><template #default="{ row }"><span class="weight-value">{{ formatWeight(row.lot.stock_weight) }}</span></template></el-table-column>
          <el-table-column label="可处理数量" width="136" align="right"><template #default="{ row }"><span class="weight-value">{{ formatWeight(processWeight(row)) }}</span></template></el-table-column>
          <el-table-column prop="lot.package_count" label="包装数" width="80" align="right" />
          <el-table-column label="操作" width="120" fixed="right" align="center"><template #default="{ row }"><el-button v-if="canProcess && row.expiry_status === 'EXPIRED_PENDING'" text type="danger" @click="openProcess(row)">过期处理</el-button><span v-else class="muted-text">{{ row.expiry_status === 'EXPIRED_PENDING' ? '仅可查看' : '无需处理' }}</span></template></el-table-column>
          <template #empty><div class="empty-hint">暂无有效期预警批次</div></template>
        </el-table>
        <div class="table-panel__footer"><span>当前显示 {{ filteredRows.length }} / {{ rows.length }} 批</span><span>重量单位：kg，保留三位小数</span></div>
      </section>
    </AsyncState>
    <ExpireDialog v-model="dialogOpen" :item="selected" @saved="processed" />
  </div>
</template>

<style scoped>.permission-note { color: var(--text-muted); font-size: 12px; }.expired-value { color: var(--color-danger); }</style>
