<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { RefreshRight } from '@element-plus/icons-vue'
import { deleteSample, fetchConfigs, fetchInboundDetail, fetchInbounds, fetchPendingSamples, sampleInbound } from '../api/resources'
import AsyncState from '../components/AsyncState.vue'
import PackageTable from '../components/PackageTable.vue'
import { usePayloadRequestId } from '../composables/usePayloadRequestId'
import { useAuthStore } from '../stores/auth'
import type { InboundDetail, InboundListItem, LotDetail, SystemConfig } from '../types/api'
import { getErrorMessage } from '../utils/errors'
import { packagingCountLabel } from '../utils/labels'
import {
  currentDateTimeValue,
  DATETIME_VALUE_FORMAT,
  disableFutureDate,
  formatDate,
  formatDateTime,
  formatWeight,
  isWeightGreaterThan,
  subtractWeight,
  toDateTimeValue,
} from '../utils/format'

const route = useRoute()
const router = useRouter()
const auth = useAuthStore()
const queue = ref<InboundListItem[]>([])
const pendingSamples = ref<LotDetail[]>([])
const pendingSampleError = ref('')
const removingSampleId = ref<number | null>(null)
const configs = ref<SystemConfig[]>([])
const pageLoading = ref(false)
const pageError = ref('')
const queueRefreshing = ref(false)
const queueError = ref('')
const selectedInboundId = ref<number | null>(null)
const detail = ref<InboundDetail | null>(null)
const detailLoading = ref(false)
const detailError = ref('')
const selectedPackageId = ref<number | null>(null)
const remark = ref('')
const sampledAt = ref(currentDateTimeValue())
const saving = ref(false)
const submitError = ref('')
const completed = ref(false)
let detailSequence = 0
const { requestId, regenerate } = usePayloadRequestId(() => ({
  inbound_id: selectedInboundId.value,
  package_id: selectedPackageId.value,
  sampled_at: sampledAt.value || null,
  remark: remark.value.trim() || null,
}))

const canOperate = computed(() => auth.hasRole(['ADMIN', 'SAMPLER']))
const canDeleteSample = computed(() => auth.hasRole(['ADMIN']))
const sampleWeight = computed(
  () => configs.value.find((item) => item.key === 'sample_weight_kg')?.value || null,
)
const selectedPackage = computed(
  () => detail.value?.packages.find((item) => item.id === selectedPackageId.value) || null,
)
const expectedRemainder = computed(() =>
  selectedPackage.value ? subtractWeight(selectedPackage.value.current_weight, sampleWeight.value) : null,
)
const disabledPackageIds = computed(() => {
  if (!detail.value || !sampleWeight.value) return []
  if (saving.value) return detail.value.packages.map((item) => item.id)
  return detail.value.packages
    .filter((item) => !isWeightGreaterThan(item.current_weight, sampleWeight.value))
    .map((item) => item.id)
})
const isPending = computed(() => detail.value?.status === 'PENDING_SAMPLE' && !completed.value)
const canSubmit = computed(
  () =>
    canOperate.value &&
    isPending.value &&
    Boolean(sampleWeight.value) &&
    Boolean(sampledAt.value) &&
    selectedPackageId.value !== null &&
    !saving.value,
)

function batchQuantityLabel(item: InboundListItem): string {
  if (item.package_count === 1) return `单独包装 · ${formatWeight(item.package_weight)} kg`
  return `整包装 · ${formatWeight(item.package_weight)} kg/包 × ${item.package_count} 包`
}

async function selectInbound(inbound: InboundListItem) {
  if (saving.value) return
  selectedInboundId.value = inbound.id
  selectedPackageId.value = null
  remark.value = ''
  sampledAt.value = toDateTimeValue(inbound.received_at) || currentDateTimeValue()
  submitError.value = ''
  completed.value = false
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
    if (sequence === detailSequence) detail.value = result
  } catch (error) {
    if (sequence === detailSequence) detailError.value = getErrorMessage(error, '待取样批次详情加载失败')
  } finally {
    if (sequence === detailSequence) detailLoading.value = false
  }
}

