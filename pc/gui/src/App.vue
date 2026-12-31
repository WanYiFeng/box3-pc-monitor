<script setup>
import { computed, onMounted, onBeforeUnmount, watch, ref } from 'vue'
import { state, actions, startPolling, stopPolling, toast, run } from './store'
import OverviewTab from './components/OverviewTab.vue'
import WifiTab from './components/WifiTab.vue'
import MonitorTab from './components/MonitorTab.vue'
import VoiceTab from './components/VoiceTab.vue'
import WbTab from './components/WbTab.vue'
import DbTab from './components/DbTab.vue'
import ScreenTab from './components/ScreenTab.vue'
import UpdateTab from './components/UpdateTab.vue'
import FirmwareTab from './components/FirmwareTab.vue'
import LogPanel from './components/LogPanel.vue'

// 控制台侧边栏页签（可编排：顺序 + 显示/隐藏，设置保存在后端 settings.tab_order / tab_hidden）
const ALL_TABS = [
  { id: 'overview', label: '设备概览' },
  { id: 'wifi', label: '无线网络' },
  { id: 'monitor', label: '电脑监控' },
  { id: 'voice', label: '腾讯语音助手' },
  { id: 'doubao_voice', label: '豆包语音助手' },
  { id: 'wb', label: '签腾讯' },
  { id: 'db', label: '豆包签到' },
  { id: 'screen', label: '息屏设置' },
  { id: 'update', label: '版本更新' },
  { id: 'firmware', label: '固件与烧录' }
]
const DEFAULT_IDS = ALL_TABS.map((t) => t.id)
const tabById = Object.fromEntries(ALL_TABS.map((t) => [t.id, t]))

const snapForTabs = computed(() => state.snapshot?.settings || null)
// 平台能力（后端按 Windows / Linux 自动切换）：Linux 只开放监控页签
const caps = computed(() => state.snapshot?.capabilities || null)
const monitorOnly = computed(() => !!caps.value?.monitor_only)
const headless = computed(() => !!caps.value?.headless)
const allowedTabIds = computed(() => {
  const t = caps.value?.tabs
  return Array.isArray(t) && t.length ? new Set(t) : null
})
function tabAvailable(id) {
  return !allowedTabIds.value || allowedTabIds.value.has(id)
}
const availableTabs = computed(() => ALL_TABS.filter((t) => tabAvailable(t.id)))
const tabs = computed(() => {
  const s = snapForTabs.value || {}
  const order = Array.isArray(s.tab_order) && s.tab_order.length ? s.tab_order : DEFAULT_IDS
  const hidden = new Set(Array.isArray(s.tab_hidden) ? s.tab_hidden : [])
  const list = []
  for (const id of order) {
    const t = tabById[id]
    if (t && !hidden.has(id) && tabAvailable(id)) list.push(t)
  }
  for (const t of ALL_TABS) {
    if (!order.includes(t.id) && !hidden.has(t.id) && tabAvailable(t.id)) list.push(t)
  }
  return list.length ? list : [availableTabs.value[0] || tabById.overview]
})

