#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
pcmon.py - BOX3 上位机伴侣程序 (ALIENTEK ESP32-S3 BOX3)

功能:
  1. 采集电脑 CPU / 每核 / 内存 / GPU(NVIDIA) / 磁盘 / 网络 资源，经 USB 串口推给 BOX3 显示。
  2. 响应 BOX3 的 WB_REQ / DB_REQ: 查询 WorkBuddy 积分 / 豆包工作额度并自动每日签到，
     把结果推回屏幕。
  3. 响应 BOX3 的语音请求 (VOICE_START / AUDIO / VOICE_END):
     保存 16k 单声道 WAV -> 离线语音识别 (sherpa-onnx) -> 注入 WorkBuddy 桌面端聊天框并发送。

功能的连接方式:
  - USB 串口 (默认): python pcmon.py --port COM11
  - WiFi 局域网:      python pcmon.py --wifi 192.168.1.50   (设备 TCP 8266，与串口同一套协议)
  - 发现局域网设备:   python pcmon.py --discover            (UDP 8267 广播 BOX3_DISCOVER)

Usage:
    python pcmon.py                      # 启动全部功能（资源监控 + 积分/签到 + 语音）
    python pcmon.py --port COM11         # 指定串口
    python pcmon.py --wifi 192.168.1.50  # 经 WiFi 连接设备
    python pcmon.py --discover           # 列出局域网内已联网的 BOX3
    python pcmon.py --once               # 打印一条采样 JSON
    python pcmon.py --screenshot out.png # 抓取 BOX3 当前屏幕为 PNG（可加 --wifi IP）
    python pcmon.py --snap out.png       # 边推数据边截图(默认 3s 后)
    python pcmon.py --wb-test            # 查询 WorkBuddy 积分/签到并打印 JSON
    python pcmon.py --db-test            # 查询豆包工作签到并打印 JSON
    python pcmon.py --say "你好"         # 测试：把文字注入 WorkBuddy 并发送
    python pcmon.py --asr-test voice.wav # 测试：离线识别一个 WAV 文件
    python pcmon.py --list               # 列出串口
"""
import argparse
import contextlib
import json
import os
import queue
import re
import select
import socket
import struct
import subprocess
import sys
import threading
import time
import wave

try:
    import psutil
except ImportError:
    print("缺少依赖 psutil，请先运行:  python -m pip install -r pc/requirements.txt")
    raise

try:
    import serial
    import serial.tools.list_ports as list_ports
except ImportError:
    print("缺少依赖 pyserial，请先运行:  python -m pip install -r pc/requirements.txt")
    raise

ESP_VID = 0x303A
ESP_PID = 0x1001          # ESP32-S3 built-in USB Serial/JTAG
BOX3_TCP_PORT = 8266      # device TCP server (same line protocol as USB serial)
BOX3_UDP_PORT = 8267      # device UDP discovery responder (BOX3_DISCOVER -> BOX3_HERE)
GIB = 1024.0 ** 3
DISK_ROOT = (os.environ.get("SystemDrive", "C:") + "\\") if os.name == "nt" else "/"
UI_W, UI_H = 320, 240

HERE = os.path.dirname(os.path.abspath(__file__))
_MEIPASS = getattr(sys, "_MEIPASS", "")


def _first_existing_dir(*cands):
    """PyInstaller one-file 下模块 __file__ 指向 _MEIPASS 根，而 data 解压在
    _MEIPASS/pc/ 下；按候选顺序找第一个真实存在的目录，源码方式行为不变。"""
    clean = [c for c in cands if c]
    for c in clean:
        if os.path.isdir(c):
            return c
    return clean[0] if clean else ""


WB_ORACLE_DIR = _first_existing_dir(
    os.path.join(HERE, "wb_oracle"),
    os.path.join(HERE, "pc", "wb_oracle"),
    os.path.join(_MEIPASS, "pc", "wb_oracle") if _MEIPASS else "",
)
MODELS_DIR = _first_existing_dir(
    os.path.join(HERE, "models"),
    os.path.join(HERE, "pc", "models"),
    os.path.join(_MEIPASS, "pc", "models") if _MEIPASS else "",
)
RECORDINGS_DIR = os.path.join(HERE, "recordings")
SAMPLE_RATE = 16000

# WorkBuddy endpoints (confirmed against client 5.13.x)
WB_STATUS_PATH = "/v2/billing/meter/checkin-activity-status"
WB_CHECKIN_PATH = "/v2/billing/meter/daily-checkin"
WB_SUMMARY_PATH = "/billing/meter/get-user-resource-summary"
# Login state written by the WorkBuddy desktop client (same file wb_oracle reads)
WB_AUTH_FILE = os.path.join(
    os.environ.get("LOCALAPPDATA") or os.path.join(os.path.expanduser("~"), "AppData", "Local"),
    "CodeBuddyExtension", "Data", "Public", "auth", "workbuddy-desktop.info")

wb_oracle = None


def load_wb_oracle(force=False):
    """(Re)locate and import wb_oracle_client from the current WB_ORACLE_DIR.

    The GUI backend overrides ``WB_ORACLE_DIR`` after importing this module
    (frozen builds unpack resources under ``_MEIPASS/pc``), so the import is
    retried lazily on first use instead of failing once at import time.
    """
    global wb_oracle
    if wb_oracle is not None and not force:
        return wb_oracle
    d = WB_ORACLE_DIR
    if not d or not os.path.isdir(d):
        wb_oracle = None
        return None
    if d not in sys.path:
        sys.path.insert(0, d)
    try:
        mod = __import__("wb_oracle_client")
    except Exception:                                    # pragma: no cover
        mod = None
    wb_oracle = mod
    return wb_oracle


load_wb_oracle()

try:
    import doubao_checkin as dbc
except Exception:                                    # pragma: no cover
    dbc = None


def _utf8_console():
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError, OSError):
            pass


_LOG_HOOK = None          # optional callback(line:str) used by the GUI backend


def log(msg):
    line = "[%s] %s" % (time.strftime("%H:%M:%S"), msg)
    hook = _LOG_HOOK
    if hook is not None:
        try:
            hook(line)
        except Exception:
            pass
    if sys.stdout is not None:
        try:
            sys.stdout.write("\n" + line + "\n")
            sys.stdout.flush()
        except Exception:
            pass


# --------------------------------------------------------------------------
# serial port helpers
# --------------------------------------------------------------------------
def list_candidate_ports():
    ports = []
    for p in list_ports.comports():
        if p.vid == ESP_VID and p.pid == ESP_PID:
            ports.append(p)
    return ports


def find_port(explicit=None):
    if explicit:
        return explicit
    cands = list_candidate_ports()
    if not cands:
        raise SystemExit(
            "未找到 ESP32-S3 串口 (VID 303A / PID 1001)。\n"
            "请确认 BOX3 已用 Type-C 线连到电脑，或先用 --port COMx 指定端口。")
    cands.sort(key=lambda p: (0 if "MI_00" in (p.hwid or "").upper() else 1, p.device))
    return cands[0].device


def open_port(port, timeout=0.05):
    ser = serial.Serial()
    ser.port = port
    ser.baudrate = 115200          # ignored by USB CDC, kept for compatibility
    ser.timeout = timeout
    ser.write_timeout = 1.0
    ser.dtr = False
    ser.rts = False
    ser.open()
    return ser


def read_line(ser, deadline):
    buf = b""
    while time.time() < deadline:
        buf += ser.read(ser.in_waiting or 1)
        if b"\n" in buf:
            line, _ = buf.split(b"\n", 1)
            return line.strip()
    return None


def ping(ser, timeout=1.0):
    """Send PING and wait for the PONG banner. Returns the decoded banner or None."""
    try:
        ser.reset_input_buffer()
        ser.write(b"PING\n")
        ser.flush()
    except Exception:
        return None
    deadline = time.time() + timeout
    while time.time() < deadline:
        line = read_line(ser, deadline)
        if line is None:
            break
        if line.startswith(b"PONG"):
            return line.decode("ascii", "replace")
    return None


# --------------------------------------------------------------------------
# WiFi transport: TCP socket adapter + UDP LAN discovery
# --------------------------------------------------------------------------
def parse_kv(line, prefix):
    """Parse 'PREFIX k=v k=v ... key=free text' (e.g. WIFI ... ssid=My Net).

    The ssid field is free-form (may contain spaces) and always sits at the end
    of the line, so it is split off before tokenising the rest."""
    out = {}
    if not line or not line.startswith(prefix):
        return out
    s = line[len(prefix):].strip()
    m = re.search(r"(?:^|\s)ssid=(.*)$", s)
    if m:
        out["ssid"] = m.group(1)
        s = s[:m.start()].rstrip()
    for tok in s.split():
        if "=" in tok:
            k, v = tok.split("=", 1)
            out[k] = v
    return out


class Box3TcpAdapter:
    """pyserial-compatible facade over a TCP connection to the BOX3 (port 8266).

    Provides the subset of the Serial API used by Link / take_screenshot:
    read(n), in_waiting, write(data), flush(), reset_input_buffer(), timeout,
    close(). A recv() returning b'' means the peer closed the connection and is
    surfaced as IOError so Link's reader marks the link failed."""

    def __init__(self, sock, timeout=0.05):
        self.sock = sock
        self._timeout = timeout
        try:
            self.sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        except OSError:
            pass
        self.sock.settimeout(timeout)

    @property
    def timeout(self):
        return self._timeout

    @timeout.setter
    def timeout(self, v):
        self._timeout = v
        try:
            self.sock.settimeout(v)
        except OSError:
            pass

    @property
    def in_waiting(self):
        try:
            r, _, _ = select.select([self.sock], [], [], 0)
            return 65536 if r else 0
        except (OSError, ValueError):
            return 0

    def read(self, n=1):
        try:
            data = self.sock.recv(max(1, min(int(n), 65536)))
        except socket.timeout:
            return b""
        except (BlockingIOError, InterruptedError):
            return b""
        if data == b"":
            raise IOError("设备已断开 TCP 连接")
        return data

    def write(self, data):
        self.sock.sendall(data)
        return len(data)

    def flush(self):
        pass

    def reset_input_buffer(self):
        try:
            self.sock.setblocking(False)
            while True:
                d = self.sock.recv(65536)
                if not d:
                    break
        except (BlockingIOError, socket.timeout, OSError):
            pass
        finally:
            try:
                self.sock.settimeout(self._timeout)
            except OSError:
                pass

    def close(self):
        try:
            self.sock.close()
        except OSError:
            pass


def open_tcp(host, port=BOX3_TCP_PORT, timeout=0.05, connect_timeout=2.5):
    sock = socket.create_connection((host, port), timeout=connect_timeout)
    return Box3TcpAdapter(sock, timeout=timeout)


def local_broadcasts():
    """IPv4 broadcast addresses of all up interfaces, plus the limited broadcast."""
    out = {"255.255.255.255"}
    try:
        stats = psutil.net_if_stats()
        for name, addrs in psutil.net_if_addrs().items():
            st = stats.get(name)
            if st is not None and not st.isup:
                continue
            for a in addrs:
                if getattr(a, "family", None) == socket.AF_INET and getattr(a, "broadcast", None):
                    out.add(a.broadcast)
    except Exception:
        pass
    return sorted(out)


