<script setup lang="ts">
import { computed, nextTick, onMounted, onUnmounted, ref } from 'vue'
import { ArrowRight, LoaderCircle, Mail, MailCheck } from '@lucide/vue'
import { api, ApiError } from './core'
import Dialog from './Dialog.vue'

const props = defineProps<{ domains: string[] }>()
const emit = defineEmits<{ refresh: []; close: [] }>()
const email = ref(''),
  pin = ref(''),
  error = ref('')
const addressInput = ref<HTMLInputElement>(),
  codeInput = ref<HTMLInputElement>()
const busy = ref(false),
  sent = ref(false)
const time = ref(Date.now()),
  expires = ref(0)
const cooldowns = ref(new Map<string, number>())
const address = computed(() => email.value.trim().toLowerCase())
const selected = computed(() => (address.value.includes('@') ? address.value.split('@').at(-1) : ''))
const supported = computed(() => props.domains.includes(selected.value || ''))
const seconds = (t: number) => Math.max(0, Math.ceil((t - time.value) / 1000))
const cooldown = computed(() => seconds(cooldowns.value.get(address.value) || 0))
const remaining = computed(() => seconds(expires.value))
const validFor = computed(
  () =>
    Math.floor(remaining.value / 60) + ' 分 ' + (remaining.value % 60).toString().padStart(2, '0') + ' 秒',
)
const pendingKey = 'bp-pending-email'
const previousAddress = ref('')
let timer = 0
let disposed = false

