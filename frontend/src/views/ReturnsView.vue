<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { RefreshRight, Search } from '@element-plus/icons-vue'
import { deleteReturn, fetchIssues, fetchReturns } from '../api/operations'
import { fetchMaterials } from '../api/resources'
import AsyncState from '../components/AsyncState.vue'
import BatchReturnDialog from '../components/BatchReturnDialog.vue'
import IssueCreateDrawer from '../components/IssueCreateDrawer.vue'
import IssueTable from '../components/IssueTable.vue'
import ReturnActionPanel from '../components/ReturnActionPanel.vue'
import ReturnDetailDrawer from '../components/ReturnDetailDrawer.vue'
import ReturnEditDialog from '../components/ReturnEditDialog.vue'
import { ISSUE_SCOPE_LABELS, useIssueScope } from '../composables/useIssueScope'
import { useAuthStore } from '../stores/auth'
import type { IssueRecord, Material, ReturnOrder } from '../types/api'
import { getErrorMessage } from '../utils/errors'
import { formatDateTime, formatWeight } from '../utils/format'
import { materialInScope, materialUnit, scopeForMaterial } from '../utils/materials'
import { issueStatusLabel } from '../utils/labels'
import { groupMaterialsByName } from '../utils/materials'

const route = useRoute()
const router = useRouter()
const auth = useAuthStore()
const rows = ref<IssueRecord[]>([])
const queue = ref<IssueRecord[]>([])
const pendingReturns = ref<ReturnOrder[]>([])
const materials = ref<Material[]>([])
const materialId = ref<number | null>(null)
const orderNo = ref('')
const loading = ref(false)
const error = ref('')
const detailOpen = ref(false)
const restoreOpen = ref(false)
const restoreReturn = ref<ReturnOrder | null>(null)
const editReturnOpen = ref(false)
const editingReturnIssue = ref<IssueRecord | null>(null)
const selectedIssue = ref<IssueRecord | null>(null)
const selectedReturn = ref<ReturnOrder | null>(null)
const batchReturnOpen = ref(false)
const selectedReturnIds = ref<number[]>([])
const deletingId = ref<number | null>(null)
const canReturn = computed(() => auth.hasPermission('return.create'))
const canEditReturn = computed(() => auth.hasPermission('return.edit'))
const canPost = computed(() => auth.hasPermission('issue.create'))
const canDelete = computed(() => auth.hasPermission('return.delete'))
const { scope: materialScope, setScope: setMaterialScope } = useIssueScope()
const scopeLabel = computed(() => ISSUE_SCOPE_LABELS[materialScope.value])
function isReturnableIssue(item: IssueRecord) {
  return item.status === 'ISSUED' && !item.pending_reentry && Number(item.expected_return_weight) > 0
}
const scopedQueue = computed(() =>
  queue.value.filter((item) => materialInScope(item.material, materialScope.value)),
)
const returnableQueue = computed(() => scopedQueue.value.filter(isReturnableIssue))
const selectedReturnIssues = computed(() =>
  returnableQueue.value.filter((item) => selectedReturnIds.value.includes(item.id)),
)
const allReturnSelected = computed(() =>
  returnableQueue.value.length > 0 && selectedReturnIssues.value.length === returnableQueue.value.length,
)
const someReturnSelected = computed(() =>
  selectedReturnIssues.value.length > 0 && selectedReturnIssues.value.length < returnableQueue.value.length,
)
const hasFilters = computed(() => Boolean(materialId.value || orderNo.value.trim()))
const materialGroups = computed(() => groupMaterialsByName(materials.value))
const hasNextPending = computed(() => scopedQueue.value.some((item) => item.status === 'ISSUED' && item.id !== selectedIssue.value?.id))

function lotSummary(row: IssueRecord): string {
  const lots = [...new Set(row.packages.map((item) => item.lot_number).filter(Boolean))]
  return lots.length ? lots.join('、') : '—'
}

