<script setup lang="ts">
import { ref } from 'vue'
import { api, fmt, type Snapshot, type Modal } from './core'
defineProps<{ data: Snapshot }>()
const emit = defineEmits<{ open: [Modal]; saved: [string] }>()
const busy = ref(false),
  error = ref('')
async function action(kind: 'start' | 'revoke' | 'resume') {
  busy.value = true
  error.value = ''
  try {
    const result = await api<{ url?: string }>('meter/' + kind, {})
    if (kind === 'start' && result.url) location.assign(result.url)
    else emit('saved', kind === 'resume' ? '已恢复查询' : '已删除本站保存的授权')
  } catch (e) {
    error.value = (e as Error).message
  } finally {
    busy.value = false
  }
}
</script>
<template>
  <div class="info-box">
    <b>{{ data.room?.campus }} · {{ data.room?.building }} {{ data.room?.number }}</b>
    <p>{{ data.room?.subscribers }} 人订阅 · 共享读数，提醒线独立设置</p>
  </div>
  <p v-if="data.mode === 'demo'">演示模式使用模拟读数，不会访问学校。</p>
  <template v-else-if="data.room">
    <p v-if="data.room.issue" class="error">{{ data.room.issue }}</p>
    <template v-if="data.room.automatic">
      <b>服务器自动更新</b>
      <p>每 {{ data.interval / 60 }} 分钟最多查询一次。关闭网页后仍可更新。刷新页面只会同步已保存的读数。</p>
      <p v-if="data.room.next_due" class="muted">最早下次查询 {{ fmt(data.room.next_due, 'full') }}</p>
      <button
        v-if="data.room.state === 'limited' && data.room.authorized"
        class="secondary"
        :disabled="busy || data.room.next_due > data.server_time"
        @click="action('resume')"
      >
        已确认限额恢复，继续查询
      </button>
    </template>
    <template v-else>
      <b>网页记录</b>
      <p>
        {{
          data.room.can_authorize ? '尚未启动自动查电。' : '本站还没有接入学校的自动查电服务。'
        }}
        同寝一人记录即可，保存时检查每个人的提醒线。
      </p>
      <button class="primary" @click="emit('open', 'entry')">查询并记录电量</button>
    </template>
    <template v-if="data.room.can_authorize && !data.room.authorized && !data.room.automatic">
      <p>授权后，服务器会定时读取本人宿舍电量，向已核验的同寝成员共享读数。取消订阅后停止使用你的授权。</p>
      <button class="secondary" :disabled="busy || !data.user.subscribed" @click="action('start')">
        授权自动查电
      </button>
    </template>
    <template v-if="data.room.authorized">
      <p class="muted">可随时删除本站保存的授权。在数据源撤销授权需前往其账户设置。</p>
      <button class="secondary danger" :disabled="busy" @click="action('revoke')">停止使用我的授权</button>
    </template>
    <p v-if="error" class="error">{{ error }}</p>
  </template>
</template>
