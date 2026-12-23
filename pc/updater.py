# -*- coding: utf-8 -*-
"""GitHub Releases auto-updater for the BOX3 console + device firmware.

Design goals:
- No third-party dependencies (stdlib only), works inside the PyInstaller EXE.
- PC first: check the latest GitHub release, download ``BOX3Console.exe``,
  verify its SHA-256, then replace the running EXE via a small PowerShell
  helper and relaunch with the original arguments.
- Firmware second: the same release may carry ``box3_pc_monitor.bin`` (the app
  image written at 0x10000) and an ``update.json`` manifest that pins the
  firmware version + checksums. The console exposes a one-click flash action
  and only offers it when the release firmware is newer than the device.

Release assets expected (created by .github/workflows/release.yml):
    BOX3Console.exe        single-file console build
    box3_pc_monitor.bin    ESP32-S3 app image (offset 0x10000)
    update.json            manifest (optional but recommended)
"""
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request

# 默认仓库（owner/repo）。可用环境变量 BOX3_UPDATE_REPO、启动参数 --update-repo
# 或在控制台「版本更新 → 更新源设置」里覆盖（也支持直接粘贴仓库链接）。
DEFAULT_REPO = os.environ.get("BOX3_UPDATE_REPO", "WanYiFeng/box3-pc-monitor").strip()
DEFAULT_API_BASE = os.environ.get("BOX3_UPDATE_API", "https://api.github.com").strip() \
    or "https://api.github.com"
USER_AGENT = "BOX3Console-Updater"
EXE_ASSET = "BOX3Console.exe"
FW_ASSET = "box3_pc_monitor.bin"
MANIFEST_ASSET = "update.json"


def ver_key(s):
    """'1.5.0' -> (1, 5, 0); non-numeric suffixes are ignored."""
    out = []
    for part in re.split(r"[^0-9]+", str(s or "")):
        if part.isdigit():
            out.append(int(part))
    return tuple(out) or (0,)


def ver_gt(a, b):
    ka, kb = ver_key(a), ver_key(b)
    n = max(len(ka), len(kb))
    ka = ka + (0,) * (n - len(ka))
    kb = kb + (0,) * (n - len(kb))
    return ka > kb


def normalize_repo(text):
    """Accept 'owner/repo' or a full GitHub URL and return 'owner/repo'."""
    s = str(text or "").strip()
    m = re.search(r"github\.com[/:]([^/\s]+)/([^/\s#?]+)", s)
    if m:
        s = "%s/%s" % (m.group(1), m.group(2))
    s = s.strip("/")
    s = re.sub(r"\.git$", "", s)
    if re.match(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$", s):
        return s
    return ""


def _sha256_file(path, limit=None):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            chunk = f.read(1024 * 256)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def _http_json(url, timeout=20):
    req = urllib.request.Request(url, headers={
        "User-Agent": USER_AGENT,
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    })
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8", "replace"))


def load_config(path):
    cfg = {"repo": DEFAULT_REPO, "api_base": DEFAULT_API_BASE,
           "auto_check": True, "include_prerelease": False}
    try:
        with open(path, "r", encoding="utf-8") as f:
            raw = json.load(f)
        if isinstance(raw, dict):
            if "repo" in raw:
                cfg["repo"] = normalize_repo(raw.get("repo")) or str(raw.get("repo") or "").strip()
            if raw.get("api_base"):
                cfg["api_base"] = str(raw.get("api_base")).strip().rstrip("/")
            if "auto_check" in raw:
                cfg["auto_check"] = bool(raw.get("auto_check"))
            if "include_prerelease" in raw:
                cfg["include_prerelease"] = bool(raw.get("include_prerelease"))
    except (OSError, ValueError):
        pass
    return cfg


def save_config(path, cfg):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)


