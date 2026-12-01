@echo off
rem Start het overzichtsportaal voor de beheerder en open het in de browser.
rem Stoppen: Ctrl + C in dit venster.
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    echo .venv ontbreekt. Zie README, stap 14b.
    exit /b 1
)
".venv\Scripts\python.exe" -m kenteken.overzicht %*
