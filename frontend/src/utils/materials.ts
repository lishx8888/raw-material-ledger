import type { Material } from '../types/api'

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
