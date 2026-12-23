<script setup>
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { state, actions, toast } from '../store'
import { fmtTime } from '../format'

const snap = computed(() => state.snapshot)
const dev = computed(() => snap.value?.device || {})
const pong = computed(() => dev.value.pong || {})
const ws = computed(() => dev.value.wifi_status || {})
const lan = computed(() => snap.value?.wifi || {})
const ble = computed(() => snap.value?.ble || {})
const connected = computed(() => !!dev.value.connected)

const wantKind = computed(() => dev.value.want_kind || 'auto')
const kindLabel = computed(() => ({ wifi: '仅 WiFi', serial: '仅 USB 串口', auto: '自动' }[wantKind.value] || '自动'))

const wifiState = computed(() => ws.value.state || '')
const wsRssi = computed(() => {
  const r = Number(ws.value.rssi)
  return Number.isFinite(r) && r !== 0 ? r : null
})
const rssiLevel = computed(() => {
  const r = wsRssi.value
  if (r === null) return 0
  if (r >= -55) return 4
  if (r >= -67) return 3
  if (r >= -78) return 2
  return 1
})

const REASON_ZH = { 15: '密码错误', 14: '密码错误', 202: '密码错误', 204: '密码错误', 2: '密码错误',
  201: '找不到该网络', 210: '找不到该网络', 211: '找不到该网络', 212: '找不到该网络',
  203: '连接被路由器拒绝', 205: '连接超时', 200: '连接超时' }
function reasonText() {
  const r = Number(ws.value.rsn || 0)
  if (!r) return ''
  return REASON_ZH[r] || ('错误码 ' + r)
}

const heroClass = computed(() => {
  if (wifiState.value === 'connected') return 'ok'
  if (wifiState.value === 'failed') return 'bad'
  if (wifiState.value === 'connecting') return 'warn'
  return 'idle'
})
const heroTitle = computed(() => {
  const ssid = ws.value.ssid || ''
  switch (wifiState.value) {
    case 'connected':
      return '已连接 ' + (ssid || '无线网络')
    case 'connecting':
      return '正在连接 ' + (ssid || '无线网络') + '…'
    case 'failed':
      return '连接 ' + (ssid || '无线网络') + ' 失败' + (reasonText() ? '：' + reasonText() : '')
    case 'noconf':
      return '尚未配置无线网络'
    default:
      return connected.value ? '等待设备回报无线状态…' : '设备未连接'
  }
})
const heroSub = computed(() => {
  switch (wifiState.value) {
    case 'connected': {
      const parts = []
      if (ws.value.ip) parts.push('IP ' + ws.value.ip)
      if (wsRssi.value !== null) parts.push('信号 ' + wsRssi.value + ' dBm')
      if (dev.value.kind === 'wifi') parts.push('监控数据正通过 WiFi 传输')
      else if (dev.value.kind === 'serial') parts.push('当前经 USB 串口传输，拔掉数据线也可走 WiFi')
      return parts.join(' · ') || '—'
    }
    case 'connecting':
      return '等待路由器分配地址，请稍候（设备屏幕同步显示连接中）'
    case 'failed':
      return (ws.value.ssid ? '已保存凭据：' + ws.value.ssid + ' · ' : '') + '请在设备屏幕重试，或用右侧蓝牙配网重新输入密码'
    case 'noconf':
      return '在设备屏幕点按进入「无线网络」页选择 WiFi，或用右侧「蓝牙配网」'
    default:
      return connected.value ? '' : '连接设备后可查看 WiFi 状态'
  }
})

const blePhaseIdx = computed(() => {
  const p = ble.value.phase
  return { starting: 0, finding: 0, connecting: 1, writing: 2, waiting: 3, done: 4 }[p] ?? -1
})
const BLE_STEPS = ['搜索设备', '连接蓝牙', '写入凭据', '设备联网', '完成']

/* ---------------- connection mode ---------------- */
async function setMode(mode) {
  try {
    await actions.setMode(mode)
    toast('连接方式已切换为：' + ({ auto: '自动（优先 WiFi，其次 USB 串口）', wifi: '仅 WiFi', serial: '仅 USB 串口' }[mode]), 'ok')
  } catch (e) {
    toast(e.message || '切换失败', 'error')
  }
}

