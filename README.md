# Web2App Telegram Bot (Windows Local)

Bot Telegram modular untuk mengubah website menjadi aplikasi mobile **Android (APK)** secara lokal di Windows **tanpa Android Studio**, serta aplikasi **iOS (IPA)** melalui **Remote macOS Runner (GitHub Actions)** atau export **Source Project iOS (ZIP)**.

---

## 1. Fitur Utama

- **Konversi 10 Langkah Tervalidasi**: URL website, platform (Android / iOS / Keduanya), nama aplikasi (mendukung spasi), nama file aman Windows, package name Android, bundle identifier iOS, logo custom + preview, warna splash screen, orientasi layar, dan konfirmasi konfigurasi WebView.
- **Pengolahan Logo Otomatis (Pillow)**: Mendukung PNG, JPG, JPEG, WEBP; otomatis menghasilkan legacy + adaptive icon Android (`mdpi`–`xxxhdpi`), splash logo, dan seluruh ukuran AppIcon iOS (RGB tanpa alpha sesuai syarat Apple), atau logo default berbasis inisial.
- **Android Kotlin WebView Aman**: Mendukung progress bar, splash screen custom, tombol Back, pull-to-refresh opsional, layar offline + retry, upload file HTML (`<input type="file">`), download manager, routing tautan eksternal, status bar custom, `MIXED_CONTENT_NEVER_ALLOW`, dan `allowFileAccess = false`.
- **Signing Key Persisten Android**: Keystore release disimpan secara aman di folder `keystores/` per pasangan `(user, package_name)` agar update aplikasi versi berikutnya tetap kompatibel tanpa pernah mengirim keystore ke Telegram.
- **iOS Dual-Mode Transparan**:
  - **Mode A (Remote macOS Build)**: Memicu `.github/workflows/ios-build.yml` pada runner `macos-14`, menjalankan XcodeGen & `xcodebuild`, melakukan signing jika GitHub Secrets tersedia (atau fallback ke unsigned IPA), lalu mengirimkan `.ipa` ke Telegram.
  - **Mode B (Local Source Project ZIP)**: Jika remote runner belum dikonfigurasi, bot menghasilkan arsip `.zip` berisi source project Swift + WKWebView + XcodeGen yang siap dibuka di macOS/Xcode (tanpa mengklaim sebagai file `.ipa`).
- **Keamanan & Isolasi Multi-User**: Proteksi SSRF, pemblokiran `localhost`/IP private/cloud metadata (`169.254.169.254`, `metadata.google.internal`), proteksi DNS rebinding pada setiap hop redirect, rate limiting, batas concurrency global & per-user, isolasi folder sementara, secret masking pada log, dan cleanup otomatis.
- **Admin Panel Telegram**: Statistik pengguna & build, daftar pengguna, log error detail build gagal, broadcast, toggle maintenance mode, serta pengaturan dinamis batas build, ukuran file, concurrency, dan mode iOS.

---

## 2. Struktur Project

```text
web2app-telegram-bot/
├── bot.py                      # Entry point utama bot Telegram
├── config.py                   # Konfigurasi .env & SecretMaskingFilter
├── database.py                 # Skema & manajer SQLite (WAL mode)
├── requirements.txt            # Dependensi Python 3.11+
├── .env.example                # Template variabel environment
├── install.bat                 # Instalasi Python venv & dependensi
├── setup.bat                   # Setup Android SDK CLI & Gradle tanpa Android Studio
├── start.bat                   # Jalankan bot dengan 1 perintah
├── stop.bat                    # Hentikan proses bot secara bersih
├── check_environment.bat       # Diagnostik kesiapan Windows/JDK/SDK/Gradle
├── handlers/                   # Command & inline keyboard Telegram
├── services/                   # Validators, Website Checker, Icon, Android/iOS/Remote Builder
├── templates/android/          # Template Kotlin WebView + Gradle 8.7
├── templates/ios/              # Template Swift WKWebView + XcodeGen
├── .github/workflows/          # Workflow GitHub Actions macOS (ios-build.yml)
├── tests/                      # Automated test suite (23 test cases)
├── keystores/                  # Penyimpanan keystore release lokal (tidak di-commit)
├── temp/                       # Folder build sementara terisolasi
├── output/                     # Hasil build untuk fitur unduh ulang
└── logs/                       # Log aplikasi berotasi & bot.pid
```