def discover_boxes(timeout=1.2, extra_hosts=None):
    """Broadcast BOX3_DISCOVER on UDP 8267 and collect BOX3_HERE replies.

    Returns a list of dicts: {ip, name, fw, port, proto}. Only devices that are
    already associated to the same LAN as this PC will answer."""
    found = {}
    u = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        u.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        if os.name == "nt":
            # ignore ICMP port-unreachable on Windows so recvfrom doesn't raise WSAECONNRESET
            try:
                u.setsockopt(socket.SOL_SOCKET, socket.SIO_UDP_CONNRESET, False)
            except (AttributeError, OSError, OverflowError):
                pass
        u.bind(("", 0))
        u.settimeout(0.15)
        targets = set(local_broadcasts())
        for h in (extra_hosts or []):
            if h:
                targets.add(h)
        for t in targets:
            for _ in range(2):
                try:
                    u.sendto(b"BOX3_DISCOVER", (t, BOX3_UDP_PORT))
                except OSError:
                    pass
        deadline = time.time() + timeout
        while time.time() < deadline:
            try:
                data, addr = u.recvfrom(512)
            except socket.timeout:
                continue
            except OSError:
                continue
            line = data.decode("utf-8", "replace").strip()
            if not line.startswith("BOX3_HERE"):
                continue
            kv = parse_kv(line, "BOX3_HERE")
            ip = kv.get("ip") or addr[0]
            try:
                port = int(kv.get("port") or BOX3_TCP_PORT)
            except ValueError:
                port = BOX3_TCP_PORT
            found[ip] = {
                "ip": ip, "name": kv.get("name", ""), "fw": kv.get("fw", ""),
                "port": port, "proto": int(kv.get("proto") or 1),
            }
    finally:
        u.close()
    return list(found.values())


# --------------------------------------------------------------------------
# telemetry collection
# --------------------------------------------------------------------------
def short_gpu_name(name):
    n = name
    for junk in ("NVIDIA ", "GeForce ", "Quadro ", "Tesla ", "Laptop GPU", "GPU"):
        n = n.replace(junk, "")
    n = " ".join(n.split())
    return n[:18] if n else "NVIDIA"


class GpuReader:
    # NVML (and the NVIDIA kernel driver) may not be ready yet when the console
    # starts right at logon, or while the driver is reloading after a driver /
    # vBIOS change, or after sleep/hibernate.  Keep retrying instead of staying
    # permanently "not found".
    RETRY_S = 5.0
    CLI_RETRY_S = 2.0

    def __init__(self):
        self.ok = False
        self.name = ""
        self._nvml = None
        self._handle = None
        self._next_retry = 0.0
        self._cli_next = 0.0
        self._cli_last = None
        self._try_init()

    def _shutdown_nvml(self, nv=None):
        nv = nv or self._nvml
        if nv is None:
            try:
                import pynvml as nv
            except Exception:
                return
        try:
            nv.nvmlShutdown()
        except Exception:
            pass

    def reset(self, retry_now=True):
        """Drop cached NVML state after sleep/hibernate or a driver reset."""
        self._shutdown_nvml()
        self.ok = False
        self._handle = None
        self._nvml = None
        self._next_retry = 0.0 if retry_now else time.time() + self.RETRY_S
        self._cli_next = 0.0
        self._cli_last = None
        if retry_now:
            self._try_init()

    def on_resume(self):
        # Windows 休眠/睡眠唤醒后 NVML 上下文经常失效：必须 shutdown 后重新 init
        self.reset(retry_now=True)

    def _try_init(self):
        now = time.time()
        if now < self._next_retry:
            return self.ok
        self._next_retry = now + self.RETRY_S
        try:
            import pynvml
            # 休眠恢复后直接 nvmlInit() 可能提示「已初始化」但设备句柄已失效，
            # 先 nvmlShutdown 清掉旧上下文再重新初始化。
            try:
                pynvml.nvmlShutdown()
            except Exception:
                pass
            pynvml.nvmlInit()
            h = pynvml.nvmlDeviceGetHandleByIndex(0)
            name = pynvml.nvmlDeviceGetName(h)
            if isinstance(name, bytes):
                name = name.decode("utf-8", "replace")
            self._nvml = pynvml
            self._handle = h
            self.name = short_gpu_name(name)
            self.ok = True
            self._cli_last = None
        except Exception:
            try:
                import pynvml
                pynvml.nvmlShutdown()
            except Exception:
                pass
            self.ok = False
            self._nvml = None
            self._handle = None
        return self.ok

    @staticmethod
    def _nvidia_smi():
        for p in (
            os.path.join(os.environ.get("SystemRoot", r"C:\Windows"),
                         "System32", "nvidia-smi.exe"),
            os.path.join(os.environ.get("ProgramFiles", r"C:\Program Files"),
                         "NVIDIA Corporation", "NVSMI", "nvidia-smi.exe"),
        ):
            if os.path.exists(p):
                return p
        return "nvidia-smi"

    def _read_cli(self):
        """Fallback via nvidia-smi when in-process NVML stays unavailable."""
        now = time.time()
        if now < self._cli_next:
            return self._cli_last
        self._cli_next = now + self.CLI_RETRY_S
        try:
            q = "name,utilization.gpu,temperature.gpu,memory.used,memory.total,power.draw"
            kw = {}
            if os.name == "nt":
                kw["creationflags"] = 0x08000000  # CREATE_NO_WINDOW
            p = subprocess.run([self._nvidia_smi(), "--query-gpu=" + q,
                                "--format=csv,noheader,nounits"],
                               stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                               text=True, timeout=3, **kw)
            out = (p.stdout or "").strip()
            if p.returncode != 0 or not out:
                self._cli_last = None
                return None
            parts = [x.strip() for x in out.splitlines()[0].split(",")]
            if len(parts) < 6:
                self._cli_last = None
                return None
            name = parts[0]
            util = int(float(parts[1]))
            temp = int(float(parts[2]))
            mu = float(parts[3])       # MiB
            mt = float(parts[4])
            try:
                pwr = float(parts[5])
                if pwr <= 0 or pwr > 1000:
                    pwr = None
            except Exception:
                pwr = None
            res = (util, temp, mu * 1048576.0 / GIB, mt * 1048576.0 / GIB, pwr)
            if name:
                self.name = short_gpu_name(name)
            self._cli_last = res
            return res
        except Exception:
            self._cli_last = None
            return None

    def read(self):
        if not self.ok:
            if time.time() >= self._next_retry:
                self._try_init()
            if not self.ok:
                return self._read_cli()
        try:
            nv, h = self._nvml, self._handle
            util = nv.nvmlDeviceGetUtilizationRates(h).gpu
            mem = nv.nvmlDeviceGetMemoryInfo(h)
            temp = nv.nvmlDeviceGetTemperature(h, nv.NVML_TEMPERATURE_GPU)
            try:
                pwr = nv.nvmlDeviceGetPowerUsage(h) / 1000.0
            except Exception:
                pwr = None
            return int(util), int(temp), mem.used / GIB, mem.total / GIB, pwr
        except Exception:
            # GPU/driver reset or vanished (常见于休眠唤醒): reset NVML, fallback to CLI
            self.reset(retry_now=False)
            return self._read_cli()


# ---- CPU / memory temperatures + power ----------------------------------------
# Windows has no unprivileged API for CPU package / DIMM temperatures or CPU package
# power.  Two sources, in order of preference:
#  1. The isolated sensor helper (pc/sensor_helper.py -> LibreHardwareMonitorLib +
#     PawnIO kernel driver).  Runs in its own process; the console feeds its latest
#     readings into set_lhm_sensors().  This is the normal path, no AIDA64 needed.
#  2. AIDA64's "AIDA64_SensorValues" shared memory mapping, only if AIDA64 happens
#     to be running (TCPUPKG -> CPU temp, hottest TDIMM* -> RAM temp, PCPUPKG ->
#     CPU package power).  The console never launches AIDA64.
# GPU temperature + power always come from NVML (GpuReader), independent of both.
# Readings that are missing are simply left out of the telemetry sample.
TEMP_NONE = -100.0
# keep in sync with MonitorTab.vue (TEMP_RULES) and firmware ui.c (TEMP_*_WARN/HOT)
TEMP_WARN = {"cpu": 80.0, "gpu": 75.0, "ram": 55.0}
TEMP_HOT = {"cpu": 90.0, "gpu": 85.0, "ram": 65.0}
# estimated power of everything except CPU package and GPU (board, RAM, SSDs/HDDs,
# fans, peripherals) used for the "whole machine" reading
PWR_BASE_W = 50.0

# Latest readings pushed by the sensor helper (see box3_hub_gui._sensor_helper_pump).
_LHM_LOCK = threading.Lock()
_LHM_DATA = {}
_LHM_TS = 0.0
_LHM_TTL = 8.0            # helper emits every 1 s; older than this = stale, ignore


def set_lhm_sensors(data, ts=None):
    """Store the helper's latest readings: {"ctemp": int, "rtemp": int, "cpup": float}."""
    global _LHM_DATA, _LHM_TS
    if not isinstance(data, dict):
        return
    clean = {}
    for k in ("ctemp", "rtemp"):
        v = data.get(k)
        if isinstance(v, (int, float)) and not isinstance(v, bool) and -20 <= float(v) <= 130:
            clean[k] = int(round(float(v)))
    v = data.get("cpup")
    if isinstance(v, (int, float)) and not isinstance(v, bool) and 0.0 < float(v) < 500.0:
        clean["cpup"] = round(float(v), 1)
    if not clean:
        return
    with _LHM_LOCK:
        _LHM_DATA = clean
        _LHM_TS = time.time() if ts is None else float(ts)


def get_lhm_sensors():
    """Fresh readings from the helper, or {} when the helper is absent/stale."""
    with _LHM_LOCK:
        if not _LHM_DATA or time.time() - _LHM_TS > _LHM_TTL:
            return {}
        return dict(_LHM_DATA)


