<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from 'vue'
import dayjs from 'dayjs'
import { ElMessage, ElMessageBox } from 'element-plus'
import type { FormInstance, FormRules } from 'element-plus'
import { updateInbound } from '../api/resources'
import { employeeOperatorValue, useOperationOperator } from '../composables/useOperationOperator'
import { usePayloadRequestId } from '../composables/usePayloadRequestId'
import OperatorSelect from './OperatorSelect.vue'
import SupplierAutocomplete from './SupplierAutocomplete.vue'
import type { InboundListItem, InboundUpdate, Supplier, SupplierCategory } from '../types/api'
import { getErrorMessage } from '../utils/errors'
import { DATETIME_VALUE_FORMAT, disableFutureDate, formatDateTime, formatWeight, normalizeWeight, quantityMax, quantityMin, quantityPrecision, toDateTimeValue } from '../utils/format'
import { DEFAULT_CORRECTION_REASON } from '../utils/labels'
import { materialUnit } from '../utils/materials'

const props = defineProps<{ modelValue: boolean; inbound: InboundListItem | null; suppliers?: Supplier[] }>()
const emit = defineEmits<{ 'update:modelValue': [value: boolean]; saved: [] }>()

type InboundChanges = Omit<InboundUpdate, 'request_id' | 'reason'>

