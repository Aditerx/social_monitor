# ============================================================
# run.py - Entry point chạy Bot + Dashboard song song
# ============================================================
#
# GIẢI THÍCH KIẾN TRÚC CHẠY SONG SONG:
#
# Bot Telegram và Web Dashboard đều cần async event loop.
# Thay vì 2 process riêng, ta dùng asyncio.gather() để
# chạy cả 2 coroutine trong CÙNG 1 event loop.
#
# Flow:
#   asyncio.run(main())
#       └── asyncio.gather(
#               run_bot(),        ← Telegram polling
#               run_dashboard()   ← Uvicorn HTTP server
#           )
#
# TÁCH BIỆT HOÀN TOÀN:
# run.py KHÔNG import từ bot/main.py (tránh circular import).
# Thay vào đó, run.py tự setup Application và đăng ký handlers.
# ============================================================

import asyncio
import signal
import sys

import uvicorn
from loguru import logger

from config.settings import settings
from utils.logger import setup_logger


# ─── Chạy FastAPI Dashboard ────────────────────────────────────
async def run_dashboard() -> None:
    """
    Khởi động uvicorn server để serve FastAPI dashboard.

    Dùng uvicorn.Server.serve() (async) thay vì uvicorn.run() (blocking)
    để có thể chạy song song với bot trong cùng event loop.
    """
    config = uvicorn.Config(
        app="dashboard.app:app",          # Import string: module:variable
        host="0.0.0.0",                   # Lắng nghe mọi interface
        port=settings.dashboard_port,
        reload=False,                     # Tắt reload khi chạy cùng bot
        log_level=settings.log_level.lower(),
        access_log=not settings.is_production,
    )
    server = uvicorn.Server(config)
    logger.info(f"🌐 Dashboard: http://0.0.0.0:{settings.dashboard_port}")
    await server.serve()


# ─── Chạy Telegram Bot ─────────────────────────────────────────
async def run_bot() -> None:
    """
    Khởi động Telegram Bot với polling.

    LIFECYCLE:
    1. Tạo Application
    2. Đăng ký handlers
    3. Khởi tạo DB + Scheduler + Notifier
    4. Bắt đầu polling (async, không block)
    5. Chờ cho đến khi nhận stop signal
    6. Cleanup gracefully
    """
    from telegram.ext import ApplicationBuilder
    from database.connection import init_db
    from services.notifier import notifier
    from schedulers.checker import checker_scheduler

    # Import handlers (lazy để tránh circular import ở module level)
    from bot.handlers.start import get_start_handlers
    from bot.handlers.facebook import get_facebook_handlers
    from bot.handlers.social_handlers import get_tiktok_handlers, get_instagram_handlers
    from bot.handlers.admin import get_admin_handlers
    from bot.main import error_handler

    # ── Tạo Application ──────────────────────────────────────
    application = (
        ApplicationBuilder()
        .token(settings.telegram_bot_token)
        .concurrent_updates(True)
        .build()
    )

    # ── Đăng ký Handlers ─────────────────────────────────────
    # ConversationHandlers (FSM) phải đăng ký TRƯỚC
    for handler in get_facebook_handlers():
        application.add_handler(handler)

    for handler in get_tiktok_handlers():
        application.add_handler(handler)

    for handler in get_instagram_handlers():
        application.add_handler(handler)

    for handler in get_start_handlers():
        application.add_handler(handler)

    for handler in get_admin_handlers():
        application.add_handler(handler)

    application.add_error_handler(error_handler)
    logger.info("✅ Đã đăng ký tất cả handlers")

    # ── Khởi tạo DB + Services ────────────────────────────────
    await init_db()
    notifier.set_bot(application.bot)
    checker_scheduler.start()

    # ── Chạy Bot ──────────────────────────────────────────────
    async with application:
        await application.initialize()
        await application.start()

        # Thông báo admin: bot online
        for admin_id in settings.admin_ids_list:
            try:
                await application.bot.send_message(
                    chat_id=admin_id,
                    text=(
                        "🟢 <b>Social Monitor đã online!</b>\n"
                        f"🌐 Dashboard: <code>http://localhost:{settings.dashboard_port}</code>\n"
                        f"⏰ Check interval: <b>{settings.check_interval_seconds}s</b>\n"
                        f"🌍 Mode: <b>{settings.app_env}</b>"
                    ),
                    parse_mode="HTML",
                )
            except Exception as e:
                logger.warning(f"Không thể notify admin {admin_id}: {e}")

        logger.info("🤖 Telegram Bot đang polling...")

        await application.updater.start_polling(
            allowed_updates=["message", "callback_query"],
            drop_pending_updates=True,
        )

        # Chạy mãi cho đến khi bị interrupt
        # asyncio.Event().wait() = suspend coroutine mà không dùng CPU
        stop_event = asyncio.Event()

        def handle_stop():
            stop_event.set()

        loop = asyncio.get_event_loop()
        for sig in (signal.SIGINT, signal.SIGTERM):
            try:
                loop.add_signal_handler(sig, handle_stop)
            except NotImplementedError:
                # Windows không hỗ trợ add_signal_handler
                pass

        await stop_event.wait()

        # ── Cleanup ──────────────────────────────────────────
        logger.info("⏹️  Đang dừng bot...")
        checker_scheduler.stop()

        for admin_id in settings.admin_ids_list:
            try:
                await application.bot.send_message(
                    chat_id=admin_id,
                    text="🔴 <b>Bot đã offline!</b>",
                    parse_mode="HTML",
                )
            except Exception:
                pass

        await application.updater.stop()
        await application.stop()
        await application.shutdown()
        logger.info("✅ Bot đã dừng gracefully")


# ─── Main Entry Point ──────────────────────────────────────────
async def main() -> None:
    """
    Coroutine chính: khởi động Bot + Dashboard song song.

    asyncio.gather() chạy tất cả coroutine đồng thời:
    - Nếu 1 coroutine lỗi → gather raise exception → dừng tất cả
    - return_exceptions=False: muốn biết ngay khi có lỗi
    """
    try:
        await asyncio.gather(
            run_bot(),
            run_dashboard(),
        )
    except KeyboardInterrupt:
        logger.info("⏹️  Nhận Ctrl+C - đang dừng...")
    except Exception as e:
        logger.critical(f"❌ Lỗi nghiêm trọng: {e}")
        raise


if __name__ == "__main__":
    # Setup logging ngay từ đầu
    setup_logger(settings.log_level)

    logger.info("=" * 52)
    logger.info("  🚀  Social Monitor Bot")
    logger.info(f"  📊  Dashboard → http://localhost:{settings.dashboard_port}")
    logger.info(f"  🗄️   DB        → {'SQLite' if settings.is_sqlite else 'PostgreSQL'}")
    logger.info(f"  ⏰   Interval  → {settings.check_interval_seconds}s")
    logger.info(f"  🌍  Mode      → {settings.app_env}")
    logger.info("=" * 52)

    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        logger.info("👋 Đã dừng.")
    sys.exit(0)
