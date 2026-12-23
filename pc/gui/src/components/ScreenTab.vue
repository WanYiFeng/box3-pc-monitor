<script setup>
import { computed, onMounted, onBeforeUnmount, ref } from 'vue'
import { actions, toast, run } from '../store'

const info = ref(null)
const cfg = ref(null)
const busy = ref(false)
const calYear = ref(new Date().getFullYear())
const newHoliday = ref('')
const newWorkday = ref('')
const bulkHoliday = ref('')
const bulkWorkday = ref('')
const syncing = ref(false)
let timer = null

const weekNames = ['一', '二', '三', '四', '五', '六', '日']
const policyOptions = [
  { v: 'sleep_all_day', label: '节假日全天息屏', desc: '法定节假日与自定义休息日 00:00–24:00 保持息屏' },
  { v: 'keep_awake', label: '节假日全天亮屏', desc: '节假日不自动息屏，适合假期仍要用电脑' },
  { v: 'ignore', label: '忽略节假日', desc: '只按星期周期与时间段判定' }
]
const scopeOptions = [
  { v: 'device', label: '仅设备屏幕（BOX3 背光）' },
  { v: 'monitor', label: '仅电脑显示器' },
  { v: 'both', label: '设备屏幕 + 电脑显示器' }
]

const evaluation = computed(() => info.value?.evaluation || {})
const asleep = computed(() => !!info.value?.desired)
const calendar = computed(() => info.value?.calendar || { holidays: [], workdays: [], years: [] })
const preview = computed(() => info.value?.preview || [])
const fwBad = computed(() => info.value && !info.value.fw_supported &&
  ['device', 'both'].includes(cfg.value?.scope))
const manualLabel = computed(() => {
  const m = info.value?.manual
  if (!m) return ''
  const until = info.value?.manual_until
  return (m === 'sleep' ? '手动息屏' : '手动唤醒') +
    (until ? ' 至 ' + new Date(until * 1000).toLocaleTimeString('zh-CN', { hour: '2-digit', minute: '2-digit' }) : '')
})

async function load(first = false) {
  try {
    const d = await actions.screenInfo()
    if (!first && info.value?.calendar && calYear.value !== d.calendar?.year) {
      d.calendar = info.value.calendar      // keep a user-selected calendar year
    }
    info.value = d
    if (first || !cfg.value) cfg.value = JSON.parse(JSON.stringify(d.config))
    if (first) calYear.value = d.calendar?.year || calYear.value
  } catch (e) {
    if (first) toast(e.message || '读取息屏设置失败', 'error')
  }
}

async function save(msg) {
  if (!cfg.value || busy.value) return
  busy.value = true
  try {
    const d = await actions.screenConfig(cfg.value)
    info.value = d
    cfg.value = JSON.parse(JSON.stringify(d.config))
    if (msg) toast(msg, 'ok')
  } catch (e) {
    toast(e.message || '保存失败', 'error')
  } finally {
    busy.value = false
  }
}

async function loadCalendar(year) {
  try {
    const d = await actions.screenCalendar(year)
    if (info.value) info.value = { ...info.value, calendar: d.calendar }
  } catch (e) { /* keep the current calendar */ }
}

async function apply(action) {
  const label = { sleep: '已手动息屏 60 分钟', wake: '已手动唤醒 60 分钟', auto: '已恢复自动息屏计划' }[action]
  const r = await run('screenApply', () => actions.screenApply(action, 60))
  if (r) {
    info.value = r
    toast(label, 'ok')
  }
}

