# ============================================================
# dashboard/app.py - Web Dashboard với FastAPI
# ============================================================
#
# GIẢI THÍCH FASTAPI:
#
# FastAPI là framework web async hiện đại cho Python.
# So sánh với Flask:
#   Flask: Synchronous, đơn giản, phổ biến lâu đời
#   FastAPI: Async, type hints, tự động API docs, nhanh hơn
#
# GIẢI THÍCH JINJA2 TEMPLATES:
# FastAPI dùng Jinja2 để render HTML server-side.
# Jinja2 syntax trong HTML:
#   {{ variable }}        → hiển thị biến
#   {% if condition %}    → điều kiện
#   {% for item in list %}→ vòng lặp
#   {% block content %}   → template inheritance
#
# AUTHENTICATION FLOW (JWT):
# 1. User POST /login với username/password
# 2. Server verify → tạo JWT token
# 3. Client lưu token trong cookie
# 4. Mỗi request sau đó gửi kèm token
# 5. Server verify token → cho phép truy cập
#
# JWT (JSON Web Token):
# Header.Payload.Signature
# - Header: thuật toán hash
# - Payload: data (user_id, role, expiry)
# - Signature: chữ ký để verify tính toàn vẹn
# ============================================================

from fastapi import FastAPI, Request, Depends, HTTPException, status, Form
from fastapi.responses import HTMLResponse, RedirectResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.ext.asyncio import AsyncSession
from pathlib import Path
from datetime import datetime, timedelta
from typing import Optional
import math

from jose import JWTError, jwt
from passlib.context import CryptContext
from loguru import logger

from database.connection import get_db, init_db
from database.models import UID, StatusLog
from services.uid_service import uid_service
from config.settings import settings
from sqlalchemy import select, func


# ─── Khởi tạo FastAPI App ─────────────────────────────────────
app = FastAPI(
    title="Social Monitor Dashboard",
    description="Web dashboard quản lý UID mạng xã hội",
    version="1.0.0",
    # Tắt docs trên production để bảo mật
    docs_url="/api/docs" if not settings.is_production else None,
    redoc_url=None,
)

# ─── Cấu hình Templates ───────────────────────────────────────
# Thư mục chứa file HTML template
BASE_DIR = Path(__file__).parent
templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))

# ─── Static Files ─────────────────────────────────────────────
# CSS, JS, images
static_dir = BASE_DIR / "static"
static_dir.mkdir(exist_ok=True)
app.mount("/static", StaticFiles(directory=str(static_dir)), name="static")

# ─── Password Hashing ─────────────────────────────────────────
# CryptContext: quản lý nhiều thuật toán hash
# bcrypt: thuật toán hash password an toàn nhất hiện tại
pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")


# ══════════════════════════════════════════════════════════════
# AUTHENTICATION UTILITIES
# ══════════════════════════════════════════════════════════════

def verify_password(plain_password: str, hashed_password: str) -> bool:
    """So sánh plain password với hash đã lưu."""
    return pwd_context.verify(plain_password, hashed_password)


def get_password_hash(password: str) -> str:
    """Hash password trước khi lưu vào DB."""
    return pwd_context.hash(password)


def create_access_token(data: dict, expires_delta: timedelta = None) -> str:
    """
    Tạo JWT token.

    GIẢI THÍCH JWT:
    to_encode = {"sub": "admin", "exp": <timestamp>}
    jwt.encode(to_encode, SECRET_KEY, algorithm="HS256")
    → "eyJhbGc..." (base64 encoded string)

    Khi cần verify:
    jwt.decode(token, SECRET_KEY, algorithms=["HS256"])
    → trả về dict ban đầu hoặc raise exception nếu invalid/expired
    """
    to_encode = data.copy()

    # Set thời gian hết hạn
    if expires_delta:
        expire = datetime.utcnow() + expires_delta
    else:
        expire = datetime.utcnow() + timedelta(hours=8)  # Mặc định 8 giờ

    to_encode.update({"exp": expire})

    return jwt.encode(to_encode, settings.secret_key, algorithm="HS256")


