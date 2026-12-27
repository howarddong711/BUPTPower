<script setup lang="ts">
import { ref, computed, watch, onMounted, onUnmounted, nextTick } from 'vue'
import {
  Mail,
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
import { api, fmt, daily, type Snapshot } from './core'
import { label, messages, defaultFloor, type Dorm, type QueryInfo, type Outcome } from './lookup'
import Campus from './Campus.vue'
import RoomForm from './RoomForm.vue'
import EmailLogin from './EmailLogin.vue'
import ReminderPlan from './ReminderPlan.vue'
import Dialog from './Dialog.vue'
import Device from './Device.vue'
import Trend from './Trend.vue'
import LogTable from './LogTable.vue'

const props = defineProps<{ data: Snapshot | null; query: QueryInfo; enabled: boolean; domains: string[] }>()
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
const current = computed(() => props.data?.server_time || Math.floor(Date.now() / 1000))
const guestHelp = computed(() => (props.enabled ? '访客可查一次，登录可多次查电。' : '访客可查一次。'))
const sourceHint = computed(() => {
  if (props.query.public_campuses.length) return '优先直接查询，需要学校授权时会提示。'
  if (props.query.authorization) return '根据宿舍的接入情况，可能需要北邮认证。'
  return props.query.private_feed
    ? '当前仅限已确认的试用设备，暂未开放全校查电。'
    : '本站暂未接入电量数据源。'
})
const historyDays = computed(() => daily(props.data?.readings || [], current.value))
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
async function lookup(retry = 0) {
  if (pending.value) return
  if (spent.value) {
    if (props.enabled) login()
    return
  }
  const room = form.value?.read()
  if (!room) return
  if (!retry) clear()
  selected.value = room
  const seq = ++sequence
  pending.value = true
  try {
    const value = await api<Outcome>('query', room)
    if (seq !== sequence) return
    result.value = value
    if (value.state === 'ok' || value.state === 'login_required') {
      if (!props.data) used.value = true
      if (props.data) emit('refresh')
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
async function authorize() {
  if (pending.value || !selected.value) return
  pending.value = true
  try {
    const { url } = await api<{ url: string }>('query/authorize', {
      room: selected.value,
      monitor: !!props.data && tracking.value,
    })
    location.assign(url)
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
  if (callback || params.has('device')) history.replaceState(null, '', '/')
  if (!callback) return
  if (callback !== 'ready') {
    result.value = { state: ['stale', 'limited', 'room_mismatch'].includes(callback) ? callback : 'failed' }
    return
  }
  pending.value = true
  try {
    const value = await api<Outcome>('query/result', {})
    if (value.room) form.value?.reset(value.room)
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
    <section class="hero intro">
      <Campus />
      <div class="intro-copy">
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
        <form @submit.prevent="lookup()">
          <RoomForm ref="form" :initial="home" :disabled="pending" @change="clear" />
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
            /><Search v-else :size="19" />
            {{
              pending
                ? '正在查询…'
                : spent
                  ? '本次查询已完成'
                  : result?.state === 'ok'
                    ? '再次查询'
                    : '查询电量'
            }}
          </button>
        </form>
        <div ref="receipt" aria-live="polite" class="response">
          <div v-if="result?.state === 'ok' && result.room" class="reading">
            <div class="balance">
              <span><BatteryCharging :size="20" />剩余电量</span>
              <div class="watts">
                <b>{{
                  result.remaining?.toFixed(Math.round((result.remaining || 0) * 1000) % 10 ? 3 : 2)
                }}</b>
                度
              </div>
            </div>
            <p>{{ label(result.room) }}</p>
            <p><Clock3 :size="14" />电表更新于 {{ fmt(result.observed, 'full') }}</p>
            <p v-if="result.source === 'private'">仅此设备可见，读数不会发送到邮箱。</p>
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
          <button v-if="data" type="button" class="secondary" @click="editPlan">
            <SlidersHorizontal :size="16" />提醒设置
          </button>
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
    @saved="saved"
    @close="show(null)"
  />
  <Device v-if="panel === 'device'" @close="show(null)" />
  <Dialog v-if="panel === 'about'" title="使用说明" @close="show(null)">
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
  .tools {
    gap: 3px;
  }
  footer {
    justify-content: center;
  }
}
</style>
