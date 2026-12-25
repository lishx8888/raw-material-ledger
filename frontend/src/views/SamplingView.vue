<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import dayjs from 'dayjs'
import { ElMessage, ElMessageBox } from 'element-plus'
import { RefreshRight } from '@element-plus/icons-vue'
import { updateConfig } from '../api/operations'
import { deleteSample, fetchConfigs, fetchInboundDetail, fetchInbounds, fetchPendingSamples, fetchSampledRecords, sampleInbound } from '../api/resources'
import AsyncState from '../components/AsyncState.vue'
import BatchSampleDialog from '../components/BatchSampleDialog.vue'
import OperatorSelect from '../components/OperatorSelect.vue'
import { ISSUE_SCOPE_LABELS, useIssueScope } from '../composables/useIssueScope'
import { useOperationOperator } from '../composables/useOperationOperator'
import { usePayloadRequestId } from '../composables/usePayloadRequestId'
import { useAuthStore } from '../stores/auth'
import type { InboundDetail, InboundListItem, LotDetail, SampleRecordItem, SystemConfig } from '../types/api'
import { getErrorMessage } from '../utils/errors'
import { materialInScope, materialUnit, scopeForMaterial } from '../utils/materials'
import {
  currentDateTimeValue,
  DATETIME_VALUE_FORMAT,
  disableFutureDate,
  formatDate,
  formatDateTime,
  formatWeight,
  isWeightGreaterThan,
  normalizeWeight,
  quantityMax,
  quantityMin,
  quantityPrecision,
  subtractWeight,
  toDateTimeValue,
} from '../utils/format'

const route = useRoute()
const router = useRouter()
const auth = useAuthStore()
const queue = ref<InboundListItem[]>([])
const pendingSamples = ref<LotDetail[]>([])
const pendingSampleError = ref('')
const sampledRecords = ref<SampleRecordItem[]>([])
const sampledError = ref('')
const removingSampleId = ref<number | null>(null)
const configs = ref<SystemConfig[]>([])
const pageLoading = ref(false)
const pageError = ref('')
const queueRefreshing = ref(false)
const queueError = ref('')
const selectedInboundId = ref<number | null>(null)
const selectedSampleIds = ref<number[]>([])
const batchSampleOpen = ref(false)
const detail = ref<InboundDetail | null>(null)
const detailLoading = ref(false)
const detailError = ref('')
const selectedPackageId = ref<number | null>(null)
const sampledAt = ref(currentDateTimeValue())
const sampleWeightInput = ref<number | null>(0.06)
const {
  value: operatorValue,
  employees: operatorEmployees,
  loading: operatorLoading,
  adminName: operatorAdminName,
  load: loadOperators,
  resetToDefault: resetOperatorDefault,
  payload: operatorPayload,
} = useOperationOperator('SAMPLE', () => (sampledAt.value ? dayjs(sampledAt.value).format('YYYY-MM-DD') : ''))
const saving = ref(false)
const submitError = ref('')
const completed = ref(false)
const defaultSettingOpen = ref(false)
const defaultSettingInput = ref<number | null>(null)
const defaultSettingSaving = ref(false)
const defaultSettingError = ref('')
let detailSequence = 0

