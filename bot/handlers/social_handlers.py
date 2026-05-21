# ============================================================
# bot/handlers/tiktok.py - Handlers cho TikTok commands
# bot/handlers/instagram.py - Handlers cho Instagram commands
# ============================================================
#
# GIẢI THÍCH TẠI SAO TÁCH FILE:
# TikTok và Instagram có logic tương tự Facebook nhưng:
# - Chỉ check username (không có profile/group/post/video)
# - Không cần ConversationHandler phức tạp (chỉ 1 bước nhập username)
# - Có thể dùng chung 1 file vì cấu trúc giống nhau
#
# PATTERN DRY (Don't Repeat Yourself):
# Thay vì viết 2 handler class riêng giống hệt nhau,
# dùng 1 hàm factory generate_platform_handlers(platform)
# → Truyền vào "tiktok" hoặc "instagram" → trả về handlers phù hợp
# ============================================================

import math
from telegram import Update, InlineKeyboardMarkup, InlineKeyboardButton
from telegram.ext import (
    ContextTypes, CommandHandler, MessageHandler,
    CallbackQueryHandler, ConversationHandler, filters,
)
from loguru import logger

from bot.keyboards.main_menu import (
    get_uid_list_keyboard, get_uid_detail_keyboard,
    get_confirm_delete_keyboard, get_cancel_keyboard,
    get_platform_menu_keyboard,
)
from bot.middlewares.auth import log_command, rate_limit
from database.connection import AsyncSessionLocal
from services.uid_service import uid_service
from services.social_services import tiktok_service, instagram_service


# ─── State cho ConversationHandler đơn giản ───────────────────
# TikTok/Instagram chỉ cần 1 bước: nhập username → confirm
ENTERING_USERNAME, ENTERING_NOTE, CONFIRMING = range(3)
from telegram.ext import ConversationHandler
END = ConversationHandler.END


# ══════════════════════════════════════════════════════════════
# GENERIC HANDLERS (dùng chung cho TikTok và Instagram)
# ══════════════════════════════════════════════════════════════

async def platform_list_callback(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
    platform: str,
) -> None:
    """
    Danh sách UID theo platform với pagination.
    Dùng chung cho cả TikTok và Instagram.

    Args:
        platform: "tiktok" hoặc "instagram"
    """
    query = update.callback_query
    await query.answer()

    parts = query.data.split(":")
    # "tiktok:list:2" → page=2
    # "tiktok:filter:live:1" → status=live, page=1
    action = parts[1]
    status_filter = None
    page = 1

    if action == "list":
        page = int(parts[2]) if len(parts) > 2 else 1
    elif action == "filter":
        status_filter = parts[2]
        page = int(parts[3]) if len(parts) > 3 else 1

    PAGE_SIZE = 8

    async with AsyncSessionLocal() as db:
        uids, total = await uid_service.list_uids(
            db=db,
            platform=platform,
            status=status_filter,
            page=page,
            page_size=PAGE_SIZE,
        )

    if not uids:
        icons = {"tiktok": "🎥", "instagram": "📸"}
        await query.edit_message_text(
            text=(
                f"📭 <b>Chưa có {platform.capitalize()} username nào</b>\n\n"
                f"Nhấn ➕ Thêm UID để bắt đầu theo dõi."
            ),
            parse_mode="HTML",
            reply_markup=get_platform_menu_keyboard(platform),
        )
        return

    total_pages = math.ceil(total / PAGE_SIZE) if total > 0 else 1
    filter_text = f" | 🟢 LIVE" if status_filter == "live" else f" | 🔴 DIE" if status_filter == "die" else ""
    icons = {"tiktok": "🎥", "instagram": "📸"}

    header = (
        f"{icons.get(platform, '🔗')} <b>{platform.capitalize()} UIDs</b>{filter_text}\n"
        f"{'─' * 25}\n"
        f"Tổng: <b>{total}</b> | Trang {page}/{total_pages}\n\n"
        f"Nhấn vào username để xem chi tiết:"
    )

    await query.edit_message_text(
        text=header,
        parse_mode="HTML",
        reply_markup=get_uid_list_keyboard(
            uids=uids,
            platform=platform,
            current_page=page,
            total_pages=total_pages,
            status_filter=status_filter,
        ),
    )


