<script setup lang="ts">
import { computed, nextTick, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { Plus, RefreshRight, Search, Upload } from '@element-plus/icons-vue'
import { deleteInbound, fetchInbounds, fetchMaterials, fetchSuppliers } from '../api/resources'
import AsyncState from '../components/AsyncState.vue'
import BulkImportDialog from '../components/BulkImportDialog.vue'
import InboundCreatePanel from '../components/InboundCreatePanel.vue'
import InboundDetailDrawer from '../components/InboundDetailDrawer.vue'
import InboundEditDialog from '../components/InboundEditDialog.vue'
import { useAuthStore } from '../stores/auth'
import type { InboundListItem, InboundStatus, Material, Supplier } from '../types/api'
import { getErrorMessage } from '../utils/errors'
import { formatDate, formatTime, formatWeight, formatWeightCompact } from '../utils/format'
import { materialUnit } from '../utils/materials'

const route = useRoute()
const router = useRouter()
const auth = useAuthStore()
const inbounds = ref<InboundListItem[]>([])
const materials = ref<Material[]>([])
const suppliers = ref<Supplier[]>([])
const loading = ref(false)
const materialsLoading = ref(false)
const loadError = ref('')
const materialsError = ref('')
const statusFilter = ref<'' | InboundStatus>('')
const materialFilter = ref<number | null>(null)
const lotNumberFilter = ref('')
const createPanelRef = ref<InstanceType<typeof InboundCreatePanel> | null>(null)
const detailDrawerOpen = ref(false)
const selectedInboundId = ref<number | null>(null)
const editDialogOpen = ref(false)
const editingInbound = ref<InboundListItem | null>(null)
const bulkImportOpen = ref(false)
const canCreate = computed(() => auth.hasPermission('inbound.create'))
const canEdit = computed(() => auth.hasPermission('inbound.edit'))
const canDelete = computed(() => auth.hasPermission('inbound.delete'))
const deletingId = ref<number | null>(null)
const hasFilters = computed(() => Boolean(statusFilter.value || materialFilter.value || lotNumberFilter.value.trim()))

async function loadInbounds() {
  if (loading.value) return
  loading.value = true
  loadError.value = ''
  try {
    inbounds.value = await fetchInbounds({
      status: statusFilter.value || undefined,
      material_id: materialFilter.value || undefined,
      lot_number: lotNumberFilter.value.trim() || undefined,
      limit: 200,
    })
  } catch (error) {
    loadError.value = getErrorMessage(error, '入库记录加载失败')
  } finally {
    loading.value = false
  }
}

async function loadMaterials() {
  if (materialsLoading.value) return
  materialsLoading.value = true
  materialsError.value = ''
  try {
    materials.value = await fetchMaterials({ limit: 200 })
  } catch (error) {
    materialsError.value = getErrorMessage(error, '原料选项加载失败')
  } finally {
    materialsLoading.value = false
  }
}

async function loadSuppliers() {
  try { suppliers.value = await fetchSuppliers({ limit: 200 }) }
  catch { /* 供应商选项失败时仍可手动输入供应商 */ }
}

function resetFilters() {
  statusFilter.value = ''
  materialFilter.value = null
  lotNumberFilter.value = ''
  void loadInbounds()
}

async function focusCreate() {
  if (!canCreate.value) return
  await nextTick()
  createPanelRef.value?.focus?.()
}

function openDetail(inbound: InboundListItem) {
  selectedInboundId.value = inbound.id
  detailDrawerOpen.value = true
}

function isInitialInbound(inbound: InboundListItem) {
  return inbound.order_no.startsWith('INI')
}

function openEdit(inbound: InboundListItem) {
  if (!canEdit.value || isInitialInbound(inbound)) return
  editingInbound.value = inbound
  editDialogOpen.value = true
}

function goSampling(inbound: InboundListItem) {
  void router.push({ name: 'sampling', query: { inbound: String(inbound.id) } })
}

async function removeInbound(inbound: InboundListItem) {
  if (!canDelete.value) return
  try {
    await ElMessageBox.confirm(
      `将物理删除入库单 ${inbound.order_no} 及其全部流水版本。关联取样、领用和退料记录不会删除；无法重算的记录会标记为“待补录”并暂停计入库存。保留的待补录取样记录可在“取样管理”页查看和删除；也可使用“新建入库”重新录入相同原料和批号进行恢复。`,
      '确认删除错误入库',
      { confirmButtonText: '物理删除', cancelButtonText: '取消', type: 'warning', confirmButtonClass: 'el-button--danger' },
    )
  } catch { return }
  deletingId.value = inbound.id
  try {
    const result = await deleteInbound(inbound.id)
    const pending = result.pending_sample_count + result.pending_issue_count + result.pending_return_count
    const sampleTip = result.pending_sample_count ? '；待补录取样记录可在“取样管理”页查看或删除' : ''
    ElMessage.success(pending ? `${result.message}；${pending} 条关联记录待补录${sampleTip}` : result.message)
    if (selectedInboundId.value === inbound.id) detailDrawerOpen.value = false
    await loadInbounds()
  } catch (error) {
    ElMessage.error(getErrorMessage(error, '删除入库失败'))
  } finally {
    deletingId.value = null
  }
}

watch(
  () => route.query.action,
  (action) => {
    if (action === 'create' && canCreate.value) {
      void focusCreate()
      void router.replace({ name: 'inbounds' })
    }
  },
  { immediate: true },
)

onMounted(() => {
  void loadMaterials()
  void loadSuppliers()
  void loadInbounds()
})
</script>

<template>
  <div class="page">
    <div class="page-heading">
      <div class="page-heading__copy">
        <h1>入库管理</h1>
        <p>左侧录入新入库单；一次入库对应一种原料或包材和一个批次，按包装规格（原料 kg/包、包材 pc/包）× 包装数量（包）登记，实际领用始终按整个包装领取；右侧核对入库记录。</p>
      </div>
      <div class="page-heading__actions">
        <el-button v-if="canCreate" :icon="Upload" @click="bulkImportOpen = true">批量导入</el-button>
        <span v-if="!canCreate" class="permission-note">当前角色仅可查看入库记录</span>
      </div>
    </div>

    <div class="workspace-split">
      <aside class="workspace-sidebar">
        <InboundCreatePanel
          v-if="canCreate"
          ref="createPanelRef"
          :materials="materials"
          :suppliers="suppliers"
          :materials-error="materialsError"
          :materials-loading="materialsLoading"
          @saved="loadInbounds"
          @reload-materials="loadMaterials"
        />
        <section v-else class="workspace-panel workspace-panel--fill" aria-label="新建入库">
          <div class="workspace-panel__header">
            <div>
              <h2>新建入库</h2>
              <span class="workspace-panel__sub">当前角色不可录入</span>
            </div>
          </div>
          <div class="workspace-panel__body">
            <el-empty :image-size="64" description="当前角色仅可查看入库记录" />
          </div>
        </section>
      </aside>

      <section class="table-panel records-panel" aria-label="入库单列表">
        <div class="table-panel__header">
          <span>入库记录</span>
          <el-button text :icon="RefreshRight" :loading="loading" @click="loadInbounds">刷新</el-button>
        </div>
        <div class="records-panel__filters" aria-label="入库筛选">
          <div class="toolbar__field">
            <label for="inbound-status">单据状态</label>
            <el-select id="inbound-status" v-model="statusFilter" placeholder="全部状态" style="width: 112px" @change="loadInbounds">
              <el-option label="全部状态" value="" />
              <el-option label="待取样" value="PENDING_SAMPLE" />
              <el-option label="已完成" value="COMPLETED" />
            </el-select>
          </div>
          <div class="toolbar__field">
            <label for="inbound-material">原料</label>
            <el-select
              id="inbound-material"
              v-model="materialFilter"
              filterable
              clearable
              placeholder="全部原料"
              style="width: 168px"
              :loading="materialsLoading"
              @change="loadInbounds"
            >
              <el-option v-for="material in materials" :key="material.id" :value="material.id" :label="`${material.code} / ${material.name}${material.material_category === 'PACKAGING' ? '（包材）' : ''}`" />
            </el-select>
          </div>
          <div class="toolbar__field">
            <label for="inbound-lot">原料/包材批号</label>
            <el-input
              id="inbound-lot"
              v-model="lotNumberFilter"
              clearable
              placeholder="输入原料/包材批号关键词"
              style="width: 148px"
              @keyup.enter="loadInbounds"
              @clear="loadInbounds"
            />
          </div>
          <el-button type="primary" :icon="Search" :loading="loading" @click="loadInbounds">查询</el-button>
          <el-button :disabled="loading" @click="resetFilters">重置</el-button>
        </div>

        <div class="records-panel__body">
          <el-alert
            v-if="materialsError && !canCreate"
            type="warning"
            :title="`原料筛选选项未完整加载：${materialsError}`"
            show-icon
            :closable="false"
          >
            <el-button text type="primary" size="small" @click="loadMaterials">重新加载原料</el-button>
          </el-alert>
          <el-alert
            v-if="loadError && inbounds.length"
            type="error"
            :title="`刷新失败：${loadError}，当前保留上次成功数据。`"
            show-icon
            :closable="false"
          />

          <AsyncState
            :loading="loading && !inbounds.length"
            :error="inbounds.length ? '' : loadError"
            :empty="!loading && !loadError && !inbounds.length"
            :empty-text="hasFilters ? '没有符合筛选条件的入库单' : '暂无入库记录'"
            :empty-description="hasFilters ? '可调整状态、原料或批号后重新查询。' : '在左侧填写入库单后，可在此核对批次、包装与取样记录。'"
            loading-text="正在加载入库记录…"
            @retry="loadInbounds"
          >
            <template #empty-action>
              <el-button v-if="hasFilters" @click="resetFilters">清除筛选</el-button>
              <el-button v-else-if="canCreate" type="primary" :icon="Plus" @click="focusCreate">去左侧录入</el-button>
            </template>

            <div class="records-table-wrap">
              <el-table v-loading="loading" :data="inbounds" row-key="id" stripe height="100%" class="inbound-table">
                <el-table-column label="原料" min-width="144" show-overflow-tooltip>
                  <template #default="{ row }">
                    <span class="cell-primary">{{ row.material.code }}</span>
                    <span class="cell-secondary">{{ row.material.name }}</span>
                  </template>
                </el-table-column>
                <el-table-column label="原料/包材批号" min-width="140" show-overflow-tooltip>
                  <template #default="{ row }">
                    <span class="cell-primary numeric">{{ row.lot_number }}</span>
                  </template>
                </el-table-column>
                <el-table-column label="入库日期" width="100">
                  <template #default="{ row }">
                    <span class="cell-primary numeric">{{ formatDate(row.received_at) }}</span>
                    <span class="cell-secondary numeric">{{ formatTime(row.received_at) }}</span>
                  </template>
                </el-table-column>
                <el-table-column label="规格" width="92" align="right">
                  <template #default="{ row }">
                    <span class="numeric">{{ formatWeightCompact(row.package_weight) }} {{ materialUnit(row.material) }}</span>
                  </template>
                </el-table-column>
                <el-table-column label="数量" width="72" align="right">
                  <template #default="{ row }"><span class="numeric">{{ row.package_count }} 包</span></template>
                </el-table-column>
                <el-table-column label="总量" width="108" align="right">
                  <template #default="{ row }"><span class="weight-value numeric">{{ formatWeight(row.total_weight, materialUnit(row.material)) }} {{ materialUnit(row.material) }}</span></template>
                </el-table-column>
                <el-table-column label="供应商" min-width="96" show-overflow-tooltip>
                  <template #default="{ row }">{{ row.supplier || '—' }}</template>
                </el-table-column>
                <el-table-column label="有效期" width="104">
                  <template #default="{ row }"><span class="numeric">{{ formatDate(row.expiry_date) }}</span></template>
                </el-table-column>
                <el-table-column label="操作" width="184" fixed="right" align="center">
                  <template #default="{ row }">
                    <div class="inline-actions">
                      <el-button text type="primary" @click="openDetail(row)">详情</el-button>
                      <el-button v-if="canEdit && !isInitialInbound(row)" text type="primary" @click="openEdit(row)">编辑</el-button>
                      <el-button v-if="row.status === 'PENDING_SAMPLE'" text type="primary" @click="goSampling(row)">去取样</el-button>
                      <el-button v-if="canDelete" text type="danger" :loading="deletingId === row.id" @click="removeInbound(row)">删除</el-button>
                    </div>
                  </template>
                </el-table-column>
                <template #empty><div class="empty-hint">暂无入库数据</div></template>
              </el-table>
            </div>
          </AsyncState>
        </div>

        <div class="table-panel__footer">
          <span>当前结果 {{ inbounds.length }} 条</span>
          <span v-if="inbounds.length >= 200">已达单次查询上限，请缩小筛选范围</span>
          <span v-else>原料单位 kg（三位小数），包材单位 pc（整数，不显示小数位）</span>
        </div>
      </section>
    </div>

    <InboundEditDialog v-model="editDialogOpen" :inbound="editingInbound" :suppliers="suppliers" @saved="loadInbounds" />
    <InboundDetailDrawer v-model="detailDrawerOpen" :inbound-id="selectedInboundId" @changed="loadInbounds" />
    <BulkImportDialog v-model="bulkImportOpen" operation="inbound" @imported="loadInbounds" />
  </div>
</template>

<style scoped>
.permission-note {
  color: var(--text-muted);
  font-size: 12px;
}

.inbound-table :deep(.cell) {
  padding: 0 8px;
}

.inbound-table :deep(.inline-actions) {
  gap: 2px;
}

.inbound-table :deep(.el-button.is-text) {
  padding: 4px;
}
</style>
