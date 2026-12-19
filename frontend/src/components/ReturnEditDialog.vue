<script setup lang="ts">
import { computed, reactive, ref, watch } from 'vue'
import dayjs from 'dayjs'
import { ElMessage, ElMessageBox } from 'element-plus'
import type { FormInstance, FormRules } from 'element-plus'
import { updateReturn } from '../api/operations'
import { usePayloadRequestId } from '../composables/usePayloadRequestId'
import type { IssueRecord, ReturnUpdate } from '../types/api'
import { getErrorMessage } from '../utils/errors'
import { DEFAULT_CORRECTION_REASON } from '../utils/labels'
import { DATETIME_VALUE_FORMAT, disableAfterLimit, formatDateTime, formatWeight, returnTimeLimit, toDateTimeValue } from '../utils/format'

const props = defineProps<{ modelValue: boolean; issue: IssueRecord | null }>()
const emit = defineEmits<{ 'update:modelValue': [value: boolean]; saved: [] }>()

type ReturnChanges = Omit<ReturnUpdate, 'request_id' | 'reason'>

const formRef = ref<FormInstance>()
const saving = ref(false)
const serverError = ref('')
const form = reactive({
  returned_at: '',
  reason: DEFAULT_CORRECTION_REASON,
})
const origin = reactive({
  returnedAt: '',
})

const visible = computed({
  get: () => props.modelValue,
  set: (value: boolean) => emit('update:modelValue', value),
})
const returnOrder = computed(() => props.issue?.return_order || null)
const returnLimit = computed(() => returnTimeLimit(props.issue?.issued_at))
const disabledDate = computed(() => disableAfterLimit(returnLimit.value))
const limitMessage = computed(() => (props.issue?.issued_at ? '退料时间不得晚于原领用时间的次日' : '退料时间不得晚于当前时间'))
const isFutureReturn = computed(() => Boolean(form.returned_at) && dayjs(form.returned_at).isAfter(dayjs()))

const changes = computed<ReturnChanges>(() => {
  if (!returnOrder.value) return {}
  const result: ReturnChanges = {}
  if (form.returned_at && form.returned_at !== origin.returnedAt) result.returned_at = form.returned_at
  return result
})
const hasChanges = computed(() => Object.keys(changes.value).length > 0)
const { requestId, regenerate } = usePayloadRequestId(
  () => ({ ...changes.value, reason: form.reason.trim() }),
  visible,
)

const rules: FormRules = {
  returned_at: [
    {
      required: true,
      validator: (_rule, value: string, callback) => {
        if (!value) {
          callback(new Error('请选择退料业务时间'))
          return
        }
        if (props.issue?.issued_at && dayjs(value).isBefore(dayjs(props.issue.issued_at))) {
          callback(new Error('退料时间不得早于原领用时间'))
          return
        }
        if (dayjs(value).isAfter(dayjs(returnLimit.value))) {
          callback(new Error(limitMessage.value))
          return
        }
        callback()
      },
      trigger: 'change',
    },
  ],
  reason: [
    {
      required: true,
      validator: (_rule, value: string, callback) => {
        if (!value || !value.trim()) callback(new Error('请填写更正原因'))
        else callback()
      },
      trigger: 'blur',
    },
    { max: 500, message: '更正原因不能超过500个字符', trigger: 'blur' },
  ],
}

function resetForm() {
  const current = props.issue?.return_order
  serverError.value = ''
  form.reason = DEFAULT_CORRECTION_REASON
  form.returned_at = current ? toDateTimeValue(current.returned_at) : ''
  origin.returnedAt = form.returned_at
  regenerate()
  formRef.value?.clearValidate()
}