// Only a temporary address and two timestamps survive a tab refresh.
// The one-time code stays in memory and the proof cookie is HttpOnly.
function remember() {
  try {
    if (!sent.value || expires.value <= Date.now()) sessionStorage.removeItem(pendingKey)
    else
      sessionStorage.setItem(
        pendingKey,
        JSON.stringify({
          email: address.value,
          expires: expires.value,
          retry: cooldowns.value.get(address.value),
        }),
      )
  } catch {
    /* Storage can be disabled; live verification still works. */
  }
}
function restore() {
  try {
    const value = JSON.parse(sessionStorage.getItem(pendingKey) || 'null')
    if (
      value &&
      typeof value.email === 'string' &&
      typeof value.expires === 'number' &&
      value.expires > time.value &&
      value.expires <= time.value + 600000 &&
      props.domains.includes(value.email.split('@')[1])
    ) {
      email.value = value.email
      expires.value = value.expires
      if (typeof value.retry === 'number') cooldowns.value.set(value.email, value.retry)
      sent.value = true
    } else sessionStorage.removeItem(pendingKey)
  } catch {
    /* Use an empty form. */
  }
}
onMounted(async () => {
  restore()
  timer = window.setInterval(() => {
    time.value = Date.now()
    if (sent.value && expires.value && remaining.value === 0) {
      expires.value = 0
      pin.value = ''
      remember()
    }
  }, 1000)
  await nextTick()
  ;(sent.value ? codeInput : addressInput).value?.focus()
})
onUnmounted(() => {
  disposed = true
  window.clearInterval(timer)
})
async function suffix(domain: string) {
  const name = address.value.split('@')[0]
  email.value = name + '@' + domain
  error.value = ''
  await nextTick()
  addressInput.value?.focus()
  const caret = name ? email.value.length : 0
  addressInput.value?.setSelectionRange(caret, caret)
}
async function changeEmail() {
  sent.value = false
  error.value = pin.value = ''
  previousAddress.value = address.value
  remember()
  await nextTick()
  addressInput.value?.focus()
  addressInput.value?.select()
}
async function resumeCode() {
  if (busy.value || !remaining.value || previousAddress.value !== address.value) return
  sent.value = true
  error.value = ''
  remember()
  await nextTick()
  codeInput.value?.focus()
}
async function send() {
  if (busy.value || cooldown.value) return
  const target = address.value
  if (!/^[^\s@<>]+@[^\s@<>]+$/.test(target)) {
    error.value = '请填写完整的邮箱地址。'
    addressInput.value?.focus()
    return
  }
  if (!supported.value) {
    error.value = '暂不支持这个邮箱，请从下方选择邮箱后缀。'
    addressInput.value?.focus()
    return
  }
  busy.value = true
  error.value = ''
  try {
    const reply = await api<{ expires_in: number; resend_in: number }>('auth/email/send', { email: target })
    email.value = target
    previousAddress.value = ''
    pin.value = ''
    sent.value = true
    time.value = Date.now()
    expires.value = time.value + reply.expires_in * 1000
    cooldowns.value.set(target, time.value + reply.resend_in * 1000)
    remember()
    await nextTick()
    if (!disposed) codeInput.value?.focus()
  } catch (e) {
    if (e instanceof ApiError && e.retryAfter > 0)
      cooldowns.value.set(target, Date.now() + e.retryAfter * 1000)
    error.value = (e as Error).message
  } finally {
    busy.value = false
  }
}
function inputPin(event: Event) {
  const element = event.target as HTMLInputElement
  pin.value = element.value.replace(/[^0-9]/g, '').slice(0, 6)
  element.value = pin.value
  error.value = ''
}
async function submit() {
  if (!sent.value) return send()
  if (busy.value || remaining.value === 0 || pin.value.length !== 6) return
  busy.value = true
  error.value = ''
  try {
    await api('auth/email/verify', { email: address.value, code: pin.value })
    pin.value = ''
    sent.value = false
    remember()
    emit('refresh')
  } catch (e) {
    error.value = (e as Error).message
    codeInput.value?.select()
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <Dialog :title="sent ? '验证邮箱' : '登录 BUPTPower'" @close="emit('close')">
    <form class="stack login" @submit.prevent="submit">
      <template v-if="!sent">
        <p class="muted">登录后可多次查询电量、设置每日简报和低电量提醒。首次验证通过后自动注册。</p>
        <label for="account-email">邮箱地址</label>
        <div class="mail-input">
          <Mail :size="18" />
          <input
            id="account-email"
            ref="addressInput"
            type="text"
            v-model="email"
            maxlength="254"
            autocomplete="email"
            autocapitalize="off"
            inputmode="email"
            :spellcheck="false"
            placeholder="输入邮箱地址"
            :readonly="busy"
            @input="error = ''"
            required
          />
        </div>
        <div class="domains" role="group" aria-label="支持的邮箱后缀">
          <button
            type="button"
            v-for="domain in domains"
            :key="domain"
            :aria-pressed="selected === domain"
            :disabled="busy"
            @click="suffix(domain)"
          >
            @{{ domain }}
          </button>
        </div>
        <button
          v-if="previousAddress === address && remaining"
          type="button"
          class="text-button"
          :disabled="busy"
          @click="resumeCode"
        >
          返回填写已收到的验证码
        </button>
      </template>
      <template v-else>
        <div class="recipient">
          <MailCheck :size="20" />
          <div>
            <small>验证码已发送至</small><b>{{ address }}</b>
          </div>
          <button class="text-button" type="button" :disabled="busy" @click="changeEmail">换个邮箱</button>
        </div>
        <label for="login-code">验证码</label>
        <input
          id="login-code"
          ref="codeInput"
          class="code"
          type="text"
          :value="pin"
          @input="inputPin"
          aria-describedby="code-time"
          autocomplete="one-time-code"
          inputmode="numeric"
          pattern="[0-9]{6}"
          required
          :readonly="busy || !remaining"
          placeholder="6 位数字"
        />
        <div class="code-actions">
          <small id="code-time">{{ remaining ? '有效期还剩 ' + validFor : '验证码已过期' }}</small>
          <button type="button" class="text-button" :disabled="busy || cooldown > 0" @click="send">
            {{ cooldown ? cooldown + ' 秒后重发' : '重新发送' }}
          </button>
        </div>
      </template>
      <p v-if="error" class="error" role="alert">{{ error }}</p>
      <button
        type="submit"
        class="primary"
        :disabled="busy || (sent ? !remaining || pin.length !== 6 : cooldown > 0)"
      >
        <LoaderCircle v-if="busy" class="spin" :size="17" />
        {{ busy ? '请稍候…' : sent ? '登录并继续' : cooldown ? cooldown + ' 秒后可发送' : '发送验证码' }}
        <ArrowRight v-if="!busy" :size="17" />
      </button>
      <p class="footnote">
        {{
          sent
            ? '请在当前浏览器输入最新验证码。没收到时可检查垃圾邮件。'
            : '邮箱用于本站登录。查电需要的北邮认证单独进行。'
        }}
      </p>
    </form>
  </Dialog>
</template>

<style scoped>
.login .muted,
.login .footnote {
  color: var(--muted);
  font-size: 13px;
  line-height: 1.7;
}
.login label {
  display: block;
  flex: 0 0 auto;
  font-weight: 600;
  margin-bottom: -7px;
}
.mail-input {
  position: relative;
}
.mail-input svg {
  position: absolute;
  left: 14px;
  top: 15px;
  color: #6c80a1;
}
.mail-input input {
  padding-left: 41px;
  height: 48px;
  font-size: 16px;
}
.domains {
  display: flex;
  gap: 7px;
  flex-wrap: wrap;
  margin: -1px 0 5px;
}
.domains button {
  background: #f5f8fe;
  border-radius: 8px;
  padding: 6px 10px;
  min-height: 33px;
  color: #4b6082;
  font-size: 13px;
  font-weight: 600;
  border: 1px solid #e4ebf7;
  overflow-wrap: anywhere;
}
.domains button:hover,
.domains button[aria-pressed='true'] {
  color: #184ebb;
  border-color: #9abafc;
  background: #eaf1ff;
}
.login .primary {
  min-height: 46px;
  font-size: 15px;
}
.recipient {
  background: #f1f6ff;
  padding: 12px 14px;
  border-radius: 12px;
  display: flex;
  align-items: center;
  gap: 10px;
  color: var(--blue);
}
.recipient b {
  display: block;
  overflow-wrap: anywhere;
  color: #163556;
}
.recipient div {
  min-width: 0;
}
.recipient button {
  margin-left: auto;
  flex: none;
}
.code-actions {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
}
.login input.code {
  text-align: center;
  letter-spacing: 8px;
  padding-left: 20px;
  font-size: 24px;
  line-height: 1.4;
  font-weight: 700;
  font-variant-numeric: tabular-nums;
  color: #18376d;
}
.code::placeholder {
  letter-spacing: 2px;
  font-size: 16px;
  color: #8495b1;
  font-weight: 500;
}
.login .footnote {
  text-align: center;
  font-size: 12px;
}
.login .error {
  font-size: 13px;
  color: var(--danger);
}
@media (max-width: 360px) {
  .domains button {
    font-size: 12px;
    padding: 5px 7px;
  }
  .recipient {
    gap: 7px;
    padding: 10px;
  }
  .recipient svg {
    display: none;
  }
  .code-actions {
    font-size: 12px;
  }
}
</style>
