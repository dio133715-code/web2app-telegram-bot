"""Alur percakapan bertahap (10 langkah) untuk konversi Website menjadi APK Android & IPA iOS."""

from __future__ import annotations

import asyncio
import logging
from pathlib import Path
from typing import Any, Dict, Optional

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import (
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    ConversationHandler,
    MessageHandler,
    filters,
)

from services.android_builder import AndroidBuildRequest
from services.build_queue import BuildQueueError
from services.icon_generator import create_preview_image, validate_and_load_image
from services.ios_builder import IOSBuildRequest
from services.ipa_signer import get_ios_distribution_guide, inspect_ipa
from services.validators import (
    mask_secrets,
    validate_app_name,
    validate_bundle_identifier,
    validate_filename,
    validate_hex_color,
    validate_orientation,
    validate_package_name,
    validate_url,
)
from services.website_checker import check_website

logger = logging.getLogger(__name__)

# State percakapan (terisolasi per user melalui ConversationHandler)
(
    STATE_URL,
    STATE_PLATFORM,
    STATE_APP_NAME,
    STATE_FILENAME,
    STATE_PACKAGE_NAME,
    STATE_BUNDLE_ID,
    STATE_LOGO,
    STATE_LOGO_CONFIRM,
    STATE_SPLASH_COLOR,
    STATE_ORIENTATION,
    STATE_CONFIRM,
) = range(11)

SPLASH_PRESETS = [
    ("Midnight (#0F172A)", "#0F172A"),
    ("Putih (#FFFFFF)", "#FFFFFF"),
    ("Biru (#1D4ED8)", "#1D4ED8"),
    ("Hijau (#047857)", "#047857"),
    ("Merah (#B91C1C)", "#B91C1C"),
    ("Hitam (#000000)", "#000000"),
]


def _get_draft(context: ContextTypes.DEFAULT_TYPE) -> Dict[str, Any]:
    return context.user_data.setdefault("build_draft", {})


def _is_maintenance_active(context: ContextTypes.DEFAULT_TYPE, user_id: int) -> bool:
    db = context.bot_data["db"]
    settings = context.bot_data["settings"]
    if user_id in settings.admin_ids:
        return False
    return bool(db.get_setting("maintenance_mode", False))


async def start_convert_flow(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
    preset_platform: Optional[str] = None,
) -> int:
    """Memulai sesi konversi baru yang terisolasi untuk pengguna."""
    user = update.effective_user
    if not user:
        return ConversationHandler.END

    db = context.bot_data["db"]
    user_row = db.upsert_user(user.id, user.username, user.first_name, user.last_name)

    if _is_maintenance_active(context, user.id):
        msg = "🛠️ Bot sedang dalam mode maintenance. Silakan coba kembali beberapa saat lagi."
        if update.callback_query:
            await update.callback_query.answer()
            await update.callback_query.message.reply_text(msg)
        elif update.message:
            await update.message.reply_text(msg)
        return ConversationHandler.END

    context.user_data["build_draft"] = {
        "platform": preset_platform,
        "js_enabled": bool(user_row.get("default_js_enabled", 1)),
        "pull_to_refresh": bool(user_row.get("default_pull_to_refresh", 1)),
        "build_type": user_row.get("default_build_type", "release"),
        "splash_color": user_row.get("default_splash_color", "#0F172A"),
        "orientation": user_row.get("default_orientation", "portrait"),
        "logo_path": None,
    }

    label = {
        "android": "📦 *Buat APK Android*",
        "ios": "🍎 *Buat IPA iOS*",
        None: "📱 *Convert Website ke Aplikasi Mobile*",
    }[preset_platform]

    prompt = (
        f"{label}\n\n"
        "*Langkah 1/10 — URL Website*\n"
        "Masukkan URL website yang ingin dijadikan aplikasi.\n"
        "Contoh: `https://example.com`\n\n"
        "Ketik /cancel kapan saja untuk membatalkan."
    )

    if update.callback_query:
        await update.callback_query.answer()
        await update.callback_query.message.reply_text(prompt, parse_mode="Markdown")
    elif update.message:
        await update.message.reply_text(prompt, parse_mode="Markdown")

    return STATE_URL


async def convert_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    return await start_convert_flow(update, context, preset_platform=None)


