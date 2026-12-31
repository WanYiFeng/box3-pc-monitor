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
SYSTEMD_UNIT_NAME = "box3-console.service"

_handlers = {}
_close_watch_stop = threading.Event()


def _is_headless():
    """没有显示服务或没有桌面会话标记视为无桌面（服务器版 Ubuntu）.

    可用 BOX3_HEADLESS=1/0 强制覆盖。
    """
    ov = os.environ.get("BOX3_HEADLESS", "").strip().lower()
    if ov in ("1", "true", "yes", "on"):
        return True
    if ov in ("0", "false", "no", "off"):
        return False
    has_display = bool(os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"))
    has_session = bool(os.environ.get("XDG_CURRENT_DESKTOP")
                       or os.environ.get("DESKTOP_SESSION")
                       or os.environ.get("GDMSESSION"))
    return not (has_display and has_session)


def _config_home():
    return os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config")


def _autostart_dir():
    return os.path.join(_config_home(), "autostart")


def _autostart_file():
    return os.path.join(_autostart_dir(), DESKTOP_FILE_NAME)


def _systemd_user_dir():
    return os.path.join(_config_home(), "systemd", "user")


def _unit_file():
    return os.path.join(_systemd_user_dir(), SYSTEMD_UNIT_NAME)


def _wants_link():
    return os.path.join(_systemd_user_dir(), "default.target.wants", SYSTEMD_UNIT_NAME)


def _app_workdir(argv):
    if len(argv) > 1 and not IS_FROZEN and argv[1].endswith(".py"):
        return os.path.dirname(os.path.abspath(argv[1]))
    return os.path.dirname(os.path.abspath(argv[0]))


def _systemctl_user(*args, timeout=5):
    env = os.environ.copy()
    try:
        env.setdefault("XDG_RUNTIME_DIR", "/run/user/%d" % os.getuid())
    except Exception:
        pass
    try:
        p = subprocess.run(["systemctl", "--user"] + list(args),
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                           text=True, timeout=timeout, env=env)
        return p.returncode == 0, (p.stdout or "").strip()
    except Exception as e:
        return False, str(e)


def _linger_enabled():
    """用户级 systemd 服务要开机未登录也启动，需要 loginctl enable-linger."""
    try:
        import pwd
        user = os.environ.get("USER") or pwd.getpwuid(os.getuid()).pw_name
    except Exception:
        user = os.environ.get("USER") or ""
    if not user:
        return False
    try:
        p = subprocess.run(["loginctl", "show-user", user, "-p", "Linger", "--value"],
                           stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                           text=True, timeout=4)
        return p.stdout.strip().lower() in ("yes", "true", "1")
    except Exception:
        return False


def _systemd_unit():
    argv = _app_argv()
    workdir = _app_workdir(argv)
    exec_start = " ".join(_exec_quote(a) for a in argv)
    return "\n".join([
        "[Unit]",
        "Description=BOX3 Console (Ubuntu monitor mode)",
        "After=network-online.target",
        "Wants=network-online.target",
        "",
        "[Service]",
        "Type=simple",
        "WorkingDirectory=" + workdir,
        "ExecStart=" + exec_start,
        "Restart=on-failure",
        "RestartSec=5",
        "Environment=PYTHONUNBUFFERED=1",
        "",
        "[Install]",
        "WantedBy=default.target",
        "",
    ])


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
    workdir = _app_workdir(argv)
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


def _headless_autostart_get():
    unit = _unit_file()
    link = _wants_link()
    expected = app_command()
    try:
        with open(unit, "r", encoding="utf-8", errors="replace") as f:
            txt = f.read()
    except OSError:
        txt = ""
    exists = bool(txt)
    exec_line = ""
    for raw in txt.splitlines():
        line = raw.strip()
        if line.startswith("ExecStart="):
            exec_line = line.split("=", 1)[1].strip()
            break
    target_ok = bool(exec_line) and (
        "box3_hub_gui.py" in exec_line or "BOX3Console" in exec_line
        or (IS_FROZEN and os.path.basename(_app_argv()[0]) in exec_line)
    )
    enabled_flag = bool(exists and os.path.lexists(link))
    if exists:
        ok, out = _systemctl_user("is-enabled", SYSTEMD_UNIT_NAME)
        if ok or out.strip().lower() == "enabled":
            enabled_flag = True
    linger = _linger_enabled()
    return {
        "enabled": bool(exists and target_ok and enabled_flag),
        "command": exec_line or expected,
        "expected": expected,
        "available": True,
        "frozen": IS_FROZEN,
        "method": "systemd",
        "headless": True,
        "file": unit,
        "linger": linger,
        "wants_link": os.path.lexists(link),
    }


def autostart_get():
    if not sys.platform.startswith("linux"):
        return {"enabled": False, "command": "", "available": False}
    try:
        if _is_headless():
            return _headless_autostart_get()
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


def _headless_autostart_set(enabled):
    unit = _unit_file()
    link = _wants_link()
    if enabled:
        os.makedirs(os.path.dirname(unit), exist_ok=True)
        tmp = unit + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(_systemd_unit())
        os.replace(tmp, unit)
        try:
            os.chmod(unit, 0o644)
        except OSError:
            pass
        # 保底：手动建立 default.target.wants 软链（systemd --user 不可用时仍可被下次启动识别）
        try:
            os.makedirs(os.path.dirname(link), exist_ok=True)
            if os.path.lexists(link):
                os.remove(link)
            os.symlink(os.path.join("..", SYSTEMD_UNIT_NAME), link)
        except OSError:
            pass
        ok1, out1 = _systemctl_user("daemon-reload")
        ok2, out2 = _systemctl_user("enable", SYSTEMD_UNIT_NAME)
        if not (ok1 and ok2):
            _log("systemd --user 调用未完全成功（已写入 unit 与 wants 软链，将在用户 systemd 下次启动生效）: %s" %
                 (out2 or out1)[:200], "warn")
        _log("已开启开机自启（systemd 用户服务）: %s" % _unit_file())
    else:
        try:
            _systemctl_user("disable", SYSTEMD_UNIT_NAME)
        except Exception:
            pass
        try:
            os.remove(unit)
        except FileNotFoundError:
            pass
        try:
            if os.path.lexists(link):
                os.remove(link)
        except OSError:
            pass
        _systemctl_user("daemon-reload")
        _log("已关闭开机自启（systemd 用户服务）")
    return _headless_autostart_get()


def autostart_set(enabled):
    if not sys.platform.startswith("linux"):
        raise RuntimeError("开机自启仅支持 Windows / Linux 桌面")
    if _is_headless():
        return _headless_autostart_set(enabled)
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
