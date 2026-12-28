<script setup>
import { computed, ref } from 'vue'
import { state, actions, run, toast } from '../store'
import { voiceStateLabel, fmtTime } from '../format'

// target: 'tencent' = 腾讯语音助手（注入 WorkBuddy）, 'doubao' = 豆包语音助手（注入豆包工作 DoubaoWork）
const props = defineProps({
  target: { type: String, default: 'tencent' }
})
const isDoubao = computed(() => props.target === 'doubao')
const peer = computed(() => (isDoubao.value ? '豆包工作' : 'WorkBuddy'))
const selfName = computed(() => (isDoubao.value ? '豆包语音助手' : '腾讯语音助手'))
const busyKey = computed(() => 'say-' + props.target)

const snap = computed(() => state.snapshot)
const v = computed(() => (isDoubao.value ? snap.value?.doubao_voice : snap.value?.voice) || {})
const settings = computed(() => snap.value?.settings || {})
const dev = computed(() => snap.value?.device || {})
const connected = computed(() => !!dev.value.connected)

const text = ref('')
const suggestions = [
  '查看我今天的积分余额',
  '帮我总结一下今天的待办事项',
  '电脑当前的运行状态怎么样',
  '帮我写一段简短的会议开场白'
]

const orbClass = computed(() => {
  switch (v.value.state) {
    case 'recording': return 'recording'
    case 'thinking':
    case 'sending': return 'thinking'
    case 'sent': return 'sent'
    case 'error': return 'error'
    default: return ''
  }
})

const stateHint = computed(() => {
  switch (v.value.state) {
    case 'recording': return '正在通过板载麦克风录音，再按一次 K1 或点击设备屏幕结束'
    case 'thinking': return '本地离线模型正在识别语音内容'
    case 'sending': return `识别完成，正在注入 ${peer.value} 对话窗口`
    case 'sent': return `文字已送入 ${peer.value} 并发送`
    case 'error': return v.value.err || '语音处理失败，请查看运行日志'
    case 'busy': return '上一条语音仍在处理中'
    default: return isDoubao.value
      ? `切到设备「${selfName.value}」页，按 K1 键或点击屏幕任意位置开始说话`
      : `按设备 K1 键，或点击设备「${selfName.value}」页任意位置开始说话`
  }
})

const modelState = computed(() => {
  if (!v.value.asr_available) return { cls: 'amber', text: '未找到模型' }
  if (v.value.asr_loading) return { cls: 'violet', text: '加载中…' }
  if (v.value.asr_ready) return { cls: 'green', text: '已就绪' }
  return { cls: 'amber', text: v.value.asr_error || '加载失败' }
})

function toggleAutoSend(e) {
  actions.saveSettings({ auto_send: e.target.checked })
    .then(() => toast(e.target.checked ? '已开启自动发送' : '已改为仅粘贴不发送', 'ok'))
    .catch((err) => toast(err.message, 'error'))
}

async function submitText() {
  const t = text.value.trim()
  if (!t) return toast('请输入要发送的文字', 'error')
  const res = await run(busyKey.value, () => actions.say(t, settings.value.auto_send, props.target), `已提交，正在发送到 ${peer.value}`)
  if (res) text.value = ''
}

function useSuggestion(s) {
  text.value = s
}

function openRecordings() {
  actions.openFolder('recordings').then(() => toast('已打开录音目录', 'ok')).catch((e) => toast(e.message, 'error'))
}
</script>

