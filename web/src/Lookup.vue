<script setup lang="ts">
import { ref, computed, watch, onMounted, onUnmounted, nextTick } from 'vue'
import {
  Mail,
  MonitorCheck,
  Pause,
  Play,
  RadioTower,
  CircleCheckBig,
  Timer,
  ChartNoAxesCombined,
  Bell,
  BellRing,
  UserRound,
  ChevronDown,
  ChevronRight,
  Zap,
  Search,
  LoaderCircle,
  CalendarClock,
  BatteryLow,
  BatteryCharging,
  ShieldCheck,
  CircleAlert,
  LogOut,
  SlidersHorizontal,
  MapPin,
  ArrowRight,
  Clock3,
  History,
  RefreshCw,
  BookOpen,
  Check,
} from '@lucide/vue'
import { api, fmt, daily, estimate, type Snapshot } from './core'
import {
  buildings,
  rememberChoice,
  takeChoice,
  coverage,
  kwh,
  label,
  messages,
  defaultFloor,
  type Dorm,
  type QueryInfo,
  type Outcome,
} from './lookup'
import Campus from './Campus.vue'
import RoomForm from './RoomForm.vue'
import EmailLogin from './EmailLogin.vue'
import SchoolLogin from './SchoolLogin.vue'
import ReminderPlan from './ReminderPlan.vue'
import Dialog from './Dialog.vue'
import Device from './Device.vue'
import Trend from './Trend.vue'
import LogTable from './LogTable.vue'

const props = defineProps<{
  data: Snapshot | null
  query: QueryInfo
  enabled: boolean
  domains: string[]
  now: number
}>()
const emit = defineEmits<{ refresh: [] }>()
type Panel =
  | 'login'
  | 'plan'
  | 'account'
  | 'notices'
  | 'remove'
  | 'others'
  | 'delete'
  | 'device'
  | 'about'
  | 'coverage'
  | 'revoke'
  | null
const panel = ref<Panel>(null)
const form = ref<InstanceType<typeof RoomForm>>()
const selected = ref<Dorm>()
const bound = computed<Dorm | undefined>(() => {
  const r = props.data?.room
  if (!r) return
  return {
    campus: r.campus,
    building: r.building,
    number: r.number,
    floor: r.floor || defaultFloor(r.number),
  }
})
const home = computed(() => props.query.plan?.room || bound.value)
const records = ref(false)
const pending = ref(false)
const result = ref<Outcome>()
const error = ref('')
const dialogError = ref('')
const used = ref(props.query.guest_used)
const spent = computed(() => !props.data && used.value)
const tracking = ref(false)
const subscribeAfterLogin = ref(false)
const planAddress = ref<Dorm>()
const status = ref('')
const unread = computed(() => props.data?.notices.some((x) => !x.seen))
const active = computed(() => props.data?.user.subscribed && props.query.plan?.connected)
const plan = computed(() => props.query.plan)
const current = computed(() => props.now || Math.floor(Date.now() / 1000))
const guestHelp = computed(() => {
  if (result.value?.source === 'private') return '本次电量仅在已确认的浏览器显示。'
  if (props.query.receipt) return '上次的电量结果仍可查看。'
  if (showDevice.value) return '点「本机查电」查看查询进度。'
  if (!props.query.public_campuses.length && !props.query.authorization)
    return props.enabled ? '校区查电待接入，可先设置提醒。' : '选择校区，查看查电服务接入情况。'
  return props.enabled ? '访客可查一次，登录可多次查电。' : '访客可查一次。'
})
const focusedCampus = computed(() => form.value?.campus || home.value?.campus || '西土城')
const access = computed(() => coverage(props.query, focusedCampus.value))
const coverageLabels = { direct: '可直接查询', personal: '需个人授权', waiting: '等待接入' }
const sourceHint = computed(() => {
  if (access.value === 'direct') return '优先直接查电，需要学校授权时会提示。'
  if (access.value === 'personal') return '登录或扫码请在学校页面完成，授权后自动返回。'
  if (showDevice.value) return '本机查询与校区查电分开管理。'
  return focusedCampus.value + '暂未接入全校查电，未查到读数不计次。'
})
const historyDays = computed(() => daily(props.data?.readings || [], current.value))
const lastReading = computed(() => {
  const row = props.data?.readings.at(-1)
  if (!props.data?.room || !row || row.source !== 'server' || row.observed > current.value) return
  return row
})
const outdated = computed(
  () => !lastReading.value || current.value - lastReading.value.observed > (props.data?.stale_after || 0),
)
const warning = computed(
  () =>
    !!(
      lastReading.value &&
      props.data &&
      !outdated.value &&
      lastReading.value.remaining <= props.data.user.threshold
    ),
)
const forecast = computed(() => estimate(historyDays.value, lastReading.value?.remaining, outdated.value))
const showDevice = computed(() => !!props.query.device && !props.query.device_inactive)
const directSchool = computed(
  () =>
    access.value === 'personal' &&
    !spent.value &&
    !showDevice.value &&
    !props.data?.room?.authorized &&
    result.value?.state !== 'ok',
)
function rememberSelected() {
  rememberChoice(result.value?.source === 'private' ? undefined : form.value?.read(true) || undefined)
}
function handleSchoolReturn(outcome: string) {
  if (outcome === 'verified' && props.query.school?.state === 'verified') {
    flash('北邮身份已验证')
  } else {
    error.value =
      outcome === 'unavailable' ? '北邮统一认证暂未开通。' : '北邮认证未完成或已过期，可重新登录。'
  }
}
watch(showDevice, (enabled) => {
  if (!enabled && result.value?.source === 'private') {
    clear()
    form.value?.reset(home.value, true)
  }
})
const changingPlan = ref(false)
const nextUpdate = computed(() => {
  const room = props.data?.room
  if (
    !room?.automatic ||
    room.state === 'limited' ||
    room.state === 'reauth' ||
    room.state === 'room_mismatch'
  )
    return
  return room.next_due > current.value ? fmt(room.next_due) : '等待更新'
})
watch(current, (t) => {
  if (result.value?.valid_until && result.value.valid_until <= t) {
    clear()
    form.value?.reset(home.value, true)
    result.value = { state: 'finished' }
  }
})
let timer = 0,
  toastTimer = 0,
  sequence = 0,
  resuming = false
