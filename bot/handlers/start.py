# ============================================================
# bot/handlers/start.py - Handler cho /start và main menu
# ============================================================
#
# GIẢI THÍCH HANDLER TRONG python-telegram-bot:
#
# Handler = Class xử lý 1 loại event cụ thể từ Telegram
#
# Các loại Handler phổ biến:
#   CommandHandler("/start")      → khi user gửi lệnh /start
#   MessageHandler(filters.TEXT)  → khi user gửi text message
#   CallbackQueryHandler          → khi user click inline button
#   ConversationHandler           → quản lý multi-step flows
#
# GIẢI THÍCH UPDATE vs CONTEXT:
#
#   update: Chứa thông tin về event
#     - update.message: Message object (nếu là message)
#     - update.callback_query: CallbackQuery (nếu là inline click)
#     - update.effective_user: User đã gửi
#     - update.effective_chat: Chat chứa message
#
#   context: Bot framework context
#     - context.bot: Bot instance để gửi message
#     - context.user_data: Dict lưu data của user (persistent trong session)
#     - context.chat_data: Dict lưu data của chat
#     - context.args: Arguments của command (/cmd arg1 arg2)
#
# GIẢI THÍCH ASYNC/AWAIT:
#   Tất cả handler phải là async function
#   Vì gửi/nhận message là I/O operation → cần await
#   await = "chờ I/O xong rồi tiếp tục, không block thread"
# ============================================================

from telegram import Update
from telegram.ext import ContextTypes, CommandHandler, CallbackQueryHandler

from bot.keyboards.main_menu import get_main_menu_keyboard, get_platform_menu_keyboard, get_admin_menu_keyboard
from bot.middlewares.auth import log_command, rate_limit, require_admin
from config.settings import settings
from loguru import logger


# ─── /start command ────────────────────────────────────────────
@log_command
@rate_limit
async def start_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """
    Xử lý lệnh /start.
    Đây là entry point đầu tiên khi user tương tác với bot.

    FLOW:
    1. User gửi /start
    2. Bot trả về welcome message + main menu keyboard
    """
    user = update.effective_user

    # Tạo welcome message với HTML formatting
    welcome_text = (
        f"👋 Xin chào, <b>{user.first_name}</b>!\n\n"
        f"🤖 <b>Social Monitor Bot</b>\n"
        f"{'─' * 28}\n\n"
        f"Bot giúp bạn theo dõi trạng thái:\n"
        f"📘 Facebook Profile/Group/Post/Video\n"
        f"🎥 TikTok Username\n"
        f"📸 Instagram Username\n\n"
        f"📡 Tự động thông báo khi:\n"
        f"  • UID chuyển <b>LIVE → DIE</b> hoặc ngược lại\n"
        f"  • Username bị thay đổi\n"
        f"  • Tick xanh thay đổi\n\n"
        f"👇 Chọn menu bên dưới để bắt đầu:"
    )

    await update.message.reply_text(
        text=welcome_text,
        parse_mode="HTML",
        reply_markup=get_main_menu_keyboard(),
    )

    logger.info(f"👤 User {user.id} (@{user.username}) đã /start")


