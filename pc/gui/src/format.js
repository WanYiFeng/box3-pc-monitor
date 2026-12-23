export function fmtSpeed(bps) {
  const v = Number(bps) || 0
  if (v >= 1024 * 1024 * 100) return (v / (1024 * 1024)).toFixed(0) + ' MB/s'
  if (v >= 1024 * 1024) return (v / (1024 * 1024)).toFixed(1) + ' MB/s'
  if (v >= 1024) return (v / 1024).toFixed(0) + ' KB/s'
  if (v >= 100) return v.toFixed(0) + ' B/s'
  return '0 KB/s'
}

export function fmtBytes(n) {
  const v = Number(n) || 0
  if (v >= 1024 * 1024) return (v / (1024 * 1024)).toFixed(2) + ' MB'
  if (v >= 1024) return (v / 1024).toFixed(1) + ' KB'
  return v + ' B'
}

export function fmtTime(ts) {
  if (!ts) return '—'
  const d = new Date(ts * 1000)
  const p = (x) => String(x).padStart(2, '0')
  return p(d.getHours()) + ':' + p(d.getMinutes()) + ':' + p(d.getSeconds())
}

export function fmtDateTime(ts) {
  if (!ts) return '—'
  const d = new Date(ts * 1000)
  const p = (x) => String(x).padStart(2, '0')
  return d.getFullYear() + '-' + p(d.getMonth() + 1) + '-' + p(d.getDate())
    + ' ' + p(d.getHours()) + ':' + p(d.getMinutes())
}

export function fmtNum(v, digits = 1) {
  const n = Number(v)
  if (!isFinite(n)) return '—'
  return n.toFixed(digits)
}

export function clampPct(v) {
  const n = Number(v)
  if (!isFinite(n)) return 0
  return Math.max(0, Math.min(100, n))
}

export const PAGE_NAMES = ['电脑监控', '语音助手', '积分签到', '无线网络', '硬盘']
export const PAGE_ACCENTS = ['cyan', 'violet', 'green', 'amber', 'pink']

export function keyColor(pct) {
  const v = clampPct(pct)
  if (v >= 85) return 'red'
  if (v >= 65) return 'amber'
  return 'cyan'
}

export function voiceStateLabel(s) {
  switch (s) {
    case 'recording': return '正在聆听'
    case 'thinking': return '正在识别'
    case 'sending': return '正在发送'
    case 'sent': return '已发送'
    case 'error': return '处理失败'
    case 'busy': return '正在处理上一条'
    default: return '待机中'
  }
}