const receipt = ref<HTMLElement>()
const action = ref<HTMLButtonElement>()

function flash(message: string) {
  status.value = message
  window.clearTimeout(toastTimer)
  toastTimer = window.setTimeout(() => (status.value = ''), 4000)
}
function clear() {
  sequence++
  window.clearTimeout(timer)
  error.value = ''
  result.value = undefined
  tracking.value = false
  selected.value = undefined
  pending.value = false
}
function show(panelName: Panel) {
  dialogError.value = ''
  panel.value = panelName
}
function showNotices() {
  show('notices')
  if (unread.value) void manage('seen')
}
function login(wantPlan = false) {
  subscribeAfterLogin.value = wantPlan
  show('login')
}
function editPlan() {
  if (!props.data) return login(true)
  const room = home.value || form.value?.read()
  if (!room) {
    show(null)
    action.value?.scrollIntoView({ block: 'center' })
    return
  }
  planAddress.value = room
  show('plan')
}
function saved(message: string) {
  show(null)
  flash(message)
  emit('refresh')
}
function loginDone() {
  resuming = true
  show(null)
  emit('refresh')
}
watch(
  () => props.query.guest_used,
  (flag) => {
    used.value = flag
  },
)
watch(
  () => props.data?.user.login_email || props.data?.user.email,
  async (email, previous) => {
    show(null)
    records.value = false
    if (!email || previous) {
      clear()
      form.value?.reset(home.value)
    } else if (!selected.value && home.value) form.value?.reset(home.value)
    if (email && resuming) {
      resuming = false
      used.value = false
      flash('已登录 BUPTPower')
      if (result.value?.state === 'login_required') result.value = undefined
      if (subscribeAfterLogin.value) {
        await nextTick()
        editPlan()
      }
    }
  },
)
async function setPlanEnabled() {
  const p = plan.value
  if (!props.data || !p || changingPlan.value || pending.value) return
  if (!p.daily && !p.low_alert) {
    editPlan()
    return
  }
  changingPlan.value = true
  const enabled = !props.data.user.subscribed
  try {
    const response = await api<{ connected: boolean }>('plan/state', { room: p.room, enabled })
    saved(
      !enabled
        ? '提醒已暂停，已保留原设置'
        : response.connected
          ? '已恢复提醒'
          : '已恢复计划，等待查电服务接入',
    )
  } catch (e) {
    flash((e as Error).message)
  } finally {
    changingPlan.value = false
  }
}
async function readDevice() {
  show(null)
  if (pending.value) return
  const replay = spent.value && !!props.query.receipt
  if (spent.value && !replay) {
    if (props.enabled) login()
    return
  }
  clear()
  const seq = ++sequence
  pending.value = true
  try {
    const reply = await api<Outcome>(replay ? 'query/device/receipt' : 'query/device', {})
    if (seq !== sequence) return
    if (reply.room) form.value?.reset(reply.room, true)
    selected.value = reply.room
    result.value = reply
    if (reply.single || replay) emit('refresh')
    if (!props.data && ['ok', 'login_required'].includes(reply.state)) used.value = true
    await nextTick()
    receipt.value?.scrollIntoView({ behavior: 'smooth', block: 'nearest' })
  } catch (e) {
    if (seq === sequence) error.value = (e as Error).message
  } finally {
    if (seq === sequence) pending.value = false
  }
}
function refreshDevice(removed: boolean) {
  if (removed && result.value?.source === 'private') {
    clear()
    form.value?.reset(home.value, true)
  }
  emit('refresh')
}
async function lookup(retry = 0) {
  if (pending.value) return
  if (spent.value) {
    if (props.enabled) login()
    return
  }
  const room = form.value?.read()
  if (!room) return
  const shouldAuthorize = directSchool.value && retry === 0
  const requestedMonitoring = shouldAuthorize && tracking.value
  if (!retry) clear()
  selected.value = room
  const seq = ++sequence
  pending.value = true
  try {
    const value = await api<Outcome>('query', room)
    if (seq !== sequence) return
    if (shouldAuthorize && value.state === 'authorization_required') {
      await requestPower(room, requestedMonitoring)
      return
    }
    result.value = value
    if (value.state === 'ok' || value.state === 'login_required') {
      if (!props.data) used.value = true
      if (props.data || value.single) emit('refresh')
    }
    if (['pending', 'selecting', 'checking'].includes(value.state) && retry < 4) {
      timer = window.setTimeout(() => lookup(retry + 1), 4000)
    }
    await nextTick()
    receipt.value?.scrollIntoView({ behavior: 'smooth', block: 'nearest' })
  } catch (e) {
    if (seq === sequence) error.value = (e as Error).message
  } finally {
    if (seq === sequence) pending.value = false
  }
}
async function requestPower(room: Dorm, monitor: boolean) {
  const { url } = await api<{ url: string }>('query/authorize', { room, monitor: !!props.data && monitor })
  rememberChoice(room)
  location.assign(url)
}
async function authorize() {
  if (pending.value || !selected.value) return
  pending.value = true
  try {
    await requestPower(selected.value, tracking.value)
  } catch (e) {
    error.value = (e as Error).message
    pending.value = false
  }
}
async function signOutOthers() {
  if (pending.value) return
  pending.value = true
  try {
    await api('auth/logout-others', {})
    saved('已退出其他登录会话')
  } catch (e) {
    dialogError.value = (e as Error).message
  } finally {
    pending.value = false
  }
}
async function resume() {
  try {
    await api('meter/resume', {})
    emit('refresh')
    flash('已恢复定时查电')
  } catch (e) {
    flash((e as Error).message)
  }
}
async function manage(path: 'auth/logout' | 'plan/remove' | 'leave' | 'meter/revoke' | 'seen') {
  if (pending.value) return
  pending.value = true
  try {
    await api(path, {})
    if (path !== 'seen') {
      clear()
      show(null)
      form.value?.reset()
      if (path === 'plan/remove') flash('已解绑并移除提醒计划')
      if (path === 'meter/revoke') flash('已停用查电授权')
    }
    emit('refresh')
  } catch (e) {
    dialogError.value = (e as Error).message
  } finally {
    pending.value = false
  }
}
onMounted(async () => {
  document.title = '宿舍电量查询 · BUPTPower'
  const params = new URLSearchParams(location.search)
  if (params.has('device')) show('device')
  const callback = params.get('lookup')
  const school = params.get('school')
  const draft = takeChoice()
  if (callback || school || params.has('device')) history.replaceState(null, '', '/')
  if ((school || callback) && draft) form.value?.reset(draft, true)
  if (school) handleSchoolReturn(school)
  if (!callback) return
  if (callback !== 'ready') {
    result.value = { state: ['stale', 'limited', 'room_mismatch'].includes(callback) ? callback : 'failed' }
    return
  }
  pending.value = true
  try {
    const value = await api<Outcome>('query/result', {})
    if (value.room) form.value?.reset(value.room, true)
    selected.value = value.room
    result.value = value
    if (!props.data && ['ok', 'login_required'].includes(value.state)) used.value = true
  } catch (e) {
    error.value = (e as Error).message
  } finally {
    pending.value = false
  }
})
onUnmounted(() => {
  sequence++
  window.clearTimeout(timer)
  window.clearTimeout(toastTimer)
})
</script>
<template>
  <header class="top">
    <div class="lookup-wrap top-line">
      <button class="brand" @click="records = false">
        <img src="/logo.svg" alt="" />BUPT<span>Power</span>
      </button>
      <div class="tools">
        <button
          v-if="showDevice"
          class="icon device-link"
          type="button"
          aria-label="本机查电"
          title="本机查电"
          @click="show('device')"
        >
          <MonitorCheck :size="19" />
        </button>
        <template v-if="data">
          <button class="icon bell" aria-label="站内消息" @click="showNotices">
            <Bell :size="20" /><i v-if="unread" class="badge" />
          </button>
          <button class="account" aria-label="我的账户" @click="show('account')">
            <span class="avatar"><UserRound :size="18" /></span><span class="account-name">我的账户</span
            ><ChevronDown :size="14" />
          </button>
        </template>
        <button v-else-if="enabled" class="secondary login" @click="login()">
          <Mail :size="17" />邮箱登录
        </button>
        <span v-else class="muted">访客模式</span>
      </div>
    </div>
  </header>
  <main class="lookup-wrap page">
    <section class="hero intro" :class="{ personal: lastReading && data?.room }">
      <Campus />
      <div v-if="lastReading && data?.room" class="intro-copy home-overview">
        <span class="eyebrow"><MapPin :size="16" />{{ label(data.room) }}</span>
        <h1>
          <span>{{ outdated ? '上次读数' : '剩余电量' }}</span>
          <b class="home-value">{{ kwh(lastReading.remaining) }}</b> 度
        </h1>
        <div class="meter-stamp">
          <b v-if="outdated" class="dim">已过期</b>
          <b v-else-if="warning">电量偏低</b>
          <Clock3 :size="14" /> {{ fmt(lastReading.observed) }} 更新
        </div>
      </div>
      <div v-else class="intro-copy">
        <span class="eyebrow"><Zap :size="16" fill="currentColor" />北京邮电大学</span>
        <h1>宿舍电量查询</h1>
        <p>{{ data ? '选择宿舍，查看剩余电量和更新时间。' : guestHelp }}</p>
      </div>
    </section>
    <div class="lookup-grid">
      <section class="panel form-panel">
        <header class="section-title">
          <h2>选择宿舍</h2>
          <span v-if="!data" class="tag" :class="{ inactive: spent }">{{
            spent ? '访客次数已用完' : '访客 · 剩余 1 次'
          }}</span>
          <button v-else-if="home" class="text-button" @click="form?.reset(home)" :disabled="pending">
            <MapPin :size="15" />我的宿舍
          </button>
          <span v-else class="tag"><Check :size="14" />已登录</span>
        </header>
        <button
          type="button"
          class="source-check"
          :class="result?.source === 'private' ? 'direct' : access"
          @click="show('coverage')"
          aria-label="查看接入情况"
        >
          <i></i><b>{{ focusedCampus }}</b
          ><span>{{
            result?.source === 'private'
              ? '本机专属读数'
              : access === 'waiting'
                ? '暂未接入'
                : coverageLabels[access]
          }}</span>
          <span class="all-campuses">接入情况<ChevronRight :size="14" /></span>
        </button>
        <button
          class="my-device"
          type="button"
          v-if="showDevice && spent && query.receipt && result?.source !== 'private'"
          :disabled="pending"
          @click="readDevice"
        >
          <History :size="16" />查看上次结果<span>不重复查电</span><ChevronRight :size="15" />
        </button>
        <button
          class="my-device"
          type="button"
          v-if="showDevice && !spent && result?.source !== 'private'"
          @click="show('device')"
        >
          <MonitorCheck :size="16" />本机查电<span>查看状态和结果</span><ChevronRight :size="15" />
        </button>
        <form @submit.prevent="lookup()">
          <RoomForm ref="form" :initial="home" :disabled="pending" @change="clear" />
          <template v-if="directSchool && data">
            <label class="tracking"
              ><input
                type="checkbox"
                v-model="tracking"
                :disabled="pending"
              />授权后自动更新这间宿舍的电量</label
            >
            <p class="muted" v-if="tracking">将保留只读授权，已核验的室友共享更新。可在账户中停用。</p>
          </template>
          <button
            v-if="spent && enabled"
            ref="action"
            class="primary query-btn"
            type="button"
            @click="login()"
          >
            <Mail :size="18" />登录后继续查询
          </button>
          <button v-else ref="action" type="submit" class="primary query-btn" :disabled="pending || spent">
            <LoaderCircle v-if="pending" class="spin" :size="19" /><RefreshCw
              v-else-if="result?.state === 'ok'"
              :size="17"
            /><ShieldCheck v-else-if="directSchool" :size="19" /><Search v-else :size="19" />
            {{
              pending
                ? '正在查询…'
                : spent
                  ? '本次查询已完成'
                  : result?.state === 'ok'
                    ? '再次查询'
                    : directSchool
                      ? '北邮统一认证并查询'
                      : '查询电量'
            }}
          </button>
        </form>
        <SchoolLogin
          v-if="
            query.school &&
            access !== 'personal' &&
            result?.state !== 'authorization_required' &&
            result?.source !== 'private'
          "
          :service="query.school"
          :now="current"
          :disabled="pending"
          :signed-in="!!data"
          :mail="enabled"
          @leaving="rememberSelected"
          @refreshed="emit('refresh')"
          @email="login()"
        />
        <div ref="receipt" aria-live="polite" class="response">
          <div v-if="result?.state === 'ok' && result.room" class="reading">
            <div class="balance">
              <span><BatteryCharging :size="20" />剩余电量</span>
              <div class="watts">
                <b>{{ result.remaining !== undefined ? kwh(result.remaining) : '—' }}</b>
                度
              </div>
            </div>
            <p>{{ label(result.room) }}</p>
            <p><Clock3 :size="14" />电表更新于 {{ fmt(result.observed, 'full') }}</p>
            <p v-if="result.single" class="once">
              <CircleCheckBig :size="14" />单次查询已完成，未开启定时查电。
            </p>
            <p v-if="result.source === 'private'">读数不会发送到邮箱或存入账号。</p>
            <p v-if="result.single && result.valid_until">本浏览器可查看至 {{ fmt(result.valid_until) }}。</p>
            <p v-if="result.next_at && result.next_at > current">下次最早更新 {{ fmt(result.next_at) }}</p>
            <button
              v-if="data && !plan && result.source !== 'private'"
              class="text-button"
              @click="editPlan()"
            >
              设置提醒 <ChevronRight :size="15" />
            </button>
          </div>
          <div v-else-if="result" class="feedback">
            <div>
              <component
                :is="result.state === 'authorization_required' ? ShieldCheck : CircleAlert"
                :size="18"
              /><span>{{
                result.state === 'unconnected' && !enabled
                  ? '暂时没有可用的电量数据源。'
                  : messages[result.state] || messages.unavailable
              }}</span>
            </div>
            <template v-if="result.state === 'authorization_required'">
              <label v-if="data" class="tracking"
                ><input type="checkbox" v-model="tracking" />授权后自动更新这间宿舍的电量</label
              >
              <p v-if="tracking">
                本站将保留只读授权，按宿舍更新，已获准的室友共享读数。可从「我的账户」停用。
              </p>
              <button type="button" class="secondary" :disabled="pending" @click="authorize">
                北邮统一认证<ArrowRight :size="16" />
              </button>
            </template>
            <p v-if="!data && !spent">未扣除访客次数。</p>
            <button
              v-if="result.state === 'unconnected' && enabled && !plan && !home"
              type="button"
              class="text-button"
              @click="editPlan"
            >
              保存这间宿舍的提醒计划 <ChevronRight :size="15" />
            </button>
          </div>
          <p role="alert" v-if="error" class="error">{{ error }}</p>
          <p class="hint" v-if="!result && !error"><ShieldCheck :size="15" />{{ sourceHint }}</p>
        </div>
      </section>
      <section class="panel plan-panel">
        <header class="section-title">
          <h2>电量提醒</h2>
          <span class="tag" :class="{ inactive: !active }" v-if="plan">{{
            !data?.user.subscribed ? '已暂停' : active ? '已开启' : '等待接入'
          }}</span>
        </header>
        <p v-if="plan" class="plan-room">{{ label(plan.room) }}</p>
        <div class="feature">
          <div class="tile time"><CalendarClock /></div>
          <div>
            <h3>每日简报</h3>
            <p>
              {{
                plan
                  ? plan.daily
                    ? '每天 ' + plan.daily + ' · 北京时间'
                    : '未开启'
                  : '按你设定的时间发送剩余电量'
              }}
            </p>
          </div>
        </div>
        <div class="feature">
          <div class="tile low"><BatteryLow /></div>
          <div>
            <h3>低电量提醒</h3>
            <p>
              {{
                plan
                  ? plan.low_alert
                    ? '剩余电量不高于 ' + data?.user.threshold + ' 度时通知'
                    : '未开启'
                  : '电量降至提醒线时及时通知你'
              }}
            </p>
          </div>
        </div>
        <div class="plan-actions">
          <p v-if="plan?.next_at" class="muted">下次简报 {{ fmt(plan.next_at) }}</p>
          <p v-else-if="plan && !plan.connected && data?.user.subscribed" class="muted">
            已保存设置，接通自动读数后才会推送。
          </p>
          <div v-if="data && plan" class="plan-channel">
            <Mail v-if="data.user.email_on" :size="15" /><Bell v-else :size="15" />
            {{ data.user.email_on ? '站内消息和邮件' : '仅站内消息' }}
          </div>
          <div v-if="data" class="plan-buttons">
            <button type="button" class="secondary" @click="editPlan" :disabled="changingPlan">
              <SlidersHorizontal :size="16" />提醒设置
            </button>
            <button
              v-if="plan && (plan.low_alert || plan.daily)"
              type="button"
              class="secondary switch-plan"
              @click="setPlanEnabled"
              :disabled="changingPlan || pending"
            >
              <LoaderCircle v-if="changingPlan" :size="16" class="spin" /><Pause
                v-else-if="data.user.subscribed"
                :size="15"
              /><Play v-else :size="15" />
              {{ data.user.subscribed ? '暂停提醒' : '恢复提醒' }}
            </button>
          </div>
          <button v-else-if="enabled" type="button" class="secondary" @click="login(true)">
            <BellRing :size="16" />登录并设置提醒
          </button>
          <p class="muted" v-else>邮件服务尚未开放</p>
          <small v-if="enabled && !plan">{{
            data ? '支持站内消息和邮件推送' : '首次验证邮箱后自动注册'
          }}</small>
        </div>
      </section>
    </div>
    <section v-if="data?.room" class="records-area">
      <div class="section-title">
        <h2><History :size="18" />用电记录</h2>
        <button class="text-button" @click="records = !records">
          {{ records ? '收起记录' : '查看全部' }}<ChevronDown :size="15" />
        </button>
      </div>
      <p class="muted">{{ label(data.room) }} · {{ data.room.subscribers }} 人订阅</p>
      <div v-if="lastReading" class="metric-strip">
        <div>
          <ChartNoAxesCombined :size="17" />近 7 天日均用电<b>{{
            forecast.average !== null ? forecast.average.toFixed(2) + ' 度' : '数据积累中'
          }}</b>
        </div>
        <div>
          <Timer :size="17" />预计可用<b>{{
            forecast.left !== null
              ? forecast.left < 1
                ? '不足 1 天'
                : forecast.left.toFixed(1) + ' 天'
              : outdated
                ? '读数已过期'
                : '暂无法估算'
          }}</b>
        </div>
        <div>
          <RefreshCw :size="16" />下次自动更新<b>{{
            nextUpdate ||
            (data.room.state === 'limited'
              ? '更新受限'
              : data.room.state === 'reauth'
                ? '需重新授权'
                : '未安排')
          }}</b>
        </div>
      </div>
      <p v-if="lastReading && forecast.average !== null" class="muted estimate-help">
        按近 7 天有足够读数的日期估算。充值、长时间断线等区间不计入。
      </p>
      <p v-if="data.room.issue" class="error">{{ data.room.issue }}</p>
      <button
        v-if="data.room.state === 'limited' && data.room.authorized"
        class="secondary"
        :disabled="data.room.next_due > current"
        @click="resume"
      >
        已确认限额恢复，继续查询
      </button>
      <template v-if="records"><Trend :days="historyDays" /><LogTable :readings="data.readings" /></template>
    </section>
    <footer>
      <span>BUPTPower · 非官方项目</span>
      <div>
        <button @click="show('about')"><BookOpen :size="14" />使用说明</button>
        <a href="https://github.com/howarddong711/BUPTPower" target="_blank" rel="noopener noreferrer"
          >GitHub</a
        >
      </div>
    </footer>
  </main>
  <div v-if="status" class="toast" role="status">{{ status }}</div>
  <EmailLogin v-if="panel === 'login'" :domains="domains" @refresh="loginDone" @close="show(null)" />
  <ReminderPlan
    v-if="panel === 'plan' && data && planAddress"
    :data="data"
    :room="planAddress"
    :plan="plan"
    :private-only="result?.source === 'private'"
    :access="coverage(query, planAddress.campus)"
    @saved="saved"
    @close="show(null)"
  />
  <Device
    v-if="panel === 'device'"
    :spent="spent"
    :receipt="!!query.receipt"
    :login-enabled="enabled"
    @read="readDevice"
    @refresh="refreshDevice"
    @login="login()"
    @close="show(null)"
  />
  <Dialog v-if="panel === 'coverage'" title="校区接入情况" @close="show(null)">
    <div class="campus-row" v-for="(_, camp) in buildings" :key="camp">
      <div class="campus-line">
        <RadioTower :size="17" /><b>{{ camp }}</b
        ><span class="tag" :class="{ inactive: coverage(query, camp) === 'waiting' }">{{
          coverageLabels[coverage(query, camp)]
        }}</span>
      </div>
      <p>
        {{
          coverage(query, camp) === 'direct'
            ? '可先选宿舍查询。部分楼栋可能需要额外授权。'
            : coverage(query, camp) === 'personal'
              ? '请选择宿舍，再按提示在校方完成查电授权。'
              : '校区查电服务尚未接通。接入前不发送电量提醒。'
        }}
      </p>
    </div>
    <p class="muted">
      楼栋列表用于填写地址。查询失败不消耗访客次数。邮箱登录用于管理账号和提醒，学校查电权限单独确认。
    </p>
    <p v-if="showDevice" class="muted">本机查电单独授权，仅限已确认的宿舍与浏览器。</p>
    <button v-if="showDevice" type="button" class="secondary" @click="show('device')">
      <MonitorCheck :size="17" />本机查电
    </button>
  </Dialog>
  <Dialog v-if="panel === 'about'" title="使用说明" @close="show(null)">
    <button
      v-if="query.device && query.device_inactive"
      type="button"
      class="secondary"
      @click="show('device')"
    >
      <MonitorCheck :size="17" />管理已确认的浏览器
    </button>
    <button type="button" class="secondary" @click="show('coverage')">
      <RadioTower :size="17" />校区接入情况
    </button>
    <p>选择校区、公寓、楼层，填写宿舍号后查询。楼栋列表用于选择地址，实际覆盖取决于可用的查电服务。</p>
    <p>
      访客在同一浏览器可成功查询一次，未查到读数不计次。本站通过浏览器 Cookie 记录次数。登录 BUPTPower
      后可多次查询和设置提醒。
    </p>
    <p>
      只有查电来源要求身份验证时才需要额外的北邮认证。本站不会要求你填写学校密码。登录平台并不自动获得任何宿舍的查看权限。
    </p>
    <p>同一宿舍的定时更新可以共享。刷新网页不会反复请求学校，电量以显示的电表更新时间为准。</p>
  </Dialog>
  <template v-if="data">
    <Dialog v-if="panel === 'notices'" title="站内消息" @close="show(null)">
      <p v-if="!data.notices.length" class="muted">暂无消息</p>
      <article v-for="n in data.notices" :key="n.id" class="notice">
        <b>{{ n.title }}</b>
        <p>{{ n.body }}</p>
        <small
          >{{ fmt(n.created, 'full') }}
          {{
            n.delivery === 'sent'
              ? '· 邮件已提交'
              : n.delivery === 'failed'
                ? '· 邮件发送失败'
                : n.delivery
                  ? '· 邮件待投递'
                  : ''
          }}</small
        >
      </article>
      <p v-if="dialogError" class="error">{{ dialogError }}</p>
    </Dialog>
    <Dialog v-if="panel === 'others'" title="退出其他设备" @close="show('account')">
      <p>其他浏览器将需要重新验证邮箱。当前登录、查电授权和提醒计划会保留。</p>
      <p v-if="dialogError" class="error" role="alert">{{ dialogError }}</p>
      <button class="primary" @click="signOutOthers" :disabled="pending">确认退出其他设备</button>
      <button class="secondary" @click="show('account')" :disabled="pending">取消</button>
    </Dialog>
    <Dialog v-if="panel === 'account'" title="我的账户" @close="show(null)">
      <div class="profile">
        <span class="avatar"><UserRound :size="18" /></span>
        <div class="identity">
          <b>{{ data.user.login_email || 'BUPTPower 账号' }}</b>
          <p class="muted" v-if="data.user.session_until">
            本次登录有效至 {{ fmt(data.user.session_until, 'date') }}
          </p>
          <p v-if="home">{{ label(home) }}</p>
        </div>
      </div>
      <p v-if="data.user.email && data.user.login_email !== data.user.email" class="muted identity">
        提醒收件邮箱 {{ data.user.email }}
      </p>
      <button v-if="(data.user.sessions || 0) > 1" class="option" @click="show('others')">
        <LogOut :size="18" /><span
          >退出其他设备<small>另有 {{ (data.user.sessions || 1) - 1 }} 个登录会话</small></span
        ><ChevronRight :size="15" />
      </button>
      <button v-if="home" class="option" @click="editPlan">
        <BellRing :size="18" />提醒设置<ChevronRight :size="15" />
      </button>
      <button v-if="data.room?.authorized" class="option" @click="show('revoke')">停止查电授权</button>
      <button v-if="home" class="option" @click="show('remove')">解除宿舍绑定和提醒</button>
      <button class="option" @click="manage('auth/logout')" :disabled="pending">
        <LogOut :size="18" /><span>退出登录</span>
      </button>
      <button class="text-button danger" @click="show('delete')">删除账号</button>
      <p v-if="dialogError" class="error">{{ dialogError }}</p>
    </Dialog>
    <Dialog
      v-if="panel === 'delete' || panel === 'remove' || panel === 'revoke'"
      :title="panel === 'delete' ? '删除账号' : panel === 'remove' ? '解除绑定' : '停止查电授权'"
      @close="show(null)"
    >
      <p v-if="panel === 'revoke'">本站将删除你的查电授权，停止使用它自动查电。重新启用时需要再次授权。</p>
      <p v-else>
        {{
          panel === 'delete' ? '账号及其登录状态会被删除。' : '将保留你的平台账号。'
        }}将移除宿舍绑定、查电授权、提醒计划和个人消息。没有其他住户的私有历史也会删除，此操作无法撤销。
      </p>
      <p v-if="dialogError" class="error">{{ dialogError }}</p>
      <button class="secondary" @click="show('account')">取消</button>
      <button
        class="danger"
        :disabled="pending"
        @click="manage(panel === 'delete' ? 'leave' : panel === 'remove' ? 'plan/remove' : 'meter/revoke')"
      >
        确认{{ panel === 'delete' ? '删除账号' : panel === 'remove' ? '解绑' : '停用' }}
      </button>
    </Dialog>
  </template>
