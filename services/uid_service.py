# ============================================================
# services/uid_service.py - Business Logic cho quản lý UID
# ============================================================
#
# GIẢI THÍCH SERVICE LAYER:
#
# Service Layer = "Tầng nghiệp vụ" trong Clean Architecture
#
# TẠI SAO CẦN SERVICE LAYER?
#
# KHÔNG có Service Layer (❌ Xấu):
#   Bot Handler → query DB trực tiếp
#   Web Handler → query DB trực tiếp
#   → Logic lặp lại ở 2 nơi
#   → Khó test, khó maintain
#
# CÓ Service Layer (✅ Tốt):
#   Bot Handler  ─┐
#                 ├→ uid_service → DB
#   Web Handler  ─┘
#   → Logic tập trung 1 nơi
#   → Dễ test, dễ maintain
#
# FLOW khi add UID:
#   1. User gửi /add_uid 123456789
#   2. Bot Handler nhận lệnh → gọi uid_service.add_uid()
#   3. uid_service validate input
#   4. uid_service kiểm tra duplicate
#   5. uid_service lưu vào DB
#   6. uid_service return kết quả
#   7. Bot Handler hiển thị thông báo cho user
# ============================================================

from typing import Optional, List, Dict, Any, Tuple
from datetime import datetime

from sqlalchemy import select, func, and_, or_, delete
from sqlalchemy.ext.asyncio import AsyncSession
from loguru import logger

from database.models import UID, StatusLog, PlatformEnum, StatusEnum, TypeEnum
from config.settings import settings
from services.check_result import CheckResult, normalize_status


