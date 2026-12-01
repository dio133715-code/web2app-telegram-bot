"""Panel Admin Telegram (statistik, pengguna, broadcast, maintenance, batas build, & log error)."""

from __future__ import annotations

import asyncio
import logging

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import ContextTypes

logger = logging.getLogger(__name__)


def _is_admin(update: Update, context: ContextTypes.DEFAULT_TYPE) -> bool:
    user = update.effective_user
    if not user:
        return False
    return user.id in context.bot_data["settings"].admin_ids


def _admin_dashboard_text_and_keyboard(context: ContextTypes.DEFAULT_TYPE) -> tuple[str, InlineKeyboardMarkup]:
    db = context.bot_data["db"]
    settings = context.bot_data["settings"]
    build_queue = context.bot_data["build_queue"]

    stats = db.get_statistics()
    maint = bool(db.get_setting("maintenance_mode", False))
    max_file_mb = int(db.get_setting("max_file_size_mb", settings.max_file_size_mb))
    rate_limit = int(db.get_setting("rate_limit_max", settings.rate_limit_max_requests))
    concurrency = int(db.get_setting("max_concurrent_builds", settings.max_concurrent_builds))
    ios_mode = str(db.get_setting("ios_build_mode", settings.ios_build_mode))

    text = (
        "🛡️ *Panel Admin Web2App Bot*\n\n"
        "*Statistik Sistem:*\n"
        f"• Total Pengguna: *{stats['total_users']}*\n"
        f"• Total Build: *{stats['total_builds']}*\n"
        f"• Build Android (APK): *{stats['apk_builds']}*\n"
        f"• Build iOS (IPA/ZIP): *{stats['ipa_builds']}*\n"
        f"• Build Berhasil: *{stats['success_builds']}*\n"
        f"• Build Gagal: *{stats['failed_builds']}*\n"
        f"• Build Aktif Saat Ini: *{build_queue.total_active}/{concurrency}*\n\n"
        "*Konfigurasi Aktif:*\n"
        f"• Maintenance Mode: *{'🔴 AKTIF' if maint else '🟢 NONAKTIF'}*\n"
        f"• Batas Build / Jam: *{rate_limit}*\n"
        f"• Maks Ukuran File: *{max_file_mb} MB*\n"
        f"• Max Concurrency: *{concurrency}*\n"
        f"• Mode Remote iOS: *{ios_mode.upper()}*\n\n"
        "Perintah admin cepat:\n"
        "`/broadcast <pesan>` — Kirim pesan ke semua pengguna\n"
        "`/setlimit <angka>` — Ubah batas build per jam\n"
        "`/setmaxsize <MB>` — Ubah batas ukuran file (5–49 MB)\n"
        "`/setconcurrency <angka>` — Ubah max concurrent build"
    )

    keyboard = InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton(
                    f"Maintenance: {'🔴 ON' if maint else '🟢 OFF'}",
                    callback_data="admin:toggle_maint",
                ),
                InlineKeyboardButton(
                    f"iOS Mode: {ios_mode.upper()}",
                    callback_data="admin:toggle_ios_mode",
                ),
            ],
            [
                InlineKeyboardButton("👥 Daftar Pengguna", callback_data="admin:users"),
                InlineKeyboardButton("🧾 Log Error Terakhir", callback_data="admin:logs"),
            ],
            [
                InlineKeyboardButton("🧹 Cleanup Temp", callback_data="admin:cleanup"),
                InlineKeyboardButton("🔄 Refresh", callback_data="admin:home"),
            ],
            [InlineKeyboardButton("⬅️ Menu Utama", callback_data="menu:home")],
        ]
    )
    return text, keyboard


