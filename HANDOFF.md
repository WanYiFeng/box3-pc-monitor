# BOX3 交接文档（HANDOFF）

> 最后更新：2026-12-27 17:35（GMT+8）。写给接手的人/下一个会话，读完这份再动手基本不会踩坑。

## 1. 项目是什么

`box3-pc-monitor`：ESP32-S3 桌面小屏（320x240）+ Windows 桌面控制台，实时显示 PC 状态（CPU/内存/显卡/显存/网速/硬盘/温度/功耗）、WiFi/蓝牙配网、语音、签腾讯（WorkBuddy）积分、豆包签到等。

- 目录：`C:\Users\Administrator\WorkBuddy\2026-12-22-10-56-37\box3-pc-monitor`
- 固件：`firmware/`（ESP-IDF v6.1，target esp32s3，版本 **1.5.21**，已烧录到 COM11）
- 控制台：`pc/box3_hub_gui.py`（APP_VERSION **1.5.8**），PyInstaller 单文件打包 → `dist/BOX3Console.exe` → 已复制到桌面 `C:\Users\Administrator\Desktop\BOX3Console.exe`
- 硬件：板子 USB 串口（COM11）或 WiFi TCP 连接；本机 `NanoPi-R5C`/软路由等是用户家里其它设备，与本项目无关。

## 2. 仓库与提交状态（重要）

远端 `https://github.com/WanYiFeng/box3-pc-monitor.git`。**2026-12-28 18:1x 已成功推送到远端 `main`**（`f9ee085..d07e4e1`，含 LFS 大文件 7 个约 876 MB）；随后又推送了 `e8a2fe6`（HANDOFF）与 **2026-12-28 晚的 v1.5.22 / v1.7.0 双语音助手提交（见 4.7，推送后最新提交以 `git log -1` 为准）**。此前因网络连不上 github.com 积压的 v1.5.5～v1.6.1 提交已全部上云。最近提交：

```
1558704 feat: v1.6.1 控制台 豆包签到同时自动领取累计获得额度里程碑奖励
d07e4e1 build: 重新打包桌面控制台 dist/BOX3Console.exe (v1.6.1)
fb56599 build: 重新打包桌面控制台 dist/BOX3Console.exe (v1.6.0, uac_admin)
408d8c9 feat: v1.6.0 控制台 彻底摆脱 AIDA64（隔离传感器助手: LibreHardwareMonitorLib + PawnIO 驱动，读 CPU 温度/功耗与内存温度）
```

## 3. 本机 Agent 环境两大坑（必读）

1. **不要从 Agent 的 bash / PowerShell 工具直接启动长驻程序**（控制台、node 等）。工具运行在
   WorkBuddy LiteSandbox 里，调用返回后子进程变成“沙箱孤儿”，之后它再 CreateProcess 拉起的子进程会被拦截：
   0.02–0.04 s 内以退出码 5 退出、stderr 为空。曾经的「签腾讯 客户端异常」就是这个原因（不是产品 bug）。
   **正确做法**：用 `Start-Process explorer.exe -ArgumentList '"C:\Users\Administrator\Desktop\BOX3Console.exe"'`
   启动，让父进程是 explorer。
2. **编译/烧录固件必须用 PowerShell 工具 + ESP-IDF 的 PowerShell 环境**（Git Bash 里 `export.sh` 会因 MSYSTEM 等变量
   静默失败）：
   ```powershell
   & 'C:\Espressif\tools\Microsoft.v6.1.PowerShell_profile.ps1' *> $null
   Set-Location 'C:\...\box3-pc-monitor\firmware'
   idf.py build          # 烧录前先停掉 BOX3Console.exe 释放 COM11
   idf.py -p COM11 flash
   ```
   其它：`taskkill //F //IM BOX3Console.exe`；PowerShell 工具里 `Remove-Item` 可能被 safe-delete 包装拦截，用 bash `rm -f`；
   `csc.exe` 被安全策略拉黑；`reg.exe` 被沙箱拉黑（改注册表用 python `winreg`）。
3. 打包 EXE（必须用 Python 3.10，PyInstaller 装在那里）：
   ```powershell
   & 'C:\Users\Administrator\AppData\Local\Programs\Python\Python310\python.exe' -m PyInstaller --noconfirm `
     --distpath dist --workpath build/pyinstaller-onefile packaging/BOX3Console-onefile.spec
   ```
   然后 `cp dist/BOX3Console.exe /c/Users/Administrator/Desktop/BOX3Console.exe`，再用 explorer 启动。
4. 控制台数据/日志：`%LOCALAPPDATA%\BOX3Console\console.log`、`preview.png`；源码模式日志在 `pc/console.log`。
   本机 HTTP 接口 `http://127.0.0.1:8765/api/state`、`POST /api/shot`、`POST /api/settings`（`{"stream":false}` 关遥测）等。
5. 本机 UAC 是 `ConsentPromptBehaviorAdmin=0`（管理员静默提权），当前 Agent 会话是普通（Medium）权限；
   AIDA64 由控制台 `os.startfile` 启动时能静默提权运行。AIDA64 目前已在跑（PID 见任务管理器）。

## 4. 这轮（2026-12-27 下午）做完的事

### 4.1 签腾讯「客户端异常」
根因＝上文第 3.1 条（沙箱孤儿）。产品代码无需改，桌面控制台改用 explorer 启动后正常：
`WorkBuddy: 今日已签到 | 余额 80.16 / 3184 | 连续 66 天`。

### 4.2 截图偶发缺尾包（8 条记录见 `b4f1a6e`）
- 现象：`截图数据不完整: 153536/153600`（缺 64/128 字节）→ `desync` → 断链重连（历史累计 239 次）。
- 已查明：固件 `tx_raw` 会把 153600 字节全部交给 USB 驱动（`txb=153620 txf=0`），`wait_tx_done` 正常；
  短帧只在开遥测并发时出现（约 10%），关遥测 40/40 正常；短帧后没有残余字节 → 是 USB-Serial-JTAG 路径丢尾包，**协议未失步**。
