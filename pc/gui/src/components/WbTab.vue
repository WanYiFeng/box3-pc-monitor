<script setup>
import { computed, ref, watch } from 'vue'
import { state, actions, run, toast } from '../store'
import { fmtTime, fmtDateTime } from '../format'

const snap = computed(() => state.snapshot)
const wb = computed(() => snap.value?.wb || null)
const loading = computed(() => !!snap.value?.wb_loading)
const settings = computed(() => snap.value?.settings || {})

const refreshMin = computed(() => Math.round((settings.value.wb_refresh || 300) / 60 * 10) / 10)
const refreshInput = ref(refreshMin.value)
watch(refreshMin, (v) => { refreshInput.value = v })

const balStr = computed(() => {
  if (!wb.value) return { int: '0', frac: '00' }
  const b = Math.max(0, Number(wb.value.bal) || 0)
  const int = Math.floor(b)
  const frac = Math.round((b - int) * 100)
  if (frac >= 100) return { int: String(int + 1), frac: '00' }
  return { int: String(int), frac: String(frac).padStart(2, '0') }
})

const progress = computed(() => {
  if (!wb.value || !wb.value.tot) return 0
  return Math.max(0, Math.min(100, (Number(wb.value.bal) / Number(wb.value.tot)) * 100))
})

const statusClass = computed(() => {
  const s = wb.value?.status || ''
  if (!wb.value) return 'amber'
  if (s.includes('过期') || s.includes('失败') || s.includes('错误')) return 'red'
  if (wb.value.checked) return 'green'
  if (wb.value.today) return 'green'
  return 'amber'
})

const statusIcon = computed(() => {
  if (statusClass.value === 'green') return 'ok'
  if (statusClass.value === 'red') return 'err'
  return 'wait'
})

function refresh(checkin) {
  run('wb', () => actions.wbRefresh(checkin), checkin ? '已请求刷新积分并自动签到' : '已请求刷新积分')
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
  actions.saveSettings({ wb_refresh: sec })
    .then(() => toast('自动刷新间隔已设为 ' + Math.round(sec / 60) + ' 分钟', 'ok'))
    .catch((e) => toast(e.message, 'error'))
}

const login = computed(() => state.snapshot?.wb_login || null)
const loginUpdating = computed(() => !!state.snapshot?.wb_login_updating)
const loginStatus = computed(() => {
  const l = login.value
  if (!l || !l.exists) return { cls: 'red', text: '未找到登录态' }
  if (l.expired) return { cls: 'red', text: '已过期' }
  if (l.remain_days != null && l.remain_days <= 3) return { cls: 'amber', text: '即将过期' }
  return { cls: 'green', text: '有效' }
})
const loginExpires = computed(() => {
  const l = login.value
  if (!l || !l.expires_at) return '—'
  const tail = l.remain_days != null ? (l.expired ? '已过期' : '剩余 ' + l.remain_days + ' 天') : ''
  return fmtDateTime(l.expires_at) + (tail ? '（' + tail + '）' : '')
})
const loginUpdated = computed(() => login.value?.updated || '—')
const accountLabel = computed(() => {
  const l = login.value
  if (!l || !l.uid_tail) return '—'
  const t = l.account_type === 'personal' ? '个人账号' : (l.account_type || '账号')
  return t + ' · …' + l.uid_tail
})
function updateLogin() {
  run('wbLogin', () => actions.wbLoginRefresh(true), '正在更新 WorkBuddy 登录信息…')
}
</script>

