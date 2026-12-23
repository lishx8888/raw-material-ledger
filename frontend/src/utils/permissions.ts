import type { Permission, Role } from '../types/api'

export interface PermissionDefinition {
  code: Permission
  label: string
  description?: string
}

export interface PermissionGroup {
  label: string
  permissions: PermissionDefinition[]
}

export const PERMISSION_GROUPS: PermissionGroup[] = [
  {
    label: '查看与导出',
    permissions: [
      { code: 'view', label: '查看业务与台账', description: '可进入各业务页面并查看数据' },
      { code: 'ledger.export', label: '导出台账 CSV', description: '可导出库存台账' },
    ],
  },
  {
    label: '入库管理',
    permissions: [
      { code: 'inbound.create', label: '新建入库' },
      { code: 'inbound.edit', label: '更正入库' },
      { code: 'inbound.delete', label: '删除入库' },
    ],
  },
  {
    label: '取样管理',
    permissions: [
      { code: 'sample.create', label: '取样登记' },
      { code: 'sample.edit', label: '更正取样' },
      { code: 'sample.delete', label: '删除取样' },
    ],
  },
  {
    label: '领用管理',
    permissions: [
      { code: 'issue.create', label: '新建/过账领用' },
      { code: 'issue.edit', label: '更正领用' },
      { code: 'issue.delete', label: '删除领用' },
    ],
  },
  {
    label: '退料管理',
    permissions: [
      { code: 'return.create', label: '登记退料' },
      { code: 'return.edit', label: '更正退料' },
      { code: 'return.delete', label: '删除退料' },
    ],
  },
  {
    label: '其他业务',
    permissions: [
      { code: 'expire.process', label: '过期处理' },
      { code: 'initial_stock.create', label: '期初库存初始化' },
    ],
  },
  {
    label: '基础资料与系统',
    permissions: [
      { code: 'master.manage', label: '维护基础资料', description: '原料/包材、供应商、员工档案与默认操作人' },
      { code: 'user.manage', label: '用户与账号管理' },
      { code: 'config.manage', label: '系统配置', description: '操作名称、默认取样量、临期提醒天数' },
    ],
  },
]

export const ALL_PERMISSIONS: Permission[] = PERMISSION_GROUPS.flatMap((group) =>
  group.permissions.map((item) => item.code),
)

export const PERMISSION_LABELS: Record<Permission, string> = Object.fromEntries(
  PERMISSION_GROUPS.flatMap((group) =>
    group.permissions.map((item) => [item.code, item.label]),
  ),
) as Record<Permission, string>

export const ROLE_LABELS: Record<Role, string> = {
  ADMIN: '系统管理员',
  MASTER_DATA: '基础资料管理员',
  WAREHOUSE: '仓库主管',
  RECEIVER: '收货入库员',
  RETURN_CLERK: '退料出库员',
  SAMPLER: '取样/质检员',
  PRODUCTION: '生产/领料员',
  AUDITOR: '财务/审计查询员',
  VIEWER: '只读用户',
}

export const ROLE_OPTIONS: Role[] = [
  'ADMIN',
  'MASTER_DATA',
  'WAREHOUSE',
  'RECEIVER',
  'RETURN_CLERK',
  'SAMPLER',
  'PRODUCTION',
  'AUDITOR',
  'VIEWER',
]

export const ROLE_TEMPLATES: Record<Role, Permission[]> = {
  ADMIN: [...ALL_PERMISSIONS],
  MASTER_DATA: ['view', 'master.manage'],
  WAREHOUSE: [
    'view',
    'ledger.export',
    'inbound.create',
    'inbound.edit',
    'issue.create',
    'issue.edit',
    'return.create',
    'return.edit',
    'expire.process',
  ],
  RECEIVER: ['view', 'inbound.create', 'inbound.edit'],
  RETURN_CLERK: ['view', 'return.create', 'return.edit'],
  SAMPLER: ['view', 'sample.create', 'sample.edit'],
  PRODUCTION: ['view', 'issue.create', 'issue.edit'],
  AUDITOR: ['view', 'ledger.export'],
  VIEWER: ['view'],
}

export const ROLE_DESCRIPTIONS: Record<Role, string> = {
  ADMIN: '全部业务、基础资料、用户与系统配置权限',
  MASTER_DATA: '维护原料/包材、供应商、员工档案与默认操作人',
  WAREHOUSE: '入库、领用、退料、过期处理及台账导出',
  RECEIVER: '入库新建与更正、入库记录查看',
  RETURN_CLERK: '领用记录查看、退料登记与更正',
  SAMPLER: '取样登记与取样更正、取样记录查看',
  PRODUCTION: '领用试算、过账与更正',
  AUDITOR: '业务只读查看与台账导出',
  VIEWER: '业务只读查看，不允许导出和操作',
}

export function permissionLabels(codes: Permission[] | null | undefined): string {
  if (!codes || !codes.length) return '无权限'
  return codes.map((code) => PERMISSION_LABELS[code] || code).join('、')
}
