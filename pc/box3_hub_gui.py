#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
box3_hub_gui.py - BOX3 桌面助手 · 跨平台控制台后端

后端负责串口链路、资源采集、语音识别注入、WorkBuddy 积分签到与固件烧录，
前端是 pc/gui 下的 Vue 3 单页应用（已构建产物由本服务直接托管）。

用法:
    python pc/box3_hub_gui.py                # 启动服务并自动打开控制台窗口
    python pc/box3_hub_gui.py --no-browser   # 仅启动服务（供 Electron / 浏览器访问）
    python pc/box3_hub_gui.py --port 8765    # 指定服务端口
    python pc/box3_hub_gui.py --dev          # 配合 `npm run dev`（Vite 5173）调试前端
"""
import argparse
import base64
import collections
import glob
import json
import mimetypes
import os
import queue
import re
import shutil
import socket
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.request
import webbrowser
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

IS_FROZEN = bool(getattr(sys, "frozen", False))     # PyInstaller one-file / one-dir build
BUNDLE_DIR = getattr(sys, "_MEIPASS", "")
EXE_DIR = os.path.dirname(os.path.abspath(sys.executable)) if IS_FROZEN else \
    os.path.dirname(os.path.abspath(__file__))
# read-only resources live inside the bundle ("pc/gui/dist", "pc/models", ...)
HERE = os.path.join(BUNDLE_DIR, "pc") if IS_FROZEN else EXE_DIR
if HERE not in sys.path:
    sys.path.insert(0, HERE)

def _console_write(stream_name, text):
    """Write to stdout/stderr only when it exists (pythonw / Electron backends have None)."""
    stream = getattr(sys, stream_name, None)
    if stream is None:
        return
    try:
        stream.write(text)
        stream.flush()
    except Exception:
        pass


def _ensure_console_streams():
    """Under pythonw.exe / windowed launchers sys.stdout and sys.stderr are None;
    replace them with a null sink so argparse / help / status prints never crash."""
    for name in ("stdout", "stderr"):
        if getattr(sys, name, None) is None:
            try:
                setattr(sys, name, open(os.devnull, "w", encoding="utf-8", errors="replace"))
            except Exception:
                pass


try:
    import pcmon as pm
except SystemExit as e:                     # pcmon prints a friendly message for missing deps
    _console_write("stderr", str(e) + "\n")
    raise

import platform_compat as pcplat

if pcplat.IS_WIN:
    try:
        import desktop
    except Exception as _e:                     # tray / autostart are optional
        desktop = None
else:
    try:
        import desktop_linux as desktop           # Ubuntu/Linux 监控模式（XDG 自启）
    except Exception as _e:
        desktop = None

try:
    import screen_schedule as ss
except Exception as _e:                     # schedule module ships with the app
    ss = None

try:
    import updater as up
except Exception as _e:                     # auto-updater is optional in dev trees
    up = None

if IS_FROZEN:
    # The one-file EXE must run from any folder, so look for a source tree with
    # firmware/ by walking up from the EXE (dist/BOX3Console/ -> project root).
    # If there is none (standalone distribution), firmware flashing is simply
    # unavailable and PROJECT_ROOT falls back to the EXE's own directory.
    PROJECT_ROOT = EXE_DIR
    _p = EXE_DIR
    for _ in range(4):
        if os.path.isdir(os.path.join(_p, "firmware", "main")):
            PROJECT_ROOT = _p
            break
        _parent = os.path.dirname(_p)
        if _parent == _p:
            break
        _p = _parent
    DATA_DIR = os.path.join(os.environ.get("LOCALAPPDATA") or os.path.expanduser("~"),
                            "BOX3Console")
    # keep the same layout as the source tree for bundled resources
    pm.WB_ORACLE_DIR = os.path.join(HERE, "wb_oracle")
    pm.MODELS_DIR = os.path.join(HERE, "models")
    pm.RECORDINGS_DIR = os.path.join(DATA_DIR, "recordings")
    CACHE_DIR = os.path.join(DATA_DIR, "cache")
else:
    PROJECT_ROOT = os.path.abspath(os.path.join(HERE, ".."))
    if pcplat.IS_LINUX:
        # Linux 遵循 XDG：数据/日志/缓存放到 ~/.local/share/box3-console，
        # 不污染 git 工作区；仓库内 pc/gui/dist 等只读资源位置不变。
        DATA_DIR = os.path.join(
            os.environ.get("XDG_DATA_HOME") or
            os.path.join(os.path.expanduser("~"), ".local", "share"),
            "box3-console")
        CACHE_DIR = os.path.join(DATA_DIR, "cache")
        pm.RECORDINGS_DIR = os.path.join(DATA_DIR, "recordings")
    else:
        DATA_DIR = HERE
        CACHE_DIR = os.path.join(HERE, ".cache")

FW_DIR = os.path.join(PROJECT_ROOT, "firmware")
GUI_DIR = os.path.join(HERE, "gui")
DIST_DIR = os.path.join(GUI_DIR, "dist")
UPLOAD_DIR = os.path.join(CACHE_DIR, "uploads")
PREVIEW_PNG = os.path.join(CACHE_DIR, "preview.png")
APP_VERSION = "1.7.5"
SCREEN_CONFIG = os.path.join(DATA_DIR, "screen_schedule.json")
TAB_LAYOUT_FILE = os.path.join(DATA_DIR, "tab_layout.json")   # 侧边栏页签编排（顺序 / 显示）
CONSOLE_LOG = os.path.join(DATA_DIR, "console.log")   # 运行日志落盘，便于回溯偶发断链
CONSOLE_LOG_MAX = 1024 * 1024
MIN_SLEEP_FW = "1.5.16"     # first firmware with the SLEEP / SLEEP_STATE protocol

for _d in (CACHE_DIR, UPLOAD_DIR, pm.RECORDINGS_DIR):
    os.makedirs(_d, exist_ok=True)

# 设备页索引 -> 名称（与固件 ui_page_t 一致：5 = 豆包签到，6 = 豆包语音助手）
PAGE_NAMES = {0: "电脑监控", 1: "腾讯语音助手", 2: "签腾讯", 3: "无线网络", 4: "硬盘",
              5: "豆包签到", 6: "豆包语音助手"}
KEYS = ("k0", "k1", "k2")

# 控制台侧边栏页签（可编排：顺序 + 显示/隐藏；前端 App.vue 按同一 id 渲染）
CONSOLE_TABS = ("overview", "wifi", "monitor", "voice", "doubao_voice", "wb", "db", "screen", "update", "firmware")


def _sanitize_tabs(order, hidden, base=None):
    """规范化页签编排：order 必须是 CONSOLE_TABS 的全排列；hidden 是其子集，
    且至少保留一个可见页签。非法输入回退默认。
    旧版保存的编排缺少新页签时，按默认顺序插到相邻页签旁边（如 doubao_voice 紧跟 voice）。"""
    base_order = list(base or CONSOLE_TABS)
    seen = []
    if isinstance(order, (list, tuple)):
        for t in order:
            t = str(t)
            if t in CONSOLE_TABS and t not in seen:
                seen.append(t)
    for i, t in enumerate(base_order):
        if t in seen:
            continue
        pos = len(seen)
        for prev in reversed(base_order[:i]):
            if prev in seen:
                pos = seen.index(prev) + 1
                break
        seen.insert(pos, t)
    hide = []
    if isinstance(hidden, (list, tuple)):
        for t in hidden:
            t = str(t)
            if t in CONSOLE_TABS and t not in hide:
                hide.append(t)
    # 至少保留一个页签可见（优先保留 设备概览）
    if len(hide) >= len(seen):
        keep = "overview" if "overview" in seen else seen[0]
        hide = [t for t in hide if t != keep]
    return seen, hide


def _load_tab_layout():
    order, hidden = list(CONSOLE_TABS), []
    try:
        with open(TAB_LAYOUT_FILE, "r", encoding="utf-8") as f:
            d = json.load(f)
        order, hidden = _sanitize_tabs(d.get("tab_order"), d.get("tab_hidden"))
    except Exception:
        pass
    return order, hidden


def _save_tab_layout(order, hidden):
    try:
        os.makedirs(DATA_DIR, exist_ok=True)
        tmp = TAB_LAYOUT_FILE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"tab_order": list(order), "tab_hidden": list(hidden)}, f, ensure_ascii=False)
        os.replace(tmp, TAB_LAYOUT_FILE)
    except Exception:
        pass


# --------------------------------------------------------------------------
# helpers
# --------------------------------------------------------------------------
def _strip_ansi(s):
    return re.sub(r"\x1b\[[0-9;?]*[A-Za-z]", "", s)


def _parse_kv(line, prefix):
    out = {}
    if not line or not line.startswith(prefix):
        return out
    for tok in line[len(prefix):].strip().split():
        if "=" in tok:
            k, v = tok.split("=", 1)
            out[k] = v
    return out


def _as_bool(v, default=False):
    if isinstance(v, bool):
        return v
    if isinstance(v, (int, float)):
        return bool(v)
    if isinstance(v, str):
        return v.strip().lower() in ("1", "true", "yes", "on")
    return default


def _clampf(v, lo, hi, default):
    try:
        x = float(v)
    except (TypeError, ValueError):
        return default
    return lo if x < lo else (hi if x > hi else x)


def find_idf_profile():
    env = os.environ.get("BOX3_IDF_PROFILE")
    if env and os.path.exists(env):
        return env
    if os.name == "nt":
        cands = glob.glob("C:/Espressif/tools/Microsoft.v*.PowerShell_profile.ps1")
        if cands:
            def _ver(p):
                m = re.search(r"Microsoft\.v([0-9]+(?:\.[0-9]+)*)", p.replace("\\", "/"))
                return [int(x) for x in m.group(1).split(".")] if m else [0]
            cands.sort(key=_ver)
            return cands[-1]
        for p in ("C:/esp/v6.1/esp-idf/export.ps1",
                  os.path.expanduser("~/esp/esp-idf/export.ps1")):
            if os.path.exists(p):
                return p
    return None


def firmware_info():
    fw_dir = FW_DIR
    local_version = None
    cmake = os.path.join(fw_dir, "CMakeLists.txt")
    if os.path.isfile(cmake):
        try:
            txt = open(cmake, encoding="utf-8").read()
            m = re.search(r"project\s*\([^)]*VERSION\s+([0-9][0-9A-Za-z.\-+]*)", txt)
            if m:
                local_version = m.group(1)
        except OSError:
            pass
    bin_path = os.path.join(fw_dir, "build", "box3_pc_monitor.bin")
    bin_size = 0
    bin_mtime = 0.0
    if os.path.isfile(bin_path):
        try:
            st = os.stat(bin_path)
            bin_size = st.st_size
            bin_mtime = st.st_mtime
        except OSError:
            pass
    profile = find_idf_profile()
    idf_ok = bool(profile) or bool(shutil.which("idf.py"))
    return {
        "local_version": local_version,
        "fw_dir": fw_dir,
        "dist_dir": DIST_DIR,
        "dist_built": os.path.isfile(os.path.join(DIST_DIR, "index.html")),
        "bin_path": bin_path,
        "bin_exists": bool(bin_size),
        "bin_size": bin_size,
        "bin_mtime": bin_mtime,
        "idf_profile": profile,
        "idf_found": idf_ok,
        "idf_py": shutil.which("idf.py"),
    }


def list_ports():
    out = []
    try:
        for p in pm.list_ports.comports():
            out.append({
                "device": p.device,
                "description": p.description or "",
                "hwid": p.hwid or "",
                "is_box3": bool(p.vid == pm.ESP_VID and p.pid == pm.ESP_PID),
            })
    except Exception:
        pass
    out.sort(key=lambda x: (0 if x["is_box3"] else 1, x["device"]))
    return out


def open_folder(path):
    try:
        os.makedirs(path, exist_ok=True)
        if sys.platform.startswith("win"):
            os.startfile(path)                                # noqa: S606
        elif sys.platform == "darwin":
            subprocess.Popen(["open", path])
        else:
            subprocess.Popen(["xdg-open", path])
        return True
    except Exception:
        return False


# --------------------------------------------------------------------------
# shared state
# --------------------------------------------------------------------------
def _new_voice_state():
    """One voice-assistant UI state (腾讯语音助手 -> voice, 豆包语音助手 -> doubao_voice)."""
    return {
        "state": "idle", "text": "", "err": "",
        "recording": False,
        "asr_available": False, "asr_ready": False, "asr_loading": False,
        "asr_error": "", "model": "", "wav_mtime": 0.0,
    }


class AppState:
    def __init__(self):
        self.lock = threading.RLock()
        self.logs = collections.deque(maxlen=400)
        self.log_seq = 0
        self.settings = {
            "stream": True,
            "interval": 0.5,
            "wb_refresh": 300.0,
            "auto_wb": True,
            "auto_checkin": True,
            "auto_login_update": True,
            "db_refresh": 300.0,
            "auto_db": True,
            "auto_db_checkin": True,
            "auto_send": True,
            "auto_preview": True,
            "preview_interval": 3.0,
        }
        _tab_order, _tab_hidden = _load_tab_layout()
        self.settings["tab_order"] = _tab_order
        self.settings["tab_hidden"] = _tab_hidden
        self.device = {
            "connected": False, "opened": False, "port": None,
            "want_connect": True, "want_port": None,
            "want_kind": "auto", "want_host": None,
            "kind": None, "host": None, "serial_port": None,
            "pong": {}, "ver": {}, "raw_pong": "", "raw_ver": "",
            "wifi_status": {}, "wifi_ts": 0.0,
            "connected_since": 0.0, "last_telemetry_ts": 0.0,
            "sent": 0, "pong_ts": 0.0,
        }
        # LAN discovery (UDP broadcast) + BLE provisioning state
        self.wifi = {"devices": [], "last_scan": 0.0}
        self.ble = {
            "available": None,
            "scanning": False, "clients": [], "last_scan": 0.0, "error": "",
            "aps_busy": False, "aps": [], "aps_ts": 0.0, "aps_error": "", "aps_address": "",
            "busy": False, "phase": "idle", "message": "", "result": None, "ts": 0.0,
            "address": "",
        }
        self.telemetry = {}
        self.telemetry_ts = 0.0
        self.ports = list_ports()
        self.wb = None
        self.wb_loading = False
        self.wb_login = pm.wb_login_info() if pcplat.IS_WIN else {}
        self.wb_login_updating = False
        self.db = None
        self.db_loading = False
        self.voice = _new_voice_state()
        self.doubao_voice = _new_voice_state()
        self.preview = {"data": "", "ts": 0.0, "w": 320, "h": 240}
        self.flash = {
            "busy": False, "status": "idle", "log": [], "last_ok": None,
            "mode": "", "started": 0.0, "finished": 0.0,
        }

    def log(self, msg, level="info"):
        t = time.strftime("%H:%M:%S")
        with self.lock:
            self.logs.append({
                "seq": self.log_seq,
                "t": t,
                "msg": str(msg)[:600],
                "level": level,
            })
            self.log_seq += 1
        _append_log_file("%s [%s] %s" % (time.strftime("%m-%d"), t, str(msg)[:600]))


def _append_log_file(line):
    """Append one line to DATA_DIR/console.log (rotated at ~1 MB); best effort."""
    try:
        if os.path.exists(CONSOLE_LOG) and os.path.getsize(CONSOLE_LOG) > CONSOLE_LOG_MAX:
            try:
                os.replace(CONSOLE_LOG, CONSOLE_LOG + ".1")
            except OSError:
                pass
        with open(CONSOLE_LOG, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception:
        pass


STATE = AppState()


def ulog(msg, level="info"):
    STATE.log(msg, level)
    if sys.stdout is not None:
        try:
            sys.stdout.write("[%s] %s\n" % (time.strftime("%H:%M:%S"), msg))
            sys.stdout.flush()
        except Exception:
            pass


pm._LOG_HOOK = lambda line: STATE.log(line)

STATE.exiting = False           # True only for a real quit (/api/shutdown, tray 退出)
STATE.server_url = ""


# --------------------------------------------------------------------------
# screen-sleep schedule: time ranges / weekdays / Chinese public holidays
# --------------------------------------------------------------------------
def _screen_apply(target, on, reason):
    """ScreenManager callback: push the desired state to device and/or PC."""
    verb = "息屏" if on else "唤醒"
    if target == "device":
        if HUB is None or not HUB.link.is_open():
            return False
        with STATE.lock:
            fw = (STATE.device.get("pong") or {}).get("fw") or \
                 (STATE.device.get("ver") or {}).get("fw") or ""
        if fw and _fw_tuple(fw) < _fw_tuple(MIN_SLEEP_FW):
            return False                 # old firmware ignores SLEEP entirely
        HUB.cmdq.put(("sleep", 1 if on else 0))
        return True
    if target == "monitor":
        if desktop is None or pcplat.is_monitor_only():
            return False
        ok = desktop.set_monitor_power(not on)
        if not ok:
            ulog("电脑显示器%s失败（电源控制不可用）" % verb, "warn")
        return ok
    return False


SCREEN = ss.ScreenManager(SCREEN_CONFIG, _screen_apply, log=ulog) if ss is not None else None
UPDATER = None          # created in main() once the device link getters exist


_last_close_hint = 0.0


def _on_window_closed():
    """GUI X clicked: keep the tray alive and tell the user how to come back."""
    global TRAY_RUNNING, _last_close_hint
    if STATE.exiting:
        return
    now = time.time()
    if now - _last_close_hint < 5.0:      # beacon + window watcher may both fire
        return
    _last_close_hint = now
    if pcplat.is_monitor_only():
        ulog("已关闭控制台页面，后台监控服务继续运行：%s" % (STATE.server_url or ""))
        return
    if desktop is not None:
        if not TRAY_RUNNING:
            TRAY_RUNNING = desktop.start_tray({
                "open": lambda: open_app_window(STATE.server_url),
                "quit": shutdown_server,
                "log": lambda m: ulog(m),
                "data_dir": DATA_DIR,
                "version": APP_VERSION,
            })
        desktop.notify_tray("控制台已最小化到系统托盘，点右下角小图标即可恢复",
                            "BOX3 桌面助手 v%s" % APP_VERSION)
    ulog("已关闭控制台窗口 → 后台服务继续运行（点托盘图标恢复）")


# --------------------------------------------------------------------------
# hub service: serial link + telemetry + voice + workbuddy + flashing
# --------------------------------------------------------------------------
class Hub(threading.Thread):
    def __init__(self, state):
        super().__init__(daemon=True, name="box3-hub")
        self.st = state
        self.stop_evt = threading.Event()
        self.evq = queue.Queue()
        self.cmdq = queue.Queue()
        self.link = pm.Link("", on_event=lambda ev, pl: self.evq.put((ev, pl)))
        self.sampler = None
        self.asr = pm.AsrEngine()
        self.voice = pm.VoiceWorker(self.link, self.asr, auto_send=bool(state.settings.get("auto_send", True)))
        self.wbw = pm.WbWorker(self.link, enabled=True)
        self.dbw = pm.DbWorker(self.link, enabled=True)
        self.flashing = False
        self._next_try = 0.0
        self._shot_busy = False
        self._last_disc = None
        self._last_disc_ts = 0.0
        self._wifi_host = None          # last WiFi IP that answered (auto reconnect hint)
        self._last_discover = 0.0       # throttle for inline UDP discovery
        self._last_wifi_q = 0.0         # last "WIFI" status poll
        self._wb_login_busy = False     # a login-refresh cycle is running
        self._wb_login_stamp = None     # last seen WorkBuddy auth-file stamp
        self._wb_login_last_auto = 0.0  # cooldown for auto login refresh
        self._last_payload = None       # last telemetry payload (keepalive resend)
        self._last_ka = 0.0

        self.voice.on_text = self._on_voice_text
        self.voice.on_state = self._on_voice_state
        self._voice_target = "tencent"   # target of the current/last device recording
        self.wbw.on_result = self._on_wb_result
        self.dbw.on_result = self._on_db_result

    # ---------- callbacks from worker threads ----------
    def _vstate(self, target):
        """State dict for a voice target ('tencent' -> voice, 'doubao' -> doubao_voice)."""
        return self.st.doubao_voice if pm.normalize_voice_target(target) == "doubao" else self.st.voice

    def _on_voice_text(self, target, text):
        with self.st.lock:
            self._vstate(target)["text"] = text

    def _on_voice_state(self, target, state, detail=None):
        with self.st.lock:
            v = self._vstate(target)
            v["state"] = state
            if state == "error":
                v["err"] = detail or "语音处理失败"
            elif state in ("idle", "recording"):
                v["err"] = ""
            wav = os.path.join(pm.RECORDINGS_DIR, "last_voice.wav")
            try:
                wav_mtime = os.path.getmtime(wav)
            except OSError:
                wav_mtime = None
            if wav_mtime is not None:
                self.st.voice["wav_mtime"] = wav_mtime
                self.st.doubao_voice["wav_mtime"] = wav_mtime

    def _on_wb_result(self, snap):
        data = dict(snap)
        data["ts"] = time.time()
        with self.st.lock:
            self.st.wb = data
            self.st.wb_loading = False
        status = str(data.get("status") or "")
        if "过期" in status or "无法读取" in status:
            self._maybe_auto_login_update()

    def _on_db_result(self, snap):
        data = dict(snap)
        data["ts"] = time.time()
        with self.st.lock:
            self.st.db = data
            self.st.db_loading = False

    # ---------- WorkBuddy login-state auto refresh ----------
    def _wb_login_watch_loop(self):
        """Watch the WorkBuddy auth file: on change re-sync credits + device."""
        while not self.stop_evt.is_set():
            try:
                info = pm.wb_login_info()
                with self.st.lock:
                    self.st.wb_login = info
                    auto = bool(self.st.settings.get("auto_login_update", True))
                stamp = info.get("stamp") or ""
                if self._wb_login_stamp is None:
                    self._wb_login_stamp = stamp
                elif stamp != self._wb_login_stamp:
                    self._wb_login_stamp = stamp
                    if info.get("exists"):
                        if auto:
                            ulog("检测到 WorkBuddy 登录信息已更新（%s），自动重新同步积分" % info.get("updated"), "ok")
                            self._wb_request(bool(self.st.settings.get("auto_checkin", True)))
                        else:
                            ulog("检测到 WorkBuddy 登录信息已更新（%s）" % info.get("updated"))
            except Exception:
                pass
            self.stop_evt.wait(3.0)

    def _maybe_auto_login_update(self):
        with self.st.lock:
            auto = bool(self.st.settings.get("auto_login_update", True))
        if not auto or self._wb_login_busy:
            return
        now = time.time()
        if now - self._wb_login_last_auto < 180.0:
            return
        self._wb_login_last_auto = now
        threading.Thread(target=self.wb_login_update, args=(True, True), daemon=True).start()

    def wb_login_update(self, auto=False, open_client=True):
        """Update WorkBuddy login info: re-read, or launch client to refresh token."""
        with self.st.lock:
            if self._wb_login_busy:
                return {"ok": True, "busy": True}
            self._wb_login_busy = True
            self.st.wb_login_updating = True
        try:
            ulog("正在更新 WorkBuddy 登录信息%s…" % ("（自动）" if auto else ""))
            res = pm.wb_refresh_login(open_client=open_client, wait_s=30.0,
                                      log=lambda m: ulog(m), should_stop=self.stop_evt.is_set)
            info = pm.wb_login_info()
            with self.st.lock:
                self.st.wb_login = info
                self._wb_login_stamp = info.get("stamp") or ""
            if res.get("ok"):
                ulog("WorkBuddy 登录信息已更新：%s" % (res.get("detail") or ""), "ok")
                self._wb_request(bool(self.st.settings.get("auto_checkin", True)))
            else:
                ulog("WorkBuddy 登录信息不可用：%s" % (res.get("detail") or ""), "warn")
            return res
        except Exception as e:
            ulog("更新 WorkBuddy 登录信息失败: %s" % e, "error")
            return {"ok": False, "detail": str(e)}
        finally:
            with self.st.lock:
                self._wb_login_busy = False
                self.st.wb_login_updating = False

    # ---------- lifecycle ----------
    def run(self):
        try:
            self.sampler = pm.Sampler()
        except Exception as e:
            ulog("资源采集初始化失败: %s" % e, "error")
        self._init_asr()
        if pcplat.IS_WIN:
            threading.Thread(target=self._wb_login_watch_loop, daemon=True, name="wb-login-watch").start()

        last_tele = 0.0
        last_ka = 0.0
        last_wb = 0.0
        last_db = 0.0
        last_preview = 0.0
        last_ping = 0.0
        while not self.stop_evt.is_set():
            now = time.time()
            # 截图进行中不发别的协议行（PING/WIFI/PAGE 等的回包会打乱 SHOT 二进制帧）
            if not self._shot_busy:
                self._drain_cmds(now)

            if self.flashing:
                time.sleep(0.05)
                continue

            with self.st.lock:
                want = self.st.device["want_connect"]
                settings = dict(self.st.settings)
                was_connected = bool(self.st.device["connected"])

            # 读线程已停止（USB 拔出 / 设备重启 / 驱动错误）：先记录真实原因再重连
            if not self.link.is_open() and was_connected:
                self._mark_disc("设备连接已断开（%s），正在重连…"
                                % (self.link.last_error or "读取线程已停止"))

            if want and not self.link.is_open() and now >= self._next_try:
                self._try_connect()
                self._next_try = time.time() + 1.5

            self._dispatch_events()

            connected = self.link.is_open() and self.st.device["connected"]
            if connected:
                # 链路看门狗：PING 每 2.5s 一次，8s 没收到任何字节即判定静默断开
                if now - self.link.last_rx_ts > 8.0:
                    self._mark_disc("设备 %d 秒无响应（链路静默断开），正在重连…"
                                    % int(now - self.link.last_rx_ts), force=True)
                    try:
                        self.link.close()
                    except Exception:
                        pass
                    self._last_payload = None
                    self._next_try = 0.0
                    last_tele = last_ka = 0.0
                    time.sleep(0.05)
                    continue

                iv = max(0.2, float(settings["interval"]))
                if settings["stream"] and self.sampler is not None and now - last_tele >= iv:
                    last_tele = now
                    self._send_telemetry()
                elif (self.sampler is not None and iv > 2.0
                        and now - last_ka >= 2.0 and self._last_payload):
                    # 采样间隔大于旧固件 3.5s 链路超时：补发上一帧保活，避免设备误判断链
                    last_ka = now
                    self._send_telemetry(reuse=True)

                if pcplat.IS_WIN and settings["auto_wb"] and now - last_wb >= float(settings["wb_refresh"]):
                    last_wb = now
                    self._wb_request(bool(settings["auto_checkin"]))

                if pcplat.IS_WIN and settings.get("auto_db", True) and now - last_db >= float(settings.get("db_refresh", 300.0)):
                    last_db = now
                    self._db_request(bool(settings.get("auto_db_checkin", True)))

                # 自动预览放后台线程截图，绝不阻塞遥测推送
                if (settings["auto_preview"] and not (self.st.voice["recording"] or self.st.doubao_voice["recording"])
                        and now - last_preview >= float(settings["preview_interval"])):
                    last_preview = now
                    self.request_shot(quiet=True)

                # WiFi / BLE 状态轮询（串口和 WiFi 两种连接都能查询设备自身状态）
                if not self._shot_busy and now - self._last_wifi_q >= 2.0:
                    self._last_wifi_q = now
                    try:
                        self.link.send(b"WIFI\n")
                    except Exception:
                        pass

                # 轻量心跳：定期刷新当前页面 / 固件状态（PONG 事件由 reader 线程解析）
                if not self._shot_busy and now - last_ping >= 2.5:
                    last_ping = now
                    try:
                        self.link.send(b"PING\n")
                    except Exception:
                        pass

            time.sleep(0.04)

    def stop(self):
        self.stop_evt.set()
        try:
            self.link.close()
        except Exception:
            pass

    # ---------- connection ----------
    def _auto_port(self):
        cands = pm.list_candidate_ports()
        if not cands:
            return None
        cands.sort(key=lambda p: (0 if "MI_00" in (p.hwid or "").upper() else 1, p.device))
        return cands[0].device

    def _mark_disc(self, reason, force=False):
        with self.st.lock:
            was = self.st.device["connected"]
            self.st.device["connected"] = False
            self.st.device["opened"] = False
        now = time.time()
        if force or was or reason != self._last_disc or now - self._last_disc_ts > 20:
            self._last_disc = reason
            self._last_disc_ts = now
            ulog(reason, "warn" if was else "info")

    def _discover_inline(self, timeout=0.9):
        """UDP broadcast discovery; updates st.wifi['devices'] and returns the list."""
        try:
            devs = pm.discover_boxes(timeout=timeout)
        except Exception:
            devs = []
        with self.st.lock:
            self.st.wifi["devices"] = devs
            self.st.wifi["last_scan"] = time.time()
        return devs

    def _resolve_wifi_host(self, host=None):
        """Pick the WiFi IP to try: explicit host > last known > discovered."""
        if host:
            return host
        if self._wifi_host:
            return self._wifi_host
        with self.st.lock:
            devs = list(self.st.wifi.get("devices") or [])
        if not devs and time.time() - self._last_discover > 4.0:
            self._last_discover = time.time()
            devs = self._discover_inline(timeout=0.9)
        for dv in devs:
            ip = dv.get("ip")
            if ip:
                return ip
        return None

    def _open_link(self, kind, target):
        """Open the transport (wifi/serial) and validate with PING + VER; raises on failure."""
        self.link.close()
        if kind == "wifi":
            self.link.kind = "wifi"
            self.link.host = target
            self.link.port = target
        else:
            self.link.kind = "serial"
            self.link.host = None
            self.link.port = target
        self.link.open()
        pong = self.link.ping(1.8)
        if not pong:
            raise IOError("设备未响应 PING（固件未运行或正在启动）")
        ver = self.link.query_ver(1.2)
        return pong, ver

    def _try_connect(self, port_sel=None):
        with self.st.lock:
            d = self.st.device
            want_kind = d.get("want_kind") or "auto"
            want_host = d.get("want_host") or None
            if port_sel is None:
                port_sel = d.get("want_port") or None

        attempts = []                                 # [(kind, target), ...] in priority order
        if want_kind in ("wifi", "auto"):
            host = self._resolve_wifi_host(want_host)
            if host:
                attempts.append(("wifi", host))
        if want_kind in ("serial", "auto"):
            sp = port_sel or self._auto_port()
            if sp:
                attempts.append(("serial", sp))

        if not attempts:
            if want_kind == "wifi":
                self._mark_disc("未发现局域网内的 BOX3（请确认设备已连 WiFi 且与本机同一网段，或改用蓝牙配网 / USB）")
            else:
                self._mark_disc("未找到 BOX3：局域网未发现已联网设备，也未找到 USB 串口（VID 303A / PID 1001）")
            return

        reasons = []
        for kind, target in attempts:
            label = ("%s:%d" % (target, pm.BOX3_TCP_PORT)) if kind == "wifi" else target
            try:
                pong, ver = self._open_link(kind, target)
            except Exception as e:
                reasons.append("%s %s" % ("WiFi" if kind == "wifi" else "串口", e or e.__class__.__name__))
                if kind == "wifi":
                    self._wifi_host = None            # force rediscovery on next round
                try:
                    self.link.close()
                except Exception:
                    pass
                continue

            with self.st.lock:
                d = self.st.device
                d.update({
                    "connected": True, "opened": True, "port": label, "kind": kind,
                    "host": target if kind == "wifi" else None,
                    "connected_since": time.time(),
                    "raw_pong": pong, "pong": _parse_kv(pong, "PONG"),
                    "sent": 0, "pong_ts": time.time(),
                })
                if kind == "serial":
                    d["serial_port"] = target
                else:
                    self._wifi_host = target
                if ver:
                    d["raw_ver"] = ver
                    d["ver"] = _parse_kv(ver, "VER")
                self._last_payload = None
                self.st.wb_loading = False
                self.st.db_loading = False
            how = "WiFi" if kind == "wifi" else "USB 串口"
            ulog("已连接（%s）%s · %s" % (how, label, pong), "ok")
            if ver:
                ulog("设备固件: %s" % ver)
            self._last_disc = None
            self._last_wifi_q = 0.0
            # 连上后立即刷新 WiFi 状态并请求一次积分/签到快照（WbWorker 自带去重锁）
            try:
                self.link.send(b"WIFI\n")
            except Exception:
                pass
            self._wb_request(bool(self.st.settings["auto_checkin"]))
            self._db_request(bool(self.st.settings.get("auto_db_checkin", True)))
            return

        try:
            self.link.close()
        except Exception:
            pass
        self._mark_disc("连接 BOX3 失败 — " + "；".join(reasons))
        self._next_try = time.time() + 1.2

    # ---------- data paths ----------
    def _send_telemetry(self, reuse=False):
        try:
            if reuse and self._last_payload:
                payload, d = self._last_payload, None
            else:
                d = self.sampler.sample()
                payload = (json.dumps(d, separators=(",", ":"), ensure_ascii=False) + "\n").encode("utf-8")
                self._last_payload = payload
            self.link.send(payload)
            ts = time.time()
            with self.st.lock:
                if d is not None:
                    self.st.telemetry = d
                    self.st.telemetry_ts = ts
                self.st.device["last_telemetry_ts"] = ts
                self.st.device["sent"] += 1
        except Exception as e:
            try:
                self.link.close()
            except Exception:
                pass
            self._last_payload = None
            self._mark_disc("链路写入失败，正在重连: %s" % e, force=True)
            self._next_try = 0.0

    def _wb_request(self, checkin):
        with self.st.lock:
            self.st.wb_loading = True
        if self.wbw._busy.locked():           # 已有一轮查询在进行，不重复排队
            return
        self.wbw.request(auto_checkin=checkin)
        ulog("正在查询 WorkBuddy 积分%s..." % ("并自动签到" if checkin else "（仅查询）"))

    def _db_request(self, checkin):
        with self.st.lock:
            self.st.db_loading = True
        if self.dbw._busy.locked():            # 已有一轮查询在进行，不重复排队
            return
        self.dbw.request(auto_checkin=checkin)
        ulog("正在查询豆包工作额度%s..." % ("并自动签到" if checkin else "（仅查询）"))

    def _db_refresh_offline(self, checkin):
        """设备未连接时也能从控制台手动刷新豆包签到（结果留在控制台状态里）。"""
        with self.st.lock:
            self.st.db_loading = True
        snap = pm.db_snapshot(do_checkin=checkin)
        self._on_db_result(snap)
        if self.link.is_open():
            try:
                self.link.send_line("DB " + json.dumps(snap, ensure_ascii=False, separators=(",", ":")))
            except Exception:
                pass
        if snap.get("valid"):
            ulog("豆包工作: %s | 可用 %d 点（套餐 %d + 赠送 %d）| 累计 %d 点 | 每日 +%d" %
                 (snap.get("status"), snap.get("total", 0), snap.get("plan", 0),
                  snap.get("gift", 0), snap.get("earned", 0), snap.get("daily", 0)), "ok")
        elif snap.get("status"):
            ulog("豆包签到未成功: %s" % snap.get("status"), "warn")

    def _init_asr(self):
        if not pcplat.IS_WIN:
            # Linux 监控模式：不加载离线语音模型，也不做窗口注入
            with self.st.lock:
                for v in (self.st.voice, self.st.doubao_voice):
                    v.update({"asr_available": False, "asr_ready": False,
                              "asr_loading": False, "asr_error": "Linux 监控模式不支持语音助手"})
            return
        avail = self.asr.available()
        model_name = os.path.basename(os.path.dirname(self.asr.info["model"])) if avail else ""
        with self.st.lock:
            for v in (self.st.voice, self.st.doubao_voice):
                v["asr_available"] = avail
                v["model"] = model_name
                v["asr_loading"] = bool(avail)
                v["asr_ready"] = False
                v["asr_error"] = "" if avail else "未找到离线语音模型（pc/models）"

        if not avail:
            ulog("未找到离线语音模型（%s），语音功能不可用" % pm.MODELS_DIR, "warn")
            return

        def _load():
            ok = self.asr.load()
            with self.st.lock:
                for v in (self.st.voice, self.st.doubao_voice):
                    v["asr_loading"] = False
                    v["asr_ready"] = bool(ok)
                    if not ok:
                        v["asr_error"] = self.asr.error or "模型加载失败"

        threading.Thread(target=_load, daemon=True).start()

    # ---------- link events ----------
    def _dispatch_events(self):
        while True:
            try:
                ev, pl = self.evq.get_nowait()
            except queue.Empty:
                break
            if ev == "pong":
                with self.st.lock:
                    self.st.device["raw_pong"] = pl
                    self.st.device["pong"] = _parse_kv(pl, "PONG")
                    self.st.device["pong_ts"] = time.time()
            elif ev == "ver":
                with self.st.lock:
                    self.st.device["raw_ver"] = pl
                    self.st.device["ver"] = _parse_kv(pl, "VER")
            elif ev == "wifi":
                kv = pm.parse_kv(pl, "WIFI")
                with self.st.lock:
                    self.st.device["wifi_status"] = kv
                    self.st.device["wifi_ts"] = time.time()
            elif ev == "sleep_state":
                if SCREEN is not None:
                    on = str(pl).strip().split()[-1] == "1"
                    SCREEN.on_device_report(on)
            elif ev == "wb_req":
                if not pcplat.IS_WIN:
                    continue
                with self.st.lock:
                    checkin = bool(self.st.settings["auto_checkin"])
                self._wb_request(checkin)
            elif ev == "db_req":
                if not pcplat.IS_WIN:
                    continue
                with self.st.lock:
                    checkin = bool(self.st.settings.get("auto_db_checkin", True))
                self._db_request(checkin)
            elif ev == "voice_start":
                if not pcplat.IS_WIN:
                    continue
                target = pm.normalize_voice_target(pl)
                self._voice_target = target
                with self.st.lock:
                    v = self._vstate(target)
                    v.update({"recording": True, "state": "recording", "text": "", "err": ""})
                ulog("[设备] 开始录音（%s）…" % pm.voice_target_label(target))
            elif ev == "voice_cancel":
                if not pcplat.IS_WIN:
                    continue
                target = self._voice_target
                with self.st.lock:
                    v = self._vstate(target)
                    v.update({"recording": False, "state": "idle", "text": "", "err": ""})
                ulog("[设备] 已取消本次录音（已离开%s页）" % ("豆包语音助手" if target == "doubao" else "腾讯语音助手"))
            elif ev == "voice_end":
                if not pcplat.IS_WIN:
                    try:
                        self.link.send_line("VOICE_ERR Linux 监控模式不支持语音助手")
                    except Exception:
                        pass
                    continue
                target = self._voice_target
                with self.st.lock:
                    self._vstate(target)["recording"] = False
                dur = len(pl) / 2.0 / pm.SAMPLE_RATE
                ulog("[设备] 录音结束（%.1f 秒，%s），开始识别…" % (dur, pm.voice_target_label(target)))
                self.voice.submit(pl, target)

    # ---------- screenshot ----------
    def request_shot(self, quiet=False):
        """Queue a screenshot on a worker thread; never blocks the telemetry loop."""
        if not self.link.is_open():
            if not quiet:
                ulog("尚未连接设备，无法截图", "warn")
            return False
        with self.st.lock:
            recording = self.st.voice["recording"] or self.st.doubao_voice["recording"]
        if recording:
            if not quiet:
                ulog("录音进行中，暂不截图", "warn")
            return False
        if self._shot_busy:
            return False
        self._shot_busy = True
        threading.Thread(target=self._do_shot, args=(quiet,), daemon=True, name="shot").start()
        return True

    def _do_shot(self, quiet=False):
        def _on_retry(attempt, got, expect):
            ulog("截图第 %d 次收到 %d/%d 字节（USB 尾包丢失），正在重新请求…" % (attempt, got, expect), "warn")
        try:
            with self.link.paused() as ser:
                w, h = pm.take_screenshot(ser, PREVIEW_PNG, on_retry=_on_retry)
            self.link.last_rx_ts = time.time()      # 截图直读绕过 reader，刷新链路看门狗
            # 停靠读取期间可能截断了音频/行缓冲，重置解析状态
            self.link._linebuf.clear()
            self.link._audio_remaining = 0
            with open(PREVIEW_PNG, "rb") as f:
                png = f.read()
            with self.st.lock:
                self.st.preview = {
                    "data": "data:image/png;base64," + base64.b64encode(png).decode("ascii"),
                    "ts": time.time(), "w": w, "h": h,
                }
            if not quiet:
                ulog("屏幕截图已更新（%dx%d）" % (w, h))
        except Exception as e:
            if getattr(e, "desync", False):
                # 像素收了一半断流：串口上残留半帧，必须重连才能重新对齐行协议
                self.link.last_error = "截图数据中断（%s）" % e
                self.link.failed = True
                if not quiet:
                    ulog("截图中断: %s，正在重连以恢复数据流" % e, "warn")
            elif not quiet:
                ulog("截图失败: %s" % e, "warn")
        finally:
            self._shot_busy = False

    # ---------- say / voice injection ----------
    def _say(self, text, auto_send, target="tencent"):
        text = (text or "").strip()
        if not text:
            return
        target = pm.normalize_voice_target(target)
        label = pm.voice_target_label(target)
        if not pcplat.IS_WIN:
            with self.st.lock:
                v = self._vstate(target)
                v.update({"text": text, "state": "error", "err": "Linux 监控模式不支持语音助手"})
            ulog("发送失败（%s）: Linux 监控模式不支持语音助手" % label, "warn")
            return
        with self.st.lock:
            v = self._vstate(target)
            v["text"] = text
            v["state"] = "sending"
            v["err"] = ""
        ulog("发送文字到 %s: %s" % (label, text))
        try:
            pm.inject_to_app(text, target=target, auto_send=bool(auto_send))
            with self.st.lock:
                self._vstate(target)["state"] = "sent"
            ulog("已注入 %s%s" % (label, "" if auto_send else "（仅粘贴，未回车）"), "ok")
        except Exception as e:
            msg = pm._voice_err_zh(e)
            with self.st.lock:
                v = self._vstate(target)
                v["state"] = "error"
                v["err"] = msg
            ulog("发送失败（%s）: %s（%s）" % (label, msg, e), "error")

    # ---------- commands ----------
    def _drain_cmds(self, now):
        while True:
            try:
                cmd = self.cmdq.get_nowait()
            except queue.Empty:
                break
            kind = cmd[0]
            try:
                if kind == "reconnect":
                    self.link.close()
                    with self.st.lock:
                        self.st.device["connected"] = False
                        self.st.device["opened"] = False
                    self._next_try = 0.0
                elif kind == "disconnect":
                    self.link.close()
                    self._mark_disc("已断开设备连接", force=True)
                elif kind == "page":
                    if self.link.is_open():
                        p = int(cmd[1])
                        self.link.send_line("PAGE %d" % p)
                        ulog("切换设备页面 → %s" % PAGE_NAMES.get(p, p))
                    else:
                        ulog("尚未连接设备", "warn")
                elif kind == "key":
                    if self.link.is_open():
                        self.link.send_line("KEY %s" % cmd[1])
                        ulog("模拟按键 %s" % cmd[1].upper())
                    else:
                        ulog("尚未连接设备", "warn")
                elif kind == "sleep":
                    if self.link.is_open():
                        self.link.send_line("SLEEP %d" % int(cmd[1]))
                    else:
                        ulog("设备未连接，息屏命令已排队丢弃", "warn")
                elif kind == "wifi_scan":
                    if self.link.is_open() and self.link.wifi_scan():
                        ulog("已请求设备重新扫描周边 WiFi")
                    else:
                        ulog("尚未连接设备", "warn")
                elif kind == "wifi_query":
                    if self.link.is_open():
                        w = self.link.query_wifi(1.0)
                        if w:
                            with self.st.lock:
                                self.st.device["wifi_status"] = w
                                self.st.device["wifi_ts"] = time.time()
                elif kind == "ping":
                    if self.link.is_open():
                        pong = self.link.ping(1.5)
                        ver = self.link.query_ver(1.2)
                        if pong:
                            with self.st.lock:
                                self.st.device["raw_pong"] = pong
                                self.st.device["pong"] = _parse_kv(pong, "PONG")
                                self.st.device["pong_ts"] = time.time()
                                if ver:
                                    self.st.device["raw_ver"] = ver
                                    self.st.device["ver"] = _parse_kv(ver, "VER")
                            ulog("设备信息已刷新: %s" % pong, "ok")
                        else:
                            ulog("设备未响应 PING", "warn")
                    else:
                        ulog("尚未连接设备", "warn")
                elif kind == "wb_refresh":
                    if self.link.is_open():
                        self._wb_request(bool(cmd[1]))
                    else:
                        threading.Thread(target=self._wb_refresh_offline, args=(bool(cmd[1]),), daemon=True).start()
                elif kind == "db_refresh":
                    if self.link.is_open():
                        self._db_request(bool(cmd[1]))
                    else:
                        threading.Thread(target=self._db_refresh_offline, args=(bool(cmd[1]),), daemon=True).start()
                elif kind == "say":
                    target = cmd[3] if len(cmd) > 3 else "tencent"
                    threading.Thread(target=self._say, args=(cmd[1], cmd[2], target), daemon=True).start()
                elif kind == "shot":
                    self.request_shot(quiet=False)
                elif kind == "settings":
                    with self.st.lock:
                        self.st.settings.update(cmd[1])
                    if "auto_send" in cmd[1]:
                        self.voice.auto_send = bool(cmd[1]["auto_send"])
                elif kind == "flash":
                    self._start_flash(cmd[1])
                elif kind == "clear_flash_log":
                    with self.st.lock:
                        self.st.flash["log"] = []
            except Exception as e:
                ulog("命令执行失败(%s): %s" % (kind, e), "error")

    def _wb_refresh_offline(self, checkin):
        """Allow refreshing credits from the GUI even before the device is connected."""
        with self.st.lock:
            self.st.wb_loading = True
        try:
            snap = pm.wb_snapshot(do_checkin=checkin)
        except Exception as e:
            snap = pm._wb_err_snapshot("登录已过期" if getattr(e, "login", False) else
                                       (str(e) or "查询失败")[:16])
            ulog("WorkBuddy 查询失败: %s%s" % (e, (" · " + e.detail) if getattr(e, "detail", "") else ""), "warn")
        self._on_wb_result(snap)
        if self.link.is_open():
            try:
                self.link.send_line("WB " + json.dumps(snap, ensure_ascii=False, separators=(",", ":")))
            except Exception:
                pass
        if snap.get("valid"):
            ulog("WorkBuddy: %s | 余额 %.2f / %.0f | 连续 %d 天" %
                 (snap["status"], snap["bal"], snap["tot"], snap["streak"]), "ok")

    # ---------- BLE WiFi provisioning (runs in worker threads) ----------
    def do_discover(self, timeout=1.5):
        """UDP broadcast discovery on demand (called from REST handler thread)."""
        try:
            devs = pm.discover_boxes(timeout=timeout)
        except Exception as e:
            devs = []
            ulog("局域网发现失败: %s" % e, "warn")
        with self.st.lock:
            self.st.wifi["devices"] = devs
            self.st.wifi["last_scan"] = time.time()
        if devs:
            for dv in devs:
                if not self._wifi_host and dv.get("ip"):
                    self._wifi_host = dv["ip"]
            ulog("局域网发现 %d 台 BOX3: %s" % (len(devs), ", ".join(
                "%s(%s)" % (dv.get("name") or "BOX3", dv.get("ip")) for dv in devs)), "ok")
        else:
            ulog("局域网未发现 BOX3（设备需已连上 WiFi 并与本机在同一局域网）", "warn")
        return devs

    def ble_scan(self):
        with self.st.lock:
            b = self.st.ble
            if b["scanning"] or b["busy"]:
                return False
            b["scanning"] = True
            b["error"] = ""
        ulog("正在扫描 BLE 蓝牙配网设备…")

        def _run():
            try:
                import box3_ble
                res = box3_ble.scan_boxes_sync(5.0)
                with self.st.lock:
                    self.st.ble.update({"clients": res, "last_scan": time.time(),
                                        "scanning": False, "available": True})
                if res:
                    ulog("发现蓝牙配网设备: %s" % ", ".join("%s (%s)" % (x["name"], x["address"]) for x in res))
                else:
                    ulog("未发现 BOX3 蓝牙配网设备（设备名 BOX3-*，请确认设备已上电）", "warn")
            except Exception as e:
                with self.st.lock:
                    self.st.ble.update({"scanning": False, "error": str(e), "available": False})
                ulog("蓝牙扫描失败: %s" % e, "error")
        threading.Thread(target=_run, daemon=True).start()
        return True

    def ble_aps(self, address=None):
        with self.st.lock:
            b = self.st.ble
            if b["aps_busy"] or b["busy"] or b["scanning"]:
                return False
            b.update({"aps_busy": True, "aps": [], "aps_error": "",
                      "aps_address": address or ""})
        ulog("正在通过蓝牙读取设备可扫描到的 WiFi 列表…")

        def _run():
            try:
                import box3_ble
                aps = box3_ble.list_aps_sync(address or None, 14.0)
                clean = [[str(a[0]), int(a[1]), bool(a[2])] for a in aps if a and a[0]]
                with self.st.lock:
                    self.st.ble.update({"aps": clean, "aps_busy": False, "aps_ts": time.time()})
                ulog("设备周边 WiFi 扫描完成，共 %d 个" % len(clean))
            except Exception as e:
                with self.st.lock:
                    self.st.ble.update({"aps_busy": False, "aps_error": str(e)})
                ulog("读取设备 WiFi 列表失败: %s" % e, "warn")
        threading.Thread(target=_run, daemon=True).start()
        return True

    def ble_provision(self, address, ssid, password):
        with self.st.lock:
            b = self.st.ble
            if b["busy"] or b["scanning"]:
                return False
            b.update({"busy": True, "phase": "starting", "message": "准备蓝牙配网…",
                      "error": "", "result": None, "address": address or "", "ts": time.time()})
        ulog("开始蓝牙配网: %s → %s" % (ssid, address or "自动选择 BOX3 设备"))

        def _prog(phase, msg):
            with self.st.lock:
                self.st.ble.update({"phase": phase, "message": msg})

        def _run():
            try:
                import box3_ble
                info = box3_ble.provision_sync(ssid, password, address or None, 40.0, progress=_prog)
                with self.st.lock:
                    self.st.ble.update({
                        "busy": False, "phase": "done", "result": info, "ts": time.time(),
                        "message": "已连接 %s，设备 IP %s" % (info.get("ssid"), info.get("ip")),
                    })
                    if info.get("ip") and info.get("ip") != "0.0.0.0":
                        self._wifi_host = info["ip"]
                self._next_try = 0.0
                ulog("蓝牙配网成功: 设备已连接 %s，IP %s" % (info.get("ssid"), info.get("ip")), "ok")
                # 若当前没有可用链路，立刻尝试用新 IP 建立 WiFi 连接
                if not self.link.is_open():
                    self.cmdq.put(("reconnect",))
            except Exception as e:
                with self.st.lock:
                    self.st.ble.update({"busy": False, "phase": "error", "message": str(e),
                                        "error": str(e), "ts": time.time()})
                ulog("蓝牙配网失败: %s" % e, "error")
        threading.Thread(target=_run, daemon=True).start()
        return True

    def ble_forget(self, address=None):
        with self.st.lock:
            b = self.st.ble
            if b["busy"] or b["scanning"]:
                return False
            b.update({"busy": True, "phase": "forget", "message": "正在清除设备保存的 WiFi…",
                      "error": "", "ts": time.time(), "address": address or ""})

        def _run():
            try:
                import box3_ble
                info = box3_ble.forget_sync(address or None)
                with self.st.lock:
                    self.st.ble.update({"busy": False, "phase": "idle", "result": info,
                                        "message": "设备已清除保存的 WiFi 配置", "ts": time.time()})
                ulog("已通过蓝牙清除设备的 WiFi 配置", "ok")
            except Exception as e:
                with self.st.lock:
                    self.st.ble.update({"busy": False, "phase": "error", "message": str(e),
                                        "error": str(e), "ts": time.time()})
                ulog("清除 WiFi 配置失败: %s" % e, "error")
        threading.Thread(target=_run, daemon=True).start()
        return True

    # ---------- firmware flashing ----------
    def _flash_log(self, line):
        with self.st.lock:
            log = self.st.flash["log"]
            log.append(line)
            if len(log) > 500:
                del log[:len(log) - 500]

    def _flash_status(self, text):
        with self.st.lock:
            self.st.flash["status"] = text

    def _build_flash_cmd(self, mode, port, opts):
        fw_dir = FW_DIR
        if not os.path.isdir(fw_dir):
            # 独立 EXE 单独放在桌面等无 firmware/ 目录的位置：烧录工作目录回落到数据目录
            fw_dir = DATA_DIR
        if mode == "bin":
            bpath = os.path.abspath(opts.get("bin_path") or "")
            offset = str(opts.get("offset") or "0x0")
            if not os.path.isfile(bpath):
                return None, "固件文件不存在: %s" % bpath
            if not re.match(r"^0x[0-9a-fA-F]+$", offset):
                return None, "烧录地址格式错误: %s" % offset
            py_task = ('python -m esptool --chip esp32s3 -p %s -b 460800 '
                       '--before default_reset --after hard_reset write_flash %s "%s"'
                       % (port, offset, bpath))
        elif mode == "build":
            py_task = "idf.py build"
        elif mode == "flash":
            py_task = "idf.py -p %s flash" % port
        else:  # build_flash
            mode = "build_flash"
            py_task = "idf.py -p %s build flash" % port

        if os.name == "nt":
            profile = find_idf_profile()
            if profile:
                script = (
                    "$ErrorActionPreference='Continue'; "
                    "$env:PYTHONIOENCODING='utf-8'; "
                    ". '%s'; "
                    "Set-Location -LiteralPath '%s'; "
                    "%s; exit $LASTEXITCODE"
                    % (profile.replace("'", "''"), fw_dir.replace("'", "''"), py_task)
                )
                return ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass",
                        "-Command", script], None
        if shutil.which("idf.py"):
            if mode == "bin":
                bpath = os.path.abspath(opts.get("bin_path") or "")
                offset = str(opts.get("offset") or "0x0")
                return ["python", "-m", "esptool", "--chip", "esp32s3", "-p", port,
                        "-b", "460800", "--before", "default_reset", "--after", "hard_reset",
                        "write_flash", offset, bpath], None
            args = ["idf.py"] + (["-p", port] if mode in ("flash", "build_flash") else [])
            if mode == "build_flash":
                args += ["build", "flash"]
            elif mode == "flash":
                args += ["flash"]
            else:
                args += ["build"]
            return args, None
        # 独立 EXE：用打包进来的 esptool 刷写应用固件，不依赖本机 ESP-IDF
        if mode == "bin" and IS_FROZEN:
            bpath = os.path.abspath(opts.get("bin_path") or "")
            offset = str(opts.get("offset") or "0x0")
            return [sys.executable, "--esptool", "--chip", "esp32s3", "-p", port,
                    "-b", "460800", "--before", "default_reset", "--after", "hard_reset",
                    "write_flash", offset, bpath], None
        if mode == "bin":
            bpath = os.path.abspath(opts.get("bin_path") or "")
            offset = str(opts.get("offset") or "0x0")
            return [sys.executable, "-m", "esptool", "--chip", "esp32s3", "-p", port,
                    "-b", "460800", "--before", "default_reset", "--after", "hard_reset",
                    "write_flash", offset, bpath], None
        return None, ("未找到 ESP-IDF 环境：请安装 ESP-IDF 或设置 BOX3_IDF_PROFILE 指向 "
                      "PowerShell 配置文件（当前仅在已激活 ESP-IDF 的终端或 Windows 默认安装路径下可直接烧录）")

    def _start_flash(self, opts):
        if self.flashing:
            ulog("已有烧录任务在运行，请稍候", "warn")
            return
        mode = opts.get("mode") or "build_flash"
        if mode not in ("build_flash", "flash", "build", "bin"):
            ulog("未知烧录模式: %s" % mode, "error")
            return
        with self.st.lock:
            d = self.st.device
            # 烧录只能走 USB 串口：WiFi 连接的 device["port"] 是 "ip:8266"，不能当串口用
            port = (opts.get("port") or d.get("serial_port")
                    or (d.get("port") if d.get("kind") == "serial" else None)
                    or d.get("want_port"))
        if not port:
            port = self._auto_port()
        if mode in ("build_flash", "flash", "bin") and not port:
            ulog("烧录失败: 未找到可用串口，请先连接 BOX3", "error")
            return
        cmd, err = self._build_flash_cmd(mode, port, opts)
        if err:
            ulog("烧录失败: %s" % err, "error")
            with self.st.lock:
                self.st.flash.update({"busy": False, "status": "failed", "last_ok": False})
            return

        self.flashing = True
        try:
            self.link.close()
        except Exception:
            pass
        with self.st.lock:
            self.st.device["connected"] = False
            self.st.device["opened"] = False
            self.st.flash = {
                "busy": True, "status": "准备中…", "log": [], "last_ok": None,
                "mode": mode, "started": time.time(), "finished": 0.0,
            }
        label = {"build_flash": "编译并烧录固件", "flash": "烧录已编译固件",
                 "build": "仅编译固件", "bin": "烧录自定义固件"}[mode]
        ulog("%s（串口 %s）…" % (label, port or "-"))
        threading.Thread(target=self._flash_worker, args=(cmd, mode, port), daemon=True).start()

    def _flash_worker(self, cmd, mode, port):
        ok = False
        flashed = False
        try:
            flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0
            # 从 Git Bash 等 MSYS 环境启动时，MSYSTEM 等变量会让 ESP-IDF 误判为 MSys 并直接退出，
            # 这里清理掉，保证无论从哪里启动控制台都能正常编译/烧录。
            env = os.environ.copy()
            for k in list(env.keys()):
                if k.upper().startswith(("MSYSTEM", "MINGW", "MSYS", "CYGWIN", "CHERE_")):
                    env.pop(k, None)
            cwd = FW_DIR if os.path.isdir(FW_DIR) else DATA_DIR
            proc = subprocess.Popen(
                cmd, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                text=True, encoding="utf-8", errors="replace", bufsize=1, env=env,
                creationflags=flags)
            for raw in proc.stdout:
                line = _strip_ansi(raw.rstrip("\r\n"))
                if not line.strip():
                    continue
                self._flash_log(line)
                low = line.lower()
                if "project build complete" in low:
                    self._flash_status("编译完成")
                elif "hash of data verified" in low:
                    self._flash_status("数据校验通过")
                elif line.strip().startswith("Writing at 0x"):
                    self._flash_status(line.strip()[:48])
                elif "error" in low and "0 error" not in low:
                    self._flash_status("出现错误，见日志")
            rc = proc.wait()
            ok = (rc == 0)
            flashed = ok and mode in ("build_flash", "flash", "bin")
        except Exception as e:
            self._flash_log("启动烧录进程失败: %s" % e)
            ok = False
        finally:
            self.flashing = False
            self._next_try = 0.0
            if flashed:
                self._flash_status("烧录完成，等待设备重启")
                self._flash_log("烧录成功，等待设备重启并重新连接…")
            with self.st.lock:
                self.st.flash["busy"] = False
                self.st.flash["finished"] = time.time()
                self.st.flash["last_ok"] = bool(ok)
                if not ok:
                    self.st.flash["status"] = "烧录失败"
                elif mode == "build":
                    self.st.flash["status"] = "编译完成"
                elif flashed:
                    pass
                self.st.device["connected"] = False
            if ok:
                ulog("固件任务成功完成" if not flashed else "固件烧录成功，正在重新连接设备…", "ok")
                if flashed:
                    time.sleep(2.5)
                    self._next_try = 0.0
            else:
                ulog("固件任务失败，请查看烧录日志", "error")

    # ---------- control API wrappers ----------
    def request_reconnect(self):
        self._next_try = 0.0
        self.cmdq.put(("reconnect",))

    def request_disconnect(self):
        self.cmdq.put(("disconnect",))


HUB = None


# --------------------------------------------------------------------------
# snapshot for the frontend
# --------------------------------------------------------------------------
def _fw_tuple(v):
    try:
        return tuple(int(x) for x in str(v).split(".")[:3])
    except (ValueError, TypeError):
        return (0,)


def screen_snapshot():
    """Screen schedule state + whether the connected firmware supports SLEEP."""
    if SCREEN is None:
        return {"ok": False, "error": "息屏调度模块不可用"}
    snap = SCREEN.snapshot()
    with STATE.lock:
        fw = (STATE.device.get("pong") or {}).get("fw") or \
             (STATE.device.get("ver") or {}).get("fw") or ""
        connected = bool(STATE.device.get("connected"))
    snap["device_fw"] = fw
    snap["device_connected"] = connected
    snap["min_fw"] = MIN_SLEEP_FW
    snap["fw_supported"] = bool(fw) and _fw_tuple(fw) >= _fw_tuple(MIN_SLEEP_FW)
    snap["monitor_available"] = bool(desktop is not None and sys.platform == "win32")
    return snap


def build_state():
    with STATE.lock:
        dev = dict(STATE.device)
        dev["pages"] = PAGE_NAMES
        flash = {
            "busy": STATE.flash["busy"], "status": STATE.flash["status"],
            "log": STATE.flash["log"][-300:], "last_ok": STATE.flash["last_ok"],
            "mode": STATE.flash.get("mode", ""), "started": STATE.flash.get("started", 0.0),
            "finished": STATE.flash.get("finished", 0.0),
        }
        return {
            "ok": True,
            "time": time.time(),
            "platform": sys.platform,
            "capabilities": pcplat.capabilities(),
            "app": {"version": APP_VERSION, "port": STATE.server_port if hasattr(STATE, "server_port") else 0},
            "settings": dict(STATE.settings),
            "device": dev,
            "telemetry": STATE.telemetry,
            "telemetry_ts": STATE.telemetry_ts,
            "ports": list(STATE.ports),
            "wb": STATE.wb,
            "wb_loading": STATE.wb_loading,
            "wb_login": STATE.wb_login,
            "wb_login_updating": STATE.wb_login_updating,
            "db": STATE.db,
            "db_loading": STATE.db_loading,
            "db_info": (pm.db_env_info() if pcplat.IS_WIN else
                        {"installed": False, "running": False, "exe": "", "data_dir": "",
                         "browser": "", "browser_path": "", "error": "Linux 监控模式不支持豆包签到"}),
            "voice": dict(STATE.voice),
            "doubao_voice": dict(STATE.doubao_voice),
            "preview": dict(STATE.preview),
            "wifi": {"devices": list(STATE.wifi.get("devices") or []),
                     "last_scan": STATE.wifi.get("last_scan", 0.0)},
            "ble": {k: (list(v) if isinstance(v, list) else v) for k, v in STATE.ble.items()},
            "flash": flash,
            "firmware": firmware_info(),
            "screen": (SCREEN.brief() if SCREEN is not None else None),
            "update": (UPDATER.snapshot() if UPDATER is not None else None),
            "logs": list(STATE.logs)[-160:],
        }


def refresh_ports():
    ports = list_ports()
    with STATE.lock:
        STATE.ports = ports
    return ports


# --------------------------------------------------------------------------
# HTTP server
# --------------------------------------------------------------------------
class Handler(SimpleHTTPRequestHandler):
    server_version = "Box3Hub/%s" % APP_VERSION
    dev_mode = False

    def __init__(self, *args, **kwargs):
        self.dev_mode = Handler.dev_mode
        self.directory = DIST_DIR
        super().__init__(*args, directory=DIST_DIR, **kwargs)

    def log_message(self, fmt, *args):      # keep console quiet
        pass

    # ---------- responses ----------
    def _json(self, obj, code=200):
        body = json.dumps(obj, ensure_ascii=False, default=str).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _body(self):
        try:
            n = int(self.headers.get("Content-Length") or 0)
            if n <= 0:
                return {}
            raw = self.rfile.read(n)
            return json.loads(raw.decode("utf-8") or "{}")
        except Exception:
            return {}

    def _serve_file(self, path, ctype):
        try:
            data = open(path, "rb").read()
        except OSError:
            self.send_error(404)
            return
        rng = self.headers.get("Range")
        total = len(data)
        if rng and rng.startswith("bytes="):
            try:
                spec = rng[6:].split(",")[0].strip()
                start_s, end_s = spec.split("-", 1)
                start = int(start_s) if start_s else 0
                end = int(end_s) if end_s else total - 1
                start = max(0, start)
                end = min(total - 1, end)
                if start > end:
                    raise ValueError
                chunk = data[start:end + 1]
                self.send_response(206)
                self.send_header("Content-Type", ctype)
                self.send_header("Accept-Ranges", "bytes")
                self.send_header("Content-Range", "bytes %d-%d/%d" % (start, end, total))
                self.send_header("Content-Length", str(len(chunk)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(chunk)
                return
            except Exception:
                pass
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(total))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    # ---------- GET ----------
    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path

        if path == "/api/state":
            return self._json(build_state())
        if path == "/api/app":
            return self._json(app_info())
        if path == "/api/ports":
            return self._json({"ok": True, "ports": refresh_ports()})
        if path == "/api/wb/login":
            return self._json({"ok": True, "login": pm.wb_login_info(),
                               "updating": STATE.wb_login_updating,
                               "client_running": pm.wb_client_running(),
                               "client_exe": pm.wb_find_client_exe()})
        if path == "/api/screen":
            if SCREEN is None:
                return self._json({"ok": False, "error": "息屏调度模块不可用"}, 500)
            return self._json(screen_snapshot())
        if path == "/api/screen/calendar":
            if SCREEN is None:
                return self._json({"ok": False, "error": "息屏调度模块不可用"}, 500)
            try:
                year = int((urllib.parse.parse_qs(parsed.query).get("year") or [""])[0] or 0)
            except ValueError:
                year = 0
            return self._json({"ok": True, "calendar": ss.holiday_calendar(year or None)})
        if path == "/api/audio/last.wav":
            wav = os.path.join(pm.RECORDINGS_DIR, "last_voice.wav")
            if not os.path.isfile(wav):
                return self._json({"ok": False, "error": "no recording yet"}, 404)
            return self._serve_file(wav, "audio/wav")
        if path == "/api/update":
            if UPDATER is None:
                return self._json({"ok": False, "error": "更新模块不可用"}, 500)
            return self._json(UPDATER.snapshot())
        if path.startswith("/api/"):
            return self._json({"ok": False, "error": "unknown api"}, 404)

        # static site (Vue build). In --dev mode redirect root to the Vite dev server.
        if path in ("/", "/index.html") and self.dev_mode:
            self.send_response(302)
            self.send_header("Location", "http://127.0.0.1:5173/")
            self.end_headers()
            return
        if path in ("/", "/index.html") and not os.path.isfile(os.path.join(DIST_DIR, "index.html")):
            html = (
                "<!doctype html><meta charset='utf-8'><body style='background:#0b1020;color:#e6edf7;"
                "font-family:Segoe UI,Microsoft YaHei,sans-serif;padding:48px;line-height:1.8'>"
                "<h2>BOX3 控制台前端尚未构建</h2>"
                "<p>请在项目目录执行：</p>"
                "<pre style='background:#121a2e;padding:16px;border-radius:10px'>cd pc/gui\n"
                "npm install\nnpm run build</pre>"
                "<p>然后重新启动 <code>python pc/box3_hub_gui.py</code>。</p></body>"
            ).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(html)))
            self.end_headers()
            self.wfile.write(html)
            return
        return super().do_GET()

    # ---------- POST ----------
    def do_POST(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        qs = urllib.parse.parse_qs(parsed.query)

        # 二进制上传需在解析 JSON 之前直接读取原始 body
        if path == "/api/upload":
            name = (qs.get("name") or ["firmware.bin"])[0]
            name = re.sub(r"[^0-9A-Za-z._-]", "_", os.path.basename(name)) or "firmware.bin"
            try:
                n = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                n = 0
            if n <= 0 or n > 64 * 1024 * 1024:
                return self._json({"ok": False, "error": "文件大小异常"}, 400)
            data = self.rfile.read(n)
            dst = os.path.join(UPLOAD_DIR, name)
            with open(dst, "wb") as f:
                f.write(data)
            return self._json({"ok": True, "path": dst, "size": len(data), "name": name})

        body = self._body()

        if path == "/api/connect":
            port = body.get("port") or None
            kind = str(body.get("kind") or "").lower()
            if kind not in ("auto", "wifi", "serial"):
                kind = ""
            with STATE.lock:
                STATE.device["want_connect"] = True
                STATE.device["want_port"] = port
                if kind:
                    STATE.device["want_kind"] = kind
                if "host" in body:
                    h = body.get("host")
                    STATE.device["want_host"] = (str(h).strip() or None) if h else None
            HUB.request_reconnect()
            target = port or (str(body.get("host")) if body.get("host") else
                              ("仅 WiFi" if kind == "wifi" else ("仅 USB 串口" if kind == "serial"
                                                                 else "自动（优先 WiFi，其次 USB 串口）")))
            ulog("正在连接 %s…" % target)
            return self._json({"ok": True})

        if path == "/api/mode":
            mode = str(body.get("mode") or "auto").lower()
            if mode not in ("auto", "wifi", "serial"):
                return self._json({"ok": False, "error": "bad mode"}, 400)
            host = body.get("host")
            host = (str(host).strip() or None) if host else None
            with STATE.lock:
                STATE.device["want_kind"] = mode
                STATE.device["want_host"] = host if mode == "wifi" else None
                STATE.device["want_connect"] = True
                if mode == "serial":
                    STATE.device["want_port"] = body.get("port") or STATE.device.get("want_port")
            HUB.request_reconnect()
            label = {"auto": "自动（优先 WiFi，其次 USB 串口）", "wifi": "仅 WiFi", "serial": "仅 USB 串口"}[mode]
            ulog("连接方式: %s%s" % (label, (" → %s" % host) if host else ""))
            return self._json({"ok": True})

        if path == "/api/discover":
            t = _clampf(body.get("timeout"), 0.5, 5.0, 1.5)
            devs = HUB.do_discover(t)
            return self._json({"ok": True, "devices": devs})

        if path == "/api/wifi/scan":
            HUB.cmdq.put(("wifi_scan",))
            return self._json({"ok": True})

        if path == "/api/wifi/query":
            HUB.cmdq.put(("wifi_query",))
            return self._json({"ok": True})

        if path == "/api/ble/scan":
            if not HUB.ble_scan():
                return self._json({"ok": False, "error": "蓝牙正在工作，请稍候"}, 409)
            return self._json({"ok": True})

        if path == "/api/ble/aps":
            addr = str(body.get("address") or "").strip() or None
            if not HUB.ble_aps(addr):
                return self._json({"ok": False, "error": "蓝牙正在工作，请稍候"}, 409)
            return self._json({"ok": True})

        if path == "/api/ble/provision":
            ssid = str(body.get("ssid") or "").strip()
            password = str(body.get("pass") or body.get("password") or "")
            address = str(body.get("address") or "").strip() or None
            if not ssid:
                return self._json({"ok": False, "error": "请填写 WiFi 名称"}, 400)
            if len(ssid.encode("utf-8")) > 32:
                return self._json({"ok": False, "error": "WiFi 名称过长（最多 32 字节）"}, 400)
            if len(password) > 64:
                return self._json({"ok": False, "error": "WiFi 密码过长（最多 64 个字符）"}, 400)
            if not HUB.ble_provision(address, ssid, password):
                return self._json({"ok": False, "error": "正在配网/扫描中，请稍候"}, 409)
            return self._json({"ok": True})

        if path == "/api/ble/forget":
            address = str(body.get("address") or "").strip() or None
            if not HUB.ble_forget(address):
                return self._json({"ok": False, "error": "蓝牙正在工作，请稍候"}, 409)
            return self._json({"ok": True})

        if path == "/api/disconnect":
            with STATE.lock:
                STATE.device["want_connect"] = False
            HUB.request_disconnect()
            return self._json({"ok": True})

        if path == "/api/page":
            try:
                p = int(body.get("page"))
            except (TypeError, ValueError):
                return self._json({"ok": False, "error": "bad page"}, 400)
            if p not in PAGE_NAMES:
                return self._json({"ok": False, "error": "bad page"}, 400)
            HUB.cmdq.put(("page", p))
            return self._json({"ok": True})

        if path == "/api/key":
            key = str(body.get("key") or "").lower()
            if key not in KEYS:
                return self._json({"ok": False, "error": "bad key"}, 400)
            HUB.cmdq.put(("key", key))
            return self._json({"ok": True})

        if path == "/api/ping":
            HUB.cmdq.put(("ping",))
            return self._json({"ok": True})

        if path == "/api/shot":
            HUB.cmdq.put(("shot",))
            return self._json({"ok": True})

        if path == "/api/settings":
            patch = {}
            layout_changed = False
            with STATE.lock:
                cur = dict(STATE.settings)
            for k in ("stream", "auto_wb", "auto_checkin", "auto_login_update",
                      "auto_db", "auto_db_checkin", "auto_send", "auto_preview"):
                if k in body:
                    patch[k] = _as_bool(body.get(k), cur[k])
            if "interval" in body:
                patch["interval"] = round(_clampf(body.get("interval"), 0.2, 5.0, cur["interval"]), 2)
            if "wb_refresh" in body:
                patch["wb_refresh"] = round(_clampf(body.get("wb_refresh"), 30.0, 3600.0, cur["wb_refresh"]), 1)
            if "db_refresh" in body:
                patch["db_refresh"] = round(_clampf(body.get("db_refresh"), 30.0, 3600.0, cur["db_refresh"]), 1)
            if "preview_interval" in body:
                patch["preview_interval"] = round(_clampf(body.get("preview_interval"), 1.0, 30.0, cur["preview_interval"]), 1)
            if "tab_order" in body or "tab_hidden" in body:
                order, hidden = _sanitize_tabs(
                    body.get("tab_order") if "tab_order" in body else cur.get("tab_order"),
                    body.get("tab_hidden") if "tab_hidden" in body else cur.get("tab_hidden"),
                    cur.get("tab_order"))
                patch["tab_order"], patch["tab_hidden"] = order, hidden
                layout_changed = True
            if patch:
                HUB.cmdq.put(("settings", patch))
            with STATE.lock:
                STATE.settings.update(patch)
                if layout_changed:
                    _save_tab_layout(STATE.settings.get("tab_order"), STATE.settings.get("tab_hidden"))
                return self._json({"ok": True, "settings": dict(STATE.settings)})

        if path == "/api/screen/config":
            if SCREEN is None:
                return self._json({"ok": False, "error": "息屏调度模块不可用"}, 500)
            try:
                cfg = SCREEN.set_config(body)
                SCREEN.check(force=True)
                ulog("息屏设置已保存：%s" % (
                    "%s / %d 个时间段 / 节假日%s" %
                    (ss.SCOPES.get(cfg["scope"], ""), len(cfg["ranges"]),
                     ss.HOLIDAY_POLICIES.get(cfg["holiday_policy"], ""))))
                return self._json(screen_snapshot())
            except Exception as e:
                return self._json({"ok": False, "error": str(e)}, 500)

        if path == "/api/screen/apply":
            if SCREEN is None:
                return self._json({"ok": False, "error": "息屏调度模块不可用"}, 500)
            action = str(body.get("action") or "auto")
            if action not in ("sleep", "wake", "auto"):
                return self._json({"ok": False, "error": "bad action"}, 400)
            try:
                minutes = max(1, min(480, int(body.get("minutes") or 60)))
            except (TypeError, ValueError):
                minutes = 60
            st = SCREEN.manual(action if action != "auto" else None, minutes)
            SCREEN.check(force=True)
            ulog({"sleep": "手动息屏 %d 分钟" % minutes,
                  "wake": "手动唤醒 %d 分钟" % minutes,
                  "auto": "恢复自动息屏计划"}[action])
            return self._json(screen_snapshot())

        if path == "/api/screen/sync":
            if SCREEN is None:
                return self._json({"ok": False, "error": "息屏调度模块不可用"}, 500)
            years = body.get("years")
            if not isinstance(years, (list, tuple)):
                years = None
            try:
                rep = SCREEN.sync_calendar(
                    years=years,
                    url_template=body.get("calendar_url") or None)
                out = screen_snapshot()
                out["sync_report"] = rep
                return self._json(out)
            except Exception as e:
                return self._json({"ok": False, "error": str(e)}, 500)

        if path == "/api/window/closing":
            # sendBeacon from beforeunload: clicking the window's X means tray.
            _on_window_closed()
            return self._json({"ok": True})

        if path == "/api/wb/refresh":
            if not pcplat.IS_WIN:
                return self._json({"ok": False, "error": "Linux 监控模式不支持签腾讯"}, 400)
            checkin = _as_bool(body.get("checkin"), True)
            HUB.cmdq.put(("wb_refresh", checkin))
            return self._json({"ok": True})

        if path == "/api/db/refresh":
            if not pcplat.IS_WIN:
                return self._json({"ok": False, "error": "Linux 监控模式不支持豆包签到"}, 400)
            checkin = _as_bool(body.get("checkin"), True)
            HUB.cmdq.put(("db_refresh", checkin))
            return self._json({"ok": True})

        if path == "/api/wb/login/refresh":
            if not pcplat.IS_WIN:
                return self._json({"ok": False, "error": "Linux 监控模式不支持签腾讯"}, 400)
            open_client = _as_bool(body.get("open_client"), True)
            if HUB._wb_login_busy:
                return self._json({"ok": True, "busy": True})
            threading.Thread(target=HUB.wb_login_update,
                             args=(False, open_client), daemon=True).start()
            return self._json({"ok": True, "started": True})

        if path == "/api/voice/say":
            if not pcplat.IS_WIN:
                return self._json({"ok": False, "error": "Linux 监控模式不支持语音助手"}, 400)
            text = str(body.get("text") or "").strip()
            if not text:
                return self._json({"ok": False, "error": "empty text"}, 400)
            auto_send = _as_bool(body.get("auto_send"), True)
            target = pm.normalize_voice_target(body.get("target") or "tencent")
            HUB.cmdq.put(("say", text[:500], auto_send, target))
            return self._json({"ok": True, "target": target})

        if path == "/api/flash":
            if not pcplat.IS_WIN:
                return self._json({"ok": False, "error": "Linux 监控模式不提供固件烧录"}, 400)
            if not isinstance(body, dict):
                body = {}
            HUB.cmdq.put(("flash", body))
            return self._json({"ok": True})

        if path == "/api/update/config":
            if UPDATER is None:
                return self._json({"ok": False, "error": "更新模块不可用"}, 500)
            snap = UPDATER.set_config(body)
            if snap.get("error") and body.get("repo") and not snap.get("configured"):
                return self._json({"ok": False, "error": snap["error"]}, 400)
            if body.get("check") and UPDATER.cfg.get("repo"):
                UPDATER.check_async()
            return self._json(snap)

        if path == "/api/update/check":
            if UPDATER is None:
                return self._json({"ok": False, "error": "更新模块不可用"}, 500)
            if not UPDATER.cfg.get("repo"):
                return self._json({"ok": False, "error": "请先填写 GitHub 仓库（owner/repo）"}, 400)
            UPDATER.check_async()
            snap = UPDATER.snapshot()
            snap["started"] = True
            return self._json(snap)

        if path == "/api/update/download":
            if UPDATER is None:
                return self._json({"ok": False, "error": "更新模块不可用"}, 500)
            return self._json(UPDATER.download_exe())

        if path == "/api/update/apply":
            if UPDATER is None:
                return self._json({"ok": False, "error": "更新模块不可用"}, 500)
            res = UPDATER.apply_exe(on_exit=shutdown_server)
            if not res.get("ok"):
                return self._json(res, 400)
            return self._json(res)

        if path == "/api/update/firmware":
            if UPDATER is None:
                return self._json({"ok": False, "error": "更新模块不可用"}, 500)
            return self._json(UPDATER.download_firmware())

        if path == "/api/update/flash_firmware":
            if UPDATER is None:
                return self._json({"ok": False, "error": "更新模块不可用"}, 500)
            if HUB is None:
                return self._json({"ok": False, "error": "设备服务未就绪"}, 503)
            if HUB.flashing:
                return self._json({"ok": False, "error": "已有烧录任务在运行"}, 409)
            snap = UPDATER.snapshot()
            force = _as_bool(body.get("force"), False)
            if not snap.get("fw_available") and not force:
                return self._json({"ok": False, "error": "设备固件已是最新，无需升级"}, 400)
            asset = snap.get("fw_asset") or {}
            if not asset.get("url"):
                return self._json({"ok": False, "error": "该 Release 未附带固件文件"}, 400)
            if not snap.get("fw_downloaded"):
                snap = UPDATER.download_firmware(blocking=True)
                if snap.get("fw_error") or not snap.get("fw_downloaded"):
                    return self._json({"ok": False, "error": snap.get("fw_error") or "固件下载失败"}, 500)
            bin_path = snap["fw_path"]
            HUB._start_flash({"mode": "bin", "bin_path": bin_path, "offset": "0x10000"})
            time.sleep(0.35)
            with STATE.lock:
                busy = bool(STATE.flash.get("busy"))
                last_ok = STATE.flash.get("last_ok")
                fst = STATE.flash.get("status") or ""
            if not busy and last_ok is False:
                return self._json({
                    "ok": False,
                    "error": "无法开始烧录：请先用 USB 连接设备并确认串口可用（%s）" % fst,
                }, 400)
            return self._json({"ok": True, "flashing": True,
                               "fw_version": snap.get("latest_fw"), "path": bin_path})

        if path == "/api/autostart":
            if desktop is None:
                return self._json({"ok": False, "error": "桌面集成模块不可用"}, 400)
            try:
                return self._json({"ok": True, "autostart": desktop.autostart_set(
                    _as_bool(body.get("enabled"), False))})
            except Exception as e:
                return self._json({"ok": False, "error": str(e)}, 500)

        if path == "/api/tray":
            if desktop is None:
                return self._json({"ok": False, "error": "系统托盘不可用"}, 400)
            action = str(body.get("action") or "open")
            if action == "hide":
                n = desktop.hide_console()
                return self._json({"ok": True, "hidden": n})
            if action in ("show", "open"):
                desktop.show_console()
                return self._json({"ok": True})
            if action == "quit":
                self._json({"ok": True})
                shutdown_server()
                return
            return self._json({"ok": False, "error": "bad action"}, 400)

        if path == "/api/open":
            target = str(body.get("target") or "")
            mapping = {
                "recordings": pm.RECORDINGS_DIR,
                "firmware": FW_DIR,
                "models": pm.MODELS_DIR,
                "project": PROJECT_ROOT,
                "data": DATA_DIR,
            }
            folder = mapping.get(target)
            if not folder:
                return self._json({"ok": False, "error": "bad target"}, 400)
            return self._json({"ok": open_folder(folder)})

        if path == "/api/clear_flash_log":
            HUB.cmdq.put(("clear_flash_log",))
            return self._json({"ok": True})

        if path == "/api/shutdown":
            self._json({"ok": True})
            shutdown_server()
            return

        return self._json({"ok": False, "error": "unknown api"}, 404)


# --------------------------------------------------------------------------
# desktop integration (tray / autostart / shutdown)
# --------------------------------------------------------------------------
SERVER = None
TRAY_RUNNING = False


def app_info():
    st = desktop.autostart_get() if desktop else {"enabled": False, "available": False}
    return {
        "ok": True,
        "version": APP_VERSION,
        "frozen": IS_FROZEN,
        "tray": TRAY_RUNNING,
        "close_to_tray": TRAY_RUNNING or (desktop is not None and desktop.tray_available()),
        "autostart": st,
        "capabilities": pcplat.capabilities(),
        "data_dir": DATA_DIR,
        "project_root": PROJECT_ROOT,
        "exe": os.path.abspath(sys.executable),
    }


def shutdown_server():
    STATE.exiting = True
    if SERVER is not None:
        threading.Thread(target=SERVER.shutdown, daemon=True).start()
    if desktop is not None:
        threading.Thread(target=desktop.stop_tray, daemon=True).start()


# --------------------------------------------------------------------------
# entrypoint
# --------------------------------------------------------------------------
def _pick_port(preferred, host="127.0.0.1"):
    for p in range(preferred, preferred + 30):
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            s.bind((host, p))
            return p
        except OSError:
            continue
        finally:
            s.close()
    raise SystemExit("没有可用端口")


def _find_browser():
    env = os.environ.get("BOX3_BROWSER")
    if env and os.path.exists(env):
        return env
    if os.name == "nt":
        for p in (
            os.path.join(os.environ.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)"),
                         r"Microsoft\Edge\Application\msedge.exe"),
            os.path.join(os.environ.get("PROGRAMFILES", r"C:\Program Files"),
                         r"Google\Chrome\Application\chrome.exe"),
            os.path.join(os.environ.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)"),
                         r"Google\Chrome\Application\chrome.exe"),
            os.path.join(os.environ.get("PROGRAMFILES", r"C:\Program Files"),
                         r"Microsoft\Edge\Application\msedge.exe"),
        ):
            if os.path.exists(p):
                return p
    elif sys.platform == "darwin":
        for p in ("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
                  "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge"):
            if os.path.exists(p):
                return p
    for b in ("google-chrome", "chromium", "chromium-browser", "microsoft-edge"):
        path = shutil.which(b)
        if path:
            return path
    return None


def open_app_window(url):
    """Open the console like a desktop app: chromeless browser window when possible."""
    # Reuse an existing console window (and close stale duplicates) instead of
    # spawning yet another window every time the app starts.
    if desktop is not None:
        try:
            if desktop.focus_existing_console():
                return True
        except Exception:
            pass
    profile_dir = os.path.join(CACHE_DIR, "browser-profile")
    os.makedirs(profile_dir, exist_ok=True)
    exe = _find_browser()
    if exe:
        try:
            subprocess.Popen([
                exe, "--app=%s" % url,
                "--user-data-dir=%s" % profile_dir,
                "--window-size=1380,920",
                "--no-first-run", "--no-default-browser-check",
                "--disable-features=Translate",
            ], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return True
        except Exception:
            pass
    try:
        webbrowser.open(url)
        return True
    except Exception:
        return False


_SINGLE_MUTEX = None          # keep the handle alive for the whole process


def _single_instance_acquire():
    """Single-instance lock: Windows named mutex; Linux flock on DATA_DIR/.hub.lock.

    Returns ``(is_first, handle)``. If the lock cannot be created it reports
    True so startup is never blocked.
    """
    if os.name != "nt":
        if pcplat.IS_LINUX:
            try:
                import fcntl
                os.makedirs(DATA_DIR, exist_ok=True)
                f = open(os.path.join(DATA_DIR, ".hub.lock"), "a+")
                try:
                    fcntl.flock(f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                except OSError:
                    f.close()
                    return False, None
                try:
                    f.seek(0)
                    f.truncate()
                    f.write(str(os.getpid()))
                    f.flush()
                except OSError:
                    pass
                return True, f
            except Exception:
                return True, None
        return True, None
    try:
        import ctypes
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.CreateMutexW.restype = ctypes.c_void_p
        k32.CreateMutexW.argtypes = [ctypes.c_void_p, ctypes.c_bool, ctypes.c_wchar_p]
        k32.CloseHandle.argtypes = [ctypes.c_void_p]
        handle = k32.CreateMutexW(None, False, "Local\\BOX3Console.SingleInstance")
        err = ctypes.get_last_error()
        if not handle:
            return True, None
        if err == 183:              # ERROR_ALREADY_EXISTS
            k32.CloseHandle(handle)
            return False, None
        return True, handle
    except Exception:
        return True, None


def _port_file():
    return os.path.join(DATA_DIR, "hub.port")


def _write_port_file(port):
    try:
        os.makedirs(DATA_DIR, exist_ok=True)
        with open(_port_file(), "w", encoding="utf-8") as f:
            f.write(str(int(port)))
    except OSError:
        pass


def _remove_port_file(port):
    try:
        p = _port_file()
        with open(p, "r", encoding="utf-8") as f:
            cur = f.read().strip()
        if cur == str(int(port)):
            os.remove(p)
    except OSError:
        pass


def _notify_existing_instance():
    """Ask the already-running console to show its window (single instance)."""
    port = 0
    for _ in range(25):             # first launch may still be binding/writing
        try:
            with open(_port_file(), "r", encoding="utf-8") as f:
                port = int(f.read().strip() or 0)
        except (OSError, ValueError):
            port = 0
        if port:
            break
        time.sleep(0.15)
    candidates = ([port] if port else []) + [p for p in range(8765, 8795) if p != port]
    for p in candidates:
        try:
            req = urllib.request.Request(
                "http://127.0.0.1:%d/api/tray" % p,
                data=json.dumps({"action": "show"}).encode("utf-8"),
                headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=1.2) as r:
                if r.status == 200:
                    return True
        except Exception:
            continue
    return False


def _early_logon(seconds=120.0):
    """True when Windows Explorer just started (we are in the logon window).

    Used to keep logon launches silent: even if Windows' "restart apps" or a
    shortcut omits --silent, startup right after login should only put the
    tray icon up, never pop the console window.
    """
    try:
        import psutil
        now = time.time()
        for p in psutil.process_iter(["name", "create_time"]):
            if (p.info.get("name") or "").lower() == "explorer.exe":
                ct = p.info.get("create_time") or 0.0
                if ct and now - float(ct) < seconds:
                    return True
    except Exception:
        pass
    return False


# ---------------------------------------------------------------------------
# isolated hardware-sensor helper
#   The helper (pc/sensor_helper.py) runs in its own process, loads
#   LibreHardwareMonitorLib (.NET) + the PawnIO driver and prints JSON lines.
#   Nothing of that lives in the console process; if the helper is missing,
#   crashes or is not elevated, CPU temp/power and RAM temp simply stay empty
#   (or fall back to AIDA64 shared memory when AIDA64 happens to be running).
# ---------------------------------------------------------------------------
_SENSOR_PROC = None


def _pawnio_installed():
    try:
        import winreg
        winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,
                       r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\PawnIO").Close()
        return True
    except Exception:
        return False


def _ensure_pawnio():
    """Install the bundled PawnIO driver when it is missing (needs elevation)."""
    if os.name != "nt" or _pawnio_installed():
        return True
    cands = []
    if BUNDLE_DIR:
        cands.append(os.path.join(BUNDLE_DIR, "packaging", "PawnIO_setup.exe"))
    cands.append(os.path.join(os.path.dirname(HERE), "packaging", "PawnIO_setup.exe"))
    for inst in cands:
        if not os.path.isfile(inst):
            continue
        try:
            ulog("未检测到 PawnIO 驱动，正在安装（%s -install -silent）" % os.path.basename(inst))
            subprocess.run([inst, "-install", "-silent"], timeout=90,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except Exception as e:
            ulog("PawnIO 驱动安装失败: %s" % e, "error")
        if _pawnio_installed():
            ulog("PawnIO 驱动安装完成")
            return True
    ulog("未检测到 PawnIO 驱动，CPU 温度/功耗与内存温度不可用（可手动运行 packaging\\PawnIO_setup.exe -install）", "warn")
    return False


def _sensor_helper_cmd():
    if IS_FROZEN:
        return [sys.executable, "--sensor-helper"]
    return [sys.executable, os.path.join(HERE, "sensor_helper.py")]


def _sensor_helper_pump(proc):
    saw_data = False
    try:
        for raw in iter(proc.stdout.readline, b""):
            line = raw.decode("utf-8", "replace").strip()
            if not line:
                continue
            try:
                obj = json.loads(line)
            except Exception:
                continue
            if isinstance(obj, dict) and ("ctemp" in obj or "cpup" in obj or "rtemp" in obj):
                pm.set_lhm_sensors(obj)
                saw_data = True
            elif obj.get("status") == "ok":
                ulog("LHM 传感器助手已启动（LibreHardwareMonitor + PawnIO，硬件 %s 个）" % obj.get("hardware", "?"))
            elif obj.get("status") == "error":
                ulog("LHM 传感器助手错误: %s" % obj.get("msg", ""), "error")
            elif obj.get("status") == "nodata":
                ulog("LHM 传感器助手未读到数据: %s" % obj.get("msg", ""), "warn")
    except Exception as e:
        ulog("LHM 传感器助手读取异常: %s" % e, "error")
    finally:
        rc = proc.poll()
        if rc is None:
            try:
                rc = proc.wait(timeout=2)
            except Exception:
                rc = None
        ulog("LHM 传感器助手已退出（rc=%s）" % rc, "warn" if saw_data else "error")


def start_sensor_helper():
    global _SENSOR_PROC
    if os.name != "nt":
        return
    try:
        _ensure_pawnio()
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        _SENSOR_PROC = subprocess.Popen(
            _sensor_helper_cmd(), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL, creationflags=flags, cwd=DATA_DIR)
        threading.Thread(target=_sensor_helper_pump, args=(_SENSOR_PROC,), daemon=True,
                         name="sensor-helper").start()
    except Exception as e:
        ulog("启动 LHM 传感器助手失败: %s" % e, "error")


def main():
    global HUB, SERVER, TRAY_RUNNING, UPDATER, _SINGLE_MUTEX
    _ensure_console_streams()
    if "--sensor-helper" in sys.argv:
        import sensor_helper
        raise SystemExit(sensor_helper.main())
    if "--esptool" in sys.argv:
        # 独立 EXE 自带的 esptool 入口（firmware flashing without ESP-IDF）
        idx = sys.argv.index("--esptool")
        try:
            import esptool
        except Exception as e:
            _console_write("stderr", "esptool 不可用: %s\n" % e)
            raise SystemExit(2)
        esptool.main(sys.argv[idx + 1:])
        return
    pm._utf8_console()
    ap = argparse.ArgumentParser(description="BOX3 桌面助手 · 跨平台控制台")
    ap.add_argument("--port", type=int, default=8765, help="HTTP 服务端口，默认 8765")
    ap.add_argument("--host", default=os.environ.get("BOX3_HOST", "127.0.0.1"),
                    help="HTTP 监听地址，默认 127.0.0.1；无桌面远程访问可设 0.0.0.0（注意控制台无登录鉴权，仅限可信局域网或配合防火墙）")
    ap.add_argument("--no-browser", action="store_true", help="只启动服务，不打开窗口")
    ap.add_argument("--dev", action="store_true", help="前端开发模式（跳转到 Vite 5173）")
    ap.add_argument("--tray", action="store_true", help="启用系统托盘图标与菜单")
    ap.add_argument("--no-tray", action="store_true", help="禁用系统托盘")
    ap.add_argument("--silent", action="store_true", help="静默启动：不打开控制台窗口、不弹提示（开机自启使用）")
    ap.add_argument("--update-repo", default="", help="GitHub 仓库 owner/repo（自动更新）")
    ap.add_argument("--multi", action="store_true", help="允许同时运行多个实例（调试用）")
    args = ap.parse_args()

    # Single instance: a second launch only brings the existing window back.
    if args.multi or os.environ.get("BOX3_ALLOW_MULTI") == "1":
        first, _SINGLE_MUTEX = True, None
    else:
        first, _SINGLE_MUTEX = _single_instance_acquire()
    if not first:
        if args.silent:
            # Autostart second instance: never pop the existing window.
            return
        pm._utf8_console()
        ok = _notify_existing_instance()
        _console_write("stdout", "BOX3 控制台已在运行，已唤回现有窗口\n" if ok else
                       "BOX3 控制台已在运行（未能联系到现有实例）\n")
        return

    port = _pick_port(args.port, args.host)
    STATE.server_port = port
    Handler.dev_mode = bool(args.dev)

    HUB = Hub(STATE)
    HUB.start()
    start_sensor_helper()

    httpd = ThreadingHTTPServer((args.host, port), Handler)
    httpd.daemon_threads = True
    SERVER = httpd
    _write_port_file(port)
    _browse_host = "127.0.0.1" if args.host in ("0.0.0.0", "::", "") else args.host
    url = "http://%s:%d/" % (_browse_host, port)
    STATE.server_url = url
    if SCREEN is not None and not pcplat.is_monitor_only():
        SCREEN.start()
    if up is not None and pcplat.IS_WIN:
        def _dev_fw():
            with STATE.lock:
                return ((STATE.device.get("pong") or {}).get("fw") or
                        (STATE.device.get("ver") or {}).get("fw") or "")
        UPDATER = up.Updater(
            DATA_DIR, APP_VERSION,
            log=lambda m, lvl="info": ulog(m, lvl),
            get_device_fw=_dev_fw,
            get_local_fw=lambda: firmware_info().get("local_version") or "",
            frozen=IS_FROZEN,
            cli_args=sys.argv[1:],
        )
        if args.update_repo:
            UPDATER.set_config({"repo": args.update_repo})
        UPDATER.start()
    ulog("BOX3 控制台服务已启动: %s (v%s%s%s)" %
         (url, APP_VERSION, ", EXE" if IS_FROZEN else "",
          ", 监控模式" if pcplat.is_monitor_only() else ""))
    ulog("运行平台: %s%s%s" %
         (pcplat.platform_label(),
          " · 仅开放设备概览/无线网络/电脑监控" if pcplat.is_monitor_only() else "",
          " · 无桌面(headless)，请用浏览器/SSH 隧道访问 %s" % url
          if pcplat.capabilities().get("headless") else ""))
    if desktop is not None:
        try:
            desktop.autostart_migrate()
        except Exception as e:
            ulog("检查开机自启迁移失败: %s" % e, "warn")

    want_tray = args.tray or (not args.no_tray and desktop is not None and desktop.tray_available())
    if want_tray and desktop is not None:
        TRAY_RUNNING = desktop.start_tray({
            "open": lambda: open_app_window(url),
            "quit": shutdown_server,
            "log": lambda m: ulog(m),
            "data_dir": DATA_DIR,
            "version": APP_VERSION,
        })

    if desktop is not None:
        desktop.start_close_watch(_on_window_closed)

    # Logon launch (Run key / Windows "restart apps" / startup shortcut):
    # stay silent in the tray - never pop the console window.  Clicking the
    # tray icon (or launching the EXE again by hand) still opens the window.
    silent_start = bool(args.silent or args.no_browser or pcplat.capabilities().get("headless"))
    if not silent_start and desktop is not None:
        try:
            if desktop.autostart_get().get("enabled") and _early_logon():
                silent_start = True
                ulog("检测到登录后自动启动：静默驻留托盘，不弹出控制台窗口")
        except Exception:
            pass
    if not silent_start:
        open_app_window(url)

    try:
        httpd.serve_forever(poll_interval=0.3)
    except KeyboardInterrupt:
        pass
    finally:
        STATE.exiting = True
        if UPDATER is not None:
            UPDATER.stop()
        if SCREEN is not None:
            SCREEN.stop()
        try:
            HUB.stop()
        except Exception:
            pass
        if desktop is not None:
            desktop.stop_close_watch()
            desktop.stop_tray()
        _remove_port_file(port)
        httpd.server_close()


if __name__ == "__main__":
    main()
