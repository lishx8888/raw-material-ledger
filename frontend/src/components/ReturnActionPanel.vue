<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import dayjs from 'dayjs'
import { ElMessage, ElMessageBox } from 'element-plus'
import { returnIssue } from '../api/operations'
import { useOperationOperator } from '../composables/useOperationOperator'
import { usePayloadRequestId } from '../composables/usePayloadRequestId'
import OperatorSelect from './OperatorSelect.vue'
import { useAuthStore } from '../stores/auth'
import type { IssueRecord } from '../types/api'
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
import { issueStatusLabel, issueTagType } from '../utils/labels'
import { effectivePackagingKind, materialUnit } from '../utils/materials'

const props = defineProps<{
  issue: IssueRecord | null
  hasNext: boolean
}>()
const emit = defineEmits<{
  saved: []
  next: []
}>()

const auth = useAuthStore()
const remark = ref('')
const returnWeightInput = ref<number | null>(null)
const returnedAt = ref(defaultReturnedAt(null))
const saving = ref(false)
const error = ref('')
const result = ref<IssueRecord | null>(null)
const {
  value: operatorValue,
  employees: operatorEmployees,
  loading: operatorLoading,
  adminName: operatorAdminName,
  load: loadOperators,
  resetToDefault: resetOperatorDefault,
  payload: operatorPayload,
} = useOperationOperator('RETURN', () => (returnedAt.value ? dayjs(returnedAt.value).format('YYYY-MM-DD') : ''))

const canReturn = computed(() => auth.hasPermission('return.create') && props.issue?.status === 'ISSUED')
const unit = computed(() => materialUnit(props.issue?.material))
const isPackaging = computed(() => props.issue?.material.material_category === 'PACKAGING')
const returnWeightError = computed(() => {
  if (!isPackaging.value || !props.issue) return ''
  if (returnWeightInput.value === null || returnWeightInput.value === undefined) return '请输入退料数量'
  if (returnWeightInput.value <= 0) return '退料数量必须大于0'
  if (!Number.isInteger(returnWeightInput.value)) return '包材退料数量必须为整数'
  const value = normalizeWeight(returnWeightInput.value)
  if (value && isWeightGreaterThan(value, props.issue.expected_return_weight)) {
    return `退料数量不能高于理论退料数量 ${formatWeight(props.issue.expected_return_weight, unit.value)} ${unit.value}`
  }
  return ''
})
const returnLimit = computed(() => returnTimeLimit(props.issue?.issued_at))
const disabledDate = computed(() => disableAfterLimit(returnLimit.value))
const returnedAtError = computed(() => {
  if (!returnedAt.value) return '请选择退料业务时间'
  const value = dayjs(returnedAt.value)
  if (!value.isValid()) return '退料时间格式不正确'
  if (props.issue?.issued_at && value.isBefore(dayjs(props.issue.issued_at))) {
    return `退料时间不得早于原领用时间（${formatDateTime(props.issue.issued_at)}）`
  }
  if (value.isAfter(dayjs(returnLimit.value))) {
    return `退料时间不得晚于 ${formatDateTime(returnLimit.value)}（最晚为原领用时间次日且不晚于当前时间）`
  }
  return ''
})
const canSubmit = computed(() => canReturn.value && Boolean(returnedAt.value) && !returnedAtError.value && !returnWeightError.value && !saving.value)
const lastConsumed = computed(
  () => props.issue?.packages.filter((item) => isWeightGreaterThan(item.weight, '0')).at(-1) || null,
)
const lastLotExpired = computed(
  () => Boolean(lastConsumed.value?.expiry_date && returnedAt.value && dayjs(returnedAt.value).format('YYYY-MM-DD') > lastConsumed.value.expiry_date),
)

const { requestId, regenerate } = usePayloadRequestId(() => ({
  issue_id: props.issue?.id,
  returned_at: returnedAt.value || null,
  return_weight: isPackaging.value ? normalizeWeight(returnWeightInput.value) : null,
  remark: remark.value.trim() || null,
  ...operatorPayload(),
}))

function defaultReturnedAt(issue: IssueRecord | null): string {
  const candidate = dayjs(defaultReturnDateTimeValue(issue?.issued_at, effectivePackagingKind(issue?.material)))
  const limit = dayjs(returnTimeLimit(issue?.issued_at))
  return (candidate.isAfter(limit) ? limit : candidate).format(DATETIME_VALUE_FORMAT)
}

watch(
  () => props.issue?.id,
  () => {
    remark.value = ''
    returnWeightInput.value = props.issue?.material.material_category === 'PACKAGING'
      ? Number(props.issue.expected_return_weight)
      : null
    returnedAt.value = defaultReturnedAt(props.issue)
    error.value = ''
    result.value = null
    resetOperatorDefault()
  },
  { immediate: true },
)

function handleOperatorChange() {
  error.value = ''
}