class Updater:
    def __init__(self, data_dir, version, log=None, get_device_fw=None,
                 get_local_fw=None, frozen=False, cli_args=None,
                 auto_check_delay=8.0, check_every=6 * 3600.0):
        self.data_dir = data_dir
        self.version = str(version or "0.0.0")
        self.log = log or (lambda m, lvl="info": None)
        self.get_device_fw = get_device_fw or (lambda: None)
        self.get_local_fw = get_local_fw or (lambda: None)
        self.frozen = bool(frozen)
        self.cli_args = list(cli_args or [])
        self.check_every = float(check_every)
        self.config_path = os.path.join(data_dir, "update_config.json")
        self.update_dir = os.path.join(data_dir, "update")
        self.fw_dir = os.path.join(data_dir, "firmware")
        self.cfg = load_config(self.config_path)
        self.lock = threading.RLock()
        self._busy_check = False
        self._dl = False
        self._fw_dl = False
        self._stop = threading.Event()
        self._auto_delay = float(auto_check_delay)
        self.st = {
            "status": "idle", "error": "",
            "latest_version": "", "latest_tag": "", "notes": "",
            "html_url": "", "published_at": "", "latest_fw": "",
            "assets": [], "last_check": 0.0, "last_success": 0.0,
            "downloaded": False, "downloaded_path": "", "downloaded_size": 0,
            "download_progress": 0.0, "download_error": "",
            "applying": False, "apply_error": "",
            "fw_downloaded": False, "fw_path": "", "fw_size": 0,
            "fw_progress": 0.0, "fw_error": "",
            "pc_asset": None, "fw_asset": None,
        }

    # ------------------------------------------------------------------ state
    def _save_cfg(self):
        try:
            save_config(self.config_path, self.cfg)
        except OSError as e:
            self.log("保存更新配置失败: %s" % e, "warn")

    def set_config(self, patch):
        if not isinstance(patch, dict):
            return self.snapshot()
        repo_in = patch.get("repo")
        if repo_in is not None:
            raw = str(repo_in).strip()
            repo = normalize_repo(raw)
            if raw and not repo:
                with self.lock:
                    self.st["error"] = "仓库格式应为 owner/repo（或 GitHub 链接）"
                return self.snapshot()
            self.cfg["repo"] = repo
        if patch.get("api_base"):
            self.cfg["api_base"] = str(patch["api_base"]).strip().rstrip("/") or DEFAULT_API_BASE
        for k in ("auto_check", "include_prerelease"):
            if k in patch:
                self.cfg[k] = bool(patch[k])
        self._save_cfg()
        with self.lock:
            self.st["error"] = ""
            self.st["status"] = "idle"
        return self.snapshot()

    def snapshot(self):
        with self.lock:
            st = dict(self.st)
            cfg = dict(self.cfg)
        dev_fw = self.get_device_fw() or ""
        local_fw = self.get_local_fw() or ""
        latest = st.get("latest_version") or ""
        pc_available = bool(latest and ver_gt(latest, self.version)
                            and st.get("pc_asset"))
        fw_target = st.get("latest_fw") or ""
        base_fw = dev_fw or local_fw
        fw_available = bool(fw_target and st.get("fw_asset")
                            and (not base_fw or ver_gt(fw_target, base_fw)))
        # Files may be wiped between runs -> only trust them if still on disk
        dl_ok = bool(st.get("downloaded") and st.get("downloaded_path")
                     and os.path.isfile(st["downloaded_path"]))
        fw_ok = bool(st.get("fw_downloaded") and st.get("fw_path")
                     and os.path.isfile(st["fw_path"]))
        out = {
            "ok": True,
            "config": cfg,
            "configured": bool(cfg.get("repo")),
            "current_version": self.version,
            "frozen": self.frozen,
            "device_fw": dev_fw,
            "local_fw": local_fw,
            "latest_version": latest,
            "latest_tag": st.get("latest_tag") or "",
            "notes": st.get("notes") or "",
            "html_url": st.get("html_url") or "",
            "published_at": st.get("published_at") or "",
            "assets": st.get("assets") or [],
            "status": st.get("status") or "idle",
            "error": st.get("error") or "",
            "last_check": st.get("last_check") or 0.0,
            "last_success": st.get("last_success") or 0.0,
            "pc_available": pc_available,
            "pc_target": latest if pc_available else "",
            "pc_asset": st.get("pc_asset"),
            "exe_downloaded": dl_ok,
            "exe_path": st.get("downloaded_path") if dl_ok else "",
            "exe_size": st.get("downloaded_size") or 0,
            "exe_progress": st.get("download_progress") or 0.0,
            "downloading": self._dl,
            "exe_error": st.get("download_error") or "",
            "applying": bool(st.get("applying")),
            "apply_error": st.get("apply_error") or "",
            "latest_fw": fw_target,
            "fw_asset": st.get("fw_asset"),
            "fw_available": fw_available,
            "fw_downloaded": fw_ok,
            "fw_path": st.get("fw_path") if fw_ok else "",
            "fw_size": st.get("fw_size") or 0,
            "fw_progress": st.get("fw_progress") or 0.0,
            "fw_downloading": self._fw_dl,
            "fw_error": st.get("fw_error") or "",
        }
        return out

    # ------------------------------------------------------------------ check
    def _release_url(self, include_pre):
        base = (self.cfg.get("api_base") or DEFAULT_API_BASE).rstrip("/")
        repo = self.cfg.get("repo") or ""
        if include_pre:
            return "%s/repos/%s/releases?per_page=5" % (base, repo), True
        return "%s/repos/%s/releases/latest" % (base, repo), False

    def _fetch_release(self):
        include_pre = bool(self.cfg.get("include_prerelease"))
        url, is_list = self._release_url(include_pre)
        wait = 0.5
        for attempt in range(3):
            try:
                data = _http_json(url, timeout=20)
                if is_list:
                    rels = [r for r in (data or []) if not r.get("draft")]
                    rel = rels[0] if rels else None
                else:
                    rel = data
                if not rel:
                    raise RuntimeError("没有可用的 Release")
                return rel
            except urllib.error.HTTPError as e:
                if e.code == 404:
                    raise RuntimeError("仓库不存在或还没有发布 Release")
                if e.code in (403, 429):
                    raise RuntimeError("GitHub API 限流（403/429），请稍后再试")
                if e.code >= 500 and attempt < 2:
                    time.sleep(wait)
                    wait *= 2
                    continue
                raise RuntimeError("GitHub API 返回 HTTP %d" % e.code)
            except urllib.error.URLError as e:
                if attempt < 2:
                    time.sleep(wait)
                    wait *= 2
                    continue
                raise RuntimeError("网络不可用: %s" % getattr(e, "reason", e))
            except Exception as e:
                if attempt < 2:
                    time.sleep(wait)
                    wait *= 2
                    continue
                raise RuntimeError(str(e) or "检查更新失败")

    def check(self):
        """Fetch the latest release and update the internal status (blocking)."""
        with self.lock:
            repo = self.cfg.get("repo") or ""
            if not repo:
                self.st["status"] = "error"
                self.st["error"] = "尚未配置 GitHub 仓库（owner/repo）"
                return self.snapshot()
            if self._busy_check:
                return self.snapshot()
            self._busy_check = True
            self.st["status"] = "checking"
            self.st["error"] = ""
            self.st["last_check"] = time.time()
        try:
            rel = self._fetch_release()
            assets = {}
            names = []
            for a in rel.get("assets") or []:
                nm = a.get("name") or ""
                assets[nm] = a
                names.append(nm)

            tag = str(rel.get("tag_name") or "").strip()
            version = re.sub(r"^[vV]", "", tag) or str(rel.get("name") or "").strip()
            notes = str(rel.get("body") or "").strip()
            latest_fw = ""
            exe_meta = None
            fw_meta = None

            man = None
            if MANIFEST_ASSET in assets:
                try:
                    man = _http_json(assets[MANIFEST_ASSET].get("browser_download_url"), timeout=15)
                except Exception as e:
                    self.log("update.json 解析失败，改用 Release 资产: %s" % e, "warn")
            if isinstance(man, dict):
                if man.get("version"):
                    version = str(man["version"]).strip()
                if man.get("firmware"):
                    latest_fw = str(man["firmware"]).strip()
                if man.get("notes"):
                    notes = str(man["notes"]).strip()
                m_assets = man.get("assets") or {}
                for key, nm in (("exe", EXE_ASSET), ("firmware", FW_ASSET)):
                    ms = m_assets.get(key) or {}
                    a = assets.get(ms.get("name") or nm)
                    if not a:
                        continue
                    meta = {
                        "name": a.get("name"),
                        "size": int(ms.get("size") or a.get("size") or 0),
                        "url": a.get("browser_download_url"),
                        "sha256": str(ms.get("sha256") or "").lower()
                        or str(a.get("digest") or "").replace("sha256:", "").lower(),
                    }
                    if key == "exe":
                        exe_meta = meta
                    else:
                        fw_meta = meta
            if exe_meta is None and EXE_ASSET in assets:
                a = assets[EXE_ASSET]
                exe_meta = {
                    "name": a.get("name"), "size": int(a.get("size") or 0),
                    "url": a.get("browser_download_url"),
                    "sha256": str(a.get("digest") or "").replace("sha256:", "").lower(),
                }
            if fw_meta is None and FW_ASSET in assets:
                a = assets[FW_ASSET]
                fw_meta = {
                    "name": a.get("name"), "size": int(a.get("size") or 0),
                    "url": a.get("browser_download_url"),
                    "sha256": str(a.get("digest") or "").replace("sha256:", "").lower(),
                }
                if not latest_fw:
                    m = re.search(r"固件[^0-9]{0,8}(\d+\.\d+\.\d+)", notes)
                    if m:
                        latest_fw = m.group(1)

            with self.lock:
                self.st.update({
                    "latest_version": version,
                    "latest_tag": tag or ("v" + version if version else ""),
                    "notes": notes,
                    "html_url": str(rel.get("html_url") or ""),
                    "published_at": str(rel.get("published_at") or ""),
                    "latest_fw": latest_fw,
                    "pc_asset": exe_meta,
                    "fw_asset": fw_meta,
                    "assets": names,
                    "last_success": time.time(),
                    "status": "done",
                    "error": "",
                })
                # Previous downloads belong to an older release; drop stale files.
                if self.st.get("downloaded_path") and not os.path.isfile(self.st["downloaded_path"]):
                    self.st["downloaded"] = False
            snap = self.snapshot()
            if snap["pc_available"]:
                self.log("发现新版本 v%s（当前 v%s），可更新控制台" %
                         (snap["latest_version"], self.version), "ok")
            elif snap["fw_available"]:
                self.log("发现新固件 v%s（当前 v%s）" %
                         (snap["latest_fw"], snap["device_fw"] or snap["local_fw"] or "未知"), "ok")
            return snap
        except Exception as e:
            with self.lock:
                self.st["status"] = "error"
                self.st["error"] = str(e)
            self.log("检查更新失败: %s" % e, "warn")
            return self.snapshot()
        finally:
            with self.lock:
                self._busy_check = False

    def check_async(self):
        threading.Thread(target=self.check, name="box3-update-check", daemon=True).start()

    # --------------------------------------------------------------- download
    def _download(self, url, dest, size, sha256, on_progress):
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        part = dest + ".part"
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        h = hashlib.sha256()
        got = 0
        with urllib.request.urlopen(req, timeout=45) as r, open(part, "wb") as f:
            total = int(r.headers.get("Content-Length") or size or 0)
            while True:
                chunk = r.read(64 * 1024)
                if not chunk:
                    break
                f.write(chunk)
                h.update(chunk)
                got += len(chunk)
                if total:
                    on_progress(min(0.999, got / float(total)))
        want = (sha256 or "").lower().strip()
        if want and h.hexdigest().lower() != want:
            try:
                os.remove(part)
            except OSError:
                pass
            raise RuntimeError("SHA-256 校验失败，已丢弃下载文件")
        if size and got != int(size) and not want:
            try:
                os.remove(part)
            except OSError:
                pass
            raise RuntimeError("文件大小不符（%d != %d）" % (got, int(size)))
        os.replace(part, dest)
        on_progress(1.0)
        return got

    def download_exe(self):
        snap = self.snapshot()
        asset = snap.get("pc_asset") or {}
        with self.lock:
            if self._dl:
                return snap
            if not snap.get("pc_available") or not asset.get("url"):
                self.st["download_error"] = "当前没有可下载的控制台更新"
                return self.snapshot()
            self._dl = True
            self.st["download_error"] = ""
            self.st["download_progress"] = 0.0
        threading.Thread(target=self._dl_exe_worker, args=(asset,), name="box3-update-dl",
                         daemon=True).start()
        return self.snapshot()

    def _dl_exe_worker(self, asset):
        dest = os.path.join(self.update_dir, EXE_ASSET + ".new")
        try:
            self.log("开始下载控制台 v%s（%.1f MB）…" %
                     (self.snapshot().get("latest_version"), (asset.get("size") or 0) / 1048576.0))
            got = self._download(asset["url"], dest, asset.get("size"),
                                 asset.get("sha256"),
                                 lambda p: self._set_prog("download_progress", p))
            with self.lock:
                self.st.update({
                    "downloaded": True, "downloaded_path": dest, "downloaded_size": got,
                    "download_progress": 1.0, "download_error": "",
                })
            self.log("控制台更新包下载完成并校验通过（%.1f MB）" % (got / 1048576.0), "ok")
        except Exception as e:
            with self.lock:
                self.st["download_error"] = str(e)
            self.log("下载控制台更新失败: %s" % e, "error")
        finally:
            with self.lock:
                self._dl = False

    def _set_prog(self, key, val):
        with self.lock:
            self.st[key] = round(float(val), 4)

    def download_firmware(self, blocking=False):
        snap = self.snapshot()
        asset = snap.get("fw_asset") or {}
        if not asset.get("url"):
            return snap
        with self.lock:
            if self._fw_dl:
                return snap
            self._fw_dl = True
            self.st["fw_error"] = ""
            self.st["fw_progress"] = 0.0
        ver = snap.get("latest_fw") or "latest"
        dest = os.path.join(self.fw_dir, "box3_pc_monitor_%s.bin" % re.sub(r"[^0-9A-Za-z._-]", "_", ver))

        def work():
            try:
                self.log("开始下载设备固件 v%s…" % ver)
                got = self._download(asset["url"], dest, asset.get("size"),
                                     asset.get("sha256"),
                                     lambda p: self._set_prog("fw_progress", p))
                with self.lock:
                    self.st.update({
                        "fw_downloaded": True, "fw_path": dest, "fw_size": got,
                        "fw_progress": 1.0, "fw_error": "",
                    })
                self.log("固件 v%s 下载完成并校验通过（%d KB）" % (ver, max(1, got // 1024)), "ok")
            except Exception as e:
                with self.lock:
                    self.st["fw_error"] = str(e)
                self.log("下载固件失败: %s" % e, "error")
            finally:
                with self.lock:
                    self._fw_dl = False

        if blocking:
            work()
            return self.snapshot()
        threading.Thread(target=work, name="box3-fw-dl", daemon=True).start()
        return self.snapshot()

    # ------------------------------------------------------------------ apply
    def _clean_env(self):
        """环境变量里去掉当前 PyInstaller 的 _MEI 临时目录。

        PyInstaller one-file 会把当前进程的 ``_MEIPASS`` 插到 PATH 前面；
        从本进程启动的 PowerShell 及其 Start-Process 会继承这条 PATH，
        新版 EXE 启动时 LoadLibrary("python310.dll") 会先命中已删除的旧
        _MEI 路径而报「找不到指定的模块」。清理后新实例才能正常解压启动。
        """
        env = os.environ.copy()
        # 清掉 PyInstaller 注入的临时解压目录（PATH 里通常是 _MEIxxx\pywin32_system32，
        # 以及可能存在的 _MEIPASS2 / _PYI_* 变量），否则新实例会加载到已删除的旧目录。
        for key in list(env.keys()):
            uk = key.upper()
            if "MEIPASS" in uk or uk.startswith("_PYI_"):
                env.pop(key, None)
            elif uk in ("PATH", "LD_LIBRARY_PATH", "DYLD_LIBRARY_PATH"):
                parts = [p for p in (env.get(key) or "").split(os.pathsep) if p]
                kept = [p for p in parts if "_MEI" not in p.upper()]
                env[key] = os.pathsep.join(kept)
        return env

    def apply_exe(self, on_exit=None):
        snap = self.snapshot()
        if snap.get("applying"):
            return {"ok": False, "error": "正在应用更新"}
        if not self.frozen:
            return {"ok": False, "error": "源码方式运行不支持自动替换 EXE，请拉取新代码"}
        if sys.platform != "win32":
            return {"ok": False, "error": "自动替换 EXE 目前仅支持 Windows"}
        if not snap.get("exe_downloaded"):
            return {"ok": False, "error": "请先下载更新包"}
        target = os.path.abspath(sys.executable)
        new_exe = os.path.abspath(snap["exe_path"])
        if os.path.normcase(target) == os.path.normcase(new_exe):
            return {"ok": False, "error": "更新包与当前程序是同一文件"}
        work_dir = os.path.dirname(target)
        os.makedirs(self.update_dir, exist_ok=True)
        script = os.path.join(self.update_dir, "apply_update.ps1")
        arg_line = " ".join('"%s"' % a.replace('"', '\\"') for a in self.cli_args)
        ps = (
            "param([int]$OldPid, [string]$NewExe, [string]$Target, [string]$WorkDir, [string]$Arguments)\r\n"
            "$ErrorActionPreference = 'SilentlyContinue'\r\n"
            "$log = Join-Path (Split-Path -Parent $PSCommandPath) 'apply.log'\r\n"
            "function Note([string]$m) { Add-Content -LiteralPath $log -Value (\"{0} {1}\" -f (Get-Date -Format 'HH:mm:ss'), $m) -Encoding UTF8 }\r\n"
            "Note \"start oldpid=$OldPid\"\r\n"
            # PS 5.1 的 Wait-Process 没有 -Timeout，自己轮询等待旧进程退出
            "for ($i = 0; $i -lt 100; $i++) {\r\n"
            "  if (-not (Get-Process -Id $OldPid -ErrorAction SilentlyContinue)) { break }\r\n"
            "  Start-Sleep -Milliseconds 500\r\n"
            "}\r\n"
            "Note \"old exited; moving $NewExe -> $Target\"\r\n"
            "$moved = $false\r\n"
            "for ($i = 0; $i -lt 80; $i++) {\r\n"
            "  try {\r\n"
            "    Move-Item -LiteralPath $NewExe -Destination $Target -Force -ErrorAction Stop\r\n"
            "    $moved = $true\r\n"
            "    break\r\n"
            "  } catch { Start-Sleep -Milliseconds 500 }\r\n"
            "}\r\n"
            "if (-not $moved) { Note 'move failed'; exit 1 }\r\n"
            "Note 'moved ok'\r\n"
            "Start-Sleep -Milliseconds 700\r\n"
            # 刚替换的 EXE 可能被杀软临时拦截（首次解压缺 python DLL 并弹 Error 框），
            # 因此最多重试 3 次：进程早退或出现 Error 对话框都杀掉重来。
            "$ok = $false\r\n"
            "for ($k = 0; $k -lt 3; $k++) {\r\n"
            "  try {\r\n"
            "    if ($Arguments) {\r\n"
            "      $p = Start-Process -FilePath $Target -ArgumentList $Arguments -WorkingDirectory $WorkDir -PassThru -ErrorAction Stop\r\n"
            "    } else {\r\n"
            "      $p = Start-Process -FilePath $Target -WorkingDirectory $WorkDir -PassThru -ErrorAction Stop\r\n"
            "    }\r\n"
            "    Start-Sleep -Milliseconds 2200\r\n"
            "    $p.Refresh()\r\n"
            "    if (-not $p.HasExited -and $p.MainWindowTitle -ne 'Error') {\r\n"
            "      $ok = $true\r\n"
            "      Note (\"launched pid=\" + $p.Id + \" try=\" + $k)\r\n"
            "      break\r\n"
            "    }\r\n"
            "    Note (\"attempt \" + $k + \" bad (exited=\" + $p.HasExited + \" title=\" + $p.MainWindowTitle + \"), retrying\")\r\n"
            "    if (-not $p.HasExited) { Stop-Process -Id $p.Id -Force -ErrorAction SilentlyContinue }\r\n"
            "  } catch {\r\n"
            "    Note (\"launch error: \" + $_.Exception.Message)\r\n"
            "  }\r\n"
            "  Start-Sleep -Milliseconds 1500\r\n"
            "}\r\n"
            "if (-not $ok) { exit 2 }\r\n"
            "Remove-Item -LiteralPath $PSCommandPath -Force -ErrorAction SilentlyContinue\r\n"
        )
        try:
            with open(script, "w", encoding="utf-8-sig", newline="") as f:
                f.write(ps)
            flags = 0
            if os.name == "nt":
                # 仅 CREATE_NO_WINDOW：DETACHED_PROCESS 与它同时使用会让部分
                # Windows 版本上的 PowerShell 直接退出不执行脚本。
                flags = (getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
                         | getattr(subprocess, "CREATE_NO_WINDOW", 0))
            subprocess.Popen(
                ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass",
                 "-WindowStyle", "Hidden", "-File", script,
                 "-OldPid", str(os.getpid()), "-NewExe", new_exe,
                 "-Target", target, "-WorkDir", work_dir, "-Arguments", arg_line],
                close_fds=True, creationflags=flags, env=self._clean_env(),
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except Exception as e:
            with self.lock:
                self.st["apply_error"] = str(e)
            return {"ok": False, "error": "启动更新脚本失败: %s" % e}
        with self.lock:
            self.st["applying"] = True
            self.st["apply_error"] = ""
        self.log("正在关闭控制台以应用 v%s 更新，完成后会自动重启…" %
                 snap.get("latest_version"), "ok")
        if on_exit is not None:
            threading.Timer(0.9, on_exit).start()
        return {"ok": True, "restarting": True,
                "target": target, "latest_version": snap.get("latest_version")}

    # ------------------------------------------------------------- background
    def start(self):
        def loop():
            if self._stop.wait(max(1.0, self._auto_delay)):
                return
            last = 0.0
            while not self._stop.is_set():
                if self.cfg.get("auto_check") and self.cfg.get("repo"):
                    now = time.time()
                    if now - last >= self.check_every:
                        last = now
                        try:
                            self.check()
                        except Exception:
                            pass
                if self._stop.wait(30.0):
                    break
        threading.Thread(target=loop, name="box3-update-loop", daemon=True).start()

    def stop(self):
        self._stop.set()
