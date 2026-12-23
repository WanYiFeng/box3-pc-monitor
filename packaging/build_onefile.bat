@echo off
chcp 65001 >nul
rem BOX3 desktop console - build the SINGLE-FILE EXE with PyInstaller
cd /d "%~dp0.."
python -m PyInstaller --noconfirm --distpath dist --workpath build/pyinstaller-onefile packaging/BOX3Console-onefile.spec
if errorlevel 1 (
  echo.
  echo [FAILED] PyInstaller build failed, see output above.
  pause
  exit /b 1
)
echo.
echo [OK] dist\BOX3Console.exe  ^(single file, no other files required^)
pause
