# ============================================================
# schedulers/checker.py - Scheduler kiểm tra UID định kỳ
# ============================================================
#
# GIẢI THÍCH SCHEDULER:
#
# APScheduler = "Cron job" trong Python
# Giống cron của Linux nhưng viết bằng Python, quản lý trong code.
#
# CÁCH HOẠT ĐỘNG:
# ┌─────────────────────────────────────────────┐
# │  APScheduler                                 │
# │  ┌──────────┐  every 5 min  ┌────────────┐  │
# │  │  Timer   │ ─────────────→│ check_all  │  │
# │  └──────────┘               └─────┬──────┘  │
# │                                   │          │
# │                              Lấy tất cả UID  │
# │                              từ database     │
# │                                   │          │
# │                              Check từng UID  │
# │                              (async, song song)│
# │                                   │          │
# │                              Phát hiện change│
# │                                   │          │
# │                              Gửi Telegram    │
# └─────────────────────────────────────────────┘
#
# KHÁC BIỆT APSCHEDULER vs CELERY:
#
# APScheduler (đang dùng):
# ✅ Không cần Redis/RabbitMQ
# ✅ Đơn giản, chạy cùng process với app
# ❌ Không scale ra nhiều server
# ❌ Mất jobs khi restart (nếu không persist)
# → Phù hợp: app nhỏ-trung bình
#
# Celery:
# ✅ Scale tốt, nhiều worker
# ✅ Retry tự động, monitoring tốt
# ❌ Cần Redis/RabbitMQ broker
# ❌ Phức tạp hơn
# → Phù hợp: app lớn, nhiều task
# ============================================================

import asyncio
from typing import Optional, List
from datetime import datetime

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.interval import IntervalTrigger
from apscheduler.events import EVENT_JOB_ERROR, EVENT_JOB_EXECUTED
from loguru import logger

from database.connection import AsyncSessionLocal
from database.models import UID, PlatformEnum, StatusEnum
from services.uid_service import uid_service
from services.facebook_service import facebook_service
from services.social_services import tiktok_service, instagram_service
from services.notifier import notifier
from config.settings import settings

from sqlalchemy import select


