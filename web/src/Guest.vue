<script setup lang="ts">
import { ref, onUnmounted, onMounted, computed } from 'vue'
import { Bell, Mail, ShieldCheck, Zap, Monitor, RefreshCw, Clock3, Radio } from '@lucide/vue'
import { api, fmt } from './core'
import Campus from './Campus.vue'
import Dialog from './Dialog.vue'

defineProps<{ enabled: boolean; domains: string[] }>()
const emit = defineEmits<{ refresh: [] }>()
type Display = {
  state: string
  ref?: string
  expires?: number
  remaining?: number | null
  observed?: number
  received?: number
  campus?: string
  building?: string
  room?: string
  next_check?: number
  samples?: number
  stale?: boolean
}
const screen = ref<Display>({ state: 'loading' })
const messages: Record<string, string> = {
  loading: '正在读取监控状态',
  guest: '首次使用，确认这台设备',
  pending: '等待确认浏览器',
  login_window: '等待住户完成学校登录',
  login_timeout: '学校登录窗口已过期',
  selecting: '正在自动选择宿舍',
  checking: '正在查询学校电量',
  monitoring: '自动监控中',
  reauth: '学校登录已过期，监控暂停',
  limited: '学校限制查询，监控暂停',
  finished: '本轮监控已结束',
  paused: '监控暂停，请检查数据源',
  unavailable: '暂无可用的监控数据源',
  offline: '查电进程已离线',
  room_unverified: '无法核对房间，已停止查询',
  no_new_result: '未获得新读数，监控暂停',
}
const screenError = ref('')
const requesting = ref(false)
const linked = computed(() => !['loading', 'guest', 'pending'].includes(screen.value.state))
let poll = 0
let generation = 0
async function sync(action = '') {
  const call = ++generation
  if (action) requesting.value = true
  window.clearTimeout(poll)
  try {
    const value = await api<Display>('display' + action, action ? {} : undefined)
    if (call !== generation) return
    screen.value = value
    screenError.value = ''
  } catch (e) {
    if (call === generation) screenError.value = (e as Error).message
  } finally {
    if (call === generation) {
      requesting.value = false
      const state = screen.value.state
      if (state !== 'guest' || screenError.value)
        poll = window.setTimeout(
          () => sync(),
          ['pending', 'selecting', 'checking', 'login_window', 'login_timeout'].includes(state)
            ? 5000
            : 30000,
        )
    }
  }
}
onMounted(() => sync())
onUnmounted(() => {
  generation++
  window.clearTimeout(poll)
})
const showLogin = ref(false)
const email = ref('')
const pin = ref('')
const sent = ref(false)
const error = ref('')
const busy = ref(false)
const cooldown = ref(0)
let timer = 0
onUnmounted(() => window.clearInterval(timer))

