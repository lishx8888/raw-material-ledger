import type { IssueMaterialScope, Material, MaterialCategory, OperationType, PackagingKind } from '../types/api'

export const MATERIAL_CATEGORY_LABELS: Record<MaterialCategory, string> = {
  RAW: '原料',
  PACKAGING: '包材',
}

export const PACKAGING_KIND_LABELS: Record<PackagingKind, string> = {
  INNER: '内包材',
  OUTER: '外包材',
}

export function materialCategoryLabel(category: MaterialCategory | null | undefined): string {
  return category ? MATERIAL_CATEGORY_LABELS[category] || category : '原料'
}

export function packagingKindLabel(kind: PackagingKind | null | undefined): string {
  return kind ? PACKAGING_KIND_LABELS[kind] || kind : '包材'
}

export function materialKindLabel(
  material: { material_category?: MaterialCategory | null; packaging_kind?: PackagingKind | null } | null | undefined,
): string {
  if (!material || material.material_category !== 'PACKAGING') return '原料'
  return packagingKindLabel(material.packaging_kind || 'OUTER')
}

// 包材默认按外包材处理（迁移前的历史包材与未分类数据均按外包材计算默认时间）。
export function effectivePackagingKind(
  material: { material_category?: MaterialCategory | null; packaging_kind?: PackagingKind | null } | null | undefined,
): PackagingKind | null {
  if (!material || material.material_category !== 'PACKAGING') return null
  return material.packaging_kind || 'OUTER'
}

// 领料默认操作人按物料类别/包材分类分别解析：原料、内包材、外包材。
export function issueOperationTypeForMaterial(
  material: { material_category?: MaterialCategory | null; packaging_kind?: PackagingKind | null } | null | undefined,
): OperationType {
  if (!material || material.material_category !== 'PACKAGING') return 'ISSUE_RAW'
  return effectivePackagingKind(material) === 'INNER' ? 'ISSUE_INNER' : 'ISSUE_OUTER'
}

export function scopeForMaterial(
  material: { material_category?: MaterialCategory | null; packaging_kind?: PackagingKind | null } | null | undefined,
): IssueMaterialScope {
  if (!material || material.material_category !== 'PACKAGING') return 'RAW'
  return effectivePackagingKind(material) === 'INNER' ? 'INNER' : 'OUTER'
}

export function issueOperationTypeForScope(scope: IssueMaterialScope): OperationType {
  if (scope === 'INNER') return 'ISSUE_INNER'
  if (scope === 'OUTER') return 'ISSUE_OUTER'
  return 'ISSUE_RAW'
}

export function materialInScope(
  material: { material_category?: MaterialCategory | null; packaging_kind?: PackagingKind | null } | null | undefined,
  scope: IssueMaterialScope,
): boolean {
  if (!material) return false
  if (scope === 'RAW') return material.material_category !== 'PACKAGING'
  return material.material_category === 'PACKAGING' && effectivePackagingKind(material) === scope
}

export function materialUnit(material: { unit?: string | null; material_category?: MaterialCategory | null } | null | undefined): string {
  if (!material) return 'kg'
  if (material.material_category === 'PACKAGING') return 'pc'
  return material.unit || 'kg'
}

export interface MaterialNameGroup {
  key: string
  name: string
  codeLabel: string
  label: string
  representative: Material
  members: Material[]
  active: boolean
}

export function materialNameKey(name: string): string {
  return name.trim().toLowerCase()
}

export function groupMaterialsByName(materials: Material[]): MaterialNameGroup[] {
  const grouped = new Map<string, Material[]>()
  for (const material of materials) {
    const key = materialNameKey(material.name)
    const existing = grouped.get(key)
    if (existing) existing.push(material)
    else grouped.set(key, [material])
  }
  return [...grouped.entries()].map(([key, rawMembers]) => {
    const members = [...rawMembers].sort((left, right) => left.id - right.id)
    const representative = members[0]
    const codes = members.map((item) => item.code)
    return {
      key,
      name: representative.name,
      codeLabel: codes.join('、'),
      label: codes.length > 1
        ? `${representative.name}（编码 ${codes.join('、')}）`
        : `${representative.code} / ${representative.name}`,
      representative,
      members,
      active: members.some((item) => item.is_active),
    }
  })
}