async function load() {
  if (loading.value) return
  loading.value = true
  error.value = ''
  const base = { material_id: materialId.value || undefined, order_no: orderNo.value.trim() || undefined, limit: 200 }
  try {
    const [returns, queueParts, nextRows] = await Promise.all([
      fetchReturns({ pending_reentry: true, material_id: materialId.value || undefined, limit: 200 }),
      Promise.all([
        fetchIssues({ status: 'ISSUED', limit: 200 }),
        fetchIssues({ status: 'PARTIALLY_RETURNED', limit: 200 }),
      ]),
      fetchIssues(base),
    ])
    pendingReturns.value = returns
    queue.value = [...queueParts[0], ...queueParts[1]].sort((a, b) => b.created_at.localeCompare(a.created_at))
    rows.value = nextRows
    const requestedId = Number(route.query.issue)
    if (requestedId) {
      const requested = queue.value.find((item) => item.id === requestedId) || rows.value.find((item) => item.id === requestedId)
      if (requested) {
        if (canReturn.value && requested.status === 'ISSUED') {
          const targetScope = scopeForMaterial(requested.material)
          if (materialScope.value !== targetScope) setMaterialScope(targetScope)
          selectIssue(requested)
        } else {
          openDetail(requested)
        }
      }
      void router.replace({ name: 'returns' })
    }
  } catch (reason) { error.value = getErrorMessage(reason, '退料记录加载失败') }
  finally { loading.value = false }
}

function reset() { materialId.value = null; orderNo.value = ''; void load() }
function openDetail(row: IssueRecord) { selectedReturn.value = row.return_order; detailOpen.value = true }
function selectIssue(row: IssueRecord) { selectedIssue.value = row }
function selectNextPending() {
  const next = scopedQueue.value.find((item) => item.status === 'ISSUED' && item.id !== selectedIssue.value?.id)
  selectedIssue.value = next || null
}

watch(materialScope, () => {
  if (selectedIssue.value && materialInScope(selectedIssue.value.material, materialScope.value)) return
  selectedIssue.value = scopedQueue.value.find((item) => item.status === 'ISSUED') || null
})

watch(returnableQueue, (list) => {
  const allowed = new Set(list.map((item) => item.id))
  selectedReturnIds.value = selectedReturnIds.value.filter((id) => allowed.has(id))
})

function handleSelectAll(value: string | number | boolean) {
  selectedReturnIds.value = value ? returnableQueue.value.map((item) => item.id) : []
}

function handleSelectOne(id: number, value: string | number | boolean) {
  if (value) {
    if (!selectedReturnIds.value.includes(id)) {
      selectedReturnIds.value = [...selectedReturnIds.value, id]
    }
  } else {
    selectedReturnIds.value = selectedReturnIds.value.filter((item) => item !== id)
  }
}

