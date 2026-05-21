# ============================================================
# services/facebook_service.py - Kiểm tra trạng thái Facebook
# ============================================================
#
# ⚠️ MỤC ĐÍCH HỌC TẬP:
# Code này mô phỏng logic monitoring hợp lệ.
# Sử dụng public URL của Facebook (không cần đăng nhập).
# Không dùng kỹ thuật bypass, không spam, không tấn công.
#
# CÁCH HOẠT ĐỘNG:
# Facebook public profile URL: https://www.facebook.com/{uid}
# Nếu UID tồn tại → trả về trang profile
# Nếu UID không tồn tại → redirect về trang "không tìm thấy"
#
# GIẢI THÍCH KỸ THUẬT HTTP CHECK:
#
# Bước 1: Gửi HTTP GET request đến URL Facebook
# Bước 2: Kiểm tra status code
#   - 200 = trang tồn tại (live)
#   - 404 = không tìm thấy (die)
#   - 302/301 = redirect (cần follow để biết đích)
# Bước 3: Parse HTML để lấy thêm info (username, tick xanh)
#
# GIỚI HẠN CỦA APPROACH NÀY:
# - Facebook có thể block request từ server (403 Forbidden)
# - HTML structure có thể thay đổi bất kỳ lúc nào
# - Không lấy được info private profile
# - Rate limiting nếu request quá nhiều
#
# GIẢI PHÁP PRODUCTION THỰC TẾ:
# - Dùng Facebook Graph API (cần access token)
# - Dùng proxy rotation để tránh rate limit
# - Implement retry với exponential backoff
# ============================================================

import httpx
import re
from typing import Optional, Dict, Any, Tuple
from urllib.parse import quote, urlparse, parse_qs
from loguru import logger

from config.settings import settings
from services.check_result import CheckResult as SharedCheckResult, STATUS_DIE, STATUS_ERROR, STATUS_LIVE, STATUS_UNKNOWN


# ─── Kết quả kiểm tra ─────────────────────────────────────────
class CheckResult:
    """
    Data class chứa kết quả kiểm tra 1 UID.
    
    Dùng class thay vì dict để:
    - Type hints rõ ràng
    - IDE autocomplete
    - Dễ validate
    """
    
    def __init__(
        self,
        uid: str,
        platform: str,
        status: str,            # "live" / "die" / "unknown"
        username: Optional[str] = None,
        display_name: Optional[str] = None,
        is_verified: bool = False,
        error: Optional[str] = None,
    ):
        self.uid = uid
        self.platform = platform
        self.status = status
        self.username = username
        self.display_name = display_name
        self.is_verified = is_verified
        self.error = error
    
    def __repr__(self) -> str:
        return f"<CheckResult uid={self.uid} status={self.status} username={self.username}>"


CheckResult = SharedCheckResult