const { scope: materialScope, setScope: setMaterialScope } = useIssueScope()
const scopeLabel = computed(() => ISSUE_SCOPE_LABELS[materialScope.value])
const scopedQueue = computed(() =>
  queue.value.filter((item) => materialInScope(item.material, materialScope.value)),
)
const selectedSampleInbounds = computed(() =>
  scopedQueue.value.filter((item) => selectedSampleIds.value.includes(item.id)),
)
const allSamplesSelected = computed(() =>
  scopedQueue.value.length > 0 && selectedSampleInbounds.value.length === scopedQueue.value.length,
)
const someSamplesSelected = computed(() =>
  selectedSampleInbounds.value.length > 0 && selectedSampleInbounds.value.length < scopedQueue.value.length,
)
const scopedPendingSamples = computed(() =>
  pendingSamples.value.filter((item) => materialInScope(item.material, materialScope.value)),
)
const canOperate = computed(() => auth.hasPermission('sample.create'))
const canDeleteSample = computed(() => auth.hasPermission('sample.delete'))
const canSetDefaultSample = computed(() => auth.hasPermission('config.manage'))
const defaultSampleWeight = computed(() => {
  const raw = configs.value.find((item) => item.key === 'sample_weight_kg')?.value
  const value = raw ? Number(raw) : NaN
  return Number.isFinite(value) && value > 0 ? value : 0.06
})
const sampleWeight = computed(() => normalizeWeight(sampleWeightInput.value))
const isPackaging = computed(() => detail.value?.material.material_category === 'PACKAGING')
const stockUnit = computed(() => materialUnit(detail.value?.material))
const selectedPackage = computed(
  () => detail.value?.packages.find((item) => item.id === selectedPackageId.value) || null,
)
const expectedRemainder = computed(() =>
  selectedPackage.value && sampleWeight.value
    ? subtractWeight(selectedPackage.value.current_weight, sampleWeight.value)
    : null,
)
const disabledPackageIds = computed(() => {
  if (!detail.value || !sampleWeight.value) return []
  if (saving.value) return detail.value.packages.map((item) => item.id)
  if (isPackaging.value) return []
  return detail.value.packages
    .filter((item) => !isWeightGreaterThan(item.current_weight, sampleWeight.value))
    .map((item) => item.id)
})
function openDefaultSetting() {
  defaultSettingInput.value = defaultSampleWeight.value
  defaultSettingError.value = ''
  defaultSettingOpen.value = true
}

async function saveDefaultSetting() {
  if (defaultSettingSaving.value) return
  const normalized = normalizeWeight(defaultSettingInput.value)
  if (!normalized || !isWeightGreaterThan(normalized, '0')) {
    defaultSettingError.value = '默认取样数量必须大于 0 且最多三位小数'
    return
  }
  defaultSettingSaving.value = true
  defaultSettingError.value = ''
  try {
    const updated = await updateConfig('sample_weight_kg', normalized)
    const index = configs.value.findIndex((item) => item.key === 'sample_weight_kg')
    if (index >= 0) configs.value[index] = updated
    else configs.value = [...configs.value, updated]
    if (!detail.value || (!isPending.value && !isPackaging.value)) {
      sampleWeightInput.value = defaultSampleWeight.value
    }
    ElMessage.success('默认取样数量已更新')
    defaultSettingOpen.value = false
  } catch (error) {
    defaultSettingError.value = getErrorMessage(error, '默认取样数量保存失败')
  } finally {
    defaultSettingSaving.value = false
  }
}

function selectDefaultPackage() {
  if (!detail.value) {
    selectedPackageId.value = null
    return
  }
  const packages = [...detail.value.packages].sort((left, right) => left.package_no - right.package_no)
  if (isPackaging.value) {
    selectedPackageId.value = packages[0]?.id ?? null
    return
  }
  const weight = sampleWeight.value
  const candidate = packages.find((item) =>
    weight ? isWeightGreaterThan(item.current_weight, weight) : true,
  ) || packages[0] || null
  selectedPackageId.value = candidate ? candidate.id : null
}

const isPending = computed(() => detail.value?.status === 'PENDING_SAMPLE' && !completed.value)
const canSubmit = computed(
  () =>
    canOperate.value &&
    isPending.value &&
    Boolean(sampleWeight.value) &&
    (!isPackaging.value || Number.isInteger(Number(sampleWeight.value))) &&
    Boolean(sampledAt.value) &&
    selectedPackageId.value !== null &&
    !saving.value,
)
const { requestId, regenerate } = usePayloadRequestId(() => ({
  inbound_id: selectedInboundId.value,
  package_id: selectedPackageId.value,
  sample_weight: sampleWeight.value,
  sampled_at: sampledAt.value || null,
  remark: null,
  ...operatorPayload(),
}))

async function selectInbound(inbound: InboundListItem) {
  if (saving.value) return
  selectedInboundId.value = inbound.id
  selectedPackageId.value = null
  sampledAt.value = toDateTimeValue(inbound.received_at) || currentDateTimeValue()
  sampleWeightInput.value = inbound.material.material_category === 'PACKAGING' ? 1 : defaultSampleWeight.value
  submitError.value = ''
  completed.value = false
  resetOperatorDefault()
  await loadSelectedDetail()
}

async function loadSelectedDetail() {
  if (!selectedInboundId.value) return
  const inboundId = selectedInboundId.value
  const sequence = ++detailSequence
  detailLoading.value = true
  detailError.value = ''
  detail.value = null
  try {
    const result = await fetchInboundDetail(inboundId)
    if (sequence === detailSequence) {
      detail.value = result
      selectDefaultPackage()
    }
  } catch (error) {
    if (sequence === detailSequence) detailError.value = getErrorMessage(error, '待取样批次详情加载失败')
  } finally {
    if (sequence === detailSequence) detailLoading.value = false
  }
}

