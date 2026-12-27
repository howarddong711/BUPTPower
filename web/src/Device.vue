<script setup lang="ts">
import { ref, onMounted, onUnmounted } from 'vue'
import Dialog from './Dialog.vue'
import { api, fmt } from './core'
import { messages } from './lookup'
const emit = defineEmits<{ close: [] }>()
const status = ref<{ state: string; ref?: string; expires?: number }>({ state: 'loading' })
const error = ref(''),
  busy = ref(false)
let poll = 0
async function sync(path = '') {
  if (busy.value) return
  window.clearTimeout(poll)
  busy.value = true
  try {
    status.value = await api('display' + path, path ? {} : undefined)
    error.value = ''
    if (status.value.state === 'pending') poll = window.setTimeout(() => sync(), 8000)
  } catch (e) {
    error.value = (e as Error).message
  } finally {
    busy.value = false
  }
}
onMounted(() => sync())
onUnmounted(() => window.clearTimeout(poll))
</script>
<template>
  <Dialog title="管理私有设备" @close="emit('close')">
    <p v-if="status.state === 'loading'">正在同步…</p>
    <template v-else-if="status.state === 'guest'">
      <p>仅供接入了单间宿舍私有数据源的部署者使用。确认后仍需在首页选择对应宿舍查询。</p>
      <button class="primary" @click="sync('/request')" :disabled="busy">确认本浏览器</button>
    </template>
    <template v-else>
      <template v-if="status.state === 'pending'">
        <p>等待部署者确认此申请，有效至 {{ fmt(status.expires, 'time') }}。</p>
        <code class="display-code">{{ status.ref }}</code>
      </template>
      <p v-else>本浏览器已确认。{{ messages[status.state] || '请从首页查询本寝电量。' }}</p>
      <button type="button" class="secondary" @click="sync('/forget')" :disabled="busy">
        {{ status.state === 'pending' ? '取消申请' : '移除此设备' }}
      </button>
    </template>
    <p class="error" v-if="error" role="alert">{{ error }}</p>
  </Dialog>
</template>
