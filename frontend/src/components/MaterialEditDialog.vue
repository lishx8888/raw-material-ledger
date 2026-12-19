<script setup lang="ts">
import { computed, reactive, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import type { FormInstance, FormRules } from 'element-plus'
import { createMaterial, updateMaterial } from '../api/resources'
import type { Material, MaterialCreate } from '../types/api'
import { getErrorMessage } from '../utils/errors'
import { normalizeWeight } from '../utils/format'

const props = defineProps<{ modelValue: boolean; material: Material | null }>()
const emit = defineEmits<{ 'update:modelValue': [value: boolean]; saved: [] }>()

const formRef = ref<FormInstance>()
const saving = ref(false)
const serverError = ref('')
const form = reactive({
  code: '',
  name: '',
  default_package_weight: null as number | null,
  specification: '',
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
  default_package_weight: [
    {
      validator: (_rule, value: number | null, callback) => {
        if (value !== null && value <= 0) {
          callback(new Error('默认包装规格必须大于0'))
        } else {
          callback()
        }
      },
      trigger: 'blur',
    },
  ],
  unit: [
    { required: true, message: '请输入计量单位', trigger: 'blur' },
    { max: 16, message: '计量单位不能超过16个字符', trigger: 'blur' },
  ],
}

function resetForm() {
  const material = props.material
  form.code = material?.code || ''
  form.name = material?.name || ''
  form.default_package_weight = material?.default_package_weight
    ? Number(material.default_package_weight)
    : null
  form.specification = material?.specification || ''
  form.supplier = material?.supplier || ''
  form.unit = material?.unit || 'kg'
  form.is_active = material?.is_active ?? true
  serverError.value = ''
  formRef.value?.clearValidate()
}

function buildPayload(): MaterialCreate {
  return {
    code: form.code.trim().toUpperCase(),
    name: form.name.trim(),
    default_package_weight:
      form.default_package_weight !== null
        ? normalizeWeight(form.default_package_weight)
        : null,
    specification: form.specification.trim() || null,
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
          <el-input v-model="form.unit" maxlength="16" placeholder="kg" :disabled="saving" />
        </el-form-item>

        <p class="form-help form-grid__full">
          原料名称是台账归集依据：领用选包、库存汇总、工作台、台账流水与 CSV 都会把同名原料（即使原料编码、规格或供应商不同）统一归集统计，记录在同一本原料账上；原料编码仍须唯一，不同包装规格、供应商和批号建议在入库批次中登记。已有批次或领退料记录的原料不能修改名称。
        </p>

        <el-form-item label="默认包装规格（kg/包，选填）" prop="default_package_weight">
          <el-input-number
            v-model="form.default_package_weight"
            class="full-width-control"
            :min="0.001"
            :max="99999999999.999"
            :precision="3"
            :step="1"
            :controls="false"
            placeholder="例如 165.000"
            :disabled="saving"
          />
        </el-form-item>
        <el-form-item label="默认规格说明（选填）" prop="specification">
          <el-input v-model="form.specification" maxlength="255" placeholder="例如 桶装，165kg/桶" :disabled="saving" />
        </el-form-item>
        <p class="form-help form-grid__full">
          原料资料不再维护包装类型；默认包装规格会在新建入库单时自动带出，入库统一填写包装规格和包装数量，包装数量为 1 视为单独包装、大于 1 视为整包装，实际规格与数量以批次填写为准。
        </p>

        <el-form-item label="默认供应商（选填）" prop="supplier">
          <el-input v-model="form.supplier" maxlength="128" placeholder="新建入库单时可修改" :disabled="saving" />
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
