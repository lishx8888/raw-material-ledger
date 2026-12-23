<script setup lang="ts">
import { computed, reactive, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import type { FormInstance, FormRules } from 'element-plus'
import { updateEmployee } from '../api/resources'
import type { Employee, EmployeeUpdate, OperationType } from '../types/api'
import { getErrorMessage } from '../utils/errors'
import { OPERATION_TYPE_LABELS, OPERATION_TYPES } from '../utils/employees'

const props = defineProps<{ modelValue: boolean; employee: Employee | null }>()
const emit = defineEmits<{ 'update:modelValue': [value: boolean]; saved: [] }>()

const formRef = ref<FormInstance>()
const saving = ref(false)
const serverError = ref('')
const form = reactive({
  name: '',
  employee_no: '',
  position: '',
  hire_date: '',
  leave_date: null as string | null,
  responsible_operations: [] as OperationType[],
  remark: '',
})

const visible = computed({
  get: () => props.modelValue,
  set: (value: boolean) => emit('update:modelValue', value),
})

function validateLeaveDate(_rule: unknown, value: string | null, callback: (error?: Error) => void) {
  if (value && form.hire_date && value < form.hire_date) callback(new Error('离职日期不能早于入职日期'))
  else callback()
}

const rules: FormRules = {
  name: [
    { required: true, message: '请输入员工姓名', trigger: 'blur' },
    { max: 100, message: '员工姓名不能超过100个字符', trigger: 'blur' },
  ],
  employee_no: [{ max: 50, message: '工号不能超过50个字符', trigger: 'blur' }],
  position: [{ max: 100, message: '职位不能超过100个字符', trigger: 'blur' }],
  hire_date: [{ required: true, message: '请选择入职日期', trigger: 'change' }],
  leave_date: [{ validator: validateLeaveDate, trigger: 'change' }],
  remark: [{ max: 500, message: '备注不能超过500个字符', trigger: 'blur' }],
}

function resetForm() {
  const employee = props.employee
  form.name = employee?.name || ''
  form.employee_no = employee?.employee_no || ''
  form.position = employee?.position || ''
  form.hire_date = employee?.hire_date || ''
  form.leave_date = employee?.leave_date || null
  form.responsible_operations = [...(employee?.responsible_operations || [])]
  form.remark = employee?.remark || ''
  serverError.value = ''
  formRef.value?.clearValidate()
}

function handleHireDateChange() {
  if (form.leave_date) void formRef.value?.validateField('leave_date').catch(() => undefined)
}

function buildPayload(): EmployeeUpdate {
  return {
    name: form.name.trim(),
    employee_no: form.employee_no.trim() || null,
    position: form.position.trim() || null,
    hire_date: form.hire_date,
    leave_date: form.leave_date || null,
    responsible_operations: [...form.responsible_operations],
    remark: form.remark.trim() || null,
  }
}

async function submit() {
  if (!props.employee || saving.value) return
  serverError.value = ''
  const valid = await formRef.value?.validate().catch(() => false)
  if (!valid) return
  saving.value = true
  try {
    await updateEmployee(props.employee.id, buildPayload())
    ElMessage.success('员工资料已更新')
    emit('saved')
    visible.value = false
  } catch (error) {
    serverError.value = getErrorMessage(error, '员工资料保存失败')
  } finally {
    saving.value = false
  }
}

watch(
  () => [props.modelValue, props.employee?.id],
  ([open]) => {
    if (open) resetForm()
  },
  { immediate: true },
)
</script>

<template>
  <el-dialog v-model="visible" title="编辑员工" width="520px" :close-on-click-modal="false">
    <el-alert v-if="serverError" class="result-alert" type="error" :title="serverError" show-icon :closable="false" />
    <el-form ref="formRef" :model="form" :rules="rules" label-position="top" @submit.prevent="submit">
      <div class="form-grid">
        <el-form-item label="员工姓名" prop="name" required>
          <el-input v-model="form.name" maxlength="100" placeholder="请输入员工姓名" :disabled="saving" />
        </el-form-item>
        <el-form-item label="工号（选填）" prop="employee_no">
          <el-input v-model="form.employee_no" maxlength="50" placeholder="请输入员工工号" :disabled="saving" />
        </el-form-item>
        <el-form-item label="入职日期" prop="hire_date" required>
          <el-date-picker
            v-model="form.hire_date"
            class="full-width"
            type="date"
            value-format="YYYY-MM-DD"
            placeholder="选择入职日期"
            :disabled="saving"
            @change="handleHireDateChange"
          />
        </el-form-item>
        <el-form-item label="离职日期（选填）" prop="leave_date">
          <el-date-picker
            v-model="form.leave_date"
            class="full-width"
            type="date"
            value-format="YYYY-MM-DD"
            placeholder="在职可留空"
            :disabled="saving"
          />
        </el-form-item>
        <el-form-item label="职位 / 岗位（选填）" prop="position" class="form-grid__full">
          <el-input v-model="form.position" maxlength="100" placeholder="如：仓库主管、入库员" :disabled="saving" />
        </el-form-item>
      </div>
      <el-form-item label="负责操作（可多选）" prop="responsible_operations">
        <el-select
          v-model="form.responsible_operations"
          class="full-width"
          multiple
          collapse-tags
          collapse-tags-tooltip
          placeholder="选择该员工负责的操作类型"
          :disabled="saving"
        >
          <el-option
            v-for="type in OPERATION_TYPES"
            :key="type"
            :value="type"
            :label="OPERATION_TYPE_LABELS[type]"
          />
        </el-select>
      </el-form-item>
      <el-form-item label="备注（选填）" prop="remark">
        <el-input v-model="form.remark" type="textarea" :rows="2" maxlength="500" resize="none" placeholder="可填写部门等说明" :disabled="saving" />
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
