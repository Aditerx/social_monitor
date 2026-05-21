# 🤖 Social Monitor Bot

Hệ thống theo dõi trạng thái tài khoản mạng xã hội qua Telegram Bot + Web Dashboard.

---

## 📁 Cấu trúc Project

```
social_monitor/
│
├── bot/                        # Telegram Bot module
│   ├── handlers/               # Command & callback handlers
│   │   ├── start.py            # /start, /help, main menu
│   │   ├── facebook.py         # Facebook commands + FSM add flow
│   │   └── admin.py            # Admin commands
│   ├── keyboards/              # Inline & Reply keyboards
│   │   └── main_menu.py        # Tất cả keyboard layouts
│   ├── middlewares/
│   │   └── auth.py             # Decorators: require_admin, rate_limit
│   ├── states/
│   │   └── add_uid.py          # FSM state constants
│   └── main.py                 # Bot entry point
│
├── dashboard/                  # Web Dashboard module
│   ├── app.py                  # FastAPI app + routes
│   └── templates/              # Jinja2 HTML templates
│       ├── base.html           # Layout chung + sidebar
│       ├── login.html          # Trang đăng nhập
│       ├── dashboard.html      # Dashboard chính + charts
│       └── uids.html           # Bảng quản lý UID
│
├── database/
│   ├── models.py               # SQLAlchemy ORM models
│   └── connection.py           # DB engine + session factory
│
├── services/                   # Business logic layer
│   ├── uid_service.py          # CRUD UID + statistics
│   ├── facebook_service.py     # Check Facebook status
│   ├── social_services.py      # Check TikTok + Instagram
│   └── notifier.py             # Gửi Telegram alerts
│
├── schedulers/
│   └── checker.py              # APScheduler periodic jobs
│
├── config/
│   └── settings.py             # Pydantic Settings từ .env
│
├── utils/
│   └── logger.py               # Loguru setup
│
├── logs/                       # Log files (tự tạo)
├── run.py                      # Entry point chính
├── requirements.txt
├── Dockerfile
├── docker-compose.yml
├── nginx.conf
└── .env.example
```

---

## 🚀 Hướng dẫn Setup

### 1️⃣ Setup Local (Windows / macOS / Linux)

```bash
# Bước 1: Clone hoặc tạo project
cd social_monitor

# Bước 2: Tạo virtual environment
python -m venv venv

# Windows:
venv\Scripts\activate

# macOS/Linux:
source venv/bin/activate

# Bước 3: Cài dependencies
pip install -r requirements.txt

# Bước 4: Cấu hình môi trường
cp .env.example .env
# Mở file .env và điền:
# TELEGRAM_BOT_TOKEN=your_token_here
# ADMIN_TELEGRAM_IDS=your_telegram_id
# SECRET_KEY=random_secret_string

# Bước 5: Chạy
python run.py
```

**Lấy Telegram Bot Token:**
1. Nhắn tin `@BotFather` trên Telegram
2. Gửi `/newbot` → đặt tên → lấy token

**Lấy Telegram User ID:**
1. Nhắn tin `@userinfobot`
2. Bot sẽ trả về ID của bạn

---

### 2️⃣ Setup Ubuntu VPS

```bash
# Bước 1: Cập nhật hệ thống
sudo apt update && sudo apt upgrade -y

# Bước 2: Cài Python 3.11+
sudo apt install -y python3.11 python3.11-venv python3-pip

# Bước 3: Cài Git
sudo apt install -y git

# Bước 4: Clone project
git clone <your-repo-url> /opt/social_monitor
cd /opt/social_monitor

# Bước 5: Setup virtual environment
python3.11 -m venv venv
source venv/bin/activate
pip install -r requirements.txt

# Bước 6: Cấu hình
cp .env.example .env
nano .env  # Điền thông tin thật

# Bước 7: Test chạy thử
python run.py
# Ctrl+C để dừng

# Bước 8: Tạo systemd service (auto-start)
sudo nano /etc/systemd/system/social-monitor.service
```

**Nội dung file service:**
```ini
[Unit]
Description=Social Monitor Bot
After=network.target

[Service]
Type=simple
User=ubuntu
WorkingDirectory=/opt/social_monitor
Environment=PATH=/opt/social_monitor/venv/bin
ExecStart=/opt/social_monitor/venv/bin/python run.py
Restart=always
RestartSec=10

[Install]
WantedBy=multi-user.target
```

```bash
# Kích hoạt service
sudo systemctl daemon-reload
sudo systemctl enable social-monitor
sudo systemctl start social-monitor

# Kiểm tra trạng thái
sudo systemctl status social-monitor

# Xem logs
journalctl -u social-monitor -f
```

---

### 3️⃣ Deploy với Docker

```bash
# Bước 1: Cài Docker
curl -fsSL https://get.docker.com | sh
sudo usermod -aG docker $USER

# Bước 2: Cài Docker Compose
sudo apt install -y docker-compose-plugin

# Bước 3: Cấu hình .env
cp .env.example .env
nano .env

# Bước 4: Build và chạy
docker compose up -d --build

# Kiểm tra logs
docker compose logs -f

# Dừng
docker compose down

# Restart một service
docker compose restart app
```

---

### 4️⃣ Cài SSL với Let's Encrypt

