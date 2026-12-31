<script setup>
import { computed, onMounted, ref, watch } from 'vue'
import { state, actions, run, toast } from '../store'
import { PAGE_NAMES, PAGE_ACCENTS, fmtTime, fmtDateTime } from '../format'

const snap = computed(() => state.snapshot)
const dev = computed(() => snap.value?.device || {})
const pong = computed(() => dev.value.pong || {})
const ver = computed(() => dev.value.ver || {})
const firmware = computed(() => snap.value?.firmware || {})
const connected = computed(() => !!dev.value.connected)
const preview = computed(() => snap.value?.preview || {})
const ports = computed(() => snap.value?.ports || [])
const settings = computed(() => snap.value?.settings || {})
const flash = computed(() => snap.value?.flash || {})

const pageIdx = computed(() => {
  const p = Number(pong.value.page)
  return Number.isFinite(p) && pong.value.page !== undefined ? p : -1
})
// 设备顶部页签顺序：硬盘（负一屏）在最左，其后 电脑监控 / 腾讯语音助手 / 豆包语音助手 / 签腾讯 / 豆包签到 / 无线网络
const pageOrder = [4, 0, 1, 6, 2, 5, 3]

const selectedPort = ref('')
watch(
  () => [dev.value.port, dev.value.want_port],
  ([port, want]) => {
    if (port) selectedPort.value = port
    else if (want && !selectedPort.value) selectedPort.value = want
  },
  { immediate: true }
)

const checks = computed(() => {
  const p = pong.value
  return [
    { k: '板载显示屏', v: p.board === '1' ? '正常' : '未检测到', ok: p.board === '1' },
    { k: '内存分配', v: p.alloc === '1' ? '正常' : '异常', ok: p.alloc === '1' },
    { k: '板载麦克风', v: p.mic === '1' ? '正常' : '未检测到', ok: p.mic === '1' },
    { k: '音频编解码', v: p.codec && p.codec !== '0x00' ? p.codec : '未检测到', ok: !!p.codec && p.codec !== '0x00' }
  ]
})
const allOk = computed(() => checks.value.every((c) => c.ok))

const heapText = computed(() => {
  const n = Number(pong.value.heap)
  return Number.isFinite(n) ? (n / 1024).toFixed(0) + ' KB' : '—'
})
const psramText = computed(() => {
  const n = Number(pong.value.psram)
  return Number.isFinite(n) ? (n / 1048576).toFixed(1) + ' MB' : '—'
})
const linkKindText = computed(() => {
  if (dev.value.kind === 'wifi') return 'WiFi 局域网'
  if (dev.value.kind === 'serial') return 'USB 串口'
  return '—'
})
const wifiText = computed(() => {
  const ws = dev.value.wifi_status || {}
  if (!ws.state) return '—'
  const map = { connected: '已连接', connecting: '连接中', failed: '连接失败', noconf: '未配网' }
  let s = map[ws.state] || ws.state
  if (ws.ssid) s += ' ' + ws.ssid
  if (ws.ip && ws.ip !== '0.0.0.0') s += ' · ' + ws.ip
  if (ws.rssi && ws.rssi !== '0' && ws.state === 'connected') s += ' · ' + ws.rssi + ' dBm'
  return s
})

async function refreshPorts() {
  const res = await run('ports', () => actions.refreshPorts(), '串口列表已刷新')
  if (res && res.ports && res.ports.length && !selectedPort.value) {
    selectedPort.value = res.ports[0].device
  }
}

async function connect() {
  const port = selectedPort.value || null
  await run('connect', () => actions.connect(port), '正在连接 ' + (port || '自动识别串口') + '…')
}

async function disconnect() {
  await run('disconnect', () => actions.disconnect(), '已断开连接')
}

async function ping() {
  await run('ping', () => actions.ping())
}

function goPage(p) {
  actions.page(p).then(() => toast('已切换到「' + PAGE_NAMES[p] + '」', 'ok')).catch((e) => toast(e.message, 'error'))
}

