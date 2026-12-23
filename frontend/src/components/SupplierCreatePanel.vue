<script setup lang="ts">
import { nextTick, reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'
import type { FormInstance, FormRules } from 'element-plus'
import { createSupplier, uploadSupplierLicense } from '../api/resources'
import type { SupplierCategory, SupplierCreate } from '../types/api'
import { getErrorMessage } from '../utils/errors'
import { LICENSE_ACCEPT, validateLicenseFile } from '../utils/supplierLicense'

const emit = defineEmits<{ saved: [] }>()

const formRef = ref<FormInstance>()
const nameInputRef = ref()
const licenseInputRef = ref<HTMLInputElement | null>(null)
const licenseFile = ref<File | null>(null)
const licenseError = ref('')
const saving = ref(false)
const serverError = ref('')
const form = reactive({
  supplier_category: 'RAW' as SupplierCategory,
  name: '',
  address: '',
  contact: '',
  remark: '',
  is_active: true,
})

const rules: FormRules = {
  name: [
    { required: true, message: '请输入供应商名称', trigger: 'blur' },
    { max: 128, message: '供应商名称不能超过128个字符', trigger: 'blur' },
  ],
  address: [{ max: 255, message: '地址不能超过255个字符', trigger: 'blur' }],
  contact: [{ max: 128, message: '联系方式不能超过128个字符', trigger: 'blur' }],
  remark: [{ max: 500, message: '备注不能超过500个字符', trigger: 'blur' }],
}

function clearLicenseSelection() {
  licenseFile.value = null
  licenseError.value = ''
  if (licenseInputRef.value) licenseInputRef.value.value = ''
}

function clearForm() {
  form.supplier_category = 'RAW'
  form.name = ''
  form.address = ''
  form.contact = ''
  form.remark = ''
  form.is_active = true
  serverError.value = ''
  clearLicenseSelection()
  formRef.value?.clearValidate()
}



function resetForm() {
  if (saving.value) return
  clearForm()
}

function handleLicenseChange(event: Event) {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0] || null
  if (!file) {
    licenseFile.value = null
    licenseError.value = ''
    return
  }
  const message = validateLicenseFile(file)
  if (message) {
    licenseFile.value = null
    licenseError.value = message
    input.value = ''
    return
  }
  licenseError.value = ''
  licenseFile.value = file
}

function buildPayload(): SupplierCreate {
  return {
    name: form.name.trim(),
    supplier_category: form.supplier_category,
    address: form.address.trim() || null,
    contact: form.contact.trim() || null,
    remark: form.remark.trim() || null,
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
    const created = await createSupplier(buildPayload())
    let uploadFailed = ''
    if (licenseFile.value) {
      try {
        await uploadSupplierLicense(created.id, licenseFile.value)
      } catch (error) {
        uploadFailed = getErrorMessage(error, '营业执照上传失败')
      }
    }
    if (uploadFailed) {
      ElMessage.warning(`供应商已创建，但营业执照上传失败：${uploadFailed}`)
    } else {
      ElMessage.success('供应商已创建')
    }
    emit('saved')
    clearForm()
  } catch (error) {
    serverError.value = getErrorMessage(error, '供应商保存失败')
  } finally {
    saving.value = false
  }
}

async function focus() {
  await nextTick()
  nameInputRef.value?.focus?.()
}

defineExpose({ focus })
</script>

<template>
  <section class="workspace-panel workspace-panel--fill" aria-label="新建供应商">
    <div class="workspace-panel__header">
      <h2>新建供应商</h2>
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
        <el-form-item label="供应商类别" required>
          <el-radio-group v-model="form.supplier_category" :disabled="saving">
            <el-radio-button value="RAW">原料</el-radio-button>
            <el-radio-button value="PACKAGING">包材</el-radio-button>
          </el-radio-group>
        </el-form-item>
        <el-form-item label="供应商名称" prop="name" required>
          <el-input ref="nameInputRef" v-model="form.name" maxlength="128" placeholder="请输入供应商名称" :disabled="saving" />
        </el-form-item>
        <el-form-item label="地址（选填）" prop="address">
          <el-input v-model="form.address" maxlength="255" placeholder="请输入供应商地址" :disabled="saving" />
        </el-form-item>
        <el-form-item label="联系方式（选填）" prop="contact">
          <el-input v-model="form.contact" maxlength="128" placeholder="联系人、电话、邮箱等" :disabled="saving" />
        </el-form-item>
        <el-form-item label="营业执照附件（选填）" :error="licenseError">
          <div class="license-picker">
            <input
              ref="licenseInputRef"
              type="file"
              class="license-input"
              :accept="LICENSE_ACCEPT"
              :disabled="saving"
              @change="handleLicenseChange"
            />
            <div class="license-actions">
              <el-button :disabled="saving" @click="licenseInputRef?.click()">选择附件</el-button>
              <span v-if="licenseFile" class="license-name" :title="licenseFile.name">{{ licenseFile.name }}</span>
              <el-button v-if="licenseFile" text type="danger" :disabled="saving" @click="clearLicenseSelection">移除</el-button>
            </div>
            <span class="panel-hint">支持 JPG、PNG、PDF，最大 5MB；创建供应商时一并上传。</span>
          </div>
        </el-form-item>
        <el-form-item label="备注（选填）" prop="remark">
          <el-input v-model="form.remark" type="textarea" :rows="1" maxlength="500" resize="none" placeholder="可填写供货范围等说明" :disabled="saving" />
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
        <p class="panel-hint">
          此处供应商类别可独立选择，仅用于新建供应商，不影响顶部列表筛选；原料/包材供应商分别出现在对应类别物料的可选列表中。
        </p>
      </el-form>
    </div>

    <div class="workspace-panel__footer">
      <el-alert v-if="serverError" class="result-alert" type="error" :title="serverError" show-icon :closable="false" />
      <el-button type="primary" class="full-width" :loading="saving" :disabled="saving" @click="submit">
        {{ saving ? '正在保存…' : '创建供应商' }}
      </el-button>
    </div>
  </section>
</template>

<style scoped>
.license-input {
  display: none;
}

.license-picker {
  display: flex;
  flex-direction: column;
  gap: 4px;
  width: 100%;
  min-width: 0;
}

.license-actions {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 4px 6px;
  min-width: 0;
}

.license-name {
  max-width: 170px;
  overflow: hidden;
  color: var(--text-regular);
  font-size: 12px;
  text-overflow: ellipsis;
  white-space: nowrap;
}
</style>