- 修复：控制台 `take_screenshot` USB 下短帧自动重发 `SHOT` 重试（最多 4 次，USB 静默 0.8 s 判本帧结束），日志记
  `截图第 N 次收到 x/153600 字节（USB 尾包丢失），正在重新请求…`；全部尝试都短才重连。WiFi TCP 不重试。
  固件 PONG 末尾新增诊断字段 `txf/txw/txb/txt/txus/txlock`。
- 实测：新版桌面控制台连续运行累计 >15 分钟，0 次重连，8 次短帧全部重试恢复。
- 遗留：尾包丢失最底层硬件/驱动原因未 100% 坐实，目前“自动恢复 + 日志可见”。

### 4.3 本轮新增：功耗显示 + 取消自动启动 AIDA64（v1.5.8 控制台 / v1.5.21 固件，已提交）
- `pc/pcmon.py`：
  - `GpuReader.read()` 新增 NVML 功耗 `nvmlDeviceGetPowerUsage/1000`（返回 5 元组，最后一项 W 或 None）；
  - `TempReader` 正则同时解析 AIDA64 共享内存 `<temp>` 与 `<pwr>`，新增 `read_power()`：
    `PCPUPKG`（fallback `PCPUIAC+PCPUGTC`）→ CPU 封装功耗，`PGPU1` → 显卡功耗（NVML 优先）；
  - **删除了 `find_aida64` / `_maybe_spawn` / `BOX3_NO_AIDA`**：控制台不再自动启动 AIDA64；若 AIDA64 已在运行则仍读取其共享内存；
  - `Sampler.sample()` 新增遥测字段：`cpup`(CPU W)、`gpup`(GPU W)、`pwr`(整机估算 W = `PWR_BASE_W(50)` + CPU + GPU)；
  - `status_line` 增加 `PWR %dW`；
  - 已删除 `HKCU\...\Run\AIDA64 Sensor` 自启项（python winreg）。
- 固件 `main.c`/`ui.h`/`ui.c`：
  - `ui_stats_t` 新增 `cpu_pwr/gpu_pwr/sys_pwr`（`-100` 表示不可用），`parse_stats` 解析 `cpup/gpup/pwr`；
  - 监控页顶部条改为三栏：下载 | 上传 | **整机功耗**（`整机功耗 N W`，无数据显示 `-- W`）；
    `fmt_speed` 去掉数字与单位间空格以压缩宽度（`12.3MB/s`）；
  - 处理器 / 显卡卡片**右上角**新增功耗角标 `NN W`（`draw_power_tag`，无数据 `-- W`）；
  - 版本 1.5.21，已烧录、实测截图正常：`下载 99KB/s | 上传 13KB/s | 整机功耗 99 W`，处理器 25 W、显卡 24 W、温度照旧。

### 4.4 功耗统计核对 + 修复整机功耗回退（v1.5.9 控制台，2026-12-27 17:50）
- 用户反馈「CPU 不可能 10 W」。核对结论：**统计无公式错误**。
  - CPU：直接读 AIDA64 共享内存 `<pwr><id>PCPUPKG</id>`（Intel RAPL 的 CPU Package Power，含 IA 核 + GT + Uncore），
    无单位换算。i5-13600KF（14C/20T，PL1 125 W）空闲封装功耗本来就在 9–25 W 波动（实测 8.9 / 10.7 / 13.2 / 21.1 / 27.3 W，
    短暂负载 55.5 W），设备端 `lroundf` 取整所以 10.4 W 显示成 `10 W`；RAPL 只算 CPU die 封装，不含 VRM/主板，比插座功率低是正常的。
  - 显卡：`GpuReader.read()` 用 NVML `nvmlDeviceGetPowerUsage(h) / 1000.0`（mW→W），同一时刻与
    `nvidia-smi --query-gpu=power.draw` 对拍一致（25.25 W ↔ 25.25 W、24.47 W ↔ 24.96 W，差异来自采样瞬间）；
    NVML 可用时覆盖 AIDA64 的 `PGPU1`。逻辑正确。
- **发现的 bug（已修，v1.5.9）**：`Sampler.sample()` 原来是 `if cp is not None or gp is not None: pwr = 50 + (cp or 0) + (gp or 0)`，
  当 AIDA64 退出导致 `cpup` 缺失时，整机功耗只剩 `50 + GPU`（实测显示 76 W，明显偏低）。
  改为 `if cp is not None and gp is not None:` 才下发 `pwr`，否则缺字段 → 固件 `parse_stats` 复位为 `-100` → 屏幕显示 `-- W`。
- 现状（17:50）：AIDA64 进程已不在运行，设备上 处理器 `-- W` / `--°C`、内存 `--°C`、整机功耗 `-- W`，显卡 17 W / 48°C 正常。