async function handleBatchReturned() {
  selectedReturnIds.value = []
  const currentId = selectedIssue.value?.id
  await load()
  if (!currentId || !scopedQueue.value.some((item) => item.id === currentId && isReturnableIssue(item))) {
    selectedIssue.value = scopedQueue.value.find(isReturnableIssue) || null
  }
}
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
      <div class="page-heading__copy">
        <h1>退料管理</h1>
        <p>左侧选择待退料单并登记退料，退料数量由后端按原领用单计算、不可手改；右侧查看退料记录，仅仓库角色可过账退料。</p>
      </div>
      <div class="page-heading__actions"><span v-if="!canReturn" class="permission-note">当前角色仅可查看，不能执行退料</span></div>
    </div>

    <div class="workspace-split">
      <aside class="workspace-sidebar">
        <section class="workspace-panel queue-panel" aria-label="待退料单">
          <div class="workspace-panel__header">
            <div>
              <h2>待退料单</h2>
              <span class="workspace-panel__sub">{{ scopedQueue.length }} 单待处理<template v-if="selectedReturnIssues.length"> · 已选 {{ selectedReturnIssues.length }}</template></span>
            </div>
            <div class="queue-header-actions">
              <el-button v-if="canReturn" text type="primary" :disabled="!selectedReturnIssues.length" @click="batchReturnOpen = true">批量退料{{ selectedReturnIssues.length ? '（' + selectedReturnIssues.length + '）' : '' }}</el-button>
              <el-button text :icon="RefreshRight" :loading="loading" aria-label="刷新待退料列表" @click="load" />
            </div>
          </div>
          <div class="queue-body">
            <div v-if="loading && !scopedQueue.length" class="queue-loading">正在加载待退料单…</div>
            <div v-else-if="scopedQueue.length" class="queue-list">
              <div class="queue-columns">
                <el-checkbox
                  :model-value="allReturnSelected"
                  :indeterminate="someReturnSelected"
                  :disabled="!canReturn || !returnableQueue.length"
                  size="small"
                  aria-label="全选当前类型待退料单"
                  @change="handleSelectAll"
                />
                <span>名称</span>
                <span class="queue-col-lot">批号</span>
                <span class="queue-col-qty">应退</span>
              </div>
              <el-tooltip
                v-for="item in scopedQueue"
                :key="item.id"
                placement="right"
                :show-after="150"
                :hide-after="0"
              >
                <template #content>
                  <div class="queue-tooltip">
                    <div><span>批号：</span>{{ lotSummary(item) }}</div>
                    <div><span>原料：</span>{{ item.material.code }} / {{ item.material.name }}</div>
                    <div><span>状态：</span>{{ item.pending_reentry ? '待补录' : issueStatusLabel(item.status) }}</div>
                    <div><span>需求量 D：</span>{{ formatWeight(item.requested_weight, materialUnit(item.material)) }} {{ materialUnit(item.material) }}</div>
                    <div><span>领取量 W：</span>{{ formatWeight(item.actual_weight, materialUnit(item.material)) }} {{ materialUnit(item.material) }}</div>
                    <div><span>应退量 R：</span>{{ formatWeight(item.expected_return_weight, materialUnit(item.material)) }} {{ materialUnit(item.material) }}</div>
                    <div><span>已退：</span>{{ formatWeight(item.returned_weight, materialUnit(item.material)) }} {{ materialUnit(item.material) }}</div>
                    <div><span>领用时间：</span>{{ formatDateTime(item.issued_at || item.created_at) }}</div>
                  </div>
                </template>
                <div
                  role="button"
                  tabindex="0"
                  class="queue-row"
                  :class="{ 'is-selected': selectedIssue?.id === item.id, 'is-muted': !isReturnableIssue(item) }"
                  @click="selectIssue(item)"
                  @keydown.enter.prevent="selectIssue(item)"
                  @keydown.space.prevent="selectIssue(item)"
                >
                  <el-checkbox
                    v-if="isReturnableIssue(item)"
                    :model-value="selectedReturnIds.includes(item.id)"
                    :disabled="!canReturn"
                    size="small"
                    :aria-label="'选择 ' + item.material.name + ' ' + lotSummary(item)"
                    @click.stop
                    @change="handleSelectOne(item.id, $event)"
                  />
                  <span v-else class="queue-check-placeholder" aria-hidden="true" />
                  <span class="queue-item__name">{{ item.material.name }}</span>
                  <span class="queue-item__lot numeric">{{ lotSummary(item) }}</span>
                  <span class="queue-item__qty numeric">{{ formatWeight(item.expected_return_weight, materialUnit(item.material)) }} {{ materialUnit(item.material) }}</span>
                </div>
              </el-tooltip>
            </div>
            <el-empty v-else :image-size="44" :description="`当前类型（${scopeLabel}）暂无待退料领用单`">
              <p class="queue-empty-hint">领用后可在此登记退料</p>
            </el-empty>
          </div>
        </section>

        <ReturnActionPanel
          :issue="selectedIssue"
          :has-next="hasNextPending"
          @saved="load"
          @next="selectNextPending"
        />
      </aside>

      <section class="table-panel records-panel" aria-label="退料记录">
        <div class="table-panel__header">
          <span>退料记录</span>
          <el-button text :icon="RefreshRight" :loading="loading" @click="load">刷新</el-button>
        </div>
        <div class="records-panel__filters" aria-label="退料记录筛选">
          <div class="toolbar__field">
            <label for="return-material">原料名称</label>
            <el-select id="return-material" v-model="materialId" filterable clearable placeholder="全部原料名称" style="width: 170px" @change="load">
              <el-option v-for="group in materialGroups" :key="group.representative.id" :value="group.representative.id" :label="group.label" />
            </el-select>
          </div>
          <div class="toolbar__field">
            <label for="return-order">领用单号</label>
            <el-input id="return-order" v-model="orderNo" clearable placeholder="输入单号关键词" style="width: 150px" @keyup.enter="load" @clear="load" />
          </div>
          <el-button type="primary" :icon="Search" :loading="loading" @click="load">查询</el-button>
          <el-button :disabled="loading" @click="reset">重置</el-button>
        </div>

        <div class="records-panel__body">
          <section v-if="pendingReturns.length" class="pending-return-panel" aria-label="待补录退料">
            <div class="pending-return-panel__header">
              <span>待补录退料（暂停计入库存）</span>
              <span>{{ pendingReturns.length }} 条</span>
            </div>
            <el-table :data="pendingReturns" row-key="id" max-height="170" size="small">
              <el-table-column label="退料单号 / 原领用单号" min-width="220">
                <template #default="{ row }">
                  <span class="cell-primary numeric">{{ row.order_no }}</span>
                  <span class="cell-secondary numeric">{{ row.issue_order_no }}</span>
                </template>
              </el-table-column>
              <el-table-column label="原料" min-width="150">
                <template #default="{ row }">{{ row.material.code }} / {{ row.material.name }}</template>
              </el-table-column>
              <el-table-column label="退料量" width="138" align="right">
                <template #default="{ row }"><span class="weight-value">{{ formatWeight(row.return_weight, materialUnit(row.material)) }} {{ materialUnit(row.material) }}</span></template>
              </el-table-column>
              <el-table-column label="退料时间" width="164">
                <template #default="{ row }"><span class="numeric">{{ formatDateTime(row.returned_at) }}</span></template>
              </el-table-column>
              <el-table-column label="待补录原因" min-width="180">
                <template #default="{ row }">{{ row.issue_order_id ? '等待上游入库或取样恢复' : '原领用已删除，需补录领用' }}</template>
              </el-table-column>
              <el-table-column label="操作" width="176" fixed="right" align="center">
                <template #default="{ row }">
                  <div class="inline-actions">
                    <el-button v-if="!row.issue_order_id && canPost" text type="primary" @click="openRestore(row)">补录领用</el-button>
                    <el-button v-if="canDelete" text type="danger" :loading="deletingId === row.id" @click="removeReturn(row)">删除</el-button>
                  </div>
                </template>
              </el-table-column>
              <template #empty><div class="empty-hint">暂无待补录退料</div></template>
            </el-table>
          </section>
          <el-alert v-if="error && rows.length" type="error" :title="`刷新失败：${error}，保留上次成功数据。`" show-icon :closable="false" />

          <AsyncState
            :loading="loading && !rows.length"
            :error="rows.length ? '' : error"
            :empty="!loading && !error && !rows.length"
            :empty-text="'暂无领用记录'"
            :empty-description="hasFilters ? '可调整原料名称或领用单号后重新查询。' : '所有领用单都会显示在这里。'"
            loading-text="正在加载领用与退料数据…"
            @retry="load"
          >
            <template #empty-action><el-button v-if="hasFilters" @click="reset">清除筛选</el-button></template>

            <div class="records-table-wrap">
              <IssueTable :rows="rows" :loading="loading" height="100%" lot-mode @detail="openDetail">
                <template #actions="{ row }">
                  <el-button text type="primary" @click="openDetail(row)">详情</el-button>
                  <el-button v-if="row.return_order && canEditReturn" text type="primary" @click="openEditReturn(row)">编辑退料</el-button>
                  <el-button v-if="row.return_order && canDelete" text type="danger" :loading="deletingId === row.return_order.id" @click="removeReturn(row.return_order)">删除退料</el-button>
                </template>
              </IssueTable>
            </div>
          </AsyncState>
        </div>

        <div class="table-panel__footer">
          <span>当前结果 {{ rows.length }} 条</span>
          <span>包含全部状态的领用记录与退料进度</span>
        </div>
      </section>
    </div>

    <ReturnDetailDrawer v-model="detailOpen" :return-order="selectedReturn" />
    <IssueCreateDrawer v-model="restoreOpen" :materials="materials" :restore-return="restoreReturn" @saved="restored" />
    <ReturnEditDialog v-model="editReturnOpen" :issue="editingReturnIssue" @saved="load" />
    <BatchReturnDialog v-model="batchReturnOpen" :issues="selectedReturnIssues" @saved="handleBatchReturned" />
  </div>
