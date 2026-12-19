<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRoute } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { RefreshRight, Search } from '@element-plus/icons-vue'
import { deleteReturn, fetchIssues, fetchReturns } from '../api/operations'
import { fetchMaterials } from '../api/resources'
import AsyncState from '../components/AsyncState.vue'
import IssueCreateDrawer from '../components/IssueCreateDrawer.vue'
import IssueDetailDrawer from '../components/IssueDetailDrawer.vue'
import IssueTable from '../components/IssueTable.vue'
import ReturnDialog from '../components/ReturnDialog.vue'
import ReturnEditDialog from '../components/ReturnEditDialog.vue'
import { useAuthStore } from '../stores/auth'
import type { IssueRecord, Material, ReturnOrder } from '../types/api'
import { getErrorMessage } from '../utils/errors'
import { formatDateTime, formatWeight } from '../utils/format'
import { groupMaterialsByName } from '../utils/materials'

const route = useRoute()
const auth = useAuthStore()
const activeTab = ref<'pending' | 'history'>('pending')
const rows = ref<IssueRecord[]>([])
const pendingReturns = ref<ReturnOrder[]>([])
const materials = ref<Material[]>([])
const materialId = ref<number | null>(null)
const orderNo = ref('')
const loading = ref(false)
const error = ref('')
const returnOpen = ref(false)
const detailOpen = ref(false)
const restoreOpen = ref(false)
const restoreReturn = ref<ReturnOrder | null>(null)
const editReturnOpen = ref(false)
const editingReturnIssue = ref<IssueRecord | null>(null)
const selectedIssue = ref<IssueRecord | null>(null)
const selectedId = ref<number | null>(null)
const deletingId = ref<number | null>(null)
const canReturn = computed(() => auth.hasRole(['ADMIN', 'WAREHOUSE']))
const canEditReturn = computed(() => auth.hasRole(['ADMIN', 'WAREHOUSE']))
const canPost = computed(() => auth.hasRole(['ADMIN', 'WAREHOUSE', 'PRODUCTION']))
const canDelete = computed(() => auth.hasRole(['ADMIN']))
const hasFilters = computed(() => Boolean(materialId.value || orderNo.value.trim()))
const materialGroups = computed(() => groupMaterialsByName(materials.value))

async function load() {
  if (loading.value) return
  loading.value = true
  error.value = ''
  const base = { material_id: materialId.value || undefined, order_no: orderNo.value.trim() || undefined, limit: 200 }
  try {
    const returnsPromise = fetchReturns({ pending_reentry: true, material_id: materialId.value || undefined, limit: 200 })
    if (activeTab.value === 'pending') {
      const [issued, partial] = await Promise.all([fetchIssues({ ...base, status: 'ISSUED' }), fetchIssues({ ...base, status: 'PARTIALLY_RETURNED' })])
      rows.value = [...issued, ...partial].sort((a, b) => b.created_at.localeCompare(a.created_at))
      const requestedId = Number(route.query.issue)
      const requested = rows.value.find((item) => item.id === requestedId)
      if (requested && !returnOpen.value && !detailOpen.value) {
        if (canReturn.value && requested.status === 'ISSUED') openReturn(requested)
        else openDetail(requested)
      }
    } else {
      rows.value = await fetchIssues(base)
    }
    pendingReturns.value = await returnsPromise
  } catch (reason) { error.value = getErrorMessage(reason, '退料记录加载失败') }
  finally { loading.value = false }
}

function reset() { materialId.value = null; orderNo.value = ''; void load() }
function openDetail(row: IssueRecord) { selectedId.value = row.id; detailOpen.value = true }
function openReturn(row: IssueRecord) { if (!canReturn.value || row.status !== 'ISSUED') return; selectedIssue.value = row; returnOpen.value = true }
function changeTab() { rows.value = []; void load() }
function openRestore(row: ReturnOrder) { restoreReturn.value = row; restoreOpen.value = true }
function openEditReturn(row: IssueRecord) { if (!canEditReturn.value || !row.return_order) return; editingReturnIssue.value = row; editReturnOpen.value = true }

async function removeReturn(row: ReturnOrder) {
  if (!canDelete.value) return
  try {
    await ElMessageBox.confirm(
      `将物理删除退料单 ${row.order_no} 及其全部流水版本。原领用和其他后续记录不会删除，库存会自动重算。`,
      '确认删除错误退料',
      { confirmButtonText: '物理删除', cancelButtonText: '取消', type: 'warning', confirmButtonClass: 'el-button--danger' },
    )
  } catch { return }
  deletingId.value = row.id
  try {
    const result = await deleteReturn(row.id)
    ElMessage.success(result.message)
    await load()
  } catch (reason) {
    ElMessage.error(getErrorMessage(reason, '删除退料失败'))
  } finally {
    deletingId.value = null
  }
}

async function restored() {
  restoreOpen.value = false
  restoreReturn.value = null
  await load()
}

onMounted(async () => {
  await load()
  try { materials.value = await fetchMaterials({ limit: 200 }) } catch { /* 筛选选项失败不妨碍真实单据展示 */ }
})
</script>

