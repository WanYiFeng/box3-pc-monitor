<script setup>
import { computed, ref, watch } from 'vue'
import { state, actions, toast } from '../store'

const upd = computed(() => state.snapshot?.update || null)
const flash = computed(() => state.snapshot?.flash || {})
const repoInput = ref('')
const autoCheck = ref(true)
const apiInput = ref('')
const showAdvanced = ref(false)
const applying = ref(false)
const applyHint = ref('')
const busy = ref('')

watch(() => upd.value?.config, (c) => {
  if (!c) return
  repoInput.value = c.repo || ''
  autoCheck.value = c.auto_check !== false
  apiInput.value = c.api_base || ''
}, { immediate: true, deep: true })

const configured = computed(() => !!upd.value?.configured)
const checking = computed(() => upd.value?.status === 'checking')
const pcAvail = computed(() => !!upd.value?.pc_available)
const fwAvail = computed(() => !!upd.value?.fw_available)
const exeReady = computed(() => !!upd.value?.exe_downloaded)
const fwTarget = computed(() => upd.value?.latest_fw || '')
const deviceFw = computed(() => upd.value?.device_fw || '')
const localFw = computed(() => upd.value?.local_fw || '')
const exePct = computed(() => Math.round((upd.value?.exe_progress || 0) * 100))
const fwPct = computed(() => Math.round((upd.value?.fw_progress || 0) * 100))
const statusText = computed(() => {
  const u = upd.value
  if (!u) return ''
  if (u.status === 'checking') return '正在检查更新…'
  if (u.error) return u.error
  if (pcAvail.value) return `发现新版本 v${u.latest_version}（当前 v${u.current_version}）`
  if (fwAvail.value) return `控制台已是最新，设备固件可升级到 v${u.latest_fw}`
  if (u.latest_version) return `已是最新版本 v${u.current_version}`
  return '尚未检查'
})
const statusCls = computed(() => {
  const u = upd.value
  if (!u || u.error) return 'red'
  if (pcAvail.value || fwAvail.value) return 'amber'
  return 'green'
})
const flashBusy = computed(() => !!flash.value?.busy)
const flashStatus = computed(() => flash.value?.status || '')

async function saveConfig(check) {
  busy.value = 'save'
  try {
    const patch = { repo: repoInput.value, auto_check: autoCheck.value }
    if (showAdvanced.value && apiInput.value.trim()) patch.api_base = apiInput.value.trim()
    if (check) patch.check = true
    await actions.updateConfig(patch)
    toast(check ? '已保存并开始检查更新' : '更新设置已保存', 'ok')
  } catch (e) {
    toast(e.message || '保存失败', 'error')
  } finally {
    busy.value = ''
  }
}

async function checkNow() {
  busy.value = 'check'
  try {
    if (!configured.value) {
      await saveConfig(true)
    } else {
      await actions.updateCheck()
      toast('正在检查更新…', 'info')
    }
  } catch (e) {
    toast(e.message || '检查失败', 'error')
  } finally {
    busy.value = ''
  }
}

async function downloadExe() {
  busy.value = 'download'
  try {
    await actions.updateDownload()
    toast('开始下载控制台更新包…', 'info')
  } catch (e) {
    toast(e.message || '下载失败', 'error')
  } finally {
    busy.value = ''
  }
}

async function applyExe() {
  if (!window.confirm('确定更新控制台？程序会自动关闭、替换并重启，约需 10 秒。')) return
  const target = upd.value?.latest_version || ''
  applying.value = true
  applyHint.value = '正在关闭控制台并替换文件…'
  try {
    await actions.updateApply()
  } catch (e) {
    applying.value = false
    toast(e.message || '应用更新失败', 'error')
    return
  }
  // backend exits after ~1s; poll until the new instance answers
  const t0 = Date.now()
  applyHint.value = '等待新版控制台启动…'
  const timer = setInterval(async () => {
    if (Date.now() - t0 > 120000) {
      clearInterval(timer)
      applying.value = false
      toast('等待控制台重启超时，请手动启动 BOX3Console.exe', 'error')
      return
    }
    try {
      const info = await actions.appInfo()
      if (info && info.ok) {
        if (!target || info.version === target || Date.now() - t0 > 8000) {
          clearInterval(timer)
          applyHint.value = `已更新到 v${info.version}，正在刷新页面…`
          setTimeout(() => location.reload(), 600)
        }
      }
    } catch (e) { /* still restarting */ }
  }, 1200)
}

