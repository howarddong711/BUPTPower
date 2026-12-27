<script setup lang="ts">
import { ref, computed } from 'vue'
import { AlarmClock, BatteryLow, Mail } from '@lucide/vue'
import { api, type Snapshot } from './core'
import { label, type Plan, type Dorm } from './lookup'
import Dialog from './Dialog.vue'
const props = defineProps<{
  data: Snapshot
  room: Dorm
  plan: Plan | null
  privateOnly: boolean
  access: string
}>()
const emit = defineEmits<{ close: []; saved: [string] }>()
const low = ref(props.plan?.low_alert ?? true)
const daily = ref(props.plan ? Boolean(props.plan.daily) : true)
const time = ref(props.plan?.daily || '08:00')
const threshold = ref(props.data.user.threshold)
const email = ref(
  props.data.mail && !!props.data.user.email && (props.plan ? props.data.user.email_on : true),
)
const enabled = computed(() => low.value || daily.value)
const busy = ref(false),
  error = ref('')
async function save() {
  if (busy.value) return
  busy.value = true
  try {
    const value = await api<Plan>('plan', {
      room: props.room,
      enabled: enabled.value,
      low_alert: low.value,
      daily: daily.value ? time.value : null,
      email_on: enabled.value && email.value,
      threshold: low.value ? Number(threshold.value) : props.data.user.threshold,
    })
    emit(
      'saved',
      !enabled.value ? '已暂停提醒' : value.connected ? '提醒计划已生效' : '计划已保存，等待查电服务接入',
    )
  } catch (e) {
    error.value = (e as Error).message
  } finally {
    busy.value = false
  }
}
</script>
<template>
  <Dialog title="提醒设置" @close="emit('close')">
    <form class="stack plan" @submit.prevent="save">
      <div class="info-box">
        <b>{{ label(room) }}</b>
        <p v-if="privateOnly">设备专属读数只在已确认的浏览器显示。此计划需要独立的账号授权后才能发送电量。</p>
        <p v-else-if="!plan?.connected && access === 'waiting'">
          当前校区暂未接入。计划会保留，在获取有效读数前不会发送电量提醒。
        </p>
        <p v-else-if="!plan?.connected && access === 'personal'">
          请先查询本寝电量并勾选自动更新，在学校页面完成授权。
        </p>
        <p v-else-if="!plan?.connected">读取到有效电量后自动启用。如需授权，查询时请勾选自动更新。</p>
        <p v-if="plan && !data.user.subscribed && enabled">保存后会恢复所选提醒。</p>
      </div>
      <div class="row">
        <AlarmClock /><b>每日简报</b>
        <button
          type="button"
          class="switch"
          role="switch"
          aria-label="每日简报"
          :aria-checked="daily"
          :class="{ on: daily }"
          @click="daily = !daily"
        ></button>
      </div>
      <label v-if="daily" class="inline"
        >推送时间（北京时间）<input type="time" v-model="time" required
      /></label>
      <div class="row">
        <BatteryLow /><b>低电量提醒</b>
        <button
          type="button"
          class="switch"
          role="switch"
          aria-label="低电量提醒"
          :aria-checked="low"
          :class="{ on: low }"
          @click="low = !low"
        ></button>
      </div>
      <label v-if="low" class="inline"
        >剩余电量不高于（度）<input
          type="number"
          required
          step="0.1"
          min="0.1"
          max="10000"
          v-model.number="threshold"
      /></label>
      <template v-if="enabled">
        <div v-if="data.mail && data.user.email" class="row">
          <Mail /><b>同时发送到邮箱</b>
          <button
            type="button"
            class="switch"
            role="switch"
            aria-label="邮件推送"
            :aria-checked="email"
            :class="{ on: email }"
            @click="email = !email"
          ></button>
        </div>
        <p class="muted">{{ email ? '站内消息及 ' + data.user.email : '仅接收站内消息' }}</p>
      </template>
      <p v-else class="muted">保存会关闭两种提醒。想保留原来的推送时间，可返回首页点「暂停提醒」。</p>
      <p v-if="error" role="alert" class="error">{{ error }}</p>
      <button :disabled="busy" class="primary" type="submit">
        {{ busy ? '正在保存…' : enabled ? '保存提醒计划' : '暂停提醒' }}
      </button>
    </form>
  </Dialog>
</template>
<style scoped>
.row,
.plan label.inline {
  display: flex;
  align-items: center;
  flex-direction: row;
  gap: 10px;
  font-size: 14px;
}
.row svg {
  width: 19px;
  height: 19px;
  color: var(--blue);
}
.row button,
.inline input {
  margin-left: auto;
}
.plan label.inline {
  font-weight: 500;
  color: var(--muted);
}
.inline input {
  color: #162947;
  width: 120px;
  min-width: 0;
}
.plan p {
  font-size: 13px;
  overflow-wrap: anywhere;
}
</style>
