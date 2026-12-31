#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""platform_compat.py - BOX3 控制台平台探测与能力协商（Windows / Linux 自动切换）.

设计目标:
  * Windows: 保持原有完整功能（桌面托盘 / 开机自启计划任务 / LHM 传感器 /
    双语音助手窗口注入 / 签腾讯 / 豆包签到 / 更新与烧录）。
  * Linux (Ubuntu 22.04 / 24.04 / 26.04): 以「监控模式」运行，只开放
    设备概览 / 无线网络 / 电脑监控；传感器改用 sysfs (hwmon + RAPL)，
    自动启动改用 XDG autostart；其余 Windows 客户端绑定功能自动隐藏。
  * 平台判断只在这里做一次，后端其它模块只读取 capabilities()，前端按
    capabilities.tabs 自动裁剪控制台页签，无需用户手动切换配置。
"""
import os
import platform
import sys

IS_WIN = sys.platform == "win32"
IS_LINUX = sys.platform.startswith("linux")
IS_MAC = sys.platform == "darwin"

# 控制台侧边栏页签 id（与 box3_hub_gui.CONSOLE_TABS / 前端 App.vue 保持一致）
ALL_TABS = [
    "overview", "wifi", "monitor", "voice", "doubao_voice",
    "wb", "db", "screen", "update", "firmware",
]
# Ubuntu / Linux 只做监控：设备概览 + 无线网络 + 电脑监控
LINUX_MONITOR_TABS = ["overview", "wifi", "monitor"]


def _linux_pretty_name():
    """Return e.g. 'Ubuntu 24.04.1 LTS' from /etc/os-release (best effort)."""
    for path in ("/etc/os-release", "/usr/lib/os-release"):
        try:
            data = {}
            with open(path, "r", encoding="utf-8", errors="replace") as f:
                for line in f:
                    line = line.strip()
                    if not line or line.startswith("#") or "=" not in line:
                        continue
                    k, v = line.split("=", 1)
                    data[k.strip()] = v.strip().strip('"').strip("'")
            name = data.get("PRETTY_NAME") or " ".join(
                x for x in (data.get("NAME"), data.get("VERSION")) if x)
            if name:
                return name
        except OSError:
            continue
    try:
        return platform.platform()
    except Exception:
        return "Linux"


def _os_version():
    if IS_WIN:
        try:
            return platform.platform()
        except Exception:
            return "Windows"
    if IS_LINUX:
        return _linux_pretty_name()
    try:
        return platform.platform()
    except Exception:
        return platform.system() or sys.platform


def _detect_headless():
    """Linux 无桌面/服务器环境判断：没有显示服务或没有桌面会话标记即视为 headless.

    可用 BOX3_HEADLESS=1/0 强制覆盖。无桌面时自启改用 systemd 用户服务，
    控制台仍通过浏览器访问（本机或 SSH 隧道 / --host 局域网监听）。
    """
    if not IS_LINUX:
        return False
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


def _build_capabilities():
    os_name = "windows" if IS_WIN else ("linux" if IS_LINUX else
                                        ("macos" if IS_MAC else sys.platform))
    if IS_WIN:
        return {
            "os": os_name,
            "os_version": _os_version(),
            "platform_label": "Windows",
            "monitor_only": False,
            "headless": False,
            "tabs": list(ALL_TABS),
            "features": {
                "monitor": True,
                "gpu_nvml": True,
                "cpu_temp": True,
                "cpu_power": True,
                "ram_temp": True,
                "autostart": True,
                "tray": True,
                "screen_monitor": True,
                "voice": True,
                "checkin_wb": True,
                "checkin_db": True,
                "updater": True,
                "firmware_flash": True,
                "sensors_source": "lhm+aida64",
            },
        }
    # Linux / macOS: 监控模式（macOS 未专门适配传感器，自动降级）
    headless = _detect_headless()
    return {
        "os": os_name,
        "os_version": _os_version(),
        "platform_label": "Linux" if IS_LINUX else ("macOS" if IS_MAC else os_name),
        "monitor_only": True,
        "headless": headless,
        "tabs": list(LINUX_MONITOR_TABS),
        "features": {
            "monitor": True,
            "gpu_nvml": True,
            "cpu_temp": IS_LINUX,      # hwmon / thermal_zone，读不到则显示 --
            "cpu_power": IS_LINUX,     # RAPL / hwmon power，读不到则显示 --
            "ram_temp": IS_LINUX,      # spd5118 等，读不到则显示 --
            "autostart": IS_LINUX,     # 桌面 XDG / 无桌面 systemd 用户服务
            "autostart_method": ("systemd" if headless else "xdg") if IS_LINUX else "none",
            "tray": False,
            "screen_monitor": False,
            "voice": False,
            "checkin_wb": False,
            "checkin_db": False,
            "updater": False,
            "firmware_flash": False,
            "sensors_source": "sysfs-hwmon+rapl" if IS_LINUX else "none",
        },
    }


_CAPS = _build_capabilities()


def capabilities():
    """Return a shallow copy of the platform capability description."""
    out = dict(_CAPS)
    out["tabs"] = list(_CAPS["tabs"])
    out["features"] = dict(_CAPS["features"])
    return out


def is_monitor_only():
    return bool(_CAPS.get("monitor_only"))


def platform_label():
    return "%s (%s)" % (_CAPS.get("platform_label") or sys.platform,
                        _CAPS.get("os_version") or "")