class UIDService:
    """
    Service class chứa toàn bộ business logic liên quan đến UID.
    
    Mỗi method là 1 "use case" cụ thể:
    - add_uid: Thêm UID mới vào theo dõi
    - delete_uid: Xóa UID khỏi danh sách
    - get_uid: Lấy thông tin 1 UID
    - list_uids: Lấy danh sách UID (có filter, paginate)
    - update_status: Cập nhật trạng thái sau khi kiểm tra
    - search_uids: Tìm kiếm UID
    
    Tại sao dùng class thay vì function thuần?
    - Nhóm các method liên quan lại
    - Có thể inject dependencies (như db session)
    - Dễ mock khi unit test
    """
    
    async def add_uid(
        self,
        db: AsyncSession,
        uid: str,
        platform: str,
        uid_type: str = TypeEnum.PROFILE,
        note: Optional[str] = None,
        category: Optional[str] = None,
        added_by: Optional[int] = None,
    ) -> Tuple[bool, str, Optional[UID]]:
        """
        Thêm UID mới vào danh sách theo dõi.
        
        Args:
            db: Database session (inject từ dependency)
            uid: ID tài khoản mạng xã hội
            platform: "facebook"/"tiktok"/"instagram"
            uid_type: Loại (profile/group/post/video)
            note: Ghi chú tùy chọn
            category: Nhóm phân loại
            added_by: Telegram user ID của người thêm
        
        Returns:
            Tuple (success: bool, message: str, uid_object: Optional[UID])
            Trả về tuple thay vì raise exception để Bot Handler xử lý dễ hơn
        
        FLOW:
            1. Validate platform hợp lệ
            2. Kiểm tra UID đã tồn tại chưa
            3. Tạo object UID mới
            4. Lưu vào DB
            5. Return kết quả
        """
        
        # ─── Bước 1: Validate ─────────────────────────────────
        # Kiểm tra platform có hợp lệ không
        valid_platforms = [p.value for p in PlatformEnum]
        if platform not in valid_platforms:
            return False, f"❌ Platform không hợp lệ: {platform}. Chọn: {', '.join(valid_platforms)}", None
        
        # Chuẩn hóa UID (xóa khoảng trắng)
        uid = uid.strip()
        if not uid:
            return False, "❌ UID không được để trống", None
        
        # ─── Bước 2: Kiểm tra duplicate ───────────────────────
        # Query: SELECT * FROM uids WHERE uid = ? AND platform = ?
        query = select(UID).where(
            and_(UID.uid == uid, UID.platform == platform)
        )
        result = await db.execute(query)
        existing = result.scalar_one_or_none()  # Trả về 1 record hoặc None
        
        if existing:
            return (
                False,
                f"⚠️ UID {uid} ({platform}) đã tồn tại trong hệ thống",
                existing
            )
        
        # ─── Bước 3: Tạo object UID mới ───────────────────────
        new_uid = UID(
            uid=uid,
            platform=platform,
            type=uid_type,
            status=StatusEnum.UNKNOWN,  # Chưa kiểm tra
            note=note,
            category=category,
            added_by=added_by,
        )
        
        # ─── Bước 4: Lưu vào DB ───────────────────────────────
        db.add(new_uid)
        await db.flush()  # Ghi vào DB nhưng chưa commit
        # flush(): lấy ID được gán bởi DB mà không cần commit
        # Hữu ích khi cần ID để tạo record liên quan ngay sau
        
        logger.info(f"✅ Đã thêm UID: {uid} ({platform}) bởi user {added_by}")
        
        return True, f"✅ Đã thêm UID {uid} ({platform}) vào danh sách theo dõi", new_uid
    
    async def delete_uid(
        self,
        db: AsyncSession,
        uid_id: int,
        deleted_by: Optional[int] = None,
    ) -> Tuple[bool, str]:
        """
        Xóa UID khỏi danh sách theo dõi.
        
        Args:
            uid_id: Primary key trong bảng uids
            deleted_by: Telegram user ID của người xóa (để log)
        
        Returns:
            (success: bool, message: str)
        """
        
        # Tìm UID theo ID
        uid_obj = await db.get(UID, uid_id)
        
        if not uid_obj:
            return False, f"❌ Không tìm thấy UID với ID = {uid_id}"
        
        uid_info = f"{uid_obj.uid} ({uid_obj.platform})"
        
        # Xóa UID (cascade sẽ tự xóa status_logs và notification_logs liên quan)
        await db.delete(uid_obj)
        
        logger.info(f"🗑️ Đã xóa UID: {uid_info} bởi user {deleted_by}")
        
        return True, f"✅ Đã xóa UID {uid_info} khỏi hệ thống"
    
    async def get_uid(
        self,
        db: AsyncSession,
        uid_id: int
    ) -> Optional[UID]:
        """
        Lấy thông tin chi tiết 1 UID theo primary key.
        
        Args:
            uid_id: Primary key trong bảng uids
        
        Returns:
            UID object hoặc None nếu không tìm thấy
        """
        return await db.get(UID, uid_id)
    
    async def get_uid_by_value(
        self,
        db: AsyncSession,
        uid: str,
        platform: str
    ) -> Optional[UID]:
        """
        Tìm UID theo giá trị UID và platform.
        
        Ví dụ: get_uid_by_value("100044", "facebook")
        """
        query = select(UID).where(
            and_(UID.uid == uid, UID.platform == platform)
        )
        result = await db.execute(query)
        return result.scalar_one_or_none()
    
    async def list_uids(
        self,
        db: AsyncSession,
        platform: Optional[str] = None,
        status: Optional[str] = None,
        category: Optional[str] = None,
        search: Optional[str] = None,
        page: int = 1,
        page_size: int = 10,
    ) -> Tuple[List[UID], int]:
        """
        Lấy danh sách UID với filter và phân trang.
        
        Args:
            platform: Lọc theo platform
            status: Lọc theo status (live/die/unknown)
            category: Lọc theo category
            search: Tìm kiếm trong uid, username, note
            page: Trang hiện tại (bắt đầu từ 1)
            page_size: Số record mỗi trang
        
        Returns:
            (danh_sach_uids: List[UID], tong_so_records: int)
            Trả về cả total để tính số trang trên frontend
        
        GIẢI THÍCH PAGINATION:
            page=1, page_size=10 → offset=0, limit=10 (record 1-10)
            page=2, page_size=10 → offset=10, limit=10 (record 11-20)
            Công thức: offset = (page - 1) * page_size
        """
        
        # ─── Xây dựng base query ──────────────────────────────
        # Bắt đầu với query không có điều kiện
        query = select(UID)
        count_query = select(func.count(UID.id))
        
        # ─── Thêm điều kiện filter ────────────────────────────
        conditions = []
        
        if platform:
            conditions.append(UID.platform == platform)
        
        if status:
            conditions.append(UID.status == status)
        
        if category:
            conditions.append(UID.category == category)
        
        if search:
            # Tìm kiếm trong nhiều trường cùng lúc
            # ILIKE = case-insensitive LIKE (SQLite tự convert)
            search_term = f"%{search}%"  # % = wildcard
            conditions.append(
                or_(
                    UID.uid.ilike(search_term),          # Tìm trong uid
                    UID.username.ilike(search_term),     # Tìm trong username
                    UID.display_name.ilike(search_term), # Tìm trong tên hiển thị
                    UID.note.ilike(search_term),         # Tìm trong ghi chú
                )
            )
        
        # Áp dụng tất cả điều kiện vào query
        if conditions:
            query = query.where(and_(*conditions))
            count_query = count_query.where(and_(*conditions))
        
        # ─── Đếm tổng số record ──────────────────────────────
        total_result = await db.execute(count_query)
        total = total_result.scalar() or 0
        
        # ─── Áp dụng pagination ──────────────────────────────
        offset = (page - 1) * page_size
        query = (
            query
            .order_by(UID.created_at.desc())  # Mới nhất lên đầu
            .offset(offset)
            .limit(page_size)
        )
        
        # ─── Thực thi query ──────────────────────────────────
        result = await db.execute(query)
        uids = result.scalars().all()  # scalars(): lấy UID objects
        
        return list(uids), total
    
    async def update_status(
        self,
        db: AsyncSession,
        uid_id: int,
        new_status: str,
        new_username: Optional[str] = None,
        new_display_name: Optional[str] = None,
        is_verified: Optional[bool] = None,
    ) -> Tuple[bool, bool, Optional[UID]]:
        """
        Cập nhật trạng thái UID sau khi kiểm tra.
        Được gọi bởi Scheduler sau mỗi lần check.
        
        Args:
            uid_id: ID của UID cần cập nhật
            new_status: Trạng thái mới (live/die/unknown)
            new_username: Username mới (nếu thay đổi)
            is_verified: Tick xanh mới (nếu thay đổi)
        
        Returns:
            (success: bool, has_changed: bool, uid_object: Optional[UID])
            has_changed: True nếu status/username/verified đã thay đổi
            → Dùng để quyết định có gửi notification không
        
        FLOW:
            1. Lấy UID từ DB
            2. So sánh old vs new
            3. Nếu thay đổi → cập nhật + tạo StatusLog
            4. Return kết quả (có thay đổi hay không)
        """
        
        new_status = normalize_status(new_status)
        uid_obj = await db.get(UID, uid_id)
        if not uid_obj:
            return False, False, None
        
        # Lưu giá trị cũ để so sánh
        old_status = uid_obj.status
        old_username = uid_obj.username
        old_display_name = uid_obj.display_name
        old_verified = uid_obj.is_verified
        
        # Kiểm tra có thay đổi không
        status_changed = old_status != new_status
        username_changed = new_username is not None and old_username != new_username
        display_name_changed = (
            new_display_name is not None and old_display_name != new_display_name
        )
        verified_changed = is_verified is not None and old_verified != is_verified
        
        has_changed = (
            status_changed or username_changed or display_name_changed or verified_changed
        )
        
        # Cập nhật thông tin
        uid_obj.status = new_status
        uid_obj.last_checked_at = datetime.utcnow()
        
        if new_username is not None:
            uid_obj.username = new_username
        
        if new_display_name is not None:
            uid_obj.display_name = new_display_name
        
        if is_verified is not None:
            uid_obj.is_verified = is_verified
        
        # Nếu có thay đổi → tạo StatusLog để lưu lịch sử
        if has_changed:
            log = StatusLog(
                uid_id=uid_id,
                old_status=old_status,
                new_status=new_status,
                old_username=old_username,
                new_username=new_username,
            )
            db.add(log)
            
            logger.info(
                f"📊 UID {uid_obj.uid} ({uid_obj.platform}): "
                f"status {old_status}→{new_status}, "
                f"username {old_username}→{new_username}"
            )
        
        return True, has_changed, uid_obj
    
    async def apply_check_result(
        self,
        db: AsyncSession,
        uid_id: int,
        result: CheckResult,
    ) -> Tuple[bool, bool, Optional[UID]]:
        """Apply a checker result through the single normalized update path."""
        return await self.update_status(
            db=db,
            uid_id=uid_id,
            new_status=result.status,
            new_username=result.username,
            new_display_name=result.display_name,
            is_verified=result.is_verified,
        )
    
    async def get_statistics(self, db: AsyncSession) -> Dict[str, Any]:
        """
        Lấy thống kê tổng quan cho dashboard.
        
        Returns dict với các số liệu:
        - Tổng số UID đang theo dõi
        - Số UID LIVE/DIE/UNKNOWN
        - Phân tổ theo platform
        - Số thay đổi trong 24h qua
        """
        
        # Tổng số UID
        total = await db.scalar(select(func.count(UID.id)))
        
        # Đếm theo status
        live_count = await db.scalar(
            select(func.count(UID.id)).where(UID.status == StatusEnum.LIVE)
        )
        die_count = await db.scalar(
            select(func.count(UID.id)).where(UID.status == StatusEnum.DIE)
        )
        unknown_count = await db.scalar(
            select(func.count(UID.id)).where(UID.status == StatusEnum.UNKNOWN)
        )
        error_count = await db.scalar(
            select(func.count(UID.id)).where(UID.status == StatusEnum.ERROR)
        )
        
        # Đếm theo platform
        fb_count = await db.scalar(
            select(func.count(UID.id)).where(UID.platform == PlatformEnum.FACEBOOK)
        )
        tt_count = await db.scalar(
            select(func.count(UID.id)).where(UID.platform == PlatformEnum.TIKTOK)
        )
        ig_count = await db.scalar(
            select(func.count(UID.id)).where(UID.platform == PlatformEnum.INSTAGRAM)
        )
        
        return {
            "total": total or 0,
            "live": live_count or 0,
            "die": die_count or 0,
            "unknown": unknown_count or 0,
            "error": error_count or 0,
            "by_platform": {
                "facebook": fb_count or 0,
                "tiktok": tt_count or 0,
                "instagram": ig_count or 0,
            }
        }
    
    async def batch_add_uids(
        self,
        db: AsyncSession,
        uids_data: List[Dict[str, str]],
        added_by: Optional[int] = None,
    ) -> Tuple[int, int, List[str]]:
        """
        Thêm nhiều UID cùng lúc (import từ CSV).
        
        Args:
            uids_data: Danh sách dict {"uid": "...", "platform": "...", ...}
            added_by: Telegram user ID
        
        Returns:
            (success_count: int, fail_count: int, errors: List[str])
        
        Tại sao cần batch add?
        - Thêm từng cái 1 → 1000 UID = 1000 DB query
        - Batch add → 1 transaction, nhanh hơn nhiều
        """
        
        success_count = 0
        fail_count = 0
        errors = []
        
        for data in uids_data:
            uid = data.get("uid", "").strip()
            platform = data.get("platform", "facebook").strip().lower()
            
            if not uid:
                fail_count += 1
                errors.append(f"Dòng thiếu UID")
                continue
            
            ok, msg, _ = await self.add_uid(
                db=db,
                uid=uid,
                platform=platform,
                note=data.get("note"),
                category=data.get("category"),
                added_by=added_by,
            )
            
            if ok:
                success_count += 1
            else:
                fail_count += 1
                errors.append(f"UID {uid}: {msg}")
        
        logger.info(f"📦 Batch add: {success_count} thành công, {fail_count} thất bại")
        
        return success_count, fail_count, errors


# Tạo instance để dùng xuyên suốt ứng dụng (singleton)
uid_service = UIDService()
