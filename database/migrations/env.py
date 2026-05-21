# ============================================================
# database/migrations/env.py - Alembic Migration Environment
# ============================================================
#
# GIẢI THÍCH ALEMBIC:
#
# Alembic = "Git cho database schema"
# Mỗi thay đổi schema = 1 "migration file" có version
#
# VẤN ĐỀ KHI KHÔNG CÓ MIGRATION:
#   V1: models.py có bảng `uids` với 10 cột
#   V2: thêm cột `category` vào bảng
#   → create_all() KHÔNG tự thêm cột mới vào DB đang chạy!
#   → Database và code bị lệch nhau → CRASH!
#
# GIẢI PHÁP VỚI ALEMBIC:
#   alembic revision --autogenerate -m "add category column"
#   → Alembic tự detect thay đổi trong models.py
#   → Tạo file migration với lệnh ALTER TABLE
#
#   alembic upgrade head
#   → Chạy tất cả migration chưa áp dụng
#   → Database được cập nhật đúng
#
# CÁCH DÙNG:
#   # Khởi tạo (1 lần duy nhất)
#   alembic init database/migrations
#
#   # Tạo migration từ thay đổi models.py
#   alembic revision --autogenerate -m "mô tả thay đổi"
#
#   # Áp dụng migration
#   alembic upgrade head
#
#   # Rollback 1 bước
#   alembic downgrade -1
#
#   # Xem lịch sử
#   alembic history
# ============================================================

# File này được đặt tại database/migrations/env.py
# Được tạo bởi: alembic init database/migrations

import asyncio
from logging.config import fileConfig

from sqlalchemy import pool
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import async_engine_from_config

from alembic import context

# Import models để Alembic biết schema
from database.models import Base
from config.settings import settings

# Cấu hình Alembic từ alembic.ini
config = context.config

# Setup logging từ alembic.ini
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

# Target metadata = schema của tất cả models
# Alembic so sánh DB hiện tại với metadata để tạo migration
target_metadata = Base.metadata


def get_url() -> str:
    """Lấy database URL từ settings."""
    return settings.database_url


def run_migrations_offline() -> None:
    """
    Chạy migration offline (chỉ generate SQL, không kết nối DB).
    Hữu ích để review SQL trước khi apply.
    """
    url = get_url()
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )

    with context.begin_transaction():
        context.run_migrations()


def do_run_migrations(connection: Connection) -> None:
    """Chạy migration với connection đã có."""
    context.configure(
        connection=connection,
        target_metadata=target_metadata,
        # So sánh server_default: True = detect thay đổi default value
        compare_server_default=True,
        # Render as batch: cần cho SQLite (không hỗ trợ ALTER TABLE trực tiếp)
        render_as_batch=True,
    )

    with context.begin_transaction():
        context.run_migrations()


async def run_async_migrations() -> None:
    """Chạy migration với async engine."""
    configuration = config.get_section(config.config_ini_section)
    configuration["sqlalchemy.url"] = get_url()

    connectable = async_engine_from_config(
        configuration,
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )

    async with connectable.connect() as connection:
        await connection.run_sync(do_run_migrations)

    await connectable.dispose()


def run_migrations_online() -> None:
    """Chạy migration online (kết nối DB thật)."""
    asyncio.run(run_async_migrations())


# Chọn chế độ dựa trên context
if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