async function flashFirmware(force) {
  if (!window.confirm(`确定把设备固件升级到 v${fwTarget.value}？请先用 USB 连接设备，烧录期间不要断电。`)) return
  busy.value = 'flash'
  try {
    const r = await actions.updateFlashFirmware(force)
    toast(`已开始烧录固件 v${r.fw_version || fwTarget.value}，可在「固件与烧录」查看进度`, 'ok')
    state.tab = 'firmware'
  } catch (e) {
    toast(e.message || '烧录失败', 'error')
  } finally {
    busy.value = ''
  }
}
</script>

<template>
  <div class="stack" v-if="upd">
    <div v-if="applying" class="update-overlay">
      <div class="update-overlay-card">
        <span class="spinner"></span>
        <div class="update-overlay-title">正在更新控制台到 v{{ upd.latest_version }}</div>
        <div class="update-overlay-sub">{{ applyHint }}</div>
      </div>
    </div>

    <!-- 控制台更新 -->
    <div class="card">
      <div class="card-head">
        <div>
          <div class="card-title">版本更新</div>
          <div class="card-sub">从 GitHub Releases 自动检查并更新控制台，随后可一键升级设备固件</div>
        </div>
        <div class="spacer" />
        <span class="chip" :class="statusCls">{{ statusText }}</span>
      </div>

      <div class="grid cols-2" style="margin-top: 14px">
        <div class="update-info-box">
          <div class="update-row">
            <span class="update-k">当前控制台</span>
            <span class="update-v">v{{ upd.current_version }}</span>
          </div>
          <div class="update-row">
            <span class="update-k">最新 Release</span>
            <span class="update-v">{{ upd.latest_version ? ('v' + upd.latest_version) : '—' }}</span>
          </div>
          <div class="update-row">
            <span class="update-k">发布仓库</span>
            <span class="update-v mono">{{ upd.config?.repo || '未配置' }}</span>
          </div>
          <div class="update-row">
            <span class="update-k">上次检查</span>
            <span class="update-v">{{ upd.last_check ? new Date(upd.last_check * 1000).toLocaleString('zh-CN') : '—' }}</span>
          </div>
        </div>

        <div class="update-actions">
          <div class="btn-row">
            <button class="btn sm" :disabled="checking || !!busy" @click="checkNow">
              <span v-if="checking" class="spinner sm"></span>
              {{ checking ? '检查中…' : '检查更新' }}
            </button>
            <button v-if="pcAvail && !exeReady" class="btn sm primary" :disabled="upd.downloading || !!busy || !upd.frozen" @click="downloadExe">
              {{ upd.downloading ? `下载中 ${exePct}%` : `下载新版本 v${upd.latest_version}` }}
            </button>
            <button v-if="exeReady" class="btn sm primary" :disabled="!!busy || applying || !upd.frozen" @click="applyExe">
              立即更新并重启
            </button>
            <a v-if="upd.html_url" class="btn sm ghost" :href="upd.html_url" target="_blank" rel="noreferrer">查看 Release 页面</a>
          </div>
          <div v-if="upd.downloading" class="bar"><i :style="{ width: exePct + '%' }"></i></div>
          <div v-if="exeReady" class="hint" style="margin-top: 10px">
            更新包已下载并校验：{{ (upd.exe_size / 1048576).toFixed(1) }} MB，点击「立即更新并重启」完成替换。
          </div>
          <div v-if="upd.exe_error" class="hint error" style="margin-top: 10px">{{ upd.exe_error }}</div>
          <div v-if="upd.apply_error" class="hint error" style="margin-top: 10px">{{ upd.apply_error }}</div>
          <div v-if="!upd.frozen" class="hint warn" style="margin-top: 10px">
            当前为源码方式运行，自动替换 EXE 仅在打包后的单文件 EXE 中可用（可 git pull 或重新打包）。
          </div>
        </div>
      </div>

      <div v-if="upd.notes" class="update-notes">
        <div class="update-notes-title">更新说明</div>
        <pre>{{ upd.notes }}</pre>
      </div>
    </div>

    <!-- 设备固件升级（先 PC 后设备） -->
    <div class="card">
      <div class="card-head">
        <div>
          <div class="card-title">设备固件升级</div>
          <div class="card-sub">PC 控制台更新完成后，如 Release 附带新固件则在这里一键刷写 BOX3</div>
        </div>
        <div class="spacer" />
        <span class="chip" :class="fwAvail ? 'amber' : (fwTarget ? 'green' : '')">
          {{ fwAvail ? ('可升级到 v' + fwTarget) : (fwTarget ? '设备固件已是最新' : '暂无固件信息') }}
        </span>
      </div>

      <div class="grid cols-3" style="margin-top: 14px">
        <div class="update-info-box">
          <div class="update-row">
            <span class="update-k">设备当前固件</span>
            <span class="update-v">{{ deviceFw ? ('v' + deviceFw) : '未连接' }}</span>
          </div>
          <div class="update-row">
            <span class="update-k">本地源码固件</span>
            <span class="update-v">{{ localFw ? ('v' + localFw) : '—' }}</span>
          </div>
          <div class="update-row">
            <span class="update-k">Release 固件</span>
            <span class="update-v">{{ fwTarget ? ('v' + fwTarget) : '—' }}</span>
          </div>
          <div class="update-row">
            <span class="update-k">烧录状态</span>
            <span class="update-v">{{ flashBusy ? (flashStatus || '烧录中…') : '空闲' }}</span>
          </div>
        </div>

        <div class="update-actions" style="grid-column: span 2">
          <div class="btn-row">
            <button v-if="fwAvail || fwTarget" class="btn sm green"
                    :disabled="flashBusy || busy || upd.fw_downloading || !upd.fw_asset"
                    @click="flashFirmware(!fwAvail)">
              <span v-if="upd.fw_downloading" class="spinner sm"></span>
              {{ upd.fw_downloading ? `下载固件 ${fwPct}%` : (fwAvail ? `下载并烧录固件 v${fwTarget}` : `重新烧录 v${fwTarget}`) }}
            </button>
            <button v-if="upd.fw_downloaded && !flashBusy" class="btn sm ghost" :disabled="!!busy" @click="flashFirmware(true)">
              再次烧录已下载固件
            </button>
          </div>
          <div v-if="upd.fw_downloading" class="bar"><i :style="{ width: fwPct + '%' }"></i></div>
          <div v-if="upd.fw_error" class="hint error" style="margin-top: 10px">{{ upd.fw_error }}</div>
          <div v-if="!fwAvail && !fwTarget" class="hint block" style="margin-top: 10px">
            Release 中未找到固件资产（<code>box3_pc_monitor.bin</code> / <code>update.json</code>）。
          </div>
          <div v-if="fwAvail" class="hint block" style="margin-top: 10px">
            烧录必须通过 <b>USB 串口</b> 连接设备（WiFi 连接仅用于日常传输）；烧录期间不要断电，完成后设备会自动重启并重连。
          </div>
        </div>
      </div>
    </div>

    <!-- 仓库配置 -->
    <div class="card">
      <div class="card-head">
        <div>
          <div class="card-title">更新源设置</div>
          <div class="card-sub">填写你的 GitHub 仓库（owner/repo），使用该仓库的 Releases 作为更新源</div>
        </div>
        <div class="spacer" />
        <button class="btn sm ghost" @click="showAdvanced = !showAdvanced">{{ showAdvanced ? '收起高级' : '高级' }}</button>
      </div>
      <div class="update-config-row">
        <input class="input" v-model="repoInput" placeholder="例如 yourname/box3-pc-monitor" spellcheck="false" />
        <button class="btn sm" :disabled="!!busy" @click="saveConfig(false)">保存</button>
        <button class="btn sm primary" :disabled="!!busy || checking" @click="saveConfig(true)">保存并检查</button>
      </div>
      <div v-if="showAdvanced" class="update-config-row" style="margin-top: 10px">
        <input class="input" v-model="apiInput" placeholder="GitHub API 地址（默认 https://api.github.com）" spellcheck="false" />
      </div>
      <label class="switch" style="margin-top: 12px">
        <input type="checkbox" v-model="autoCheck" @change="saveConfig(false)" />
        <span class="track"></span><span>启动后自动检查更新（每 6 小时一次）</span>
      </label>
      <div class="hint block" style="margin-top: 12px">
        发布流程：推送版本标签（<code>git tag v1.6.0</code> 然后 <code>git push origin v1.6.0</code>）后，GitHub Actions 会自动构建 <code>BOX3Console.exe</code>、<code>box3_pc_monitor.bin</code> 与 <code>update.json</code> 并创建 Release。自动更新总是 <b>先更新 PC 控制台</b>，重启后再提示升级设备固件。
      </div>
    </div>
  </div>
  <div v-else class="empty-state">更新模块不可用（请使用完整版后端）</div>
</template>
