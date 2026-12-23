#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""screen_schedule.py - BOX3 息屏计划（时间段 / 星期 / 中国法定节假日）.

纯标准库模块，不依赖串口或 GUI，便于单独测试。判定只依赖本机时间：

* 时间段：可配置多段，支持跨夜（如 22:00 -> 08:00）；
* 星期周期：每个时间段按「开始那一天」的星期归属，跨夜段自动延续到次日；
* 中国节假日：内置国务院办公厅公布的 2025 / 2026 / 2027 年放假调休安排，
  支持「节假日全天息屏」「节假日保持亮屏」「忽略节假日」三种策略，
  也支持自定义休息日 / 补班日，未收录年份按周末 + 自定义日期处理。

配置文件（JSON）由控制台后端保存到数据目录，字段见 DEFAULT_CONFIG。
"""
import datetime as _dt
import json
import os
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

WEEK_NAMES = ("周一", "周二", "周三", "周四", "周五", "周六", "周日")
DAY_TYPES = {
    "workday": "工作日",
    "weekend": "周末",
    "holiday": "法定节假日",
    "makeup": "调休补班日",
}

# --------------------------------------------------------------------------
# 国务院办公厅「关于 XXXX 年部分节假日安排的通知」——放假区间与调休上班日
# 2025: 国办发明电〔2024〕? 号 (2024-11-12 发布)
# 2026: 国办发明电〔2025〕7 号 (2025-11-04 发布)
# 2027: 国办发明电〔2026〕10 号 (2026-11-05 发布)
# --------------------------------------------------------------------------
HOLIDAY_RANGES = {
    2025: [
        ("元旦", "2025-01-01", "2025-01-01"),
        ("春节", "2025-01-28", "2025-02-04"),
        ("清明节", "2025-04-04", "2025-04-06"),
        ("劳动节", "2025-05-01", "2025-05-05"),
        ("端午节", "2025-05-31", "2025-06-02"),
        ("国庆节·中秋节", "2025-10-01", "2025-10-08"),
    ],
    2026: [
        ("元旦", "2026-01-01", "2026-01-03"),
        ("春节", "2026-02-15", "2026-02-23"),
        ("清明节", "2026-04-04", "2026-04-06"),
        ("劳动节", "2026-05-01", "2026-05-05"),
        ("端午节", "2026-06-19", "2026-06-21"),
        ("中秋节", "2026-09-25", "2026-09-27"),
        ("国庆节", "2026-10-01", "2026-10-07"),
    ],
    2027: [
        ("元旦", "2027-01-01", "2027-01-03"),
        ("春节", "2027-02-05", "2027-02-13"),
        ("清明节", "2027-04-03", "2027-04-05"),
        ("劳动节", "2027-05-01", "2027-05-05"),
        ("端午节", "2027-06-09", "2027-06-09"),
        ("中秋节", "2027-09-15", "2027-09-15"),
        ("国庆节", "2027-10-01", "2027-10-07"),
    ],
}
MAKEUP_DAYS = {
    2025: ["2025-01-26", "2025-02-08", "2025-04-27", "2025-09-28", "2025-10-11"],
    2026: ["2026-01-04", "2026-02-14", "2026-02-28", "2026-05-09",
           "2026-09-20", "2026-10-10"],
    2027: ["2027-01-31", "2027-02-14", "2027-05-08", "2027-09-26", "2027-10-09"],
}
CALENDAR_YEARS = sorted(HOLIDAY_RANGES)
CALENDAR_SOURCE = "国务院办公厅放假调休通知（内置 2025–2027 + 自动采集 holiday-cn）"


def _d(s):
    return _dt.date.fromisoformat(s)


def _expand_ranges():
    """-> {iso_date: holiday_name}"""
    out = {}
    for year, ranges in HOLIDAY_RANGES.items():
        for name, a, b in ranges:
            cur, end = _d(a), _d(b)
            while cur <= end:
                out[cur.isoformat()] = name
                cur += _dt.timedelta(days=1)
    return out


CN_HOLIDAYS = _expand_ranges()          # replaced at runtime by install_calendar_data()
CN_MAKEUP = {d for days in MAKEUP_DAYS.values() for d in days}

# --------------------------------------------------------------------------
# 自动采集：holiday-cn 社区维护的国务院放假调休 JSON（无需每年改代码）
#   https://github.com/NateScarlet/holiday-cn
# days[] = {name, date, isOffDay}；isOffDay=false 即调休补班日。
# 三个镜像按国内可达性排序，任一成功即可；URL 模板可在设置页自定义。
# --------------------------------------------------------------------------
DEFAULT_CALENDAR_URL = "https://cdn.jsdelivr.net/gh/NateScarlet/holiday-cn@master/{year}.json"
CALENDAR_URLS = [
    DEFAULT_CALENDAR_URL,
    "https://fastly.jsdelivr.net/gh/NateScarlet/holiday-cn@master/{year}.json",
    "https://raw.githubusercontent.com/NateScarlet/holiday-cn/master/{year}.json",
]
HOLIDAY_CN_REPO = "https://github.com/NateScarlet/holiday-cn"


def _http_json(url, timeout=8.0):
    req = urllib.request.Request(url, headers={
        "User-Agent": "BOX3Console/1.4 (holiday calendar sync)",
        "Accept": "application/json",
    })
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read(2 * 1024 * 1024)
    return json.loads(raw.decode("utf-8", "replace"))


def parse_holiday_cn(data, year=None):
    """把 holiday-cn 的 JSON 解析成 {holidays, workdays, papers, year}。"""
    days = data.get("days")
    if not isinstance(days, list):
        raise ValueError("数据源格式异常：缺少 days 数组")
    holidays, workdays = {}, set()
    for it in days:
        if not isinstance(it, dict):
            continue
        date, off = str(it.get("date") or ""), bool(it.get("isOffDay"))
        if not _valid_date(date):
            continue
        if off:
            holidays[date] = str(it.get("name") or "法定节假日")
        else:
            workdays.add(date)
    if not holidays:
        raise ValueError("数据源没有有效放假日")
    y = int(data.get("year") or year or 0)
    return {"year": y, "holidays": holidays, "workdays": sorted(workdays),
            "papers": list(data.get("papers") or [])}


def fetch_year(year, url_template=None, timeout=8.0):
    """从网络抓取某一年的放假调休安排；依次尝试各镜像。"""
    templates = ([url_template] if url_template else []) + \
                [u for u in CALENDAR_URLS if u != url_template]
    errors = []
    for tpl in templates:
        if "{year}" not in tpl:
            continue
        url = tpl.replace("{year}", str(year))
        try:
            item = parse_holiday_cn(_http_json(url, timeout), year)
            item["source"] = url
            item["fetched"] = time.time()
            return item
        except (OSError, ValueError, urllib.error.URLError) as e:
            errors.append("%s: %s" % (urllib.parse.urlsplit(url).netloc, e))
    raise RuntimeError("; ".join(errors) or "没有可用的数据源")


def load_cache(path):
    try:
        with open(path, "r", encoding="utf-8") as f:
            d = json.load(f)
        if isinstance(d, dict) and isinstance(d.get("years"), dict):
            return d
    except (OSError, ValueError):
        pass
    return {"version": 1, "years": {}}


def save_cache(path, cache):
    os.makedirs(os.path.dirname(os.path.abspath(path)) or ".", exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(cache, f, ensure_ascii=False, indent=2)
    os.replace(tmp, path)
    return cache


def effective_maps(cache):
    """内置数据 + 缓存年份（缓存年份整年覆盖内置），返回 (holidays, workdays, years)。"""
    hs, ws = _expand_ranges(), set(d for v in MAKEUP_DAYS.values() for d in v)
    covered = set()
    for y, item in (cache.get("years") or {}).items():
        if not isinstance(item, dict):
            continue
        prefix = "%s-" % y
        for d in [d for d in hs if d.startswith(prefix)]:
            del hs[d]
        ws = {d for d in ws if not d.startswith(prefix)}
        hs.update({d: n for d, n in (item.get("holidays") or {}).items()
                   if _valid_date(d)})
        ws.update(d for d in (item.get("workdays") or []) if _valid_date(d))
        covered.add(int(y) if str(y).isdigit() else 0)
    years = sorted({int(d[:4]) for d in hs} | {c for c in covered if c})
    return hs, ws, years


def install_calendar_data(cache):
    """把合并后的日历装进运行时查表（判定函数全部走这两个全局）。"""
    global CN_HOLIDAYS, CN_MAKEUP, CALENDAR_YEARS
    hs, ws, years = effective_maps(cache)
    CN_HOLIDAYS, CN_MAKEUP, CALENDAR_YEARS = hs, ws, years
    return {"years": years, "holidays": len(hs), "workdays": len(ws)}


def sync_years(years, path, url_template=None, cache=None, timeout=8.0):
    """抓取指定年份并写入缓存，返回逐年的成功/失败报告。"""
    cache = cache if cache is not None else load_cache(path)
    report = {"ok": True, "years": [], "failed": [], "fetched": 0}
    for y in years:
        try:
            item = fetch_year(int(y), url_template=url_template, timeout=timeout)
            cache.setdefault("years", {})[str(item["year"] or y)] = {
                "holidays": item["holidays"], "workdays": item["workdays"],
                "papers": item["papers"], "source": item["source"],
                "fetched": item["fetched"],
            }
            report["years"].append(item["year"] or y)
            report["fetched"] += 1
        except Exception as e:
            report["failed"].append({"year": y, "error": str(e)[:200]})
    if report["fetched"]:
        save_cache(path, cache)
        report["installed"] = install_calendar_data(cache)
    report["cached_years"] = sorted(cache.get("years") or {})
    return report


def holiday_calendar(year=None):
    """节假日 / 补班日清单，供设置页展示。"""
    year = year or _dt.date.today().year
    hs = sorted((d, n) for d, n in CN_HOLIDAYS.items() if d.startswith("%04d-" % year))
    ws = sorted(d for d in CN_MAKEUP if d.startswith("%04d-" % year))
    return {"year": year, "years": CALENDAR_YEARS, "source": CALENDAR_SOURCE,
            "holidays": [{"date": d, "name": n} for d, n in hs],
            "workdays": ws}


# --------------------------------------------------------------------------
# config
# --------------------------------------------------------------------------
DEFAULT_CONFIG = {
    "enabled": True,
    # device = 只关 BOX3 屏幕背光, monitor = 只关电脑显示器, both = 两者
    "scope": "device",
    "weekdays": [0, 1, 2, 3, 4, 5, 6],   # 允许生效的星期 (0=周一)
    "ranges": [{"start": "22:00", "end": "08:00"}],
    # ignore | sleep_all_day | keep_awake
    "holiday_policy": "sleep_all_day",
    "respect_makeup_workday": True,
    "custom_holidays": [],       # 自定义全天休息日 (ISO date)
    "custom_workdays": [],       # 自定义补班 / 强制上班日
    "wake_grace_minutes": 30,    # 设备被按键/触摸唤醒后的豁免时长
    # 节假日日历自动采集（holiday-cn），每年国务院公布后无需再改代码
    "auto_calendar_update": True,
    "calendar_url": DEFAULT_CALENDAR_URL,   # 必须含 {year} 占位符
}
HOLIDAY_POLICIES = {
    "ignore": "按普通日期处理（只看星期 + 时间段）",
    "sleep_all_day": "法定节假日与自定义休息日全天息屏",
    "keep_awake": "法定节假日与自定义休息日全天亮屏",
}
SCOPES = {"device": "仅设备屏幕", "monitor": "仅电脑显示器", "both": "设备屏幕 + 电脑显示器"}

_TIME_RE = None


def _valid_time(v):
    try:
        h, m = str(v).split(":", 1)
        h, m = int(h), int(m)
        return 0 <= h <= 23 and 0 <= m <= 59
    except (ValueError, TypeError):
        return False


def _hhmm(v):
    h, m = str(v).split(":", 1)
    return "%02d:%02d" % (int(h), int(m))


def _valid_date(v):
    try:
        _d(str(v))
        return True
    except (ValueError, TypeError):
        return False


def normalize_config(raw):
    """把任意输入清洗成合法配置（未知字段忽略，非法值回退默认）。"""
    raw = raw if isinstance(raw, dict) else {}
    c = dict(DEFAULT_CONFIG)
    c["enabled"] = bool(raw.get("enabled", c["enabled"]))
    scope = str(raw.get("scope", c["scope"]))
    c["scope"] = scope if scope in SCOPES else c["scope"]
    policy = str(raw.get("holiday_policy", c["holiday_policy"]))
    c["holiday_policy"] = policy if policy in HOLIDAY_POLICIES else c["holiday_policy"]
    c["respect_makeup_workday"] = bool(raw.get("respect_makeup_workday", True))
    c["wake_grace_minutes"] = max(1, min(480, int(raw.get("wake_grace_minutes") or 30)))
    c["auto_calendar_update"] = bool(raw.get("auto_calendar_update", True))
    url = str(raw.get("calendar_url") or DEFAULT_CALENDAR_URL).strip()
    c["calendar_url"] = (url if "{year}" in url and
                         url.lower().startswith(("http://", "https://"))
                         else DEFAULT_CALENDAR_URL)

    wd = raw.get("weekdays", c["weekdays"])
    if isinstance(wd, (list, tuple)):
        got = []
        for x in wd:
            try:
                i = int(x)
            except (ValueError, TypeError):
                continue
            if 0 <= i <= 6 and i not in got:
                got.append(i)
        c["weekdays"] = sorted(got) if got else list(c["weekdays"])

    rs = raw.get("ranges", c["ranges"])
    out = []
    if isinstance(rs, (list, tuple)):
        for r in rs[:8]:
            if not isinstance(r, dict):
                continue
            if _valid_time(r.get("start")) and _valid_time(r.get("end")):
                out.append({"start": _hhmm(r["start"]), "end": _hhmm(r["end"])})
    c["ranges"] = out

    for key in ("custom_holidays", "custom_workdays"):
        v = raw.get(key, [])
        c[key] = sorted({str(x) for x in v if _valid_date(x)})[:200] if isinstance(v, (list, tuple)) else []
    return c


def load_config(path):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return normalize_config(json.load(f))
    except (OSError, ValueError):
        return normalize_config({})


def save_config(path, cfg):
    cfg = normalize_config(cfg)
    os.makedirs(os.path.dirname(os.path.abspath(path)) or ".", exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)
    os.replace(tmp, path)
    return cfg


# --------------------------------------------------------------------------
# decision core
# --------------------------------------------------------------------------
def _minutes(s):
    h, m = s.split(":", 1)
    return int(h) * 60 + int(m)


def day_info(cfg, date):
    """-> (day_type, label)；day_type: makeup / holiday / weekend / workday."""
    iso = date.isoformat() if hasattr(date, "isoformat") else str(date)
    if iso in cfg.get("custom_workdays", []):
        return "makeup", "自定义上班日"
    if cfg.get("respect_makeup_workday", True) and iso in CN_MAKEUP:
        return "makeup", "调休补班日"
    if iso in cfg.get("custom_holidays", []):
        return "holiday", "自定义休息日"
    name = CN_HOLIDAYS.get(iso)
    if name:
        return "holiday", name
    if date.weekday() >= 5:
        return "weekend", "周末"
    return "workday", "工作日"


def _day_matches(cfg, date):
    """星期是否命中；调休补班日按「已勾选的工作日」处理（本来是周末）。"""
    wd = set(cfg.get("weekdays") or [])
    dtype, _ = day_info(cfg, date)
    if dtype == "makeup" and cfg.get("respect_makeup_workday", True):
        return bool(wd & {0, 1, 2, 3, 4})
    return date.weekday() in wd


def _in_ranges(cfg, dt):
    """时间段 + 星期判定，返回命中的时间段描述或 None。"""
    cur = dt.hour * 60 + dt.minute
    today = dt.date()
    yesterday = today - _dt.timedelta(days=1)
    for r in cfg.get("ranges") or []:
        a, b = _minutes(r["start"]), _minutes(r["end"])
        if a == b:
            continue                     # 起止相同 = 空段
        if a < b:                        # 同日段
            if _day_matches(cfg, today) and a <= cur < b:
                return r
        else:                            # 跨夜段：今天上半夜 或 昨天延续到今天凌晨
            if _day_matches(cfg, today) and cur >= a:
                return r
            if _day_matches(cfg, yesterday) and cur < b:
                return r
    return None


def _auto_decision(cfg, dt):
    """不含手动覆盖 / 唤醒豁免的纯计划判定。"""
    dtype, label = day_info(cfg, dt.date())
    base = {"day_type": dtype, "day_label": label,
            "weekday": WEEK_NAMES[dt.weekday()], "time": dt.strftime("%H:%M")}
    if not cfg.get("enabled", True):
        return dict(base, sleep=False, reason="息屏计划未启用", source="disabled")
    policy = cfg.get("holiday_policy", "ignore")
    is_rest = dtype in ("holiday", "weekend")
    if dtype == "holiday" and policy == "sleep_all_day":
        return dict(base, sleep=True, reason="%s · 节假日全天息屏" % label, source="holiday")
    if dtype == "holiday" and policy == "keep_awake":
        return dict(base, sleep=False, reason="%s · 节假日保持亮屏" % label, source="holiday")
    r = _in_ranges(cfg, dt)
    if r:
        tag = "%s~%s" % (r["start"], r["end"])
        return dict(base, sleep=True, reason="%s · 作息时段 %s" % (WEEK_NAMES[dt.weekday()], tag),
                    source="range", range=tag)
    return dict(base, sleep=False, reason="%s · 亮屏时段" % label, source="idle")


def next_change(cfg, dt, cur_sleep=None, horizon_days=8):
    """分钟粒度扫描下一次状态翻转，返回 datetime（无翻转则 None）。"""
    if cur_sleep is None:
        cur_sleep = _auto_decision(cfg, dt)["sleep"]
    base = dt.replace(second=0, microsecond=0)
    step = _dt.timedelta(minutes=5)      # 5-min granularity is plenty for a schedule
    probe = base + step
    end = base + _dt.timedelta(days=horizon_days)
    while probe <= end:
        if _auto_decision(cfg, probe)["sleep"] != cur_sleep:
            return probe
        probe += step
    return None


def evaluate(cfg, dt=None, manual=None, manual_until=0.0, grace_until=0.0):
    """完整判定（含手动覆盖 / 本地唤醒豁免），供 API 与调度线程共用。"""
    dt = dt or _dt.datetime.now()
    now = time.time()
    ev = _auto_decision(cfg, dt)
    ev["next_change"] = None
    nc = next_change(cfg, dt, ev["sleep"])
    if nc:
        ev["next_change"] = nc.strftime("%Y-%m-%d %H:%M")
        ev["next_change_weekday"] = WEEK_NAMES[nc.weekday()]
    if manual in ("sleep", "wake") and (not manual_until or now < manual_until):
        ev = dict(ev, sleep=(manual == "sleep"), source="manual",
                  reason="手动临时%s（%s）" % ("息屏" if manual == "sleep" else "唤醒",
                                           "至 " + time.strftime("%H:%M", time.localtime(manual_until))
                                           if manual_until else "直到手动恢复"))
    if now < grace_until:
        ev = dict(ev, sleep=False, source="wake_grace",
                  reason="设备按键/触摸唤醒豁免（至 %s）" %
                         time.strftime("%H:%M", time.localtime(grace_until)))
    return ev


def preview_days(cfg, days=7, start=None):
    """未来 N 天概览：日期类型 + 计划息屏时长（按 10 分钟粒度估算）。"""
    start = start or _dt.date.today()
    out = []
    for i in range(days):
        day = start + _dt.timedelta(days=i)
        dtype, label = day_info(cfg, day)
        probe = _dt.datetime.combine(day, _dt.time(0, 0))
        asleep = 0
        for k in range(48):         # 30 分钟粒度，48 段 = 24h
            if _auto_decision(cfg, probe + _dt.timedelta(minutes=k * 30))["sleep"]:
                asleep += 1
        out.append({"date": day.isoformat(), "weekday": WEEK_NAMES[day.weekday()],
                    "day_type": dtype, "day_label": label,
                    "sleep_hours": round(asleep / 2.0, 1)})
    return out


# --------------------------------------------------------------------------
# runtime manager
# --------------------------------------------------------------------------
class ScreenManager(threading.Thread):
    """周期性评估计划，状态变化时通过 on_apply(target, on, reason) 下发。

    target: "device" -> 串口 SLEEP 命令; "monitor" -> Windows 显示器电源。
    on_device_report(on) 由设备上报的 SLEEP_STATE 行触发，用于同步实际状态
    并在用户本地按键唤醒后给一段豁免时间（避免立刻又被计划关掉）。
    """

    def __init__(self, path, on_apply, log=None, tick=5.0, cache_path=None):
        super().__init__(daemon=True, name="box3-screen-schedule")
        self.path = path
        self.on_apply = on_apply
        self.log = log or (lambda m: None)
        self.tick = tick
        self.lock = threading.RLock()
        self._sync_lock = threading.Lock()
        self.cfg = load_config(path)
        self.cache_path = cache_path or os.path.join(
            os.path.dirname(os.path.abspath(path)), "holiday_cn_cache.json")
        self.cache = load_cache(self.cache_path)
        self.calendar_info = install_calendar_data(self.cache)
        self.stop_evt = threading.Event()
        self._desired = None
        self._last_push = 0.0
        self.state = {
            "desired": None, "device_actual": None, "monitor_actual": None,
            "reason": "等待首次判定", "day_type": "", "day_label": "",
            "next_change": None, "next_change_weekday": "", "last_change": 0.0,
            "manual": None, "manual_until": 0.0, "grace_until": 0.0,
            "config_path": path,
            "calendar_sync": {
                "last_try": 0.0, "last_ok": 0.0, "message": "尚未同步",
                "cached_years": sorted(self.cache.get("years") or {}),
                "source": self.cfg.get("calendar_url"),
                "auto": self.cfg.get("auto_calendar_update", True),
                "papers": [],
            },
        }

    # ---- holiday calendar auto-update ----
    def sync_calendar(self, years=None, url_template=None, force=False):
        """从配置的数据源抓取指定年份（默认今年 + 明年），落盘并立即生效。"""
        with self._sync_lock:
            with self.lock:
                tpl = url_template or self.cfg.get("calendar_url")
                years = years or [_dt.date.today().year, _dt.date.today().year + 1]
            years = sorted({int(y) for y in years if 2020 <= int(y) <= 2100})
            rep = sync_years(years, self.cache_path, url_template=tpl,
                             cache=self.cache)
            self.cache = load_cache(self.cache_path)
            with self.lock:
                cs = self.state["calendar_sync"]
                cs["last_try"] = time.time()
                cs["cached_years"] = sorted(self.cache.get("years") or {})
                cs["source"] = tpl
                if rep.get("fetched"):
                    cs["last_ok"] = time.time()
                    cs["message"] = "已同步 %s 年" % "、".join(str(y) for y in rep["years"])
                    papers = []
                    for y in rep["years"]:
                        papers += (self.cache["years"].get(str(y)) or {}).get("papers") or []
                    cs["papers"] = papers[:6]
                    self._desired = None        # recompute with the new calendar
                else:
                    cs["message"] = "同步失败：" + (rep["failed"][0]["error"][:120]
                                                if rep["failed"] else "无数据")
            if rep.get("fetched"):
                self.log("节假日日历已更新：%s（缓存 %s）" %
                         (cs["message"], ", ".join(cs["cached_years"])))
            return rep

    def _auto_calendar_check(self):
        with self.lock:
            if not self.cfg.get("auto_calendar_update", True):
                return
            if time.time() - self.state["calendar_sync"]["last_try"] < 86400:
                return
            self.state["calendar_sync"]["last_try"] = time.time()
        threading.Thread(target=self._auto_sync_worker, daemon=True,
                         name="box3-holiday-sync").start()

    def _auto_sync_worker(self):
        try:
            self.sync_calendar()
        except Exception as e:
            self.log("节假日自动同步异常: %s" % e)

    # ---- config / manual ----
    def set_config(self, patch):
        with self.lock:
            merged = dict(self.cfg)
            if isinstance(patch, dict):
                merged.update({k: v for k, v in patch.items() if k in DEFAULT_CONFIG})
            self.cfg = normalize_config(merged)
            save_config(self.path, self.cfg)
            cs = self.state["calendar_sync"]
            cs["source"] = self.cfg.get("calendar_url")
            cs["auto"] = self.cfg.get("auto_calendar_update", True)
            self._desired = None       # force a re-apply on next tick
            return dict(self.cfg)

    def manual(self, action, minutes=60):
        with self.lock:
            if action in ("sleep", "wake"):
                self.state["manual"] = action
                self.state["manual_until"] = time.time() + max(1, int(minutes)) * 60
            else:
                self.state["manual"] = None
                self.state["manual_until"] = 0.0
            self._desired = None
        return self.snapshot()

    def on_device_report(self, on):
        """固件 SLEEP_STATE 0/1 上报。"""
        with self.lock:
            self.state["device_actual"] = bool(on)
            if not on and self._desired:
                grace = self.cfg.get("wake_grace_minutes", 30) * 60
                self.state["grace_until"] = time.time() + grace
                self.log("设备已被按键/触摸唤醒，%d 分钟内不再自动息屏" %
                         self.cfg.get("wake_grace_minutes", 30))
                self._desired = None

    def _targets(self):
        scope = self.cfg.get("scope", "device")
        if scope == "both":
            return ("device", "monitor")
        return (scope,)

    def _push(self, on, ev):
        for target in self._targets():
            try:
                ok = self.on_apply(target, on, ev["reason"])
                if target == "device":
                    self.state["device_actual"] = on if ok else None
                elif target == "monitor":
                    self.state["monitor_actual"] = on if ok else None
            except Exception as e:
                self.log("息屏下发失败(%s): %s" % (target, e))
        self.state["last_change"] = time.time()
        self._last_push = time.time()

    def check(self, force=False):
        with self.lock:
            now = time.time()
            if self.state["manual_until"] and now >= self.state["manual_until"]:
                self.state["manual"] = None
                self.state["manual_until"] = 0.0
            ev = evaluate(self.cfg, manual=self.state["manual"],
                          manual_until=self.state["manual_until"],
                          grace_until=self.state["grace_until"])
            self.state.update({
                "desired": ev["sleep"], "reason": ev["reason"],
                "day_type": ev["day_type"], "day_label": ev["day_label"],
                "next_change": ev["next_change"],
                "next_change_weekday": ev.get("next_change_weekday", ""),
                "weekday": ev["weekday"], "time": ev["time"], "source": ev["source"],
            })
            want = ev["sleep"]
            # 设备断线重连后重新下发一次（最多每 30s 一次）
            retry = (now - self._last_push > 30.0 and
                     self.state["device_actual"] is None and "device" in self._targets())
            if force or self._desired is None or want != self._desired or retry:
                self._desired = want
                self._push(want, ev)

    def run(self):
        self.check(force=True)
        self._auto_calendar_check()
        while not self.stop_evt.wait(self.tick):
            try:
                self.check()
                self._auto_calendar_check()
            except Exception as e:
                self.log("息屏调度异常: %s" % e)

    def stop(self):
        self.stop_evt.set()

    def brief(self):
        """Cheap snapshot for the 500 ms /api/state poll (no date scanning)."""
        with self.lock:
            return {
                "ok": True, "desired": self.state["desired"],
                "reason": self.state["reason"], "manual": self.state["manual"],
                "next_change": self.state["next_change"],
                "device_actual": self.state["device_actual"],
                "monitor_actual": self.state["monitor_actual"],
                "enabled": self.cfg.get("enabled", False),
            }

    def snapshot(self):
        with self.lock:
            ev = evaluate(self.cfg, manual=self.state["manual"],
                          manual_until=self.state["manual_until"],
                          grace_until=self.state["grace_until"])
            return {
                "ok": True,
                "config": dict(self.cfg),
                "config_path": self.path,
                "evaluation": ev,
                "desired": self.state["desired"],
                "device_actual": self.state["device_actual"],
                "monitor_actual": self.state["monitor_actual"],
                "reason": self.state["reason"],
                "last_change": self.state["last_change"],
                "manual": self.state["manual"],
                "manual_until": self.state["manual_until"],
                "grace_until": self.state["grace_until"],
                "scope_label": SCOPES.get(self.cfg.get("scope"), ""),
                "scopes": SCOPES,
                "policies": HOLIDAY_POLICIES,
                "week_names": list(WEEK_NAMES),
                "calendar": holiday_calendar(),
                "calendar_sync": dict(self.state["calendar_sync"]),
                "calendar_urls": list(CALENDAR_URLS),
                "calendar_repo": HOLIDAY_CN_REPO,
                "calendar_cache_path": self.cache_path,
                "preview": preview_days(self.cfg),
            }
