# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller one-dir spec for the BOX3 desktop console.

Build from the project root:
    python -m PyInstaller --noconfirm --distpath dist --workpath build/pyinstaller packaging/BOX3Console.spec
Output: dist/BOX3Console/BOX3Console.exe
"""
import os
from PyInstaller.utils.hooks import collect_all, collect_submodules

SPEC_DIR = os.path.abspath(SPECPATH)
ROOT = os.path.dirname(SPEC_DIR)
PC = os.path.join(ROOT, "pc")
ICON = os.path.join(SPEC_DIR, "box3.ico")

datas = [
    (os.path.join(PC, "gui", "dist"), "pc/gui/dist"),
    (os.path.join(PC, "models"), "pc/models"),
    (os.path.join(PC, "wb_oracle"), "pc/wb_oracle"),
]
binaries = []
hidden = [
    "pcmon", "doubao_checkin", "desktop", "box3_ble", "screen_schedule", "updater",
    "cryptography", "esptool",
    "serial", "serial.tools", "serial.tools.list_ports",
    "psutil", "numpy", "winreg",
    "win32gui", "win32con", "win32api", "win32file", "win32process",
    "win32com", "win32com.client", "pythoncom", "pywintypes",
]

for pkg in ("sherpa_onnx", "pystray", "bleak", "PIL"):
    try:
        d, b, h = collect_all(pkg)
        datas += d
        binaries += b
        hidden += h
    except Exception as e:
        print("collect_all(%s) skipped: %s" % (pkg, e))

hidden += collect_submodules("win32com")
hidden = sorted(set(hidden))

a = Analysis(
    [os.path.join(PC, "box3_hub_gui.py")],
    pathex=[PC, ROOT],
    binaries=binaries,
    datas=datas,
    hiddenimports=hidden,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["tkinter", "matplotlib", "scipy", "pandas", "IPython", "notebook"],
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="BOX3Console",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,                 # GUI app: no console window
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=ICON,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="BOX3Console",
)
