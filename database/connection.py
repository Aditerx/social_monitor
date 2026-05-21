# ============================================================
# database/connection.py - Quản lý kết nối Database
# ============================================================
#
# GIẢI THÍCH ASYNC DATABASE:
#
# Vấn đề với database đồng bộ (synchronous):
#   user1 gọi DB → CHỜ → nhận kết quả
#   user2 GẶT CHẶN trong khi user1 đang chờ!
#
# Async database giải quyết điều này:
#   user1 gọi DB → không chờ, tiếp tục xử lý user2
#   Khi DB trả kết quả → quay lại xử lý user1
#
# SQLAlchemy 2.0 + aiosqlite/asyncpg = async ORM
#
# GIẢI THÍCH SESSION vs ENGINE:
#   Engine: Như "kết nối đến database" - tạo 1 lần
#   Session: Như "transaction" - mỗi request tạo 1 session mới
#            Session = đơn vị làm việc (Unit of Work)
#
# FLOW:
#   get_db() → tạo session → dùng → commit/rollback → đóng session
# ============================================================

from sqlalchemy.ext.asyncio import (
    AsyncSession,           # Session bất đồng bộ
    AsyncEngine,            # Engine bất đồng bộ
    create_async_engine,    # Hàm tạo async engine
    async_sessionmaker,     # Factory tạo session
)
from sqlalchemy.pool import NullPool  # Không dùng connection pool (cho SQLite)
from loguru import logger
from typing import AsyncGenerator
from contextlib import asynccontextmanager

from config.settings import settings
from database.models import Base


# ─── Tạo Async Engine ────────────────────────────────────────
def create_engine() -> AsyncEngine:
    """
    Tạo SQLAlchemy async engine phù hợp với database đang dùng.
    
    Engine là đối tượng dùng để kết nối và giao tiếp với DB.
    Tạo 1 lần duy nhất khi khởi động app.
    
    Sự khác biệt giữa SQLite và PostgreSQL:
    
    SQLite (local dev):
    - File-based: dữ liệu lưu trong 1 file .db
    - Không cần server, không cần cài đặt thêm
    - Không support concurrent writes tốt
    - Dùng NullPool: không cần connection pooling
    
    PostgreSQL (production):
    - Server-based: cần PostgreSQL server chạy
    - Hỗ trợ concurrent reads/writes
    - Có connection pooling → nhiều request cùng lúc
    """
    
    # Lấy URL từ config (đã set trong .env)
    db_url = settings.database_url
    
    # Kiểm tra loại database và cấu hình phù hợp
    if settings.is_sqlite:
        # SQLite: dùng NullPool vì SQLite không hỗ trợ connection pool tốt
        # check_same_thread=False: cho phép dùng từ nhiều thread (cần cho async)
        engine = create_async_engine(
            db_url,
            echo=not settings.is_production,  # SQL logging khi dev
            poolclass=NullPool,               # Không pool connection
            connect_args={"check_same_thread": False},
        )
        logger.info(f"🗄️ Kết nối SQLite: {db_url}")
    else:
        # PostgreSQL: dùng connection pool
        # pool_size: số connection đồng thời tối đa
        # max_overflow: số connection tạm thời thêm khi pool đầy
        engine = create_async_engine(
            db_url,
            echo=not settings.is_production,
            pool_size=10,          # 10 connection thường trực
            max_overflow=20,       # Thêm 20 connection tạm khi cần
            pool_pre_ping=True,    # Kiểm tra connection còn sống không
            pool_recycle=3600,     # Tái sử dụng connection sau 1 giờ
        )
        logger.info(f"🗄️ Kết nối PostgreSQL")
    
    return engine


# ─── Global Engine (tạo 1 lần) ───────────────────────────────
# Module-level variable: được tạo khi module được import
engine: AsyncEngine = create_engine()

# ─── Session Factory ─────────────────────────────────────────
# async_sessionmaker: factory function tạo AsyncSession
# Mỗi request sẽ tạo 1 session riêng từ factory này
AsyncSessionLocal = async_sessionmaker(
    bind=engine,
    class_=AsyncSession,
    expire_on_commit=False,  # Không expire object sau commit
    # (Nếu True: sau commit phải query lại - bất tiện)
)


# ─── Khởi tạo Database ───────────────────────────────────────
async def init_db() -> None:
    """
    Tạo tất cả bảng trong database nếu chưa tồn tại.
    
    Gọi hàm này khi khởi động app lần đầu.
    
    Base.metadata.create_all(): 
    - Đọc tất cả class kế thừa từ Base (UID, StatusLog...)
    - Tạo bảng tương ứng trong DB nếu chưa có
    - KHÔNG xóa hay thay đổi bảng đã tồn tại
    
    Lưu ý: Trong production nên dùng Alembic migration
    thay vì create_all() để quản lý thay đổi schema đúng cách.
    """
    async with engine.begin() as conn:
        # run_sync: chạy hàm synchronous trong async context
        # create_all là sync function, cần wrap để dùng trong async
        await conn.run_sync(Base.metadata.create_all)
    logger.info("✅ Database đã khởi tạo thành công")


async def drop_db() -> None:
    """
    Xóa tất cả bảng trong database.
    
    ⚠️ NGUY HIỂM: Chỉ dùng khi testing, không dùng production!
    """
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
    logger.warning("⚠️ Đã xóa tất cả bảng database")


# ─── Dependency Function (dùng trong FastAPI) ─────────────────
async def get_db() -> AsyncGenerator[AsyncSession, None]:
    """
    FastAPI Dependency: tự động tạo và đóng database session.
    
    GIẢI THÍCH DEPENDENCY INJECTION trong FastAPI:
    
    Thay vì mỗi hàm phải tự tạo/đóng session:
        async def get_uids():
            session = AsyncSessionLocal()
            try:
                result = await session.execute(...)
                await session.commit()
            finally:
                await session.close()
    
    FastAPI tự động inject session:
        async def get_uids(db: AsyncSession = Depends(get_db)):
            result = await db.execute(...)  # Session đã sẵn sàng!
    
    YIELD là gì?
    - Generator function: không return ngay, pause tại yield
    - FastAPI chạy code trước yield → inject session vào handler
    - Handler chạy xong → FastAPI tiếp tục chạy code sau yield (finally)
    
    Flow:
    Request đến → get_db() tạo session → yield (dừng) 
    → Handler xử lý với session → Handler xong
    → get_db() tiếp tục → finally đóng session
    """
    async with AsyncSessionLocal() as session:
        try:
            # Yield session cho handler dùng
            yield session
            # Nếu không có lỗi → commit transaction
            await session.commit()
        except Exception as e:
            # Nếu có lỗi → rollback (hủy mọi thay đổi trong transaction)
            await session.rollback()
            logger.error(f"Database error: {e}")
            raise  # Re-raise để FastAPI xử lý lỗi
        # finally: session tự đóng nhờ async with context manager


# ─── Hàm tiện ích: lấy session độc lập (dùng trong scheduler) ─
@asynccontextmanager
async def get_session() -> AsyncGenerator[AsyncSession, None]:
    """
    Tạo session database độc lập, không cần FastAPI Dependency.
    
    Dùng trong scheduler và background tasks
    (những nơi không có FastAPI request context).
    
    CÁCH DÙNG:
        async with get_session() as db:
            result = await db.execute(select(UID))
    """
    async with AsyncSessionLocal() as session:
        try:
            yield session
            await session.commit()
        except Exception as e:
            await session.rollback()
            logger.error(f"Session error: {e}")
            raise
