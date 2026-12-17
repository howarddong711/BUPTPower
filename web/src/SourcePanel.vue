<script setup lang="ts">
import { ref } from 'vue'
import { api, fmt, type Snapshot, type PairResult, type Modal } from './core'
import { Copy, Download, ExternalLink } from '@lucide/vue'
const props = defineProps<{ data: Snapshot }>()
const emit = defineEmits<{ open: [Modal]; saved: [string] }>()
const pair = ref<PairResult>(),
  error = ref(''),
  busy = ref(false),
  copied = ref(false)
async function action(kind: 'pairing' | 'resume') {
  error.value = ''
  busy.value = true
  try {
    const result = await api<PairResult>('device/' + kind, {})
    if (kind === 'pairing') pair.value = result
    else emit('saved', '已恢复设备授权，将按下个可用周期采集')
  } catch (e) {
    error.value = (e as Error).message
  } finally {
    busy.value = false
  }
}
async function copy() {
  try {
    await navigator.clipboard.writeText(pair.value!.code)
    copied.value = true
  } catch {
    error.value = '请手动复制下方配对码。'
  }
}
const demo = props.data.mode === 'demo'
</script>
<template>
  <div class="info-box">
    <b>{{ data.room?.campus }}校区 · {{ data.room?.building }} {{ data.room?.number }}</b>
    <p>{{ data.room?.subscribers }} 人订阅 · 同一周期共用一份读数</p>
  </div>
  <p v-if="demo">
    这里是独立的演示宿舍。正式版本由一位室友在本人浏览器内授权读取查电页面，其他已核验成员可以只订阅提醒。
  </p>
  <template v-else>
    <p v-if="data.room?.issue" class="error">{{ data.room.issue }}</p>
    <div v-if="data.device" class="stack">
      <p>
        <b
          >我的设备 ·
          {{
            data.device.state !== 'ready'
              ? '待处理'
              : data.device.active
                ? '采集中'
                : data.server_time - data.device.seen > 900
                  ? '离线'
                  : '备用'
          }}</b
        ><br />上次连接 {{ fmt(data.device.seen, 'full') }}
      </p>
      <p v-if="data.room?.next_due" class="muted">最早下次采集 {{ fmt(data.room.next_due, 'full') }}</p>
      <button
        v-if="data.device.state !== 'ready' || data.room?.state === 'limited'"
        class="primary"
        :disabled="busy"
        @click="action('resume')"
      >
        已检查学校页面，恢复采集
      </button>
      <button class="secondary danger" @click="emit('open', 'unpair')">撤销我的采集授权</button>
    </div>
    <template v-else>
      <p>
        使用电脑上的 Chrome 或 Edge，在本人已登录的查电页读取电量。请只绑定本人宿舍，保持浏览器和查电页打开。
      </p>
      <a class="secondary" href="/collector.zip" download><Download :size="16" />下载浏览器采集器</a>
      <ol>
        <li>解压文件，打开浏览器扩展管理页，启用开发者模式，选择「加载已解压的扩展程序」。</li>
        <li>在扩展中填写本站地址和配对码。配对代表同意将读数共享给本寝已核验的室友。</li>
        <li>
          在<a href="https://app.bupt.edu.cn/buptdf/wap/default/chong" rel="noreferrer" target="_blank"
            >学校宿舍用电页面 <ExternalLink :size="13" /></a
          >查询本人电量。打开扩展，关联查电页，预览并核对读数后再启动。
        </li>
      </ol>
      <button v-if="!pair" class="primary" :disabled="busy" @click="action('pairing')">
        同意共享并生成配对码
      </button>
      <div v-else class="stack">
        <p class="muted">
          站点地址　{{ pair.origin }}<br />一次性配对码 · 有效至 {{ fmt(pair.expires, 'time') }}，请勿转发。
        </p>
        <code class="display-code">{{ pair.code }}</code>
        <button class="secondary" @click="copy">
          <Copy :size="15" />{{ copied ? '已复制' : '复制配对码' }}
        </button>
      </div>
    </template>
  </template>
  <p class="muted">
    西土城「宿舍用电」查询页支持自动识别。每个获准周期最多点击一次「查询」。采集器只上传读数和采集状态，不上传学校账号、密码或
    Cookie。学校登录失效后需本人重新登录。
  </p>
  <p class="error" v-if="error">{{ error }}</p>
</template>
