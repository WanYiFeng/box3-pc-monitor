# 参与贡献

欢迎提 Issue / PR。这是一个「ESP32-S3 固件 + Windows 控制台 + 3D 打印夹具」一体项目，任何一端都可以单独改进。

## 仓库内容一览

| 目录 | 内容 | 修改后需要 |
| --- | --- | --- |
| `firmware/` | ESP-IDF v6.1 固件（C，手绘 RGB565 UI，非 LVGL） | `idf.py build` + `idf.py -p COMx flash` |
| `pc/` | Python 控制台后端（含 `updater.py` 自动更新）+ Vue 3 前端 + 离线 ASR 模型 | `npm run build`（前端）、`python pc/box3_hub_gui.py`（本地调试） |
| `packaging/` | PyInstaller 单文件 EXE 的 spec / 图标 / 构建脚本 | `packaging/build_onefile.bat` |
| `.github/workflows/release.yml` | 打 `v*` 标签自动构建固件 + EXE 并发布 GitHub Release | 见下文「发布新版本（维护者）」 |
| `cad/` | SolidWorks 2024 COM 自动化建模脚本 + SLD 源文件 + 渲染图 | `python cad/build_body.py` 等全套脚本 |
| `print/` | 3 件 STL / 3MF 打印文件 | 由 `cad/export_stl.py`、`make_parts_3mf.py` 重出 |
| `screenshots/`、`cad/ref/` | 设备 UI 截图、控制台截图、夹具渲染图 | 仅供参考 |
| `dist/BOX3Console.exe` | 开箱即用的单文件 EXE（Git LFS） | 见 `packaging/build_onefile.bat` |

## 本地开发

```bash
# 控制台（源码模式）
pip install -r pc/requirements.txt
python pc/box3_hub_gui.py            # 或 pc/start_hub_gui.bat

# 前端热更新
cd pc/gui && npm install && npm run dev
python pc/box3_hub_gui.py --dev

# 重新构建前端产物
cd pc/gui && npm run build

# 重新打包单文件 EXE
packaging/build_onefile.bat

# 固件（需要 ESP-IDF v6.1）
cd firmware && idf.py build && idf.py -p COM11 flash
```

CAD 脚本依赖 **SolidWorks 2024 + pywin32**，会自动从本机安装目录复制空零件模板到 `cad/.tmp/`（该目录不入库）。

## 提交前请检查

- 不要提交 `pc/recordings/`、`pc/.cache/`、`firmware/sdkconfig`、浏览器 profile、语音录音等本地/隐私数据；`.gitignore` 已覆盖。
- 大文件：单文件 EXE 走 Git LFS（`git lfs install` 一次即可），`pc/models/*.onnx`（78 MB）按约定直接提交，请勿反复更新该文件。
- 固件版本号同步 `firmware/main/main.c` 头注释、`firmware/CMakeLists.txt`；控制台版本号同步 `pc/box3_hub_gui.py` 的 `APP_VERSION`，并在 `README.md` 的「版本记录」补一条。
- 发布新版本前记得确认 `pc/updater.py` 的 `DEFAULT_REPO`（当前为 `WanYiFeng/box3-pc-monitor`，fork 后改成自己的 `owner/repo`）。
- 截图更新后同步 README 里对应的 `screenshots/*.png` 引用；不要把个人桌面、账号、WiFi 密码截进图里。
- 中文交流 / 中文提交信息即可；代码注释保持英文或现有风格。

## 发布新版本（维护者）

```bash
# 1) 升版本号
#    pc/box3_hub_gui.py: APP_VERSION = "1.6.0"
#    firmware/CMakeLists.txt: project(box3_pc_monitor VERSION 1.5.17)
# 2) 提交并打标签推送（tag 触发 .github/workflows/release.yml）
git commit -am "release v1.6.0"
git tag v1.6.0
git push origin main v1.6.0
```

流水线会自动构建固件（`box3_pc_monitor.bin`）与单文件控制台（`BOX3Console.exe`），生成 `update.json`（版本 + SHA-256），发布到 GitHub Releases。已安装旧版的用户在下一次自动检查时会看到「控制台有新版本」，更新重启后会提示烧录新固件。发布说明可在 Release 页面直接编辑。

> 想先本地演练：`python pc\box3_hub_gui.py --update-repo owner/repo`（或页面里填仓库）；`BOX3_UPDATE_API` 可指向本地 mock 服务测试检查/下载/替换，无需真的发版。

## 许可证

本项目整体采用 [MIT](LICENSE)。第三方依赖各自遵守其原许可证，详见 README「第三方组件与致谢」。
