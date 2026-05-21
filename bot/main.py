# ============================================================
# bot/main.py - Entry point khởi động Telegram Bot
# ============================================================
#
# GIẢI THÍCH POLLING vs WEBHOOK:
#
# POLLING (đang dùng - phù hợp cho local/dev):
#   Bot → hỏi Telegram server liên tục: "Có message mới không?"
#   Telegram → trả về messages mới
#   Ưu điểm: Không cần domain, không cần SSL, đơn giản
#   Nhược điểm: Tốn băng thông, độ trễ cao hơn
#
# WEBHOOK (cho production):
#   Telegram → tự động push message đến URL của bot
#   Ưu điểm: Real-time hơn, tốn ít tài nguyên hơn
#   Nhược điểm: Cần domain + SSL certificate
#
# Application (python-telegram-bot v20+):
# - Thay thế Updater + Dispatcher trong phiên bản cũ
# - Builder pattern để cấu hình
# - Tích hợp async/await hoàn toàn
#
# FLOW KHỞI ĐỘNG:
# main() → setup_application() → đăng ký handlers
#        → init_db() → start scheduler
#        → run_polling() (vòng lặp chính)
# ============================================================

import asyncio
import signal
from telegram.ext import Application, ApplicationBuilder

from config.settings import settings
from utils.logger import setup_logger
from database.connection import init_db
from services.notifier import notifier
from schedulers.checker import checker_scheduler
from loguru import logger

# Import handlers từ các module
from bot.handlers.start import get_start_handlers
from bot.handlers.facebook import get_facebook_handlers
from bot.handlers.social_handlers import get_tiktok_handlers, get_instagram_handlers
from bot.handlers.admin import get_admin_handlers


def create_application() -> Application:
    """
    Khởi tạo Telegram Application với tất cả cấu hình.

    ApplicationBuilder: Builder pattern để tạo Application
    - Dễ cấu hình từng bước
    - Có thể thêm rate limiting, persistence, v.v.

    GIẢI THÍCH BUILDER PATTERN:
    Thay vì constructor phức tạp:
        Application(token, ..., 20 tham số...)
    Dùng builder:
        Application.builder().token(...).concurrent_updates(...).build()
    Mỗi bước thêm 1 config, dễ đọc, dễ thay đổi.
    """

    application = (
        ApplicationBuilder()
        .token(settings.telegram_bot_token)
        # Số updates xử lý đồng thời
        # True: xử lý tất cả song song (cần cẩn thận với race condition)
        # False: xử lý tuần tự (an toàn hơn)
        .concurrent_updates(True)
        .build()
    )

    return application


def register_handlers(application: Application) -> None:
    """
    Đăng ký tất cả handlers vào Application.

    THỨ TỰ QUAN TRỌNG:
    Handler được kiểm tra theo thứ tự thêm vào.
    Handler match đầu tiên sẽ được dùng → thêm specific handlers trước.

    ConversationHandler phải đứng TRƯỚC CallbackQueryHandler chung
    vì ConversationHandler có pattern riêng cần ưu tiên.
    """

    # 1. ConversationHandlers (FSM) - phải đứng đầu
    for handler in get_facebook_handlers():
        application.add_handler(handler)

    # TikTok và Instagram handlers
    for handler in get_tiktok_handlers():
        application.add_handler(handler)

    for handler in get_instagram_handlers():
        application.add_handler(handler)

    # 2. Start và navigation
    for handler in get_start_handlers():
        application.add_handler(handler)

    # 3. Admin commands
    for handler in get_admin_handlers():
        application.add_handler(handler)

    # 4. Error handler - bắt tất cả lỗi chưa được xử lý
    application.add_error_handler(error_handler)

    logger.info("✅ Đã đăng ký tất cả handlers")