/* ---------------- device wifi control ---------------- */
async function refreshWifi() {
  state.busy.wifiQ = true
  try {
    await actions.wifiQuery()
  } catch (e) {
    toast(e.message || '刷新失败', 'error')
  } finally {
    setTimeout(() => { state.busy.wifiQ = false }, 600)
  }
}
async function scanOnDevice() {
  try {
    await actions.wifiScan()
    toast('已请求设备重新扫描周边 WiFi', 'ok')
  } catch (e) {
    toast(e.message || '操作失败', 'error')
  }
}
async function forgetStored() {
  if (!window.confirm('清除设备上保存的 WiFi 配置？清除后设备将断开当前网络并进入未配网状态（需重新配网）。')) return
  try {
    const addr = selectedAddr.value || ''
    await actions.bleForget(addr)
    toast('正在通过蓝牙清除设备保存的 WiFi…', 'info')
  } catch (e) {
    toast(e.message || '发送失败', 'error')
  }
}

/* ---------------- LAN discovery ---------------- */
const discovering = ref(false)
async function discover() {
  if (discovering.value) return
  discovering.value = true
  try {
    const res = await actions.discover(1.6)
    toast(res.devices && res.devices.length ? ('发现 ' + res.devices.length + ' 台 BOX3') : '未发现局域网内的 BOX3 设备', res.devices && res.devices.length ? 'ok' : 'info')
  } catch (e) {
    toast(e.message || '发现失败', 'error')
  } finally {
    discovering.value = false
  }
}
async function connectVia(host) {
  try {
    await actions.setMode('wifi', host)
    toast('正在通过 WiFi 连接 ' + host + ' …', 'ok')
  } catch (e) {
    toast(e.message || '连接失败', 'error')
  }
}

/* ---------------- BLE provisioning ---------------- */
const form = reactive({ ssid: '', pass: '', address: '', showPass: false })
const selectedAddr = computed(() => form.address)
const clients = computed(() => ble.value.clients || [])
const aps = computed(() => ble.value.aps || [])
const bleBusy = computed(() => !!(ble.value.busy || ble.value.scanning))
const selectedClient = computed(() => clients.value.find((c) => c.address === form.address) || null)

function pickClient(c) {
  if (ble.value.busy) return
  form.address = form.address === c.address ? '' : c.address
}
async function scanBle() {
  try {
    await actions.bleScan()
    toast('正在扫描蓝牙配网设备（约 5 秒）…', 'info')
  } catch (e) {
    toast(e.message || '蓝牙扫描失败', 'error')
  }
}
async function loadAps() {
  try {
    await actions.bleAps(form.address || '')
    toast('正在通过蓝牙读取设备周边 WiFi…', 'info')
  } catch (e) {
    toast(e.message || '读取失败', 'error')
  }
}
function pickAp(ap) {
  if (ble.value.busy) return
  form.ssid = ap[0]
  if (!ap[2]) form.pass = ''
}
async function startProvision() {
  const ssid = (form.ssid || '').trim()
  if (!ssid) return toast('请先选择或填写 WiFi 名称', 'error')
  if (ssid.length && new TextEncoder().encode(ssid).length > 32) return toast('WiFi 名称过长（最多 32 字节）', 'error')
  try {
    await actions.bleProvision(form.address || '', ssid, form.pass || '')
    toast('已开始蓝牙配网，请保持设备在电脑附近…', 'info')
  } catch (e) {
    toast(e.message || '配网请求失败', 'error')
  }
}

// 自动选中扫描到的第一个 BOX3 设备
watch(clients, (list) => {
  if ((!form.address || !list.some((c) => c.address === form.address)) && list.length) {
    form.address = list[0].address
  }
}, { immediate: true })

// 配网/清除结果提示
watch(() => ble.value.phase, (p, old) => {
  if (p === old) return
  if (p === 'error') toast(ble.value.message || '蓝牙操作失败', 'error')
  else if (p === 'done') toast(ble.value.message || '蓝牙配网成功', 'ok')
})

onMounted(() => {
  if (connected.value) actions.wifiQuery().catch(() => {})
})
</script>