function toggleWeekday(i) {
  const w = cfg.value.weekdays
  cfg.value.weekdays = w.includes(i) ? w.filter((x) => x !== i) : [...w, i].sort()
  save()
}
function setWeekdays(list) {
  cfg.value.weekdays = [...list]
  save('星期周期已更新')
}
function addRange() {
  if (cfg.value.ranges.length >= 8) { toast('最多 8 个时间段', 'error'); return }
  cfg.value.ranges.push({ start: '23:00', end: '07:00' })
  save('已添加时间段')
}
function removeRange(i) {
  cfg.value.ranges.splice(i, 1)
  save()
}
function addDate(key, value, label) {
  const v = String(value || '').trim()
  if (!/^\d{4}-\d{2}-\d{2}$/.test(v)) { toast('请选择有效日期', 'error'); return }
  if (cfg.value[key].includes(v)) { toast('日期已存在', 'info'); return }
  cfg.value[key] = [...cfg.value[key], v].sort()
  ;({ custom_holidays: newHoliday, custom_workdays: newWorkday })[key].value = ''
  save('已' + label)
}
function removeDate(key, v) {
  cfg.value[key] = cfg.value[key].filter((x) => x !== v)
  save()
}
function importBulk(key, text, label, box) {
  const dates = String(text || '').split(/[\s,;，；]+/).filter((x) => /^\d{4}-\d{2}-\d{2}$/.test(x))
  if (!dates.length) { toast('未找到 YYYY-MM-DD 格式的日期', 'error'); return }
  cfg.value[key] = [...new Set([...cfg.value[key], ...dates])].sort().slice(0, 200)
  ;({ holiday: bulkHoliday, work: bulkWorkday })[box].value = ''
  save('已导入 ' + dates.length + ' 个' + label)
}
async function syncCalendar(years) {
  if (syncing.value) return
  syncing.value = true
  try {
    const d = await actions.screenSync(years, cfg.value.calendar_url)
    info.value = d
    const rep = d.sync_report || {}
    if (rep.fetched) toast('已同步 ' + (rep.years || []).join('、') + ' 年放假调休数据', 'ok')
    else toast('同步失败：' + (rep.failed?.[0]?.error || '无数据'), 'error')
  } catch (e) {
    toast(e.message || '同步失败', 'error')
  } finally {
    syncing.value = false
  }
}
function fmtTs(ts) {
  if (!ts) return '—'
  return new Date(ts * 1000).toLocaleString('zh-CN', { month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit' })
}

onMounted(() => {
  load(true)
  timer = setInterval(() => load(false), 3000)
})
onBeforeUnmount(() => { if (timer) clearInterval(timer) })
</script>

<template>
  <div class="stack" v-if="cfg">
    <!-- 当前状态 -->
    <div class="card">
      <div class="card-head">
        <div>
          <div class="card-title">息屏计划</div>
          <div class="card-sub">按时间段、星期周期与中国法定节假日自动控制背光</div>
        </div>
        <div class="spacer"></div>
        <label class="switch">
          <input type="checkbox" v-model="cfg.enabled" @change="save(cfg.enabled ? '已启用息屏计划' : '已停用息屏计划')" />
          <span class="track"></span><span>启用计划</span>
        </label>
      </div>

      <div class="sleep-status" :class="asleep ? 'off' : 'on'">
        <div class="sleep-status-icon">
          <svg v-if="asleep" width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M20.5 14.5A8.5 8.5 0 0 1 9.5 3.5a8.5 8.5 0 1 0 11 11Z"/></svg>
          <svg v-else width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/></svg>
        </div>
        <div class="sleep-status-main">
          <b>{{ asleep ? '当前应息屏' : '当前应亮屏' }}</b>
          <span>{{ info?.reason || evaluation.reason || '等待判定' }}</span>
        </div>
        <div class="spacer"></div>
        <div class="sleep-status-side">
          <span class="chip" :class="evaluation.day_type === 'holiday' ? 'violet' : (evaluation.day_type === 'makeup' ? 'amber' : '')">
            {{ evaluation.weekday || '' }} · {{ evaluation.day_label || '—' }}
          </span>
          <small v-if="info?.next_change">下次切换 {{ info.next_change }}</small>
        </div>
      </div>

      <div class="btn-row" style="margin-top: 12px">
        <button class="btn sm" @click="apply('sleep')">立即息屏 60 分钟</button>
        <button class="btn sm" @click="apply('wake')">立即唤醒 60 分钟</button>
        <button class="btn sm ghost" @click="apply('auto')">恢复自动</button>
        <span v-if="manualLabel" class="chip amber">{{ manualLabel }}</span>
        <span v-if="info?.device_actual !== null && info?.device_actual !== undefined" class="chip" :class="info.device_actual ? 'violet' : 'green'">
          设备 {{ info.device_actual ? '已息屏' : '已亮屏' }}
        </span>
      </div>

      <div v-if="fwBad" class="hint warn" style="margin-top: 12px">
        <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M12 9v4M12 17h.01"/><path d="M10.3 3.9 1.8 18a2 2 0 0 0 1.7 3h17a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0Z"/></svg>
        <div>设备固件 {{ info?.device_fw ? 'v' + info.device_fw : '未知' }} 不支持息屏命令（SLEEP）。请到「固件与烧录」页升级到 v{{ info?.min_fw }} 及以上；电脑显示器息屏不受此限制。</div>
      </div>
    </div>

    <div class="grid cols-2">
      <!-- 息屏目标 -->
      <div class="card">
        <div class="card-head"><div><div class="card-title">息屏目标</div><div class="card-sub">选择要关闭哪些屏幕</div></div></div>
        <select class="select" v-model="cfg.scope" @change="save('息屏目标已更新')">
          <option v-for="o in scopeOptions" :key="o.v" :value="o.v">{{ o.label }}</option>
        </select>
        <div class="field" style="margin-top: 14px">
          <label class="switch">
            <input type="checkbox" v-model="cfg.respect_makeup_workday" @change="save()" />
            <span class="track"></span><span>调休补班日按工作日处理</span>
          </label>
        </div>
        <div class="field" style="margin-top: 12px">
          <span class="field-label">本地唤醒豁免</span>
          <input class="input sm" style="width: 72px" type="number" min="1" max="480" v-model.number="cfg.wake_grace_minutes" @change="save()" />
          <span>分钟</span>
        </div>
        <div class="text-faint" style="font-size: 11.5px; margin-top: 10px; line-height: 1.6">
          息屏期间按设备任意按键或触摸屏幕即可唤醒，本次输入不会翻页；豁免期内不再自动息屏。
        </div>
      </div>

      <!-- 星期周期 -->
      <div class="card">
        <div class="card-head"><div><div class="card-title">星期周期</div><div class="card-sub">时间段只在这些星期生效</div></div></div>
        <div class="week-picker">
          <button v-for="(w, i) in weekNames" :key="i" class="week-day" :class="{ on: cfg.weekdays.includes(i), rest: i >= 5 }" @click="toggleWeekday(i)">{{ w }}</button>
        </div>
        <div class="btn-row" style="margin-top: 12px">
          <button class="btn sm ghost" @click="setWeekdays([0,1,2,3,4,5,6])">全周</button>
          <button class="btn sm ghost" @click="setWeekdays([0,1,2,3,4])">工作日</button>
          <button class="btn sm ghost" @click="setWeekdays([5,6])">仅周末</button>
        </div>
      </div>
    </div>

    <!-- 时间段 -->
    <div class="card">
      <div class="card-head">
        <div><div class="card-title">时间段设置</div><div class="card-sub">支持跨夜，例如 22:00 → 08:00 自动延续到次日凌晨</div></div>
        <div class="spacer"></div>
        <button class="btn sm" @click="addRange">+ 添加时间段</button>
      </div>
      <div v-if="!cfg.ranges.length" class="hint">尚无时间段，计划不会自动息屏（节假日策略仍可生效）。</div>
      <div v-for="(r, i) in cfg.ranges" :key="i" class="range-row">
        <span class="range-idx">{{ i + 1 }}</span>
        <input class="input sm" style="width: 116px" type="time" v-model="r.start" @change="save('时间段已更新')" />
        <span class="text-faint">至</span>
        <input class="input sm" style="width: 116px" type="time" v-model="r.end" @change="save('时间段已更新')" />
        <span class="chip" :class="r.start > r.end ? 'violet' : ''">{{ r.start > r.end ? '跨夜' : '当日' }}</span>
        <div class="spacer"></div>
        <button class="btn sm ghost" @click="removeRange(i)">删除</button>
      </div>
    </div>

    <!-- 节假日数据自动采集 -->
    <div class="card">
      <div class="card-head">
        <div>
          <div class="card-title">节假日数据 · 自动采集</div>
          <div class="card-sub">国务院公布新一年安排后自动生效，无需再改代码</div>
        </div>
        <div class="spacer"></div>
        <span class="chip" :class="info?.calendar_sync?.last_ok ? 'green' : ''">
          {{ info?.calendar_sync?.message || '尚未同步' }}
        </span>
      </div>

      <div class="hint">
        <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><circle cx="12" cy="12" r="9"/><path d="M12 11v5M12 8h.01"/></svg>
        <div>数据来自社区维护的国务院放假调休 JSON（holiday-cn），含放假日与调休补班日；每天自动检查一次「今年 + 明年」，也可随时手动同步。同步结果缓存在本地，断网时继续使用内置 2025–2027 数据。</div>
      </div>

      <div class="field" style="margin-top: 13px; flex-wrap: wrap">
        <label class="switch">
          <input type="checkbox" v-model="cfg.auto_calendar_update" @change="save()" />
          <span class="track"></span><span>每天自动检查更新</span>
        </label>
        <div class="spacer"></div>
        <button class="btn sm primary" :disabled="syncing" @click="syncCalendar()">{{ syncing ? '同步中…' : '立即同步今年 + 明年' }}</button>
        <button class="btn sm ghost" :disabled="syncing" @click="syncCalendar([calYear])">仅同步 {{ calYear }}</button>
      </div>

      <div class="field" style="margin-top: 12px">
        <span class="field-label">数据源</span>
        <input class="input sm" style="flex: 1; min-width: 260px" v-model="cfg.calendar_url" @change="save('数据源已更新')" placeholder="必须包含 {year}" />
      </div>
      <div class="text-faint" style="font-size: 11.5px; margin-top: 6px; line-height: 1.7">
        URL 中 <b>{{ '{year}' }}</b> 会被替换为年份，失败时自动尝试 jsDelivr / GitHub Raw 镜像。默认源：{{ info?.calendar_urls?.[0] }}<br />
        上游仓库：{{ info?.calendar_repo }} ｜ 本地缓存：{{ info?.calendar_cache_path }}
      </div>

      <div class="info-list" style="margin-top: 12px">
        <div class="info-row"><span class="k">本地缓存年份</span><span class="v">{{ (info?.calendar_sync?.cached_years || []).join('、') || '暂用内置数据' }}</span></div>
        <div class="info-row"><span class="k">最近同步成功</span><span class="v mono">{{ fmtTs(info?.calendar_sync?.last_ok) }}</span></div>
        <div class="info-row" v-if="info?.calendar_sync?.papers?.length"><span class="k">国务院通知</span><span class="v"><a :href="info.calendar_sync.papers[0]" target="_blank" rel="noopener">查看原文</a></span></div>
      </div>
    </div>

    <!-- 中国节假日 -->
    <div class="card">
      <div class="card-head">
        <div><div class="card-title">中国节假日息屏</div><div class="card-sub">内置国务院办公厅公布的放假调休安排</div></div>
        <div class="spacer"></div>
        <select class="select sm" style="width: 100px" v-model.number="calYear" @change="loadCalendar(calYear)">
          <option v-for="y in calendar.years" :key="y" :value="y">{{ y }} 年</option>
        </select>
      </div>
      <div class="policy-list">
        <label v-for="p in policyOptions" :key="p.v" class="policy-item" :class="{ on: cfg.holiday_policy === p.v }">
          <input type="radio" name="holiday_policy" :value="p.v" v-model="cfg.holiday_policy" @change="save('节假日策略已更新')" />
          <span class="policy-dot"></span>
          <span><b>{{ p.label }}</b><small>{{ p.desc }}</small></span>
        </label>
      </div>

      <div class="holiday-block">
        <div class="holiday-title">{{ calYear }} 年法定放假日（{{ calendar.holidays?.length || 0 }} 天）</div>
        <div class="date-tags">
          <span v-for="h in calendar.holidays" :key="h.date" class="date-tag holiday" :title="h.name">{{ h.date.slice(5) }}<i>{{ h.name }}</i></span>
        </div>
        <div class="holiday-title" style="margin-top: 12px">调休补班日（{{ calendar.workdays?.length || 0 }} 天）</div>
        <div class="date-tags">
          <span v-for="d in calendar.workdays" :key="d" class="date-tag work">{{ d.slice(5) }}<i>上班</i></span>
          <span v-if="!calendar.workdays?.length" class="text-faint">该年度无调休补班日</span>
        </div>
        <div class="text-faint" style="font-size: 11.5px; margin-top: 10px">数据来源：{{ calendar.source }}。未收录年份按周末与自定义日期处理。</div>
      </div>

      <div class="grid cols-2" style="margin-top: 16px">
        <div class="custom-dates">
          <div class="holiday-title">自定义全天休息日</div>
          <div class="field">
            <input class="input sm" type="date" v-model="newHoliday" />
            <button class="btn sm" @click="addDate('custom_holidays', newHoliday, '添加休息日')">添加</button>
          </div>
          <div class="date-tags" style="margin-top: 8px">
            <button v-for="d in cfg.custom_holidays" :key="d" class="date-tag holiday editable" @click="removeDate('custom_holidays', d)" title="点击移除">{{ d }} ×</button>
          </div>
          <textarea class="textarea sm" style="margin-top: 9px; min-height: 52px" v-model="bulkHoliday" placeholder="批量粘贴日期：2027-12-30, 2027-12-31（逗号/空格/换行分隔）"></textarea>
          <div class="btn-row" style="margin-top: 6px">
            <button class="btn sm ghost" @click="importBulk('custom_holidays', bulkHoliday, '休息日', 'holiday')">批量导入</button>
          </div>
        </div>
        <div class="custom-dates">
          <div class="holiday-title">自定义补班 / 强制上班日</div>
          <div class="field">
            <input class="input sm" type="date" v-model="newWorkday" />
            <button class="btn sm" @click="addDate('custom_workdays', newWorkday, '添加补班日')">添加</button>
          </div>
          <div class="date-tags" style="margin-top: 8px">
            <button v-for="d in cfg.custom_workdays" :key="d" class="date-tag work editable" @click="removeDate('custom_workdays', d)" title="点击移除">{{ d }} ×</button>
          </div>
          <textarea class="textarea sm" style="margin-top: 9px; min-height: 52px" v-model="bulkWorkday" placeholder="批量粘贴日期：2028-01-02, 2028-01-03"></textarea>
          <div class="btn-row" style="margin-top: 6px">
            <button class="btn sm ghost" @click="importBulk('custom_workdays', bulkWorkday, '补班日', 'work')">批量导入</button>
          </div>
        </div>
      </div>
    </div>

    <!-- 未来 7 天 -->
    <div class="card">
      <div class="card-head"><div><div class="card-title">未来 7 天预览</div><div class="card-sub">按计划估算每天息屏时长</div></div></div>
      <div class="week-preview">
        <div v-for="p in preview" :key="p.date" class="preview-day" :class="p.day_type">
          <div class="pv-date">{{ p.date.slice(5) }}<small>{{ p.weekday }}</small></div>
          <div class="pv-label">{{ p.day_label }}</div>
          <div class="pv-bar"><span :style="{ width: Math.min(100, p.sleep_hours / 24 * 100) + '%' }"></span></div>
          <div class="pv-hours">息屏 {{ p.sleep_hours }} h</div>
        </div>
      </div>
    </div>
  </div>
  <div v-else class="empty-state"><span class="spinner"></span><span>正在读取息屏设置…</span></div>
</template>
