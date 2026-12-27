<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import {
  Bell,
  BellRing,
  LayoutDashboard,
  ClipboardList,
  SlidersHorizontal,
  MapPin,
  RefreshCw,
  Plus,
  Clock3,
  ChevronRight,
  ChevronDown,
  X,
  FlaskConical,
  Check,
  TriangleAlert,
  HelpCircle,
  UserRound,
  BatteryCharging,
  Users,
  CircleCheck,
  ArrowRight,
  LogOut,
  History,
  Zap,
  MonitorCog,
  CircleAlert,
  RotateCcw,
  LoaderCircle,
  Info,
  ShieldCheck,
} from '@lucide/vue'
import {
  api,
  parseBill,
  schoolPage,
  fmt,
  age,
  daily,
  estimate,
  type Snapshot,
  type Mode,
  type Page,
  type Modal,
  type Action,
} from './core'
import Trend from './Trend.vue'
import LogTable from './LogTable.vue'
import Stats from './Stats.vue'
import Campus from './Campus.vue'
import AuthScreen from './AuthScreen.vue'
import Lookup from './Lookup.vue'
import type {QueryInfo} from './lookup'
import Preferences from './Preferences.vue'
import SourcePanel from './SourcePanel.vue'
import Dialog from './Dialog.vue'
const data = ref<Snapshot | null>(null)
const deliveryLabels: Record<string, string> = {
  sent: '邮件已提交',
  failed: '邮件失败',
  waiting: '邮件排队中',
  sending: '正在投递',
}
const mode = ref<Mode>('demo')
const queryInfo = ref<QueryInfo>()
const mailEnabled = ref(false)
const loginDomains = ref<string[]>([])
const page = ref<Page>('overview')
const modal = ref<Modal>(null)
const booting = ref(true),
  busy = ref(false),
  error = ref(''),
  fatal = ref(''),
  toast = ref('')
const loginFailed = ref(new URLSearchParams(location.search).get('login') === 'failed')
const tabs = [
  { id: 'overview', label: '用电概览', icon: LayoutDashboard },
  { id: 'records', label: '历史记录', icon: ClipboardList },
  { id: 'preferences', label: '提醒设置', icon: SlidersHorizontal },
] as const
const demoActions = [
  { action: 'low', label: '模拟低电量', text: '剩余 8 度，按各自阈值触发提醒', icon: BatteryCharging },
  { action: 'recover', label: '模拟充值到账', text: '剩余 38 度，解除低电量提醒', icon: Zap },
  { action: 'switch', label: '切换到下一位室友', text: '查看同一电表下不同的订阅和消息', icon: Users },
  { action: 'stale', label: '模拟采集中断', text: '查看读数过期时的处理', icon: Clock3 },
  { action: 'reset', label: '重置演示', text: '恢复本浏览器的初始演示数据', icon: RotateCcw },
] as const
const titles = {
  demo: '演示控制台',
  account: '我的账户',
  notices: '站内消息',
  entry: '查电与记录',
  source: '电量更新方式',
  email: '验证收件邮箱',
  about: '关于 BUPTPower',
  leave: '解除绑定并删除账号',
  explain: '统计口径',
}
const current = ref(Math.floor(Date.now() / 1000)),
  amount = ref<number | string>(''),
  stamp = ref(''),
  imported = ref(false),
  email = ref(''),
  pin = ref(''),
  sent = ref(false)
const latest = computed(() => data.value?.readings.at(-1))
const unread = computed(() => data.value?.notices.filter((n) => !n.seen).length || 0)
const stale = computed(
  () => !!latest.value && current.value - latest.value.observed > data.value!.stale_after,
)
const low = computed(() => latest.value && latest.value.remaining <= data.value!.user.threshold)
const days = computed(() => daily(data.value?.readings || [], current.value))
const stats = computed(() =>
  estimate(days.value, latest.value?.remaining, stale.value || !latest.value?.timed),
)
const preview = computed(() => mode.value === 'demo')
let timer = 0,
  refreshTimer = 0,
  toastTimer = 0,
  loadedAt = 0