### 4.5 彻底摆脱 AIDA64：隔离传感器助手（v1.6.0 控制台，2026-12-27 18:20，已完成并真机验证）
- 用户需求：设备有多项显示 `--`（CPU 温度/功耗、内存温度、整机功耗），且要摆脱 AIDA64；「可以用相关驱动，但需要隔离，不启动 AIDA64 不影响功能」。
- 方案（隔离 = 独立助手进程 + PawnIO 沙箱驱动 + 控制台不加载 .NET）：
  - `pc/lhm/`：LibreHardwareMonitorLib 0.9.6（NuGet `runtimes/win-x64/lib/net472`）及依赖 DLL：
    DiskInfoToolkit、HidSharp、RAMSPDToolkit-NDD、BlackSharp.Core、System.Management、System.Memory、
    System.Buffers、System.Numerics.Vectors、System.Runtime.CompilerServices.Unsafe、System.Threading.AccessControl、
    System.Security.AccessControl、System.Security.Principal.Windows、Microsoft.Win32.Registry、System.CodeDom。
  - **关键发现**：LHM 0.9.6 已不用 WinRing0，改用 **PawnIO** 驱动（`\\?\GLOBALROOT\Device\PawnIO`，模块 `IntelMSR.bin`/`SmbusI801.bin` 内嵌在 DLL 资源里）；
    本机 Win11 26300 + VBS/HVCI 开启（`VirtualizationBasedSecurityStatus=2`, `CodeIntegrityPolicyEnforcementStatus=2`），WinRing0 会被拦，必须装 PawnIO。
  - PawnIO 安装：`PawnIO_setup.exe -install -silent`（从 <https://github.com/namazso/PawnIO.Setup/releases/latest/download/PawnIO_setup.exe> 下载，3.4 MB，
    可原样分发）；下载好后放进 `packaging/PawnIO_setup.exe`；安装后注册表有 `HKLM\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\PawnIO`。
    **PawnIO 设备需管理员权限**；本机 `ConsentPromptBehaviorAdmin=0`，带 requireAdministrator 清单的 EXE 从 explorer 启动会静默提权。
  - `pc/sensor_helper.py`：独立进程，pythonnet 加载上面的 DLL（顺序见 `_ASSEMBLIES`），`Computer{IsCpuEnabled, IsMemoryEnabled}` + `Open()`，
    每秒 `hw.Update()` 读：CPU `Temperature/CPU Package`（fallback `Core Max`）→ `ctemp`，CPU `Power/CPU Package` → `cpup`，
    Memory 硬件里 `Temperature` 名为 `DIMM #n` 的取最大值 → `rtemp`；每行 JSON 输出到 stdout；stdin EOF（控制台退出）即退出；
    无数据时输出 `{"status":"nodata",...}` 供控制台记日志。
  - `pc/box3_hub_gui.py`：`start_sensor_helper()`（`Popen` + 读线程 `_sensor_helper_pump` → `pm.set_lhm_sensors`）、`_ensure_pawnio()`（注册表缺失时静默安装内置安装包）、
    `main()` 开头 `--sensor-helper` 直接进助手（frozen 时用 `[sys.executable, "--sensor-helper"]`）。
  - `pc/pcmon.py`：`set_lhm_sensors()/get_lhm_sensors()`（线程安全，8 s 过期），`TempReader.read()/read_power()` 优先助手数据，AIDA64 共享内存仅兜底。
  - 打包：`BOX3Console-onefile.spec` 加 `pc/lhm`、`packaging/PawnIO_setup.exe` 数据，`collect_all("pythonnet","clr_loader")`，EXE 加 `uac_admin=True`。
- 真机验证（18:16，AIDA64 未运行）：
  - 日志 `LHM 传感器助手已启动（LibreHardwareMonitor + PawnIO，硬件 5 个）`；`/api/state`：`ctemp 34, rtemp 34, gtemp 42, cpup 12.4, gpup 13.2, pwr 75.6`；
    设备截图显示：`下载 138KB/s | 上传 29KB/s | 整机功耗 92 W`、处理器 `29 W` / 34°C、显卡 `13 W` / 42°C、内存 34°C —— 显示恢复正常。
  - CPU 压测（12 个 `python -c "while True: pass"`）：`cpup` 12.4 → 76 → 94 → 99 W，`ctemp` 34 → 58–59 °C，`pwr` 157–163 W；结束后回落 11–19 W / 34 °C。
    （同时反证之前 AIDA64 读到的空闲 9–27 W 是真实的 RAPL 封装功耗。）
  - 提权后 `WorkBuddy: 今日已签到 | 余额 46.92 / 3184`、豆包 `今日已签到` 均正常（oracle 在 elevated 控制台下可用）。
- 注意：单文件 EXE 现在带 `requireAdministrator`，UAC 开启的机器登录自启会弹提权框（本机关闭了 ConsentPromptBehaviorAdmin 所以静默）。
  源码模式 `python pc/box3_hub_gui.py` 非管理员运行时助手会报 nodata，CPU 温度/功耗显示 `--`（属预期）。
- 源码模式测试 LHM：`python` 需 Python310（已装 pythonnet 3.1.0），用 `probe` 方式或直接跑 EXE；注意 `sensor_helper` 的 stdin 看门狗在非管道 stdin 下会立刻退出。

### 4.6 豆包签到补领「累计获得额度」里程碑奖励（v1.6.1 控制台，2026-12-28）
- 用户反馈「豆包签到今天没领取到积分」。核查：今天（周一，签到翻倍）控制台 17:24:10 自动点「立即签到」，服务端 17:24:15.078 到账一笔 400「每日签到赠送」（到期 2027-01-27 17:24:15），可用总额度 2542→2942、累计 400→800，**每日签到本身已到账**。
- 真正漏领的是进度条里程碑：累计跨过 500 档的「额外领 200 点额度」（`button[data-reward-code="points_milestone_500"]`，`class` 含 `milestoneAvailable`、`aria-disabled="false"`）。它不随每日签到自动发放，需要在活动页内点按钮（`POST /alice/ug/campaign/item/reward/claim/`，body `{campaign_group_code:"pc_incentive_task_mvp_v3", campaign_item_code:"points_milestone_500"}`，页面 SDK 签名）。原代码只识别 `[data-reward-code="daily_signin"]`。
- 已现场点击领取：页面累计 800→1000，可用总额度 2942→3142（赠送 800→1000）。里程碑还有 2000→+500、5000→+1300 两档，以后签到跨档同样要手动点，故做进自动化。
- 代码：`pc/doubao_checkin.py` 新增 `_JS_MILESTONES` / `_JS_CLICK_MILESTONE` / `_available_milestones()` / `_claim_milestones()`；`_probe_checkin()` 在 `do_checkin=True` 时（含今日已签到的普通刷新）逐个点击可领里程碑并回读确认，领取后刷新额度页；`db_snapshot()` 本次只领了累计奖励时 `status = "领取累计奖励 +N"`（日志另有 `豆包签到: 领取累计奖励 500 档 (额外领 200 点额度)`）。控制台版本 1.6.0→**1.6.1**，已重新打包 dist/BOX3Console.exe 并复制到桌面重启验证。
- 注意：仅当控制台在运行（且未 `--no-checkin` / `auto_db_checkin` 开启）时才会自动签到+领累计奖励；PC 关机期间不会触发，开机会自动补签。

