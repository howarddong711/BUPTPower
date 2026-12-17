<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { BellRing, ChevronRight, Mail, Users, MonitorCog, Minus, Plus, MessageSquareText } from '@lucide/vue'
import { api, type Snapshot, type Modal } from './core'
const props = defineProps<{ data: Snapshot; compact?: boolean }>()
const emit = defineEmits<{ saved: [string]; open: [Modal]; more: [] }>()
const threshold = ref(props.data.user.threshold)
const enabled = ref(props.data.user.subscribed)
const email = ref(props.data.user.email_on)
const saving = ref(false),
  error = ref('')
const updated = computed(
  () =>
    threshold.value !== props.data.user.threshold ||
    enabled.value !== props.data.user.subscribed ||
    email.value !== props.data.user.email_on,
)
watch(
  [
    () => props.data.user.email_on,
    () => props.data.user.nickname,
    () => props.data.user.threshold,
    () => props.data.user.subscribed,
  ],
  () => {
    email.value = props.data.user.email_on
    enabled.value = props.data.user.subscribed
    threshold.value = props.data.user.threshold
  },
)
function toggle() {
  enabled.value = !enabled.value
  void save()
}
async function save() {
  if (saving.value) return
  saving.value = true
  error.value = ''
  try {
    await api('preferences', {
      threshold: Number(threshold.value),
      subscribed: enabled.value,
      email_on: email.value,
    })
    emit('saved', enabled.value ? '个人提醒设置已保存' : '你已暂停提醒')
  } catch (e) {
    if (props.compact) enabled.value = props.data.user.subscribed
    error.value = (e as Error).message
  } finally {
    saving.value = false
  }
}
</script>
<template>
  <div :class="compact ? 'compact' : 'settings-grid'">
    <form class="panel prefs" @submit.prevent="save">
      <header class="section-title">
        <h2>低电量提醒</h2>
        <button v-if="compact" type="button" class="text-button" @click="$emit('more')">
          设置 <ChevronRight :size="16" />
        </button>
        <button
          v-else
          type="button"
          class="switch"
          :class="{ on: enabled }"
          role="switch"
          aria-label="接收低电量提醒"
          :aria-checked="enabled"
          @click="enabled = !enabled"
        ></button>
      </header>
      <template v-if="compact">
        <div class="reminder">
          <div class="reminder-icon"><BellRing :size="21" /></div>
          <div>
            <b>{{ data.user.subscribed ? '已开启提醒' : '已暂停提醒' }}</b>
            <p>
              {{
                data.user.subscribed
                  ? '剩余电量 ≤ ' + data.user.threshold + ' 度时通知我'
                  : '可在设置中重新订阅'
              }}
            </p>
          </div>
          <button
            type="button"
            class="switch"
            :class="{ on: enabled }"
            role="switch"
            aria-label="接收低电量提醒"
            :disabled="saving"
            :aria-checked="enabled"
            @click="toggle"
          ></button>
        </div>
        <button class="detail-row" type="button" @click="$emit('more')">
          <Mail :size="18" />通知方式<span>{{ data.user.email_on ? '站内消息、邮件' : '站内消息' }}</span
          ><ChevronRight :size="15" />
        </button>
        <button class="detail-row" type="button" @click="$emit('open', 'source')">
          <Users :size="18" />同寝订阅<span>{{ data.room?.subscribers }} 人</span><ChevronRight :size="15" />
        </button>
        <button class="detail-row" type="button" @click="$emit('open', 'source')">
          <MonitorCog :size="18" />更新方式<span :class="{ green: data.room?.automatic }"
            ><i class="dot" />{{
              data.mode === 'demo'
                ? '演示数据'
                : data.room?.state === 'limited'
                  ? '查询受限'
                  : data.room?.automatic
                    ? '自动更新'
                    : '网页记录'
            }}</span
          ><ChevronRight :size="15" />
        </button>
      </template>
      <div v-else class="stack">
        <p class="muted">
          {{
            enabled
              ? '首次降到阈值及以下时提醒一次。电量重新超过阈值时通知恢复。'
              : '只暂停你的提醒。其他室友的订阅不受影响。'
          }}
        </p>
        <div class="stepper">
          <button
            type="button"
            aria-label="减少一度"
            class="secondary icon"
            @click="threshold = Math.max(0.1, +((Number(threshold) || 0) - 1).toFixed(1))"
          >
            <Minus :size="20" />
          </button>
          <div>
            <input
              aria-label="电量提醒阈值"
              type="number"
              required
              min="0.1"
              step="0.1"
              max="10000"
              v-model.number="threshold"
            />
            度
          </div>
          <button
            type="button"
            aria-label="增加一度"
            class="secondary icon"
            @click="threshold = Math.min(10000, +((Number(threshold) || 0) + 1).toFixed(1))"
          >
            <Plus :size="20" />
          </button>
        </div>
        <div class="presets">
          <button
            type="button"
            class="secondary"
            v-for="v in [5, 10, 15, 20]"
            :key="v"
            :class="{ chosen: v === threshold }"
            @click="threshold = v"
          >
            {{ v }} 度
          </button>
        </div>
        <div class="channel">
          <MessageSquareText :size="20" />
          <div>
            <b>站内消息</b>
            <p>点击顶部铃铛查看</p>
          </div>
          <span>{{ enabled ? '已开启' : '已暂停' }}</span>
        </div>
        <div class="channel">
          <Mail :size="20" />
          <div>
            <b>邮件提醒</b>
            <p>
              {{
                data.user.email ||
                (data.mode === 'demo'
                  ? '演示模式不会发送邮件'
                  : data.mail
                    ? '验证后可用'
                    : '部署者尚未配置 SMTP')
              }}
            </p>
          </div>
          <button
            v-if="data.user.email"
            type="button"
            class="switch"
            :class="{ on: email }"
            :aria-checked="email"
            role="switch"
            aria-label="开启邮件"
            @click="email = !email"
          ></button>
          <button v-else-if="data.mail" type="button" class="text-button" @click="$emit('open', 'email')">
            验证邮箱
          </button>
        </div>
        <button type="button" v-if="data.user.email" class="text-button" @click="$emit('open', 'email')">
          更换收件邮箱
        </button>
        <button type="submit" class="primary" :disabled="saving || !updated">
          {{ saving ? '保存中…' : '保存设置' }}
        </button>
      </div>
      <p v-if="error" class="error" role="alert">{{ error }}</p>
    </form>
    <div v-if="!compact" class="panel stack setting-info">
      <h2>宿舍与电量</h2>
      <div class="channel">
        <Users :size="20" />
        <div>
          <b>{{ data.room?.campus }}校区 · {{ data.room?.building }} {{ data.room?.number }}</b>
          <p>当前 {{ data.room?.subscribers }} 人订阅，提醒阈值各自独立。</p>
        </div>
      </div>
      <div class="channel">
        <MonitorCog :size="20" />
        <div>
          <b>{{
            data.mode === 'demo' ? '演示数据' : data.room?.automatic ? '服务器自动更新' : '网页记录'
          }}</b>
          <p>
            {{
              data.mode === 'demo'
                ? '体验同寝订阅和电量变化。'
                : data.room?.automatic
                  ? '每个周期只查一次，同寝共享读数。'
                  : '在学校页面查询后，粘贴结果或填写剩余度数。'
            }}
          </p>
        </div>
      </div>
      <button type="button" class="secondary" @click="$emit('open', 'source')">查看更新方式</button>
      <button
        type="button"
        v-if="data.mode !== 'demo'"
        class="text-button danger"
        @click="$emit('open', 'leave')"
      >
        解除绑定并删除账号
      </button>
    </div>
  </div>
</template>
