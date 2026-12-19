<script setup lang="ts">
import { computed, reactive, ref, watch } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import type { FormInstance, FormRules } from 'element-plus'
import { createInbound } from '../api/resources'
import type { InboundCreate, Material } from '../types/api'
import { getErrorMessage } from '../utils/errors'
import {
  currentDateTimeValue,
  DATETIME_VALUE_FORMAT,
  disableFutureDate,
  formatWeight,
  multiplyWeight,
  normalizeWeight,
} from '../utils/format'
import { materialTypeLabel } from '../utils/labels'
import { createRequestId } from '../utils/request'

const props = defineProps<{
  modelValue: boolean
  materials: Material[]
  materialsError?: string
}>()
const emit = defineEmits<{
  'update:modelValue': [value: boolean]
  saved: []
  'reload-materials': []
}>()

const formRef = ref<FormInstance>()
const saving = ref(false)
const serverError = ref('')
const requestId = ref('')
const form = reactive({
  material_id: null as number | null,
  lot_number: '',
  supplier: '',
  supplier_batch_number: '',
  production_date: null as string | null,
  expiry_date: '',
  received_at: '',
  remark: '',
  package_weight: null as number | null,
  package_count: null as number | null,
  actual_weight: null as number | null,
})

const visible = computed({
  get: () => props.modelValue,
  set: (value: boolean) => emit('update:modelValue', value),
})
const activeMaterials = computed(() => props.materials.filter((item) => item.is_active))
const selectedMaterial = computed(
  () => activeMaterials.value.find((item) => item.id === form.material_id) || null,
)
const isFullPackage = computed(() => selectedMaterial.value?.material_type === 'FULL_PACKAGE')
const totalWeight = computed(() => {
  if (!selectedMaterial.value) return null
  return isFullPackage.value
    ? multiplyWeight(form.package_weight, form.package_count)
    : normalizeWeight(form.actual_weight)
})
const totalFormula = computed(() => {
  if (!selectedMaterial.value) return '选择原料并录入重量后显示计算过程'
  if (isFullPackage.value) {
    return `${formatWeight(form.package_weight)} kg/包 × ${form.package_count ?? '—'} 包`
  }
  return '散包装总重量 = 实际来货重量'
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
    { required: true, message: '请输入内部批号', trigger: 'blur' },
    { max: 100, message: '内部批号不能超过100个字符', trigger: 'blur' },
  ],
  supplier: [
    { required: true, message: '请输入本批次供应商', trigger: 'blur' },
    { max: 128, message: '供应商不能超过128个字符', trigger: 'blur' },
  ],
  supplier_batch_number: [{ max: 100, message: '供应商批号不能超过100个字符', trigger: 'blur' }],
  production_date: [{ validator: validateDateOrder, trigger: 'change' }],
  expiry_date: [
    { required: true, message: '请选择有效期', trigger: 'change' },
    { validator: validateDateOrder, trigger: 'change' },
  ],
  package_weight: [
    {
      validator: (_rule, value: number | null, callback) => {
        if (isFullPackage.value && (value === null || value <= 0)) callback(new Error('请输入大于0的本批次包装规格'))
        else callback()
      },
      trigger: 'blur',
    },
  ],
  package_count: [
    {
      validator: (_rule, value: number | null, callback) => {
        if (isFullPackage.value && (!value || !Number.isInteger(value) || value <= 0)) callback(new Error('请输入大于0的整数包装数量'))
        else callback()
      },
      trigger: 'blur',
    },
  ],
  actual_weight: [
    {
      validator: (_rule, value: number | null, callback) => {
        if (selectedMaterial.value?.material_type === 'BULK' && (value === null || value <= 0)) callback(new Error('请输入大于0的实际来货重量'))
        else callback()
      },
      trigger: 'blur',
    },
  ],
  remark: [{ max: 500, message: '备注不能超过500个字符', trigger: 'blur' }],
}

function resetForm() {
  requestId.value = createRequestId()
  form.material_id = null
  form.lot_number = ''
  form.supplier = ''
  form.supplier_batch_number = ''
  form.production_date = null
  form.expiry_date = ''
  form.received_at = currentDateTimeValue()
  form.remark = ''
  form.package_weight = null
  form.package_count = null
  form.actual_weight = null
  serverError.value = ''
  formRef.value?.clearValidate()
}

