# ============================================================
# utils/validators.py - Validate input từ user
# ============================================================
#
# GIẢI THÍCH TẦM QUAN TRỌNG CỦA VALIDATION:
#
# "Never trust user input" - Nguyên tắc bảo mật cơ bản.
# Validate đầu vào trước khi:
#   1. Lưu vào database (tránh SQL injection, data corruption)
#   2. Gọi external API (tránh crash service)
#   3. Hiển thị lại cho user (tránh XSS)
#
# VALIDATION LAYERS:
#   Layer 1: Telegram Bot (handlers) - validate format cơ bản
#   Layer 2: Service layer (uid_service) - validate business rules
#   Layer 3: Database (models) - validate constraints (unique, not null)
#
# Tốt nhất: validate ở cả 3 layer (defense in depth)
# ============================================================

import re
from typing import Tuple, Optional


# ─── Facebook Validators ───────────────────────────────────────

def validate_facebook_uid(uid: str) -> Tuple[bool, str, Optional[str]]:
    """
    Validate Facebook UID hoặc username.

    Facebook UID có thể là:
    1. Số nguyên: "100044123456789" (numeric UID)
    2. Username: "john.doe" (chữ, số, dấu chấm, gạch dưới)
    3. URL: "https://www.facebook.com/john.doe" (cần extract)

    Args:
        uid: Chuỗi input từ user

    Returns:
        (is_valid: bool, message: str, cleaned_uid: Optional[str])
        cleaned_uid: UID đã được chuẩn hóa (bỏ URL prefix, v.v.)

    GIẢI THÍCH REGEX:
    r'^[0-9]+$'          → chỉ gồm số (numeric UID)
    r'^[a-zA-Z0-9._]+$' → chữ, số, dấu chấm, gạch dưới (username)
    """
    uid = uid.strip()

    # Trường hợp 1: User paste URL Facebook
    url_patterns = [
        r'facebook\.com/(?:groups/)?([^/?&\s]+)',
        r'fb\.com/([^/?&\s]+)',
    ]
    for pattern in url_patterns:
        match = re.search(pattern, uid)
        if match:
            uid = match.group(1)
            break

    # Bỏ @ ở đầu nếu user nhập @username
    uid = uid.lstrip("@")

    if not uid:
        return False, "UID không được để trống", None

    if len(uid) > 255:
        return False, "UID quá dài (tối đa 255 ký tự)", None

    # Numeric UID
    if re.match(r'^[0-9]+$', uid):
        if len(uid) < 5:
            return False, "UID số quá ngắn (tối thiểu 5 chữ số)", None
        return True, "✅ UID hợp lệ", uid

    # Username (chữ, số, dấu chấm, gạch dưới, gạch ngang)
    if re.match(r'^[a-zA-Z0-9._\-]+$', uid):
        if len(uid) < 3:
            return False, "Username quá ngắn (tối thiểu 3 ký tự)", None
        return True, "✅ Username hợp lệ", uid

    return False, "UID không hợp lệ. Chỉ chấp nhận: chữ, số, dấu chấm, gạch dưới", None


def validate_facebook_group_id(group_id: str) -> Tuple[bool, str, Optional[str]]:
    """
    Validate Facebook Group ID.

    Group có thể là:
    - Numeric ID: "123456789"
    - Group username: "my.group.name"
    - URL: "https://www.facebook.com/groups/123456789"
    """
    group_id = group_id.strip()

    # Extract từ URL
    match = re.search(r'facebook\.com/groups/([^/?&\s]+)', group_id)
    if match:
        group_id = match.group(1)

    if not group_id:
        return False, "Group ID không được để trống", None

    if len(group_id) > 255:
        return False, "Group ID quá dài", None

    if re.match(r'^[a-zA-Z0-9._\-]+$', group_id):
        return True, "✅ Group ID hợp lệ", group_id

    return False, "Group ID không hợp lệ", None


# ─── TikTok Validators ─────────────────────────────────────────

