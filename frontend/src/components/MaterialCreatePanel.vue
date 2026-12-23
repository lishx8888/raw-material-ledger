<script setup lang="ts">
import { nextTick, reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'
import type { FormInstance, FormRules } from 'element-plus'
import { createMaterial } from '../api/resources'
import SupplierAutocomplete from './SupplierAutocomplete.vue'
import type { MaterialCategory, MaterialCreate, PackagingKind, Supplier } from '../types/api'
import { getErrorMessage } from '../utils/errors'

function handleCategoryChange(category: MaterialCategory) {
  if (category === 'PACKAGING') form.unit = 'pc'
  else if (form.unit.trim().toLowerCase() === 'pc') form.unit = 'kg'
  formRef.value?.clearValidate(['packaging_kind'])
}

const props = withDefaults(defineProps<{ suppliers?: Supplier[] }>(), { suppliers: () => [] })
const emit = defineEmits<{ saved: [] }>()

const formRef = ref<FormInstance>()
const codeInputRef = ref()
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
  supplier: [{ max: 128, message: '默认供应商不能超过128个字符', trigger: 'blur' }],
}

function resetForm() {
  if (saving.value) return
  form.code = ''
  form.name = ''
  form.material_category = 'RAW'
  form.packaging_kind = ''
  form.supplier = ''
  form.unit = 'kg'
  form.is_active = true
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
    await createMaterial(buildPayload())
    ElMessage.success('原料已创建')
    emit('saved')
    form.code = ''
    form.name = ''
    form.material_category = 'RAW'
    form.packaging_kind = ''
    form.supplier = ''
    form.unit = 'kg'
    form.is_active = true
    formRef.value?.clearValidate()
  } catch (error) {
    serverError.value = getErrorMessage(error, '原料保存失败')
  } finally {
    saving.value = false
  }
}

async function focus() {
  await nextTick()
  codeInputRef.value?.focus?.()
}

defineExpose({ focus })
</script>

<template>
  <section class="workspace-panel workspace-panel--fill" aria-label="新建原料">
    <div class="workspace-panel__header">
      <h2>新建原料</h2>
      <el-button text :disabled="saving" @click="resetForm">清空</el-button>
    </div>

    <div class="workspace-panel__body">
      <el-form
        ref="formRef"
        class="compact-form"
        :model="form"
        :rules="rules"
        label-position="top"
        @submit.prevent="submit"
      >
        <el-form-item label="原料编码" prop="code" required>
          <el-input ref="codeInputRef" v-model="form.code" maxlength="64" placeholder="例如 AES-165" :disabled="saving" />
        </el-form-item>
        <el-form-item label="原料名称" prop="name" required>
          <el-input v-model="form.name" maxlength="128" placeholder="请输入原料名称" :disabled="saving" />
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
        <div class="compact-grid-2">
          <el-form-item label="计量单位" prop="unit" required>
            <el-input v-model="form.unit" maxlength="16" :placeholder="form.material_category === 'PACKAGING' ? 'pc' : 'kg'" :disabled="saving || form.material_category === 'PACKAGING'" />
          </el-form-item>
          <el-form-item label="启停状态" prop="is_active">
            <el-switch
              v-model="form.is_active"
              inline-prompt
              active-text="启用"
              inactive-text="停用"
              :disabled="saving"
            />
          </el-form-item>
        </div>
        <el-form-item label="默认供应商（选填）" prop="supplier">
          <SupplierAutocomplete v-model="form.supplier" :suppliers="props.suppliers" :category="form.material_category" :disabled="saving" placeholder="选择或输入默认供应商" />
        </el-form-item>
        <p class="panel-hint">
          同名物料统一归集选包、库存和台账，编码须唯一。原料以 kg 计量并产生取样流水；包材以 pc 计量且取样不扣库存、不写台账；内/外包材用于默认领退料时间。
        </p>
      </el-form>
    </div>

    <div class="workspace-panel__footer">
      <el-alert v-if="serverError" class="result-alert" type="error" :title="serverError" show-icon :closable="false" />
      <el-button type="primary" class="full-width" :loading="saving" :disabled="saving" @click="submit">
        {{ saving ? '正在保存…' : '创建原料' }}
      </el-button>
    </div>
  </section>
</template>

<style scoped>
.compact-grid-2 {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 0 8px;
}
</style>
