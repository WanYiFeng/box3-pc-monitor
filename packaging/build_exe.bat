@echo off
chcp 65001 >nul
rem BOX3 desktop console - rebuild the standalone EXE with PyInstaller
cd /d "%~dp0.."
python -m PyInstaller --noconfirm --distpath dist --workpath build/pyinstaller packaging/BOX3Console.spec
if errorlevel 1 (
  echo.
  echo [FAILED] PyInstaller build failed, see output above.
  pause
  exit /b 1
)
echo.
echo [OK] dist\BOX3Console\BOX3Console.exe
pause
