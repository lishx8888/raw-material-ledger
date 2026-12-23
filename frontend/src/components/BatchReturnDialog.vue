<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import dayjs from 'dayjs'
import { ElMessage } from 'element-plus'
import { batchReturnIssues } from '../api/operations'
import { useOperationOperator } from '../composables/useOperationOperator'
import OperatorSelect from './OperatorSelect.vue'
import type { BatchReturnCreate, IssueRecord } from '../types/api'
import { getErrorMessage } from '../utils/errors'
import {
  DATETIME_VALUE_FORMAT,
  defaultReturnDateTimeValue,
  disableAfterLimit,
  formatDateTime,
  formatWeight,
  isWeightGreaterThan,
  normalizeWeight,
  returnTimeLimit,
} from '../utils/format'
import { effectivePackagingKind, materialUnit } from '../utils/materials'
import { createRequestId } from '../utils/request'

interface BatchReturnRow {
  issue: IssueRecord
  returnedAt: string
  returnWeight: number | null
  requestId: string
  unit: string
  isPackaging: boolean
}

const props = defineProps<{ modelValue: boolean; issues: IssueRecord[] }>()
const emit = defineEmits<{ 'update:modelValue': [value: boolean]; saved: [] }>()

const rows = ref<BatchReturnRow[]>([])
const remark = ref('')
const batchId = ref('')
const saving = ref(false)
const error = ref('')

const visible = computed({
  get: () => props.modelValue,
  set: (value: boolean) => emit('update:modelValue', value),
})
const operatorBusinessDate = computed(() => {
  const value = rows.value[0]?.returnedAt
  return value ? dayjs(value).format('YYYY-MM-DD') : undefined
})
const {
  value: operatorValue,
  employees: operatorEmployees,
  loading: operatorLoading,
  adminName: operatorAdminName,
  load: loadOperators,
  resetToDefault: resetOperatorDefault,
  payload: operatorPayload,
} = useOperationOperator('RETURN', () => operatorBusinessDate.value)

function defaultReturnedAt(issue: IssueRecord): string {
  const candidate = dayjs(
    defaultReturnDateTimeValue(issue.issued_at, effectivePackagingKind(issue.material)),
  )
  const limit = dayjs(returnTimeLimit(issue.issued_at))
  return (candidate.isAfter(limit) ? limit : candidate).format(DATETIME_VALUE_FORMAT)
}

function initRows() {
  error.value = ''
  saving.value = false
  remark.value = ''
  const batch = createRequestId()
  batchId.value = batch
  rows.value = props.issues.map((issue) => {
    const isPackaging = issue.material.material_category === 'PACKAGING'
    return {
      issue,
      returnedAt: defaultReturnedAt(issue),
      returnWeight: isPackaging ? Number(issue.expected_return_weight) : null,
      requestId: 'RET-BATCH-' + batch + '-' + issue.id,
      unit: materialUnit(issue.material),
      isPackaging,
    }
  })
  resetOperatorDefault()
}

function rowTimeError(row: BatchReturnRow): string {
  if (!row.returnedAt) return '请选择退料时间'
  const value = dayjs(row.returnedAt)
  if (!value.isValid()) return '退料时间格式不正确'
  if (row.issue.issued_at && value.isBefore(dayjs(row.issue.issued_at))) {
    return '不得早于原领用时间 ' + formatDateTime(row.issue.issued_at)
  }
  const limit = returnTimeLimit(row.issue.issued_at)
  if (value.isAfter(dayjs(limit))) {
    return '不得晚于 ' + formatDateTime(limit)
  }
  return ''
}

function rowWeightError(row: BatchReturnRow): string {
  if (!row.isPackaging) return ''
  if (row.returnWeight === null || row.returnWeight === undefined) return '请输入退料数量'
  if (row.returnWeight <= 0) return '退料数量必须大于0'
  if (!Number.isInteger(row.returnWeight)) return '包材退料数量必须为整数'
  const value = normalizeWeight(row.returnWeight)
  if (value && isWeightGreaterThan(value, row.issue.expected_return_weight)) {
    return '退料数量不能高于理论退料数量 ' + formatWeight(row.issue.expected_return_weight, row.unit) + ' ' + row.unit
  }
  return ''
}

function rowDisabledDate(row: BatchReturnRow) {
  return disableAfterLimit(returnTimeLimit(row.issue.issued_at))
}

function issueLots(issue: IssueRecord): string {
  const lots = [...new Set(issue.packages.map((item) => item.lot_number).filter(Boolean))]
  return lots.length ? lots.join('、') : '—'
}

const invalidRowNumbers = computed(() =>
  rows.value
    .map((row, index) => ({ index: index + 1, message: rowTimeError(row) || rowWeightError(row) }))
    .filter((item) => item.message),
)
const canSubmit = computed(
  () => !saving.value && rows.value.length > 0 && invalidRowNumbers.value.length === 0,
)

function beforeClose(done: () => void) {
  if (!saving.value) done()
}

async function submit() {
  if (!canSubmit.value) return
  saving.value = true
  error.value = ''
  try {
    const payload: BatchReturnCreate = {
      batch_id: batchId.value,
      items: rows.value.map((row) => ({
        issue_id: row.issue.id,
        request_id: row.requestId,
        returned_at: row.returnedAt || null,
        ...(row.isPackaging ? { return_weight: normalizeWeight(row.returnWeight) } : {}),
      })),
      remark: remark.value.trim() || null,
      ...operatorPayload(),
    }
    const result = await batchReturnIssues(payload)
    const existing = result.rows.filter((row) => row.existing).length
    const created = result.rows.length - existing
    if (created > 0 && existing > 0) {
      ElMessage.success('已退料 ' + created + ' 单，跳过已退料 ' + existing + ' 单')
    } else if (created > 0) {
      ElMessage.success('批量退料完成，共 ' + created + ' 单')
    } else {
      ElMessage.success('该批次已退料，未重复生成退料单（' + existing + ' 单）')
    }
    emit('saved')
    visible.value = false
  } catch (reason) {
    error.value = getErrorMessage(reason, '批量退料失败')
  } finally {
    saving.value = false
  }
}