async function submit() {
  if (saving.value || !props.issue || !returnOrder.value) return
  serverError.value = ''
  const valid = await formRef.value?.validate().catch(() => false)
  if (!valid) return
  if (!hasChanges.value) {
    ElMessage.warning('未修改任何字段，无需提交')
    return
  }
  const current = returnOrder.value
  try {
    await ElMessageBox.confirm(
      `确认更正退料单 ${current.order_no}（原领用单 ${current.issue_order_no}，退料量 ${formatWeight(current.return_weight)} kg 保持不变）的退料时间？提交后将按新值重放该原料全部流水，后续领用/退料可能自动重排，旧版本保留用于审计。`,
      '确认更正退料单',
      { confirmButtonText: '确认更正', cancelButtonText: '返回检查', type: 'warning' },
    )
  } catch {
    return
  }
  saving.value = true
  try {
    await updateReturn(current.id, { request_id: requestId.value, reason: form.reason.trim(), ...changes.value })
    ElMessage.success('退料单已更正')
    visible.value = false
    emit('saved')
    regenerate()
  } catch (error) {
    serverError.value = getErrorMessage(error, '退料单更正失败')
  } finally {
    saving.value = false
  }
}

function beforeClose(done: () => void) {
  if (!saving.value) done()
}

watch(
  () => props.modelValue,
  (open) => {
    if (open) resetForm()
  },
)
</script>

<template>
  <el-dialog
    v-model="visible"
    width="680px"
    :title="`编辑退料单 · ${returnOrder?.order_no || ''}`"
    :close-on-click-modal="false"
    :before-close="beforeClose"
  >
    <el-alert v-if="serverError" class="dialog-error" type="error" :title="serverError" show-icon :closable="false" />
    <template v-if="returnOrder">
      <el-alert
        class="dialog-error"
        type="warning"
        title="只提交本次修改的字段；保存后将按新值重放该原料全部流水，后续领用/退料可能自动重排，旧版本保留用于审计。"
        show-icon
        :closable="false"
      />
      <el-alert
        class="dialog-error"
        type="info"
        title="退料仅允许更正退料时间，退料数量由原领用单锁定，不能修改"
        show-icon
        :closable="false"
      />
      <el-alert v-if="isFutureReturn" class="dialog-error" type="warning" title="退料时间晚于当前时间：该退料会立即计入当前库存余额与单据状态，余额由整条事件链重放得出，不区分未来时点。" show-icon :closable="false" />
      <p class="edit-target">
        <span class="numeric">{{ returnOrder.order_no }}</span>
        · 原领用单 <span class="numeric">{{ returnOrder.issue_order_no }}</span>
        · 退料量 {{ formatWeight(returnOrder.return_weight) }} kg（只读）
        · 归集批次 {{ returnOrder.lot_number }}
        · 原领用时间 {{ formatDateTime(returnOrder.issue_issued_at || issue?.issued_at) }}
      </p>
      <el-form ref="formRef" :model="form" :rules="rules" label-position="top" @submit.prevent="submit">
        <div class="form-grid">
          <el-form-item label="退料业务时间" prop="returned_at" class="form-grid__full">
            <el-date-picker
              v-model="form.returned_at"
              class="full-width-control"
              type="datetime"
              :value-format="DATETIME_VALUE_FORMAT"
              :disabled-date="disabledDate"
              :clearable="false"
              placeholder="不得早于原领用时间，也不得晚于原领用时间的次日"
              :disabled="saving"
            />
          </el-form-item>
          <el-form-item label="更正原因" prop="reason" class="form-grid__full">
            <el-input
              v-model="form.reason"
              type="textarea"
              :rows="3"
              maxlength="500"
              show-word-limit
              placeholder="默认“录入错误”，可补充具体原因（≤500 字）"
              :disabled="saving"
            />
          </el-form-item>
        </div>
      </el-form>
    </template>
    <el-alert v-else class="dialog-error" type="warning" title="该领用单暂无退料记录，无法编辑" show-icon :closable="false" />
    <template #footer>
      <el-button :disabled="saving" @click="visible = false">取消</el-button>
      <el-button
        type="primary"
        :loading="saving"
        :disabled="saving || !returnOrder || !hasChanges"
        @click="submit"
      >
        {{ saving ? '正在更正…' : '保存更正' }}
      </el-button>
    </template>
  </el-dialog>
</template>

<style scoped>
.full-width-control {
  width: 100%;
}

.edit-target {
  margin: 0 0 16px;
  color: var(--text-muted);
  font-size: 12px;
  line-height: 1.6;
}
</style>
