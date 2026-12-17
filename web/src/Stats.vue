<script setup lang="ts">
import { computed } from 'vue'
import { Activity, ChartColumn, Info } from '@lucide/vue'
import type { Day } from './core'
const p = defineProps<{ days: Day[]; average: number | null }>()
defineEmits<{ explain: [] }>()
const charts = computed(() => {
  const data = p.days.slice(-8, -1)
  const series = data.map((d) => d.usage)
  const max = Math.max(1, ...series.map((v) => v ?? 0))
  return {
    bars: series.map((v) => (v === null ? 0 : (v / max) * 33 + 2)),
    line: series.map((v, i) => [3 + i * 16, 41 - ((v ?? 0) / max - 0.45) * 63]),
  }
})
const path = computed(() =>
  charts.value.line
    .map(([x, y], i, a) => (i ? 'C' + [x - 9, a[i - 1][1], x - 8, y, x, y].join(' ') : 'M' + x + ' ' + y))
    .join(' '),
)
</script>
<template>
  <div class="stats">
    <section class="panel stat">
      <div class="stat-icon"><Activity :size="22" /></div>
      <div>
        <span
          >今日用电<button class="hint" aria-label="用电统计说明" @click="$emit('explain')">
            <Info :size="14" /></button
        ></span>
        <div>
          <b>{{ days.at(-1)?.usage?.toFixed(2) ?? '—' }}</b> 度
        </div>
      </div>
      <svg v-if="charts.bars.some(Boolean)" class="spark" viewBox="0 0 103 50" aria-hidden="true">
        <rect
          v-for="(b, i) in days.slice(-7)"
          :key="i"
          :x="i * 15 + 1"
          :height="Math.min(43, (b.usage ?? 0) * 6.5)"
          :y="46 - Math.min(43, (b.usage ?? 0) * 6.5)"
          width="9"
          rx="3"
          :fill="i === 6 ? '#3471fa' : '#c3d6ff'"
        />
      </svg>
    </section>
    <section class="panel stat">
      <div class="stat-icon teal"><ChartColumn :size="22" /></div>
      <div>
        <span>近 7 日日均</span>
        <div>
          <b>{{ average?.toFixed(2) ?? '—' }}</b> 度
        </div>
      </div>
      <svg v-if="charts.bars.every(Boolean)" class="spark" viewBox="0 0 103 50" aria-hidden="true">
        <defs>
          <linearGradient id="spark" x1="0" x2="0" y1="0" y2="1">
            <stop stop-color="#4bcba6" stop-opacity=".35" />
            <stop offset="1" stop-color="#50d5b4" stop-opacity=".02" />
          </linearGradient>
        </defs>
        <path :d="path + 'L99 50H3Z'" fill="url(#spark)" />
        <path :d="path" stroke="#22b698" stroke-width="2.2" fill="none" stroke-linecap="round" />
      </svg>
    </section>
  </div>
</template>
