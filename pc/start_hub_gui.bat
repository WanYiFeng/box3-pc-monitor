@echo off
chcp 65001 >nul
rem BOX3 桌面助手 · 跨平台控制台启动器
rem 优先使用 Electron 原生窗口；未安装 Electron 时回退到 Python 后端 + 浏览器应用窗口
cd /d "%~dp0.."
if exist "pc\gui\node_modules\electron\dist\electron.exe" (
  set "ELECTRON_RUN_AS_NODE="
  start "" "pc\gui\node_modules\electron\dist\electron.exe" "pc\gui"
) else (
  python "pc\box3_hub_gui.py" %*
)
