import dayjs from 'dayjs'
import type { Employee, OperationType } from '../types/api'

export type EmployeeStatus = 'ACTIVE' | 'NOT_HIRED' | 'LEFT'

export const OPERATION_TYPES: OperationType[] = [
  'INBOUND',
  'SAMPLE',
  'ISSUE_RAW',
  'ISSUE_INNER',
  'ISSUE_OUTER',
  'RETURN',
  'EXPIRE',
  'INITIAL_STOCK',
]

export const OPERATION_TYPE_LABELS: Record<OperationType, string> = {
  INBOUND: '入库',
  SAMPLE: '取样',
  ISSUE_RAW: '原料领料',
  ISSUE_INNER: '内包材领料',
  ISSUE_OUTER: '外包材领料',
  RETURN: '退料',
  EXPIRE: '过期处理',
  INITIAL_STOCK: '期初初始化',
}

export const EMPLOYEE_STATUS_LABELS: Record<EmployeeStatus, string> = {
  ACTIVE: '在职',
  NOT_HIRED: '未入职',
  LEFT: '已离职',
}

export function todayDateValue(): string {
  return dayjs().format('YYYY-MM-DD')
}

export function employeeStatus(employee: Employee, today = todayDateValue()): EmployeeStatus {
  if (employee.hire_date > today) return 'NOT_HIRED'
  if (employee.leave_date && today > employee.leave_date) return 'LEFT'
  return 'ACTIVE'
}

export function isEmployeeActiveToday(employee: Employee, today = todayDateValue()): boolean {
  return employeeStatus(employee, today) === 'ACTIVE'
}

export function isEmployeeEmployedOn(employee: Employee, onDate: string): boolean {
  if (employee.hire_date > onDate) return false
  if (employee.leave_date && onDate > employee.leave_date) return false
  return true
}

export function employeeLabel(employee: Employee): string {
  return employee.employee_no ? `${employee.name}（${employee.employee_no}）` : employee.name
}
