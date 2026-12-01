@echo off
setlocal EnableDelayedExpansion
title Web2App Telegram Bot

echo ========================================================
echo   Menjalankan Web2App Telegram Bot...
echo ========================================================

if not exist ".env" (
    echo [ERROR] File .env tidak ditemukan!
    echo Salin .env.example menjadi .env lalu isi TELEGRAM_BOT_TOKEN.
    pause
    exit /b 1
)

if not exist "logs" mkdir logs

if exist "venv\Scripts\activate.bat" (
    call venv\Scripts\activate.bat
) else (
    echo [PERINGATAN] Virtual environment tidak ditemukan, menggunakan Python sistem.
)

if "%ANDROID_HOME%"=="" (
    if exist "%LOCALAPPDATA%\Android\Sdk" (
        set "ANDROID_HOME=%LOCALAPPDATA%\Android\Sdk"
    )
)

echo [*] Bot aktif. Tekan Ctrl+C untuk menghentikan atau jalankan stop.bat.
python bot.py
if errorlevel 1 (
    echo.
    echo [ERROR] Bot berhenti dengan kode error %errorlevel%.
    echo Periksa log di logs\web2app_bot.log untuk detailnya.
    pause
)
endlocal