class FacebookService:
    """
    Service kiểm tra trạng thái các đối tượng Facebook.
    
    Hỗ trợ kiểm tra:
    - Profile: https://www.facebook.com/{uid}
    - Group: https://www.facebook.com/groups/{gid}
    - Post: https://www.facebook.com/{uid}/posts/{post_id}
    - Video: https://www.facebook.com/watch/?v={video_id}
    
    GIẢI THÍCH ASYNC HTTP:
    Dùng httpx.AsyncClient thay vì requests vì:
    - requests là synchronous: mỗi request block toàn bộ app
    - httpx.AsyncClient: request không block, app tiếp tục xử lý việc khác
    
    Ví dụ: Kiểm tra 100 UID
    - Đồng bộ: 100 * 2s = 200 giây
    - Bất đồng bộ (async): ~5-10 giây (chạy song song)
    """
    
    # Headers giả lập browser để tránh bị block
    # Không phải để bypass, mà để HTTP request hợp lệ
    HEADERS = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/120.0.0.0 Safari/537.36"
        ),
        "Accept-Language": "vi-VN,vi;q=0.9,en;q=0.8",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Referer": "https://m.facebook.com/",
        "Connection": "keep-alive",
    }
    
    # Timeout: không chờ quá 10 giây
    TIMEOUT = 10.0
    
    async def check_profile(self, uid: str) -> CheckResult:
        """
        Kiểm tra trạng thái Facebook Profile.
        
        Args:
            uid: Facebook UID (số) hoặc username (chữ)
        
        Returns:
            CheckResult với status và thông tin profile
        
        CÁCH FACEBOOK UID HOẠT ĐỘNG:
        - Mỗi user có 1 UID số: ví dụ 100044
        - URL: facebook.com/100044 → redirect sang username
        - Nếu user xóa tài khoản → URL trả về 404 hoặc redirect
        """
        identifier = self._normalize_identifier(uid)
        urls = [
            f"https://mbasic.facebook.com/{quote(identifier, safe='')}",
            f"https://m.facebook.com/{quote(identifier, safe='')}",
            f"https://www.facebook.com/{quote(identifier, safe='')}",
        ]
        
        try:
            async with httpx.AsyncClient(
                headers=self.HEADERS,
                timeout=self.TIMEOUT,
                follow_redirects=True,  # Tự động follow redirect
            ) as client:
                
                response = None
                for url in urls:
                    response = await client.get(url)
                    logger.debug(
                        f"Facebook check {identifier}: HTTP {response.status_code}, URL={response.url}"
                    )
                    if response.status_code != 400:
                        break
                
                if response is None:
                    return CheckResult(
                        uid=identifier,
                        platform="facebook",
                        status=STATUS_ERROR,
                        error="No response"
                    )
                
                # ─── Phân tích response ───────────────────────
                if response.status_code == 200:
                    return await self._parse_profile_page(identifier, response.text, str(response.url))
                
                elif response.status_code == 404:
                    return CheckResult(uid=identifier, platform="facebook", status="die")
                
                elif response.status_code == 429:
                    # Rate limited - không nên retry ngay
                    logger.warning(f"⚠️ Facebook rate limit cho UID {uid}")
                    return CheckResult(
                        uid=identifier,
                        platform="facebook",
                        status=STATUS_ERROR,
                        error="Rate limited"
                    )
                
                else:
                    return CheckResult(
                        uid=identifier,
                        platform="facebook",
                        status="unknown",
                        error=f"HTTP {response.status_code}"
                    )
        
        except httpx.TimeoutException:
            logger.warning(f"⏱️ Timeout khi check Facebook UID {uid}")
            return CheckResult(
                uid=identifier,
                platform="facebook",
                status=STATUS_ERROR,
                error="Timeout"
            )
        
        except httpx.ConnectError as e:
            logger.error(f"❌ Lỗi kết nối khi check {uid}: {e}")
            return CheckResult(
                uid=identifier,
                platform="facebook",
                status=STATUS_ERROR,
                error=f"Connection error: {str(e)}"
            )
        
        except Exception as e:
            logger.error(f"❌ Lỗi không xác định khi check {uid}: {e}")
            return CheckResult(
                uid=identifier,
                platform="facebook",
                status=STATUS_ERROR,
                error=str(e)
            )
    
    async def _parse_profile_page(
        self,
        uid: str,
        html: str,
        final_url: str
    ) -> CheckResult:
        """
        Parse HTML của trang profile để lấy thông tin chi tiết.
        
        PRIVATE METHOD (tên bắt đầu bằng _):
        - Chỉ dùng nội bộ trong class này
        - Không gọi từ bên ngoài
        
        GIẢI THÍCH REGEX:
        Regex (Regular Expression) dùng để tìm pattern trong text.
        Ví dụ: r'"name":"([^"]+)"' tìm tất cả "name":"giá trị"
        
        CẢNH BÁO: HTML scraping dễ break khi Facebook đổi HTML.
        Production nên dùng Graph API.
        """
        
        # Kiểm tra URL cuối cùng (sau redirect)
        # Nếu redirect sang /login → có thể profile private
        # Nếu redirect sang /error hoặc 404 page → profile die
        
        reason = self._detect_page_state(uid, html, final_url)
        logger.debug(f"Facebook parse {uid}: final_url={final_url}, reason={reason}")
        if reason in {"checkpoint", "homepage_redirect"}:
            return CheckResult(
                uid=uid,
                platform="facebook",
                status=STATUS_UNKNOWN,
                error=reason,
                reason=reason,
                final_url=final_url,
            )
        if reason == "unavailable":
            return CheckResult(
                uid=uid,
                platform="facebook",
                status=STATUS_DIE,
                reason=reason,
                final_url=final_url,
            )
        
        if "login" in final_url.lower():
            # Yêu cầu đăng nhập → profile private hoặc bị giới hạn
            # Không thể xác định live/die → unknown
            return CheckResult(
                uid=uid,
                platform="facebook",
                status="unknown",
                error="Yêu cầu đăng nhập"
            )
        
        # Tìm dấu hiệu profile không tồn tại trong HTML
        not_found_patterns = [
            "The page you requested was not found",
            "content isn't available right now",
            "This content isn't available",
            "Trang bạn yêu cầu không tồn tại",
        ]
        
        html_lower = html.lower()
        for pattern in not_found_patterns:
            if pattern.lower() in html_lower:
                return CheckResult(uid=uid, platform="facebook", status="die")
        
        # Parse username từ URL cuối cùng
        username = self._extract_username_from_url(final_url, uid)
        
        # Parse tên hiển thị từ HTML (thử nhiều pattern)
        display_name = self._extract_display_name(html)
        
        # Kiểm tra tick xanh verified
        is_verified = self._check_verified(html)
        
        if reason != "profile_marker" and not display_name:
            return CheckResult(
                uid=uid,
                platform="facebook",
                status=STATUS_UNKNOWN,
                username=username,
                error="No public profile marker found",
                reason="no_profile_marker",
                final_url=final_url,
            )
        
        return CheckResult(
            uid=uid,
            platform="facebook",
            status=STATUS_LIVE,
            username=username,
            display_name=display_name,
            is_verified=is_verified,
            reason=reason,
            final_url=final_url,
        )
    
    def _extract_username_from_url(self, url: str, uid: str) -> Optional[str]:
        """
        Trích xuất username từ URL cuối cùng sau redirect.
        
        Ví dụ:
        - https://facebook.com/john.doe → "john.doe"
        - https://facebook.com/100044 → None (UID số, không có username)
        """
        # Bỏ trailing slash và query params
        clean_url = url.split("?")[0].rstrip("/")
        parts = clean_url.split("/")
        
        if parts:
            last_part = parts[-1]
            # Nếu last_part là số → đó là UID, không phải username
            if last_part and not last_part.isdigit() and last_part != "facebook.com":
                return last_part
        
        return None
    
    def _normalize_identifier(self, raw_uid: str) -> str:
        """Accept raw ids, usernames, or Facebook URLs and return the profile id."""
        value = raw_uid.strip()
        if value.startswith(("http://", "https://")):
            parsed = urlparse(value)
            path_parts = [part for part in parsed.path.split("/") if part]
            if parsed.path.endswith("profile.php"):
                profile_id = parse_qs(parsed.query).get("id", [None])[0]
                if profile_id:
                    return profile_id.strip()
            if "groups" in path_parts:
                group_index = path_parts.index("groups")
                if len(path_parts) > group_index + 1:
                    return path_parts[group_index + 1].strip()
            if path_parts:
                return path_parts[-1].strip()
        return value.lstrip("@").strip().strip("/")
    
    def _detect_page_state(self, uid: str, html: str, final_url: str) -> str:
        html_lower = html.lower()
        url_lower = final_url.lower().rstrip("/")
        
        if "/checkpoint/" in url_lower or "checkpoint" in html_lower:
            return "checkpoint"
        if url_lower in {"https://www.facebook.com", "https://m.facebook.com", "https://mbasic.facebook.com"}:
            return "homepage_redirect"
        
        unavailable_patterns = [
            "the page you requested was not found",
            "content isn't available right now",
            "this content isn't available",
            "this page isn't available",
            "trang này hiện không có",
        ]
        if any(pattern in html_lower for pattern in unavailable_patterns):
            return "unavailable"
        
        if "/login" in url_lower or "you must log in" in html_lower:
            return "login_wall"
        
        profile_markers = [
            "profile.php?id=",
            '"profile_owner"',
            '"profile_id"',
            'property="og:type" content="profile"',
            'og:title',
        ]
        if any(marker in html_lower for marker in profile_markers):
            return "profile_marker"
        
        normalized_uid = uid.lower()
        if normalized_uid and normalized_uid in url_lower and "facebook.com" in url_lower:
            return "profile_marker"
        
        return "unknown"
    
    def _extract_display_name(self, html: str) -> Optional[str]:
        """
        Trích xuất tên hiển thị từ HTML.
        Thử nhiều pattern khác nhau.
        """
        patterns = [
            r'"name"\s*:\s*"([^"]+)"',      # JSON trong HTML
            r'<title>([^|<]+)',              # Từ thẻ title
            r'og:title" content="([^"]+)"', # Open Graph meta tag
        ]
        
        for pattern in patterns:
            match = re.search(pattern, html)
            if match:
                name = match.group(1).strip()
                # Bỏ " - Facebook" ở cuối nếu có
                name = re.sub(r'\s*[-|]\s*Facebook.*$', '', name)
                if name and len(name) > 1:
                    return name
        
        return None
    
    def _check_verified(self, html: str) -> bool:
        """
        Kiểm tra tick xanh verified.
        Tìm các dấu hiệu trong HTML.
        """
        verified_patterns = [
            '"is_verified":true',
            '"verified":true',
            'aria-label="Verified Account"',
        ]
        
        for pattern in verified_patterns:
            if pattern in html:
                return True
        
        return False
    
    async def check_group(self, group_id: str) -> CheckResult:
        """
        Kiểm tra Facebook Group còn tồn tại không.
        
        Args:
            group_id: Group ID hoặc group username
        
        URL format: https://www.facebook.com/groups/{group_id}
        """
        
        url = f"https://www.facebook.com/groups/{group_id}"
        
        try:
            async with httpx.AsyncClient(
                headers=self.HEADERS,
                timeout=self.TIMEOUT,
                follow_redirects=True,
            ) as client:
                response = await client.get(url)
                
                if response.status_code == 200:
                    # Kiểm tra group có tồn tại không
                    not_found = [
                        "This group doesn't exist",
                        "group isn't available",
                        "You cannot view this group",
                    ]
                    html = response.text
                    
                    for pattern in not_found:
                        if pattern.lower() in html.lower():
                            return CheckResult(
                                uid=group_id,
                                platform="facebook",
                                status="die",
                            )
                    
                    # Parse tên group
                    display_name = self._extract_display_name(html)
                    
                    return CheckResult(
                        uid=group_id,
                        platform="facebook",
                        status="live",
                        display_name=display_name,
                    )
                
                elif response.status_code == 404:
                    return CheckResult(uid=group_id, platform="facebook", status="die")
                
                else:
                    return CheckResult(
                        uid=group_id,
                        platform="facebook",
                        status="unknown",
                        error=f"HTTP {response.status_code}"
                    )
        
        except Exception as e:
            logger.error(f"❌ Lỗi check group {group_id}: {e}")
            return CheckResult(
                uid=group_id,
                platform="facebook",
                status="unknown",
                error=str(e)
            )
    
    async def check_post(self, uid: str, post_id: str) -> CheckResult:
        """
        Kiểm tra bài đăng Facebook còn tồn tại không.
        
        URL format: https://www.facebook.com/{uid}/posts/{post_id}
        Hoặc: https://www.facebook.com/permalink.php?story_fbid={post_id}
        """
        
        url = f"https://www.facebook.com/permalink.php?story_fbid={post_id}&id={uid}"
        
        try:
            async with httpx.AsyncClient(
                headers=self.HEADERS,
                timeout=self.TIMEOUT,
                follow_redirects=True,
            ) as client:
                response = await client.get(url)
                
                if response.status_code == 200:
                    html = response.text
                    
                    # Kiểm tra post còn tồn tại
                    if any(p in html for p in ["This content isn't available", "post isn't available"]):
                        return CheckResult(uid=f"{uid}_{post_id}", platform="facebook", status="die")
                    
                    return CheckResult(uid=f"{uid}_{post_id}", platform="facebook", status="live")
                
                elif response.status_code == 404:
                    return CheckResult(uid=f"{uid}_{post_id}", platform="facebook", status="die")
                
                else:
                    return CheckResult(
                        uid=f"{uid}_{post_id}",
                        platform="facebook",
                        status="unknown",
                        error=f"HTTP {response.status_code}"
                    )
        
        except Exception as e:
            return CheckResult(
                uid=f"{uid}_{post_id}",
                platform="facebook",
                status="unknown",
                error=str(e)
            )
    
    async def check_by_type(
        self,
        uid: str,
        uid_type: str = "profile"
    ) -> CheckResult:
        """
        Dispatch method: kiểm tra theo type của UID.
        
        Args:
            uid: UID cần kiểm tra
            uid_type: "profile"/"group"/"post"/"video"
        
        PATTERN: Strategy/Dispatch
        Thay vì if/elif dài, dùng dict để map type → method
        """
        
        # Map type → method
        type_handlers = {
            "profile": self.check_profile,
            "group": self.check_group,
            # "post" và "video" cần thêm logic parse UID
        }
        
        handler = type_handlers.get(uid_type, self.check_profile)
        
        if uid_type == "group":
            return await self.check_group(uid)
        else:
            return await self.check_profile(uid)


# Singleton instance
facebook_service = FacebookService()
