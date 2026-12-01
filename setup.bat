@echo off
setlocal EnableDelayedExpansion
title Web2App Bot - Setup Android SDK Tanpa Android Studio

echo ==============================================================
echo   Web2App Telegram Bot - Setup Android SDK - Tanpa Android Studio
echo ==============================================================
echo.

set "SDK_DIR=%LOCALAPPDATA%\Android\Sdk"
if not "%ANDROID_HOME%"=="" set "SDK_DIR=%ANDROID_HOME%"
set "CMDLINE_URL=https://dl.google.com/android/repository/commandlinetools-win-11076708_latest.zip"
set "GRADLE_VER=8.7"
set "GRADLE_DIR=%LOCALAPPDATA%\Gradle\gradle-%GRADLE_VER%"
set "GRADLE_URL=https://services.gradle.org/distributions/gradle-%GRADLE_VER%-bin.zip"

echo [1/6] Memeriksa Python 3.11+...
where python >nul 2>&1
if errorlevel 1 (
    echo [ERROR] Python belum terpasang. Instal Python 3.11+ terlebih dahulu.
    pause
    exit /b 1
)
python --version

echo.
echo [2/6] Memeriksa Java JDK 17+...
where java >nul 2>&1
if errorlevel 1 (
    echo [ERROR] Java JDK tidak ditemukan!
    echo Silakan instal Eclipse Temurin JDK 17 dari https://adoptium.net/
    echo Lalu jalankan kembali setup.bat.
    pause
    exit /b 1
)
java -version
where keytool >nul 2>&1
if errorlevel 1 (
    echo [PERINGATAN] keytool tidak ditemukan di PATH. Pastikan Anda menginstal JDK, bukan JRE saja.
)

echo.
echo [3/6] Memeriksa Android SDK Command Line Tools di: %SDK_DIR%
set "SDKMANAGER=%SDK_DIR%\cmdline-tools\latest\bin\sdkmanager.bat"

if exist "%SDKMANAGER%" goto :sdk_ready

echo [*] Android SDK Command Line Tools belum ditemukan. Mengunduh...
if not exist "%SDK_DIR%\cmdline-tools" mkdir "%SDK_DIR%\cmdline-tools"
powershell -NoProfile -ExecutionPolicy Bypass -Command "Invoke-WebRequest -Uri '%CMDLINE_URL%' -OutFile '%TEMP%\cmdline-tools.zip'"
if errorlevel 1 (
    echo [ERROR] Gagal mengunduh Android SDK Command Line Tools. Periksa koneksi internet Anda.
    pause
    exit /b 1
)

echo [*] Mengekstrak Command Line Tools...
if exist "%TEMP%\cmdline-extract" rmdir /s /q "%TEMP%\cmdline-extract"
powershell -NoProfile -ExecutionPolicy Bypass -Command "Expand-Archive -Path '%TEMP%\cmdline-tools.zip' -DestinationPath '%TEMP%\cmdline-extract' -Force"

if exist "%SDK_DIR%\cmdline-tools\latest" rmdir /s /q "%SDK_DIR%\cmdline-tools\latest"
move "%TEMP%\cmdline-extract\cmdline-tools" "%SDK_DIR%\cmdline-tools\latest" >nul
del /q "%TEMP%\cmdline-tools.zip" >nul 2>&1
rmdir /s /q "%TEMP%\cmdline-extract" >nul 2>&1
echo [OK] Command Line Tools terpasang di %SDK_DIR%\cmdline-tools\latest
goto :install_sdk_pkgs

:sdk_ready
echo [OK] Android SDK Command Line Tools sudah tersedia.

:install_sdk_pkgs
echo.
echo [4/6] Menyetujui lisensi Android SDK dan menginstal paket wajib...
echo [INFO] Paket Android SDK memerlukan persetujuan lisensi resmi Google.
echo.
set /p ACCEPT_LIC="Setujui lisensi Android SDK Google? (Y/N): "
if /i not "%ACCEPT_LIC%"=="Y" (
    echo [BATAL] Instalasi Android SDK dibatalkan karena lisensi belum disetujui.
    pause
    exit /b 1
)

powershell -NoProfile -ExecutionPolicy Bypass -Command "1..30 | ForEach-Object { 'y' } | & '%SDKMANAGER%' --sdk_root='%SDK_DIR%' --licenses"

echo [*] Menginstal platform-tools, platforms;android-34, dan build-tools;34.0.0...
call "%SDKMANAGER%" --sdk_root="%SDK_DIR%" "platform-tools" "platforms;android-34" "build-tools;34.0.0"
if errorlevel 1 (
    echo [ERROR] Gagal menginstal komponen Android SDK.
    pause
    exit /b 1
)

echo.
echo [5/6] Mengatur environment variable ANDROID_HOME dan PATH...
setx ANDROID_HOME "%SDK_DIR%" >nul
set "ANDROID_HOME=%SDK_DIR%"
powershell -NoProfile -ExecutionPolicy Bypass -Command "$sdk = '%SDK_DIR%'; $cur = [Environment]::GetEnvironmentVariable('Path', 'User'); $adds = @(\"$sdk\cmdline-tools\latest\bin\", \"$sdk\platform-tools\", \"$sdk\build-tools\34.0.0\"); foreach ($a in $adds) { if ($cur -notlike \"*$a*\") { $cur = \"$cur;$a\" } }; [Environment]::SetEnvironmentVariable('Path', $cur.Trim(';'), 'User')"
echo [OK] ANDROID_HOME=%SDK_DIR%

echo.
echo [6/6] Memeriksa Gradle %GRADLE_VER% dan menyiapkan Gradle Wrapper template...
where gradle >nul 2>&1
if not errorlevel 1 goto :gradle_ready

if exist "%GRADLE_DIR%\bin\gradle.bat" goto :gradle_path
echo [*] Mengunduh Gradle %GRADLE_VER%...
if not exist "%LOCALAPPDATA%\Gradle" mkdir "%LOCALAPPDATA%\Gradle"
powershell -NoProfile -ExecutionPolicy Bypass -Command "Invoke-WebRequest -Uri '%GRADLE_URL%' -OutFile '%TEMP%\gradle.zip'"
powershell -NoProfile -ExecutionPolicy Bypass -Command "Expand-Archive -Path '%TEMP%\gradle.zip' -DestinationPath '%LOCALAPPDATA%\Gradle' -Force"
del /q "%TEMP%\gradle.zip" >nul 2>&1

:gradle_path
set "PATH=%GRADLE_DIR%\bin;%PATH%"
powershell -NoProfile -ExecutionPolicy Bypass -Command "$g = '%GRADLE_DIR%\bin'; $cur = [Environment]::GetEnvironmentVariable('Path', 'User'); if ($cur -notlike \"*$g*\") { [Environment]::SetEnvironmentVariable('Path', \"$cur;$g\".Trim(';'), 'User') }"

:gradle_ready
if not exist "templates\android\gradle\wrapper\gradle-wrapper.jar" (
    echo [*] Membuat Gradle Wrapper di templates\android...
    pushd templates\android
    call gradle wrapper --gradle-version %GRADLE_VER%
    popd
)

echo.
echo ==============================================================
echo   SETUP SELESAI! Jalankan check_environment.bat untuk verifikasi.
echo   Catatan: Tutup dan buka ulang terminal agar PATH baru aktif.
echo ==============================================================
pause
endlocal