function sendKey(k, name) {
  actions.key(k).then(() => toast('已模拟按下 ' + name, 'ok')).catch((e) => toast(e.message, 'error'))
}

function shot() {
  state.busy.shot = true
  actions.shot().then(() => {
    setTimeout(() => { state.busy.shot = false }, 900)
  }).catch((e) => {
    state.busy.shot = false
    toast(e.message, 'error')
  })
}

function savePng() {
  const d = preview.value.data
  if (!d) return toast('还没有截图', 'error')
  const a = document.createElement('a')
  a.href = d
  a.download = 'box3_screen_' + Date.now() + '.png'
  document.body.appendChild(a)
  a.click()
  a.remove()
}

function toggleAutoPreview(e) {
  actions.saveSettings({ auto_preview: e.target.checked }).catch((err) => toast(err.message, 'error'))
}

// ---- desktop integration: autostart switch on the overview page ----
const appInfo = computed(() => state.appInfo || {})
const autostart = computed(() => appInfo.value.autostart || {})
const autostartOn = computed(() => !!autostart.value.enabled)
const autostartAvailable = computed(() => !!autostart.value.available)
const trayOn = computed(() => !!appInfo.value.tray)
const monitorOnly = computed(() => !!snap.value?.capabilities?.monitor_only)
const headless = computed(() => !!snap.value?.capabilities?.headless)
const needsLinger = computed(() => monitorOnly.value && headless.value && autostartOn.value && !autostart.value.linger)

async function refreshAppInfo() {
  try { state.appInfo = await actions.appInfo() } catch (e) { /* backend offline / old */ }
}

async function toggleAutostart(e) {
  const next = !!e.target.checked
  if (!autostartAvailable.value) {
    e.target.checked = autostartOn.value
    toast('当前平台不支持开机自启', 'error')
    return
  }
  try {
    await actions.setAutostart(next)
    await refreshAppInfo()
    toast(next ? (monitorOnly.value
      ? (headless.value ? '已开启开机自启（systemd 用户服务，无桌面也可运行）' : '已开启开机自启（登录 Ubuntu 后自动启动后台监控）')
      : '已开启开机自启（登录后静默驻留托盘）') : '已关闭开机自启', 'ok')
  } catch (err) {
    e.target.checked = autostartOn.value
    toast(err.message || '设置失败', 'error')
  }
}

onMounted(() => { refreshAppInfo() })
</script>

