# -*- coding: utf-8 -*-
"""Isolated hardware-sensor helper (LibreHardwareMonitor via pythonnet).

Windows does not expose CPU package temperature / package power (Intel RAPL
MSR) or DIMM (SPD hub) temperatures to user mode.  LibreHardwareMonitorLib
reads them through the PawnIO kernel driver (sandboxed bytecode driver,
https://pawnio.eu), so no AIDA64 installation or process is needed.

This helper runs in its **own process** (spawned by the console; the console
never loads .NET or touches the driver itself).  It writes one JSON object per
line to stdout:

    {"ctemp": 34, "rtemp": 34, "cpup": 26.2}      # only the keys it could read
    {"status": "ok", "hardware": 6}                # startup diagnostics
    {"status": "error", "msg": "..."}              # fatal (missing DLL etc.)
    {"status": "nodata", "msg": "..."}             # driver missing / not admin

The console feeds the numbers into pcmon.set_lhm_sensors(); when this helper
is absent or silent for a few seconds, TempReader falls back to the AIDA64
shared memory (if AIDA64 happens to be running) or leaves the values empty.
The helper exits as soon as its stdin pipe closes (i.e. the console is gone).
"""
import json
import os
import sys
import threading
import time

# Order matters only in that the dependencies are resolved before LHM itself;
# all files live next to each other in pc/lhm (frozen: _MEIPASS/pc/lhm).
_ASSEMBLIES = (
    "System.Buffers", "System.Numerics.Vectors", "System.Runtime.CompilerServices.Unsafe",
    "System.Memory", "System.Threading.AccessControl", "System.Security.AccessControl",
    "System.Security.Principal.Windows", "Microsoft.Win32.Registry", "System.CodeDom",
    "System.Management", "BlackSharp.Core", "HidSharp", "DiskInfoToolkit",
    "RAMSPDToolkit-NDD", "LibreHardwareMonitorLib",
)


def _dll_dir():
    base = getattr(sys, "_MEIPASS", None)
    if base:
        cand = os.path.join(base, "pc", "lhm")
        if os.path.isdir(cand):
            return cand
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), "lhm")


def _emit(obj):
    try:
        sys.stdout.write(json.dumps(obj) + "\n")
        sys.stdout.flush()
    except Exception:
        pass


def _watch_stdin():
    """EOF on stdin = the console closed our pipe -> exit immediately."""
    try:
        sys.stdin.buffer.read(1)
    except Exception:
        pass
    os._exit(0)


def _read_round(cpu_list, mem_list):
    out = {}
    ctemp = cpup = rtemp = None
    for hw in cpu_list:
        try:
            hw.Update()
        except Exception:
            continue
        pkg_t = core_max = pkg_p = None
        for s in hw.Sensors:
            try:
                st = str(s.SensorType)
                nm = s.Name
                if st == "Temperature":
                    if nm == "CPU Package":
                        pkg_t = s.Value
                    elif nm == "Core Max":
                        core_max = s.Value
                elif st == "Power" and nm == "CPU Package":
                    pkg_p = s.Value
            except Exception:
                continue
        tv = pkg_t if pkg_t is not None else core_max
        if tv is not None:
            try:
                ctemp = int(round(float(tv)))
            except Exception:
                pass
        if pkg_p is not None:
            try:
                pw = float(pkg_p)
                if 0.0 < pw < 500.0:
                    cpup = round(pw, 1)
            except Exception:
                pass
    dimms = []
    for hw in mem_list:
        try:
            hw.Update()
        except Exception:
            continue
        for s in hw.Sensors:
            try:
                if str(s.SensorType) == "Temperature" and s.Name.startswith("DIMM #") and s.Value is not None:
                    dimms.append(float(s.Value))
            except Exception:
                continue
    if dimms:
        rtemp = int(round(max(dimms)))
    if ctemp is not None:
        out["ctemp"] = ctemp
    if rtemp is not None:
        out["rtemp"] = rtemp
    if cpup is not None:
        out["cpup"] = cpup
    return out


def main():
    threading.Thread(target=_watch_stdin, daemon=True, name="stdin-watch").start()
    try:
        dll = _dll_dir()
        os.environ["PATH"] = dll + os.pathsep + os.environ.get("PATH", "")
        if dll not in sys.path:
            sys.path.insert(0, dll)
        import clr  # pythonnet
        for name in _ASSEMBLIES:
            clr.AddReference(os.path.join(dll, name + ".dll"))
        from LibreHardwareMonitor.Hardware import Computer
        comp = Computer()
        comp.IsCpuEnabled = True
        comp.IsMemoryEnabled = True
        comp.Open()
    except Exception as e:
        _emit({"status": "error", "msg": "%s: %s" % (type(e).__name__, e)})
        return 1

    cpu_list, mem_list = [], []
    for hw in comp.Hardware:
        try:
            t = str(hw.HardwareType)
        except Exception:
            continue
        if t == "Cpu":
            cpu_list.append(hw)
        elif t == "Memory":
            mem_list.append(hw)
    _emit({"status": "ok", "hardware": len(list(comp.Hardware)), "cpu": len(cpu_list), "mem": len(mem_list)})

    empty_rounds = 0
    while True:
        try:
            data = _read_round(cpu_list, mem_list)
        except Exception as e:
            data = {}
            _emit({"status": "error", "msg": "update: %s: %s" % (type(e).__name__, e)})
        if data:
            empty_rounds = 0
            _emit(data)
        else:
            empty_rounds += 1
            if empty_rounds == 3:
                _emit({"status": "nodata",
                       "msg": "LHM 未读到 CPU 温度/功耗与内存温度（缺少 PawnIO 驱动或无管理员权限？）"})
        time.sleep(1.0)


if __name__ == "__main__":
    raise SystemExit(main())
