# ============================================================
# bot/handlers/facebook.py - Handlers cho Facebook commands
# ============================================================
#
# GIẢI THÍCH ConversationHandler (FSM Flow):
#
# ConversationHandler quản lý multi-step conversation:
#
# entry_points: Các handler kích hoạt bắt đầu conversation
#   → Ví dụ: CommandHandler("add") hoặc CallbackQuery "facebook:add"
#
# states: Dict ánh xạ state → list handlers xử lý trong state đó
#   → CHOOSING_PLATFORM: [MessageHandler để nhận platform]
#   → ENTERING_UID:      [MessageHandler để nhận UID]
#
# fallbacks: Handler chạy khi không match state nào
#   → CommandHandler("cancel"): hủy conversation
#
# FLOW THÊM UID FACEBOOK:
# /add → (chọn platform Facebook) → (nhập UID) → (chọn type)
#      → (nhập note) → (confirm) → LƯU DB → XONG
#
# GIẢI THÍCH context.user_data:
# Dictionary lưu data tạm thời của user trong suốt conversation.
# Tự động xóa khi conversation kết thúc.
# Dùng để truyền data giữa các bước:
#   context.user_data["platform"] = "facebook"
#   context.user_data["uid"] = "100044"
# ============================================================

from telegram import Update, InlineKeyboardMarkup, InlineKeyboardButton
from telegram.ext import (
    ContextTypes,
    CommandHandler,
    MessageHandler,
    CallbackQueryHandler,
    ConversationHandler,
    filters,
)
from loguru import logger

from bot.states.add_uid import (
    CHOOSING_PLATFORM, ENTERING_UID, ENTERING_TYPE,
    ENTERING_NOTE, CONFIRMING, END
)
from bot.keyboards.main_menu import (
    get_uid_list_keyboard, get_uid_detail_keyboard,
    get_confirm_delete_keyboard, get_cancel_keyboard,
    get_platform_menu_keyboard,
)
from bot.middlewares.auth import log_command, rate_limit, require_admin
from database.connection import AsyncSessionLocal
from services.uid_service import uid_service
from services.facebook_service import facebook_service


# ══════════════════════════════════════════════════════════════
# PHẦN 1: XEM DANH SÁCH & CHI TIẾT UID
# ══════════════════════════════════════════════════════════════

async def facebook_list_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """
    Hiển thị danh sách UID Facebook với phân trang.

    callback_data format: "facebook:list:{page}" hoặc "facebook:filter:{status}:{page}"

    GIẢI THÍCH PAGINATION LOGIC:
    - Tổng 25 UID, mỗi trang 10 → 3 trang
    - Trang 1: offset=0, limit=10
    - Trang 2: offset=10, limit=10
    - Trang 3: offset=20, limit=10
    - total_pages = ceil(total / page_size)
    """
    query = update.callback_query
    await query.answer()

    # Parse callback data
    # "facebook:list:2" → parts = ["facebook", "list", "2"]
    parts = query.data.split(":")
    action = parts[1]  # "list" hoặc "filter"
    page = int(parts[2]) if len(parts) > 2 else 1

    # Nếu là filter, lấy status filter
    status_filter = None
    if action == "filter" and len(parts) > 2:
        status_filter = parts[2]  # "live" hoặc "die"
        page = int(parts[3]) if len(parts) > 3 else 1

    PAGE_SIZE = 8  # Số UID mỗi trang (8 để không quá dài)

    async with AsyncSessionLocal() as db:
        uids, total = await uid_service.list_uids(
            db=db,
            platform="facebook",
            status=status_filter,
            page=page,
            page_size=PAGE_SIZE,
        )

    if not uids:
        empty_text = (
            "📭 <b>Chưa có UID Facebook nào</b>\n\n"
            "Nhấn ➕ Thêm UID để bắt đầu theo dõi."
        )
        await query.edit_message_text(
            text=empty_text,
            parse_mode="HTML",
            reply_markup=get_platform_menu_keyboard("facebook"),
        )
        return

    # Tính tổng số trang
    import math
    total_pages = math.ceil(total / PAGE_SIZE)

    # Tạo header text
    filter_text = f" | 🟢 LIVE" if status_filter == "live" else f" | 🔴 DIE" if status_filter == "die" else ""
    header = (
        f"📘 <b>Facebook UIDs</b>{filter_text}\n"
        f"{'─' * 25}\n"
        f"Tổng: <b>{total}</b> UID | Trang {page}/{total_pages}\n\n"
        f"Nhấn vào UID để xem chi tiết:"
    )

    await query.edit_message_text(
        text=header,
        parse_mode="HTML",
        reply_markup=get_uid_list_keyboard(
            uids=uids,
            platform="facebook",
            current_page=page,
            total_pages=total_pages,
            status_filter=status_filter,
        ),
    )


