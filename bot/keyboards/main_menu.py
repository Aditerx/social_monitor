# ============================================================
# bot/keyboards/main_menu.py - Keyboard layouts cho Telegram Bot
# ============================================================
#
# GIẢI THÍCH 2 LOẠI KEYBOARD:
#
# 1. InlineKeyboardMarkup (Inline Keyboard):
#    - Nút xuất hiện DƯỚI message
#    - Click → gửi callback_query (không hiện trong chat)
#    - Nút có thể có URL, callback data, switch inline...
#    - Tốt cho: menu trong message, confirm/cancel, navigation
#
#    [📘 Facebook] [🎥 TikTok]
#    [📸 Instagram] [📊 Stats]
#
# 2. ReplyKeyboardMarkup (Reply Keyboard):
#    - Nút xuất hiện THAY keyboard điện thoại
#    - Click → gửi message với nội dung button
#    - Persistent: luôn hiển thị cho đến khi remove
#    - Tốt cho: input options, quick actions
#
#    ┌─────────────────────┐
#    │ 📘 Facebook  🎥 TikTok│
#    │ 📸 Instagram 📊 Stats │
#    └─────────────────────┘
#
# GIẢI THÍCH CALLBACK_DATA:
# callback_data là string gửi về server khi user click inline button.
# Format: "action:param1:param2"
# Ví dụ: "facebook:list:1" = hiển thị danh sách facebook trang 1
# Giới hạn: tối đa 64 bytes!
# ============================================================

from telegram import InlineKeyboardMarkup, InlineKeyboardButton, ReplyKeyboardMarkup, KeyboardButton
from typing import List, Optional
from services.check_result import display_status_icon


# ─── Main Menu Keyboard ────────────────────────────────────────
def get_main_menu_keyboard() -> InlineKeyboardMarkup:
    """
    Tạo inline keyboard cho main menu.
    
    Layout:
    [📘 Facebook]  [🎥 TikTok]
    [📸 Instagram] [📊 Thống kê]
    [🔍 Tìm kiếm]  [⚙️ Admin]
    [❓ Trợ giúp]
    
    InlineKeyboardButton nhận:
    - text: Text hiển thị trên nút
    - callback_data: Data gửi về khi click (max 64 bytes)
    
    InlineKeyboardMarkup nhận list of list:
    - Mỗi inner list = 1 hàng nút
    - Tự động sắp xếp theo hàng
    """
    
    keyboard = [
        # Hàng 1: Platforms
        [
            InlineKeyboardButton("📘 Facebook", callback_data="menu:facebook"),
            InlineKeyboardButton("🎥 TikTok", callback_data="menu:tiktok"),
        ],
        # Hàng 2:
        [
            InlineKeyboardButton("📸 Instagram", callback_data="menu:instagram"),
            InlineKeyboardButton("📊 Thống kê", callback_data="menu:stats"),
        ],
        # Hàng 3:
        [
            InlineKeyboardButton("🔍 Tìm kiếm", callback_data="menu:search"),
            InlineKeyboardButton("⚙️ Admin", callback_data="menu:admin"),
        ],
        # Hàng 4:
        [
            InlineKeyboardButton("❓ Trợ giúp", callback_data="menu:help"),
        ],
    ]
    
    return InlineKeyboardMarkup(keyboard)


def get_platform_menu_keyboard(platform: str) -> InlineKeyboardMarkup:
    """
    Tạo keyboard cho menu của 1 platform cụ thể.
    
    Args:
        platform: "facebook" / "tiktok" / "instagram"
    
    Layout:
    [📋 Danh sách]  [➕ Thêm UID]
    [🔍 Tìm kiếm]  [📊 Thống kê]
    [🔙 Quay lại]
    """
    
    platform_icons = {
        "facebook": "📘",
        "tiktok": "🎥",
        "instagram": "📸",
    }
    icon = platform_icons.get(platform, "🔗")
    
    keyboard = [
        [
            InlineKeyboardButton(f"📋 Danh sách", callback_data=f"{platform}:list:1"),
            InlineKeyboardButton(f"➕ Thêm UID", callback_data=f"{platform}:add"),
        ],
        [
            InlineKeyboardButton(f"🟢 LIVE", callback_data=f"{platform}:filter:live"),
            InlineKeyboardButton(f"🔴 DIE", callback_data=f"{platform}:filter:die"),
        ],
        [
            InlineKeyboardButton(f"🔍 Tìm kiếm", callback_data=f"{platform}:search"),
        ],
        [
            InlineKeyboardButton("🔙 Quay lại", callback_data="menu:main"),
        ],
    ]
    
    return InlineKeyboardMarkup(keyboard)


