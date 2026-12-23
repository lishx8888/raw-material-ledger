<script setup lang="ts">
import { computed } from 'vue'
import type { Employee } from '../types/api'
import { useAuthStore } from '../stores/auth'
import {
  ADMIN_OPERATOR,
  EMPLOYEE_OPERATOR_PREFIX,
  SELF_OPERATOR,
} from '../composables/useOperationOperator'
import { employeeLabel, employeeStatus } from '../utils/employees'

const props = defineProps<{
  modelValue: string
  employees: Employee[]
  adminName?: string | null
  loading?: boolean
  disabled?: boolean
  placeholder?: string
}>()
const emit = defineEmits<{
  'update:modelValue': [value: string]
  change: []
}>()

const auth = useAuthStore()
const recorderName = computed(() => auth.user?.full_name || auth.user?.username || '当前账号')
const optionValues = computed(() => new Set([
  SELF_OPERATOR,
  ADMIN_OPERATOR,
  ...props.employees.map((item) => `${EMPLOYEE_OPERATOR_PREFIX}${item.id}`),
]))
const adminLabel = computed(() => {
  if (!props.adminName && props.modelValue !== ADMIN_OPERATOR) return ''
  return props.adminName ? `管理员（${props.adminName}）` : '管理员'
})
const customValue = computed(() => {
  const current = props.modelValue
  if (!current || optionValues.value.has(current)) return ''
  return current
})
const customLabel = computed(() => {
  if (!customValue.value) return ''
  return customValue.value.startsWith(EMPLOYEE_OPERATOR_PREFIX)
    ? '所选员工不在该业务日期在职期间'
    : customValue.value
})

function employeeOptionLabel(employee: Employee): string {
  const suffix = employeeStatus(employee) === 'LEFT' ? '（已离职）' : ''
  return `${employeeLabel(employee)}${suffix}`
}

function handleUpdate(value: string) {
  emit('update:modelValue', value || SELF_OPERATOR)
  emit('change')
}
</script>

<template>
  <el-select
    class="operator-select"
    :model-value="modelValue"
    filterable
    allow-create
    default-first-option
    :reserve-keyword="false"
    :loading="loading"
    :disabled="disabled"
    :placeholder="placeholder || '选择员工或直接输入外来人员姓名'"
    @update:model-value="handleUpdate"
  >
    <el-option :value="SELF_OPERATOR" :label="`录入人本人（${recorderName}）`" />
    <el-option v-if="adminLabel" :value="ADMIN_OPERATOR" :label="adminLabel" />
    <el-option
      v-for="item in employees"
      :key="item.id"
      :value="`${EMPLOYEE_OPERATOR_PREFIX}${item.id}`"
      :label="employeeOptionLabel(item)"
    />
    <el-option v-if="customValue" :key="customValue" :value="customValue" :label="customLabel" />
  </el-select>
</template>

<style scoped>
.operator-select {
  width: 100%;
}
</style>