class TempReader:
    """CPU / memory temperatures and CPU / GPU power (Windows).

    Sources AIDA64's shared memory block when AIDA64 is already running; never
    launches it.  read() -> (cpu_c, ram_c), read_power() -> (cpu_w, gpu_w); each
    value is a float or None.
    """

    SHM_NAME = "AIDA64_SensorValues"
    _ITEM = re.compile(r"<(?:temp|pwr)>\s*<id>([^<]*)</id>\s*<label>([^<]*)</label>"
                       r"\s*<value>([^<]*)</value>", re.I)

    def __init__(self):
        self._k32 = None
        self._ct = None
        self._mbi = None
        if os.name != "nt":
            return
        try:
            import ctypes
            k = ctypes.WinDLL("kernel32", use_last_error=True)
            k.OpenFileMappingW.restype = ctypes.c_void_p
            k.OpenFileMappingW.argtypes = [ctypes.c_uint32, ctypes.c_int, ctypes.c_wchar_p]
            k.MapViewOfFile.restype = ctypes.c_void_p
            k.MapViewOfFile.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_uint32,
                                        ctypes.c_uint32, ctypes.c_size_t]
            k.UnmapViewOfFile.argtypes = [ctypes.c_void_p]
            k.CloseHandle.argtypes = [ctypes.c_void_p]
            k.VirtualQuery.restype = ctypes.c_size_t
            k.VirtualQuery.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t]

            class _MBI(ctypes.Structure):
                _fields_ = [("BaseAddress", ctypes.c_void_p),
                            ("AllocationBase", ctypes.c_void_p),
                            ("AllocationProtect", ctypes.c_uint32),
                            ("PartitionId", ctypes.c_uint16),
                            ("RegionSize", ctypes.c_size_t),
                            ("State", ctypes.c_uint32),
                            ("Protect", ctypes.c_uint32),
                            ("Type", ctypes.c_uint32)]
            self._k32, self._ct, self._mbi = k, ctypes, _MBI()
        except Exception:
            self._k32 = None

    def _read_items(self):
        k, ct = self._k32, self._ct
        if k is None:
            return None
        h = k.OpenFileMappingW(4, 0, self.SHM_NAME)          # FILE_MAP_READ
        if not h:
            return None
        try:
            p = k.MapViewOfFile(h, 4, 0, 0, 0)
            if not p:
                return None
            try:
                size = k.VirtualQuery(p, ct.byref(self._mbi), ct.sizeof(self._mbi))
                n = self._mbi.RegionSize if size else 4096
                raw = ct.string_at(p, min(int(n), 65536))
            finally:
                k.UnmapViewOfFile(p)
        finally:
            k.CloseHandle(h)
        txt = raw.split(b"\x00", 1)[0].decode("latin-1", "ignore")
        items = {}
        for m in self._ITEM.finditer(txt):
            try:
                items[m.group(1).strip()] = float(m.group(3))
            except ValueError:
                pass
        return items

    @staticmethod
    def _pick(items):
        cpu = None
        for k in ("TCPUPKG", "TCPU", "TCPUIAC", "TCPU1PKG"):
            if k in items:
                cpu = items[k]
                break
        dimms = [v for k, v in items.items() if k.startswith("TDIMM")]
        ram = max(dimms) if dimms else None
        if cpu is not None and not (-20.0 <= cpu <= 130.0):
            cpu = None
        if ram is not None and not (-20.0 <= ram <= 110.0):
            ram = None
        return (int(round(cpu)) if cpu is not None else None,
                int(round(ram)) if ram is not None else None)

    @staticmethod
    def _pick_power(items):
        cpu = items.get("PCPUPKG")
        if cpu is None and ("PCPUIAC" in items or "PCPUGTC" in items):
            cpu = items.get("PCPUIAC", 0.0) + items.get("PCPUGTC", 0.0)
        gpu = items.get("PGPU1")
        if cpu is not None and not (-5.0 <= cpu <= 500.0):
            cpu = None
        if gpu is not None and not (-5.0 <= gpu <= 1000.0):
            gpu = None
        return (round(float(cpu), 1) if cpu is not None else None,
                round(float(gpu), 1) if gpu is not None else None)

    def read(self):
        ext = get_lhm_sensors()
        if "ctemp" in ext or "rtemp" in ext:
            return ext.get("ctemp"), ext.get("rtemp")
        items = self._read_items()
        if items:
            cpu, ram = self._pick(items)
            if cpu is not None or ram is not None:
                return cpu, ram
        return None, None

    def read_power(self):
        ext = get_lhm_sensors()
        if "cpup" in ext:
            return ext["cpup"], None      # GPU power comes from NVML (GpuReader)
        items = self._read_items()
        if items:
            return self._pick_power(items)
        return None, None


class DiskReader:
    """Per-volume capacity + physical-disk read/write speed (for the device disk page).

    psutil reports capacity per volume/partition (C:, D:, /, ...) but I/O counters per
    physical disk (Windows: PhysicalDriveN, Linux: sda/nvme0n1, macOS: diskN).  Each volume
    is mapped to the physical disk it lives on (Windows IOCTL_VOLUME_GET_VOLUME_DISK_EXTENTS,
    POSIX by device name), then read/write bytes-per-second are derived from the delta of
    two samples.  Volumes that cannot be queried (e.g. BitLocker-locked, empty CD-ROM) are
    skipped.  Output rows: {"n": "C:", "p": 88.4, "u": 822.8, "t": 930.4, "r": bps, "w": bps}
    """
    MAX_VOLUMES = 12          # keep in sync with firmware UI_MAX_DISKS / RX_LINE_MAX
    MAP_TTL = 30.0

    def __init__(self):
        self._win = (os.name == "nt")
        self._map = {}        # volume name -> physical disk key (or None if unmapped)
        self._map_t = 0.0
        self._prev = None     # physical disk key -> (read_bytes, write_bytes)
        self._prev_t = None
        self._k32 = None
        if self._win:
            try:
                import ctypes
                from ctypes import wintypes
                k32 = ctypes.WinDLL("kernel32", use_last_error=True)
                k32.CreateFileW.restype = ctypes.c_void_p
                k32.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD,
                                            ctypes.c_void_p, wintypes.DWORD, wintypes.DWORD,
                                            ctypes.c_void_p]
                k32.DeviceIoControl.argtypes = [ctypes.c_void_p, wintypes.DWORD, ctypes.c_void_p,
                                                wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD,
                                                ctypes.POINTER(wintypes.DWORD), ctypes.c_void_p]
                k32.CloseHandle.argtypes = [ctypes.c_void_p]
                self._k32 = k32
            except Exception:
                self._k32 = None

    def _win_disk_key(self, letter):
        """'C:' -> 'PhysicalDrive3' via IOCTL_VOLUME_GET_VOLUME_DISK_EXTENTS."""
        if self._k32 is None:
            return None
        try:
            import ctypes
            from ctypes import wintypes
            h = self._k32.CreateFileW("\\\\.\\" + letter, 0, 3, None, 3, 0, None)
            if not h or h == ctypes.c_void_p(-1).value:
                return None
            try:
                buf = ctypes.create_string_buffer(512)
                n = wintypes.DWORD(0)
                if not self._k32.DeviceIoControl(h, 0x00560000, None, 0, buf, 512,
                                                 ctypes.byref(n), None):
                    return None
                cnt = struct.unpack_from("<I", buf.raw, 0)[0]
                if cnt <= 0:
                    return None
                off = 8 if ctypes.sizeof(ctypes.c_void_p) == 8 else 4   # DISK_EXTENT alignment
                return "PhysicalDrive%d" % struct.unpack_from("<I", buf.raw, off)[0]
            finally:
                self._k32.CloseHandle(h)
        except Exception:
            return None

    @staticmethod
    def _posix_disk_key(device, keys):
        base = os.path.basename(device or "")
        if not base:
            return None
        # /dev/mapper/xxx -> /dev/dm-0 这类符号链接：解析真实设备名后再匹配
        candidates = [base]
        try:
            real = os.path.basename(os.path.realpath(device))
            if real and real != base:
                candidates.append(real)
        except OSError:
            pass
        for cand0 in candidates:
            if cand0 in keys:
                return cand0
            for cand in (re.sub(r"p\d+$", "", cand0), re.sub(r"s\d+$", "", cand0),
                         re.sub(r"\d+$", "", cand0)):
                if cand and cand in keys:
                    return cand
        return None

    def read(self):
        now = time.time()
        try:
            io = psutil.disk_io_counters(perdisk=True) or {}
        except Exception:
            io = {}
        rates = {}
        if self._prev is not None and self._prev_t is not None and now > self._prev_t:
            dt = now - self._prev_t
            for k, c in io.items():
                p = self._prev.get(k)
                if p is not None:
                    rates[k] = (max(0.0, (c.read_bytes - p[0]) / dt),
                                max(0.0, (c.write_bytes - p[1]) / dt))
        if io:
            self._prev = {k: (c.read_bytes, c.write_bytes) for k, c in io.items()}
            self._prev_t = now

        keys = set(io.keys())
        if now - self._map_t > self.MAP_TTL:
            self._map = {}
            self._map_t = now
        out = []
        try:
            parts = psutil.disk_partitions(all=False)
        except Exception:
            parts = []
        for p in parts:
            mp = p.mountpoint
            if self._win:
                if not re.match(r"^[A-Za-z]:[\\/]?$", mp):
                    continue
                name = mp[:2].upper()
            else:
                # Linux: 跳过 snap 只读镜像 / loop 设备 / 虚拟文件系统
                if (p.fstype or "").lower() in ("squashfs", "iso9660"):
                    continue
                if (p.device or "").startswith("/dev/loop"):
                    continue
                if mp == "/snap" or mp.startswith(("/snap/", "/var/snap/")):
                    continue
                name = mp
            try:
                du = psutil.disk_usage(mp)
            except Exception:
                continue
            if du.total <= 0:
                continue
            key = self._map.get(name, 0)
            if key == 0:
                key = self._win_disk_key(name) if self._win else self._posix_disk_key(p.device, keys)
                self._map[name] = key
            r, w = rates.get(key, (0.0, 0.0)) if key else (0.0, 0.0)
            out.append({
                "n": name,
                "p": round(float(du.percent), 1),
                "u": round(du.used / GIB, 1),
                "t": round(du.total / GIB, 1),
                "r": int(r),
                "w": int(w),
            })
        root = (os.environ.get("SystemDrive", "C:") + ":").upper() if self._win else "/"
        out.sort(key=lambda d: (0 if d["n"] == root else 1, d["n"]))
        return out[:self.MAX_VOLUMES]


