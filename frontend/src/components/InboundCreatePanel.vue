<script setup lang="ts">
import { computed, nextTick, onMounted, reactive, ref, watch } from 'vue'
import dayjs from 'dayjs'
import { ElMessage, ElMessageBox } from 'element-plus'
import type { FormInstance, FormRules } from 'element-plus'
import { createInbound } from '../api/resources'
import { ISSUE_SCOPE_LABELS, useIssueScope } from '../composables/useIssueScope'
import { useOperationOperator } from '../composables/useOperationOperator'
import OperatorSelect from './OperatorSelect.vue'
import SupplierAutocomplete from './SupplierAutocomplete.vue'
import type { InboundCreate, Material, Supplier, SupplierCategory } from '../types/api'
import { getErrorMessage } from '../utils/errors'
import {
  currentDateTimeValue,
  DATETIME_VALUE_FORMAT,
  disableFutureDate,
  formatWeight,
  multiplyWeight,
  normalizeWeight,
  quantityMax,
  quantityMin,
  quantityPrecision,
} from '../utils/format'
import { createRequestId } from '../utils/request'
import { materialInScope, materialKindLabel, materialUnit } from '../utils/materials'

const props = defineProps<{
  materials: Material[]
  suppliers: Supplier[]
  materialsError?: string
  materialsLoading?: boolean
}>()
const emit = defineEmits<{
  saved: []
  'reload-materials': []
}>()

const { scope: materialScope } = useIssueScope()
const formRef = ref<FormInstance>()
const materialSelectRef = ref()
const saving = ref(false)
const serverError = ref('')
const requestId = ref(createRequestId())
const form = reactive({
  material_id: null as number | null,
  lot_number: '',
  supplier: '',
  production_date: null as string | null,
  expiry_date: '',
  received_at: currentDateTimeValue(),
  remark: '',
  package_weight: null as number | null,
  package_count: null as number | null,
})
const {
  value: operatorValue,
  employees: operatorEmployees,
  loading: operatorLoading,
  adminName: operatorAdminName,
  load: loadOperators,
  resetToDefault: resetOperatorDefault,
  payload: operatorPayload,
} = useOperationOperator('INBOUND', () => (form.received_at ? dayjs(form.received_at).format('YYYY-MM-DD') : ''))

const scopeLabel = computed(() => ISSUE_SCOPE_LABELS[materialScope.value])
const supplierCategory = computed<SupplierCategory>(() =>
  materialScope.value === 'RAW' ? 'RAW' : 'PACKAGING',
)
const activeMaterials = computed(() =>
  props.materials.filter((item) => item.is_active && materialInScope(item, materialScope.value)),
)
const selectedMaterial = computed(
  () => activeMaterials.value.find((item) => item.id === form.material_id) || null,
)
const selectedUnit = computed(() => {
  if (selectedMaterial.value) return materialUnit(selectedMaterial.value)
  return materialScope.value === 'RAW' ? 'kg' : 'pc'
})
const isPackaging = computed(() =>
  selectedMaterial.value ? selectedMaterial.value.material_category === 'PACKAGING' : materialScope.value !== 'RAW',
)
const totalLabel = computed(() => (isPackaging.value ? '入库总数量' : '入库总重量'))
const totalWeight = computed(() => {
  if (!selectedMaterial.value) return null
  return multiplyWeight(form.package_weight, form.package_count)
})
const totalFormula = computed(() => {
  if (!selectedMaterial.value) return '选择物料并录入数量后显示计算过程'
  return `${formatWeight(form.package_weight, selectedUnit.value)} ${selectedUnit.value}/包 × ${form.package_count ?? '—'} 包`
})

function validateDateOrder(_rule: unknown, _value: unknown, callback: (error?: Error) => void) {
  if (form.production_date && form.expiry_date && form.expiry_date < form.production_date) {
    callback(new Error('有效期不能早于生产日期'))
  } else {
    callback()
  }
}

const rules: FormRules = {
  material_id: [{ required: true, message: '请选择原料', trigger: 'change' }],
  lot_number: [
    { required: true, message: '请输入原料/包材批号', trigger: 'blur' },
    { max: 100, message: '原料/包材批号不能超过100个字符', trigger: 'blur' },
  ],
  supplier: [
    { required: true, message: '请输入本批次供应商', trigger: 'blur' },
    { max: 128, message: '供应商不能超过128个字符', trigger: 'blur' },
  ],
  production_date: [{ validator: validateDateOrder, trigger: 'change' }],
  expiry_date: [
    { required: true, message: '请选择有效期', trigger: 'change' },
    { validator: validateDateOrder, trigger: 'change' },
  ],
  package_weight: [
    {
      required: true,
      validator: (_rule, value: number | null, callback) => {
        if (value === null || value <= 0) callback(new Error(`请输入大于0的包装规格（${selectedUnit.value}/包）`))
        else if (isPackaging.value && !Number.isInteger(value)) callback(new Error('包材包装规格必须为整数'))
        else callback()
      },
      trigger: 'blur',
    },
  ],
  package_count: [
    {
      required: true,
      validator: (_rule, value: number | null, callback) => {
        if (!value || !Number.isInteger(value) || value <= 0) callback(new Error('请输入大于0的整数包装数量'))
        else callback()
      },
      trigger: 'blur',
    },
  ],
  remark: [{ max: 500, message: '备注不能超过500个字符', trigger: 'blur' }],
}

