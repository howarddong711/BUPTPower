<script setup lang="ts">
import { ref, onUnmounted } from 'vue'
import { api } from './core'
import Dialog from './Dialog.vue'

defineProps<{ domains: string[] }>()
const emit = defineEmits<{ refresh: []; close: [] }>()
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
    emit('refresh')
  } catch (e) {
    error.value = (e as Error).message
  } finally {
    busy.value = false
  }
}
</script>
<template>
  <Dialog title="登录 BUPTPower" @close="emit('close')">
    <p class="muted">用北邮邮箱登录本站，可多次查询并接收定时提醒。查电需要的学校认证单独进行。</p>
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
</template>