---

## 3. Skema Database SQLite (`web2app.db`)

- **`users`**: `telegram_id` (PK), `username`, `first_name`, `last_name`, `is_banned`, preferensi default (`default_splash_color`, `default_orientation`, `default_js_enabled`, `default_pull_to_refresh`, `default_build_type`), `created_at`, `last_active_at`.
- **`builds`**: `id` (PK), `build_uuid`, `telegram_id` (FK), `website_url`, `app_name`, `platform`, `package_name`, `bundle_identifier`, `output_filename`, `output_filepath`, `splash_color`, `orientation`, `build_type`, `status`, `file_size_bytes`, `error_message`, `admin_log`, `created_at`, `completed_at`.
- **`app_settings`**: `key` (PK), `value` (JSON), `updated_at` — menyimpan toggle maintenance mode, batas build, ukuran maks file, concurrency, dan mode iOS.
- **`rate_limits`**: `id` (PK), `telegram_id`, `requested_at` — pencatatan jendela rate limit per pengguna.

---

## 4. Panduan Instalasi Windows (Tanpa Android Studio)

### Prasyarat
1. **Windows 10 atau Windows 11 (64-bit)**.
2. **Python 3.11 atau lebih baru** (unduh dari python.org, centang *Add Python to PATH*).
3. **Java JDK 17** (rekomendasi: Eclipse Temurin JDK 17 dari adoptium.net).
4. **Token Bot Telegram** dari `@BotFather` dan **Telegram User ID** Anda (untuk `ADMIN_IDS`).

### Langkah Instalasi
1. Ekstrak folder `web2app-telegram-bot` ke lokasi tanpa spasi yang terlalu panjang (misal: `C:\web2app-telegram-bot`).
2. Jalankan `install.bat` (klik ganda atau lewat Command Prompt) untuk membuat virtual environment Python, memasang dependensi, dan menyalin `.env.example` menjadi `.env`.
3. Jalankan `setup.bat` untuk:
   - Memeriksa Python & Java JDK 17.
   - Mengunduh **Android SDK Command Line Tools** resmi Google jika belum terpasang.
   - Meminta persetujuan lisensi Android SDK (ketik `Y`).
   - Memasang `platform-tools`, `platforms;android-34`, dan `build-tools;34.0.0`.
   - Mengatur `ANDROID_HOME`, `PATH`, Gradle 8.7, dan Gradle Wrapper pada `templates\android`.
4. Tutup dan buka ulang Command Prompt, lalu jalankan `check_environment.bat` untuk memastikan seluruh komponen berstatus `[PASS]`.
5. Buka file `.env` dan isi minimal:
   ```env
   TELEGRAM_BOT_TOKEN=123456789:ABCdef...
   ADMIN_IDS=123456789
   ```
6. Jalankan bot dengan satu perintah:
   ```bat
   start.bat
   ```
   Untuk menghentikan bot kapan saja, jalankan `stop.bat` atau tekan `Ctrl+C`.

---

## 5. Panduan Setup Remote iOS Build (GitHub Actions macOS)

> **Catatan Keterbatasan Windows:** Kompilasi binary `.app`/`.ipa` iOS dan code-signing resmi Apple **tidak dapat dilakukan secara native di Windows saja** karena membutuhkan macOS & Xcode SDK. Oleh karena itu, project ini menyediakan **Mode A (GitHub Actions macOS Runner)** dan **Mode B (Export Source Project iOS ZIP)**.

### Langkah Aktivasi Mode A
1. Push repositori `web2app-telegram-bot` ke akun GitHub Anda (pastikan file `.env` dan `keystores/` tidak ikut ter-commit; keduanya sudah diblokir di `.gitignore`).
2. Buat GitHub Personal Access Token (Fine-grained PAT) dengan izin **Actions: Read and write** pada repositori tersebut.
3. Isi variabel berikut di file `.env` lokal Windows:
   ```env
   GITHUB_TOKEN=github_pat_...
   GITHUB_REPOSITORY=username/web2app-telegram-bot
   GITHUB_WORKFLOW_FILE=ios-build.yml
   GITHUB_REF=main
   IOS_BUILD_MODE=remote
   ```
