# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller ONE-FILE spec for the BOX3 desktop console.

Everything (Python runtime, Vue build, offline ASR model, native DLLs) is
embedded in a single BOX3Console.exe. At startup the bootloader unpacks the
payload into a temporary _MEIxxxxxx folder, so the EXE can be copied anywhere
and run on a machine without Python.

Build from the project root:
    python -m PyInstaller --noconfirm --distpath dist --workpath build/pyinstaller-onefile packaging/BOX3Console-onefile.spec
Output: dist/BOX3Console.exe  (single file, no _internal folder)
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
    (os.path.join(PC, "lhm"), "pc/lhm"),                       # LibreHardwareMonitorLib + deps (sensor helper)
    (os.path.join(SPEC_DIR, "PawnIO_setup.exe"), "packaging"),  # PawnIO driver installer (auto-install when missing)
]
binaries = []
hidden = [
    "pcmon", "doubao_checkin", "desktop", "box3_ble", "screen_schedule", "updater",
    "sensor_helper", "pythonnet", "clr_loader", "cffi", "_cffi_backend",
    "cryptography",
    "serial", "serial.tools", "serial.tools.list_ports",
    "esptool",
    "psutil", "numpy", "winreg",
    "win32gui", "win32con", "win32api", "win32file", "win32process",
    "win32com", "win32com.client", "pythoncom", "pywintypes",
]

for pkg in ("sherpa_onnx", "pystray", "bleak", "PIL", "esptool", "cryptography",
            "pythonnet", "clr_loader"):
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
    excludes=["tkinter", "matplotlib", "scipy", "pandas", "IPython", "notebook",
              "PyQt5", "PySide2", "PySide6", "pytest"],
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="BOX3Console",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,                     # UPX on onnxruntime / numpy DLLs is unsafe
    upx_exclude=[],
    runtime_tmpdir=None,           # use the OS temp folder for _MEIxxxxxx
    console=False,                 # GUI app: no console window
    uac_admin=True,                # requireAdministrator: needed for the sensor helper (PawnIO driver)
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=ICON,
)
