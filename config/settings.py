# ============================================================
# config/settings.py - Trung tâm quản lý cấu hình ứng dụng
# ============================================================
#
# GIẢI THÍCH TƯ DUY THIẾT KẾ:
#
# Thay vì viết config trực tiếp trong code:
#   BOT_TOKEN = "abc123"  ← SAI: hardcode, không bảo mật
#
# Ta dùng pattern "Settings class" với pydantic-settings:
#   class Settings(BaseSettings): ...  ← ĐÚNG
#
# Lợi ích:
#   1. Type-safe: pydantic validate kiểu dữ liệu tự động
#   2. Tự động đọc từ .env file
#   3. Có thể override bằng biến môi trường OS
#   4. Một nơi duy nhất để quản lý tất cả config
#
# PATTERN: Singleton - chỉ tạo 1 instance settings dùng chung
# ============================================================

from pydantic_settings import BaseSettings  # Thư viện đọc config từ env
from pydantic import field_validator         # Validate từng field
from typing import List                      # Type hint cho list
from functools import lru_cache             # Cache để tạo singleton


class Settings(BaseSettings):
    """
    Class chứa toàn bộ cấu hình của ứng dụng.
    
    Pydantic BaseSettings tự động:
    1. Đọc các biến từ file .env
    2. Đọc từ biến môi trường OS (ưu tiên hơn .env)
    3. Validate kiểu dữ liệu (int, str, list...)
    4. Raise lỗi nếu thiếu biến bắt buộc
    
    Ví dụ: Nếu .env có TELEGRAM_BOT_TOKEN=abc123
    thì settings.telegram_bot_token == "abc123"
    """
    
    # ─── TELEGRAM ─────────────────────────────────────────────
    telegram_bot_token: str  # Bắt buộc - sẽ lỗi nếu thiếu
    
    # Admin IDs dạng string "123,456" → parse thành list [123, 456]
    admin_telegram_ids: str = ""
    
    # ─── DATABASE ─────────────────────────────────────────────
    # Mặc định dùng SQLite local, production đổi sang PostgreSQL
    database_url: str = "sqlite+aiosqlite:///./social_monitor.db"
    
    # ─── WEB DASHBOARD ────────────────────────────────────────
    secret_key: str = "change-this-in-production"
    admin_username: str = "admin"
    admin_password: str = "admin123"
    dashboard_port: int = 8000
    
    # ─── SCHEDULER ────────────────────────────────────────────
    # Mặc định check mỗi 5 phút = 300 giây
    check_interval_seconds: int = 300
    
    # ─── LOGGING ──────────────────────────────────────────────
    log_level: str = "INFO"
    
    # ─── APP ──────────────────────────────────────────────────
    app_env: str = "development"
    
    # ─── RATE LIMITING ────────────────────────────────────────
    rate_limit_per_minute: int = 20
    
    @field_validator("admin_telegram_ids")
    @classmethod
    def parse_admin_ids(cls, v: str) -> str:
        """
        Validator chạy tự động khi khởi tạo Settings.
        Chỉ lưu raw string, parse ra list khi cần dùng.
        """
        return v
    
    @property
    def admin_ids_list(self) -> List[int]:
        """
        Property để lấy danh sách admin IDs dạng list số nguyên.
        
        Ví dụ: "123456789,987654321" → [123456789, 987654321]
        
        Dùng property thay vì parse ngay trong validator
        để tránh lỗi khi field rỗng.
        """
        if not self.admin_telegram_ids:
            return []
        try:
            # Tách chuỗi theo dấu phẩy, bỏ khoảng trắng, chuyển sang int
            return [
                int(uid.strip()) 
                for uid in self.admin_telegram_ids.split(",")
                if uid.strip()  # Bỏ qua chuỗi rỗng
            ]
        except ValueError:
            # Nếu format sai, trả về list rỗng thay vì crash
            return []
    
    @property
    def is_production(self) -> bool:
        """Kiểm tra xem đang chạy production hay không."""
        return self.app_env.lower() == "production"
    
    @property
    def is_sqlite(self) -> bool:
        """Kiểm tra loại database đang dùng."""
        return self.database_url.startswith("sqlite")
    
    class Config:
        """
        Cấu hình cho pydantic-settings.
        
        env_file: Đọc từ file .env
        case_sensitive: Không phân biệt HOA/thường trong env variable
        extra: Bỏ qua các biến env không khai báo trong class
        """
        env_file = ".env"
        case_sensitive = False
        extra = "ignore"


@lru_cache()
def get_settings() -> Settings:
    """
    Hàm tạo và cache settings instance.
    
    TẠI SAO DÙNG lru_cache?
    - Singleton pattern: chỉ tạo Settings() một lần duy nhất
    - Mỗi lần gọi get_settings() trả về cùng 1 object
    - Tránh đọc file .env nhiều lần → tiết kiệm I/O
    
    CÁCH DÙNG:
        from config.settings import get_settings
        settings = get_settings()
        print(settings.telegram_bot_token)
    """
    return Settings()


# Shortcut để import nhanh
# Thay vì: settings = get_settings()
# Có thể: from config.settings import settings
settings = get_settings()