function handleMaterialChange(materialId: number) {
  const material = activeMaterials.value.find((item) => item.id === materialId)
  if (!material) return
  form.supplier = material.supplier || ''
  form.package_weight = material.material_type === 'FULL_PACKAGE' && material.default_package_weight
    ? Number(material.default_package_weight)
    : null
  form.package_count = null
  form.actual_weight = null
  formRef.value?.clearValidate(['package_weight', 'package_count', 'actual_weight'])
}

function buildPayload(): InboundCreate {
  const fullPackage = isFullPackage.value
  return {
    request_id: requestId.value,
    material_id: form.material_id as number,
    lot_number: form.lot_number.trim(),
    supplier: form.supplier.trim(),
    supplier_batch_number: form.supplier_batch_number.trim() || null,
    production_date: form.production_date || null,
    expiry_date: form.expiry_date,
    received_at: form.received_at || null,
    remark: form.remark.trim() || null,
    package_weight: fullPackage ? normalizeWeight(form.package_weight) : null,
    package_count: fullPackage ? form.package_count : null,
    actual_weight: fullPackage ? null : normalizeWeight(form.actual_weight),
  }
}

async function submit() {
  if (saving.value) return
  serverError.value = ''
  const valid = await formRef.value?.validate().catch(() => false)
  if (!valid || !selectedMaterial.value || totalWeight.value === null) return

  try {
    await ElMessageBox.confirm(
      `原料：${selectedMaterial.value.code} / ${selectedMaterial.value.name}；批号：${form.lot_number.trim()}；入库总重量：${formatWeight(totalWeight.value)} kg。确认后将生成待取样批次。`,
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
    visible.value = false
    emit('saved')
  } catch (error) {
    serverError.value = `${getErrorMessage(error, '入库失败')}。本次请求标识已保留，可直接核对后重试。`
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
    title="新建入库单"
    width="800px"
    :close-on-click-modal="false"
    :before-close="beforeClose"
  >
    <el-alert
      v-if="serverError"
      class="dialog-error"
      type="error"
      :title="serverError"
      show-icon
      :closable="false"
    />
    <el-alert
      v-else-if="materialsError"
      class="dialog-error"
      type="warning"
      :title="`原料选项加载失败：${materialsError}`"
      show-icon
      :closable="false"
    >
      <el-button text type="primary" @click="emit('reload-materials')">重新加载原料</el-button>
    </el-alert>
    <el-alert
      v-else-if="!activeMaterials.length"
      class="dialog-error"
      type="warning"
      title="暂无启用的原料，请先在原料资料中创建或启用原料"
      show-icon
      :closable="false"
    />

    <el-form ref="formRef" :model="form" :rules="rules" label-position="top" @submit.prevent="submit">
      <div class="form-grid">
        <el-form-item label="原料" prop="material_id" required>
          <el-select
            v-model="form.material_id"
            class="full-width-control"
            filterable
            placeholder="仅显示启用原料"
            :disabled="saving"
            @change="handleMaterialChange"
          >
            <el-option v-for="material in activeMaterials" :key="material.id" :value="material.id" :label="`${material.code} / ${material.name}`">
              <span>{{ material.code }} / {{ material.name }}</span>
              <span class="option-type">{{ materialTypeLabel(material.material_type) }}</span>
            </el-option>
          </el-select>
        </el-form-item>
        <el-form-item label="内部批号" prop="lot_number" required>
          <el-input v-model="form.lot_number" maxlength="100" placeholder="同一原料下批号不可重复" :disabled="saving" />
        </el-form-item>

        <template v-if="selectedMaterial">
          <div class="material-defaults form-grid__full">
            <span>类型：{{ materialTypeLabel(selectedMaterial.material_type) }}</span>
            <span>默认规格说明：{{ selectedMaterial.specification || '未设置' }}</span>
            <span>默认供应商已带出，可按本批次实际情况修改</span>
          </div>
        </template>

        <el-form-item label="本批次供应商" prop="supplier" required>
          <el-input v-model="form.supplier" maxlength="128" placeholder="请输入实际来货供应商" :disabled="saving" />
        </el-form-item>
        <el-form-item label="供应商批号（选填）" prop="supplier_batch_number">
          <el-input v-model="form.supplier_batch_number" maxlength="100" :disabled="saving" />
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
            placeholder="选择有效期"
            :disabled="saving"
          />
        </el-form-item>
        <el-form-item label="入库时间" prop="received_at" class="form-grid__full">
          <el-date-picker
            v-model="form.received_at"
            class="full-width-control"
            type="datetime"
            :value-format="DATETIME_VALUE_FORMAT"
            :disabled-date="disableFutureDate"
            placeholder="选择实际入库时间"
            :disabled="saving"
          />
        </el-form-item>

        <template v-if="isFullPackage">
          <el-form-item label="本批次包装规格（kg/包）" prop="package_weight" required>
            <el-input-number
              v-model="form.package_weight"
              class="full-width-control"
              :min="0.001"
              :max="99999999999.999"
              :precision="3"
              :controls="false"
              placeholder="以本批次实际规格为准"
              :disabled="saving"
            />
          </el-form-item>
          <el-form-item label="包装数量（包）" prop="package_count" required>
            <el-input-number
              v-model="form.package_count"
              class="full-width-control"
              :min="1"
              :max="100000"
              :precision="0"
              :controls="false"
              placeholder="请输入整数"
              :disabled="saving"
            />
          </el-form-item>
          <p class="form-help form-grid__full">原料默认规格已自动带出时可修改；本单所有包装使用这里填写的批次规格。</p>
        </template>
        <template v-else-if="selectedMaterial?.material_type === 'BULK'">
          <el-form-item label="实际来货重量（kg）" prop="actual_weight" required class="form-grid__full">
            <el-input-number
              v-model="form.actual_weight"
              class="full-width-control"
              :min="0.001"
              :max="99999999999.999"
              :precision="3"
              :controls="false"
              placeholder="按实际称重或送货单录入"
              :disabled="saving"
            />
          </el-form-item>
        </template>

        <el-form-item label="备注（选填）" prop="remark" class="form-grid__full">
          <el-input v-model="form.remark" type="textarea" :rows="3" maxlength="500" show-word-limit :disabled="saving" />
        </el-form-item>
      </div>

      <section class="weight-preview" aria-live="polite">
        <div>
          <span>入库总重量预览</span>
          <small>{{ totalFormula }}</small>
        </div>
        <strong class="numeric">{{ totalWeight === null ? '—' : formatWeight(totalWeight) }} <small>kg</small></strong>
      </section>
      <p class="request-note">系统已生成本次过账请求标识；提交失败后的重试保持不变，成功或重新打开表单后才会更换。</p>
    </el-form>

    <template #footer>
      <el-button :disabled="saving" @click="visible = false">取消</el-button>
      <el-button
        type="primary"
        :loading="saving"
        :disabled="saving || !activeMaterials.length"
        @click="submit"
      >
        {{ saving ? '正在过账…' : '确认入库' }}
      </el-button>
    </template>
  </el-dialog>
</template>

<style scoped>
.full-width-control {
  width: 100%;
}

.option-type {
  float: right;
  color: var(--text-muted);
  font-size: 12px;
}

.material-defaults {
  display: flex;
  flex-wrap: wrap;
  gap: 4px 16px;
  margin: -4px 0 16px;
  padding: 8px 12px;
  border-left: 3px solid var(--border-strong);
  background: var(--surface-muted);
  color: var(--text-muted);
  font-size: 12px;
}

.weight-preview {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  padding: 16px;
  border: 1px solid #abc6c0;
  border-left: 4px solid var(--color-primary);
  border-radius: 4px;
  background: var(--color-primary-soft);
}

.weight-preview span,
.weight-preview small {
  display: block;
}

.weight-preview span {
  color: var(--color-primary-dark);
  font-weight: 650;
}

.weight-preview small {
  margin-top: 4px;
  color: var(--text-muted);
  font-size: 12px;
  font-weight: 400;
}

.weight-preview > strong {
  flex: 0 0 auto;
  color: var(--color-primary-dark);
  font-size: 28px;
}

.weight-preview > strong small {
  display: inline;
  margin-left: 4px;
}

.request-note {
  margin: 8px 0 0;
  color: var(--text-muted);
  font-size: 11px;
}

@media (max-width: 640px) {
  .weight-preview {
    align-items: flex-start;
    flex-direction: column;
  }
}
</style>