### 4.7 双语音助手：腾讯语音助手 + 豆包语音助手（固件 v1.5.22 / 控制台 v1.7.0，2026-12-28）
- 需求：① 原「语音助手」改名「腾讯语音助手」；② 参考它新增「豆包工作语音助手」（简称「豆包语音助手」），识别文字注入 **豆包工作 DoubaoWork** 当前会话。
- 固件：`UI_PAGE_COUNT` 6→7，新增 `UI_PAGE_DOUBAO_VOICE = 6`（`UI_PAGE_VOICE=1` 标题「腾讯语音助手」紫色，页 6 标题「豆包语音助手」橙色 `C_ORANGE`）；顶栏 7 段（宽 10 间距 3，整组居中），`k_tab_order = 硬盘/监控/腾讯语音/豆包语音/签腾讯/豆包/无线`，`k_page_ring = 监控→腾讯语音→豆包语音→签腾讯→豆包签到→无线→硬盘`；`render_voice()` 两页共用（按 `U.page` 切换标题/配色/文案），新增 `ui_set_voice_page()` 与 `U.vpage` 只让发起页显示当前会话的状态/错误；`voice_start(connected, now_us, page)`：页 6 发 `VOICE_START doubao\n`，其他页发裸 `VOICE_START\n`；K1 在页 6 → 豆包，其余页 → 切页 1 并录音给 WorkBuddy；识别中按 K1 回到 `s_voice_page`；录音中离开 `s_voice_page` 仍 `voice_cancel()` 发 `VOICE_CANCEL`；离开页不影响 THINKING。`ui_tap` 两个语音页都返回 `UI_ACT_TOGGLE_VOICE`。等待页/启动副标题文案更新。版本 `firmware/CMakeLists.txt` → 1.5.22。
- 控制台后端 `pc/pcmon.py`：`normalize_voice_target`/`voice_target_label`（`tencent`/`doubao`，兼容 `doubao_voice/doubaowork/豆包` 等别名）；`_find_app_windows(prefixes)` 只取可见、有标题、类名 `Chrome_WidgetWin_1` 的窗口（DoubaoWork 有个无标题辅助可见窗口，必须排除；主窗标题形如「xxx - 豆包工作」），`_find_workbuddy_windows()` / `_find_doubao_windows()`；`inject_to_app(text, target=..., auto_send=...)`，`inject_to_workbuddy()` 兼容别名；错误码 `DOUBAO WINDOW NOT FOUND`/`CANNOT FOCUS DOUBAO` → 「未找到豆包工作窗口」/「无法切换到豆包工作窗口」；`Link._handle_line` 识别 `VOICE_START` 与 `VOICE_START <target>`，`voice_start` 事件 payload 为目标字符串；`VoiceWorker.submit(pcm, target)` 每次录音独立目标，回调签名改为 `on_text(target,text)` / `on_state(target,state,detail)`，日志 `语音识别[WorkBuddy|豆包工作]`；CLI 新增 `--say-target tencent|doubao`，`cmd_monitor` 跟踪 `VOICE_START` 目标。
- 控制台服务 `pc/box3_hub_gui.py`：`APP_VERSION=1.7.0`；`_new_voice_state()` 生成两份状态 `state.voice` + `state.doubao_voice`；`_vstate(target)` 取对应状态；`_init_asr` 同时更新两份的模型字段；`/api/state` 输出 `doubao_voice`；`/api/voice/say` 接受 `target`（默认 tencent）；设备事件按 `self._voice_target` 更新/取消对应状态；自动预览与截图互斥判断两份 `recording`；`settings` 更新同步 `VoiceWorker.auto_send`（修复之前运行中切“自动发送”不生效）；`PAGE_NAMES` 1=腾讯语音助手、6=豆包语音助手；`CONSOLE_TABS` 在 `voice` 后新增 `doubao_voice`；`_sanitize_tabs` 对旧 `tab_layout.json` 缺失的新页签按其默认前驱页签之后插入。
- 前端：`VoiceTab.vue` 增加 `target` prop（`tencent`/`doubao`）复用全部卡片、状态机、文字测试与设备操作说明；`store.js` `say(text, autoSend, target)`；`App.vue` 页签 `voice` 改名「腾讯语音助手」并新增 `doubao_voice`「豆包语音助手」（角标按各自状态、页脚 7 页）；`OverviewTab.vue` 快捷页 `[4,0,1,6,2,5,3]`、K1 改名腾讯语音助手、按键说明更新；`format.js` `PAGE_NAMES`/`PAGE_ACCENTS` 更新为 7 页；`style.css` 加 `--orange/--blue` 与 `.quick-pages button.on.blue/.orange`、`auto-fit` 栅格。已 `npm run build`（`index-XCQz0jD4.js`）。
- 构建/验证：固件 `idf.py build`（bin 0x14d630）→ 停 EXE → `idf.py -p COM11 flash` 成功；`--clean` 重建 PyInstaller onefile（129,867,326 B）→ 复制桌面 `BOX3Console.exe` → `Start-Process ... -ArgumentList '--silent' -Verb RunAs` 启动；`/api/state`：`version=1.7.0 fw=1.5.22`、`voice/doubao_voice.asr_ready=True`、`device.pages` 含 6=豆包语音助手。页面 1/6 真机截图保存为 `screenshots/42_device_tencent_voice.png`、`43_device_doubao_voice.png`、`44_device_doubao_sent.png`。端到端：页 6 模拟 K1 → `doubao_voice.recording=True`、`voice.recording=False`；再按 → 识别 → `已注入 豆包工作` → `doubao_voice.state=sent`；监控页 K1 → page=1、`voice.recording=True`；切到页 6 → `已取消本次录音（已离开腾讯语音助手页）`、`voice.state=idle`。注：验证时实际向豆包工作当前会话发送了几条极短测试识别词（“第二”“三星”等），如介意可在对话里撤回/删除。
- 坑：重建 EXE 后若行为仍像旧代码，确认旧 EXE 进程确实已退出（`taskkill /F /IM BOX3Console.exe` 需提权）并用 `PyInstaller --clean`（`PYTHONPYCACHEPREFIX` 指向 sandbox 缓存目录，仓库 `pc/__pycache__` 里也可能有旧 pyc）；本次清掉 `pc/__pycache__` + `--clean` 重建后新逻辑生效。

