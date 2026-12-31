#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""sensors_linux.py - Linux 硬件传感器读取（无第三方依赖，纯 sysfs）.

为 BOX3 监控模式提供与 Windows 版 TempReader 相同的接口：
    read()       -> (cpu_temp_c, ram_temp_c)
    read_power() -> (cpu_package_w, None)   # GPU 功耗仍由 NVML (GpuReader) 提供

数据来源（Ubuntu 22.04 / 24.04 / 26.04 通用）：
  * CPU 温度: /sys/class/hwmon/hwmon*/name 为 coretemp / k10temp / zenpower 等，
    优先 package / Tdie / Tctl 通道；再回退到 thermal_zone (x86_pkg_temp 等)。
  * 内存温度: hwmon 中的 spd5118 (DDR5 SPD Hub) / jc42，按最高温取值；
    没有对应硬件时返回 None，界面显示 --。
  * CPU 功耗: /sys/class/powercap/intel-rapl* 的 package-0 energy_uj 差分
    （新内核嵌套在 intel-rapl/ 子目录，旧内核直接在 powercap/ 下），
    回退到 hwmon 的 amd_energy energy*_input 差分或 CPU hwmon 的 power*_average。
    部分 Ubuntu 系统将 energy_uj 权限收紧为 root-only；读不到时自动降级返回
    None（不报错、不影响其它监控项）。
