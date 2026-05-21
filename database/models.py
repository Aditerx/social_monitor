# ============================================================
# database/models.py - Định nghĩa Database Schema (ORM Models)
# ============================================================
#
# GIẢI THÍCH ORM (Object-Relational Mapper):
#
# Thay vì viết SQL thô:
#   INSERT INTO uids (uid, platform, status) VALUES ('123', 'facebook', 'live')
#
# Ta dùng Python class:
#   uid = UID(uid="123", platform="facebook", status="live")
#   db.add(uid)
#
# SQLAlchemy tự động chuyển Python → SQL → Database
#
# DATABASE SCHEMA (thiết kế bảng):
#
#   uids (bảng chính)
#   ├── id          : Primary key (tự tăng)
#   ├── uid         : ID mạng xã hội (unique per platform)
#   ├── platform    : facebook/tiktok/instagram
#   ├── type        : profile/group/post/video
#   ├── status      : live/die/unknown
#   ├── username    : Username hiện tại
#   ├── note        : Ghi chú của admin
#   ├── category    : Nhóm phân loại
#   ├── verified    : Có tick xanh không
#   ├── added_by    : Telegram user ID đã thêm
#   ├── created_at  : Thời điểm thêm vào
#   └── updated_at  : Thời điểm cập nhật cuối
#
#   status_logs (lịch sử thay đổi)
#   ├── id
#   ├── uid_id      → FK to uids.id (1 UID có nhiều log)
#   ├── old_status
#   ├── new_status
#   └── checked_at
#
# QUAN HỆ (Relationship):
#   UID --1:N--> StatusLog (1 UID có nhiều lịch sử thay đổi)
# ============================================================

from datetime import datetime
from typing import Optional, List

from sqlalchemy import (
    Column,           # Định nghĩa cột
    Integer,          # Kiểu số nguyên
    String,           # Kiểu chuỗi
    Boolean,          # Kiểu true/false
    DateTime,         # Kiểu ngày giờ
    Text,             # Kiểu text dài (không giới hạn)
    ForeignKey,       # Khóa ngoại (liên kết bảng)
    Enum,             # Kiểu enum (chỉ cho phép giá trị nhất định)
    Index,            # Tạo database index để query nhanh
)
from sqlalchemy.orm import (
    DeclarativeBase,  # Base class cho tất cả models
    relationship,     # Định nghĩa quan hệ giữa bảng
    Mapped,           # Type hint cho SQLAlchemy 2.0
    mapped_column,    # Định nghĩa column với type annotation
)
from sqlalchemy.sql import func  # Các hàm SQL (NOW(), COUNT()...)
import enum


# ─── Base Class ──────────────────────────────────────────────
class Base(DeclarativeBase):
    """
    Base class cho tất cả SQLAlchemy models.
    
    Tất cả model phải kế thừa từ class này để SQLAlchemy
    nhận biết và tạo bảng tương ứng trong database.
    
    Giống như abstract class trong OOP.
    """
    pass


# ─── Enum Types ──────────────────────────────────────────────
class PlatformEnum(str, enum.Enum):
    """
    Enum định nghĩa các nền tảng mạng xã hội được hỗ trợ.
    
    Tại sao dùng Enum thay vì String thường?
    - Chỉ cho phép các giá trị hợp lệ: "facebook", "tiktok", "instagram"
    - Không cho phép gõ sai: "Facebook", "TIKTOK" → lỗi
    - IDE có thể autocomplete
    - Dễ refactor sau này
    
    Kế thừa str: để JSON serialization hoạt động đúng
    """
    FACEBOOK = "facebook"
    TIKTOK = "tiktok"
    INSTAGRAM = "instagram"


class StatusEnum(str, enum.Enum):
    """Enum trạng thái của UID/tài khoản."""
    LIVE = "live"       # Đang tồn tại và hoạt động
    DIE = "die"         # Đã bị xóa/ban/không tồn tại
    UNKNOWN = "unknown" # Chưa kiểm tra hoặc lỗi khi check
    ERROR = "error"     # Lỗi check tạm thời / rate limit / anti-bot


class TypeEnum(str, enum.Enum):
    """Enum loại đối tượng theo dõi trên Facebook."""
    PROFILE = "profile"   # Profile cá nhân
    GROUP = "group"       # Nhóm
    POST = "post"         # Bài đăng
    VIDEO = "video"       # Video
    PAGE = "page"         # Trang fanpage
    ACCOUNT = "account"   # Tài khoản (cho TikTok/Instagram)


