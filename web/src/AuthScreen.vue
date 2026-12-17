<script setup lang="ts">
import { ref } from 'vue'
import { ArrowRight, ShieldCheck, BadgeCheck, LogOut } from '@lucide/vue'
import { api, type Mode, type Snapshot } from './core'
import Campus from './Campus.vue'
const p = defineProps<{ mode: Mode; data: Snapshot | null; loginFailed: boolean }>()
const emit = defineEmits<{ refresh: []; logout: [] }>()
const code = ref(''),
  campus = ref('西土城'),
  building = ref(''),
  number = ref(''),
  error = ref(''),
  busy = ref(false)
async function submit() {
  error.value = ''
  busy.value = true
  try {
    if (p.mode === 'local') await api('auth/local', { code: code.value.trim() })
    else if (p.mode === 'demo') await api('auth/demo', {})
    else if (!p.data) {
      location.assign('/api/auth/cas')
      return
    } else if (!p.data.request)
      await api('binding', { campus: campus.value, building: building.value, number: number.value })
    emit('refresh')
  } catch (e) {
    error.value = (e as Error).message
  } finally {
    busy.value = false
  }
}
</script>
<template>
  <main class="signin">
    <div class="signin-card">
      <div class="hero">
        <Campus />
        <div>
          <strong>宿舍用电，心里有数。</strong>
          <p>查看电量变化，提前收到低电量提醒。</p>
        </div>
      </div>
      <form class="stack" @submit.prevent="submit">
        <div class="brand"><img src="/logo.svg" alt="" />BUPT<span>Power</span></div>
        <template v-if="mode === 'local'">
          <h2>使用访问码登录</h2>
          <label
            >个人访问码<input
              v-model="code"
              required
              minlength="8"
              type="password"
              autocomplete="current-password"
              placeholder="请输入部署者为你签发的访问码"
          /></label>
          <p class="muted">访问码仅供本人使用，不需要输入学校密码。</p>
        </template>
        <template v-else-if="!data">
          <h2>{{ mode === 'demo' ? '体验宿舍电量监控' : '登录 BUPTPower' }}</h2>
          <p class="muted">
            {{
              mode === 'demo'
                ? '预览使用模拟读数，不访问学校系统。'
                : '登录后核验住宿关系。每位室友独立订阅同一宿舍的电量提醒。'
            }}
          </p>
          <p v-if="loginFailed" role="alert" class="error">
            统一认证未完成，请重试或联系站点管理员核对接入配置。
          </p>
        </template>
        <template v-else-if="data.request">
          <h2>等待核验住宿关系</h2>
          <p>{{ data.request.campus }}校区 · {{ data.request.building }} {{ data.request.number }}</p>
          <p class="muted">请向站点管理员出示此申请编号，完成在住核验。申请保留 7 天。</p>
          <code class="display-code">{{ data.request.receipt }}</code>
        </template>
        <template v-else>
          <h2>绑定我的宿舍</h2>
          <label
            >校区<select v-model="campus">
              <option>西土城</option>
              <option>沙河</option>
            </select></label
          >
          <div class="fields">
            <label
              >宿舍楼<input v-model.trim="building" required maxlength="32" placeholder="如学五楼" /></label
            ><label>房间号<input v-model.trim="number" required maxlength="32" placeholder="如 512" /></label>
          </div>
          <p class="muted">核验通过后默认开启低电量站内提醒，随时可以退订。</p>
        </template>
        <p v-if="error" class="error" role="alert">{{ error }}</p>
        <button type="submit" class="primary" :disabled="busy">
          {{
            mode === 'local'
              ? '登录'
              : mode === 'demo'
                ? '进入演示'
                : !data
                  ? '使用北邮统一认证登录'
                  : data.request
                    ? '检查核验结果'
                    : '提交申请'
          }}
          <ArrowRight :size="17" />
        </button>
        <button v-if="data" class="text-button" type="button" @click="$emit('logout')">
          <LogOut :size="16" />退出
        </button>
        <span class="secure"
          ><component :is="data ? BadgeCheck : ShieldCheck" :size="15" />{{
            mode === 'demo' ? '独立演示空间' : '非官方项目 · 本站不收集学校密码'
          }}</span
        >
      </form>
    </div>
  </main>
</template>
