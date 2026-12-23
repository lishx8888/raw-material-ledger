<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import dayjs from 'dayjs'
import { ElMessage, ElMessageBox } from 'element-plus'
import { expireLot } from '../api/operations'
import { useOperationOperator } from '../composables/useOperationOperator'
import { usePayloadRequestId } from '../composables/usePayloadRequestId'
import OperatorSelect from './OperatorSelect.vue'
import { useAuthStore } from '../stores/auth'
import type { ExpiryLot, LotDetail } from '../types/api'
import { getErrorMessage } from '../utils/errors'
import {
  addWeight,
  currentDateTimeValue,
  DATETIME_VALUE_FORMAT,
  disableFutureDate,
  formatDate,
  formatDateTime,
  formatWeight,
} from '../utils/format'
import { lotStatusLabel } from '../utils/labels'
import { materialUnit } from '../utils/materials'

const props = defineProps<{
  item: ExpiryLot | null
  hasNext: boolean
}>()
const emit = defineEmits<{
  saved: []
  next: []
}>()

const auth = useAuthStore()
const expiredAt = ref(currentDateTimeValue())
const remark = ref('')
const saving = ref(false)
const error = ref('')
const result = ref<LotDetail | null>(null)
const {
  value: operatorValue,
  employees: operatorEmployees,
  loading: operatorLoading,
  adminName: operatorAdminName,
  load: loadOperators,
  resetToDefault: resetOperatorDefault,
  payload: operatorPayload,
} = useOperationOperator('EXPIRE', () => (expiredAt.value ? dayjs(expiredAt.value).format('YYYY-MM-DD') : ''))

const unit = computed(() => materialUnit(result.value?.material || props.item?.lot.material))
const canProcess = computed(
  () => auth.hasPermission('expire.process') && props.item?.expiry_status === 'EXPIRED_PENDING',
)
const processWeight = computed(() =>
  props.item
    ? addWeight(props.item.lot.available_weight, props.item.lot.pending_sample_weight)
    : null,
)
const expiredAtError = computed(() => {
  if (!expiredAt.value) return '请选择过期处理业务时间'
  const value = dayjs(expiredAt.value)
  if (!value.isValid()) return '过期处理时间格式不正确'
  if (value.isAfter(dayjs())) return '过期处理时间不能晚于当前时间'
  if (
    props.item?.lot.expiry_date
    && value.format('YYYY-MM-DD') <= props.item.lot.expiry_date
  ) {
    return `过期处理时间必须晚于批次有效期（${props.item.lot.expiry_date}）`
  }
  return ''
})
const canSubmit = computed(
  () => canProcess.value && Boolean(expiredAt.value) && !expiredAtError.value && !saving.value,
)

const { requestId, regenerate } = usePayloadRequestId(() => ({
  lot_id: props.item?.lot.id,
  expired_at: expiredAt.value || null,
  remark: remark.value.trim() || null,
  ...operatorPayload(),
}))

function daysText(days: number) {
  return days > 0 ? `距到期 ${days} 天` : days === 0 ? '今天到期' : `已过期 ${Math.abs(days)} 天`
}

