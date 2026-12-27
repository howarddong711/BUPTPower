import type { RoomLabel } from './core'

export interface Dorm extends RoomLabel {
  floor: number
}
export interface Plan {
  room: Dorm
  daily: string | null
  low_alert: boolean
  connected: boolean
  next_at: number | null
}
export interface QueryInfo {
  guest_used: boolean
  public_campuses: string[]
  authorization: boolean
  private_feed: boolean
  school?: { state: 'pending' | 'available' | 'verified'; expires?: number }
  device?: boolean
  device_inactive?: boolean
  receipt?: boolean
  plan: Plan | null
}
export interface Outcome {
  state: string
  room?: Dorm
  single?: boolean
  valid_until?: number
  source?: 'private' | 'public' | 'authorized'
  remaining?: number
  observed?: number
  received?: number
  next_at?: number | null
}

// Suggestions from the campus housing directory. Provider coverage is independent.
export const buildings: Record<string, string[]> = {
  西土城: [
    '学一楼',
    '学二楼',
    '学三楼',
    '学四楼',
    '学五楼',
    '学六楼',
    '学八楼',
    '学九楼',
    '学十楼',
    '学十一楼',
    '学十三楼',
    '学二十九楼',
  ],
  沙河: [
    'S2',
    'S3',
    'S4',
    'S5北',
    'S5南',
    'S6东',
    'S6西',
    'A',
    'B',
    'C',
    'D1',
    'D2',
    'E',
    '研究生公寓B1',
    '研究生公寓B2',
    '研究生公寓B3',
    '雁西园1号楼',
    '雁西园2号楼',
    '雁西园3号楼',
    '雁西园4号楼',
  ],
}

export function label(room: RoomLabel) {
  return [room.campus, room.building, room.number].join(' · ')
}

export function defaultFloor(number: string) {
  const match = number.match(/(?:^|-)([1-9]\d?)\d\d$/)
  return match ? Number(match[1]) : 0
}

export function coverage(info: QueryInfo, campus: string) {
  if (info.public_campuses.includes(campus)) return 'direct'
  if (info.authorization) return 'personal'
  return 'waiting'
}

export function kwh(value: number) {
  return value.toFixed(Math.round(value * 1000) % 10 ? 3 : 2)
}

export const messages: Record<string, string> = {
  unconnected: '这栋楼暂未接入可用的查电服务。可先保存提醒计划，接入有效读数后才会推送。',
  snapshot: '单次查询已完成，学校登录窗口已关闭。',
  monitoring: '已接入本人的电量读数。',
  pending: '正在等候电量更新，请稍候。',
  limited: '数据源限制了查询频率，已暂停查电。请稍后再试。',
  room_mismatch: '返回的宿舍与所选房间不一致，已停止查询。',
  unavailable: '暂时无法读取电量，请稍后再试。',
  stale: '只有过期读数，暂时无法确认当前电量。',
  login_required: '本浏览器的访客查询已用完。登录本站后可继续查询。',
  authorization_required: '查询这间宿舍需要北邮认证。请在学校页面完成授权，返回后这里会显示结果。',
  failed: '查电授权未完成或已过期，请重新查询。',
  login_window: '正在等待住户在学校页面完成登录。',
  login_timeout: '学校登录窗口已过期，自动更新已暂停。',
  selecting: '正在匹配宿舍，请稍候。',
  checking: '正在查询电量，请稍候。',
  reauth: '查电授权已过期，请重新授权。',
  finished: '本次监控已结束，暂时没有新读数。',
  paused: '本次查电已停止。浏览器仍已确认，无需重新申请。',
  offline: '电表更新服务暂时离线，请稍后再试。',
  room_unverified: '无法确认宿舍信息，已停止本次查询。',
  no_new_result: '学校暂时没有返回新读数。',
}

// Only the current tab can restore a room after leaving for the school's site.
// Never retain a login ticket, a reading or a request to start monitoring.
const roomKey = 'bp-school-room'
export function rememberChoice(room?: Dorm) {
  try {
    sessionStorage.removeItem(roomKey)
    if (room) sessionStorage.setItem(roomKey, JSON.stringify({ room, until: Date.now() + 300000 }))
  } catch {
    /* The school redirect still works with web storage disabled. */
  }
}
export function takeChoice(): Dorm | undefined {
  try {
    const saved = sessionStorage.getItem(roomKey)
    if (!saved) return
    sessionStorage.removeItem(roomKey)
    const { room, until } = JSON.parse(saved)
    if (
      until > Date.now() &&
      Object.hasOwn(buildings, room.campus) &&
      typeof room.building === 'string' &&
      room.building.length <= 32 &&
      typeof room.number === 'string' &&
      room.number.length <= 32 &&
      Number.isInteger(room.floor) &&
      room.floor >= 1 &&
      room.floor <= 99
    )
      return { campus: room.campus, building: room.building, floor: room.floor, number: room.number }
  } catch {
    /* A missing draft should never prevent sign in. */
  }
}
