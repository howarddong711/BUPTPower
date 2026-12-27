<script setup lang="ts">
import { computed, ref } from 'vue'
import { ChevronRight, LoaderCircle, ShieldCheck } from '@lucide/vue'
import { api, fmt } from './core'
import type { QueryInfo } from './lookup'
import Dialog from './Dialog.vue'
const props = defineProps<{
  service: NonNullable<QueryInfo['school']>
  now: number
  disabled: boolean
  mail: boolean
  signedIn: boolean
}>()
const emit = defineEmits<{ leaving: []; refreshed: []; email: [] }>()
const state = computed(() =>
  props.service.state === 'verified' && (props.service.expires || 0) <= props.now
    ? 'available'
    : props.service.state,
)
const info = ref(false)
const busy = ref(false)
const error = ref('')
async function open() {
  if (busy.value || props.disabled) return
  if (state.value !== 'available') {
    info.value = true
    return
  }
  error.value = ''
  busy.value = true
  try {
    const { url } = await api<{ url: string }>('auth/school', {})
    emit('leaving')
    location.assign(url)
  } catch (e) {
    busy.value = false
    error.value = (e as Error).message
  }
}
function switchToEmail() {
  info.value = false
  emit('email')
}
async function disconnect() {
  if (busy.value) return
  error.value = ''
  busy.value = true
  try {
    await api('auth/school/forget', {})
    info.value = false
    emit('refreshed')
  } catch (e) {
    error.value = (e as Error).message
  } finally {
    busy.value = false
  }
}
</script>
<template>
  <button class="school-entry" type="button" :class="state" :disabled="busy || disabled" @click="open">
    <LoaderCircle class="spin" v-if="busy" :size="17" /><ShieldCheck v-else :size="17" />
    <span>北邮统一认证</span>
    <small>{{ state === 'pending' ? '暂未开通' : state === 'verified' ? '已验证' : '前往登录' }}</small>
    <ChevronRight :size="15" />
  </button>
  <p class="error" v-if="error && !info" role="alert">{{ error }}</p>
  <Dialog v-if="info" title="北邮统一认证" @close="info = false">
    <template v-if="state === 'pending'">
      <div class="info-box">
        <b>暂未开通</b>
        <p>北邮暂未允许 BUPTPower 接收登录结果。目前无法通过统一认证或微信扫码返回本站查电。</p>
      </div>
      <p>接入后，登录和扫码都在学校页面完成。本站不会要求输入学校密码。</p>
      <p v-if="mail">邮箱登录可管理提醒计划。接通查电服务后，才会发送电量提醒。</p>
      <button v-if="mail && !signedIn" type="button" class="secondary" @click="switchToEmail">
        使用邮箱登录
      </button>
    </template>
    <template v-else>
      <div class="info-box">
        <b>已通过北邮身份验证</b>
        <p>在本站有效至 {{ fmt(service.expires, 'time') }}。此状态只证明身份，查电还需对应宿舍的读取权限。</p>
      </div>
      <p>清除后，学校网站的登录和 BUPTPower 的邮箱账号保持不变。</p>
      <button class="secondary" type="button" :disabled="busy" @click="disconnect">清除本站认证状态</button>
    </template>
    <p v-if="error" class="error" role="alert">{{ error }}</p>
  </Dialog>
</template>
<style scoped>
.school-entry {
  width: 100%;
  margin: 13px 0 0;
  min-height: 41px;
  padding: 8px 12px;
  border-radius: 11px;
  border: 1px solid #dae4f6;
  display: flex;
  align-items: center;
  justify-content: flex-start;
  text-align: left;
  color: var(--blue);
  background: #f8fbff;
  gap: 7px;
  font-weight: 600;
  font-size: 14px;
}
.school-entry small {
  margin-left: auto;
  font-weight: 500;
  font-size: 13px;
}
.school-entry.pending {
  color: #475e80;
}
.school-entry.pending small {
  color: #876035;
}
.school-entry.verified {
  color: #047a63;
  background: #f1fbf8;
  border-color: #cdece1;
}
.school-entry:hover {
  background: #eaf2ff;
}
</style>