async def facebook_detail_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """
    Hiển thị chi tiết 1 UID Facebook.
    callback_data: "facebook:detail:{uid_id}"
    """
    query = update.callback_query
    await query.answer()

    parts = query.data.split(":")
    uid_id = int(parts[2])

    async with AsyncSessionLocal() as db:
        uid_obj = await uid_service.get_uid(db, uid_id)

    if not uid_obj:
        await query.answer("❌ Không tìm thấy UID!", show_alert=True)
        return

    # Format thông tin chi tiết
    status_icon = "🟢 LIVE" if uid_obj.status == "live" else "🔴 DIE" if uid_obj.status == "die" else "⚪ UNKNOWN"
    verified_text = "✅ Có tick xanh" if uid_obj.is_verified else "❌ Không có tick xanh"

    last_checked = (
        uid_obj.last_checked_at.strftime("%d/%m/%Y %H:%M:%S")
        if uid_obj.last_checked_at else "Chưa kiểm tra"
    )

    detail_text = (
        f"📘 <b>Chi tiết Facebook UID</b>\n"
        f"{'─' * 28}\n"
        f"🆔 UID: <code>{uid_obj.uid}</code>\n"
        f"📌 Loại: {uid_obj.type}\n"
        f"👤 Username: {uid_obj.username or 'N/A'}\n"
        f"📛 Tên: {uid_obj.display_name or 'N/A'}\n"
        f"📊 Trạng thái: <b>{status_icon}</b>\n"
        f"🏅 Verified: {verified_text}\n"
        f"📁 Category: {uid_obj.category or 'Chưa phân loại'}\n"
        f"📝 Ghi chú: {uid_obj.note or 'Không có'}\n"
        f"🕐 Kiểm tra lần cuối: {last_checked}\n"
        f"📅 Thêm vào: {uid_obj.created_at.strftime('%d/%m/%Y %H:%M')}\n"
    )

    await query.edit_message_text(
        text=detail_text,
        parse_mode="HTML",
        reply_markup=get_uid_detail_keyboard(uid_id, "facebook"),
    )


async def facebook_check_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """
    Force kiểm tra ngay 1 UID.
    callback_data: "facebook:check:{uid_id}"
    """
    query = update.callback_query
    await query.answer("🔍 Đang kiểm tra...")

    parts = query.data.split(":")
    uid_id = int(parts[2])

    async with AsyncSessionLocal() as db:
        uid_obj = await uid_service.get_uid(db, uid_id)

        if not uid_obj:
            await query.answer("❌ Không tìm thấy UID!", show_alert=True)
            return

        # Thông báo đang kiểm tra
        await query.edit_message_text(
            text=f"🔍 Đang kiểm tra UID <code>{uid_obj.uid}</code>...",
            parse_mode="HTML",
        )

        # Thực hiện kiểm tra
        check_result = await facebook_service.check_by_type(uid_obj.uid, uid_obj.type)

        # Cập nhật DB
        success, has_changed, updated = await uid_service.apply_check_result(
            db=db,
            uid_id=uid_id,
            result=check_result,
        )
        await db.commit()
        if updated:
            await db.refresh(updated)

    # Hiển thị kết quả
    status_icon = "🟢" if updated.status == "live" else "🔴" if updated.status == "die" else "⚠️" if updated.status == "error" else "⚪"
    change_text = "\n\n⚠️ <b>Đã phát hiện thay đổi và gửi thông báo!</b>" if has_changed else ""

    result_text = (
        f"✅ <b>Kết quả kiểm tra</b>\n"
        f"{'─' * 25}\n"
        f"UID: <code>{uid_obj.uid}</code>\n"
        f"Trạng thái: {status_icon} <b>{updated.status.upper()}</b>\n"
        f"Username: {updated.username or 'N/A'}\n"
        f"Error: {check_result.error or 'Không có'}"
        f"{change_text}"
    )

    await query.edit_message_text(
        text=result_text,
        parse_mode="HTML",
        reply_markup=get_uid_detail_keyboard(uid_id, "facebook"),
    )