function resetForm() {
  if (saving.value) return
  requestId.value = createRequestId()
  form.material_id = null
  form.lot_number = ''
  form.supplier = ''
  form.production_date = null
  form.expiry_date = ''
  form.received_at = currentDateTimeValue()
  form.remark = ''
  form.package_weight = null
  form.package_count = null
  serverError.value = ''
  resetOperatorDefault()
  formRef.value?.clearValidate()
}

function handleOperatorChange() {
  serverError.value = ''
  if (!saving.value) requestId.value = createRequestId()
}

function handleMaterialChange(materialId: number) {
  const material = activeMaterials.value.find((item) => item.id === materialId)
  if (!material) return
  form.supplier = material.supplier || ''
  form.package_weight = null
  form.package_count = null
  formRef.value?.clearValidate(['package_weight', 'package_count'])
}

function buildPayload(): InboundCreate {
  return {
    request_id: requestId.value,
    material_id: form.material_id as number,
    lot_number: form.lot_number.trim(),
    supplier: form.supplier.trim(),
    production_date: form.production_date || null,
    expiry_date: form.expiry_date,
    received_at: form.received_at || null,
    remark: form.remark.trim() || null,
    package_weight: normalizeWeight(form.package_weight),
    package_count: form.package_count,
    ...operatorPayload(),
  }
}

async function submit() {
  if (saving.value) return
  serverError.value = ''
  const valid = await formRef.value?.validate().catch(() => false)
  if (!valid || !selectedMaterial.value || totalWeight.value === null) return

  try {
    await ElMessageBox.confirm(
      `${isPackaging.value ? '包材' : '原料'}：${selectedMaterial.value.code} / ${selectedMaterial.value.name}；原料/包材批号：${form.lot_number.trim()}；包装：${formatWeight(form.package_weight, selectedUnit.value)} ${selectedUnit.value}/包 × ${form.package_count} 包；${totalLabel.value}：${formatWeight(totalWeight.value, selectedUnit.value)} ${selectedUnit.value}。确认后将生成待取样批次。`,
      '确认入库过账',
      { confirmButtonText: '确认过账', cancelButtonText: '返回检查', type: 'warning' },
    )
  } catch {
    return
  }

  saving.value = true
  try {
    await createInbound(buildPayload())
    ElMessage.success('入库成功，批次已进入待取样状态')
    emit('saved')
    requestId.value = createRequestId()
    form.material_id = null
    form.lot_number = ''
    form.supplier = ''
    form.production_date = null
    form.expiry_date = ''
    form.received_at = currentDateTimeValue()
    form.remark = ''
    form.package_weight = null
    form.package_count = null
    resetOperatorDefault()
    formRef.value?.clearValidate()
  } catch (error) {
    serverError.value = `${getErrorMessage(error, '入库失败')}。本次请求标识已保留，可直接核对后重试。`
  } finally {
    saving.value = false
  }
}

async function focus() {
  await nextTick()
  materialSelectRef.value?.focus?.()
}

watch(materialScope, () => {
  if (saving.value) return
  resetForm()
})

onMounted(() => {
  void loadOperators()
})

defineExpose({ focus })
</script>