async def admin_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Menampilkan dashboard admin (khusus ADMIN_IDS dari .env)."""
    if not _is_admin(update, context):
        if update.message:
            await update.message.reply_text("⛔ Akses ditolak. Perintah ini hanya untuk admin.")
        elif update.callback_query:
            await update.callback_query.answer("Akses ditolak.", show_alert=True)
        return

    text, keyboard = _admin_dashboard_text_and_keyboard(context)
    if update.callback_query:
        await update.callback_query.answer()
        await update.callback_query.edit_message_text(
            text, parse_mode="Markdown", reply_markup=keyboard
        )
    elif update.message:
        await update.message.reply_text(text, parse_mode="Markdown", reply_markup=keyboard)


async def admin_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Menangani tombol aksi di panel admin."""
    query = update.callback_query
    if not query or not _is_admin(update, context):
        if query:
            await query.answer("Akses ditolak.", show_alert=True)
        return

    db = context.bot_data["db"]
    settings = context.bot_data["settings"]
    file_manager = context.bot_data["file_manager"]
    action = query.data.split(":")[-1]

    if action == "toggle_maint":
        cur = bool(db.get_setting("maintenance_mode", False))
        db.set_setting("maintenance_mode", not cur)
        await query.answer("Status maintenance diperbarui.")
        text, kb = _admin_dashboard_text_and_keyboard(context)
        await query.edit_message_text(text, parse_mode="Markdown", reply_markup=kb)
        return

    if action == "toggle_ios_mode":
        cur = str(db.get_setting("ios_build_mode", settings.ios_build_mode))
        nxt = "local" if cur == "remote" else "remote"
        db.set_setting("ios_build_mode", nxt)
        await query.answer(f"Mode iOS diubah ke {nxt.upper()}.")
        text, kb = _admin_dashboard_text_and_keyboard(context)
        await query.edit_message_text(text, parse_mode="Markdown", reply_markup=kb)
        return

    if action == "cleanup":
        removed = file_manager.cleanup_expired_files()
        await query.answer(f"Cleanup selesai: {removed} item dihapus.", show_alert=True)
        return

    if action == "users":
        await query.answer()
        users = db.list_users(limit=20)
        lines = ["👥 *20 Pengguna Aktif Terakhir*\n"]
        for u in users:
            uname = f"@{u['username']}" if u.get("username") else "(tanpa username)"
            lines.append(
                f"• `{u['telegram_id']}` — {u.get('first_name') or '-'} {uname} (aktif: {u['last_active_at']})"
            )
        kb = InlineKeyboardMarkup([[InlineKeyboardButton("⬅️ Kembali ke Admin", callback_data="admin:home")]])
        await query.edit_message_text("\n".join(lines), parse_mode="Markdown", reply_markup=kb)
        return

    if action == "logs":
        await query.answer()
        failed = db.get_recent_failed_builds(limit=5)
        if not failed:
            msg = "🧾 *Log Error Terakhir*\n\nTidak ada build gagal yang tercatat."
        else:
            lines = ["🧾 *5 Build Gagal Terakhir (Detail Admin)*\n"]
            for b in failed:
                snippet = (b.get("admin_log") or b.get("error_message") or "-")[-350:]
                lines.append(
                    f"• *#{b['id']} {b['app_name']}* ({b['platform']})\n"
                    f"  Error: {b.get('error_message') or '-'}\n"
                    f"  ```\n{snippet}\n```"
                )
            msg = "\n".join(lines)
        kb = InlineKeyboardMarkup([[InlineKeyboardButton("⬅️ Kembali ke Admin", callback_data="admin:home")]])
        await query.edit_message_text(msg[:4000], parse_mode="Markdown", reply_markup=kb)
        return

    if action == "home":
        await admin_command(update, context)


async def broadcast_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Mengirim pesan broadcast ke seluruh pengguna terdaftar."""
    if not _is_admin(update, context) or not update.message:
        return

    text = " ".join(context.args).strip()
    if not text:
        await update.message.reply_text("Format: `/broadcast Pesan pengumuman untuk semua pengguna`", parse_mode="Markdown")
        return

    db = context.bot_data["db"]
    user_ids = db.get_all_user_ids()
    sent, failed = 0, 0
    for uid in user_ids:
        try:
            await context.bot.send_message(chat_id=uid, text=f"📢 *Pengumuman*\n\n{text}", parse_mode="Markdown")
            sent += 1
            await asyncio.sleep(0.05)
        except Exception:
            failed += 1

    await update.message.reply_text(f"✅ Broadcast selesai.\nTerkirim: {sent} | Gagal: {failed}")


async def admin_set_param_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Mengubah parameter batas build, ukuran file, atau concurrency secara dinamis."""
    if not _is_admin(update, context) or not update.message or not update.message.text:
        return

    cmd = update.message.text.split()[0].lstrip("/").lower()
    if not context.args or not context.args[0].isdigit():
        await update.message.reply_text(f"Format: `/{cmd} <angka>`", parse_mode="Markdown")
        return

    val = int(context.args[0])
    db = context.bot_data["db"]
    build_queue = context.bot_data["build_queue"]

    if cmd == "setlimit" and 1 <= val <= 100:
        db.set_setting("rate_limit_max", val)
        build_queue.update_limits(rate_limit_max=val)
        await update.message.reply_text(f"✅ Batas build per jam diperbarui menjadi *{val}*.", parse_mode="Markdown")
    elif cmd == "setmaxsize" and 5 <= val <= 49:
        db.set_setting("max_file_size_mb", val)
        await update.message.reply_text(f"✅ Batas ukuran file diperbarui menjadi *{val} MB*.", parse_mode="Markdown")
    elif cmd == "setconcurrency" and 1 <= val <= 10:
        db.set_setting("max_concurrent_builds", val)
        build_queue.update_limits(max_concurrent=val)
        await update.message.reply_text(f"✅ Maksimal concurrent build diperbarui menjadi *{val}*.", parse_mode="Markdown")
    else:
        await update.message.reply_text("❌ Nilai di luar rentang yang diizinkan.")
