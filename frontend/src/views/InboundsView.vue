<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { Plus, RefreshRight, Search } from '@element-plus/icons-vue'
import { deleteInbound, fetchInbounds, fetchMaterials } from '../api/resources'
import AsyncState from '../components/AsyncState.vue'
import InboundCreateDialog from '../components/InboundCreateDialog.vue'
import InboundDetailDrawer from '../components/InboundDetailDrawer.vue'
import InboundEditDialog from '../components/InboundEditDialog.vue'
import { useAuthStore } from '../stores/auth'
import type { InboundListItem, InboundStatus, Material } from '../types/api'
import { getErrorMessage } from '../utils/errors'
import { formatDate, formatDateTime, formatWeight } from '../utils/format'
import { inboundStatusLabel, packagingCountLabel, packagingCountTagType } from '../utils/labels'

const route = useRoute()
const router = useRouter()
const auth = useAuthStore()
const inbounds = ref<InboundListItem[]>([])
const materials = ref<Material[]>([])
const loading = ref(false)
const materialsLoading = ref(false)
const loadError = ref('')
const materialsError = ref('')
const statusFilter = ref<'' | InboundStatus>('')
const materialFilter = ref<number | null>(null)
const lotNumberFilter = ref('')
const createDialogOpen = ref(false)
const detailDrawerOpen = ref(false)
const selectedInboundId = ref<number | null>(null)
const editDialogOpen = ref(false)
const editingInbound = ref<InboundListItem | null>(null)
const canCreate = computed(() => auth.hasRole(['ADMIN', 'WAREHOUSE']))
const canEdit = computed(() => auth.hasRole(['ADMIN', 'WAREHOUSE']))
const canDelete = computed(() => auth.hasRole(['ADMIN']))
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

function resetFilters() {
  statusFilter.value = ''
  materialFilter.value = null
  lotNumberFilter.value = ''
  void loadInbounds()
}

function openCreate() {
  if (canCreate.value) createDialogOpen.value = true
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
      openCreate()
      void router.replace({ name: 'inbounds' })
    }
  },
  { immediate: true },
)

onMounted(() => {
  void loadMaterials()
  void loadInbounds()
})
</script>

