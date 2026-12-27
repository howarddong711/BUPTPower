<script setup lang="ts">
import { X } from '@lucide/vue'
import { onMounted, onUnmounted, ref } from 'vue'
defineProps<{ title: string }>()
const emit = defineEmits<{ close: [] }>()
const dialog = ref<HTMLDialogElement>()
onMounted(() => {
  dialog.value?.showModal()
  document.body.classList.add('modal-open')
})
onUnmounted(() => {
  document.body.classList.remove('modal-open')
})
function outside(e: MouseEvent) {
  // Keyboard activation of a nested button may synthesize a click at (0, 0).
  if (e.target !== dialog.value || e.detail === 0) return
  const r = dialog.value?.getBoundingClientRect()
  if (r && (e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom))
    emit('close')
}
</script>
<template>
  <dialog ref="dialog" @click="outside" aria-labelledby="title" @cancel.prevent="$emit('close')">
    <header class="section-title">
      <h2 id="title">{{ title }}</h2>
      <button aria-label="关闭" class="icon" @click="$emit('close')"><X :size="20" /></button>
    </header>
    <div class="stack"><slot /></div>
  </dialog>
</template>