def get_uid_list_keyboard(
    uids: list,           # Danh sách UID objects
    platform: str,
    current_page: int,
    total_pages: int,
    status_filter: Optional[str] = None,
) -> InlineKeyboardMarkup:
    """
    Tạo keyboard danh sách UID với pagination.
    
    GIẢI THÍCH PAGINATION TRONG TELEGRAM BOT:
    
    Không có scroll, nên phải dùng nút "Trang trước/Trang sau".
    Mỗi trang hiển thị tối đa 10 UID.
    
    Layout:
    [🟢 john.doe (live)]
    [🔴 jane.smith (die)]
    ...
    [◀️ Trang 1/5 ▶️]
    [🔙 Quay lại]
    
    callback_data format: "platform:uid_detail:{uid_id}"
    """
    
    keyboard = []
    
    # ─── Các nút UID ──────────────────────────────────────────
    for uid_obj in uids:
        status_icon = display_status_icon(uid_obj.status)
        display = uid_obj.username or uid_obj.uid
        # Giới hạn độ dài text để không quá dài
        if len(display) > 20:
            display = display[:20] + "..."
        
        button_text = f"{status_icon} {display}"
        
        keyboard.append([
            InlineKeyboardButton(
                text=button_text,
                callback_data=f"{platform}:detail:{uid_obj.id}"
                # Format: platform:action:uid_id
            )
        ])
    
    # ─── Pagination buttons ────────────────────────────────────
    pagination_row = []
    
    # Nút "Trang trước" - chỉ hiện nếu không phải trang đầu
    if current_page > 1:
        filter_suffix = f":{status_filter}" if status_filter else ""
        action = "filter" if status_filter else "list"
        pagination_row.append(
            InlineKeyboardButton(
                "◀️",
                callback_data=(
                    f"{platform}:{action}:{status_filter}:{current_page - 1}"
                    if status_filter else f"{platform}:list:{current_page - 1}"
                )
            )
        )
    
    # Hiển thị số trang
    pagination_row.append(
        InlineKeyboardButton(
            f"📄 {current_page}/{total_pages}",
            callback_data="noop"  # Nút không làm gì
        )
    )
    
    # Nút "Trang sau" - chỉ hiện nếu không phải trang cuối
    if current_page < total_pages:
        filter_suffix = f":{status_filter}" if status_filter else ""
        action = "filter" if status_filter else "list"
        pagination_row.append(
            InlineKeyboardButton(
                "▶️",
                callback_data=(
                    f"{platform}:{action}:{status_filter}:{current_page + 1}"
                    if status_filter else f"{platform}:list:{current_page + 1}"
                )
            )
        )
    
    if pagination_row:
        keyboard.append(pagination_row)
    
    # Nút quay lại
    keyboard.append([
        InlineKeyboardButton("🔙 Quay lại", callback_data=f"menu:{platform}"),
    ])
    
    return InlineKeyboardMarkup(keyboard)


def get_uid_detail_keyboard(uid_id: int, platform: str) -> InlineKeyboardMarkup:
    """
    Keyboard cho trang chi tiết 1 UID.
    
    Layout:
    [🔍 Kiểm tra ngay]
    [✏️ Sửa ghi chú]  [🗑️ Xóa]
    [🔙 Quay lại]
    """
    
    keyboard = [
        [
            InlineKeyboardButton(
                "🔍 Kiểm tra ngay",
                callback_data=f"{platform}:check:{uid_id}"
            ),
        ],
        [
            InlineKeyboardButton(
                "✏️ Sửa ghi chú",
                callback_data=f"{platform}:edit_note:{uid_id}"
            ),
            InlineKeyboardButton(
                "🗑️ Xóa",
                callback_data=f"{platform}:delete:{uid_id}"
            ),
        ],
        [
            InlineKeyboardButton(
                "🔙 Danh sách",
                callback_data=f"{platform}:list:1"
            ),
        ],
    ]
    
    return InlineKeyboardMarkup(keyboard)


def get_confirm_delete_keyboard(uid_id: int, platform: str) -> InlineKeyboardMarkup:
    """
    Keyboard xác nhận xóa UID.
    
    Bước bảo vệ: yêu cầu confirm trước khi xóa.
    Tránh xóa nhầm do fat finger.
    """
    
    keyboard = [
        [
            InlineKeyboardButton(
                "✅ Xác nhận xóa",
                callback_data=f"{platform}:confirm_delete:{uid_id}"
            ),
            InlineKeyboardButton(
                "❌ Hủy",
                callback_data=f"{platform}:detail:{uid_id}"
            ),
        ],
    ]
    
    return InlineKeyboardMarkup(keyboard)


def get_cancel_keyboard() -> InlineKeyboardMarkup:
    """Keyboard đơn giản chỉ có nút Hủy."""
    return InlineKeyboardMarkup([[
        InlineKeyboardButton("❌ Hủy", callback_data="menu:main")
    ]])


def get_admin_menu_keyboard() -> InlineKeyboardMarkup:
    """
    Keyboard cho menu Admin.
    Chỉ admin mới thấy menu này.
    """
    
    keyboard = [
        [
            InlineKeyboardButton("📊 Thống kê", callback_data="admin:stats"),
            InlineKeyboardButton("📤 Export CSV", callback_data="admin:export"),
        ],
        [
            InlineKeyboardButton("📥 Import CSV", callback_data="admin:import"),
            InlineKeyboardButton("🔄 Force Check", callback_data="admin:force_check"),
        ],
        [
            InlineKeyboardButton("📋 Logs", callback_data="admin:logs"),
            InlineKeyboardButton("⚙️ Cài đặt", callback_data="admin:settings"),
        ],
        [
            InlineKeyboardButton("🔙 Quay lại", callback_data="menu:main"),
        ],
    ]
    
    return InlineKeyboardMarkup(keyboard)