const formRef = ref<FormInstance>()
const saving = ref(false)
const serverError = ref('')
const form = reactive({
  lot_number: '',
  supplier: '',
  production_date: null as string | null,
  expiry_date: '',
  received_at: '',
  package_weight: null as number | null,
  package_count: null as number | null,
  reason: DEFAULT_CORRECTION_REASON,
})
const origin = reactive({
  lotNumber: '',
  supplier: '',
  productionDate: null as string | null,
  expiryDate: '',
  receivedAt: '',
  packageWeight: null as string | null,
  packageCount: null as number | null,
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
} = useOperationOperator('INBOUND', () => (form.received_at ? dayjs(form.received_at).format('YYYY-MM-DD') : ''))

const visible = computed({
  get: () => props.modelValue,
  set: (value: boolean) => emit('update:modelValue', value),
})
const isInitialInbound = computed(() => Boolean(props.inbound?.order_no.startsWith('INI')))
const materialCategoryUnit = computed(() => materialUnit(props.inbound?.material))
const isPackagingMaterial = computed(() => props.inbound?.material.material_category === 'PACKAGING')
const supplierCategory = computed<SupplierCategory>(() =>
  props.inbound?.material.material_category === 'PACKAGING' ? 'PACKAGING' : 'RAW',
)

function validateDateOrder(_rule: unknown, _value: unknown, callback: (error?: Error) => void) {
  if (form.production_date && form.expiry_date && form.expiry_date < form.production_date) {
    callback(new Error('有效期不能早于生产日期'))
  } else {
    callback()
  }
}

const rules: FormRules = {
  lot_number: [
    { required: true, message: '请输入原料/包材批号', trigger: 'blur' },
    { max: 100, message: '原料/包材批号不能超过100个字符', trigger: 'blur' },
  ],
  supplier: [
    { required: true, message: '请输入供应商', trigger: 'blur' },
    { max: 128, message: '供应商不能超过128个字符', trigger: 'blur' },
  ],
  production_date: [{ validator: validateDateOrder, trigger: 'change' }],
  expiry_date: [
    { required: true, message: '请选择有效期', trigger: 'change' },
    { validator: validateDateOrder, trigger: 'change' },
  ],
  received_at: [{ required: true, message: '请选择入库时间', trigger: 'change' }],
  package_weight: [
    {
      required: true,
      validator: (_rule, value: number | null, callback) => {
        if (value === null || value <= 0) callback(new Error(`请输入大于0的包装规格（${materialCategoryUnit.value}/包）`))
        else if (isPackagingMaterial.value && !Number.isInteger(value)) callback(new Error('包材包装规格必须为整数'))
        else callback()
      },
      trigger: 'blur',
    },
  ],
  package_count: [
    {
      required: true,
      validator: (_rule, value: number | null, callback) => {
        if (!value || !Number.isInteger(value) || value <= 0) {
          callback(new Error('请输入大于0的整数包装数量'))
        } else callback()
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

const changes = computed<InboundChanges>(() => {
  if (!props.inbound) return {}
  const result: InboundChanges = {}
  const lotNumber = form.lot_number.trim()
  if (lotNumber && lotNumber !== origin.lotNumber) result.lot_number = lotNumber
  const supplier = form.supplier.trim()
  if (supplier && supplier !== origin.supplier) result.supplier = supplier
  const productionDate = form.production_date || null
  if (productionDate !== origin.productionDate) result.production_date = productionDate
  if (form.expiry_date && form.expiry_date !== origin.expiryDate) result.expiry_date = form.expiry_date
  if (form.received_at && form.received_at !== origin.receivedAt) result.received_at = form.received_at
  const weight = normalizeWeight(form.package_weight)
  if (weight !== null && weight !== origin.packageWeight) result.package_weight = weight
  if (form.package_count !== null && form.package_count !== origin.packageCount) {
    result.package_count = form.package_count
  }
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

function resetForm() {
  const inbound = props.inbound
  serverError.value = ''
  form.reason = DEFAULT_CORRECTION_REASON
  form.lot_number = inbound?.lot_number || ''
  form.supplier = inbound?.supplier || ''
  form.production_date = inbound?.production_date || null
  form.expiry_date = inbound?.expiry_date || ''
  form.received_at = inbound ? toDateTimeValue(inbound.received_at) : ''
  form.package_weight = inbound ? Number(inbound.package_weight) : null
  form.package_count = inbound ? inbound.package_count : null
  origin.lotNumber = form.lot_number.trim()
  origin.supplier = form.supplier.trim()
  origin.productionDate = form.production_date
  origin.expiryDate = form.expiry_date
  origin.receivedAt = form.received_at
  origin.packageWeight = inbound ? normalizeWeight(inbound.package_weight) : null
  origin.packageCount = inbound ? inbound.package_count : null
  origin.operatorEmployeeId = inbound?.operator_employee_id ?? null
  origin.operatorName = inbound?.operator_name || ''
  if (inbound?.operator_employee_id && isResponsibleEmployeeOnDate(inbound.operator_employee_id)) {
    setOperator(employeeOperatorValue(inbound.operator_employee_id), true)
  } else if (inbound?.operator_name && inbound.operator_name !== inbound.recorder_name) {
    setOperator(inbound.operator_name, true)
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
  if (saving.value || !props.inbound) return
  serverError.value = ''
  const valid = await formRef.value?.validate().catch(() => false)
  if (!valid) return
  if (!hasChanges.value) {
    ElMessage.warning('未修改任何字段，无需提交')
    return
  }
  const inbound = props.inbound
  try {
    await ElMessageBox.confirm(
      `确认更正入库单 ${inbound.order_no}（${inbound.material.code} / ${inbound.material.name}，批号 ${form.lot_number.trim()}，供应商 ${form.supplier.trim()}，生产日期/有效期 ${form.production_date || '—'} / ${form.expiry_date}，入库时间 ${formatDateTime(form.received_at)}，包装 ${formatWeight(form.package_weight, materialCategoryUnit.value)} ${materialCategoryUnit.value}/包 × ${form.package_count ?? '—'} 包）？提交后将按新值重放该物料全部流水，相关取样、领用、退料将自动重排，旧版本保留用于审计。`,
      '确认更正入库单',
      { confirmButtonText: '确认更正', cancelButtonText: '返回检查', type: 'warning' },
    )
  } catch {
    return
  }
  saving.value = true
  try {
    await updateInbound(inbound.id, { request_id: requestId.value, reason: form.reason.trim(), ...changes.value })
    ElMessage.success('入库单已更正，相关取样、领用和退料已按新信息重算')
    visible.value = false
    emit('saved')
    regenerate()
  } catch (error) {
    serverError.value = getErrorMessage(error, '入库单更正失败')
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
    width="720px"
    :title="`编辑入库单 · ${inbound?.order_no || ''}`"
    :close-on-click-modal="false"
    :before-close="beforeClose"
  >
    <el-alert v-if="serverError" class="dialog-error" type="error" :title="serverError" show-icon :closable="false" />
    <el-alert
      v-if="isInitialInbound"
      class="dialog-error"
      type="warning"
      title="期初库存单（INI 开头）不支持编辑"
      show-icon
      :closable="false"
    />
    <template v-if="inbound">
      <el-alert
        class="dialog-error"
        type="warning"
        title="只提交本次修改的字段；可更正批号、供应商、生产日期、有效期、入库时间及包装规格/数量，保存后将按新值重放该原料全部流水，相关取样、领用、退料将自动重算，旧版本保留用于审计。"
        show-icon
        :closable="false"
      />
      <p class="edit-target">
        <span class="numeric">{{ inbound.order_no }}</span>
        · {{ inbound.material.code }} / {{ inbound.material.name }}
        · 当前批号 {{ inbound.lot_number }}
      </p>
      <el-form ref="formRef" :model="form" :rules="rules" label-position="top" @submit.prevent="submit">
        <div class="form-grid">
          <el-form-item label="原料/包材批号" prop="lot_number" required>
            <el-input v-model="form.lot_number" maxlength="100" placeholder="填写 COA 对应批号" :disabled="saving" />
          </el-form-item>
          <el-form-item label="供应商" prop="supplier" required>
            <SupplierAutocomplete v-model="form.supplier" :suppliers="props.suppliers || []" :category="supplierCategory" :disabled="saving" placeholder="选择或直接输入供应商" />
          </el-form-item>
          <el-form-item label="入库时间" prop="received_at" required>
            <el-date-picker
              v-model="form.received_at"
              class="full-width-control"
              type="datetime"
              :value-format="DATETIME_VALUE_FORMAT"
              :disabled-date="disableFutureDate"
              :clearable="false"
              placeholder="不得晚于当前时间"
              :disabled="saving"
            />
          </el-form-item>
          <el-form-item label="生产日期（选填）" prop="production_date">
            <el-date-picker
              v-model="form.production_date"
              class="full-width-control"
              type="date"
              value-format="YYYY-MM-DD"
              placeholder="选择生产日期"
              :disabled="saving"
            />
          </el-form-item>
          <el-form-item label="有效期" prop="expiry_date" required>
            <el-date-picker
              v-model="form.expiry_date"
              class="full-width-control"
              type="date"
              value-format="YYYY-MM-DD"
              :clearable="false"
              placeholder="选择有效期"
              :disabled="saving"
            />
          </el-form-item>
          <el-form-item :label="`包装规格（${materialCategoryUnit}/包）`" prop="package_weight">
            <el-input-number
              v-model="form.package_weight"
              class="full-width-control"
              :min="quantityMin(materialCategoryUnit)"
              :max="quantityMax(materialCategoryUnit)"
              :precision="quantityPrecision(materialCategoryUnit)"
              :controls="false"
              :placeholder="isPackagingMaterial ? '每包数量（pc）' : '实际单包重量'"
              :disabled="saving"
            />
          </el-form-item>
          <el-form-item label="包装数量（包）" prop="package_count">
            <el-input-number
              v-model="form.package_count"
              class="full-width-control"
              :min="1"
              :max="100000"
              :precision="0"
              :controls="false"
              :disabled="saving"
            />
          </el-form-item>
          <el-form-item label="入库操作人" class="form-grid__full">
            <OperatorSelect
              v-model="operatorValue"
              :employees="operatorEmployees"
              :admin-name="operatorAdminName"
              :loading="operatorLoading"
              :disabled="saving"
              @change="handleOperatorChange"
            />
          </el-form-item>
          <p class="form-help form-grid__full">
            表单只提交发生变化的字段；批号、供应商、日期、数量或操作人修改后，后端会重放该物料流水并联动更新取样、领用和退料记录。操作人默认按入库业务日期对应的负责员工带出。
          </p>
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
        :disabled="saving || !inbound || isInitialInbound || !hasChanges"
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