<template>
  <div class="stack">
    <div v-if="!wb" class="card">
      <div class="empty-state">
        <svg width="40" height="40" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round" stroke-linejoin="round"><path d="M12 3l2.6 5.6 6.1.8-4.5 4.2 1.2 6L12 16.8 6.6 19.6l1.2-6L3.3 9.4l6.1-.8L12 3Z"/></svg>
        <div>还没有查询过签腾讯（WorkBuddy）积分。设备连接后会自动查询并签到，也可以现在手动查询。</div>
        <button class="btn primary" :disabled="loading || state.busy.wb" @click="refresh(true)">
          <span v-if="loading" class="spinner"></span>立即查询并签到
        </button>
      </div>
    </div>

    <template v-else>
      <div class="card">
        <div class="card-head">
          <div class="card-title">签腾讯（WorkBuddy）积分</div>
          <div class="spacer"></div>
          <span v-if="loading" class="chip violet"><span class="spinner" style="width:11px;height:11px;border-width:1.5px"></span>查询中…</span>
          <span class="chip" :class="statusClass">
            <svg v-if="statusIcon === 'ok'" width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"><path d="M5 12.5l4.5 4.5L19 7.5" /></svg>
            <svg v-else-if="statusIcon === 'err'" width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"><path d="M6 6l12 12M18 6 6 18" /></svg>
            <svg v-else width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="8.5"/><path d="M12 8v4l2.5 2.5"/></svg>
            {{ wb.status || '—' }}
          </span>
        </div>

        <div class="wb-hero">
          <div>
            <div class="wb-label">剩余积分</div>
            <div class="wb-balance">
              <span class="big">{{ balStr.int }}</span>
              <span class="big" style="font-size: 30px; opacity: 0.8">.{{ balStr.frac }}</span>
            </div>
          </div>
          <div class="wb-total">
            <div class="wb-label">本期总额</div>
            <div><b>{{ Math.round(Number(wb.tot) || 0) }}</b> 积分</div>
          </div>
        </div>
        <div class="wb-bar"><i :style="{ width: progress + '%' }"></i></div>
        <div class="row mt-8" style="font-size: 12px; color: var(--faint)">
          <span>已用 {{ Math.max(0, Math.round((Number(wb.tot) || 0) - (Number(wb.bal) || 0))) }} / {{ Math.round(Number(wb.tot) || 0) }}</span>
          <div class="spacer"></div>
          <span>最近同步：{{ wb.ts ? fmtDateTime(wb.ts) : '—' }}</span>
        </div>
      </div>

      <div class="grid cols-4">
        <div class="wb-stat green">
          <div class="k">连续签到</div>
          <div class="v">{{ wb.streak || 0 }}<small>天</small></div>
        </div>
        <div class="wb-stat cyan">
          <div class="k">累计签到</div>
          <div class="v">{{ wb.days || 0 }}<small>天</small></div>
        </div>
        <div class="wb-stat violet">
          <div class="k">本期已得</div>
          <div class="v">{{ wb.earned || 0 }}<small>积分</small></div>
        </div>
        <div class="wb-stat amber">
          <div class="k">每日签到奖励</div>
          <div class="v">+{{ wb.daily || 0 }}<small>积分</small></div>
        </div>
      </div>

      <div class="grid cols-2">
        <div class="card">
          <div class="card-head">
            <div class="card-title">今日签到</div>
            <div class="spacer"></div>
            <span class="chip" :class="wb.today ? 'green' : 'amber'">{{ wb.today ? '今日已签到' : '今日待签到' }}</span>
          </div>
          <div class="row">
            <button class="btn primary" :disabled="loading || state.busy.wb" @click="refresh(true)">
              <span v-if="loading" class="spinner"></span>
              刷新积分并签到
            </button>
            <button class="btn" :disabled="loading || state.busy.wb" @click="refresh(false)">仅刷新状态</button>
            <button class="btn ghost" @click="actions.openFolder('models')">打开模型目录</button>
          </div>
          <div class="hint mt-16">
            <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="9"/><path d="M12 8v.01M11 12h1v4h1"/></svg>
            <div>
              触发时机：连接设备时、设备按 <b>K0</b> 或进入「签腾讯」页、设备点“同步”，以及控制台每 {{ refreshMin }} 分钟自动查询一次。今日未签到会自动调用签到接口（幂等，重复调用不会多扣）。
            </div>
          </div>
        </div>

        <div class="card">
          <div class="card-head"><div class="card-title">自动化设置</div></div>
          <div class="stack" style="gap: 12px">
            <label class="switch">
              <input type="checkbox" :checked="settings.auto_checkin" @change="toggleSetting('auto_checkin', $event)" />
              <span class="track"></span>
              <span>查询时自动完成每日签到</span>
            </label>
            <label class="switch">
              <input type="checkbox" :checked="settings.auto_wb" @change="toggleSetting('auto_wb', $event)" />
              <span class="track"></span>
              <span>后台定时自动刷新积分（每 {{ refreshMin }} 分钟）</span>
            </label>
            <label class="switch">
              <input type="checkbox" :checked="settings.auto_login_update" @change="toggleSetting('auto_login_update', $event)" />
              <span class="track"></span>
              <span>自动更新登录信息（失效时自动刷新，登录态变化时自动同步）</span>
            </label>
            <div class="field">
              <span class="field-label">自动刷新间隔</span>
              <input v-model="refreshInput" type="number" class="input sm" style="width: 86px" min="0.5" max="60" step="0.5" @change="saveRefresh" />
              <span>分钟</span>
            </div>
            <div class="info-list">
              <div class="info-row"><span class="k">登录态来源</span><span class="v">WorkBuddy 客户端本地登录态（每次现取现用）</span></div>
              <div class="info-row"><span class="k">令牌存储</span><span class="v">仅在客户端运行时内解密，不落盘</span></div>
              <div class="info-row"><span class="k">积分接口</span><span class="v mono" style="font-size: 11px">checkin-activity-status · daily-checkin · get-user-resource-summary</span></div>
            </div>
          </div>
        </div>
      </div>

      <div class="card">
        <div class="card-head">
          <div class="card-title">登录信息</div>
          <div class="spacer"></div>
          <span v-if="loginUpdating" class="chip violet"><span class="spinner" style="width:11px;height:11px;border-width:1.5px"></span>正在更新…</span>
          <span class="chip" :class="loginStatus.cls">{{ loginStatus.text }}</span>
        </div>
        <div class="grid cols-2" style="gap: 0 24px">
          <div class="info-list">
            <div class="info-row"><span class="k">当前账号</span><span class="v">{{ accountLabel }}</span></div>
            <div class="info-row"><span class="k">登录有效期</span><span class="v">{{ loginExpires }}</span></div>
          </div>
          <div class="info-list">
            <div class="info-row"><span class="k">登录信息更新时间</span><span class="v">{{ loginUpdated }}</span></div>
            <div class="info-row"><span class="k">自动更新登录信息</span><span class="v">{{ settings.auto_login_update ? '已开启' : '已关闭' }}</span></div>
          </div>
        </div>
        <div class="row mt-16">
          <button class="btn primary" :disabled="loginUpdating" @click="updateLogin">
            <span v-if="loginUpdating" class="spinner"></span>更新登录信息
          </button>
          <button class="btn" :disabled="loginUpdating || loading || state.busy.wb" @click="refresh(true)">重新读取并刷新积分</button>
        </div>
        <div class="hint mt-16">
          <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="9"/><path d="M12 8v.01M11 12h1v4h1"/></svg>
          <div>
            「更新登录信息」会重新读取 WorkBuddy 客户端的本地登录态；若令牌已过期或无法解密，会自动唤起 WorkBuddy 客户端刷新登录态并重试，成功后立即同步积分到设备。
            开启「自动更新登录信息」后：登录失效时后台会自动尝试更新（间隔 ≥ 3 分钟）；登录态文件一旦更新（重新登录 / 客户端刷新令牌），控制台会自动重新同步，无需手动操作。
          </div>
        </div>
      </div>

      <div v-if="wb.status && (wb.status.includes('过期') || wb.status.includes('异常'))" class="hint error">
        <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="9"/><path d="M12 8v4M12 16h.01"/></svg>
        <div>
          <div>
            {{ wb.status.includes('过期') ? 'WorkBuddy 登录态已过期或无法读取。' : 'WorkBuddy 客户端接口异常，积分暂时无法读取。' }}
            点击「更新登录信息」会自动唤起 WorkBuddy 客户端刷新；若仍失败，请在 WorkBuddy 客户端重新登录，登录后控制台会自动同步。
          </div>
          <div class="row mt-8">
            <button class="btn sm primary" :disabled="loginUpdating" @click="updateLogin">
              <span v-if="loginUpdating" class="spinner"></span>更新登录信息
            </button>
          </div>
        </div>
      </div>
    </template>
  </div>
</template>