async def receive_url(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """Langkah 1: Validasi URL & proteksi SSRF."""
    if not update.message or not update.message.text:
        return STATE_URL

    raw_url = update.message.text.strip()
    val = validate_url(raw_url, resolve_dns=True)
    if not val.valid:
        await update.message.reply_text(
            f"❌ {val.error}\nSilakan masukkan URL publik yang valid (contoh: `https://example.com`).",
            parse_mode="Markdown",
        )
        return STATE_URL

    draft = _get_draft(context)
    draft["website_url"] = val.value

    if draft.get("platform"):
        await update.message.reply_text(
            "*Langkah 3/10 — Nama Aplikasi*\n"
            "Masukkan nama aplikasi (boleh mengandung spasi, 2–40 karakter).\n"
            "Contoh: `My Website`",
            parse_mode="Markdown",
        )
        return STATE_APP_NAME

    keyboard = InlineKeyboardMarkup(
        [
            [InlineKeyboardButton("📦 Android (APK)", callback_data="plat:android")],
            [InlineKeyboardButton("🍎 iOS (IPA / Source Project)", callback_data="plat:ios")],
            [InlineKeyboardButton("📱 Android + iOS (Keduanya)", callback_data="plat:both")],
        ]
    )
    await update.message.reply_text(
        "*Langkah 2/10 — Pilih Platform Tujuan*\nPilih platform aplikasi yang ingin dibuat:",
        parse_mode="Markdown",
        reply_markup=keyboard,
    )
    return STATE_PLATFORM


async def receive_platform(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """Langkah 2: Menyimpan pilihan platform tujuan."""
    query = update.callback_query
    if not query:
        return STATE_PLATFORM

    await query.answer()
    platform = query.data.split(":")[-1]
    if platform not in {"android", "ios", "both"}:
        return STATE_PLATFORM

    draft = _get_draft(context)
    draft["platform"] = platform

    await query.edit_message_text(
        f"✅ Platform dipilih: *{platform.upper()}*\n\n"
        "*Langkah 3/10 — Nama Aplikasi*\n"
        "Masukkan nama aplikasi (boleh mengandung spasi, 2–40 karakter).\n"
        "Contoh: `My Website`",
        parse_mode="Markdown",
    )
    return STATE_APP_NAME


async def receive_app_name(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """Langkah 3: Validasi nama aplikasi."""
    if not update.message or not update.message.text:
        return STATE_APP_NAME

    val = validate_app_name(update.message.text)
    if not val.valid:
        await update.message.reply_text(f"❌ {val.error}\nSilakan masukkan nama aplikasi lain.")
        return STATE_APP_NAME

    draft = _get_draft(context)
    draft["app_name"] = val.value

    suggested_stem = "".join(ch for ch in val.value if ch.isalnum()) or "MyApp"
    ext_hint = ".apk" if draft["platform"] == "android" else (".ipa" if draft["platform"] == "ios" else "")
    await update.message.reply_text(
        "*Langkah 4/10 — Nama File Hasil*\n"
        f"Masukkan nama file output (aman untuk Windows).\n"
        f"Contoh: `{suggested_stem}{ext_hint}`",
        parse_mode="Markdown",
    )
    return STATE_FILENAME


async def receive_filename(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """Langkah 4: Validasi nama file output aman untuk Windows."""
    if not update.message or not update.message.text:
        return STATE_FILENAME

    draft = _get_draft(context)
    platform = draft["platform"]
    expected_ext = ".apk" if platform == "android" else (".ipa" if platform == "ios" else "")
    val = validate_filename(update.message.text, expected_ext=expected_ext)
    if not val.valid:
        await update.message.reply_text(f"❌ {val.error}\nSilakan masukkan nama file yang aman.")
        return STATE_FILENAME

    draft["output_filename"] = val.value

    if platform in {"android", "both"}:
        await update.message.reply_text(
            "*Langkah 5/10 — Package Name Android*\n"
            "Masukkan package name Android (huruf kecil, minimal 2 segmen).\n"
            "Contoh: `com.mywebsite.app`",
            parse_mode="Markdown",
        )
        return STATE_PACKAGE_NAME

    await update.message.reply_text(
        "*Langkah 6/10 — Bundle Identifier iOS*\n"
        "Masukkan bundle identifier iOS.\n"
        "Contoh: `com.mywebsite.app`",
        parse_mode="Markdown",
    )
    return STATE_BUNDLE_ID


async def receive_package_name(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """Langkah 5: Validasi package name Android."""
    if not update.message or not update.message.text:
        return STATE_PACKAGE_NAME

    val = validate_package_name(update.message.text)
    if not val.valid:
        await update.message.reply_text(
            f"❌ {val.error}\nContoh yang benar: `com.example.myapp`",
            parse_mode="Markdown",
        )
        return STATE_PACKAGE_NAME

    draft = _get_draft(context)
    draft["package_name"] = val.value

    if draft["platform"] == "both":
        await update.message.reply_text(
            "*Langkah 6/10 — Bundle Identifier iOS*\n"
            f"Masukkan bundle identifier iOS (boleh sama dengan Android: `{val.value}`).",
            parse_mode="Markdown",
        )
        return STATE_BUNDLE_ID

    return await _prompt_logo_step(update)


async def receive_bundle_id(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """Langkah 6: Validasi bundle identifier iOS."""
    if not update.message or not update.message.text:
        return STATE_BUNDLE_ID

    val = validate_bundle_identifier(update.message.text)
    if not val.valid:
        await update.message.reply_text(
            f"❌ {val.error}\nContoh yang benar: `com.example.myapp`",
            parse_mode="Markdown",
        )
        return STATE_BUNDLE_ID

    draft = _get_draft(context)
    draft["bundle_identifier"] = val.value
    return await _prompt_logo_step(update)


async def _prompt_logo_step(update: Update) -> int:
    keyboard = InlineKeyboardMarkup(
        [[InlineKeyboardButton("🎨 Gunakan Logo Default", callback_data="logo:default")]]
    )
    await update.message.reply_text(
        "*Langkah 7/10 — Logo Aplikasi*\n"
        "Kirimkan gambar logo aplikasi (format PNG, JPG, JPEG, atau WEBP).\n"
        "Atau klik tombol di bawah untuk menggunakan logo default otomatis:",
        parse_mode="Markdown",
        reply_markup=keyboard,
    )
    return STATE_LOGO


async def receive_logo_upload(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """Langkah 7: Menerima upload logo (photo atau document), validasi Pillow, dan tampilkan preview."""
    user = update.effective_user
    if not update.message or not user:
        return STATE_LOGO

    file_manager = context.bot_data["file_manager"]
    draft = _get_draft(context)

    tg_file = None
    if update.message.photo:
        tg_file = await update.message.photo[-1].get_file()
    elif update.message.document:
        tg_file = await update.message.document.get_file()

    if not tg_file:
        await update.message.reply_text("❌ Kirimkan file gambar (PNG, JPG, JPEG, atau WEBP).")
        return STATE_LOGO

    _, logo_dir = file_manager.create_isolated_build_dir(user.id, prefix="logo")
    raw_logo_path = logo_dir / "uploaded_logo"
    await tg_file.download_to_drive(custom_path=str(raw_logo_path))

    try:
        validate_and_load_image(raw_logo_path)
    except Exception as exc:
        file_manager.cleanup_directory(logo_dir)
        await update.message.reply_text(
            f"❌ Gambar tidak valid: {exc}\nKirimkan file PNG, JPG, JPEG, atau WEBP yang valid."
        )
        return STATE_LOGO

    draft["logo_path"] = str(raw_logo_path)
    draft["logo_dir"] = str(logo_dir)

    preview_path = logo_dir / "preview.png"
    create_preview_image(
        source_path=raw_logo_path,
        output_preview_path=preview_path,
        app_name=draft.get("app_name", "Web2App"),
        bg_hex=draft.get("splash_color", "#0F172A"),
    )

    keyboard = InlineKeyboardMarkup(
        [
            [InlineKeyboardButton("✅ Gunakan Logo Ini", callback_data="logo:confirm")],
            [InlineKeyboardButton("🔄 Upload Logo Lain", callback_data="logo:reupload")],
            [InlineKeyboardButton("🎨 Gunakan Logo Default", callback_data="logo:default")],
        ]
    )

    with open(preview_path, "rb") as img_f:
        await update.message.reply_photo(
            photo=img_f,
            caption="🖼️ *Preview Logo Aplikasi*\nPilih tindakan di bawah:",
            parse_mode="Markdown",
            reply_markup=keyboard,
        )
    return STATE_LOGO_CONFIRM


async def handle_logo_choice(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """Menangani konfirmasi preview logo, upload ulang, atau pilih logo default."""
    query = update.callback_query
    user = update.effective_user
    if not query or not user:
        return STATE_LOGO_CONFIRM

    await query.answer()
    action = query.data.split(":")[-1]
    draft = _get_draft(context)
    file_manager = context.bot_data["file_manager"]

    if action == "reupload":
        await query.message.reply_text(
            "🔄 Silakan kirimkan gambar logo baru (PNG, JPG, JPEG, atau WEBP)."
        )
        return STATE_LOGO

    if action == "default":
        draft["logo_path"] = None
        _, preview_dir = file_manager.create_isolated_build_dir(user.id, prefix="preview")
        preview_path = preview_dir / "default_preview.png"
        create_preview_image(
            source_path=None,
            output_preview_path=preview_path,
            app_name=draft.get("app_name", "Web2App"),
            bg_hex=draft.get("splash_color", "#0F172A"),
        )
        with open(preview_path, "rb") as img_f:
            await query.message.reply_photo(
                photo=img_f,
                caption="🎨 Logo default otomatis akan digunakan.",
            )
        file_manager.cleanup_directory(preview_dir)

    return await _prompt_splash_step(query.message)


async def _prompt_splash_step(message) -> int:
    buttons = [
        [
            InlineKeyboardButton(SPLASH_PRESETS[i][0], callback_data=f"splash:{SPLASH_PRESETS[i][1]}"),
            InlineKeyboardButton(SPLASH_PRESETS[i + 1][0], callback_data=f"splash:{SPLASH_PRESETS[i + 1][1]}"),
        ]
        for i in range(0, len(SPLASH_PRESETS), 2)
    ]
    await message.reply_text(
        "*Langkah 8/10 — Warna Splash Screen*\n"
        "Pilih warna preset di bawah atau ketik kode warna hex custom (contoh: `#1E293B`):",
        parse_mode="Markdown",
        reply_markup=InlineKeyboardMarkup(buttons),
    )
    return STATE_SPLASH_COLOR


async def receive_splash_color_text(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    if not update.message or not update.message.text:
        return STATE_SPLASH_COLOR

    val = validate_hex_color(update.message.text)
    if not val.valid:
        await update.message.reply_text(f"❌ {val.error}")
        return STATE_SPLASH_COLOR

    _get_draft(context)["splash_color"] = val.value
    return await _prompt_orientation_step(update.message)


async def receive_splash_color_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    query = update.callback_query
    if not query:
        return STATE_SPLASH_COLOR
    await query.answer()
    color = query.data.split(":")[-1]
    _get_draft(context)["splash_color"] = color
    return await _prompt_orientation_step(query.message)


async def _prompt_orientation_step(message) -> int:
    keyboard = InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton("📱 Portrait", callback_data="orient:portrait"),
                InlineKeyboardButton("📲 Landscape", callback_data="orient:landscape"),
            ],
            [InlineKeyboardButton("🔄 Otomatis (Auto)", callback_data="orient:auto")],
        ]
    )
    await message.reply_text(
        "*Langkah 9/10 — Orientasi Layar*\nPilih orientasi layar aplikasi:",
        parse_mode="Markdown",
        reply_markup=keyboard,
    )
    return STATE_ORIENTATION


async def receive_orientation(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    query = update.callback_query
    if not query:
        return STATE_ORIENTATION
    await query.answer()
    orient = query.data.split(":")[-1]
    val = validate_orientation(orient)
    if not val.valid:
        return STATE_ORIENTATION

    draft = _get_draft(context)
    draft["orientation"] = val.value

    text, keyboard = _build_confirmation_view(draft, context.bot_data["settings"])
    await query.edit_message_text(text, parse_mode="Markdown", reply_markup=keyboard)
    return STATE_CONFIRM


def _build_confirmation_view(draft: Dict[str, Any], settings) -> tuple[str, InlineKeyboardMarkup]:
    platform = draft["platform"]
    ios_note = ""
    if platform in {"ios", "both"}:
        mode = "Remote macOS (GitHub Actions)" if settings.is_remote_ios_configured else "Local Source Project (ZIP)"
        ios_note = f"\n• Mode Build iOS: *{mode}*"

    summary = (
        "*Langkah 10/10 — Konfirmasi Build*\n\n"
        f"• URL Website: `{draft['website_url']}`\n"
        f"• Platform: *{platform.upper()}*\n"
        f"• Nama Aplikasi: *{draft['app_name']}*\n"
        f"• Nama File: `{draft['output_filename']}`\n"
        + (f"• Package Android: `{draft.get('package_name')}`\n" if platform in {"android", "both"} else "")
        + (f"• Bundle ID iOS: `{draft.get('bundle_identifier')}`\n" if platform in {"ios", "both"} else "")
        + f"• Logo: *{'Custom Upload' if draft.get('logo_path') else 'Default Otomatis'}*\n"
        f"• Splash Screen: `{draft['splash_color']}`\n"
        f"• Orientasi: *{draft['orientation'].capitalize()}*\n"
        f"• JavaScript: *{'Aktif' if draft['js_enabled'] else 'Nonaktif'}*\n"
        f"• Pull-to-Refresh: *{'Aktif' if draft['pull_to_refresh'] else 'Nonaktif'}*\n"
        + (f"• Tipe APK: *{draft['build_type'].upper()}*" if platform in {"android", "both"} else "")
        + ios_note
        + "\n\nPeriksa kembali konfigurasi di atas, lalu tekan *Mulai Build*:"
    )

    rows = [
        [
            InlineKeyboardButton(
                f"JS: {'✅' if draft['js_enabled'] else '❌'}",
                callback_data="confirm:toggle_js",
            ),
            InlineKeyboardButton(
                f"Refresh: {'✅' if draft['pull_to_refresh'] else '❌'}",
                callback_data="confirm:toggle_ptr",
            ),
        ],
    ]
    if platform in {"android", "both"}:
        rows.append(
            [
                InlineKeyboardButton(
                    f"Mode APK: {draft['build_type'].upper()} (Ubah)",
                    callback_data="confirm:toggle_build_type",
                )
            ]
        )
    rows.append(
        [
            InlineKeyboardButton("🚀 Mulai Build", callback_data="confirm:start"),
            InlineKeyboardButton("❌ Batal", callback_data="confirm:cancel"),
        ]
    )
    return summary, InlineKeyboardMarkup(rows)


async def handle_confirm_action(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """Langkah 10: Eksekusi build Android dan/atau iOS dengan progress realtime."""
    query = update.callback_query
    user = update.effective_user
    if not query or not user:
        return ConversationHandler.END

    draft = _get_draft(context)
    settings = context.bot_data["settings"]
    action = query.data.split(":")[-1]

    if action == "cancel":
        await query.answer("Build dibatalkan.")
        await query.edit_message_text("❌ Proses konversi dibatalkan.")
        context.user_data.pop("build_draft", None)
        return ConversationHandler.END

    if action in {"toggle_js", "toggle_ptr", "toggle_build_type"}:
        if action == "toggle_js":
            draft["js_enabled"] = not draft["js_enabled"]
        elif action == "toggle_ptr":
            draft["pull_to_refresh"] = not draft["pull_to_refresh"]
        elif action == "toggle_build_type":
            draft["build_type"] = "debug" if draft["build_type"] == "release" else "release"
        await query.answer("Konfigurasi diperbarui.")
        text, keyboard = _build_confirmation_view(draft, settings)
        await query.edit_message_text(text, parse_mode="Markdown", reply_markup=keyboard)
        return STATE_CONFIRM

    if action != "start":
        return STATE_CONFIRM

    await query.answer("Memulai proses build...")
    progress_msg = await query.edit_message_text("⏳ Memasuki antrean build...")

    # Jalankan build di background task agar bot tetap responsif untuk pengguna lain
    asyncio.create_task(_execute_build_pipeline(user.id, dict(draft), progress_msg, context))
    context.user_data.pop("build_draft", None)
    return ConversationHandler.END


async def _execute_build_pipeline(
    telegram_id: int,
    draft: Dict[str, Any],
    progress_msg,
    context: ContextTypes.DEFAULT_TYPE,
) -> None:
    """Menjalankan pipeline build lengkap dengan antrean, isolasi, verifikasi, dan pengiriman file."""
    db = context.bot_data["db"]
    settings = context.bot_data["settings"]
    build_queue = context.bot_data["build_queue"]
    file_manager = context.bot_data["file_manager"]
    android_builder = context.bot_data["android_builder"]
    ios_builder = context.bot_data["ios_builder"]
    remote_ios_builder = context.bot_data["remote_ios_builder"]

    is_admin = telegram_id in settings.admin_ids
    secrets = settings.get_sensitive_values()
    max_mb = int(db.get_setting("max_file_size_mb", settings.max_file_size_mb))

    async def update_status(step_text: str) -> None:
        try:
            await progress_msg.edit_text(step_text, parse_mode="Markdown")
        except Exception:
            pass

    try:
        async with build_queue.acquire(telegram_id, is_admin=is_admin):
            await update_status("🌐 Memeriksa website...")
            site_check = await check_website(draft["website_url"])
            if not site_check.reachable:
                await update_status(f"❌ Gagal mengakses website:\n{site_check.error}")
                return

            final_url = site_check.final_url or draft["website_url"]
            logo_path = Path(draft["logo_path"]) if draft.get("logo_path") else None
            platform = draft["platform"]

            # ----------------------------------------------------------
            # 1. BUILD ANDROID APK
            # ----------------------------------------------------------
            if platform in {"android", "both"}:
                build_uuid, work_dir = file_manager.create_isolated_build_dir(telegram_id, prefix="apk")
                apk_filename = validate_filename(draft["output_filename"], ".apk").value
                output_apk_path = file_manager.get_user_output_path(
                    telegram_id, build_uuid, apk_filename
                )

                build_id = db.create_build(
                    build_uuid=build_uuid,
                    telegram_id=telegram_id,
                    website_url=final_url,
                    app_name=draft["app_name"],
                    platform="android",
                    package_name=draft.get("package_name"),
                    output_filename=apk_filename,
                    splash_color=draft["splash_color"],
                    orientation=draft["orientation"],
                    build_type=draft["build_type"],
                )
                db.update_build_status(build_id, "building")

                try:
                    await update_status("🎨 Memproses logo & menyiapkan project Android...")
                    req = AndroidBuildRequest(
                        telegram_id=telegram_id,
                        build_uuid=build_uuid,
                        website_url=final_url,
                        app_name=draft["app_name"],
                        package_name=draft["package_name"],
                        output_filename=apk_filename,
                        splash_color=draft["splash_color"],
                        orientation=draft["orientation"],
                        js_enabled=draft["js_enabled"],
                        pull_to_refresh=draft["pull_to_refresh"],
                        build_type=draft["build_type"],
                        universal_apk=settings.android_universal_apk,
                        logo_path=logo_path,
                    )

                    result = await android_builder.build_apk(
                        work_dir=work_dir,
                        output_path=output_apk_path,
                        req=req,
                        on_progress=update_status,
                    )

                    if not result.success or not result.apk_path:
                        safe_log = mask_secrets(result.build_log, secrets)
                        db.update_build_status(
                            build_id,
                            status="failed",
                            error_message=result.error_message,
                            admin_log=safe_log,
                        )
                        await progress_msg.reply_text(
                            f"❌ *Build Android Gagal*\n{result.error_message}",
                            parse_mode="Markdown",
                        )
                    else:
                        within_limit, size_bytes = file_manager.check_file_size_limit(
                            result.apk_path, max_mb=max_mb
                        )
                        if not within_limit:
                            err = f"Ukuran APK ({size_bytes / (1024*1024):.1f} MB) melebihi batas maksimal ({max_mb} MB)."
                            db.update_build_status(build_id, status="failed", error_message=err)
                            await progress_msg.reply_text(f"❌ {err}")
                        else:
                            await update_status("📤 Mengirim file APK ke Telegram...")
                            db.update_build_status(
                                build_id,
                                status="success",
                                output_filepath=str(result.apk_path),
                                file_size_bytes=size_bytes,
                            )
                            with open(result.apk_path, "rb") as f:
                                await progress_msg.reply_document(
                                    document=f,
                                    filename=apk_filename,
                                    caption=(
                                        f"✅ *APK Android Berhasil Dibuat!*\n"
                                        f"• Aplikasi: *{draft['app_name']}*\n"
                                        f"• Package: `{draft['package_name']}`\n"
                                        f"• Tipe: *{draft['build_type'].upper()}*\n"
                                        f"• Ukuran: {size_bytes / (1024*1024):.2f} MB"
                                    ),
                                    parse_mode="Markdown",
                                )
                finally:
                    file_manager.cleanup_directory(work_dir)

            # ----------------------------------------------------------
            # 2. BUILD iOS IPA (Mode A Remote macOS / Mode B Source ZIP)
            # ----------------------------------------------------------
            if platform in {"ios", "both"}:
                build_uuid, work_dir = file_manager.create_isolated_build_dir(telegram_id, prefix="ios")
                ios_mode = db.get_setting("ios_build_mode", settings.ios_build_mode)
                use_remote = ios_mode == "remote" and remote_ios_builder.is_configured

                out_ext = ".ipa" if use_remote else ".zip"
                ios_filename = validate_filename(draft["output_filename"], out_ext).value
                output_ios_path = file_manager.get_user_output_path(
                    telegram_id, build_uuid, ios_filename
                )

                build_id = db.create_build(
                    build_uuid=build_uuid,
                    telegram_id=telegram_id,
                    website_url=final_url,
                    app_name=draft["app_name"],
                    platform="ios",
                    bundle_identifier=draft.get("bundle_identifier"),
                    output_filename=ios_filename,
                    splash_color=draft["splash_color"],
                    orientation=draft["orientation"],
                )
                db.update_build_status(build_id, "building")

                try:
                    ios_req = IOSBuildRequest(
                        telegram_id=telegram_id,
                        build_uuid=build_uuid,
                        website_url=final_url,
                        app_name=draft["app_name"],
                        bundle_identifier=draft["bundle_identifier"],
                        output_filename=ios_filename,
                        splash_color=draft["splash_color"],
                        orientation=draft["orientation"],
                        js_enabled=draft["js_enabled"],
                        pull_to_refresh=draft["pull_to_refresh"],
                        logo_path=logo_path,
                    )

                    if use_remote:
                        remote_res = await remote_ios_builder.trigger_and_wait(
                            req=ios_req,
                            output_ipa_path=output_ios_path,
                            icon_png_path=logo_path,
                            on_progress=update_status,
                        )
                        if remote_res.success and remote_res.ipa_path:
                            sig_status = inspect_ipa(remote_res.ipa_path)
                            db.update_build_status(
                                build_id,
                                status="success",
                                output_filepath=str(remote_res.ipa_path),
                                file_size_bytes=remote_res.file_size_bytes,
                            )
                            await update_status("📤 Mengirim file IPA iOS ke Telegram...")
                            with open(remote_res.ipa_path, "rb") as f:
                                await progress_msg.reply_document(
                                    document=f,
                                    filename=ios_filename,
                                    caption=(
                                        f"✅ *IPA iOS Berhasil Dibuat (Remote macOS)!*\n"
                                        f"• Aplikasi: *{draft['app_name']}*\n"
                                        f"• Bundle ID: `{draft['bundle_identifier']}`\n"
                                        f"• Status Signing: {sig_status.summary}"
                                    ),
                                    parse_mode="Markdown",
                                )
                        else:
                            # Fallback ke Mode B (export source project ZIP) agar pengguna tetap mendapat project lengkap
                            zip_name = validate_filename(draft["output_filename"], ".zip").value
                            zip_path = file_manager.get_user_output_path(
                                telegram_id, build_uuid, zip_name
                            )
                            src_res = await asyncio.to_thread(
                                ios_builder.export_source_zip, work_dir, zip_path, ios_req
                            )
                            db.update_build_status(
                                build_id,
                                status="failed",
                                error_message=remote_res.error_message,
                                output_filepath=str(zip_path) if src_res.success else None,
                            )
                            await progress_msg.reply_text(
                                f"⚠️ *Remote macOS Build Gagal*\n{remote_res.error_message}\n\n"
                                "Sebagai alternatif, berikut *Source Project iOS (ZIP)* yang dapat dibuka di macOS/Xcode:",
                                parse_mode="Markdown",
                            )
                            if src_res.success and src_res.zip_path:
                                with open(src_res.zip_path, "rb") as f:
                                    await progress_msg.reply_document(
                                        document=f,
                                        filename=zip_name,
                                    )
                    else:
                        # Mode B: Local iOS Project ZIP (tidak pernah mengklaim IPA sudah jadi)
                        await update_status("🍎 Menyiapkan source project iOS (Mode Lokal ZIP)...")
                        src_res = await asyncio.to_thread(
                            ios_builder.export_source_zip, work_dir, output_ios_path, ios_req
                        )
                        if not src_res.success or not src_res.zip_path:
                            db.update_build_status(
                                build_id, status="failed", error_message=src_res.error_message
                            )
                            await progress_msg.reply_text(f"❌ {src_res.error_message}")
                        else:
                            db.update_build_status(
                                build_id,
                                status="source_exported",
                                output_filepath=str(src_res.zip_path),
                                file_size_bytes=src_res.file_size_bytes,
                            )
                            await update_status("📤 Mengirim Source Project iOS (ZIP)...")
                            with open(src_res.zip_path, "rb") as f:
                                await progress_msg.reply_document(
                                    document=f,
                                    filename=ios_filename,
                                    caption=(
                                        f"📦 *Source Project iOS (ZIP) Siap!*\n"
                                        f"• Aplikasi: *{draft['app_name']}*\n"
                                        f"• Bundle ID: `{draft['bundle_identifier']}`\n\n"
                                        "⚠️ *Catatan:* Ini adalah source project iOS (Swift + WKWebView + XcodeGen), "
                                        "bukan file `.ipa` jadi, karena remote macOS build belum dikonfigurasi.\n"
                                        "Aktifkan GitHub Actions macOS runner di `.env` untuk build `.ipa` otomatis."
                                    ),
                                    parse_mode="Markdown",
                                )
                            await progress_msg.reply_text(
                                get_ios_distribution_guide(), parse_mode="Markdown"
                            )
                finally:
                    file_manager.cleanup_directory(work_dir)

            await update_status("✅ *Proses selesai!* Gunakan /history untuk melihat riwayat build.")

    except BuildQueueError as exc:
        await update_status(f"⏳ {exc}")
    except Exception as exc:
        logger.exception("Error tidak terduga pada pipeline build user %d: %s", telegram_id, exc)
        await update_status("❌ Terjadi kesalahan internal saat memproses build. Silakan coba lagi.")
    finally:
        logo_dir_str = draft.get("logo_dir")
        if logo_dir_str:
            file_manager.cleanup_directory(Path(logo_dir_str))


async def cancel_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """Membatalkan alur percakapan dan membersihkan file sementara user."""
    draft = context.user_data.pop("build_draft", None)
    if draft and draft.get("logo_dir"):
        context.bot_data["file_manager"].cleanup_directory(Path(draft["logo_dir"]))

    if update.message:
        await update.message.reply_text("❌ Proses dibatalkan. Ketik /start untuk kembali ke menu utama.")
    return ConversationHandler.END


def build_convert_conversation_handler() -> ConversationHandler:
    """Membangun ConversationHandler terisolasi per user untuk seluruh alur konversi."""
    from handlers.apk import apk_command
    from handlers.ipa import ipa_command

    return ConversationHandler(
        entry_points=[
            CommandHandler("convert", convert_command),
            CommandHandler("apk", apk_command),
            CommandHandler("ipa", ipa_command),
            CallbackQueryHandler(convert_command, pattern=r"^menu:convert$"),
            CallbackQueryHandler(apk_command, pattern=r"^menu:apk$"),
            CallbackQueryHandler(ipa_command, pattern=r"^menu:ipa$"),
        ],
        states={
            STATE_URL: [MessageHandler(filters.TEXT & ~filters.COMMAND, receive_url)],
            STATE_PLATFORM: [CallbackQueryHandler(receive_platform, pattern=r"^plat:(android|ios|both)$")],
            STATE_APP_NAME: [MessageHandler(filters.TEXT & ~filters.COMMAND, receive_app_name)],
            STATE_FILENAME: [MessageHandler(filters.TEXT & ~filters.COMMAND, receive_filename)],
            STATE_PACKAGE_NAME: [MessageHandler(filters.TEXT & ~filters.COMMAND, receive_package_name)],
            STATE_BUNDLE_ID: [MessageHandler(filters.TEXT & ~filters.COMMAND, receive_bundle_id)],
            STATE_LOGO: [
                MessageHandler(filters.PHOTO | filters.Document.IMAGE, receive_logo_upload),
                CallbackQueryHandler(handle_logo_choice, pattern=r"^logo:default$"),
            ],
            STATE_LOGO_CONFIRM: [
                CallbackQueryHandler(handle_logo_choice, pattern=r"^logo:(confirm|reupload|default)$")
            ],
            STATE_SPLASH_COLOR: [
                CallbackQueryHandler(receive_splash_color_callback, pattern=r"^splash:#[0-9A-Fa-f]{6}$"),
                MessageHandler(filters.TEXT & ~filters.COMMAND, receive_splash_color_text),
            ],
            STATE_ORIENTATION: [
                CallbackQueryHandler(receive_orientation, pattern=r"^orient:(portrait|landscape|auto)$")
            ],
            STATE_CONFIRM: [
                CallbackQueryHandler(
                    handle_confirm_action,
                    pattern=r"^confirm:(start|cancel|toggle_js|toggle_ptr|toggle_build_type)$",
                )
            ],
        },
        fallbacks=[CommandHandler("cancel", cancel_command)],
        per_user=True,
        per_chat=True,
        allow_reentry=True,
    )
