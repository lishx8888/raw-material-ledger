<script setup lang="ts">
import { computed, reactive, ref, watch } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import type { FormInstance, FormRules } from 'element-plus'
import { updateIssue } from '../api/operations'
import { usePayloadRequestId } from '../composables/usePayloadRequestId'
import type { IssueRecord, IssueUpdate } from '../types/api'
import { getErrorMessage } from '../utils/errors'
import { DEFAULT_CORRECTION_REASON } from '../utils/labels'
import { DATETIME_VALUE_FORMAT, disableFutureDate, formatDateTime, formatWeight, normalizeWeight, toDateTimeValue } from '../utils/format'

const props = defineProps<{ modelValue: boolean; issue: IssueRecord | null }>()
const emit = defineEmits<{ 'update:modelValue': [value: boolean]; saved: [] }>()

type IssueChanges = Omit<IssueUpdate, 'request_id' | 'reason'>

const formRef = ref<FormInstance>()
const saving = ref(false)
const serverError = ref('')
const form = reactive({
  issued_at: '',
  requested_weight: null as number | null,
  reason: DEFAULT_CORRECTION_REASON,
})
const origin = reactive({
  issuedAt: '',
  requestedWeight: null as string | null,
})

const visible = computed({
  get: () => props.modelValue,
  set: (value: boolean) => emit('update:modelValue', value),
})

// 已退料的领用单改需求量会联动改变退料量，与“退料量不可改”冲突，后端会拒绝。
const demandLocked = computed(() => Boolean(props.issue?.return_order))

const changes = computed<IssueChanges>(() => {
  if (!props.issue) return {}
  const result: IssueChanges = {}
  if (form.issued_at && form.issued_at !== origin.issuedAt) result.issued_at = form.issued_at
  const weight = normalizeWeight(form.requested_weight)
  if (!demandLocked.value && weight !== null && weight !== origin.requestedWeight) result.requested_weight = weight
  return result
})
const hasChanges = computed(() => Object.keys(changes.value).length > 0)
const { requestId, regenerate } = usePayloadRequestId(
  () => ({ ...changes.value, reason: form.reason.trim() }),
  visible,
)

const rules: FormRules = {
  issued_at: [
    {
      validator: (_rule, value: string, callback) => {
        if (origin.issuedAt && !value) callback(new Error('请选择领用业务时间'))
        else callback()
      },
      trigger: 'change',
    },
  ],
  requested_weight: [
    {
      required: true,
      validator: (_rule, value: number | null, callback) => {
        if (value === null || value <= 0) callback(new Error('请输入大于0的生产需求量'))
        else callback()
      },
      trigger: 'blur',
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
  const issue = props.issue
  serverError.value = ''
  form.reason = DEFAULT_CORRECTION_REASON
  form.issued_at = issue ? toDateTimeValue(issue.issued_at) : ''
  form.requested_weight = issue ? Number(issue.requested_weight) : null
  origin.issuedAt = form.issued_at
  origin.requestedWeight = issue ? normalizeWeight(issue.requested_weight) : null
  regenerate()
  formRef.value?.clearValidate()
}

async function submit() {
  if (saving.value || !props.issue) return
  serverError.value = ''
  const valid = await formRef.value?.validate().catch(() => false)
  if (!valid) return
  if (!hasChanges.value) {
    ElMessage.warning('未修改任何字段，无需提交')
    return
  }
  const issue = props.issue
  try {
    await ElMessageBox.confirm(
      `确认更正领用单 ${issue.order_no}（${issue.material.code} / ${issue.material.name}）？提交后将按新值重放该原料全部流水，后续领用/退料可能自动重排，旧版本保留用于审计。`,
      '确认更正领用单',
      { confirmButtonText: '确认更正', cancelButtonText: '返回检查', type: 'warning' },
    )
  } catch {
    return
  }
  saving.value = true
  try {
    await updateIssue(issue.id, { request_id: requestId.value, reason: form.reason.trim(), ...changes.value })
    ElMessage.success('领用单已更正')
    visible.value = false
    emit('saved')
    regenerate()
  } catch (error) {
    serverError.value = getErrorMessage(error, '领用单更正失败')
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
    :title="`编辑领用单 · ${issue?.order_no || ''}`"
    :close-on-click-modal="false"
    :before-close="beforeClose"
  >
    <el-alert v-if="serverError" class="dialog-error" type="error" :title="serverError" show-icon :closable="false" />
    <template v-if="issue">
      <el-alert
        class="dialog-error"
        type="warning"
        title="只提交本次修改的字段；保存后将按新值重放该原料全部流水，后续领用/退料可能自动重排，旧版本保留用于审计。"
        show-icon
        :closable="false"
      />
      <p class="edit-target">
        <span class="numeric">{{ issue.order_no }}</span>
        · {{ issue.material.code }} / {{ issue.material.name }}
        · 当前需求 {{ formatWeight(issue.requested_weight) }} kg（领取 {{ formatWeight(issue.actual_weight) }} kg / 应退 {{ formatWeight(issue.expected_return_weight) }} kg）
        · 当前领用时间 {{ formatDateTime(issue.issued_at) }}
      </p>
      <el-form ref="formRef" :model="form" :rules="rules" label-position="top" @submit.prevent="submit">
        <div class="form-grid">
          <el-form-item label="领用业务时间" prop="issued_at" :required="Boolean(origin.issuedAt)" class="form-grid__full">
            <el-date-picker
              v-model="form.issued_at"
              class="full-width-control"
              type="datetime"
              :value-format="DATETIME_VALUE_FORMAT"
              :disabled-date="disableFutureDate"
              :clearable="false"
              placeholder="可补录过去时间，不允许未来时间"
              :disabled="saving"
            />
          </el-form-item>
          <el-form-item label="生产需求量 D（kg）" prop="requested_weight" class="form-grid__full">
            <el-input-number
              v-model="form.requested_weight"
              class="full-width-control"
              :min="0.001"
              :max="99999999999.999"
              :precision="3"
              :controls="false"
              placeholder="实际生产使用量"
              :disabled="saving || demandLocked"
            />
            <p v-if="demandLocked" class="field-hint">
              该领用单已退料，需求量不可更正（会联动改变退料量）；如需更正请先删除退料单，或只更正领用时间。
            </p>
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
    <template #footer>
      <el-button :disabled="saving" @click="visible = false">取消</el-button>
      <el-button
        type="primary"
        :loading="saving"
        :disabled="saving || !issue || !hasChanges"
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

.field-hint {
  margin: 4px 0 0;
  color: var(--text-muted);
  font-size: 12px;
  line-height: 1.6;
}
</style>
