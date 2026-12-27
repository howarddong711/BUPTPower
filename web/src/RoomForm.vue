<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { Building2, MapPin, Layers3, DoorOpen, ChevronDown } from '@lucide/vue'
import { buildings, defaultFloor, type Dorm } from './lookup'
const props = defineProps<{ initial?: Dorm; disabled: boolean }>()
const emit = defineEmits<{ change: [] }>()
const campus = ref('西土城'),
  building = ref(''),
  number = ref(''),
  other = ref('')
const floor = ref<number | ''>(''),
  error = ref('')
const floorChosen = ref(false)
const list = computed(() => buildings[campus.value] || [])
const actual = computed(() => (building.value === '其他' ? other.value : building.value))
let suppressChange = false
function reset(dorm?: Dorm, silent = false) {
  suppressChange = silent
  campus.value = dorm?.campus || '西土城'
  const name = dorm?.building || ''
  building.value = !name || list.value.includes(name) ? name : '其他'
  other.value = building.value === '其他' ? name : ''
  number.value = dorm?.number || ''
  floor.value = dorm?.floor || ''
  floorChosen.value = false
  error.value = ''
  suppressChange = false
}
reset(props.initial, true)
function clearBuilding() {
  building.value = ''
  clearRoom()
}
function clearRoom() {
  number.value = ''
  floor.value = ''
  floorChosen.value = false
  other.value = ''
}
function suggest() {
  if (!floorChosen.value) floor.value = defaultFloor(number.value) || ''
}
watch(
  [campus, building, other, floor, number],
  () => {
    error.value = ''
    if (!suppressChange) emit('change')
  },
  { flush: 'sync' },
)
function read(quiet = false): Dorm | null {
  if (!actual.value || !floor.value || !number.value) {
    if (!quiet) error.value = '请先选好校区、公寓、楼层并填写宿舍号。'
    return null
  }
  const value = number.value.trim()
  const fifth = campus.value === '西土城' && actual.value === '学五楼'
  if (fifth && (!/^(5-)?[1-9]\d{2,3}$/.test(value) || defaultFloor(value) !== floor.value)) {
    if (!quiet) error.value = '楼层和宿舍号不一致，请核对后再查询。'
    return null
  }
  return {
    campus: campus.value,
    building: actual.value,
    number: fifth ? value.replace(/^5-/, '') : value,
    floor: floor.value,
  }
}
defineExpose({ read, reset, campus })
</script>
<template>
  <fieldset class="room-grid" :disabled="disabled">
    <legend>选择查询的宿舍</legend>
    <label
      ><span><MapPin />校区</span>
      <select aria-label="校区" v-model="campus" @change="clearBuilding" required>
        <option v-for="(_, camp) in buildings" :key="camp">{{ camp }}</option></select
      ><ChevronDown />
    </label>
    <label
      ><span><Building2 />公寓</span>
      <select
        aria-label="公寓"
        :class="{ unselected: !building }"
        v-model="building"
        @change="clearRoom()"
        required
      >
        <option disabled value="">选择公寓楼</option>
        <option v-for="place in list" :key="place">{{ place }}</option>
        <option value="其他">其他公寓</option></select
      ><ChevronDown />
    </label>
    <label v-if="building === '其他'" class="wide"
      ><span>公寓名称</span>
      <input
        v-model.trim="other"
        required
        maxlength="32"
        placeholder="填写学校页面上的公寓名"
        autocomplete="off"
      />
    </label>
    <label
      ><span><Layers3 />楼层</span>
      <select
        aria-label="楼层"
        v-model="floor"
        :class="{ unselected: !floor }"
        required
        @change="floorChosen = true"
      >
        <option disabled value="">选择楼层</option>
        <option v-for="i in 30" :key="i" :value="i">{{ i }} 楼</option></select
      ><ChevronDown />
    </label>
    <label
      ><span><DoorOpen />宿舍号</span>
      <input
        aria-label="宿舍号"
        v-model.trim="number"
        required
        maxlength="32"
        placeholder="例如 301"
        autocomplete="off"
        @input="suggest"
      />
    </label>
    <p v-if="error" role="alert" class="error wide">{{ error }}</p>
  </fieldset>
</template>
<style scoped>
.room-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 19px 18px;
  border: 0;
  margin: 0;
  padding: 0;
  min-width: 0;
}
legend {
  position: absolute;
  clip-path: inset(100%);
  width: 1px;
  height: 1px;
  overflow: hidden;
}
label {
  display: grid;
  gap: 8px;
  position: relative;
  min-width: 0;
  color: #263852;
  font-weight: 600;
}
label span {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 14px;
}
label span svg {
  width: 16px;
  height: 16px;
  color: #687c99;
}
label > svg {
  position: absolute;
  bottom: 15px;
  right: 13px;
  color: #5d6b82;
  height: 16px;
  width: 16px;
  pointer-events: none;
}
.wide {
  grid-column: 1/-1;
}
select,
input {
  height: 46px;
  background: white;
  font-size: 15px;
  padding: 0 13px;
  border: 1px solid #d5dfea;
  border-radius: 10px;
  width: 100%;
  min-width: 0;
  outline-offset: 1px;
  font-weight: 500;
}
select {
  appearance: none;
  cursor: pointer;
  padding-right: 32px;
  text-overflow: ellipsis;
}
select:hover,
input:hover {
  border-color: #8eabdb;
}
.unselected,
input::placeholder {
  color: #8391a8;
}
option {
  color: #193253;
}
@media (max-width: 560px) {
  .room-grid {
    gap: 14px 12px;
  }
  select,
  input {
    font-size: 16px;
    padding-left: 10px;
    height: 44px;
  }
  label > svg {
    right: 9px;
    bottom: 14px;
  }
  select {
    padding-right: 24px;
  }
}
</style>
