#!/usr/bin/env bash
# BOX3 桌面助手 · 跨平台控制台启动器（macOS / Linux）
# Linux (Ubuntu 22.04/24.04/26.04) 为监控模式：启动 Python 后端并用默认浏览器打开控制台；
# 仅监控不需要 Node/Electron，也不需要 Windows 专用依赖。
set -e
cd "$(dirname "$0")/.."
if [ "$(uname -s)" = "Linux" ]; then
  exec python3 pc/box3_hub_gui.py "$@"
fi
if command -v npx >/dev/null 2>&1 && [ -d "pc/gui/node_modules/electron" ]; then
  cd pc/gui
  exec npx electron . "$@"
else
  exec python3 pc/box3_hub_gui.py "$@"
fi
