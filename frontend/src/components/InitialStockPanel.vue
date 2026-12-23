<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import dayjs from 'dayjs'
import { ElMessage, ElMessageBox } from 'element-plus'
import type { FormInstance, FormRules } from 'element-plus'
import { Plus, Delete } from '@element-plus/icons-vue'
import { createInitialStock } from '../api/operations'
import { fetchMaterials, fetchSuppliers } from '../api/resources'
import OperatorSelect from './OperatorSelect.vue'
import SupplierAutocomplete from './SupplierAutocomplete.vue'
import { useOperationOperator } from '../composables/useOperationOperator'
import { usePayloadRequestId } from '../composables/usePayloadRequestId'
import type { InboundDetail, InitialStockCreate, Material, Supplier, SupplierCategory } from '../types/api'
import { getErrorMessage } from '../utils/errors'
import { currentDateTimeValue, DATETIME_VALUE_FORMAT, disableFutureDate, formatWeight, normalizeWeight, quantityMax, quantityMin, quantityPrecision, sumWeights } from '../utils/format'
import { materialUnit } from '../utils/materials'
import InboundDetailContent from './InboundDetailContent.vue'

const materials = ref<Material[]>([])
const suppliers = ref<Supplier[]>([])
const materialsError = ref('')
const formRef = ref<FormInstance>()
const saving = ref(false)
const submitError = ref('')
const result = ref<InboundDetail | null>(null)
const form = reactive({
  material_id: null as number | null,
  lot_number: '',
  package_weight: null as number | null,
  supplier: '',
  production_date: null as string | null,
  expiry_date: '',
  received_at: currentDateTimeValue(),
  remark: '',
  packages: [{ weight: null as number | null, opened: false }],
})
const activeMaterials = computed(() => materials.value.filter((item) => item.is_active))
const selectedMaterial = computed(() => activeMaterials.value.find((item) => item.id === form.material_id) || null)
const supplierCategory = computed<SupplierCategory | null>(() =>
  selectedMaterial.value?.material_category || null,
)
const selectedUnit = computed(() => materialUnit(selectedMaterial.value))
const isPackaging = computed(() => selectedMaterial.value?.material_category === 'PACKAGING')
const totalLabel = computed(() => (isPackaging.value ? '期初总数量预览' : '期初总重量预览'))
const totalWeight = computed(() => sumWeights(form.packages.map((item) => item.weight)))
const {
  value: operatorValue,
  employees: operatorEmployees,
  loading: operatorLoading,
  adminName: operatorAdminName,
  load: loadOperators,
  resetToDefault: resetOperatorDefault,
  payload: operatorPayload,
} = useOperationOperator('INITIAL_STOCK', () => (form.received_at ? dayjs(form.received_at).format('YYYY-MM-DD') : ''))
const { requestId, regenerate } = usePayloadRequestId(() => ({
  material_id: form.material_id,
  lot_number: form.lot_number.trim(),
  package_weight: normalizeWeight(form.package_weight),
  supplier: form.supplier.trim(),
  production_date: form.production_date || null,
  expiry_date: form.expiry_date,
  received_at: form.received_at || null,
  remark: form.remark.trim() || null,
  packages: form.packages.map((item) => ({ weight: normalizeWeight(item.weight), opened: item.opened })),
  ...operatorPayload(),
}))

function validateDateOrder(_rule: unknown, _value: unknown, callback: (error?: Error) => void) {
  if (form.production_date && form.expiry_date && form.expiry_date < form.production_date) callback(new Error('有效期不能早于生产日期'))
  else callback()
}
const rules: FormRules = {
  material_id: [{ required: true, message: '请选择启用原料', trigger: 'change' }],
  lot_number: [{ required: true, message: '请输入期初批号', trigger: 'blur' }, { max: 100, message: '批号不能超过100字', trigger: 'blur' }],
  package_weight: [{ required: true, message: '请输入批次规格', trigger: 'blur' }],
  supplier: [{ required: true, message: '请输入供应商', trigger: 'blur' }, { max: 128, message: '供应商不能超过128字', trigger: 'blur' }],
  production_date: [{ validator: validateDateOrder, trigger: 'change' }],
  expiry_date: [{ required: true, message: '请选择有效期', trigger: 'change' }, { validator: validateDateOrder, trigger: 'change' }],
  remark: [{ max: 500, message: '备注不能超过500字', trigger: 'blur' }],
}

