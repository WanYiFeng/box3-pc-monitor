#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""desktop.py - Windows desktop integration for the BOX3 console.

Provides three things used by ``box3_hub_gui.py``:

* ``autostart_get()`` / ``autostart_set()``  - HKCU Run-key on/off switch.
* ``start_tray()`` - system-tray icon with a right-click menu (open/hide the
  console, toggle autostart, open the data folder, about, quit).
* ``hide_console()`` / ``show_console()`` - hide/show the chromeless browser
  app window so the console can live in the tray without a visible window.
* ``set_monitor_power()`` - turn the Windows monitor off/on (used by the
  screen-sleep schedule).
* ``start_close_watch()`` - notice that the user clicked the window's X and
  keep the tray alive, so closing the GUI means "minimize to tray".

Everything is optional: on non-Windows platforms (or when pystray / pywin32
are missing) the helpers degrade to no-ops and the HTTP backend still runs.
"""
import os
import sys
import threading
import time

IS_WIN = sys.platform == "win32"
IS_FROZEN = bool(getattr(sys, "frozen", False))

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_NAME = "BOX3Console"
APP_TITLE = "BOX3 桌面助手"

_exe_path = os.path.abspath(sys.executable) if IS_FROZEN else ""
_hidden_windows = []
_icon = None
_handlers = {}
_win_lock = threading.RLock()
_last_open_ts = 0.0
OPEN_DEBOUNCE = 4.0     # ignore repeated "open" requests while a new window starts


# --------------------------------------------------------------------------
# paths & helpers
# --------------------------------------------------------------------------
def app_command():
    """Command line used for the Run key (always silent: tray only)."""
    if IS_FROZEN:
        return '"%s" --tray --no-browser --silent' % _exe_path
    pyw = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
    if not os.path.isfile(pyw):
        pyw = sys.executable
    script = os.path.abspath(os.path.join(os.path.dirname(__file__), "box3_hub_gui.py"))
    return '"%s" "%s" --tray --no-browser --silent' % (pyw, script)


def _log(msg):
    fn = _handlers.get("log")
    if fn:
        try:
            fn(msg)
        except Exception:
            pass


# --------------------------------------------------------------------------
# autostart (HKCU\Software\Microsoft\Windows\CurrentVersion\Run)
# --------------------------------------------------------------------------
def autostart_get():
    if not IS_WIN:
        return {"enabled": False, "command": "", "available": False}
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
            try:
                val, _ = winreg.QueryValueEx(k, RUN_NAME)
            except FileNotFoundError:
                val = ""
        return {"enabled": bool(val), "command": val,
                "available": True, "expected": app_command(),
                "frozen": IS_FROZEN}
    except Exception as e:
        return {"enabled": False, "command": "", "available": False,
                "error": str(e), "frozen": IS_FROZEN}


def autostart_set(enabled):
    if not IS_WIN:
        raise RuntimeError("开机自启仅支持 Windows")
    import winreg
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as k:
        if enabled:
            cmd = app_command()
            winreg.SetValueEx(k, RUN_NAME, 0, winreg.REG_SZ, cmd)
            _log("已开启开机自启: %s" % cmd)
        else:
            try:
                winreg.DeleteValue(k, RUN_NAME)
            except FileNotFoundError:
                pass
            _log("已关闭开机自启")
    return autostart_get()


# --------------------------------------------------------------------------
# chromeless browser window hide / show
# --------------------------------------------------------------------------
def _is_console_title(title):
    """True only for the console app window (page title 'BOX3 桌面助手 · 控制台').

    A normal Chrome window that merely mentions BOX3 (e.g. a viewer for a 3D
    model page) must never be hidden, restored or counted as the console.
    """
    t = (title or "").strip()
    return t.startswith(APP_TITLE)


def _enum_app_windows():
    if not IS_WIN:
        return []
    try:
        import win32gui
    except Exception:
        return []
    found = []

    def cb(hwnd, _):
        try:
            if not win32gui.IsWindow(hwnd):
                return
            # Only the Chromium/Electron --app window. An Explorer window whose
            # title happens to contain "BOX3Console" must never be hidden.
            if win32gui.GetClassName(hwnd) not in ("Chrome_WidgetWin_0", "Chrome_WidgetWin_1"):
                return
            title = win32gui.GetWindowText(hwnd)
            if _is_console_title(title):
                found.append(hwnd)
        except Exception:
            pass

    try:
        win32gui.EnumWindows(cb, None)
    except Exception:
        pass
    return found


def hide_console():
    """Hide the console window (tray keeps running). Returns hidden count."""
    if not IS_WIN:
        return 0
    try:
        import win32gui
        import win32con
    except Exception:
        return 0
    with _win_lock:
        wins = _enum_app_windows()
        for hwnd in wins:
            try:
                win32gui.ShowWindow(hwnd, win32con.SW_HIDE)
            except Exception:
                pass
        if wins:
            _hidden_windows[:] = wins
        return len(wins)


def _bring_to_front(hwnd):
    """Show + restore + activate a window owned by another process."""
    try:
        import win32gui
        import win32con
    except Exception:
        return
    try:
        if win32gui.IsIconic(hwnd):
            win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
        else:
            win32gui.ShowWindow(hwnd, win32con.SW_SHOW)
        fg = 0
        tid_fg = tid_me = 0
        try:
            import win32api
            import win32process
            fg = win32gui.GetForegroundWindow()
            tid_me = win32api.GetCurrentThreadId()
            if fg:
                tid_fg = win32process.GetWindowThreadProcessId(fg)[0]
        except Exception:
            tid_fg = tid_me = 0
        attached = False
        if tid_fg and tid_me and tid_fg != tid_me:
            try:
                win32process.AttachThreadInput(tid_me, tid_fg, True)
                attached = True
            except Exception:
                attached = False
        try:
            win32gui.BringWindowToTop(hwnd)
            win32gui.SetForegroundWindow(hwnd)
        finally:
            if attached:
                try:
                    win32process.AttachThreadInput(tid_me, tid_fg, False)
                except Exception:
                    pass
    except Exception:
        pass


def _close_window(hwnd):
    """Ask a console window to close (fallback: hide it)."""
    try:
        import win32gui
        import win32con
        win32gui.PostMessage(hwnd, win32con.WM_CLOSE, 0, 0)
    except Exception:
        try:
            import win32gui
            import win32con
            win32gui.ShowWindow(hwnd, win32con.SW_HIDE)
        except Exception:
            pass


def focus_existing_console():
    """Reuse the console window if one already exists.

    Keeps a single window: the first visible one (or the first one found),
    brings it to the front and closes every other console window so stale
    duplicates from earlier runs never pile up on the taskbar. Returns True
    when an existing window was found and focused.
    """
    if not IS_WIN:
        return False
    try:
        import win32gui
    except Exception:
        return False
    with _win_lock:
        all_wins = _enum_app_windows()
        if not all_wins:
            return False
        visible = [h for h in all_wins if win32gui.IsWindowVisible(h)]
        keep = visible[0] if visible else all_wins[0]
        for h in all_wins:
            if h != keep:
                _close_window(h)
        _bring_to_front(keep)
        _hidden_windows[:] = []
        return True


def show_console():
    """Restore the hidden console window; open one only when none exists.

    Any console window that exists (visible, minimized or hidden with
    ``SW_HIDE``) is reused; a new window is spawned only when there is none,
    and repeated calls while that window is still starting are debounced so
    clicking the tray icon several times never stacks duplicate windows.
    Extra windows left over from earlier launches are closed, not just hidden.
    """
    global _last_open_ts
    if not IS_WIN:
        return 0
    try:
        import win32gui
    except Exception:
        return 0
    with _win_lock:
        if focus_existing_console():
            return 1
        now = time.time()
        if now - _last_open_ts < OPEN_DEBOUNCE:
            return 0
        _last_open_ts = now
        fn = _handlers.get("open")
        if fn:
            try:
                fn()
            except Exception:
                pass
        _hidden_windows[:] = []
        return 0


# --------------------------------------------------------------------------
# tray icon
# --------------------------------------------------------------------------
def make_icon_image(size=64):
    """Draw the BOX3 hexagon mark on a dark rounded tile (PIL RGBA)."""
    from PIL import Image, ImageDraw
    im = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    s = size / 64.0
    d.rounded_rectangle([1 * s, 1 * s, 63 * s, 63 * s], radius=14 * s,
                        fill=(15, 23, 42, 255), outline=(34, 211, 238, 90), width=max(1, int(2 * s)))
    hexa = [(32 * s, 8 * s), (53 * s, 20 * s), (53 * s, 44 * s),
            (32 * s, 56 * s), (11 * s, 44 * s), (11 * s, 20 * s)]
    d.line(hexa + [hexa[0]], fill=(34, 211, 238, 255), width=max(2, int(3.2 * s)), joint="curve")
    d.line([(11 * s, 20 * s), (32 * s, 32 * s), (53 * s, 20 * s)],
           fill=(34, 211, 238, 255), width=max(2, int(3.0 * s)), joint="curve")
    d.line([(32 * s, 32 * s), (32 * s, 56 * s)],
           fill=(34, 211, 238, 255), width=max(2, int(3.0 * s)))
    return im


def save_ico(path):
    im = make_icon_image(64)
    im.save(path, format="ICO", sizes=[(16, 16), (32, 32), (48, 48), (64, 64)])
    return path


def tray_available():
    if not IS_WIN:
        return False
    try:
        import pystray  # noqa: F401
        from PIL import Image  # noqa: F401
        return True
    except Exception:
        return False


def start_tray(handlers=None):
    """Start the tray icon in a background thread.

    handlers: dict with optional ``open``, ``quit``, ``log``, ``data_dir``,
    ``version`` callbacks. Returns True when the tray thread started.
    """
    global _icon
    _handlers.update(handlers or {})
    if not tray_available():
        _log("系统托盘不可用（缺少 pystray / pywin32）")
        return False
    try:
        import pystray
        from pystray import Menu, MenuItem
    except Exception as e:
        _log("系统托盘启动失败: %s" % e)
        return False

    version = str(_handlers.get("version") or "")

    def on_open(_icon=None, _item=None):
        show_console()

    def on_hide(_icon=None, _item=None):
        n = hide_console()
        _log("控制台已最小化到托盘（%d 个窗口）" % n if n else "未找到控制台窗口")

    def on_autostart(_icon=None, _item=None):
        try:
            st = autostart_set(not autostart_get()["enabled"])
            _log("开机自启：%s" % ("开启" if st["enabled"] else "关闭"))
        except Exception as e:
            _log("开机自启设置失败: %s" % e)

    def checked_autostart(_item):
        try:
            return autostart_get()["enabled"]
        except Exception:
            return False

    def on_folder(_icon=None, _item=None):
        folder = _handlers.get("data_dir")
        if folder and os.path.isdir(folder):
            try:
                os.startfile(folder)
            except Exception:
                pass
        fn = _handlers.get("open_folder")
        if fn:
            try:
                fn()
            except Exception:
                pass

    def on_about(_icon=None, _item=None):
        on_open()

    def on_quit(_icon=None, _item=None):
        fn = _handlers.get("quit")
        if fn:
            try:
                fn()
            except Exception:
                pass
        try:
            _icon.stop()
        except Exception:
            pass

    menu = Menu(
        MenuItem("打开控制台", on_open, default=True),
        MenuItem("隐藏控制台到托盘", on_hide),
        Menu.SEPARATOR,
        MenuItem("开机自动启动", on_autostart, checked=checked_autostart),
        MenuItem("打开数据目录", on_folder),
        Menu.SEPARATOR,
        MenuItem("BOX3 桌面助手 v%s" % version, on_about, enabled=False),
        MenuItem("退出", on_quit),
    )
    try:
        _icon = pystray.Icon(RUN_NAME, make_icon_image(), APP_TITLE, menu)
        if hasattr(_icon, "run_detached"):
            _icon.run_detached()
        else:
            threading.Thread(target=_icon.run, daemon=True, name="box3-tray").start()
        _log("系统托盘已启动（右键小图标查看菜单）")
        return True
    except Exception as e:
        _log("系统托盘启动失败: %s" % e)
        return False


def stop_tray():
    global _icon
    if _icon is not None:
        try:
            _icon.stop()
        except Exception:
            pass
        _icon = None


def notify_tray(message, title=APP_TITLE):
    """Show a one-shot balloon from the tray icon (no-op if tray is absent)."""
    if _icon is None:
        return False
    try:
        _icon.notify(str(message), str(title))
        return True
    except Exception:
        return False


# --------------------------------------------------------------------------
# monitor power (Windows only): SC_MONITORPOWER via WM_SYSCOMMAND broadcast
# --------------------------------------------------------------------------
def set_monitor_power(on):
    """Turn the PC display off (False) or back on (True). Returns bool."""
    if not IS_WIN:
        return False
    try:
        import ctypes
        user32 = ctypes.windll.user32
        HWND_BROADCAST = 0xFFFF
        WM_SYSCOMMAND = 0x0112
        SC_MONITORPOWER = 0xF170
        SMTO_ABORTIFHUNG = 0x0002
        lparam = -1 if on else 2          # -1 = on, 1 = low power, 2 = off
        res = ctypes.c_size_t()
        # Declare argtypes explicitly: LPARAM is 64-bit on x64, and passing a
        # plain Python int would go through c_int (32-bit), turning -1 into
        # 0x00000000FFFFFFFF and breaking the wake-up call.
        fn = user32.SendMessageTimeoutW
        fn.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_size_t,
                       ctypes.c_ssize_t, ctypes.c_uint, ctypes.c_uint,
                       ctypes.POINTER(ctypes.c_size_t)]
        fn.restype = ctypes.c_ssize_t
        ok = fn(ctypes.c_void_p(HWND_BROADCAST), WM_SYSCOMMAND,
                SC_MONITORPOWER, lparam, SMTO_ABORTIFHUNG, 2000,
                ctypes.byref(res))
        return bool(ok)
    except Exception:
        return False


# --------------------------------------------------------------------------
# "close button -> tray" watcher
# --------------------------------------------------------------------------
_close_watch_stop = threading.Event()
_close_watch_thread = None


def start_close_watch(on_close, interval=1.2):
    """Call on_close() once each time the console window disappears.

    The GUI is a Chromium --app window; JS cannot cancel its WM_CLOSE.  We
    therefore detect the disappearance from the outside and make sure the
    tray icon stays up (and tells the user how to come back).  Hiding the
    window via ``hide_console`` does NOT trigger this: the HWND still exists.
    """
    global _close_watch_thread
    if not IS_WIN or _close_watch_thread is not None:
        return False
    _close_watch_stop.clear()

    def _watch():
        seen = False
        fired = False
        while not _close_watch_stop.wait(interval):
            wins = _enum_app_windows()
            if wins:
                seen = True
                fired = False
            elif seen and not fired:
                fired = True
                try:
                    on_close()
                except Exception:
                    pass

    _close_watch_thread = threading.Thread(target=_watch, daemon=True,
                                            name="box3-close-watch")
    _close_watch_thread.start()
    return True


def stop_close_watch():
    _close_watch_stop.set()
