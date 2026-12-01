"""Handler pengaturan preferensi pengguna (/settings)."""

from __future__ import annotations

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import ContextTypes


def _settings_text_and_keyboard(user_row: dict) -> tuple[str, InlineKeyboardMarkup]:
    js_on = bool(user_row.get("default_js_enabled", 1))
    ptr_on = bool(user_row.get("default_pull_to_refresh", 1))
    build_type = user_row.get("default_build_type", "release")
    orientation = user_row.get("default_orientation", "portrait")
    splash = user_row.get("default_splash_color", "#0F172A")

    text = (
        "⚙️ *Pengaturan Default Aplikasi*\n\n"
        f"• JavaScript WebView: *{'Aktif' if js_on else 'Nonaktif'}*\n"
        f"• Pull-to-Refresh: *{'Aktif' if ptr_on else 'Nonaktif'}*\n"
        f"• Tipe Build Android: *{build_type.upper()}*\n"
        f"• Orientasi Default: *{orientation.capitalize()}*\n"
        f"• Warna Splash Default: `{splash}`\n\n"
        "Ketuk tombol di bawah untuk mengubah preferensi:"
    )

    keyboard = InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton(
                    f"JavaScript: {'✅ ON' if js_on else '❌ OFF'}",
                    callback_data="settings:toggle_js",
                ),
                InlineKeyboardButton(
                    f"Pull-to-Refresh: {'✅ ON' if ptr_on else '❌ OFF'}",
                    callback_data="settings:toggle_ptr",
                ),
            ],
            [
                InlineKeyboardButton(
                    f"APK Mode: {build_type.upper()}",
                    callback_data="settings:toggle_build_type",
                ),
                InlineKeyboardButton(
                    f"Orientasi: {orientation.capitalize()}",
                    callback_data="settings:cycle_orientation",
                ),
            ],
            [InlineKeyboardButton("⬅️ Kembali ke Menu Utama", callback_data="menu:home")],
        ]
    )
    return text, keyboard


async def settings_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Menampilkan menu pengaturan preferensi pengguna."""
    user = update.effective_user
    if not user:
        return

    db = context.bot_data["db"]
    user_row = db.upsert_user(user.id, user.username, user.first_name, user.last_name)
    text, keyboard = _settings_text_and_keyboard(user_row)

    if update.callback_query:
        await update.callback_query.answer()
        await update.callback_query.edit_message_text(
            text, parse_mode="Markdown", reply_markup=keyboard
        )
    elif update.message:
        await update.message.reply_text(text, parse_mode="Markdown", reply_markup=keyboard)


async def settings_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Menangani tombol toggle pengaturan pengguna."""
    query = update.callback_query
    user = update.effective_user
    if not query or not user:
        return

    db = context.bot_data["db"]
    user_row = db.upsert_user(user.id, user.username, user.first_name, user.last_name)
    action = query.data.split(":")[-1]

    if action == "toggle_js":
        db.update_user_preferences(
            user.id, default_js_enabled=0 if user_row["default_js_enabled"] else 1
        )
    elif action == "toggle_ptr":
        db.update_user_preferences(
            user.id,
            default_pull_to_refresh=0 if user_row["default_pull_to_refresh"] else 1,
        )
    elif action == "toggle_build_type":
        next_type = "debug" if user_row["default_build_type"] == "release" else "release"
        db.update_user_preferences(user.id, default_build_type=next_type)
    elif action == "cycle_orientation":
        order = ["portrait", "landscape", "auto"]
        cur = user_row.get("default_orientation", "portrait")
        nxt = order[(order.index(cur) + 1) % len(order)] if cur in order else "portrait"
        db.update_user_preferences(user.id, default_orientation=nxt)

    updated_row = db.get_user(user.id) or user_row
    text, keyboard = _settings_text_and_keyboard(updated_row)
    await query.answer("Pengaturan diperbarui.")
    await query.edit_message_text(text, parse_mode="Markdown", reply_markup=keyboard)
