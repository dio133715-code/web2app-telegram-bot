@echo off
setlocal
title Web2App Bot - Menghentikan Bot

echo [*] Menghentikan proses Web2App Telegram Bot...

if not exist "logs\bot.pid" goto :fallback_stop
set /p BOT_PID=<logs\bot.pid
if "%BOT_PID%"=="" goto :fallback_stop

taskkill /PID %BOT_PID% /F /T >nul 2>&1
if errorlevel 1 goto :fallback_stop
echo [OK] Proses bot dengan PID %BOT_PID% berhasil dihentikan.
del /q "logs\bot.pid" >nul 2>&1
pause
exit /b 0

:fallback_stop
wmic process where "CommandLine like '%%bot.py%%' and Name='python.exe'" call terminate >nul 2>&1
if exist "logs\bot.pid" del /q "logs\bot.pid" >nul 2>&1
echo [OK] Perintah penghentian bot selesai dijalankan.
pause
endlocal