<template>
  <section class="workspace-panel workspace-panel--fill" aria-label="新建入库">
    <div class="workspace-panel__header">
      <div>
        <h2>新建入库</h2>
        <span class="workspace-panel__sub">一次入库对应一种原料和一个批次</span>
      </div>
      <el-button text :disabled="saving" @click="resetForm">清空</el-button>
    </div>

    <div class="workspace-panel__body">
      <el-alert
        v-if="materialsError"
        class="result-alert"
        type="warning"
        title="物料选项加载失败"
        show-icon
        :closable="false"
      >
        <p class="panel-hint">{{ materialsError }}</p>
        <el-button text type="primary" size="small" @click="emit('reload-materials')">重新加载物料</el-button>
      </el-alert>
      <div v-else-if="materialsLoading" class="panel-loading">正在加载物料选项…</div>
      <el-alert
        v-else-if="!activeMaterials.length"
        class="result-alert"
        type="warning"
        :title="`当前类型（${scopeLabel}）暂无启用物料，请先在原料资料中创建或启用对应物料`"
        show-icon
        :closable="false"
      />

      <el-form
        ref="formRef"
        class="compact-form"
        :model="form"
        :rules="rules"
        label-position="top"
        @submit.prevent="submit"
      >
        <el-form-item :label="`${scopeLabel}名称`" prop="material_id" required>
          <el-select
            ref="materialSelectRef"
            v-model="form.material_id"
            class="full-width"
            filterable
            :placeholder="`仅显示启用${scopeLabel}`"
            :disabled="saving"
            @change="handleMaterialChange"
          >
            <el-option v-for="material in activeMaterials" :key="material.id" :value="material.id" :label="`${material.code} / ${material.name}（${materialKindLabel(material)}）`" />
          </el-select>
        </el-form-item>
        <el-form-item label="原料/包材批号" prop="lot_number" required>
          <el-input v-model="form.lot_number" maxlength="100" placeholder="填写 COA 对应批号" :disabled="saving" />
        </el-form-item>
        <el-form-item label="本批次供应商" prop="supplier" required>
          <SupplierAutocomplete v-model="form.supplier" :suppliers="props.suppliers" :category="supplierCategory" :disabled="saving" placeholder="选择或直接输入本批次供应商" />
        </el-form-item>
        <div class="compact-grid-2">
          <el-form-item label="生产日期（选填）" prop="production_date">
            <el-date-picker
              v-model="form.production_date"
              class="full-width"
              type="date"
              value-format="YYYY-MM-DD"
              placeholder="选择生产日期"
              :disabled="saving"
            />
          </el-form-item>
          <el-form-item label="有效期" prop="expiry_date" required>
            <el-date-picker
              v-model="form.expiry_date"
              class="full-width"
              type="date"
              value-format="YYYY-MM-DD"
              placeholder="选择有效期"
              :disabled="saving"
            />
          </el-form-item>
        </div>
        <el-form-item label="入库时间" prop="received_at">
          <el-date-picker
            v-model="form.received_at"
            class="full-width"
            type="datetime"
            :value-format="DATETIME_VALUE_FORMAT"
            :disabled-date="disableFutureDate"
            placeholder="选择实际入库时间"
            :disabled="saving"
          />
        </el-form-item>
        <el-form-item label="入库操作人">
          <OperatorSelect
            v-model="operatorValue"
            :employees="operatorEmployees"
            :admin-name="operatorAdminName"
            :loading="operatorLoading"
            :disabled="saving"
            @change="handleOperatorChange"
          />
        </el-form-item>
        <div class="compact-grid-2">
          <el-form-item :label="`包装规格（${selectedUnit}/包）`" prop="package_weight" required>
            <el-input-number
              v-model="form.package_weight"
              class="full-width"
              :min="quantityMin(selectedUnit)"
              :max="quantityMax(selectedUnit)"
              :precision="quantityPrecision(selectedUnit)"
              :controls="false"
              :placeholder="isPackaging ? '每包数量（pc）' : '实际单包重量'"
              :disabled="saving"
            />
          </el-form-item>
          <el-form-item label="包装数量（包）" prop="package_count" required>
            <el-input-number
              v-model="form.package_count"
              class="full-width"
              :min="1"
              :max="100000"
              :precision="0"
              :controls="false"
              placeholder="整数包数"
              :disabled="saving"
            />
          </el-form-item>
        </div>
        <el-form-item label="备注（选填）" prop="remark">
          <el-input v-model="form.remark" type="textarea" :rows="1" maxlength="500" resize="none" :disabled="saving" />
        </el-form-item>
        <p class="panel-hint">
          按包装规格 × 包装数量登记，{{ totalLabel }} = 规格 × 数量（原料 kg、包材 pc）；提交失败重试保留请求标识。
        </p>
      </el-form>
    </div>

    <div class="workspace-panel__footer">
      <el-alert v-if="serverError" class="result-alert" type="error" :title="serverError" show-icon :closable="false" />
      <div class="panel-total">
        <span>{{ totalLabel }}<small>{{ totalFormula }}</small></span>
        <strong class="numeric">{{ totalWeight === null ? '—' : formatWeight(totalWeight, selectedUnit) }} <small>{{ selectedUnit }}</small></strong>
      </div>
      <el-button
        type="primary"
        class="full-width"
        :loading="saving"
        :disabled="saving || !activeMaterials.length"
        @click="submit"
      >
        {{ saving ? '正在过账…' : '确认入库' }}
      </el-button>
    </div>
  </section>
</template>

<style scoped>
.panel-loading {
  margin-bottom: 8px;
  color: var(--text-muted);
  font-size: 12px;
}

.compact-grid-2 {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 0 8px;
}
</style>