</template>

<style scoped>
.permission-note { color: var(--text-muted); font-size: 12px; }

.queue-panel {
  flex: 0 0 auto;
  height: 190px;
}

.queue-body {
  display: flex;
  flex: 1 1 auto;
  flex-direction: column;
  min-height: 0;
  overflow: hidden;
}

.queue-loading {
  display: flex;
  flex: 1 1 auto;
  align-items: center;
  justify-content: center;
  padding: 12px 14px;
  color: var(--text-muted);
  font-size: 12px;
}

.queue-list {
  flex: 1 1 auto;
  min-height: 0;
  overflow-y: auto;
}

.queue-body > .el-empty {
  flex: 1 1 auto;
  min-height: 0;
  padding: 8px 0;
}

.queue-header-actions {
  display: flex;
  flex: 0 0 auto;
  align-items: center;
  gap: 2px;
}

.queue-header-actions .el-button + .el-button {
  margin-left: 0;
}

.queue-columns,
.queue-row {
  display: grid;
  grid-template-columns: 18px minmax(0, 1fr) 122px 94px;
  align-items: center;
  gap: 8px;
  width: 100%;
}

.queue-columns {
  padding: 4px 14px;
  border-bottom: 1px solid var(--border-color);
  background: var(--surface-muted);
  color: var(--text-muted);
  font-size: 11px;
}

