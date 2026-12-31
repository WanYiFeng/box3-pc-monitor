<script setup>
import { computed, ref, watch } from 'vue'
import { state, actions, toast } from '../store'
import { fmtSpeed, fmtNum, clampPct, keyColor, fmtTime } from '../format'

const snap = computed(() => state.snapshot)
const dev = computed(() => snap.value?.device || {})
const t = computed(() => snap.value?.telemetry || {})
const settings = computed(() => snap.value?.settings || {})
const connected = computed(() => !!dev.value.connected)
const hasData = computed(() => Object.keys(t.value).length > 0)
const hasGpu = computed(() => t.value.gpu !== undefined && t.value.gpu !== null)

const interval = ref(settings.value.interval || 0.5)
watch(() => settings.value.interval, (v) => { if (v) interval.value = v })

function saveInterval() {
  const v = Number(interval.value)
  if (!Number.isFinite(v)) return
  actions.saveSettings({ interval: Math.min(5, Math.max(0.2, v)) })
    .then((r) => { interval.value = r.settings.interval; toast('采样间隔已设为 ' + r.settings.interval + ' 秒', 'ok') })
    .catch((e) => toast(e.message, 'error'))
}

function toggleStream(e) {
  actions.saveSettings({ stream: e.target.checked })
    .then(() => toast(e.target.checked ? '已恢复监控推送' : '已暂停监控推送', e.target.checked ? 'ok' : 'info'))
    .catch((err) => toast(err.message, 'error'))
}

const vramPct = computed(() => {
  const tot = Number(t.value.vram_t) || 0
  const used = Number(t.value.vram_u) || 0
  return tot > 0 ? clampPct((used / tot) * 100) : 0
})

const disks = computed(() => (Array.isArray(t.value.disks) ? t.value.disks : []))
function diskColor(p) {
  const v = Number(p) || 0
  if (v >= 90) return 'red'
  if (v >= 75) return 'amber'
  return 'green'
}

// 温度阈值（与 pc/pcmon.py TEMP_WARN/TEMP_HOT、firmware ui.c 保持一致）
// 正常 < warn ≤ 偏高 < hot ≤ 过热
const TEMP_RULES = {
  cpu: { warn: 80, hot: 90 },
  gpu: { warn: 75, hot: 85 },
  ram: { warn: 55, hot: 65 },
}
function tempOf(raw) {
  // pcmon 用 -100 (TEMP_NONE) 表示不可用；缺失 / 非数字同样视为无传感器
  if (raw === undefined || raw === null) return null
  const v = Number(raw)
  if (!Number.isFinite(v) || v <= -50) return null
  return Math.round(v)
}
function tempLevel(key, t) {
  const r = TEMP_RULES[key]
  if (t === null || !r) return 'off'
  if (t >= r.hot) return 'hot'
  if (t >= r.warn) return 'warn'
  return 'ok'
}
function withTemp(card, key, raw) {
  const t = tempOf(raw)
  const r = TEMP_RULES[key]
  card.hasTemp = true
  card.temp = t
  card.tempLevel = tempLevel(key, t)
  card.tempHint = t === null
    ? (snap.value?.capabilities?.monitor_only
        ? '未检测到温度传感器：Ubuntu 需内核 hwmon（coretemp/k10temp）或 thermal_zone；显卡温度需要 NVIDIA 驱动'
        : '未检测到温度传感器：CPU / 内存温度需要运行 AIDA64 并开启共享内存，显卡温度需要 NVIDIA 驱动')
    : ('温度 ' + t + '°C · 合理范围 < ' + r.warn + '°C，≥ ' + r.hot + '°C 过热')
  return card
}

const cards = computed(() => {
  const d = t.value
  const list = [
    withTemp({
      key: 'cpu', label: '处理器', cls: keyColor(d.cpu), icon: 'cpu',
      value: fmtNum(d.cpu, 1), unit: '%', pct: clampPct(d.cpu),
      sub: d.freq ? (Math.round(d.freq) + ' MHz') : ''
    }, 'cpu', d.ctemp),
    withTemp({
      key: 'gpu', label: '显卡', cls: hasGpu.value ? keyColor(d.gpu) : 'violet', icon: 'gpu',
      value: hasGpu.value ? fmtNum(d.gpu, 0) : '—', unit: hasGpu.value ? '%' : '',
      pct: hasGpu.value ? clampPct(d.gpu) : 0,
      sub: hasGpu.value ? (d.gpu_name || 'NVIDIA') : '未检测到 NVIDIA 显卡'
    }, 'gpu', hasGpu.value ? d.gtemp : null),
    withTemp({
      key: 'ram', label: '内存', cls: keyColor(d.ram), icon: 'ram',
      value: fmtNum(d.ram, 1), unit: '%', pct: clampPct(d.ram),
      sub: (d.ram_u !== undefined ? fmtNum(d.ram_u, 1) + ' / ' + fmtNum(d.ram_t, 1) + ' GB' : '')
    }, 'ram', d.rtemp),
    {
      key: 'vram', label: '显存', cls: hasGpu.value ? keyColor(vramPct.value) : 'violet', icon: 'vram',
      value: hasGpu.value ? fmtNum(vramPct.value, 0) : '—', unit: hasGpu.value ? '%' : '',
      pct: hasGpu.value ? vramPct.value : 0,
      sub: hasGpu.value ? (fmtNum(d.vram_u, 1) + ' / ' + fmtNum(d.vram_t, 1) + ' GB') : '未检测到显卡显存'
    }
  ]
  return list
})