watch(sampleWeight, () => {
  if (!detail.value || !isPending.value) return
  const selected = selectedPackage.value
  if (selected && !disabledPackageIds.value.includes(selected.id)) return
  selectDefaultPackage()
})

async function refreshQueue() {
  if (queueRefreshing.value) return
  queueRefreshing.value = true
  queueError.value = ''
  sampledError.value = ''
  try {
    const [inbounds, pendingRows, sampledRows] = await Promise.all([
      fetchInbounds({ status: 'PENDING_SAMPLE', limit: 200 }),
      fetchPendingSamples().catch((error) => {
        pendingSampleError.value = getErrorMessage(error, '待补录取样列表加载失败')
        return [] as LotDetail[]
      }),
      fetchSampledRecords().catch((error) => {
        sampledError.value = getErrorMessage(error, '已取样记录加载失败')
        return [] as SampleRecordItem[]
      }),
    ])
    queue.value = inbounds
    pendingSamples.value = pendingRows
    sampledRecords.value = sampledRows
  } catch (error) {
    queueError.value = getErrorMessage(error, '待取样列表刷新失败')
  } finally {
    queueRefreshing.value = false
  }
}

async function loadPage() {
  if (pageLoading.value) return
  pageLoading.value = true
  pageError.value = ''
  void loadOperators()
  detailSequence += 1
  detailLoading.value = false
  detail.value = null
  selectedInboundId.value = null
  selectedPackageId.value = null
  completed.value = false
  pendingSampleError.value = ''
  sampledError.value = ''
  try {
    const [inbounds, configRows, pendingRows, sampledRows] = await Promise.all([
      fetchInbounds({ status: 'PENDING_SAMPLE', limit: 200 }),
      fetchConfigs(),
      fetchPendingSamples().catch((error) => {
        pendingSampleError.value = getErrorMessage(error, '待补录取样列表加载失败')
        return [] as LotDetail[]
      }),
      fetchSampledRecords().catch((error) => {
        sampledError.value = getErrorMessage(error, '已取样记录加载失败')
        return [] as SampleRecordItem[]
      }),
    ])
    queue.value = inbounds
    configs.value = configRows
    pendingSamples.value = pendingRows
    sampledRecords.value = sampledRows
    sampleWeightInput.value = defaultSampleWeight.value
    const requestedId = Number(route.query.inbound)
    const requestedTarget = inbounds.find((item) => item.id === requestedId)
    if (requestedTarget) {
      const targetScope = scopeForMaterial(requestedTarget.material)
      if (materialScope.value !== targetScope) setMaterialScope(targetScope)
      await selectInbound(requestedTarget)
    } else {
      const first = scopedQueue.value[0]
      if (first) await selectInbound(first)
    }
  } catch (error) {
    pageError.value = getErrorMessage(error, '取样工作区加载失败')
  } finally {
    pageLoading.value = false
  }
}

async function continueNext() {
  const next = scopedQueue.value[0]
  if (next) await selectInbound(next)
  else {
    detail.value = null
    selectedInboundId.value = null
    selectedPackageId.value = null
    completed.value = false
  }
}

watch(materialScope, async () => {
  if (saving.value) return
  if (selectedInboundId.value && scopedQueue.value.some((item) => item.id === selectedInboundId.value)) return
  completed.value = false
  const next = scopedQueue.value[0]
  if (next) {
    await selectInbound(next)
  } else {
    detailSequence += 1
    detailLoading.value = false
    selectedInboundId.value = null
    selectedPackageId.value = null
    detail.value = null
    completed.value = false
  }
})

async function removePendingSample(lot: LotDetail) {
  if (!lot.sample || !canDeleteSample.value) return
  try {
    await ElMessageBox.confirm(
      `将物理删除批次 ${lot.lot_number} 的取样记录及其全部流水版本。关联领用、退料不会删除；无法重算的记录会标记为“待补录”并暂停计入库存。如需恢复原批次，可按相同原料和批号重新入库后再取样。`,
      '确认删除待补录取样',
      { confirmButtonText: '物理删除', cancelButtonText: '取消', type: 'warning', confirmButtonClass: 'el-button--danger' },
    )
  } catch {
    return
  }
  removingSampleId.value = lot.sample.id
  pendingSampleError.value = ''
  try {
    const result = await deleteSample(lot.sample.id)
    ElMessage.success(result.message)
    pendingSamples.value = await fetchPendingSamples()
  } catch (error) {
    ElMessage.error(getErrorMessage(error, '删除取样失败'))
  } finally {
    removingSampleId.value = null
  }
}