# ─── /help command ─────────────────────────────────────────────
@log_command
async def help_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Hiển thị hướng dẫn sử dụng."""

    help_text = (
        "❓ <b>Hướng dẫn sử dụng</b>\n"
        f"{'─' * 28}\n\n"
        "<b>📋 Lệnh cơ bản:</b>\n"
        "/start - Mở menu chính\n"
        "/add - Thêm UID mới\n"
        "/list - Danh sách UID đang theo dõi\n"
        "/search - Tìm kiếm UID\n"
        "/stats - Xem thống kê\n"
        "/help - Hiển thị trợ giúp này\n\n"
        "<b>⚙️ Lệnh Admin:</b>\n"
        "/admin - Menu quản trị\n"
        "/export - Xuất danh sách CSV\n"
        "/import - Nhập danh sách CSV\n"
        "/check - Force kiểm tra ngay\n\n"
        "<b>💡 Cách thêm UID:</b>\n"
        "1. Gõ /add hoặc nhấn ➕ Thêm UID\n"
        "2. Chọn platform (Facebook/TikTok/Instagram)\n"
        "3. Nhập UID hoặc username\n"
        "4. Thêm ghi chú (tùy chọn)\n"
        "5. Xác nhận để lưu\n\n"
        "<b>🔔 Thông báo tự động:</b>\n"
        "Bot sẽ kiểm tra định kỳ và gửi alert ngay khi\n"
        "phát hiện thay đổi trạng thái."
    )

    await update.effective_message.reply_text(
        text=help_text,
        parse_mode="HTML",
        reply_markup=get_main_menu_keyboard(),
    )


# ─── Callback query handler cho main menu ─────────────────────
@log_command
async def main_menu_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """
    Xử lý callback khi user click các nút trong main menu.

    GIẢI THÍCH CALLBACK QUERY:
    Khi user click InlineKeyboardButton có callback_data:
    1. Telegram gửi CallbackQuery đến bot
    2. CallbackQuery.data = callback_data của button
    3. Phải gọi query.answer() để tắt "loading" indicator
    4. Có thể edit message gốc thay vì gửi message mới

    edit_message_text vs reply_text:
    - reply_text: Gửi message mới (chat dài ra)
    - edit_message_text: Sửa message hiện tại (chat gọn hơn)
    → Prefer edit_message_text cho navigation menu
    """

    query = update.callback_query

    # Phải answer() để Telegram biết bot đã nhận callback
    # Không gọi answer() → button hiển thị loading mãi
    await query.answer()

    data = query.data  # Ví dụ: "menu:facebook"
    parts = data.split(":")  # ["menu", "facebook"]
    action = parts[1] if len(parts) > 1 else ""

    if action == "main":
        # Quay về main menu
        user = update.effective_user
        welcome_text = (
            f"👋 <b>{user.first_name}</b>, chọn tính năng:\n\n"
            f"📘 Facebook | 🎥 TikTok | 📸 Instagram\n"
            f"📊 Thống kê | 🔍 Tìm kiếm | ⚙️ Admin"
        )
        await query.edit_message_text(
            text=welcome_text,
            parse_mode="HTML",
            reply_markup=get_main_menu_keyboard(),
        )

    elif action in ("facebook", "tiktok", "instagram"):
        # Mở menu của platform cụ thể
        platform_names = {
            "facebook": "📘 Facebook",
            "tiktok": "🎥 TikTok",
            "instagram": "📸 Instagram",
        }
        platform_text = (
            f"{platform_names[action]}\n"
            f"{'─' * 25}\n"
            f"Chọn thao tác bạn muốn thực hiện:"
        )
        await query.edit_message_text(
            text=platform_text,
            parse_mode="HTML",
            reply_markup=get_platform_menu_keyboard(action),
        )

    elif action == "stats":
        # Chuyển sang hiển thị thống kê
        # Import để tránh circular import
        from bot.handlers.admin import show_stats_text
        await show_stats_text(query, context)

    elif action == "admin":
        # Kiểm tra quyền admin trực tiếp trong callback
        user_id = update.effective_user.id
        if user_id not in settings.admin_ids_list:
            await query.answer("⛔ Bạn không có quyền admin!", show_alert=True)
            return

        await query.edit_message_text(
            text=(
                "⚙️ <b>Menu Admin</b>\n"
                f"{'─' * 25}\n"
                "Chọn thao tác quản trị:"
            ),
            parse_mode="HTML",
            reply_markup=get_admin_menu_keyboard(),
        )

    elif action == "help":
        help_text = (
            "❓ <b>Trợ giúp nhanh</b>\n"
            f"{'─' * 25}\n"
            "/start - Menu chính\n"
            "/add - Thêm UID mới\n"
            "/list - Danh sách UID\n"
            "/search &lt;từ khóa&gt; - Tìm kiếm\n"
            "/stats - Thống kê\n"
            "/help - Trợ giúp đầy đủ"
        )
        await query.edit_message_text(
            text=help_text,
            parse_mode="HTML",
            reply_markup=get_main_menu_keyboard(),
        )

    elif action == "search":
        await query.edit_message_text(
            text=(
                "🔍 <b>Tìm kiếm UID</b>\n"
                f"{'─' * 25}\n"
                "Gõ lệnh: <code>/search &lt;từ khóa&gt;</code>\n\n"
                "Ví dụ:\n"
                "<code>/search john.doe</code>\n"
                "<code>/search 100044</code>\n"
                "<code>/search VIP</code> (tìm theo category)"
            ),
            parse_mode="HTML",
            reply_markup=get_main_menu_keyboard(),
        )

    else:
        # Callback không xác định
        await query.answer("⚠️ Tính năng đang phát triển...")


def get_start_handlers():
    """
    Trả về list các Handler cần đăng ký vào Application.

    CÁCH ĐĂNG KÝ HANDLER:
        app.add_handler(CommandHandler("start", start_handler))

    Đóng gói trong function để:
    - Tập trung quản lý handlers theo module
    - Dễ import và đăng ký trong main.py
    """
    return [
        CommandHandler("start", start_handler),
        CommandHandler("help", help_handler),
        # Pattern: "menu:*" - match tất cả callback bắt đầu bằng "menu:"
        CallbackQueryHandler(main_menu_callback, pattern="^menu:"),
    ]
