<script setup>
import { computed, nextTick, ref, watch } from 'vue'
import { state, actions, run, toast } from '../store'
import { fmtBytes, fmtDateTime } from '../format'

const snap = computed(() => state.snapshot)
const dev = computed(() => snap.value?.device || {})
const pong = computed(() => dev.value.pong || {})
const ver = computed(() => dev.value.ver || {})
const fw = computed(() => snap.value?.firmware || {})
const flash = computed(() => snap.value?.flash || {})
const busy = computed(() => !!flash.value.busy)

const devVer = computed(() => pong.value.fw || '')
const localVer = computed(() => fw.value.local_version || '')

function cmpVer(a, b) {
  const pa = String(a || '').split('.').map((x) => parseInt(x, 10) || 0)
  const pb = String(b || '').split('.').map((x) => parseInt(x, 10) || 0)
  for (let i = 0; i < Math.max(pa.length, pb.length); i++) {
    const d = (pa[i] || 0) - (pb[i] || 0)
    if (d !== 0) return d > 0 ? 1 : -1
  }
  return 0
}

const verCompare = computed(() => {
  if (!devVer.value || !localVer.value) return { cls: '', text: '待连接设备后比对', tone: 'amber' }
  const c = cmpVer(devVer.value, localVer.value)
  if (c === 0) return { cls: 'green', text: '版本一致', tone: 'ok' }
  if (c < 0) return { cls: 'amber', text: '设备固件较旧，可烧录更新', tone: 'warn' }
  return { cls: 'violet', text: '设备固件比本地源码更新', tone: 'info' }
})

const flashState = computed(() => {
  if (flash.value.busy) return { cls: '', text: flash.value.status || '烧录中…' }
  if (flash.value.last_ok === true) return { cls: 'done', text: '上次任务成功：' + (flash.value.status || '已完成') }
  if (flash.value.last_ok === false) return { cls: 'failed', text: '上次任务失败：' + (flash.value.status || '错误') }
  return null
})

const logBox = ref(null)
const logLen = computed(() => (flash.value.log || []).length)
watch([logLen, busy], async () => {
  await nextTick()
  if (logBox.value) logBox.value.scrollTop = logBox.value.scrollHeight
})

function lineClass(line) {
  const l = line.toLowerCase()
  if (l.includes('error') && !l.includes('0 error')) return 'ln-err'
  if (l.includes('fatal') || l.includes('失败')) return 'ln-err'
  if (l.includes('project build complete') || l.includes('hash of data verified') || l.includes('successfully')) return 'ln-ok'
  if (line.trim().startsWith('--') || line.trim().startsWith('Executing')) return 'ln-dim'
  return ''
}

function targetPort() {
  // 烧录只能走 USB 串口；WiFi 连接时 device.port 是 "ip:8266"，不能当串口传递
  if (dev.value.kind === 'serial' && dev.value.port) return dev.value.port
  return dev.value.serial_port || dev.value.want_port || null
}

async function startFlash(mode, label) {
  if (busy.value) return toast('已有烧录任务在运行', 'error')
  if (mode !== 'build') {
    const p = targetPort()
    if (!p) return toast('未找到可用串口，请先在设备概览页连接或选择串口', 'error')
    const ok = window.confirm(
      '确定执行「' + label + '」吗？\n\n串口：' + p +
      '\n烧录期间串口会自动断开，设备会重启，完成后控制台会自动重连并刷新版本信息。'
    )
    if (!ok) return
  } else {
    const ok = window.confirm('确定执行「仅编译固件」吗？首次编译可能需要 1~2 分钟。')
    if (!ok) return
  }
  await run('flash', () => actions.flash({ mode, port: targetPort() }), '已开始：' + label)
  state.logsExpanded = true
}

const fileInput = ref(null)
const pickedFile = ref(null)
const offset = ref('0x0')

function onPick(e) {
  const f = e.target.files && e.target.files[0]
  pickedFile.value = f || null
}