class Sampler:
    def __init__(self):
        host = socket.gethostname()
        host = "".join(ch for ch in host if 32 <= ord(ch) < 127)[:18]
        self.host = host or "PC"
        self.gpu = GpuReader()
        self.temps = self._make_temp_reader()
        self.disks = DiskReader()
        self.boot_time = psutil.boot_time()
        self._prev_net = None
        self._prev_net_t = None
        self._last_sample_t = None
        psutil.cpu_percent(interval=None)
        psutil.cpu_percent(percpu=True, interval=None)
        self._net_totals()

    @staticmethod
    def _make_temp_reader():
        """Windows: LHM/AIDA64 (TempReader); Linux: sysfs hwmon + RAPL."""
        if os.name == "nt":
            return TempReader()
        try:
            from sensors_linux import LinuxSensors
            return LinuxSensors()
        except Exception:
            return TempReader()

    @staticmethod
    def _net_totals():
        total_rx = total_tx = 0
        stats = psutil.net_if_stats()
        for name, io in psutil.net_io_counters(pernic=True).items():
            st = stats.get(name)
            if st is None or not st.isup:
                continue
            if "loopback" in name.lower():
                continue
            total_rx += io.bytes_recv
            total_tx += io.bytes_sent
        return total_rx, total_tx

    def sample(self):
        now = time.time()
        # 睡眠/休眠唤醒后（采样时钟出现大跳变）主动重置 NVML 上下文，
        # 否则旧进程里的 NVML 可能一直失效导致显卡/功耗永久显示「--」。
        if self._last_sample_t is not None and now - self._last_sample_t > 15.0:
            try:
                self.gpu.on_resume()
            except Exception:
                pass
        self._last_sample_t = now
        cpu = psutil.cpu_percent(interval=None)
        cores = psutil.cpu_percent(percpu=True, interval=None)

        try:
            sf = psutil.cpu_freq()
            freq = int(round(sf.current)) if sf and sf.current else 0
        except Exception:
            freq = 0

        vm = psutil.virtual_memory()
        try:
            du = psutil.disk_usage(DISK_ROOT)
            disk = {"disk": round(du.percent, 1),
                    "disk_u": round(du.used / GIB, 1),
                    "disk_t": round(du.total / GIB, 1)}
        except Exception:
            disk = {"disk": 0.0, "disk_u": 0.0, "disk_t": 0.0}

        rx_bps = tx_bps = 0.0
        try:
            nr, nt = self._net_totals()
            if self._prev_net is not None and now > self._prev_net_t:
                dt = now - self._prev_net_t
                rx_bps = max(0.0, (nr - self._prev_net[0]) / dt)
                tx_bps = max(0.0, (nt - self._prev_net[1]) / dt)
            self._prev_net = (nr, nt)
            self._prev_net_t = now
        except Exception:
            pass

        data = {
            "cpu": round(cpu, 1),
            "cores": [int(round(c)) for c in cores[:32]],
            "freq": freq,
            "ram": round(vm.percent, 1),
            "ram_u": round(vm.used / GIB, 1),
            "ram_t": round(vm.total / GIB, 1),
            "net_rx": int(rx_bps),
            "net_tx": int(tx_bps),
        }
        data.update(disk)
        try:
            data["disks"] = self.disks.read()
        except Exception:
            data["disks"] = []
        data["up"] = int(now - self.boot_time)
        data["host"] = self.host

        ct = rt = cp = ap_gpu = None
        try:
            ct, rt = self.temps.read()
            cp, ap_gpu = self.temps.read_power()
        except Exception:
            pass
        if ct is not None:
            data["ctemp"] = ct
        if rt is not None:
            data["rtemp"] = rt

        gp = ap_gpu
        g = self.gpu.read()
        if g is not None:
            util, temp, vram_u, vram_t = g[:4]
            if len(g) > 4 and g[4] is not None:
                gp = round(float(g[4]), 1)
            data.update({
                "gpu": util,
                "gtemp": temp,
                "gpu_name": self.gpu.name,
                "vram_u": round(vram_u, 1),
                "vram_t": round(vram_t, 1),
            })
        if cp is not None:
            data["cpup"] = cp
        if gp is not None:
            data["gpup"] = gp
        if cp is not None and gp is not None:
            # whole-machine estimate: CPU package + GPU + fixed base for the rest.
            # Only meaningful when both major consumers are known: a missing CPU
            # reading must NOT be treated as 0 W (that made the total far too low
            # whenever AIDA64 was not running).
            data["pwr"] = round(PWR_BASE_W + cp + gp, 1)
        return data


# --------------------------------------------------------------------------
# WorkBuddy credits + daily check-in (via the client's own runtime / oracle)
# --------------------------------------------------------------------------
class WbError(RuntimeError):
    def __init__(self, msg, login=False, detail=""):
        super().__init__(msg)
        self.login = login
        self.detail = detail


def _wb_already_checked(code, body):
    if body.get("code") == 10001:
        return True
    if body.get("code") is not None:
        return False
    msg = str(body.get("msg") or "").lower()
    hints = ("已签", "already check", "already sign", "duplicate", "repeat")
    return code != 200 and any(h in msg for h in hints)


def _wb_api(path, retries=1):
    if wb_oracle is None:
        load_wb_oracle()
    if wb_oracle is None:
        raise WbError("缺少客户端接口")
    last = None
    for i in range(retries + 1):
        try:
            code, body = wb_oracle.request("POST", path, {}, here=WB_ORACLE_DIR, timeout=45)
        except Exception as e:
            if wb_oracle is not None and isinstance(e, wb_oracle.OracleTransportError):
                last = e
                if i < retries:
                    time.sleep(2.0)
                    continue
                raise WbError("网络错误", detail=str(e))
            login = False
            try:
                login = wb_oracle.exit_code_for(e) == wb_oracle.EXIT_LOGIN
            except Exception:
                pass
            raise WbError("登录已过期" if login else "客户端异常", login=login,
                          detail="%s: %s" % (type(e).__name__, str(e)[:300]))
        if code >= 500 and i < retries:
            last = e_msg(code)
            time.sleep(2.0)
            continue
        return code, body
    raise WbError("网络错误" if last is not None and isinstance(last, Exception) else "接口错误")


def e_msg(code):
    return "HTTP %s" % code


def _wb_err_snapshot(status, ok=0):
    return {
        "ok": ok, "valid": 0, "bal": 0.0, "tot": 0.0,
        "streak": 0, "daily": 0, "earned": 0, "days": 0,
        "today": 0, "checked": 0, "status": status[:16],
        "upd": time.strftime("%H:%M:%S"),
    }


def wb_snapshot(do_checkin=True):
    """Query credits + streak and perform today's check-in if still pending."""
    now_s = time.strftime("%H:%M:%S")

    code, body = _wb_api(WB_STATUS_PATH)
    if code == 401:
        raise WbError("登录已过期", login=True)
    if code != 200 or (body.get("code") not in (0, None)):
        return _wb_err_snapshot("状态查询失败")
    d = body.get("data") or {}

    active = bool(d.get("active", True))
    today = bool(d.get("today_checked_in"))
    daily = int(d.get("daily_credit") or d.get("today_credit") or 0)
    tomorrow = int(d.get("tomorrow_credit") or daily)
    streak = int(d.get("streak_days") or 0)
    days = int(d.get("cumulative_days") or 0)
    earned = int(d.get("total_credits") or 0)
    checked_now = False

    if not active:
        status = "签到活动已结束"
    elif today:
        status = "今日已签到"
    else:
        status = "准备签到"
        if do_checkin:
            c2, b2 = _wb_api(WB_CHECKIN_PATH)
            if c2 == 401:
                raise WbError("登录已过期", login=True)
            if b2.get("code") == 0:
                dd = b2.get("data") or {}
                checked_now = True
                today = True
                daily = int(dd.get("credit") or daily)
                streak = int(dd.get("streak_days") or streak)
                if days:
                    days += 1
                earned += daily
                status = "签到成功 +%d" % daily
            elif _wb_already_checked(c2, b2):
                today = True
                status = "今日已签到"
            else:
                status = "签到失败"

    # credit packages summary (/billing/... public path, not /v2/...)
    bal = 0.0
    tot = 0.0
    ok = 0
    try:
        c3, b3 = _wb_api(WB_SUMMARY_PATH)
        if c3 == 401:
            raise WbError("登录已过期", login=True)
        if c3 == 200:
            sd = b3.get("data") or {}
            pkgs = sd.get("Packages") or []
            try:
                bal = sum(float(p.get("CycleRemainCapacity") or 0) for p in pkgs)
                tot = sum(float(p.get("CycleTotalCapacity") or 0) for p in pkgs)
            except (TypeError, ValueError):
                bal = tot = 0.0
            if not pkgs:
                try:
                    bal = float(sd.get("TotalCredits") or 0)
                except (TypeError, ValueError):
                    bal = 0.0
            ok = 1
        else:
            status = "额度查询失败"
    except WbError as e:
        if e.login:
            raise
        status = "额度查询失败"

    return {
        "ok": ok, "valid": 1,
        "bal": round(bal, 2), "tot": round(tot, 2),
        "streak": streak, "daily": daily, "earned": earned, "days": days,
        "today": 1 if today else 0, "checked": 1 if checked_now else 0,
        "status": status[:16], "upd": now_s,
    }


def wb_login_info():
    """Non-secret summary of the local WorkBuddy login state (never exposes the token)."""
    info = {
        "path": WB_AUTH_FILE, "exists": False, "mtime": 0.0, "updated": "",
        "stamp": "", "expires_at": 0, "remain_days": None, "expired": False,
        "uid_tail": "", "account_type": "",
    }
    try:
        st = os.stat(WB_AUTH_FILE)
    except OSError:
        return info
    info["exists"] = True
    info["mtime"] = round(st.st_mtime, 2)
    info["updated"] = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(st.st_mtime))
    info["stamp"] = "%d:%d" % (int(st.st_mtime), st.st_size)
    try:
        with open(WB_AUTH_FILE, "r", encoding="utf-8") as f:
            d = json.load(f)
    except Exception:
        return info
    auth = d.get("auth") or {}
    exp = auth.get("expiresAt")
    if isinstance(exp, (int, float)) and exp > 0:
        exp_s = exp / 1000.0 if exp > 1e11 else float(exp)
        info["expires_at"] = int(exp_s)
        info["remain_days"] = round((exp_s - time.time()) / 86400.0, 1)
        info["expired"] = exp_s <= time.time()
    acc = d.get("account") or {}
    uid = str(acc.get("uid") or "")
    info["uid_tail"] = uid[-6:]
    info["account_type"] = str(acc.get("type") or "")
    return info


def wb_find_client_exe():
    """Locate the WorkBuddy desktop launcher (used to refresh an expired login)."""
    cands = []
    for env in ("ProgramFiles", "ProgramFiles(x86)"):
        pf = os.environ.get(env)
        if pf:
            cands.append(os.path.join(pf, "WorkBuddy", "WorkBuddy.exe"))
    la = os.environ.get("LOCALAPPDATA")
    if la:
        cands.append(os.path.join(la, "Programs", "WorkBuddy", "WorkBuddy.exe"))
    for c in cands:
        if os.path.isfile(c):
            return c
    return ""


def wb_client_running():
    try:
        for p in psutil.process_iter(["name"]):
            n = (p.info.get("name") or "").lower()
            if n in ("workbuddy-app.exe", "workbuddy.exe"):
                return True
    except Exception:
        pass
    return False


def wb_start_client():
    exe = wb_find_client_exe()
    if not exe:
        return False, "未找到 WorkBuddy 客户端（%s）" % (
            os.path.join(os.environ.get("ProgramFiles", "C:\\Program Files"), "WorkBuddy", "WorkBuddy.exe"))
    try:
        flags = 0
        if os.name == "nt":
            flags = (getattr(subprocess, "DETACHED_PROCESS", 0)
                     | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0))
        subprocess.Popen([exe], cwd=os.path.dirname(exe), stdin=subprocess.DEVNULL,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         close_fds=True, creationflags=flags)
        return True, "已启动 WorkBuddy 客户端"
    except Exception as e:
        return False, "启动 WorkBuddy 客户端失败: %s" % e


def wb_login_probe():
    """Can the local login state be decrypted right now? Returns (ok, detail)."""
    if wb_oracle is None:
        load_wb_oracle()
    if wb_oracle is None or not hasattr(wb_oracle, "check"):
        return False, "缺少客户端接口"
    try:
        chk = wb_oracle.check(here=WB_ORACLE_DIR, timeout=25)
    except Exception as e:
        return False, str(e) or type(e).__name__
    return bool(chk.get("ok")), chk


