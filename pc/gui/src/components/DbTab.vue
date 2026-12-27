<script setup>
import { computed, ref, watch } from 'vue'
import { state, actions, run, toast } from '../store'
import { fmtDateTime } from '../format'

const snap = computed(() => state.snapshot)
const db = computed(() => snap.value?.db || null)
const loading = computed(() => !!snap.value?.db_loading)
const settings = computed(() => snap.value?.settings || {})
const info = computed(() => snap.value?.db_info || {})

const refreshMin = computed(() => Math.round((settings.value.db_refresh || 300) / 60 * 10) / 10)
const refreshInput = ref(refreshMin.value)
watch(refreshMin, (v) => { refreshInput.value = v })

const earned = computed(() => Math.max(0, Math.round(Number(db.value?.earned) || 0)))
const total = computed(() => Math.max(0, Math.round(Number(db.value?.total) || 0)))
const plan = computed(() => Math.max(0, Math.round(Number(db.value?.plan) || 0)))
const gift = computed(() => Math.max(0, Math.round(Number(db.value?.gift) || 0)))
const hasTotal = computed(() => total.value > 0 || plan.value > 0 || gift.value > 0)
const daily = computed(() => Math.max(0, Math.round(Number(db.value?.daily) || 0)))
const today = computed(() => !!(db.value && db.value.today))
const checked = computed(() => !!(db.value && db.value.checked))

const statusClass = computed(() => {
  const s = db.value?.status || ''
  if (!db.value) return 'amber'
  if (s.includes('失败') || s.includes('过期') || s.includes('异常') || s.includes('未读取') || s.includes('不支持') || s.includes('未找到') || s.includes('缺少')) return 'red'
  if (checked.value || today.value) return 'green'
  if (!db.value.ok) return 'amber'
  return 'amber'
})

const statusIcon = computed(() => {
  if (statusClass.value === 'green') return 'ok'
  if (statusClass.value === 'red') return 'err'
  return 'wait'
})

const stateText = computed(() => {
  if (!db.value) return '—'
  if (checked.value) return '刚刚签到'
  if (today.value) return '已签到'
  if (!db.value.ok && !db.value.valid) return '暂不可用'
  return '待签到'
})

const stateCls = computed(() => (today.value ? 'green' : (db.value && !db.value.ok && !db.value.valid ? 'red' : 'amber')))

function refresh(checkin) {
  run('db', () => actions.dbRefresh(checkin), checkin ? '已请求刷新豆包额度并自动签到' : '已请求刷新豆包签到状态')
}

function toggleSetting(key, e) {
  actions.saveSettings({ [key]: e.target.checked })
    .then(() => toast(e.target.checked ? '已开启' : '已关闭', 'ok'))
    .catch((err) => toast(err.message, 'error'))
}

function saveRefresh() {
  const v = Number(refreshInput.value)
  if (!Number.isFinite(v)) return
  const sec = Math.min(3600, Math.max(30, Math.round(v * 60)))
  actions.saveSettings({ db_refresh: sec })
    .then(() => toast('豆包签到自动刷新间隔已设为 ' + Math.round(sec / 60) + ' 分钟', 'ok'))
    .catch((e) => toast(e.message, 'error'))
}

const badStatus = computed(() => {
  const s = db.value?.status || ''
  return !!(s && (s.includes('过期') || s.includes('失败') || s.includes('未读取') || s.includes('异常') || s.includes('未找到') || s.includes('不支持') || s.includes('缺少')))
})
</script>

