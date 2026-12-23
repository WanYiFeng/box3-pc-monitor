#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
box3_ble.py - BOX3 蓝牙低功耗 (BLE) 配网助手

设备固件 (v1.4.0+) 在 WiFi 未配置/连接失败时仍会持续广播 BLE 外设，服务定义:

  Service  8e9a0001-6b7c-4d8e-9f10-626f78337072
    INFO   8e9a0002-...  read   JSON 状态: {"name","fw","st","ssid","ip","rssi","rsn","sc","ble"}
    CTRL   8e9a0003-...  write  ASCII 命令: "SCAN" | "FORGET"
    SCAN   8e9a0004-...  read   JSON: {"sc":0|1,"l":[["SSID",rssi,secure], ...]} (最多 8 个)
    CRED   8e9a0005-...  write  JSON: {"ssid":"...","pass":"..."} -> 设备保存并开始连接

电脑端只需蓝牙适配器 + `pip install bleak`，无需知道设备 IP / 无需 USB 线。

CLI:
    python pc/box3_ble.py scan                       # 扫描附近的 BOX3 蓝牙配网设备
    python pc/box3_ble.py info [--address ADDR]      # 读取设备 WiFi 状态
    python pc/box3_ble.py aps  [--address ADDR]      # 让设备扫描并列出周边 WiFi
    python pc/box3_ble.py prov --ssid SSID --pass PW # 写入 WiFi 凭据并等待连接结果
    python pc/box3_ble.py forget [--address ADDR]    # 清除设备已保存的 WiFi
