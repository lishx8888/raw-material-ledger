import { computed, ref, watch } from 'vue'
import { fetchEffectiveOperationDefaults, fetchEmployees } from '../api/resources'
import { useAuthStore } from '../stores/auth'
import type { EffectiveOperationDefault, Employee, OperationType } from '../types/api'
import { isEmployeeEmployedOn, todayDateValue } from '../utils/employees'

export const SELF_OPERATOR = '__self__'
export const ADMIN_OPERATOR = '__admin__'
export const EMPLOYEE_OPERATOR_PREFIX = 'emp:'

export function employeeOperatorValue(id: number): string {
  return `${EMPLOYEE_OPERATOR_PREFIX}${id}`
}

export interface ResolvedOperatorPayload {
  operator_employee_id: number | null
  operator_name: string | null
}

export function useOperationOperator(
  operationType: OperationType | (() => OperationType),
  getBusinessDate: () => string | null | undefined,
) {
  const auth = useAuthStore()
  const recorderName = computed(() => auth.user?.full_name || auth.user?.username || '')
  const operationTypeRef = computed<OperationType>(() =>
    typeof operationType === 'function' ? operationType() : operationType,
  )

  const rawValue = ref<string>(SELF_OPERATOR)
  const employees = ref<Employee[]>([])
  const loadingEmployees = ref(false)
  const loadingDefault = ref(false)
  const adminName = ref<string | null>(null)
  const effectiveDefault = ref<EffectiveOperationDefault | null>(null)
  const effectiveDate = ref('')
  const effectiveType = ref<OperationType | ''>('')
  let loaded = false
  let userModified = false
  let resolveSequence = 0
  let requestedKey = ''

  const currentDate = computed(() => {
    const raw = getBusinessDate()
    if (!raw) return todayDateValue()
    const normalized = String(raw).trim().slice(0, 10)
    return /^\d{4}-\d{2}-\d{2}$/.test(normalized) ? normalized : todayDateValue()
  })

  const value = computed({
    get: () => rawValue.value,
    set: (next: string) => {
      userModified = true
      rawValue.value = next || SELF_OPERATOR
    },
  })

  const eligibleEmployees = computed(() =>
    employees.value.filter((item) => isEmployeeEmployedOn(item, currentDate.value)),
  )
  const loading = computed(() => loadingEmployees.value || loadingDefault.value)

  function applyEffective(item: EffectiveOperationDefault | null) {
    if (item && item.employee_id !== null) {
      adminName.value = null
      rawValue.value = employeeOperatorValue(item.employee_id)
      return
    }
    if (item && item.source === 'ADMIN_FALLBACK' && item.employee_name) {
      adminName.value = item.employee_name
      rawValue.value = ADMIN_OPERATOR
      return
    }
    adminName.value = null
    rawValue.value = SELF_OPERATOR
  }

  async function resolveCurrent() {
    const date = currentDate.value
    const type = operationTypeRef.value
    const key = `${date}|${type}`
    if (requestedKey === key && loadingDefault.value) return
    requestedKey = key
    const sequence = ++resolveSequence
    loadingDefault.value = true
    try {
      const rows = await fetchEffectiveOperationDefaults(date, type)
      if (sequence !== resolveSequence) return
      const matched = rows.find((item) => item.operation_type === type) || null
      effectiveDefault.value = matched
      effectiveDate.value = date
      effectiveType.value = type
      if (!userModified) applyEffective(matched)
    } catch {
      // 解析失败时保留当前选择；下次重置、日期或物料类型变化时重试。
    } finally {
      if (sequence === resolveSequence) loadingDefault.value = false
    }
  }

  async function load() {
    if (loadingEmployees.value || loaded) return
    loadingEmployees.value = true
    try {
      employees.value = await fetchEmployees({ limit: 200 }).catch(() => [] as Employee[])
      loaded = true
    } finally {
      loadingEmployees.value = false
    }
    await resolveCurrent()
  }

  function setOperator(next: string, markModified = true) {
    userModified = markModified
    rawValue.value = next || SELF_OPERATOR
  }

  function isResponsibleEmployeeOnDate(employeeId: number): boolean {
    return eligibleEmployees.value.some(
      (item) =>
        item.id === employeeId &&
        item.responsible_operations.includes(operationTypeRef.value),
    )
  }

  function resetToDefault() {
    userModified = false
    const date = currentDate.value
    const type = operationTypeRef.value
    if (effectiveDate.value === date && effectiveType.value === type) {
      applyEffective(effectiveDefault.value)
      return
    }
    adminName.value = null
    rawValue.value = SELF_OPERATOR
    void resolveCurrent()
  }

  function payload(): ResolvedOperatorPayload {
    const current = rawValue.value
    if (current.startsWith(EMPLOYEE_OPERATOR_PREFIX)) {
      const id = Number(current.slice(EMPLOYEE_OPERATOR_PREFIX.length))
      if (Number.isInteger(id) && id > 0) {
        return { operator_employee_id: id, operator_name: null }
      }
      return { operator_employee_id: null, operator_name: recorderName.value || null }
    }
    if (current === ADMIN_OPERATOR) {
      return {
        operator_employee_id: null,
        operator_name: adminName.value || recorderName.value || null,
      }
    }
    if (!current || current === SELF_OPERATOR) {
      return { operator_employee_id: null, operator_name: recorderName.value || null }
    }
    const name = current.trim()
    return { operator_employee_id: null, operator_name: name || recorderName.value || null }
  }

  watch([currentDate, operationTypeRef], ([date, type]) => {
    if (!date) return
    const key = `${date}|${type}`
    const settled =
      effectiveDate.value === date && effectiveType.value === type
    if (key === requestedKey && (loadingDefault.value || settled)) return
    void resolveCurrent()
  })

  return {
    value,
    employees: eligibleEmployees,
    loading,
    adminName,
    load,
    resetToDefault,
    setOperator,
    isResponsibleEmployeeOnDate,
    payload,
  }
}