def wb_refresh_login(open_client=True, wait_s=30.0, log=None, should_stop=None):
    """Refresh the WorkBuddy login state.

    Re-reads the local login file via wb_oracle; if the token is expired or
    cannot be decrypted, starts the WorkBuddy desktop client (which refreshes
    the token on launch) and waits for the login file to change / become valid.

    Returns {"ok": bool, "action": "valid|client_refresh|need_login", "detail": str}.
    """
    def say(msg):
        if log is not None:
            try:
                log(msg)
            except Exception:
                pass

    info0 = wb_login_info()
    ok0, d0 = wb_login_probe()
    if ok0 and info0.get("exists") and not info0.get("expired"):
        remain = info0.get("remain_days")
        return {"ok": True, "action": "valid",
                "detail": "登录信息有效" + ("（剩余 %s 天）" % remain if remain is not None else "")}

    why = "登录已过期" if info0.get("expired") else (
        (d0 if isinstance(d0, str) and d0 else "登录态无法读取"))
    say("登录信息需要更新：%s" % why)

    if open_client:
        if wb_client_running():
            say("WorkBuddy 客户端已在运行，等待其刷新登录态…")
        else:
            ok, msg = wb_start_client()
            say(msg)
            if not ok:
                pass
        stamp0 = info0.get("stamp") or ""
        t0 = time.time()
        while time.time() - t0 < max(3.0, float(wait_s)):
            if should_stop is not None and should_stop():
                break
            time.sleep(1.5)
            info1 = wb_login_info()
            stamp1 = info1.get("stamp") or ""
            if info1.get("exists") and stamp1 and stamp1 != stamp0:
                ok1, _ = wb_login_probe()
                if ok1 and not info1.get("expired"):
                    remain1 = info1.get("remain_days")
                    return {"ok": True, "action": "client_refresh",
                            "detail": "登录信息已更新（%s%s）" % (
                                info1.get("updated"),
                                "，剩余 %s 天" % remain1 if remain1 is not None else "")}
                stamp0 = stamp1
        info2 = wb_login_info()
        ok2, _ = wb_login_probe()
        if ok2 and info2.get("exists") and not info2.get("expired"):
            return {"ok": True, "action": "client_refresh", "detail": "登录信息已刷新"}

    info = wb_login_info()
    if not info.get("exists"):
        return {"ok": False, "action": "need_login",
                "detail": "未找到登录态文件，请打开 WorkBuddy 客户端登录"}
    if info.get("expired"):
        return {"ok": False, "action": "need_login",
                "detail": "登录已过期，请在 WorkBuddy 客户端重新登录"}
    return {"ok": False, "action": "need_login",
            "detail": "登录态无法读取，请在 WorkBuddy 客户端重新登录"}


class WbWorker:
    """Serialises WB snapshot requests; runs subprocess oracle calls off the UI loop."""

    def __init__(self, link, enabled=True):
        self.link = link
        self.enabled = enabled
        self._busy = threading.Lock()
        self.last = None
        self.on_result = None

    def request(self, auto_checkin=True):
        if not self.enabled:
            return
        if not self._busy.acquire(blocking=False):
            return
        t = threading.Thread(target=self._run, args=(auto_checkin,), daemon=True)
        t.start()

    def _run(self, auto_checkin):
        try:
            try:
                self.link.send_line("WB_BUSY")
            except Exception:
                pass
            try:
                snap = wb_snapshot(do_checkin=auto_checkin)
            except Exception as e:
                snap = _wb_err_snapshot("登录已过期" if getattr(e, "login", False) else
                                        (str(e) or "查询失败")[:16])
                log("WorkBuddy 查询失败: %s%s" % (e, (" · " + e.detail) if getattr(e, "detail", "") else ""))
            self.last = snap
            if self.on_result is not None:
                try:
                    self.on_result(snap)
                except Exception:
                    pass
            try:
                self.link.send_line("WB " + json.dumps(snap, ensure_ascii=False, separators=(",", ":")))
            except Exception:
                pass
            if snap.get("valid"):
                log("WorkBuddy: %s | 余额 %.2f / %.0f | 连续 %d 天 | 累计 %d 天"
                    % (snap["status"], snap["bal"], snap["tot"], snap["streak"], snap["days"]))
        finally:
            self._busy.release()


# --------------------------------------------------------------------------
# 豆包工作（DoubaoWork）签到：读取客户端登录态 -> 无头浏览器打开活动页 -> 自动签到
# （实现见 doubao_checkin.py；这里只做协议封装，和 WbWorker 同构）
# --------------------------------------------------------------------------
def _db_err_snapshot(status, ok=0):
    return {
        "ok": ok, "valid": 0, "today": 0, "checked": 0,
        "daily": 0, "earned": 0, "total": 0, "plan": 0, "gift": 0, "status": status[:16],
        "upd": time.strftime("%H:%M:%S"),
    }


def db_env_info():
    """豆包工作运行环境摘要（是否安装/运行/浏览器），不含任何凭据。"""
    if dbc is None:
        return {"installed": False, "running": False, "exe": "", "data_dir": "",
                "browser": "", "browser_path": "", "error": "缺少 doubao_checkin 模块"}
    try:
        return dbc.env_info()
    except Exception as e:
        return {"installed": False, "running": False, "exe": "", "data_dir": "",
                "browser": "", "browser_path": "", "error": str(e)[:120]}


def db_snapshot(do_checkin=True):
    """查询豆包工作今日签到状态；未签到且 do_checkin=True 时自动完成签到。"""
    if dbc is None:
        return _db_err_snapshot("缺少豆包模块")
    try:
        snap = dbc.db_snapshot(do_checkin=do_checkin, log=log)
    except Exception as e:
        log("豆包签到异常: %s: %s" % (type(e).__name__, str(e)[:160]))
        return _db_err_snapshot("豆包签到异常")
    return snap


class DbWorker:
    """Serialises DoubaoWork check-in snapshots; runs headless browser off the UI loop."""

    def __init__(self, link, enabled=True):
        self.link = link
        self.enabled = enabled
        self._busy = threading.Lock()
        self.last = None
        self.on_result = None

    def request(self, auto_checkin=True):
        if not self.enabled:
            return
        if not self._busy.acquire(blocking=False):
            return
        t = threading.Thread(target=self._run, args=(auto_checkin,), daemon=True)
        t.start()

    def _run(self, auto_checkin):
        try:
            try:
                self.link.send_line("DB_BUSY")
            except Exception:
                pass
            try:
                snap = db_snapshot(do_checkin=auto_checkin)
            except Exception as e:
                snap = _db_err_snapshot((str(e) or "查询失败")[:16])
                log("豆包签到查询失败: %s" % e)
            self.last = snap
            if self.on_result is not None:
                try:
                    self.on_result(snap)
                except Exception:
                    pass
            try:
                self.link.send_line("DB " + json.dumps(snap, ensure_ascii=False, separators=(",", ":")))
            except Exception:
                pass
            if snap.get("valid"):
                log("豆包工作: %s | 可用 %d 点（套餐 %d + 赠送 %d）| 累计 %d 点 | 每日 +%d"
                    % (snap["status"], snap.get("total", 0), snap.get("plan", 0),
                       snap.get("gift", 0), snap["earned"], snap["daily"]))
        finally:
            self._busy.release()


# --------------------------------------------------------------------------
# speech recognition (sherpa-onnx offline, local model in pc/models)
# --------------------------------------------------------------------------
class VoiceError(RuntimeError):
    pass


def find_asr_model():
    if not os.path.isdir(MODELS_DIR):
        return None
    for root, _dirs, files in os.walk(MODELS_DIR):
        if "tokens.txt" not in files:
            continue
        onnx = [f for f in files if f.endswith(".onnx")]
        if not onnx:
            continue
        lname = root.lower()
        kind = None
        if "paraformer" in lname:
            kind = "paraformer"
        elif "sense" in lname and "voice" in lname:
            kind = "sense_voice"
        if not kind:
            continue
        preferred = ["model.int8.onnx", "model.onnx"]
        pick = None
        for p in preferred:
            if p in onnx:
                pick = p
                break
        if pick is None:
            plain = [f for f in onnx if not any(k in f.lower() for k in ("encoder", "decoder", "joiner"))]
            pick = (plain or onnx)[0]
        return {"kind": kind, "model": os.path.join(root, pick),
                "tokens": os.path.join(root, "tokens.txt")}
    return None


class AsrEngine:
    def __init__(self):
        self._rec = None
        self._lock = threading.Lock()
        self.info = find_asr_model()
        self.error = None

    def available(self):
        return self.info is not None

    def load(self):
        with self._lock:
            if self._rec is not None:
                return True
            if not self.info:
                self.error = "未找到语音模型"
                return False
            try:
                import sherpa_onnx
                if self.info["kind"] == "paraformer":
                    self._rec = sherpa_onnx.OfflineRecognizer.from_paraformer(
                        paraformer=self.info["model"], tokens=self.info["tokens"],
                        num_threads=2, sample_rate=SAMPLE_RATE, feature_dim=80,
                        decoding_method="greedy_search", provider="cpu")
                else:
                    self._rec = sherpa_onnx.OfflineRecognizer.from_sense_voice(
                        model=self.info["model"], tokens=self.info["tokens"],
                        num_threads=2, use_itn=True, language="zh", provider="cpu")
            except Exception as e:
                self.error = "语音模型加载失败"
                log("ASR 模型加载失败: %s" % e)
                return False
            log("ASR 模型已加载: %s (%s)" % (os.path.basename(os.path.dirname(self.info["model"])), self.info["kind"]))
            return True

    def transcribe(self, pcm_bytes):
        if not self.load():
            raise VoiceError(self.error or "语音识别不可用")
        import numpy as np
        samples = np.frombuffer(pcm_bytes, dtype="<i2").astype(np.float32) / 32768.0
        with self._lock:
            stream = self._rec.create_stream()
            stream.accept_waveform(SAMPLE_RATE, samples)
            self._rec.decode_stream(stream)
            return (stream.result.text or "").strip()


def pcm_rms(pcm_bytes):
    if len(pcm_bytes) < 2:
        return 0.0
    import numpy as np
    a = np.frombuffer(pcm_bytes, dtype="<i2").astype(np.float32)
    if a.size == 0:
        return 0.0
    return float(np.sqrt(np.mean(a * a)))


def save_wav(pcm_bytes, path):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SAMPLE_RATE)
        w.writeframes(pcm_bytes)


# --------------------------------------------------------------------------
# text injection into desktop clients (clipboard + keystrokes)
#   tencent -> WorkBuddy (腾讯 WorkBuddy client)
#   doubao  -> DoubaoWork (豆包工作 client)
# --------------------------------------------------------------------------
VOICE_TARGETS = ("tencent", "doubao")


def normalize_voice_target(target):
    """Map protocol / API aliases to 'tencent' (WorkBuddy) or 'doubao' (DoubaoWork)."""
    t = str(target or "tencent").strip().lower()
    if t in ("doubao", "doubao_voice", "dvoice", "doubaowork", "豆包", "豆包语音助手"):
        return "doubao"
    return "tencent"


def voice_target_label(target):
    return "豆包工作" if normalize_voice_target(target) == "doubao" else "WorkBuddy"


def _find_app_windows(prefixes, require_title=True):
    import win32gui
    import win32process
    found = []

    def cb(hwnd, _):
        if not win32gui.IsWindowVisible(hwnd):
            return
        if win32gui.GetClassName(hwnd) != "Chrome_WidgetWin_1":
            return
        title = win32gui.GetWindowText(hwnd) or ""
        # DoubaoWork keeps a second visible Chromium window without a title
        # (helper / off-screen), so only titled windows are real chat windows.
        if require_title and not title.strip():
            return
        try:
            _, pid = win32process.GetWindowThreadProcessId(hwnd)
            name = (psutil.Process(pid).name() or "").lower()
        except Exception:
            return
        if any(name.startswith(p) for p in prefixes):
            l, t, r, b = win32gui.GetWindowRect(hwnd)
            found.append((hwnd, title, max(1, r - l) * max(1, b - t)))

    win32gui.EnumWindows(cb, None)
    found.sort(key=lambda x: x[2], reverse=True)
    return found