async function loadMaterials() {
  materialsError.value = ''
  try { materials.value = await fetchMaterials({ is_active: true, limit: 200 }) }
  catch (reason) { materialsError.value = getErrorMessage(reason, '启用原料加载失败') }
}
async function loadSuppliers() {
  try { suppliers.value = await fetchSuppliers({ limit: 200 }) }
  catch { /* 供应商选项失败时仍可手动输入 */ }
}
function handleMaterialChange(id: number) {
  const material = activeMaterials.value.find((item) => item.id === id)
  if (!material) return
  form.package_weight = null
  form.supplier = material.supplier || ''
}
function addPackage() { if (form.packages.length < 10000) form.packages.push({ weight: null, opened: false }) }
function removePackage(index: number) { if (form.packages.length > 1) form.packages.splice(index, 1) }
function resetForm() {
  Object.assign(form, { material_id: null, lot_number: '', package_weight: null, supplier: '', production_date: null, expiry_date: '', received_at: currentDateTimeValue(), remark: '' })
  form.packages = [{ weight: null, opened: false }]
  result.value = null; submitError.value = ''; resetOperatorDefault(); regenerate(); formRef.value?.clearValidate()
}
function handleOperatorChange() {
  submitError.value = ''
}
function buildPayload(): InitialStockCreate {
  return {
    request_id: requestId.value,
    material_id: form.material_id as number,
    lot_number: form.lot_number.trim(),
    package_weight: normalizeWeight(form.package_weight) as string,
    supplier: form.supplier.trim(),
    production_date: form.production_date || null,
    expiry_date: form.expiry_date,
    received_at: form.received_at || null,
    remark: form.remark.trim() || null,
    packages: form.packages.map((item) => ({ weight: normalizeWeight(item.weight) as string, opened: item.opened })),
    ...operatorPayload(),
  }
}

async function submit() {
  if (saving.value || totalWeight.value === null) return
  submitError.value = ''
  const valid = await formRef.value?.validate().catch(() => false)
  if (!valid) return
  if (form.packages.some((item) => item.weight === null || item.weight <= 0)) { submitError.value = '每个包装都必须录入大于0的期初余量'; return }
  if (isPackaging.value && (form.package_weight === null || !Number.isInteger(form.package_weight))) { submitError.value = '包材包装规格必须为整数'; return }
  if (isPackaging.value && form.packages.some((item) => item.weight !== null && !Number.isInteger(item.weight))) { submitError.value = '包材期初余量必须为整数'; return }
  try {
    await ElMessageBox.confirm(
      `确认初始化${isPackaging.value ? '包材' : '原料'} ${selectedMaterial.value?.code} 的批次 ${form.lot_number}，共 ${form.packages.length} 个包装，合计 ${formatWeight(totalWeight.value, selectedUnit.value)} ${selectedUnit.value}？此操作只用于上线初始化，不会再次扣除取样量，最终数量由后端计算。`,
      '确认期初库存初始化',
      { confirmButtonText: '确认初始化', cancelButtonText: '返回检查', type: 'warning' },
    )
  } catch { return }
  saving.value = true
  try {
    result.value = await createInitialStock(buildPayload())
    ElMessage.success('期初库存初始化成功，以下为后端真实结果')
    regenerate()
  } catch (reason) { submitError.value = `${getErrorMessage(reason, '期初库存初始化失败')}。相同内容重试保留请求标识，任何字段变化都会自动更换。` }
  finally { saving.value = false }
}

onMounted(() => {
  void loadMaterials()
  void loadSuppliers()
  void loadOperators()
})
</script>