async def error_handler(update, context) -> None:
    """
    Global error handler: bắt tất cả lỗi xảy ra trong handlers.

    GIẢI THÍCH:
    Nếu 1 handler raise exception và không tự catch:
    → python-telegram-bot gọi error_handler này
    → Log lỗi + thông báo cho user (nếu có)
    → Bot tiếp tục chạy (không crash)

    Không có error_handler: Bot có thể crash khi gặp lỗi bất ngờ.
    """
    logger.error(f"❌ Lỗi khi xử lý update: {context.error}")
    logger.exception(context.error)

    # Thông báo lỗi cho user nếu có
    if update and update.effective_message:
        try:
            await update.effective_message.reply_text(
                "⚠️ Đã xảy ra lỗi! Vui lòng thử lại sau.\n"
                "Nếu lỗi tiếp tục, liên hệ admin."
            )
        except Exception:
            pass  # Bỏ qua nếu không gửi được


async def post_init(application: Application) -> None:
    """
    Hook chạy SAU KHI Application khởi tạo, TRƯỚC KHI polling bắt đầu.

    Dùng để:
    - Khởi tạo database
    - Inject Bot instance vào các services
    - Khởi động scheduler
    - Gửi thông báo "bot đã online"

    GIẢI THÍCH post_init hook:
    Application có vòng đời: init → post_init → run → post_stop → shutdown
    post_init = thời điểm hoàn hảo để setup dependencies
    vì Bot đã sẵn sàng nhưng chưa nhận updates
    """
    logger.info("🚀 Đang khởi tạo bot...")

    # Khởi tạo database tables
    # await init_db()

    # Inject Bot instance vào notifier service
    # Giờ notifier có thể gửi Telegram message
    notifier.set_bot(application.bot)

    # Khởi động scheduler
    checker_scheduler.start()

    # Thông báo cho admin: bot đã online
    for admin_id in settings.admin_ids_list:
        try:
            await application.bot.send_message(
                chat_id=admin_id,
                text=(
                    "🟢 <b>Bot đã khởi động!</b>\n"
                    f"Kiểm tra định kỳ: mỗi {settings.check_interval_seconds}s\n"
                    f"Environment: {settings.app_env}"
                ),
                parse_mode="HTML",
            )
        except Exception as e:
            logger.warning(f"Không thể thông báo cho admin {admin_id}: {e}")

    logger.info("✅ Bot đã sẵn sàng hoạt động!")


async def post_stop(application: Application) -> None:
    """
    Hook chạy khi bot dừng (Ctrl+C hoặc kill signal).

    Dùng để cleanup gracefully:
    - Dừng scheduler
    - Thông báo cho admin: bot offline
    """
    logger.info("⏹️ Đang dừng bot...")

    # Dừng scheduler
    checker_scheduler.stop()

    # Thông báo bot offline
    for admin_id in settings.admin_ids_list:
        try:
            await application.bot.send_message(
                chat_id=admin_id,
                text="🔴 <b>Bot đã offline!</b>",
                parse_mode="HTML",
            )
        except Exception:
            pass

    logger.info("✅ Bot đã dừng gracefully")


def main() -> None:
    """
    Entry point chính của Telegram Bot.

    CÁCH CHẠY:
        python -m bot.main
    hoặc từ run.py:
        from bot.main import main
        main()
    """

    # Setup logging trước tiên
    setup_logger(settings.log_level)

    logger.info("=" * 50)
    logger.info("🤖 Social Monitor Bot")
    logger.info(f"Environment: {settings.app_env}")
    logger.info(f"Database: {'SQLite' if settings.is_sqlite else 'PostgreSQL'}")
    logger.info("=" * 50)

    # Tạo Application
    application = create_application()

    # Đăng ký handlers
    register_handlers(application)

    # Đăng ký lifecycle hooks
    application.post_init = post_init
    application.post_stop = post_stop

    # Khởi động bot với polling
    # run_polling() là vòng lặp blocking cho đến khi Ctrl+C
    logger.info("🔄 Bắt đầu polling Telegram...")
    application.run_polling(
        allowed_updates=["message", "callback_query", "inline_query"],
        drop_pending_updates=True,  # Bỏ qua messages trong lúc offline
        close_loop=False,           # Không đóng event loop (dùng chung với FastAPI)
    )


if __name__ == "__main__":
    main()