async function submit() {
  if (!props.issue || !canSubmit.value) return
  error.value = ''
  const quantityText = isPackaging.value
    ? `退料数量 ${formatWeight(normalizeWeight(returnWeightInput.value), unit.value)} ${unit.value}（应退 ${formatWeight(props.issue.expected_return_weight, unit.value)} ${unit.value}）`
    : `应退数量 ${formatWeight(props.issue.expected_return_weight, unit.value)} ${unit.value}`
  try {
    await ElMessageBox.confirm(
      `确认按业务时间 ${formatDateTime(returnedAt.value)}、${quantityText} 完成退料？系统会重放历史并联动重排后续领退料。余料归入当前方案最后消耗批次 ${lastConsumed.value?.lot_number || '—'}，最终批次与数量以后端结果为准。${lastLotExpired.value ? '该时点批次已过期，将同时生成 EXPIRED 流水。' : ''}`,
      '确认退料过账',
      { confirmButtonText: '确认退料', cancelButtonText: '返回检查', type: 'warning' },
    )
  } catch {
    return
  }
  saving.value = true
  try {
    result.value = await returnIssue(props.issue.id, {
      request_id: requestId.value,
      returned_at: returnedAt.value || null,
      ...(isPackaging.value ? { return_weight: normalizeWeight(returnWeightInput.value) } : {}),
      remark: remark.value.trim() || null,
      ...operatorPayload(),
    })
    ElMessage.success('退料完成，右侧退料记录已刷新')
    regenerate()
    emit('saved')
  } catch (reason) {
    error.value = `${getErrorMessage(reason, '退料失败')}。相同内容重试保留请求标识，修改时间或备注后会自动更换。`
  } finally {
    saving.value = false
  }
}

onMounted(() => {
  void loadOperators()
})
</script>

<template>
  <section class="workspace-panel workspace-panel--fill" aria-label="退料操作">
    <div class="workspace-panel__header">
      <h2>退料登记</h2>
    </div>

    <div class="workspace-panel__body">
      <el-empty v-if="!issue" :image-size="54" description="请选择上方待退料单" />

      <template v-else-if="result">
        <el-alert type="success" title="退料完成" show-icon :closable="false" class="result-alert" />
        <div class="result-summary">
          <div><span>原料</span><strong>{{ result.material.name }}</strong></div>
          <div><span>实际退料量</span><span class="numeric">{{ formatWeight(result.return_order?.return_weight, unit) }} {{ unit }}</span></div>
          <div><span>归集批次</span><span class="numeric">{{ result.return_order?.lot_number || '—' }}</span></div>
          <div>
            <span>余料包装</span>
            <span>{{ result.return_order?.returned_package ? `第 ${result.return_order.returned_package.package_no} 包` : '—' }}</span>
          </div>
          <div><span>退料时间</span><span class="numeric">{{ formatDateTime(result.return_order?.returned_at) }}</span></div>
        </div>
      </template>

      <template v-else>
        <div v-if="canReturn" class="return-time-field">
          <div class="action-field">
            <label for="return-time">退料业务时间</label>
            <el-date-picker
              id="return-time"
              v-model="returnedAt"
              class="full-width"
              type="datetime"
              :value-format="DATETIME_VALUE_FORMAT"
              :disabled-date="disabledDate"
              placeholder="不得早于原领用时间，也不得晚于原领用时间的次日"
              :disabled="saving"
            />
            <el-alert
              v-if="returnedAtError"
              class="return-time-error"
              type="error"
              :title="returnedAtError"
              show-icon
              :closable="false"
            />
          </div>
        </div>

        <div class="return-status-line">
          <el-tag :type="issue.pending_reentry ? 'warning' : issueTagType(issue.status)" effect="plain" size="small">
            {{ issue.pending_reentry ? '待补录' : issueStatusLabel(issue.status) }}
          </el-tag>
          <span class="panel-hint">{{ issue.material.code }} · 领用人 {{ issue.applicant_name }}</span>
        </div>

        <el-alert
          v-if="issue.pending_reentry"
          class="result-alert"
          type="warning"
          title="该领用已暂停生效，不计入库存；补齐正确的入库或取样后会自动恢复重算"
          show-icon
          :closable="false"
        />

        <div class="preview-metrics return-metrics">
          <div class="metric metric--primary">
            <span>需求量 D</span>
            <strong class="numeric">{{ formatWeight(issue.requested_weight, unit) }} <small>{{ unit }}</small></strong>
          </div>
          <div class="metric metric--primary">
            <span>实际领取 W</span>
            <strong class="numeric">{{ formatWeight(issue.actual_weight, unit) }} <small>{{ unit }}</small></strong>
          </div>
          <div class="metric metric--warning">
            <span>应退 R</span>
            <strong class="numeric">{{ formatWeight(issue.expected_return_weight, unit) }} <small>{{ unit }}</small></strong>
          </div>
          <div class="metric">
            <span>已退</span>
            <strong class="numeric">{{ formatWeight(issue.returned_weight, unit) }} <small>{{ unit }}</small></strong>
          </div>
        </div>

        <el-alert
          v-if="lastLotExpired"
          class="result-alert"
          type="warning"
          :title="`最后消耗批次 ${lastConsumed?.lot_number} 已过期：确认后将生成 RETURN 与 EXPIRED 流水，余料不会回到可用库存`"
          show-icon
          :closable="false"
        />

        <el-alert
          v-if="!canReturn"
          class="result-alert"
          type="warning"
          title="当前角色或单据状态不允许退料；仅系统管理员/仓库管理员可处理 ISSUED（待退料）状态领用单"
          show-icon
          :closable="false"
        />

        <div v-if="canReturn" class="action-form return-form">
          <div class="action-field">
            <label>退料操作人</label>
            <OperatorSelect
              v-model="operatorValue"
              :employees="operatorEmployees"
              :admin-name="operatorAdminName"
              :loading="operatorLoading"
              :disabled="saving"
              @change="handleOperatorChange"
            />
          </div>
          <div class="action-field">
            <label for="return-remark">退料备注（选填）</label>
            <el-input
              id="return-remark"
              v-model="remark"
              type="textarea"
              :rows="1"
              maxlength="500"
              resize="none"
              :disabled="saving"
            />
          </div>
        </div>
      </template>
    </div>

    <div v-if="result || (issue && canReturn)" class="workspace-panel__footer">
      <template v-if="result">
        <el-button v-if="hasNext" type="primary" class="full-width" @click="emit('next')">继续处理下一待退料单</el-button>
        <p v-else class="panel-hint">当前没有其他待退料单，可在右侧查看退料记录。</p>
      </template>
      <template v-else>
        <el-alert v-if="error" class="result-alert" type="error" :title="error" show-icon :closable="false" />
        <div v-if="canReturn && isPackaging" class="return-weight-field">
          <label for="return-weight">退料数量（{{ unit }}）</label>
          <el-input-number
            id="return-weight"
            v-model="returnWeightInput"
            class="full-width return-weight-input"
            :class="{ 'is-invalid': Boolean(returnWeightError) }"
            :min="1"
            :precision="0"
            :controls="false"
            :disabled="saving"
          />
          <p class="return-weight-hint">理论退料数量 {{ formatWeight(issue?.expected_return_weight, unit) }} {{ unit }}，退料数量不可高于该数量</p>
          <p v-if="returnWeightError" class="return-weight-error">{{ returnWeightError }}</p>
        </div>
        <p v-else class="panel-hint">
          应退数量：<strong class="numeric">{{ formatWeight(issue?.expected_return_weight, unit) }} {{ unit }}</strong>（由后端计算，不可手改）
        </p>
        <el-button type="primary" class="full-width" :loading="saving" :disabled="!canSubmit" @click="submit">
          {{ saving ? '正在过账…' : '确认退料' }}
        </el-button>
      </template>
    </div>
  </section>