async def platform_detail_callback(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
    platform: str,
) -> None:
    """Chi tiết 1 UID của TikTok/Instagram."""
    query = update.callback_query
    await query.answer()

    uid_id = int(query.data.split(":")[2])

    async with AsyncSessionLocal() as db:
        uid_obj = await uid_service.get_uid(db, uid_id)

    if not uid_obj:
        await query.answer("❌ Không tìm thấy!", show_alert=True)
        return

    status_icon = "🟢 LIVE" if uid_obj.status == "live" else "🔴 DIE" if uid_obj.status == "die" else "⚪ UNKNOWN"
    verified = "✅ Verified" if uid_obj.is_verified else "❌ Not verified"
    last_checked = (
        uid_obj.last_checked_at.strftime("%d/%m/%Y %H:%M:%S")
        if uid_obj.last_checked_at else "Chưa kiểm tra"
    )
    icons = {"tiktok": "🎥", "instagram": "📸"}

    detail = (
        f"{icons.get(platform, '🔗')} <b>Chi tiết {platform.capitalize()}</b>\n"
        f"{'─' * 28}\n"
        f"🆔 Username: <code>{uid_obj.uid}</code>\n"
        f"👤 Display name: {uid_obj.display_name or 'N/A'}\n"
        f"📊 Trạng thái: <b>{status_icon}</b>\n"
        f"🏅 Verified: {verified}\n"
        f"📁 Category: {uid_obj.category or 'Chưa phân loại'}\n"
        f"📝 Ghi chú: {uid_obj.note or 'Không có'}\n"
        f"🕐 Check cuối: {last_checked}\n"
        f"📅 Thêm vào: {uid_obj.created_at.strftime('%d/%m/%Y %H:%M')}\n"
    )

    await query.edit_message_text(
        text=detail,
        parse_mode="HTML",
        reply_markup=get_uid_detail_keyboard(uid_id, platform),
    )


async def platform_check_callback(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
    platform: str,
) -> None:
    """Force check 1 username ngay lập tức."""
    query = update.callback_query
    await query.answer("🔍 Đang kiểm tra...")

    uid_id = int(query.data.split(":")[2])

    async with AsyncSessionLocal() as db:
        uid_obj = await uid_service.get_uid(db, uid_id)
        if not uid_obj:
            await query.answer("❌ Không tìm thấy!", show_alert=True)
            return

        await query.edit_message_text(
            text=f"🔍 Đang kiểm tra <code>{uid_obj.uid}</code>...",
            parse_mode="HTML",
        )

        # Dispatch check đến đúng service
        if platform == "tiktok":
            result = await tiktok_service.check_username(uid_obj.uid)
        else:
            result = await instagram_service.check_username(uid_obj.uid)

        success, has_changed, updated = await uid_service.apply_check_result(
            db=db,
            uid_id=uid_id,
            result=result,
        )
        await db.commit()
        if updated:
            await db.refresh(updated)

    status_icon = "🟢" if updated.status == "live" else "🔴" if updated.status == "die" else "⚠️" if updated.status == "error" else "⚪"
    change_note = "\n\n⚠️ <b>Phát hiện thay đổi, đã gửi thông báo!</b>" if has_changed else ""

    await query.edit_message_text(
        text=(
            f"✅ <b>Kết quả kiểm tra</b>\n"
            f"{'─' * 25}\n"
            f"Username: <code>{uid_obj.uid}</code>\n"
            f"Trạng thái: {status_icon} <b>{updated.status.upper()}</b>\n"
            f"Display name: {updated.display_name or 'N/A'}\n"
            f"Verified: {'✅' if updated.is_verified else '❌'}\n"
            f"{'⚠️ Error: ' + result.error if result.error else ''}"
            f"{change_note}"
        ),
        parse_mode="HTML",
        reply_markup=get_uid_detail_keyboard(uid_id, platform),
    )


async def platform_delete_callback(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
    platform: str,
) -> None:
    """Confirm dialog trước khi xóa username."""
    query = update.callback_query
    await query.answer()

    uid_id = int(query.data.split(":")[2])

    async with AsyncSessionLocal() as db:
        uid_obj = await uid_service.get_uid(db, uid_id)

    if not uid_obj:
        await query.answer("❌ Không tìm thấy!", show_alert=True)
        return

    await query.edit_message_text(
        text=(
            f"⚠️ <b>Xác nhận xóa?</b>\n"
            f"{'─' * 25}\n"
            f"Username: <code>{uid_obj.uid}</code>\n"
            f"Platform: {platform.capitalize()}\n\n"
            f"🗑️ Hành động này <b>không thể hoàn tác</b>!"
        ),
        parse_mode="HTML",
        reply_markup=get_confirm_delete_keyboard(uid_id, platform),
    )


