# BOX3 桌面助手 — 电脑监控 / 腾讯语音助手 · 豆包语音助手 / 签腾讯 · 豆包签到 / 无线配网

把**正点原子 DNESP32S3 BOX3**（ESP32-S3R8 + 2.4 寸 320×240 触控屏 + 板载麦克风 + 3 个用户键 + WiFi / BLE）变成一个中文桌面小终端，并配套一个基于 **Vue 3 + Vite + Electron** 的跨平台电脑控制台。

- **双链路通信**：设备上网后，电脑端优先走 **WiFi（TCP 8266）**，没有网络时自动回退到 **USB 串口**；串口只负责烧录和兜底。
- **设备端配网**：在设备触摸屏上扫描 2.4G WiFi、用屏幕键盘输入密码即可联网，之后开机自动重连。
- **电脑蓝牙配网**：不上屏也能用电脑通过 **BLE（蓝牙低功耗）** 扫描周边 WiFi 并写入凭据，适合设备装在壳子里或屏幕不方便点的场景。
- **局域网自动发现**：控制台用 UDP 广播 `BOX3_DISCOVER` 发现已联网的 BOX3，自动连接，无需手输 IP。

## 开源说明

本项目 **整体以 [MIT 许可证](LICENSE) 开源**，包含固件源码、Windows 控制台（Python + Vue 3）、单文件 EXE 打包脚本、**显示器下方夹具的 SolidWorks 源文件与建模脚本**、3D 打印 STL/3MF、渲染图与真机截图。欢迎 Issue / PR，开发约定见 [CONTRIBUTING.md](CONTRIBUTING.md)。

