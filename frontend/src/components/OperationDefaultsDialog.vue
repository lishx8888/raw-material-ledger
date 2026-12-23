<script setup lang="ts">
import { computed, reactive, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import { fetchEmployees, fetchOperationDefaults, saveOperationDefaults } from '../api/resources'
import type { Employee, OperationType } from '../types/api'
import { getErrorMessage } from '../utils/errors'
import {
  EMPLOYEE_STATUS_LABELS,
  employeeLabel,
  employeeStatus,
  OPERATION_TYPE_LABELS,
  OPERATION_TYPES,
} from '../utils/employees'

const props = defineProps<{ modelValue: boolean }>()
const emit = defineEmits<{ 'update:modelValue': [value: boolean]; updated: [] }>()

const loading = ref(false)
const saving = ref(false)
const error = ref('')
const employees = ref<Employee[]>([])
const selections = reactive<Record<OperationType, number | null>>({
  INBOUND: null,
  SAMPLE: null,
  ISSUE_RAW: null,
  ISSUE_INNER: null,
  ISSUE_OUTER: null,
  RETURN: null,
  EXPIRE: null,
  INITIAL_STOCK: null,
})
const invalidNames = ref<string[]>([])

const visible = computed({
  get: () => props.modelValue,
  set: (value: boolean) => emit('update:modelValue', value),
})

function responsibleEmployees(type: OperationType): Employee[] {
  return employees.value.filter((item) => item.responsible_operations.includes(type))
}

function optionLabel(employee: Employee): string {
  const status = employeeStatus(employee)
  return status === 'ACTIVE'
    ? employeeLabel(employee)
    : `${employeeLabel(employee)}（${EMPLOYEE_STATUS_LABELS[status]}）`
}

async function load() {
  loading.value = true
  error.value = ''
  invalidNames.value = []
  try {
    const [employeeRows, defaults] = await Promise.all([
      fetchEmployees({ limit: 200 }),
      fetchOperationDefaults(),
    ])
    employees.value = employeeRows
    const byId = new Map(employeeRows.map((item) => [item.id, item]))
    const invalid: string[] = []
    for (const type of OPERATION_TYPES) {
      const matched = defaults.find((item) => item.operation_type === type)
      const employeeId = matched?.employee_id ?? null
      const employee = employeeId ? byId.get(employeeId) : null
      if (employeeId && (!employee || !employee.responsible_operations.includes(type))) {
        selections[type] = null
        invalid.push(`${OPERATION_TYPE_LABELS[type]}：${matched?.employee_name || '原默认人员'}`)
      } else {
        selections[type] = employeeId
      }
    }
    invalidNames.value = invalid
  } catch (reason) {
    error.value = getErrorMessage(reason, '默认操作人员加载失败')
  } finally {
    loading.value = false
  }
}

async function submit() {
  if (saving.value) return
  saving.value = true
  error.value = ''
  try {
    await saveOperationDefaults({
      defaults: OPERATION_TYPES.map((type) => ({
        operation_type: type,
        employee_id: selections[type] ?? null,
      })),
    })
    ElMessage.success('默认操作人员已保存')
    emit('updated')
    visible.value = false
  } catch (reason) {
    error.value = getErrorMessage(reason, '默认操作人员保存失败')
  } finally {
    saving.value = false
  }
}

watch(
  () => props.modelValue,
  (open) => {
    if (open) void load()
  },
)
</script>

<template>
  <el-dialog v-model="visible" title="默认操作人员设置" width="600px" :close-on-click-modal="false">
    <el-alert
      v-if="error"
      class="result-alert"
      type="error"
      :title="error"
      show-icon
      :closable="false"
    />
    <p class="panel-hint defaults-hint">
      各业务录入时按业务日期自动解析默认操作人：登录账号已关联员工且该员工负责当前操作时，最优先取本人；其次取此处指定的默认人员（多名负责员工时生效），否则取入职最早的负责员工；当天无在职负责人时默认管理员。领料按原料、内包材、外包材分别解析，可分别指定不同默认人员；此处不指定也会自动解析。
    </p>
    <el-alert
      v-if="invalidNames.length"
      class="result-alert"
      type="warning"
      :title="`以下原默认人员已不负责对应操作，已清空对应选择，保存后生效：${invalidNames.join('、')}`"
      show-icon
      :closable="false"
    />
    <el-alert
      v-if="!loading && !employees.length"
      class="result-alert"
      type="warning"
      title="暂无员工资料，请先在员工管理中新建员工并勾选负责操作。"
      show-icon
      :closable="false"
    />
    <div v-loading="loading" class="defaults-list">
      <div v-for="type in OPERATION_TYPES" :key="type" class="defaults-row">
        <label :for="`operation-default-${type}`">{{ OPERATION_TYPE_LABELS[type] }}</label>
        <el-select
          :id="`operation-default-${type}`"
          v-model="selections[type]"
          filterable
          clearable
          :disabled="loading || saving"
          placeholder="自动解析（不在以下人员中指定优先）"
          style="width: 100%"
        >
          <el-option
            v-for="item in responsibleEmployees(type)"
            :key="item.id"
            :value="item.id"
            :label="optionLabel(item)"
          />
        </el-select>
      </div>
    </div>
    <template #footer>
      <el-button :disabled="saving" @click="visible = false">取消</el-button>
      <el-button type="primary" :loading="saving" :disabled="saving || loading" @click="submit">
        {{ saving ? '正在保存…' : '保存默认设置' }}
      </el-button>
    </template>
  </el-dialog>
</template>

<style scoped>
.defaults-hint {
  margin: 0 0 10px;
}

.defaults-list {
  display: flex;
  flex-direction: column;
  gap: 10px;
  min-height: 80px;
}

.defaults-row {
  display: grid;
  grid-template-columns: 92px minmax(0, 1fr);
  align-items: center;
  gap: 12px;
}

.defaults-row label {
  color: var(--text-regular);
  font-size: 13px;
  font-weight: 600;
}
</style>