</template>

<style scoped>
.lookup-wrap {
  width: min(1024px, 92%);
  margin: 0 auto;
}
.top-line {
  height: 72px;
  justify-content: space-between;
}
.login {
  color: var(--blue);
  background: #f5f8ff;
  border-color: #d9e6ff;
  min-height: 39px;
  padding: 0 16px;
}
.login:hover {
  background: #e4eeff;
}
.page {
  padding: 28px 0 0;
}
.intro {
  display: flex;
  align-items: center;
  min-height: 204px;
  padding: 28px 40px;
  isolation: isolate;
}
.intro :deep(.campus) {
  width: 53%;
  height: 106%;
  bottom: -6%;
  right: 5%;
  mask-image: none;
}
.intro-copy {
  position: relative;
}
.eyebrow {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  color: #e6f1ff;
  font-size: 14px;
  letter-spacing: 1px;
  font-weight: 600;
}
.eyebrow svg {
  color: #ffdb86;
}
.intro h1 {
  font-size: clamp(28px, 3.3vw, 40px);
  letter-spacing: 0.4px;
  margin: 9px 0 10px;
}
.intro p {
  color: #edf5ff;
  font-size: 15px;
  line-height: 1.7;
}
.lookup-grid {
  display: grid;
  grid-template-columns: minmax(0, 1.5fr) minmax(0, 1fr);
  gap: 22px;
  margin-top: 22px;
  align-items: start;
}
.lookup-grid > .panel {
  padding: 26px 30px;
  border-radius: 18px;
}
h2 {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 19px;
}
.lookup-grid .section-title {
  min-height: 29px;
  margin-bottom: 24px;
}
.tag {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 4px 10px;
  color: #1f58c7;
  background: #edf4ff;
  font-size: 12px;
  border-radius: 20px;
  font-weight: 600;
}
.tag.inactive {
  color: #626f83;
  background: #f3f5f9;
}
.query-btn {
  width: 100%;
  margin-top: 24px;
  min-height: 47px;
  font-size: 16px;
  letter-spacing: 0.5px;
  box-shadow: 0 4px 10px #3165e01a;
}
.hint {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 6px;
  margin-top: 14px;
  font-size: 13px;
  color: var(--muted);
}
.plan-panel {
  display: flex;
  flex-direction: column;
  align-self: stretch;
}
.plan-panel .section-title {
  margin-bottom: 16px;
}
.plan-room {
  font-size: 13px;
  color: #536584;
  overflow-wrap: anywhere;
}
.feature {
  display: flex;
  align-items: center;
  gap: 16px;
  padding: 18px 0;
}
.tile {
  width: 44px;
  height: 44px;
  flex: none;
  border-radius: 13px;
  display: grid;
  place-items: center;
}
.tile svg {
  width: 23px;
  height: 23px;
}
.time {
  background: #eaf1ff;
  color: #2464ea;
}
.low {
  background: #fff3e4;
  color: #bf6915;
}
.feature + .feature {
  border-top: 1px solid #edf0f6;
}
h3 {
  font-size: 15px;
  margin: 0 0 5px;
}
.feature p,
.plan-actions p {
  font-size: 13px;
  color: var(--muted);
}
.plan-actions {
  display: grid;
  gap: 12px;
  margin-top: auto;
  padding-top: 18px;
  text-align: center;
}
.plan-actions button {
  color: var(--blue);
  border-color: #ccdcfa;
  min-height: 46px;
}
.plan-actions small {
  font-size: 13px;
}
.response {
  scroll-margin: 30px;
}
.reading,
.feedback {
  background: #f1f6ff;
  padding: 18px;
  border-radius: 13px;
  margin-top: 16px;
  color: #304a73;
  font-size: 14px;
}
.feedback > div,
.feedback .tracking,
.reading p,
.balance span {
  display: flex;
  align-items: center;
  gap: 8px;
}
.feedback > div {
  align-items: flex-start;
  line-height: 1.75;
}
.feedback > div svg {
  margin-top: 3px;
  color: var(--blue);
}
.feedback p {
  font-size: 13px;
  color: #526b8a;
  margin: 6px 0 0 26px;
}
.feedback button,
.feedback label,
.reading button,
.response .error {
  margin-top: 12px;
}
.tracking input {
  width: 17px;
  height: 17px;
  accent-color: var(--blue);
}
.reading p {
  font-size: 13px;
  margin-top: 7px;
  overflow-wrap: anywhere;
}
.balance {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 6px;
  flex-wrap: wrap;
  color: #174ac2;
  font-weight: 700;
}
.watts b {
  font-size: 34px;
  letter-spacing: -1px;
  line-height: 1.3;
  font-variant-numeric: tabular-nums;
}
.records-area {
  margin-top: 26px;
  display: grid;
  gap: 14px;
}
.records-area .section-title {
  margin: 0;
}
.records-area .panel {
  min-width: 0;
}
footer {
  margin-top: 6px;
  padding: 23px 3px 30px;
  display: flex;
  justify-content: space-between;
  align-items: center;
  font-size: 13px;
  color: var(--muted);
}
footer div {
  display: flex;
  align-items: center;
  gap: 20px;
}
footer a {
  color: inherit;
  font-weight: 600;
}
footer a:hover {
  color: var(--blue);
}
.identity {
  min-width: 0;
  overflow-wrap: anywhere;
}
.notice {
  padding: 12px 0;
  border-bottom: 1px solid var(--border);
}

