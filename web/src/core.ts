export interface Reading {
  observed: number
  received: number
  remaining: number
  source: 'demo' | 'browser' | 'manual' | 'server'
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
  login_email?: string | null
  sessions?: number
  session_until?: number
  threshold: number
  joined: number | null
  expires: number | null
}
export interface Snapshot {
  login_domains?: string[]
  mode: Mode
  user: Account
  mail: boolean
  server_time: number
  interval: number
  stale_after: number
  room:
    | (RoomLabel & {
        floor?: number
        state: string
        issue: string | null
        subscribers: number
        automatic: boolean
        authorized: boolean
        can_authorize: boolean
        last_success: number | null
        last_attempt: number | null
        next_due: number
      })
    | null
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
export type Page = 'overview' | 'records' | 'preferences'
export type Modal =
  'demo' | 'account' | 'notices' | 'entry' | 'source' | 'email' | 'about' | 'leave' | 'explain' | null
export type Action = 'switch' | 'reset' | 'stale' | 'low' | 'recover'
export class ApiError extends Error {
  retryAfter: number
  constructor(message: string, retryAfter: number) {
    super(message)
    this.retryAfter = retryAfter
  }
}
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
  if (!r.ok || result === null)
    throw new ApiError(
      result?.detail || '暂时无法连接服务，请稍后再试。',
      Number(r.headers.get('Retry-After')) || 0,
    )
  return result
}

export const srcLabels = { server: '自动更新', browser: '历史导入', demo: '演示数据', manual: '手动录入' }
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

export const schoolPage = 'https://app.bupt.edu.cn/buptdf/wap/default/chong'

// Process pasted text locally. Only the confirmed kWh and timestamp go to the server.
export function parseBill(text: string, room?: RoomLabel) {
  const body = text.normalize('NFKC').trim()
  const balances = [...body.matchAll(/剩余电量\s*:\s*(\d{1,6}(?:\.\d{1,3})?)\s*度/g)]
  if (balances.length !== 1 || +balances[0][1] > 100000)
    throw Error('请复制一条含“剩余电量”和度数的查询结果。')
  const fields = [...body.matchAll(/(校区|公寓|楼层|宿舍)\s*:?\s*([^\s]+)/g)]
  const prefixed = room?.campus === '西土城' && room.building === '学五楼'
  for (const [, label, value] of fields) {
    if (!room) break
    const expected =
      label === '校区'
        ? room.campus
        : label === '公寓'
          ? room.building
          : label === '宿舍'
            ? room.number
            : null
    if (expected && value !== expected && !(prefixed && label === '宿舍' && value === '5-' + expected))
      throw Error('查询结果与绑定宿舍不一致，请重新核对。')
    if (label === '楼层' && prefixed && value !== Number(room.number.slice(0, -2)) + '楼')
      throw Error('查询结果的楼层不符，请重新核对。')
  }
  const times = [...body.matchAll(/更新时间\s*:\s*(\d{4}-\d\d-\d\d)\s+(\d\d:\d\d(?::\d\d)?)(?![:\d])/g)]
  if (body.includes('更新时间') && times.length !== 1) throw Error('未能确认更新时间，请核对后再粘贴。')
  const stamp = times.length ? times[0][1] + 'T' + times[0][2] : ''
  if (stamp) {
    const date = new Date(stamp + 'Z')
    if (!Number.isFinite(date.getTime()) || date.toISOString().slice(0, stamp.length) !== stamp)
      throw Error('更新时间无效。')
  }
  return { amount: Number(balances[0][1]), stamp }
}
