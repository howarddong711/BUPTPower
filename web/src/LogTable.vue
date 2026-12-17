<script setup lang="ts">
import { ref, computed, watch } from 'vue'
import { ArrowRight, ChevronLeft, ChevronRight, Download, History } from '@lucide/vue'
import { fmt, exportReadings, type Reading, srcLabels } from './core'
const props = defineProps<{ readings: Reading[]; compact?: boolean }>()
defineEmits<{ more: [] }>()
const page = ref(0)
const limit = 12
const size = computed(() => Math.max(1, Math.ceil(props.readings.length / limit)))
watch(size, () => {
  page.value = Math.min(page.value, size.value - 1)
})
const rows = computed(() =>
  props.readings
    .map((r, i) => {
      const last = props.readings[i - 1]
      return { ...r, change: last ? +(r.remaining - last.remaining).toFixed(2) : null }
    })
    .reverse()
    .slice(page.value * limit, page.value * limit + (props.compact ? 4 : limit)),
)
</script>
<template>
  <section class="panel records">
    <header class="section-title">
      <h2>
        {{ compact ? '最近读数' : '全部读数' }}<small v-if="!compact">{{ readings.length }} 条</small>
      </h2>
      <button v-if="compact" class="text-button" @click="$emit('more')">
        查看全部 <ArrowRight :size="16" />
      </button>
      <button v-else class="secondary small" :disabled="!rows.length" @click="exportReadings(readings)">
        <Download :size="15" />导出 CSV
      </button>
    </header>
    <div v-if="!rows.length" class="empty"><History :size="28" />暂时没有读数</div>
    <div v-else class="table-wrap">
      <table>
        <thead>
          <tr>
            <th>记录时间</th>
            <th>剩余电量</th>
            <th>较上次变化</th>
            <th>数据来源</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="r in rows" :key="r.observed">
            <td>
              <span class="wide">{{ fmt(r.observed, 'full') }}</span
              ><span class="narrow">{{ fmt(r.observed) }}</span>
            </td>
            <td>
              <strong>{{ r.remaining.toFixed(2) }}</strong> 度
            </td>
            <td :class="{ positive: r.change && r.change > 0 }">
              {{ r.change === null ? '—' : (r.change > 0 ? '+' : '') + r.change.toFixed(2) + ' 度' }}
            </td>
            <td>
              <span class="tag">{{ srcLabels[r.source] }}</span
              ><span v-if="!r.timed" class="muted wide"> · 更新时间未知</span>
            </td>
          </tr>
        </tbody>
      </table>
    </div>
    <div class="pagination" v-if="!compact">
      <span>保留近 90 天 · 北京时间</span>
      <button class="icon" aria-label="上一页" :disabled="!page" @click="page--">
        <ChevronLeft :size="16" />
      </button>
      {{ page + 1 }} / {{ size }}
      <button class="icon" aria-label="下一页" :disabled="page >= size - 1" @click="page++">
        <ChevronRight :size="16" />
      </button>
    </div>
  </section>
</template>
