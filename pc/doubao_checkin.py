#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""doubao_checkin.py - 豆包工作（DoubaoWork 桌面端）每日签到自动检查 / 自动签到

原理（不修改、不关闭用户正在使用的豆包工作客户端）：
  1. 豆包工作的登录 Cookie 存在 Chromium 的 `Network\\Cookies`（SQLite）里，
     客户端运行时该文件被独占打开，普通方式无法复制。这里通过系统句柄表
     （NtQuerySystemInformation）找到豆包工作进程持有的 Cookies 文件句柄，
     DuplicateHandle 复制到本进程后直接读取；客户端没运行时则直接读磁盘文件。
  2. Cookie 值用 `Local State` 里的 os_crypt 密钥（DPAPI 保护）做 AES-256-GCM
     解密（Chromium v10 格式：nonce 12 字节 + 密文，明文前 32 字节为
     SHA-256(host_key) 域名绑定哈希）。
  3. 启动本机无头 Chrome / Edge（独立临时 profile，不碰用户浏览器数据），
     通过 CDP 注入豆包 Cookie、把 UA 改成带 `SamanthaDoubao/<版本>` 的客户端
     UA，打开 https://www.doubao.com/pc/agent-explore 。
  4. 页面加载后读取 `[data-reward-code="daily_signin"]` 卡片：
       已签到 -> 卡片内有对勾（class 含 rewarded）且没有按钮；
       未签到 -> 卡片内出现「立即签到」按钮（class 含 action）。
     需要签到时在页面上下文点击该按钮（请求由页面自身的 SDK 签名，不伪造），
     再回读卡片确认变为已签到。全程无窗口弹出（--headless=new 且不抢焦点）。
  5. 返回与 WorkBuddy 积分快照同风格的 dict，供 pcmon.py / 控制台 / 固件使用。