function changeEmail() {
  sent.value = false
  error.value = pin.value = ''
}
async function send() {
  if (busy.value || cooldown.value) return
  error.value = ''
  busy.value = true
  try {
    await api('auth/email/send', { email: email.value })
    sent.value = true
    pin.value = ''
    cooldown.value = 60
    window.clearInterval(timer)
    timer = window.setInterval(() => {
      if (--cooldown.value <= 0) window.clearInterval(timer)
    }, 1000)
  } catch (e) {
    error.value = (e as Error).message
  } finally {
    busy.value = false
  }
}
async function submit() {
  if (!sent.value) return send()
  if (busy.value) return
  busy.value = true
  error.value = ''
  try {
    await api('auth/email/verify', { email: email.value, code: pin.value })
    showLogin.value = false
    emit('refresh')
  } catch (e) {
    error.value = (e as Error).message
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <div class="guest">
    <header class="top">
      <div class="guest-width top-line">
        <div class="brand"><img src="/logo.svg" alt="" />BUPT<span>Power</span></div>
        <button v-if="enabled" class="secondary" @click="showLogin = true">
          <Mail :size="16" />邮箱登录
        </button>
        <span v-else class="guest-label"><ShieldCheck :size="16" />仅限已确认设备</span>
      </div>
    </header>
    <main class="guest-width">
      <section class="hero guest-hero">
        <Campus />
        <div class="guest-copy">
          <span
            ><Zap :size="16" />{{
              screen.building ? screen.campus + ' · ' + screen.building + ' · ' + screen.room : '北京邮电大学'
            }}</span
          >
          <template v-if="screen.remaining != null">
            <h1 class="watts">{{ screen.remaining }} <small>度</small></h1>
            <p>{{ screen.stale ? '上次读数已过期' : '剩余电量' }} · {{ fmt(screen.observed) }}</p>
          </template>
          <template v-else>
            <h1>宿舍电量监控</h1>
            <p>{{ linked ? '等待学校返回首条读数' : '后台查电，关掉网页也能更新。' }}</p>
          </template>
        </div>
      </section>
      <section class="panel stack screen" aria-live="polite">
        <div class="section-title">
          <h2>
            <component :is="linked ? Radio : Monitor" :size="20" />{{ messages[screen.state] || '监控暂停' }}
          </h2>
          <button
            v-if="linked || screenError"
            class="icon"
            aria-label="同步最新记录"
            :disabled="requesting"
            @click="sync()"
          >
            <RefreshCw :size="18" />
          </button>
        </div>
        <template v-if="screen.state === 'guest'">
          <p class="muted">
            目前仅对已接入的宿舍开放。确认后，这台浏览器可在 7 天内直接查看本寝最新电量，无需注册或输入密码。
          </p>
          <button class="primary" :disabled="requesting" @click="sync('/request')">申请查看本寝电量</button>
        </template>
        <template v-else-if="screen.state === 'pending'">
          <p class="muted">
            请将下方申请编号交给部署者核实。确认后本页自动显示电量，申请有效至
            {{ fmt(screen.expires, 'time') }}。
          </p>
          <code class="display-code">{{ screen.ref }}</code>
        </template>
        <template v-else-if="linked">
          <p
            v-if="
              screen.state === 'login_timeout' || screen.state === 'reauth' || screen.state === 'login_window'
            "
            class="muted"
          >
            需要住户在服务器私有窗口完成一次学校认证。之后系统会自动选择宿舍并查电。
          </p>
          <div class="read-times">
            <div>
              <Clock3 :size="17" />最近一次采集<b>{{ fmt(screen.received) }}</b>
            </div>
            <div>
              <RefreshCw :size="17" />下次计划查询<b>{{ fmt(screen.next_check) }}</b>
            </div>
          </div>
          <p class="muted" v-if="screen.samples">
            已取得 {{ screen.samples }} 条读数。刷新只同步服务器记录。
          </p>
        </template>
        <p v-if="screenError" role="alert" class="error">{{ screenError }}</p>
        <button
          v-if="linked || screen.state === 'pending'"
          class="text-button"
          :disabled="requesting"
          @click="sync('/forget')"
        >
          {{ linked ? '移除此设备' : '取消申请' }}
        </button>
      </section>
      <section class="panel guest-subscribe">
        <Bell :size="21" />
        <div>
          <h2>低电量提醒</h2>
          <p class="muted">
            {{ enabled ? '使用邮箱登录，核验住宿关系后即可设置提醒。' : '邮件订阅暂未开放。' }}
          </p>
        </div>
        <button v-if="enabled" class="secondary" @click="showLogin = true">登录并订阅</button>
      </section>
      <footer>
        <span>非官方项目 · 电量以学校页面为准</span
        ><a href="https://github.com/howarddong711/BUPTPower" target="_blank" rel="noopener noreferrer"
          >GitHub</a
        >
      </footer>
    </main>
    <Dialog v-if="enabled && showLogin" title="邮箱登录" @close="showLogin = false">
      <form class="stack" @submit.prevent="submit">
        <label
          >邮箱地址<input
            type="email"
            v-model.trim="email"
            required
            autocomplete="email"
            :readonly="sent || busy"
            :placeholder="'name@' + domains[0]"
        /></label>
        <p v-if="!sent" class="muted">支持 {{ domains.join('、') }} 邮箱。首次验证后自动注册。</p>
        <template v-else>
          <label
            >验证码<input
              type="text"
              v-model.trim="pin"
              required
              autocomplete="one-time-code"
              inputmode="numeric"
              pattern="[0-9]{6}"
              maxlength="6"
              placeholder="输入 6 位验证码"
          /></label>
          <p class="muted">验证码已发出，10 分钟内有效。请在当前浏览器完成登录。</p>
          <div class="section-title">
            <button type="button" class="text-button" :disabled="busy" @click="changeEmail">换个邮箱</button>
            <button type="button" class="text-button" :disabled="busy || cooldown > 0" @click="send">
              {{ cooldown ? cooldown + ' 秒后重发' : '重新发送' }}
            </button>
          </div>
        </template>
        <p v-if="error" class="error" role="alert">{{ error }}</p>
        <button type="submit" class="primary" :disabled="busy || (!sent && cooldown > 0)">
          {{ busy ? '请稍候…' : sent ? '登录并继续' : cooldown ? cooldown + ' 秒后可发送' : '发送验证码' }}
        </button>
      </form>
    </Dialog>
  </div>
</template>

<style scoped>
.guest-width {
  width: min(880px, 92%);
  margin: auto;
}
.top-line,
.guest footer {
  justify-content: space-between;
}
.guest-label {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  color: var(--muted);
  font-size: 13px;
}
.guest-hero {
  margin: 32px 0 20px;
  min-height: 210px;
  display: flex;
  align-items: center;
}
.guest-hero .campus {
  width: 55%;
}
.guest-copy {
  position: relative;
  max-width: 57%;
}
.guest-copy span {
  display: inline-flex;
  gap: 6px;
  align-items: center;
  font-size: 13px;
  letter-spacing: 2px;
}
.guest-copy h1 {
  font-size: 36px;
  line-height: 1.4;
  margin: 12px 0 6px;
  color: white;
}
.guest-copy p {
  color: #eef5ff;
}
.screen h2,
.read-times > div {
  display: flex;
  gap: 9px;
  align-items: center;
}
.screen h2 {
  font-size: 18px;
}
.screen svg,
.read-times svg {
  color: var(--blue);
}
.screen .primary {
  align-self: flex-start;
}
.screen .text-button {
  align-self: flex-start;
  font-size: 13px;
}
.guest-copy .watts {
  font-size: 54px;
}
.watts small {
  color: white;
  font-size: 20px;
}
.read-times {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 12px;
}
.read-times > div {
  padding: 14px;
  background: #f4f7ff;
  border-radius: 10px;
  color: var(--muted);
  flex-wrap: wrap;
}
.read-times b {
  margin-left: auto;
  color: #152440;
}
.guest-subscribe {
  display: flex;
  gap: 15px;
  align-items: center;
  margin-top: 20px;
  padding-block: 20px;
}
.guest-subscribe svg {
  color: var(--blue);
}
.guest-subscribe button {
  margin-left: auto;
  flex-shrink: 0;
}
.guest-subscribe h2 {
  font-size: 16px;
}
.guest-subscribe p {
  font-size: 13px;
  margin-top: 3px;
}
@media (max-width: 700px) {
  .read-times {
    grid-template-columns: 1fr;
    gap: 14px;
  }
  .guest-hero {
    min-height: 156px;
    margin: 18px 0 14px;
    padding: 20px;
  }
  .guest-copy span {
    font-size: 11px;
    letter-spacing: 1px;
  }
  .guest-copy h1 {
    font-size: clamp(20px, 5.8vw, 28px);
    margin: 8px 0 4px;
  }
  .guest-copy .watts {
    font-size: 32px;
  }
  .screen .primary {
    width: 100%;
  }
  .guest-copy p {
    font-size: 12px;
  }
  .guest-hero .campus {
    height: auto;
    width: 53%;
    right: -6%;
  }
  .screen {
    gap: 12px;
  }
  .guest-subscribe {
    margin-top: 14px;
    gap: 10px;
    flex-wrap: wrap;
  }
  .guest-subscribe div {
    flex: 1;
  }
  .guest-subscribe button {
    width: 100%;
  }
}
</style>