async function refreshQueue() {
  if (queueRefreshing.value) return
  queueRefreshing.value = true
  queueError.value = ''
  try {
    const [inbounds, pendingRows] = await Promise.all([
      fetchInbounds({ status: 'PENDING_SAMPLE', limit: 200 }),
      fetchPendingSamples().catch((error) => {
        pendingSampleError.value = getErrorMessage(error, '待补录取样列表加载失败')
        return [] as LotDetail[]
      }),
    ])
    queue.value = inbounds
    pendingSamples.value = pendingRows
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
  detailSequence += 1
  detailLoading.value = false
  detail.value = null
  selectedInboundId.value = null
  selectedPackageId.value = null
  completed.value = false
  pendingSampleError.value = ''
  try {
    const [inbounds, configRows, pendingRows] = await Promise.all([
      fetchInbounds({ status: 'PENDING_SAMPLE', limit: 200 }),
      fetchConfigs(),
      fetchPendingSamples().catch((error) => {
        pendingSampleError.value = getErrorMessage(error, '待补录取样列表加载失败')
        return [] as LotDetail[]
      }),
    ])
    queue.value = inbounds
    configs.value = configRows
    pendingSamples.value = pendingRows
    const requestedId = Number(route.query.inbound)
    const target = inbounds.find((item) => item.id === requestedId) || inbounds[0]
    if (target) await selectInbound(target)
  } catch (error) {
    pageError.value = getErrorMessage(error, '取样工作区加载失败')
  } finally {
    pageLoading.value = false
  }
}

async function continueNext() {
  const next = queue.value[0]
  if (next) await selectInbound(next)
  else {
    detail.value = null
    selectedInboundId.value = null
    completed.value = false
  }
}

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

async function submitSample() {
  if (!canSubmit.value || !detail.value || !selectedPackage.value || !selectedPackageId.value) return
  submitError.value = ''
  try {
    await ElMessageBox.confirm(
      `业务时间 ${formatDateTime(sampledAt.value)}：将从第 ${selectedPackage.value.package_no} 包取样 ${formatWeight(sampleWeight.value)} kg，预计该包余量 ${formatWeight(expectedRemainder.value)} kg。后端会按历史时点重放并自动重排后续领退料，最终包装方案以重放结果为准。`,
      '确认取样过账',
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
      sampled_at: sampledAt.value || null,
      remark: remark.value.trim() || null,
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

onMounted(loadPage)
</script>

<template>
  <div class="page sampling-page">
    <div class="page-heading">
      <div class="page-heading__copy">
        <h1>取样管理</h1>
        <p>每个入库批次仅取样一次，从所选包装扣减系统配置重量，不允许在界面自定义取样量。</p>
      </div>
      <div class="page-heading__actions">
        <span v-if="!canOperate" class="permission-note">当前角色为只读，仅系统管理员和取样/质检员可提交</span>
        <el-button :icon="RefreshRight" :loading="pageLoading" @click="loadPage">刷新工作区</el-button>
      </div>
    </div>

    <el-alert
      v-if="!canOperate"
      type="info"
      title="只读说明：可查看待取样单、批次规格和包装明细，但不能提交取样。权限仍由后端接口最终校验。"
      show-icon
      :closable="false"
    />

    <AsyncState :loading="pageLoading" :error="pageError" loading-text="正在加载待取样单与系统配置…" @retry="loadPage">
      <el-alert
        v-if="queueError"
        type="error"
        :title="`待取样列表刷新失败：${queueError}`"
        show-icon
        :closable="false"
      />

      <section v-if="pendingSamples.length || pendingSampleError" class="table-panel pending-sample-panel" aria-label="待补录取样记录">
        <div class="table-panel__header">
          <span>待补录取样记录（原入库单已删除，暂停计入库存）</span>
          <span>{{ pendingSamples.length }} 条</span>
        </div>
        <el-alert v-if="pendingSampleError" type="error" :title="pendingSampleError" show-icon :closable="false" />
        <el-table :data="pendingSamples" row-key="id">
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
          <el-table-column label="包装类型 / 规格" min-width="170">
            <template #default="{ row }">
              <span class="numeric">{{ packagingCountLabel(row.package_count) }} · {{ formatWeight(row.package_weight) }} kg/包</span>
            </template>
          </el-table-column>
          <el-table-column label="取样时间" width="164">
            <template #default="{ row }"><span class="numeric">{{ row.sample ? formatDateTime(row.sample.sampled_at) : '—' }}</span></template>
          </el-table-column>
          <el-table-column label="取样量（kg）" width="120" align="right">
            <template #default="{ row }"><span class="numeric">{{ row.sample ? formatWeight(row.sample.sample_weight) : '—' }}</span></template>
          </el-table-column>
          <el-table-column label="取样人" width="110">
            <template #default="{ row }">{{ row.sample?.operator_name || '—' }}</template>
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

      <div class="sampling-layout">
        <aside class="sample-queue" aria-label="待取样入库单">
          <div class="sample-queue__header">
            <div>
              <h2>待取样单</h2>
              <span>{{ queue.length }} 单待处理</span>
            </div>
            <el-button text :icon="RefreshRight" :loading="queueRefreshing" aria-label="刷新待取样列表" @click="refreshQueue" />
          </div>

          <div v-if="queue.length" class="sample-queue__list">
            <button
              v-for="item in queue"
              :key="item.id"
              type="button"
              :class="{ 'is-selected': selectedInboundId === item.id && !completed }"
              @click="selectInbound(item)"
            >
              <span class="queue-item__top">
                <strong>{{ item.lot_number }}</strong>
                <span class="queue-item__status">待取样</span>
              </span>
              <span class="queue-item__material">{{ item.material.code }} / {{ item.material.name }}</span>
              <span class="queue-item__numbers numeric">
                {{ batchQuantityLabel(item) }}
              </span>
              <span class="queue-item__date numeric">有效期 {{ formatDate(item.expiry_date) }}</span>
            </button>
          </div>
          <el-empty v-else :image-size="72" description="暂无待取样入库单">
            <p class="queue-empty-hint">新入库单完成后会进入此列表</p>
          </el-empty>
          <div v-if="queue.length >= 200" class="sample-queue__limit">已达单次查询上限，请先处理当前批次</div>
        </aside>

        <section class="sample-workspace" aria-label="取样操作区">
          <AsyncState
            :loading="detailLoading"
            :error="detailError"
            :empty="!detailLoading && !detailError && !detail"
            :empty-text="queue.length ? '请选择左侧待取样单' : '当前没有可处理的取样任务'"
            loading-text="正在加载批次与包装明细…"
            @retry="loadSelectedDetail"
          >
            <template v-if="detail">
              <div class="sample-document-heading">
                <div>
                  <span class="sample-document-heading__eyebrow numeric">{{ detail.order_no }}</span>
                  <h2>{{ detail.material.code }} / {{ detail.material.name }}</h2>
                  <p>原料/包材批号 {{ detail.lot_number }}</p>
                </div>
                <el-tag :type="detail.status === 'COMPLETED' ? 'success' : 'warning'" effect="plain">
                  {{ detail.status === 'COMPLETED' ? '取样已完成' : '待取样' }}
                </el-tag>
              </div>

              <dl class="batch-facts">
                <div>
                  <dt>包装类型</dt>
                  <dd>{{ packagingCountLabel(detail.package_count) }}</dd>
                </div>
                <div>
                  <dt>包装规格（kg/包）</dt>
                  <dd class="weight-value">{{ formatWeight(detail.package_weight) }} kg/包</dd>
                </div>
                <div>
                  <dt>包装数量</dt>
                  <dd class="numeric">{{ detail.package_count }} 包</dd>
                </div>
                <div>
                  <dt>入库总重量</dt>
                  <dd class="weight-value">{{ formatWeight(detail.total_weight) }} kg</dd>
                </div>
                <div>
                  <dt>当前批次余量</dt>
                  <dd class="weight-value">{{ formatWeight(detail.current_weight) }} kg</dd>
                </div>
                <div>
                  <dt>供应商</dt>
                  <dd>{{ detail.supplier || '—' }}</dd>
                </div>
                <div>
                  <dt>有效期</dt>
                  <dd class="numeric">{{ formatDate(detail.expiry_date) }}</dd>
                </div>
                <div>
                  <dt>入库时间</dt>
                  <dd class="numeric">{{ formatDateTime(detail.received_at) }}</dd>
                </div>
                <div>
                  <dt>入库操作人</dt>
                  <dd>{{ detail.operator_name }}</dd>
                </div>
              </dl>

              <el-alert
                v-if="completed"
                class="sample-result-alert"
                type="success"
                :title="`取样已过账，实际取样量 ${formatWeight(detail.sample?.sample_weight)} kg。下方为后端返回的每包实际余量。`"
                show-icon
                :closable="false"
              />
              <el-alert
                v-else-if="!isPending"
                class="sample-result-alert"
                type="warning"
                title="该入库单已不是待取样状态，请刷新列表后核对，不能重复取样"
                show-icon
                :closable="false"
              />

              <div class="sample-config-line">
                <div>
                  <span>本次取样量</span>
                  <small>只读配置项：sample_weight_kg</small>
                </div>
                <strong class="numeric">{{ formatWeight(sampleWeight) }} <small>kg</small></strong>
                <p>由后端系统配置决定<br />请求中不提交取样量</p>
              </div>
              <el-alert
                v-if="!sampleWeight"
                type="error"
                title="未获取到 sample_weight_kg 配置，已禁止提交取样"
                show-icon
                :closable="false"
              />

              <section class="sample-package-section">
                <div class="detail-section__heading">
                  <h3>{{ isPending && canOperate ? '选择一个实际取样包装' : '包装明细与当前余量' }}</h3>
                  <span v-if="isPending && canOperate" class="muted-text">单选，必填</span>
                </div>
                <PackageTable
                  :packages="detail.packages"
                  :selectable="isPending && canOperate && Boolean(sampleWeight)"
                  :selected-package-id="selectedPackageId"
                  :sample-weight="sampleWeight"
                  :disabled-package-ids="disabledPackageIds"
                  @update:selected-package-id="selectedPackageId = $event"
                />
                <p v-if="isPending && canOperate" class="package-help">
                  余量小于或等于取样量的包装不可选。预计余量仅用于提交前核对，实际结果以后端过账返回为准。
                </p>
              </section>

              <template v-if="isPending && canOperate">
                <el-form label-position="top" @submit.prevent="submitSample">
                  <el-form-item label="取样业务时间" required>
                    <el-date-picker v-model="sampledAt" type="datetime" :value-format="DATETIME_VALUE_FORMAT" :disabled-date="disableFutureDate" placeholder="不得早于入库时间或晚于当前时间" :disabled="saving" style="width: 100%" />
                  </el-form-item>
                  <el-alert type="info" title="历史取样会触发该原料全量时间重放，后续领用与退料可能自动重排；旧版本保留用于审计。" show-icon :closable="false" style="margin-bottom: 16px" />
                  <el-form-item label="取样备注（选填）">
                    <el-input
                      v-model="remark"
                      type="textarea"
                      :rows="3"
                      maxlength="500"
                      show-word-limit
                      placeholder="记录现场取样情况"
                      :disabled="saving"
                    />
                  </el-form-item>
                </el-form>
                <el-alert
                  v-if="submitError"
                  class="submit-error"
                  type="error"
                  :title="submitError"
                  show-icon
                  :closable="false"
                />
                <div class="sample-submit-bar">
                  <div>
                    <strong>{{ selectedPackage ? `已选择第 ${selectedPackage.package_no} 包` : '尚未选择取样包装' }}</strong>
                    <span>失败重试保留同一 request_id，按钮加载期间禁止重复提交。</span>
                  </div>
                  <el-button type="primary" :loading="saving" :disabled="!canSubmit" @click="submitSample">
                    {{ saving ? '正在过账…' : '确认取样' }}
                  </el-button>
                </div>
              </template>

              <div v-else-if="completed" class="sample-completed-actions">
                <el-button v-if="queue.length" type="primary" @click="continueNext">处理下一待取样单</el-button>
                <el-button @click="router.push('/inbounds')">返回入库管理</el-button>
              </div>
            </template>
          </AsyncState>
        </section>
      </div>
    </AsyncState>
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

.sampling-layout {
  display: grid;
  grid-template-columns: 336px minmax(0, 1fr);
  align-items: start;
  gap: 16px;
  margin-top: 16px;
}

.sample-queue,
.sample-workspace {
  min-width: 0;
  border: 1px solid var(--border-color);
  border-radius: 4px;
  background: #fff;
}

.sample-queue {
  position: sticky;
  top: 80px;
  overflow: hidden;
}

.sample-queue__header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  min-height: 64px;
  padding: 12px 16px;
  border-bottom: 1px solid var(--border-color);
}

.sample-queue__header h2 {
  margin: 0;
  color: var(--text-strong);
  font-size: 16px;
}

.sample-queue__header span {
  color: var(--text-muted);
  font-size: 12px;
}

.sample-queue__list {
  max-height: calc(100vh - 216px);
  overflow-y: auto;
}

.sample-queue__list > button {
  display: flex;
  flex-direction: column;
  gap: 4px;
  width: 100%;
  min-height: 132px;
  padding: 12px 16px;
  border: 0;
  border-bottom: 1px solid var(--border-color);
  border-left: 3px solid transparent;
  background: #fff;
  color: var(--text-regular);
  cursor: pointer;
  text-align: left;
}

.sample-queue__list > button:hover {
  background: var(--surface-muted);
}

.sample-queue__list > button.is-selected {
  border-left-color: var(--color-primary);
  background: var(--color-primary-soft);
}

.queue-item__top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.queue-item__top strong {
  overflow: hidden;
  color: var(--text-strong);
  font-size: 14px;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.queue-item__status {
  flex: 0 0 auto;
  color: var(--color-warning);
  font-size: 11px;
  font-weight: 650;
}

.queue-item__material {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.queue-item__numbers {
  color: var(--color-primary-dark);
  font-size: 12px;
  font-weight: 650;
}

.queue-item__date {
  color: var(--text-muted);
  font-size: 11px;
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

.sample-workspace {
  padding: 20px;
}

.sample-document-heading {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 16px;
  padding-bottom: 16px;
  border-bottom: 1px solid var(--border-color);
}

.sample-document-heading__eyebrow {
  display: block;
  overflow: hidden;
  color: var(--text-muted);
  font-size: 11px;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.sample-document-heading h2 {
  margin: 4px 0 0;
  color: var(--text-strong);
  font-size: 20px;
}

.sample-document-heading p {
  margin: 4px 0 0;
  color: var(--text-muted);
}

.batch-facts {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  margin: 0 0 16px;
  border-bottom: 1px solid var(--border-color);
}

.batch-facts > div {
  min-width: 0;
  padding: 12px 16px 12px 0;
}

.batch-facts dt {
  color: var(--text-muted);
  font-size: 11px;
}

.batch-facts dd {
  margin: 4px 0 0;
  overflow-wrap: anywhere;
  color: var(--text-strong);
  font-weight: 600;
}

.sample-result-alert {
  margin-bottom: 16px;
}

.sample-config-line {
  display: grid;
  grid-template-columns: minmax(160px, 1fr) auto minmax(160px, 1fr);
  align-items: center;
  gap: 24px;
  margin: 16px 0;
  padding: 16px;
  border: 1px solid #abc6c0;
  border-left: 4px solid var(--color-primary);
  border-radius: 4px;
  background: var(--color-primary-soft);
}

.sample-config-line span,
.sample-config-line small {
  display: block;
}

.sample-config-line span {
  color: var(--color-primary-dark);
  font-weight: 650;
}

.sample-config-line small {
  margin-top: 4px;
  color: var(--text-muted);
  font-size: 11px;
}

.sample-config-line > strong {
  color: var(--color-primary-dark);
  font-size: 30px;
}

.sample-config-line > strong small {
  display: inline;
  margin-left: 4px;
  font-size: 12px;
}

.sample-config-line > p {
  margin: 0;
  color: var(--text-muted);
  font-size: 11px;
  text-align: right;
}

.sample-package-section {
  margin-top: 24px;
}

.package-help {
  margin: 8px 0 16px;
  color: var(--text-muted);
  font-size: 11px;
}

.submit-error {
  margin-bottom: 16px;
}

.sample-submit-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  padding-top: 16px;
  border-top: 1px solid var(--border-color);
}

.sample-submit-bar strong,
.sample-submit-bar span {
  display: block;
}

.sample-submit-bar strong {
  color: var(--text-strong);
}

.sample-submit-bar span {
  margin-top: 4px;
  color: var(--text-muted);
  font-size: 11px;
}

.sample-completed-actions {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
  margin-top: 24px;
  padding-top: 16px;
  border-top: 1px solid var(--border-color);
}

@media (max-width: 1200px) {
  .sampling-layout {
    grid-template-columns: 288px minmax(0, 1fr);
  }

  .batch-facts {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}

@media (max-width: 900px) {
  .sampling-layout {
    grid-template-columns: minmax(0, 1fr);
  }

  .sample-queue {
    position: static;
  }

  .sample-queue__list {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    max-height: 360px;
  }

  .sample-queue__list > button {
    border-right: 1px solid var(--border-color);
  }
}

@media (max-width: 640px) {
  .permission-note {
    max-width: none;
    text-align: left;
  }

  .sample-queue__list {
    grid-template-columns: minmax(0, 1fr);
  }

  .sample-workspace {
    padding: 12px;
  }

  .batch-facts {
    grid-template-columns: minmax(0, 1fr);
  }

  .batch-facts > div {
    padding: 8px 0;
    border-bottom: 1px solid var(--border-color);
  }

  .sample-config-line {
    grid-template-columns: minmax(0, 1fr) auto;
    gap: 12px;
  }

  .sample-config-line > p {
    grid-column: 1 / -1;
    text-align: left;
  }

  .sample-submit-bar {
    align-items: stretch;
    flex-direction: column;
  }
}
</style>