<template>
  <div class="voice-grid">
    <!-- left: live state -->
    <div class="stack">
      <div class="card">
        <div class="card-head">
          <div class="card-title">{{ selfName }} · 语音状态</div>
          <div class="spacer"></div>
          <span class="chip" :class="connected ? 'green' : 'amber'">{{ connected ? '设备已连接' : '设备未连接' }}</span>
        </div>

        <div class="voice-orb-wrap">
          <div class="voice-orb" :class="orbClass">
            <svg width="46" height="46" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round">
              <rect x="9" y="2.5" width="6" height="11" rx="3" />
              <path d="M5.5 11a6.5 6.5 0 0 0 13 0M12 17.5V21M8.5 21h7" />
            </svg>
          </div>
          <div class="voice-state-label">{{ voiceStateLabel(v.state) }}</div>
          <div class="voice-state-hint">{{ stateHint }}</div>
        </div>

        <div class="transcript">
          <div class="t-k">最近识别文字</div>
          <div class="t-v" :class="{ err: v.state === 'error' }">
            {{ v.text || (v.state === 'error' ? (v.err || '语音处理失败') : '暂无识别结果') }}
          </div>
        </div>

        <div class="hint mt-16">
          <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M13 2 4 14h7l-1 8 9-12h-7l1-8Z"/></svg>
          <div>完整链路：设备麦克风录音 → USB / WiFi 回传 16 kHz PCM → 本地离线识别 → 粘贴到 {{ peer }} 当前会话，并按回车发送。</div>
        </div>
      </div>

      <div class="card">
        <div class="card-head">
          <div class="card-title">语音模型与录音</div>
          <div class="spacer"></div>
          <span class="chip" :class="modelState.cls">{{ modelState.text }}</span>
        </div>
        <div class="info-list">
          <div class="info-row"><span class="k">离线识别模型</span><span class="v mono" style="font-size: 11.5px">{{ v.model || '—' }}</span></div>
          <div class="info-row"><span class="k">最近录音时间</span><span class="v">{{ v.wav_mtime ? fmtTime(v.wav_mtime) : '—' }}</span></div>
        </div>

        <div class="mt-12">
          <div class="row mb-12">
            <span class="text-faint" style="font-size: 12px">最近一段录音（last_voice.wav）</span>
            <div class="spacer"></div>
            <button class="btn sm ghost" @click="openRecordings">打开录音目录</button>
          </div>
          <audio v-if="v.wav_mtime" :key="v.wav_mtime" controls preload="none" :src="'/api/audio/last.wav?ts=' + v.wav_mtime"></audio>
          <div v-else class="text-faint" style="font-size: 12px">还没有录音</div>
        </div>
      </div>
    </div>

    <!-- right: text test + workflow -->
    <div class="stack">
      <div class="card">
        <div class="card-head">
          <div class="card-title">文字测试 / 直接发送到 {{ peer }}</div>
        </div>
        <textarea
          v-model="text"
          class="textarea"
          rows="4"
          :placeholder="`输入一段文字，点击下方按钮直接注入 ${peer} 当前窗口…`"
          @keydown.ctrl.enter="submitText"
        ></textarea>
        <div class="row mt-12">
          <label class="switch">
            <input type="checkbox" :checked="settings.auto_send" @change="toggleAutoSend" />
            <span class="track"></span>
            <span>注入后自动按回车发送</span>
          </label>
          <div class="spacer"></div>
          <button class="btn primary" :disabled="state.busy[busyKey] || !text.trim()" @click="submitText">
            <span v-if="state.busy[busyKey]" class="spinner"></span>
            发送到 {{ peer }}
          </button>
        </div>
        <div class="chips mt-12">
          <button v-for="s in suggestions" :key="s" class="chip-btn" @click="useSuggestion(s)">{{ s }}</button>
        </div>
        <div class="hint mt-16">
          <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="9"/><path d="M12 8v.01M11 12h1v4h1"/></svg>
          <div>发送时会短暂把 {{ peer }} 窗口切到前台：直接<b>粘贴到当前会话</b>的输入框 → 回车发送（不会新开会话）。若未开启自动发送，只粘贴不回车，方便你再检查一下。</div>
        </div>
      </div>

      <div class="card">
        <div class="card-head"><div class="card-title">设备端「{{ selfName }}」页操作</div></div>
        <div class="info-list">
          <div class="info-row">
            <span class="k"><span class="keycap">K1</span> 按一下</span>
            <span class="v" v-if="isDoubao">在设备「豆包语音助手」页按 K1 开始录音（最长 60 秒；录音中切走页面会作废本次录音）</span>
            <span class="v" v-else>任意页面按 K1 切到「腾讯语音助手」并开始录音（若当前就在豆包语音助手页，K1 会录音给豆包语音助手）</span>
          </div>
          <div class="info-row"><span class="k"><span class="keycap">K1</span> 再按一下</span><span class="v">结束录音并上传识别，结果发送到 {{ peer }}</span></div>
          <div class="info-row"><span class="k">点击屏幕</span><span class="v">在「{{ selfName }}」页任意位置可开始 / 结束录音</span></div>
          <div class="info-row"><span class="k">错误提示</span><span class="v">说话时间太短、没有检测到声音、未找到{{ isDoubao ? '豆包工作' : '对话' }}窗口等会同步显示在设备与上方状态</span></div>
        </div>
      </div>
    </div>
  </div>
</template>