"""
import argparse
import asyncio
import json
import sys
import time

BLE_NAME_PREFIX = "BOX3-"
BLE_SVC = "8e9a0001-6b7c-4d8e-9f10-626f78337072"
BLE_CHR_INFO = "8e9a0002-6b7c-4d8e-9f10-626f78337072"
BLE_CHR_CTRL = "8e9a0003-6b7c-4d8e-9f10-626f78337072"
BLE_CHR_SCAN = "8e9a0004-6b7c-4d8e-9f10-626f78337072"
BLE_CHR_CRED = "8e9a0005-6b7c-4d8e-9f10-626f78337072"

# WiFi reason codes the firmware reports in INFO.rsn / WIFI state
_AUTH_FAIL = {2, 14, 15, 202, 204}


class BleError(RuntimeError):
    pass


def wifi_reason_text(rsn):
    """Human readable (Chinese) description of a WiFi disconnect reason code."""
    try:
        r = int(rsn)
    except (TypeError, ValueError):
        return "连接失败"
    if r == 0:
        return ""
    if r == 201 or r == 210 or r == 211 or r == 212:
        return "找不到该网络"
    if r in _AUTH_FAIL:
        return "密码错误"
    if r == 203:
        return "连接被路由器拒绝"
    if r == 205 or r == 200:
        return "连接超时"
    return "连接失败"


def _bleak():
    try:
        from bleak import BleakClient, BleakScanner
    except Exception as e:                     # pragma: no cover
        raise BleError("缺少蓝牙依赖 bleak，请执行: python -m pip install bleak") from e
    return BleakScanner, BleakClient


def _is_box(name, service_uuids=None):
    return (name or "").startswith(BLE_NAME_PREFIX) or BLE_SVC in (service_uuids or [])


def _decode(raw):
    if isinstance(raw, (bytes, bytearray)):
        return bytes(raw).decode("utf-8", "replace")
    return str(raw)


async def scan_boxes(timeout=5.0):
    """Scan for BOX3 BLE provisioning devices. Returns [{address, name, rssi}] sorted by RSSI."""
    BleakScanner, _ = _bleak()
    found = await BleakScanner.discover(timeout=timeout, return_adv=True)
    out = []
    for addr, item in found.items():
        dev, adv = item
        name = getattr(adv, "local_name", None) or getattr(dev, "name", None) or ""
        if _is_box(name, getattr(adv, "service_uuids", None)):
            out.append({
                "address": dev.address,
                "name": name or "BOX3",
                "rssi": int(getattr(adv, "rssi", -127) or -127),
            })
    out.sort(key=lambda x: -x["rssi"])
    return out


async def _find_device(address=None, timeout=6.0):
    BleakScanner, _ = _bleak()
    if address:
        dev = await BleakScanner.find_device_by_address(address, timeout=timeout)
        if dev is None:
            raise BleError("未找到蓝牙设备 %s（请确认设备已上电且在电脑附近）" % address)
        return dev
    dev = await BleakScanner.find_device_by_filter(
        lambda d, adv: _is_box(getattr(adv, "local_name", None) or getattr(d, "name", None),
                               getattr(adv, "service_uuids", None)),
        timeout=timeout)
    if dev is None:
        raise BleError("未找到 BOX3 蓝牙配网设备（设备名以 BOX3- 开头，请确认设备已上电）")
    return dev


async def _read_info(client):
    raw = await client.read_gatt_char(BLE_CHR_INFO)
    try:
        return json.loads(_decode(raw))
    except Exception as e:
        raise BleError("设备返回的状态无法解析: %r" % (_decode(raw)[:80],)) from e


async def read_info(address=None, timeout=8.0, timeout_connect=10.0):
    """Connect and read the JSON status characteristic."""
    _, BleakClient = _bleak()
    dev = await _find_device(address, timeout)
    async with BleakClient(dev, timeout=timeout_connect) as c:
        return await _read_info(c)


async def list_aps(address=None, timeout=12.0, timeout_connect=10.0):
    """Ask the device to scan WiFi and return its AP list: [[ssid, rssi, secure], ...]."""
    _, BleakClient = _bleak()
    dev = await _find_device(address, timeout)
    async with BleakClient(dev, timeout=timeout_connect) as c:
        await c.write_gatt_char(BLE_CHR_CTRL, b"SCAN", response=True)
        deadline = time.time() + timeout
        while time.time() < deadline:
            await asyncio.sleep(0.7)
            data = json.loads(_decode(await c.read_gatt_char(BLE_CHR_SCAN)))
            aps = data.get("l") or []
            if data.get("sc") in (0, False) and aps:
                return aps
        return []


async def forget(address=None, timeout=8.0, timeout_connect=10.0):
    """Erase the WiFi credentials stored on the device."""
    _, BleakClient = _bleak()
    dev = await _find_device(address, timeout)
    async with BleakClient(dev, timeout=timeout_connect) as c:
        await c.write_gatt_char(BLE_CHR_CTRL, b"FORGET", response=True)
        await asyncio.sleep(0.6)
        return await _read_info(c)


async def provision(ssid, password, address=None, timeout=35.0, timeout_connect=10.0, progress=None):
    """Write WiFi credentials over BLE and wait for the device to finish connecting.

    progress(phase, msg) is called from the event loop thread with phases:
      finding / connecting / writing / waiting / done
    Returns the device INFO dict; raises BleError on failure (wrong password, ...)."""
    _, BleakClient = _bleak()

    def emit(phase, msg):
        if progress is not None:
            try:
                progress(phase, msg)
            except Exception:
                pass

    ssid = (ssid or "").strip()
    if not ssid:
        raise BleError("请先选择或填写 WiFi 名称 (SSID)")
    if len(ssid.encode("utf-8")) > 32:
        raise BleError("WiFi 名称过长（最多 32 字节）")
    password = password or ""
    if len(password) > 64:
        raise BleError("WiFi 密码过长（最多 64 个字符）")

    emit("finding", "正在搜索蓝牙配网设备…")
    dev = await _find_device(address, timeout=6.0)
    emit("connecting", "正在通过蓝牙连接 %s…" % (getattr(dev, "name", None) or dev.address))
    async with BleakClient(dev, timeout=timeout_connect) as c:
        info = await _read_info(c)
        if info.get("st") == "connected" and info.get("ssid") == ssid:
            # re-writing credentials forces a reconnect; harmless but report clearly
            pass
        emit("writing", "正在写入 WiFi 凭据 (%s)…" % ssid)
        payload = json.dumps({"ssid": ssid, "pass": password}, ensure_ascii=False, separators=(",", ":"))
        await c.write_gatt_char(BLE_CHR_CRED, payload.encode("utf-8"), response=True)

        state = None
        deadline = time.time() + timeout
        info = {}
        while time.time() < deadline:
            await asyncio.sleep(0.6)
            info = await _read_info(c)
            st = info.get("st")
            if st != state:
                state = st
                if st == "connecting":
                    emit("waiting", "设备正在连接 %s，等待路由器分配地址…" % ssid)
                elif st == "connected":
                    emit("done", "已连接 %s，设备 IP %s" % (info.get("ssid") or ssid, info.get("ip") or "-"))
                    return info
                elif st == "failed":
                    rsn = info.get("rsn") or 0
                    if info.get("ssid") and info.get("ssid") != ssid:
                        msg = "设备当前连接失败: %s（%s）" % (info.get("ssid"), wifi_reason_text(rsn))
                    else:
                        txt = wifi_reason_text(rsn) or "连接失败"
                        msg = "连接 %s 失败: %s" % (ssid, txt)
                    emit("error", msg)
                    raise BleError(msg + (" (rsn=%s)" % rsn if rsn else ""))
            elif st == "failed":
                rsn = info.get("rsn") or 0
                raise BleError("连接 %s 失败: %s (rsn=%s)" % (ssid, wifi_reason_text(rsn) or "连接失败", rsn))
        raise BleError("等待设备连接超时（设备可能仍在重试，请查看设备屏幕或稍后读取状态）")


# --------------------------------------------------------------------------
# sync wrappers (used by the hub backend / CLI)
# --------------------------------------------------------------------------
def _run(coro):
    try:
        return asyncio.run(coro)
    except BleError:
        raise
    except Exception as e:
        raise BleError(str(e) or e.__class__.__name__) from e


def scan_boxes_sync(timeout=5.0):
    return _run(scan_boxes(timeout))


def read_info_sync(address=None, timeout=8.0):
    return _run(read_info(address, timeout))


def list_aps_sync(address=None, timeout=12.0):
    return _run(list_aps(address, timeout))


def forget_sync(address=None, timeout=8.0):
    return _run(forget(address, timeout))


def provision_sync(ssid, password, address=None, timeout=35.0, progress=None):
    return _run(provision(ssid, password, address, timeout, progress=progress))


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------
def _utf8_console():
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError, OSError):
            pass


def main():
    _utf8_console()
    ap = argparse.ArgumentParser(description="BOX3 BLE WiFi provisioning helper")
    ap.add_argument("--address", help="BLE 设备地址（留空自动选择第一个 BOX3-* 设备）")
    sub = ap.add_subparsers(dest="cmd")
    p_scan = sub.add_parser("scan", help="扫描 BOX3 蓝牙配网设备")
    p_scan.add_argument("--timeout", type=float, default=5.0)
    sub.add_parser("info", help="读取设备 WiFi 状态")
    sub.add_parser("aps", help="让设备扫描并列出周边 WiFi")
    p_prov = sub.add_parser("prov", help="写入 WiFi 凭据并等待连接结果")
    p_prov.add_argument("--ssid", required=True)
    p_prov.add_argument("--pass", dest="password", default="")
    p_prov.add_argument("--timeout", type=float, default=35.0)
    sub.add_parser("forget", help="清除设备已保存的 WiFi")
    args = ap.parse_args()

    try:
        if args.cmd == "scan":
            res = scan_boxes_sync(args.timeout)
            if not res:
                print("未发现 BOX3 蓝牙配网设备（设备名以 BOX3- 开头）")
            for d in res:
                print("  %-20s %-12s RSSI %d dBm" % (d["address"], d["name"], d["rssi"]))
        elif args.cmd == "info":
            print(json.dumps(read_info_sync(args.address), ensure_ascii=False))
        elif args.cmd == "aps":
            for ssid, rssi, sec in list_aps_sync(args.address):
                print("  %-24s %4d dBm  %s" % (ssid, rssi, "加密" if sec else "开放"))
        elif args.cmd == "prov":
            def prog(phase, msg):
                print("[%s] %s" % (phase, msg))
            info = provision_sync(args.ssid, args.password, args.address,
                                  timeout=args.timeout, progress=prog)
            print(json.dumps(info, ensure_ascii=False))
        elif args.cmd == "forget":
            print(json.dumps(forget_sync(args.address), ensure_ascii=False))
        else:
            ap.print_help()
    except BleError as e:
        print("失败: %s" % e)
        sys.exit(1)


if __name__ == "__main__":
    main()
