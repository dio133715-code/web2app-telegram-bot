"""Unit test untuk state percakapan Telegram dan isolasi data antar pengguna."""

from __future__ import annotations

import socket
import sys
import tempfile
import types
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

from database import Database


def _install_telegram_stub_if_missing() -> None:
    """Menyediakan stub ringan jika python-telegram-bot belum terpasang di lingkungan CI/VM."""
    if "telegram" in sys.modules:
        return
    try:
        __import__("telegram")
        return
    except ImportError:
        pass

    tg_mod = types.ModuleType("telegram")
    tg_mod.InlineKeyboardButton = lambda text, callback_data=None: {"text": text, "callback_data": callback_data}
    tg_mod.InlineKeyboardMarkup = lambda rows: {"inline_keyboard": rows}
    tg_mod.Update = object
    tg_mod.BotCommand = lambda cmd, desc: (cmd, desc)

    ext_mod = types.ModuleType("telegram.ext")
    ext_mod.ContextTypes = SimpleNamespace(DEFAULT_TYPE=object)
    ext_mod.ConversationHandler = SimpleNamespace(END=-1)
    ext_mod.CallbackQueryHandler = MagicMock()
    ext_mod.CommandHandler = MagicMock()
    ext_mod.MessageHandler = MagicMock()
    ext_mod.filters = SimpleNamespace(TEXT=1, COMMAND=2, PHOTO=4, Document=SimpleNamespace(IMAGE=8))

    sys.modules["telegram"] = tg_mod
    sys.modules["telegram.ext"] = ext_mod


_install_telegram_stub_if_missing()

from handlers.convert import (  # noqa: E402
    STATE_APP_NAME,
    STATE_FILENAME,
    STATE_LOGO,
    STATE_PACKAGE_NAME,
    STATE_PLATFORM,
    STATE_URL,
    receive_app_name,
    receive_filename,
    receive_package_name,
    receive_platform,
    receive_url,
    start_convert_flow,
)


class TestConversationStates(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Database(Path(self.tmp.name) / "conv.db")
        self.settings = SimpleNamespace(admin_ids=set(), is_remote_ios_configured=False)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def _make_context(self) -> SimpleNamespace:
        return SimpleNamespace(
            bot_data={"db": self.db, "settings": self.settings},
            user_data={},
        )

    def _make_message_update(self, user_id: int, text: str) -> SimpleNamespace:
        msg = SimpleNamespace(text=text, reply_text=AsyncMock())
        user = SimpleNamespace(id=user_id, username=f"user{user_id}", first_name="User", last_name=None)
        return SimpleNamespace(effective_user=user, message=msg, callback_query=None)

    def _make_callback_update(self, user_id: int, data: str) -> SimpleNamespace:
        cb = SimpleNamespace(
            data=data,
            answer=AsyncMock(),
            edit_message_text=AsyncMock(),
            message=SimpleNamespace(reply_text=AsyncMock()),
        )
        user = SimpleNamespace(id=user_id, username=f"user{user_id}", first_name="User", last_name=None)
        return SimpleNamespace(effective_user=user, message=None, callback_query=cb)

    async def test_multi_user_conversation_isolation(self) -> None:
        ctx_a = self._make_context()
        ctx_b = self._make_context()

        state_a = await start_convert_flow(self._make_message_update(101, "/convert"), ctx_a)
        state_b = await start_convert_flow(self._make_message_update(202, "/apk"), ctx_b, preset_platform="android")
        self.assertEqual(state_a, STATE_URL)
        self.assertEqual(state_b, STATE_URL)

        fake_addr = [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 443))]
        with patch("socket.getaddrinfo", return_value=fake_addr):
            # User A tidak memilih preset -> masuk ke STATE_PLATFORM
            next_a = await receive_url(self._make_message_update(101, "https://site-a.com"), ctx_a)
            self.assertEqual(next_a, STATE_PLATFORM)

            # User B memakai /apk -> langsung loncat ke STATE_APP_NAME
            next_b = await receive_url(self._make_message_update(202, "https://site-b.com"), ctx_b)
            self.assertEqual(next_b, STATE_APP_NAME)

        # Pastikan data antar user tidak tercampur
        self.assertEqual(ctx_a.user_data["build_draft"]["website_url"], "https://site-a.com")
        self.assertEqual(ctx_b.user_data["build_draft"]["website_url"], "https://site-b.com")

        # Lanjutkan alur User A
        next_a = await receive_platform(self._make_callback_update(101, "plat:android"), ctx_a)
        self.assertEqual(next_a, STATE_APP_NAME)

        next_a = await receive_app_name(self._make_message_update(101, "Toko Online A"), ctx_a)
        self.assertEqual(next_a, STATE_FILENAME)

        next_a = await receive_filename(self._make_message_update(101, "TokoA"), ctx_a)
        self.assertEqual(next_a, STATE_PACKAGE_NAME)
        self.assertEqual(ctx_a.user_data["build_draft"]["output_filename"], "TokoA.apk")

        next_a = await receive_package_name(self._make_message_update(101, "com.tokoa.app"), ctx_a)
        self.assertEqual(next_a, STATE_LOGO)

    async def test_invalid_url_stays_in_state_url(self) -> None:
        ctx = self._make_context()
        await start_convert_flow(self._make_message_update(303, "/convert"), ctx)
        state = await receive_url(self._make_message_update(303, "http://127.0.0.1:8000"), ctx)
        self.assertEqual(state, STATE_URL)


if __name__ == "__main__":
    unittest.main()
