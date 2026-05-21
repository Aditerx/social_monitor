# ============================================================
# utils/helpers.py - Các hàm tiện ích dùng chung
# ============================================================

import csv
import io
from datetime import datetime, timedelta
from typing import List, Dict, Any, Optional, Tuple
from loguru import logger


# ─── Formatting ────────────────────────────────────────────────

def format_datetime(dt: Optional[datetime], fmt: str = "%d/%m/%Y %H:%M") -> str:
    """Format datetime thành chuỗi, trả về 'N/A' nếu None."""
    if dt is None:
        return "N/A"
    return dt.strftime(fmt)


def time_ago(dt: Optional[datetime]) -> str:
    """
    Chuyển datetime thành chuỗi "X phút trước", "2 giờ trước", v.v.
    Hữu ích để hiển thị "lần cuối kiểm tra" thân thiện hơn.

    Ví dụ:
        time_ago(datetime.utcnow() - timedelta(minutes=5)) → "5 phút trước"
        time_ago(datetime.utcnow() - timedelta(hours=2))   → "2 giờ trước"
        time_ago(datetime.utcnow() - timedelta(days=3))    → "3 ngày trước"
    """
    if dt is None:
        return "Chưa bao giờ"

    now = datetime.utcnow()
    diff = now - dt

    seconds = diff.total_seconds()

    if seconds < 60:
        return "Vừa xong"
    elif seconds < 3600:
        mins = int(seconds / 60)
        return f"{mins} phút trước"
    elif seconds < 86400:
        hours = int(seconds / 3600)
        return f"{hours} giờ trước"
    elif seconds < 604800:
        days = int(seconds / 86400)
        return f"{days} ngày trước"
    else:
        return format_datetime(dt, "%d/%m/%Y")


def format_number(n: int) -> str:
    """
    Format số với dấu phẩy ngăn cách hàng nghìn.
    Ví dụ: 1234567 → "1,234,567"
    """
    return f"{n:,}"


def truncate(text: str, max_len: int = 50, suffix: str = "...") -> str:
    """Cắt ngắn chuỗi nếu quá dài."""
    if not text:
        return ""
    if len(text) <= max_len:
        return text
    return text[:max_len - len(suffix)] + suffix


# ─── CSV Import/Export ─────────────────────────────────────────

def parse_csv_uids(csv_content: str) -> Tuple[List[Dict[str, str]], List[str]]:
    """
    Parse CSV chứa danh sách UID cần thêm hàng loạt.

    CSV format mong đợi:
    uid,platform,type,note,category
    100044,facebook,profile,John Doe,VIP
    @johndoe,tiktok,account,TikTok John,
    john.doe,instagram,account,,Normal

    Args:
        csv_content: Nội dung CSV dạng string (UTF-8)

    Returns:
        (rows: List[Dict], errors: List[str])
        rows: Danh sách dict đã parse thành công
        errors: Danh sách lỗi theo từng dòng

    GIẢI THÍCH csv.DictReader:
    - Đọc CSV và map cột vào dict tự động
    - Hàng đầu tiên = header → key của dict
    - Mỗi hàng tiếp theo → 1 dict với key từ header
    """
    rows = []
    errors = []

    try:
        reader = csv.DictReader(io.StringIO(csv_content))

        required_columns = {"uid", "platform"}

        # Kiểm tra có đủ cột bắt buộc không
        if reader.fieldnames:
            fieldnames_lower = {f.lower().strip() for f in reader.fieldnames}
            missing = required_columns - fieldnames_lower
            if missing:
                errors.append(f"CSV thiếu cột bắt buộc: {', '.join(missing)}")
                return rows, errors

        for line_num, row in enumerate(reader, start=2):
            # Chuẩn hóa key (lowercase, bỏ khoảng trắng)
            normalized = {k.lower().strip(): (v or "").strip() for k, v in row.items()}

            uid = normalized.get("uid", "").strip()
            platform = normalized.get("platform", "facebook").strip().lower()

            if not uid:
                errors.append(f"Dòng {line_num}: UID bị trống, bỏ qua")
                continue

            if platform not in ("facebook", "tiktok", "instagram"):
                errors.append(f"Dòng {line_num}: Platform '{platform}' không hợp lệ, bỏ qua")
                continue

            rows.append({
                "uid":      uid,
                "platform": platform,
                "type":     normalized.get("type", "profile" if platform == "facebook" else "account"),
                "note":     normalized.get("note") or None,
                "category": normalized.get("category") or None,
            })

    except csv.Error as e:
        errors.append(f"Lỗi đọc CSV: {e}")
    except Exception as e:
        errors.append(f"Lỗi không xác định: {e}")
        logger.error(f"parse_csv_uids error: {e}")

    return rows, errors


