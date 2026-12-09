@echo off
cd /d "%~dp0"
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0setup_local.ps1"
if errorlevel 1 (
    echo No se completo la preparacion. Revise el mensaje anterior.
) else (
    echo Puede abrir Iniciar-Helio.vbs.
)
pause