<template>
  <div class="stack">
    <div class="hint">
      <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M5 12.5a10 10 0 0 1 14 0M8.5 16a5.5 5.5 0 0 1 7 0M12 19.5h.01"/></svg>
      <div>
        设备支持两种无线用法：<b>① 给设备配网</b> —— 在设备屏幕上选择 WiFi 并输入密码，或直接用本页「蓝牙配网」写入凭据（无需数据线）；
        <b>② 经 WiFi 传输监控数据</b> —— 设备联网后，控制台自动优先通过局域网 TCP 8266 连接设备，串口只用于烧录固件。
      </div>
    </div>

    <div class="overview-grid">
      <!-- ================= left column ================= -->
      <div class="stack">
        <div class="card">
          <div class="card-head">
            <div>
              <div class="card-title">设备无线网络</div>
              <div class="card-sub">设备端 WiFi 状态 · 每 2 秒同步一次</div>
            </div>
            <div class="spacer"></div>
            <span class="chip" :class="heroClass === 'ok' ? 'green' : (heroClass === 'bad' ? 'red' : (heroClass === 'warn' ? 'amber' : ''))">
              <span class="wdot" :class="heroClass"></span>{{ { connected: '已联网', connecting: '连接中', failed: '连接失败', noconf: '未配网' }[wifiState] || '未知' }}
            </span>
            <button class="btn sm ghost" :disabled="!connected || state.busy.wifiQ" @click="refreshWifi">
              <span v-if="state.busy.wifiQ" class="spinner"></span>刷新状态
            </button>
          </div>

          <!-- connection mode -->
          <div class="row mb-12">
            <span class="text-faint" style="font-size: 12px; width: 62px">连接方式</span>
            <div class="seg">
              <button :class="{ on: wantKind === 'auto', cyan: wantKind === 'auto' }" @click="setMode('auto')">自动</button>
              <button :class="{ on: wantKind === 'wifi', green: wantKind === 'wifi' }" @click="setMode('wifi')">仅 WiFi</button>
              <button :class="{ on: wantKind === 'serial', violet: wantKind === 'serial' }" @click="setMode('serial')">仅 USB 串口</button>
            </div>
            <span class="text-faint" style="font-size: 11.5px">当前：{{ kindLabel }}（自动 = 优先 WiFi，失败回退串口）</span>
          </div>

          <!-- hero status -->
          <div class="wifi-hero" :class="heroClass">
            <div class="wh-ico">
              <svg v-if="heroClass === 'ok'" width="26" height="26" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M2.5 9a15 15 0 0 1 19 0M5.8 12.6a10 10 0 0 1 12.4 0M9.2 16.1a5 5 0 0 1 5.6 0"/><circle cx="12" cy="19.4" r="1" fill="currentColor"/></svg>
              <svg v-else-if="heroClass === 'warn'" width="26" height="26" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M12 3a9 9 0 1 0 9 9"/><path d="M12 7v5l3 2"/></svg>
              <svg v-else-if="heroClass === 'bad'" width="26" height="26" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="9"/><path d="M9 9l6 6M15 9l-6 6"/></svg>
              <svg v-else width="26" height="26" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M2.5 9a15 15 0 0 1 19 0M5.8 12.6a10 10 0 0 1 12.4 0"/><path d="M3 3l18 18"/></svg>
            </div>
            <div class="wh-body">
              <div class="wh-title">{{ heroTitle }}</div>
              <div class="wh-sub">{{ heroSub }}</div>
            </div>
            <div v-if="wsRssi !== null" class="wh-rssi" :title="'信号 ' + wsRssi + ' dBm'">
              <span v-for="n in 4" :key="n" class="sig" :class="{ on: n <= rssiLevel }" :style="{ height: (4 + n * 3) + 'px' }"></span>
              <small>{{ wsRssi }} dBm</small>
            </div>
          </div>

          <div class="row mt-12">
            <button class="btn sm ghost" :disabled="!connected" @click="scanOnDevice">让设备重新扫描</button>
            <button class="btn sm ghost danger-text" :disabled="!ws.has || ws.has === '0'" @click="forgetStored">忘记已保存网络</button>
            <div class="spacer"></div>
            <span class="text-faint" style="font-size: 11.5px">最近同步：{{ dev.wifi_ts ? fmtTime(dev.wifi_ts) : '—' }}</span>
          </div>

          <div class="info-list mt-12">
            <div class="info-row">
              <span class="k">当前传输链路</span>
              <span class="v">
                <template v-if="dev.kind === 'wifi'">WiFi 局域网 <span class="mono">TCP 8266</span></template>
                <template v-else-if="dev.kind === 'serial'">USB 串口 <span class="mono">{{ dev.port }}</span></template>
                <template v-else>未连接</template>
                <span v-if="pong.tr" class="chip ml-8" :class="pong.tr === 'tcp' ? 'green' : 'violet'" style="padding: 1px 7px; font-size: 11px">{{ pong.tr === 'tcp' ? '正在走 WiFi' : '正在走 USB' }}</span>
              </span>
            </div>
            <div class="info-row"><span class="k">设备 IP 地址</span><span class="v mono">{{ ws.ip && ws.ip !== '0.0.0.0' ? ws.ip : '—' }}</span></div>
            <div class="info-row"><span class="k">当前 SSID</span><span class="v">{{ ws.ssid || '—' }}</span></div>
            <div class="info-row"><span class="k">设备扫描到的热点</span><span class="v">{{ ws.ap !== undefined ? ws.ap + ' 个' : '—' }}</span></div>
            <div class="info-row">
              <span class="k">已保存凭据</span>
              <span class="v">{{ ws.has === '1' ? '已保存（重启自动重连）' : '未保存' }}</span>
            </div>
            <div class="info-row">
              <span class="k">蓝牙配网广播名</span>
              <span class="v mono">{{ ws.ble || pong.ble || '—' }}
                <span class="chip ml-8" :class="pong.bleerr === '0' ? 'green' : 'amber'" style="padding: 1px 7px; font-size: 11px">{{ pong.bleerr === '0' ? '就绪' : '未就绪' }}</span>
              </span>
            </div>
            <div class="info-row"><span class="k">设备屏幕提示</span><span class="v">{{ ws.state === 'connected' ? '等待电脑连接（已显示 WiFi / IP）' : (ws.state === 'noconf' ? '尚未连接无线网络 · 点屏幕配置' : (ws.state === 'connecting' ? '正在连接无线网络…' : (ws.state === 'failed' ? '连接失败 · 点屏幕重试' : '—'))) }}</span></div>
          </div>
        </div>

        <div class="card">
          <div class="card-head">
            <div class="card-title">设备端配网（屏幕操作）</div>
            <div class="card-sub">不依赖电脑，直接在 BOX3 触摸屏上完成</div>
          </div>
          <div class="steps">
            <div class="step"><b>1</b><div><span>点按设备屏幕任意位置，进入「无线网络」页</span><small>顶部第 4 个页签为琥珀色无线图标</small></div></div>
            <div class="step"><b>2</b><div><span>点「刷新」等待扫描，选中你的 WiFi</span><small>仅支持 2.4GHz；列表按信号强弱排序，<span class="mono">&lt; &gt;</span> 翻页</small></div></div>
            <div class="step"><b>3</b><div><span>用屏幕键盘输入密码（至少 8 位），点「确定」</span><small>数字/字母/符号三种键盘，<span class="mono">^</span> 切大小写，<span class="mono">?123</span> 切符号</small></div></div>
            <div class="step"><b>4</b><div><span>连接成功后自动返回监控页，之后无需数据线</span><small>密码错误 / 找不到网络 / 超时都会在屏幕给出中文提示</small></div></div>
          </div>
          <div class="hint mt-12">
            <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="9"/><path d="M12 8v.01M11 12h1v4h1"/></svg>
            <div>配网成功后设备会记住该 WiFi，下次上电自动重连；更换网络时可在设备屏幕或本页重新配网 / 忘记网络。</div>
          </div>
        </div>
      </div>

      <!-- ================= right column ================= -->
      <div class="stack">
        <div class="card">
          <div class="card-head">
            <div>
              <div class="card-title">蓝牙配网</div>
              <div class="card-sub">电脑通过 BLE 写入 WiFi 凭据 · 无需数据线</div>
            </div>
            <div class="spacer"></div>
            <span class="chip" :class="bleBusy ? 'amber' : (ble.available === false ? 'red' : 'cyan')">
              <span v-if="bleBusy" class="spinner" style="width: 11px; height: 11px; margin-right: 4px"></span>
              {{ ble.scanning ? '扫描中' : (ble.busy ? '配网中' : (ble.available === false ? '蓝牙不可用' : '就绪')) }}
            </span>
          </div>

          <!-- step 1: pick device -->
          <div class="ble-step-title"><b>1</b> 选择配网设备
            <button class="btn sm ghost ml-8" :disabled="bleBusy" @click="scanBle">
              <span v-if="ble.scanning" class="spinner"></span>扫描蓝牙设备
            </button>
          </div>
          <div v-if="clients.length" class="ble-clients">
            <button
              v-for="c in clients"
              :key="c.address"
              class="ble-client"
              :class="{ on: form.address === c.address }"
              :disabled="ble.busy"
              @click="pickClient(c)"
            >
              <span class="radio"></span>
              <span class="bc-name">{{ c.name }}</span>
              <span class="bc-addr mono">{{ c.address }}</span>
              <span class="bc-rssi">{{ c.rssi }} dBm</span>
            </button>
          </div>
          <div v-else class="ble-empty">
            {{ ble.scanning ? '正在扫描附近的 BOX3 蓝牙广播…' : '还没有扫描。点击「扫描蓝牙设备」，找到名字以 BOX3- 开头的设备。' }}
          </div>
          <div v-if="ble.error" class="hint error mt-8" style="padding: 8px 12px">{{ ble.error }}</div>

          <!-- step 2: pick wifi -->
          <div class="ble-step-title mt-16"><b>2</b> 选择设备可搜到的 WiFi
            <button class="btn sm ghost ml-8" :disabled="bleBusy || ble.aps_busy || !form.address" @click="loadAps">
              <span v-if="ble.aps_busy" class="spinner"></span>读取设备周边 WiFi
            </button>
          </div>
          <div v-if="aps.length" class="ap-list">
            <button
              v-for="ap in aps"
              :key="ap[0]"
              class="ap-item"
              :class="{ on: form.ssid === ap[0] }"
              :disabled="ble.busy"
              @click="pickAp(ap)"
            >
              <svg v-if="ap[2]" width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="5" y="11" width="14" height="9" rx="2"/><path d="M8 11V8a4 4 0 0 1 8 0v3"/></svg>
              <svg v-else width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="5" y="11" width="14" height="9" rx="2"/><path d="M8 11V8a4 4 0 0 1 7.5-2"/></svg>
              <span class="ap-ssid">{{ ap[0] }}</span>
              <span class="ap-rssi">{{ ap[1] }} dBm</span>
            </button>
          </div>
          <div v-else class="ble-empty">
            {{ ble.aps_busy ? '设备正在扫描周边 WiFi（约 3~6 秒）…' : (ble.aps_error ? ('读取失败：' + ble.aps_error) : '点「读取设备周边 WiFi」可直接从设备扫描结果里选，也可以在下方手动输入 SSID。') }}
          </div>

          <!-- step 3: credentials -->
          <div class="ble-step-title mt-16"><b>3</b> 填写 WiFi 名称与密码</div>
          <div class="ble-form">
            <div class="field">
              <span class="field-label" style="width: 58px">WiFi 名称</span>
              <input class="input" v-model.trim="form.ssid" :disabled="ble.busy" placeholder="SSID，例如 WIFI_INFO" maxlength="32" autocomplete="off" spellcheck="false" />
            </div>
            <div class="field">
              <span class="field-label" style="width: 58px">WiFi 密码</span>
              <div class="pass-wrap">
                <input class="input" v-model="form.pass" :type="form.showPass ? 'text' : 'password'" :disabled="ble.busy"
                       placeholder="开放网络可留空" maxlength="64" autocomplete="new-password" spellcheck="false"
                       @keyup.enter="startProvision" />
                <button class="btn sm ghost" type="button" @click="form.showPass = !form.showPass">{{ form.showPass ? '隐藏' : '显示' }}</button>
              </div>
            </div>
          </div>

          <div class="row mt-12">
            <button class="btn primary" :disabled="bleBusy || !form.ssid || !form.address" @click="startProvision">
              <span v-if="ble.busy" class="spinner"></span>开始蓝牙配网
            </button>
            <span class="text-faint" style="font-size: 11.5px">
              {{ form.address ? ('目标设备：' + (selectedClient ? selectedClient.name : form.address)) : '请先扫描并选择设备' }}
            </span>
          </div>

          <!-- progress -->
          <div v-if="ble.busy || ble.phase === 'done' || ble.phase === 'error' || ble.phase === 'forget'" class="ble-progress" :class="ble.phase">
            <div v-if="ble.phase !== 'forget'" class="phase-steps">
              <div v-for="(s, i) in BLE_STEPS" :key="s" class="phase" :class="{ done: blePhaseIdx > i || ble.phase === 'done', cur: blePhaseIdx === i && ble.phase !== 'done' && ble.phase !== 'error', err: ble.phase === 'error' && blePhaseIdx === i }">
                <span class="ph-dot"><span v-if="blePhaseIdx === i && ble.busy" class="spinner" style="width: 10px; height: 10px"></span></span>
                <span class="ph-label">{{ s }}</span>
              </div>
            </div>
            <div class="ble-msg" :class="ble.phase">
              <span v-if="ble.busy" class="spinner"></span>
              <span>{{ ble.message || (ble.busy ? '处理中…' : '') }}</span>
            </div>
            <div v-if="ble.phase === 'done' && ble.result" class="ble-result">
              设备 <b>{{ ble.result.name }}</b> 已连上 <b>{{ ble.result.ssid }}</b> · IP <b class="mono">{{ ble.result.ip }}</b> · 信号 {{ ble.result.rssi }} dBm
              <div class="text-faint" style="font-size: 11.5px; margin-top: 4px">若「连接方式」为自动 / 仅 WiFi，控制台会自动经该 IP 建立监控链路，拔掉数据线也能继续使用。</div>
            </div>
          </div>
        </div>

        <div class="card">
          <div class="card-head">
            <div>
              <div class="card-title">局域网设备发现</div>
              <div class="card-sub">UDP 广播 8267 · 仅能发现已连上同一局域网的设备</div>
            </div>
            <div class="spacer"></div>
            <span v-if="lan.devices && lan.devices.length" class="chip green">{{ lan.devices.length }} 台在线</span>
            <button class="btn sm" :disabled="discovering" @click="discover">
              <span v-if="discovering" class="spinner"></span>发现设备
            </button>
          </div>

          <div v-if="lan.devices && lan.devices.length" class="lan-list">
            <div v-for="d in lan.devices" :key="d.ip" class="lan-item">
              <div class="lan-ico">
                <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="4" width="18" height="12" rx="2"/><path d="M8 20h8M12 16v4"/></svg>
              </div>
              <div class="lan-main">
                <div class="lan-name">{{ d.name || 'BOX3' }} <span class="chip ml-8" style="padding: 0 7px; font-size: 11px">fw {{ d.fw || '?' }}</span></div>
                <div class="lan-ip mono">{{ d.ip }}:{{ d.port || 8266 }}</div>
              </div>
              <button class="btn sm ghost" :disabled="dev.want_kind === 'wifi' && dev.host === d.ip && dev.connected" @click="connectVia(d.ip)">
                {{ (dev.kind === 'wifi' && dev.host === d.ip) ? '已通过 WiFi 连接' : '经 WiFi 连接' }}
              </button>
            </div>
          </div>
          <div v-else class="ble-empty">
            尚未发现设备。设备需先连上路由器（可通过设备屏幕或蓝牙配网），且与本机在同一网段、路由器未开启 AP 隔离。
            <span v-if="lan.last_scan" class="text-faint"> · 上次扫描 {{ fmtTime(lan.last_scan) }}</span>
          </div>
        </div>

        <div class="card tight">
          <div class="card-head">
            <div class="card-title">BLE 配网协议（v1.4.0 固件）</div>
          </div>
          <div class="info-list">
            <div class="info-row"><span class="k">广播名称</span><span class="v mono">BOX3-XXXX（MAC 后两字节）</span></div>
            <div class="info-row"><span class="k">Service</span><span class="v mono">8e9a0001-…-626f78337072</span></div>
            <div class="info-row"><span class="k">INFO · 只读</span><span class="v mono">…0002 → 状态 JSON（st/ssid/ip/rssi/rsn）</span></div>
            <div class="info-row"><span class="k">CTRL · 写入</span><span class="v mono">…0003 → "SCAN" / "FORGET"</span></div>
            <div class="info-row"><span class="k">SCAN · 只读</span><span class="v mono">…0004 → 设备周边 WiFi 列表 JSON</span></div>
            <div class="info-row"><span class="k">CRED · 写入</span><span class="v mono">…0005 → {"ssid":"…","pass":"…"}</span></div>
          </div>
        </div>
      </div>
    </div>
  </div>
</template>
