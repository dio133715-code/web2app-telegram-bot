"""Handler menu utama (/start), bantuan (/help), dan navigasi dashboard Telegram."""

from __future__ import annotations

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import ContextTypes

from services.ipa_signer import get_ios_distribution_guide


def build_main_menu_keyboard(is_admin: bool = False) -> InlineKeyboardMarkup:
    """Menghasilkan inline keyboard menu utama Web2App Bot."""
    rows = [
        [InlineKeyboardButton("📱 Convert Website", callback_data="menu:convert")],
        [
            InlineKeyboardButton("📦 Convert APK", callback_data="menu:apk"),
            InlineKeyboardButton("🍎 Convert IPA", callback_data="menu:ipa"),
        ],
        [
            InlineKeyboardButton("🕘 Riwayat Build", callback_data="menu:history"),
            InlineKeyboardButton("⚙️ Pengaturan", callback_data="menu:settings"),
        ],
        [InlineKeyboardButton("❓ Bantuan", callback_data="menu:help")],
    ]
    if is_admin:
        rows.append([InlineKeyboardButton("🛡️ Panel Admin", callback_data="admin:home")])
    return InlineKeyboardMarkup(rows)


WELCOME_TEXT = (
    "👋 *Selamat datang di Web2App Bot!*\n\n"
    "Ubah website kamu menjadi aplikasi mobile *Android (APK)* atau *iOS (IPA)* secara otomatis.\n\n"
    "Fitur utama:\n"
    "• Custom nama aplikasi, package name, & bundle identifier\n"
    "• Upload logo sendiri (otomatis diolah menjadi adaptive icon Android & AppIcon iOS)\n"
    "• Warna splash screen, orientasi layar, & konfigurasi WebView\n"
    "• Build APK lokal tanpa Android Studio & dukungan Remote macOS untuk IPA iOS\n\n"
    "Pilih menu di bawah untuk memulai:"
)

HELP_TEXT = (
    "❓ *Panduan Penggunaan Web2App Bot*\n\n"
    "*Perintah yang tersedia:*\n"
    "• /start — Menampilkan menu utama\n"
    "• /convert — Mulai konversi website (Android, iOS, atau keduanya)\n"
    "• /apk — Langsung buat aplikasi Android APK\n"
    "• /ipa — Langsung buat aplikasi iOS IPA\n"
    "• /history — Lihat riwayat build & unduh ulang file\n"
    "• /settings — Atur preferensi default WebView & build\n"
    "• /cancel — Batalkan proses input yang sedang berjalan\n"
    "• /help — Menampilkan panduan ini\n\n"
    "*Format Input yang Benar:*\n"
    "• URL: `https://example.com` (wajib domain publik)\n"
    "• Package Name Android: `com.perusahaan.namaapp` (huruf kecil)\n"
    "• Bundle Identifier iOS: `com.perusahaan.namaapp`\n"
    "• Warna Splash: kode hex 6 digit, contoh `#0F172A`\n"
    "• Logo: gambar PNG, JPG, JPEG, atau WEBP\n\n"
    + get_ios_distribution_guide()
)


async def start_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Menampilkan menu utama dan mendaftarkan pengguna ke database."""
    user = update.effective_user
    if not user:
        return

    db = context.bot_data["db"]
    settings = context.bot_data["settings"]
    db.upsert_user(user.id, user.username, user.first_name, user.last_name)

    is_admin = user.id in settings.admin_ids
    keyboard = build_main_menu_keyboard(is_admin=is_admin)

    if update.callback_query:
        await update.callback_query.answer()
        await update.callback_query.edit_message_text(
            WELCOME_TEXT, parse_mode="Markdown", reply_markup=keyboard
        )
    elif update.message:
        await update.message.reply_text(
            WELCOME_TEXT, parse_mode="Markdown", reply_markup=keyboard
        )


async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Menampilkan panduan penggunaan bot dan info signing iOS."""
    keyboard = InlineKeyboardMarkup(
        [[InlineKeyboardButton("⬅️ Kembali ke Menu Utama", callback_data="menu:home")]]
    )
    if update.callback_query:
        await update.callback_query.answer()
        await update.callback_query.edit_message_text(
            HELP_TEXT, parse_mode="Markdown", reply_markup=keyboard
        )
    elif update.message:
        await update.message.reply_text(
            HELP_TEXT, parse_mode="Markdown", reply_markup=keyboard
        )
