<script setup lang="ts">
import { computed, ref, onMounted, onUnmounted } from 'vue'
import { ChartSpline, ChevronDown } from '@lucide/vue'
import { fmt, type Day } from './core'
const props = defineProps<{ days: Day[] }>()
const mode = ref<'usage' | 'balance'>('usage')
const range = ref(7)
const area = ref<HTMLElement>(),
  width = ref(560),
  hover = ref<number | null>(null)
const h = 184,
  top = 15,
  end = 151,
  margin = 32
const observer = new ResizeObserver(([e]) => {
  width.value = Math.max(210, e.contentRect.width)
})
onMounted(() => observer.observe(area.value!))
onUnmounted(() => observer.disconnect())
const values = computed(() => props.days.slice(-range.value))
const scale = computed(() => {
  const max = Math.max(1, ...values.value.map((d) => d[mode.value] ?? 0))
  const rough = max / 4
  const factor = 10 ** Math.floor(Math.log10(rough))
  const space = ([1, 1.5, 2, 2.5, 3, 4, 5, 6, 8, 10].find((x) => x * factor >= rough) ?? 10) * factor
  return space * 4
})
const points = computed(() =>
  values.value.map((day, i) => {
    const v = day[mode.value]
    return {
      v,
      x: margin + (i * (width.value - margin - 20)) / (range.value - 1),
      y: end - ((v ?? 0) / scale.value) * (end - top),
      label: fmt(day.time, 'md'),
      partial: day.seconds < 86400,
    }
  }),
)
const current = computed(() => (hover.value === null ? null : points.value[hover.value]))
const lines = computed(() => {
  const paths: { d: string; start: number; end: number }[] = []
  points.value.forEach((p, i) => {
    if (p.v === null) return
    const previous = points.value[i - 1]
    if (!previous || previous.v === null) {
      paths.push({ d: 'M' + p.x + ' ' + p.y, start: p.x, end: p.x })
    } else {
      const group = paths.at(-1)!
      const dx = (p.x - previous.x) * 0.4
      const before = points.value[i - 2],
        after = points.value[i + 1]
      const smooth = (a: number, b: number) => (a * b > 0 ? ((2 * a * b) / (a + b)) * 0.36 : 0)
      const dy = p.y - previous.y
      const a = before?.v != null ? smooth(previous.y - before.y, dy) : dy * 0.35
      const b = after?.v != null ? smooth(dy, after.y - p.y) : dy * 0.35
      group.d += ' C' + [previous.x + dx, previous.y + a, p.x - dx, p.y - b, p.x, p.y].join(' ')
      group.end = p.x
    }
  })
  return paths
})
const used = computed(() => values.value.filter((d) => d.usage != null))
const summary = computed(() =>
  mode.value === 'usage'
    ? used.value.reduce((n, d) => n + Number(d.usage), 0).toFixed(2)
    : values.value
        .filter((d) => d.balance != null)
        .at(-1)
        ?.balance?.toFixed(2),
)
function position(e: PointerEvent) {
  const x = e.clientX - area.value!.getBoundingClientRect().left - margin
  hover.value = Math.min(
    range.value - 1,
    Math.max(0, Math.round((x / (width.value - margin - 20)) * (range.value - 1))),
  )
}
function shift(i: number) {
  hover.value = Math.min(range.value - 1, Math.max(0, (hover.value ?? range.value - 1) + i))
}
function selectRange(value: number) {
  range.value = value
  hover.value = null
}
</script>
<template>
  <section class="panel trend">
    <header class="section-title">
      <h2>用电趋势</h2>
      <div class="segments">
        <button
          v-for="r in [7, 30]"
          :key="r"
          :class="{ selected: range === r }"
          @click="selectRange(r)"
          :aria-pressed="range === r"
        >
          近 {{ r }} 天
        </button>
      </div>
    </header>
    <div class="trend-sub">
      <label class="select-line"
        ><span class="blue-dot" /><select v-model="mode" aria-label="趋势指标">
          <option value="usage">每日用电</option>
          <option value="balance">剩余电量</option></select
        ><ChevronDown :size="14"
      /></label>
      <span v-if="lines.length"
        >{{ mode === 'usage' ? '累计约' : '最近' }} <b>{{ summary }}</b> 度</span
      >
    </div>
    <div
      class="plot"
      ref="area"
      role="group"
      aria-label="电量图表，按左右方向键逐日查看"
      tabindex="0"
      @pointermove="position"
      @pointerdown="position"
      @pointerleave="hover = null"
      @blur="hover = null"
      @keydown.left.prevent="shift(-1)"
      @keydown.right.prevent="shift(1)"
    >
      <svg
        v-if="lines.length"
        :viewBox="'0 0 ' + width + ' ' + h"
        width="100%"
        height="100%"
        preserveAspectRatio="none"
        aria-hidden="true"
      >
        <defs>
          <linearGradient id="fillPlot" x1="0" x2="0" y1="0" y2="1">
            <stop offset="0" stop-color="#417bff" stop-opacity=".24" />
            <stop offset="1" stop-color="#6699ff" stop-opacity=".02" />
          </linearGradient>
        </defs>
        <g
          v-for="i in [0, 1, 2, 3, 4]"
          :key="i"
          :transform="'translate(0 ' + (end - (i * (end - top)) / 4) + ')'"
        >
          <text x="0" y="4">{{ +((i * scale) / 4).toFixed(2) }}</text>
          <line :x1="margin" :x2="width - 20" stroke="#e3e9f3" :stroke-dasharray="i ? '4 4' : 'none'" />
        </g>
        <g v-for="(group, i) in lines" :key="i">
          <path
            :d="group.d + ' L' + group.end + ' ' + end + ' L' + group.start + ' ' + end + ' Z'"
            fill="url(#fillPlot)"
          />
          <path
            :d="group.d"
            fill="none"
            stroke="#316df5"
            stroke-linecap="round"
            stroke-width="2.8"
            vector-effect="non-scaling-stroke"
          />
        </g>
        <line
          v-if="current"
          :x1="current.x"
          :x2="current.x"
          :y1="top"
          :y2="end"
          stroke="#759ef9"
          stroke-dasharray="4 3"
        />
        <g v-for="(pt, i) in points" :key="i">
          <circle
            v-if="pt.v !== null"
            :cx="pt.x"
            :cy="pt.y"
            :r="hover === i ? 5 : range === 7 ? 3.8 : 2"
            fill="#fff"
            stroke="#316df5"
            :stroke-width="range === 7 ? 2.4 : 1.4"
            vector-effect="non-scaling-stroke"
          />
          <text
            v-if="range === 7 || [0, 6, 12, 18, 24, 29].includes(i)"
            :x="pt.x"
            :y="178"
            text-anchor="middle"
          >
            {{ pt.label }}
          </text>
        </g>
      </svg>
      <div v-else class="empty">
        <ChartSpline :size="30" /><span>{{
          mode === 'usage' ? '再记录一次电量，就能开始统计用电。' : '还没有可显示的电量记录。'
        }}</span>
      </div>
      <div
        v-if="current && lines.length"
        role="status"
        class="tip"
        :style="{
          left: Math.max(0, Math.min(width - 144, current.x - 71)) + 'px',
          top: current.y < 62 ? '56%' : '0',
        }"
      >
        <div>{{ current.label }} · {{ mode === 'usage' ? '用电量' : '日末余量' }}</div>
        <b>{{ current.v === null ? '暂无记录' : current.v.toFixed(2) + ' 度' }}</b>
        <small v-if="current.partial && mode === 'usage' && current.v !== null">仅含已采集时段</small>
      </div>
    </div>
  </section>
</template>
