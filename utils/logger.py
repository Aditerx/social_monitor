# ============================================================
# utils/logger.py - Hệ thống Logging tập trung
# ============================================================
#
# GIẢI THÍCH TƯ DUY:
#
# Logging quan trọng như thế nào?
#   - Khi bot lỗi lúc 3 giờ sáng → bạn cần biết LỖI GÌ, Ở ĐÂU
#   - Log file = "hộp đen" của ứng dụng
#   - Production: KHÔNG debug bằng print(), chỉ dùng logging
#
# Tại sao dùng loguru thay vì logging built-in?
#   - logging built-in: phải config phức tạp (handlers, formatters...)
#   - loguru: một dòng setup, tự động màu sắc, rotate file
#
# ROTATING LOG là gì?
#   - Log file không tăng vô hạn
#   - Khi file đạt 10MB → tạo file mới, xóa file cũ
#   - Giữ tối đa 7 ngày log → không tốn disk
# ============================================================

import sys
import os
from pathlib import Path
from loguru import logger


def setup_logger(log_level: str = "INFO") -> None:
    """
    Khởi tạo hệ thống logging cho toàn bộ ứng dụng.
    
    Gọi hàm này MỘT LẦN khi khởi động app.
    Sau đó các module khác chỉ cần:
        from loguru import logger
        logger.info("Message")
    
    Args:
        log_level: Mức độ log (DEBUG/INFO/WARNING/ERROR/CRITICAL)
        
    Giải thích các mức log (từ thấp đến cao):
        DEBUG   → Thông tin chi tiết khi debug (chỉ dùng khi dev)
        INFO    → Thông tin hoạt động bình thường
        WARNING → Cảnh báo, app vẫn chạy nhưng cần chú ý
        ERROR   → Lỗi xảy ra, một chức năng bị fail
        CRITICAL→ Lỗi nghiêm trọng, app có thể crash
    """
    
    # Xóa tất cả handler mặc định của loguru
    # (mặc định loguru chỉ in ra stderr)
    logger.remove()
    
    # ─── Tạo thư mục logs nếu chưa có ───────────────────────
    log_dir = Path("logs")
    log_dir.mkdir(exist_ok=True)  # exist_ok=True: không lỗi nếu đã tồn tại
    
    # ─── Handler 1: Console (stdout) ─────────────────────────
    # Hiển thị log có màu sắc trong terminal
    # Format: 2024-01-15 10:30:45 | INFO     | module:function:line - message
    logger.add(
        sys.stdout,
        level=log_level,          # Chỉ log từ mức này trở lên
        colorize=True,            # Màu sắc theo mức log
        format=(
            "<green>{time:YYYY-MM-DD HH:mm:ss}</green> | "  # Timestamp màu xanh
            "<level>{level: <8}</level> | "                   # Level canh trái 8 ký tự
            "<cyan>{name}</cyan>:<cyan>{function}</cyan>:<cyan>{line}</cyan> | "  # Vị trí code
            "<level>{message}</level>"                        # Nội dung log
        ),
    )
    
    # ─── Handler 2: File log (tất cả) ────────────────────────
    # Lưu toàn bộ log vào file, rotate khi đủ 10MB
    logger.add(
        "logs/app.log",           # Tên file log
        level=log_level,
        rotation="10 MB",         # Tạo file mới khi đạt 10MB
        retention="7 days",       # Giữ log trong 7 ngày
        compression="zip",        # Nén file log cũ để tiết kiệm disk
        encoding="utf-8",         # Hỗ trợ tiếng Việt
        format="{time:YYYY-MM-DD HH:mm:ss} | {level: <8} | {name}:{function}:{line} | {message}",
    )
    
    # ─── Handler 3: Error log (chỉ lưu ERROR trở lên) ────────
    # File riêng chỉ chứa lỗi → dễ tìm khi cần debug
    logger.add(
        "logs/error.log",
        level="ERROR",            # Chỉ ERROR và CRITICAL
        rotation="5 MB",
        retention="30 days",      # Giữ error log lâu hơn: 30 ngày
        compression="zip",
        encoding="utf-8",
        format="{time:YYYY-MM-DD HH:mm:ss} | {level: <8} | {name}:{function}:{line} | {message}\n{exception}",
        # {exception}: Tự động thêm stack trace khi có exception
    )
    
    logger.info(f"✅ Logger đã khởi động | Level: {log_level}")


# ─── Decorator để log thời gian thực thi hàm ─────────────────
def log_execution_time(func):
    """
    Decorator tự động đo thời gian thực thi của một hàm.
    
    CÁCH DÙNG:
        @log_execution_time
        async def check_facebook(uid):
            ...
    
    Khi hàm chạy xong, sẽ log: "check_facebook finished in 1.23s"
    """
    import time
    import functools
    
    @functools.wraps(func)
    async def async_wrapper(*args, **kwargs):
        start = time.time()
        try:
            result = await func(*args, **kwargs)
            elapsed = time.time() - start
            logger.debug(f"⏱️ {func.__name__} hoàn thành trong {elapsed:.2f}s")
            return result
        except Exception as e:
            elapsed = time.time() - start
            logger.error(f"❌ {func.__name__} thất bại sau {elapsed:.2f}s: {e}")
            raise
    
    @functools.wraps(func)
    def sync_wrapper(*args, **kwargs):
        start = time.time()
        try:
            result = func(*args, **kwargs)
            elapsed = time.time() - start
            logger.debug(f"⏱️ {func.__name__} hoàn thành trong {elapsed:.2f}s")
            return result
        except Exception as e:
            elapsed = time.time() - start
            logger.error(f"❌ {func.__name__} thất bại sau {elapsed:.2f}s: {e}")
            raise
    
    # Tự động phát hiện async hay sync
    import asyncio
    if asyncio.iscoroutinefunction(func):
        return async_wrapper
    return sync_wrapper