const temps = computed(() => ({
  cpu: tempOf(t.value.ctemp),
  gpu: hasGpu.value ? tempOf(t.value.gtemp) : null,
  ram: tempOf(t.value.rtemp),
}))
</script>

<template>
  <div class="stack">
    <div class="monitor-settings">
      <label class="switch">
        <input type="checkbox" :checked="settings.stream" @change="toggleStream" />
        <span class="track"></span>
        <span>推送监控数据</span>
      </label>
      <div class="field">
        <span class="field-label">采样间隔</span>
        <input v-model="interval" type="number" class="input sm" style="width: 78px" min="0.2" max="5" step="0.1" @change="saveInterval" />
        <span>秒</span>
      </div>
      <div class="spacer grow"></div>
      <span class="text-faint" style="font-size: 12px">最近推送 {{ snap.telemetry_ts ? fmtTime(snap.telemetry_ts) : '—' }}</span>
      <span class="chip" :class="connected ? 'green' : 'amber'">{{ connected ? '链路正常' : '设备未连接' }}</span>
    </div>

    <div v-if="!settings.stream" class="hint warn">
      <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 9v4M12 17h.01"/><path d="M10.3 3.9 1.8 18a2 2 0 0 0 1.7 3h17a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0Z"/></svg>
      <div>监控推送已暂停：设备约 3.5 秒未收到数据会回到“等待电脑连接”页面。重新打开上方开关即可恢复。</div>
    </div>
    <div v-else-if="!connected" class="hint warn">
      <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="9"/><path d="M12 8v4l2.5 2.5"/></svg>
      <div>设备串口尚未连接，下方显示的是最后一次采集到的数据。到“设备概览”页连接 BOX3 后会自动恢复实时推送。</div>
    </div>

    <div v-if="!hasData" class="card">
      <div class="empty-state">
        <span class="spinner"></span>
        <span>等待第一帧采集数据…</span>
      </div>
    </div>

    <template v-else>
      <div class="grid cols-3">
        <div v-for="c in cards" :key="c.key" class="metric-card" :class="c.cls">
          <div class="metric-top">
            <div class="metric-label">
              <span class="ic">
                <svg v-if="c.icon === 'cpu'" width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="6" y="6" width="12" height="12" rx="2"/><path d="M9 2v4M15 2v4M9 18v4M15 18v4M2 9h4M2 15h4M18 9h4M18 15h4"/></svg>
                <svg v-else-if="c.icon === 'gpu'" width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="2" y="6" width="20" height="12" rx="2"/><circle cx="9" cy="12" r="2.5"/><path d="M15 10h4M15 14h4"/></svg>
                <svg v-else-if="c.icon === 'ram'" width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="7" width="18" height="10" rx="2"/><path d="M7 11v2M11 11v2M15 11v2M7 17v3M17 17v3"/></svg>
                <svg v-else width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="4" y="4" width="16" height="16" rx="2"/><rect x="8" y="8" width="8" height="8" rx="1"/></svg>
              </span>
              {{ c.label }}
            </div>
            <span class="metric-tag">{{ c.key.toUpperCase() }}</span>
          </div>
          <div class="metric-main">
            <div class="metric-value">{{ c.value }}<small v-if="c.unit">{{ c.unit }}</small></div>
            <div v-if="c.hasTemp" class="metric-temp" :class="c.tempLevel" :title="c.tempHint">
              <span class="metric-temp-cap">温度</span>
              <span class="metric-temp-num">{{ c.temp === null ? '--' : c.temp }}<small>°C</small></span>
            </div>
          </div>
          <div class="metric-sub">{{ c.sub }}</div>
          <div class="bar"><i :style="{ width: c.pct + '%' }"></i></div>
        </div>

        <div class="metric-card green">
          <div class="metric-top">
            <div class="metric-label">
              <span class="ic">
                <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 4v12M6 10l6 6 6-6M4 20h16"/></svg>
              </span>
              网络下载
            </div>
            <span class="metric-tag">RX</span>
          </div>
          <div class="metric-value">{{ fmtSpeed(t.net_rx) }}</div>
          <div class="metric-sub">实时下载速度</div>
          <div class="bar"><i :style="{ width: clampPct(Math.log10((Number(t.net_rx) || 0) + 1) / 8 * 100) + '%' }"></i></div>
        </div>

        <div class="metric-card blue">
          <div class="metric-top">
            <div class="metric-label">
              <span class="ic">
                <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 20V8M6 14l6-6 6 6M4 4h16"/></svg>
              </span>
              网络上传
            </div>
            <span class="metric-tag">TX</span>
          </div>
          <div class="metric-value">{{ fmtSpeed(t.net_tx) }}</div>
          <div class="metric-sub">实时上传速度</div>
          <div class="bar"><i :style="{ width: clampPct(Math.log10((Number(t.net_tx) || 0) + 1) / 8 * 100) + '%' }"></i></div>
        </div>
      </div>

      <div class="card" v-if="disks.length">
        <div class="card-head">
          <div class="card-title">硬盘</div>
          <div class="spacer"></div>
          <span class="text-faint" style="font-size: 12px">共 {{ disks.length }} 块 · 设备「硬盘」页（电脑监控左侧负一屏）每屏显示 6 块，可上下滑动</span>
        </div>
        <div class="disk-list">
          <div class="disk-row" v-for="d in disks" :key="d.n">
            <div class="disk-main">
              <span class="disk-name">{{ d.n }}</span>
              <span class="disk-pct" :class="diskColor(d.p)">{{ fmtNum(d.p, 1) }}%</span>
              <span class="disk-cap">{{ fmtNum(d.u, 1) }} / {{ fmtNum(d.t, 1) }} GB</span>
            </div>
            <div class="bar"><i :style="{ width: clampPct(d.p) + '%' }"></i></div>
            <div class="disk-io">
              <span>读取 <b>{{ fmtSpeed(d.r) }}</b></span>
              <span>写入 <b>{{ fmtSpeed(d.w) }}</b></span>
            </div>
          </div>
        </div>
      </div>

      <div class="card">
        <div class="card-head">
          <div class="card-title">数据来源</div>
          <div class="spacer"></div>
          <span class="text-faint" style="font-size: 12px">同步周期 {{ settings.interval }} 秒 · 共推送 {{ dev.sent || 0 }} 帧</span>
        </div>
        <div class="info-list">
          <div class="info-row"><span class="k">电脑名称</span><span class="v mono">{{ t.host || '—' }}</span></div>
          <div class="info-row"><span class="k">显卡</span><span class="v">{{ hasGpu ? (t.gpu_name || 'NVIDIA') : '未检测到 NVIDIA 显卡（NVML 不可用）' }}</span></div>
          <div class="info-row"><span class="k">内存</span><span class="v">{{ fmtNum(t.ram_u, 1) }} / {{ fmtNum(t.ram_t, 1) }} GB（{{ fmtNum(t.ram, 1) }}%）</span></div>
          <div class="info-row" v-if="hasGpu"><span class="k">显存</span><span class="v">{{ fmtNum(t.vram_u, 1) }} / {{ fmtNum(t.vram_t, 1) }} GB（{{ fmtNum(vramPct, 0) }}%）</span></div>
          <div class="info-row"><span class="k">温度</span><span class="v">处理器 {{ temps.cpu === null ? '—' : temps.cpu + '°C' }} · 显卡 {{ temps.gpu === null ? '—' : temps.gpu + '°C' }} · 内存 {{ temps.ram === null ? '—' : temps.ram + '°C' }}<span class="text-faint">（CPU / 内存来自 AIDA64 共享内存，显卡来自 NVIDIA NVML；阈值 处理器 {{ TEMP_RULES.cpu.warn }}/{{ TEMP_RULES.cpu.hot }}°C · 显卡 {{ TEMP_RULES.gpu.warn }}/{{ TEMP_RULES.gpu.hot }}°C · 内存 {{ TEMP_RULES.ram.warn }}/{{ TEMP_RULES.ram.hot }}°C）</span></span></div>
          <div class="info-row" v-if="disks.length"><span class="k">硬盘</span><span class="v">{{ disks.map((d) => d.n + '（' + fmtNum(d.p, 1) + '%）').join('、') }}</span></div>
          <div class="info-row"><span class="k">设备端展示</span><span class="v">顶部下载 / 上传网速 + 处理器 / 显卡 / 内存 / 显存四卡片（处理器、显卡、内存卡片右侧显示温度，正常绿 / 偏高琥珀 / 过高红）+ 连接状态；电脑监控左侧「硬盘」负一屏显示各盘容量占用与读写速度（每屏 6 块，上下滑动翻页）</span></div>
        </div>
      </div>
    </template>
  </div>
</template>