async def facebook_delete_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """
    Hiển thị confirm dialog trước khi xóa.
    callback_data: "facebook:delete:{uid_id}"
    """
    query = update.callback_query
    await query.answer()

    parts = query.data.split(":")
    uid_id = int(parts[2])

    async with AsyncSessionLocal() as db:
        uid_obj = await uid_service.get_uid(db, uid_id)

    if not uid_obj:
        await query.answer("❌ Không tìm thấy UID!", show_alert=True)
        return

    await query.edit_message_text(
        text=(
            f"⚠️ <b>Xác nhận xóa?</b>\n"
            f"{'─' * 25}\n"
            f"UID: <code>{uid_obj.uid}</code>\n"
            f"Platform: Facebook\n"
            f"Username: {uid_obj.username or 'N/A'}\n\n"
            f"🗑️ Hành động này <b>không thể hoàn tác</b>!"
        ),
        parse_mode="HTML",
        reply_markup=get_confirm_delete_keyboard(uid_id, "facebook"),
    )


async def facebook_confirm_delete_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """
    Thực hiện xóa UID sau khi user confirm.
    callback_data: "facebook:confirm_delete:{uid_id}"
    """
    query = update.callback_query
    await query.answer()

    parts = query.data.split(":")
    uid_id = int(parts[2])

    async with AsyncSessionLocal() as db:
        success, message = await uid_service.delete_uid(
            db=db,
            uid_id=uid_id,
            deleted_by=update.effective_user.id,
        )
        await db.commit()

    await query.edit_message_text(
        text=f"{'✅' if success else '❌'} {message}",
        parse_mode="HTML",
        reply_markup=get_platform_menu_keyboard("facebook"),
    )


# ══════════════════════════════════════════════════════════════
# PHẦN 2: THÊM UID - ConversationHandler (FSM)
# ══════════════════════════════════════════════════════════════

async def add_uid_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """
    ENTRY POINT: Bắt đầu flow thêm UID.

    Có thể được gọi từ:
    1. Command: /add
    2. Callback: "facebook:add" (đã biết platform)

    Returns:
        State tiếp theo trong ConversationHandler
        CHOOSING_PLATFORM: nếu chưa biết platform
        ENTERING_UID: nếu đã biết platform (từ callback)
    """

    # Reset user data để bắt đầu fresh
    context.user_data.clear()

    # Kiểm tra xem đây là command hay callback
    is_callback = update.callback_query is not None

    if is_callback:
        query = update.callback_query
        await query.answer()

        # Đã biết platform từ callback_data
        parts = query.data.split(":")
        if len(parts) >= 2:
            context.user_data["platform"] = parts[0]  # "facebook"

        message_func = query.edit_message_text
    else:
        message_func = update.message.reply_text

    # Nếu đã có platform → bỏ qua bước chọn platform
    if "platform" in context.user_data:
        platform = context.user_data["platform"]
        platform_names = {"facebook": "📘 Facebook", "tiktok": "🎥 TikTok", "instagram": "📸 Instagram"}

        await message_func(
            text=(
                f"➕ <b>Thêm UID {platform_names.get(platform, platform)}</b>\n"
                f"{'─' * 28}\n\n"
                f"Nhập UID hoặc username cần theo dõi:\n\n"
                f"<i>Ví dụ:\n"
                f"• Facebook UID: <code>100044</code>\n"
                f"• Facebook Username: <code>john.doe</code></i>"
            ),
            parse_mode="HTML",
            reply_markup=get_cancel_keyboard(),
        )
        return ENTERING_UID

    # Chưa biết platform → hỏi
    keyboard = InlineKeyboardMarkup([
        [
            InlineKeyboardButton("📘 Facebook", callback_data="choose_platform:facebook"),
            InlineKeyboardButton("🎥 TikTok", callback_data="choose_platform:tiktok"),
        ],
        [
            InlineKeyboardButton("📸 Instagram", callback_data="choose_platform:instagram"),
        ],
        [
            InlineKeyboardButton("❌ Hủy", callback_data="cancel_add"),
        ],
    ])

    await message_func(
        text=(
            "➕ <b>Thêm UID mới</b>\n"
            f"{'─' * 28}\n\n"
            "Chọn nền tảng mạng xã hội:"
        ),
        parse_mode="HTML",
        reply_markup=keyboard,
    )
    return CHOOSING_PLATFORM