.source-check {
  width: 100%;
  justify-content: flex-start;
  border-radius: 10px;
  padding: 9px 12px;
  margin: -7px 0 20px;
  color: #425476;
  font-size: 13px;
  background: #f3f7fe;
}
.source-check:hover {
  background: #eef4ff;
}
.source-check i {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: #2673ee;
  box-shadow: 0 0 0 3px #dae8ff;
  margin-right: 3px;
}
.source-check.waiting i {
  background: #c78329;
  box-shadow: 0 0 0 3px #faecd9;
}
.source-check.direct i {
  background: #0c9d79;
  box-shadow: 0 0 0 3px #d2efe8;
}
.source-check b {
  color: #253957;
}
.all-campuses {
  display: inline-flex;
  align-items: center;
  margin-left: auto;
  font-weight: 600;
  color: var(--blue);
  gap: 1px;
}
.campus-row {
  background: #f5f8fd;
  padding: 16px;
  border-radius: 12px;
}
.campus-line {
  display: flex;
  gap: 8px;
  align-items: center;
}
.campus-line svg,
.device-link {
  color: var(--blue);
}
.campus-line .tag {
  margin-left: auto;
  background: #e0ebff;
}
.campus-line .tag.inactive {
  background: #e9edf4;
}
.campus-row p {
  margin-top: 8px;
  color: var(--muted);
  font-size: 13px;
  line-height: 1.7;
}
.device-link {
  background: #f0f5ff;
}
.my-device {
  width: 100%;
  margin: 0 0 17px;
  justify-content: flex-start;
  color: #1c58cd;
  font-size: 13px;
  font-weight: 600;
  padding: 0 4px;
}
.my-device span {
  margin-left: auto;
  font-size: 12px;
  font-weight: 500;
}
.plan-buttons {
  display: flex;
  gap: 10px;
  align-items: stretch;
}
.plan-buttons button {
  flex: 1;
  padding: 10px 6px;
}
.plan-buttons .switch-plan {
  border-color: #dce4ef;
  color: #4e6283;
}
.plan-channel {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 6px;
  font-size: 13px;
  color: var(--muted);
}
.reading .once {
  color: var(--green);
}
.home-overview {
  max-width: 53%;
  min-width: 0;
}
.home-overview .eyebrow {
  letter-spacing: 0;
  overflow-wrap: anywhere;
}
.home-overview h1 {
  font-size: 18px;
  font-weight: 600;
  line-height: 1.35;
}
.home-overview h1 span {
  margin-right: 10px;
}
.home-value {
  font-size: 44px;
  letter-spacing: -1px;
  font-variant-numeric: tabular-nums;
  line-height: 1.28;
}
.meter-stamp {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 5px;
  font-size: 13px;
  color: #f2f7ff;
}
.meter-stamp b {
  font-size: 12px;
  font-weight: 600;
  color: #8a4a14;
  background: #ffebbd;
  padding: 3px 9px;
  border-radius: 8px;
  margin-right: 4px;
}
.meter-stamp .dim {
  background: #fff2dc;
  color: #844f17;
}
.metric-strip {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  background: white;
  padding: 20px 0;
  border: 1px solid var(--border);
  border-radius: 16px;
}
.metric-strip div {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
  color: var(--muted);
  font-size: 13px;
  padding: 0 24px;
}
.metric-strip div + div {
  border-left: 1px solid var(--border);
}
.metric-strip svg {
  color: var(--blue);
}
.metric-strip b {
  width: 100%;
  font-size: 18px;
  color: #19355f;
  letter-spacing: -0.25px;
  overflow-wrap: anywhere;
}
.estimate-help {
  font-size: 12px;
}
@media (max-width: 860px) {
  .lookup-grid > .panel {
    padding: 24px;
  }
  .feature {
    gap: 12px;
  }
  .intro {
    padding: 24px 28px;
    min-height: 186px;
  }
  .intro :deep(.campus) {
    width: 47%;
    height: 108%;
    bottom: -5%;
  }
  .lookup-grid {
    grid-template-columns: minmax(0, 1.3fr) minmax(0, 1fr);
    gap: 16px;
  }
}
@media (max-width: 720px) {
  .source-check {
    margin: -1px 0 15px;
    font-size: 12px;
    padding: 8px 10px;
  }
  .intro.personal :deep(.campus) {
    opacity: 0.55;
    right: -12%;
  }
  .home-overview {
    max-width: 80%;
  }
  .intro .home-overview h1 {
    font-size: 15px;
    margin: 8px 0;
  }
  .home-value {
    font-size: 32px;
  }
  .meter-stamp {
    font-size: 12px;
    line-height: 1.6;
  }
  .metric-strip {
    padding: 5px 14px;
    display: block;
  }
  .metric-strip div {
    padding: 13px 0;
  }
  .metric-strip div + div {
    border-left: none;
    border-top: 1px solid var(--border);
  }
  .metric-strip b {
    margin-left: auto;
    width: auto;
    font-size: 15px;
  }

  .lookup-grid {
    grid-template-columns: minmax(0, 1fr);
    margin-top: 16px;
  }
  .page {
    padding-top: 18px;
  }
  .lookup-wrap {
    width: min(540px, 92%);
  }
  .intro :deep(.campus) {
    height: 100%;
    width: 55%;
    bottom: 0;
    right: -6%;
    opacity: 0.85;
  }
  .intro p {
    max-width: 60%;
    font-size: 13px;
    line-height: 1.6;
  }
  .intro {
    min-height: 160px;
    padding: 20px 22px;
    border-radius: 16px;
  }
  .intro h1 {
    font-size: 26px;
    margin: 7px 0;
  }
  .eyebrow {
    font-size: 12px;
  }
  .lookup-grid > .panel {
    padding: 20px;
    border-radius: 16px;
  }
  .lookup-grid .section-title {
    margin-bottom: 17px;
  }
  .plan-panel .section-title {
    margin-bottom: 6px;
  }
  .feature {
    padding: 14px 0;
  }
  .plan-actions {
    padding-top: 12px;
  }
  .top-line {
    height: 62px;
  }
  .tools {
    gap: 8px;
  }
  .login {
    font-size: 13px;
    padding: 0 12px;
    min-height: 36px;
  }
  .query-btn {
    margin-top: 20px;
    min-height: 45px;
  }
  .hint {
    font-size: 12px;
  }
  h2 {
    font-size: 17px;
  }
  .brand {
    font-size: 19px;
  }
  .brand img {
    width: 30px;
    margin-right: 6px;
  }
  footer {
    padding-bottom: calc(20px + env(safe-area-inset-bottom));
    font-size: 12px;
    gap: 12px;
    flex-wrap: wrap;
  }
  footer div {
    gap: 12px;
  }
  .account .account-name {
    display: none;
  }
}
@media (max-width: 365px) {
  .lookup-grid > .panel {
    padding: 17px 14px;
  }
  .intro {
    padding: 16px;
    min-height: 150px;
  }
  .intro h1 {
    font-size: 23px;
  }
  .intro :deep(.campus) {
    right: -8%;
  }
  .top-line {
    gap: 4px;
  }
  .source-check {
    padding: 8px;
    gap: 5px;
  }
  .home-overview h1 span {
    display: block;
  }
  .home-overview {
    max-width: 88%;
  }
  .tools {
    gap: 3px;
  }
  footer {
    justify-content: center;
  }
}
</style>