# ─── Model 1: UID (bảng chính) ───────────────────────────────
class UID(Base):
    """
    Model chứa thông tin các UID/tài khoản đang theo dõi.
    
    Đây là bảng TRUNG TÂM của ứng dụng.
    Mọi hoạt động đều xoay quanh bảng này.
    
    QUAN HỆ:
    - 1 UID có nhiều StatusLog (lịch sử thay đổi)
    - 1 UID có nhiều NotificationLog (lịch sử thông báo)
    """
    
    # Tên bảng trong database
    __tablename__ = "uids"
    
    # ─── Primary Key ─────────────────────────────────────────
    # autoincrement=True: tự động tăng 1, 2, 3, ...
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    
    # ─── Thông tin UID ───────────────────────────────────────
    # UID: ID tài khoản trên mạng xã hội
    # Ví dụ: Facebook UID = 100044, TikTok = @username
    uid: Mapped[str] = mapped_column(String(255), nullable=False)
    
    # Platform: facebook/tiktok/instagram
    platform: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
        default=PlatformEnum.FACEBOOK
    )
    
    # Type: profile/group/post/video/page/account
    type: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
        default=TypeEnum.PROFILE
    )
    
    # ─── Trạng thái ──────────────────────────────────────────
    # Status hiện tại: live/die/unknown
    status: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default=StatusEnum.UNKNOWN
    )
    
    # Username hiện tại (có thể thay đổi)
    username: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    
    # Tên hiển thị (display name)
    display_name: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    
    # Có tick xanh verified hay không (Facebook/Instagram)
    is_verified: Mapped[bool] = mapped_column(Boolean, default=False)
    
    # ─── Metadata ────────────────────────────────────────────
    # Ghi chú của admin về UID này
    note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    
    # Nhóm/Category để phân loại (vd: "VIP", "Blacklist")
    category: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    
    # Telegram user ID của người thêm UID này
    added_by: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    
    # ─── Timestamps ──────────────────────────────────────────
    # server_default=func.now(): Database tự điền thời gian hiện tại
    # Không cần code Python set giá trị này
    created_at: Mapped[datetime] = mapped_column(
        DateTime,
        server_default=func.now(),  # Tự động set khi INSERT
        nullable=False
    )
    
    # onupdate=func.now(): Tự động cập nhật khi UPDATE
    updated_at: Mapped[datetime] = mapped_column(
        DateTime,
        server_default=func.now(),
        onupdate=func.now(),  # Tự động cập nhật khi có thay đổi
        nullable=False
    )
    
    # Thời điểm kiểm tra cuối
    last_checked_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    
    # ─── Relationships ───────────────────────────────────────
    # "lazy='select'" (mặc định): Chỉ load data khi cần (lazy loading)
    # Giúp tránh load toàn bộ data không cần thiết
    status_logs: Mapped[List["StatusLog"]] = relationship(
        "StatusLog",
        back_populates="uid_ref",  # Tham chiếu ngược từ StatusLog → UID
        cascade="all, delete-orphan",  # Xóa UID → tự xóa logs liên quan
        order_by="desc(StatusLog.checked_at)",  # Sắp xếp mới nhất lên đầu
    )
    
    notification_logs: Mapped[List["NotificationLog"]] = relationship(
        "NotificationLog",
        back_populates="uid_ref",
        cascade="all, delete-orphan",
    )
    
    # ─── Indexes ─────────────────────────────────────────────
    # Index giúp query nhanh hơn (đánh đổi: tốn thêm disk space)
    # Như "mục lục" trong sách → tìm trang nhanh hơn
    __table_args__ = (
        # Composite unique index: 1 UID chỉ tồn tại 1 lần trên mỗi platform
        Index("idx_uid_platform", "uid", "platform", unique=True),
        # Index cho filter theo platform
        Index("idx_platform", "platform"),
        # Index cho filter theo status
        Index("idx_status", "status"),
        # Index cho filter theo category
        Index("idx_category", "category"),
    )
    
    def __repr__(self) -> str:
        """Hiển thị khi print() object - hữu ích khi debug."""
        return f"<UID id={self.id} uid={self.uid} platform={self.platform} status={self.status}>"
    
    @property
    def platform_emoji(self) -> str:
        """Property trả về emoji theo platform."""
        emojis = {
            "facebook": "📘",
            "tiktok": "🎥",
            "instagram": "📸",
        }
        return emojis.get(self.platform, "🔗")
    
    @property
    def status_emoji(self) -> str:
        """Property trả về emoji theo status."""
        return "🟢" if self.status == "live" else "🔴" if self.status == "die" else "⚠️" if self.status == "error" else "⚪"