function tabFromHash() {
  const h = location.hash.replace(/^#\/?/, '')
  return DEFAULT_IDS.includes(h) ? h : null
}

const initialTab = tabFromHash()
if (initialTab) state.tab = initialTab

watch(() => state.tab, (t) => {
  if (location.hash !== '#' + t) {
    history.replaceState(null, '', '#' + t)
  }
})

// 当前页签被隐藏 / 不再可见时自动跳到第一个可见页签
watch([() => state.tab, tabs], () => {
  const list = tabs.value
  if (list.length && !list.some((t) => t.id === state.tab)) {
    state.tab = list[0].id
  }
}, { immediate: true })

function onHashChange() {
  const t = tabFromHash()
  if (t && t !== state.tab) state.tab = t
}

// ---------------- 页签编排 ----------------
const layoutOpen = ref(false)
const draft = ref([])
const savingLayout = ref(false)

function openLayout() {
  const s = state.snapshot?.settings || {}
  const order = Array.isArray(s.tab_order) && s.tab_order.length ? s.tab_order : DEFAULT_IDS
  const hidden = new Set(Array.isArray(s.tab_hidden) ? s.tab_hidden : [])
  const rows = []
  for (const id of order) {
    if (tabById[id] && tabAvailable(id)) rows.push({ id, label: tabById[id].label, hidden: hidden.has(id) })
  }
  for (const t of availableTabs.value) {
    if (!rows.some((r) => r.id === t.id)) rows.push({ id: t.id, label: t.label, hidden: hidden.has(t.id) })
  }
  draft.value = rows
  layoutOpen.value = true
}

function closeLayout() {
  if (savingLayout.value) return
  layoutOpen.value = false
}

function moveTab(i, d) {
  const j = i + d
  if (j < 0 || j >= draft.value.length) return
  const arr = draft.value.slice()
  const [it] = arr.splice(i, 1)
  arr.splice(j, 0, it)
  draft.value = arr
}

function resetLayout() {
  draft.value = availableTabs.value.map((t) => ({ id: t.id, label: t.label, hidden: false }))
}

const visibleDraft = computed(() => draft.value.filter((t) => !t.hidden).length)

async function saveLayout() {
  if (!visibleDraft.value) {
    toast('至少保留一个显示的页签', 'error')
    return
  }
  const order = draft.value.map((t) => t.id)
  const hidden = draft.value.filter((t) => t.hidden).map((t) => t.id)
  savingLayout.value = true
  try {
    const res = await actions.saveSettings({ tab_order: order, tab_hidden: hidden })
    if (state.snapshot && res?.settings) {
      state.snapshot = { ...state.snapshot, settings: res.settings }
    }
    toast('页签编排已保存', 'ok')
    layoutOpen.value = false
  } catch (e) {
    toast(e.message || '保存失败', 'error')
  } finally {
    savingLayout.value = false
  }
}

const snap = computed(() => state.snapshot)
const dev = computed(() => snap.value?.device || {})
const connected = computed(() => !!dev.value.connected)
const port = computed(() => dev.value.port || '')
const isWifiLink = computed(() => dev.value.kind === 'wifi')
const linkText = computed(() => {
  if (!connected.value) return '等待设备连接'
  return '已连接 ' + (isWifiLink.value ? 'WiFi ' : 'USB ') + port.value
})
const devFw = computed(() => dev.value.pong?.fw || '')
const localFw = computed(() => snap.value?.firmware?.local_version || '')
const verMatch = computed(() => !!(devFw.value && localFw.value && devFw.value === localFw.value))
const flashing = computed(() => !!snap.value?.flash?.busy)

const appInfo = computed(() => state.appInfo)
const autostartOn = computed(() => !!(state.appInfo?.autostart?.enabled))
const trayOn = computed(() => !!state.appInfo?.tray)
const isExe = computed(() => !!state.appInfo?.frozen)

async function loadAppInfo() {
  try { state.appInfo = await actions.appInfo() } catch (e) { /* backend too old */ }
}

async function toggleAutostart() {
  if (!state.appInfo?.autostart?.available) {
    toast('当前平台不支持开机自启', 'error')
    return
  }
  const next = !autostartOn.value
  const r = await run('autostart', () => actions.setAutostart(next))
  if (r) {
    await loadAppInfo()
    toast(next ? (monitorOnly.value
      ? (headless.value ? '已开启开机自启（systemd 用户服务，无桌面也可运行）' : '已开启开机自启（登录 Ubuntu 后自动启动后台监控）')
      : '已开启开机自启（登录后静驻托盘）') : '已关闭开机自启', 'ok')
  }
}

async function minimizeToTray() {
  if (!trayOn.value) { toast('系统托盘未启动', 'error'); return }
  const r = await run('tray', () => actions.tray('hide'))
  if (r) toast(r.hidden ? '已最小化到托盘，点右下角小图标恢复' : '未找到控制台窗口', r.hidden ? 'ok' : 'error')
}

async function openDataDir() {
  await run('openData', () => actions.openFolder('data'))
}

function showAbout() {
  const v = appInfo.value?.version || '1.3.0'
  toast(`BOX3 桌面助手 v${v}${isExe.value ? ' · EXE 版' : ' · 源码运行'}`, 'info')
}

// Clicking the window's X: tell the backend to keep the tray alive.
// The backend also watches the window handle, so this is only a fast hint.
function onBeforeUnload() {
  try {
    const body = new Blob(['{}'], { type: 'application/json' })
    if (navigator.sendBeacon) navigator.sendBeacon('/api/window/closing', body)
    else fetch('/api/window/closing', { method: 'POST', body, keepalive: true })
  } catch (e) { /* closing anyway */ }
}

onMounted(() => {
  startPolling()
  loadAppInfo()
  window.addEventListener('hashchange', onHashChange)
  window.addEventListener('beforeunload', onBeforeUnload)
})
onBeforeUnmount(() => {
  stopPolling()
  window.removeEventListener('hashchange', onHashChange)
  window.removeEventListener('beforeunload', onBeforeUnload)
})

function badge(id) {
  if (id === 'wifi') {
    const ws = snap.value?.device?.wifi_status || {}
    if (ws.state === 'connected') return { text: isWifiLink.value ? 'WiFi' : '已联网', cls: 'ok' }
    if (ws.state === 'connecting') return { text: '连接中', cls: 'warn' }
    if (ws.state === 'failed') return { text: '失败', cls: 'warn' }
    if (ws.state === 'noconf') return { text: '未配网', cls: 'warn' }
    return null
  }
  if (id === 'voice' || id === 'doubao_voice') {
    const v = snap.value?.[id === 'doubao_voice' ? 'doubao_voice' : 'voice']
    if (!v) return null
    if (v.recording) return { text: '录音中', cls: 'warn' }
    if (v.state === 'thinking' || v.state === 'sending') return { text: '处理中', cls: 'warn' }
    if (v.asr_ready) return { text: '就绪', cls: 'ok' }
    if (v.asr_available) return { text: '加载中', cls: 'warn' }
    return { text: '不可用', cls: 'warn' }
  }
  if (id === 'wb') {
    const w = snap.value?.wb
    if (!w) return null
    if (w.today) return { text: '已签', cls: 'ok' }
    return { text: '待签', cls: 'warn' }
  }
  if (id === 'db') {
    const d = snap.value?.db
    if (!d) return null
    if (d.today) return { text: '已签', cls: 'ok' }
    if (!d.valid && !d.ok) return { text: '异常', cls: 'warn' }
    return { text: '待签', cls: 'warn' }
  }
  if (id === 'screen') {
    const s = snap.value?.screen
    if (!s || !s.enabled) return null
    return s.desired ? { text: '息屏中', cls: 'warn' } : { text: '亮屏', cls: 'ok' }
  }
  if (id === 'update') {
    const u = snap.value?.update
    if (!u) return null
    if (u.pc_available) return { text: '新版本', cls: 'warn' }
    if (u.fw_available) return { text: '固件', cls: 'warn' }
    return null
  }
  if (id === 'firmware') {
    if (flashing.value) return { text: '烧录中', cls: 'warn' }
    if (!devFw.value || !localFw.value) return null
    return verMatch.value ? { text: '最新', cls: 'ok' } : { text: '可更新', cls: 'warn' }
  }
  return null
}

async function quitApp() {
  if (!window.confirm('退出 BOX3 控制台？后台服务将停止，设备会回到等待连接页面。')) return
  try { await actions.shutdown() } catch (e) { /* ignore */ }
  setTimeout(() => window.close(), 150)
}

function switchTab(id) {
  state.tab = id
}
</script>

<template>
  <div class="app">
    <header class="topbar">
      <div class="brand">
        <div class="brand-mark">
          <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="#22d3ee" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">
            <path d="M12 2.5 20.5 7v10L12 21.5 3.5 17V7L12 2.5Z" />
            <path d="M3.5 7 12 11.7 20.5 7" />
            <path d="M12 11.7v9.8" />
          </svg>
        </div>
        <div>
          <div class="brand-name">BOX3 桌面助手</div>
          <div class="brand-sub">ESP32-S3 Control Console</div>
        </div>
      </div>

      <div class="top-spacer" />

      <span class="status-pill" :class="connected ? 'on' : 'off'">
        <span class="dot"></span>
        {{ linkText }}
      </span>
      <span v-if="devFw" class="chip" :class="verMatch ? 'green' : 'amber'">
        设备固件 <b>v{{ devFw }}</b>
      </span>
      <span v-if="localFw" class="chip">
        本地固件 <b>v{{ localFw }}</b>
      </span>
      <button class="btn ghost sm" title="退出控制台" @click="quitApp">退出</button>
    </header>

    <div class="body">
      <aside class="sidebar">
        <div class="nav-label nav-label-row">
          <span>控制台</span>
          <button class="nav-edit-btn" title="页签编排：自定义显示哪些页签与顺序" @click="openLayout">
            <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M4 7h10M18 7h2M4 17h2M10 17h10"/><circle cx="16" cy="7" r="2.2"/><circle cx="8" cy="17" r="2.2"/></svg>
            <span>编排</span>
          </button>
        </div>
        <button
          v-for="t in tabs"
          :key="t.id"
          class="nav-item"
          :class="{ active: state.tab === t.id }"
          @click="switchTab(t.id)"
        >
          <!-- icons -->
          <svg v-if="t.id === 'overview'" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="4" width="18" height="13" rx="2.5"/><path d="M8 21h8M12 17v4"/></svg>
          <svg v-else-if="t.id === 'wifi'" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M2.5 9a15 15 0 0 1 19 0"/><path d="M5.8 12.6a10 10 0 0 1 12.4 0"/><path d="M9.2 16.1a5 5 0 0 1 5.6 0"/><circle cx="12" cy="19.4" r="0.9" fill="currentColor"/></svg>
          <svg v-else-if="t.id === 'monitor'" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M3 17l4.5-5 4 3.2L15.5 9 21 13"/><path d="M3 4v16h18"/></svg>
          <svg v-else-if="t.id === 'voice' || t.id === 'doubao_voice'" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><rect x="9" y="2.5" width="6" height="11" rx="3"/><path d="M5.5 11a6.5 6.5 0 0 0 13 0M12 17.5V21M8.5 21h7"/></svg>
          <svg v-else-if="t.id === 'wb'" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M12 3l2.6 5.6 6.1.8-4.5 4.2 1.2 6L12 16.8 6.6 19.6l1.2-6L3.3 9.4l6.1-.8L12 3Z"/></svg>
          <svg v-else-if="t.id === 'db'" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M4 5.5A2.5 2.5 0 0 1 6.5 3h11A2.5 2.5 0 0 1 20 5.5v8a2.5 2.5 0 0 1-2.5 2.5H12l-4.5 3.6V16H6.5A2.5 2.5 0 0 1 4 13.5Z"/><path d="M8.5 8.5h7M8.5 11.5h4.5"/></svg>
          <svg v-else-if="t.id === 'screen'" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M20.5 14.5A8.5 8.5 0 0 1 9.5 3.5a8.5 8.5 0 1 0 11 11Z"/></svg>
          <svg v-else-if="t.id === 'update'" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M12 3v11"/><path d="m7.5 10 4.5 4.5L16.5 10"/><path d="M4 17v2.5A1.5 1.5 0 0 0 5.5 21h13a1.5 1.5 0 0 0 1.5-1.5V17"/></svg>
          <svg v-else width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><rect x="6" y="6" width="12" height="12" rx="2"/><path d="M9 2v4M15 2v4M9 18v4M15 18v4M2 9h4M2 15h4M18 9h4M18 15h4"/></svg>
          <span>{{ t.label }}</span>
          <span v-if="badge(t.id)" class="nav-badge" :class="badge(t.id).cls">{{ badge(t.id).text }}</span>
        </button>

        <div class="sidebar-tools">
          <button class="tool-btn" :class="{ active: autostartOn }"
                  :title="autostartOn ? '开机自动启动：已开启（点击关闭）' : '开机自动启动：已关闭（点击开启）'"
                  @click="toggleAutostart">
            <svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M12 2.5v9"/><path d="M6.4 6.1a8.5 8.5 0 1 0 11.2 0"/></svg>
          </button>
          <button class="tool-btn" :class="{ disabled: !trayOn }" title="最小化到系统托盘（右下角小图标）" @click="minimizeToTray">
            <svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="4" width="18" height="14" rx="2"/><path d="M8 21h8"/><path d="M9 12.5 12 15.5 15 12.5"/></svg>
          </button>
          <button class="tool-btn" title="打开数据目录（缓存 / 录音）" @click="openDataDir">
            <svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M3 6.5A1.5 1.5 0 0 1 4.5 5h4l2 2.5h9A1.5 1.5 0 0 1 21 9v9.5a1.5 1.5 0 0 1-1.5 1.5h-15A1.5 1.5 0 0 1 3 18.5Z"/></svg>
          </button>
          <button class="tool-btn" title="关于 / 版本" @click="showAbout">
            <svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="9"/><path d="M12 11v5"/><circle cx="12" cy="7.8" r="0.9" fill="currentColor" stroke="none"/></svg>
          </button>
          <span class="tools-label">桌面功能</span>
        </div>

        <div class="sidebar-foot">
          <template v-if="monitorOnly">
            <b>Linux 监控模式{{ headless ? ' · 无桌面' : '' }}</b><br />
            仅开放设备概览 / 无线网络 / 电脑监控<br />
          </template>
          <b>快捷键说明</b><br />
          K0 下一屏 · K2 上一屏<br />
          K1 腾讯 / 豆包语音助手 · 设备 7 页<br />
          触摸可点页签或滑动切换
        </div>
      </aside>

      <main class="main">
        <div class="content">
          <div v-if="state.offline" class="offline-banner">
            <span class="dot" style="width:8px;height:8px;border-radius:50%;background:currentColor"></span>
            无法连接本地后台服务（python pc/box3_hub_gui.py 是否已退出？）
          </div>
          <div v-if="!state.offline && state.tab !== 'update' && tabAvailable('update') && snap?.update?.pc_available"
               class="offline-banner update-banner" @click="switchTab('update')">
            <span class="dot" style="width:8px;height:8px;border-radius:50%;background:currentColor"></span>
            发现新版本 v{{ snap.update.latest_version }}（当前 v{{ snap.update.current_version }}），点击前往更新
          </div>
          <div v-else-if="!state.offline && state.tab !== 'update' && tabAvailable('update') && snap?.update?.fw_available"
               class="offline-banner update-banner" @click="switchTab('update')">
            <span class="dot" style="width:8px;height:8px;border-radius:50%;background:currentColor"></span>
            设备固件可升级到 v{{ snap.update.latest_fw }}，点击前往更新
          </div>
          <div v-if="state.loading && !snap" class="empty-state">
            <span class="spinner"></span>
            <span>正在读取控制台状态…</span>
          </div>
          <template v-else-if="snap">
            <OverviewTab v-if="state.tab === 'overview'" class="tab-enter" />
            <WifiTab v-else-if="state.tab === 'wifi'" class="tab-enter" />
            <MonitorTab v-else-if="state.tab === 'monitor'" class="tab-enter" />
            <VoiceTab v-else-if="state.tab === 'voice'" target="tencent" class="tab-enter" />
            <VoiceTab v-else-if="state.tab === 'doubao_voice'" target="doubao" class="tab-enter" />
            <WbTab v-else-if="state.tab === 'wb'" class="tab-enter" />
            <DbTab v-else-if="state.tab === 'db'" class="tab-enter" />
            <ScreenTab v-else-if="state.tab === 'screen'" class="tab-enter" />
            <UpdateTab v-else-if="state.tab === 'update'" class="tab-enter" />
            <FirmwareTab v-else-if="state.tab === 'firmware'" class="tab-enter" />
          </template>
        </div>
        <LogPanel />
      </main>
    </div>

    <!-- 页签编排弹窗 -->
    <transition name="toast">
      <div v-if="layoutOpen" class="tab-edit-mask" @click.self="closeLayout">
        <div class="tab-edit">
          <div class="card-head">
            <div class="card-title">页签编排</div>
            <div class="spacer"></div>
            <button class="btn ghost sm" :disabled="savingLayout" @click="closeLayout">关闭</button>
          </div>
          <div class="tab-edit-sub">自定义控制台侧边栏显示哪些页签以及它们的上下顺序；保存后立即生效并持久保存（重启控制台后仍保留）。</div>
          <div class="tab-edit-list">
            <div v-for="(t, i) in draft" :key="t.id" class="tab-edit-row" :class="{ off: t.hidden }">
              <button class="tab-edit-eye" :title="t.hidden ? '点击显示该页签' : '点击隐藏该页签'" @click="t.hidden = !t.hidden">
                <svg v-if="!t.hidden" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M2.5 12S6 5.5 12 5.5 21.5 12 21.5 12 18 18.5 12 18.5 2.5 12 2.5 12Z"/><circle cx="12" cy="12" r="3"/></svg>
                <svg v-else width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M3 3l18 18"/><path d="M10.6 6.1A9.6 9.6 0 0 1 12 6c6 0 9.5 6 9.5 6a15.7 15.7 0 0 1-3.2 3.9M6.5 7.4A15.5 15.5 0 0 0 2.5 12S6 18 12 18c1.5 0 2.9-.4 4.1-.9"/></svg>
              </button>
              <span class="tab-edit-name">{{ t.label }}</span>
              <span class="tab-edit-state" :class="{ off: t.hidden }">{{ t.hidden ? '已隐藏' : '显示' }}</span>
              <div class="spacer"></div>
              <button class="btn ghost sm" :disabled="i === 0" @click="moveTab(i, -1)">上移</button>
              <button class="btn ghost sm" :disabled="i === draft.length - 1" @click="moveTab(i, 1)">下移</button>
            </div>
          </div>
          <div class="row mt-16">
            <button class="btn primary" :disabled="savingLayout" @click="saveLayout">
              <span v-if="savingLayout" class="spinner"></span>保存编排
            </button>
            <button class="btn" :disabled="savingLayout" @click="resetLayout">恢复默认</button>
            <div class="spacer"></div>
            <span class="tab-edit-sub" style="margin: 0">当前显示 {{ visibleDraft }} / {{ draft.length }} 个页签</span>
          </div>
        </div>
      </div>
    </transition>

    <transition name="toast">
      <div v-if="state.toast" class="toast" :class="state.toast.kind">{{ state.toast.text }}</div>
    </transition>
  </div>
</template>
