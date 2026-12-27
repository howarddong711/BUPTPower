<script setup lang="ts">
import { ref, computed, onMounted, onUnmounted } from 'vue'
import { CheckCircle2, CircleAlert, MonitorCheck, RefreshCw, ShieldCheck } from '@lucide/vue'
import Dialog from './Dialog.vue'
import { api, fmt } from './core'
import { messages } from './lookup'

const props = defineProps<{ spent: boolean; loginEnabled: boolean; receipt: boolean }>()
const emit = defineEmits<{ close: []; refresh: [removed: boolean]; read: []; login: [] }>()
type State = { state: string; ref?: string; expires?: number; ready?: boolean }
const status = ref<State>({ state: 'loading' })
const error = ref(''),
  busy = ref(false)
const waiting = computed(() =>
  ['login_window', 'selecting', 'checking', 'monitoring', 'pending'].includes(status.value.state),
)
const approved = computed(() => !['guest', 'pending', 'loading', 'unavailable'].includes(status.value.state))
let poll = 0,
  stopped = false
function schedule() {
  window.clearTimeout(poll)
  if (
    !stopped &&
    !document.hidden &&
    !status.value.ready &&
    (waiting.value || status.value.state === 'login_timeout' || error.value)
  )
    poll = window.setTimeout(() => sync(), error.value ? 15000 : 5000)
}
async function sync(path = '') {
  if (stopped || busy.value) return
  window.clearTimeout(poll)
  busy.value = true
  try {
    const updated = await api<State>('display' + path, path ? {} : undefined)
    if (stopped) return
    const changed = status.value.state !== updated.state
    status.value = updated
    error.value = ''
    if (changed || path)
      emit(
        'refresh',
        path === '/forget' ||
          updated.state === 'guest' ||
          updated.state === 'unavailable' ||
          updated.state === 'finished',
      )
  } catch (e) {
    error.value = (e as Error).message
  } finally {
    busy.value = false
    schedule()
  }
}
function resume() {
  if (document.hidden) window.clearTimeout(poll)
  else void sync()
}
onMounted(() => {
  document.addEventListener('visibilitychange', resume)
  void sync()
})
onUnmounted(() => {
  stopped = true
  window.clearTimeout(poll)
  document.removeEventListener('visibilitychange', resume)
})
</script>
<template>
  <Dialog title="本机查电" @close="emit('close')">
    <div class="device-state" :class="{ ready: status.ready }">
      <MonitorCheck v-if="status.state === 'guest'" :size="23" />
      <CheckCircle2 v-else-if="status.ready" :size="23" />
      <RefreshCw v-else-if="waiting || status.state === 'loading'" :size="20" class="spin" />
      <CircleAlert v-else :size="22" />
      <div>
        <b>{{
          status.ready
            ? '电量已就绪'
            : status.state === 'guest'
              ? '确认这台设备'
              : status.state === 'pending'
                ? '等待确认浏览器'
                : status.state === 'loading'
                  ? '正在检查设备'
                  : approved
                    ? '本浏览器已确认'
                    : '暂时无法读取'
        }}</b>
        <p v-if="status.state === 'guest'">仅用于查看自己已接入的宿舍。提交后，需要由部署者确认本浏览器。</p>
        <p v-else-if="status.state === 'pending'">
          请核对下方申请编号。有效至 {{ fmt(status.expires, 'time') }}，确认后本页自动更新。
        </p>
        <p v-else-if="status.ready">
          {{
            status.state === 'snapshot'
              ? '学校查询已结束，可查看这次的结果。'
              : '可直接查看本宿舍的最新读数。'
          }}
        </p>
        <p v-else-if="status.state !== 'loading'">
          {{
            status.state === 'login_timeout'
              ? '上次登录已超时，等待本次查询开始。'
              : messages[status.state] || '电量服务尚未就绪，请稍后刷新。'
          }}
        </p>
      </div>
    </div>
    <code class="display-code" v-if="status.state === 'pending'">{{ status.ref }}</code>
    <p v-if="error" class="error" role="alert">{{ error }}</p>
    <button
      v-if="status.state === 'guest'"
      type="button"
      class="primary"
      @click="sync('/request')"
      :disabled="busy"
    >
      确认本浏览器
    </button>
    <template v-else-if="status.state !== 'loading'">
      <button
        v-if="status.ready && (!props.spent || props.receipt)"
        type="button"
        class="primary"
        @click="emit('read')"
        :disabled="busy"
      >
        {{ props.receipt ? '查看上次结果' : '查看本次电量' }}
      </button>
      <button
        v-else-if="status.ready && props.loginEnabled"
        type="button"
        class="primary"
        @click="emit('login')"
      >
        登录后继续查询
      </button>
      <p v-else-if="status.ready" class="muted">本浏览器的访客次数已用完。</p>
      <button v-else type="button" class="secondary" @click="sync()" :disabled="busy">
        <RefreshCw :size="15" />刷新状态
      </button>
      <button type="button" class="text-button" @click="sync('/forget')" :disabled="busy">
        {{ status.state === 'pending' ? '取消申请' : '移除此设备' }}
      </button>
    </template>
    <p class="device-help">
      <ShieldCheck :size="16" />读数仅在已确认的浏览器中显示，不写入账号或邮件。刷新状态不会查询学校。
    </p>
  </Dialog>
</template>
<style scoped>
.device-state {
  display: flex;
  align-items: flex-start;
  gap: 12px;
  background: #eff5ff;
  border-radius: 14px;
  padding: 16px;
  color: #214eaa;
}
.device-state svg {
  margin-top: 2px;
}
.device-state.ready {
  background: #e5f8f0;
  color: #087252;
}
.device-state p,
.device-help {
  font-size: 13px;
  line-height: 1.7;
  color: #50637e;
  margin-top: 4px;
}
.device-help {
  display: flex;
  align-items: flex-start;
  gap: 6px;
  color: var(--muted);
}
.device-help svg {
  margin-top: 3px;
}
.display-code {
  display: block;
  text-align: center;
  letter-spacing: 3px;
  font-weight: 700;
  font-size: 20px;
}
</style>
