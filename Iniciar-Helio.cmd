@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    echo Primero ejecute Instalar-Helio.cmd.
    pause
    exit /b 1
)
".venv\Scripts\python.exe" -m helio
if errorlevel 1 pause