依赖：cryptography（AES-GCM，已列入 pc/requirements.txt）；其余为标准库 + psutil。
仅支持 Windows。
"""
import ctypes
import hashlib
import json
import os
import re
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import time
import urllib.request

try:
    import psutil
except ImportError:                                     # pragma: no cover
    psutil = None

AGENT_URL = "https://www.doubao.com/pc/agent-explore"
QUOTA_URL = "https://www.doubao.com/member/quota-management"   # 订阅与额度管理（可用额度 / 套餐 / 赠送）
DB_EXE_NAME = "DoubaoWork.exe"
_UA_TPL = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
           "(KHTML, like Gecko) Chrome/%s Safari/537.36 SamanthaDoubao/%s")
_DEFAULT_CHROME_VER = "147.0.0.0"
_DEFAULT_SAMANTHA_VER = "2.42.17"


class DoubaoError(RuntimeError):
    """签到流程中的可预期错误（消息直接展示到控制台/设备状态行）。"""
    def __init__(self, msg, detail=""):
        super().__init__(msg)
        self.detail = detail


def _log(log, msg):
    if log is not None:
        try:
            log(msg)
        except Exception:
            pass


# --------------------------------------------------------------------------
# 路径 / 环境探测
# --------------------------------------------------------------------------
def _local_appdata():
    return (os.environ.get("LOCALAPPDATA")
            or os.path.join(os.path.expanduser("~"), "AppData", "Local"))


def user_data_dir():
    return os.path.join(_local_appdata(), "DoubaoWork", "User Data")


def _iter_doubao_procs():
    out = []
    if psutil is None:
        return out
    for p in psutil.process_iter(["name", "pid", "exe", "cmdline"]):
        try:
            nm = (p.info.get("name") or "").lower()
            if "doubaowork" in nm:
                out.append(p)
        except Exception:
            continue
    return out


def is_running():
    return bool(_iter_doubao_procs())


def _proc_snapshot():
    """[(pid, name_lower)]：只取进程名，避免 build_state 高频轮询时枚举 exe/cmdline。"""
    out = []
    if psutil is None:
        return out
    for p in psutil.process_iter(["name", "pid"]):
        try:
            nm = (p.info.get("name") or "").lower()
            if "doubaowork" in nm:
                out.append((p.info.get("pid"), nm))
        except Exception:
            continue
    return out


def find_exe():
    for p in _iter_doubao_procs():
        try:
            exe = p.info.get("exe") or (p.info.get("cmdline") or [None])[0]
            if exe and os.path.isfile(exe):
                return exe
        except Exception:
            continue
    for cand in (
        os.path.join(_local_appdata(), "DoubaoWork", "Application", "app", DB_EXE_NAME),
        os.path.join(_local_appdata(), "Programs", "DoubaoWork", "DoubaoWork.exe"),
        os.path.join(os.environ.get("ProgramFiles", r"C:\Program Files"), "DoubaoWork", "DoubaoWork.exe"),
        os.path.join(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"), "DoubaoWork", "DoubaoWork.exe"),
    ):
        if os.path.isfile(cand):
            return cand
    return ""


def find_browser():
    """返回 (exe_path, 名称)；找不到返回 ("", "")。可用 BOX3_DB_BROWSER 覆盖。"""
    env = os.environ.get("BOX3_DB_BROWSER") or ""
    cands = []
    if env:
        cands.append((env, os.path.splitext(os.path.basename(env))[0] or "browser"))
    pf = os.environ.get("ProgramFiles", r"C:\Program Files")
    pf86 = os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")
    lad = _local_appdata()
    cands += [
        (os.path.join(pf, "Google", "Chrome", "Application", "chrome.exe"), "Chrome"),
        (os.path.join(pf86, "Google", "Chrome", "Application", "chrome.exe"), "Chrome"),
        (os.path.join(lad, "Google", "Chrome", "Application", "chrome.exe"), "Chrome"),
        (os.path.join(pf, "Microsoft", "Edge", "Application", "msedge.exe"), "Edge"),
        (os.path.join(pf86, "Microsoft", "Edge", "Application", "msedge.exe"), "Edge"),
        (os.path.join(lad, "Microsoft", "Edge", "Application", "msedge.exe"), "Edge"),
    ]
    for path, name in cands:
        if path and os.path.isfile(path):
            return path, name
    return "", ""


_env_cache = {"ts": 0.0, "val": None}


def env_info():
    """给控制台展示的运行环境摘要（不含任何凭据）。结果缓存 5 秒，避免高频轮询枚举进程。"""
    now = time.time()
    if _env_cache["val"] is not None and now - _env_cache["ts"] < 5.0:
        return dict(_env_cache["val"])
    data = user_data_dir()
    cand = os.path.join(_local_appdata(), "DoubaoWork", "Application", "app", DB_EXE_NAME)
    exe = cand if os.path.isfile(cand) else ""
    if not exe:
        try:
            for p in _iter_doubao_procs():
                e = p.info.get("exe")
                if e and os.path.isfile(e):
                    exe = e
                    break
        except Exception:
            pass
    running = False
    try:
        running = bool(_proc_snapshot())
    except Exception:
        pass
    browser, bname = find_browser()
    val = {
        "installed": bool(exe or os.path.isdir(data)),
        "running": running,
        "exe": exe,
        "data_dir": data,
        "browser": bname,
        "browser_path": browser,
    }
    _env_cache["ts"], _env_cache["val"] = now, val
    return dict(val)


# --------------------------------------------------------------------------
# 读取被豆包工作独占的 Cookies 文件（复制进程句柄）
# --------------------------------------------------------------------------
_FileTime = ctypes.c_longlong
_k32 = None
_ntd = None


def _load_winapi():
    global _k32, _ntd
    if _k32 is not None:
        return
    from ctypes import wintypes
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    ntd = ctypes.WinDLL("ntdll")
    k32.GetCurrentProcess.restype = wintypes.HANDLE
    k32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    k32.OpenProcess.restype = wintypes.HANDLE
    k32.DuplicateHandle.argtypes = [wintypes.HANDLE, wintypes.HANDLE, wintypes.HANDLE,
                                    ctypes.POINTER(wintypes.HANDLE), wintypes.DWORD,
                                    wintypes.BOOL, wintypes.DWORD]
    k32.DuplicateHandle.restype = wintypes.BOOL
    k32.GetFileType.argtypes = [wintypes.HANDLE]
    k32.GetFileType.restype = wintypes.DWORD
    k32.GetFileInformationByHandleEx.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    k32.GetFileInformationByHandleEx.restype = wintypes.BOOL
    k32.SetFilePointerEx.argtypes = [wintypes.HANDLE, _FileTime, ctypes.c_void_p, wintypes.DWORD]
    k32.SetFilePointerEx.restype = wintypes.BOOL
    k32.ReadFile.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD,
                             ctypes.POINTER(wintypes.DWORD), ctypes.c_void_p]
    k32.ReadFile.restype = wintypes.BOOL
    k32.CloseHandle.argtypes = [wintypes.HANDLE]
    k32.CloseHandle.restype = wintypes.BOOL
    ntd.NtQuerySystemInformation.argtypes = [ctypes.c_int, ctypes.c_void_p, wintypes.ULONG,
                                             ctypes.POINTER(wintypes.ULONG)]
    ntd.NtQuerySystemInformation.restype = ctypes.c_uint32
    _k32, _ntd = k32, ntd


def _enum_handles():
    """枚举系统全部句柄: [(pid, handle, ...)]。失败返回 None。"""
    _load_winapi()
    from ctypes import wintypes
    size = 1 << 22
    for _ in range(6):
        buf = ctypes.create_string_buffer(size)
        rl = wintypes.ULONG()
        st = _ntd.NtQuerySystemInformation(64, buf, size, ctypes.byref(rl))  # SystemExtendedHandleInformation
        if st == 0xC0000004 or rl.value > size:
            size = max(size * 2, int(rl.value) + 65536)
            continue
        if st != 0:
            return None
        mv = memoryview(buf)
        cnt = struct.unpack_from("<Q", mv, 0)[0]
        return [struct.unpack_from("<QQQIII", mv, 16 + i * 40) for i in range(cnt)]
    return None


def _dup_read(dh, limit=32 * 1024 * 1024):
    """从复制出来的句柄读整个文件内容（失败返回 None）。"""
    k32 = _k32
    from ctypes import wintypes
    if not k32.SetFilePointerEx(dh, 0, None, 0):
        return None
    rb = ctypes.create_string_buffer(65536)
    chunks = []
    total = 0
    while True:
        n = wintypes.DWORD()
        if not k32.ReadFile(dh, rb, 65536, ctypes.byref(n), None):
            return None if not chunks else b"".join(chunks)
        if n.value == 0:
            break
        chunks.append(rb.raw[:n.value])
        total += n.value
        if n.value < 65536 or total >= limit:
            break
    return b"".join(chunks)


def read_handles(pred):
    """在豆包工作各进程中查找满足 pred(path_lower) 的文件句柄并读取内容。

    返回 [(path, bytes)]，按 path 去重（同一文件多个句柄只读一次）。
    """
    procs = _iter_doubao_procs()
    if not procs or os.name != "nt":
        return []
    hs = _enum_handles()
    if not hs:
        return []
    _load_winapi()
    k32 = _k32
    from ctypes import wintypes
    cur = k32.GetCurrentProcess()
    phandles = {}
    for p in procs:
        try:
            h = k32.OpenProcess(0x0040 | 0x1000, False, p.pid)   # DUP_HANDLE | QUERY_LIMITED
            if h:
                phandles[p.pid] = h
        except Exception:
            continue
    out = []
    seen = set()
    fbuf = ctypes.create_string_buffer(2048)
    try:
        for _o, pid, h, _ti, _attr, _acc in hs:
            ph = phandles.get(pid)
            if not ph:
                continue
            dh = wintypes.HANDLE()
            if not k32.DuplicateHandle(ph, wintypes.HANDLE(h), cur, ctypes.byref(dh), 0, False, 2):
                continue
            try:
                if k32.GetFileType(dh) != 1:               # FILE_TYPE_DISK
                    continue
                if not k32.GetFileInformationByHandleEx(dh, 2, fbuf, 2048):  # FileNameInfo
                    continue
                raw = fbuf.raw
                ln = struct.unpack_from("<I", raw, 0)[0]
                if ln <= 0 or ln > 2000:
                    continue
                path = raw[4:4 + ln].decode("utf-16le", "ignore")
                low = path.lower()
                if "\\users\\" not in low or not pred(low):
                    continue
                key = low
                if key in seen:
                    continue
                seen.add(key)
                data = _dup_read(dh)
                if data:
                    out.append((path, data))
            finally:
                k32.CloseHandle(dh)
    finally:
        for h in phandles.values():
            try:
                k32.CloseHandle(h)
            except Exception:
                pass
    return out


def _read_file_direct(path, locked_pred=None):
    """直接读磁盘文件；被独占锁定时回退到句柄复制。"""
    try:
        with open(path, "rb") as f:
            return f.read()
    except OSError:
        pass
    if locked_pred is None:
        base = os.path.basename(path).lower()

        def locked_pred(low):
            return low.endswith("\\" + base) and os.path.basename(low) == base
    for _p, data in read_handles(locked_pred):
        return data
    return None


def _local_state_bytes():
    ls = os.path.join(user_data_dir(), "Local State")
    data = _read_file_direct(ls, lambda low: low.endswith("\\local state") and "doubaowork" in low)
    if not data:
        raise DoubaoError("未读取到豆包登录信息", "未找到 Local State，请先打开并登录豆包工作")
    return data


def _cookies_dbs_bytes():
    """返回 [(path, bytes)]：正在运行的客户端内存中的 Cookies（句柄复制），
    以及磁盘上可直接读取的 Cookies（客户端未运行时）。"""
    res = {}
    running = bool(_iter_doubao_procs())
    if running:
        def pred(low):
            return low.endswith("\\network\\cookies") and "safe browsing" not in low
        for path, data in read_handles(pred):
            if data[:15] == b"SQLite format 3":
                res[path.lower()] = (path, data)
    # 客户端未运行（或部分文件未被锁）时直接读磁盘
    base = user_data_dir()
    cand = [os.path.join(base, "Default", "Network", "Cookies")]
    aha = os.path.join(base, "aha", "users")
    if os.path.isdir(aha):
        try:
            for u in os.listdir(aha):
                p = os.path.join(aha, u, "profile_explorer", "Network", "Cookies")
                if os.path.isfile(p):
                    cand.append(p)
        except OSError:
            pass
    for p in cand:
        key = p.lower()
        if key in res:
            continue
        try:
            with open(p, "rb") as f:
                data = f.read()
            if data[:15] == b"SQLite format 3":
                res[key] = (p, data)
        except OSError:
            continue
    # Default 配置优先（主客户端登录态）
    items = list(res.values())
    items.sort(key=lambda it: (0 if "\\default\\" in it[0].lower() else 1, it[0].lower()))
    return items


# --------------------------------------------------------------------------
# Cookie 解密（DPAPI -> os_crypt key -> AES-256-GCM）
# --------------------------------------------------------------------------
class _DATA_BLOB(ctypes.Structure):
    _fields_ = [("cbData", ctypes.c_ulong), ("pbData", ctypes.c_void_p)]


def _dpapi_unprotect(blob):
    crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    crypt32.CryptUnprotectData.argtypes = [ctypes.POINTER(_DATA_BLOB), ctypes.c_void_p, ctypes.c_void_p,
                                           ctypes.c_void_p, ctypes.c_void_p, ctypes.c_ulong,
                                           ctypes.POINTER(_DATA_BLOB)]
    crypt32.CryptUnprotectData.restype = ctypes.c_int
    k32.LocalFree.argtypes = [ctypes.c_void_p]
    k32.LocalFree.restype = ctypes.c_void_p
    inp = _DATA_BLOB(len(blob), ctypes.cast(ctypes.create_string_buffer(blob, len(blob)), ctypes.c_void_p))
    out = _DATA_BLOB()
    if not crypt32.CryptUnprotectData(ctypes.byref(inp), None, None, None, None, 0, ctypes.byref(out)):
        raise DoubaoError("解密豆包登录信息失败", "DPAPI 错误 %d" % ctypes.get_last_error())
    try:
        return ctypes.string_at(out.pbData, out.cbData)
    finally:
        k32.LocalFree(out.pbData)


def _os_crypt_key(local_state_bytes):
    try:
        ls = json.loads(local_state_bytes.decode("utf-8", "replace"))
        import base64
        ek = base64.b64decode((ls.get("os_crypt") or {}).get("encrypted_key") or "")
    except Exception as e:
        raise DoubaoError("解析豆包登录数据失败", str(e)[:120])
    if ek[:5] != b"DPAPI":
        raise DoubaoError("豆包登录数据版本不受支持", "os_crypt 前缀异常")
    key = _dpapi_unprotect(ek[5:])
    if len(key) != 32:
        raise DoubaoError("豆包登录密钥无效", "密钥长度 %d" % len(key))
    return key


def _decrypt_cookie(enc, key, host):
    if not enc:
        return None
    if enc[:3] in (b"v10", b"v11"):
        if len(enc) < 31:
            return None
        try:
            from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        except ImportError:
            raise DoubaoError("缺少 cryptography 依赖", "请先 pip install cryptography")
        pt = AESGCM(key).decrypt(enc[3:15], enc[15:], None)
        if pt[:32] == hashlib.sha256(host.encode("utf-8")).digest():
            pt = pt[32:]
        return pt.decode("utf-8", "replace")
    if enc[:3] == b"v20":
        raise DoubaoError("豆包登录数据版本不受支持", "Cookie 使用 App-Bound 加密 (v20)")
    try:
        return enc.decode("utf-8", "replace")
    except Exception:
        return None


_GOOD_VALUE = re.compile(r"^[\x21-\x3a\x3c-\x7e]+$")     # 可被 Chrome 接受的 cookie 值字符


def extract_cookies():
    """读取并解密当前豆包工作的登录 Cookie（doubao.com / bytedance.com）。"""
    if os.name != "nt":
        raise DoubaoError("仅支持 Windows")
    key = _os_crypt_key(_local_state_bytes())
    dbs = _cookies_dbs_bytes()
    if not dbs:
        raise DoubaoError("未读取到豆包登录信息", "未找到 Cookies 数据库，请先打开并登录豆包工作")
    import sqlite3
    td = tempfile.mkdtemp(prefix="box3_dbcookie_")
    out = []
    seen = set()
    try:
        for i, (path, data) in enumerate(dbs):
            fp = os.path.join(td, "c%d.db" % i)
            try:
                with open(fp, "wb") as f:
                    f.write(data)
                con = sqlite3.connect(fp)
                rows = con.execute(
                    "select host_key,name,encrypted_value,path,is_secure,is_httponly from cookies "
                    "where host_key like '%doubao%' or host_key like '%bytedance%'").fetchall()
                con.close()
            except Exception:
                continue
            finally:
                try:
                    os.remove(fp)
                except OSError:
                    pass
            for host, name, enc, cpath, secure, httponly in rows:
                hk = (host or "").lower()
                if "doubao" not in hk and "bytedance" not in hk:
                    continue
                dedup = (hk, name, cpath or "/")
                if dedup in seen:
                    continue
                try:
                    val = _decrypt_cookie(enc, key, host)
                except DoubaoError:
                    raise
                except Exception:
                    continue
                if val is None or not _GOOD_VALUE.match(val):
                    continue
                seen.add(dedup)
                out.append({
                    "name": name, "value": val, "domain": host,
                    "path": cpath or "/", "secure": bool(secure), "httpOnly": bool(httponly),
                })
    finally:
        shutil.rmtree(td, ignore_errors=True)
    if not out or not any(c["name"] in ("sessionid", "sessionid_ss", "sid_tt") for c in out):
        raise DoubaoError("豆包登录已失效", "未找到登录 Cookie，请打开豆包工作客户端并登录")
    return out


# --------------------------------------------------------------------------
# 极简 CDP WebSocket 客户端（同步、标准库实现）
# --------------------------------------------------------------------------
class _WS:
    def __init__(self, url, timeout=15.0):
        assert url.startswith("ws://")
        hostport, path = url[5:].split("/", 1)
        host, port = hostport.rsplit(":", 1)
        self.sock = socket.create_connection((host, int(port)), timeout=timeout)
        import base64
        key = base64.b64encode(os.urandom(16)).decode()
        req = ("GET /%s HTTP/1.1\r\nHost: %s\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
               "Sec-WebSocket-Key: %s\r\nSec-WebSocket-Version: 13\r\n\r\n" % (path, hostport, key))
        self.sock.sendall(req.encode())
        buf = b""
        while b"\r\n\r\n" not in buf:
            d = self.sock.recv(4096)
            if not d:
                raise DoubaoError("浏览器调试通道握手失败")
            buf += d
        head, rest = buf.split(b"\r\n\r\n", 1)
        if b" 101 " not in head.split(b"\r\n")[0]:
            raise DoubaoError("浏览器调试通道被拒绝")
        self.buf = bytearray(rest)
        self.next_id = 0
        self.events = []

    def _recv_exact(self, n):
        while len(self.buf) < n:
            d = self.sock.recv(max(4096, n - len(self.buf)))
            if not d:
                raise DoubaoError("浏览器调试通道已关闭")
            self.buf += d
        out = bytes(self.buf[:n])
        del self.buf[:n]
        return out

    def _send_frame(self, opcode, data):
        hdr = bytearray([0x80 | opcode])
        n = len(data)
        if n < 126:
            hdr.append(0x80 | n)
        elif n < 65536:
            hdr.append(0x80 | 126)
            hdr += struct.pack(">H", n)
        else:
            hdr.append(0x80 | 127)
            hdr += struct.pack(">Q", n)
        mask = os.urandom(4)
        hdr += mask
        masked = bytes(b ^ mask[i % 4] for i, b in enumerate(data))
        self.sock.sendall(bytes(hdr) + masked)

    def send_json(self, obj):
        self._send_frame(1, json.dumps(obj).encode("utf-8"))

    def recv_msg(self):
        """读取一条完整文本消息（自动合并分片、回复 ping）。"""
        parts = []
        while True:
            b0, b1 = self._recv_exact(2)
            fin = b0 & 0x80
            opcode = b0 & 0x0F
            n = b1 & 0x7F
            if n == 126:
                n = struct.unpack(">H", self._recv_exact(2))[0]
            elif n == 127:
                n = struct.unpack(">Q", self._recv_exact(8))[0]
            mask = self._recv_exact(4) if (b1 & 0x80) else None
            payload = self._recv_exact(n)
            if mask:
                payload = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
            if opcode == 9:
                self._send_frame(10, payload)
                continue
            if opcode == 8:
                raise DoubaoError("浏览器调试通道已关闭")
            if opcode in (1, 2):
                parts = [payload]
            elif opcode == 0 and parts:
                parts.append(payload)
            if fin and parts:
                return b"".join(parts).decode("utf-8", "replace")

    def call(self, method, params=None, session=None, timeout=20.0):
        self.next_id += 1
        mid = self.next_id
        msg = {"id": mid, "method": method, "params": params or {}}
        if session:
            msg["sessionId"] = session
        self.send_json(msg)
        end = time.time() + timeout
        while True:
            left = end - time.time()
            if left <= 0:
                raise DoubaoError("浏览器响应超时", method)
            self.sock.settimeout(left)
            try:
                m = json.loads(self.recv_msg())
            except socket.timeout:
                raise DoubaoError("浏览器响应超时", method)
            if m.get("id") == mid:
                if "error" in m:
                    raise DoubaoError("浏览器命令失败: %s" % m["error"].get("message", "")[:80], method)
                return m.get("result") or {}
            if "method" in m:
                self.events.append(m)
                if len(self.events) > 600:
                    del self.events[:200]

    def close(self):
        try:
            self.sock.close()
        except Exception:
            pass


def _free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def _wait_http_json(url, timeout=15.0):
    op = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    end = time.time() + timeout
    last = None
    while time.time() < end:
        try:
            with op.open(url, timeout=1.0) as r:
                return json.loads(r.read().decode("utf-8", "replace"))
        except Exception as e:
            last = e
            time.sleep(0.15)
    raise DoubaoError("无头浏览器启动失败", str(last)[:120])


# 页面状态探针：返回 JSON 字符串
_JS_STATE = r"""(() => {
  const card = document.querySelector('[data-reward-code="daily_signin"]');
  const body = document.body ? (document.body.innerText || '') : '';
  const href = location.href || '';
  if (!card) {
    return JSON.stringify({found:false, url:href, title:document.title || '', body: body.slice(0, 200)});
  }
  const rewarded = !!card.querySelector('[class*="rewarded"],[class*="Rewarded"],[class*="checked"],[class*="Checked"],svg');
  let btn = card.querySelector('button');
  if (!btn) btn = card.querySelector('[role="button"]');
  if (!btn) btn = card.querySelector('[class*="action"],[class*="Action"],[class*="btn"],[class*="Btn"]');
  const btnText = btn ? (btn.innerText || '').trim().slice(0, 20) : '';
  const txt = card.innerText || '';
  const m = txt.match(/([+\-]?\d+)\s*额度/);
  const daily = m ? parseInt(m[1], 10) : 0;
  const em = body.match(/累计获得额度[：:]\s*(\d+)/);
  const earned = em ? parseInt(em[1], 10) : 0;
  const signed = rewarded || /已签/.test(txt) || !btn;
  return JSON.stringify({found:true, signed:signed, hasBtn:!!btn, btnText:btnText,
                         daily:daily, earned:earned, url:href, title:document.title || ''});
})()"""

_JS_CLICK = r"""(() => {
  const card = document.querySelector('[data-reward-code="daily_signin"]');
  if (!card) return 'no-card';
  let b = card.querySelector('button');
  if (!b) b = card.querySelector('[role="button"]');
  if (!b) b = card.querySelector('[class*="action"],[class*="Action"],[class*="btn"],[class*="Btn"]');
  if (!b) return 'no-btn';
  try { b.scrollIntoView({block:'center'}); } catch (e) {}
  try { b.click(); } catch (e) { return 'err:' + e; }
  return 'clicked:' + ((b.innerText || '').trim().slice(0, 20));
})()"""

# 「累计获得额度」进度条上的里程碑奖励（累计 500 / 2000 / 5000 点 → 额外 +200 / +500 / +1300 额度）。
# 已达成但未领取的里程碑按钮带 class 含 milestoneAvailable 且 aria-disabled="false"；未达成的 aria-disabled="true"。
_JS_MILESTONES = r"""(() => {
  const out = [];
  document.querySelectorAll('button[data-reward-code^="points_milestone_"]').forEach(b => {
    const dis = b.getAttribute('aria-disabled');
    if (dis === 'false' || /milestoneAvailable/.test(b.className || '')) {
      out.push({code: b.getAttribute('data-reward-code') || '',
                label: (b.getAttribute('aria-label') || b.innerText || '').trim().slice(0, 40)});
    }
  });
  return JSON.stringify(out);
})()"""

_JS_CLICK_MILESTONE = r"""(() => {
  const b = document.querySelector('button[data-reward-code="__CODE__"]');
  if (!b) return 'no-btn';
  if (b.getAttribute('aria-disabled') === 'true') return 'disabled';
  try { b.scrollIntoView({block:'center'}); } catch (e) {}
  try { b.click(); } catch (e) { return 'err:' + e; }
  return 'clicked';
})()"""


def _eval(ws, session, expr, timeout=20.0):
    r = ws.call("Runtime.evaluate", {"expression": expr, "returnByValue": True, "awaitPromise": False},
                session, timeout=timeout)
    res = r.get("result") or {}
    if res.get("subtype") == "error" or "exceptionDetails" in r:
        return None
    return res.get("value")


def _state(ws, session):
    v = _eval(ws, session, _JS_STATE)
    if not v:
        return None
    try:
        return json.loads(v)
    except Exception:
        return None


# 额度管理页 DOM 兜底：页面顶部的「可用额度 / 套餐 / 赠送」
_JS_QUOTA = r"""(() => {
  const t = document.body ? (document.body.innerText || '') : '';
  function num(re) {
    const m = t.match(re);
    return m ? parseInt(m[1].replace(/,/g, ''), 10) : 0;
  }
  const total = num(/可用额度\s*([\d,]+)/);
  const plan = num(/套餐\s*([\d,]+)/);
  const gift = num(/赠送\s*([\d,]+)/);
  return JSON.stringify({total: total, plan: plan, gift: gift});
})()"""


def _amount(v):
    """'2,542' / 2542 / 2542.0 -> 2542；无效返回 0"""
    if isinstance(v, (int, float)):
        return int(v)
    try:
        return int(float(str(v).replace(",", "").strip() or 0))
    except Exception:
        return 0


def _quota_from_events(ws, sess, start=0):
    """从额度管理页的 subscription/overview 响应里取可用额度；没有则返回 None。"""
    import base64
    for m in reversed(ws.events[start:]):
        if m.get("method") != "Network.responseReceived" or m.get("sessionId") != sess:
            continue
        p = m.get("params") or {}
        r = p.get("response") or {}
        if "subscription/overview" not in (r.get("url") or "") or int(r.get("status") or 0) != 200:
            continue
        try:
            rr = ws.call("Network.getResponseBody", {"requestId": p.get("requestId")}, sess, timeout=8.0)
            body = rr.get("body") or ""
            if rr.get("base64Encoded"):
                body = base64.b64decode(body).decode("utf-8", "replace")
            ov = ((json.loads(body).get("data") or {}).get("quota_balance_overview") or {})
            total = _amount(ov.get("total_remaining_amount"))
            plan = gift = 0
            for s in (ov.get("summaries") or []):
                t = str(s.get("title") or "")
                v = _amount(s.get("remaining_amount"))
                if "套餐" in t:
                    plan += v
                elif "赠" in t:
                    gift += v
            if total <= 0 and (plan or gift):
                total = plan + gift
            if total > 0 or plan > 0 or gift > 0:
                return {"total": total, "plan": plan, "gift": gift}
        except Exception:
            pass
    return None


def _quota_from_dom(ws, sess):
    try:
        v = _eval(ws, sess, _JS_QUOTA)
        if not v:
            return None
        j = json.loads(v)
        if j.get("total", 0) > 0 or j.get("plan", 0) > 0 or j.get("gift", 0) > 0:
            return {"total": int(j.get("total") or 0), "plan": int(j.get("plan") or 0),
                    "gift": int(j.get("gift") or 0)}
    except Exception:
        pass
    return None


def _wait_quota(ws, sess, start=0, timeout=8.0):
    """等待额度管理页返回数据：优先解析接口响应，失败则读 DOM。"""
    end = time.time() + timeout
    while True:
        q = _quota_from_events(ws, sess, start,)
        if q:
            return q
        if time.time() >= end:
            break
        time.sleep(0.6)
    return _quota_from_dom(ws, sess)


def _available_milestones(ws, sess):
    """当前可领取（已达成未领）的里程碑按钮列表：[{code,label}]"""
    v = _eval(ws, sess, _JS_MILESTONES)
    if not v:
        return []
    try:
        arr = json.loads(v)
        return arr if isinstance(arr, list) else []
    except Exception:
        return []


def _claim_milestones(ws, sess, log=None):
    """领取已达成但未领取的「累计获得额度」里程碑奖励（页面内点击按钮，请求由页面 SDK 签名）。

    只认 points_milestone_<数字> 且 aria-disabled=false / class 含 milestoneAvailable 的按钮；
    每个按钮点击后回读确认其从可领取列表消失，最多 4 轮（防止页面刷新延迟漏领）。
    """
    claimed = []
    for _round in range(4):
        items = _available_milestones(ws, sess)
        if not items:
            break
        progressed = False
        for it in items:
            code = str(it.get("code") or "")
            if not re.match(r"^points_milestone_\d+$", code):
                continue
            tag = _eval(ws, sess, _JS_CLICK_MILESTONE.replace("__CODE__", code))
            if not tag or tag == "no-btn" or tag == "disabled" or str(tag).startswith("err:"):
                continue
            tier = code.replace("points_milestone_", "")
            _log(log, "豆包签到: 领取累计奖励 %s 档 (%s)" % (tier, it.get("label") or ""))
            end = time.time() + 6.0
            gone = False
            while time.time() < end:
                time.sleep(0.8)
                if code not in [x.get("code") for x in _available_milestones(ws, sess)]:
                    gone = True
                    break
            if gone:
                claimed.append({"code": code, "label": it.get("label") or ""})
                progressed = True
            else:
                _log(log, "豆包签到: 累计奖励 %s 档领取未确认" % tier)
        if not progressed:
            break
    return claimed


def _checkin_events(ws):
    """挑出与签到接口有关的网络事件：[(kind, status_or_error)]"""
    out = []
    for m in ws.events:
        p = m.get("params") or {}
        if m.get("method") == "Network.requestWillBeSent":
            u = ((p.get("request") or {}).get("url") or "")
            if "campaign" in u and "checkin" in u:
                out.append(("req", u[:120]))
        elif m.get("method") == "Network.responseReceived":
            u = ((p.get("response") or {}).get("url") or "")
            if "campaign" in u and "checkin" in u:
                out.append(("resp", int((p.get("response") or {}).get("status") or 0)))
        elif m.get("method") == "Network.loadingFailed":
            rid = p.get("requestId")
            out.append(("fail", str(p.get("errorText") or "")[:60]))
    return out


def _browser_ver(ua_default):
    m = re.search(r"Chrome/([0-9.]+)", ua_default or "")
    return m.group(1) if m else _DEFAULT_CHROME_VER


def _samantha_ver():
    """尽量取客户端版本号（DoubaoWork 主程序目录里的版本号）；失败用默认。"""
    exe = find_exe()
    if exe:
        # ...\DoubaoWork\Application\app\DoubaoWork.exe -> ...\DoubaoWork\Application\<版本>\...
        try:
            root = os.path.dirname(os.path.dirname(exe))
            vers = [d for d in os.listdir(root) if re.match(r"^\d+\.\d+\.\d+", d)]
            if vers:
                vers.sort(key=lambda s: [int(x) for x in re.findall(r"\d+", s)[:3]])
                return vers[-1]
        except Exception:
            pass
    return _DEFAULT_SAMANTHA_VER


def _probe_checkin(cookies, do_checkin, log=None):
    """启动无头浏览器 → 注入 Cookie → 打开探索页 → 读取/执行签到。返回 (state_dict, meta)"""
    browser, bname = find_browser()
    if not browser:
        raise DoubaoError("未找到 Chrome / Edge 浏览器", "豆包签到需要本机安装 Chrome 或 Edge")
    port = _free_port()
    prof = tempfile.mkdtemp(prefix="box3_dbchrome_")
    args = [
        browser, "--headless=new", "--remote-debugging-port=%d" % port,
        "--user-data-dir=" + prof, "--no-first-run", "--no-default-browser-check",
        "--disable-gpu", "--disable-extensions", "--disable-sync", "--disable-background-networking",
        "--disable-component-update", "--mute-audio", "--window-size=480,800",
        "--disable-features=Translate,OptimizationHints", "about:blank",
    ]
    flags = 0
    if os.name == "nt":
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    proc = subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL, creationflags=flags)
    ws = None
    try:
        ver = _wait_http_json("http://127.0.0.1:%d/json/version" % port, timeout=20.0)
        ws = _WS(ver["webSocketDebuggerUrl"], timeout=15.0)
        # 浏览器版本跟本机 Chrome/Edge 一致；SamanthaDoubao 标记按客户端版本
        ua_default = ver.get("User-Agent") or ""
        chrome_ver = _browser_ver(ua_default)
        # 用 Chromium 主版本号构造与客户端一致的 UA（保留 SamanthaDoubao/<版本>）
        ua = _UA_TPL % (chrome_ver, _samantha_ver())
        tid = ws.call("Target.createTarget", {"url": "about:blank"})["targetId"]
        sess = ws.call("Target.attachToTarget", {"targetId": tid, "flatten": True})["sessionId"]
        ws.call("Network.enable", {}, sess)
        ws.call("Page.enable", {}, sess)
        try:
            ws.call("Network.setUserAgentOverride",
                    {"userAgent": ua, "acceptLanguage": "zh-CN,zh;q=0.9"}, sess)
        except Exception:
            pass
        for c in cookies:
            try:
                ws.call("Network.setCookie", {
                    "name": c["name"], "value": c["value"], "domain": c["domain"],
                    "path": c["path"], "secure": c["secure"], "httpOnly": c["httpOnly"],
                }, sess, timeout=8.0)
            except Exception:
                continue
        ws.events.clear()
        # 并行开第二个标签页：额度管理（可用总额度 / 套餐 / 赠送），与签到页同时加载
        sess2 = None
        try:
            tid2 = ws.call("Target.createTarget", {"url": "about:blank"})["targetId"]
            sess2 = ws.call("Target.attachToTarget", {"targetId": tid2, "flatten": True})["sessionId"]
            ws.call("Network.enable", {}, sess2)
            ws.call("Page.enable", {}, sess2)
            try:
                ws.call("Network.setUserAgentOverride",
                        {"userAgent": ua, "acceptLanguage": "zh-CN,zh;q=0.9"}, sess2)
            except Exception:
                pass
            ws.call("Page.navigate", {"url": QUOTA_URL}, sess2, timeout=20.0)
        except Exception:
            sess2 = None
        ws.call("Page.navigate", {"url": AGENT_URL}, sess, timeout=20.0)

        st = None
        clicked = False
        checkin_seen = False
        quota = None
        deadline = time.time() + 26.0
        misses = 0
        while time.time() < deadline:
            s = _state(ws, sess)
            if s is not None:
                st = s
                if s.get("found"):
                    break
                url = s.get("url") or ""
                if "doubao.com" in url and "/login" not in url and "passport" not in url:
                    # 页面已到站但暂时没有签到卡片：SPA 可能还在渲染，多等几轮
                    misses += 1
                    if misses >= 6:
                        break
                elif "/login" in url or "passport" in url:
                    break
            if quota is None and sess2 is not None:
                quota = _quota_from_events(ws, sess2)
            time.sleep(1.0)
        if st is None:
            raise DoubaoError("豆包活动页加载超时")
        if not st.get("found"):
            return st, {"browser": bname, "ua_ver": chrome_ver}

        # 已签到 → 结束；未签到且允许自动签到 → 点击按钮并回读确认
        if not st.get("signed") and do_checkin:
            for _attempt in range(2):
                tag = _eval(ws, sess, _JS_CLICK)
                clicked = True
                click_at = time.time()
                _log(log, "豆包签到: 点击签到按钮 (%s)" % tag)
                end = time.time() + (15.0 if _attempt == 0 else 10.0)
                while time.time() < end:
                    time.sleep(1.0)
                    s = _state(ws, sess)
                    if s and s.get("found"):
                        st = s
                    evs = _checkin_events(ws)
                    reqs = [e for e in evs if e[0] == "req"]
                    resps = [e for e in evs if e[0] == "resp"]
                    checkin_seen = bool(reqs)
                    if st and st.get("signed"):
                        break
                    if resps and any(code >= 400 for _k, code in resps):
                        break
                if st.get("signed"):
                    break
                if checkin_seen:
                    # 已经发出过签到请求但未确认（可能被风控或已领完），不再重复点
                    break
            st["checked"] = bool(st.get("signed") and clicked)
            st["clicked"] = clicked
            st["checkin_req"] = checkin_seen
        else:
            st["checked"] = False
        # 累计获得额度里程碑奖励（如累计 500 点 → 额外 +200 额度）不会随每日签到自动到账，需在进度条上手动点「额外领」；
        # 每天签到时顺带检查并领取所有已达成未领取的里程碑（只在允许自动签到时领取）。
        milestones = []
        gain = 0
        if do_checkin and st.get("found"):
            try:
                earned_before = int(st.get("earned") or 0)
                milestones = _claim_milestones(ws, sess, log)
                if milestones:
                    time.sleep(1.0)
                    s_after = _state(ws, sess)
                    if s_after and s_after.get("found"):
                        st = s_after
                    gain = max(0, int(st.get("earned") or 0) - earned_before)
            except Exception as e:
                _log(log, "豆包签到: 累计奖励领取异常: %s" % str(e)[:100])
        st["milestones"] = milestones
        st["claim_gain"] = gain
        # 可用总额度：已签到直接用并行加载的结果；刚签到成功或刚领了累计奖励则刷新额度页（余额 +N 后要重新取）
        if sess2 is not None:
            if st.get("checked") or milestones:
                try:
                    mark = len(ws.events)
                    ws.call("Page.reload", {"ignoreCache": False}, sess2, timeout=15.0)
                    q2 = _wait_quota(ws, sess2, start=mark, timeout=10.0)
                    if q2:
                        quota = q2
                except Exception:
                    pass
            if quota is None:
                quota = _wait_quota(ws, sess2, start=0, timeout=8.0)
        quota = quota or {}
        st["total"] = int(quota.get("total") or 0)
        st["plan"] = int(quota.get("plan") or 0)
        st["gift"] = int(quota.get("gift") or 0)
        st["browser"] = bname
        st["ua_ver"] = chrome_ver
        st["events"] = _checkin_events(ws)[-4:]
        return st, {"browser": bname, "ua_ver": chrome_ver}
    finally:
        if ws is not None:
            try:
                ws.call("Browser.close", None, None, timeout=3.0)
            except Exception:
                pass
            ws.close()
        try:
            proc.wait(timeout=3.0)
        except Exception:
            try:
                proc.kill()
            except Exception:
                pass
        time.sleep(0.2)
        shutil.rmtree(prof, ignore_errors=True)


# --------------------------------------------------------------------------
# 对外接口
# --------------------------------------------------------------------------
def err_snapshot(status, ok=0):
    return {
        "ok": ok, "valid": 0, "today": 0, "checked": 0,
        "daily": 0, "earned": 0, "total": 0, "plan": 0, "gift": 0,
        "status": (status or "查询失败")[:16],
        "upd": time.strftime("%H:%M:%S"),
    }


def db_snapshot(do_checkin=True, log=None):
    """查询豆包工作今日签到状态；未签到且 do_checkin=True 时自动签到。

    返回 dict: ok / valid / today / checked / daily / earned / total / plan / gift / status / upd
    total = 可用总额度（套餐 + 赠送），plan = 套餐剩余，gift = 赠送剩余
    不抛异常（错误写入 status 且 ok=0）。
    """
    now_s = time.strftime("%H:%M:%S")
    if os.name != "nt":
        s = err_snapshot("仅支持 Windows")
        s["upd"] = now_s
        return s
    try:
        cookies = extract_cookies()
    except DoubaoError as e:
        s = err_snapshot(str(e)[:16])
        s["upd"] = now_s
        return s
    except Exception as e:
        s = err_snapshot("读取豆包登录失败")
        if log is not None:
            _log(log, "豆包登录态读取异常: %s: %s" % (type(e).__name__, str(e)[:120]))
        s["upd"] = now_s
        return s

    try:
        st, meta = _probe_checkin(cookies, do_checkin, log=log)
    except DoubaoError as e:
        s = err_snapshot(str(e)[:16])
        s["upd"] = now_s
        return s
    except Exception as e:
        _log(log, "豆包签到异常: %s: %s" % (type(e).__name__, str(e)[:160]))
        s = err_snapshot("豆包签到异常")
        s["upd"] = now_s
        return s

    now_s = time.strftime("%H:%M:%S")
    if not st.get("found"):
        url = st.get("url") or ""
        if "/login" in url or "passport" in url:
            s = err_snapshot("豆包登录已过期")
        else:
            s = err_snapshot("未进入签到页")
        s["upd"] = now_s
        return s

    signed = bool(st.get("signed"))
    checked = bool(st.get("checked"))
    daily = int(st.get("daily") or 0)
    earned = int(st.get("earned") or 0)
    milestones = st.get("milestones") or []
    gain = int(st.get("claim_gain") or 0)
    if checked:
        status = "签到成功 +%d" % (daily or 200)
        ok = 1
    elif milestones:
        status = ("领取累计奖励 +%d" % gain) if gain > 0 else "已领取累计奖励"
        ok = 1
    elif signed:
        status = "今日已签到"
        ok = 1
    elif not do_checkin:
        status = "今日待签到"
        ok = 1
    elif st.get("clicked") and not st.get("checkin_req"):
        status = "未找到签到按钮"
        ok = 0
    else:
        status = "签到未确认"
        ok = 0
    return {
        "ok": ok, "valid": 1,
        "today": 1 if signed else 0,
        "checked": 1 if checked else 0,
        "daily": daily, "earned": earned,
        "total": int(st.get("total") or 0),
        "plan": int(st.get("plan") or 0),
        "gift": int(st.get("gift") or 0),
        "status": status[:16], "upd": now_s,
    }


if __name__ == "__main__":
    do = "--no-checkin" not in sys.argv
    print(json.dumps(db_snapshot(do_checkin=do, log=print), ensure_ascii=False, indent=2))
