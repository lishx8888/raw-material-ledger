<script setup lang="ts">
import { computed, reactive, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import type { FormInstance, FormRules } from 'element-plus'
import { deleteSupplierLicense, fetchSupplierLicense, updateSupplier, uploadSupplierLicense } from '../api/resources'
import type { Supplier, SupplierCategory, SupplierUpdate } from '../types/api'
import { getErrorMessage } from '../utils/errors'
import { formatFileSize, LICENSE_ACCEPT, validateLicenseFile } from '../utils/supplierLicense'

const props = defineProps<{ modelValue: boolean; supplier: Supplier | null }>()
const emit = defineEmits<{ 'update:modelValue': [value: boolean]; saved: [] }>()

interface LicenseInfo {
  fileName: string
  contentType: string | null
  size: number | null
}

const formRef = ref<FormInstance>()
const licenseInputRef = ref<HTMLInputElement | null>(null)
const saving = ref(false)
const viewingLicense = ref(false)
const serverError = ref('')
const licenseError = ref('')
const licenseFile = ref<File | null>(null)
const removeLicense = ref(false)
const currentLicense = ref<LicenseInfo | null>(null)
const form = reactive({
  name: '',
  supplier_category: 'RAW' as SupplierCategory,
  address: '',
  contact: '',
  remark: '',
  is_active: true,
})

const visible = computed({
  get: () => props.modelValue,
  set: (value: boolean) => emit('update:modelValue', value),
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

function resetForm() {
  const supplier = props.supplier
  form.name = supplier?.name || ''
  form.supplier_category = supplier?.supplier_category || 'RAW'
  form.address = supplier?.address || ''
  form.contact = supplier?.contact || ''
  form.remark = supplier?.remark || ''
  form.is_active = supplier?.is_active ?? true
  currentLicense.value = supplier?.license_file_name
    ? {
        fileName: supplier.license_file_name,
        contentType: supplier.license_content_type,
        size: supplier.license_size,
      }
    : null
  removeLicense.value = false
  clearLicenseSelection()
  serverError.value = ''
  formRef.value?.clearValidate()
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
  removeLicense.value = false
  licenseFile.value = file
}

function buildPayload(): SupplierUpdate {
  return {
    name: form.name.trim(),
    supplier_category: form.supplier_category,
    address: form.address.trim() || null,
    contact: form.contact.trim() || null,
    remark: form.remark.trim() || null,
    is_active: form.is_active,
  }
}

async function viewLicense() {
  if (!props.supplier || viewingLicense.value) return
  const supplier = props.supplier
  const opened = window.open('', '_blank')
  viewingLicense.value = true
  try {
    const blob = await fetchSupplierLicense(supplier.id)
    const url = URL.createObjectURL(blob)
    if (opened) {
      opened.location.href = url
      setTimeout(() => URL.revokeObjectURL(url), 60000)
    } else {
      const link = document.createElement('a')
      link.href = url
      link.download = supplier.license_file_name || '营业执照'
      link.click()
      setTimeout(() => URL.revokeObjectURL(url), 1000)
    }
  } catch (error) {
    opened?.close()
    ElMessage.error(getErrorMessage(error, '营业执照附件打开失败'))
  } finally {
    viewingLicense.value = false
  }
}

async function submit() {
  if (saving.value || !props.supplier) return
  serverError.value = ''
  const valid = await formRef.value?.validate().catch(() => false)
  if (!valid) return
  saving.value = true
  try {
    await updateSupplier(props.supplier.id, buildPayload())
    if (licenseFile.value) {
      await uploadSupplierLicense(props.supplier.id, licenseFile.value)
    } else if (removeLicense.value) {
      await deleteSupplierLicense(props.supplier.id)
    }
    ElMessage.success('供应商资料已更新')
    visible.value = false
    emit('saved')
  } catch (error) {
    serverError.value = getErrorMessage(error, '供应商保存失败')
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
    title="编辑供应商资料"
    width="620px"
    :close-on-click-modal="false"
    :before-close="beforeClose"
  >
    <el-alert v-if="serverError" class="dialog-error" type="error" :title="serverError" show-icon :closable="false" />
    <el-form ref="formRef" :model="form" :rules="rules" label-position="top" @submit.prevent="submit">
      <el-form-item label="供应商类别" required>
        <el-radio-group v-model="form.supplier_category" :disabled="saving">
          <el-radio-button value="RAW">原料</el-radio-button>
          <el-radio-button value="PACKAGING">包材</el-radio-button>
        </el-radio-group>
      </el-form-item>
      <el-form-item label="供应商名称" prop="name" required>
        <el-input v-model="form.name" maxlength="128" placeholder="请输入供应商名称" :disabled="saving" />
      </el-form-item>
      <div class="form-grid">
        <el-form-item label="地址（选填）" prop="address">
          <el-input v-model="form.address" maxlength="255" placeholder="请输入供应商地址" :disabled="saving" />
        </el-form-item>
        <el-form-item label="联系方式（选填）" prop="contact">
          <el-input v-model="form.contact" maxlength="128" placeholder="联系人、电话、邮箱等" :disabled="saving" />
        </el-form-item>
      </div>
      <el-form-item label="营业执照附件（选填）" :error="licenseError">
        <div class="license-editor">
          <div v-if="currentLicense && !removeLicense && !licenseFile" class="license-current">
            <span class="license-name" :title="currentLicense.fileName">{{ currentLicense.fileName }}</span>
            <span class="muted-text">{{ formatFileSize(currentLicense.size) }}</span>
            <el-button text type="primary" :loading="viewingLicense" @click="viewLicense">查看</el-button>
            <el-button text type="danger" :disabled="saving" @click="removeLicense = true">移除</el-button>
          </div>
          <div v-else-if="removeLicense && !licenseFile" class="license-current">
            <span class="muted-text">原营业执照附件将在保存后移除</span>
            <el-button text :disabled="saving" @click="removeLicense = false">撤销</el-button>
          </div>
          <input
            ref="licenseInputRef"
            type="file"
            class="license-input"
            :accept="LICENSE_ACCEPT"
            :disabled="saving"
            @change="handleLicenseChange"
          />
          <div class="license-actions">
            <el-button :disabled="saving" @click="licenseInputRef?.click()">{{ currentLicense && !removeLicense ? '替换附件' : '选择附件' }}</el-button>
            <span v-if="licenseFile" class="license-name" :title="licenseFile.name">{{ licenseFile.name }}</span>
            <el-button v-if="licenseFile" text type="danger" :disabled="saving" @click="clearLicenseSelection">取消选择</el-button>
          </div>
          <span class="panel-hint">支持 JPG、PNG、PDF，最大 5MB；选择新文件或标记移除后，点击“保存修改”生效。</span>
        </div>
      </el-form-item>
      <el-form-item label="备注（选填）" prop="remark">
        <el-input v-model="form.remark" type="textarea" :rows="2" maxlength="500" resize="none" placeholder="可填写供货范围等说明" :disabled="saving" />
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
    </el-form>
    <template #footer>
      <el-button :disabled="saving" @click="visible = false">取消</el-button>
      <el-button type="primary" :loading="saving" :disabled="saving" @click="submit">
        {{ saving ? '正在保存…' : '保存修改' }}
      </el-button>
    </template>
  </el-dialog>
</template>

<style scoped>
.license-input {
  display: none;
}

.license-editor {
  display: flex;
  flex-direction: column;
  gap: 6px;
  width: 100%;
  min-width: 0;
}

.license-current,
.license-actions {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 4px 8px;
  min-width: 0;
}

.license-name {
  max-width: 300px;
  overflow: hidden;
  color: var(--text-regular);
  font-size: 13px;
  text-overflow: ellipsis;
  white-space: nowrap;
}
</style>
