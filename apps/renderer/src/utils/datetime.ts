export const DEFAULT_TIME_ZONE = 'Asia/Shanghai'
const TIME_ZONE_KEY = 'ent.timezone'
let currentTimeZone = localStorage.getItem(TIME_ZONE_KEY) || DEFAULT_TIME_ZONE

export const TIME_ZONES = [
  { value: 'Asia/Shanghai', label: '中国标准时间（UTC+8）' },
  { value: 'Asia/Hong_Kong', label: '香港时间（UTC+8）' },
  { value: 'Asia/Taipei', label: '台北时间（UTC+8）' },
  { value: 'Asia/Singapore', label: '新加坡时间（UTC+8）' },
  { value: 'Asia/Tokyo', label: '东京时间（UTC+9）' },
  { value: 'UTC', label: '协调世界时（UTC）' },
  { value: 'Europe/London', label: '伦敦时间' },
  { value: 'America/New_York', label: '纽约时间' },
  { value: 'America/Los_Angeles', label: '洛杉矶时间' },
]

export function getTimeZone(): string { return currentTimeZone }
export function setTimeZone(value: string): void {
  if (!TIME_ZONES.some(item => item.value === value)) return
  currentTimeZone = value
  localStorage.setItem(TIME_ZONE_KEY, value)
}

export function parseServerDate(value: string | number | Date): Date {
  if (value instanceof Date) return value
  if (typeof value === 'number') return new Date(value)
  const normalized = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(?::\d{2})?(?:\.\d+)?$/.test(value) ? `${value}Z` : value
  return new Date(normalized)
}

export function formatDateTime(value: string | number | Date | null | undefined, withSeconds = false): string {
  if (!value) return ''
  const date = parseServerDate(value)
  if (Number.isNaN(date.getTime())) return String(value).slice(0, 16).replace('T', ' ')
  return new Intl.DateTimeFormat('zh-CN', {
    timeZone: currentTimeZone, year: 'numeric', month: '2-digit', day: '2-digit',
    hour: '2-digit', minute: '2-digit', second: withSeconds ? '2-digit' : undefined,
    hour12: false,
  }).format(date).replaceAll('/', '-')
}

export function formatMessageTimestamp(value: string | number | Date | null | undefined): string {
  if (!value) return ''
  const date = parseServerDate(value)
  if (Number.isNaN(date.getTime())) return ''
  const day = new Intl.DateTimeFormat('en-CA', { timeZone: currentTimeZone, year: 'numeric', month: '2-digit', day: '2-digit' }).format(date)
  const time = new Intl.DateTimeFormat('zh-CN', { timeZone: currentTimeZone, hour: '2-digit', minute: '2-digit', hour12: false }).format(date)
  return day === today() ? time : `${formatDateTime(date).slice(0, 16)}`
}

export function today(): string {
  const parts = new Intl.DateTimeFormat('en-CA', { timeZone: currentTimeZone, year: 'numeric', month: '2-digit', day: '2-digit' }).formatToParts(new Date())
  const values = Object.fromEntries(parts.map(part => [part.type, part.value]))
  return `${values.year}-${values.month}-${values.day}`
}

export function toLocalInputDate(value: string | Date = new Date()): string {
  return value instanceof Date ? new Intl.DateTimeFormat('en-CA', { timeZone: currentTimeZone, year: 'numeric', month: '2-digit', day: '2-digit' }).format(value) : value.slice(0, 10)
}