def generate_csv_export(uids: List[Any]) -> bytes:
    """
    Tạo nội dung CSV từ danh sách UID objects.

    Returns:
        bytes: Nội dung CSV encoding UTF-8 BOM
        (BOM = Byte Order Mark, giúp Excel đọc đúng tiếng Việt)
    """
    output = io.StringIO()
    writer = csv.writer(output)

    # Header
    writer.writerow([
        "ID", "UID", "Platform", "Type", "Status",
        "Username", "Display Name", "Verified",
        "Category", "Note", "Created At", "Last Checked"
    ])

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
            format_datetime(uid_obj.created_at, "%Y-%m-%d %H:%M:%S"),
            format_datetime(uid_obj.last_checked_at, "%Y-%m-%d %H:%M:%S"),
        ])

    # UTF-8 BOM để Excel đọc đúng
    return output.getvalue().encode("utf-8-sig")


# ─── Telegram Message Helpers ─────────────────────────────────

def escape_html(text: str) -> str:
    """
    Escape HTML special characters cho Telegram parse_mode="HTML".

    Telegram HTML chỉ hỗ trợ: <b>, <i>, <code>, <a>
    Cần escape: <, >, & trong nội dung thường
    """
    return (
        text
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
    )


def build_uid_summary(uid_obj: Any) -> str:
    """
    Tạo chuỗi tóm tắt 1 dòng về UID cho Telegram message.

    Ví dụ: "🟢 📘 john.doe (Facebook Profile)"
    """
    status_icon = "🟢" if uid_obj.status == "live" else "🔴" if uid_obj.status == "die" else "⚪"
    platform_icon = {"facebook": "📘", "tiktok": "🎥", "instagram": "📸"}.get(uid_obj.platform, "🔗")
    display = uid_obj.username or uid_obj.uid
    return f"{status_icon} {platform_icon} {truncate(display, 25)} ({uid_obj.platform.capitalize()} {uid_obj.type})"


def build_status_change_summary(old: str, new: str) -> str:
    """Tạo chuỗi mô tả thay đổi status."""
    icons = {"live": "🟢", "die": "🔴", "unknown": "⚪"}
    return f"{icons.get(old, '❓')} {old.upper()} → {icons.get(new, '❓')} {new.upper()}"


# ─── Pagination Helper ─────────────────────────────────────────

def calc_pagination(total: int, page: int, page_size: int) -> Dict[str, Any]:
    """
    Tính toán thông tin phân trang.

    Returns dict:
    {
        "total": 100,
        "page": 2,
        "page_size": 10,
        "total_pages": 10,
        "has_prev": True,
        "has_next": True,
        "offset": 10,
    }
    """
    import math
    total_pages = math.ceil(total / page_size) if total > 0 else 1
    page = max(1, min(page, total_pages))  # Clamp trong range hợp lệ

    return {
        "total": total,
        "page": page,
        "page_size": page_size,
        "total_pages": total_pages,
        "has_prev": page > 1,
        "has_next": page < total_pages,
        "offset": (page - 1) * page_size,
    }