<template>
  <section class="initial-panel">
    <div class="panel-heading"><div><h2>上线期初库存初始化</h2><p>一个原料批次、逐包装录入真实余量；不会进入待取样流程，也不会再次扣除取样量。</p></div><el-button @click="resetForm">重新填写</el-button></div>
    <el-alert type="warning" title="仅用于系统上线初始化，不替代日常入库。批次规格用于追溯，每个包装的实际期初余量可不同；请核对后再过账。" show-icon :closable="false" />
    <el-alert v-if="materialsError" type="error" :title="materialsError" show-icon :closable="false"><el-button text @click="loadMaterials">重新加载原料</el-button></el-alert>

    <el-form ref="formRef" :model="form" :rules="rules" label-position="top" @submit.prevent="submit">
      <div class="form-grid">
        <el-form-item label="启用原料" prop="material_id" required><el-select v-model="form.material_id" class="full-control" filterable placeholder="选择初始化原料" :disabled="saving" @change="handleMaterialChange"><el-option v-for="item in activeMaterials" :key="item.id" :value="item.id" :label="`${item.code} / ${item.name}`" /></el-select></el-form-item>
        <el-form-item label="原料/包材批号" prop="lot_number" required><el-input v-model="form.lot_number" maxlength="100" placeholder="填写 COA 对应批号，同一原料下不可重复" :disabled="saving" /></el-form-item>
        <el-form-item :label="`包装规格（${selectedUnit}/包）`" prop="package_weight" required><el-input-number v-model="form.package_weight" class="full-control" :min="quantityMin(selectedUnit)" :max="quantityMax(selectedUnit)" :precision="quantityPrecision(selectedUnit)" :controls="false" :disabled="saving" /></el-form-item>
        <el-form-item label="供应商" prop="supplier" required><SupplierAutocomplete v-model="form.supplier" :suppliers="suppliers" :category="supplierCategory" :disabled="saving" placeholder="选择或直接输入供应商" /></el-form-item>
        <el-form-item label="生产日期（选填）" prop="production_date"><el-date-picker v-model="form.production_date" class="full-control" type="date" value-format="YYYY-MM-DD" :disabled="saving" /></el-form-item>
        <el-form-item label="有效期" prop="expiry_date" required><el-date-picker v-model="form.expiry_date" class="full-control" type="date" value-format="YYYY-MM-DD" placeholder="选择有效期" :disabled="saving" /></el-form-item>
        <el-form-item label="初始化时间" prop="received_at"><el-date-picker v-model="form.received_at" class="full-control" type="datetime" :value-format="DATETIME_VALUE_FORMAT" :disabled-date="disableFutureDate" :disabled="saving" /></el-form-item>
        <el-form-item label="期初初始化操作人"><OperatorSelect v-model="operatorValue" :employees="operatorEmployees" :admin-name="operatorAdminName" :loading="operatorLoading" :disabled="saving" @change="handleOperatorChange" /></el-form-item>
        <el-form-item label="备注（选填）" prop="remark" class="form-grid__full"><el-input v-model="form.remark" type="textarea" :rows="2" maxlength="500" show-word-limit placeholder="后端会自动添加“期初初始化”标识" :disabled="saving" /></el-form-item>
      </div>

      <section class="initial-packages">
        <div class="initial-packages__heading"><div><h3>包装期初余量</h3><p>至少一个包装，可增删；opened 表示上线盘点时是否已开封。</p></div><el-button type="primary" plain :icon="Plus" :disabled="saving || form.packages.length >= 10000" @click="addPackage">增加包装</el-button></div>
        <div class="initial-package-labels" aria-hidden="true"><span>包装</span><span>实际余量（{{ selectedUnit }}）</span><span>盘点状态</span><span>操作</span></div>
        <div v-for="(item, index) in form.packages" :key="index" class="initial-package-row">
          <label :for="`initial-weight-${index}`">第 {{ index + 1 }} 包</label>
          <el-input-number :id="`initial-weight-${index}`" v-model="item.weight" :min="quantityMin(selectedUnit)" :max="quantityMax(selectedUnit)" :precision="quantityPrecision(selectedUnit)" :controls="false" :placeholder="isPackaging ? '大于0的整数' : '大于0，三位小数'" :disabled="saving" :aria-label="`第${index + 1}包期初余量`" />
          <el-switch v-model="item.opened" inline-prompt active-text="已开封" inactive-text="未开封" :disabled="saving" :aria-label="`第${index + 1}包是否开封`" />
          <el-button text type="danger" :icon="Delete" :disabled="saving || form.packages.length === 1" :aria-label="`删除第${index + 1}包`" @click="removePackage(index)">删除</el-button>
        </div>
      </section>

      <section class="initial-total"><div><span>{{ totalLabel }}</span><small>{{ form.packages.length }} 个包装实际余量之和，最终以后端入账结果为准</small></div><strong class="numeric">{{ totalWeight === null ? '—' : formatWeight(totalWeight, selectedUnit) }} <small>{{ selectedUnit }}</small></strong></section>
      <p class="request-note">请求标识与全部批次字段、包装重量和开封状态绑定；网络失败且内容不变时可安全重试。</p>
      <el-alert v-if="submitError" type="error" :title="submitError" show-icon :closable="false" />
      <div class="initial-submit"><el-button type="primary" :loading="saving" :disabled="saving || totalWeight === null || !activeMaterials.length" @click="submit">{{ saving ? '正在初始化…' : '确认期初初始化' }}</el-button></div>
    </el-form>

    <section v-if="result" class="initial-result">
      <el-alert type="success" :title="`真实初始化单 ${result.order_no} 已生成，入库状态已完成，批次未再次扣除取样量`" show-icon :closable="false" />
      <InboundDetailContent :detail="result" />
    </section>
  </section>
