<script setup lang="ts">
import { computed, reactive, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import type { FormInstance, FormRules } from 'element-plus'
import { createMaterial, updateMaterial } from '../api/resources'
import SupplierAutocomplete from './SupplierAutocomplete.vue'
import type { Material, MaterialCategory, MaterialCreate, PackagingKind, Supplier } from '../types/api'
import { getErrorMessage } from '../utils/errors'
import { materialUnit } from '../utils/materials'

function handleCategoryChange(category: MaterialCategory) {
  if (category === 'PACKAGING') form.unit = 'pc'
  else if (form.unit.trim().toLowerCase() === 'pc') form.unit = 'kg'
  formRef.value?.clearValidate(['packaging_kind'])
}

const props = withDefaults(defineProps<{ modelValue: boolean; material: Material | null; suppliers?: Supplier[] }>(), { suppliers: () => [] })
const emit = defineEmits<{ 'update:modelValue': [value: boolean]; saved: [] }>()

const formRef = ref<FormInstance>()
const saving = ref(false)
const serverError = ref('')
const form = reactive({
  code: '',
  name: '',
  material_category: 'RAW' as MaterialCategory,
  packaging_kind: '' as PackagingKind | '',
  supplier: '',
  unit: 'kg',
  is_active: true,
})

const visible = computed({
  get: () => props.modelValue,
  set: (value: boolean) => emit('update:modelValue', value),
})
const isEditing = computed(() => props.material !== null)

const rules: FormRules = {
  code: [
    { required: true, message: '请输入原料编码', trigger: 'blur' },
    { max: 64, message: '原料编码不能超过64个字符', trigger: 'blur' },
  ],
  name: [
    { required: true, message: '请输入原料名称', trigger: 'blur' },
    { max: 128, message: '原料名称不能超过128个字符', trigger: 'blur' },
  ],
  unit: [
    { required: true, message: '请输入计量单位', trigger: 'blur' },
    { max: 16, message: '计量单位不能超过16个字符', trigger: 'blur' },
  ],
  packaging_kind: [
    {
      validator: (_rule, value: string, callback) => {
        if (form.material_category === 'PACKAGING' && !value) callback(new Error('请选择内包材或外包材'))
        else callback()
      },
      trigger: 'change',
    },
  ],
}

function resetForm() {
  const material = props.material
  form.code = material?.code || ''
  form.name = material?.name || ''
  form.material_category = material?.material_category || 'RAW'
  form.packaging_kind = material?.material_category === 'PACKAGING' ? (material.packaging_kind || 'OUTER') : ''
  form.supplier = material?.supplier || ''
  form.unit = materialUnit(material)
  form.is_active = material?.is_active ?? true
  serverError.value = ''
  formRef.value?.clearValidate()
}

function buildPayload(): MaterialCreate {
  return {
    code: form.code.trim().toUpperCase(),
    name: form.name.trim(),
    material_category: form.material_category,
    packaging_kind: form.material_category === 'PACKAGING' ? (form.packaging_kind || null) : null,
    supplier: form.supplier.trim() || null,
    unit: form.unit.trim().toLowerCase(),
    is_active: form.is_active,
  }
}

async function submit() {
  if (saving.value) return
  serverError.value = ''
  const valid = await formRef.value?.validate().catch(() => false)
  if (!valid) return
  saving.value = true
  try {
    if (props.material) {
      await updateMaterial(props.material.id, buildPayload())
      ElMessage.success('原料资料已更新')
    } else {
      await createMaterial(buildPayload())
      ElMessage.success('原料已创建')
    }
    visible.value = false
    emit('saved')
  } catch (error) {
    serverError.value = getErrorMessage(error, '原料保存失败')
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
    :title="isEditing ? '编辑原料资料' : '新建原料'"
    width="680px"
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

    <el-form ref="formRef" :model="form" :rules="rules" label-position="top" @submit.prevent="submit">
      <div class="form-grid">
        <el-form-item label="原料编码" prop="code" required>
          <el-input v-model="form.code" maxlength="64" placeholder="例如 AES-165" :disabled="saving" />
        </el-form-item>
        <el-form-item label="原料名称" prop="name" required>
          <el-input v-model="form.name" maxlength="128" placeholder="请输入原料名称" :disabled="saving" />
        </el-form-item>
        <el-form-item label="计量单位" prop="unit" required>
          <el-input v-model="form.unit" maxlength="16" :placeholder="form.material_category === 'PACKAGING' ? 'pc' : 'kg'" :disabled="saving || form.material_category === 'PACKAGING'" />
        </el-form-item>
        <el-form-item label="物料类别" prop="material_category" required>
          <el-radio-group v-model="form.material_category" :disabled="saving" @change="handleCategoryChange">
            <el-radio-button value="RAW">原料</el-radio-button>
            <el-radio-button value="PACKAGING">包材</el-radio-button>
          </el-radio-group>
        </el-form-item>
        <el-form-item v-if="form.material_category === 'PACKAGING'" label="包材类型" prop="packaging_kind" required>
          <el-radio-group v-model="form.packaging_kind" :disabled="saving">
            <el-radio-button value="INNER">内包材</el-radio-button>
            <el-radio-button value="OUTER">外包材</el-radio-button>
          </el-radio-group>
        </el-form-item>

        <p class="form-help form-grid__full">
          原料名称是台账归集依据：领用选包、库存汇总、工作台、台账流水与 CSV 都会把同名原料（即使原料编码、规格或供应商不同）统一归集统计；编码仍须唯一。原料默认单位为 kg，包材统一为 pc（包装规格按 pc/包显示）；包材区分内包材（领用默认 17:00、退料默认次日 17:00）与外包材（领用默认 8:00、退料默认当天 17:00）；包材取样只登记确认信息，不扣减包装余量且不生成台账流水；已有批次的物料修改类别会按新类别重放库存流水并同步单位，请确认后再保存。已有批次或领退料记录的原料不能修改名称。
        </p>



        <el-form-item label="默认供应商（选填）" prop="supplier">
          <SupplierAutocomplete v-model="form.supplier" :suppliers="props.suppliers" :category="form.material_category" :disabled="saving" placeholder="选择或输入默认供应商" />
        </el-form-item>
        <el-form-item label="启停状态" prop="is_active">
          <el-switch
            v-model="form.is_active"
            inline-prompt
            active-text="启用"
            inactive-text="停用"
            :disabled="saving"
          />
          <span class="switch-help">停用原料不能新入库，历史批次仍保留。</span>
        </el-form-item>
      </div>
    </el-form>

    <template #footer>
      <el-button :disabled="saving" @click="visible = false">取消</el-button>
      <el-button type="primary" :loading="saving" :disabled="saving" @click="submit">
        {{ saving ? '正在保存…' : isEditing ? '保存修改' : '创建原料' }}
      </el-button>
    </template>
  </el-dialog>
</template>

<style scoped>
.full-width-control {
  width: 100%;
}

.switch-help {
  margin-left: 12px;
  color: var(--text-muted);
  font-size: 12px;
}
</style>
