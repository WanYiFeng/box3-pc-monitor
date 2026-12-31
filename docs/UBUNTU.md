# Ubuntu 部署指南（监控模式）

本文档说明如何在 **Ubuntu 22.04 / 24.04 / 26.04** 上部署 BOX3 控制台。控制台在 Linux 上会自动切换到**监控模式**：只开放「设备概览 / 无线网络 / 电脑监控」，Windows 版功能（语音助手、签腾讯、豆包签到、息屏设置、版本更新、固件烧录）自动隐藏并在后端拒绝调用。

> **Ubuntu 无桌面（Server / headless）可以运行**：后端是纯 Python HTTP 服务，不依赖桌面环境。无桌面时自动启用 headless 模式（没有 `DISPLAY`/`WAYLAND_DISPLAY`，或没有 `XDG_CURRENT_DESKTOP`/`DESKTOP_SESSION` 桌面会话标记；可用 `BOX3_HEADLESS=1/0` 强制指定），开机自启改用 **systemd 用户服务**，通过 SSH 隧道或局域网浏览器远程访问控制台即可。详见[无桌面 Ubuntu Server](#无桌面-ubuntu-serverheadless)。

---

## 1. 功能支持矩阵

| 功能 | Ubuntu 桌面版 | Ubuntu 无桌面版 (Server) | 说明 |
| --- | --- | --- | --- |
| 电脑监控（CPU/内存/网速/磁盘/GPU/功耗） | ✅ | ✅ | 传感器读 sysfs (hwmon / RAPL) + NVML；读不到显示 `--` |
| 设备概览 / 设备屏预览 / 控制 | ✅ | ✅ | 浏览器访问控制台即可 |
| 无线网络（扫描/配网/设备 WiFi 连接） | ✅ | ✅ | 走串口或 WiFi TCP/UDP |
| USB 串口连接 ESP32-S3 | ✅ | ✅ | 需 `dialout` 组权限（见下文） |
| 开机自启 | ✅ XDG autostart（登录桌面后启动） | ✅ systemd 用户服务（配 linger 可未登录启动） | 自动识别，无需手动切换 |
| 系统托盘 | ❌ | ❌ | Linux 监控模式不启用，用浏览器访问控制台 |
| 自动打开浏览器窗口 | ✅ | ❌（无界面，日志会打印访问地址） | 无桌面请用 SSH 隧道 / `--host` |
| 腾讯/豆包语音助手、签腾讯、豆包签到 | ❌ | ❌ | Windows 专属，Linux 隐藏 |
| 息屏设置、版本更新、固件烧录 | ❌ | ❌ | Windows 专属，Linux 隐藏 |

已验证环境：Ubuntu 22.04.5 LTS（Python 3.12，内核 6.6）无桌面云主机实测通过。24.04 / 26.04 使用相同的 sysfs、systemd、XDG 标准接口，代码未做版本硬判断；但尚未逐个版本实机验证。

---

## 2. 准备工作

控制台在 Ubuntu 上只需要 Python 3 和少量纯 Python 依赖，**不需要 Node.js / Electron**（`pc/gui/dist` 已随仓库提交了构建好的前端静态文件）。

```bash
sudo apt update
sudo apt install -y python3 python3-venv python3-pip git curl
```

* 需要能访问 GitHub 拉取代码：`git clone https://github.com/WanYiFeng/box3-pc-monitor.git`
* 如果用 USB 串口直连设备，还需要把当前用户加入 `dialout` 组（下一步）。
* 如果要用显卡监控（NVIDIA），请先安装并确认 `nvidia-smi` 正常；否则显卡相关项自动显示 `--`，不影响其它监控。

---

## 3. 快速部署（源码运行）

```bash
# 1) 获取代码
cd ~
git clone https://github.com/WanYiFeng/box3-pc-monitor.git
cd box3-pc-monitor

# 2) 创建虚拟环境并安装 Linux 依赖（不需要 pywin32 / pystray）
python3 -m venv .venv
. .venv/bin/activate
pip install -r pc/requirements-linux.txt

# 3) USB 串口权限：加入 dialout 组（重新登录或 newgrp 后生效）
sudo usermod -aG dialout "$USER"
# 当前终端临时生效可执行：newgrp dialout
```

### 启动

```bash
# 前台运行（推荐先这样验证；Ctrl+C 退出）
python3 pc/box3_hub_gui.py --no-browser --port 8765
```

也可以用仓库自带启动脚本（Linux 会直接执行 Python 后端）：

```bash
./pc/start_hub_gui.sh --no-browser --port 8765
```

启动成功后本机访问 `http://127.0.0.1:8765/`。后台长期运行见下面各系统的「开机自启」章节，或临时用：

```bash
nohup .venv/bin/python pc/box3_hub_gui.py --no-browser --silent >/tmp/box3-console.log 2>&1 &
```

> `--silent` 表示不打开浏览器窗口、只提供服务；`--port` 默认 8765（被占用时会自动顺延到后面可用端口，实际端口见日志 / 数据目录端口文件）。

### 数据目录

Linux 上运行时数据遵循 XDG 规范，存放在：

```
~/.local/share/box3-console/
```

包含缓存、日志、截图、运行锁（`.hub.lock`）等，不会写入 git 仓库目录。需要清空配置或排查数据时看这里。

---

## 4. 访问控制台

### 4.1 本机桌面访问

桌面版直接浏览器打开 `http://127.0.0.1:8765/`；默认启动会自动尝试打开浏览器窗口。若使用 `--no-browser` 或 `--silent` 则手动打开上述地址。

### 4.2 无桌面 / 远程访问（推荐 SSH 隧道，安全）

默认只监听 `127.0.0.1`，不对局域网/公网暴露。SSH 隧道不需要开放任何额外端口，也不会暴露控制台：

```bash
# 在你自己电脑（Windows / macOS）的终端执行：
ssh -L 8765:127.0.0.1:8765 <用户名>@<Ubuntu主机IP>

# 保持 SSH 连接，然后在自己电脑浏览器访问：
# http://127.0.0.1:8765/
```

控制台没有登录鉴权。**不要直接暴露到公网**。如果确实需要局域网内其它设备直接访问，可以显式指定监听地址（仅限可信内网，并配合防火墙）：

```bash
# 在 Ubuntu 主机上启动：
.venv/bin/python pc/box3_hub_gui.py --no-browser --silent --host 0.0.0.0 --port 8765

# 如启用了 ufw，只放行局域网网段（示例：192.168.1.0/24）
sudo ufw allow from 192.168.1.0/24 to any port 8765 proto tcp
```

> `--host` 默认也可以通过环境变量 `BOX3_HOST` 指定。使用 `0.0.0.0` 时日志里的本机地址仍为 `http://127.0.0.1:8765/`，局域网设备请访问 `http://<Ubuntu主机IP>:8765/`。

---

## 5. 设备连接

设备端固件与 Windows 共用，**无需为 Ubuntu 重新烧录固件**。两种连接方式：

1. **WiFi（推荐，免 USB 线）**：设备连上 2.4G WiFi 后监听 TCP 8266，控制台在概览页点「发现设备」或自动发现（UDP 广播 8267）。设备端配网/电脑 BLE 配网均走控制台「无线网络」页。若服务器有多网卡或防火墙拦截 UDP 广播，可在设备页手动填入设备 IP。
2. **USB 串口**：ESP32-S3 通过内置 USB CDC 一般在 `/dev/ttyACM0`（不同机器可能是 `/dev/ttyUSB0`）。需要：
   - 当前用户属于 `dialout` 组：`id -nG` 应包含 `dialout`；刚加入后需重新登录 SSH / 桌面会话。
   - 无桌面服务器如果用 USB 直连，串口设备权限由 udev 自动赋予 `dialout` 组，一般无需额外规则。
   - 在控制台「设备概览」页选择对应串口连接；如果显示无权限，检查 `ls -l /dev/ttyACM0`。

---

## 6. 开机自启

控制台会自动识别当前是否有桌面环境，无需手动改配置：

### 6.1 Ubuntu 桌面版（XDG autostart）

在控制台「设备概览 → 开机自启」打开开关，会写入：

```
~/.config/autostart/box3-console.desktop
```

内容等价于：

```ini
[Desktop Entry]
Type=Application
Name=BOX3 Console
Exec="<Python路径>" "<仓库绝对路径>/pc/box3_hub_gui.py" --no-browser --silent
Path=<仓库绝对路径>
Terminal=false
StartupNotify=false
X-GNOME-Autostart-enabled=true
```

登录 Ubuntu 桌面后自动后台启动监控服务，浏览器访问 `http://127.0.0.1:8765/`。关闭开关即删除该文件。想立刻生效可重新登录，或直接手动启动一次服务。

### 6.2 无桌面 Ubuntu Server（systemd 用户服务）

检测到没有 `DISPLAY` / `WAYLAND_DISPLAY` 时，控制台自动改用 systemd 用户服务。在控制台「设备概览 → 开机自启」打开开关（或手动写入）会生成：

```
~/.config/systemd/user/box3-console.service
```

等价内容（请把 `<REPO>` 换成你的仓库绝对路径，`<PYTHON>` 换成实际 Python，例如 `.venv/bin/python`）：

```ini
[Unit]
Description=BOX3 Console (Ubuntu monitor mode)
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
WorkingDirectory=<REPO>
ExecStart=<PYTHON> <REPO>/pc/box3_hub_gui.py --no-browser --silent
Restart=on-failure
RestartSec=5
Environment=PYTHONUNBUFFERED=1

[Install]
WantedBy=default.target
```

**关键一步：允许用户服务在未登录时开机启动**（只需执行一次）：

```bash
sudo loginctl enable-linger "$USER"
```

验证 linger：`loginctl show-user "$USER" -p Linger` 应输出 `Linger=yes`。

手动开启 / 启动命令：

```bash
systemctl --user daemon-reload
systemctl --user enable --now box3-console.service
systemctl --user status box3-console.service --no-pager
```

> 通过控制台开关写入时，服务里记录的 Python 是**当前运行控制台进程的解释器**。建议先用虚拟环境里的 Python 启动控制台再在页面打开自启开关；如果你手动创建 unit，务必填写 `.venv/bin/python` 的绝对路径。
>
> 某些精简容器/无 systemd 的环境里 `systemctl --user` 不可用，控制台会退而写入 unit 文件和 `default.target.wants` 软链；在完整 Ubuntu Server 上 systemd 正常。若 `systemctl --user` 报 `Failed to connect to bus`，请确认 `/run/user/$UID` 存在、以普通用户（非 root）登录，或设置 `XDG_RUNTIME_DIR=/run/user/$(id -u)`。

### 6.3 手动前台/后台运行（不使用自启）

```bash
# 后台 + 日志
cd ~/box3-pc-monitor
nohup .venv/bin/python pc/box3_hub_gui.py --no-browser --silent > ~/box3-console.log 2>&1 &
tail -f ~/box3-console.log
```

---

## 7. 传感器与权限

Linux 上不需要 AIDA64 / LHM / PawnIO，传感器直接读内核 sysfs：

| 指标 | 来源 | 读不到的典型原因 |
| --- | --- | --- |
| CPU 温度 | `/sys/class/hwmon`（Intel `coretemp` 的 `Package`；AMD `k10temp` 的 `Tdie`/`Tctl`；`zenpower`），回退 `/sys/class/thermal`（`x86_pkg_temp` 等） | 虚拟机 / 无温度传感器的 CPU → 显示 `--` |
| 内存温度 | `/sys/class/hwmon` 的 `spd5118`（DDR5 SPD）、`jc42` 等 | 桌面内存条无 SPD 温度传感器 / 未加载 `spd5118` 驱动 → 显示 `--` |
| CPU 功耗 | `/sys/class/powercap` 的 `intel-rapl`（兼容新旧目录布局、处理计数器回绕），回退 `amd_energy` hwmon 或 `power*_average` | 权限不足（`energy_uj` 仅 root 可读）、老 CPU 无 RAPL、容器内未挂载 → 显示 `--` |
| GPU 利用率/温度/显存/功耗 | NVIDIA NVML（`nvidia-ml-py`，与 Windows 相同） | 未装 NVIDIA 驱动 / AMD/Intel 显卡 → 显卡和显存显示未检测到 |
| 磁盘读写 | `psutil.disk_io_counters`（自动过滤 snap/loop/iso9660，解析 `/dev/mapper`） | 容器内无权限/无块设备 |

### 7.1 RAPL 权限放开（CPU 功耗显示 `--` 时）

先确认是不是权限问题：

```bash
ls -l /sys/class/powercap/intel-rapl*/energy_uj /sys/class/powercap/intel-rapl/*/energy_uj 2>/dev/null
cat /sys/class/powercap/intel-rapl:0/energy_uj 2>&1 | head -1
```

如果提示 `Permission denied`，任选一种方式放开（推荐 udev 规则，持久化）：

```bash
# 方式 A：写 udev 规则，重启后仍有效
sudo tee /etc/udev/rules.d/99-box3-rapl.rules >/dev/null <<'EOF'
SUBSYSTEM=="powercap", ACTION=="add", RUN+="/bin/sh -c 'chmod a+r /sys%p/energy_uj /sys%p/max_energy_range_uj 2>/dev/null'"
EOF
sudo udevadm control --reload-rules
sudo udevadm trigger
```

或者临时放开（重启失效）：

```bash
sudo chmod a+r /sys/class/powercap/intel-rapl*/energy_uj 2>/dev/null
sudo chmod a+r /sys/class/powercap/intel-rapl/*/energy_uj 2>/dev/null
```

CPU 温度 / 内存温度可以用 `sudo apt install lm-sensors && sensors` 对照确认传感器是否存在。内存 SPD 温度可能需要加载驱动：`sudo modprobe spd5118`（DDR5）。

### 7.2 GPU 监控

```bash
nvidia-smi                       # 确认驱动正常
nvidia-smi --query-gpu=utilization.gpu,temperature.gpu,memory.used,memory.total,power.draw --format=csv
```

驱动已正常但 `nvidia-ml-py` 导入失败时，确认在虚拟环境内安装过：`.venv/bin/pip install -r pc/requirements-linux.txt`。控制台自带 NVML 初始化重试（v1.7.3 起），开机早期驱动尚未就绪时会在几秒后自动恢复，无需重启控制台。

---

## 8. 验证部署

```bash
# 1) 服务状态与日志
systemctl --user status box3-console.service --no-pager
journalctl --user -u box3-console.service -n 80 --no-pager

# 2) 接口自检（应返回 version / platform=linux / monitor_only=true / tabs）
curl -s http://127.0.0.1:8765/api/state | python3 -c "import sys,json; d=json.load(sys.stdin); print({k:d.get(k) for k in ('version','platform','server_port')}); print(d.get('capabilities',{}).get('os_version'), d.get('capabilities',{}).get('monitor_only'), d.get('capabilities',{}).get('tabs'), 'headless=', d.get('capabilities',{}).get('headless'))"

# 3) 应用信息（自启方式：桌面 xdg / 无桌面 systemd）
curl -s http://127.0.0.1:8765/api/app | python3 -m json.tool | head -40

# 4) 浏览器访问静态页面（返回 200 即正常）
curl -sI http://127.0.0.1:8765/ | head -1
```

预期（Ubuntu 22.04 无桌面）：

* `/api/state`：`platform=linux`、`version=1.7.5`、`capabilities.monitor_only=true`、`tabs=['overview','wifi','monitor']`、`capabilities.headless=true`（有桌面会话且存在 `DISPLAY` 时为 `false`）
* `/api/app`：`autostart.method` 为 `systemd`（无桌面）或 `xdg`（有桌面），`autostart.available=true`；无桌面还会带 `autostart.linger`（是否已开启 linger）
* 控制台页面只显示侧边栏「设备概览 / 无线网络 / 电脑监控」三个页签

---

## 9. 常见问题排查

| 现象 | 排查 / 解决 |
| --- | --- |
| 页面打不开 / `curl` 连接失败 | 确认服务在跑：`systemctl --user status box3-console` 或看启动终端日志；确认端口（日志会打印 `http://127.0.0.1:<port>/`）；远程访问请先建 SSH 隧道 |
| 串口找不到设备 / 无权限 | `ls -l /dev/ttyACM* /dev/ttyUSB*`；确认当前用户在 `dialout` 组（`id -nG`），加入后重新登录；检查 USB 数据线是否支持数据 |
| 无线网络扫描/发现不到设备 | 设备与 Ubuntu 主机需在同一 2.4G 局域网；服务器防火墙放行 UDP 8267 广播 / TCP 8266 回包；或手动输入设备 IP |
| CPU 功耗 `--` | 多为 RAPL `energy_uj` 权限问题，见 7.1；虚拟机/容器可能没有 RAPL 设备，属正常降级 |
| CPU / 内存温度 `--` | 运行 `sensors` 看系统是否有对应 hwmon；虚拟机通常无温度传感器，属正常降级 |
| 显卡/显存显示未检测到 | 检查 `nvidia-smi`；AMD/Intel 显卡暂不支持；确认用 `.venv/bin/pip` 安装了 `nvidia-ml-py` |
| 开机没自启（无桌面） | 打开控制台自启开关后执行 `sudo loginctl enable-linger "$USER"`；`systemctl --user is-enabled box3-console.service` 应为 `enabled`；查看 `journalctl --user -u box3-console.service` |
| 开机没自启（桌面） | 确认 `~/.config/autostart/box3-console.desktop` 存在；某些桌面环境需在「启动应用程序」中启用；控制台日志中应有启动记录 |
| 端口 8765 被占用 | 传 `--port 其他端口`，或查看日志自动顺延后的实际端口；数据目录端口文件也会记录 |
| `systemctl --user` 报 bus 错误 | 以普通用户登录（非 `su`/`sudo`），确认 `XDG_RUNTIME_DIR=/run/user/$(id -u)`；容器需 systemd 运行环境 |

日志位置：systemd 用户服务用 `journalctl --user -u box3-console.service -f`；手动运行时看终端输出或重定向的日志文件；数据目录在 `~/.local/share/box3-console/`。

---

## 10. 更新与卸载

### 更新

```bash
cd ~/box3-pc-monitor
git pull --ff-only
# 如 requirements-linux.txt 有变化：
. .venv/bin/activate && pip install -r pc/requirements-linux.txt
# 重启后台服务（如果用了 systemd 自启）
systemctl --user restart box3-console.service
```

> Ubuntu 监控模式不包含「版本更新」页（Windows 专属），更新通过 `git pull` 完成；设备端固件与 Windows 共用，无需在 Ubuntu 上烧录。

### 卸载

```bash
systemctl --user disable --now box3-console.service 2>/dev/null || true
rm -f ~/.config/systemd/user/box3-console.service
rm -f ~/.config/systemd/user/default.target.wants/box3-console.service
rm -f ~/.config/autostart/box3-console.desktop
systemctl --user daemon-reload 2>/dev/null || true
# 可选：删除运行数据
rm -rf ~/.local/share/box3-console
# 可选：删除代码与虚拟环境
# rm -rf ~/box3-pc-monitor
```