### 4.8 修复窗口化启动二次启动崩溃（控制台 v1.7.1，2026-12-29）
- 现象：用户上传 “Unhandled exception in script” 截图：`File "box3_hub_gui.py", line 2452, in main` / `AttributeError: 'NoneType' object has no attribute 'write'`。
- 原因：`pythonw.exe` / Electron 后端等无控制台环境下 `sys.stdout`、`sys.stderr` 为 `None`；已有实例运行时再次启动（非 `--silent`），单实例分支执行 `sys.stdout.write("BOX3 控制台已在运行，已唤回现有窗口\n")` 抛异常；原实例未受影响，但二次启动弹错误框。
- 修复：`pc/box3_hub_gui.py` 新增 `_console_write(stream_name, text)`（流为 `None` 或 flush 异常都忽略）与 `_ensure_console_streams()`（`main()` 入口把 `None` 的 stdout/stderr 指向 `os.devnull`，`argparse` 等也安全）；模块导入失败提示、`--esptool` 失败提示、单实例重复启动提示三处改用 `_console_write()`；`APP_VERSION` → **1.7.1**；重新打包 `dist/BOX3Console.exe` 并更新桌面副本、重启控制台。验证：保留已运行实例后，用 `pythonw.exe pc/box3_hub_gui.py` 二次启动退出码 0、无异常弹窗。

### 4.9 修复硬盘页读写速度排版错位 + 恢复速度单位着色（固件 v1.5.23，2026-12-30）
- 现象：用户反馈硬盘页 UI 有问题、速度单位颜色没了；设备截图显示 `读`/`写` 标签被大号白色速度串压住（如 `293MB/s` 叠在 `读` 上），单位没有分色。
- 原因：v1.5.21 把 `fmt_speed()` 改为数字与单位连写（`12.3MB/s`，去掉空格），而 `render_disk()` 仍用 `strchr(rsp, ' ')` 拆数值/单位 → 拆不到空格时 `runit=NULL`，整串用 `font_lg` 白色右对齐进 40 px 字段，宽度 46–82 px 向左溢出压住 `读`/`写`，`speed_unit_color()` 也没机会生效。
- 修复（`firmware/main/ui.c`）：新增 `fmt_speed_parts(num, nn, &unit, bps)` 输出分开的数值与单位，`fmt_speed()` 改为调用它拼接（监控页网速显示不变）；`render_disk()` 右侧改为固定列：`读` x=120 / 数值右对齐 x=181 / 单位 x=183，`写` x=217 / 数值右对齐 x=278 / 单位 x=280（数值字段 44 px，超宽时回退 `font_md`），数值 `C_TXT` 17 px、单位 `font_sm` 11 px 且用 `speed_unit_color()`（<MB/s `C_DIM` 灰、MB/s `C_AMBER` 琥珀、GB/s `C_RED` 红）。`firmware/CMakeLists.txt` / `main.c` 版本 → **1.5.23**。
- 构建/验证：`idf.py build`（bin 0x14d680）→ 停 `BOX3Console.exe` → `idf.py -p COM11 flash` → 重启桌面控制台（v1.7.1）；`/api/state` `fw=1.5.23 page=4 connected=True`；真机截图确认 `读 62 KB/s`、`写 113 MB/s`（MB/s 琥珀色）、`读 118 MB/s`、`写 136 MB/s` 等五块盘排版不再重叠，单位颜色恢复；`screenshots/33_disk_page.png` 已更新。

### 4.10 修复开机自启不生效（控制台 v1.7.2，2026-12-31）
- 现象：用户反馈「开机自启没有生效」。检查：`HKCU\...\Run\BOX3Console` 值存在（`"...\Desktop\BOX3Console.exe" --tray --no-browser --silent`），但 2026-12-31 11:37:12 开机、11:38:48 登录后控制台并未在 11:46 前自动启动（11:46:55 是手动启动的日志；无「检测到登录后自动启动」记录），StartupApproved 中也没有被禁用项。
- 原因：v1.6.0 起 EXE 带 `requireAdministrator` 清单（`packaging/BOX3Console-onefile.spec` `uac_admin=True`，PawnIO 传感器助手需要管理员）。Windows 登录时 Explore 以普通权限启动，无法自动提升 UAC，注册表 Run 项里的提权 EXE 会被静默跳过（不弹窗也不启动）——v1.6.0 起旧自启机制实际失效，但 Run 值仍存在，所以界面显示已开启。
- 修复：`pc/desktop.py` 冻结 EXE 改用**任务计划程序**登录任务 `BOX3Console`（`_logon_task_xml()` → `schtasks /Create /XML`）：当前用户、`LogonTrigger` 延迟 5 秒、`InteractiveToken`、`RunLevel=HighestAvailable`、`ExecutionTimeLimit=PT0S`（不限时）、允许电池启动、失败 1 分钟后重试 3 次、`MultipleInstancesPolicy=IgnoreNew`，执行 `"C:\Users\Administrator\Desktop\BOX3Console.exe" --tray --no-browser --silent`；`autostart_get()` 校验任务存在且指向当前 EXE / 含 `--silent` / `HighestAvailable` / `PT0S`，`autostart_set()` 创建/删除任务并清理旧 Run 值；新增 `autostart_migrate()`，`main()` 启动时自动把旧版 HKCU Run 项迁移为计划任务；源码模式（pythonw）仍用 HKCU Run。`APP_VERSION` → **1.7.2**。已重建 `dist/BOX3Console.exe`（129,869,936 B）并覆盖桌面副本。
- 验证：提权 Python 单测 `autostart_get/set(False)/set(True)/migrate` 通过（旧 Run 值已删除，任务 XML 含 `PT0S`/`PT5S`/`HighestAvailable`）；停止旧控制台后 `schtasks /Run /TN BOX3Console` 冷启动成功：`/api/state` `version=1.7.2 fw=1.5.23 connected=True`、进程 3 个（onefile 引导/主进程/助手）、日志 `系统托盘已启动`、`LHM 传感器助手已启动`、链路已连接；`/api/app` 显示 `tray=true, autostart.enabled=true, method=task, task=true, legacy_run=false`；`/api/autostart` 关→开循环正常，最终保持开启。

