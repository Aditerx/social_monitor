# ============================================================
# services/notifier.py - Gửi thông báo Telegram
# ============================================================
#
# GIẢI THÍCH FLOW NOTIFICATION:
#
# Scheduler check UID → phát hiện thay đổi
#       ↓
# Gọi notifier.notify_status_change()
#       ↓
# Tạo message đẹp với emoji
#       ↓
# Gửi đến tất cả ADMIN_TELEGRAM_IDS
#       ↓
# Lưu vào NotificationLog (để track đã gửi)
#
# TẠI SAO GỬI CHO ADMIN THAY VÌ USER CỤ THỂ?
# - Monitor system thường alert cho team admin
# - Mỗi admin quan tâm đến toàn bộ danh sách
# - User thường tự vào bot để check khi cần
#
# GIẢI THÍCH parse_mode="HTML":
# Telegram hỗ trợ basic HTML trong message:
#   <b>bold</b>
#   <i>italic</i>
#   <code>monospace</code>
#   <a href="url">link</a>
# ============================================================

from datetime import datetime
from typing import Optional, List
from loguru import logger

from telegram import Bot
from telegram.error import TelegramError

from database.models import UID, NotificationLog, PlatformEnum
from config.settings import settings


class NotifierService:
    """
    Service gửi thông báo qua Telegram khi phát hiện thay đổi.
    
    Inject Bot instance từ bên ngoài để:
    1. Tránh tạo nhiều Bot instance (singleton)
    2. Dễ mock khi test
    """
    
    def __init__(self, bot: Optional[Bot] = None):
        """
        Args:
            bot: Telegram Bot instance
                 Nếu None, sẽ tạo mới khi cần (lazy initialization)
        """
        self._bot = bot
    
    @property
    def bot(self) -> Bot:
        """
        Lazy initialization: tạo Bot instance khi cần dùng lần đầu.
        
        Tại sao lazy?
        - Bot cần TELEGRAM_BOT_TOKEN từ settings
        - Tránh error khi settings chưa load
        - Đặc biệt hữu ích khi import module trong test
        """
        if self._bot is None:
            self._bot = Bot(token=settings.telegram_bot_token)
        return self._bot
    
    def set_bot(self, bot: Bot) -> None:
        """Inject Bot instance từ bên ngoài (dùng khi khởi động app)."""
        self._bot = bot
    
    async def notify_status_change(
        self,
        uid_obj: UID,
        old_status: str,
        new_status: str,
    ) -> bool:
        """
        Gửi thông báo khi UID thay đổi trạng thái (LIVE↔DIE).
        
        Args:
            uid_obj: UID object với đầy đủ thông tin
            old_status: Trạng thái cũ
            new_status: Trạng thái mới
        
        Returns:
            True nếu gửi thành công ít nhất 1 admin
        
        MESSAGE FORMAT:
        🔄 Thay đổi trạng thái
        ─────────────────────
        📘 Facebook | Profile
        UID: 100044
        Username: john.doe
        
        🔴 DIE → 🟢 LIVE
        
        ⏰ 15/01/2024 10:30:45
        """
        
        # Xác định icon thay đổi
        change_icon = "🟢" if new_status == "live" else "🔴"
        old_icon = "🔴" if old_status == "die" else "🟢" if old_status == "live" else "⚪"
        
        # Tạo nội dung message
        message = self._format_status_change_message(
            uid_obj, old_status, new_status, old_icon, change_icon
        )
        
        return await self._broadcast_to_admins(message, uid_obj)
    
    async def notify_username_change(
        self,
        uid_obj: UID,
        old_username: Optional[str],
        new_username: Optional[str],
    ) -> bool:
        """
        Gửi thông báo khi username bị đổi.
        
        Đây là thay đổi quan trọng:
        - Username cũ → không còn truy cập được
        - Có thể bị người khác "snatch" username cũ
        """
        
        message = (
            f"✏️ <b>Username thay đổi!</b>\n"
            f"{'─' * 25}\n"
            f"{uid_obj.platform_emoji} <b>{uid_obj.platform.capitalize()}</b> | {uid_obj.type}\n"
            f"UID: <code>{uid_obj.uid}</code>\n\n"
            f"📝 <b>Trước:</b> {old_username or 'N/A'}\n"
            f"📝 <b>Sau:</b> {new_username or 'N/A'}\n\n"
            f"⏰ {datetime.now().strftime('%d/%m/%Y %H:%M:%S')}"
        )
        
        return await self._broadcast_to_admins(message, uid_obj)
    
    async def notify_verified_change(
        self,
        uid_obj: UID,
        old_verified: bool,
        new_verified: bool,
    ) -> bool:
        """
        Gửi thông báo khi tick xanh thay đổi.
        
        Tick xanh mất: có thể bị Facebook/Instagram thu hồi
        Tick xanh được: tài khoản vừa được verify
        """
        
        change_text = "✅ Được cấp tick xanh!" if new_verified else "❌ Mất tick xanh!"
        
        message = (
            f"⭐ <b>Verified thay đổi!</b>\n"
            f"{'─' * 25}\n"
            f"{uid_obj.platform_emoji} <b>{uid_obj.platform.capitalize()}</b>\n"
            f"UID: <code>{uid_obj.uid}</code>\n"
            f"Username: {uid_obj.username or 'N/A'}\n\n"
            f"{change_text}\n\n"
            f"⏰ {datetime.now().strftime('%d/%m/%Y %H:%M:%S')}"
        )
        
        return await self._broadcast_to_admins(message, uid_obj)
    
    def _format_status_change_message(
        self,
        uid_obj: UID,
        old_status: str,
        new_status: str,
        old_icon: str,
        new_icon: str,
    ) -> str:
        """
        Tạo message thông báo thay đổi status.
        Tách ra private method để dễ test và maintain.
        """
        
        username_line = f"Username: <code>{uid_obj.username}</code>\n" if uid_obj.username else ""
        note_line = f"📌 Note: {uid_obj.note}\n" if uid_obj.note else ""
        
        return (
            f"🔄 <b>Thay đổi trạng thái!</b>\n"
            f"{'─' * 25}\n"
            f"{uid_obj.platform_emoji} <b>{uid_obj.platform.capitalize()}</b> | {uid_obj.type}\n"
            f"UID: <code>{uid_obj.uid}</code>\n"
            f"{username_line}"
            f"{note_line}\n"
            f"{old_icon} <b>{old_status.upper()}</b> → {new_icon} <b>{new_status.upper()}</b>\n\n"
            f"⏰ {datetime.now().strftime('%d/%m/%Y %H:%M:%S')}"
        )
    
    async def _broadcast_to_admins(
        self,
        message: str,
        uid_obj: Optional[UID] = None,
    ) -> bool:
        """
        Gửi message đến tất cả admin trong ADMIN_TELEGRAM_IDS.
        
        Args:
            message: Nội dung HTML message
            uid_obj: UID liên quan (để log)
        
        Returns:
            True nếu gửi thành công ít nhất 1 admin
        
        GIẢI THÍCH:
        Dùng vòng lặp thay vì asyncio.gather() vì:
        - Tránh flood Telegram API
        - Nếu 1 admin lỗi, tiếp tục gửi cho admin khác
        """
        
        admin_ids = settings.admin_ids_list
        
        if not admin_ids:
            logger.warning("⚠️ Không có admin ID nào được cấu hình để nhận thông báo")
            return False
        
        success_count = 0
        
        for admin_id in admin_ids:
            try:
                await self.bot.send_message(
                    chat_id=admin_id,
                    text=message,
                    parse_mode="HTML",  # Hỗ trợ HTML formatting
                    # disable_notification=False: Gửi notification tiếng chuông
                )
                success_count += 1
                logger.info(f"📨 Đã gửi thông báo đến admin {admin_id}")
                
            except TelegramError as e:
                logger.error(f"❌ Không thể gửi thông báo đến admin {admin_id}: {e}")
                # Tiếp tục gửi cho admin khác
                continue
        
        return success_count > 0
    
    async def send_to_user(
        self,
        chat_id: int,
        message: str,
        parse_mode: str = "HTML",
    ) -> bool:
        """
        Gửi message đến 1 user cụ thể (dùng trong bot handlers).
        
        Args:
            chat_id: Telegram chat ID của user
            message: Nội dung message
            parse_mode: "HTML" hoặc "Markdown"
        """
        try:
            await self.bot.send_message(
                chat_id=chat_id,
                text=message,
                parse_mode=parse_mode,
            )
            return True
        except TelegramError as e:
            logger.error(f"❌ Không thể gửi message đến {chat_id}: {e}")
            return False


# Singleton - sẽ được inject bot instance sau khi bot khởi động
notifier = NotifierService()