def get_current_admin(request: Request) -> Optional[str]:
    """
    Lấy thông tin admin từ cookie.

    Dùng làm dependency trong FastAPI route.
    Nếu không có token hoặc token invalid → return None.

    GIẢI THÍCH Dependency trong FastAPI:
    Khi route khai báo: current_user = Depends(get_current_admin)
    FastAPI tự động:
    1. Gọi get_current_admin(request)
    2. Inject kết quả vào tham số current_user
    3. Nếu raise HTTPException → trả về error ngay
    """
    token = request.cookies.get("access_token")
    if not token:
        return None

    try:
        payload = jwt.decode(token, settings.secret_key, algorithms=["HS256"])
        username: str = payload.get("sub")
        return username
    except JWTError:
        return None


def require_login(request: Request) -> str:
    """
    Dependency đảm bảo user đã đăng nhập.
    Nếu chưa đăng nhập → redirect về trang login.

    Raise HTTPException với redirect thay vì return response
    vì FastAPI dependencies không thể return Response trực tiếp.
    """
    user = get_current_admin(request)
    if not user:
        raise HTTPException(
            status_code=status.HTTP_302_FOUND,
            headers={"Location": "/login"},
        )
    return user


# ══════════════════════════════════════════════════════════════
# LIFECYCLE EVENTS
# ══════════════════════════════════════════════════════════════

@app.on_event("startup")
async def startup_event():
    """Chạy khi FastAPI khởi động."""
    # await init_db()
    logger.info("🌐 Dashboard đã khởi động")


# ══════════════════════════════════════════════════════════════
# ROUTES - AUTHENTICATION
# ══════════════════════════════════════════════════════════════

@app.get("/login", response_class=HTMLResponse)
async def login_page(request: Request):
    """Trang đăng nhập."""
    # Nếu đã login → redirect về dashboard
    if get_current_admin(request):
        return RedirectResponse(url="/", status_code=302)

    return templates.TemplateResponse(
        "login.html",
        {"request": request, "error": None}
    )


@app.post("/login")
async def login_submit(
    request: Request,
    username: str = Form(...),   # Form(...) = required form field
    password: str = Form(...),
):
    """
    Xử lý đăng nhập.

    Form(...): FastAPI tự parse form data từ POST request.
    Dấu ... = required (không có default value).

    FLOW:
    1. Nhận username + password từ form
    2. Verify với config (hoặc DB trong production)
    3. Tạo JWT token
    4. Lưu token vào cookie
    5. Redirect về dashboard
    """
    # Verify credentials
    # Trong production: query từ DB, so sánh hash
    is_valid = (
        username == settings.admin_username and
        password == settings.admin_password
    )

    if not is_valid:
        logger.warning(f"⛔ Đăng nhập thất bại: username={username}")
        return templates.TemplateResponse(
            "login.html",
            {
                "request": request,
                "error": "Sai tên đăng nhập hoặc mật khẩu!"
            }
        )

    # Tạo JWT token
    token = create_access_token(
        data={"sub": username},
        expires_delta=timedelta(hours=8)
    )

    # Redirect về dashboard + lưu token vào cookie
    response = RedirectResponse(url="/", status_code=302)
    response.set_cookie(
        key="access_token",
        value=token,
        httponly=True,      # Không cho JavaScript đọc (bảo mật XSS)
        secure=settings.is_production,  # HTTPS only trên production
        max_age=8 * 3600,   # Cookie hết hạn sau 8 giờ
    )

    logger.info(f"✅ Admin {username} đã đăng nhập")
    return response


@app.get("/logout")
async def logout():
    """Đăng xuất: xóa cookie."""
    response = RedirectResponse(url="/login", status_code=302)
    response.delete_cookie("access_token")
    return response


# ══════════════════════════════════════════════════════════════
# ROUTES - DASHBOARD
# ══════════════════════════════════════════════════════════════