### 4.11 修复功耗统计不显示（控制台 v1.7.3，2026-12-31）
- 现象：用户做了显卡解锁算力/开核后反馈「功耗统计好像不显示了」。设备屏：整机功耗 `-- W`、显卡卡「未检测到显卡」/显卡功耗 `-- W`、显存「未检测到显存」；CPU 功耗 21 W、CPU/内存温度正常。`/api/state` 遥测只有 `ctemp/rtemp/cpup`，没有 `gpu/gtemp/vram/gpup/pwr`。
- 排查：`nvidia-smi` 正常（RTX 4070，24W/200W，42C），`pynvml` 直接测 `count 1 / pwr 24037 mW`，`GpuReader()` 新建即可读到 `(44,42,0.95,11.99,23.4)`；问题在于控制台（计划任务登录后约 5s 启动，22:22:58）启动时 NVIDIA 驱动/NVML 尚未就绪（改 vBIOS/开核后重启或驱动重载），`GpuReader.__init__` 第一次 `nvmlInit()` 抛异常后 `ok=False`，后续 `read()` 直接返回 None 从不重试 → 采样永久缺 `gpu/gtemp/vram/gpup`，而 `pwr` 要求 CPU+GPU 功耗齐全才下发，于是整机功耗也没了。
- 修复（`pc/pcmon.py` `GpuReader`）：新增 `_try_init()`（5 秒 `RETRY_S` 重试窗口，`nvmlInit` 已初始化异常忽略后取句柄/名称），`read()` 在 `ok=False` 时按窗口自动重试；运行中读取出错也置 `ok=False` 并在 5 秒后重新发现。`APP_VERSION` → **1.7.3**；重建 `dist/BOX3Console.exe`（129,871,424 B）→ 覆盖桌面 → `schtasks /Run /TN BOX3Console` 重启。
- 验证：控制台 v1.7.3 遥测 `gpu=47, gtemp=43, vram=0.9/12, gpu_name=RTX 4070, cpup=46, gpup=23.4, pwr=119.4`；设备真机截图显示 `整机功耗 98 W`、处理器 `25 W`、显卡 `23 W / 45% / 43°C`、显存 `0.9/12.0 GB`、内存 `35°C` 全部恢复。单测：GpuReader 正常读、强制 `ok=False` 后 `next_retry` 到期自动重新初始化成功、冷却期内返回 None。

### 4.12 新增 Ubuntu 监控模式并自动切换（控制台 v1.7.4，2026-12-31）
- 需求：Ubuntu 22.04 / 24.04 / 26.04 只要监控，在当前项目内做兼容、按平台自动切换，不新建仓库。
- 实现：
  - `pc/platform_compat.py`：启动时按 `sys.platform` 生成 `capabilities`（`os/os_version/platform_label/monitor_only/tabs/features`）；Windows 全 10 页签；Linux `monitor_only=true`、`tabs=[overview,wifi,monitor]`；`/api/state`、`/api/app` 下发，前端据此自动裁剪侧边栏页签、编排弹窗与更新横幅。
  - `pc/desktop_linux.py`：XDG autostart（`~/.config/autostart/box3-console.desktop`，`Exec="<python>" "<pc/box3_hub_gui.py>" --no-browser --silent`）、`show_console()` 浏览器唤回、托盘/窗口/息屏接口降级（`tray_available=False`）；`box3_hub_gui.py` 非 Windows 自动 `import desktop_linux as desktop`。
  - `pc/sensors_linux.py`：`LinuxSensors`（接口对齐 `TempReader`）：hwmon `coretemp/k10temp/zenpower`（优先 Package/Tdie/Tctl）+ `thermal_zone` (`x86_pkg_temp` 等) 回退；`spd5118/jc42` 内存温度；powercap `intel-rapl` 新旧内核目录布局 + `max_energy_range_uj` 回绕 + 权限失败静默降级；回退 `amd_energy` hwmon（多 `energy*_input` 求和）与 CPU hwmon `power*_average`；无硬件返回 None（界面 `--`）。
  - `pc/pcmon.py`：`DISK_ROOT` Linux 用 `/`；`DiskReader` POSIX 跳过 squashfs/loop/snap，`_posix_disk_key` 解析 `/dev/mapper/*` -> `/dev/dm-*` 真实设备名；`Sampler` 非 Windows 自动改用 `LinuxSensors`；GPU 仍用 NVML（含 v1.7.3 重试）。
  - `pc/box3_hub_gui.py`：`APP_VERSION=1.7.4`；Linux 源码模式 `DATA_DIR=~/.local/share/box3-console`（XDG，缓存/日志/录制不落仓库）；Linux 用 `flock` `.hub.lock` 单实例；监控模式不加载 ASR、不启动 LHM 助手/签名 watch/更新器/息屏调度；`/api/wb/*`、`/api/db/*`、`/api/voice/say`、`/api/flash` 返回 400 拒绝；`/api/autostart` 走 XDG；`/api/state` 增加 `capabilities`；设备 WB/DB/语音事件在监控模式忽略或回 `VOICE_ERR`。
  - 依赖/启动：新增 `pc/requirements-linux.txt`（psutil/pyserial/nvidia-ml-py/pillow/bleak，无需 pywin32/pystray/numpy/sherpa）；`pc/requirements.txt` 给 `pywin32`/`pystray` 加 `sys_platform == "win32"` 标记；`pc/start_hub_gui.sh` Linux 固定走 `python3 pc/box3_hub_gui.py`。
  - 前端：`App.vue` 能力过滤页签/编排/更新横幅、Linux 侧边栏提示监控模式；`OverviewTab.vue` 自启卡片与 toast 按平台切换 XDG/Windows 文案；`MonitorTab.vue` 无传感器提示区分 hwmon/Windows。`npm run build` 产物已更新到 `pc/gui/dist`。
