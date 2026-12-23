@echo off
rem BOX3 PC Monitor + Voice + WorkBuddy credits - one-click launcher (Windows)
cd /d "%~dp0"
python -c "import psutil, serial, win32clipboard, sherpa_onnx, numpy" >nul 2>nul
if errorlevel 1 (
    echo Installing python dependencies...
    python -m pip install -r requirements.txt
)
python pcmon.py
pause