<template>
  <div class="page">
    <div class="page-heading">
      <div class="page-heading__copy"><h1>退料管理</h1><p>退料关联原领用单，数量由后端计算；所有登录角色可查看，仅仓库角色可过账。</p></div>
      <div class="page-heading__actions"><span v-if="!canReturn" class="permission-note">当前角色仅可查看，不能执行退料</span><el-button :icon="RefreshRight" :loading="loading" @click="load">刷新</el-button></div>
    </div>
    <el-alert type="info" title="跨批次领用的余料归入最后一个被消耗包装所属批次；若该批次已过期，将同时生成 EXPIRED 流水且不回到可用库存。" show-icon :closable="false" />

    <el-tabs v-model="activeTab" @tab-change="changeTab">
      <el-tab-pane label="待退料" name="pending" /><el-tab-pane label="全部领用记录" name="history" />
    </el-tabs>
    <section class="toolbar" aria-label="退料记录筛选">
      <div class="toolbar__field"><label for="return-material">原料名称</label><el-select id="return-material" v-model="materialId" filterable clearable placeholder="全部原料名称" style="width: 240px" @change="load"><el-option v-for="group in materialGroups" :key="group.representative.id" :value="group.representative.id" :label="group.label" /></el-select></div>
      <div class="toolbar__field"><label for="return-order">领用单号</label><el-input id="return-order" v-model="orderNo" clearable placeholder="输入单号关键词" style="width: 220px" @keyup.enter="load" @clear="load" /></div>
      <el-button type="primary" :icon="Search" :loading="loading" @click="load">查询</el-button><el-button :disabled="loading" @click="reset">重置</el-button>
    </section>
    <section v-if="pendingReturns.length" class="table-panel pending-return-panel" aria-label="待补录退料">
      <div class="table-panel__header"><span>待补录退料（暂停计入库存）</span><span>{{ pendingReturns.length }} 条</span></div>
      <el-table :data="pendingReturns" row-key="id">
        <el-table-column label="退料单号 / 原领用单号" min-width="220"><template #default="{ row }"><span class="cell-primary numeric">{{ row.order_no }}</span><span class="cell-secondary numeric">{{ row.issue_order_no }}</span></template></el-table-column>
        <el-table-column label="原料" min-width="150"><template #default="{ row }">{{ row.material.code }} / {{ row.material.name }}</template></el-table-column>
        <el-table-column label="退料量（kg）" width="128" align="right"><template #default="{ row }"><span class="weight-value">{{ formatWeight(row.return_weight) }}</span></template></el-table-column>
        <el-table-column label="退料时间" width="164"><template #default="{ row }"><span class="numeric">{{ formatDateTime(row.returned_at) }}</span></template></el-table-column>
        <el-table-column label="待补录原因" min-width="180"><template #default="{ row }">{{ row.issue_order_id ? '等待上游入库或取样恢复' : '原领用已删除，需补录领用' }}</template></el-table-column>
        <el-table-column label="操作" width="176" fixed="right" align="center"><template #default="{ row }"><div class="inline-actions"><el-button v-if="!row.issue_order_id && canPost" text type="primary" @click="openRestore(row)">补录领用</el-button><el-button v-if="canDelete" text type="danger" :loading="deletingId === row.id" @click="removeReturn(row)">删除</el-button></div></template></el-table-column>
      </el-table>
    </section>
    <el-alert v-if="error && rows.length" type="error" :title="`刷新失败：${error}，保留上次成功数据。`" show-icon :closable="false" />

    <AsyncState :loading="loading && !rows.length" :error="rows.length ? '' : error" :empty="!loading && !error && !rows.length" :empty-text="activeTab === 'pending' ? '暂无待退料领用单' : '暂无领用记录'" loading-text="正在加载领用与退料数据…" @retry="load">
      <template #empty-action><el-button v-if="hasFilters" @click="reset">清除筛选</el-button></template>
      <section class="table-panel">
        <div class="table-panel__header"><span>{{ activeTab === 'pending' ? '待退及未完成状态' : '全部领用与退料记录' }}</span><span>同时考虑 ISSUED 与 PARTIALLY_RETURNED 状态</span></div>
        <IssueTable :rows="rows" :loading="loading" @detail="openDetail">
          <template #actions="{ row }"><el-button text type="primary" @click="openDetail(row)">详情</el-button><el-button v-if="activeTab === 'pending' && canReturn && row.status === 'ISSUED'" text type="primary" @click="openReturn(row)">退料</el-button><el-tooltip v-else-if="activeTab === 'pending' && row.status !== 'ISSUED'" content="当前后端仅允许 ISSUED 状态执行退料"><el-button text disabled>不可退</el-button></el-tooltip><el-button v-if="activeTab === 'history' && row.return_order && canEditReturn" text type="primary" @click="openEditReturn(row)">编辑退料</el-button><el-button v-if="activeTab === 'history' && row.return_order && canDelete" text type="danger" :loading="deletingId === row.return_order.id" @click="removeReturn(row.return_order)">删除退料</el-button></template>
        </IssueTable>
        <div class="table-panel__footer"><span>当前结果 {{ rows.length }} 条</span><span>退料请求只提交 request_id 与 remark</span></div>
      </section>
    </AsyncState>
    <ReturnDialog v-model="returnOpen" :issue="selectedIssue" @saved="load" />
    <IssueDetailDrawer v-model="detailOpen" :issue-id="selectedId" />
    <IssueCreateDrawer v-model="restoreOpen" :materials="materials" :restore-return="restoreReturn" @saved="restored" />
    <ReturnEditDialog v-model="editReturnOpen" :issue="editingReturnIssue" @saved="load" />
  </div>
</template>

<style scoped>
.permission-note { color: var(--text-muted); font-size: 12px; }
.pending-return-panel { margin: 16px 0; border-left: 3px solid var(--color-warning); }
</style>