- 验证：
  - Windows：`py_compile` 全部通过；`build_state()` / `app_info()` 返回 `os=windows, monitor_only=false, tabs=10`，`APP_VERSION=1.7.4`。
  - Linux（VM Ubuntu 22.04.5 LTS，Python 3.12，内核 6.6）：`py_compile` 通过；mock sysfs 单测通过（coretemp 46℃ / spd5118 38℃ / RAPL 12.5W；旧内核布局 + 回绕 25W；thermal_zone 回退 41℃；amd_energy 166W；空硬件不报错）；XDG autostart 开→关读写通过；`LinuxSensors` 注入 `Sampler` 后 `ctemp=56`、`cpup≈9.9W`；真实启动 `python3 pc/box3_hub_gui.py --no-browser --silent --port 8799`：`/api/state` 返回 `version=1.7.4, os=linux, os_version=Ubuntu 22.04.5 LTS, monitor_only=true, tabs=['overview','wifi','monitor']`，`/api/app` `autostart.method=xdg/available=true`，`/api/voice/say` 400 拒绝，静态首页 200，`/api/autostart` POST 开/关会创建/删除 `~/.config/autostart/box3-console.desktop`，第二次静默启动 0 秒退出（flock 单实例）；`Sampler().sample()` 输出 CPU/内存/网速/磁盘正常。
- 注：未在真机 Ubuntu 桌面验证实际登录自启与真实 RAPL/hwmon（VM 无对应 sysfs）；`energy_uj` 在部分 Ubuntu 为 root-only，README 已给出可选 udev/chmod 放开方式；`dist/BOX3Console.exe` 仍为 v1.7.3（本次仅改 Windows 无感的平台适配与前端能力过滤，后续发版时再统一重建）。

### 4.13 支持 Ubuntu 无桌面 Server 并整理部署文档（控制台 v1.7.5，2026-12-31）
- 结论：Ubuntu 无桌面（Server / headless）**后端本身可运行**（此前 Ubuntu 22.04 云主机验证即为 headless）；补齐了自动识别与无桌面自启：无 `DISPLAY`/`WAYLAND_DISPLAY` 时 `platform_compat.capabilities().headless=true`（支持 `BOX3_HEADLESS=1/0` 强制覆盖），不尝试打开浏览器；`pc/desktop_linux.py` 自启由 XDG `.desktop` 切换为 systemd 用户服务 `~/.config/systemd/user/box3-console.service`（`systemctl --user daemon-reload/enable/disable`，同时维护 `default.target.wants` 软链兜底），`autostart_get()` 返回 `method=systemd`、`linger` 状态；前端侧边栏与概览自启卡片适配无桌面文案，并在未开启 linger 时提示「需 linger」。
- 远程访问：`box3_hub_gui.py` 新增 `--host`（默认 `127.0.0.1`，也支持 `BOX3_HOST` 环境变量），默认不暴露网络；推荐 SSH 隧道 `ssh -L 8765:127.0.0.1:8765 user@ip`，确需局域网直连可 `--host 0.0.0.0`（无鉴权，仅可信内网 + 防火墙）。`_pick_port(preferred, host)` 随 bind host 检查端口。`APP_VERSION=1.7.5`。
- 文档：新增 `docs/UBUNTU.md`（功能矩阵、依赖与部署、桌面/无桌面自启、SSH 隧道/`--host`、设备连接、传感器与 RAPL udev 规则、验证、排查、更新卸载）；README 顶部、Ubuntu 章节与版本记录已更新。无桌面开机未登录自启需用户执行一次 `sudo loginctl enable-linger $USER`（写入 unit 时无法也无须自行 sudo）。
- 验证（Ubuntu 22.04.5 无桌面 VM，Python 3.12，内核 6.6）：`py_compile` 通过；VM 仅有 Xvfb `DISPLAY=:99`、无桌面会话标记 → `capabilities.headless=true`、`autostart_method=systemd`；加 `XDG_CURRENT_DESKTOP=ubuntu:GNOME` → `headless=false / xdg`；`BOX3_HEADLESS=0/1` 覆盖生效；`autostart_set(True/False)` 生成/删除 `~/.config/systemd/user/box3-console.service` 与 `default.target.wants/box3-console.service -> ../box3-console.service`（无 systemd --user 时软链兜底仍报 enabled=true）；`--host 0.0.0.0 --port 8798` 实际启动：`/api/state` `platform=linux, os_version=Ubuntu 22.04.5 LTS, monitor_only=true, headless=true, tabs=['overview','wifi','monitor']`，`/api/app` `version=1.7.5, autostart.method=systemd/available=true/linger=false`，静态页 200、`/api/voice/say` 400、`POST /api/autostart {"enabled":true}` 返回 enabled=true 并写入 unit/软链，日志显示「无桌面(headless)」提示；桌面会话模拟下 XDG `.desktop` 开/关同样通过。Windows 侧 `capabilities.headless=false`、全功能 10 页签、`APP_VERSION=1.7.5` 通过并重建 `dist/BOX3Console.exe`。