<template>
  <div class="page">
    <div class="page-heading">
      <div class="page-heading__copy">
        <h1>入库管理</h1>
        <p>一次入库对应一种原料和一个批次；按包装规格（kg/包）× 包装数量（包）登记，包装数量为 1 视为单独包装，大于 1 视为整包装；实际领用始终按整个包装领取。</p>
      </div>
      <div class="page-heading__actions">
        <span v-if="!canCreate" class="permission-note">当前角色仅可查看入库记录</span>
        <el-button v-if="canCreate" type="primary" :icon="Plus" @click="openCreate">新建入库</el-button>
      </div>
    </div>

    <section class="toolbar" aria-label="入库筛选">
      <div class="toolbar__field">
        <label for="inbound-status">单据状态</label>
        <el-select id="inbound-status" v-model="statusFilter" style="width: 136px" @change="loadInbounds">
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
          style="width: 220px"
          :loading="materialsLoading"
          @change="loadInbounds"
        >
          <el-option v-for="material in materials" :key="material.id" :value="material.id" :label="`${material.code} / ${material.name}`" />
        </el-select>
      </div>
      <div class="toolbar__field">
        <label for="inbound-lot">原料/包材批号</label>
        <el-input
          id="inbound-lot"
          v-model="lotNumberFilter"
          clearable
          placeholder="输入原料/包材批号关键词"
          style="width: 200px"
          @keyup.enter="loadInbounds"
          @clear="loadInbounds"
        />
      </div>
      <el-button type="primary" :icon="Search" :loading="loading" @click="loadInbounds">查询</el-button>
      <el-button :disabled="loading" @click="resetFilters">重置</el-button>
    </section>

    <el-alert
      v-if="materialsError"
      type="warning"
      :title="`原料筛选选项未完整加载：${materialsError}`"
      show-icon
      :closable="false"
    >
      <el-button text type="primary" @click="loadMaterials">重新加载原料</el-button>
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
      :empty-description="hasFilters ? '可调整状态、原料或批号后重新查询。' : '完成入库后，可在此核对批次、包装与取样记录。'"
      loading-text="正在加载入库记录…"
      @retry="loadInbounds"
    >
      <template #empty-action>
        <el-button v-if="hasFilters" @click="resetFilters">清除筛选</el-button>
        <el-button v-else-if="canCreate" type="primary" :icon="Plus" @click="openCreate">新建入库</el-button>
      </template>

      <section class="table-panel" aria-label="入库单列表">
        <div class="table-panel__header">
          <span>入库单与批次重量</span>
          <el-button text :icon="RefreshRight" :loading="loading" @click="loadInbounds">刷新</el-button>
        </div>
        <el-table v-loading="loading" :data="inbounds" row-key="id" stripe>
          <el-table-column label="入库单号 / 原料/包材批号" min-width="228" fixed="left" show-overflow-tooltip>
            <template #default="{ row }">
              <span class="cell-primary numeric">{{ row.order_no }}</span>
              <span class="cell-secondary">{{ row.lot_number }}</span>
            </template>
          </el-table-column>
          <el-table-column label="原料" min-width="156" show-overflow-tooltip>
            <template #default="{ row }">
              <span class="cell-primary">{{ row.material.code }}</span>
              <span class="cell-secondary">{{ row.material.name }}</span>
            </template>
          </el-table-column>
          <el-table-column label="状态" width="92" align="center">
            <template #default="{ row }">
              <el-tag :type="row.status === 'COMPLETED' ? 'success' : 'warning'" effect="plain">
                {{ inboundStatusLabel(row.status) }}
              </el-tag>
            </template>
          </el-table-column>
          <el-table-column label="包装类型" width="100" align="center">
            <template #default="{ row }">
              <el-tag :type="packagingCountTagType(row.package_count)" effect="plain">
                {{ packagingCountLabel(row.package_count) }}
              </el-tag>
            </template>
          </el-table-column>
          <el-table-column label="包装规格（kg/包）" width="156" align="right">
            <template #default="{ row }">
              <span class="numeric">{{ formatWeight(row.package_weight) }} kg/包</span>
            </template>
          </el-table-column>
          <el-table-column label="包装数量（包）" prop="package_count" width="112" align="right" />
          <el-table-column label="入库总重（kg）" width="136" align="right">
            <template #default="{ row }"><span class="weight-value">{{ formatWeight(row.total_weight) }}</span></template>
          </el-table-column>
          <el-table-column label="当前余量（kg）" width="136" align="right">
            <template #default="{ row }"><span class="weight-value">{{ formatWeight(row.current_weight) }}</span></template>
          </el-table-column>
          <el-table-column label="供应商" min-width="136" show-overflow-tooltip>
            <template #default="{ row }">{{ row.supplier || '—' }}</template>
          </el-table-column>
          <el-table-column label="有效期" width="112">
            <template #default="{ row }"><span class="numeric">{{ formatDate(row.expiry_date) }}</span></template>
          </el-table-column>
          <el-table-column label="入库时间" width="164">
            <template #default="{ row }"><span class="numeric">{{ formatDateTime(row.received_at) }}</span></template>
          </el-table-column>
          <el-table-column prop="operator_name" label="操作人" width="104" />
          <el-table-column label="操作" width="264" fixed="right" align="center">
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
        <div class="table-panel__footer">
          <span>当前结果 {{ inbounds.length }} 条</span>
          <span v-if="inbounds.length >= 200">已达单次查询上限，请缩小筛选范围</span>
          <span v-else>重量单位统一为 kg，保留三位小数</span>
        </div>
      </section>
    </AsyncState>

    <InboundCreateDialog
      v-model="createDialogOpen"
      :materials="materials"
      :materials-error="materialsError"
      @saved="loadInbounds"
      @reload-materials="loadMaterials"
    />
    <InboundEditDialog v-model="editDialogOpen" :inbound="editingInbound" @saved="loadInbounds" />
    <InboundDetailDrawer v-model="detailDrawerOpen" :inbound-id="selectedInboundId" @changed="loadInbounds" />
  </div>
</template>

<style scoped>
.permission-note {
  color: var(--text-muted);
  font-size: 12px;
}
</style>
