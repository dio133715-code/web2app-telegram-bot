"""Handler shortcut /apk untuk memulai alur build khusus Android APK."""

from __future__ import annotations

from telegram import Update
from telegram.ext import ContextTypes

from handlers.convert import start_convert_flow


async def apk_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """Memulai konversi langsung dengan platform Android (APK)."""
    return await start_convert_flow(update, context, preset_platform="android")
