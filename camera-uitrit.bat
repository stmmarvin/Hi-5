@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    echo .venv ontbreekt. Zie README, stap 14b.
    exit /b 1
)
".venv\Scripts\python.exe" -m kenteken.camera --richting uit %*