def _find_workbuddy_windows():
    return _find_app_windows(("workbuddy",))


def _find_doubao_windows():
    return _find_app_windows(("doubaowork",))


def _activate_window(hwnd):
    import win32gui
    import win32con
    import win32api
    if win32gui.IsIconic(hwnd):
        win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
    else:
        win32gui.ShowWindow(hwnd, win32con.SW_SHOW)
    try:
        win32api.keybd_event(win32con.VK_MENU, 0, 0, 0)
        win32api.keybd_event(win32con.VK_MENU, 0, win32con.KEYEVENTF_KEYUP, 0)
    except Exception:
        pass
    try:
        win32gui.SetForegroundWindow(hwnd)
    except Exception:
        pass
    time.sleep(0.25)
    return win32gui.GetForegroundWindow() == hwnd


def _set_clipboard(text):
    import win32clipboard
    import win32con
    win32clipboard.OpenClipboard()
    try:
        win32clipboard.EmptyClipboard()
        win32clipboard.SetClipboardData(win32con.CF_UNICODETEXT, text)
    finally:
        win32clipboard.CloseClipboard()


def _press_key(vk, mods=()):
    import win32api
    import win32con
    for m in mods:
        win32api.keybd_event(m, 0, 0, 0)
    time.sleep(0.03)
    win32api.keybd_event(vk, 0, 0, 0)
    time.sleep(0.03)
    win32api.keybd_event(vk, 0, win32con.KEYEVENTF_KEYUP, 0)
    for m in reversed(mods):
        win32api.keybd_event(m, 0, win32con.KEYEVENTF_KEYUP, 0)


def inject_to_app(text, target="tencent", auto_send=True, new_chat=False):
    """Paste text into the current chat of WorkBuddy / DoubaoWork and send it.

    target='tencent' -> WorkBuddy; target='doubao' -> DoubaoWork (豆包工作).
    By default the text goes into the conversation that is already open
    (no Ctrl+N / new-chat shortcut); pass new_chat=True only for tests."""
    text = (text or "").strip()
    if not text:
        raise VoiceError("EMPTY TEXT")
    try:
        import win32con
    except Exception:
        raise VoiceError("PYWIN32 MISSING")
    tgt = normalize_voice_target(target)
    if tgt == "doubao":
        wins = _find_doubao_windows()
        not_found, focus_err = "DOUBAO WINDOW NOT FOUND", "CANNOT FOCUS DOUBAO"
    else:
        wins = _find_workbuddy_windows()
        not_found, focus_err = "WORKBUDDY WINDOW NOT FOUND", "CANNOT FOCUS WORKBUDDY"
    if not wins:
        raise VoiceError(not_found)
    hwnd = wins[0][0]
    if not _activate_window(hwnd):
        raise VoiceError(focus_err)
    _set_clipboard(text)
    time.sleep(0.15)
    if new_chat:
        _press_key(ord("N"), (win32con.VK_CONTROL,))
        time.sleep(0.75)
    _press_key(ord("V"), (win32con.VK_CONTROL,))
    time.sleep(0.30)
    if auto_send:
        _press_key(win32con.VK_RETURN)
        time.sleep(0.25)


def inject_to_workbuddy(text, auto_send=True, new_chat=False):
    """Backward-compatible alias: paste into the current WorkBuddy chat."""
    return inject_to_app(text, target="tencent", auto_send=auto_send, new_chat=new_chat)


class _PausedPort:
    """Serial-port proxy handed to raw ``SHOT`` reads while the reader thread is parked.

    Writes take the link's write lock per call (instead of holding it for the whole
    screenshot), so the telemetry loop can keep sending JSON between screenshot
    chunks without stalling.  Reads and attribute access (``timeout``,
    ``reset_input_buffer``, ``in_waiting`` ...) pass straight through to the port.
    """

    def __init__(self, ser, lock):
        object.__setattr__(self, "_ser", ser)
        object.__setattr__(self, "_lock", lock)

    def write(self, data):
        with self._lock:
            return self._ser.write(data)

    def flush(self):
        with self._lock:
            return self._ser.flush()

    def __getattr__(self, name):
        return getattr(object.__getattribute__(self, "_ser"), name)

    def __setattr__(self, name, value):
        if name in ("_ser", "_lock"):
            object.__setattr__(self, name, value)
        else:
            setattr(object.__getattribute__(self, "_ser"), name, value)


# --------------------------------------------------------------------------
# device link (USB serial or WiFi TCP) with background reader + event queue
# --------------------------------------------------------------------------
class Link:
    """Line-oriented link to the BOX3.

    kind="serial": port is a COM port / tty device (USB Serial/JTAG)
    kind="wifi":   host is the device IP; connects to TCP 8266 where the firmware
                   serves exactly the same line protocol as on USB."""

    def __init__(self, port, on_event=None, kind="serial", host=None):
        self.port = port
        self.kind = kind
        self.host = host
        self.on_event = on_event or (lambda ev, pl: None)
        self.ser = None
        self.failed = False
        self.last_error = ""              # 最近一次读线程异常原因（供重连日志）
        self.last_rx_ts = 0.0             # 最近一次从设备收到字节的时间（链路看门狗）
        self._wlock = threading.Lock()
        self._running = False
        self._thread = None
        self._pause_req = threading.Event()
        self._paused = threading.Event()
        self._paused.set()
        self._pong = None
        self._ver = None
        self._wifi = None
        self.wifi = {}            # latest parsed "WIFI ..." reply from the device
        self.info = {}            # latest parsed "PONG ..." reply
        self._linebuf = bytearray()
        self._audio_remaining = 0
        self._recording = False
        self.pcm = bytearray()

    def is_open(self):
        return self.ser is not None and not self.failed

    def open(self, timeout=0.05):
        self.close()
        if self.kind == "wifi":
            host = self.host or self.port
            if not host:
                raise IOError("未指定设备 IP")
            self.ser = open_tcp(host, BOX3_TCP_PORT, timeout=timeout)
        else:
            self.ser = open_port(self.port, timeout=timeout)
        self.failed = False
        self.last_error = ""
        self.last_rx_ts = time.time()
        self._linebuf = bytearray()
        self._audio_remaining = 0
        self._ver = None
        self._recording = False
        self.pcm = bytearray()
        self._pause_req.clear()
        self._paused.set()
        self._running = True
        self._thread = threading.Thread(target=self._reader, daemon=True)
        self._thread.start()

    def close(self):
        self._running = False
        t = self._thread
        self._thread = None
        if t is not None and t is not threading.current_thread():
            t.join(timeout=1.0)
        ser = self.ser
        self.ser = None
        if ser is not None:
            try:
                ser.close()
            except Exception:
                pass

    def send(self, data):
        # During a raw SHOT read only telemetry JSON may go out: the firmware does
        # not answer telemetry, whereas PING/WIFI/... replies would land next to
        # (or inside) the binary frame and desync it.  Wait for the shot to end.
        if self._pause_req.is_set() and not bytes(data).lstrip().startswith(b"{"):
            deadline = time.time() + 6.0
            while self._pause_req.is_set() and time.time() < deadline:
                time.sleep(0.01)
        ser = self.ser
        if ser is None:
            raise IOError("port closed")
        with self._wlock:
            ser.write(data)
            ser.flush()

    def send_line(self, line):
        if not line.endswith("\n"):
            line += "\n"
        self.send(line.encode("utf-8"))

    def ping(self, timeout=1.5):
        self._pong = None
        try:
            self.send(b"PING\n")
        except Exception:
            return None
        deadline = time.time() + timeout
        while time.time() < deadline:
            if self._pong:
                return self._pong
            time.sleep(0.02)
        return None

    def query_ver(self, timeout=1.2):
        """Ask the firmware for its version banner (VER fw=... project=...)."""
        self._ver = None
        try:
            self.send(b"VER\n")
        except Exception:
            return None
        deadline = time.time() + timeout
        while time.time() < deadline:
            if self._ver:
                return self._ver
            time.sleep(0.02)
        return None

    def query_wifi(self, timeout=1.0):
        """Ask for the device WiFi/BLE status line; returns the parsed dict or None."""
        self._wifi = None
        try:
            self.send(b"WIFI\n")
        except Exception:
            return None
        deadline = time.time() + timeout
        while time.time() < deadline:
            if self._wifi:
                return dict(self._wifi)
            time.sleep(0.02)
        return None

    def wifi_scan(self):
        """Trigger an asynchronous WiFi scan on the device (result arrives via WIFI)."""
        try:
            self.send(b"WIFI_SCAN\n")
            return True
        except Exception:
            return False

    @contextlib.contextmanager
    def paused(self):
        """Park the reader thread and hold the write lock so a raw request/response
        (SHOT) owns the port exclusively.

        NOTE: clear ``_paused`` *before* raising ``_pause_req``.  It is only cleared
        by the reader thread, so a stale "set" from the previous pause would let us
        yield immediately while the reader is still reading -> both threads would
        steal bytes from the same stream (corrupted SHOT frame / stalled link).
        """
        self._paused.clear()
        self._pause_req.set()
        if not self._paused.wait(timeout=1.5):
            self._pause_req.clear()
            raise IOError("等待设备读取线程暂停超时")
        try:
            # Do NOT hold _wlock across the whole screenshot: a write lock held for
            # ~2s (WiFi frame) blocked telemetry JSON and produced 2.3s gaps.  The
            # proxy locks each write individually; Link.send() lets telemetry JSON
            # through and gates every other command until the shot finishes.
            yield _PausedPort(self.ser, self._wlock)
        finally:
            self._pause_req.clear()

    def _reader(self):
        while self._running:
            if self._pause_req.is_set():
                self._paused.set()
                time.sleep(0.02)
                continue
            self._paused.clear()
            ser = self.ser
            if ser is None:
                break
            try:
                n = ser.in_waiting
                data = ser.read(n if n > 0 else 1)
            except Exception as e:
                self.last_error = "%s: %s" % (type(e).__name__, e)
                self.failed = True
                break
            if not data:
                continue
            self.last_rx_ts = time.time()
            try:
                self._feed(data)
            except Exception:
                # never let a parse bug kill the reader
                continue

    def _feed(self, data):
        i = 0
        n = len(data)
        while i < n:
            if self._audio_remaining > 0:
                take = min(self._audio_remaining, n - i)
                if self._recording:
                    self.pcm += data[i:i + take]
                i += take
                self._audio_remaining -= take
                continue
            j = data.find(b"\n", i)
            if j < 0:
                self._linebuf += data[i:]
                if len(self._linebuf) > 4096:
                    self._linebuf.clear()
                break
            line_bytes = bytes(self._linebuf) + data[i:j]
            self._linebuf.clear()
            i = j + 1
            line = line_bytes.decode("utf-8", "replace").strip()
            if line:
                self._handle_line(line)

    def _handle_line(self, line):
        if line.startswith("AUDIO "):
            try:
                self._audio_remaining = int(line.split()[1])
            except (IndexError, ValueError):
                self._audio_remaining = 0
            if self._audio_remaining > 200000:
                self._audio_remaining = 0
        elif line == "VOICE_START" or line.startswith("VOICE_START "):
            # bare VOICE_START = 腾讯语音助手 (WorkBuddy); optional target
            # suffix "doubao" = 豆包语音助手 (DoubaoWork)
            target = "tencent"
            if len(line) > len("VOICE_START"):
                target = normalize_voice_target(line.split(None, 1)[1])
            self.pcm = bytearray()
            self._recording = True
            self._audio_remaining = 0
            self.on_event("voice_start", target)
        elif line == "VOICE_END":
            self._recording = False
            self._audio_remaining = 0
            self.on_event("voice_end", bytes(self.pcm))
        elif line == "VOICE_CANCEL":
            # device discarded the recording (page switch) -> drop buffered PCM
            self._recording = False
            self._audio_remaining = 0
            self.pcm = bytearray()
            self.on_event("voice_cancel", None)
        elif line == "WB_REQ":
            self.on_event("wb_req", None)
        elif line == "DB_REQ":
            self.on_event("db_req", None)
        elif line.startswith("PONG"):
            self._pong = line
            self.info = parse_kv(line, "PONG")
            self.on_event("pong", line)
        elif line.startswith("VER "):
            self._ver = line
            self.on_event("ver", line)
        elif line.startswith("WIFI "):
            kv = parse_kv(line, "WIFI")
            self.wifi = kv
            self._wifi = kv
            self.on_event("wifi", line)
        elif line.startswith("SLEEP_STATE "):
            # firmware v1.5.16+: backlight state changed by SLEEP command or
            # by a local key/touch wake-up.  Payload is the full line.
            self.on_event("sleep_state", line)