async def platform_confirm_delete_callback(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
    platform: str,
) -> None:
    """Thực hiện xóa sau khi user confirm."""
    query = update.callback_query
    await query.answer()

    uid_id = int(query.data.split(":")[2])

    async with AsyncSessionLocal() as db:
        success, message = await uid_service.delete_uid(
            db=db, uid_id=uid_id,
            deleted_by=update.effective_user.id,
        )
        await db.commit()

    await query.edit_message_text(
        text=f"{'✅' if success else '❌'} {message}",
        parse_mode="HTML",
        reply_markup=get_platform_menu_keyboard(platform),
    )


# ══════════════════════════════════════════════════════════════
# ADD USERNAME - ConversationHandler (chỉ 2 bước: username → confirm)
# ══════════════════════════════════════════════════════════════

async def add_username_start(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
    platform: str,
) -> int:
    """
    Bắt đầu flow thêm username cho TikTok/Instagram.
    Đơn giản hơn Facebook: chỉ hỏi username → ghi chú → confirm.
    """
    context.user_data.clear()
    context.user_data["platform"] = platform

    query = update.callback_query
    if query:
        await query.answer()
        reply_func = query.edit_message_text
    else:
        reply_func = update.message.reply_text

    icons = {"tiktok": "🎥 TikTok", "instagram": "📸 Instagram"}
    examples = {
        "tiktok": "<code>@username</code> hoặc <code>username</code>",
        "instagram": "<code>@username</code> hoặc <code>username</code>",
    }

    await reply_func(
        text=(
            f"➕ <b>Thêm {icons[platform]} Username</b>\n"
            f"{'─' * 28}\n\n"
            f"Nhập username cần theo dõi:\n\n"
            f"<i>Ví dụ: {examples[platform]}</i>"
        ),
        parse_mode="HTML",
        reply_markup=get_cancel_keyboard(),
    )
    return ENTERING_USERNAME


async def receive_username(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
) -> int:
    """Nhận username và hỏi ghi chú."""
    username = update.message.text.strip().lstrip("@")

    if not username or len(username) > 255:
        await update.message.reply_text(
            "❌ Username không hợp lệ! Vui lòng nhập lại:"
        )
        return ENTERING_USERNAME

    context.user_data["uid"] = username

    await update.message.reply_text(
        text=(
            f"✅ Username: <code>@{username}</code>\n\n"
            f"📝 Nhập ghi chú (hoặc /skip để bỏ qua):"
        ),
        parse_mode="HTML",
        reply_markup=get_cancel_keyboard(),
    )
    return ENTERING_NOTE


async def receive_note_simple(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
) -> int:
    """Nhận ghi chú và hiển thị confirm."""
    note = update.message.text.strip()
    if note.lower() in ("/skip", "skip"):
        note = None
    context.user_data["note"] = note
    return await _show_confirm_simple(update.message.reply_text, context)


async def skip_note_simple(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
) -> int:
    """Bỏ qua ghi chú."""
    context.user_data["note"] = None
    return await _show_confirm_simple(update.message.reply_text, context)


async def _show_confirm_simple(reply_func, context) -> int:
    """Hiển thị confirm trước khi lưu."""
    data = context.user_data
    platform = data["platform"]
    icons = {"tiktok": "🎥 TikTok", "instagram": "📸 Instagram"}

    await reply_func(
        text=(
            f"✅ <b>Xác nhận thêm username</b>\n"
            f"{'─' * 28}\n"
            f"🌐 Platform: {icons[platform]}\n"
            f"👤 Username: <code>@{data['uid']}</code>\n"
            f"📝 Ghi chú: {data.get('note') or 'Không có'}\n\n"
            f"Xác nhận thêm vào danh sách theo dõi?"
        ),
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup([[
            InlineKeyboardButton("✅ Xác nhận", callback_data="confirm_add_simple:yes"),
            InlineKeyboardButton("❌ Hủy", callback_data="cancel_add"),
        ]]),
    )
    return CONFIRMING