let seq = 0
function flash(message: string) {
  toast.value = message
  clearTimeout(toastTimer)
  toastTimer = window.setTimeout(() => (toast.value = ''), 3100)
}
function navigate(id: Page) {
  modal.value = null
  page.value = id
  window.scrollTo({ top: 0, behavior: 'instant' })
}
watch(page, (id) => (document.title = (tabs.find((t) => t.id === id)?.label || '宿舍电量') + ' · BUPTPower'))
function open(v: Modal) {
  amount.value = ''
  stamp.value = ''
  imported.value = false
  email.value = ''
  pin.value = ''
  sent.value = false
  error.value = ''
  modal.value = v
}
async function load(auto = false) {
  const call = ++seq
  try {
    let result = await api<Snapshot & { query?: QueryInfo }>('session')
    if (auto && !result.user && result.mode === 'demo') {
      await api('auth/demo', {})
      result = await api<Snapshot & { query?: QueryInfo }>('session')
    }
    if (call !== seq) return
    fatal.value = ''
    mode.value = result.mode
    queryInfo.value = result.query
    mailEnabled.value = !!result.mail
    if (result.login_domains) loginDomains.value = result.login_domains
    data.value = result.user ? result : null
    if (!data.value?.room) modal.value = null
    current.value = result.server_time || Math.floor(Date.now() / 1000)
    loadedAt = Date.now()
  } catch (e) {
    if (call !== seq) return
    if (data.value) flash('同步失败，当前显示上次获取的数据')
    else fatal.value = (e as Error).message
    return false
  } finally {
    booting.value = false
  }
  return true
}
async function run(fn: () => Promise<unknown>, message = '', close = true) {
  if (busy.value) return
  error.value = ''
  busy.value = true
  try {
    await fn()
    const ok = await load()
    if (close) modal.value = null
    if (message && ok) flash(message)
  } catch (e) {
    error.value = e instanceof Error ? e.message : '操作失败，请重试。'
    if (!modal.value) flash(error.value)
  } finally {
    busy.value = false
  }
}
async function refresh() {
  if (busy.value) return
  busy.value = true
  if (await load()) flash('已同步本站最新记录')
  busy.value = false
}
async function saved(msg: string) {
  modal.value = null
  await load()
  flash(msg)
}
function demoAction(action: Action) {
  run(() => api('demo', { action }), action === 'switch' ? '已切换到另一位室友' : '演示数据已更新')
}
function pasteBill(e: ClipboardEvent) {
  amount.value = stamp.value = error.value = ''
  imported.value = false
  try {
    const parsed = parseBill(e.clipboardData?.getData('text/plain') || '', data.value!.room!)
    amount.value = parsed.amount
    stamp.value = parsed.stamp
    imported.value = true
  } catch (e) {
    error.value = (e as Error).message
  }
}
function submitEntry() {
  const observed = stamp.value ? Math.floor(Date.parse(stamp.value + '+08:00') / 1000) : null
  run(async () => {
    const result = await api<{ outcome: string }>('manual', { remaining: Number(amount.value), observed })
    flash(
      result.outcome === 'new'
        ? '已保存电量读数'
        : result.outcome === 'older'
          ? '该时间早于当前读数，未保存'
          : '已有相同读数',
    )
  })
}
function changeEmail() {
  sent.value = false
  pin.value = ''
}
function logout() {
  run(async () => {
    await api('auth/logout', {})
    navigate('overview')
  })
}
function resumeSite() {
  if (!document.hidden && mode.value === 'local' && !booting.value) void load()
}
onMounted(() => {
  document.addEventListener('visibilitychange', resumeSite)
  const meter = new URLSearchParams(location.search).get('meter')
  if (meter) flash(meter === 'ready' ? '已授权自动查电' : '授权未完成，请重新操作')
  if (loginFailed.value || meter) history.replaceState(null, '', '/')
  load(true)
  timer = window.setInterval(() => {
    current.value = data.value ? data.value.server_time + Math.floor((Date.now() - loadedAt) / 1000) : Math.floor(Date.now() / 1000)
  }, 15000)
  refreshTimer = window.setInterval(() => {
    if (data.value && !busy.value && !modal.value && !document.hidden) load()
  }, 60000)
})
onUnmounted(() => {
  document.removeEventListener('visibilitychange', resumeSite)
  ;[timer, refreshTimer, toastTimer].forEach(clearInterval)
})
</script>
<template>
  <div v-if="booting" class="loading"><LoaderCircle class="spin" />正在载入电量记录</div>
  <div v-else-if="fatal" class="loading">
    <TriangleAlert />{{ fatal }}<button class="secondary" @click="load(true)">重试</button>
  </div>
  <Lookup v-else-if="mode==='local' && queryInfo" :data="data" :query="queryInfo" :enabled="mailEnabled" :domains="loginDomains" :now="current" @refresh="load()" />
  <AuthScreen
    v-else-if="!data?.room"
    :data="data"
    :mode="mode"
    :loginFailed="loginFailed"
    @refresh="load()"
    @logout="logout"
  />
  <template v-else>
    <header class="top">
      <div class="wrap top-line">
        <button class="brand" @click="navigate('overview')">
          <img src="/logo.svg" alt="" />BUPT<span>Power</span>
        </button>
        <nav aria-label="主导航">
          <button
            v-for="tab in tabs"
            :key="tab.id"
            :aria-current="page === tab.id ? 'page' : undefined"
            @click="navigate(tab.id)"
          >
            <component :is="tab.icon" :size="18" />{{ tab.label }}
          </button>
        </nav>
        <div class="tools">
          <button v-if="preview" class="demo-pill" @click="open('demo')">
            <FlaskConical :size="14" />演示模式<ChevronDown :size="13" />
          </button>
          <button v-else class="mode-name" @click="open('about')">关于本站</button>
          <button class="icon bell" aria-label="站内消息" @click="open('notices')">
            <Bell :size="21" /><i v-if="unread" class="badge" />
          </button>
          <button class="account" aria-label="我的账户" @click="open('account')">
            <span class="avatar">{{ data.user.nickname.slice(0, 1) }}</span><span class="account-name">{{
              data.user.nickname
            }}</span
            ><ChevronDown :size="14" />
          </button>
        </div>
      </div>
    </header>
    <main class="wrap content">
      <section class="heading">
        <div>
          <h1>{{ page === 'overview' ? '宿舍用电' : page === 'records' ? '历史记录' : '提醒设置' }}</h1>
          <button class="address" @click="open('source')">
            <MapPin :size="15" />{{ data.room.campus }}校区<span class="divider-dot" />
            {{ data.room.building }} {{ data.room.number }}<ChevronRight :size="14" />
          </button>
        </div>
        <div class="actions">
          <span class="updated" v-if="latest"
            >{{ age(latest.observed, current) }}{{ latest.timed ? '更新' : '记录' }}</span
          >
          <button
            class="secondary small"
            title="同步本站已保存的最新记录，不会主动抄表"
            aria-label="刷新记录"
            @click="refresh"
            :disabled="busy"
          >
            <RefreshCw :size="15" :class="{ spin: busy }" /><span>刷新</span>
          </button>
          <button v-if="!preview && !data.room.automatic" class="primary small" @click="open('entry')">
            <Plus :size="16" />记录电量
          </button>
        </div>
      </section>
      <div v-if="stale || data.room.issue" class="banner" role="status">
        <TriangleAlert :size="18" /><span>{{ data.room.issue || '读数已过期，请到学校查电页核对。' }}</span>
        <button @click="open('source')">更新方式 <ChevronRight :size="14" /></button>
      </div>
      <div v-if="page === 'overview'" class="overview">
        <div class="hero">
          <Campus />
          <div class="hero-info">
            <div class="hero-label"><BatteryCharging :size="22" />剩余电量</div>
            <div class="level">
              <strong>{{ latest ? latest.remaining.toFixed(2) : '—' }}</strong><span>度</span>
            </div>
            <div class="life">
              <span v-if="latest" class="life-tag" :class="{ warn: stale || low }"
                ><i class="dot" />{{ stale ? '数据已过期' : low ? '电量偏低' : '电量充足' }}</span
              >
              <button v-if="stats.left != null" @click="open('explain')">
                预计可用 <b>{{ stats.left.toFixed(1) }}</b> 天 <HelpCircle :size="14" />
              </button>
              <span v-else-if="latest && !stale">暂无可用天数估算</span>
              <button
                v-else-if="!latest"
                class="connect"
                @click="open(data.room.automatic || data.room.can_authorize ? 'source' : 'entry')"
              >
                {{
                  data.room.automatic
                    ? '查看更新进度'
                    : data.room.can_authorize
                      ? '授权自动查电'
                      : '查询并记录电量'
                }}
                <ArrowRight :size="15" />
              </button>
            </div>
            <span v-if="latest" class="meter-time"
              ><Clock3 :size="14" />{{ latest.timed ? '更新' : '记录' }}时间 {{ fmt(latest.observed, 'full')
              }}<span v-if="!latest.timed">更新时间未知</span></span
            >
            <span v-else class="meter-time">{{
              data.room.automatic ? '等待服务器首次查电' : '还没有本宿舍的电量记录'
            }}</span>
          </div>
        </div>
        <Stats :days="days" :average="stats.average" @explain="open('explain')" />
        <Trend :days="days" />
        <Preferences
          compact
          :key="data.user.nickname"
          :data="data"
          @open="open"
          @more="navigate('preferences')"
          @saved="saved"
        />
        <LogTable :readings="data.readings" compact @more="navigate('records')" />
      </div>
      <LogTable v-else-if="page === 'records'" :readings="data.readings" />
      <Preferences v-else :data="data" :key="data.user.nickname" @open="open" @saved="saved" />
      <footer>
        <span>BUPTPower · 非官方项目</span
        ><button class="muted" @click="open('about')">关于与数据说明 <Info :size="14" /></button>
      </footer>
    </main>
    <Dialog :key="modal" v-if="modal" :title="titles[modal]" @close="open(null)">
      <template v-if="modal === 'demo'">
        <div class="info-box">
          <b>当前身份 · {{ data.user.nickname }}</b>
          <p>此空间只在当前浏览器中使用模拟数据，不连接学校，不发送邮件。</p>
        </div>
        <button
          v-for="a in demoActions"
          :key="a.action"
          class="option"
          :disabled="busy"
          @click="demoAction(a.action)"
        >
          <component :is="a.icon" :size="20" /><span
            ><b>{{ a.label }}</b
            ><small>{{ a.text }}</small></span
          ><ChevronRight :size="17" />
        </button>
      </template>
      <template v-else-if="modal === 'source'"
        ><SourcePanel :data="data" @open="open" @saved="saved"
      /></template>
      <template v-else-if="modal === 'account'">
        <div class="profile">
          <span class="avatar"><UserRound :size="22" /></span>
          <div>
            <b>{{ data.user.nickname }}</b>
            <p>{{ data.room.campus }}校区 · {{ data.room.building }} {{ data.room.number }}</p>
          </div>
        </div>
        <p v-if="!preview" class="muted">本次住宿绑定有效至 {{ fmt(data.user.expires, 'date') }}</p>
        <button class="option" @click="navigate('preferences')">
          <SlidersHorizontal :size="18" />提醒设置<ChevronRight :size="16" />
        </button>
        <button class="option" @click="open('source')">
          <MonitorCog :size="18" />电量更新方式<ChevronRight :size="16" />
        </button>
        <button v-if="preview" class="option" @click="open('demo')">
          <FlaskConical :size="18" />演示控制台<ChevronRight :size="16" />
        </button>
        <button v-else class="option" @click="open('leave')">
          <ShieldCheck :size="18" />解除绑定与账号<ChevronRight :size="16" />
        </button>
        <button class="secondary" @click="logout"><LogOut :size="16" />退出登录</button>
      </template>
      <template v-else-if="modal === 'notices'">
        <div v-if="!data.notices.length" class="empty"><Bell :size="28" />还没有消息</div>
        <button
          v-if="unread"
          class="text-button"
          @click="run(() => api('seen', {}), '已全部标为已读', false)"
        >
          <Check :size="16" />全部标为已读
        </button>
        <div class="notice" v-for="n in data.notices" :key="n.id">
          <component
            :is="
              n.kind === 'low'
                ? BellRing
                : n.kind === 'recovered'
                  ? CircleCheck
                  : n.kind === 'info'
                    ? Info
                    : CircleAlert
            "
            :size="21"
          />
          <div>
            <b>{{ n.title }}</b><i class="blue-dot" v-if="!n.seen" />
            <p>{{ n.body }}</p>
            <small>{{ fmt(n.created, 'full') }} {{ n.delivery ? deliveryLabels[n.delivery] : '' }}</small>
          </div>
        </div>
      </template>
      <form v-else-if="modal === 'entry'" class="stack" @submit.prevent="submitEntry">
        <div class="info-box">
          <b>{{ data.room.campus }} · {{ data.room.building }} {{ data.room.number }}</b>
          <p>请在学校页面查询本人宿舍，回来粘贴查询结果或填写度数。同寝成员共用一条记录。</p>
        </div>
        <a class="secondary" :href="schoolPage" target="_blank" rel="noreferrer"
          >打开学校查电页 <ArrowRight :size="16"
        /></a>
        <label
          >粘贴查电结果（可选）
          <input
            type="text"
            autocomplete="off"
            :placeholder="imported ? '已识别，请核对下方度数和时间' : '在此粘贴含剩余电量的文字'"
            @paste.prevent="pasteBill"
            @beforeinput.prevent
          />
        </label>
        <small class="muted">文字只在本页解析，确认后仅提交度数和时间。</small>
        <label
          >剩余电量（度）<input
            v-model="amount"
            required
            type="number"
            inputmode="decimal"
            min="0"
            max="100000"
            step=".001"
            placeholder="例如 18.50"
        /></label>
        <label
          >更新时间（北京时间，可留空）<input
            type="datetime-local"
            step="1"
            :max="fmt(current, 'input') + ':59'"
            v-model="stamp"
        /></label>
        <p class="muted">请核对剩余电量和更新时间。学校未显示时间时可留空。</p>
        <button class="primary" type="submit" :disabled="busy">保存读数</button>
      </form>
      <form
        v-else-if="modal === 'email'"
        class="stack"
        @submit.prevent="
          sent
            ? run(() => api('email/verify', { code: pin }), '邮箱已验证')
            : run(
                async () => {
                  await api('email/send', { email })
                  sent = true
                },
                '',
                false,
              )
        "
      >
        <label
          >接收邮箱<input
            required
            type="email"
            v-model.trim="email"
            :readonly="sent"
            placeholder="name@example.com"
        /></label>
        <label v-if="sent"
          >6 位验证码<input
            required
            pattern="[0-9]{6}"
            maxlength="6"
            inputmode="numeric"
            v-model.trim="pin"
            autocomplete="one-time-code"
            placeholder="10 分钟内有效"
        /></label>
        <p class="muted">验证通过后，将按你的订阅设置发送低电量、恢复及采集异常提醒。</p>
        <button class="primary" type="submit" :disabled="busy">
          {{ sent ? '验证并开启' : '发送验证码' }}
        </button>
        <button v-if="sent" class="text-button" type="button" @click="changeEmail">更换地址或重新发送</button>
      </form>
      <template v-else-if="modal === 'leave'">
        <p>
          这会删除你在本站的账号、消息、查电授权与所有会话。其他室友可继续订阅，最后一人离开时清空宿舍历史。此操作无法撤销。
        </p>
        <button
          class="primary destructive"
          :disabled="busy"
          @click="run(() => api('leave', {}), '操作已完成')"
        >
          确认删除账号
        </button>
        <button class="secondary" @click="open(null)">取消</button>
      </template>
      <template v-else-if="modal === 'explain'">
        <p>
          <b>今日用电与趋势图</b
          ><br />按北京时间统计相邻读数的下降量，跨天按时间分摊。已识别的充值区间、间隔超过 36
          小时的记录不计入。图中的空缺代表数据不足。
        </p>
        <p>
          <b>近 7 日日均</b><br />取昨天及之前 6 天，每天至少覆盖 18 小时，累计至少 3 个有效日才计算平均值。
        </p>
        <p>
          <b>预计可用天数</b
          ><br />按最近一次剩余度数除以日均用电估算，数据过期时隐藏。期间有充值或用电变化时结果会有偏差。
        </p>
      </template>
      <template v-else-if="modal === 'about'">
        <div class="brand"><img src="/logo.svg" alt="" />BUPT<span>Power</span></div>
        <p>北邮宿舍电量监控与提醒 · 非官方项目。充值与实际剩余电量请以学校「宿舍用电」页面为准。</p>
        <p>
          {{
            preview
              ? '当前只展示模拟数据，点击演示模式可以切换室友和测试预警。'
              : '网站仅存储运行所需的成员标识、订阅设置和已授权电量信息。本站不收集学校密码或登录 Cookie。'
          }}
        </p>
        <p>读数和消息保留近 90 天。点击刷新只同步本站记录，不会向电表下发任务。所有时间均为北京时间。</p>
        <button class="secondary" @click="open('explain')"><History :size="17" />了解统计口径</button>
      </template>
      <p class="error" v-if="error" role="alert">{{ error }}</p>
      <p v-if="toast" class="success" role="status">{{ toast }}</p>
    </Dialog>
  </template>
  <div v-if="toast && !modal" role="status" class="toast">
    <Check :size="17" />{{ toast
    }}<button aria-label="关闭提示" class="icon" @click="toast = ''"><X :size="14" /></button>
  </div>
</template>