</template>

<style scoped>
.return-time-field {
  display: flex;
  flex-direction: column;
  gap: 5px;
  margin-bottom: 7px;
  padding-bottom: 7px;
  border-bottom: 1px solid var(--border-color);
}

.return-status-line {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 5px;
}

.return-metrics {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 4px;
}

.metric {
  min-width: 0;
  padding: 4px 7px;
  border: 1px solid var(--border-color);
  border-top: 2px solid transparent;
  border-radius: 4px;
  background: #fff;
}

.metric span {
  display: block;
  color: var(--text-muted);
  font-size: 11px;
}

.metric strong {
  display: block;
  margin-top: 1px;
  color: var(--text-strong);
  font-size: 14px;
  line-height: 1.35;
}

.metric small {
  color: var(--text-muted);
  font-family: "Microsoft YaHei", sans-serif;
  font-size: 10px;
  font-weight: 500;
}

.metric--primary {
  border-top-color: var(--color-primary);
}

.metric--primary strong {
  color: var(--color-primary-dark);
}

.metric--warning {
  border-top-color: var(--color-warning);
}

.metric--warning strong {
  color: var(--color-warning);
}

.return-form {
  margin-top: 7px;
  padding-top: 7px;
  border-top: 1px solid var(--border-color);
}

.return-time-error {
  margin-top: 4px;
}

.return-weight-field {
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.return-weight-field label {
  color: var(--text-muted);
  font-size: 12px;
}

.return-weight-hint {
  margin: 0;
  color: var(--text-muted);
  font-size: 11px;
}

.return-weight-error {
  margin: 0;
  color: var(--color-danger);
  font-size: 12px;
}

.return-weight-input.is-invalid :deep(.el-input__wrapper) {
  box-shadow: 0 0 0 1px var(--color-danger) inset;
}

.result-summary {
  margin-top: 4px;
  border: 1px solid var(--border-color);
  border-radius: 4px;
}

.result-summary > div {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 12px;
  padding: 5px 8px;
  border-bottom: 1px solid var(--border-color);
  font-size: 12px;
}

.result-summary > div:last-child {
  border-bottom: 0;
}

.result-summary span {
  color: var(--text-muted);
}

.result-summary strong,
.result-summary > div > .numeric,
.result-summary > div > span:last-child {
  color: var(--text-strong);
  font-weight: 600;
  text-align: right;
  overflow-wrap: anywhere;
}
</style>