function handleOperatorChange() {
  submitError.value = ''
}

async function submitSample() {
  if (!canSubmit.value || !detail.value || !selectedPackage.value || !selectedPackageId.value) return
  submitError.value = ''
  try {
    const message = isPackaging.value
      ? `业务时间 ${formatDateTime(sampledAt.value)}：确认包材 ${detail.value.material.name} 从第 ${selectedPackage.value.package_no} 包取样（记录 ${formatWeight(sampleWeight.value, stockUnit.value)} ${stockUnit.value} 仅作留痕）？包材取样后当场返回库存，不扣减包装余量、不生成台账流水，确认后批次转为可领用。`
      : `业务时间 ${formatDateTime(sampledAt.value)}：将从第 ${selectedPackage.value.package_no} 包取样 ${formatWeight(sampleWeight.value, stockUnit.value)} ${stockUnit.value}，预计该包余量 ${formatWeight(expectedRemainder.value, stockUnit.value)} ${stockUnit.value}。后端会按历史时点重放并自动重排后续领退料，最终结果以重放为准。`
    await ElMessageBox.confirm(
      message,
      isPackaging.value ? '确认包材取样' : '确认取样过账',
      { confirmButtonText: '确认取样', cancelButtonText: '返回检查', type: 'warning' },
    )
  } catch {
    return
  }
  const inboundId = detail.value.id
  saving.value = true
  try {
    const result = await sampleInbound(inboundId, {
      request_id: requestId.value,
      package_id: selectedPackageId.value,
      sample_weight: sampleWeight.value,
      sampled_at: sampledAt.value || null,
      remark: null,
      ...operatorPayload(),
    })
    detail.value = result
    completed.value = true
    regenerate()
    ElMessage.success('取样完成，批次与每包余量已更新')
    await refreshQueue()
  } catch (error) {
    submitError.value = `${getErrorMessage(error, '取样失败')}。本次请求标识已保留，可核对后直接重试。`
  } finally {
    saving.value = false
  }
}

watch(scopedQueue, (list) => {
  const allowed = new Set(list.map((item) => item.id))
  selectedSampleIds.value = selectedSampleIds.value.filter((id) => allowed.has(id))
})

function toggleSelectAll(value: string | number | boolean) {
  selectedSampleIds.value = value ? scopedQueue.value.map((item) => item.id) : []
}

function toggleSelectOne(id: number, value: string | number | boolean) {
  if (value) {
    if (!selectedSampleIds.value.includes(id)) {
      selectedSampleIds.value = [...selectedSampleIds.value, id]
    }
  } else {
    selectedSampleIds.value = selectedSampleIds.value.filter((item) => item !== id)
  }
}

async function handleBatchSampled() {
  selectedSampleIds.value = []
  await loadPage()
}

onMounted(loadPage)
</script>