async def choose_platform_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """
    Xử lý khi user chọn platform trong FSM.
    State: CHOOSING_PLATFORM → ENTERING_UID
    """
    query = update.callback_query
    await query.answer()

    platform = query.data.split(":")[1]  # "choose_platform:facebook" → "facebook"
    context.user_data["platform"] = platform

    platform_names = {"facebook": "📘 Facebook", "tiktok": "🎥 TikTok", "instagram": "📸 Instagram"}
    examples = {
        "facebook": "• UID số: <code>100044</code>\n• Username: <code>john.doe</code>",
        "tiktok": "• Username: <code>@username</code> hoặc <code>username</code>",
        "instagram": "• Username: <code>@username</code> hoặc <code>username</code>",
    }

    await query.edit_message_text(
        text=(
            f"➕ <b>Thêm UID {platform_names[platform]}</b>\n"
            f"{'─' * 28}\n\n"
            f"Nhập UID hoặc username:\n\n"
            f"<i>Ví dụ:\n{examples[platform]}</i>"
        ),
        parse_mode="HTML",
        reply_markup=get_cancel_keyboard(),
    )
    return ENTERING_UID


async def receive_uid(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """
    Nhận UID từ user.
    State: ENTERING_UID → ENTERING_TYPE (nếu Facebook) hoặc ENTERING_NOTE
    """
    uid_input = update.message.text.strip()
    platform = context.user_data.get("platform", "facebook")

    # Validate cơ bản
    if not uid_input:
        await update.message.reply_text("❌ UID không được để trống! Vui lòng nhập lại:")
        return ENTERING_UID

    if len(uid_input) > 255:
        await update.message.reply_text("❌ UID quá dài! Tối đa 255 ký tự:")
        return ENTERING_UID

    context.user_data["uid"] = uid_input

    # TikTok và Instagram chỉ có 1 type (account)
    # Facebook có nhiều type → cần hỏi thêm
    if platform == "facebook":
        keyboard = InlineKeyboardMarkup([
            [
                InlineKeyboardButton("👤 Profile", callback_data="choose_type:profile"),
                InlineKeyboardButton("👥 Group", callback_data="choose_type:group"),
            ],
            [
                InlineKeyboardButton("📝 Post", callback_data="choose_type:post"),
                InlineKeyboardButton("🎬 Video", callback_data="choose_type:video"),
            ],
            [InlineKeyboardButton("❌ Hủy", callback_data="cancel_add")],
        ])

        await update.message.reply_text(
            text=f"UID: <code>{uid_input}</code>\n\nChọn loại đối tượng:",
            parse_mode="HTML",
            reply_markup=keyboard,
        )
        return ENTERING_TYPE
    else:
        # TikTok/Instagram: mặc định type = account
        context.user_data["type"] = "account"
        return await ask_for_note(update, context)


async def choose_type_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """
    Nhận type từ user (Facebook).
    State: ENTERING_TYPE → ENTERING_NOTE
    """
    query = update.callback_query
    await query.answer()

    uid_type = query.data.split(":")[1]
    context.user_data["type"] = uid_type

    return await ask_for_note_edit(query, context)


async def ask_for_note(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """Hỏi user nhập ghi chú (dùng cho message reply)."""
    await update.message.reply_text(
        text=(
            "📝 <b>Ghi chú (tùy chọn)</b>\n\n"
            "Nhập ghi chú cho UID này hoặc gửi <code>/skip</code> để bỏ qua:"
        ),
        parse_mode="HTML",
        reply_markup=get_cancel_keyboard(),
    )
    return ENTERING_NOTE


async def ask_for_note_edit(query, context) -> int:
    """Hỏi user nhập ghi chú (dùng cho edit message)."""
    await query.edit_message_text(
        text=(
            "📝 <b>Ghi chú (tùy chọn)</b>\n\n"
            "Nhập ghi chú hoặc gửi <code>/skip</code> để bỏ qua:"
        ),
        parse_mode="HTML",
        reply_markup=get_cancel_keyboard(),
    )
    return ENTERING_NOTE


async def receive_note(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """
    Nhận ghi chú từ user → Hiển thị confirm.
    State: ENTERING_NOTE → CONFIRMING
    """
    note_text = update.message.text.strip()

    # /skip → bỏ qua note
    if note_text.lower() in ("/skip", "skip", "bỏ qua"):
        note_text = None

    context.user_data["note"] = note_text

    return await show_confirm(update.message.reply_text, context)


async def skip_note(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """Bỏ qua bước nhập ghi chú."""
    context.user_data["note"] = None
    return await show_confirm(update.message.reply_text, context)


async def show_confirm(reply_func, context: ContextTypes.DEFAULT_TYPE) -> int:
    """Hiển thị màn hình xác nhận trước khi lưu."""

    data = context.user_data
    platform_names = {"facebook": "📘 Facebook", "tiktok": "🎥 TikTok", "instagram": "📸 Instagram"}

    confirm_text = (
        f"✅ <b>Xác nhận thêm UID</b>\n"
        f"{'─' * 28}\n"
        f"🌐 Platform: {platform_names.get(data.get('platform'), data.get('platform'))}\n"
        f"🆔 UID: <code>{data.get('uid')}</code>\n"
        f"📌 Loại: {data.get('type', 'profile')}\n"
        f"📝 Ghi chú: {data.get('note') or 'Không có'}\n\n"
        f"Xác nhận thêm vào danh sách theo dõi?"
    )

    keyboard = InlineKeyboardMarkup([
        [
            InlineKeyboardButton("✅ Xác nhận", callback_data="confirm_add:yes"),
            InlineKeyboardButton("❌ Hủy", callback_data="cancel_add"),
        ]
    ])

    await reply_func(text=confirm_text, parse_mode="HTML", reply_markup=keyboard)
    return CONFIRMING


async def confirm_add_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """
    Xử lý xác nhận cuối → lưu vào DB.
    State: CONFIRMING → END
    """
    query = update.callback_query
    await query.answer()

    data = context.user_data

    async with AsyncSessionLocal() as db:
        success, message, uid_obj = await uid_service.add_uid(
            db=db,
            uid=data["uid"],
            platform=data["platform"],
            uid_type=data.get("type", "profile"),
            note=data.get("note"),
            added_by=update.effective_user.id,
        )
        await db.commit()

    icon = "✅" if success else "❌"
    await query.edit_message_text(
        text=(
            f"{icon} {message}\n\n"
            f"{'Bot sẽ tự động kiểm tra và thông báo khi có thay đổi!' if success else ''}"
        ),
        parse_mode="HTML",
        reply_markup=get_platform_menu_keyboard(data.get("platform", "facebook")),
    )

    # Xóa user_data sau khi xong
    context.user_data.clear()

    return END  # Kết thúc ConversationHandler


async def cancel_add(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """Hủy flow thêm UID."""
    query = update.callback_query
    if query:
        await query.answer()
        await query.edit_message_text(
            text="❌ Đã hủy thêm UID.",
            reply_markup=get_platform_menu_keyboard(
                context.user_data.get("platform", "facebook")
            ),
        )
    else:
        await update.message.reply_text("❌ Đã hủy thêm UID.")

    context.user_data.clear()
    return END


# ══════════════════════════════════════════════════════════════
# PHẦN 3: SEARCH HANDLER
# ══════════════════════════════════════════════════════════════

@log_command
@rate_limit
async def search_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """
    /search <keyword> - Tìm kiếm UID.

    context.args: List các arguments sau command
    /search john doe → context.args = ["john", "doe"]
    """
    if not context.args:
        await update.message.reply_text(
            "🔍 <b>Tìm kiếm UID</b>\n\n"
            "Cách dùng: <code>/search &lt;từ khóa&gt;</code>\n"
            "Ví dụ: <code>/search john.doe</code>",
            parse_mode="HTML",
        )
        return

    keyword = " ".join(context.args)  # Ghép các args thành 1 chuỗi

    async with AsyncSessionLocal() as db:
        uids, total = await uid_service.list_uids(
            db=db,
            search=keyword,
            page=1,
            page_size=10,
        )

    if not uids:
        await update.message.reply_text(
            f"🔍 Không tìm thấy UID nào với từ khóa: <b>{keyword}</b>",
            parse_mode="HTML",
        )
        return

    # Format kết quả tìm kiếm
    results_text = f"🔍 Kết quả cho '<b>{keyword}</b>' ({total} kết quả):\n{'─' * 25}\n\n"

    for uid_obj in uids:
        status_icon = "🟢" if uid_obj.status == "live" else "🔴" if uid_obj.status == "die" else "⚪"
        results_text += (
            f"{uid_obj.platform_emoji} {status_icon} <code>{uid_obj.uid}</code>\n"
            f"   └ {uid_obj.username or 'N/A'} | {uid_obj.platform}\n"
        )

    if total > 10:
        results_text += f"\n<i>... và {total - 10} kết quả khác</i>"

    await update.message.reply_text(results_text, parse_mode="HTML")


# ══════════════════════════════════════════════════════════════
# PHẦN 4: ĐĂNG KÝ HANDLERS
# ══════════════════════════════════════════════════════════════

def get_facebook_conversation_handler() -> ConversationHandler:
    """
    Tạo ConversationHandler cho flow thêm UID.

    ConversationHandler cần:
    1. entry_points: Điểm bắt đầu conversation
    2. states: Dict[state → List[Handler]]
    3. fallbacks: Handler khi không match
    4. per_user=True: Mỗi user có conversation riêng

    QUAN TRỌNG: ConversationHandler phải được add TRƯỚC
    các handler khác vì nó có priority cao hơn.
    """
    return ConversationHandler(
        entry_points=[
            CommandHandler("add", add_uid_start),
            CallbackQueryHandler(add_uid_start, pattern="^(facebook|tiktok|instagram):add$"),
        ],
        states={
            CHOOSING_PLATFORM: [
                CallbackQueryHandler(choose_platform_callback, pattern="^choose_platform:"),
                CallbackQueryHandler(cancel_add, pattern="^cancel_add$"),
            ],
            ENTERING_UID: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, receive_uid),
                CallbackQueryHandler(cancel_add, pattern="^cancel_add$"),
            ],
            ENTERING_TYPE: [
                CallbackQueryHandler(choose_type_callback, pattern="^choose_type:"),
                CallbackQueryHandler(cancel_add, pattern="^cancel_add$"),
            ],
            ENTERING_NOTE: [
                CommandHandler("skip", skip_note),
                MessageHandler(filters.TEXT & ~filters.COMMAND, receive_note),
                CallbackQueryHandler(cancel_add, pattern="^cancel_add$"),
            ],
            CONFIRMING: [
                CallbackQueryHandler(confirm_add_callback, pattern="^confirm_add:yes$"),
                CallbackQueryHandler(cancel_add, pattern="^cancel_add$"),
            ],
        },
        fallbacks=[
            CommandHandler("cancel", cancel_add),
            CallbackQueryHandler(cancel_add, pattern="^cancel_add$"),
        ],
        per_user=True,   # Mỗi user có conversation state riêng
        per_chat=True,   # Mỗi chat có conversation state riêng
    )


def get_facebook_handlers() -> list:
    """Trả về list tất cả handlers cho Facebook module."""
    return [
        # ConversationHandler phải đứng đầu
        get_facebook_conversation_handler(),

        # List và navigation
        CallbackQueryHandler(facebook_list_callback, pattern="^facebook:list:"),
        CallbackQueryHandler(facebook_list_callback, pattern="^facebook:filter:"),
        CallbackQueryHandler(facebook_detail_callback, pattern="^facebook:detail:"),

        # Actions
        CallbackQueryHandler(facebook_check_callback, pattern="^facebook:check:"),
        CallbackQueryHandler(facebook_delete_callback, pattern="^facebook:delete:"),
        CallbackQueryHandler(facebook_confirm_delete_callback, pattern="^facebook:confirm_delete:"),

        # Search
        CommandHandler("search", search_handler),
    ]
