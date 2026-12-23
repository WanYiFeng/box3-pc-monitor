#!/usr/bin/env bash
# BOX3 桌面助手 · 跨平台控制台启动器（macOS / Linux）
set -e
cd "$(dirname "$0")/.."
if command -v npx >/dev/null 2>&1 && [ -d "pc/gui/node_modules/electron" ]; then
  cd pc/gui
  exec npx electron .
else
  exec python3 pc/box3_hub_gui.py "$@"
fi