watch(
  () => props.item?.lot.id,
  () => {
    expiredAt.value = currentDateTimeValue()
    remark.value = ''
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
  if (!props.item || !canSubmit.value) return
  error.value = ''
  try {
    await ElMessageBox.confirm(
      `确认按业务时间 ${formatDateTime(expiredAt.value)} 处理批次 ${props.item.lot.lot_number}？当前待处理参考量为 ${formatWeight(processWeight.value, unit.value)} ${unit.value}；后端会按历史时点重算并重排后续领退料，实际数量以重放结果为准。`,
      '确认过期处理',
      { confirmButtonText: '确认过期处理', cancelButtonText: '取消', type: 'warning', confirmButtonClass: 'el-button--danger' },
    )
  } catch {
    return
  }
  saving.value = true
  try {
    result.value = await expireLot(props.item.lot.id, {
      request_id: requestId.value,
      expired_at: expiredAt.value || null,
      remark: remark.value.trim() || null,
      ...operatorPayload(),
    })
    ElMessage.success('过期处理完成')
    regenerate()
    emit('saved')
  } catch (reason) {
    error.value = `${getErrorMessage(reason, '过期处理失败')}。相同内容重试保留请求标识，修改时间或备注后会自动更换。`
  } finally {
    saving.value = false
  }
}

onMounted(() => {
  void loadOperators()
})
</script>

<template>
  <section class="workspace-panel workspace-panel--fill" aria-label="过期原料过期处理">
    <div class="workspace-panel__header">
      <h2>过期原料过期处理</h2>
    </div>

    <div class="workspace-panel__body">
      <el-empty v-if="!item" :image-size="54" description="请选择上方过期待处理批次" />

      <template v-else-if="result">
        <el-alert type="success" title="过期处理完成" show-icon :closable="false" class="result-alert" />
        <div class="result-summary">
          <div><span>原料</span><strong>{{ result.material.name }}</strong></div>
          <div><span>批号</span><span class="numeric">{{ result.lot_number }}</span></div>
          <div><span>批次当前余量</span><span class="numeric">{{ formatWeight(result.current_weight, unit) }} {{ unit }}</span></div>
          <div><span>批次状态</span><span>{{ lotStatusLabel(result.status) }}</span></div>
        </div>
      </template>

      <template v-else>
        <div v-if="canProcess" class="expiry-time-field">
          <div class="action-field">
            <label for="expire-time">过期处理业务时间</label>
            <el-date-picker
              id="expire-time"
              v-model="expiredAt"
              class="full-width"
              type="datetime"
              :value-format="DATETIME_VALUE_FORMAT"
              :disabled-date="disableFutureDate"
              placeholder="可选择过去时间，不允许未来时间"
              :disabled="saving"
            />
            <el-alert
              v-if="expiredAtError"
              class="expiry-time-error"
              type="error"
              :title="expiredAtError"
              show-icon
              :closable="false"
            />
          </div>
        </div>

        <div class="expiry-status-line">
          <el-tag type="danger" effect="plain" size="small">已过期待处理</el-tag>
          <span class="panel-hint">{{ item.lot.material.code }} / {{ item.lot.material.name }} · 批号 {{ item.lot.lot_number }}</span>
        </div>

        <div class="expiry-metrics">
          <div class="metric">
            <span>有效期</span>
            <strong class="numeric">{{ formatDate(item.lot.expiry_date) }}</strong>
          </div>
          <div class="metric metric--danger">
            <span>到期情况</span>
            <strong>{{ daysText(item.days_to_expiry) }}</strong>
          </div>
          <div class="metric">
            <span>可用库存</span>
            <strong class="numeric">{{ formatWeight(item.lot.available_weight, unit) }} <small>{{ unit }}</small></strong>
          </div>
          <div class="metric">
            <span>待取样</span>
            <strong class="numeric">{{ formatWeight(item.lot.pending_sample_weight, unit) }} <small>{{ unit }}</small></strong>
          </div>
          <div class="metric metric--full metric--danger">
            <span>可处理数量（可用 + 待取样）</span>
            <strong class="numeric">{{ formatWeight(processWeight, unit) }} <small>{{ unit }}</small></strong>
          </div>
        </div>

        <p class="panel-hint expiry-note">
          仅处理可用与待取样包装，过期不等于实物销毁；实际处理数量由后端按所选时点重放计算，若导致后续需求库存不足，整笔处理会拒绝。
        </p>

        <el-alert
          v-if="!canProcess"
          class="result-alert"
          type="warning"
          title="当前角色仅可查看，不能执行过期处理；仅系统管理员/仓库管理员可处理已过期待处理批次"
          show-icon
          :closable="false"
        />

        <div v-if="canProcess" class="action-form expiry-remark-form">
          <div class="action-field">
            <label>过期处理操作人</label>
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
            <label for="expire-remark">处理备注（选填）</label>
            <el-input
              id="expire-remark"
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

    <div v-if="result || (item && canProcess)" class="workspace-panel__footer">
      <template v-if="result">
        <el-button v-if="hasNext" type="primary" class="full-width" @click="emit('next')">继续处理下一待处理批次</el-button>
        <p v-else class="panel-hint">当前没有其他过期待处理批次。</p>
      </template>
      <template v-else>
        <el-alert v-if="error" class="result-alert" type="error" :title="error" show-icon :closable="false" />
        <p class="panel-hint">
          过期处理数量：<strong class="numeric">{{ formatWeight(processWeight, unit) }} {{ unit }}</strong>（以重放结果为准）
        </p>
        <el-button type="danger" class="full-width" :loading="saving" :disabled="!canSubmit" @click="submit">
          {{ saving ? '正在处理…' : '确认过期处理' }}
        </el-button>
      </template>
    </div>
  </section>
</template>

<style scoped>
.expiry-time-field {
  margin-bottom: 7px;
  padding-bottom: 7px;
  border-bottom: 1px solid var(--border-color);
}

.expiry-time-error {
  margin-top: 4px;
}

.expiry-status-line {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 5px;
}

.expiry-metrics {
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

.metric--full {
  grid-column: 1 / -1;
}

.metric--danger {
  border-top-color: var(--color-danger);
}

.metric--danger strong {
  color: var(--color-danger);
}

.expiry-note {
  margin: 6px 0;
}

.expiry-remark-form {
  margin-top: 7px;
  padding-top: 7px;
  border-top: 1px solid var(--border-color);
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
.result-summary > div > span:last-child {
  color: var(--text-strong);
  font-weight: 600;
  text-align: right;
  overflow-wrap: anywhere;
}
</style>
