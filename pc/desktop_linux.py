#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""desktop_linux.py - Linux (Ubuntu) 桌面集成：监控模式的最小实现.

与 pc/desktop.py（Windows）保持同一套函数接口，由 box3_hub_gui.py 按平台
自动选择；不依赖 pywin32 / pystray。

已实现:
  * autostart_get() / autostart_set() / autostart_migrate()
      -> ~/.config/autostart/box3-console.desktop（XDG Autostart，
         Ubuntu 22.04 / 24.04 / 26.04 的 GNOME 登录后自动启动后台服务）
  * show_console() -> 重新打开浏览器控制台（供二次启动唤回）
  * hide_console() / set_monitor_power() -> 仅保留接口，监控模式下不启用
  * 系统托盘 -> 不可用（返回 False / 空操作）
"""
import os
import subprocess
import sys
import threading

IS_FROZEN = bool(getattr(sys, "frozen", False))
APP_TITLE = "BOX3 桌面助手"
APP_ID = "box3-console"
DESKTOP_FILE_NAME = "box3-console.desktop"

_handlers = {}
_close_watch_stop = threading.Event()


def _autostart_dir():
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config")
    return os.path.join(base, "autostart")


def _autostart_file():
    return os.path.join(_autostart_dir(), DESKTOP_FILE_NAME)


def _app_argv():
    """Command line launched at login: silent background monitoring service."""
    if IS_FROZEN:
        return [os.path.abspath(sys.executable), "--no-browser", "--silent"]
    script = os.path.abspath(os.path.join(os.path.dirname(__file__), "box3_hub_gui.py"))
    return [sys.executable or "python3", script, "--no-browser", "--silent"]


def _exec_quote(arg):
    s = str(arg)
    for ch in ("\\", '"', "`", "$"):
        s = s.replace(ch, "\\" + ch)
    return '"%s"' % s


def app_command():
    return " ".join(_exec_quote(a) for a in _app_argv())


def _log(msg, level="info"):
    fn = _handlers.get("log")
    if fn:
        try:
            fn(msg)
        except Exception:
            pass


def _desktop_entry():
    argv = _app_argv()
    workdir = os.path.dirname(os.path.abspath(argv[1])) if len(argv) > 1 and not IS_FROZEN \
        else os.path.dirname(os.path.abspath(argv[0]))
    return "\n".join([
        "[Desktop Entry]",
        "Type=Application",
        "Version=1.0",
        "Name=BOX3 Console",
        "Name[zh_CN]=BOX3 桌面助手",
        "Comment=BOX3 ESP32-S3 monitor backend (silent)",
        "Exec=" + " ".join(_exec_quote(a) for a in argv),
        "Path=" + workdir,
        "Terminal=false",
        "StartupNotify=false",
        "X-GNOME-Autostart-enabled=true",
        "",
    ])


def _read_desktop_entry():
    try:
        with open(_autostart_file(), "r", encoding="utf-8", errors="replace") as f:
            return f.read()
    except OSError:
        return ""


def autostart_get():
    if not sys.platform.startswith("linux"):
        return {"enabled": False, "command": "", "available": False}
    try:
        txt = _read_desktop_entry()
        exists = bool(txt)
        hidden = False
        enabled_flag = True
        exec_line = ""
        for raw in txt.splitlines():
            line = raw.strip()
            if line.startswith("Hidden="):
                hidden = line.split("=", 1)[1].strip().lower() == "true"
            elif line.startswith("X-GNOME-Autostart-enabled="):
                enabled_flag = line.split("=", 1)[1].strip().lower() != "false"
            elif line.startswith("Exec="):
                exec_line = line.split("=", 1)[1].strip()
        expected = app_command()
        target_ok = bool(exec_line) and (
            "box3_hub_gui.py" in exec_line or "BOX3Console" in exec_line
            or (IS_FROZEN and os.path.basename(_app_argv()[0]) in exec_line)
        )
        enabled = bool(exists and target_ok and enabled_flag and not hidden)
        return {
            "enabled": enabled,
            "command": exec_line or expected,
            "expected": expected,
            "available": True,
            "frozen": IS_FROZEN,
            "method": "xdg",
            "file": _autostart_file(),
        }
    except Exception as e:
        return {"enabled": False, "command": "", "available": False,
                "error": str(e), "frozen": IS_FROZEN}


def autostart_set(enabled):
    if not sys.platform.startswith("linux"):
        raise RuntimeError("开机自启仅支持 Windows / Linux 桌面")
    path = _autostart_file()
    if enabled:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(_desktop_entry())
        os.replace(tmp, path)
        try:
            os.chmod(path, 0o644)
        except OSError:
            pass
        _log("已开启开机自启（XDG autostart）: %s" % app_command())
    else:
        try:
            os.remove(path)
        except FileNotFoundError:
            pass
        _log("已关闭开机自启")
    return autostart_get()


def autostart_migrate():
    return False


# --------------------------------------------------------------------------
# browser window helpers (no Win32 window management on Linux)
# --------------------------------------------------------------------------
def focus_existing_console():
    return False


def hide_console():
    return 0


def show_console():
    """Bring the console back: just open the web console in the default browser."""
    fn = _handlers.get("open")
    if fn:
        try:
            fn()
            return 1
        except Exception:
            pass
    return 0


def start_close_watch(on_close, interval=1.2):
    return False


def stop_close_watch():
    _close_watch_stop.set()


# --------------------------------------------------------------------------
# tray (monitor mode: not enabled)
# --------------------------------------------------------------------------
def tray_available():
    return False


def start_tray(handlers=None):
    _handlers.update(handlers or {})
    _log("Linux 监控模式不启用系统托盘（浏览器访问 http://127.0.0.1:8765 即可）")
    return False


def stop_tray():
    return None


def notify_tray(message, title=APP_TITLE):
    return False


# --------------------------------------------------------------------------
# monitor power (optional; X11 only via xset, screen schedule is hidden on Linux)
# --------------------------------------------------------------------------
def set_monitor_power(on):
    """Turn the display off (False) / on (True) via xset on X11. Best effort."""
    if not os.environ.get("DISPLAY"):
        return False
    cmd = ["xset", "dpms", "force", "on" if on else "off"]
    try:
        p = subprocess.run(cmd, timeout=3, stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL)
        return p.returncode == 0
    except Exception:
        return False