watch(
  () => props.modelValue,
  (open) => {
    if (open) initRows()
  },
)

onMounted(() => {
  void loadOperators()
})
</script>

<template>
  <el-dialog
    v-model="visible"
    title="批量退料"
    width="1040px"
    :close-on-click-modal="false"
    :before-close="beforeClose"
  >
    <el-alert v-if="error" class="dialog-error" type="error" :title="error" show-icon :closable="false" />
    <div class="batch-return-head">
      <div class="batch-return-tip">
        <span>已选 <strong>{{ rows.length }}</strong> 张待退料单，将分别生成退料单；任一行失败整批回滚，全部行成功后才入账。</span>
        <span class="panel-hint">退料时间按各单默认规则带出，可逐行修改；包材退料数量可低于理论退料数量（差额作为损耗），不能高于理论退料数量；原料退料数量由系统计算。</span>
      </div>
      <div class="batch-return-fields">
        <div class="action-field">
          <label>退料操作人</label>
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
          <el-input v-model="remark" maxlength="500" placeholder="应用于本次全部退料单" :disabled="saving" />
        </div>
      </div>
    </div>

    <div class="batch-return-table-wrap">
      <el-table :data="rows" size="small" border max-height="400" row-key="requestId">
        <el-table-column label="原料" min-width="140" show-overflow-tooltip>
          <template #default="{ row }">
            <span class="cell-primary">{{ row.issue.material.name }}</span>
            <span class="cell-secondary">{{ row.issue.material.code }}</span>
          </template>
        </el-table-column>
        <el-table-column label="批号" min-width="130" show-overflow-tooltip>
          <template #default="{ row }">{{ issueLots(row.issue) }}</template>
        </el-table-column>
        <el-table-column label="理论退料数量" width="124" align="right">
          <template #default="{ row }">
            <span class="numeric">{{ formatWeight(row.issue.expected_return_weight, row.unit) }} {{ row.unit }}</span>
          </template>
        </el-table-column>
        <el-table-column label="退料业务时间" width="210">
          <template #default="{ row }">
            <el-date-picker
              v-model="row.returnedAt"
              class="full-width"
              size="small"
              type="datetime"
              :value-format="DATETIME_VALUE_FORMAT"
              :disabled-date="rowDisabledDate(row)"
              :disabled="saving"
              placeholder="退料业务时间"
            />
            <span v-if="rowTimeError(row)" class="batch-row-error">{{ rowTimeError(row) }}</span>
          </template>
        </el-table-column>
        <el-table-column label="退料数量" width="150">
          <template #default="{ row }">
            <template v-if="row.isPackaging">
              <el-input-number
                v-model="row.returnWeight"
                size="small"
                class="batch-weight-input"
                :class="{ 'is-invalid': Boolean(rowWeightError(row)) }"
                :min="1"
                :precision="0"
                :step="1"
                :controls="false"
                :disabled="saving"
              />
              <span v-if="rowWeightError(row)" class="batch-row-error">{{ rowWeightError(row) }}</span>
            </template>
            <span v-else class="batch-locked-weight">
              {{ formatWeight(row.issue.expected_return_weight, row.unit) }} {{ row.unit }}
              <small>系统计算</small>
            </span>
          </template>
        </el-table-column>
      </el-table>
    </div>

    <template #footer>
      <div class="batch-return-footer">
        <span class="batch-return-footer__hint">
          {{ invalidRowNumbers.length ? '请先修正第 ' + invalidRowNumbers.map((item) => item.index).join('、') + ' 行标红的退料时间或数量' : '将退料 ' + rows.length + ' 单' }}
        </span>
        <el-button :disabled="saving" @click="visible = false">取消</el-button>
        <el-button type="primary" :loading="saving" :disabled="!canSubmit" @click="submit">
          {{ saving ? '正在退料…' : '确认批量退料' }}
        </el-button>
      </div>
    </template>
  </el-dialog>
</template>

<style scoped>
.batch-return-head {
  display: flex;
  flex-direction: column;
  gap: 8px;
  margin-bottom: 10px;
}

.batch-return-tip {
  display: flex;
  flex-direction: column;
  gap: 2px;
  color: var(--text-regular);
  font-size: 13px;
}

.batch-return-fields {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(0, 1fr);
  gap: 10px;
}

.batch-return-table-wrap {
  overflow: hidden;
  border: 1px solid var(--border-color);
  border-radius: 4px;
}

.batch-row-error {
  display: block;
  margin-top: 2px;
  color: var(--color-danger);
  font-size: 12px;
  line-height: 1.4;
}

.batch-weight-input {
  width: 100%;
}

.batch-weight-input.is-invalid :deep(.el-input__wrapper) {
  box-shadow: 0 0 0 1px var(--color-danger) inset;
}

.batch-locked-weight {
  display: flex;
  flex-direction: column;
  color: var(--text-strong);
  font-size: 12px;
  line-height: 1.4;
}

.batch-locked-weight small {
  color: var(--text-muted);
  font-size: 11px;
}

.batch-return-footer {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: 8px;
}

.batch-return-footer__hint {
  margin-right: auto;
  color: var(--text-muted);
  font-size: 12px;
}
</style>