<template>
  <div class="page sampling-page">
    <div class="page-heading">
      <div class="page-heading__copy">
        <h1>取样管理</h1>
        <p>选择待取样单后，在下方填写取样数量、选择取样包装编号和取样业务时间即可提交；右侧展示已取样记录。</p>
      </div>
      <div class="page-heading__actions">
        <span v-if="!canOperate" class="permission-note">当前角色为只读，仅系统管理员和取样/质检员可提交</span>
      </div>
    </div>

    <el-alert
      v-if="!canOperate"
      type="info"
      title="只读说明：可查看待取样单和已取样记录，但不能提交取样。权限仍由后端接口最终校验。"
      show-icon
      :closable="false"
    />

    <AsyncState :loading="pageLoading" :error="pageError" loading-text="正在加载待取样单与取样记录…" @retry="loadPage">
      <el-alert
        v-if="queueError"
        type="error"
        :title="`待取样列表刷新失败：${queueError}`"
        show-icon
        :closable="false"
      />

      <section v-if="scopedPendingSamples.length || pendingSampleError" class="table-panel pending-sample-panel" aria-label="待补录取样记录">
        <div class="table-panel__header">
          <span>待补录取样记录（原入库单已删除，暂停计入库存）</span>
          <span>{{ scopedPendingSamples.length }} 条</span>
        </div>
        <el-alert v-if="pendingSampleError" type="error" :title="pendingSampleError" show-icon :closable="false" />
        <el-table :data="scopedPendingSamples" row-key="id">
          <el-table-column label="批次 / 原入库单" min-width="210">
            <template #default="{ row }">
              <span class="cell-primary">批次 {{ row.lot_number }}</span>
              <span class="cell-secondary numeric">{{ row.pending_order_no ? `原入库单 ${row.pending_order_no} 已删除` : '原入库单已删除，可重新入库恢复' }}</span>
            </template>
          </el-table-column>
          <el-table-column label="原料" min-width="150">
            <template #default="{ row }">
              <span class="cell-primary">{{ row.material.code }}</span>
              <span class="cell-secondary">{{ row.material.name }}</span>
            </template>
          </el-table-column>
          <el-table-column label="包装规格 / 数量" min-width="190">
            <template #default="{ row }">
              <span class="numeric">{{ formatWeight(row.package_weight, materialUnit(row.material)) }} {{ materialUnit(row.material) }}/包 × {{ row.package_count }} 包</span>
            </template>
          </el-table-column>
          <el-table-column label="取样时间" width="164">
            <template #default="{ row }"><span class="numeric">{{ row.sample ? formatDateTime(row.sample.sampled_at) : '—' }}</span></template>
          </el-table-column>
          <el-table-column label="取样量" width="120" align="right">
            <template #default="{ row }"><span class="numeric">{{ row.sample ? `${formatWeight(row.sample.sample_weight, materialUnit(row.material))} ${materialUnit(row.material)}` : '—' }}</span></template>
          </el-table-column>
          <el-table-column label="取样人" width="126">
            <template #default="{ row }">
              <span class="cell-primary">{{ row.sample?.operator_name || '—' }}</span>
              <span v-if="row.sample?.recorder_name && row.sample.recorder_name !== row.sample.operator_name" class="cell-secondary">录入：{{ row.sample.recorder_name }}</span>
            </template>
          </el-table-column>
          <el-table-column label="状态" width="96" align="center">
            <template #default><el-tag type="warning" effect="plain">待补录</el-tag></template>
          </el-table-column>
          <el-table-column label="操作" width="170" fixed="right" align="center">
            <template #default="{ row }">
              <el-button v-if="canDeleteSample" text type="danger" :loading="removingSampleId === row.sample?.id" @click="removePendingSample(row)">删除取样记录</el-button>
              <span v-else class="muted-text">仅管理员可删除</span>
            </template>
          </el-table-column>
          <template #empty><div class="empty-hint">暂无待补录取样记录</div></template>
        </el-table>
        <div class="table-panel__footer">
          <span>待补录取样暂停计入库存；如需恢复原批次，可在入库管理按相同原料和批号重新入库，再重新取样。</span>
        </div>
      </section>

      <div class="workspace-split">
        <aside class="workspace-sidebar">
          <section class="workspace-panel queue-panel" aria-label="待取样入库单">
            <div class="workspace-panel__header">
              <div>
                <h2>待取样单</h2>
                <span class="workspace-panel__sub">{{ scopedQueue.length }} 单待处理<template v-if="selectedSampleInbounds.length"> · 已选 {{ selectedSampleInbounds.length }}</template></span>
              </div>
              <div class="queue-header-actions">
                <el-button v-if="canOperate" text type="primary" :disabled="!selectedSampleInbounds.length" @click="batchSampleOpen = true">批量取样{{ selectedSampleInbounds.length ? '（' + selectedSampleInbounds.length + '）' : '' }}</el-button>
                <el-button text :icon="RefreshRight" :loading="queueRefreshing" aria-label="刷新待取样列表" @click="refreshQueue" />
              </div>
            </div>

            <div class="queue-body">
              <div v-if="scopedQueue.length" class="queue-list">
                <div class="queue-columns">
                  <el-checkbox
                    :model-value="allSamplesSelected"
                    :indeterminate="someSamplesSelected"
                    :disabled="!canOperate || !scopedQueue.length"
                    size="small"
                    aria-label="全选当前类型待取样单"
                    @change="toggleSelectAll"
                  />
                  <span>名称</span>
                  <span class="queue-col-lot">批号</span>
                  <span class="queue-col-qty">数量</span>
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
                      <div><span>入库单号：</span>{{ item.order_no }}</div>
                      <div><span>原料：</span>{{ item.material.code }} / {{ item.material.name }}</div>
                      <div><span>批号：</span>{{ item.lot_number }}</div>
                      <div><span>包装：</span>{{ formatWeight(item.package_weight, materialUnit(item.material)) }} {{ materialUnit(item.material) }}/包 × {{ item.package_count }} 包</div>
                      <div><span>入库总量：</span>{{ formatWeight(item.total_weight, materialUnit(item.material)) }} {{ materialUnit(item.material) }}</div>
                      <div><span>供应商：</span>{{ item.supplier || '—' }}</div>
                      <div><span>有效期：</span>{{ formatDate(item.expiry_date) }}</div>
                      <div><span>入库时间：</span>{{ formatDateTime(item.received_at) }}</div>
                    </div>
                  </template>
                  <div
                    role="button"
                    tabindex="0"
                    class="queue-row"
                    :class="{ 'is-selected': selectedInboundId === item.id && !completed }"
                    @click="selectInbound(item)"
                    @keydown.enter.prevent="selectInbound(item)"
                    @keydown.space.prevent="selectInbound(item)"
                  >
                    <el-checkbox
                      v-if="canOperate"
                      :model-value="selectedSampleIds.includes(item.id)"
                      size="small"
                      :aria-label="'选择 ' + item.material.name + ' ' + item.lot_number"
                      @click.stop
                      @change="toggleSelectOne(item.id, $event)"
                    />
                    <span v-else class="queue-check-placeholder" aria-hidden="true" />
                    <span class="queue-item__name">{{ item.material.name }}</span>
                    <span class="queue-item__lot numeric">{{ item.lot_number }}</span>
                    <span class="queue-item__qty numeric">{{ formatWeight(item.total_weight, materialUnit(item.material)) }} {{ materialUnit(item.material) }}</span>
                  </div>
                </el-tooltip>
              </div>
              <el-empty v-else :image-size="44" :description="`当前类型（${scopeLabel}）暂无待取样入库单`">
                <p class="queue-empty-hint">新入库单完成后会进入此列表</p>
              </el-empty>
              <div v-if="queue.length >= 200" class="sample-queue__limit">已达单次查询上限，请先处理当前批次</div>
            </div>
          </section>

          <section class="workspace-panel workspace-panel--fill" aria-label="取样操作">
            <div class="workspace-panel__header">
              <h2>取样操作</h2>
              <el-button v-if="canSetDefaultSample" text size="small" @click="openDefaultSetting">默认取样数量设置</el-button>
            </div>
            <div class="workspace-panel__body">
            <div v-if="detailLoading" class="action-hint">正在加载批次与包装明细…</div>
            <el-alert v-else-if="detailError" type="error" :title="detailError" show-icon :closable="false">
              <el-button text type="primary" @click="loadSelectedDetail">重新加载</el-button>
            </el-alert>
            <el-empty v-else-if="!detail" :image-size="54" :description="scopedQueue.length ? '请选择上方待取样单' : `当前类型（${scopeLabel}）没有可处理的取样任务`" />
            <template v-else>
              <div class="sample-target">
                <strong :title="detail.material.name">{{ detail.material.name }}</strong>
                <span class="numeric">{{ detail.lot_number }}</span>
                <span class="numeric">{{ formatWeight(detail.total_weight, stockUnit) }} {{ stockUnit }}</span>
              </div>

              <el-alert
                v-if="completed"
                class="result-alert"
                type="success"
                :title="`取样完成：实际取样量 ${formatWeight(detail.sample?.sample_weight, stockUnit)} ${stockUnit}`"
                show-icon
                :closable="false"
              />
              <el-alert
                v-else-if="!isPending"
                class="result-alert"
                type="warning"
                title="该入库单已不是待取样状态，请刷新列表后核对，不能重复取样"
                show-icon
                :closable="false"
              />
              <el-alert
                v-else-if="!canOperate"
                class="result-alert"
                type="info"
                title="当前角色只读，不能提交取样"
                show-icon
                :closable="false"
              />

              <div v-if="isPending && canOperate" class="action-form">
                <el-alert
                  v-if="isPackaging"
                  class="result-alert"
                  type="info"
                  title="包材取样：取样后当场返回库存，不扣减包装余量、不生成台账流水；仅保存取样确认记录，提交后批次转为可领用。"
                  show-icon
                  :closable="false"
                />
                <div class="action-field">
                  <label for="sample-weight">{{ isPackaging ? `取样数量（${stockUnit}，仅登记留痕）` : `取样数量（重量，${stockUnit}）` }}</label>
                  <el-input-number
                    id="sample-weight"
                    v-model="sampleWeightInput"
                    class="full-width"
                    :min="quantityMin(stockUnit)"
                    :max="quantityMax(stockUnit)"
                    :precision="quantityPrecision(stockUnit)"
                    :controls="false"
                    :disabled="saving"
                  />
                </div>
                <div class="action-field">
                  <label for="sample-package">取样包装编号</label>
                  <el-select
                    id="sample-package"
                    v-model="selectedPackageId"
                    class="full-width"
                    placeholder="选择包装编号"
                    :disabled="saving || !sampleWeight"
                  >
                    <el-option
                      v-for="item in detail.packages"
                      :key="item.id"
                      :value="item.id"
                      :label="`第 ${item.package_no} 包（余量 ${formatWeight(item.current_weight, stockUnit)} ${stockUnit}）`"
                      :disabled="disabledPackageIds.includes(item.id)"
                    />
                  </el-select>
                  <span v-if="selectedPackage && expectedRemainder !== null" class="action-hint numeric">
                    {{ isPackaging ? `包材取样不扣减库存，该包余量保持 ${formatWeight(selectedPackage.current_weight, stockUnit)} ${stockUnit}` : `取样后预计余量 ${formatWeight(expectedRemainder, stockUnit)} ${stockUnit}` }}
                  </span>
                </div>
                <div class="action-field">
                  <label for="sample-time">取样业务时间</label>
                  <el-date-picker
                    id="sample-time"
                    v-model="sampledAt"
                    class="full-width"
                    type="datetime"
                    :value-format="DATETIME_VALUE_FORMAT"
                    :disabled-date="disableFutureDate"
                    :clearable="false"
                    :disabled="saving"
                  />
                </div>
                <div class="action-field">
                  <label>取样操作人</label>
                  <OperatorSelect
                    v-model="operatorValue"
                    :employees="operatorEmployees"
                    :admin-name="operatorAdminName"
                    :loading="operatorLoading"
                    :disabled="saving"
                    @change="handleOperatorChange"
                  />
                </div>
                <el-alert v-if="submitError" type="error" :title="submitError" show-icon :closable="false" />
                <el-button type="primary" class="full-width" :loading="saving" :disabled="!canSubmit" @click="submitSample">
                  {{ saving ? '正在过账…' : '确认取样' }}
                </el-button>
              </div>

              <div v-else-if="completed" class="completed-actions">
                <el-button v-if="scopedQueue.length" type="primary" @click="continueNext">处理下一待取样单</el-button>
                <el-button @click="router.push('/inbounds')">返回入库管理</el-button>
              </div>
            </template>
            </div>
          </section>
        </aside>

        <section class="table-panel sampled-record-panel" aria-label="已取样记录">
          <div class="table-panel__header">
            <span>已取样记录</span>
            <el-button text :icon="RefreshRight" :loading="queueRefreshing" @click="refreshQueue">刷新</el-button>
          </div>
          <el-alert v-if="sampledError" type="error" :title="sampledError" show-icon :closable="false" />
          <div class="sampled-table-wrap">
            <el-table :data="sampledRecords" row-key="id" stripe height="100%">
            <el-table-column label="批号 / 原料" min-width="190">
              <template #default="{ row }">
                <span class="cell-primary numeric">{{ row.lot_number }}</span>
                <span class="cell-secondary">{{ row.material.code }} / {{ row.material.name }}</span>
              </template>
            </el-table-column>
            <el-table-column label="取样包装" width="100">
              <template #default="{ row }">{{ row.package_no ? `第 ${row.package_no} 包` : '—' }}</template>
            </el-table-column>
            <el-table-column label="取样量" width="124" align="right">
              <template #default="{ row }"><span class="weight-value numeric">{{ formatWeight(row.sample_weight, materialUnit(row.material)) }} {{ materialUnit(row.material) }}</span></template>
            </el-table-column>
            <el-table-column label="取样时间" width="170">
              <template #default="{ row }"><span class="numeric">{{ formatDateTime(row.sampled_at) }}</span></template>
            </el-table-column>
            <el-table-column label="取样人" width="126">
              <template #default="{ row }">
                <span class="cell-primary">{{ row.operator_name }}</span>
                <span v-if="row.recorder_name && row.recorder_name !== row.operator_name" class="cell-secondary">录入：{{ row.recorder_name }}</span>
              </template>
            </el-table-column>
            <el-table-column label="备注" min-width="150" show-overflow-tooltip>
              <template #default="{ row }">{{ row.remark || '—' }}</template>
            </el-table-column>
              <template #empty><div class="empty-hint">暂无已取样记录</div></template>
            </el-table>
          </div>
          <div class="table-panel__footer">
            <span>当前显示 {{ sampledRecords.length }} 条已取样记录</span>
            <span>按取样时间倒序排列</span>
          </div>
        </section>
      </div>
    </AsyncState>

    <el-dialog v-model="defaultSettingOpen" title="默认取样数量设置" width="460px" :close-on-click-modal="false">
      <el-alert
        type="info"
        title="默认取样数量会在打开待取样单时自动带入取样操作区，本次取样仍可手动修改；不同公司可按自身取样规范设置，修改仅影响之后的新取样。"
        show-icon
        :closable="false"
        class="result-alert"
      />
      <el-form label-position="top" @submit.prevent="saveDefaultSetting">
        <el-form-item label="默认取样数量（重量，kg）" required :error="defaultSettingError">
          <el-input-number
            v-model="defaultSettingInput"
            class="full-width"
            :min="0.001"
            :max="99999999999.999"
            :precision="3"
            :controls="false"
            :disabled="defaultSettingSaving"
          />
        </el-form-item>
      </el-form>
      <p class="action-hint">当前系统默认值：{{ formatWeight(defaultSampleWeight) }} kg；历史取样记录和库存流水不会因修改该配置而重算。</p>
      <template #footer>
        <el-button :disabled="defaultSettingSaving" @click="defaultSettingOpen = false">取消</el-button>
        <el-button type="primary" :loading="defaultSettingSaving" :disabled="defaultSettingSaving" @click="saveDefaultSetting">
          {{ defaultSettingSaving ? '正在保存…' : '保存默认值' }}
        </el-button>
      </template>
    </el-dialog>
    <BatchSampleDialog
      v-model="batchSampleOpen"
      :inbounds="selectedSampleInbounds"
      :default-sample-weight="defaultSampleWeight"
      @saved="handleBatchSampled"
    />
  </div>
