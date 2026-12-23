<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from 'vue'
import dayjs from 'dayjs'
import { ElMessage, ElMessageBox } from 'element-plus'
import type { FormInstance, FormRules } from 'element-plus'
import { updateSample } from '../api/resources'
import { employeeOperatorValue, useOperationOperator } from '../composables/useOperationOperator'
import { usePayloadRequestId } from '../composables/usePayloadRequestId'
import OperatorSelect from './OperatorSelect.vue'
import type { InboundDetail, SampleUpdate } from '../types/api'
import { getErrorMessage } from '../utils/errors'
import { DEFAULT_CORRECTION_REASON } from '../utils/labels'
import { DATETIME_VALUE_FORMAT, disableFutureDate, formatWeight, normalizeWeight, quantityMax, quantityMin, quantityPrecision, toDateTimeValue } from '../utils/format'
import { materialUnit } from '../utils/materials'

const props = defineProps<{ modelValue: boolean; inbound: InboundDetail | null }>()
const emit = defineEmits<{ 'update:modelValue': [value: boolean]; saved: [] }>()

type SampleChanges = Omit<SampleUpdate, 'request_id' | 'reason'>

const formRef = ref<FormInstance>()
const saving = ref(false)
const serverError = ref('')
const form = reactive({
  sampled_at: '',
  sample_weight: null as number | null,
  package_id: null as number | null,
  reason: DEFAULT_CORRECTION_REASON,
})
const origin = reactive({
  sampledAt: '',
  sampleWeight: null as string | null,
  packageId: null as number | null,
  operatorEmployeeId: null as number | null,
  operatorName: '',
})
const {
  value: operatorValue,
  employees: operatorEmployees,
  adminName: operatorAdminName,
  loading: operatorLoading,
  load: loadOperators,
  resetToDefault: resetOperatorDefault,
  setOperator,
  isResponsibleEmployeeOnDate,
  payload: operatorPayload,
} = useOperationOperator('SAMPLE', () => (form.sampled_at ? dayjs(form.sampled_at).format('YYYY-MM-DD') : ''))

const visible = computed({
  get: () => props.modelValue,
  set: (value: boolean) => emit('update:modelValue', value),
})
const sample = computed(() => props.inbound?.sample || null)
const unit = computed(() => materialUnit(props.inbound?.material))
const isPackaging = computed(() => props.inbound?.material.material_category === 'PACKAGING')

const changes = computed<SampleChanges>(() => {
  if (!sample.value) return {}
  const result: SampleChanges = {}
  if (form.sampled_at && form.sampled_at !== origin.sampledAt) result.sampled_at = form.sampled_at
  const weight = normalizeWeight(form.sample_weight)
  if (weight !== null && weight !== origin.sampleWeight) result.sample_weight = weight
  if (form.package_id !== null && form.package_id !== origin.packageId) result.package_id = form.package_id
  const operator = operatorPayload()
  if (
    operator.operator_employee_id !== origin.operatorEmployeeId ||
    (operator.operator_employee_id === null && (operator.operator_name || '') !== origin.operatorName)
  ) {
    result.operator_employee_id = operator.operator_employee_id
    result.operator_name = operator.operator_name
  }
  return result
})
const hasChanges = computed(() => Object.keys(changes.value).length > 0)
const { requestId, regenerate } = usePayloadRequestId(
  () => ({ ...changes.value, reason: form.reason.trim() }),
  visible,
)

const rules: FormRules = {
  sampled_at: [{ required: true, message: '请选择取样业务时间', trigger: 'change' }],
  sample_weight: [
    {
      required: true,
      validator: (_rule, value: number | null, callback) => {
        if (value === null || value <= 0) callback(new Error('请输入大于0的取样量'))
        else if (isPackaging.value && !Number.isInteger(value)) callback(new Error('包材取样数量必须为整数'))
        else callback()
      },
      trigger: 'blur',
    },
  ],
  package_id: [{ required: true, message: '请选择取样包装', trigger: 'change' }],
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
  const current = props.inbound?.sample
  serverError.value = ''
  form.reason = DEFAULT_CORRECTION_REASON
  form.sampled_at = current ? toDateTimeValue(current.sampled_at) : ''
  form.sample_weight = current ? Number(current.sample_weight) : null
  form.package_id = current ? current.package_id : null
  origin.sampledAt = form.sampled_at
  origin.sampleWeight = current ? normalizeWeight(current.sample_weight) : null
  origin.packageId = current ? current.package_id : null
  origin.operatorEmployeeId = current?.operator_employee_id ?? null
  origin.operatorName = current?.operator_name || ''
  if (current?.operator_employee_id && isResponsibleEmployeeOnDate(current.operator_employee_id)) {
    setOperator(employeeOperatorValue(current.operator_employee_id), true)
  } else if (current?.operator_name && current.operator_name !== current.recorder_name) {
    setOperator(current.operator_name, true)
  } else {
    resetOperatorDefault()
  }
  regenerate()
  formRef.value?.clearValidate()
}

