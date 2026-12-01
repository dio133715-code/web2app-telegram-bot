@echo off
setlocal EnableDelayedExpansion
title Web2App Bot - Pemeriksaan Lingkungan Windows

echo ========================================================
echo   Web2App Telegram Bot - Status Lingkungan Windows
echo ========================================================
echo.

set "ERR_COUNT=0"

where python >nul 2>&1
if errorlevel 1 (
    echo [FAIL] Python      : Tidak ditemukan
    set /a ERR_COUNT+=1
) else (
    for /f "tokens=*" %%v in ('python --version 2^>^&1') do echo [PASS] Python      : %%v
)

if exist "venv\Scripts\python.exe" (
    echo [PASS] VirtualEnv  : Tersedia di folder venv
) else (
    echo [WARN] VirtualEnv  : Belum dibuat - jalankan install.bat
)

where java >nul 2>&1
if errorlevel 1 (
    echo [FAIL] Java JDK    : Tidak ditemukan - butuhkan JDK 17+
    set /a ERR_COUNT+=1
) else (
    echo [PASS] Java JDK    : Terdeteksi
)

where keytool >nul 2>&1
if errorlevel 1 (
    echo [FAIL] keytool     : Tidak ditemukan - diperlukan untuk signing APK release
    set /a ERR_COUNT+=1
) else (
    echo [PASS] keytool     : Terdeteksi
)

set "SDK_CHECK=%ANDROID_HOME%"
if "%SDK_CHECK%"=="" set "SDK_CHECK=%LOCALAPPDATA%\Android\Sdk"

if exist "%SDK_CHECK%\cmdline-tools\latest\bin\sdkmanager.bat" (
    echo [PASS] Android SDK : %SDK_CHECK%
) else (
    echo [FAIL] Android SDK : Tidak ditemukan di %SDK_CHECK% - jalankan setup.bat
    set /a ERR_COUNT+=1
)

if exist "%SDK_CHECK%\platforms\android-34" (
    echo [PASS] Platform 34 : Terpasang
) else (
    echo [FAIL] Platform 34 : Belum terpasang - jalankan setup.bat
    set /a ERR_COUNT+=1
)

if exist "%SDK_CHECK%\build-tools\34.0.0" (
    echo [PASS] Build Tools : 34.0.0 terpasang
) else (
    echo [FAIL] Build Tools : 34.0.0 belum terpasang - jalankan setup.bat
    set /a ERR_COUNT+=1
)

where gradle >nul 2>&1
if not errorlevel 1 (
    echo [PASS] Gradle      : Terdeteksi di PATH
) else if exist "templates\android\gradle\wrapper\gradle-wrapper.jar" (
    echo [PASS] Gradle      : Gradle Wrapper tersedia
) else (
    echo [FAIL] Gradle      : Tidak ditemukan - jalankan setup.bat
    set /a ERR_COUNT+=1
)

if exist ".env" (
    echo [PASS] File .env   : Tersedia
) else (
    echo [FAIL] File .env   : Belum dibuat - salin dari .env.example
    set /a ERR_COUNT+=1
)

echo.
if %ERR_COUNT% EQU 0 (
    echo [HASIL] Semua komponen siap! Jalankan start.bat untuk memulai bot.
) else (
    echo [HASIL] Ditemukan %ERR_COUNT% komponen yang belum siap. Jalankan install.bat / setup.bat.
)
echo.
pause
endlocal