<template>
  <div class="stack">
    <div class="overview-grid">
      <!-- left column -->
      <div class="stack">
        <div class="card">
          <div class="card-head">
            <div>
              <div class="card-title">设备屏幕</div>
              <div class="card-sub">320 × 240 实时画面 · 与设备屏幕同步</div>
            </div>
            <div class="spacer"></div>
            <label class="switch" title="每 3 秒自动抓取一帧设备画面">
              <input type="checkbox" :checked="settings.auto_preview" @change="toggleAutoPreview" />
              <span class="track"></span>
              <span>自动刷新</span>
            </label>
            <button class="btn sm" :disabled="!connected || state.busy.shot" @click="shot">
              <span v-if="state.busy.shot" class="spinner"></span>
              立即截图
            </button>
            <button class="btn sm ghost" :disabled="!preview.data" @click="savePng">保存 PNG</button>
          </div>

          <div class="screen-frame">
            <img v-if="preview.data" :src="preview.data" alt="BOX3 设备屏幕" />
            <div v-else class="screen-placeholder">
              <svg width="42" height="42" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.3" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="4" width="18" height="13" rx="2.5"/><path d="M8 21h8M12 17v4"/></svg>
              <span>{{ connected ? '正在抓取设备画面，请稍候…' : '设备尚未连接，连接后自动显示屏幕画面' }}</span>
            </div>
          </div>
          <div class="screen-meta">
            <span>画面更新：{{ preview.ts ? fmtTime(preview.ts) : '—' }}</span>
            <span>分辨率：{{ preview.w || 320 }} × {{ preview.h || 240 }}</span>
          </div>

          <div class="quick-pages mt-16">
            <button
              v-for="i in pageOrder"
              :key="i"
              :class="[PAGE_ACCENTS[i], { on: pageIdx === i }]"
              @click="goPage(i)"
            >
              <span class="pg-dot"></span>
              <span>{{ PAGE_NAMES[i] }}</span>
              <small>PAGE {{ i }}</small>
            </button>
          </div>

          <div class="row mt-12">
            <span class="text-faint" style="font-size:12px">模拟按键</span>
            <button class="btn sm ghost" title="K2 上一屏" @click="sendKey('k2', 'K2')"><span class="keycap">K2</span> 上一屏</button>
            <button class="btn sm ghost" title="K1 腾讯语音助手" @click="sendKey('k1', 'K1')"><span class="keycap">K1</span> 腾讯语音助手</button>
            <button class="btn sm ghost" title="K0 下一屏" @click="sendKey('k0', 'K0')"><span class="keycap">K0</span> 下一屏</button>
            <span class="text-faint" style="font-size:11.5px">远程触发设备端按键逻辑</span>
          </div>
        </div>

        <div class="card">
          <div class="card-head">
            <div class="card-title">连接与设备信息</div>
            <div class="spacer"></div>
            <span class="chip" :class="connected ? 'green' : 'amber'">
              <span class="dot" style="width:6px;height:6px;border-radius:50%;background:currentColor"></span>
              {{ connected ? '已连接' : '未连接' }}
            </span>
            <button class="btn sm ghost" :disabled="state.busy.ping" @click="ping">刷新信息</button>
          </div>

          <div class="row mb-12">
            <select v-model="selectedPort" class="select" style="flex: 1; min-width: 180px">
              <option value="">自动识别 BOX3 串口</option>
              <option v-for="p in ports" :key="p.device" :value="p.device">
                {{ p.device }} · {{ p.description }}{{ p.is_box3 ? '（BOX3）' : '' }}
              </option>
            </select>
            <button class="btn sm ghost" :disabled="state.busy.ports" @click="refreshPorts">刷新列表</button>
            <button v-if="!connected" class="btn primary sm" :disabled="state.busy.connect" @click="connect">
              <span v-if="state.busy.connect" class="spinner"></span>连接
            </button>
            <button v-else class="btn danger sm" :disabled="state.busy.disconnect" @click="disconnect">断开</button>
          </div>

          <div class="info-list">
            <div class="info-row">
              <span class="k">连接链路</span>
              <span class="v">{{ linkKindText }}
                <span v-if="pong.tr" class="chip ml-8" :class="pong.tr === 'tcp' ? 'green' : 'violet'" style="padding: 1px 7px; font-size: 11px">{{ pong.tr === 'tcp' ? 'WiFi / TCP' : 'USB 串口' }}</span>
              </span>
            </div>
            <div class="info-row"><span class="k">设备地址</span><span class="v mono">{{ dev.port || '—' }}</span></div>
            <div class="info-row"><span class="k">设备 WiFi</span><span class="v">{{ wifiText }}</span></div>
            <div class="info-row">
              <span class="k">设备当前页面</span>
              <span class="v">{{ pageIdx >= 0 ? PAGE_NAMES[pageIdx] : '—' }}</span>
            </div>
            <div class="info-row"><span class="k">设备固件版本</span><span class="v mono">{{ pong.fw ? 'v' + pong.fw : '—' }}</span></div>
            <div class="info-row">
              <span class="k">固件编译时间</span>
              <span class="v mono">{{ ver.date ? (ver.date.replace(/_/g, '-') + ' ' + (ver.time || '')) : '—' }}</span>
            </div>
            <div class="info-row"><span class="k">ESP-IDF</span><span class="v mono">{{ ver.idf || '—' }}</span></div>
            <div class="info-row"><span class="k">工程名称</span><span class="v mono">{{ ver.project || '—' }}</span></div>
            <div class="info-row"><span class="k">已发送监控帧</span><span class="v">{{ dev.sent || 0 }} 帧</span></div>
            <div class="info-row">
              <span class="k">最近遥测</span>
              <span class="v">{{ snap.telemetry_ts ? fmtTime(snap.telemetry_ts) : '—' }}</span>
            </div>
            <div class="info-row"><span class="k">连接建立时间</span><span class="v">{{ dev.connected_since ? fmtDateTime(dev.connected_since) : '—' }}</span></div>
          </div>
        </div>
      </div>

      <!-- right column -->
      <div class="stack">
        <div class="card">
          <div class="card-head">
            <div>
              <div class="card-title">开机自启</div>
              <div class="card-sub">{{ monitorOnly ? (headless ? 'systemd 用户服务开机自启（无桌面服务器同样可用）' : '登录 Ubuntu 桌面后自动启动后台监控服务') : '登录 Windows 后静默驻留系统托盘，不弹窗' }}</div>
            </div>
            <div class="spacer"></div>
            <span class="chip" :class="autostartOn ? (needsLinger ? 'amber' : 'green') : (autostartAvailable ? '' : 'amber')">
              {{ !autostartAvailable ? '当前平台不支持' : (autostartOn ? (needsLinger ? '自启已开启 · 需 linger' : '自启已开启') : '自启已关闭') }}
            </span>
          </div>

          <div class="autostart-row">
            <div class="autostart-text">
              <div class="autostart-title">开机自动启动</div>
              <div v-if="monitorOnly && headless" class="autostart-sub">
                写入 systemd 用户服务（<code>~/.config/systemd/user/box3-console.service</code>），
                无桌面服务器可通过浏览器 / SSH 隧道访问 <code>http://127.0.0.1:8765</code>；
                开机未登录也自启需执行一次 <code>sudo loginctl enable-linger $USER</code>。
              </div>
              <div v-else-if="monitorOnly" class="autostart-sub">
                写入当前用户的 XDG 启动项（<code>~/.config/autostart/box3-console.desktop</code>），
                登录 Ubuntu 桌面后以 <code>--no-browser --silent</code> 在后台启动监控服务；
                控制台通过浏览器访问 <code>http://127.0.0.1:8765</code>，关闭即删除该启动项。
              </div>
              <div v-else class="autostart-sub">
                写入当前用户的启动项（<code>HKCU\Software\Microsoft\Windows\CurrentVersion\Run</code>），
                登录后以 <code>--tray --no-browser --silent</code> 在右下角托盘静默常驻、不弹出窗口，点托盘图标即可唤出控制台；
                关闭即删除该启动项。无需管理员权限。
              </div>
            </div>
            <label class="switch" :class="{ disabled: !autostartAvailable }"
                   :title="autostartAvailable ? '开机自动启动（点击切换）' : '当前平台不支持'">
              <input type="checkbox" :checked="autostartOn" :disabled="!autostartAvailable" @change="toggleAutostart" />
              <span class="track"></span>
              <span>{{ autostartOn ? '已开启' : '已关闭' }}</span>
            </label>
          </div>

          <div class="info-list mt-12">
            <div class="info-row">
              <span class="k">系统托盘</span>
              <span class="v">{{ monitorOnly ? 'Linux 监控模式不启用（浏览器访问控制台）' : (trayOn ? '已运行（右下角六边形小图标）' : '未启用') }}</span>
            </div>
            <div class="info-row">
              <span class="k">启动命令</span>
              <span class="v mono" style="word-break: break-all">{{ autostart.command || autostart.expected || '—' }}</span>
            </div>
          </div>
        </div>

        <div class="card">
          <div class="card-head">
            <div class="card-title">硬件自检</div>
            <div class="spacer"></div>
            <span v-if="pong.board !== undefined" class="chip" :class="allOk ? 'green' : 'amber'">{{ allOk ? '全部正常' : '部分异常' }}</span>
            <span v-else class="chip">等待设备响应</span>
          </div>

          <div v-if="pong.board !== undefined" class="check-grid">
            <div v-for="c in checks" :key="c.k" class="check-item" :class="c.ok ? 'ok' : 'bad'">
              <div class="ico">
                <svg v-if="c.ok" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M5 12.5l4.5 4.5L19 7.5" /></svg>
                <svg v-else width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 8v5M12 16.5h.01" /><circle cx="12" cy="12" r="9" /></svg>
              </div>
              <div>
                <div class="k">{{ c.k }}</div>
                <div class="v">{{ c.v }}</div>
              </div>
            </div>
          </div>
          <div v-else class="text-faint" style="font-size: 12.5px; padding: 8px 0">设备连接后自动读取板载硬件状态。</div>

          <div class="grid cols-2 mt-12">
            <div class="wb-stat cyan">
              <div class="k">内部可用堆内存</div>
              <div class="v" style="font-size: 19px">{{ heapText }}</div>
            </div>
            <div class="wb-stat violet">
              <div class="k">PSRAM 可用</div>
              <div class="v" style="font-size: 19px">{{ psramText }}</div>
            </div>
          </div>
        </div>

        <div class="card">
          <div class="card-head">
            <div class="card-title">为什么设备显示“等待电脑连接”？</div>
          </div>
          <div class="hint">
            <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="9"/><path d="M12 8v.01M11 12h1v4h1"/></svg>
            <div>
              设备只在<strong>持续收到电脑端监控数据</strong>时才算“已连接”。保持本控制台窗口运行，后台会按当前连接方式（自动优先 WiFi，其次 USB 串口）每 {{ settings.interval || 0.5 }} 秒推送一次数据，设备会立刻进入监控页；<br />
              如果关闭“推送监控数据”或退出控制台，设备约 3.5 秒后会回到等待页。当前推送状态：
              <b :style="{ color: settings.stream ? 'var(--green)' : 'var(--amber)' }">{{ settings.stream ? '已开启' : '已暂停' }}</b>。
            </div>
          </div>
          <div class="hint mt-12">
            <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M4 6h16M4 16h10M5.5 11.5a7 7 0 0 1 9 0"/><circle cx="10" cy="19" r="0.9" fill="currentColor"/></svg>
            <div>
              当前设备地址为 <b>{{ dev.port || '—' }}</b>。若一直停在等待页：先到「<b>无线网络</b>」页确认设备已连上 WiFi（或直接用蓝牙配网），再检查连接方式与底部运行日志；USB 仍可用于烧录固件。
            </div>
          </div>
        </div>

        <div class="card">
          <div class="card-head"><div class="card-title">设备按键与触摸</div></div>
          <div class="info-list">
            <div class="info-row"><span class="k"><span class="keycap">K2</span> 上一屏</span><span class="v">上一页（AW9523B P0_1）</span></div>
            <div class="info-row"><span class="k"><span class="keycap">K1</span> 腾讯语音助手</span><span class="v">任意页面按 K1 → 切到腾讯语音助手并开始 / 结束说话；在豆包语音助手页按 K1 则录音给豆包语音助手（P0_0）</span></div>
            <div class="info-row"><span class="k"><span class="keycap">K0</span> 下一屏</span><span class="v">下一页（GPIO0）</span></div>
            <div class="info-row"><span class="k"><span class="keycap">RES</span> 硬件复位</span><span class="v">直连芯片复位脚，软件不可拦截（保持预留）</span></div>
            <div class="info-row"><span class="k">触摸屏</span><span class="v">顶部 7 段页签点击切页；左右滑动切换；腾讯 / 豆包语音助手页点击说话</span></div>
          </div>
        </div>
      </div>
    </div>
  </div>
</template>