def validate_tiktok_username(username: str) -> Tuple[bool, str, Optional[str]]:
    """
    Validate TikTok username.

    TikTok username rules:
    - Bắt đầu bằng @ (optional khi nhập)
    - Chỉ chứa: chữ, số, dấu chấm, gạch dưới
    - Dài 2-24 ký tự (không tính @)
    - Không bắt đầu bằng dấu chấm

    Regex: ^[a-zA-Z0-9._]{2,24}$
    """
    username = username.strip()

    # Extract từ URL TikTok
    url_match = re.search(r'tiktok\.com/@([^/?&\s]+)', username)
    if url_match:
        username = url_match.group(1)

    # Bỏ @ ở đầu
    username = username.lstrip("@")

    if not username:
        return False, "Username không được để trống", None

    if len(username) < 2:
        return False, "Username TikTok tối thiểu 2 ký tự", None

    if len(username) > 24:
        return False, "Username TikTok tối đa 24 ký tự", None

    if username.startswith("."):
        return False, "Username không được bắt đầu bằng dấu chấm", None

    if not re.match(r'^[a-zA-Z0-9._]+$', username):
        return False, "Username TikTok chỉ chứa: chữ cái, số, dấu chấm, gạch dưới", None

    return True, "✅ Username hợp lệ", username


# ─── Instagram Validators ──────────────────────────────────────

def validate_instagram_username(username: str) -> Tuple[bool, str, Optional[str]]:
    """
    Validate Instagram username.

    Instagram username rules:
    - Chỉ chứa: chữ, số, dấu chấm, gạch dưới
    - Dài 1-30 ký tự
    - Không bắt đầu hoặc kết thúc bằng dấu chấm
    - Không có 2 dấu chấm liên tiếp

    Regex: chữ cái, số, dấu chấm, gạch dưới, 1-30 ký tự
    """
    username = username.strip()

    # Extract từ URL Instagram
    url_match = re.search(r'instagram\.com/([^/?&\s]+)', username)
    if url_match:
        username = url_match.group(1).rstrip("/")

    username = username.lstrip("@")

    if not username:
        return False, "Username không được để trống", None

    if len(username) > 30:
        return False, "Username Instagram tối đa 30 ký tự", None

    if username.startswith(".") or username.endswith("."):
        return False, "Username không được bắt đầu hoặc kết thúc bằng dấu chấm", None

    if ".." in username:
        return False, "Username không được có 2 dấu chấm liên tiếp", None

    if not re.match(r'^[a-zA-Z0-9._]+$', username):
        return False, "Username Instagram chỉ chứa: chữ cái, số, dấu chấm, gạch dưới", None

    return True, "✅ Username hợp lệ", username


# ─── Platform Dispatcher ───────────────────────────────────────

def validate_uid(uid: str, platform: str, uid_type: str = "profile") -> Tuple[bool, str, Optional[str]]:
    """
    Validate UID theo platform và type.
    Dispatcher function: chọn validator phù hợp.

    Args:
        uid: Input từ user
        platform: "facebook" / "tiktok" / "instagram"
        uid_type: "profile" / "group" / "post" / "video" / "account"

    Returns:
        (is_valid, message, cleaned_uid)
    """
    validators = {
        ("facebook", "profile"): validate_facebook_uid,
        ("facebook", "page"):    validate_facebook_uid,
        ("facebook", "group"):   validate_facebook_group_id,
        ("facebook", "post"):    validate_facebook_uid,  # Post dùng chung
        ("facebook", "video"):   validate_facebook_uid,
        ("tiktok", "account"):   validate_tiktok_username,
        ("instagram", "account"):validate_instagram_username,
    }

    validator_func = validators.get((platform, uid_type))

    if validator_func is None:
        # Fallback: validate cơ bản
        if not uid.strip():
            return False, "UID không được để trống", None
        return True, "✅ OK", uid.strip()

    return validator_func(uid)


# ─── Helpers ───────────────────────────────────────────────────

def sanitize_note(note: Optional[str], max_length: int = 500) -> Optional[str]:
    """
    Làm sạch ghi chú từ user:
    - Bỏ khoảng trắng thừa
    - Giới hạn độ dài
    - Bỏ ký tự đặc biệt nguy hiểm (HTML injection)
    """
    if not note:
        return None

    note = note.strip()

    if not note:
        return None

    # Bỏ HTML tags cơ bản (phòng trường hợp render HTML)
    note = re.sub(r'<[^>]+>', '', note)

    # Giới hạn độ dài
    if len(note) > max_length:
        note = note[:max_length] + "..."

    return note


def sanitize_category(category: Optional[str], max_length: int = 100) -> Optional[str]:
    """Làm sạch category name."""
    if not category:
        return None

    category = category.strip()
    category = re.sub(r'[<>&"\']', '', category)  # Bỏ HTML special chars

    if len(category) > max_length:
        category = category[:max_length]

    return category or None
