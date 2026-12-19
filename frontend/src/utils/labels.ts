import type { ExpiryStatus, InboundStatus, IssueStatus, LotStatus, MaterialType, PackageStatus, Role } from '../types/api'

export const DEFAULT_CORRECTION_REASON = '录入错误'

const roleLabels: Record<Role, string> = {
  ADMIN: '系统管理员',
  WAREHOUSE: '仓库管理员',
  SAMPLER: '取样/质检员',
  PRODUCTION: '生产/乳化员',
  VIEWER: '只读用户',
}

const materialTypeLabels: Record<MaterialType, string> = {
  FULL_PACKAGE: '整包装',
  BULK: '单独包装',
}

const inboundStatusLabels: Record<InboundStatus, string> = {
  PENDING_SAMPLE: '待取样',
  COMPLETED: '已完成',
}

const lotStatusLabels: Record<LotStatus, string> = {
  PENDING_SAMPLE: '待取样',
  ACTIVE: '可领用',
  CLOSED: '已关闭',
}

const packageStatusLabels: Record<PackageStatus, string> = {
  PENDING_SAMPLE: '待取样',
  AVAILABLE: '可用',
  ISSUED: '已领出',
  EMPTY: '已空',
  EXPIRED: '已过期',
}

export function roleLabel(role: Role | undefined): string {
  return role ? roleLabels[role] : '—'
}

export function materialTypeLabel(type: MaterialType): string {
  return materialTypeLabels[type]
}

export function packagingCountLabel(count: number): string {
  return count === 1 ? '单独包装' : '整包装'
}

export function packagingCountTagType(count: number): 'primary' | 'info' {
  return count === 1 ? 'info' : 'primary'
}

export function inboundStatusLabel(status: InboundStatus): string {
  return inboundStatusLabels[status]
}

export function lotStatusLabel(status: LotStatus): string {
  return lotStatusLabels[status]
}

export function packageStatusLabel(status: PackageStatus): string {
  return packageStatusLabels[status]
}

export function packageTagType(status: PackageStatus): 'success' | 'warning' | 'danger' | 'info' {
  if (status === 'AVAILABLE') return 'success'
  if (status === 'PENDING_SAMPLE') return 'warning'
  if (status === 'EXPIRED') return 'danger'
  return 'info'
}

const issueStatusLabels: Record<IssueStatus, string> = {
  PENDING: '待领用',
  ISSUED: '待退料',
  PARTIALLY_RETURNED: '部分退料',
  RETURNED: '已退料',
  CLOSED: '已关闭',
}

export function issueStatusLabel(status: IssueStatus): string {
  return issueStatusLabels[status]
}

export function issueTagType(status: IssueStatus): 'success' | 'warning' | 'danger' | 'info' {
  if (status === 'ISSUED' || status === 'PARTIALLY_RETURNED') return 'warning'
  if (status === 'CLOSED' || status === 'RETURNED') return 'success'
  return 'info'
}

const expiryStatusLabels: Record<ExpiryStatus, string> = {
  EXPIRING: '临近过期',
  EXPIRED_PENDING: '已过期待处理',
  EXPIRED_PROCESSED: '已过期已处理',
}

export function expiryStatusLabel(status: ExpiryStatus): string {
  return expiryStatusLabels[status]
}

export function expiryTagType(status: ExpiryStatus): 'warning' | 'danger' | 'info' {
  if (status === 'EXPIRING') return 'warning'
  if (status === 'EXPIRED_PENDING') return 'danger'
  return 'info'
}
