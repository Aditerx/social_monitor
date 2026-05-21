# ============================================================
# bot/middlewares/auth.py - Middleware xác thực và rate limit
# ============================================================
#
# GIẢI THÍCH MIDDLEWARE:
#
# Middleware = "Tầng trung gian" xử lý trước khi handler nhận request
#
# Flow KHÔNG có middleware:
#   User → Handler → Response
#
# Flow CÓ middleware:
#   User → Middleware (kiểm tra auth) → Handler → Response
#              ↓ Nếu không có quyền
#           Từ chối (không đến Handler)
#
# TRONG TELEGRAM BOT:
# python-telegram-bot dùng BaseHandler.callback
# Không có middleware built-in như Flask/FastAPI
# Thay vào đó, dùng decorator pattern
#
# CÁCH DÙNG:
#   @require_admin
#   async def admin_handler(update, context):
#       ...
#   → Tự động kiểm tra user có phải admin không
# ============================================================

import time
from collections import defaultdict
from functools import wraps
from typing import Callable, Any

from telegram import Update
from telegram.ext import ContextTypes
from loguru import logger

from config.settings import settings


# ─── Rate Limiter ──────────────────────────────────────────────
class RateLimiter:
    """
    Giới hạn số request từ mỗi user trong 1 phút.
    
    THUẬT TOÁN: Sliding Window
    - Lưu timestamp của mỗi request trong 60 giây gần nhất
    - Nếu số request > limit → từ chối
    - Tự động xóa timestamp cũ khi time window trôi qua
    
    ALTERNATIVE: Token Bucket, Fixed Window, Leaky Bucket
    Sliding Window tốt hơn Fixed Window vì không có spike ở đầu window.
    
    TẠI SAO KHÔNG DÙNG REDIS?
    - Cho bot nhỏ, in-memory đủ rồi
    - Redis phức tạp hơn, cần setup thêm
    - In-memory reset khi restart → acceptable cho rate limiting
    """
    
    def __init__(self, max_requests: int = 20, window_seconds: int = 60):
        """
        Args:
            max_requests: Số request tối đa trong window
            window_seconds: Kích thước time window (giây)
        """
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        
        # defaultdict(list): Tự động tạo empty list cho key mới
        # Key: user_id, Value: list timestamps
        self._requests: dict = defaultdict(list)
    
    def is_allowed(self, user_id: int) -> bool:
        """
        Kiểm tra user có được phép request không.
        
        Args:
            user_id: Telegram user ID
        
        Returns:
            True: Được phép
            False: Đã vượt giới hạn
        """
        now = time.time()
        window_start = now - self.window_seconds
        
        # Lấy danh sách timestamps của user này
        user_requests = self._requests[user_id]
        
        # Xóa timestamps cũ nằm ngoài window
        # Giữ chỉ timestamps trong window_seconds gần nhất
        self._requests[user_id] = [
            ts for ts in user_requests
            if ts > window_start  # Chỉ giữ timestamp còn trong window
        ]
        
        # Kiểm tra đã đủ limit chưa
        if len(self._requests[user_id]) >= self.max_requests:
            return False
        
        # Thêm timestamp hiện tại
        self._requests[user_id].append(now)
        return True
    
    def get_wait_time(self, user_id: int) -> float:
        """
        Tính thời gian chờ để request tiếp theo được chấp nhận.
        
        Dùng để thông báo cho user: "Vui lòng chờ X giây"
        """
        if not self._requests.get(user_id):
            return 0
        
        oldest_request = min(self._requests[user_id])
        wait_until = oldest_request + self.window_seconds
        wait_time = wait_until - time.time()
        
        return max(0, wait_time)


# Tạo global rate limiter
rate_limiter = RateLimiter(
    max_requests=settings.rate_limit_per_minute,
    window_seconds=60
)


# ─── Decorator: require_admin ──────────────────────────────────
def require_admin(func: Callable) -> Callable:
    """
    Decorator kiểm tra quyền admin trước khi xử lý lệnh.
    
    CÁCH DECORATOR HOẠT ĐỘNG:
    
    Khi viết:
        @require_admin
        async def my_handler(update, context):
            ...
    
    Python thực sự làm:
        my_handler = require_admin(my_handler)
    
    Tức là bọc hàm gốc trong 1 hàm mới (wrapper).
    Mỗi lần gọi my_handler → thực ra gọi wrapper → wrapper kiểm tra auth → gọi hàm gốc (nếu pass).
    
    @wraps(func): Giữ nguyên __name__, __doc__ của hàm gốc
    (Tránh mất thông tin khi debug)
    """
    
    @wraps(func)
    async def wrapper(update: Update, context: ContextTypes.DEFAULT_TYPE, *args, **kwargs) -> Any:
        """Wrapper kiểm tra quyền admin."""
        
        if not update.effective_user:
            return
        
        user_id = update.effective_user.id
        admin_ids = settings.admin_ids_list
        
        if user_id not in admin_ids:
            # Không phải admin → từ chối
            logger.warning(
                f"⛔ User {user_id} (@{update.effective_user.username}) "
                f"cố truy cập admin command"
            )
            
            await update.effective_message.reply_text(
                "⛔ Bạn không có quyền sử dụng lệnh này!\n"
                "Chỉ admin mới được phép."
            )
            return
        
        # Là admin → cho qua
        return await func(update, context, *args, **kwargs)
    
    return wrapper


# ─── Decorator: rate_limit ─────────────────────────────────────
def rate_limit(func: Callable) -> Callable:
    """
    Decorator giới hạn số request từ mỗi user.
    
    Kết hợp với require_admin để bảo vệ toàn diện:
        @require_admin
        @rate_limit
        async def admin_handler(...):
            ...
    
    Thứ tự decorator từ ngoài vào trong:
    require_admin → rate_limit → admin_handler
    """
    
    @wraps(func)
    async def wrapper(update: Update, context: ContextTypes.DEFAULT_TYPE, *args, **kwargs) -> Any:
        if not update.effective_user:
            return
        
        user_id = update.effective_user.id
        
        if not rate_limiter.is_allowed(user_id):
            wait_time = rate_limiter.get_wait_time(user_id)
            
            logger.warning(f"⚠️ Rate limit: User {user_id}")
            
            await update.effective_message.reply_text(
                f"⚠️ Bạn gửi lệnh quá nhanh!\n"
                f"Vui lòng đợi {wait_time:.0f} giây."
            )
            return
        
        return await func(update, context, *args, **kwargs)
    
    return wrapper


# ─── Decorator: log_command ────────────────────────────────────
def log_command(func: Callable) -> Callable:
    """
    Decorator tự động log mỗi lần user dùng lệnh.
    
    Hữu ích để:
    - Monitor usage patterns
    - Debug khi user báo lỗi
    - Analytics: lệnh nào được dùng nhiều nhất
    """
    
    @wraps(func)
    async def wrapper(update: Update, context: ContextTypes.DEFAULT_TYPE, *args, **kwargs) -> Any:
        if update.effective_user and update.effective_message:
            user = update.effective_user
            message = update.effective_message.text or update.callback_query.data
            
            logger.info(
                f"📨 User {user.id} (@{user.username}): {message}"
            )
        
        return await func(update, context, *args, **kwargs)
    
    return wrapper
