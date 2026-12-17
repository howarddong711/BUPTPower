<script setup lang="ts">
import { ref, onUnmounted } from 'vue'
import { ArrowUpRight, Bell, ClipboardPaste, Mail, ShieldCheck, X, Zap } from '@lucide/vue'
import { api, parseBill, schoolPage } from './core'
import Campus from './Campus.vue'
import Dialog from './Dialog.vue'

defineProps<{ enabled: boolean; domains: string[] }>()
const emit = defineEmits<{ refresh: [] }>()
const campus = ref('西土城')
const result = ref<ReturnType<typeof parseBill> | null>(null)
const pasteError = ref('')
const showLogin = ref(false)
const email = ref('')
const pin = ref('')
const sent = ref(false)
const error = ref('')
const busy = ref(false)
const cooldown = ref(0)
let timer = 0
onUnmounted(() => window.clearInterval(timer))

function selectCampus(v: string) {
  campus.value = v
  clear()
}
function clear() {
  result.value = null
  pasteError.value = ''
}
function paste(e: ClipboardEvent) {
  clear()
  try {
    result.value = parseBill(e.clipboardData?.getData('text/plain') || '')
  } catch (e) {
    pasteError.value = (e as Error).message
  }
}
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
        <span v-else class="guest-label"><ShieldCheck :size="16" />无需本站账号</span>
      </div>
    </header>
    <main class="guest-width">
      <section class="hero guest-hero">
        <Campus />
        <div class="guest-copy">
          <span><Zap :size="16" />北京邮电大学</span>
          <h1>宿舍电量查询</h1>
          <p>学校查电，结果可粘贴识别。</p>
        </div>
      </section>
      <div class="guest-panels">
        <section class="panel stack">
          <h2>选择校区</h2>
          <div class="chooser" aria-label="校区" role="group">
            <button
              v-for="v in ['西土城', '沙河']"
              :key="v"
              :aria-pressed="campus === v"
              @click="selectCampus(v)"
            >
              {{ v }}
            </button>
          </div>
          <template v-if="campus === '西土城'">
            <p class="muted">在学校页面选择公寓、楼层和宿舍，点击「查询」。学校可能要求统一认证。</p>
            <a class="primary" :href="schoolPage" target="_blank" rel="noopener noreferrer"
              >去学校查电 <ArrowUpRight :size="18"
            /></a>
            <p class="muted small">学 13、学 29 请用企业微信「公寓电费充值」。</p>
          </template>
          <template v-else>
            <p class="muted">打开北邮企业微信，选择「宿舍用电」中的「电量查询」，按学校页面提示选择宿舍。</p>
            <a
              class="primary"
              href="https://hq.bupt.edu.cn/info/1006/1105.htm"
              target="_blank"
              rel="noopener noreferrer"
              >查看学校用电指南 <ArrowUpRight :size="18"
            /></a>
            <p class="muted small">沙河新版平台请以所在公寓通知的入口为准。</p>
          </template>
        </section>
        <section class="panel stack">
          <div class="section-title">
            <h2>查看查询结果</h2>
            <span class="guest-label">可选</span>
          </div>
          <template v-if="!result">
            <p class="muted">复制学校结果中包含「剩余电量」的文字，粘贴到下方识别度数和更新时间。</p>
            <label class="paste-zone">
              <ClipboardPaste :size="25" />
              <input
                type="text"
                aria-label="粘贴查电结果"
                placeholder="在这里粘贴查询结果"
                autocomplete="off"
                spellcheck="false"
                @paste.prevent="paste"
                @beforeinput.prevent
                @drop.prevent
              />
            </label>
            <p role="alert" v-if="pasteError" class="error">{{ pasteError }}</p>
          </template>
          <div v-else class="guest-reading" aria-live="polite">
            <button class="icon" aria-label="清除读数" @click="clear"><X :size="18" /></button>
            <span>剩余电量</span>
            <div>
              <strong>{{ result.amount }}</strong> 度
            </div>
            <p>{{ result.stamp ? '学校更新时间 ' + result.stamp.replace('T', ' ') : '未提供更新时间' }}</p>
          </div>
          <span class="secure"><ShieldCheck :size="15" />仅在当前页面识别，关闭后清除</span>
        </section>
      </div>
      <section class="panel guest-subscribe">
        <Bell :size="21" />
        <div>
          <h2>低电量提醒</h2>
          <p class="muted">
            {{ enabled ? '使用邮箱登录，核验住宿关系后即可设置提醒。' : '邮件订阅暂未开放，查电无需注册。' }}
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
.guest-panels {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 20px;
}
.guest-panels h2 {
  font-size: 18px;
}
.chooser {
  display: flex;
  padding: 4px;
  background: #f0f4fa;
  border-radius: 12px;
}
.chooser button {
  flex: 1;
  border-radius: 9px;
  min-height: 37px;
  color: var(--muted);
}
.chooser button[aria-pressed='true'] {
  background: white;
  color: var(--blue);
  box-shadow: 0 2px 6px #21396812;
  font-weight: 700;
}
.guest-panels .paste-zone {
  position: relative;
  justify-content: center;
  align-items: center;
  min-height: 110px;
  color: var(--blue);
  border: 1px dashed #a3bdf9;
  background: #f6f9ff;
  border-radius: 12px;
}
.paste-zone svg {
  margin-bottom: 28px;
}
.paste-zone input {
  position: absolute;
  inset: 0;
  height: 100%;
  padding: 40px 0 0;
  text-align: center;
  background: transparent;
  border: 0;
  cursor: text;
}
.paste-zone input::placeholder {
  color: #45628c;
  font-size: 14px;
}
.guest-reading {
  position: relative;
  flex: 1;
  background: #f3f8ff;
  border-radius: 12px;
  padding: 18px;
  color: var(--muted);
}
.guest-reading .icon {
  position: absolute;
  top: 12px;
  right: 12px;
}
.guest-reading strong {
  font-size: 40px;
  font-weight: 800;
  color: var(--blue);
}
.guest-reading p {
  font-size: 13px;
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
  .guest-panels {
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
  .guest-copy p {
    font-size: 12px;
  }
  .guest-hero .campus {
    height: auto;
    width: 53%;
    right: -6%;
  }
  .guest-panels .stack {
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