- **开箱即用**：`dist/BOX3Console.exe` 是 **单文件 EXE**，拷到任意目录双击即可运行，不需要 Python、不需要 `_internal` 文件夹或其它依赖文件（文件约 119 MB，Git LFS 管理，克隆前先 `git lfs install`）。
- **在线更新**：控制台内置「版本更新」页（`pc/updater.py`），从 GitHub Releases 检查新版本：先下载并校验 `BOX3Console.exe` 原地替换重启，再提示把设备固件 `box3_pc_monitor.bin` 烧进去；发布流程见[自动更新](#自动更新版本更新页--github-releases)，`dist/BOX3Console.exe` 也可从 Releases 直接下载。
- **隐私**：仓库不含任何 WiFi 密码、账号 token、语音录音、浏览器 profile；这些运行时数据一律在 `.gitignore` 中。设备配网凭据存在 ESP32 的 NVS 里，只在设备本机；控制台除更新检查（访问你在「版本更新」页配置的 GitHub 仓库 API）与节假日数据同步（访问 holiday-cn）外不上传任何数据，也没有遥测/统计。
- **你需要准备**：一块正点原子 **DNESP32S3 BOX3**（ATK-DNESP32S3B3 V1）开发板、一根 USB-C 数据线（烧录 / 串口 / 供电）、一个 2.4 GHz WiFi；可选：按 `print/` 里的三件打印件装配显示器夹具（PETG）。电脑端主要面向 **Windows 10/11**（系统托盘、语音注入、息屏控制、单文件 EXE 依赖 Windows）；**Ubuntu 22.04 / 24.04 / 26.04 自动切换为监控模式**（只开放设备概览 / 无线网络 / 电脑监控，传感器走 sysfs，自启走 XDG；**无桌面 Ubuntu Server 同样支持**，自动改用 systemd 用户服务 + 浏览器远程访问），Windows / Linux 由同一份代码按平台自动识别，无需手动配置，完整部署步骤见 **[docs/UBUNTU.md](docs/UBUNTU.md)**。
- **非官方声明**：本项目是个人开源项目，与 WorkBuddy 官方无关；涉及 WorkBuddy 的积分 / 签到 / 语音注入均通过本机已登录的桌面客户端完成，所用接口并非官方公开 API，客户端升级后可能失效或需要自行调整 `pc/wb_oracle/main.js`。相关名称与商标归其权利人所有。
- **第三方**：内置离线语音模型、ESP-IDF、Vue/Electron、sherpa-onnx、esptool 等各自遵守原许可证，见文末「第三方组件与致谢」。

设备端（全中文 UI，当前固件版本 **v1.5.23**）：

0. **硬盘（负一屏）**：位于电脑监控**左侧**，在电脑监控页**向右滑**（或点顶栏最左的粉色小条）即可进入。**每屏显示 5 块硬盘**。每行卡片高 39 px：左侧两行是**大号字**的「卷名 + 使用率」（17 px，≥75% 琥珀、≥90% 红色）和已用/总容量（13 px）；右侧在卡片高度方向居中显示实时**读取 / 写入速度**（`读` 绿、`写` 粉，速度数值 17 px 大号数字 + 紧凑单位；单位按量级着色：KB/s 灰、MB/s 琥珀、GB/s 红）。卡片底色随占用比例向右填充。硬盘超过 5 块时**上下滑动翻页**（标题显示 `硬盘 1/2`，右侧滚动条指示位置）。
1. **电脑监控**：顶部显示下载 / 上传网速，下方四张卡片显示处理器、显卡、内存、显存占用；**处理器、显卡、内存三张卡片右侧显示实时温度**（v1.5.19 新增，17 px 粗体 `NN°C`：正常绿 / 偏高琥珀 / 过高红，阈值 处理器 80/90°C · 显卡 75/85°C · 内存 55/65°C；无传感器时显示灰色 `--°C`）；右上角以三个图标显示 WiFi / 串口 / 服务状态。
2. **腾讯语音助手**（原「语音助手」，v1.5.22 改名）：任意页面按 K1 会自动切到腾讯语音助手并开始说话（在本页也可点屏幕），再按一次结束；板载麦克风录音经 USB / WiFi 流回电脑，离线语音识别后**自动输入并发送到 WorkBuddy（腾讯）当前会话**（不会新开对话），屏幕实时显示状态、音量柱与识别字幕。单次录音最长 **60 秒**自动结束；**录音过程中切到其他页面会直接作废本次录音**（不会识别、不会发送）。
3. **豆包语音助手**（v1.5.22 新增，全称「豆包工作语音助手」）：与腾讯语音助手共用麦克风、离线识别与控制台状态机，只是把识别文字**注入豆包工作（DoubaoWork）当前会话**；在设备「豆包语音助手」页按 K1 或点击屏幕开始 / 结束录音，结果只显示在该页（另一语音页保持自己的状态）。
4. **签腾讯**（第 5 个页签，原「积分签到」）：进入该页或点“同步”查询 WorkBuddy 积分，并**自动完成每日签到**（幂等），剩余积分、连续签到、今日奖励直接上屏。
5. **豆包签到**（第 6 个页签，v1.5.18 新增，v1.5.19 起显示**可用总额度**）：顶部大卡显示豆包工作（DoubaoWork）账户的**可用总额度**（套餐 + 赠送，副行 `套餐 N · 赠送 N · 累计 N`）与**每日签到**（+200 额度，每周一翻倍）状态；连上电脑、定时（默认 5 分钟）或进入该页/点“同步”时**全静默自动检查并签到**（直接复用本机已登录的豆包工作客户端登录态，不弹窗口、不抢焦点、不改动客户端）。详见下文[豆包签到](#豆包签到豆包工作)。
6. **无线网络**（第 7 个页签）：扫描周边 2.4G WiFi、屏幕键盘输入密码、连接进度与失败原因、忘记已保存网络；首次未配网开机会自动进入此页。

支持**左右滑动屏幕切换页面**（环形顺序：电脑监控 → 腾讯语音助手 → 豆包语音助手 → 签腾讯 → 豆包签到 → 无线网络 → 硬盘 → 电脑监控，即电脑监控向右滑 = 负一屏「硬盘」），也可以点击顶栏**七色小条**（硬盘粉 / 监控青 / 腾讯语音紫 / 豆包语音橙 / 签腾讯绿 / 豆包蓝 / 网络琥珀）或按 K2（上一页）/ K0（下一页）翻页；K1 为语音录音键（在豆包语音助手页录音给豆包工作，其余页面默认录音给腾讯 WorkBuddy）。

顶栏右上角用**三个图标**显示三条**互相独立**的链路（不再合成一个“已连接”），从左到右依次为：
- **WiFi（扇形信号图标）**：绿 = 已连路由器；琥珀 = 连接中；红 = 连接失败；灰 = 未配置/未联网。
- **串口（USB 插头图标）**：绿 = USB 串口已连电脑（USB-Serial/JTAG 检测到主机，或正在通过 USB 收发）；灰 = 未连接（用充电头/充电宝供电时也是灰）。
- **服务（显示器图标）**：绿 = 电脑端控制台服务已连上并在推送数据（USB 或 TCP 任一通道）；灰 = 没有控制台在推送（显示等待页）。

![电脑监控](screenshots/20_wifi_monitor.png)

## 设备端界面

| 等待电脑（已联网） | 等待电脑（未配网） | 无线网络列表 | 密码键盘 |
| --- | --- | --- | --- |
| ![等待-已联网](screenshots/12_wait_wifi.png) | ![等待-未配网](screenshots/13_wait_noconf.png) | ![无线列表](screenshots/14_wifi_list.png) | ![密码键盘](screenshots/15_wifi_kbd.png) |

| 输入密码中 | 正在连接 | 连接成功 | 连接失败 |
| --- | --- | --- | --- |
| ![已输入](screenshots/16_wifi_kbd_filled.png) | ![连接中](screenshots/17_wifi_connecting.png) | ![已连接](screenshots/18_wifi_connected.png) | ![失败](screenshots/19_wifi_fail.png) |

| 腾讯语音助手 | 豆包语音助手 | 豆包语音助手·已发送 |
| --- | --- | --- |
| ![腾讯语音](screenshots/42_device_tencent_voice.png) | ![豆包语音](screenshots/43_device_doubao_voice.png) | ![豆包已发送](screenshots/44_device_doubao_sent.png) |

| 签腾讯（原积分签到） | 等待连接（旧版串口） |
| --- | --- |
| ![签腾讯](screenshots/06_workbuddy.png) | ![等待](screenshots/01_wait.png) |

> **双语音助手页（v1.5.22）**：`UI_PAGE_VOICE = 1`「腾讯语音助手」紫色主题 → WorkBuddy；`UI_PAGE_DOUBAO_VOICE = 6`「豆包语音助手」橙色主题 → 豆包工作 DoubaoWork。两页布局一致（圆盘麦克风、音量柱、状态字幕卡），共用同一套录音/识别状态机但各自显示发起页的结果；`screenshots/42~44_device_*_voice*.png` 为 v1.5.22 真机截图。

> 「豆包签到」页（`UI_PAGE_DB = 5`，顶栏第 5 段蓝色小条，320×240 自绘）：顶部大卡「可用总额度 N 点」（副行「套餐 N · 赠送 N · 累计 N」；旧版电脑端没有总额度字段时回退为「累计获得额度」）+ 右上「每日签到 +200 额度（每周一翻倍）」，下方「今日签到」卡（刚刚签到 / 已签到 · 明日可再签 / 待签到 · 将自动签到）+ 右侧 `+200`，底部状态行 + 上次同步时间 + 蓝色「同步」按钮；未查询时显示转圈与「正在查询豆包额度」，无客户端时提示「暂无豆包数据」。
>
> | 豆包签到（真机 v1.5.19） |
> | --- |
> | ![豆包签到](screenshots/41_device_db.png) |

**负一屏「硬盘」**（电脑监控左侧，每屏 5 块；超过 5 块上下滑动翻页）：

| 硬盘页（本机 4 块卷：C / E / F / G） | 多盘第 1 屏（`硬盘 1/2`） | 上滑后的第 2 屏（`硬盘 2/2`） |
| --- | --- | --- |
| ![硬盘页](screenshots/33_disk_page.png) | ![多盘第1屏](screenshots/34_disk_multi.png) | ![多盘第2屏](screenshots/35_disk_scroll.png) |

- 每行两块信息：第一行 `卷名 + 使用率%`（左）与 `已用/总容量 GB`（右）；第二行 `读 速度`（左，绿色）与 `写 速度`（右，粉色）。速度自动在 `B/s`、`KB/s`、`MB/s` 间换算（≥100 MB/s 取整）。
- 卡片底色按使用率从左向右填充（<75% 绿、≥75% 琥珀、≥90% 红），与百分比颜色一致。
- 第 2、3 张为 9 块盘的测试数据（C..K），用来展示 `硬盘 1/2 / 2/2` 翻页与右侧滚动条；本机 4 块卷时不足一屏、不显示滚动条。
- 第 1 张是本机实测（C/E/F/G 4 块卷，实时读写速度）。`screenshots/36_disk_align.png` 为合成不同位数速度的列对齐验证图。
- 电脑端没推送 `disks` 字段（旧版控制台/固件）时显示“暂无硬盘信息”提示卡。

> 语音页其它状态（腾讯语音助手 v1.5.22 截图）：`screenshots/04_voice_listening.png`（正在聆听：麦克风脉冲环、音量柱、计时）、`screenshots/05_voice_error.png`（中文错误提示）。

## 电脑控制台（Vue 3 跨平台客户端）

![控制台概览](screenshots/22_pc_overview_wifi.png)

| 无线网络 / 蓝牙配网（含设备与 AP 列表） | 固件与烧录（WiFi 连接时） | 电脑监控 | 腾讯语音助手 | 签腾讯（原积分签到） |
| --- | --- | --- | --- | --- |
| ![控制台无线网络](screenshots/21_pc_wifi.png) | ![控制台固件](screenshots/23_pc_firmware_wifi.png) | ![控制台监控](screenshots/08_pc_monitor.png) | ![控制台语音](screenshots/09_pc_voice.png) | ![控制台签腾讯](screenshots/10_pc_wb.png) |

| 息屏设置（时间段 / 星期 / 节假日） | 版本更新（自动更新） | 豆包签到（v1.5.5 新增） | 页签编排弹窗（v1.5.5 新增） |
| --- | --- | --- | --- |
| ![息屏设置](screenshots/37_pc_screen.png) | ![版本更新](screenshots/38_pc_update.png) | ![控制台豆包签到](screenshots/39_pc_db.png) | ![控制台页签编排](screenshots/40_pc_tabs.png) |

控制台由 **`pc/box3_hub_gui.py`（本地 Python 服务）+ `pc/gui/`（Vue 3 单页应用）** 组成，可用 **Electron 原生窗口**（`npm run desktop`）或 **Chrome / Edge 应用窗口**（`python pc/box3_hub_gui.py`）运行，不依赖 Qt：

- **设备概览**：实时镜像设备屏幕（可关闭自动刷新 / 立即截图 / 保存 PNG）、一键切换七页（**硬盘** / 电脑监控 / 腾讯语音助手 / 豆包语音助手 / 签腾讯 / 豆包签到 / 无线网络）、远程模拟 K2 / K1 / K0 按键、连接方式选择、固件版本 / 编译时间 / ESP-IDF、硬件自检（屏幕 / 内存分配 / 麦克风 / 音频编解码 / 堆 / PSRAM）、按键与触摸说明、**桌面与开机自启**卡片（开机自启开关、托盘状态、启动命令；v1.5.2 起登录自启完全静默不弹窗）。
- **无线网络**（v1.1.0 新增）：设备 WiFi 状态卡（SSID / IP / 信号 / 传输链路 / 热点数 / 已保存凭据 / 蓝牙广播名 / 设备屏幕提示）、连接方式切换（**自动 / 仅 WiFi / 仅 USB 串口**）、让设备重新扫描、忘记已保存网络、设备端配网 4 步图解、**蓝牙配网**向导（扫描 BLE 设备 → 读取设备周边 WiFi → 填写 SSID/密码 → 五阶段进度与结果）、**局域网设备发现**（UDP 广播发现 + 一键经 WiFi 连接）、BLE 配网协议 UUID 速查。
- **电脑监控**：开关监控推送、调整采样间隔（0.2–5 s），实时显示 CPU / GPU / 内存 / 显存 / 下载 / 上传六张指标卡；**处理器、显卡、内存三张指标卡右侧显示实时温度**（v1.5.6 新增：24 px 粗体温度 + 「温度」小标，正常绿 / 偏高琥珀 / 过高红，与设备端同源同阈值；无传感器显示灰色 `--°C` 并悬停提示原因）；下方为**硬盘卡片**（每块卷的占用率、已用/总容量、读取/写入速度，与设备负一屏同源）与数据来源（含「温度」行：三项温度、数据来源与阈值说明）。
- **腾讯语音助手**（v1.5.22 由「语音助手」改名）：语音状态机（待机 / 正在聆听 / 正在识别 / 正在发送 / 已发送 / 处理失败）、最近识别文字、离线模型状态、最近录音在线播放、打开录音目录，以及“文字测试 / 直接发送到 WorkBuddy”。
- **豆包语音助手**（v1.5.22 新增，复用同一个 `VoiceTab.vue`，`target="doubao"`）：界面与腾讯语音助手一致，状态/字幕/错误独立保存在 `/api/state` 的 `doubao_voice`，录音识别后**自动粘贴并发送到豆包工作（DoubaoWork）当前会话**；文字测试框“直接发送到豆包工作”。两页共用离线模型与最近一段录音文件（`last_voice.wav`）。
- **签腾讯**（原「积分签到」，v1.5.5 改名）：剩余积分 / 总额进度、连续签到 / 累计签到 / 本期已得 / 每日奖励、今日签到状态、刷新并签到 / 仅刷新、自动签到与定时刷新开关、**登录信息**卡片（当前账号、登录有效期与剩余天数、登录信息更新时间、更新登录信息按钮、自动更新登录信息开关）、登录态说明。WorkBuddy 链路本身未改动。
- **豆包签到**（v1.5.5 新增，v1.5.6 起大卡改为**可用总额度**）：**豆包工作（DoubaoWork）** 的可用总额度（套餐 + 赠送，大卡标题旁标注「套餐 N + 赠送 N」，下方注明累计获得额度）/ 每日奖励 / 今日签到状态（刚刚签到 / 已签到 / 待签到）/ 最近同步时间；「刷新额度并签到」「仅刷新状态」按钮；自动化设置（`auto_db_checkin` 自动签到、`auto_db` 定时检查、`db_refresh` 刷新间隔 30–3600 秒，默认 300 秒）；运行环境卡片（客户端是否安装/运行、无头浏览器路径、客户端数据目录）。**自动**：设备连上电脑（USB/WiFi 连接建立）、后台定时到期、设备端进入豆包页或点「同步」/ 按 K0 翻到该页、控制台点刷新时都会静默检查，今日未签即自动签到（不弹窗、不抢焦点、不关闭或改动用户正在用的豆包工作客户端）。
- **页签编排**（v1.5.5 新增）：侧边栏「页签」旁新增 **「编排」** 按钮，打开弹窗后可对控制台 10 个页签（设备概览 / 无线网络 / 电脑监控 / 腾讯语音助手 / 豆包语音助手 / 签腾讯 / 豆包签到 / 息屏设置 / 版本更新 / 固件与烧录）**逐个设置显示或隐藏、上移 / 下移调整顺序**，支持「恢复默认」「保存编排」；至少保留一个可见页签，隐藏当前所在页签时自动跳到首个可见页签。编排结果通过 `POST /api/settings {tab_order, tab_hidden}` 保存到 `%LOCALAPPDATA%\BOX3Console\tab_layout.json`（源码模式 `pc/tab_layout.json`），重启后保持；旧版保存的编排缺少新增的 `doubao_voice` 时，启动会自动把它插到 `voice` 后面（不会丢用户原有顺序与隐藏设置）。
- **固件与烧录**：本地源码版本 vs 设备当前版本比对、构建产物信息、ESP-IDF 环境检测；支持 **编译并烧录**、**仅烧录现有构建**、**仅编译**，也支持上传自定义 `.bin`（0x0 合并固件或 0x10000 仅应用固件）烧录；烧录日志实时滚动，完成后自动重连设备并刷新版本。**烧录始终走 USB 串口**，即使当前监控链路是 WiFi。
- **息屏设置**（v1.4.0 新增）：时间段 / 星期周期 / 中国法定节假日调度，见下文[息屏设置](#息屏设置时间段--星期周期--中国节假日)。
- **版本更新**（v1.5.0 新增）：检查 GitHub Releases 新版本、下载并校验后原地更新控制台并重启、随后提示下载并烧录设备固件，见下文[自动更新](#自动更新版本更新页--github-releases)。
- **运行日志**：底部可展开的实时日志栏，记录连接、积分、语音、配网、烧录、更新等全部事件。

### 快速开始

```powershell
cd box3-pc-monitor\pc
python -m pip install -r requirements.txt
```

启动控制台（任选其一）：

| 方式 | 命令 | 说明 |
| --- | --- | --- |
| **推荐：单文件 EXE** | 双击 `dist\BOX3Console.exe` | **只有一个文件**，无需 Python 环境或其它依赖文件，自带托盘小图标与开机自启开关，见下一节 |
| Windows 一键启动（源码） | 双击 `pc\start_hub_gui.bat` | 优先用 Electron 原生窗口，未安装 Electron 时自动回退为 Python 后端 + Edge/Chrome 应用窗口 |
| Electron 原生窗口 | `cd pc\gui` → `npm install` → `npm run build` → `npm run desktop` | 前端源码在 `pc/gui/`，构建产物在 `pc/gui/dist/` |
| 浏览器应用窗口 | `python pc\box3_hub_gui.py` | 仅需 Python，自动以 Chrome/Edge `--app` 无地址栏窗口打开 |
| 仅后台服务 | `python pc\box3_hub_gui.py --no-browser --port 8765` | 供浏览器访问 `http://127.0.0.1:8765/` |

- 控制台启动后在**「自动」模式**下会：① UDP 广播发现已联网的 BOX3 → 通过 WiFi（TCP 8266）连接；② 没发现或连接失败时回退到 USB 串口（VID `303A` / PID `1001`）。连接成功后每 0.5 s 推送一帧监控数据，设备立刻离开等待页进入监控界面。
- 旧的纯命令行模式仍保留：`python pc\pcmon.py`（或双击 `pc\start_pcmon.bat`），参数见下文。
- **语音功能**需要离线识别模型（约 78 MB，已在 `pc\models\` 并随仓库提交，见下文），腾讯语音助手需要保持登录的 WorkBuddy 桌面端，豆包语音助手需要保持登录并运行的豆包工作（DoubaoWork）桌面端。
- **积分/签到**需要 WorkBuddy 桌面端已登录（通过客户端自带的 Electron 运行时读取登录态并代发请求，token 不落盘、不进日志）。
- **蓝牙配网**需要安装可选依赖 `bleak`（已写入 `requirements.txt`）以及电脑自带的蓝牙适配器（Windows 10+ 直接用系统蓝牙，无需驱动）。
- **固件烧录**需要本机安装 ESP-IDF（默认自动搜索 `C:/Espressif/tools/Microsoft.v*.PowerShell_profile.ps1`，也可用环境变量 `BOX3_IDF_PROFILE` 指定）。如果只是把官方 Release 的固件烧进设备，用「版本更新」页的**下载并烧录**即可 —— EXE 已内置 `esptool`（经 `BOX3Console.exe --esptool …` 转发），不依赖 ESP-IDF。

### 单文件 EXE / 托盘小图标 / 开机自启 / 版本更新（控制台 v1.5.3）

- **打包产物**：`dist\BOX3Console.exe`（PyInstaller **one-file**，约 119 MB，**单文件可直接运行**）。Vue 前端构建物、约 80 MB 离线语音模型、`wb_oracle` 脚本、Python 运行时与全部原生 DLL 都压缩内嵌在 EXE 内；启动时 bootloader 把它们解压到系统临时目录 `_MEIxxxxxx`，退出自动清理，用户侧看不到其它文件。首次启动约需 10–20 秒解压，之后正常运行。重新打包双击 `packaging\build_onefile.bat`，或运行 `python -m PyInstaller --noconfirm --distpath dist --workpath build/pyinstaller-onefile packaging/BOX3Console-onefile.spec`；图标源 `packaging/box3.ico`。旧的 one-dir 配置保留在 `packaging/BOX3Console.spec`（`build_exe.bat`），仅供调试。
- 运行参数：`--tray` 强制启用托盘、`--no-tray` 关闭托盘、`--no-browser` 只起服务不弹窗口、`--silent` 完全静默启动（不弹窗口、二次启动也不唤回窗口，开机自启使用）、`--port 8765` 指定端口、`--dev` 前端调试、`--update-repo owner/repo` 指定自动更新仓库、`--multi` 允许同时运行多个实例（调试用）；默认自动启用托盘并打开 Chrome/Edge 应用窗口（登录后自动启动场景除外）。
- **单实例**（v1.5.1）：后端启动时用 Windows 命名互斥量（`Local\BOX3Console.SingleInstance`）保证同一用户会话只运行一份；**重复双击 EXE / 快捷方式不会再启动第二套服务和第二个托盘图标**，而是读取 `hub.port` 找到正在运行的实例并唤回它的控制台窗口后自行退出（约 4 秒）。源码调试可加 `--multi` 或设环境变量 `BOX3_ALLOW_MULTI=1`。
- **系统托盘小图标**：启动后任务栏右下角出现青色六边形 BOX3 图标（`pc/desktop.py`，pystray + pywin32）。**左键单击 / 双击图标即唤出控制台窗口**（pystray 默认菜单项），右键为菜单：「打开控制台」「隐藏控制台到托盘」「**开机自动启动**（带勾选状态）」「打开数据目录」「版本」「退出」。隐藏窗口后服务与设备链路照常运行，监控推送、签到、语音识别不受影响。v1.5.1 修复：托盘唤回只匹配标题以 `BOX3 桌面助手` 开头的控制台窗口（不再误伤标题里带 BOX3 的普通浏览器窗口），隐藏/最小化/被关掉的窗口都能恢复并置前；连续多次点击（4 秒防抖）只会得到一个窗口，不会越点越多。**v1.5.3**：启动或再次打开控制台时先复用已有窗口并把残留的重复/僵尸窗口（旧实例遗留、黑屏窗口）**直接关闭**，只保留一个；同一实例重复打开（改名/重启）也不会再堆积窗口。
- **点关闭按钮 = 最小化到托盘**（v1.4.0 起）：控制台是 Chrome/Edge `--app` 无边框窗口，网页无法阻止系统级 `WM_CLOSE`，所以后端用 `desktop.start_close_watch()` 监视窗口句柄、前端 `beforeunload` 用 `sendBeacon` 打快速提示；窗口消失后自动确保托盘常驻并弹一次气泡「点右下角小图标恢复」，后台服务、串口链路与息屏调度全部继续运行。只有顶栏「退出」按钮或托盘「退出」才是真正结束进程（`STATE.exiting=True` 会抑制误提示）。窗口被 X 关掉后再点托盘图标会重新打开一份控制台窗口。
- **开机自启**（v1.5.1 起在**设备概览页**也有开关）：三种入口——①「设备概览」页右侧「**桌面与开机自启**」卡片里的开关（同时显示托盘状态与启动命令，已开启/已关闭状态一目了然，仅 Windows 可用）；② 侧边栏底部 4 个小图标中的第 1 个「电源」按钮（点亮=已开启）；③ 托盘右键「开机自动启动」。**v1.7.2 起单文件 EXE 改用任务计划程序**：EXE 带 `requireAdministrator` 清单（LHM/PawnIO 传感器助手需要管理员），Windows 登录时无法自动提权注册表 Run 项（v1.6.0 起旧机制实际静默失效），所以改为创建计划任务 `BOX3Console`（当前用户、登录触发延迟 5 秒、`RunLevel=HighestAvailable` 最高权限、不限运行时长、电池不限制、失败 1 分钟后重试最多 3 次），命令为 `"<EXE 路径>" --tray --no-browser --silent`，登录后**静默驻托盘、不弹窗、不弹 UAC**；旧版遗留的 HKCU `Run\BOX3Console` 项会在新版启动时自动迁移为计划任务并清理。源码运行（`pythonw.exe pc/box3_hub_gui.py`）仍使用 `HKCU\Software\Microsoft\Windows\CurrentVersion\Run` 的 `BOX3Console` 值（命令 `pythonw.exe pc/box3_hub_gui.py --tray --no-browser --silent`）。即使 Windows「重启应用」或快捷方式在登录后 2 分钟内拉起且未带 `--silent`，只要检测到自启项已开启也会强制静默（不弹窗口）。关闭开关即删除计划任务与 Run 值。**默认关闭，首次安装不会自动创建**，需要时手动打开即可。
- **侧边栏底部小图标**：电源（开机自启开关）、向下箭头（最小化到托盘）、文件夹（打开数据目录）、ⓘ（关于 / 版本）；窄窗口（<900 px）下随侧边栏一起收起。
- 新增接口：`GET /api/app`（版本 / 是否 EXE / 托盘状态 / 自启状态 / 数据目录 / exe 路径）、`POST /api/autostart {"enabled":true|false}`、`POST /api/tray {"action":"hide|show|open|quit"}`、`POST /api/open {"target":"data"}`、`POST /api/window/closing`（关闭到托盘提示）。
- EXE 版数据目录为 `%LOCALAPPDATA%\BOX3Console`（缓存 / 上传 / 录音 / 浏览器 profile），源码版仍为 `pc\.cache` 与 `pc\recordings`；`PROJECT_ROOT` 会从 EXE 所在目录**逐级向上查找 `firmware/main/`**，因此把 EXE 放在项目 `dist/` 下时「固件与烧录」页仍能读取源码（需本机 ESP-IDF），拷到别处独立运行时该功能自动不可用，其余功能不受影响。

### 息屏设置（时间段 / 星期周期 / 中国节假日）

控制台新增第 6 个页签「**息屏设置**」（`pc/screen_schedule.py` + `pc/gui/src/components/ScreenTab.vue`）。调度线程每 5 秒评估一次本机时间，状态翻转时按所选目标下发：设备屏幕用串口 `SLEEP 0|1` 关/开 AW9523B 背光（**需固件 v1.5.16+**），电脑显示器用 Windows `WM_SYSCOMMAND/SC_MONITORPOWER` 广播，可只关其中一个或两者都关。

| 维度 | 支持内容 |
| --- | --- |
| 时间段 | 最多 8 段，任意 `HH:MM` 起止；`start > end` 自动按**跨夜**处理，凌晨段归属「开始那一天」的星期 |
| 星期周期 | 周一～周日任意勾选（全周 / 工作日 / 仅周末 快捷按钮），每个时间段按所选星期生效 |
| 中国节假日 | 三种策略：节假日全天息屏（默认）/ 全天亮屏 / 忽略节假日；调休补班日按工作日处理（含跨夜段） |
| 手动维护 | 自定义全天休息日、补班 / 强制上班日，支持日期选择器与 `YYYY-MM-DD` 列表批量粘贴导入 |
| 临时控制 | 立即息屏 60 分钟 / 立即唤醒 60 分钟 / 恢复自动；设备被按键或触摸唤醒后有可配的豁免期（默认 30 分钟） |
| 状态预览 | 当前应息屏/亮屏及原因、今日日期类型、下次切换时刻、未来 7 天每日息屏时长条形图 |

**节假日数据不用每年改代码**：内置国务院办公厅 2025 / 2026 / 2027 年放假调休表作为离线兜底，另外默认从 [holiday-cn](https://github.com/NateScarlet/holiday-cn) 的 `https://cdn.jsdelivr.net/gh/NateScarlet/holiday-cn@master/{year}.json` 自动采集（含放假日 `isOffDay=true` 与调休补班日 `isOffDay=false`，并附国务院通知原文链接）。每天自动检查一次「今年 + 明年」，也可点「立即同步」；失败自动依次尝试 fastly.jsdelivr / GitHub Raw 镜像。数据源 URL 模板可在设置页自定义（必须含 `{year}`），抓取结果按年份整年覆盖内置数据并缓存到数据目录 `holiday_cn_cache.json`，断网时照常使用已缓存 / 内置数据。配置文件为数据目录下的 `screen_schedule.json`（源码运行为 `pc/screen_schedule.json`，两者均不入库）。

新增接口：`GET /api/screen`（配置 / 判定 / 日历 / 预览 / 同步状态）、`GET /api/screen/calendar?year=`、`POST /api/screen/config`、`POST /api/screen/apply {"action":"sleep|wake|auto"}`、`POST /api/screen/sync {"years":[..]}`；`/api/state` 里带轻量 `screen` 字段供侧边栏角标显示。

### 自动更新（版本更新页 + GitHub Releases）

控制台第 7 个页签「**版本更新**」（`pc/updater.py` + `pc/gui/src/components/UpdateTab.vue`）负责“**先更新 PC，再提示刷写设备固件**”。只依赖 Python 标准库，单文件 EXE 里直接可用。

**更新流程**

1. **检查**：启动约 8 秒后自动检查一次，之后每 6 小时检查（可在页面关闭“自动检查”）；也可随时点「检查更新」。请求 `GET https://api.github.com/repos/<owner>/<repo>/releases/latest`（可改 `api_base` 走镜像 / 代理 / GitHub Enterprise），取 tag 里的版本号与控制台版本 `APP_VERSION` 做数字比较。
2. **下载 PC**：Release 里必须有资产 `BOX3Console.exe`。下载到数据目录 `update\BOX3Console.exe.new`（带进度条），先按 `update.json` 里给出的 SHA-256（没有清单时回退用 GitHub API 的 `digest`）和文件大小校验，通过后才允许更新。
3. **替换并重启 PC**：点「立即更新并重启」后，后端写一个 PowerShell 脚本 `update\apply_update.ps1` 并脱离当前进程启动它；脚本等旧进程退出 → `Move-Item` 覆盖原 EXE（失败重试）→ 带原命令行参数重新启动新 EXE（最多重试 3 次，并检查进程没有弹出 `Error` 对话框）→ 把过程写入 `update\apply.log` → 删除自身。启动子进程前会清理 PyInstaller 注入的环境变量（`_MEIPASS` / `_PYI_*` 与 `PATH` 里的 `_MEIxxx` 目录），避免新实例加载 Python DLL 失败。前端轮询到 `/api/app` 的版本号变化后自动刷新页面。数据目录（`%LOCALAPPDATA%\BOX3Console`：录音、缓存、配置）不受影响。
4. **再更新固件**：同一 Release 里如带 `box3_pc_monitor.bin`（应用固件，烧录地址 `0x10000`），页面会显示“新固件 vX.Y.Z”。当它比**设备当前固件**（或本地源码 `firmware/CMakeLists.txt` 版本）新时，高亮提示「设备固件有更新」。点「下载并烧录」：下载到 `firmware\box3_pc_monitor_<版本>.bin` 并校验 SHA-256 → 自动断开当前链路 → 用 **EXE 内置的 esptool**（`BOX3Console.exe --esptool -m esptool write_flash 0x10000 <bin>`，源码运行时为 `python -m esptool`）经 **USB 串口** 烧录 → 完成后自动重连并刷新版本。设备烧录始终走 USB 数据线（WiFi 连接时会提示插好数据线），不需要安装 ESP-IDF。也可点「重新烧录」对已下载的固件再次烧录。

**更新源设置**

- 默认仓库常量 `DEFAULT_REPO` 在 `pc/updater.py` 里，当前为 **`WanYiFeng/box3-pc-monitor`**（可改成自己的仓库）；用户也可在「更新源设置」里覆盖，或用环境变量 `BOX3_UPDATE_REPO`、启动参数 `--update-repo owner/repo`。
- 页面里填 `owner/repo` 或直接粘贴 GitHub 仓库链接均可（自动规范化），保存到数据目录 `update_config.json`（源码运行是 `pc/update_config.json`，均不入库）；`api_base` 默认 `https://api.github.com`（环境变量 `BOX3_UPDATE_API` 可覆盖）。
- 未配置仓库时页面给出提示，不发起任何网络请求。

**新增接口**

| 接口 | 说明 |
| --- | --- |
| `GET /api/update` | 更新状态快照：当前版本 / 最新版本 / 更新说明 / 是否有 PC 更新或固件更新 / 下载与烧录进度 / 错误信息 |
| `POST /api/update/config` | 保存更新源：`{"repo":"owner/repo","api_base":"…","auto_check":true,"check":true}`（`check=true` 保存后立即检查） |
| `POST /api/update/check` | 立即检查最新 Release |
| `POST /api/update/download` | 下载 `BOX3Console.exe`（阻塞到开始下载，进度轮询 `/api/update`） |
| `POST /api/update/apply` | 校验已下载的 EXE → 启动替换脚本并退出当前进程 |
| `POST /api/update/firmware` | 下载 `box3_pc_monitor.bin`（`{"blocking":true}` 可等待完成） |
| `POST /api/update/flash_firmware` | 用已下载固件烧录设备（`{"force":true}` 忽略版本比较，`{"bin_path":"…"}` 指定其它 bin） |

**发布一个版本（GitHub Actions 自动出包）**

仓库已带 [`.github/workflows/release.yml`](.github/workflows/release.yml)：推送 `v*` 标签即自动构建并发布 Release。

```bash
# 1) 改版本号：pc/box3_hub_gui.py 的 APP_VERSION、firmware/CMakeLists.txt 的 project(VERSION x.y.z)
git commit -am "release v1.6.0"
git tag v1.6.0
git push origin main v1.6.0
```

流水线包含 3 个 job：`firmware`（容器 `espressif/idf:v6.1` 里 `idf.py set-target esp32s3 && idf.py build`，产出 `box3_pc_monitor.bin`）、`console`（`windows-latest` 上 `npm ci && npm run build`、`pip install -r pc/requirements.txt pyinstaller`、用 one-file spec 打包 `BOX3Console.exe`）、`release`（生成 `update.json`：`{version, tag, firmware, assets:{exe:{name,size,sha256}, firmware:{…}}}`，用 `softprops/action-gh-release@v2` 发布 Release 并附上三个资产：`BOX3Console.exe`、`box3_pc_monitor.bin`、`update.json`）。已安装的旧版控制台在下一次自动检查（≤6 小时，或手动点检查）时收到提示。

> 注意：① 更新源读取的是仓库 **Releases**，与仓库代码是否公开无关，但仓库需公开（或给 API 配 token）才能匿名访问；GitHub API 未认证时每个 IP 每小时限 60 次，个人使用足够，多人共用一个出口 IP 时可把 `api_base` 换成自建代理。② EXE 尚未做代码签名，SmartScreen 首次运行可能提示“未知发布者”；更新文件只从你配置的仓库下载并校验 SHA-256。③ 从源码运行时没有“替换 EXE”对象：「立即更新并重启」不可用（只提示版本），但**设备固件下载与烧录**照常可用。

### 连接方式：WiFi 优先，串口兜底

| 模式 | 行为 | 适合场景 |
| --- | --- | --- |
| **自动**（默认） | 先 UDP 发现 / 经 WiFi 连（TCP 8266），失败再回退 USB 串口 | 日常使用，拔掉数据线也能监控 |
| **仅 WiFi** | 只尝试 WiFi，发现不了设备就提示 | 设备固定在远处、只供电 |
| **仅 USB 串口** | 只走 COMx | 无 WiFi 环境、烧录调试 |

- 在控制台「无线网络」页（或概览页）切换连接方式；也可以直接点「发现设备」→ 选中一台 →「经 WiFi 连接」，或手动输入设备 IP。
- **串口和 WiFi 使用完全相同的按行协议**，设备会自动把回复发给最近活跃的那条链路。
- 设备 **同一时刻只保留一个 TCP 客户端**：新的客户端连上会替换掉旧的（控制台开着时再用 `pcmon.py --wifi` 连会互相挤掉对方，属于预期行为）。
- 设备只要**持续收到电脑端任意一行协议数据**（遥测 JSON，或 PING / WIFI / 翻页 / 截图请求等）就认为仍“已连接”，**6 秒内一行都没收到**才回到等待页（v1.5.17 起；此前仅统计遥测 JSON 且超时 3.5 秒，控制台暂停推送或截图卡顿时容易误判断链）。等待页会显示当前 WiFi 名称与 IP，并提示打开控制台。

### 为什么设备一直提示“等待电脑连接”？

1. 必须保持电脑端程序（`start_hub_gui.bat` / 控制台窗口 / `pcmon.py`）正在运行；只给板子通电不会进入监控页。
2. 设备屏幕提示分几种情况：
   - **“尚未连接无线网络 / 点击屏幕，选择 WiFi 并输入密码”**：设备没配网，请按下一节在屏幕上配网，或用蓝牙配网。
   - **“正在连接无线网络”**：正在连路由器，稍等；长时间失败会显示“连接无线网络失败 + 原因”。
   - **“等待电脑连接 / WiFi xxx / IP x.x.x.x / 请打开电脑端 BOX3 控制台”**：设备已联网，缺的是电脑端在推送数据 —— 检查控制台是否在运行、连接方式是否为「自动/仅 WiFi」、电脑与设备是否在同一网段。
3. 控制台「设备概览」的连接与设备信息会显示当前链路（`WiFi 局域网 TCP 8266` 或 `USB 串口 COMx`）、`tr=usb|tcp` 徽标、设备 IP 与 WiFi 信号；「运行日志」会记录连接 / 重连 / 失败原因。
4. 确认推送开关（电脑监控页）没有被手动关闭。
5. 运行日志除显示在控制台「运行日志」外，还会追加到 `%LOCALAPPDATA%\BOX3Console\console.log`（超过 1 MB 轮转为 `.1`），偶发断链后可直接翻文件看「设备连接已断开（原因）/ 设备 N 秒无响应 / 截图数据中断」等记录。

### 设备端 WiFi 配网（屏幕操作）

1. 按一下设备屏幕任意位置进入 **「无线网络」** 页（首次未配网开机会自动进入；也可滑动/点顶栏第 4 个小条进入）。
2. 点 **「刷新」** 扫描周边 2.4G WiFi（最多显示 12 个，按信号从强到弱，4 个一页，用 `<` `>` 翻页；带锁图标的是加密网络）。列表页底部会显示“电脑蓝牙配网设备名 BOX3-XXXX”。
3. 点选要连的 WiFi：
   - 加密网络 → 弹出屏幕键盘输入密码（符号/数字/字母三套键盘，Shift 切大小写，删退格，空格，**确定**开始连接，取消返回）；密码框顶部提示“至少 8 位”。
   - 开放网络 → 直接开始连接。
4. 连接中：显示“正在连接…”与“等待路由器分配地址”；成功显示绿勾“已连接 IP …”，约 0.9 s 后**自动回到电脑监控页**；失败显示红叉与中文原因（如“密码错误”“找不到该网络”“连接超时”），**点击屏幕返回列表重新选择**。
5. 列表页的 **「忘记网络」**（仅已保存凭据时出现）会清除设备保存的 WiFi 与密码，下次开机不再自动连接。
6. 连接成功后凭据写入 NVS（命名空间 `box3net`），**下次上电自动重连**，约 3–8 秒连上并回到等待/监控页；更换路由器或密码后需要重新配网。

> 设备只支持 **2.4 GHz** WiFi（ESP32-S3 不支持 5 GHz），路由器若开启了双频合一且 5G 信号更强，建议为 2.4G 单独命名或靠近设备。

### 电脑蓝牙（BLE）配网

设备开机后会用 GAP 名 **`BOX3-XXXX`** 广播 BLE（`XXXX` 为 WiFi STA MAC 后两字节，例如本机 `BOX3-BDFC`，MAC `30:ED:A0:AA:BD:FE`）。电脑通过 GATT 写入 WiFi 凭据后，设备立刻连接并把结果写回状态特征。

**GATT 服务与特征**（128-bit UUID，Base `8e9a000x-6b7c-4d8e-9f10-626f78337072`）：

| 名称 | UUID | 属性 | 内容 / 作用 |
| --- | --- | --- | --- |
| Service | `8e9a0001-6b7c-4d8e-9f10-626f78337072` | — | BLE 配网服务 |
| INFO | `8e9a0002-6b7c-4d8e-9f10-626f78337072` | Read | `{"name":"BOX3-BDFC","fw":"1.5.12","st":"noconf\|connecting\|connected\|failed","ssid":"","ip":"0.0.0.0","rssi":0,"rsn":0,"sc":0,"ble":1}` |
| CTRL | `8e9a0003-6b7c-4d8e-9f10-626f78337072` | Write | ASCII `SCAN`（开始扫描 WiFi）/ `FORGET`（忘记已保存网络） |
| SCAN | `8e9a0004-6b7c-4d8e-9f10-626f78337072` | Read | `{"sc":0\|1,"l":[["SSID",rssi,secure],…]}`（`sc=1` 表示仍在扫描；最多 8 个，SSID 截断到 14 字节且不切断 UTF-8） |
| CRED | `8e9a0005-6b7c-4d8e-9f10-626f78337072` | Write | `{"ssid":"…","pass":"…"}` → 设备保存并立即连接，写回 `true` |

**控制台操作**：「无线网络」页 → 右列「蓝牙配网」→ ① 点「扫描蓝牙设备」，选择名字以 `BOX3-` 开头的设备；② 点「读取设备周边 WiFi」（或直接手输 SSID），在列表里点选；③ 输入密码（可点「显示」查看）→ 点「开始蓝牙配网」。界面会依次显示 5 个阶段：**搜索设备 → 连接蓝牙 → 写入凭据 → 设备联网 → 完成**，失败时给出中文原因（如“连接 WIFI_INFO 失败: 密码错误 (rsn=15)”）。配网成功后控制台会自动切到 WiFi 链路。

**命令行**（`pc/box3_ble.py`，同样依赖 `bleak`）：

```powershell
python pc\box3_ble.py scan                       # 扫描周边的 BOX3-* BLE 设备
python pc\box3_ble.py info                       # 读取 WiFi 状态（INFO 特征）
python pc\box3_ble.py aps                        # 让设备扫描周边 WiFi 并列出（附带信号强度）
python pc\box3_ble.py prov --ssid WIFI_INFO --pass ww123456ww   # 写入凭据并等待连接结果
python pc\box3_ble.py forget                     # 清除设备已保存的 WiFi
# 多台设备时用 --address <MAC> 指定，例如 --address 30:ED:A0:AA:BD:FE
```

**控制台 REST 接口**（供脚本或二次开发）：

| 接口 | 说明 |
| --- | --- |
| `POST /api/connect {"kind":"auto\|wifi\|serial","host":"192.168.100.118"}` | 按指定方式连接（`host` 可省略，省略时自动发现） |
| `POST /api/mode {"mode":"auto\|wifi\|serial","host":""}` | 仅切换连接方式偏好 |
| `POST /api/discover {"timeout":1.5}` | UDP 广播发现局域网内已联网的 BOX3 |
| `POST /api/wifi/scan` / `POST /api/wifi/query` | 让设备重新扫描 WiFi / 立即刷新 WiFi 状态 |
| `POST /api/ble/scan` | 扫描周边 BOX3 BLE 设备 |
| `POST /api/ble/aps {"address":"30:ED:A0:AA:BD:FE"}` | 经 BLE 让设备扫描周边 WiFi |
| `POST /api/ble/provision {"address":"…","ssid":"…","pass":"…"}` | 经 BLE 写入 WiFi 凭据并等待结果 |
| `POST /api/ble/forget {"address":"…"}` | 经 BLE 清除设备 WiFi |

### 局域网发现协议（UDP 8267）

- 电脑向 `255.255.255.255:8267` 及各网卡广播地址发送 ASCII `BOX3_DISCOVER`（可带任意内容，设备用 `strstr` 匹配）。
- 设备回：`BOX3_HERE name=BOX3-BDFC fw=1.5.12 ip=192.168.100.118 port=8266 proto=1`。
- 设备联网后即可被 `pcmon.py --discover`、控制台「发现设备」、`discover_boxes()` 发现；未联网时只在 USB 串口上工作。

### 无线通信协议（TCP 8266）

设备联网后监听 TCP 8266，**与 USB 串口完全相同**的行协议 + 二进制帧（`SHOT` 回传帧缓冲、`AUDIO` 回传 PCM）。差异只在两点：

- `PONG` / `VER` / `WIFI` 回复里的 `tr=usb|tcp` 指明当前活跃链路；`VER` 带 `net=wifi+ble`。
- 回复按“最近收到数据的链路”回发：电脑端通过 WiFi 发指令，回复就走 WiFi；通过串口发就走串口。

### 前端开发与跨平台说明

- 前端位于 `pc/gui/`：Vue 3 `<script setup>` 单页应用，无路由依赖（`#overview` / `#wifi` / `#monitor` / `#voice` / `#doubao_voice` / `#wb` / `#db` / `#screen` / `#update` / `#firmware` 可直接定位页签），Vite 构建。侧边栏页签的显示与顺序由控制台设置 `tab_order` / `tab_hidden` 决定（默认全部显示、按上述顺序），可在界面「编排」弹窗中自定义。
- 开发模式：`cd pc\gui && npm run dev`，另开终端 `python pc\box3_hub_gui.py --dev --no-browser`（后端会把根路径重定向到 Vite 5173 并代理 `/api`）。
- 后端是纯标准库 HTTP 服务（`ThreadingHTTPServer`），除 Windows 专用的语音窗口注入（pywin32）与 WorkBuddy 客户端路径外，串口、WiFi TCP/UDP、BLE（bleak）、资源采集、离线识别、HTTP 接口均为跨平台 Python 实现；Electron 外壳支持 Windows / macOS / Linux（`pc/start_hub_gui.sh` 为非 Windows 启动脚本）。
- **平台自动切换（控制台 v1.7.4）**：后端 `pc/platform_compat.py` 按 `sys.platform` 生成 `capabilities`（通过 `/api/state`、`/api/app` 下发），前端按 `capabilities.tabs` 自动裁剪侧边栏页签与更新横幅；Linux 自动加载 `pc/desktop_linux.py` + `pc/sensors_linux.py`，Windows 保持原有 `desktop.py` + LHM/AIDA64 完整功能。
- 环境变量：`BOX3_PYTHON` 指定 Electron 启动后台用的 Python；`BOX3_IDF_PROFILE` 指定 ESP-IDF 的 PowerShell 配置；`BOX3_BROWSER` 指定浏览器路径。

### Ubuntu（22.04 / 24.04 / 26.04）监控模式

> 完整部署文档（含无桌面 Ubuntu Server、systemd 自启、SSH 隧道远程访问、传感器权限、排查与卸载）：**[docs/UBUNTU.md](docs/UBUNTU.md)**。

Ubuntu 上只做**电脑监控 + 设备连接/控制**，不需要 Node/Electron、不需要 Windows 专用依赖；**有桌面 / 无桌面（Server）均支持**，Windows 版功能不受影响：

```bash
# 1) 依赖（USB 串口访问需要 dialout 组，重新登录后生效）
sudo apt update && sudo apt install -y python3 python3-pip python3-venv
sudo usermod -aG dialout "$USER"
python3 -m venv .venv && . .venv/bin/activate
pip install -r pc/requirements-linux.txt

# 2) 启动（自动打开默认浏览器；后台运行可加 --no-browser --silent）
./pc/start_hub_gui.sh
# 或：python3 pc/box3_hub_gui.py --no-browser --silent --port 8765
# 浏览器访问 http://127.0.0.1:8765/
```

- **无桌面 Ubuntu Server（headless）**：后端是纯 Python HTTP 服务，无显示服务或没有桌面会话标记（`DISPLAY`/`WAYLAND_DISPLAY` + `XDG_CURRENT_DESKTOP`/`DESKTOP_SESSION`，可用 `BOX3_HEADLESS=1/0` 强制覆盖）时自动识别为 headless——不尝试打开浏览器、控制台用 SSH 隧道访问（`ssh -L 8765:127.0.0.1:8765 user@服务器IP` 后浏览器打开 `http://127.0.0.1:8765/`）；如需局域网直接访问可加 `--host 0.0.0.0`（无登录鉴权，仅限可信内网 + 防火墙）；自启自动改用 systemd 用户服务 `~/.config/systemd/user/box3-console.service`，执行一次 `sudo loginctl enable-linger $USER` 即可开机未登录也自动启动。
- **自动切换**：启动时自动识别系统；Ubuntu 只显示「设备概览 / 无线网络 / 电脑监控」三个页签，其余 Windows 专用页签（语音助手、签腾讯、豆包签到、息屏设置、版本更新、固件烧录）自动隐藏并在后端接口层拒绝调用；Windows 仍显示全部 10 个页签。
- **设备连接**：USB 串口 `/dev/ttyACM0`（ESP32-S3 内置 USB CDC，可在概览页选择或自动识别），或 WiFi TCP 8266 / UDP 8267 发现；设备端固件与 Windows 完全共用，无需重新烧录。
- **数据目录**：遵循 XDG，日志/缓存/截图在 `~/.local/share/box3-console/`（不污染 git 工作区）；`start_hub_gui.sh` 已固定 Linux 走 Python 后端（监控模式不依赖 Electron）。
- **开机自启**：桌面版写 `~/.config/autostart/box3-console.desktop`（登录 Ubuntu 桌面后后台启动监控服务）；无桌面版写 systemd 用户服务 `~/.config/systemd/user/box3-console.service`（开启 linger 后开机即启动），通过浏览器访问控制台；关闭即删除对应配置。
- **传感器**：CPU 温度读 `/sys/class/hwmon`（`coretemp` Intel / `k10temp`、`zenpower` AMD，优先 `Package` / `Tdie`，回退 `thermal_zone` 的 `x86_pkg_temp`）；内存温度读 `spd5118`（DDR5 SPD）/ `jc42`；CPU 功耗读 `/sys/class/powercap` 的 `intel-rapl*` `energy_uj` 差分（兼容新旧内核目录布局与计数器回绕），回退 `amd_energy` hwmon 或 CPU hwmon 的 `power*_average`；GPU 利用率/温度/显存/功耗沿用 NVML（`nvidia-ml-py`），与 Windows 相同。没有对应硬件或读不到时该项显示 `--`，不影响其它监控。
- **RAPL 权限提示**：部分 Ubuntu 版本把 `energy_uj` 权限收紧为 root-only（日志无报错，只是 CPU 功耗显示 `--`）。可选放开（重启失效）：`sudo chmod a+r /sys/class/powercap/intel-rapl*/energy_uj /sys/class/powercap/intel-rapl/*/energy_uj 2>/dev/null`；或写 udev 规则 `/etc/udev/rules.d/99-box3-rapl.rules`：`SUBSYSTEM=="powercap", ACTION=="add", RUN+="/bin/sh -c 'chmod a+r /sys%p/energy_uj /sys%p/max_energy_range_uj 2>/dev/null'"`，然后 `sudo udevadm control --reload-rules && sudo udevadm trigger`。
- **单实例**：`~/.local/share/box3-console/.hub.lock`（flock），重复启动只会唤回已运行实例，不会起第二个服务。

## 设备端按键与触摸

| 按键 / 操作 | 功能 |
| --- | --- |
| **K2**（AW9523B `P0_1`） | **上一页**（向左翻一页，环形：电脑监控 → 硬盘 → 无线网络 → 豆包签到 → 签腾讯 → 豆包语音助手 → 腾讯语音助手 → 电脑监控） |
| **K1**（AW9523B `P0_0`） | **语音录音键**：当前在「豆包语音助手」页时，按一下开始录音、再按一下结束并识别发送到**豆包工作**；在其余任何页面（包括腾讯语音助手页、监控页等）按一下 = 自动跳到「腾讯语音助手」并开始录音，再按一下结束并发送到 **WorkBuddy**。识别中按下仅切回发起本次录音的语音页；最长 60 s 自动结束；录音中翻到其他页面会作废本次录音 |
| **K0**（GPIO0 / BOOT 键） | **下一页**（向右翻一页，环形：电脑监控 → 腾讯语音助手 → 豆包语音助手 → 签腾讯 → 豆包签到 → 无线网络 → 硬盘 → 电脑监控，与 K2 相反） |
| **RES** | **硬件复位键（初始化 / 复位引脚，直接接芯片复位脚）**，软件无法拦截也不可自定义功能，保持预留、不占用 GPIO |
| **触摸 - 左右滑动** | 在屏幕任意位置向左滑 = 下一页，向右滑 = 上一页，七页环形切换（电脑监控 → 腾讯语音助手 → 豆包语音助手 → 签腾讯 → 豆包签到 → 无线网络 → 硬盘 → 电脑监控；在电脑监控页向右滑即进入左侧负一屏「硬盘」）。松手时判定，不会误触发点击 |
| **触摸 - 上下滑动** | 仅在**硬盘**页生效：向上滑 = 下一屏硬盘（每屏 5 块），向下滑 = 上一屏；≤5 块或已在首/末屏时无动作 |
| **触摸 - 点击** | 顶栏七个小色条对应七页（从左到右：硬盘 / 电脑监控 / 腾讯语音助手 / 豆包语音助手 / 签腾讯 / 豆包签到 / 无线网络）；腾讯语音助手 / 豆包语音助手页点任意处 = 开始/停止说话；签腾讯页点任意处或“同步”按钮 = 刷新+签到；豆包签到页点任意处或“同步”按钮 = 刷新额度并签到；等待页点任意处 = 进入无线网络页；无线网络页内按界面按钮操作 |

- 开机 0.9 s 启动画面（“桌面助手”）后进入等待页；**首次未配网会自动打开「无线网络」页**；顶栏右上角固定显示 **WiFi / 串口 / 服务** 三个独立状态图标（扇形信号 / USB 插头 / 显示器，颜色含义见上文），等待页/各页面通用。
- 顶部页签（**7 段，每段 10 px、间距 3 px**，整组居中）：粉色 = 硬盘（负一屏），青色 = 电脑监控，紫色 = 腾讯语音助手，橙色 = 豆包语音助手，绿色 = 签腾讯，蓝色 = 豆包签到，琥珀色 = 无线网络（当前页高亮）。点击命中按 `x / (320/7)` 分 7 段。翻页顺序按 `k_page_ring`（监控 → 腾讯语音 → 豆包语音 → 签腾讯 → 豆包 → 无线 → 硬盘 → 监控）。
- 板载红蓝双色 LED（AW9523B P1_1 红 / P1_2 蓝）**默认保持熄灭**（`main.c` 的 `CONN_LED_ENABLE` 为 0，原“电脑端在线亮蓝灯”已关闭）；板上另有一颗硬件 PWR 电源蓝灯，上电常亮，不受软件控制。背光在首帧画面刷出后才点亮。
- 开机 1.2 s 内屏蔽按键/触摸轮询，并忽略开机前已按下的键与触摸，避免上电瞬间误触发。

## 语音识别模型

`pc\models\` 已放置 `sherpa-onnx-paraformer-zh-small-2024-03-09`（`model.int8.onnx` + `tokens.txt`，约 78 MB），**该模型随仓库一并提交**（MIT 仓库内的第三方 Apache-2.0 模型，保留原许可）；单文件 EXE 也已内嵌，无需另外下载。若要重新获取原始模型：

```
https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/sherpa-onnx-paraformer-zh-small-2024-03-09.tar.bz2
```

解压到 `pc\models\` 下（目录名含 `paraformer`，`tokens.txt` 与 `*.onnx` 同级）后重新打包 EXE 即可。也支持 SenseVoice（目录名含 `sense-voice`，自动识别）。没有模型时控制台语音页会显示“未找到模型”，设备仍可录音但识别会提示错误，其他功能不受影响。

## 命令行参数（pcmon.py，可选）

| 参数 | 说明 |
| --- | --- |
| `--port COM11` | 手动指定串口（默认自动识别） |
| `--wifi 192.168.100.118` | 通过局域网 WiFi（TCP 8266）连接设备 |
| `--discover [--timeout 1.5]` | UDP 广播发现已联网的 BOX3 并打印（名称 / 固件 / IP / 端口），随后退出 |
| `--interval 0.5` | 资源采样/发送间隔（秒） |
| `--quiet` | 不打印实时状态行 |
| `--no-voice` / `--no-wb` / `--no-db` | 分别禁用语音链路 / 签腾讯（WorkBuddy 积分）/ 豆包签到 |
| `--no-send` | 语音/`--say` 只粘贴到 WorkBuddy 输入框，不自动回车发送 |
| `--no-checkin` | 只查询积分和签到状态，不执行自动签到（对签腾讯与豆包签到同时生效） |
| `--wb-refresh 300` | 后台签腾讯积分自动刷新周期（秒，默认 300s，换日自动触发签到） |
| `--db-refresh 300` | 后台豆包签到自动检查周期（秒，默认 300s，连接建立时另会立即触发一次） |
| `--once` | 打印一条采样 JSON 后退出 |
| `--list` | 列出 ESP32-S3 候选串口 |
| `--screenshot out.png` | 让板子回传当前帧缓冲并保存为 PNG（配合 `--wifi` 可无线截图） |
| `--snap out.png [--snap-after 3]` | 边推数据边在 N 秒后截图退出 |
| `--samples N` | 推送 N 个样本后退出（测试用） |
| `--wb-test` | 查询 WorkBuddy 积分/签到并打印 JSON 后退出 |
| `--db-test` | 查询豆包工作签到/额度并打印 JSON 后退出（配合 `--no-checkin` 只看状态不签到） |
| `--say "文字"` | 测试：把文字注入 WorkBuddy 当前会话并发送（配合 `--no-send` 只粘贴） |
| `--asr-test file.wav` | 测试：离线识别一个 16 kHz 单声道 16-bit WAV |

> 注意：控制台若正在用 WiFi 连接设备，再运行 `pcmon.py --wifi` 会顶掉控制台的 TCP 连接（设备只保留一个客户端）；调试时先关掉控制台或改用别的设备。

开机自启：控制台 / EXE 版见上文「单文件 EXE / 托盘小图标 / 开机自启 / 版本更新」；纯命令行 `pcmon.py` 仍可用 `Win + R` → `shell:startup` 放 `pc\start_pcmon.bat` 快捷方式。

## WorkBuddy 积分与自动签到

- 接口（经 `pc\wb_oracle\main.js` 借 WorkBuddy 客户端 `versions\<ver>\WorkBuddy-app.exe` 的 Electron 运行时进程内解密登录态后 `fetch`，`ELECTRON_RUN_AS_NODE=1`）：
  - `POST /v2/billing/meter/checkin-activity-status`：活动状态、今日是否已签、连签/累计天数、今日/累计积分
  - `POST /v2/billing/meter/daily-checkin`：每日签到（幂等；重复签到返回 `code 10001` 或「已签」文案，视为已签而非失败）
  - `POST /billing/meter/get-user-resource-summary`（注意**不带** `/v2`）：积分包余额，累加 `Packages[].CycleRemainCapacity / CycleTotalCapacity`
- 触发时机：链路连接建立时（USB 或 WiFi）、点设备“同步”、进入积分页、控制台每 5 分钟定时刷新（可在控制台调整间隔 / 关闭自动签到），以及控制台手动“刷新并签到”。只要今日未签到就自动调用签到接口，因此**每天第一次连上电脑（或跨零点后的下一次刷新）即自动完成当日签到**。
- 屏幕显示（全部为中文）：顶部大卡为剩余积分（39 px 大数字）+ 进度条，右侧竖排「本期已得 +N」与「总额 N」（17 px 粗体 `font_lg` 数值，标签 11 px，互不挤压）；下方两张卡为「连续签到 N 天 / 累计 N 天」（累计天数数字用 17 px `font_lg`，与 16 px 中文等高）与「今日签到 +N / 已签到·待签到」（25 px 粗体 `font_val` 数值）；底部状态行（“今日已签到” / “签到成功 +100” / “登录已过期” / “状态查询失败” 等）+「上次同步 HH:MM:SS」（17 px 数字）与“同步”按钮。
- `wb_oracle_client.py` 已扩展为同时在 `%LOCALAPPDATA%\Programs\WorkBuddy` 和 `C:\Program Files\WorkBuddy`（本机实际位置）下定位客户端运行时，也可用环境变量 `WB_ORACLE_EXE` 显式指定。
- 登录态失效时状态行/控制台会显示“登录已过期”，重新登录 WorkBuddy 客户端后再次同步即可。**v1.5.3 起自动处理**：控制台每 3 秒检查登录态文件（`%LOCALAPPDATA%\CodeBuddyExtension\Data\Public\auth\workbuddy-desktop.info`）的修改时间，一旦变化（客户端刷新令牌 / 重新登录）就自动重新同步积分并推送到设备；查询返回登录失效时自动执行一次「更新登录信息」（最多每 3 分钟一次）：重新读取本地登录态，若令牌过期或无法解密则唤起 WorkBuddy 客户端刷新登录态并等待新令牌（最长 30 秒），成功后立即重新同步。「积分签到」页可查看登录有效期/剩余天数/更新时间，也可手动点「更新登录信息」。接口：`GET /api/wb/login`、`POST /api/wb/login/refresh {"open_client":true}`；相关日志会带上具体原因（如 `OracleLayoutError: oracle 进程异常退出（退出码 N）`），环境类错误显示为「客户端异常」而不再一律提示「登录已过期」。

## 豆包签到（豆包工作）

`pc/doubao_checkin.py` + `pcmon.py` 的 `DbWorker` + 控制台「豆包签到」页 + 固件 `UI_PAGE_DB`，用于每天自动领取**豆包工作（DoubaoWork）**的签到额度（每日 +200，每周一翻倍）。

- **数据来源（无需登录、不改客户端）**：直接读取本机豆包工作客户端（默认 `%LOCALAPPDATA%\DoubaoWork\User Data`）的登录 Cookie；客户端运行时 `Cookies` 文件被独占锁定，因此用 `NtQuerySystemInformation(SystemExtendedHandleInformation)` 枚举 `DoubaoWork.exe` 的句柄，经 `DuplicateHandle` 复制出 `Network\Cookies` 文件句柄读入内存（不关闭、不影响正在运行的客户端）。Cookie 用 `Local State` 里的 `os_crypt.encrypted_key`（DPAPI 解出 32 字节 AES 密钥）做 AES-256-GCM 解密，并剥掉明文前 32 字节的 `SHA256(host)` 前缀；仅保留值全为可打印 ASCII 的 `.doubao.com` 等条目，至少包含 `sessionid/sessionid_ss/sid_tt` 之一，否则报「豆包登录已失效」。
- **检查 / 签到页面**：用本机 Chrome 或 Edge 起一个**无头**临时实例（独立临时 profile，`--headless=new`，约 480×800），通过 CDP `Network.setCookie` 注入解密后的 Cookie、把 UA 覆盖为 `…Chrome/<ver>… SamanthaDoubao/<版本>`，打开 `https://www.doubao.com/pc/agent-explore`（免费用豆包工作页），读取 `[data-reward-code="daily_signin"]` 卡片：出现 `rewarded`/对勾图标且无按钮 = 今日已签；出现 `button.action-*`（「立即签到」）= 今日未签。未签且允许自动签到时，在页面内 `el.click()` 触发官方签到请求（需要页面 SDK 生成的 `a_bogus` 签名，不能自行伪造）；随后回读卡片确认已签并提取「累计获得额度」「每日 +N 额度」。**累计奖励（v1.6.1 起）**：`累计获得额度` 进度条上的里程碑奖励（累计 500 / 2000 / 5000 点 → 额外 +200 / +500 / +1300 额度）**不会**随每日签到自动到账，需点进度条上 `button[data-reward-code="points_milestone_<档位>"]`（可领取时 class 含 `milestoneAvailable`、`aria-disabled="false"`）；签到流程在允许自动签到时（`do_checkin=True`，已签到的刷新也会）顺带逐个点击领取并回读确认按钮变为不可领，日志记 `豆包签到: 领取累计奖励 500 档 (额外领 200 点额度)`，领取后刷新额度页；快照 `status` 在本次只领了累计奖励时为「领取累计奖励 +N」。读完即关闭无头浏览器并删除临时目录。全程不弹出可见窗口、不抢焦点。**额度管理页（v1.5.19 起）**：同一无头实例并行打开第二个标签页 `https://www.doubao.com/member/quota-management`，从 `POST /alice/commerce/sale/subscription/overview/` 的响应体 `data.quota_balance_overview` 解析 `total_remaining_amount`（可用总额度 → `total`）与 `summaries[]`（`title` 为「套餐」「赠送」→ `plan`/`gift`），DOM 文本 `可用额度 / 套餐 / 赠送` 兜底；若本次刚签到成功则刷新额度页重新读取。
- **触发时机（自动）**：控制台启动/设备连接建立（USB 或 WiFi）、后台每 `db_refresh` 秒（默认 300，可在设置中 30–3600 调整或关闭 `auto_db`）、设备端进入豆包签到页或点「同步」/ 在豆包页按 K0、控制台「刷新额度并签到」/「仅刷新状态」。今日未签就自动签，已签则只刷新额度；`auto_db_checkin` 控制是否自动签，`--no-checkin` 对签腾讯与豆包签到同时生效。
- **协议**：设备 → 电脑 `DB_REQ`（请求刷新，进入页面/点同步/连接建立时发出）；电脑 → 设备 `DB_BUSY`（正在查询，UI 转圈）与 `DB {json}`（`ok,valid,today,checked,daily,earned,total,plan,gift,status,upd`：`total` 可用总额度、`plan` 套餐剩余、`gift` 赠送剩余、`earned` 累计获得额度，`status` 为中文短句如「今日已签到」「签到成功 +200」「未找到签到按钮」「豆包登录已过期」「未进入签到页」）。
- **接口**：`POST /api/db/refresh {"checkin": true|false}`（强制刷新；`checkin=true` 未签则签）；`GET /api/db-info` 不单独提供，环境信息随 `/api/state` 的 `db_info` 返回（`installed/running/exe/data_dir/browser/browser_path`）；`/api/settings` 新增 `auto_db`、`auto_db_checkin`、`db_refresh`。
- **依赖**：Python 包 `cryptography`（AES-GCM 解密 Cookie，已加入 `pc/requirements.txt` 与打包 spec）；无头浏览器使用本机已安装的 Chrome 或 Edge（或 `BOX3_DB_BROWSER` 指定路径）。找不到浏览器、未安装豆包工作、登录过期时仅在状态行/控制台显示中文提示，不影响其余功能。
- 实测（2026-12-27）：解密出 34 条可注入 Cookie，无头页面正常加载并识别为「今日已签到」（累计 400 额度、每日 +200）；额度管理页返回可用总额度 2542（套餐 2142 + 赠送 400）；`python pcmon.py --db-test --no-checkin`、控制台 `POST /api/db/refresh` 约 6–7 s 返回 `{ok:1,valid:1,today:1,checked:0,daily:200,earned:400,total:2542,plan:2142,gift:400,status:"今日已签到"}`；真机 v1.5.19 豆包页显示「可用总额度 2542 · 套餐 2142 · 赠送 400 · 累计 400」（`screenshots/41_device_db.png`）。**未签→点击签到**路径已按页面按钮通用匹配实现，但测试当日账号已签，尚未在真实未签状态下端到端验证。

## 语音链路（K1 / 触摸 / 控制台文字测试，双语音助手）

```
ES7210(MIC1) ─I2S 16kHz/16bit单声道─► ESP32-S3 ─USB 或 WiFi(TCP): VOICE_START [doubao] + "AUDIO <n>\n"+PCM 流─► pcmon.py / 控制台后台
    ▲                                                                                       │
    │                                                                 存 WAV → sherpa-onnx Paraformer 离线识别
    │                                                                                       ▼
 BOX3 屏幕状态机 ◄── VOICE_TEXT / VOICE_SENT / VOICE_ERR ── 剪贴板 + 模拟按键注入当前会话
 (腾讯语音助手 → WorkBuddy；豆包语音助手 → 豆包工作 DoubaoWork)
```

- 固件：`K1` 在**豆包语音助手页**（`UI_PAGE_DOUBAO_VOICE = 6`）按下 → 发 `VOICE_START doubao\n` 并把本次录音归属页记为页 6；在其余页面按 K1 → 自动切到**腾讯语音助手页**（`UI_PAGE_VOICE = 1`）并发 `VOICE_START\n`（裸命令保持兼容，代表 WorkBuddy）；两页点击屏幕同样按所在页归属。之后按 100 ms 一帧发送 `AUDIO 3200\n` + 3200 字节 16 kHz s16le 单声道 PCM（每帧 1600 采样），再按一次发 `VOICE_END`；**最多 60 s**（`REC_MAX_SECONDS`）自动结束。**录音中离开发起本次录音的语音页**（滑屏 / 点顶栏 / 按 K2、K0 / `PAGE` 命令切页）会调用 `voice_cancel()`：清空已录 PCM、回到空闲，并发 `VOICE_CANCEL` 通知电脑端丢弃缓冲（不会识别、不会注入）。链路断开自动回到 IDLE。两页共用一份会话状态，但 `ui_set_voice_page()` 记录归属页，另一语音页只显示自己的空闲界面，不会误显示对方的识别结果/错误。
- 电脑端：`VOICE_START`（或 `VOICE_START doubao`）清空缓冲并记录本次目标 `tencent` / `doubao`，收 PCM 存 `pc\recordings\last_voice.wav`；收到 `VOICE_CANCEL` 立即清空缓冲并放弃本次录音（对应控制台语音页回到“待机”）；`VOICE_END` 后检查时长/能量（“说话时间太短” / “没有检测到声音”），离线识别得到文字后先回一条 `VOICE_TEXT <文字>`，然后注入目标客户端：`tencent` 注入 **WorkBuddy**，`doubao` 注入 **豆包工作 DoubaoWork**，成功回 `VOICE_SENT`，失败回 `VOICE_ERR <中文原因>`（如“未找到对话窗口”“无法切换到对话窗口”“未找到豆包工作窗口”“无法切换到豆包工作窗口”）。
- 注入方式（控制台 v1.2.0，v1.7.0 扩展双目标 `inject_to_app(text, target=...)`）：激活对应客户端的主窗口（`Chrome_WidgetWin_1`：`WorkBuddy*` / `DoubaoWork*`，只取有标题的可见窗口——DoubaoWork 另有一个无标题辅助窗口需排除）→ 写剪贴板 → `Ctrl+V` 粘贴到**当前会话** → `Enter` 发送（**不再按 Ctrl+N 新开会话**；控制台“注入后自动按回车发送”关闭或 `--no-send` 时停在粘贴）。会短暂抢占前台焦点。
- 控制台提供两套独立页签与文字测试框：**腾讯语音助手**（`/api/state` 的 `voice`，`POST /api/voice/say {text, auto_send, target:"tencent"}`，发送到 WorkBuddy）与**豆包语音助手**（`doubao_voice`，`target:"doubao"`，发送到豆包工作），不经过麦克风即可验证注入链路；`pcmon.py --say "..." --say-target doubao` 同理。
- 实测（2026-12-28，固件 v1.5.22 + 控制台 v1.7.0）：真机页面 1 / 6 渲染与 7 段页签正常（`screenshots/42~44_device_*voice*.png`）；豆包语音助手页按 K1 → 设备发 `VOICE_START doubao` → 控制台 `doubao_voice` 进入录音 → 再按 K1 结束 → 离线识别 → 注入豆包工作成功（`doubao_voice.state = sent`，设备显示“已发送 / 文字已送入豆包工作当前对话”）；在电脑监控页按 K1 → 跳到腾讯语音助手并开始录音，中途切到豆包页触发 `VOICE_CANCEL` 放弃且未发送；`--say` / `VOICE_START` 解析与目标路由已单测。

## 固件烧录与版本查看

- **控制台烧录（推荐）**：进入“固件与烧录”页签，版本信息卡显示设备固件（`fw` / 编译日期时间 / ESP-IDF / 工程名 / 当前连接方式）与本地源码版本（读取 `firmware/CMakeLists.txt` 的 `project(box3_pc_monitor VERSION x.y.z)`）及比对结果。点击“编译并烧录”“仅烧录现有构建”“仅编译”或上传自定义 `.bin`，后台会先自动断开链路、释放设备，再调用 ESP-IDF 的 `idf.py` / `esptool`，日志实时回显；烧录成功后自动重连设备并刷新版本。**烧录只走 USB 串口**（WiFi 连接时会提示先插好数据线）。
- **在线更新固件**：不想装 ESP-IDF 时，用「版本更新」页下载 GitHub Release 里的 `box3_pc_monitor.bin` 并用 EXE 内置的 esptool 一键烧录（0x10000），见上文[自动更新](#自动更新版本更新页--github-releases)。
- **手动烧录**：

```powershell
. C:\Espressif\tools\Microsoft.v6.1.PowerShell_profile.ps1
cd box3-pc-monitor\firmware
idf.py build
idf.py -p COM11 flash
```

- 固件约 1.3 MB（app 分区 4 MB）。**修改 UI / 字库**：ASCII 字库 `python firmware/tools/gen_fonts.py`（输出 `font_big` 39px / `font_lg` 17px / `font_md` 13px / `font_sm` 11px / `font_val` 25px 粗体数值；11px 常规字体的 `. , : ;` 会被强制补足字距 `adv = xoff + w + 1`，防止小数字小数点与后一位数字粘连）；中文字库 `python firmware/tools/gen_fonts_cjk.py`（Pillow + `C:\Windows\Fonts\simsun.ttc`，16px 1-bit，写入 `fonts_cjk.c`，约 1.1 MB 源码）。`ui.c` 不依赖 ESP-IDF，混排 `draw_mixed()` 按 UTF-8 解码、ASCII 下移 3px 对齐 16px 汉字基线，卡片字幕支持自动换行。
- 内存：前端帧缓冲 ×2（双缓冲）、影子缓冲与截图快照**都已移到 PSRAM**（`heap_caps_aligned_alloc(MALLOC_CAP_SPIRAM)` + `psram_dma_direct`，esp_lcd 走 `SPI_TRANS_DMA_USE_PSRAM` 直读），不占用内部 DMA RAM；当前内部空闲堆约 106 KB、PSRAM 约 7.35 MB（NimBLE 控制器也需要内部 RAM，这是能成功启用蓝牙的前提）。

## 夹具：挂在显示器下方的 SolidWorks 设计

把 BOX3 固定在显示器下边框下方、屏幕正对使用者：主体是一个 **C 形夹（夹在显示器下边框上）+ 下方托架（放 BOX3）**，可滑动后爪 + 手拧螺丝从显示器背面顶紧。**托架整体上移到设备顶与夹具顶齐平**，背板加高到与侧壁、前夹板同高，设备按上后上方不再有凸出的一块；背面只保留麦克风孔与排针窗，摄像头孔已取消（背板封闭）。

![装配预览](screenshots/24_mount_preview.png)

| 侧视（夹持关系） | 三零件装配（本体 / 滑爪 / 手拧螺丝） |
| --- | --- |
| ![侧视](screenshots/25_mount_side.png) | ![装配](screenshots/26_mount_asm.png) |

**坐标约定**（mm）：X 向右、Y 向上、Z 指向使用者；原点 = 显示器下边框下沿、显示器正面。BOX3 按 **65 × 48 × 16** 建模，**设备顶与夹具顶齐平（Y = +14）**，设备占据 **Y −34..+14、Z 8..24**；夹具顶部高出显示器下沿 14 mm，即设备正面最上面 14 mm 会叠在显示器下边框正面（边框下巴 ≥ 14 mm 即可；若下巴更窄，把 `build_body.py` 的 `Y_TOP / WALL_TOP` 和 `JAW_TOP / REAR_TOP` 一起改小后重建）。设备相对尺寸全部以 `Y_TOP` 为基准定义。

**左侧接口窗槽**：三个接口按官方侧视图 + 钢尺实拍复核量取（从设备顶向下）：PH2.0 串口 PORT1（蓝）6.6–17.1、USB-C 电源口 19.8–29.3、PH2.0 串口 PORT2（红）31.5–41.8，深度均距设备背面 3.4–8.0。左侧壁整条 **矩形窗槽 Y −27.6..+9.6（37.2）× Z 10.0..19.0（9.0）**（相对原位置整体上移 1.2 mm），贯穿 3 mm 壁，三接口及插头外壳四周余量 1.0–3.0 mm。

![左侧接口窗槽](screenshots/27_mount_ports.png)

![导轨与前夹板连成一体，滑爪在导轨上滑动、螺丝从凸台顶入](screenshots/28_mount_joint.png)

**背面排针窗**：BOX3 背面靠右（正视右侧）有一排 **2×11、2.54 mm 间距的 IO 排针**（塑座 X +25.6..+30.9，针尖伸出机壳背面约 2 mm）。背板对应位置开矩形通窗 **X 22.8..32.2 × Y −26.0..+8.0（9.4 × 34.0，贯穿 4 mm 背板，Z 4..8）**，针脚四周余量 1.3–3.3 mm，可整排或分行插杜邦 / IDC 母座；`cad/ref/REF_BOX3_65x48x16.SLDPRT` 已带排针塑座与 22 根方针，便于在背视图核对。

![背面排针窗（斜后方视角）](screenshots/29_mount_back_pins.png)
![背面排针窗特写：22 根针脚全部露出，四周留出插头余量](screenshots/30_mount_back_pins_zoom.png)

**背面麦克风孔（摄像头孔已堵上）**：仅保留 **MK1 麦克风 Ø4 mm 通孔（中心 X −11.5、Y −10.6，即距设备顶 24.6，贯穿 4 mm 背板）**，对准直径约 2.6 mm 的拾音圆面，声音可直接传出；原 **GC0308 摄像头 Ø10 孔已取消**，背板该处为完整平面（`cut_back_camera_mic` → `cut_back_mic`，参考设备占位也去掉了镜头筒）。

![背板：排针窗与麦克风孔，摄像头位置已封闭](screenshots/31_mount_back_mic.png)

**底部 TF（microSD）卡槽缺口**：设备底边有一处横向卡槽（槽口宽约 12.7 mm、中心 X −11.0，位于距背面 6.9–8.5 mm 的深度带，即 Z 14.8..16.6）。搁板（Y −38..−34）在对应位置开 **17.0 × 8.0 贯通缺口（X −19.5..−2.5，Z 12.0..20.0）**，TF 卡（11 mm 宽）可垂直插入，手指也能从下方拿取；缺口左右搁板仍与主体连成一体。

![搁板底部的 TF 卡槽缺口（底视图）](screenshots/32_mount_tf_notch.png)

| 件 | 文件 | 关键尺寸（mm） |
| --- | --- | --- |
| 主体（托架 + C 形夹） | `cad/BOX3_MonitorMount_Body.SLDPRT` | 外宽 71.8（腔宽 65.8 = 设备 65 + 每侧 0.4 间隙）。**背板全高** Y −38..+14、厚 4（Z 4..8），开**排针窗** 9.4 × 34.0（X 22.8..32.2，Y −26..+8）与**麦克风孔 Ø4**（X −11.5 / Y −10.6），摄像头孔已取消；**搁板** Y −38..−34（厚 4）开 TF 缺口 17.0 × 8.0（X −19.5..−2.5，Z 12..20）；**前挡边** Z 24.4..26.8（厚 2.4，内面比设备正面 24 退 0.4）、高 4（Y −35..−30）；**左右侧壁** 3 厚、Y −34..+14（顶与设备顶齐平）、Z 4..22，左壁开接口窗槽（矩形无倒角，Y −27.6..+9.6 × Z 10..19，贯穿壁厚 3，整体上移 1.2 mm）；**前夹板** 40 宽 × 22 高（Y −8..14，Z 0..8，贴显示器正面）；**横梁** 30 宽 × 8 高（Y −8..0，Z −41.5..4）；**后壁** 30 × 22（Z −46..−40，比原设计前移 10 mm → 滑槽缩短 10 mm）；**凸台** Ø14（Z −48..−43，中心 Y 6）；**两条导轨** X 12.8..15 / −15..−12.8（内距 **25.6** = 滑爪 25 + 每侧 0.3）、Y −0.5..2.5、Z −41..2，两端并入前夹板/后壁；凸台内 **Ø6.8 底孔**（深 9）+ **螺旋内螺纹 P 1.75**（螺纹段 Z −47.4..−39.5，约 4.5 圈，小径 Ø6.8 / 大径 Ø8.9） |
| 滑动夹爪 | `cad/BOX3_MonitorMount_Jaw.SLDPRT` | 25 × 11.75 × 8 滑块（Y 0.25..12.0，底面比横梁顶 Y=0 抬高 0.25 留间隙）+ Ø9 背压凸台（Z −16..−7，内 Ø7 × 6.5 盲孔承接螺丝光杆）；**接触面 Z=0 已做平**（原 18 × 9 × 1.0 橡胶垫浅槽取消）；宽 25 卡在两导轨之间（25.6） |
| 手拧螺丝 | `cad/BOX3_MonitorMount_Thumbscrew.SLDPRT` | 旋钮 Ø24 × 9（Z −9..0）、圆周 8 个 Ø6.4 指槽（最深处 r 8.3）；**Ø8 螺纹杆**（Z −1..30，螺纹 P 1.75 起点 Z 0.82、长 28.68 ≈ 16.4 圈）+ 前端 **Ø6.5 光杆销**（Z 29..38.5，无螺纹，插入滑爪 Ø7 盲孔）；大径 Ø8 / 小径 Ø6.0 |
| 装配体（三零件） | `cad/BOX3_MonitorMount.SLDASM` | 本体在原点，滑爪 Z = **−18**（贴合 18 mm 边框背面），螺丝轴 Y = 6、Z = **−66**（光杆端 Z −27.5 顶住滑爪盲孔底） |
| 预览装配体（含参考件） | `cad/BOX3_MonitorMount_Preview.SLDASM` | 另含 `cad/ref/REF_BOX3_65x48x16.SLDPRT`（带屏幕浅窗、左侧三个接口凸台、背面 2×11 排针、麦克风拾音罐占位；**无镜头筒**）与 `cad/ref/REF_MonitorBezel_18mm.SLDPRT`（180 × 70 × 18 显示器下边框占位） |

**装夹方式与可适配范围**：前夹板（Z 0..8）贴显示器正面下沿，后壁 + 滑爪夹在显示器背面；把滑爪沿导轨推到贴住显示器背面，再从后面拧手拧螺丝顶紧滑爪凸台（螺丝穿过凸台内螺纹，杆从两条导轨之间伸到滑爪背面）。参考边框 18 mm 时滑爪在 Z −18；**边框厚度约 3–30 mm 都能夹**（下限是旋钮端面不碰到凸台；上限由滑爪凸台顶到后壁前面 Z −40 决定，滑槽缩短 10 mm 后相应减小），改 `cad/build_asm.py` 的 `BEZEL_T` 即可重出对应装配位置（杆长 38.5 mm 保证任意位置都能顶到滑爪盲孔底）。

### PETG 公差与圆角

针对 PETG（FDM）收缩/挤出胀大留的配合间隙：

| 配合面 | 设计间隙 | 说明 |
| --- | --- | --- |
| 托架侧壁 ↔ 设备两侧 | 0.4 / 侧（腔宽 65.8） | 设备 65 宽 |
| 前挡边内面 ↔ 设备正面 | 0.4（挡边内面 Z 24.4，设备正面 Z 24） | 防止正面划伤、便于落位 |
| 导轨内侧面 ↔ 滑爪两侧 | 0.3 / 侧（内距 25.6，滑爪 25） | 滑动配合，不晃不卡 |
| 横梁顶面 ↔ 滑爪底面 | 0.25（滑爪底 Y 0.25，横梁顶 Y 0） | 避免滑爪拖底、摩擦起毛 |
| 内螺纹 ↔ 外螺纹（径向） | 0.4–0.45（内螺纹小径 Ø6.8 / 大径 Ø8.9；螺丝小径 Ø6.0 / 大径 Ø8.0） | 打印件螺纹靠间隙+磨合，不靠过盈 |

外部可触及的棱边都做了小圆角（安全 + 应力释放 + 打印床接触边）：

- **主体**（9 个圆角特征，体积 39126.0 mm³；滑槽缩短 10 mm 后较原 41625.2 减少约 2500 mm³）：R1.5 外框（托架底部四周、四条外竖角、前挡边竖角与顶边、顶部外缘、前夹板/横梁/后壁外缘等 39 条边）；R1.0 托架顶部内缘、侧壁内前角与挡边内角（7 条）；R0.8 凸台外缘 + 凸台/后壁根部（2 条）；R0.5 接口窗槽口（4）、排针窗两侧口（8）、麦克风孔口（2）、导轨内侧顶边（2）；R0.4 螺纹导入孔口（1）。
- **滑爪**（3 个圆角特征，体积 2570.2 mm³，接触面做平后较原带浅槽版增大）：R1.0 滑块 12 条棱边、R0.4 凸台外缘、R0.35 插孔口导入。
- **手拧螺丝**（3 个圆角特征，体积 4136.7 mm³）：R1.0 旋钮底缘（16 段弧）、R1.0 旋钮顶缘外弧（8 段）、R0.6 光杆端；杆根内圆角（非整圆边）自动跳过。
- 未倒圆角的边：导轨外侧顶边（与前夹板 R1.5 圆角在 Z=0 处相交无法单独倒圆）、后壁面螺纹出口（螺旋槽打断整圆）、旋钮顶面指槽弧。

### 打印文件与建议（Bambu Studio / A1）

`python cad/export_stl.py` 从 SolidWorks 导出 STL 并按打印方向旋转/落到 Z=0（脚本内 `TARGETS` 定义变换），`python cad/make_parts_3mf.py` 为每件生成**独立**的 3MF（`print/01_bracket_body.3mf`、`02_sliding_jaw.3mf`、`03_thumbscrew.3mf`，每文件仅含一个对象）。**不要合并成一个 3MF/整板**：Bambu Studio 会把多对象通用 3MF 合成一个对象，Brim 会变成围住三件的大方框，无法给每件单独加床粘连；需要同板打印时把三个文件依次拖进 Bambu Studio 即可（仍是三个独立对象，可分别加 Brim / 支撑）。另外 `print/BOX3_MonitorMount_ALL.3mf` 为三件装配体整包（SolidWorks 造型姿态，供整体查看 / 装配参考，不直接打印；打印请用上面三件独立文件）。`print/` 下三件独立 3MF 已更新为最新 SolidWorks 导出版本（造型姿态：主体直立于 Z 轴、高 74.8 mm），放入 Bambu Studio 后按表中说明旋转 / 落床再切片。

| 文件（`print/`） | 摆放方向 | 支撑 | 层高 / 填充建议 |
| --- | --- | --- | --- |
| `01_bracket_body` | 按设计姿态直立：托架底面（Y=−38）贴床，Z 0..52；底面接触面窄（X 69.3 × Y 20.3 mm 的薄壁轮廓，约 1268 mm²），直立偏高易被碰倒 | **需要**：横梁/后壁/凸台悬空在床面上方 30 mm，用**树状(自动) + 仅在打印板上**，阈值 30°，自动生成即可（支撑接触的是横梁底面、后壁底面等非滑动面） | 0.20 mm，4 墙，25–30% gyroid；**必须加 Brim：外侧 Brim、宽度 8–10 mm、Brim 与对象间隙 0.1 mm**（底面四周外扩后约 85×36 mm，足够站稳） |
| `02_sliding_jaw` | 正面（接触显示器一面，Z=0）朝下，Z 0..16（含 Ø9 背压凸台） | 不需要（整块实体，接触面已做平） | 0.20 mm，4 墙，40% 或 100% 实心（很小），**建议 3–5 mm brim**（首层为完整 25 × 11.75 平面，实际不易翘） |
| `03_thumbscrew` | 旋钮底面朝下，杆竖直向上，Z 0..47.5 | 不需要（螺纹/杆全竖直成型） | 0.16–0.20 mm，4 墙（Ø8 杆几乎实心），30–40%（旋钮）或 100%，3–4 mm brim |

- 本机 Bambu Studio 已配置 **Bambu Lab A1 0.4 nozzle + 0.20mm Standard @BBL A1**，耗材选系统预设 **Bambu PETG Basic @BBL A1**（或 Generic PETG）即可；PETG 建议喷嘴 240–250 ℃、热床 75–80 ℃、风扇 30–50%、外墙降到 ~60 mm/s，保证配合面尺寸。
- 床粘设置（Bambu Studio，三个对象各自生效）：工艺 → 其他 → Brim → 类型「仅外侧 Brim」、宽度 **8–10 mm**、Brim 与对象间隙 0.1 mm；主体另建议首层 0.24 mm、首层速度 ≤50 mm/s、纹理 PEI 板 + 少量胶棒。若主体仍被树状支撑顶歪，可改用「外 Brim + 内侧 Brim」或加大 Brim 到 12 mm。
- 打印后先处理：拆树状支撑并修平横梁/后壁底面毛刺；螺丝先空拧进本体凸台 1–2 圈磨合螺纹毛刺，再装滑爪试滑；滑爪应在导轨上顺畅无卡滞。
- 若实测过紧/过松：优先调切片软件的 **X-Y 孔补偿**（正值让孔变大，±0.05–0.10）与 **X-Y 轮廓补偿**（负值让外形变小，−0.03–0.05），不要改模型。
- 设计起点：`cad/build_body.py`（`Y_TOP`、`CLR`、`RAIL_HALF_IN`、`LIP_Z0`、`HOLE_CORE_R`、`TH_INT_RMAX` 等参数集中在文件头）；滑爪/螺丝参数在 `cad/build_parts.py` 文件头。

### 本轮修订（上移 + 去摄像头孔 + PETG 公差 + 圆角 + 导出）

1. **整体上移**：`Y_TOP` 由 −12 改为 **+14**（设备顶 = 前夹板/后壁/侧壁/背板顶），`Y_BOT = Y_TOP − 48 = −34`、`SHELF_BOT = −38`、`WALL_TOP = Y_TOP`；**背板由 Y −4 加高到全高 Y −38..+14**（原先高在设备上方 8 mm 的背板顶部就是“露在上面的那一块”）；接口窗槽、排针窗、麦克风孔、TF 缺口、前挡边全部随 `Y_TOP` 重算；参考设备与接口/排针/麦克风占位同步上移到 Y −34..+14。
2. **摄像头孔取消**：删去 `cut_back_camera_mic`，改为 `cut_back_mic`（仅 Ø4 麦克风孔，中心 X −11.5 / Y −10.6）；参考件删掉镜头筒，保留麦克风罐。
3. **PETG 公差**：见上表（挡边内面 24.4、导轨内距 25.6、滑爪底抬高 0.25、内螺纹底孔 Ø6.8 / 根 Ø8.9，外螺纹起点 0.82 / 长 43.6）。
4. **圆角**：主体 9 组、滑爪 3 组、螺丝 3 组（见上）。
5. **导出打印**：新增 `cad/export_stl.py`、`cad/make_parts_3mf.py`，输出 `print/01_bracket_body.stl`、`02_sliding_jaw.stl`、`03_thumbscrew.stl` 及同名三件独立 `*.3mf`（每件一个对象；此前的整板 `BOX3_mount_plate.3mf` 已移除）。

> 此前修订：接口窗槽去倒角并放大；导轨并入前后板、横梁底齐平；新增排针窗、摄像头孔与麦克风孔、TF 缺口（摄像头孔已在本次取消）。

**文件与重建**（SolidWorks 2024，需先打开软件并 `pip install pywin32`；脚本全部走 COM 自动化，可重复执行）：

- `cad/swlib.py`：建模帮助库（运行时从本机 SolidWorks 安装目录复制空零件模板、偏移参考面 → 草图 → 拉伸/切除、螺旋线扫掠切螺纹、按边几何选边并投影射线选边、`FeatureFillet` 圆角、上色、截图、体积/包围盒检查）。
- `cad/build_body.py` → 主体零件（窗槽/排针窗/麦克风孔/TF 缺口/螺旋内螺纹 + 圆角；`SKIP_FILLETS=1` 可跳过圆角快速预览）；`cad/build_parts.py` → 滑爪 + 手拧螺丝（螺旋外螺纹 + 圆角）；`cad/build_asm.py [ref|asm|all]` → 参考件、三零件装配体、预览装配体；`cad/colorize.py` → 配色；`cad/render_views.py [asm|parts|all]` → 隐藏参考面后重出 `cad/ref/*.png`；`cad/export_stl.py` → 导出并定向 STL 到 `print/`；`cad/make_parts_3mf.py` → 为每件生成独立 3MF（单对象）。
- 配色：主体钢蓝、滑爪亮蓝、螺丝橙色、设备占位深灰、边框浅灰（仅显示用，不影响几何）。
- **零件模板不入库**：`cad/swlib.py` 每次新建文档都会从 `C://ProgramData//SOLIDWORKS//SOLIDWORKS 2024\templates\gb_part.prtdot` 复制一份干净模板到 `cad/.tmp/`（已忽略）。这样既不分发厂商模板，也彻底避免旧版「模板被崩溃运行写脏 → 新特征叠加旧模型」的问题。

## 目录结构

```
box3-pc-monitor/
├─ LICENSE / CONTRIBUTING.md       MIT 许可证 / 贡献与开发约定
├─ .gitignore / .gitattributes     忽略规则 / LFS 与大文件声明
├─ .github/                       Issue 模板 + Actions 发布流水线（workflows/release.yml，打 tag 自动出 Release）
├─ README.md                      本文档
├─ firmware/                      ESP-IDF 工程 (v6.1, esp32s3, 固件版本 1.5.20)
│  ├─ main/
│  │  ├─ main.c                   统一行协议(USB CDC + TCP)、PING/VER/WIFI/SHOT/PAGE/KEY/TAP/DB_REQ…；RX/UI/AUDIO/INPUT/SHOT 任务 + 事件队列
│  │  ├─ net.c / net.h            WiFi STA（NVS 凭据、自动重连、扫描）+ TCP 8266 服务端 + UDP 8267 发现
│  │  ├─ ble_prov.c / .h          NimBLE GATT 配网服务（INFO/CTRL/SCAN/CRED）
│  │  ├─ board.c / board.h        I2C/AW9523B/ST7789/CHSC5432 触摸/三键/背光/LED/整帧异步 DMA 刷新（双缓冲）
│  │  ├─ audio.c / audio.h        ES7210 初始化 + I2S RX 16kHz 单声道采集
│  │  ├─ ui.c / ui.h              320×240 自绘全中文七页 UI（硬盘负一屏/监控/腾讯语音助手/豆包语音助手/签腾讯/豆包签到/无线网络 + 密码键盘）
│  │  ├─ fonts.c / fonts.cjk.c    抗锯齿 ASCII 字库 + 16×16 中文字库
│  │  └─ CMakeLists.txt
│  ├─ tools/gen_fonts*.py         字库生成脚本
│  ├─ partitions.csv / sdkconfig.defaults
│  └─ CMakeLists.txt              project(box3_pc_monitor VERSION 1.5.20)
├─ pc/
│  ├─ box3_hub_gui.py             控制台后端：USB/WiFi 链路 + 监控/语音/积分/探索/蓝牙配网/烧录 + 静态站点 + 托盘/自启 API
│  ├─ platform_compat.py          ★ 平台探测与能力协商（Windows 全功能 / Linux 监控模式，自动切换）
│  ├─ desktop.py                  Windows 系统托盘图标、HKCU/计划任务开机自启、应用窗口隐藏/恢复、关闭到托盘监视、显示器电源控制
│  ├─ desktop_linux.py            ★ Linux (Ubuntu) 桌面集成：XDG autostart、浏览器唤回、无托盘降级
│  ├─ sensors_linux.py            ★ Linux 传感器：hwmon/thermal CPU+内存温度、RAPL/amd_energy CPU 功耗
│  ├─ updater.py                  ★ 自动更新：检查 GitHub Releases、SHA-256 校验下载、PowerShell 替换重启 EXE、固件下载与烧录
│  ├─ screen_schedule.py          ★ 息屏调度：时间段/星期/中国节假日判定 + holiday-cn 自动采集与本地缓存
│  ├─ box3_ble.py                 BLE 配网命令行工具（bleak）
│  ├─ gui/                        Vue 3 + Vite 控制台前端（src/ + 已构建 dist/ + Electron 启动器；各页签在 src/components/*Tab.vue）
│  ├─ doubao_checkin.py           ★ 豆包工作签到：句柄复制读锁定 Cookies + DPAPI/AES-GCM 解密 + 无头浏览器 CDP 检查/点击签到
│  ├─ pcmon.py                    纯命令行模式 + 共用模块（Link/Sampler/WbWorker/DbWorker/VoiceWorker/AsrEngine/discover）
│  ├─ wb_oracle/                  借客户端 Electron 运行时发已鉴权请求
│  ├─ models/                     离线 ASR 模型（78 MB，随仓库提交；sherpa-onnx paraformer-zh-small）
│  ├─ requirements.txt / requirements-linux.txt / start_*.bat / start_*.sh
│  └─ (.cache/、recordings/、update_config.json、update/、firmware/、holiday_cn_cache.json、screen_schedule.json 为运行时数据，不入库)
├─ packaging/                     PyInstaller 打包
│  ├─ BOX3Console-onefile.spec     ★ 单文件 EXE 配置
│  ├─ build_onefile.bat            ★ 一键重打包单文件 EXE
│  ├─ BOX3Console.spec / build_exe.bat   旧 one-dir 配置（调试用）
│  └─ box3.ico                    托盘 / EXE 图标
├─ dist/BOX3Console.exe           ★ 开箱即用的单文件 EXE（约 119 MB，Git LFS）
├─ cad/                           显示器下方夹具（SolidWorks 2024）
│  ├─ BOX3_MonitorMount*.SLD*     本体 / 滑爪 / 手拧螺丝零件 + 两个装配体源文件
│  ├─ build_body.py / build_parts.py / build_asm.py / swlib.py   COM 自动化建模脚本
│  ├─ colorize.py / render_views.py / export_stl.py / make_parts_3mf.py
│  └─ ref/                        各视角高清渲染图 + 参考占位件
├─ print/                         打印文件：01_bracket_body / 02_sliding_jaw / 03_thumbscrew（每件 .stl + 独立 .3mf）+ BOX3_MonitorMount_ALL.3mf（装配体整包）
└─ screenshots/                   真机帧缓冲截图 + 控制台截图 + 夹具效果图
```

> CAD 脚本会**在运行时**从本机 SolidWorks 安装目录复制空零件模板到 `cad/.tmp/`（该目录与 `test_template.prtdot` 不入库），避免分发厂商模板；`cad/ref/` 渲染图与 `print/` 打印件均已随仓库提供。

## 硬件与引脚（ATK-DNESP32S3B3 V1）

| 功能 | 引脚 / 器件 |
| --- | --- |
| MCU | ESP32-S3R8：双核 240 MHz，8 MB Octal PSRAM，16 MB Flash；WiFi 2.4G b/g/n + BLE 5.0（NimBLE） |
| LCD | ST7789V2，320×240，SPI2，60 MHz，DMA；`.data_endian = LCD_RGB_DATA_ENDIAN_LITTLE`；帧缓冲在 PSRAM（`psram_dma_direct`） |
| LCD SCLK / MOSI / MISO | GPIO15 / GPIO16 / GPIO17（与 TF 卡共用总线） |
| LCD CS / DC | GPIO47 / GPIO48（无独立 RST，软件复位） |
| LCD 方向 | `swap_xy=true, mirror_x=true, mirror_y=false, invert=true` |
| 背光 | AW9523B `P1_0`（低电平点亮） |
| I2C 总线 | SCL=GPIO2，SDA=GPIO3（触摸、AW9523B、ES7210 共用） |
| AW9523B | 7 位地址 `0x59`；`P0_0`=K1、`P0_1`=K2（输入，按下为低）；`P1_1` 红 LED、`P1_2` 蓝 LED（低电平点亮）；`P1_7`=TP_RST |
| 用户键 K0 | GPIO0（BOOT，按下为低，内部上拉） |
| RES 键 | 硬件复位（接 EN），不可软件定义，已预留 |
| 触摸 | CHSC5432，7 位地址 `0x2E`；ID 寄存器 `0x20000080`（16 字节，本机读到 `05 03 01 00 45 01 F0 00`，id=0x05）；触摸帧寄存器 `0x2000002C`（28 字节，4 字节大端寄存器地址 + 重复起始） |
| 麦克风 | ES7210 ADC，I2C 地址 `0x40`；I2S0：MCLK=GPIO21，BCLK=GPIO38，WS=GPIO39，DIN=GPIO41（ES8311 地址 0x18 未使用） |
| USB | ESP32-S3 原生 USB Serial/JTAG（GPIO19/20），即 `COMx` |
| WiFi / BLE | 芯片内置；BLE 广播名 `BOX3-XXXX`（WiFi STA MAC 后两字节，`net.c` 生成） |

### 踩过的坑

- **花屏 / 颜色错乱**：ESP-IDF `esp_lcd_panel_st7789` 的 `data_endian` 默认在大端配置下会写 `RAMCTL.EPF=0`，而帧缓冲是原生小端 `uint16_t`，导致每个像素高低字节颠倒、整屏像雪花。改为 `LCD_RGB_DATA_ENDIAN_LITTLE` 后颜色完全正常（见 `board.c` 注释）。
- **触摸数据解析**：CHSC5432 空闲时 `0x2000002C` 整帧读出全是 `0xFF`；是否按下要看 `b[6] & 0x40 == 0`（Zephyr `input_chsc5x` 与正点原子 `chsc5xxx_scan` 交叉验证），并按 `b[0]==0xFF && !(b[6]&0x40)` + 坐标越界过滤 + 连续 2 次采样消抖。
- **控制台里 `idf.py` 静默退出**：从 Git Bash 等 MSYS 环境启动后台时，继承的 `MSYSTEM` 等变量会让 ESP-IDF 误判为 MSys 并直接退出（返回码仍为 0）。控制台烧录子进程已清理这些环境变量，保证无论从桌面还是终端启动都能正常编译/烧录。
- **NimBLE 初始化失败（`bleerr=99`）**：内部 RAM 不足。把两块 153 KB 帧缓冲改放 PSRAM（并开 `psram_dma_direct`）后，`nimble_port_init()` 一次成功。
- **BLE UUID 大小端**：`BLE_UUID128_INIT` 按小端书写，源码里的字节序列 `72 70 33 78 6f 62 …` 实际对应字符串 UUID 尾段 `…-626f78337072`（`"626f78337072"` 即 ASCII `"box3rp"` 反序）。`pc/box3_ble.py` 里用的是字符串形式。
- **开机后不自动连 WiFi**：只从 NVS 读出 SSID 没调用 `esp_wifi_set_config` 时，`STA_START` 里的 `esp_wifi_connect()` 用的是空配置；现在 `net_init()` 先 `apply_sta_config()` 再 `esp_wifi_start()`。
- **`WIFI_REASON_STA_LEAVING (36)` / `AUTH_EXPIRE (2)`**：前者在 `esp_wifi_connect()`/断开时必然出现，已忽略；后者是路由器瞬态拒绝，不应判定为密码错误。只有 `14/15/202/204` 才立即 `FAILED`（密码错误），其余走重试（`NO_AP_FOUND` 最多 4 次、间隔 2.2 s，其它最多 5 次、间隔 1 s）。
- **扫描结果把 WiFi 列表清空**：连接/重试期间后台扫描返回 0 个 AP 时会误清空 `s_ap_count`，导致页面从列表闪回“正在扫描无线网络”。现只有 `cnt > 0` 才更新列表。
- **开机幽灵输入**：首次轮询按键/触摸把上电时已按下的键当成新边沿，启动约 2.4 s 后自动跳页；现在首次采样只作基线，并吞掉开机时已按住的触摸释放事件。
- **USB 与 WiFi 抢客户端**：设备只保留一个 TCP 客户端，第二个连接会顶掉第一个（控制台与 `pcmon.py` 同时连时表现为互相断开重连）。

## 通信协议（USB CDC / TCP 8266 通用，按行；二进制帧按长度读取）

**电脑 → 板子**

| 消息 | 说明 |
| --- | --- |
| `PING\n` | 板子回 `PONG fw=1.5.23 board=1 alloc=1 mic=1 codec=0x40 page=0 heap=… psram=… wifi=connected ip=192.168.100.118 rssi=-51 ble=BOX3-BDFC bleerr=0 tr=usb\|tcp sleep=0\|1 txf=0 txw=0 txb=153620 txt=0 txus=203106 txlock=12`；`page` 为当前页 0 电脑监控 / 1 腾讯语音助手 / 2 签腾讯 / 3 无线网络 / 4 硬盘 / 5 豆包签到 / 6 豆包语音助手；`tr` 为本次回复走的链路；`sleep` 为背光是否已关闭（v1.5.16+）；`txf/txw/txb/txt/txus/txlock` 为 USB 发送诊断（v1.5.20+）：`txf` `usb_serial_jtag_write_bytes` 返回 ≤0 的累计次数、`txw` `wait_tx_done` 超时累计、`txb` 最近一次 SHOT 实际交给驱动的字节数（正常 153620 = 20 字节头 + 153600 帧）、`txt` 最近一次 `wait_tx_done` 返回值（0=ESP_OK）、`txus` 最近一次发送耗时（µs）、`txlock` 等待 `s_tx_lock` 耗时（µs） |
| `VER\n` | 板子回 `VER fw=1.5.12 project=box3_pc_monitor date=Dec_22_2026 time=18_xx_xx idf=v6.1 keys=K0:NEXT,K1:VOICE,K2:PREV net=wifi+ble` |
| `SHOT\n` | 板子回 `SHOT 320 240 153600\n` + 153600 字节 RGB565 小端帧缓冲（行优先） |
| `WIFI\n` | 板子回 `WIFI state=noconf\|connecting\|connected\|failed ip=0.0.0.0 rssi=0 scan=0\|1 ble=BOX3-BDFC has=0\|1 ap=12 rsn=0 ssid=<剩余整行>`（**`ssid` 必须是最后一个字段**，可含空格与 UTF-8） |
| `WIFI_SCAN\n` | 触发一次 WiFi 扫描（结果通过 `WIFI` 行的 `scan`/`ap` 体现） |
| `{json}\n` | 一帧资源数据（`cpu/cores/freq/ctemp/ram/ram_u/ram_t/rtemp/gpu/gtemp/gpu_name/vram_u/vram_t/disk/disk_u/disk_t/net_rx/net_tx/up/host/disks`；v1.5.8+ 可选 `cpup/gpup/pwr`，分别表示处理器封装功耗 W、显卡功耗 W、整机估算功耗 W，缺数据时不下发）；`ctemp` 处理器封装温度、`gtemp` 显卡温度、`rtemp` 内存（DIMM）温度（°C，取各内存条最高值）；`disks` 为硬盘数组（见下），行缓冲 `RX_LINE_MAX=2048` 字节 |
| `WB {json}\n` | 积分快照：`ok,valid,bal,tot,streak,daily,earned,days,today,checked,status,upd`；`status` 为 UTF-8 中文，最长 16 个字 |
| `WB_BUSY\n` | 正在查询积分（UI 进入加载态） |
| `DB {json}\n` | **v1.5.18+** 豆包签到快照：`ok,valid,today,checked,daily,earned,total,plan,gift,status,upd`（`today` 今日已签、`checked` 本次刚签到、`daily` 每日奖励额度、`earned` 累计获得额度、`total` 可用总额度、`plan` 套餐剩余、`gift` 赠送剩余；v1.5.19 起含 `total/plan/gift`）；`status` 为 UTF-8 中文短句，最长 63 字节 |
| `DB_BUSY\n` | **v1.5.18+** 正在查询豆包额度（豆包签到页进入加载态） |
| `VOICE_TEXT <utf8>\n` | 识别出的文字（THINKING 状态显示） |
| `VOICE_SENT\n` / `VOICE_ERR <msg>\n` | 注入成功 / 中文失败原因 |
| `PAGE n\n` | 切页 0 电脑监控 / 1 腾讯语音助手 / 2 签腾讯 / 3 无线网络 / 4 硬盘 / 5 豆包签到 / 6 豆包语音助手（控制台“页面切换”使用） |
| `SCROLL d\n` | 模拟硬盘页上下滑动（`d=1` 下一屏、`d=-1` 上一屏；仅当当前页为硬盘页且多于 5 块时生效），用于自动化测试 |
| `SLEEP 0\|1\n` | **v1.5.16+** 关 / 开 LCD 背光（息屏）；设备回 `SLEEP_STATE 0\|1` 确认。息屏时停止刷屏但按键/触摸仍轮询，任意按键或触摸只唤醒、不翻页，并回 `SLEEP_STATE 0` 让控制台同步状态 |
| `SLEEP\n` | **v1.5.16+** 查询当前背光状态，回 `SLEEP_STATE 0\|1` |
| `KEY k0\|k1\|k2\n` | 模拟按键（控制台“模拟按键”使用，逻辑与物理键一致） |
| `TAP x y\n` | 模拟一次触摸点击（调试/自动化测试用，如点设备端 WiFi 列表与键盘） |
| `REBOOT\n` | 立即重启（验证开机自动重连等） |
| `TOUCH\n` | 调试：回 `TOUCH ok=.. down=.. x=.. y=.. raw=<hex> now=<ID hex> id=<init ID hex>` |
| `SLEEP_STATE 0\|1\n` | 设备 → PC（**v1.5.16+**）：背光状态变化上报，含 `SLEEP` 命令确认与本地按键/触摸唤醒；控制台据此同步实际状态并启动唤醒豁免 |

**`disks` 字段**（`pcmon.py` 的 `Sampler.sample()` 生成，控制台与 `pcmon.py` 共用）：

```json
"disks":[{"n":"C:","p":88.4,"u":822.8,"t":930.4,"r":1258291,"w":356515}, ...]
```

| 键 | 含义 |
| --- | --- |
| `n` | 卷名：Windows 盘符 `C:`/`D:`…；Linux/macOS 挂载点 `/`、`/home`…（ASCII） |
| `p` | 使用率 0–100（1 位小数） |
| `u` / `t` | 已用 / 总容量（GiB，1 位小数） |
| `r` / `w` | 实时读取 / 写入速度（字节/秒，由物理盘计数器两次采样差求得） |

- 最多 12 块（`DiskReader.MAX_VOLUMES` = 固件 `UI_MAX_DISKS`）；系统盘（Windows 的 `%SystemDrive%`、POSIX 的 `/`）排第一，其余按名称排序；查询失败的卷（如 BitLocker 已锁定、空光驱）自动跳过。
- 读写计数是**物理盘粒度**（Windows `PhysicalDriveN`、Linux `sda/nvme0n1`、macOS `diskN`），`DiskReader` 用 `IOCTL_VOLUME_GET_VOLUME_DISK_EXTENTS`（Windows）或设备名（POSIX）把每个卷映射到所在物理盘：同一物理盘上的多个分区会显示相同的读写速度，这是正常现象（Windows 映射失败时该卷速度显示 0）。
- 旧版固件忽略 `disks`；旧版电脑端不发送 `disks` 时设备硬盘页显示“暂无硬盘信息”。

**板子 → 电脑**

| 消息 | 说明 |
| --- | --- |
| `WB_REQ\n` | 请求刷新签腾讯积分/签到（连接建立、进入签腾讯页、点“同步”时发出） |
| `DB_REQ\n` | **v1.5.18+** 请求刷新豆包额度/签到（连接建立、进入豆包签到页、点“同步”时发出） |
| `VOICE_START\n` / `VOICE_START doubao\n` / `VOICE_END\n` | 开始/结束录音；裸 `VOICE_START` = 腾讯语音助手（注入 WorkBuddy），`VOICE_START doubao` = 豆包语音助手（注入豆包工作 DoubaoWork，v1.5.22+）；旧控制台会忽略带后缀的命令 |
| `VOICE_CANCEL\n` | 本次录音已作废（录音中离开语音页），电脑端应丢弃已收到的 PCM，不识别、不发送 |
| `AUDIO <nbytes>\n` | 随后紧跟 `nbytes` 字节 16 kHz 单声道 s16le PCM（每 100 ms 一帧 3200 字节） |

**UDP 8267 发现**（见上文“局域网发现协议”）：`BOX3_DISCOVER` → `BOX3_HERE name=… fw=… ip=… port=8266 proto=1`。

## 已知限制 / 待上手确认

- **2.4 GHz only**：ESP32-S3 不支持 5 GHz WiFi；`WIFI_REASON_NO_AP_FOUND_W_COMPATIBLE_SECURITY (210)` 偶发出现（路由器一时未给出兼容的安全模式），设备会在重试预算内重试（约 30 s 后显示失败），重新配网/重启后通常即可连上，不属于固件错误。
- **BLE 配网为明文 GATT**：只适合家庭局域网首次配网；凭据仅写入设备 NVS，不经过云端。多位邻居同时配网时按广播名 `BOX3-XXXX` 区分。
- **单 TCP 客户端**：设备同一时刻只服务一个 WiFi 客户端；控制台与 `pcmon.py` 不要同时用 WiFi 连同一台设备。
- **物理按键与触摸**：K2（上一页）/K0（下一页）翻页与 K1 语音录音逻辑、屏幕点击/键盘输入、顶栏页签点击和硬盘页翻页（`SCROLL 1/-1`）已通过命令和真机截图验证；但本机无人值守没法真实用手指按压，**按键手感、触摸坐标方向（如上下/左右相反，改 `board.c` 的 `TOUCH_INVERT_X/Y` 即可）以及左右/上下滑动的手感请上手确认**（阈值：水平位移 ≥ 40 px 且 > 垂直位移 1.5 倍切页；垂直位移 ≥ 26 px 且 > 水平位移 1.5 倍在硬盘页翻屏）。RES 键为硬件复位，无法也不应重新定义。**v1.5.22 起顶栏为 7 段（每段 10 px、间距 3 px）**：`TAP 22 14` 硬盘 / `TAP 67 14` 监控 / `TAP 112 14` 腾讯语音 / `TAP 157 14` 豆包语音 / `TAP 202 14` 签腾讯 / `TAP 247 14` 豆包签到 / `TAP 292 14` 无线网络（v1.5.18–v1.5.21 为 6 段 53 px：`TAP 26 14` 硬盘 / `79` 监控 / `132` 语音 / `185` 签腾讯 / `238` 豆包签到 / `291` 无线网络）。
- **硬盘列表**：显示的是**卷（分区）**的容量 + 所在**物理盘**的读写速度；读写速度依赖 `psutil.disk_io_counters(perdisk=True)`，极少数系统/权限下拿不到计数时速度显示 0。同一物理盘多个分区共享同一速度。最多 12 块卷，超过会被截断。
- **语音注入**会短暂抢占前台焦点并操作 WorkBuddy 窗口（粘贴到当前会话输入框 → 回车）；如 WorkBuddy 窗口最小化会先恢复。没有 WorkBuddy 窗口时会提示“未找到对话窗口”。该注入依赖 pywin32，目前仅 Windows 可用。
- **识别质量**：Paraformer zh-small 适合安静环境近距离说话；环境噪声大时可能识别成语气词，可换更大的 SenseVoice 模型（放到 `pc\models\` 自动识别）。
- **GPU**：仅 NVML 支持 NVIDIA；AMD/Intel 或未装 NVIDIA 卡时显卡卡片显示“未检测到显卡”，显存卡片显示“未检测到显存”。
- **温度与功耗**（v1.6.0 起彻底不依赖 AIDA64）：显卡温度 `gtemp` 与显卡功耗 `gpup` 来自 NVIDIA NVML（`GpuReader`，NVML 功耗为 mW/1000）；**处理器封装温度 `ctemp`、处理器封装功耗 `cpup`、内存（DIMM）温度 `rtemp`** 由独立进程 `pc/sensor_helper.py` 采集——它加载 LibreHardwareMonitorLib 0.9.6（.NET，`pc/lhm/` 内含全部依赖 DLL）并通过 PawnIO 内核驱动（<https://pawnio.eu>，沙箱式字节码驱动，兼容 HVCI；区别于已被微软列入易受攻击驱动名单的 WinRing0）读取 Intel RAPL MSR 与 DDR5 SPD Hub；每次实测值以 JSON 行输出给控制台 `pcmon.set_lhm_sensors()`。**隔离设计**：控制台主进程不加载 .NET、不碰驱动；助手崩溃/无权限只影响这三项（显示 `--`），控制台与其它功能不受影响，控制台退出时助手随之退出。PawnIO 驱动：`packaging/PawnIO_setup.exe` 随包内置，控制台启动时若注册表无 `HKLM\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\PawnIO` 会自动静默安装（`-install -silent`，需管理员）；为此单文件 EXE 带 `requireAdministrator` 清单（本机 UAC `ConsentPromptBehaviorAdmin=0`，explorer 启动时静默提权）。`TempReader` 仍保留 AIDA64 共享内存（`AIDA64_SensorValues`）作为兜底：若 AIDA64 恰好在运行且未开新助手时也能用，但控制台永不启动 AIDA64、也不需要它。整机功耗 `pwr` = `PWR_BASE_W(50)` + `cpup` + `gpup`，仅在 CPU 与显卡功耗都读到时才下发（缺一项则设备显示 `-- W`）。实测（i5-13600KF + RTX 4070）：空闲 CPU 封装 7–13 W / 34 °C、满载约 95–99 W / 58–59 °C；整机空闲约 75 W、满载约 160 W。
- **网络速率**：所有 up 且非 loopback 网卡总和，虚拟网卡/VPN 可能重复计入。
- **积分接口**：非官方公开 API，客户端升级后路径或登录态格式可能变化；失效时屏幕状态行会显示“登录已过期”“状态查询失败”等中文提示，需要更新 `pc\wb_oracle\main.js` 或重新登录。
- **豆包签到**：同样是非官方接口/页面（`doubao.com/pc/agent-explore` 的每日签到卡片），页面改版（DOM 类名、`data-reward-code`、按钮文案）或豆包工作升级 Cookie 加密版本（如出现 `v20` App-Bound 加密）后可能失效，届时状态行会显示「未找到签到按钮」「豆包登录已过期」「未进入签到页」等中文提示，需调整 `doubao_checkin.py` 的选择器或解密逻辑。需要本机装有 Chrome 或 Edge 作为无头浏览器；仅支持 Windows（依赖 Win32 句柄枚举/DPAPI 与豆包工作 Windows 客户端）。
- **控制台烧录**：依赖本机 ESP-IDF（默认 Windows 安装路径 `C:/Espressif/tools/...`），非 Windows 或自定义安装位置请先在已激活 ESP-IDF 的终端中运行，或用 `BOX3_IDF_PROFILE` 指定配置脚本；自定义 bin 需自行选择正确写入地址（0x0 合并固件 / 0x10000 应用固件）。烧录走 USB 串口，需插数据线。仅烧录 Release 固件时用「版本更新」页即可，不需要 ESP-IDF。
- **自动更新**：默认更新源是 `WanYiFeng/box3-pc-monitor` 的 GitHub Releases，可在「版本更新 → 更新源设置」改成自己的 `owner/repo`；GitHub API 匿名调用每 IP 每小时限 60 次；EXE 未签名，SmartScreen 可能提示；更新后的 EXE 在下次启动前需等待旧进程关闭（脚本会等 8 秒后重试移动），若更新脚本失败详情见数据目录 `update/apply.log`；从源码运行不支持就地替换 EXE。设备固件烧录同样需要 USB 数据线。
- **原厂固件备份**：esptool 读大块 flash 时 USB 断链未备份成功；原厂固件可在正点原子资料下载中心重新获取。
- **局域网设备发现**：依赖 UDP 广播；若路由器/系统防火墙拦截 255.255.255.255，可在控制台手动输入设备 IP 连接，或检查 Windows 防火墙对 Python 的 UDP 8267 放行。

## 版本记录

- **v1.7.6**（控制台，**2027-01-02**）：**修复休眠/睡眠唤醒后显卡与功耗统计消失**。现象：系统休眠唤醒后，控制台仍正常显示 CPU 温度/功耗，但设备屏显卡「未检测到显卡」、显存「未检测到显存」、整机功耗 `-- W`。原因：进程启动时初始化的 NVML 上下文在休眠唤醒后失效，旧版 `GpuReader` 虽每 5 秒重试，但从未 `nvmlShutdown` 清理旧上下文，且 `nvmlInit()` 的异常被吞掉，导致该进程内 NVML 一直不可用（单独起 `nvidia-smi` / 新 Python 进程正常）。修复（`pc/pcmon.py`）：`GpuReader` 增加 `reset()/on_resume()`，失败或唤醒时先 `nvmlShutdown()` 再重新 `nvmlInit()`；`Sampler.sample()` 检测采样时钟大跳变（>15 秒，即系统从睡眠/休眠恢复）主动重置 NVML；NVML 持续不可用时自动回退调用 `nvidia-smi --query-gpu=...`（2 秒节流），保证显卡/显存/显卡功耗/整机功耗照常显示，同时后台继续尝试恢复 NVML。`APP_VERSION = 1.7.6`，重建 `dist/BOX3Console.exe` 并替换桌面副本重启。
- **v1.7.5**（控制台，**2026-12-31**）：**支持 Ubuntu 无桌面（Server / headless）并整理部署文档**。新增 headless 自动识别（没有显示服务或没有 `XDG_CURRENT_DESKTOP`/`DESKTOP_SESSION` 桌面会话标记即判定，支持 `BOX3_HEADLESS=1/0` 覆盖；`/api/state`、`/api/app` 的 `capabilities.headless` 下发），无桌面时不起浏览器、日志打印访问地址；`pc/desktop_linux.py` 在 headless 下自启改用 systemd 用户服务 `~/.config/systemd/user/box3-console.service`（含 `default.target.wants` 软链兜底与 `linger` 状态查询，控制台自启开关直接读写 `systemctl --user`）；新增 `--host` 监听地址参数（默认仍 `127.0.0.1`，无桌面可用 SSH 隧道或显式 `--host 0.0.0.0` 局域网访问）；前端自启文案/状态适配无桌面与 linger 提示；新增完整部署指南 **`docs/UBUNTU.md`**（含功能矩阵、快速部署、无桌面 server、systemd 自启、SSH 隧道、传感器与 RAPL 权限、验证命令、排查、更新卸载）。验证：Ubuntu 22.04.5 无桌面 VM 实测 `/api/state` `headless=true`、`/api/app` `autostart.method=systemd`、systemd unit 与软链生成/删除、`--host 0.0.0.0` 可访问；Windows 侧 `capabilities.headless=false`、全功能 10 页签不变。
- **v1.7.4**（控制台，**2026-12-31**）：**新增 Ubuntu 22.04 / 24.04 / 26.04 监控模式，按平台自动切换**。新增 `pc/platform_compat.py`（`capabilities`：Windows 10 个页签全功能；非 Windows `monitor_only=true`，仅开放 `overview/wifi/monitor`，后端 `/api/state`、`/api/app` 下发，前端自动裁剪页签/编排/更新横幅）、`pc/desktop_linux.py`（XDG autostart `~/.config/autostart/box3-console.desktop`、浏览器唤回、无托盘降级）、`pc/sensors_linux.py`（hwmon `coretemp`/`k10temp`/`zenpower` + thermal_zone 回退、`spd5118`/`jc42` 内存温度、powercap `intel-rapl` 新旧内核布局 + 回绕处理 + `amd_energy`/`power*_average` 回退）；`pc/pcmon.py` 修复 Linux `DISK_ROOT`、过滤 snap/loop 卷、解析 `/dev/mapper` 符号链接、Sampler 自动选用 Linux 传感器；`pc/box3_hub_gui.py` 平台自动选择桌面模块、Linux 数据目录改 XDG `~/.local/share/box3-console`、flock 单实例、监控模式屏蔽语音/签到/更新/烧录/息屏调度；新增 `pc/requirements-linux.txt` 并在 `requirements.txt` 给 `pywin32`/`pystray` 加 `sys_platform == "win32"` 标记；`start_hub_gui.sh` Linux 固定走 Python 后端；前端 `App.vue`/`OverviewTab.vue`/`MonitorTab.vue` 适配监控模式文案与能力裁剪。验证：Ubuntu 22.04 VM（Python 3.12，内核 6.6）启动后端 `/api/state` 返回 `version=1.7.4, os=linux, os_version=Ubuntu 22.04.5 LTS, monitor_only=true, tabs=[overview,wifi,monitor]`；单测通过 hwmon/RAPL 新旧布局/回绕/thermal 回退/amd_energy、XDG autostart 开关、Linux Sampler 采样与 mock 传感器注入；Windows 侧 `build_state`/`app_info` 仍返回 `monitor_only=false`、10 页签全量。代码改动不改动 Windows 运行路径，Ubuntu 侧无需烧录新固件。
- **v1.7.3**（控制台，**2026-12-31**）：**修复显卡/整机功耗统计不显示（NVML 启动时未就绪导致显卡永久「未检测到」）**。现象：显卡解锁算力/开核后重启，设备上「整机功耗 -- W」、显卡功耗 `-- W`、显卡/显存显示「未检测到显卡/显存」，而 CPU 功耗正常（21 W）。排查：`nvidia-smi` 与 `pynvml` 在该时刻已正常（RTX 4070，功耗约 24 W），但控制台开机自启在登录后约 5 秒就启动，当时 NVIDIA 驱动/NVML 尚未就绪（或驱动重载中），`GpuReader.__init__()` 首次 `nvmlInit()` 失败后 `ok=False` 且以后永不重试，导致采样永远缺 `gpu/gtemp/vram/gpup`，整机功耗又要求 CPU 与 GPU 功耗齐全才下发，于是全部消失。修复（`pc/pcmon.py` `GpuReader`）：新增 `_try_init()` 与 5 秒重试窗口，`read()` 在 `ok=False` 时定期重新 `nvmlInit()`/取句柄/名称，运行中读取异常也会重置并在 5 秒后自动重新发现；驱动恢复后无需重启控制台即可恢复显卡占用/温度/显存与功耗。`APP_VERSION = 1.7.3`；已重建 `dist/BOX3Console.exe`（129,871,424 B）并替换桌面副本、通过计划任务重启。验证：控制台 v1.7.3 遥测 `gpu=47, gtemp=43, vram=0.9/12, cpup=46, gpup=23.4, pwr=119.4`；设备屏显示 `整机功耗 98 W`、处理器 `25 W`、显卡 `23 W`、显存 `0.9/12.0 GB` 正常。
- **v1.7.2**（控制台，**2026-12-31**）：**修复开机自启不生效（EXE 提权后 HKCU Run 项在登录时被 Windows 静默拦截）**。原因：v1.6.0 起单文件 EXE 为 LHM/PawnIO 传感器助手加了 `requireAdministrator` 清单，而开机自启一直写的是 `HKCU\...\Run\BOX3Console`；Windows 登录时资源管理器只有普通权限，无法自动提升 UAC，该 Run 项不会启动（也无提示），且「启动应用」里看起来仍是开启状态。修复（`pc/desktop.py`）：冻结 EXE 改为注册任务计划程序登录任务 `BOX3Console`（`LogonTrigger` 当前用户延迟 5 秒、`RunLevel=HighestAvailable`、`ExecutionTimeLimit=PT0S` 不限时、允许电池启动、失败 1 分钟后重试 3 次，命令 `"<EXE>" --tray --no-browser --silent`），登录时由任务计划程序直接以最高权限静默拉起、不弹 UAC；`autostart_get()`/`autostart_set()` 改为读写该任务并校验路径/参数/权限/不限时，关闭时同时删除任务与旧 Run 值；新增 `autostart_migrate()`，新版启动时若发现旧版 HKCU Run 项自动迁移为计划任务并清理 Run 值（源码模式 `pythonw` 仍用 HKCU Run）。`APP_VERSION = 1.7.2`；已重建 `dist/BOX3Console.exe`、替换桌面副本。验证：通过 `schtasks /Run /TN BOX3Console` 冷启动成功（v1.7.2、托盘运行、设备已连接、LHM 助手正常）；`/api/app` 返回 `autostart.enabled=true, method=task, task=true, legacy_run=false`；`/api/autostart` 关→开循环正常，任务 XML 含 `ExecutionTimeLimit=PT0S`、`LogonTrigger`、`HighestAvailable`；当前 HKCU Run 中已无 `BOX3Console`。
- **v1.5.23**（固件，**2026-12-30**）：**修复硬盘页读写速度排版错位 + 恢复速度单位按量级着色**。原因：v1.5.21 把 `fmt_speed()` 改成数字与单位连写（`12.3MB/s`，不再有空格），而硬盘页仍按空格拆分数值和单位，`strchr(..., ' ')` 返回空 → 单位为空、整串 `293MB/s` 用 17 px 白色大字右对齐到 40 px 数值框，向左溢出压住 `读`/`写` 标签，单位颜色（MB 琥珀 / GB 红）也随之丢失。修复：新增 `fmt_speed_parts()`（拆出数值 + 单位，`fmt_speed()` 复用它保持监控页不变）；硬盘页右侧重排固定列（`读` x=120 / 数值右对齐 x=181 / 单位 x=183，`写` x=217 / 数值右对齐 x=278 / 单位 x=280，数值字段 44 px、超宽自动回退 `font_md`），数值白色 17 px、单位 11 px 并按量级着色（<MB/s 灰、MB/s 琥珀、GB/s 红），不再与标签重叠；重新编译并烧录（fw=1.5.23），真机截图确认 `读 62 KB/s / 写 113 MB/s` 等排版正常，`screenshots/33_disk_page.png` 已更新。
- **v1.7.1**（控制台，**2026-12-29**）：**修复无控制台启动（pythonw / Electron 后端 / 窗口化启动）时二次启动崩溃 `AttributeError: 'NoneType' object has no attribute 'write'`**。原因：`pythonw.exe` 等窗口化解释器下 `sys.stdout` / `sys.stderr` 为 `None`；重复启动时走单实例分支，`main()` 先用 `sys.stdout.write("BOX3 控制台已在运行…")` 提示后退出，在 `None` 上调用 `.write` 抛出未捕获异常（弹出 “Unhandled exception in script”，虽然原实例仍在运行，但启动器报错）。修复：`box3_hub_gui.py` 新增 `_console_write()`（流不存在或写入失败时静默忽略）与 `_ensure_console_streams()`（`main()` 开头把为 `None` 的 stdout/stderr 重定向到 `os.devnull`，argparse 帮助/错误也不再崩溃）；`pcmon` 导入失败提示、`--esptool` 不可用提示和单实例重复启动提示三处 `.write` 全部改走 `_console_write()`。`APP_VERSION = 1.7.1`；重新打包单文件 EXE 并更新桌面副本。
- **v1.5.22**（固件）+ **v1.7.0**（控制台，**2026-12-28**）：**「语音助手」改名「腾讯语音助手」，新增「豆包工作语音助手」（简称「豆包语音助手」）**。① 固件：`UI_PAGE_COUNT` 6→7，新增 `UI_PAGE_DOUBAO_VOICE = 6`（橙色主题，顶栏第 4 段；页面标题分别为「腾讯语音助手」「豆包语音助手」）；新增 `C_ORANGE`、7 段页签（10 px + 3 px 间距）与环形顺序 `监控→腾讯语音→豆包语音→签腾讯→豆包签到→无线→硬盘`；两页共用 `render_voice()`，新增 `ui_set_voice_page()` 记录会话归属页避免串状态；K1 在豆包语音助手页录音给豆包工作（发 `VOICE_START doubao`），其余页面保持原行为（跳腾讯语音助手并发裸 `VOICE_START`）；录音中离开归属页仍发 `VOICE_CANCEL`；等待页/启动副标题文案同步更新。② `pc/pcmon.py`：`Link` 解析 `VOICE_START [target]` 并回传目标；新增 `VOICE_TARGETS`/`normalize_voice_target`/`voice_target_label`、通用 `inject_to_app(text, target, auto_send)`（`tencent`→WorkBuddy，`doubao`→DoubaoWork，`_find_doubao_windows()` 只取有标题的 `Chrome_WidgetWin_1` 窗口并过滤无标题辅助窗口；`inject_to_workbuddy` 保留为兼容别名），新增中文错误映射「未找到豆包工作窗口」「无法切换到豆包工作窗口」；`VoiceWorker` 按每次录音的目标注入并记录 `语音识别[WorkBuddy/豆包工作]`；CLI 新增 `--say-target tencent|doubao`，`cmd_monitor` 按 `VOICE_START` 目标提交。③ `pc/box3_hub_gui.py`：`APP_VERSION = 1.7.0`；`PAGE_NAMES` 改名并加页 6，`CONSOLE_TABS` 新增 `doubao_voice`（旧 `tab_layout.json` 自动插到 `voice` 后）；`/api/state` 新增独立 `doubao_voice`（字段同 `voice`）；语音事件、发送、自动预览/截图互斥、`_say`/`/api/voice/say`（新增 `target` 参数）均按目标作用于对应状态；设置变更同步 `VoiceWorker.auto_send`（顺带修复此前运行中改“自动发送”不生效的问题）。④ 前端：`VoiceTab.vue` 改为 `target` 属性复用（腾讯语音助手 / 豆包语音助手），`App.vue` 新增豆包语音助手页签（文案、角标、状态判断、页脚）、`OverviewTab.vue` 七页快捷按钮（更新页名/K0/K1/K2 说明并补 `blue`/`orange` 样式）、`format.js` `PAGE_NAMES/PAGE_ACCENTS` 补 6/7 页、`store.js` `say()` 带 `target`；`npm run build` 重新生成 `pc/gui/dist`。⑤ 真机验证：固件 v1.5.22 已烧录（COM11），桌面 `BOX3Console.exe` 重建并重启（v1.7.0）；设备页 1/6 截图确认标题、配色、7 段页签（`screenshots/42~44_device_*voice*.png`）；豆包语音助手页 K1 起录 → 再按结束 → 离线识别 → 注入豆包工作成功（`doubao_voice.state=sent`，设备显示「已发送 / 文字已送入豆包工作当前对话」）；监控页 K1 自动跳腾讯语音助手并起录、切页触发取消且未发送；`doubao_voice`/`voice` 状态、`VOICE_START doubao` 解析、窗口查找与 `VoiceWorker` 目标路由均验证通过。注：实测向豆包工作当前会话发送了个别测试短词。
- **v1.6.1**（控制台，**2026-12-28**）：**豆包签到同时自动领取「累计获得额度」里程碑奖励**。现象：12-28（周一）17:24 自动签到 +400 已到账（可用 2542→2942、累计 400→800），但累计进度跨过 500 档的可领奖励「额外领 200 点额度」（`points_milestone_500`，class `milestoneAvailable`）不会随签到自动发放，原代码只点每日签到卡片，用户看到的是“签到了但积分没领全/没到账”。修复：`pc/doubao_checkin.py` 新增 `_JS_MILESTONES`/`_JS_CLICK_MILESTONE`/`_available_milestones`/`_claim_milestones`，`_probe_checkin` 在 `do_checkin=True` 时逐个点击 `points_milestone_*` 可领按钮并回读确认、刷新额度页；`db_snapshot` 本次只领了累计奖励时 `status` 为「领取累计奖励 +N」。已现场领取 500 档 +200，额度 2942→3142（赠送 800→1000）、累计 800→1000。
- **v1.6.0**（控制台，**2026-12-27**）：**彻底摆脱 AIDA64：CPU 温度/功耗、内存温度改用隔离的传感器助手（LibreHardwareMonitorLib + PawnIO 驱动）**。① 新增 `pc/sensor_helper.py`：独立进程，加载 `pc/lhm/` 下的 LibreHardwareMonitorLib 0.9.6 及依赖（NuGet 原包：LibreHardwareMonitorLib/HidSharp/DiskInfoToolkit/RAMSPDToolkit-NDD/BlackSharp.Core/System.*），经 PawnIO 内核驱动读 `CPU Package` 温度/功耗与 `DIMM #n` 温度，每秒输出一行 JSON；控制台 `--sensor-helper` 参数进入该模式（源码模式直接跑脚本）。② `pc/pcmon.py`：新增 `set_lhm_sensors()/get_lhm_sensors()` 线程安全缓存（8 s 过期），`TempReader.read()/read_power()` 优先用助手数据，AIDA64 共享内存仅作兜底。③ `pc/box3_hub_gui.py`：新增 `start_sensor_helper()`（Popen + 读线程 + 日志）、启动时自动检查并静默安装内嵌的 `packaging/PawnIO_setup.exe`。④ 打包：`BOX3Console-onefile.spec` 增加 `pc/lhm`、`packaging/PawnIO_setup.exe` 数据，`collect_all(pythonnet, clr_loader)`，单文件 EXE 改为 `uac_admin=True`（requireAdministrator，助手需要管理员才能打开 PawnIO 设备）。⑤ 真机验证（AIDA64 未运行）：控制台日志 `LHM 传感器助手已启动（LibreHardwareMonitor + PawnIO，硬件 5 个）`，设备屏恢复显示 处理器 `29 W` / 34 °C、内存 34 °C、整机功耗 92 W；CPU 满载压力测试时 `cpup` 由 12 W 升到 99 W、`ctemp` 34→59 °C、整机功耗 157–163 W，卸载后回落；`WorkBuddy/豆包` 查询在提权后的控制台中仍正常。

- **v1.5.9**（控制台，**2026-12-27**）：**修正整机功耗统计**。此前 `pwr` 在 CPU 功耗缺失（AIDA64 未运行）时把 CPU 当作 0 W，只剩 `50 + GPU`，整机功耗明显偏低；现在只有 CPU 与 GPU 功耗都读到才输出 `pwr`，否则不下发，设备整机功耗显示 `-- W`。（核对：显卡功耗取 NVML `nvmlDeviceGetPowerUsage / 1000`，与 `nvidia-smi --query-gpu=power.draw` 同一时刻完全一致；CPU 功耗直接取 AIDA64 共享内存 `PCPUPKG`（Intel RAPL CPU Package），空闲时 i5-13600KF 封装功耗本来就在 9–25 W 区间波动，非统计错误。）

- **v1.5.8**（控制台）+ **v1.5.21**（固件，**2026-12-27**）：**整机功耗 / 处理器与显卡功耗 + 不再自动启动 AIDA64**。① 遥测 JSON 新增 `cpup`（处理器封装功耗 W，读 AIDA64 共享内存 `PCPUPKG`，缺失则不带）、`gpup`（显卡功耗 W，优先 NVIDIA NVML `nvmlDeviceGetPowerUsage`，回退 `PGPU1`）、`pwr`（整机功耗估算 = `PWR_BASE_W(50)` + CPU + GPU）；`TempReader` 改为同时解析 `<temp>` 与 `<pwr>`，新增 `read_power()`；**移除 `find_aida64`/自动启动 AIDA64 逻辑**（`BOX3_NO_AIDA` 一并删除，并删除注册表 `AIDA64 Sensor` 自启项），AIDA64 未运行时不启动它，处理器/内存温度与处理器功耗显示 `--`，其它数据不受影响。② 固件：`ui_stats_t` 新增 `cpu_pwr/gpu_pwr/sys_pwr`，`parse_stats` 解析 `cpup/gpup/pwr`；监控页顶部条改为三栏「下载 | 上传 | 整机功耗」（`整机功耗 N W`），`fmt_speed` 去掉数字与单位间空格；处理器、显卡卡片右上角新增 `NN W` 功耗角标（`draw_power_tag`，无数据显示 `-- W`）。真机实测：`下载 99KB/s | 上传 13KB/s | 整机功耗 99 W`，处理器 25 W、显卡 24 W，温度正常。③ 交接说明见 `HANDOFF.md`。

- **v1.5.7**（控制台）+ **v1.5.20**（固件，**2026-12-27**）：**修复偶发「截图数据不完整: 153536/153600 字节」导致的反复断链重连**。① 现象与定位：控制台日志一天出现 235 次「设备连接已断开（截图数据中断（截图数据不完整: 153536/153600 字节）），正在重连…」，每次都要重连并重查签腾讯 / 豆包。排查：每次缺的都是 64 或 128 字节（1–2 个 64 字节 USB 满包），读取循环无阻塞，缺字节后 1.5 s 内再无任何字节；固件 v1.5.20 在 `PONG` 增加发送诊断后，每次短帧都显示 `txb=153620 txf=0 txt=0`（20 字节头 + 153600 字节帧全部被 USB 驱动接受、`wait_tx_done` 返回正常），随后探测 `PING` 得到的 `PONG` 干净且前面没有残余帧字节——设备已发完、行协议仍然对齐，丢的是 USB 串口路径上的尾包；关闭遥测推送时 40 次截图 0 短帧，开启遥测（0.5 s 一帧 JSON）时约 10% 的帧短 64 字节。② 控制台 `pcmon.py`：`take_screenshot()` 拆出 `_shot_once()`；USB 传输下一帧收到字节数不足且协议仍对齐时，**自动重新发 `SHOT` 重试**（最多 4 次；USB 下 0.8 s 无新字节即判本帧已结束，不必等满 1.5 s 静默；新增 `on_retry(attempt, got, expected)` 回调），只有全部尝试都短帧才 `ScreenshotError(desync=True)` 触发重连；WiFi TCP 仍按原逻辑立即判失步。控制台 `_do_shot()` 通过回调写日志「截图第 N 次收到 x/153600 字节（USB 尾包丢失），正在重新请求…」。③ 固件 `main.c`：`tx_raw()` 返回实际写入字节数，`send_screenshot()` 记录最近一次 SHOT 的接受字节 / `wait_tx_done` 结果 / 发送耗时 / 等 `s_tx_lock` 耗时，并累计 `tx_raw` 失败次数与 `wait_tx_done` 超时次数，`PONG` 末尾追加 `txf/txw/txb/txt/txus/txlock`（`msg` 256→320 字节；旧控制台忽略这些字段）。实测：源码模式 3 s 自动预览下短帧出现后自动重试成功（日志 1 次「截图第 1 次收到 153536/153600 字节…正在重新请求」、0 次重连），设备已烧录 v1.5.20，桌面 `BOX3Console.exe` 更新到 v1.5.7。
- **v1.5.6**（控制台）+ **v1.5.19**（固件，**2026-12-27**）：**电脑监控页加入处理器 / 显卡 / 内存温度（按合理温度着色）+ 豆包签到显示可用总额度**。① 温度：`pcmon.py` 新增 `TempReader`（解析 AIDA64 共享内存 `AIDA64_SensorValues`：`TCPUPKG`→`ctemp`、`TDIMMTS*` 取最高→`rtemp`；读不到时按 10 分钟冷却尝试启动本机 AIDA64，`BOX3_NO_AIDA=1` 可关闭），遥测 JSON 新增 `ctemp`、`rtemp`（缺失则不带该键），GPU 温度沿用 NVML `gtemp`；`status_line` 增加 CPU/RAM 温度。前端 `MonitorTab.vue`：处理器 / 显卡 / 内存三张指标卡右侧新增温度块（「温度」小标 + 24 px 粗体数字，正常绿 / 偏高琥珀 / 过高红，阈值 处理器 80/90、显卡 75/85、内存 55/65°C；无传感器显示灰色 `--°C` 并悬停提示），显卡卡副标题不再拼 `gtemp`，数据来源卡新增「温度」行（温度值 + 数据来源 + 阈值）。固件 `ui_stats_t` 新增 `ram_temp`（`parse_stats` 解析 `rtemp`），`draw_metric_card` 新增 `show_temp/temp/warn/hot`，在处理器 / 显卡 / 内存卡大百分比右侧以 17 px `font_lg` 按阈值着色绘制 `NN°C`（缺失画 `--°C`），显存卡不变。真机实测（`PONG fw=1.5.19`）：处理器 43°C、显卡 49°C、内存 39°C 均绿色显示；控制台 `/api/state` 遥测 `ctemp:45, gtemp:49, rtemp:38`；截图 `02_monitor.png`、`20_wifi_monitor.png`、`08_pc_monitor.png` 已更新。② 豆包总额度：`doubao_checkin.py` 在同一无头浏览器并行打开额度管理页 `www.doubao.com/member/quota-management`，解析 `POST /alice/commerce/sale/subscription/overview/` 响应 `data.quota_balance_overview`（`total_remaining_amount`、`summaries` 套餐 / 赠送）并保留 DOM 兜底，刚签到成功时刷新额度页重取；快照新增 `total/plan/gift`（`earned` 仍为累计获得）。`DbTab.vue` 大卡改为「可用总额度」（旁注「套餐 N + 赠送 N」、下方「累计获得额度 N 点」）；固件 `ui_db_t`/`handle_db`/`render_db` 大卡改为「可用总额度」+ 副行「套餐 N · 赠送 N · 累计 N」，旧电脑端缺这三个字段时回退「累计获得额度」；`pcmon.py`/`box3_hub_gui.py` 日志改为「可用 N 点（套餐 N + 赠送 N）| 累计 N 点」。实测 `POST /api/db/refresh` 返回 `{ok:1,valid:1,today:1,checked:0,daily:200,earned:400,total:2542,plan:2142,gift:400,status:"今日已签到"}`（约 7 s）；真机豆包页 `screenshots/41_device_db.png`、控制台 `screenshots/39_pc_db.png` 已更新。③ 本机环境：AIDA64 便携版（`C://Program Files (x86)\AIDA64 Extreme完整版`）已开启共享内存并运行，新增开机自启项 `HKCU\Software\Microsoft\Windows\CurrentVersion\Run\AIDA64 Sensor`；桌面 `BOX3Console.exe` 已更新到 v1.5.6，设备已烧录 v1.5.19。
- **v1.5.5**（控制台）+ **v1.5.18**（固件，**2026-12-27**）：**新增「豆包签到」页 + 两个签到全自动 + 控制台页签编排**。① 固件新增第 6 页「豆包签到」（`UI_PAGE_DB = 5`、`ui_db_t`、`render_db`、`ui_set_db/ui_set_db_loading`、`UI_ACT_DB_REFRESH`）：累计获得额度大卡、每日签到 +N 额度（每周一翻倍）、今日签到状态、上次同步时间与蓝色「同步」按钮；顶栏扩为 6 段（53 px，新增蓝色豆包页签），新增 `k_page_ring` 环形翻页表（监控→语音→签腾讯→豆包→无线→硬盘→监控）供 K0/K2/滑动统一使用；协议新增 `DB_REQ`（设备→PC）、`DB {json}`、`DB_BUSY`（PC→设备），连接建立/进入豆包页/点同步/按 K0 翻到该页即发 `DB_REQ`；原「积分签到」页改名「签腾讯」（`PAGE 2` 语义不变）。② 新增 `pc/doubao_checkin.py`：通过 `NtQuerySystemInformation` 枚举 `DoubaoWork.exe` 句柄并 `DuplicateHandle` 读取被独占锁定的 `Cookies`（不关闭/不改动客户端）→ `Local State` 的 `os_crypt` 密钥经 DPAPI 解出 → AES-256-GCM 解密并剥离 `SHA256(host)` 前缀 → 过滤出合法 Cookie → 启动本机 Chrome/Edge 无头实例（临时 profile）+ CDP 注入 Cookie 与 `SamanthaDoubao/<ver>` UA → 打开 `www.doubao.com/pc/agent-explore` 解析 `daily_signin` 卡片，已签显示额度，未签且允许自动签到时 `el.click()` 触发官方签到并回读确认；全程无窗口、静默。③ `pcmon.py` 新增 `DbWorker`（`DB_BUSY` → 查询 → `DB {json}`）、`--db-test`、`--no-db`、`--db-refresh`（默认 300 s）、`--no-checkin` 同时作用于豆包签到；控制台 `box3_hub_gui.py` 接入 `DbWorker`，连接建立/定时/`DB_REQ`/`POST /api/db/refresh {"checkin":bool}` 触发，设置新增 `auto_db`、`auto_db_checkin`、`db_refresh`（30–3600 s），`/api/state` 新增 `db`、`db_loading`、`db_info`。④ 控制台 `APP_VERSION = 1.5.5`：前端 `App.vue` 页签改为由 `settings.tab_order/tab_hidden` 驱动，新增「编排」弹窗（逐页签显示/隐藏、上移/下移、恢复默认、保存，至少保留一页），保存到数据目录 `tab_layout.json`（已加入 `.gitignore`）；新增「豆包签到」页 `DbTab.vue`（额度大卡、四张统计卡、刷新并签到 / 仅刷新状态、自动化设置、运行环境）与角标；`WbTab.vue` 改名为「签腾讯」；`store.js` 新增 `dbRefresh`；打包 spec 加 `doubao_checkin`/`cryptography`（requirements 加 `cryptography>=41`）。实测：账号当日已签状态下 `--db-test`、控制台刷新均约 5 s 返回 `{ok:1,valid:1,today:1,checked:0,daily:200,earned:400,status:"今日已签到"}`；控制台 8791 测试实例验证 `/api/state`、`/api/db/refresh`、编排保存/钳制/全隐藏保护并截屏确认界面（`screenshots/39_pc_db.png`、`40_pc_tabs.png`）；固件 `idf.py build` 成功（bin 0x14ce80）。未签→点击签到路径与真机烧录后的 6 页渲染/顶栏点击待上手验证。
- **v1.5.4**（控制台）+ **v1.5.17**（固件，**2026-12-25**）：**修复偶发“断链”（设备回到「等待电脑连接」/ 控制台链路闪断）**。排查发现原实现把“链路存活”和“遥测帧到达”绑死，几处会把瞬时卡顿放大成断链：① 设备端只认遥测 JSON 才刷新在线时间且超时仅 3.5 s，而控制台 `PING` 每 2.5 s 一次、`WIFI` 每 2 s 一次——只要主循环被任何操作占住 >1 s，或用户暂停推送 / 把采样间隔调到 3.5 s 以上，设备立刻切等待页（还会打断录音、重发 `WB_REQ`）。固件改为 `handle_line()` 入口对**任意一行**协议数据刷新活跃时间，`LINK_TIMEOUT_US` 3500→6000 ms；`shot_task` 在录音期间不再等 1.5 s 后硬发（会与 `AUDIO` 帧交错污染语音流），改为直接丢弃本次截图请求。另外修复 WiFi TCP 的 `net_send()`：lwIP 发送缓冲满（`EAGAIN`）时原来只重试 6×10 ms（60 ms）就置 `s_tcp_dead` 关连接，WiFi 稍有抖动（如 150 KB 截图帧发送中）画面就被截断（实测出现过 `截图数据不完整: 149760/153600 字节` 并触发重连）；现改为按「连续 1.2 s 无进展」才判死，发送锁等待 300→1000 ms，15 次连续手动截图 + 32 秒高频自动截图零断链。② 控制台自动预览/手动截图原来在 Hub 主循环里同步执行 `take_screenshot()`（旧实现最长可阻塞 10 s，期间遥测断流 → 设备超时），且 `paused()` 存在竞态：暂停标志 `_paused` 可能残留上一次的 set 值，导致直读线程还没真正停稳就开始读串口，读线程与截图线程互抢字节、半帧像素又被当成行协议解析。现改为**截图放后台线程**（`request_shot` + `_shot_busy`），遥测推送不再被阻塞；`paused()` 先清 `_paused` 再置 `_pause_req`，1.5 s 未停稳直接报错；截图期间不再整段持有写锁，而是把带写锁的端口代理 `_PausedPort` 交给 `take_screenshot()`（每次写操作单独加锁）：**遥测 JSON 可继续每秒写入**（固件不回应遥测，不会污染 SHOT 帧），而 `Link.send()` 会把 `PING`/`WIFI`/翻页等会产生回包的命令挡到截图结束（`Hub.run` 在 `_shot_busy` 时也跳过 `WIFI`/`PING`/命令队列），避免回包插进二进制帧；40 秒实测遥测最大间隔从 2.31 s 降到 **0.62 s**（自动 + 手动每 2 秒一次截图）；`take_screenshot()` 改为有界等待（截图头 2.5 s、整帧 3 s、静默 1.5 s）并新增 `ScreenshotError.desync`：收到截图头后断流视为协议失步，置 `link.failed` 触发干净重连，只超时没帧则仅记日志。③ 新增链路看门狗：控制台每 2.5 s 发 `PING`，读线程记录 `last_rx_ts`（收到任意字节即刷新）与 `last_error`（读线程异常原因），**8 s 无任何字节**判定静默断开并重连，日志明确写「设备连接已断开（原因），正在重连… / 设备 N 秒无响应…」；`_mark_disc` 之前读线程挂掉不记日志的问题一并修复。④ 兼容旧固件：采样间隔设置 > 2 s 时控制台每 2 s 补发上一帧遥测保活（不重新采样）；写入失败日志改为通用的「链路写入失败」。⑤ 运行日志落盘 `%LOCALAPPDATA%\BOX3Console\console.log`（1 MB 轮转），便于回溯偶发问题。实测：控制台 v1.5.4 连接 COM11 稳定，遥测间隔最大 0.83 s，自动/手动截图后无断链闪烁；固件 v1.5.17 编译烧录后 `PONG/VER fw=1.5.17`，暂停推送只发 PING 设备也保持在线。
- **v1.5.3**（控制台，**2026-12-24**）：**WorkBuddy 登录信息自动更新/自动同步 + 控制台窗口去重 + 失败原因细化**。① 修复「积分签到」页偶发停在“登录已过期/暂无积分数据”后无法自愈的问题：`pcmon.py` 新增 `wb_login_info()`（只读展示账号尾号、登录有效期、剩余天数、登录态文件更新时间，不接触 token）、`wb_login_probe()`（`wb_oracle` 的 `check` 模式，仅验证登录态能否解密，不发网络请求）、`wb_refresh_login()`（重新读取登录态；若失效/过期则唤起 WorkBuddy 客户端 `WorkBuddy.exe` 刷新令牌并等待登录态文件更新，最长 30 秒）。② `box3_hub_gui.py`：新增 `auto_login_update` 设置（默认开启）、后台登录态文件监听线程（3 秒轮询，文件变化即自动重新同步积分并推给设备）、积分失败且属登录问题时自动触发一次登录信息更新（冷却 180 秒）；新增 `GET /api/wb/login`、`POST /api/wb/login/refresh`；`/api/state` 增加 `wb_login`、`wb_login_updating`、`/api/wb/login` 返回客户端运行状态；`WbError` 带 `detail`，日志输出真实原因（如 oracle 退出码）；`wb_oracle` 非 0 退出码细分（3=登录态、4=网络、其它=运行时异常）并在 `_fail_nonzero` 中带上退出码与 stdout/stderr 摘要，环境类错误不再误报「登录已过期」。③ 前端 `WbTab.vue` 新增「登录信息」卡片（账号、登录有效期与剩余天数、登录信息更新时间、状态标签、「更新登录信息」按钮、更新中指示）与「自动更新登录信息」开关，红/橙提示条更新并附「更新登录信息」快捷按钮；`store.js` 新增 `wbLoginRefresh` / `wbLoginInfo`。④ 修复「打开一堆窗口」：`desktop.py` 新增 `focus_existing_console()`（找到已有控制台窗口则置前，残留的重复/黑屏窗口用 `WM_CLOSE` 关闭），`show_console()` 与 `open_app_window()` 统一改为**复用唯一窗口**，不再每次启动或唤回都新开浏览器窗口。⑤ 重新打包 `dist/BOX3Console.exe`（≈119.5 MB，LFS）。实测：登录信息卡片实时显示「个人账号 · …3eff09 / 有效期 2027-01-11（剩余 18 天）」；点击「更新登录信息」日志 `正在更新 WorkBuddy 登录信息… → 登录信息有效（剩余 18.0 天）→ 重新查询积分`；改写登录态文件（内容不变仅 mtime 变化）触发 `检测到 WorkBuddy 登录信息已更新，自动重新同步积分` 并成功刷新余额；模拟登录态缺失时提示 `未找到登录态文件，请打开 WorkBuddy 客户端登录`；窗口清理后仅保留 1 个控制台窗口。
- **v1.5.2**（控制台，**2026-12-23**）：**开机自启完全静默，不弹出客户端窗口**。① 新增 `--silent` 启动参数：不打开控制台窗口、不弹任何提示；以 `--silent` 启动时若检测到已有实例只静默退出（不再唤回旧窗口）。② 开机自启命令改为 `"<EXE>" --tray --no-browser --silent`（`pc/desktop.py` 的 `app_command()`），登录后只驻留系统托盘。③ 兜底：若 Windows「重启应用」/ 启动快捷方式在登录后 2 分钟内拉起进程且未带 `--silent`，只要注册表自启项已开启，也自动按静默启动处理（`_early_logon()` 检测 explorer.exe 启动时间），日志记「检测到登录后自动启动：静默驻留托盘，不弹出控制台窗口」；手动双击 EXE（无参数）仍会唤出已有窗口。④ 概览页「桌面与开机自启」卡片文案同步为 `--tray --no-browser --silent`。实测（桌面 EXE）：按自启命令启动 3.8 秒就绪、全程无任何控制台/浏览器窗口（`Chrome --app` 进程数 0）、托盘图标正常；点托盘图标与再次双击 EXE 仍能正常唤出唯一窗口。
- **v1.5.1**（控制台，**2026-12-23**）：**修复托盘唤回 / 重复开窗 + 设备概览页开机自启开关**。① 单实例（`box3_hub_gui.py`）：用 Windows 命名互斥量 `Local\BOX3Console.SingleInstance` 防止重复启动，启动成功后把端口写入数据目录 `hub.port`；再次双击 EXE 时读取该端口 `POST /api/tray {"action":"show"}` 唤回已有窗口后退出（不再出现双服务抢 8765、双托盘图标、越开越多窗口）；新增 `--multi` / `BOX3_ALLOW_MULTI=1` 供调试并行。② 托盘与窗口（`desktop.py`）：`_enum_app_windows()` 只认标题以 `BOX3 桌面助手` 开头的 Chrome/Electron 窗口（修复误把标题含 BOX3 的普通浏览器窗口当成控制台、甚至一起隐藏）；`show_console()` 改为**优先恢复隐藏/最小化的已有窗口**（不论是否由当前进程隐藏），加锁 + 4 秒防抖，短时间内多次点击只打开一个窗口；`_bring_to_front()` 用 `AttachThreadInput` + `ShowWindow(SW_SHOW/SW_RESTORE)` + `BringWindowToTop` + `SetForegroundWindow` 保证窗口回到前台；`hide_console()` 同样加锁。③ 前端 `OverviewTab.vue` 新增「桌面与开机自启」卡片：开机自启开关（调用 `/api/autostart`，实时读回状态并提示）、系统托盘状态、当前启动命令；`style.css` 配套样式；并更新概览截图 `22_pc_overview_wifi.png`（现为 v1.5.1 界面，含自启开关）。④ 实测（桌面 EXE）：「二次启动」4.6 s 内退出并唤回原窗口、进程数不变；托盘左键模拟（`WM_NOTIFY/WM_LBUTTONUP`）可唤回隐藏窗口，连点 5 次仍只有 1 个可见窗口；关闭窗口后点托盘只重开 1 个窗口，连点 6 次不重复；`/api/autostart` 开/关读写注册表正常并恢复关闭；设备 WiFi fw 1.5.16 在线。⑤ 打印文件同步：`print/01_bracket_body.3mf`、`02_sliding_jaw.3mf`、`03_thumbscrew.3mf` 更新为最新 SolidWorks 导出版（造型姿态），新增 `print/BOX3_MonitorMount_ALL.3mf`（三件装配体整包，供装配参考）。
- **v1.5.0**（控制台，**2026-12-23**）：**GitHub 自动更新（先 PC、后固件）+ 截图全量重截**。① 新增 `pc/updater.py`（纯标准库）：检查 GitHub Releases 最新版本、按 `update.json`（回退 `digest`）做 SHA-256 校验后下载 `BOX3Console.exe` 到数据目录 `update\`，点“立即更新并重启”后由 PowerShell 脚本等旧进程退出→替换→带原参数重启（重试 + 清理 PyInstaller 的 `_MEI*` 环境变量，修复新实例 `LoadLibrary python310.dll` 失败弹出的 Error 框），过程记入 `update\apply.log`；同一 Release 的 `box3_pc_monitor.bin` 下载到 `firmware\`，比设备当前固件新时提示升级，一键经 EXE 内置 esptool（`BOX3Console.exe --esptool -m esptool write_flash 0x10000 …`）烧录，无需 ESP-IDF。② `box3_hub_gui.py`：`APP_VERSION = 1.5.0`；新增 `GET /api/update`、`POST /api/update/{config,check,download,apply,firmware,flash_firmware}`、`--update-repo owner/repo`、`--esptool` 转发入口、`/api/state` 增加 `update` 快照；`_build_flash_cmd` 在 frozen/源码下 `mode=bin` 时改用内置 esptool。③ 前端新增「版本更新」页 `UpdateTab.vue`、侧边栏角标与顶部更新横幅（新版本 / 新固件）、全屏更新遮罩。④ 打包：两个 spec 的 hiddenimports 加 `updater`/`esptool`，`requirements.txt` 加 `esptool>=4.8,<5`。⑤ 新增 `.github/workflows/release.yml`：推送 `v*` 标签自动构建固件（`espressif/idf:v6.1`）与单文件 EXE（`windows-latest`），生成 `update.json` 并发布 Release（三资产）。⑥ 截图全部重截并更新本文档：设备端 5 页 + 等待/配网页、控制台各页签（新增 `37_pc_screen.png` 息屏设置、`38_pc_update.png` 版本更新）、按最新 CAD 模型重渲染的夹具图 `24`–`32`。端到端验证（本地 mock GitHub API）：检查→下载→校验→替换重启成功（`apply.log`：`old exited → moved ok → launched`，新实例 v1.5.0 起来）；固件下载校验成功；真机设备 fw 1.5.16、WiFi 链路正常。
- **v1.4.0**（控制台）/ **v1.5.16**（固件）：**息屏设置 + 关闭到托盘 + 节假日自动采集**。新增 `pc/screen_schedule.py`：多时间段（跨夜）、星期周期、中国法定节假日三种策略、调休补班日、自定义休息/补班日、手动临时覆盖、唤醒豁免、未来 7 天预览；节假日数据内置 2025–2027 兜底，并从 holiday-cn（jsDelivr/GitHub Raw 三镜像）每天自动采集「今年+明年」按年缓存，`{year}` URL 模板可改，无需每年改代码。前端新增「息屏设置」页（`ScreenTab.vue`）、`store.js` 四个 action 与配套样式；后端新增 `/api/screen*`、`/api/window/closing`，`/api/state` 增加轻量 `screen` 字段。`desktop.py` 增加 `set_monitor_power()`（SC_MONITORPOWER）、`notify_tray()`、`start_close_watch()`，配合前端 `beforeunload` sendBeacon 实现点窗口 X 默认最小化到托盘。固件新增 `SLEEP 0|1` / `SLEEP` 查询 / `SLEEP_STATE 0|1` 上报、`PONG sleep=` 字段与 `EV_WAKE` 事件；息屏时停止刷屏、任意按键或触摸唤醒且吞掉本次输入。实机验证：固件 v1.5.16 编译通过（bin 0x14c540）、`/api/screen` 判定与预览正确、holiday-cn 同步 2026/2027 成功（90 个放假日 / 16 个补班日，与内置表一致）、手动覆盖与自动恢复接口正常。
- **v1.3.1**（控制台）：**改为单文件 EXE + 开源整理**。`packaging/BOX3Console-onefile.spec` / `build_onefile.bat` 产出 `dist/BOX3Console.exe`（约 119 MB，PyInstaller one-file，无 `_internal` 及其它依赖文件）；`box3_hub_gui.py` 的 `PROJECT_ROOT` 改为从 EXE 目录逐级向上查找 `firmware/main/`，因此拷到任意目录都能独立运行；`cad/swlib.py` 改为运行时从 SolidWorks 安装目录复制干净零件模板（不再分发厂商模板）。仓库补齐 `LICENSE`(MIT)、`CONTRIBUTING.md`、`.gitattributes`(EXE 走 Git LFS)、`.github/` Issue 模板，清理忽略规则、隐私数据与构建中间物。\n- **v1.3.0**（控制台）：**独立 EXE 打包 + 系统托盘 + 开机自启**。新增 `pc/desktop.py`（pystray 托盘图标与右键菜单、HKCU Run 注册表自启开关、Chrome 应用窗口隐藏/恢复/去重）；`pc/box3_hub_gui.py` 升到 v1.3.0 并做 PyInstaller frozen 路径兼容（资源读 `sys._MEIPASS/pc`、可写数据搬 `%LOCALAPPDATA%\BOX3Console`、`PROJECT_ROOT` 回落项目根），新增 `/api/app`、`/api/autostart`、`/api/tray` 与 `--tray/--no-tray`；前端侧边栏底部新增 4 个小图标（自启开关 / 最小化到托盘 / 数据目录 / 关于），`store.js` 加对应 actions；`packaging/BOX3Console.spec` + `build_exe.bat` + `box3.ico` 一键重打包。实机验证：`frozen=true tray=true`、`fw=1.5.15` 经 WiFi 已连接、ASR 模型加载成功、注册表自启开→关、托盘打开/隐藏/恢复窗口、前端静态资源 200。
- **v1.5.15**（固件，补记）：语音页音量条动画增强；硬盘页速度单位按量级着色（MB 黄 / GB 红）。
- **v1.5.12**（固件）：**RTOS 任务拆分 + LCD 异步双缓冲**——① `ui_task`（核 1，优先级 5）减负为只做状态聚合与渲染：新增 `input_task`（核 1，优先级 4，栈 4096；15 ms 轮询三键与 CHSC5432 触摸，消抖/点击/滑动判定后向深度 24 的事件队列 `s_evt_q` 投递 `EV_PAGE_NEXT/PREV/KEY_VOICE/SWIPE_V/TAP/PAGE`，PC 调试命令 `KEY/PAGE/SCROLL/TAP` 也走同一队列）与 `audio_task`（核 0，优先级 7，栈 6144；独占麦克风采集与 `AUDIO` 帧发送：监听时每轮读 3×320 采样，RMS 经 `s_audio_level`、计时经 `s_audio_secs` 交给 UI；停止用握手——ui 置 `s_voice_stop_req` → audio 冲刷尾帧并发送 `VOICE_END` → 置 `s_voice_stop_ack` → ui 切 `THINKING`，60 s 自动停止复用同一握手，翻页取消仍发 `VOICE_CANCEL`）；`shot_task` 固定到核 0。② LCD 双缓冲异步刷屏：`board.c` 把同步 `board_lcd_flush()` 换成 `board_lcd_flush_async()` + `board_lcd_flush_busy()`（`on_color_trans_done` 回调清 busy，带 400 ms 超时保护阀），`ui.c` 新增 `ui_set_fb()` 切换绘制缓冲；新增第二块 PSRAM 帧缓冲（`s_fb[2]`），渲染进空闲缓冲的同时 SPI DMA 发送另一块，渲染与约 22 ms 整屏传输并行，动画帧周期由约 47 ms 降到约 25–30 ms。真机验证 `PONG/VER fw=1.5.12`（alloc=1 mic=1，内部堆约 106 KB、PSRAM 约 7.35 MB）：`KEY k0/k2` 翻页 0→1→2→1→0、`PAGE/SCROLL` 正常；`KEY k1` 起录回 `VOICE_START`、再按回 `VOICE_END` 且 PCM 64000 B（约 2 s）；录音中 `PAGE 0` 触发 `VOICE_CANCEL`；`SHOT` 截图 320×240 正常（双缓冲无撕裂/错帧）。
- **v1.5.11**（固件）：**修复设备端周期性卡顿**——`SHOT` 截图的 153,600 字节发送原来在 `ui_task` 里内联同步执行（持 `s_tx_lock`，实测 USB ≈200 ms、WiFi TCP ≈600–700 ms；控制台自动预览默认每 3 s 发一次，期间 UI、触摸、按键、录音采集全部停住）。现拆出独立任务 `shot_task`（优先级 4，栈 4096）：`ui_task` 只把帧缓冲 `memcpy` 到 PSRAM 里的 `s_shot_buf`（约 3 ms）并交二值信号量，传输在 `shot_task` 里做；`LISTENING` 录音期间 `shot_task` 先等录音结束（最多 1.5 s）再发，避免与 `AUDIO` 帧抢发送锁。另将等待页底部按键提示从旧的 `K2 电脑监控 K1 语音助手 K0 积分签到` 改为 `K2 上一页 K1 语音助手 K0 下一页`。真机验证 `VER fw=1.5.11`、连续截图 320×240 正常、`KEY k0` 翻页正常。
- **v1.5.10**（固件）：**K2 / K0 翻页方向对调**——`K2`（AW9523B `P0_1`）= 上一页（`ui_next_page(-1)`，环形）、`K0`（GPIO0 / BOOT）= 下一页（`ui_next_page(+1)`），`K1` 语音录音键不变；`VER` 按键串更新为 `keys=K0:NEXT,K1:VOICE,K2:PREV`，调试命令 `KEY k0/k1/k2` 同步。真机模拟 `KEY k0/k2` 验证 page 0→1→2→1→0，截图无 UI 变化。
- **v1.5.9**（固件）：① **按键重新定义**——`K2` = 下一页（`ui_next_page(+1)`，环形）、`K0` = 上一页（`ui_next_page(-1)`；原来“切积分页+刷新积分”取消，积分刷新仍由进入积分页/点“同步”触发）、`K1` = 语音录音键（不在语音页时按下自动跳到语音助手并开始录音，在语音页按下开始/再按结束；识别中按下仅切回语音页）；`VER` 的按键串改为 `keys=K0:NEXT,K1:VOICE,K2:PREV`，调试命令 `KEY k0/k1/k2` 同步。② **积分签到页**「累计 N 天」数字由 11 px `font_sm` 改为 17 px `font_lg`（`C_DIM`，其余中文仍为 `font_sm`/`C_FAINT`），数字墨迹 15 px 与 16 px 汉字等高。③ **语音助手页**：中央麦克风圆盘由 R=36（直径 72 px，Ø 84 px 圆心 160,84）缩小为 **R=28（直径 56 px，圆心 160,74）**，麦位图标随圆盘下移居中；音量条中心 137→118、最大条高 13→12；主状态文字 149→135、提示文字 166→157，与底部字幕卡（185..232）之间留白重新分配，文字不再挤在一起。真机验证 `PONG fw=1.5.9`、`VER fw=1.5.9`；模拟 `KEY k2/k0/k1` 验证翻页与录音起停，截图 `03_voice.png`、`03_voice_listening.png`、`06_workbuddy.png` 已更新。
- **v1.5.7**（固件）：板载红蓝双色 LED（AW9523B `P1_1` 红 / `P1_2` 蓝，低电平点亮）改为**默认常灭**——`main.c` 新增 `CONN_LED_ENABLE 0` 开关，关闭了原“电脑端在线亮蓝灯”的逻辑（`board_set_led_blue(connected)` 不再调用，初始化仍把 P1_1/P1_2 置高熄灭）；需要恢复蓝灯在线指示时把该宏改为 1 即可。注意板上还有一颗 PWR 电源指示灯（蓝色，上电常亮，硬件直连，软件无法关闭）。真机验证 `PONG fw=1.5.7`、`VER fw=1.5.7`，连接控制台后板载蓝灯保持熄灭。
- **v1.5.6**（固件）：三处 UI 细节修正——① 硬盘页右侧 `读`/`写` 改为**固定列**布局（`读` x=126、`写` x=220，数值右对齐于 x=184/278 的 40 px 字段，单位固定在 x=186/280），数值位数或单位（B/s · KB/s · MB/s）变化时文字不再左右漂移；② 积分签到页顶部大卡右侧「本期已得」「总额」数值由 25 px `font_val` 回调为 **17 px `font_lg`**（右对齐 300，`本期已得` y=40/数值 y=54、`总额` y=78/数值 y=92），不再顶到上方标签，超 76 px 自动回退 `font_md`；副文字「累计签到 N 天」精简为「**累计 N 天**」；③ 等待页 WiFi 连接状态下的 `WiFi <SSID>`、连接中的 SSID、失败行的 `SSID 原因` 改为按实际宽度**水平居中**（新增 `draw_mixed_center_clip()`，超过 240/250 px 时仍居中裁剪）。真机验证 `PONG fw=1.5.6`、`VER fw=1.5.6`；截图 `33_disk_page.png`、`36_disk_align.png`（合成不同位数速度验证列固定）、`06_workbuddy.png`（真实云端数据 bal 1319.75 / tot 3014 / earned 6100 / streak 61 / days 61）、`01_wait.png` 已更新。
- **v1.5.5**（固件）：积分签到页信息层级优化——顶部大卡加高到 94 px（y 34..128）：左侧保持「剩余积分」39 px 大数字 + `.xx` 小数 + 进度条；右侧改为竖排两项统计：`本期已得` + `+6100`、`总额` + `3014`，数值统一用 25 px 粗体 `font_val`（右对齐 300，`本期已得` 绿色）、标签用 13 px `C_DIM`。下方两张卡下移到 y 134..192：`连续签到` 副文字由「累计 N 天」明确为「累计签到 N 天」。底部状态行 y=196，「上次同步」改为小标签 + **17 px `font_lg` 时间数字** + 小号“自动签到”，同步按钮下移到 y=198..228。真机验证 `PONG fw=1.5.5`，推真实云端数据（bal 1331.09 / tot 3014 / streak 61 / days 61 / earned 6100 / upd 20:27:39）截图 `06_workbuddy.png` 已更新。
- **v1.5.4**（固件）：硬盘页改为**每屏 5 块**（`UI_DISKS_PER_PAGE` 6→5），卡片加高到 39 px、行距 41 px，文字整体放大：卷名 + 使用率改用 17 px `font_lg`，已用/总容量改用 13 px `font_md`（5 位 GB 超宽时自动回退 `font_sm` 防撞），右侧读写速度的数值改用 17 px `font_lg`、单位用 11 px `font_sm`，`读`/`写` 仍为 16 px 中文，两组速度在卡片右侧区域居中排布；空态提示文案同步改为“每屏 5 块硬盘 / 超过 5 块时上下滑动查看”，滚动条高度 200 px。截图 `33_disk_page.png`（本机 5 块卷 C/E/F/G/H）、`34_disk_multi.png`（9 块 1/2）、`35_disk_scroll.png`（2/2）已更新。
- **v1.5.3**（固件）：优化**积分签到**页文字层级——`连续签到` / `今日签到` 两张统计卡改为**左侧标题 + 副文字**（`连续签到`+`累计 N 天`、`今日签到`+`刚刚签到/已签到/待签到`）、**右侧大号数值右对齐**（连续天数 `5 天`、今日积分 `+100`），左右留白 8 px、数值纵向居中；新增 25px 粗体数字字体 `font_val`（`tools/gen_fonts.py`，仅 ASCII 96 字形，约 23.7 KB），数值与 16px 中文标签层级清晰且不拥挤；`今日已签到` 精简为 `已签到` 避免 5 字副文字与右侧数值相碰；积分 ≥ 4 位数时自动回退 `font_lg`。截图 `06_workbuddy.png` 已更新。
- **v1.5.2**（固件）：顶栏 WiFi / 串口 / 服务三个状态由文字标签改为**图标**——WiFi 扇形信号（`draw_icon_wifi()`：圆点 + 3 条圆弧）、串口 USB 插头（`draw_icon_usb()`：插头主体 + 两脚 + 线缆）、服务显示器（`draw_icon_service()`：屏幕挖空 + 支架），右对齐排布（间距 26 px、纵向居中 y=15），颜色规则不变（绿=正常、琥珀=连接中、红=失败、灰=未连接）。真机验证 `PONG fw=1.5.2`；等待页 WiFi/插头绿、显示器灰；控制台推送后三图标全绿。截图 `01_wait.png`、`02_monitor.png`、`03_voice.png`、`06_workbuddy.png`、`33~35_disk_*.png` 已重截。
- **v1.5.1**（固件）：顶栏右上角把原来单一的“已连接/未连接”拆成 **WiFi / 串口 / 服务** 三个独立状态标签（`draw_links()`；WiFi 取 `net.state`，串口取 `usb_serial_jtag_is_connected() || usb_alive()`，服务取 `ui_frame(connected)` 即控制台遥测活跃），颜色：绿=正常、琥珀=连接中、红=失败、灰=未连接；新增 `ui_set_usb_link()`；WiFi 子页（输入密码/连接中/列表）不再用右侧提示文字，统一显示三状态条。真机验证：仅 USB 供电/联网时三灯分别独立（等待页 = WiFi 绿·串口绿·服务灰；控制台推送后 = 三绿）。截图 `01_wait.png`、`02_monitor.png`、`03_voice.png`、`06_workbuddy.png`、`33~35_disk_*.png` 已更新为新顶栏。
- **v1.5.0**（固件）/ **v1.2.0**（控制台）：新增**负一屏「硬盘」**（`UI_PAGE_DISK = 4`，位于电脑监控左侧，电脑监控页右滑进入；顶栏改为 5 段页签，页签/滑动顺序环形 监控→语音→积分→网络→硬盘→监控）。每屏 6 块硬盘，显示卷名、使用率、已用/总容量、读取/写入速度，卡片底色按占用比例填充；>6 块时上下滑动翻页（`ui_scroll_page()` + 标题 `硬盘 1/2` + 右侧滚动条）。协议：遥测 JSON 新增 `disks` 数组（`n/p/u/t/r/w`），行缓冲 `RX_LINE_MAX` 1024→2048，新增 `SCROLL d` 测试命令。电脑端 `Sampler` 新增 `DiskReader`（卷容量 + 物理盘读写速度，Windows 用 `DeviceIoControl` 映射卷→物理盘，POSIX 按设备名匹配），控制台监控页新增硬盘卡片、概览页五页签（硬盘在最左）。修正 11px 字体的 `. , : ;` 字距（adv 2→4），避免 `1.2 MB/s` 被看成 `12 MB/s`。真机验证：`PONG fw=1.5.0 page=4`、`TAP` 切页、9 块盘两屏翻页截图（`33~35_disk_*`）、实机推送 4 块卷（C/E/F/G）读写速度正常；README 截图 `08_pc_monitor.png`、`22_pc_overview_wifi.png` 已更新为含硬盘卡片/五页签版本。
- **夹具修订（2026-12-23）**：按用户要求先**回退上一轮的大改**（夹口加宽 2/3、螺柱加粗 5 mm、滑槽缩 12 mm 及其联动尺寸全部还原到原图），再从原图只做三处修改：
  ① **滑槽缩短 10 mm**：`build_body.py` 中后壁 `WALL_Z0/Z1 −56/−50 → −46/−40`、横梁 `BEAM_Z0 −51.5 → −41.5`、导轨 `RAIL_Z0 −51 → −41`、凸台 `BOSS_OUT_Z −58 → −48` / `BOSS_Z1 −53 → −43`、内螺纹 `TH_START −57.4 → −47.4`，圆角选边坐标同步 `−56/−50 → −46/−40`；可夹边框上限 40 → 30 mm，主体体积 41625.2 → 39126.0 mm³。
  ② **右侧电源/接口开槽整体上移 1.2 mm**：`PORT_Y0/Y1 = Y_TOP −42.8 / −5.6 → −41.6 / −4.4`，即窗槽 Y −28.8..+8.4 → −27.6..+9.6（宽 37.2 不变）。
  ③ **滑块端面做平**：删除 `build_parts.py` 中接触面 18 × 9 × 1.0 橡胶垫浅槽（`pad recess`），Z=0 接触面成为整块平面；滑爪体积 2570.2 mm³，打印件首层为完整平面。
  已重建 3 个 SLDPRT + 2 个 SLDASM、重出 `cad/ref/` 渲染图与 `print/` 下 3 件 STL/3MF。期间修复两个环境问题：pywin32 COM 类型库缓存失效（`gencache.EnsureModule`）与 `cad/test_template.prtdot` 被上一轮运行写入特征（用系统 `gb_part.prtdot` 恢复空模板），后者曾导致新特征叠加旧模型、圆角选边失败。
- **夹具修订（2026-12-22 晚）**：托架整体上移（设备顶与夹具顶齐平 Y=+14，背板加高至全高，设备上方不再凸出）；取消背面摄像头孔、保留麦克风孔与排针窗；按 PETG 重新设定配合间隙（侧壁/挡边 0.4、导轨 0.3/侧、滑爪底 0.25、螺纹径向 0.4–0.45）；外部棱边加 R0.4–R1.5 圆角；导出 `print/` 下三件打印用 STL 与整板 3MF（Bambu A1 / PETG 参数见“夹具”一节）。
- **v1.4.2**（固件）/ **v1.1.2**（控制台）：单次录音上限 20 s → **60 s**（`REC_MAX_SECONDS`）；新增 `VOICE_CANCEL` 协议——录音中切到其他页面（滑屏 / 顶栏 / K2、K0 / `PAGE` 命令）时 `voice_cancel()` 作废本次录音并通知电脑端丢弃已收 PCM（控制台语音页回“待机”）；控制台语音页 K1 说明同步更新。真机实测：重启后约 7 s 自动连回 WiFi、控制台约 8 s 内自动重连；录音 23 s 仍在录；录音中切页后 `VOICE_CANCEL` 生效、无识别无发送。新增 SolidWorks 夹具设计（见“夹具”一节）。
- **v1.4.1**（固件）/ **v1.1.1**（控制台）：语音文字改为注入**当前会话**（去掉 Ctrl+N 新开会话）；修正混排字体基线，`正在聆听 0 秒` 的数字不再下沉歪斜（`mix_shift()` 按字库对齐 16px 中文行）。
- **v1.4.0**（固件）：新增 WiFi STA 传输（TCP 8266，与 USB 同一行协议）、UDP 8267 发现（`BOX3_DISCOVER`/`BOX3_HERE`）、设备端「无线网络」页（扫描/键盘/连接/失败原因/忘记网络）、NVS 凭据与开机自动重连、BLE（NimBLE）配网 GATT 服务、帧缓冲移入 PSRAM 释放内部 RAM、修复开机幽灵输入；`PONG`/`VER`/`WIFI` 增加网络字段；新增 `WIFI`/`WIFI_SCAN`/`TAP`/`REBOOT` 命令。
- **v1.1.0**（控制台）：新增「无线网络」页（连接方式、蓝牙配网向导、局域网发现、协议说明）、自动/WiFi/串口连接策略与回退、UDP 发现，WiFi 链路下的监控/截图/语音/积分/固件页全部可用；`box3_ble.py` 命令行工具。
- **v1.3.0**（固件）：三页重设计（中文 UI、滑动切页、K2/K1/K0 映射）、触摸/语音/积分签到、PSRAM 影子缓冲。
- **v1.0.0 ~ v1.2.0**：初版监控固件与串口链路、控制台基础能力、WorkBuddy 积分与离线语音。

## 第三方组件与致谢

本项目主体代码以 MIT 开源；以下第三方组件各自遵守其原许可证，二进制/模型文件随仓库或 EXE 分发时保留原版权声明：

| 组件 | 用途 | 许可证 |
| --- | --- | --- |
| [ESP-IDF](https://github.com/espressif/esp-idf) + ESP32-S3 SDK 组件 | 固件框架、驱动、NimBLE、FreeRTOS | Apache-2.0 |
| [sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx) 与 `paraformer-zh-small-2024-03-09` 模型 | 离线中文语音识别（`pc/models/`，约 78 MB，随 EXE 内嵌） | Apache-2.0 |
| [Vue 3](https://vuejs.org/) / [Vite](https://vite.dev/) / [Electron](https://www.electronjs.org/) | 控制台前端与原生窗口 | MIT / MIT / MIT |
| [pystray](https://github.com/moses-palmer/pystray)、[pywin32](https://github.com/mhammond/pywin32)、[PyInstaller](https://pyinstaller.org/) | 托盘图标、Windows API、EXE 打包 | LGPL-3.0 / PSF / GPL-2.0-with-exception |
| [esptool](https://github.com/espressif/esptool) | 「版本更新」页烧录固件（单文件 EXE 内置，`--esptool` 转发调用） | GPL-2.0-or-later |
| [pyserial](https://github.com/pyserial/pyserial)、[psutil](https://github.com/giampaolo/psutil)、[bleak](https://github.com/hbldh/bleak)、[NumPy](https://numpy.org/) | 串口、系统监控、BLE、音频数组 | BSD-3 / BSD-3 / MIT / BSD-3 |
| [holiday-cn](https://github.com/NateScarlet/holiday-cn) | 国务院放假调休 JSON 自动采集数据源（运行时联网获取，仅缓存结果、不随仓库分发） | MIT（数据来自国务院办公厅通知） |
| [SolidWorks 2024](https://www.solidworks.com/) | CAD 脚本的建模/渲染宿主（**不含在仓库中**，脚本需本机安装） | 商业软件 |

硬件资料参考正点原子 DNESP32S3B3 文档；WorkBuddy 积分签到思路参考社区项目，见下。

## 参考

- 正点原子 BOX3 在线文档（LCD / 触摸 / AW9523B）：<https://wiki.alientek.com/docs/Boards/IoT/DNESP32S3B3/start-guide/dnesp32s3b3-introduction/>
- 触摸实验（CHSC5432 协议与坐标公式）：<https://wiki.alientek.com/docs/Boards/IoT/DNESP32S3B3/example-idf/touch>
- Zephyr `input_chsc5x.c`（事件帧字段、按下/释放位）：<https://github.com/tiacsys/zephyr/blob/tiacsys/v4.5-branch/drivers/input/input_chsc5x.c>
- 小智 AI BOX3 板级定义（ES7210/ES8311 引脚与音频初始化）：<https://github.com/78/xiaozhi-esp32>
- NimBLE（ESP-IDF BLE 协议栈）与 ESP-IDF WiFi 文档：<https://docs.espressif.com/projects/esp-idf/en/latest/esp32s3/api-guides/ble/index.html>
- Bleak（跨平台 BLE 客户端）：<https://github.com/hbldh/bleak>
- sherpa-onnx 离线语音识别与模型：<https://github.com/k2-fsa/sherpa-onnx/releases>
- Vue 3 / Vite / Electron 官方文档：<https://vuejs.org/>、<https://vite.dev/>、<https://www.electronjs.org/>
- WorkBuddy 签到 oracle 思路参考：<https://github.com/codeLong1024/workbuddy-checkin>
