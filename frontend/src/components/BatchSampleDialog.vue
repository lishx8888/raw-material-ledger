<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import dayjs from 'dayjs'
import { ElMessage } from 'element-plus'
import { batchSampleInbounds, fetchInboundDetail } from '../api/resources'
import { useOperationOperator } from '../composables/useOperationOperator'
import OperatorSelect from './OperatorSelect.vue'
import type { BatchSampleCreate, InboundDetail, InboundListItem } from '../types/api'
import { getErrorMessage } from '../utils/errors'
import {
  DATETIME_VALUE_FORMAT,
  currentDateTimeValue,
  disableFutureDate,
  formatDateTime,
  formatWeight,
  isWeightGreaterThan,
  normalizeWeight,
  quantityMax,
  quantityMin,
  quantityPrecision,
} from '../utils/format'
import { materialUnit } from '../utils/materials'
import { createRequestId } from '../utils/request'

interface BatchSampleRow {
  inbound: InboundListItem
  detail: InboundDetail | null
  packageId: number | null
  sampleWeight: number | null
}

const props = defineProps<{
  modelValue: boolean
  inbounds: InboundListItem[]
  defaultSampleWeight: number
}>()
const emit = defineEmits<{ 'update:modelValue': [value: boolean]; saved: [] }>()

const rows = ref<BatchSampleRow[]>([])
const loading = ref(false)
const loadError = ref('')
const saving = ref(false)
const error = ref('')
const batchId = ref('')
const sampledAt = ref(currentDateTimeValue())
const remark = ref('')
let loadSeq = 0

const visible = computed({
  get: () => props.modelValue,
  set: (value: boolean) => emit('update:modelValue', value),
})
const {
  value: operatorValue,
  employees: operatorEmployees,
  loading: operatorLoading,
  adminName: operatorAdminName,
  load: loadOperators,
  resetToDefault: resetOperatorDefault,
  payload: operatorPayload,
} = useOperationOperator('SAMPLE', () => (sampledAt.value ? dayjs(sampledAt.value).format('YYYY-MM-DD') : ''))

function isPackagingRow(row: BatchSampleRow): boolean {
  return row.inbound.material.material_category === 'PACKAGING'
}

function unitFor(row: BatchSampleRow): string {
  return materialUnit(row.inbound.material)
}

function packagesFor(row: BatchSampleRow) {
  return (row.detail?.packages || []).slice().sort((left, right) => left.package_no - right.package_no)
}

function packageLabel(pkg: { package_no: number; current_weight: string; opened: boolean }, row: BatchSampleRow): string {
  const unit = unitFor(row)
  return '第 ' + pkg.package_no + ' 包（余量 ' + formatWeight(pkg.current_weight, unit) + ' ' + unit + (pkg.opened ? '，已开封' : '') + '）'
}

function chooseDefaultPackage(row: BatchSampleRow, weight: number | null): number | null {
  const packages = packagesFor(row)
  if (!packages.length) return null
  if (isPackagingRow(row)) return packages[0].id
  const normalized = normalizeWeight(weight)
  const candidate = normalized
    ? packages.find((item) => isWeightGreaterThan(item.current_weight, normalized))
    : null
  return (candidate || packages[0]).id
}

function rowKey(row: BatchSampleRow): number {
  return row.inbound.id
}

async function initRows() {
  const seq = ++loadSeq
  error.value = ''
  loadError.value = ''
  saving.value = false
  sampledAt.value = currentDateTimeValue()
  remark.value = ''
  batchId.value = createRequestId()
  resetOperatorDefault()
  const source = props.inbounds.slice()
  rows.value = source.map((inbound) => ({
    inbound,
    detail: null,
    packageId: null,
    sampleWeight: inbound.material.material_category === 'PACKAGING' ? 1 : props.defaultSampleWeight,
  }))
  loading.value = true
  try {
    const details = await Promise.all(source.map((item) => fetchInboundDetail(item.id)))
    if (seq !== loadSeq) return
    rows.value = source.map((inbound, index) => {
      const detail = details[index]
      const weight = inbound.material.material_category === 'PACKAGING' ? 1 : props.defaultSampleWeight
      const row: BatchSampleRow = { inbound, detail, packageId: null, sampleWeight: weight }
      row.packageId = chooseDefaultPackage(row, weight)
      return row
    })
  } catch (reason) {
    if (seq !== loadSeq) return
    loadError.value = getErrorMessage(reason, '待取样批次明细加载失败')
  } finally {
    if (seq === loadSeq) loading.value = false
  }
}