4. Jika Anda belum memiliki sertifikat Apple Developer, workflow tetap dapat menghasilkan **Unsigned IPA**. Jika Anda sudah memiliki akun Apple Developer Program, lanjutkan ke Bagian 6 di bawah untuk menghasilkan **Signed IPA**.

---

## 6. Panduan Apple Developer Signing & Distribusi iOS

Untuk melakukan code-signing otomatis di GitHub Actions, tambahkan **Repository Secrets** berikut di GitHub (*Settings → Secrets and variables → Actions*):

| Secret Name | Keterangan |
| --- | --- |
| `APPLE_CERTIFICATE_BASE64` | File sertifikat `.p12` (Distribution/Development) yang di-encode ke Base64 (`base64 -i cert.p12`). |
| `APPLE_CERTIFICATE_PASSWORD` | Password file `.p12`. |
| `APPLE_PROVISIONING_PROFILE_BASE64` | File `.mobileprovision` yang cocok dengan Bundle ID, di-encode ke Base64. |
| `APPLE_TEAM_ID` | 10-karakter Team ID dari Apple Developer Portal. |
| `APPLE_EXPORT_METHOD` | Pilih salah satu: `ad-hoc`, `development`, `app-store`, atau `enterprise`. |
| `KEYCHAIN_PASSWORD` | Password acak untuk keychain sementara di runner macOS. |

### Perbedaan Jenis Distribusi IPA
- **Unsigned IPA**: Belum ditandatangani sertifikat Apple; tidak bisa langsung dipasang pada iPhone standar tanpa re-signing (misal melalui Xcode, AltStore, atau Sideloadly).
- **Development Signed IPA**: Untuk pengujian internal pada iPhone yang UDID-nya terdaftar di akun Apple Developer.
- **Ad Hoc IPA**: Untuk distribusi pengujian eksternal terbatas (maksimal 100 perangkat terdaftar per tipe perangkat per tahun).
- **TestFlight**: Distribusi beta resmi via App Store Connect tanpa perlu mendaftarkan UDID penguji satu per satu.
- **App Store Distribution**: Distribusi publik resmi melalui review Apple App Store.

---

## 7. Menjalankan Automated Tests

Untuk memverifikasi validasi SSRF, pengolahan gambar, database SQLite, antrean concurrency, builder, dan state percakapan:

```bat
venv\Scripts\activate.bat
python -m unittest discover -s tests -v
```
atau dengan `pytest`:
```bat
pytest -v
```

---

## 8. Troubleshooting

| Gejala | Penyebab Umum | Solusi |
| --- | --- | --- |
| `Android SDK belum terkonfigurasi` | `ANDROID_HOME` kosong atau belum dimuat ulang | Jalankan `setup.bat`, tutup & buka ulang terminal, cek `check_environment.bat`. |
| `keytool tidak ditemukan` | Yang terpasang hanya JRE atau `JAVA_HOME` belum di-set | Pasang JDK 17 (Temurin) dan isi `JAVA_HOME` di `.env`. |
| Build Gradle pertama kali lambat | Gradle mengunduh cache dependensi AndroidX & Kotlin | Wajar pada build pertama (±2–5 menit); build berikutnya jauh lebih cepat. |
| `Gagal memicu GitHub Actions (HTTP 403/404)` | Token kurang izin atau nama repo/branch salah | Pastikan `GITHUB_REPOSITORY` berformat `owner/repo`, `GITHUB_REF` sesuai branch, dan token memiliki izin `actions:write`. |
| Bot hanya mengirim `.zip` untuk iOS | `IOS_BUILD_MODE=local` atau kredensial GitHub belum diisi | Ini perilaku jujur Mode B. Isi `GITHUB_TOKEN` & `GITHUB_REPOSITORY` untuk beralih ke Mode A (Remote macOS IPA). |
