# ============================================================
# bot/handlers/admin.py - Admin command handlers
# ============================================================

import io
import csv
from datetime import datetime

from telegram import Update
from telegram.ext import ContextTypes, CommandHandler, CallbackQueryHandler, MessageHandler, filters

from bot.keyboards.main_menu import get_admin_menu_keyboard, get_main_menu_keyboard
from bot.middlewares.auth import require_admin, log_command, rate_limit
from database.connection import AsyncSessionLocal
from services.uid_service import uid_service
from schedulers.checker import checker_scheduler
from loguru import logger


async def show_stats_text(query_or_update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """
    Hiển thị thống kê tổng quan.
    Dùng được cho cả callback query lẫn command.
    """
    async with AsyncSessionLocal() as db:
        stats = await uid_service.get_statistics(db)

    total = stats["total"]
    live = stats["live"]
    die = stats["die"]
    unknown = stats["unknown"]
    by_platform = stats["by_platform"]

    # Tính tỷ lệ phần trăm
    live_pct = f"{live/total*100:.1f}%" if total > 0 else "0%"
    die_pct = f"{die/total*100:.1f}%" if total > 0 else "0%"

    # Tạo progress bar đơn giản bằng emoji
    def progress_bar(value, total, length=10) -> str:
        if total == 0:
            return "░" * length
        filled = int((value / total) * length)
        return "█" * filled + "░" * (length - filled)

    stats_text = (
        f"📊 <b>Thống kê tổng quan</b>\n"
        f"{'─' * 28}\n\n"
        f"📦 <b>Tổng UID theo dõi:</b> {total}\n\n"
        f"🟢 LIVE:    <b>{live}</b> ({live_pct})\n"
        f"   {progress_bar(live, total)}\n\n"
        f"🔴 DIE:     <b>{die}</b> ({die_pct})\n"
        f"   {progress_bar(die, total)}\n\n"
        f"⚪ UNKNOWN: <b>{unknown}</b>\n\n"
        f"{'─' * 28}\n"
        f"<b>Theo nền tảng:</b>\n"
        f"📘 Facebook:  <b>{by_platform['facebook']}</b>\n"
        f"🎥 TikTok:    <b>{by_platform['tiktok']}</b>\n"
        f"📸 Instagram: <b>{by_platform['instagram']}</b>\n\n"
        f"🕐 Cập nhật: {datetime.now().strftime('%d/%m/%Y %H:%M:%S')}"
    )

    # Gửi tùy theo loại caller
    if hasattr(query_or_update, 'edit_message_text'):
        # CallbackQuery
        await query_or_update.edit_message_text(
            text=stats_text,
            parse_mode="HTML",
            reply_markup=get_admin_menu_keyboard(),
        )
    else:
        # Message
        await query_or_update.reply_text(
            text=stats_text,
            parse_mode="HTML",
            reply_markup=get_admin_menu_keyboard(),
        )


@log_command
@require_admin
async def stats_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """/stats command - Xem thống kê (chỉ admin)."""
    await show_stats_text(update.message, context)


@log_command
@require_admin
async def admin_menu_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """/admin command - Mở menu admin."""
    await update.message.reply_text(
        text=(
            "⚙️ <b>Menu Admin</b>\n"
            f"{'─' * 25}\n"
            "Chọn thao tác:"
        ),
        parse_mode="HTML",
        reply_markup=get_admin_menu_keyboard(),
    )


@log_command
@require_admin
async def export_csv_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """
    /export - Xuất toàn bộ danh sách UID ra file CSV.

    GIẢI THÍCH io.StringIO:
    - Tạo "file ảo" trong memory (không lưu ra disk)
    - csv.writer ghi vào StringIO
    - Encode sang bytes để gửi qua Telegram
    - Lợi ích: Không cần tạo file tạm trên server
    """
    await update.message.reply_text("📤 Đang xuất dữ liệu...")

    async with AsyncSessionLocal() as db:
        # Lấy tất cả UID (không phân trang)
        uids, total = await uid_service.list_uids(db=db, page=1, page_size=10000)

    if not uids:
        await update.message.reply_text("📭 Không có dữ liệu để xuất!")
        return

    # Tạo CSV trong memory
    output = io.StringIO()
    writer = csv.writer(output)

    # Header row
    writer.writerow([
        "ID", "UID", "Platform", "Type", "Status",
        "Username", "Display Name", "Verified",
        "Category", "Note", "Created At", "Last Checked"
    ])

    # Data rows
    for uid_obj in uids:
        writer.writerow([
            uid_obj.id,
            uid_obj.uid,
            uid_obj.platform,
            uid_obj.type,
            uid_obj.status,
            uid_obj.username or "",
            uid_obj.display_name or "",
            "Yes" if uid_obj.is_verified else "No",
            uid_obj.category or "",
            uid_obj.note or "",
            uid_obj.created_at.strftime("%Y-%m-%d %H:%M:%S"),
            uid_obj.last_checked_at.strftime("%Y-%m-%d %H:%M:%S") if uid_obj.last_checked_at else "",
        ])

    # Encode sang bytes (UTF-8 BOM để Excel đọc được tiếng Việt)
    csv_bytes = output.getvalue().encode("utf-8-sig")

    # Tạo BytesIO để gửi qua Telegram
    bio = io.BytesIO(csv_bytes)
    bio.name = f"uids_export_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"
    bio.seek(0)

    await update.message.reply_document(
        document=bio,
        filename=bio.name,
        caption=f"📤 Xuất thành công <b>{total}</b> UID\n📅 {datetime.now().strftime('%d/%m/%Y %H:%M')}",
        parse_mode="HTML",
    )

    logger.info(f"📤 Admin {update.effective_user.id} đã export {total} UIDs")


@require_admin
async def admin_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """
    Xử lý tất cả callback từ admin menu.
    callback_data pattern: "admin:{action}"
    """
    query = update.callback_query
    await query.answer()

    action = query.data.split(":")[1]

    if action == "stats":
        await show_stats_text(query, context)

    elif action == "export":
        # Không thể gửi file qua edit_message, cần gửi message mới
        await query.edit_message_text(
            text="📤 Dùng lệnh /export để xuất CSV",
            reply_markup=get_admin_menu_keyboard(),
        )

    elif action == "force_check":
        await query.edit_message_text(
            text="🔄 Đang kích hoạt kiểm tra tất cả UID...",
        )
        # Chạy check ngay lập tức (không đợi scheduler)
        import asyncio
        asyncio.create_task(checker_scheduler.check_all_uids())

        await query.edit_message_text(
            text="✅ Đã kích hoạt kiểm tra! Kết quả sẽ được gửi qua thông báo.",
            parse_mode="HTML",
            reply_markup=get_admin_menu_keyboard(),
        )

    elif action == "logs":
        # Hiển thị 10 log gần nhất
        from database.models import StatusLog
        from sqlalchemy import select
        from database.connection import AsyncSessionLocal

        async with AsyncSessionLocal() as db:
            result = await db.execute(
                select(StatusLog)
                .order_by(StatusLog.checked_at.desc())
                .limit(10)
            )
            logs = result.scalars().all()

        if not logs:
            logs_text = "📋 Chưa có lịch sử thay đổi nào."
        else:
            logs_text = "📋 <b>10 thay đổi gần nhất:</b>\n" + "─" * 25 + "\n\n"
            for log in logs:
                old_icon = "🟢" if log.old_status == "live" else "🔴"
                new_icon = "🟢" if log.new_status == "live" else "🔴"
                logs_text += (
                    f"ID:{log.uid_id} | {old_icon}→{new_icon}\n"
                    f"   {log.checked_at.strftime('%d/%m %H:%M')}\n"
                )

        await query.edit_message_text(
            text=logs_text,
            parse_mode="HTML",
            reply_markup=get_admin_menu_keyboard(),
        )

    else:
        await query.answer("⚠️ Tính năng đang phát triển...", show_alert=True)


def get_admin_handlers() -> list:
    """Trả về list tất cả admin handlers."""
    return [
        CommandHandler("admin", admin_menu_command),
        CommandHandler("stats", stats_command),
        CommandHandler("export", export_csv_command),
        CallbackQueryHandler(admin_callback, pattern="^admin:"),
    ]