</template>

<style scoped>
.initial-panel { display: flex; flex-direction: column; gap: 16px; }
.panel-heading { display: flex; align-items: flex-start; justify-content: space-between; gap: 16px; }
.panel-heading h2, .initial-packages__heading h3 { margin: 0; color: var(--text-strong); font-size: 17px; }
.panel-heading p, .initial-packages__heading p { margin: 4px 0 0; color: var(--text-muted); }
.full-control { width: 100%; }
.initial-packages { margin: 8px 0 16px; padding-top: 16px; border-top: 1px solid var(--border-color); }
.initial-packages__heading { display: flex; align-items: flex-start; justify-content: space-between; gap: 16px; margin-bottom: 12px; }
.initial-packages__heading h3 { font-size: 15px; }
.initial-package-labels, .initial-package-row { display: grid; grid-template-columns: 104px minmax(180px, 1fr) 160px 80px; align-items: center; gap: 12px; }
.initial-package-labels { padding: 4px 0; color: var(--text-muted); font-size: 11px; }
.initial-package-row { padding: 8px 0; border-bottom: 1px solid var(--border-color); }
.initial-package-row > label { color: var(--text-regular); font-weight: 600; }
.initial-total { display: flex; align-items: center; justify-content: space-between; gap: 16px; padding: 16px; border: 1px solid #abc6c0; border-left: 4px solid var(--color-primary); border-radius: 4px; background: var(--color-primary-soft); }
.initial-total span, .initial-total small { display: block; }
.initial-total span { color: var(--color-primary-dark); font-weight: 650; }
.initial-total small { margin-top: 4px; color: var(--text-muted); font-size: 11px; }
.initial-total > strong { color: var(--color-primary-dark); font-size: 28px; }
.initial-total > strong small { display: inline; margin-left: 4px; }
.request-note { margin: 8px 0 0; color: var(--text-muted); font-size: 11px; }
.initial-submit { display: flex; justify-content: flex-end; }
.initial-result { display: flex; flex-direction: column; gap: 16px; margin-top: 16px; padding-top: 24px; border-top: 2px solid var(--color-primary); }
@media (max-width: 640px) { .initial-package-labels { display: none; } .initial-package-row { grid-template-columns: 1fr auto; } .initial-package-row .el-input-number { grid-column: 1 / -1; grid-row: 2; width: 100%; } .initial-total { align-items: flex-start; flex-direction: column; } }
</style>
