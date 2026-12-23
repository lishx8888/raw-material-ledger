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

export function isWholeUnit(unit: string | null | undefined): boolean {
  return (unit || '').trim().toLowerCase() === 'pc'
}

export function quantityPrecision(unit: string | null | undefined): number {
  return isWholeUnit(unit) ? 0 : 3
}

export function quantityMin(unit: string | null | undefined): number {
  return isWholeUnit(unit) ? 1 : 0.001
}

export function quantityMax(unit: string | null | undefined): number {
  return isWholeUnit(unit) ? 99999999999 : 99999999999.999
}

function groupInteger(integer: string): string {
  return integer.replace(/\B(?=(\d{3})+(?!\d))/g, ',')
}

function formatNormalizedWeight(normalized: string, trimFraction: boolean): string {
  const negative = normalized.startsWith('-')
  const unsigned = negative ? normalized.slice(1) : normalized
  const [integer, fraction] = unsigned.split('.')
  const grouped = groupInteger(integer)
  const fractionText = trimFraction ? (fraction || '').replace(/0+$/, '') : fraction
  return fractionText
    ? `${negative ? '-' : ''}${grouped}.${fractionText}`
    : `${negative ? '-' : ''}${grouped}`
}

export function formatWeight(
  value: string | number | null | undefined,
  unit?: string | null,
): string {
  const normalized = normalizeWeight(value)
  if (normalized === null) return '—'
  // 包材以 pc 计，整数不显示小数位；兼容历史非整数数据时仅去掉末尾 0。
  return formatNormalizedWeight(normalized, isWholeUnit(unit))
}

export function formatWeightCompact(
  value: string | number | null | undefined,
): string {
  const normalized = normalizeWeight(value)
  if (normalized === null) return '—'
  return formatNormalizedWeight(normalized, true)
}

export function formatTime(value: string | null | undefined): string {
  if (!value) return '—'
  const parsed = dayjs(value)
  return parsed.isValid() ? parsed.format('HH:mm:ss') : '—'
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

export function toDateTimeValue(value: string | null | undefined): string {
  if (!value) return ''
  const parsed = dayjs(value)
  return parsed.isValid() ? parsed.format(DATETIME_VALUE_FORMAT) : ''
}

export function currentDateTimeValue(): string {
  return dayjs().format(DATETIME_VALUE_FORMAT)
}

export function disableFutureDate(date: Date): boolean {
  return date.getTime() > Date.now()
}

// 退料时间上限：原领用时间次日；若次日已过去则退回当前时间。
export function returnTimeLimit(issuedAt: string | null | undefined): string {
  const now = dayjs()
  const nextDay = issuedAt ? dayjs(issuedAt).add(1, 'day') : now
  const limit = nextDay.isValid() && nextDay.isAfter(now) ? nextDay : now
  return limit.format(DATETIME_VALUE_FORMAT)
}

// 领用默认业务时间：原料/内包材取最近一个 17:00，外包材取最近一个 8:00（不晚于当前时间）。
export function defaultIssueDateTimeValue(packagingKind?: string | null): string {
  return latestDailyTimeValue(packagingKind === 'OUTER' ? 8 : 17, 0)
}

// 退料默认业务时间：
// - 原料：原领用日期次日 13:00；
// - 内包材：原领用日期次日 17:00；
// - 外包材：原领用当天 17:00（若领用时间晚于 17:00，则落在领用时间）。
export function defaultReturnDateTimeValue(
  issuedAt: string | null | undefined,
  packagingKind?: string | null,
): string {
  if (!issuedAt) return latestDailyTimeValue(13, 0)
  const base = dayjs(issuedAt)
  if (!base.isValid()) return latestDailyTimeValue(13, 0)
  if (packagingKind === 'INNER') {
    return base.add(1, 'day').hour(17).minute(0).second(0).millisecond(0).format(DATETIME_VALUE_FORMAT)
  }
  if (packagingKind === 'OUTER') {
    let candidate = base.hour(17).minute(0).second(0).millisecond(0)
    if (candidate.isBefore(base)) candidate = base
    return candidate.format(DATETIME_VALUE_FORMAT)
  }
  return base.add(1, 'day').hour(13).minute(0).second(0).millisecond(0).format(DATETIME_VALUE_FORMAT)
}

function latestDailyTimeValue(hour: number, minute: number): string {
  const now = dayjs()
  const candidate = now.hour(hour).minute(minute).second(0).millisecond(0)
  const resolved = candidate.isAfter(now) ? candidate.subtract(1, 'day') : candidate
  return resolved.format(DATETIME_VALUE_FORMAT)
}

export function disableAfterLimit(limit: string | null | undefined) {
  return (date: Date) => dayjs(date).startOf('day').isAfter(dayjs(limit).startOf('day'))
}