async function uploadAndFlash() {
  if (busy.value) return toast('已有烧录任务在运行', 'error')
  if (!pickedFile.value) return toast('请先选择一个 .bin 固件文件', 'error')
  const p = targetPort()
  if (!p) return toast('未找到可用串口，请先连接设备', 'error')
  const ok = window.confirm(
    '确定烧录自定义固件吗？\n\n文件：' + pickedFile.value.name + '（' + fmtBytes(pickedFile.value.size) + '）' +
    '\n串口：' + p + '\n写入地址：' + offset.value +
    '\n\n选择 0x0 需为合并固件（含 bootloader+分区表+应用）；仅应用固件请选 0x10000。'
  )
  if (!ok) return
  await run('flash', async () => {
    const up = await actions.upload(pickedFile.value)
    return actions.flash({ mode: 'bin', port: p, bin_path: up.path, offset: offset.value })
  }, '已开始上传并烧录自定义固件')
  state.logsExpanded = true
}

function clearLog() {
  actions.clearFlashLog().catch((e) => toast(e.message, 'error'))
}

function openFirmware() {
  actions.openFolder('firmware').then(() => toast('已打开固件目录', 'ok')).catch((e) => toast(e.message, 'error'))
}
</script>

<template>
  <div class="stack">
    <!-- versions -->
    <div class="card">
      <div class="card-head">
        <div class="card-title">版本信息</div>
        <div class="spacer"></div>
        <span class="chip" :class="verCompare.cls">{{ verCompare.text }}</span>
      </div>
      <div class="ver-grid">
        <div class="ver-card">
          <div class="k">设备当前固件</div>
          <div class="v">{{ devVer ? 'v' + devVer : '—' }}</div>
          <div class="meta">
            <div><span>编译时间：</span>{{ ver.date ? (ver.date.replace(/_/g, '-') + ' ' + (ver.time || '')) : '—' }}</div>
            <div><span>ESP-IDF：</span>{{ ver.idf || '—' }}</div>
            <div><span>工程名称：</span>{{ ver.project || '—' }}</div>
            <div><span>连接方式：</span>{{ dev.kind === 'wifi' ? ('WiFi ' + dev.port) : (dev.kind === 'serial' ? ('USB 串口 ' + dev.port) : '未连接') }}</div>
            <div><span>烧录串口：</span>{{ targetPort() || '未检测到 USB 串口' }}</div>
          </div>
        </div>
        <div class="ver-mid">
          <span class="chip" :class="verCompare.cls">{{ verCompare.cls === 'green' ? '=' : (verCompare.cls === 'amber' ? '↑' : '·') }}</span>
          <span class="text-faint" style="font-size: 11.5px">固件版本比对</span>
        </div>
        <div class="ver-card">
          <div class="k">本地源码版本（firmware/CMakeLists.txt）</div>
          <div class="v">{{ localVer ? 'v' + localVer : '—' }}</div>
          <div class="meta">
            <div><span>编译产物：</span>{{ fw.bin_exists ? fmtBytes(fw.bin_size) : '尚未编译' }}</div>
            <div><span>产物时间：</span>{{ fw.bin_mtime ? fmtDateTime(fw.bin_mtime) : '—' }}</div>
            <div><span>工具链状态：</span>
              <b :style="{ color: fw.idf_found ? 'var(--green)' : 'var(--amber)' }">{{ fw.idf_found ? '已检测到 ESP-IDF' : '未检测到 ESP-IDF' }}</b>
            </div>
            <div><span>构建目录：</span><span class="mono" style="font-size: 11px">{{ fw.fw_dir }}</span></div>
          </div>
        </div>
      </div>
    </div>

    <!-- flash actions -->
    <div class="card">
      <div class="card-head">
        <div class="card-title">固件烧录</div>
        <div class="spacer"></div>
        <button class="btn sm ghost" @click="openFirmware">打开固件目录</button>
      </div>

      <div class="flash-actions">
        <button class="flash-action primary" :disabled="busy" @click="startFlash('build_flash', '编译并烧录')">
          <span class="fa-t">
            <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M13 2 4 14h7l-1 8 9-12h-7l1-8Z"/></svg>
            编译并烧录
          </span>
          <span class="fa-d">idf.py build flash · 用当前源码重新编译并写入设备</span>
        </button>
        <button class="flash-action" :disabled="busy" @click="startFlash('flash', '仅烧录现有构建')">
          <span class="fa-t">
            <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 3v12M7 10l5 5 5-5M4 21h16"/></svg>
            仅烧录现有构建
          </span>
          <span class="fa-d">idf.py flash · 直接写入 build/ 里已有的固件</span>
        </button>
        <button class="flash-action" :disabled="busy" @click="startFlash('build', '仅编译固件')">
          <span class="fa-t">
            <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M14 4l6 6-9.5 9.5H4V13L14 4Z"/><path d="M12 6l6 6"/></svg>
            仅编译固件
          </span>
          <span class="fa-d">idf.py build · 只生成 build/ 产物，不占用串口</span>
        </button>
      </div>

      <div class="upload-zone mt-16">
        <span class="nowrap">自定义固件：</span>
        <input ref="fileInput" type="file" accept=".bin" @change="onPick" />
        <span v-if="pickedFile" class="chip cyan">{{ pickedFile.name }} · {{ fmtBytes(pickedFile.size) }}</span>
        <span class="nowrap text-faint">写入地址</span>
        <select v-model="offset" class="select" style="width: 210px">
          <option value="0x0">0x0 · 合并固件（含 bootloader）</option>
          <option value="0x10000">0x10000 · 仅应用固件</option>
        </select>
        <button class="btn sm" :disabled="busy || !pickedFile" @click="uploadAndFlash">上传并烧录</button>
      </div>

      <div v-if="!fw.idf_found" class="hint warn mt-12">
        <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 9v4M12 17h.01"/><path d="M10.3 3.9 1.8 18a2 2 0 0 0 1.7 3h17a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0Z"/></svg>
        <div>未检测到 ESP-IDF 环境。编译/烧录需要本机安装 ESP-IDF，并可通过环境变量 <b>BOX3_IDF_PROFILE</b> 指向其 PowerShell 配置文件（默认自动搜索 <span class="mono">C:/Espressif/tools/Microsoft.v*.PowerShell_profile.ps1</span>）；自定义 bin 烧录可改用 <span class="mono">python -m esptool</span> 手动执行。</div>
      </div>

      <div v-if="flashState" class="flash-banner mt-12" :class="flashState.cls">
        <span v-if="busy" class="spinner"></span>
        <svg v-else-if="flashState.cls === 'done'" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.3" stroke-linecap="round" stroke-linejoin="round"><path d="M5 12.5l4.5 4.5L19 7.5" /></svg>
        <svg v-else width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.3" stroke-linecap="round" stroke-linejoin="round"><path d="M6 6l12 12M18 6 6 18" /></svg>
        <span>{{ flashState.text }}</span>
        <div class="spacer" style="flex:1"></div>
        <span v-if="flash.finished" class="text-faint" style="font-size: 11.5px">结束于 {{ fmtDateTime(flash.finished) }}</span>
      </div>

      <div class="row mt-16" style="margin-bottom: 8px">
        <span class="text-faint" style="font-size: 12px">烧录 / 编译日志</span>
        <div class="spacer"></div>
        <button class="btn sm ghost" :disabled="!logLen" @click="clearLog">清空日志</button>
      </div>
      <div ref="logBox" class="terminal">
        <div v-if="!logLen" class="terminal-empty">暂无输出。点击上方按钮开始编译或烧录，日志会实时滚动显示在这里。</div>
        <div v-for="(l, i) in flash.log" :key="i" :class="lineClass(l)">{{ l }}</div>
      </div>
      <div class="hint mt-12">
        <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="9"/><path d="M12 8v.01M11 12h1v4h1"/></svg>
        <div>烧录前控制台会自动关闭串口并停止监控推送；烧录完成后等待约 2.5 秒设备重启，再自动重新连接并读取新的固件版本。请勿在烧录过程中拔线。</div>
      </div>
    </div>
  </div>
</template>