_VOICE_ERR_ZH = {
    "TOO SHORT": "说话时间太短",
    "NO SPEECH DETECTED": "没有检测到声音",
    "NO SPEECH RECOGNIZED": "没有识别出内容",
    "EMPTY TEXT": "没有可发送的内容",
    "PYWIN32 MISSING": "缺少窗口控制组件",
    "WORKBUDDY WINDOW NOT FOUND": "未找到对话窗口",
    "CANNOT FOCUS WORKBUDDY": "无法切换到对话窗口",
    "DOUBAO WINDOW NOT FOUND": "未找到豆包工作窗口",
    "CANNOT FOCUS DOUBAO": "无法切换到豆包工作窗口",
    "ASR MODEL NOT FOUND": "未找到语音模型",
    "ASR LOAD FAILED": "语音模型加载失败",
    "ASR UNAVAILABLE": "语音识别不可用",
    "BUSY": "正在处理上一条语音",
    "MIC UNAVAILABLE": "麦克风不可用",
}


def _voice_err_zh(err):
    s = str(err)
    for key, zh in _VOICE_ERR_ZH.items():
        if key in s:
            return zh
    for ch in s:
        if "\u4e00" <= ch <= "\u9fff":
            return s[:16]
    return "语音处理失败"


class VoiceWorker:
    """Record -> ASR -> inject into WorkBuddy ('tencent') or DoubaoWork ('doubao').

    A single device microphone/session is active at a time, so the worker keeps
    one lock; each submitted recording carries its own target.
    """

    def __init__(self, link, asr, auto_send=True):
        self.link = link
        self.asr = asr
        self.auto_send = auto_send
        self._busy = threading.Lock()
        self.on_text = None     # (target, text)
        self.on_state = None    # (target, state, detail)

    def _emit_state(self, target, state, detail=None):
        cb = self.on_state
        if cb is not None:
            try:
                cb(target, state, detail)
            except Exception:
                pass

    def submit(self, pcm, target="tencent"):
        tgt = normalize_voice_target(target)
        if not self._busy.acquire(blocking=False):
            self._emit_state(tgt, "busy", "正在处理上一条语音")
            try:
                self.link.send_line("VOICE_ERR 正在处理上一条语音")
            except Exception:
                pass
            return
        self._emit_state(tgt, "thinking", None)
        threading.Thread(target=self._run, args=(pcm, tgt), daemon=True).start()

    def _run(self, pcm, target):
        label = voice_target_label(target)
        try:
            wav_path = os.path.join(RECORDINGS_DIR, "last_voice.wav")
            try:
                save_wav(pcm, wav_path)
            except Exception:
                pass
            dur = len(pcm) / 2.0 / SAMPLE_RATE
            rms = pcm_rms(pcm)
            if dur < 0.30:
                raise VoiceError("TOO SHORT")
            if rms < 45.0:
                raise VoiceError("NO SPEECH DETECTED")
            text = self.asr.transcribe(pcm)
            if not text:
                raise VoiceError("NO SPEECH RECOGNIZED")
            self.link.send_line("VOICE_TEXT " + text)
            if self.on_text is not None:
                try:
                    self.on_text(target, text)
                except Exception:
                    pass
            log("语音识别[%s]: %s (%.1fs, rms %.0f)" % (label, text, dur, rms))
            self._emit_state(target, "sending", text)
            inject_to_app(text, target=target, auto_send=self.auto_send)
            self.link.send_line("VOICE_SENT")
            self._emit_state(target, "sent", text)
            log("已注入 %s%s" % (label, "" if self.auto_send else "（仅粘贴，未回车发送）"))
        except Exception as e:
            msg = _voice_err_zh(e)
            self._emit_state(target, "error", msg)
            log("语音处理失败[%s]: %s (%s)" % (label, msg, e))
            try:
                self.link.send_line("VOICE_ERR " + msg)
            except Exception:
                pass
        finally:
            self._busy.release()


# --------------------------------------------------------------------------
# screenshot
# --------------------------------------------------------------------------
class ScreenshotError(RuntimeError):
    """Firmware screenshot request failed.

    desync=True: the SHOT frame had already started when the stream broke off,
    so the line protocol is misaligned and the link should be reconnected.
    """

    def __init__(self, msg, desync=False):
        RuntimeError.__init__(self, msg)
        self.desync = bool(desync)


_SHOT_ATTEMPTS = 4        # USB: 1 initial request + up to 3 re-requests after a short frame
_SHOT_USB_IDLE = 0.8     # USB: a live frame streams every ~22 ms; 0.8 s silence = frame is done


def _shot_once(ser, header_timeout, data_timeout, idle_timeout):
    """One ``SHOT`` request.  Returns ``(header, data)``; ``header`` is None when
    no SHOT header line arrived, ``data`` is shorter than the announced frame
    when the frame broke off."""
    ser.timeout = 0.05
    ser.reset_input_buffer()
    ser.write(b"SHOT\n")
    ser.flush()

    buf = b""
    header = None
    deadline = time.time() + float(header_timeout)
    while time.time() < deadline and header is None:
        chunk = ser.read(ser.in_waiting or 1)
        if not chunk:
            continue
        buf += chunk
        while b"\n" in buf:
            line, rest = buf.split(b"\n", 1)
            idx = line.find(b"SHOT ")
            if idx >= 0:
                parts = line[idx:].strip().split()
                if len(parts) == 4:
                    header = tuple(int(x) for x in parts[1:4])
                    buf = rest
                    break
            buf = rest
    if header is None:
        return None, b""
    w, h, nbytes = header
    if w <= 0 or h <= 0 or w * h * 2 != nbytes or nbytes > 4 * 1024 * 1024:
        raise ScreenshotError("截图头异常: %r" % (header,), desync=True)

    data = buf[:nbytes]
    ser.timeout = 0.2
    last = time.time()
    end = time.time() + float(data_timeout)
    while len(data) < nbytes and time.time() < end and time.time() - last < float(idle_timeout):
        need = min(16384, nbytes - len(data))
        chunk = ser.read(need)
        if chunk:
            data += chunk
            last = time.time()
    return header, data


def take_screenshot(ser, path, header_timeout=2.5, data_timeout=3.0, idle_timeout=1.5, on_retry=None):
    """Ask the firmware for its framebuffer, save it as PNG, return (w, h).

    All waits are bounded (header 2.5s, whole frame 3s, 1.5s idle): the caller
    holds the raw link while this runs, so a silent device must never stall the
    telemetry stream long enough to trip the firmware's link timeout.

    Over USB Serial/JTAG the trailing 64-byte packet of a frame is occasionally
    lost on the way to the host (the firmware reports every byte accepted and
    the bus idle, so the loss is inside the USB path, not the frame logic).  The
    device has finished sending by then and the line protocol is still aligned,
    so a fresh ``SHOT`` request recovers the frame without reconnecting the
    link; only when every attempt comes up short is the link marked desynced.
    ``on_retry(attempt, got, expected)`` is called before each re-request.
    """
    base = getattr(ser, "_ser", ser)
    can_retry = not isinstance(base, Box3TcpAdapter)
    old_timeout = ser.timeout
    try:
        header = None
        data = b""
        attempts = _SHOT_ATTEMPTS if can_retry else 1
        attempt_idle = min(float(idle_timeout), _SHOT_USB_IDLE) if can_retry else idle_timeout
        for attempt in range(1, attempts + 1):
            header, data = _shot_once(ser, header_timeout, data_timeout, attempt_idle)
            if header is None:
                raise ScreenshotError("设备没有返回截图头（设备是否已连接？固件是否已烧录？）")
            w, h, nbytes = header
            if len(data) == nbytes:
                break
            if attempt < attempts:
                if on_retry is not None:
                    try:
                        on_retry(attempt, len(data), nbytes)
                    except Exception:
                        pass
                continue
            raise ScreenshotError("截图数据不完整: %d/%d 字节" % (len(data), nbytes), desync=True)
    finally:
        try:
            ser.timeout = old_timeout
        except Exception:
            pass

    from PIL import Image
    vals = struct.unpack("<%dH" % (w * h), data)
    out = bytearray(w * h * 3)
    j = 0
    for v in vals:
        r5 = (v >> 11) & 0x1F
        g6 = (v >> 5) & 0x3F
        b5 = v & 0x1F
        out[j] = (r5 << 3) | (r5 >> 2)
        out[j + 1] = (g6 << 2) | (g6 >> 4)
        out[j + 2] = (b5 << 3) | (b5 >> 2)
        j += 3
    img = Image.frombytes("RGB", (w, h), bytes(out))
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    img.save(path)
    return w, h


# --------------------------------------------------------------------------
# formatting for the console status line
# --------------------------------------------------------------------------
def fmt_speed(bps):
    if bps >= 1024 * 1024:
        return "%.1fMB/s" % (bps / (1024 * 1024))
    if bps >= 1024:
        return "%.0fKB/s" % (bps / 1024)
    return "%dB/s" % bps


def status_line(d):
    s = "CPU %5.1f%%  RAM %4.1f%%  " % (d.get("cpu", 0), d.get("ram", 0))
    if "ctemp" in d:
        s += "CPU %2d°C  " % d["ctemp"]
    if "rtemp" in d:
        s += "RAM %2d°C  " % d["rtemp"]
    if "gpu" in d:
        s += "GPU %3d%% %2d°C  " % (d["gpu"], d.get("gtemp", 0))
    if "pwr" in d:
        s += "PWR %dW  " % int(round(d["pwr"]))
    s += "NET v%s ^%s" % (fmt_speed(d.get("net_rx", 0)), fmt_speed(d.get("net_tx", 0)))
    return s


# --------------------------------------------------------------------------
# CLI commands
# --------------------------------------------------------------------------
def cmd_list():
    print("ESP32-S3 USB Serial/JTAG 候选端口:")
    cands = list_candidate_ports()
    if not cands:
        print("  (无)")
    for p in cands:
        print("  %-8s %s  [%s]" % (p.device, p.description, p.hwid))