class CheckerScheduler:
    """
    Scheduler quản lý việc kiểm tra UID định kỳ.
    
    THIẾT KẾ:
    - Mỗi lần chạy: lấy tất cả UID từ DB
    - Chia theo platform → gửi đến checker tương ứng
    - Kiểm tra async (song song) để nhanh hơn
    - Nếu có thay đổi → gọi notifier gửi Telegram alert
    
    RATE LIMITING:
    Để không bị Facebook/TikTok block:
    - Dùng asyncio.Semaphore giới hạn concurrent requests
    - Thêm delay nhỏ giữa các request
    - Retry khi gặp lỗi tạm thời
    """
    
    def __init__(self):
        """Khởi tạo APScheduler với AsyncIOScheduler."""
        
        # AsyncIOScheduler: phiên bản async của APScheduler
        # Chạy trong cùng event loop với bot và web server
        self.scheduler = AsyncIOScheduler(
            # Timezone để log đúng giờ địa phương
            timezone="Asia/Ho_Chi_Minh"
        )
        
        # Semaphore: giới hạn số request đồng thời
        # Tránh bị rate limit khi có nhiều UID
        # Semaphore(5) = tối đa 5 request cùng lúc
        self._semaphore = asyncio.Semaphore(5)
        
        self._is_running = False
    
    def start(self) -> None:
        """
        Khởi động scheduler và đăng ký các jobs.
        
        Gọi hàm này khi khởi động app.
        Jobs sẽ tự động chạy theo lịch đã đặt.
        """
        
        # ─── Job 1: Check tất cả UID ─────────────────────────
        # IntervalTrigger: chạy định kỳ theo interval
        # seconds=settings.check_interval_seconds → đọc từ config
        self.scheduler.add_job(
            func=self.check_all_uids,          # Hàm cần chạy
            trigger=IntervalTrigger(
                seconds=settings.check_interval_seconds
            ),
            id="check_all_uids",              # ID để identify job
            name="Kiểm tra tất cả UID",
            max_instances=1,                   # Tối đa 1 instance chạy cùng lúc
            # Tránh 2 lần check overlap nhau nếu lần trước chưa xong
            replace_existing=True,
        )
        
        # ─── Job 2: Cleanup logs cũ (mỗi ngày 1 lần) ────────
        self.scheduler.add_job(
            func=self.cleanup_old_logs,
            trigger=IntervalTrigger(hours=24),
            id="cleanup_logs",
            name="Xóa logs cũ",
        )
        
        # Lắng nghe events để log kết quả job
        self.scheduler.add_listener(
            self._job_listener,
            EVENT_JOB_EXECUTED | EVENT_JOB_ERROR
        )
        
        # Bắt đầu scheduler
        self.scheduler.start()
        self._is_running = True
        
        logger.info(
            f"⏰ Scheduler đã khởi động | "
            f"Kiểm tra mỗi {settings.check_interval_seconds}s"
        )
    
    def stop(self) -> None:
        """
        Dừng scheduler gracefully.
        
        wait=True: chờ job hiện tại chạy xong trước khi dừng
        Tránh interrupt giữa chừng khi update DB.
        """
        if self._is_running:
            self.scheduler.shutdown(wait=True)
            self._is_running = False
            logger.info("⏹️ Scheduler đã dừng")
    
    async def check_all_uids(self) -> None:
        """
        JOB CHÍNH: Kiểm tra tất cả UID trong database.
        
        FLOW:
        1. Lấy danh sách tất cả UID từ DB
        2. Nhóm theo platform
        3. Kiểm tra song song (async)
        4. Cập nhật DB nếu có thay đổi
        5. Gửi notification nếu có thay đổi
        
        asyncio.gather(): Chạy nhiều coroutine song song
        - Nhanh hơn nhiều so với chạy tuần tự
        - Ví dụ: 100 UID × 2s = 200s tuần tự → ~10s song song
        """
        
        logger.info("🔍 Bắt đầu kiểm tra tất cả UID...")
        start_time = datetime.now()
        
        try:
            async with AsyncSessionLocal() as db:
                # Lấy tất cả UID từ database
                result = await db.execute(select(UID))
                uids = result.scalars().all()
                
                if not uids:
                    logger.info("📭 Không có UID nào để kiểm tra")
                    return
                
                logger.info(f"📋 Tổng số UID cần kiểm tra: {len(uids)}")
                
                # Tạo danh sách task để chạy song song
                tasks = []
                for uid_obj in uids:
                    # Tạo coroutine cho mỗi UID
                    # Không await ngay - chỉ tạo task
                    task = self._check_single_uid(uid_obj)
                    tasks.append(task)
                
                # Chạy tất cả task song song
                # return_exceptions=True: không dừng nếu 1 task lỗi
                results = await asyncio.gather(*tasks, return_exceptions=True)
                
                changed_count = 0
                for uid_obj, check_result in zip(uids, results):
                    if isinstance(check_result, Exception) or check_result is None:
                        continue
                    
                    old_status = uid_obj.status
                    old_username = uid_obj.username
                    old_verified = uid_obj.is_verified
                    
                    success, has_changed, updated_uid = await uid_service.apply_check_result(
                        db=db,
                        uid_id=uid_obj.id,
                        result=check_result,
                    )
                    
                    if has_changed and updated_uid:
                        changed_count += 1
                        await self._send_notifications(
                            uid_obj=updated_uid,
                            old_status=old_status,
                            new_status=check_result.status,
                            old_username=old_username,
                            new_username=check_result.username,
                            old_verified=old_verified,
                            new_verified=check_result.is_verified,
                        )
                
                # Commit tất cả thay đổi vào DB một lần
                await db.commit()
                
                # Log kết quả
                elapsed = (datetime.now() - start_time).total_seconds()
                error_count = sum(1 for r in results if isinstance(r, Exception))
                
                logger.info(
                    f"✅ Hoàn thành kiểm tra: "
                    f"{len(uids)} UID | "
                    f"{changed_count} thay đổi | "
                    f"{error_count} lỗi | "
                    f"{elapsed:.1f}s"
                )
        
        except Exception as e:
            logger.error(f"❌ Lỗi trong check_all_uids: {e}")
    
    async def _check_single_uid(
        self,
        uid_obj: UID,
    ):
        """
        Kiểm tra 1 UID cụ thể.
        
        Returns:
            True nếu có thay đổi, False nếu không
        
        GIẢI THÍCH SEMAPHORE:
        async with self._semaphore:
        - Tối đa 5 request cùng lúc (do Semaphore(5))
        - Request thứ 6 phải chờ cho đến khi 1 trong 5 cái kia xong
        - Tránh quá nhiều request → bị block
        """
        
        # Semaphore giới hạn concurrent requests
        async with self._semaphore:
            try:
                # Dispatch đến service phù hợp theo platform
                check_result = await self._dispatch_check(uid_obj)
                
                if check_result is None:
                    return None
                
                # So sánh với trạng thái hiện tại
                return check_result
                
                # Cập nhật trong database
                
                # Nếu có thay đổi → gửi notification
            
            except Exception as e:
                logger.error(
                    f"❌ Lỗi kiểm tra UID {uid_obj.uid} ({uid_obj.platform}): {e}"
                )
                return None
    
    async def _dispatch_check(self, uid_obj: UID):
        """
        Dispatch check đến service phù hợp theo platform.
        
        PATTERN: Strategy - chọn algorithm dựa trên điều kiện runtime
        """
        
        platform = uid_obj.platform
        uid = uid_obj.uid
        uid_type = uid_obj.type
        
        if platform == PlatformEnum.FACEBOOK:
            return await facebook_service.check_by_type(uid, uid_type)
        
        elif platform == PlatformEnum.TIKTOK:
            return await tiktok_service.check_username(uid)
        
        elif platform == PlatformEnum.INSTAGRAM:
            return await instagram_service.check_username(uid)
        
        else:
            logger.warning(f"⚠️ Platform không được hỗ trợ: {platform}")
            return None
    
    async def _send_notifications(
        self,
        uid_obj: UID,
        old_status: str,
        new_status: str,
        old_username: Optional[str],
        new_username: Optional[str],
        old_verified: bool,
        new_verified: bool,
    ) -> None:
        """
        Gửi các thông báo cần thiết sau khi phát hiện thay đổi.
        
        Có thể có nhiều thay đổi cùng lúc:
        - Status change VÀ username change
        → Gửi riêng từng loại thông báo
        """
        
        # Thông báo thay đổi status (LIVE↔DIE)
        if old_status != new_status:
            await notifier.notify_status_change(
                uid_obj=uid_obj,
                old_status=old_status,
                new_status=new_status,
            )
        
        # Thông báo thay đổi username
        if new_username and old_username != new_username:
            await notifier.notify_username_change(
                uid_obj=uid_obj,
                old_username=old_username,
                new_username=new_username,
            )
        
        # Thông báo thay đổi verified
        if old_verified != new_verified:
            await notifier.notify_verified_change(
                uid_obj=uid_obj,
                old_verified=old_verified,
                new_verified=new_verified,
            )
    
    async def cleanup_old_logs(self) -> None:
        """
        Xóa logs cũ hơn 30 ngày để tiết kiệm disk space.
        Chạy mỗi 24 giờ.
        """
        from datetime import timedelta
        from database.models import StatusLog, NotificationLog
        from sqlalchemy import delete
        
        cutoff_date = datetime.utcnow() - timedelta(days=30)
        
        async with AsyncSessionLocal() as db:
            # Xóa status logs cũ
            await db.execute(
                delete(StatusLog).where(StatusLog.checked_at < cutoff_date)
            )
            # Xóa notification logs cũ
            await db.execute(
                delete(NotificationLog).where(NotificationLog.sent_at < cutoff_date)
            )
            await db.commit()
        
        logger.info(f"🗑️ Đã xóa logs trước {cutoff_date.strftime('%d/%m/%Y')}")
    
    def _job_listener(self, event) -> None:
        """
        Callback được APScheduler gọi sau mỗi job.
        Dùng để monitor health của scheduler.
        
        event.exception: Có exception không? (None = thành công)
        """
        if event.exception:
            logger.error(f"❌ Job {event.job_id} thất bại: {event.exception}")
        else:
            logger.debug(f"✅ Job {event.job_id} chạy thành công")


# Singleton scheduler instance
checker_scheduler = CheckerScheduler()