function rowPackageError(row: BatchSampleRow): string {
  if (!row.detail) return '批次明细未加载'
  if (row.packageId === null) return '请选择取样包装'
  return ''
}

function rowWeightError(row: BatchSampleRow): string {
  const unit = unitFor(row)
  const value = row.sampleWeight
  if (value === null || value === undefined || Number.isNaN(value)) return '请输入取样数量'
  if (value <= 0) return '取样数量必须大于0'
  if (isPackagingRow(row)) {
    if (!Number.isInteger(value)) return '包材取样数量必须为整数'
    return ''
  }
  const normalized = normalizeWeight(value)
  if (!normalized) return '取样数量格式不正确'
  const pkg = packagesFor(row).find((item) => item.id === row.packageId)
  if (pkg && !isWeightGreaterThan(pkg.current_weight, normalized)) {
    return '取样数量必须小于该包装余量 ' + formatWeight(pkg.current_weight, unit) + ' ' + unit
  }
  return ''
}

const timeError = computed(() => {
  if (!sampledAt.value) return '请选择取样业务时间'
  const value = dayjs(sampledAt.value)
  if (!value.isValid()) return '取样业务时间格式不正确'
  if (value.isAfter(dayjs())) return '取样业务时间不能晚于当前时间'
  for (const row of rows.value) {
    if (row.inbound.received_at && value.isBefore(dayjs(row.inbound.received_at))) {
      return '取样业务时间不能早于 ' + row.inbound.material.name + ' 的入库时间 ' + formatDateTime(row.inbound.received_at)
    }
  }
  return ''
})

const invalidRows = computed(() =>
  rows.value
    .map((row, index) => ({ index: index + 1, message: rowPackageError(row) || rowWeightError(row) }))
    .filter((item) => item.message),
)
const canSubmit = computed(
  () =>
    !saving.value &&
    !loading.value &&
    !loadError.value &&
    rows.value.length > 0 &&
    !timeError.value &&
    invalidRows.value.length === 0,
)

function beforeClose(done: () => void) {
  if (!saving.value) done()
}

async function submit() {
  if (!canSubmit.value) return
  saving.value = true
  error.value = ''
  try {
    const payload: BatchSampleCreate = {
      batch_id: batchId.value,
      remark: remark.value.trim() || null,
      items: rows.value.map((row) => ({
        inbound_id: row.inbound.id,
        request_id: 'BATCH-SAMPLE-' + batchId.value + '-' + row.inbound.id,
        package_id: row.packageId as number,
        sample_weight: normalizeWeight(row.sampleWeight),
        sampled_at: sampledAt.value || null,
      })),
      ...operatorPayload(),
    }
    const result = await batchSampleInbounds(payload)
    const existing = result.rows.filter((row) => row.existing).length
    const created = result.rows.length - existing
    if (created > 0 && existing > 0) {
      ElMessage.success('已完成取样 ' + created + ' 单，跳过已取样 ' + existing + ' 单')
    } else if (created > 0) {
      ElMessage.success('批量取样完成，共 ' + created + ' 单')
    } else {
      ElMessage.success('该批次已完成取样，未重复生成记录（' + existing + ' 单）')
    }
    emit('saved')
    visible.value = false
  } catch (reason) {
    error.value = getErrorMessage(reason, '批量取样失败')
  } finally {
    saving.value = false
  }
}

watch(
  () => props.modelValue,
  (open) => {
    if (open) void initRows()
    else loadSeq += 1
  },
)

onMounted(() => {
  void loadOperators()
})
</script>