def cmd_once(args):
    s = Sampler()
    time.sleep(0.25)
    d = s.sample()
    print(json.dumps(d, ensure_ascii=False))
    port = find_port(args.port)
    print("# 将发送到", port, "(%d 字节)" % len(json.dumps(d, separators=(",", ":"))))


def cmd_discover(args):
    res = discover_boxes(timeout=args.timeout)
    if not res:
        print("未发现局域网内的 BOX3 设备。")
        print("请确认：设备已连接与本机相同的 WiFi / 路由器，且路由器未开启 AP 隔离。")
        return
    print("发现 %d 台 BOX3 设备（UDP %d 广播）:" % (len(res), BOX3_UDP_PORT))
    for d in res:
        print("  %-16s %-12s fw=%-8s tcp=%d" %
              (d["ip"], d["name"] or "-", d["fw"] or "-", d["port"]))


def cmd_screenshot(args):
    if getattr(args, "wifi", None):
        link = Link(args.wifi, kind="wifi", host=args.wifi)
        try:
            link.open()
            pong = link.ping(1.6)
            if pong:
                print("设备:", pong)
            else:
                print("警告: 设备未响应 PING，仍尝试截图…")
            with link.paused() as ser:
                w, h = take_screenshot(ser, args.screenshot)
            print("截图已保存: %s (%dx%d)" % (os.path.abspath(args.screenshot), w, h))
        finally:
            link.close()
        return
    port = find_port(args.port)
    ser = open_port(port)
    try:
        pong = ping(ser)
        if pong:
            print("设备:", pong)
        else:
            print("警告: 设备未响应 PING，仍尝试截图…")
        w, h = take_screenshot(ser, args.screenshot)
        print("截图已保存: %s (%dx%d)" % (os.path.abspath(args.screenshot), w, h))
    finally:
        ser.close()


def cmd_wb_test(args):
    try:
        snap = wb_snapshot(do_checkin=not args.no_checkin)
    except Exception as e:
        print("WorkBuddy 查询失败: %s" % e)
        sys.exit(1)
    print(json.dumps(snap, ensure_ascii=False, indent=2))


def cmd_db_test(args):
    snap = db_snapshot(do_checkin=not args.no_checkin)
    print(json.dumps(snap, ensure_ascii=False, indent=2))


def cmd_say(args):
    target = normalize_voice_target(getattr(args, "say_target", "tencent"))
    label = voice_target_label(target)
    try:
        inject_to_app(args.say, target=target, auto_send=not args.no_send)
    except Exception as e:
        print("注入 %s 失败: %s" % (label, _voice_err_zh(e)))
        sys.exit(1)
    print("已注入 %s%s" % (label, "" if not args.no_send else "（仅粘贴）"))


def cmd_asr_test(args):
    eng = AsrEngine()
    if not eng.available():
        print("未找到 ASR 模型，请放到 %s" % MODELS_DIR)
        sys.exit(1)
    with wave.open(args.asr_test, "rb") as w:
        if w.getframerate() != SAMPLE_RATE or w.getnchannels() != 1 or w.getsampwidth() != 2:
            print("仅支持 16kHz 单声道 16bit WAV (当前 %dHz %dch %dbit)"
                  % (w.getframerate(), w.getnchannels(), w.getsampwidth() * 8))
            sys.exit(1)
        pcm = w.readframes(w.getnframes())
    t0 = time.time()
    try:
        text = eng.transcribe(pcm)
    except Exception as e:
        print("识别失败: %s" % e)
        sys.exit(1)
    print("识别结果 (%.2fs): %s" % (time.time() - t0, text))


def cmd_monitor(args):
    sampler = Sampler()
    events = queue.Queue()
    if getattr(args, "wifi", None):
        port_label = "wifi %s:%d" % (args.wifi, BOX3_TCP_PORT)
        link = Link(args.wifi, kind="wifi", host=args.wifi,
                    on_event=lambda ev, pl: events.put((ev, pl)))
    else:
        port_label = find_port(args.port)
        link = Link(port_label, on_event=lambda ev, pl: events.put((ev, pl)))
    print("BOX3 PC Monitor  |  host=%s  |  GPU: %s  |  %s  |  %.2fs 间隔"
          % (sampler.host, (sampler.gpu.name if sampler.gpu.ok else "N/A"), port_label, args.interval))
    print("按 Ctrl+C 退出。")
    wb_worker = WbWorker(link, enabled=not args.no_wb)
    db_worker = DbWorker(link, enabled=not args.no_db)
    asr = AsrEngine()
    voice = VoiceWorker(link, asr, auto_send=not args.no_send)

    if not args.no_voice:
        if asr.available():
            threading.Thread(target=asr.load, daemon=True).start()
        else:
            log("未找到离线识别模型（%s），语音功能不可用" % MODELS_DIR)

    last_err_print = 0.0
    samples = 0
    last_wb = 0.0
    last_db = 0.0
    snap_at = (time.time() + args.snap_after) if args.snap else None
    voice_notes = 0
    cur_voice_target = "tencent"
    try:
        while True:
            t0 = time.time()
            if not link.is_open():
                try:
                    link.open()
                    pong = link.ping()
                    if pong:
                        print("已连接: %s  (%s)" % (port_label, pong))
                        last_wb = time.time()
                    elif not args.quiet:
                        print("已打开 %s，但设备未响应 PING（固件未烧录或仍在启动？）" % port_label)
                except Exception as e:
                    if time.time() - last_err_print > 5:
                        print("等待设备连接 %s: %s" % (port_label, e))
                        last_err_print = time.time()
                    time.sleep(1.0)
                    continue

            # ---- dispatch firmware events ----
            while True:
                try:
                    ev, pl = events.get_nowait()
                except queue.Empty:
                    break
                if ev == "wb_req":
                    wb_worker.request(auto_checkin=not args.no_checkin)
                elif ev == "db_req":
                    db_worker.request(auto_checkin=not args.no_checkin)
                elif ev == "voice_end":
                    if not args.no_voice:
                        voice.submit(pl, cur_voice_target)
                elif ev == "voice_start":
                    cur_voice_target = normalize_voice_target(pl)
                    if not args.quiet:
                        sys.stdout.write("\n[语音] 开始录音（%s）…" % voice_target_label(cur_voice_target))
                        sys.stdout.flush()

            try:
                d = sampler.sample()
                payload = (json.dumps(d, separators=(",", ":"), ensure_ascii=False) + "\n").encode("utf-8")
                link.send(payload)
                samples += 1
                if not args.quiet:
                    line = "[%s] %s  #%d" % (time.strftime("%H:%M:%S"), status_line(d), samples)
                    sys.stdout.write("\r" + line.ljust(110))
                    sys.stdout.flush()

                # periodic WB refresh (keeps credits fresh, catches day rollover for check-in)
                if (not args.no_wb) and samples and time.time() - last_wb >= args.wb_refresh:
                    last_wb = time.time()
                    wb_worker.request(auto_checkin=not args.no_checkin)
                # periodic DoubaoWork check-in refresh
                if (not args.no_db) and samples and time.time() - last_db >= args.db_refresh:
                    last_db = time.time()
                    db_worker.request(auto_checkin=not args.no_checkin)

                if snap_at is not None and time.time() >= snap_at and samples >= 3:
                    if not args.quiet:
                        sys.stdout.write("\n")
                    with link.paused() as ser:
                        w, h = take_screenshot(ser, args.snap)
                    print("屏幕截图已保存: %s (%dx%d)" % (os.path.abspath(args.snap), w, h))
                    break
            except Exception as e:
                if not args.quiet:
                    sys.stdout.write("\n设备写入失败: %s，重连中…\n" % e)
                    sys.stdout.flush()
                link.close()
                time.sleep(0.5)
                continue

            if args.samples and samples >= args.samples:
                break
            dt = time.time() - t0
            if dt < args.interval:
                time.sleep(args.interval - dt)
    except KeyboardInterrupt:
        print("\n已停止。")
    finally:
        link.close()


def main():
    _utf8_console()
    ap = argparse.ArgumentParser(description="BOX3 PC resource monitor companion")
    ap.add_argument("--port", help="串口名，如 COM11（默认自动识别 ESP32-S3）")
    ap.add_argument("--wifi", metavar="IP", help="通过局域网 WiFi (TCP 8266) 连接设备，指定设备 IP")
    ap.add_argument("--discover", action="store_true", help="UDP 广播发现已联网的 BOX3 设备后退出")
    ap.add_argument("--timeout", type=float, default=1.5, help="--discover 的等待秒数，默认 1.5")
    ap.add_argument("--interval", type=float, default=0.5, help="采样/发送间隔秒，默认 0.5")
    ap.add_argument("--samples", type=int, default=0, help="发送 N 个样本后退出（调试用）")
    ap.add_argument("--screenshot", metavar="PNG", help="仅抓取 BOX3 屏幕当前画面保存为 PNG 后退出")
    ap.add_argument("--snap", metavar="PNG", help="边推送数据边在 --snap-after 秒后截图保存，然后退出")
    ap.add_argument("--snap-after", type=float, default=3.0, help="--snap 的等待秒数，默认 3.0")
    ap.add_argument("--once", action="store_true", help="打印一条采样 JSON 后退出")
    ap.add_argument("--list", action="store_true", help="列出 ESP32-S3 串口")
    ap.add_argument("--quiet", action="store_true", help="不打印实时状态行")
    ap.add_argument("--wb-test", action="store_true", help="查询 WorkBuddy 积分/签到并打印 JSON 后退出")
    ap.add_argument("--db-test", action="store_true", help="查询豆包工作签到并打印 JSON 后退出")
    ap.add_argument("--no-checkin", action="store_true", help="只查询，不自动执行每日签到")
    ap.add_argument("--say", metavar="TEXT", help="测试：把一段文字注入 WorkBuddy（或 --say-target doubao 的豆包工作）聊天框并发送")
    ap.add_argument("--say-target", choices=("tencent", "doubao"), default="tencent",
                    help="--say 注入目标：tencent=WorkBuddy（默认），doubao=豆包工作 DoubaoWork")
    ap.add_argument("--no-send", action="store_true", help="与 --say/语音配合：只粘贴不按回车发送")
    ap.add_argument("--asr-test", metavar="WAV", help="测试：离线识别指定 16kHz 单声道 WAV 文件")
    ap.add_argument("--no-voice", action="store_true", help="禁用语音识别/注入")
    ap.add_argument("--no-wb", action="store_true", help="禁用 WorkBuddy 积分查询与签到")
    ap.add_argument("--wb-refresh", type=float, default=300.0, help="积分自动刷新间隔秒，默认 300")
    ap.add_argument("--no-db", action="store_true", help="禁用豆包工作签到查询与自动签到")
    ap.add_argument("--db-refresh", type=float, default=300.0, help="豆包签到自动刷新间隔秒，默认 300")
    args = ap.parse_args()

    if args.list:
        cmd_list()
    elif args.discover:
        cmd_discover(args)
    elif args.once:
        cmd_once(args)
    elif args.screenshot:
        cmd_screenshot(args)
    elif args.wb_test:
        cmd_wb_test(args)
    elif args.db_test:
        cmd_db_test(args)
    elif args.say:
        cmd_say(args)
    elif args.asr_test:
        cmd_asr_test(args)
    else:
        cmd_monitor(args)


if __name__ == "__main__":
    main()
