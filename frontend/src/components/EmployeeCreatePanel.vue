<script setup lang="ts">
import { nextTick, reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'
import type { FormInstance, FormRules } from 'element-plus'
import dayjs from 'dayjs'
import { createEmployee } from '../api/resources'
import type { EmployeeCreate, OperationType } from '../types/api'
import { getErrorMessage } from '../utils/errors'
import { OPERATION_TYPE_LABELS, OPERATION_TYPES } from '../utils/employees'

const emit = defineEmits<{ saved: [] }>()

const formRef = ref<FormInstance>()
const nameInputRef = ref()
const saving = ref(false)
const serverError = ref('')
const form = reactive({
  name: '',
  employee_no: '',
  position: '',
  hire_date: dayjs().format('YYYY-MM-DD'),
  leave_date: null as string | null,
  responsible_operations: [] as OperationType[],
  remark: '',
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

function clearForm() {
  form.name = ''
  form.employee_no = ''
  form.position = ''
  form.hire_date = dayjs().format('YYYY-MM-DD')
  form.leave_date = null
  form.responsible_operations = []
  form.remark = ''
  serverError.value = ''
  formRef.value?.clearValidate()
}

function resetForm() {
  if (saving.value) return
  clearForm()
}

function handleHireDateChange() {
  if (form.leave_date) void formRef.value?.validateField('leave_date').catch(() => undefined)
}

function buildPayload(): EmployeeCreate {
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
  if (saving.value) return
  serverError.value = ''
  const valid = await formRef.value?.validate().catch(() => false)
  if (!valid) return
  saving.value = true
  try {
    await createEmployee(buildPayload())
    ElMessage.success('员工已创建')
    emit('saved')
    clearForm()
  } catch (error) {
    serverError.value = getErrorMessage(error, '员工保存失败')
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
  <section class="workspace-panel workspace-panel--fill" aria-label="新建员工">
    <div class="workspace-panel__header">
      <h2>新建员工</h2>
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
        <el-form-item label="员工姓名" prop="name" required>
          <el-input ref="nameInputRef" v-model="form.name" maxlength="100" placeholder="请输入员工姓名" :disabled="saving" />
        </el-form-item>
        <div class="compact-grid-2">
          <el-form-item label="工号（选填）" prop="employee_no">
            <el-input v-model="form.employee_no" maxlength="50" placeholder="请输入员工工号" :disabled="saving" />
          </el-form-item>
          <el-form-item label="职位 / 岗位（选填）" prop="position">
            <el-input v-model="form.position" maxlength="100" placeholder="如：仓库主管" :disabled="saving" />
          </el-form-item>
        </div>
        <div class="compact-grid-2">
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
          <el-input v-model="form.remark" type="textarea" :rows="1" maxlength="500" resize="none" placeholder="可填写部门等说明" :disabled="saving" />
        </el-form-item>
        <p class="panel-hint">
          员工不必有登录账号；在职状态按入职/离职日期自动判定。领料默认负责人按原料、内包材、外包材分别匹配，业务录入时按负责操作与默认设置自动带出。
        </p>
      </el-form>
    </div>

    <div class="workspace-panel__footer">
      <el-alert v-if="serverError" class="result-alert" type="error" :title="serverError" show-icon :closable="false" />
      <el-button type="primary" class="full-width" :loading="saving" :disabled="saving" @click="submit">
        {{ saving ? '正在保存…' : '创建员工' }}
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
