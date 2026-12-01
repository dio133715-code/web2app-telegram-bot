"""Handler riwayat build (/history) dan fitur unduh ulang hasil build."""

from __future__ import annotations

from pathlib import Path

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import ContextTypes


def _format_size(size_bytes: int) -> str:
    if not size_bytes:
        return "-"
    mb = size_bytes / (1024 * 1024)
    if mb >= 1:
        return f"{mb:.2f} MB"
    return f"{size_bytes / 1024:.1f} KB"


def _status_badge(status: str) -> str:
    return {
        "success": "✅ Berhasil",
        "source_exported": "📦 Source ZIP",
        "failed": "❌ Gagal",
        "building": "🔨 Sedang Build",
        "queued": "⏳ Antrean",
    }.get(status, status)


async def history_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Menampilkan 8 riwayat build terakhir pengguna beserta tombol unduh ulang."""
    user = update.effective_user
    if not user:
        return

    db = context.bot_data["db"]
    builds = db.get_user_builds(user.id, limit=8)

    if not builds:
        text = "🕘 *Riwayat Build*\n\nBelum ada riwayat build. Gunakan /convert untuk membuat aplikasi pertamamu."
        keyboard = InlineKeyboardMarkup(
            [
                [InlineKeyboardButton("📱 Convert Website", callback_data="menu:convert")],
                [InlineKeyboardButton("⬅️ Menu Utama", callback_data="menu:home")],
            ]
        )
    else:
        lines = ["🕘 *Riwayat Build Terakhir*\n"]
        buttons = []
        for b in builds:
            badge = _status_badge(b["status"])
            size_str = _format_size(b.get("file_size_bytes") or 0)
            lines.append(
                f"• *#{b['id']} {b['app_name']}* ({b['platform'].upper()})\n"
                f"  Status: {badge} | Ukuran: {size_str}\n"
                f"  File: `{b['output_filename']}` | Waktu: {b['created_at']} UTC"
            )
            fp = b.get("output_filepath")
            if fp and Path(fp).exists() and b["status"] in {"success", "source_exported"}:
                buttons.append(
                    [
                        InlineKeyboardButton(
                            f"📥 Unduh #{b['id']} ({b['output_filename']})",
                            callback_data=f"history:dl:{b['id']}",
                        )
                    ]
                )
        buttons.append([InlineKeyboardButton("⬅️ Menu Utama", callback_data="menu:home")])
        text = "\n".join(lines)
        keyboard = InlineKeyboardMarkup(buttons)

    if update.callback_query:
        await update.callback_query.answer()
        await update.callback_query.edit_message_text(
            text, parse_mode="Markdown", reply_markup=keyboard
        )
    elif update.message:
        await update.message.reply_text(text, parse_mode="Markdown", reply_markup=keyboard)


async def history_download_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Mengirim ulang file hasil build dari riwayat jika masih tersedia di server."""
    query = update.callback_query
    user = update.effective_user
    if not query or not user:
        return

    await query.answer()
    try:
        build_id = int(query.data.split(":")[-1])
    except (ValueError, IndexError):
        await query.message.reply_text("❌ ID build tidak valid.")
        return

    db = context.bot_data["db"]
    build = db.get_build(build_id)
    if not build or build["telegram_id"] != user.id:
        await query.message.reply_text("❌ Riwayat build tidak ditemukan.")
        return

    filepath = build.get("output_filepath")
    if not filepath or not Path(filepath).exists():
        await query.message.reply_text(
            "⚠️ File hasil build ini sudah tidak tersedia (dibersihkan otomatis). Silakan build ulang."
        )
        return

    await query.message.reply_text(f"📤 Mengirim ulang `{build['output_filename']}`...", parse_mode="Markdown")
    with open(filepath, "rb") as f:
        await query.message.reply_document(
            document=f,
            filename=build["output_filename"],
            caption=f"📦 *{build['app_name']}* ({build['platform'].upper()})\nURL: {build['website_url']}",
            parse_mode="Markdown",
        )
