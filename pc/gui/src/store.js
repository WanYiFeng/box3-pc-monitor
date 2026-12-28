import { reactive } from 'vue'

export const state = reactive({
  snapshot: null,
  loading: true,
  offline: false,
  tab: 'overview',
  toast: null,
  logsExpanded: false,
  busy: {},
  uploadInfo: null,
  flashPort: null,
  appInfo: null
})

let toastTimer = null

export function toast(text, kind = 'info') {
  state.toast = { text, kind, id: Date.now() }
  clearTimeout(toastTimer)
  toastTimer = setTimeout(() => { state.toast = null }, 3200)
}

async function request(path, body, method) {
  const opt = { method: method || (body !== undefined ? 'POST' : 'GET') }
  if (body !== undefined) {
    opt.headers = { 'Content-Type': 'application/json' }
    opt.body = JSON.stringify(body)
  }
  const r = await fetch(path, opt)
  const data = await r.json().catch(() => ({ ok: false, error: '响应解析失败' }))
  if (!r.ok || data.ok === false) {
    throw new Error(data.error || ('HTTP ' + r.status))
  }
  return data
}

export async function poll() {
  try {
    const r = await fetch('/api/state', { cache: 'no-store' })
    const j = await r.json()
    if (j && j.ok) {
      state.snapshot = j
      state.offline = false
    }
  } catch (e) {
    state.offline = true
  }
  state.loading = false
}

let pollTimer = null
export function startPolling() {
  if (pollTimer) return
  poll()
  pollTimer = setInterval(poll, 500)
}

export function stopPolling() {
  if (pollTimer) {
    clearInterval(pollTimer)
    pollTimer = null
  }
}

export async function run(key, fn, okMsg) {
  state.busy[key] = true
  try {
    const res = await fn()
    if (okMsg) toast(okMsg, 'ok')
    return res
  } catch (e) {
    toast(e.message || '操作失败', 'error')
    return null
  } finally {
    state.busy[key] = false
  }
}

export const actions = {
  connect(port) { return request('/api/connect', { port: port || null }) },
  disconnect() { return request('/api/disconnect', {}) },
  setMode(mode, host) { return request('/api/mode', { mode, host: host || null }) },
  discover(timeout) { return request('/api/discover', { timeout: timeout || 1.5 }) },
  wifiScan() { return request('/api/wifi/scan', {}) },
  wifiQuery() { return request('/api/wifi/query', {}) },
  bleScan() { return request('/api/ble/scan', {}) },
  bleAps(address) { return request('/api/ble/aps', { address: address || '' }) },
  bleProvision(address, ssid, pass) {
    return request('/api/ble/provision', { address: address || '', ssid, pass })
  },
  bleForget(address) { return request('/api/ble/forget', { address: address || '' }) },
  page(p) { return request('/api/page', { page: p }) },
  key(k) { return request('/api/key', { key: k }) },
  ping() { return request('/api/ping', {}) },
  shot() { return request('/api/shot', {}) },
  saveSettings(patch) { return request('/api/settings', patch) },
  wbRefresh(checkin) { return request('/api/wb/refresh', { checkin }) },
  dbRefresh(checkin) { return request('/api/db/refresh', { checkin }) },
  wbLoginRefresh(openClient) { return request('/api/wb/login/refresh', { open_client: openClient !== false }) },
  wbLoginInfo() { return request('/api/wb/login', undefined, 'GET') },
  say(text, autoSend, target = 'tencent') { return request('/api/voice/say', { text, auto_send: autoSend, target }) },
  flash(opts) { return request('/api/flash', opts) },
  clearFlashLog() { return request('/api/clear_flash_log', {}) },
  openFolder(target) { return request('/api/open', { target }) },
  appInfo() { return request('/api/app', undefined, 'GET') },
  setAutostart(enabled) { return request('/api/autostart', { enabled }) },
  tray(action) { return request('/api/tray', { action }) },
  screenInfo() { return request('/api/screen', undefined, 'GET') },
  screenConfig(cfg) { return request('/api/screen/config', cfg) },
  screenApply(action, minutes) { return request('/api/screen/apply', { action, minutes: minutes || 60 }) },
  screenCalendar(year) { return request('/api/screen/calendar?year=' + encodeURIComponent(year || ''), undefined, 'GET') },
  screenSync(years, calendarUrl) { return request('/api/screen/sync', { years: years || null, calendar_url: calendarUrl || null }) },
  updateInfo() { return request('/api/update', undefined, 'GET') },
  updateConfig(patch) { return request('/api/update/config', patch) },
  updateCheck() { return request('/api/update/check', {}) },
  updateDownload() { return request('/api/update/download', {}) },
  updateApply() { return request('/api/update/apply', {}) },
  updateFirmwareDownload() { return request('/api/update/firmware', {}) },
  updateFlashFirmware(force) { return request('/api/update/flash_firmware', { force: !!force }) },
  refreshPorts() { return request('/api/ports', undefined, 'GET') },
  shutdown() { return request('/api/shutdown', {}) },
  async upload(file) {
    const r = await fetch('/api/upload?name=' + encodeURIComponent(file.name), {
      method: 'POST',
      body: file
    })
    const j = await r.json().catch(() => ({ ok: false, error: '上传失败' }))
    if (!r.ok || j.ok === false) throw new Error(j.error || '上传失败')
    return j
  }
}