function handleOperatorChange() {
  serverError.value = ''
}

async function submit() {
  if (saving.value || !props.inbound || !sample.value) return
  serverError.value = ''
  const valid = await formRef.value?.validate().catch(() => false)
  if (!valid) return
  if (!hasChanges.value) {
    ElMessage.warning('未修改任何字段，无需提交')
    return
  }
  const inbound = props.inbound
  const current = sample.value
  try {
    await ElMessageBox.confirm(
      `确认更正入库单 ${inbound.order_no}（批号 ${inbound.lot_number}）的取样记录？提交后将按新值重放该原料全部流水，后续领用/退料可能自动重排，旧版本保留用于审计。`,
      '确认更正取样记录',
      { confirmButtonText: '确认更正', cancelButtonText: '返回检查', type: 'warning' },
    )
  } catch {
    return
  }
  saving.value = true
  try {
    await updateSample(current.id, { request_id: requestId.value, reason: form.reason.trim(), ...changes.value })
    ElMessage.success('取样记录已更正')
    visible.value = false
    emit('saved')
    regenerate()
  } catch (error) {
    serverError.value = getErrorMessage(error, '取样记录更正失败')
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

onMounted(() => {
  void loadOperators()
})
</script>

<template>
  <el-dialog
    v-model="visible"
    width="680px"
    :title="`编辑取样记录 · ${inbound?.order_no || ''}`"
    :close-on-click-modal="false"
    :before-close="beforeClose"
  >
    <el-alert v-if="serverError" class="dialog-error" type="error" :title="serverError" show-icon :closable="false" />
    <template v-if="inbound && sample">
      <el-alert
        class="dialog-error"
        type="warning"
        title="只提交本次修改的字段；保存后将按新值重放该原料全部流水，后续领用/退料可能自动重排，旧版本保留用于审计。"
        show-icon
        :closable="false"
      />
      <p class="edit-target">
        <span class="numeric">{{ inbound.order_no }}</span>
        · {{ inbound.material.code }} / {{ inbound.material.name }}
        · 批号 {{ inbound.lot_number }}
      </p>
      <el-form ref="formRef" :model="form" :rules="rules" label-position="top" @submit.prevent="submit">
        <div class="form-grid">
          <el-form-item label="取样业务时间" prop="sampled_at" class="form-grid__full">
            <el-date-picker
              v-model="form.sampled_at"
              class="full-width-control"
              type="datetime"
              :value-format="DATETIME_VALUE_FORMAT"
              :disabled-date="disableFutureDate"
              :clearable="false"
              placeholder="不得早于入库时间或晚于当前时间"
              :disabled="saving"
            />
          </el-form-item>
          <el-form-item label="取样包装" prop="package_id">
            <el-select v-model="form.package_id" class="full-width-control" placeholder="选择取样包装" :disabled="saving">
              <el-option
                v-for="item in inbound.packages"
                :key="item.id"
                :value="item.id"
                :label="`第 ${item.package_no} 包（初始 ${formatWeight(item.initial_weight, unit)} ${unit} / 当前 ${formatWeight(item.current_weight, unit)} ${unit}）`"
              />
            </el-select>
          </el-form-item>
          <el-form-item :label="`取样量（${unit}）`" prop="sample_weight">
            <el-input-number
              v-model="form.sample_weight"
              class="full-width-control"
              :min="quantityMin(unit)"
              :max="quantityMax(unit)"
              :precision="quantityPrecision(unit)"
              :controls="false"
              :disabled="saving"
            />
          </el-form-item>
          <el-form-item label="取样操作人" class="form-grid__full">
            <OperatorSelect
              v-model="operatorValue"
              :employees="operatorEmployees"
              :admin-name="operatorAdminName"
              :loading="operatorLoading"
              :disabled="saving"
              @change="handleOperatorChange"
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
    <el-alert v-else-if="!sample" class="dialog-error" type="warning" title="该入库单暂无取样记录，无法编辑" show-icon :closable="false" />
    <template #footer>
      <el-button :disabled="saving" @click="visible = false">取消</el-button>
      <el-button
        type="primary"
        :loading="saving"
        :disabled="saving || !inbound || !sample || !hasChanges"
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
}
</style>
