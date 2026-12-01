"""Handler shortcut /ipa untuk memulai alur build khusus iOS IPA."""

from __future__ import annotations

from telegram import Update
from telegram.ext import ContextTypes

from handlers.convert import start_convert_flow


async def ipa_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """Memulai konversi langsung dengan platform iOS (IPA)."""
    return await start_convert_flow(update, context, preset_platform="ios")