"""
import glob
import os
import re
import time

CPU_CHIP_NAMES = {
    "coretemp", "k10temp", "zenpower", "k8temp", "via_cputemp",
    "cpu_thermal", "cpu-thermal", "soc_thermal", "soc-thermal",
}
RAM_CHIP_NAMES = {"spd5118", "jc42"}
THERMAL_CPU_TYPES = {"x86_pkg_temp", "intel_pkg_temp", "cpu-thermal",
                     "cpu_thermal", "soc_thermal", "soc-thermal"}

# 温度合法范围（摄氏度）
CPU_TEMP_RANGE = (-20.0, 130.0)
RAM_TEMP_RANGE = (0.0, 110.0)


def _read_text(path):
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            return f.read().strip()
    except OSError:
        return ""


def _read_float(path):
    s = _read_text(path)
    if not s:
        return None
    try:
        return float(s)
    except ValueError:
        return None


class LinuxSensors:
    """sysfs 传感器读取器，接口对齐 pcmon.TempReader。"""

    HWMON = "sys/class/hwmon"
    THERMAL = "sys/class/thermal"
    POWERCAP = "sys/class/powercap"
    REDISCOVER_S = 10.0
    POWER_RETRY_S = 20.0

    def __init__(self, root="/", log=None):
        self.root = (root or "/").rstrip("/")
        self.log = log
        self._chips = None
        self._chips_ts = 0.0
        self._sources = {}
        self._energy_src = None
        self._energy_retry = 0.0
        self._prev_energy = None
        self._prev_energy_t = None
        self._last_power_fallback_warned = False

    # ------------------------------------------------------------------ paths
    def _p(self, rel):
        return os.path.join(self.root + "/" + rel.lstrip("/"))

    def _glob_dirs(self, rel):
        return sorted(glob.glob(self._p(rel)))

    # ------------------------------------------------------------- hwmon chips
    def _discover_chips(self, force=False):
        now = time.time()
        if not force and self._chips is not None and now - self._chips_ts < self.REDISCOVER_S:
            return self._chips
        chips = []
        for d in self._glob_dirs(self.HWMON + "/hwmon*"):
            name = _read_text(os.path.join(d, "name")).lower()
            if name:
                chips.append((name, d))
        self._chips = chips
        self._chips_ts = now
        return chips

    def _hwmon_entries(self, d):
        """Yield (stem, raw_value_float, label_lower) for temp*_input files."""
        for path in sorted(glob.glob(os.path.join(d, "temp*_input"))):
            m = re.match(r"^(temp\d+)_input$", os.path.basename(path))
            if not m:
                continue
            stem = m.group(1)
            val = _read_float(path)
            if val is None:
                continue
            label = _read_text(os.path.join(d, stem + "_label")).lower()
            yield stem, val, label

    @staticmethod
    def _to_c(raw):
        """hwmon/thermal 的毫摄氏度 -> 摄氏度。"""
        return raw / 1000.0

    def _read_cpu_temp(self):
        best = None          # (priority, value, source)
        chips = self._discover_chips()
        for name, d in chips:
            if name not in CPU_CHIP_NAMES:
                continue
            for stem, raw, label in self._hwmon_entries(d):
                c = self._to_c(raw)
                if not (CPU_TEMP_RANGE[0] <= c <= CPU_TEMP_RANGE[1]):
                    continue
                # 优先级: package(0) > Tdie(1) > Tctl(2) > 其它/首个通道(3)
                if "package" in label or "pkg" in label:
                    prio = 0
                elif label == "tdie":
                    prio = 1
                elif label == "tctl":
                    prio = 2
                elif name in ("coretemp", "k10temp", "zenpower") and stem in ("temp1", "temp2"):
                    prio = 3
                else:
                    prio = 4
                cand = (prio, c, "%s:%s" % (name, stem))
                if best is None or cand[0] < best[0]:
                    best = cand
        if best is not None:
            return best[1], best[2]
        # 回退: thermal_zone（只接受明确标注为 CPU 包温度的类型）
        for zdir in self._glob_dirs(self.THERMAL + "/thermal_zone*"):
            ztype = _read_text(os.path.join(zdir, "type")).lower()
            if ztype not in THERMAL_CPU_TYPES:
                continue
            raw = _read_float(os.path.join(zdir, "temp"))
            if raw is None:
                continue
            c = self._to_c(raw)
            if CPU_TEMP_RANGE[0] <= c <= CPU_TEMP_RANGE[1]:
                return c, "thermal:%s" % ztype
        return None, ""

    def _read_ram_temp(self):
        best = None
        for name, d in self._discover_chips():
            if name not in RAM_CHIP_NAMES:
                continue
            for _stem, raw, _label in self._hwmon_entries(d):
                c = self._to_c(raw)
                if not (RAM_TEMP_RANGE[0] <= c <= RAM_TEMP_RANGE[1]):
                    continue
                if best is None or c > best[0]:
                    best = (c, "%s:%s" % (name, _stem))
        if best is not None:
            return best[0], best[1]
        return None, ""

    # ------------------------------------------------------------- CPU power
    def _discover_energy_source(self):
        """Locate a cumulative energy counter (microjoules) for CPU package power."""
        # 1) RAPL via powercap (Intel + modern AMD). 两类目录布局都支持：
        #    /sys/class/powercap/intel-rapl:0/energy_uj
        #    /sys/class/powercap/intel-rapl/intel-rapl:0/energy_uj
        cands = []
        pc = self._p(self.POWERCAP)
        for base in (pc, os.path.join(pc, "intel-rapl")):
            try:
                names = sorted(os.listdir(base))
            except OSError:
                continue
            for n in names:
                if not re.match(r"^intel-rapl:\d+$", n):
                    continue
                d = os.path.join(base, n)
                ef = os.path.join(d, "energy_uj")
                if not os.path.isfile(ef):
                    continue
                dom_name = _read_text(os.path.join(d, "name")).lower()
                # 优先 package-0，其次第一个顶层 domain
                prio = 0 if dom_name.startswith("package") else 1
                if dom_name and dom_name not in ("package-0", "package-1"):
                    # 顶层 intel-rapl:N 一般是 package；保留兜底
                    prio = 2
                maxf = os.path.join(d, "max_energy_range_uj")
                max_v = _read_float(maxf)
                cands.append((prio, n, {"kind": "file", "path": ef,
                                        "max": max_v, "label": "rapl:%s" % (dom_name or n)}))
        if cands:
            cands.sort(key=lambda x: (x[0], x[1]))
            return cands[0][2]
        # 2) hwmon amd_energy (AMD 旧平台): energy1_input ... 单位微焦
        for name, d in self._discover_chips():
            if name != "amd_energy":
                continue
            files = sorted(glob.glob(os.path.join(d, "energy*_input")))
            if files:
                return {"kind": "multi", "paths": files, "max": None,
                        "label": "hwmon:amd_energy"}
        return None

    def _read_energy_raw(self, src):
        """Return cumulative microjoules, or None on failure/permission error."""
        try:
            if src["kind"] == "file":
                v = _read_float(src["path"])
                return v
            total = 0.0
            for p in src["paths"]:
                v = _read_float(p)
                if v is None:
                    return None
                total += v
            return total
        except OSError:
            return None

    def _read_hwmon_power_avg(self):
        """Fallback: CPU hwmon power*_average (microwatts)."""
        for name, d in self._discover_chips():
            if name not in CPU_CHIP_NAMES:
                continue
            for path in sorted(glob.glob(os.path.join(d, "power*_average"))):
                uw = _read_float(path)
                if uw is None:
                    continue
                w = uw / 1e6
                if 0.0 < w < 1500.0:
                    return round(w, 1)
        return None

    def read_power(self):
        now = time.monotonic()
        if self._energy_src is None and now >= self._energy_retry:
            self._energy_src = self._discover_energy_source()
            if self._energy_src is None:
                self._energy_retry = now + 30.0
        src = self._energy_src
        if src is not None:
            raw = self._read_energy_raw(src)
            if raw is None:
                # 无权限 / 计数器消失：暂缓重试，避免每帧无效读文件
                self._energy_src = None
                self._energy_retry = now + self.POWER_RETRY_S
                self._prev_energy = None
                self._prev_energy_t = None
            else:
                prev, prev_t = self._prev_energy, self._prev_energy_t
                self._prev_energy, self._prev_energy_t = raw, now
                if prev is not None and prev_t is not None:
                    dt = now - prev_t
                    if 0.05 <= dt <= 30.0:
                        delta = raw - prev
                        if delta < 0:
                            mx = src.get("max")
                            if mx and mx > 0:
                                delta += mx
                            else:
                                delta = 0.0
                        if delta > 0:
                            watts = delta / 1e6 / dt
                            if 0.0 < watts < 1500.0:
                                return round(watts, 1), None
                # 第一帧只建立基线；无增量时继续等
        w = self._read_hwmon_power_avg()
        return (w, None) if w is not None else (None, None)

    # ---------------------------------------------------------------- public
    def read(self):
        cpu, _src = self._read_cpu_temp()
        ram, _src2 = self._read_ram_temp()
        return (int(round(cpu)) if cpu is not None else None,
                int(round(ram)) if ram is not None else None)

    def probe(self):
        """Diagnostics: which sysfs sources are visible right now."""
        cpu, csrc = self._read_cpu_temp()
        ram, rsrc = self._read_ram_temp()
        src = self._energy_src or self._discover_energy_source()
        power_avg = self._read_hwmon_power_avg()
        return {
            "cpu_temp": csrc,
            "ram_temp": rsrc,
            "cpu_power": (src or {}).get("label", ""),
            "cpu_power_avg": power_avg is not None,
        }


# 兼容别名：与 Windows 侧 TempReader 命名一致
LinuxTempReader = LinuxSensors
