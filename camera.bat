@echo off
rem Start de kentekencamera met de juiste Python (.venv), waar je ook bent.
rem Gebruik:  camera.bat            (camera uit .env)
rem           camera.bat --lijst    (welke camera's zijn er?)
rem           camera.bat --camera 2
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    echo .venv ontbreekt. Zie README, stap 14b.
    exit /b 1
)
".venv\Scripts\python.exe" -m kenteken.camera %*