.queue-columns .queue-col-lot,
.queue-columns .queue-col-qty {
  text-align: right;
}

.queue-check-placeholder {
  width: 18px;
}

.queue-row {
  padding: 5px 14px;
  border: 0;
  border-bottom: 1px solid var(--border-color);
  border-left: 3px solid transparent;
  background: #fff;
  color: var(--text-regular);
  font-size: 12px;
  cursor: pointer;
  text-align: left;
}

.queue-row:hover {
  background: var(--surface-muted);
}

.queue-row.is-selected {
  border-left-color: var(--color-primary);
  background: var(--color-primary-soft);
}

.queue-row.is-muted {
  color: var(--text-muted);
}

.queue-item__name,
.queue-item__lot {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.queue-item__lot,
.queue-item__qty {
  text-align: right;
  white-space: nowrap;
}

.queue-item__qty {
  color: var(--color-primary-dark);
  font-weight: 650;
}

.queue-tooltip {
  display: flex;
  flex-direction: column;
  gap: 2px;
  line-height: 1.5;
}

.queue-tooltip span {
  color: rgba(255, 255, 255, 0.72);
}

.queue-empty-hint {
  margin: 4px 0 0;
  color: var(--text-muted);
  font-size: 12px;
}

.pending-return-panel {
  flex: 0 0 auto;
  border-bottom: 1px solid var(--border-color);
  border-left: 3px solid var(--color-warning);
}

.pending-return-panel__header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 6px 12px;
  background: #fff9ee;
  color: var(--color-warning);
  font-size: 12px;
  font-weight: 600;
}
</style>