</template>

<style scoped>
.permission-note {
  max-width: 440px;
  color: var(--text-muted);
  font-size: 12px;
  text-align: right;
}

.pending-sample-panel {
  margin-bottom: 16px;
}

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
  grid-template-columns: 18px minmax(0, 1fr) 112px 94px;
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

.sample-queue__limit {
  padding: 8px 16px;
  background: #fff7e8;
  color: var(--color-warning);
  font-size: 11px;
}

.queue-empty-hint {
  margin: 4px 0 0;
  color: var(--text-muted);
  font-size: 12px;
}

.sample-target {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto auto;
  align-items: center;
  gap: 10px;
  margin-bottom: 8px;
  padding: 6px 10px;
  border-left: 3px solid var(--color-primary);
  background: var(--color-primary-soft);
  font-size: 12px;
  line-height: 1.4;
}

.sample-target strong {
  overflow: hidden;
  color: var(--text-strong);
  font-size: 13px;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.sample-target span {
  color: var(--text-regular);
  white-space: nowrap;
}

.action-hint {
  display: block;
  margin-top: 2px;
  color: var(--text-muted);
  font-size: 11px;
}

.action-form {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.action-field {
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.action-field label {
  color: var(--text-regular);
  font-size: 12px;
  font-weight: 600;
}

.full-width {
  width: 100%;
}

.result-alert {
  margin-bottom: 8px;
}

.completed-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin-top: 8px;
}

.sampled-record-panel {
  display: flex;
  flex-direction: column;
  min-width: 0;
  min-height: 0;
  height: 100%;
  overflow: hidden;
}

.sampled-table-wrap {
  flex: 1 1 auto;
  min-height: 0;
}

.sampled-table-wrap :deep(.el-table) {
  height: 100%;
}

@media (max-width: 900px) {
  .workspace-split {
    grid-template-columns: minmax(0, 1fr);
  }
}

@media (max-width: 640px) {
  .permission-note {
    max-width: none;
    text-align: left;
  }
}
</style>