<template>
  <el-dialog
    v-model="visible"
    title="批量取样"
    width="1040px"
    :close-on-click-modal="false"
    :before-close="beforeClose"
  >
    <el-alert v-if="error" class="dialog-error" type="error" :title="error" show-icon :closable="false" />
    <div class="batch-sample-head">
      <span class="batch-sample-tip">已选 <strong>{{ rows.length }}</strong> 张待取样入库单；整批事务提交，任一行失败全部回滚。原料取样扣除取样量并生成流水，包材仅登记留痕、不扣减包装余量。</span>
      <div class="batch-sample-fields">
        <div class="action-field">
          <label>取样业务时间</label>
          <el-date-picker
            v-model="sampledAt"
            class="full-width-control"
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
          />
        </div>
        <div class="action-field">
          <label>备注（选填）</label>
          <el-input v-model="remark" maxlength="500" placeholder="应用于本次全部取样记录" :disabled="saving" />
        </div>
      </div>
    </div>
    <el-alert v-if="timeError" class="dialog-error" type="error" :title="timeError" show-icon :closable="false" />
    <el-alert v-if="loadError" class="dialog-error" type="error" :title="loadError" show-icon :closable="false">
      <el-button text type="primary" size="small" @click="initRows">重新加载明细</el-button>
    </el-alert>
    <div v-if="loading" class="batch-sample-loading">正在加载批次与包装明细，请稍候…</div>
    <div v-else-if="rows.length" class="batch-sample-table-wrap">
      <el-table :data="rows" size="small" border max-height="400" :row-key="rowKey">
        <el-table-column label="原料" min-width="140" show-overflow-tooltip>
          <template #default="{ row }">
            <span class="cell-primary">{{ row.inbound.material.name }}</span>
            <span class="cell-secondary">{{ row.inbound.material.code }}</span>
          </template>
        </el-table-column>
        <el-table-column label="批号" min-width="120" show-overflow-tooltip>
          <template #default="{ row }"><span class="numeric">{{ row.inbound.lot_number }}</span></template>
        </el-table-column>
        <el-table-column label="入库单号" min-width="142" show-overflow-tooltip>
          <template #default="{ row }"><span class="numeric">{{ row.inbound.order_no }}</span></template>
        </el-table-column>
        <el-table-column label="取样包装" width="220">
          <template #default="{ row }">
            <el-select
              v-model="row.packageId"
              size="small"
              :disabled="saving || !row.detail"
              placeholder="选择包装"
              style="width: 100%"
            >
              <el-option
                v-for="pkg in packagesFor(row)"
                :key="pkg.id"
                :value="pkg.id"
                :label="packageLabel(pkg, row)"
              />
            </el-select>
            <span v-if="rowPackageError(row)" class="batch-row-error">{{ rowPackageError(row) }}</span>
          </template>
        </el-table-column>
        <el-table-column label="取样数量" width="170">
          <template #default="{ row }">
            <el-input-number
              v-model="row.sampleWeight"
              size="small"
              class="batch-weight-input"
              :class="{ 'is-invalid': Boolean(rowWeightError(row)) }"
              :min="quantityMin(unitFor(row))"
              :max="quantityMax(unitFor(row))"
              :precision="quantityPrecision(unitFor(row))"
              :controls="false"
              :disabled="saving || !row.detail"
            />
            <span class="batch-weight-hint">{{ isPackagingRow(row) ? '包材留痕，不扣库存' : '原料扣减包装余量' }}</span>
            <span v-if="rowWeightError(row)" class="batch-row-error">{{ rowWeightError(row) }}</span>
          </template>
        </el-table-column>
      </el-table>
    </div>
    <template #footer>
      <div class="batch-footer">
        <span class="batch-footer__hint">
          {{ invalidRows.length ? '请先修正第 ' + invalidRows.map((item) => item.index).join('、') + ' 行标红的包装或数量' : (timeError ? '请先修正取样业务时间' : '将完成取样 ' + rows.length + ' 单') }}
        </span>
        <el-button :disabled="saving" @click="visible = false">取消</el-button>
        <el-button type="primary" :loading="saving" :disabled="!canSubmit" @click="submit">
          {{ saving ? '正在取样…' : '确认批量取样' }}
        </el-button>
      </div>
    </template>
  </el-dialog>
</template>

<style scoped>
.full-width-control {
  width: 100%;
}

.batch-sample-head {
  display: flex;
  flex-direction: column;
  gap: 8px;
  margin-bottom: 10px;
}

.batch-sample-tip {
  color: var(--text-regular);
  font-size: 13px;
}

.batch-sample-fields {
  display: grid;
  grid-template-columns: minmax(0, 1.1fr) minmax(0, 1fr) minmax(0, 1fr);
  gap: 10px;
}

.batch-sample-loading {
  padding: 28px 0;
  color: var(--text-muted);
  font-size: 13px;
  text-align: center;
}

.batch-sample-table-wrap {
  overflow: hidden;
  border: 1px solid var(--border-color);
  border-radius: 4px;
}

.batch-weight-input {
  width: 100%;
}

.batch-weight-input.is-invalid :deep(.el-input__wrapper) {
  box-shadow: 0 0 0 1px var(--color-danger) inset;
}

.batch-weight-hint {
  display: block;
  margin-top: 2px;
  color: var(--text-muted);
  font-size: 11px;
}

.batch-row-error {
  display: block;
  margin-top: 2px;
  color: var(--color-danger);
  font-size: 12px;
  line-height: 1.4;
}

.batch-footer {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: 8px;
}

.batch-footer__hint {
  margin-right: auto;
  color: var(--text-muted);
  font-size: 12px;
}
</style>