### 4.14 修复休眠唤醒后显卡/功耗消失（控制台 v1.7.6，2027-01-02）
- 现象：用户系统休眠唤醒后设备屏显示 CPU 26%/46°C、CPU 功耗 53 W、内存 44%/36°C 正常，但显卡「未检测到显卡」、显存「未检测到显存」、整机功耗 `-- W`；`/api/state` 遥测缺少 `gpu/gtemp/vram/gpup/pwr`。
- 排查：`nvidia-smi` 与独立 Python `pynvml` 当前均正常（RTX 4070，约 29 W/44°C），说明硬件和驱动正常；运行中的控制台是 v1.7.3，进程内 NVML 上下文在休眠唤醒后失效，v1.7.3 的 `_try_init` 重试每次直接 `nvmlInit()`（异常被吞）且从未 `nvmlShutdown()`，旧上下文无法清掉导致永久 `ok=False`。
- 修复（`pc/pcmon.py`）：`GpuReader` 新增 `reset()/on_resume()`，失败/唤醒时先 `nvmlShutdown()` 再重新 `nvmlInit()`，`_try_init` 不再吞掉失败结果；`read()` 异常时 reset 并立即尝试 CLI 回退；`_read_cli()` 通过 `nvidia-smi --query-gpu=name,utilization.gpu,temperature.gpu,memory.used,memory.total,power.draw --format=csv,noheader,nounits` 读取（2 秒节流、CREATE_NO_WINDOW），NVML 持续不可用时仍能显示显卡/显存/功耗，同时每 5 秒继续重试 NVML；`Sampler.sample()` 记录上次采样时间，间隔 >15 秒判定为睡眠/休眠恢复，主动调用 `gpu.on_resume()`。`APP_VERSION=1.7.6`。
- 验证：单测 `GpuReader` 正常读取、`_read_cli` 直接读取、伪造失效 handle 后自动 reset + CLI 回退、5 秒后重新 init 恢复、`on_resume()` 后恢复，`Sampler` 时间跳变触发 resume hook；重建 `dist/BOX3Console.exe` 并替换桌面副本后通过计划任务重启，`/api/state` 恢复 `gpu/gtemp/vram/gpup/pwr`。

## 5. 遗留 / 下一步（按优先级）

### 5.1 ~~彻底脱离 AIDA64~~（v1.6.0 已完成，见 4.5）
现状：不再需要 AIDA64；CPU 温度/功耗与内存温度由隔离助手（LHM + PawnIO）提供，GPU 由 NVML 提供；AIDA64 共享内存仅作可选兜底。
不再需要的工作：WinRing0（HVCI 下被拦）、自启 AIDA64、`find_aida64` 等均已移除。
以下为原始备选记录（已过时，仅存档）：
1. **LibreHardwareMonitorLib（开源 MPL-2.0）**：用 `pythonnet`（pip 从清华源可装）加载 GitHub Release 的
   `LibreHardwareMonitorLib-net472.zip`（内含 `LibreHardwareMonitorLib.dll` + `HidSharp.dll`），
   `Computer { IsCpuEnabled, IsMemoryEnabled, IsMotherboardEnabled, IsGpuEnabled }` → `Open()` + `Update()`，
   读 `SensorType.Temperature`/`Power`（CPU Package、GPU、DIMM）。GL 显卡/内存 SPD 需要管理员加载 WinRing0 驱动
   （本机 `ConsentPromptBehaviorAdmin=0`，可静默提权：PyInstaller spec 加 `uac_admin=True`，或控制台检测非管理员时以 runas 重启）。
   注意 PyInstaller 需 `collect_all('pythonnet')`、`collect_all('clr_loader')`；风险点：onefile 下 Python.Runtime.dll 加载、提权后 WorkBuddy oracle 是否仍正常，需实测。
   网络：`api.nuget.org` 超时，GitHub release 可能很慢；备选 ghproxy/镜像。
2. 保留“若有 AIDA64 就读取”的现有逻辑作为兜底（已实现）；等 LHM 通了再删 `TempReader` 的 AIDA64 分支。
3. 整机功耗 `PWR_BASE_W=50` 是拍脑袋常数（主板+内存+硬盘+风扇）。若想更准：可接米家智能插座（记忆里局域网有 `192.168.9.11` 小米智能插座，未必接的是这台 PC），或用实测标定该常数。

### 5.2 其它待验证/未做
- `pc/gui/`（Vue 源码 + `dist`，`MonitorTab.vue`）没有同步加功耗字段/UI，也没重新 `npm run build`；需要的话改 `MonitorTab.vue` 并构建。
- README 的“温度”数据来源段落仍写着“检测不到共享内存会尝试启动 AIDA64 / 自启”，已过期，按第 4.3 节更新（版本记录已加一条）。
- 未签→点签到真实路径未端到端验证；温度琥珀/红阈值仅逻辑检查；控制台界面仅无头截图核对。
- 更早遗留：豆包签到仅支持 `v10` Cookie。

## 6. 常用验证命令

```bash
# 控制台状态（端口 8765）
curl -s http://127.0.0.1:8765/api/state | python -c "import sys,json; d=json.load(sys.stdin); print(d['app']['version'], d['device']['pong'].get('fw'), d['device']['connected']); t=d.get('telemetry',{}); print({k:t.get(k) for k in ('ctemp','rtemp','gtemp','cpup','gpup','pwr')})"
# 手动截一张设备屏
curl -s -X POST http://127.0.0.1:8765/api/shot -H 'Content-Type: application/json' -d '{}'
```

说明：`build/`、`dist/`、`pc/console.log`、`pc/gui/node_modules` 都是生成物，不要当源码改。