async def confirm_add_simple(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
) -> int:
    """Lưu vào DB sau khi confirm."""
    query = update.callback_query
    await query.answer()

    data = context.user_data
    platform = data["platform"]

    async with AsyncSessionLocal() as db:
        success, message, uid_obj = await uid_service.add_uid(
            db=db,
            uid=data["uid"],
            platform=platform,
            uid_type="account",
            note=data.get("note"),
            added_by=update.effective_user.id,
        )
        await db.commit()

    await query.edit_message_text(
        text=(
            f"{'✅' if success else '❌'} {message}\n\n"
            f"{'🔔 Bot sẽ tự động thông báo khi có thay đổi!' if success else ''}"
        ),
        parse_mode="HTML",
        reply_markup=get_platform_menu_keyboard(platform),
    )
    context.user_data.clear()
    return END


async def cancel_add_simple(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
) -> int:
    """Hủy flow thêm username."""
    query = update.callback_query
    platform = context.user_data.get("platform", "tiktok")

    if query:
        await query.answer()
        await query.edit_message_text(
            text="❌ Đã hủy.",
            reply_markup=get_platform_menu_keyboard(platform),
        )
    else:
        await update.message.reply_text("❌ Đã hủy.")

    context.user_data.clear()
    return END


# ══════════════════════════════════════════════════════════════
# FACTORY: Tạo handlers cho từng platform
# ══════════════════════════════════════════════════════════════

def make_conversation_handler(platform: str) -> ConversationHandler:
    """
    Factory tạo ConversationHandler cho platform cụ thể.

    PATTERN FACTORY:
    Thay vì copy-paste code cho TikTok và Instagram,
    dùng hàm factory nhận platform → trả về handler phù hợp.
    Giảm code lặp, dễ maintain.
    """

    async def _start(u, c): return await add_username_start(u, c, platform)
    async def _cancel(u, c): return await cancel_add_simple(u, c)

    return ConversationHandler(
        entry_points=[
            CallbackQueryHandler(_start, pattern=f"^{platform}:add$"),
        ],
        states={
            ENTERING_USERNAME: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, receive_username),
                CallbackQueryHandler(_cancel, pattern="^cancel_add$"),
            ],
            ENTERING_NOTE: [
                CommandHandler("skip", skip_note_simple),
                MessageHandler(filters.TEXT & ~filters.COMMAND, receive_note_simple),
                CallbackQueryHandler(_cancel, pattern="^cancel_add$"),
            ],
            CONFIRMING: [
                CallbackQueryHandler(confirm_add_simple, pattern="^confirm_add_simple:yes$"),
                CallbackQueryHandler(_cancel, pattern="^cancel_add$"),
            ],
        },
        fallbacks=[
            CommandHandler("cancel", _cancel),
            CallbackQueryHandler(_cancel, pattern="^cancel_add$"),
        ],
        per_user=True,
        per_chat=True,
    )


def make_platform_callbacks(platform: str) -> list:
    """
    Tạo danh sách CallbackQueryHandler cho platform.
    Mỗi lambda bind đúng platform vào generic handler.
    """

    async def _list(u, c):   return await platform_list_callback(u, c, platform)
    async def _filter(u, c): return await platform_list_callback(u, c, platform)
    async def _detail(u, c): return await platform_detail_callback(u, c, platform)
    async def _check(u, c):  return await platform_check_callback(u, c, platform)
    async def _delete(u, c): return await platform_delete_callback(u, c, platform)
    async def _confirm_del(u, c): return await platform_confirm_delete_callback(u, c, platform)

    return [
        make_conversation_handler(platform),
        CallbackQueryHandler(_list,       pattern=f"^{platform}:list:"),
        CallbackQueryHandler(_filter,     pattern=f"^{platform}:filter:"),
        CallbackQueryHandler(_detail,     pattern=f"^{platform}:detail:"),
        CallbackQueryHandler(_check,      pattern=f"^{platform}:check:"),
        CallbackQueryHandler(_delete,     pattern=f"^{platform}:delete:"),
        CallbackQueryHandler(_confirm_del,pattern=f"^{platform}:confirm_delete:"),
    ]


# ── Public API ────────────────────────────────────────────────
def get_tiktok_handlers() -> list:
    """Handlers cho TikTok module."""
    return make_platform_callbacks("tiktok")


def get_instagram_handlers() -> list:
    """Handlers cho Instagram module."""
    return make_platform_callbacks("instagram")