```bash
# Bước 1: Cài Certbot
sudo apt install -y certbot

# Bước 2: Lấy certificate (thay your-domain.com)
sudo certbot certonly --standalone -d your-domain.com

# Certificates được lưu tại:
# /etc/letsencrypt/live/your-domain.com/fullchain.pem
# /etc/letsencrypt/live/your-domain.com/privkey.pem

# Bước 3: Tạo thư mục ssl trong project
mkdir ssl
sudo cp /etc/letsencrypt/live/your-domain.com/fullchain.pem ssl/
sudo cp /etc/letsencrypt/live/your-domain.com/privkey.pem ssl/

# Bước 4: Auto-renew certificate (cron job)
echo "0 12 * * * /usr/bin/certbot renew --quiet" | sudo crontab -
```

---

### 5️⃣ Backup Database

```bash
# SQLite backup
cp social_monitor.db "backup_$(date +%Y%m%d_%H%M%S).db"

# PostgreSQL backup (Docker)
docker exec social_monitor_db pg_dump -U monitor_user monitor_db > "backup_$(date +%Y%m%d).sql"

# Tự động backup hàng ngày (cron)
echo "0 2 * * * cd /opt/social_monitor && cp social_monitor.db backups/backup_\$(date +\%Y\%m\%d).db" | crontab -
```

---

## 🌊 Flow Xử Lý Chi Tiết

### Flow 1: User thêm UID
```
User: /add
  ↓
Bot: Hiển thị chọn platform (keyboard)
  ↓
User: Chọn "📘 Facebook"
  ↓
FSM State: CHOOSING_PLATFORM → ENTERING_UID
  ↓
Bot: "Nhập UID hoặc username"
  ↓
User: "100044"
  ↓
FSM State: ENTERING_UID → ENTERING_TYPE
  ↓
Bot: "Chọn loại: Profile/Group/Post/Video"
  ↓
User: Chọn "Profile"
  ↓
FSM State: ENTERING_TYPE → ENTERING_NOTE
  ↓
Bot: "Nhập ghi chú (hoặc /skip)"
  ↓
User: "John Doe account"
  ↓
FSM State: ENTERING_NOTE → CONFIRMING
  ↓
Bot: Hiển thị confirm với tất cả thông tin
  ↓
User: "✅ Xác nhận"
  ↓
uid_service.add_uid() → lưu DB
  ↓
Bot: "✅ Đã thêm UID 100044 vào danh sách"
  ↓
FSM State: CONFIRMING → END
```

### Flow 2: Scheduler tự động check
```
APScheduler trigger (mỗi 5 phút)
  ↓
checker_scheduler.check_all_uids()
  ↓
Lấy tất cả UID từ DB
  ↓
asyncio.gather(*tasks) - chạy song song
  ↓
Mỗi UID: _dispatch_check() → facebook/tiktok/instagram_service
  ↓
HTTP request đến URL public
  ↓
Parse response → CheckResult (status, username, verified)
  ↓
So sánh với DB: có thay đổi?
  ↓ Có thay đổi
uid_service.update_status() → cập nhật DB
  ↓
notifier.notify_*() → gửi Telegram alert cho admin
  ↓ Không thay đổi
Tiếp tục UID tiếp theo
```

---

## 🔧 Lệnh Bot

| Lệnh | Mô tả | Quyền |
|------|-------|-------|
| `/start` | Mở menu chính | Tất cả |
| `/add` | Thêm UID mới | Tất cả |
| `/list` | Danh sách UID | Tất cả |
| `/search <kw>` | Tìm kiếm | Tất cả |
| `/stats` | Thống kê | Admin |
| `/admin` | Menu admin | Admin |
| `/export` | Xuất CSV | Admin |
| `/check` | Force check | Admin |

---

## 🌐 Web Dashboard

**URL:** `http://localhost:8000` (local) hoặc `https://your-domain.com`

**Tính năng:**
- ✅ Đăng nhập bảo mật (JWT)
- ✅ Dashboard với biểu đồ và statistics cards
- ✅ Bảng UID với filter, search, pagination
- ✅ Xóa UID qua AJAX (không reload trang)
- ✅ Export CSV
- ✅ Realtime refresh mỗi 30 giây
- ✅ Responsive (mobile-friendly)

---

## 📦 Tech Stack

| Thành phần | Thư viện | Lý do chọn |
|------------|----------|------------|
| Telegram Bot | python-telegram-bot v20 | Async, documentation tốt |
| Web Framework | FastAPI | Async native, type hints |
| Template Engine | Jinja2 | Tích hợp tốt với FastAPI |
| Database ORM | SQLAlchemy 2.0 | Hỗ trợ async, multi-DB |
| Scheduler | APScheduler | Nhẹ, không cần Redis |
| HTTP Client | httpx | Async, tương tự requests |
| Logging | loguru | Đơn giản, đẹp, rotate |
| Auth | python-jose + passlib | JWT + bcrypt standard |
| Deploy | Docker + Nginx | Industry standard |

---

## ⚠️ Lưu ý Quan Trọng

1. **Mục đích học tập:** Code sử dụng public URL checking hợp lệ.
2. **Rate limiting:** Có Semaphore giới hạn concurrent requests để không bị block.
3. **Error handling:** Tất cả network calls có try/catch và retry logic.
4. **Không bypass:** Không sử dụng kỹ thuật bypass bất hợp pháp.
5. **Production:** Đổi `DATABASE_URL` sang PostgreSQL và cài SSL.
