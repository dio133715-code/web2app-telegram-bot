@echo off
setlocal EnableDelayedExpansion
title Web2App Bot - Instalasi Dependensi Python

echo ========================================================
echo   Web2App Telegram Bot - Instalasi Dependensi Python
echo ========================================================
echo.

where python >nul 2>&1
if errorlevel 1 (
    echo [ERROR] Python tidak ditemukan di PATH.
    echo Unduh Python 3.11+ dari https://www.python.org/downloads/
    echo Pastikan mencentang "Add Python to PATH" saat instalasi.
    pause
    exit /b 1
)

for /f "tokens=2 delims= " %%v in ('python --version 2^>^&1') do set PY_VER=%%v
echo [OK] Python terdeteksi: %PY_VER%

if not exist "venv" (
    echo [*] Membuat virtual environment Python...
    python -m venv venv
    if errorlevel 1 (
        echo [ERROR] Gagal membuat virtual environment.
        pause
        exit /b 1
    )
)

echo [*] Mengaktifkan virtual environment dan menginstal dependensi...
call venv\Scripts\activate.bat
python -m pip install --upgrade pip
pip install -r requirements.txt
if errorlevel 1 (
    echo [ERROR] Gagal menginstal dependensi dari requirements.txt.
    pause
    exit /b 1
)

if not exist ".env" (
    copy ".env.example" ".env" >nul
    echo [INFO] File .env dibuat dari .env.example.
    echo        Silakan isi TELEGRAM_BOT_TOKEN dan ADMIN_IDS di file .env.
) else (
    echo [OK] File .env sudah tersedia.
)

echo.
echo [SELESAI] Instalasi Python selesai!
echo Langkah berikutnya:
echo   1. Jalankan setup.bat untuk menyiapkan Android SDK tanpa Android Studio.
echo   2. Isi TELEGRAM_BOT_TOKEN di file .env.
echo   3. Jalankan start.bat untuk menyalakan bot.
echo.
pause
endlocal
