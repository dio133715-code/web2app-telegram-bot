"""Entry point utama Web2App Telegram Bot (Windows Local)."""

from __future__ import annotations

import logging
import os
from pathlib import Path

from telegram import BotCommand, Update
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
)

from config import settings, setup_logging
from database import Database
from handlers.admin import (
    admin_callback,
    admin_command,
    admin_set_param_command,
    broadcast_command,
)
from handlers.convert import build_convert_conversation_handler, cancel_command
from handlers.history import history_command, history_download_callback
from handlers.settings import settings_callback, settings_command
from handlers.start import help_command, start_command
from services.android_builder import AndroidBuilder
from services.apk_signer import APKSigner
from services.build_queue import BuildQueueManager
from services.file_manager import FileManager
from services.ios_builder import IOSBuilder
from services.remote_build import RemoteIOSBuilder

logger = logging.getLogger("web2app")


async def _post_init(application: Application) -> None:
    """Mendaftarkan daftar command resmi di menu Telegram saat bot menyala."""
    await application.bot.set_my_commands(
        [
            BotCommand("start", "Menu utama Web2App Bot"),
            BotCommand("convert", "Konversi website ke APK / IPA"),
            BotCommand("apk", "Buat aplikasi Android APK"),
            BotCommand("ipa", "Buat aplikasi iOS IPA"),
            BotCommand("history", "Lihat riwayat build & unduh ulang"),
            BotCommand("settings", "Pengaturan default aplikasi"),
            BotCommand("help", "Panduan penggunaan & info signing"),
            BotCommand("cancel", "Batalkan proses yang berjalan"),
        ]
    )
    logger.info("Command Telegram berhasil didaftarkan.")


async def _periodic_cleanup(context: ContextTypes.DEFAULT_TYPE) -> None:
    """Job berkala untuk membersihkan folder temp dan output kedaluwarsa."""
    file_manager: FileManager = context.bot_data["file_manager"]
    file_manager.cleanup_expired_files()


async def _global_error_handler(update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Menangkap exception global tanpa membocorkan stack trace atau secret ke user."""
    logger.error("Unhandled exception pada bot:", exc_info=context.error)
    if isinstance(update, Update) and update.effective_message:
        try:
            await update.effective_message.reply_text(
                "⚠️ Terjadi gangguan internal sementara. Silakan coba beberapa saat lagi."
            )
        except Exception:
            pass


def build_application() -> Application:
    """Merakit seluruh dependensi dan handler ke dalam instance Application PTB."""
    if not settings.telegram_bot_token:
        raise RuntimeError(
            "TELEGRAM_BOT_TOKEN kosong! Salin .env.example menjadi .env dan isi token dari @BotFather."
        )

    settings.ensure_directories()
    db = Database(settings.db_path)

    file_manager = FileManager(
        temp_dir=settings.temp_dir,
        output_dir=settings.output_dir,
        max_file_size_mb=settings.max_file_size_mb,
        retention_hours=settings.file_retention_hours,
    )

    apk_signer = APKSigner(
        keystores_dir=settings.keystores_dir,
        java_home=settings.java_home,
        android_home=settings.android_home,
        default_store_password=settings.keystore_password,
        default_key_alias=settings.key_alias,
        default_key_password=settings.key_password,
    )

    android_builder = AndroidBuilder(
        template_dir=settings.android_template_dir,
        signer=apk_signer,
        android_home=settings.android_home,
        java_home=settings.java_home,
        build_timeout=settings.build_timeout,
    )

    ios_builder = IOSBuilder(template_dir=settings.ios_template_dir)

    remote_ios_builder = RemoteIOSBuilder(
        github_token=settings.github_token,
        github_repository=settings.github_repository,
        workflow_file=settings.github_workflow_file,
        git_ref=settings.github_ref,
        timeout_seconds=settings.build_timeout,
    )

    build_queue = BuildQueueManager(
        db=db,
        max_concurrent_builds=int(
            db.get_setting("max_concurrent_builds", settings.max_concurrent_builds)
        ),
        max_user_concurrent_builds=settings.max_user_concurrent_builds,
        rate_limit_max=int(
            db.get_setting("rate_limit_max", settings.rate_limit_max_requests)
        ),
        rate_limit_window_seconds=settings.rate_limit_window_seconds,
    )

    app = Application.builder().token(settings.telegram_bot_token).post_init(_post_init).build()

    app.bot_data.update(
        {
            "settings": settings,
            "db": db,
            "file_manager": file_manager,
            "apk_signer": apk_signer,
            "android_builder": android_builder,
            "ios_builder": ios_builder,
            "remote_ios_builder": remote_ios_builder,
            "build_queue": build_queue,
        }
    )

    # ConversationHandler untuk /convert, /apk, /ipa dan tombol menu terkait
    app.add_handler(build_convert_conversation_handler())

    # Command utama
    app.add_handler(CommandHandler("start", start_command))
    app.add_handler(CommandHandler("help", help_command))
    app.add_handler(CommandHandler("history", history_command))
    app.add_handler(CommandHandler("settings", settings_command))
    app.add_handler(CommandHandler("cancel", cancel_command))

    # Command Admin
    app.add_handler(CommandHandler("admin", admin_command))
    app.add_handler(CommandHandler("broadcast", broadcast_command))
    app.add_handler(CommandHandler("setlimit", admin_set_param_command))
    app.add_handler(CommandHandler("setmaxsize", admin_set_param_command))
    app.add_handler(CommandHandler("setconcurrency", admin_set_param_command))

    # Callback navigasi & fitur
    app.add_handler(CallbackQueryHandler(start_command, pattern=r"^menu:home$"))
    app.add_handler(CallbackQueryHandler(help_command, pattern=r"^menu:help$"))
    app.add_handler(CallbackQueryHandler(history_command, pattern=r"^menu:history$"))
    app.add_handler(CallbackQueryHandler(settings_command, pattern=r"^menu:settings$"))
    app.add_handler(CallbackQueryHandler(history_download_callback, pattern=r"^history:dl:\d+$"))
    app.add_handler(CallbackQueryHandler(settings_callback, pattern=r"^settings:"))
    app.add_handler(CallbackQueryHandler(admin_callback, pattern=r"^admin:"))

    app.add_error_handler(_global_error_handler)

    # Jadwalkan cleanup otomatis setiap 30 menit
    if app.job_queue:
        app.job_queue.run_repeating(_periodic_cleanup, interval=1800, first=600)

    return app


def main() -> None:
    setup_logging(settings)
    pid_file = settings.logs_dir / "bot.pid"
    pid_file.write_text(str(os.getpid()), encoding="utf-8")

    logger.info("Memulai Web2App Telegram Bot (PID=%d)...", os.getpid())
    try:
        application = build_application()
        application.run_polling(drop_pending_updates=True)
    finally:
        if pid_file.exists():
            pid_file.unlink(missing_ok=True)
        logger.info("Web2App Telegram Bot berhenti.")


if __name__ == "__main__":
    main()
