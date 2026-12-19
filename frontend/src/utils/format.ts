import dayjs from 'dayjs'

export const DATE_FORMAT = 'YYYY-MM-DD'
export const DATETIME_FORMAT = 'YYYY-MM-DD HH:mm:ss'
export const DATETIME_VALUE_FORMAT = 'YYYY-MM-DDTHH:mm:ssZ'

function toThousandths(value: string | number | null | undefined): bigint | null {
  if (value === null || value === undefined || value === '') return null
  const text = typeof value === 'number' ? value.toFixed(3) : value.trim()
  const match = /^(-)?(\d+)(?:\.(\d+))?$/.exec(text)
  if (!match) return null
  const [, sign, integer, fraction = ''] = match
  if (fraction.length > 3) return null
  const units = BigInt(integer) * 1000n + BigInt(fraction.padEnd(3, '0'))
  return sign ? -units : units
}

function fromThousandths(value: bigint): string {
  const negative = value < 0n
  const absolute = negative ? -value : value
  const integer = absolute / 1000n
  const fraction = (absolute % 1000n).toString().padStart(3, '0')
  return `${negative ? '-' : ''}${integer}.${fraction}`
}

export function normalizeWeight(value: string | number | null | undefined): string | null {
  const units = toThousandths(value)
  return units === null ? null : fromThousandths(units)
}

export function formatWeight(value: string | number | null | undefined): string {
  const normalized = normalizeWeight(value)
  if (normalized === null) return '—'
  const negative = normalized.startsWith('-')
  const unsigned = negative ? normalized.slice(1) : normalized
  const [integer, fraction] = unsigned.split('.')
  const grouped = integer.replace(/\B(?=(\d{3})+(?!\d))/g, ',')
  return `${negative ? '-' : ''}${grouped}.${fraction}`
}

export function multiplyWeight(
  weight: string | number | null | undefined,
  count: number | null | undefined,
): string | null {
  const units = toThousandths(weight)
  if (units === null || count === null || count === undefined || !Number.isInteger(count)) return null
  return fromThousandths(units * BigInt(count))
}

export function addWeight(
  left: string | number | null | undefined,
  right: string | number | null | undefined,
): string | null {
  const leftUnits = toThousandths(left)
  const rightUnits = toThousandths(right)
  if (leftUnits === null || rightUnits === null) return null
  return fromThousandths(leftUnits + rightUnits)
}

export function sumWeights(values: Array<string | number | null | undefined>): string | null {
  let total = 0n
  for (const value of values) {
    const units = toThousandths(value)
    if (units === null) return null
    total += units
  }
  return fromThousandths(total)
}

export function subtractWeight(
  left: string | number | null | undefined,
  right: string | number | null | undefined,
): string | null {
  const leftUnits = toThousandths(left)
  const rightUnits = toThousandths(right)
  if (leftUnits === null || rightUnits === null) return null
  return fromThousandths(leftUnits - rightUnits)
}

export function isWeightGreaterThan(
  left: string | number | null | undefined,
  right: string | number | null | undefined,
): boolean {
  const leftUnits = toThousandths(left)
  const rightUnits = toThousandths(right)
  return leftUnits !== null && rightUnits !== null && leftUnits > rightUnits
}

export function formatDate(value: string | null | undefined): string {
  if (!value) return '—'
  const parsed = dayjs(value)
  return parsed.isValid() ? parsed.format(DATE_FORMAT) : '—'
}

export function formatDateTime(value: string | null | undefined): string {
  if (!value) return '—'
  const parsed = dayjs(value)
  return parsed.isValid() ? parsed.format(DATETIME_FORMAT) : '—'
}

export function currentDateTimeValue(): string {
  return dayjs().format(DATETIME_VALUE_FORMAT)
}

export function disableFutureDate(date: Date): boolean {
  return date.getTime() > Date.now()
}