@app.get("/", response_class=HTMLResponse)
async def dashboard(
    request: Request,
    current_user: str = Depends(require_login),
    db: AsyncSession = Depends(get_db),
):
    """
    Trang dashboard chính.

    Depends(require_login): FastAPI inject → kiểm tra auth
    Depends(get_db): FastAPI inject → tạo DB session
    """
    stats = await uid_service.get_statistics(db)

    # Lấy 10 UID mới thêm gần nhất
    recent_uids, _ = await uid_service.list_uids(db=db, page=1, page_size=10)

    # Lấy 10 log thay đổi gần nhất
    log_result = await db.execute(
        select(StatusLog)
        .order_by(StatusLog.checked_at.desc())
        .limit(10)
    )
    recent_logs = log_result.scalars().all()

    return templates.TemplateResponse(
        "dashboard.html",
        {
            "request": request,
            "current_user": current_user,
            "stats": stats,
            "recent_uids": recent_uids,
            "recent_logs": recent_logs,
            "page_title": "Dashboard",
        }
    )


@app.get("/uids", response_class=HTMLResponse)
async def uids_page(
    request: Request,
    current_user: str = Depends(require_login),
    db: AsyncSession = Depends(get_db),
    platform: Optional[str] = None,
    status: Optional[str] = None,
    search: Optional[str] = None,
    page: int = 1,
    page_size: int = 20,
):
    """
    Trang quản lý UID với filter, search, pagination.

    Query parameters (từ URL):
    /uids?platform=facebook&status=live&page=2
    FastAPI tự động parse từ URL.
    """
    uids, total = await uid_service.list_uids(
        db=db,
        platform=platform,
        status=status,
        search=search,
        page=page,
        page_size=page_size,
    )

    total_pages = math.ceil(total / page_size) if total > 0 else 1

    return templates.TemplateResponse(
        "uids.html",
        {
            "request": request,
            "current_user": current_user,
            "uids": uids,
            "total": total,
            "page": page,
            "total_pages": total_pages,
            "page_size": page_size,
            "platform_filter": platform,
            "status_filter": status,
            "search_query": search,
            "page_title": "Quản lý UID",
        }
    )


# ══════════════════════════════════════════════════════════════
# ROUTES - API (JSON, dùng cho AJAX/Realtime)
# ══════════════════════════════════════════════════════════════

@app.get("/api/stats")
async def api_stats(
    request: Request,
    current_user: str = Depends(require_login),
    db: AsyncSession = Depends(get_db),
):
    """
    API endpoint trả về thống kê dạng JSON.
    Dùng cho realtime update bằng JavaScript fetch/AJAX.
    """
    stats = await uid_service.get_statistics(db)
    return JSONResponse(content=stats)


@app.get("/api/uids")
async def api_list_uids(
    request: Request,
    current_user: str = Depends(require_login),
    db: AsyncSession = Depends(get_db),
    platform: Optional[str] = None,
    status: Optional[str] = None,
    search: Optional[str] = None,
    page: int = 1,
    page_size: int = 20,
):
    """API endpoint lấy danh sách UID dạng JSON."""
    uids, total = await uid_service.list_uids(
        db=db, platform=platform, status=status,
        search=search, page=page, page_size=page_size,
    )

    return {
        "total": total,
        "page": page,
        "page_size": page_size,
        "data": [
            {
                "id": u.id,
                "uid": u.uid,
                "platform": u.platform,
                "type": u.type,
                "status": u.status,
                "username": u.username,
                "display_name": u.display_name,
                "is_verified": u.is_verified,
                "category": u.category,
                "note": u.note,
                "last_checked_at": u.last_checked_at.isoformat() if u.last_checked_at else None,
                "created_at": u.created_at.isoformat(),
            }
            for u in uids
        ]
    }


@app.delete("/api/uids/{uid_id}")
async def api_delete_uid(
    uid_id: int,
    request: Request,
    current_user: str = Depends(require_login),
    db: AsyncSession = Depends(get_db),
):
    """API endpoint xóa UID."""
    success, message = await uid_service.delete_uid(db=db, uid_id=uid_id)
    if not success:
        raise HTTPException(status_code=404, detail=message)
    return {"success": True, "message": message}
