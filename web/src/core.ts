export interface Reading {
  observed: number
  received: number
  remaining: number
  source: 'demo' | 'browser' | 'manual'
  timed: number
}
export type Mode = 'demo' | 'local' | 'campus'
export interface RoomLabel {
  campus: string
  building: string
  number: string
}
export interface Account {
  nickname: string
  subscribed: boolean
  email_on: boolean
  email: string | null
  threshold: number
  joined: number | null
  expires: number | null
}
export interface Snapshot {
  mode: Mode
  user: Account
  mail: boolean
  server_time: number
  interval: number
  stale_after: number
  room:
    | (RoomLabel & {
        state: string
        issue: string | null
        subscribers: number
        online: boolean
        last_success: number | null
        last_attempt: number | null
        next_due: number
      })
    | null
  device: { active: boolean; state: string; seen: number; created: number } | null
  request: (RoomLabel & { receipt: string }) | null
  readings: Reading[]
  notices: {
    id: number
    kind: string
    title: string
    body: string
    seen: number
    created: number
    delivery: string | null
  }[]
}
export interface PairResult {
  code: string
  origin: string
  expires: number
}
export type Page = 'overview' | 'records' | 'preferences'
export type Modal =
  | 'demo'
  | 'account'
  | 'notices'
  | 'entry'
  | 'source'
  | 'email'
  | 'about'
  | 'leave'
  | 'unpair'
  | 'explain'
  | null
export type Action = 'switch' | 'reset' | 'stale' | 'low' | 'recover'
export async function api<T = unknown>(path: string, data?: unknown): Promise<T> {
  const r = await fetch(
    '/api/' + path,
    data === undefined
      ? { cache: 'no-store' }
      : {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(data),
          signal: AbortSignal.timeout(30000),
        },
  )
  const result = await r.json().catch(() => null)
  if (!r.ok || result === null) throw new Error(result?.detail || '暂时无法连接服务，请稍后再试。')
  return result
}

export const srcLabels = { browser: '浏览器采集', demo: '演示数据', manual: '手动录入' }
export const pad = (n: number) => String(n).padStart(2, '0')
export const toChina = (t: number) => new Date((t + 28800) * 1000)
export const dayStart = (t: number) => Math.floor((t + 28800) / 86400) * 86400 - 28800
export function fmt(
  t: number | null | undefined,
  part: 'time' | 'md' | 'full' | 'date' | 'short' | 'input' = 'short',
) {
  if (!t) return '—'
  const d = toChina(t)
  const date = pad(d.getUTCMonth() + 1) + '-' + pad(d.getUTCDate())
  const time = pad(d.getUTCHours()) + ':' + pad(d.getUTCMinutes())
  const full = d.getUTCFullYear() + '-' + date
  if (part === 'input') return full + 'T' + time
  if (part === 'md') return date.replace('-', '/')
  if (part === 'time') return time
  if (part === 'date') return full
  return (part === 'short' ? date : full) + ' ' + time
}
export function age(t: number | null | undefined, now: number) {
  if (!t) return '暂无记录'
  const seconds = Math.max(0, now - t)
  if (seconds < 60) return '刚刚'
  if (seconds < 3600) return Math.floor(seconds / 60) + ' 分钟前'
  if (seconds < 86400) return Math.floor(seconds / 3600) + ' 小时前'
  return Math.floor(seconds / 86400) + ' 天前'
}
export type Day = { time: number; usage: number | null; balance: number | null; seconds: number }
export function daily(readings: Reading[], t: number, n = 31): Day[] {
  const start = dayStart(t) - (n - 1) * 86400
  const days: Day[] = Array.from({ length: n }, (_, i) => ({
    time: start + i * 86400,
    usage: null,
    balance: null,
    seconds: 0,
  }))
  for (let i = 0; i < readings.length; i++) {
    const r = readings[i],
      before = readings[i - 1]
    if (r.observed < start || r.observed > t) continue
    const j = Math.floor((r.observed - start) / 86400)
    days[j].balance = r.remaining
    if (!before) continue
    const span = r.observed - before.observed,
      drop = before.remaining - r.remaining
    // An increase can hide consumption during recharge. Do not invent usage for that interval.
    if (span <= 0 || span > 36 * 3600 || drop < 0) continue
    let a = Math.max(start, before.observed)
    while (a < r.observed) {
      const slot = days[Math.floor((a - start) / 86400)]
      const b = Math.min(r.observed, slot.time + 86400)
      slot.usage = (slot.usage ?? 0) + drop * ((b - a) / span)
      slot.seconds += b - a
      a = b
    }
  }
  return days
}
export function estimate(days: Day[], balance: number | undefined, stale: boolean) {
  const recent = days.slice(-8, -1).filter((d) => d.seconds >= 18 * 3600 && d.usage !== null)
  const seconds = recent.reduce((a, d) => a + d.seconds, 0)
  const average =
    recent.length >= 3 ? (recent.reduce((a, d) => a + Number(d.usage), 0) * 86400) / seconds : null
  const left = balance !== undefined && average && average > 0.01 && !stale ? balance / average : null
  return { average, left }
}
export function exportReadings(readings: Reading[]) {
  const items = readings.map((r) =>
    [
      fmt(r.observed, 'full') + ':' + pad(toChina(r.observed).getUTCSeconds()),
      r.remaining,
      r.timed ? '有' : '未知',
      srcLabels[r.source],
    ].join(','),
  )
  const url = URL.createObjectURL(
    new Blob(['\uFEFF时间（北京时间）,剩余电量（度）,明确更新时间,来源\r\n' + items.join('\r\n')], {
      type: 'text/csv;charset=utf-8;',
    }),
  )
  const a = document.createElement('a')
  a.href = url
  a.download = 'BUPTPower-' + fmt(readings.at(-1)?.observed, 'date') + '.csv'
  a.click()
  setTimeout(() => URL.revokeObjectURL(url), 1000)
}
