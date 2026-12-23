<script setup>
import { computed, nextTick, ref, watch } from 'vue'
import { state } from '../store'

const logs = computed(() => state.snapshot?.logs || [])
const last = computed(() => {
  const arr = logs.value
  return arr.length ? arr[arr.length - 1] : null
})
const body = ref(null)

watch(() => [state.logsExpanded, logs.value.length], async () => {
  if (!state.logsExpanded) return
  await nextTick()
  if (body.value) body.value.scrollTop = body.value.scrollHeight
})

function toggle() {
  state.logsExpanded = !state.logsExpanded
}
</script>

<template>
  <section class="logbar">
    <div class="logbar-head" :class="{ open: state.logsExpanded }" @click="toggle">
      <span class="live-dot"></span>
      <span>运行日志</span>
      <span v-if="last" class="last-msg">· {{ last.t }} {{ last.msg }}</span>
      <span v-else class="last-msg">· 暂无日志</span>
      <span class="text-faint">{{ logs.length }} 条</span>
      <span class="caret">
        <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M6 9l6 6 6-6" /></svg>
      </span>
    </div>
    <div v-show="state.logsExpanded" ref="body" class="logbar-body">
      <div v-if="!logs.length" class="text-faint">暂无日志</div>
      <div v-for="l in logs" :key="l.seq" class="log-line" :class="l.level">
        <span class="t">{{ l.t }}</span>
        <span class="m">{{ l.msg }}</span>
      </div>
    </div>
  </section>
</template>
