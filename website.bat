@echo off
rem Start de website (met reserveren en beheer) en open hem in de browser.
rem Reserveringen komen in de database, zodat de camera de slagboom opent.
rem Stoppen: Ctrl + C in dit venster.
cd /d "%~dp0"st
if not exist ".venv\Scripts\python.exe" (
    echo .venv ontbreekt. Zie README, stap 14b.
    exit /b 1
)
".venv\Scripts\python.exe" -m kenteken.website %*