# ─── Model 2: StatusLog (lịch sử thay đổi trạng thái) ────────
class StatusLog(Base):
    """
    Model lưu lịch sử mỗi lần trạng thái UID thay đổi.
    
    Mục đích:
    - Audit trail: biết UID đã thay đổi bao nhiêu lần
    - Thống kê: phân tích pattern (UID hay chết giờ nào)
    - Debug: xem lại lịch sử khi cần
    
    QUAN HỆ:
    - Nhiều StatusLog thuộc về 1 UID (Many-to-One)
    """
    
    __tablename__ = "status_logs"
    
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    
    # Foreign Key: liên kết với bảng uids
    # ondelete="CASCADE": xóa UID → tự xóa log
    uid_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("uids.id", ondelete="CASCADE"),
        nullable=False
    )
    
    # Trạng thái trước khi thay đổi
    old_status: Mapped[str] = mapped_column(String(20), nullable=False)
    
    # Trạng thái sau khi thay đổi
    new_status: Mapped[str] = mapped_column(String(20), nullable=False)
    
    # Username trước khi thay đổi (để track username change)
    old_username: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    new_username: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    
    # Thời điểm kiểm tra và phát hiện thay đổi
    checked_at: Mapped[datetime] = mapped_column(
        DateTime,
        server_default=func.now(),
        nullable=False
    )
    
    # Relationship ngược về UID
    uid_ref: Mapped["UID"] = relationship("UID", back_populates="status_logs")
    
    __table_args__ = (
        Index("idx_status_log_uid_id", "uid_id"),
        Index("idx_status_log_checked_at", "checked_at"),
    )
    
    def __repr__(self) -> str:
        return f"<StatusLog uid_id={self.uid_id} {self.old_status}→{self.new_status} at={self.checked_at}>"


# ─── Model 3: NotificationLog (lịch sử thông báo Telegram) ───
class NotificationLog(Base):
    """
    Model lưu lịch sử các thông báo đã gửi qua Telegram.
    
    Mục đích:
    - Tránh gửi thông báo trùng lặp
    - Thống kê số thông báo đã gửi
    - Debug khi thông báo không gửi được
    """
    
    __tablename__ = "notification_logs"
    
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    
    uid_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("uids.id", ondelete="CASCADE"),
        nullable=False
    )
    
    # Loại thông báo
    notification_type: Mapped[str] = mapped_column(
        String(50),
        nullable=False
        # Ví dụ: "status_change", "username_change", "verified_change"
    )
    
    # Nội dung thông báo đã gửi
    message: Mapped[str] = mapped_column(Text, nullable=False)
    
    # Gửi thành công hay không
    is_sent: Mapped[bool] = mapped_column(Boolean, default=False)
    
    # Nếu thất bại, lưu lý do
    error_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    
    sent_at: Mapped[datetime] = mapped_column(
        DateTime,
        server_default=func.now(),
        nullable=False
    )
    
    uid_ref: Mapped["UID"] = relationship("UID", back_populates="notification_logs")
    
    __table_args__ = (
        Index("idx_notif_uid_id", "uid_id"),
        Index("idx_notif_sent_at", "sent_at"),
    )


# ─── Model 4: AdminUser (đăng nhập web dashboard) ─────────────
class AdminUser(Base):
    """
    Model tài khoản admin cho web dashboard.
    
    Lưu ý: Password KHÔNG BAO GIỜ lưu plain text!
    Luôn hash bằng bcrypt trước khi lưu.
    
    password_hash = bcrypt.hash("plain_password")
    """
    
    __tablename__ = "admin_users"
    
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    username: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    
    # Lưu hash của password, không phải password thật
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    
    created_at: Mapped[datetime] = mapped_column(
        DateTime,
        server_default=func.now()
    )
    last_login: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    
    def __repr__(self) -> str:
        return f"<AdminUser username={self.username} active={self.is_active}>"