<template>
  <div class="stack">
    <div v-if="!db" class="card">
      <div class="empty-state">
        <svg width="40" height="40" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round" stroke-linejoin="round"><path d="M4 5.5A2.5 2.5 0 0 1 6.5 3h11A2.5 2.5 0 0 1 20 5.5v8a2.5 2.5 0 0 1-2.5 2.5H12l-4.5 3.6V16H6.5A2.5 2.5 0 0 1 4 13.5Z"/><path d="M8.5 8.5h7M8.5 11.5h4.5"/></svg>
        <div>还没有查询过豆包签到。设备连接后会自动查询并签到，也可以现在手动查询。</div>
        <button class="btn primary" :disabled="loading || state.busy.db" @click="refresh(true)">
          <span v-if="loading" class="spinner"></span>立即查询并签到
        </button>
      </div>
    </div>

    <template v-else>
      <div class="card">
        <div class="card-head">
          <div class="card-title">豆包工作签到</div>
          <div class="spacer"></div>
          <span v-if="loading" class="chip violet"><span class="spinner" style="width:11px;height:11px;border-width:1.5px"></span>查询中…</span>
          <span class="chip" :class="statusClass">
            <svg v-if="statusIcon === 'ok'" width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"><path d="M5 12.5l4.5 4.5L19 7.5" /></svg>
            <svg v-else-if="statusIcon === 'err'" width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"><path d="M6 6l12 12M18 6 6 18" /></svg>
            <svg v-else width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="8.5"/><path d="M12 8v4l2.5 2.5"/></svg>
            {{ db.status || '—' }}
          </span>
        </div>

        <div class="wb-hero">
          <div>
            <div class="wb-label">可用总额度<span v-if="hasTotal" style="margin-left: 8px; color: var(--faint)">套餐 {{ plan }} + 赠送 {{ gift }}</span></div>
            <div class="wb-balance">
              <span class="big">{{ hasTotal ? total : earned }}</span>
              <span class="cur">点</span>
            </div>
          </div>
          <div class="wb-total">
            <div class="wb-label">每日签到奖励</div>
            <div><b>+{{ daily || 200 }}</b> 额度</div>
          </div>
        </div>
        <div class="row mt-8" style="font-size: 12px; color: var(--faint)">
          <span>累计获得额度 {{ earned }} 点 · 签到入口：豆包工作「免费用豆包工作」活动页（www.doubao.com/pc/agent-explore）</span>
          <div class="spacer"></div>
          <span>最近同步：{{ db.ts ? fmtDateTime(db.ts) : '—' }}</span>
        </div>
      </div>

      <div class="grid cols-4">
        <div class="wb-stat" :class="today ? 'green' : 'amber'">
          <div class="k">今日签到</div>
          <div class="v" style="font-size: 22px">{{ stateText }}</div>
        </div>
        <div class="wb-stat cyan">
          <div class="k">每日签到奖励</div>
          <div class="v">+{{ daily || 200 }}<small>额度</small></div>
        </div>
        <div class="wb-stat violet">
          <div class="k">累计获得额度</div>
          <div class="v">{{ earned }}<small>点</small></div>
        </div>
        <div class="wb-stat amber">
          <div class="k">最近同步时间</div>
          <div class="v" style="font-size: 22px">{{ db.upd || '—' }}</div>
        </div>
      </div>

      <div class="grid cols-2">
        <div class="card">
          <div class="card-head">
            <div class="card-title">今日签到</div>
            <div class="spacer"></div>
            <span class="chip" :class="stateCls">{{ today ? '今日已签到' : '今日待签到' }}</span>
          </div>
          <div class="row">
            <button class="btn primary" :disabled="loading || state.busy.db" @click="refresh(true)">
              <span v-if="loading" class="spinner"></span>
              刷新额度并签到
            </button>
            <button class="btn" :disabled="loading || state.busy.db" @click="refresh(false)">仅刷新状态</button>
          </div>
          <div class="hint mt-16">
            <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="9"/><path d="M12 8v.01M11 12h1v4h1"/></svg>
            <div>
              触发时机：设备连上电脑时、设备按 <b>K0</b> 或进入「豆包签到」页、设备点“同步”，以及控制台每 {{ refreshMin }} 分钟自动检查一次。
              检测到今日未签到会在活动页内自动点击「立即签到」，重复检查不会重复签到（幂等）。
            </div>
          </div>
        </div>

        <div class="card">
          <div class="card-head"><div class="card-title">自动化设置</div></div>
          <div class="stack" style="gap: 12px">
            <label class="switch">
              <input type="checkbox" :checked="settings.auto_db_checkin !== false" @change="toggleSetting('auto_db_checkin', $event)" />
              <span class="track"></span>
              <span>检查到未签到时自动签到（静默）</span>
            </label>
            <label class="switch">
              <input type="checkbox" :checked="settings.auto_db !== false" @change="toggleSetting('auto_db', $event)" />
              <span class="track"></span>
              <span>后台定时自动检查豆包签到（每 {{ refreshMin }} 分钟）</span>
            </label>
            <div class="field">
              <span class="field-label">自动刷新间隔</span>
              <input v-model="refreshInput" type="number" class="input sm" style="width: 86px" min="0.5" max="60" step="0.5" @change="saveRefresh" />
              <span>分钟</span>
            </div>
            <div class="info-list">
              <div class="info-row"><span class="k">数据来源</span><span class="v">豆包工作客户端本地登录态（运行时读取，不落盘）</span></div>
              <div class="info-row"><span class="k">签到入口</span><span class="v mono" style="font-size: 11px">www.doubao.com/pc/agent-explore</span></div>
              <div class="info-row"><span class="k">执行方式</span><span class="v">无头 {{ info.browser || 'Chrome / Edge' }} 打开活动页，页面内点击签到（不弹窗、不抢焦点）</span></div>
            </div>
          </div>
        </div>
      </div>

      <div class="card">
        <div class="card-head">
          <div class="card-title">运行环境</div>
          <div class="spacer"></div>
          <span class="chip" :class="info.installed ? 'green' : 'red'">{{ info.installed ? '已安装豆包工作' : '未检测到豆包工作' }}</span>
          <span class="chip" :class="info.running ? 'green' : 'amber'">{{ info.running ? '客户端运行中' : '客户端未运行' }}</span>
          <span class="chip" :class="info.browser ? 'green' : 'red'">{{ info.browser ? ('无头浏览器 ' + info.browser) : '未找到 Chrome/Edge' }}</span>
        </div>
        <div class="grid cols-2" style="gap: 0 24px">
          <div class="info-list">
            <div class="info-row"><span class="k">豆包工作程序</span><span class="v mono" style="font-size: 11px">{{ info.exe || '—' }}</span></div>
            <div class="info-row"><span class="k">无头浏览器</span><span class="v mono" style="font-size: 11px">{{ info.browser_path || '—' }}</span></div>
          </div>
          <div class="info-list">
            <div class="info-row"><span class="k">数据目录</span><span class="v mono" style="font-size: 11px">{{ info.data_dir || '—' }}</span></div>
            <div class="info-row"><span class="k">最近同步</span><span class="v">{{ db.ts ? fmtDateTime(db.ts) : '—' }}</span></div>
          </div>
        </div>
        <div class="hint mt-16">
          <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="9"/><path d="M12 8v.01M11 12h1v4h1"/></svg>
          <div>
            豆包工作客户端运行时也能读取登录态（通过系统句柄表只读访问其 Cookies，不关闭客户端、不改动客户端文件）。
            若提示“豆包登录已失效”，请打开豆包工作客户端重新登录后点击「刷新额度并签到」。
          </div>
        </div>
      </div>

      <div v-if="badStatus" class="hint error">
        <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="9"/><path d="M12 8v4M12 16h.01"/></svg>
        <div>
          <div>豆包签到暂未成功：{{ db.status }}。</div>
          <div class="row mt-8">
            <button class="btn sm primary" :disabled="loading || state.busy.db" @click="refresh(true)">重新尝试</button>
          </div>
        </div>
      </div>
    </template>
  </div>
</template>
