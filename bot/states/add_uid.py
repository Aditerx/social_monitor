# ============================================================
# bot/states/add_uid.py - FSM States cho flow thêm UID
# ============================================================
#
# GIẢI THÍCH FSM (Finite State Machine - Máy trạng thái hữu hạn):
#
# Vấn đề: Bot cần thu thập NHIỀU thông tin từ user theo từng bước
# Ví dụ flow thêm UID:
#   Bước 1: Hỏi platform (Facebook/TikTok/Instagram)
#   Bước 2: Hỏi UID/username
#   Bước 3: Hỏi loại (profile/group/...)
#   Bước 4: Hỏi ghi chú (optional)
#   Bước 5: Xác nhận → lưu vào DB
#
# FSM giải quyết bằng cách:
#   - Mỗi bước = 1 "state"
#   - Bot biết user đang ở bước nào → hỏi đúng câu
#   - User trả lời → chuyển sang state tiếp theo
#
# TRONG python-telegram-bot:
#   ConversationHandler quản lý FSM
#   States = dict ánh xạ state → list handlers
#
# FLOW:
#   /add → CHOOSING_PLATFORM
#         ↓ user chọn platform
#   ENTERING_UID
#         ↓ user nhập UID
#   ENTERING_TYPE
#         ↓ user chọn type
#   ENTERING_NOTE
#         ↓ user nhập note (hoặc skip)
#   CONFIRMING
#         ↓ user confirm
#   END (lưu DB, gửi thông báo)
# ============================================================

# Định nghĩa các state constants (số nguyên)
# python-telegram-bot dùng số nguyên để identify states
(
    CHOOSING_PLATFORM,   # 0: Đang chọn platform
    ENTERING_UID,        # 1: Đang nhập UID
    ENTERING_TYPE,       # 2: Đang chọn type
    ENTERING_NOTE,       # 3: Đang nhập ghi chú
    CONFIRMING,          # 4: Đang xác nhận
) = range(5)

# State đặc biệt: kết thúc conversation
from telegram.ext import ConversationHandler
END = ConversationHandler.END
