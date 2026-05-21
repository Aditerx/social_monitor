# ============================================================
# services/tiktok_service.py & instagram_service.py
# Kiểm tra trạng thái TikTok và Instagram
# ============================================================
#
# LOGIC KIỂM TRA:
# TikTok: https://www.tiktok.com/@{username}
# Instagram: https://www.instagram.com/{username}/
#
# Cả hai đều check:
# 1. HTTP status code (200=live, 404=die)
# 2. HTML có dấu hiệu "không tồn tại" không
# 3. Username có bị đổi không (track via redirect)
# ============================================================

import httpx
import re
import json
import asyncio
from typing import Optional
from urllib.parse import urlparse
from loguru import logger

from services.check_result import (
    CheckResult,
    STATUS_DIE,
    STATUS_ERROR,
    STATUS_LIVE,
    STATUS_UNKNOWN,
)


# ═══════════════════════════════════════════════════════════
# TIKTOK SERVICE
# ═══════════════════════════════════════════════════════════

class TikTokService:
    """
    Service kiểm tra trạng thái TikTok username.
    
    TikTok username bắt đầu bằng @:
    - URL: https://www.tiktok.com/@username
    - Nếu username tồn tại → 200 + có content
    - Nếu không tồn tại → redirect hoặc "Couldn't find this account"
    
    ĐẶC ĐIỂM TIKTOK:
    - Username case-insensitive nhưng phân biệt dấu _
    - Tài khoản bị ban: hiển thị "Account suspended"
    - Username đổi: URL cũ redirect sang username mới (đôi khi)
    """
    
    HEADERS = {
        "User-Agent": (
            "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) "
            "AppleWebKit/605.1.15 (KHTML, like Gecko) "
            "Version/17.0 Mobile/15E148 Safari/604.1"
            # Dùng mobile user agent vì TikTok web version khó scrape hơn
        ),
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.9",
        "Referer": "https://www.tiktok.com/",
        "Sec-Fetch-Dest": "document",
        "Sec-Fetch-Mode": "navigate",
    }
    
    TIMEOUT = 15.0
    
    # URL base của TikTok
    BASE_URL = "https://www.tiktok.com/@{username}"
    
    async def check_username(self, username: str) -> CheckResult:
        """
        Kiểm tra TikTok username còn tồn tại không.
        
        Args:
            username: TikTok username (có hoặc không có @)
        
        Returns:
            CheckResult với trạng thái và thông tin account
        
        FLOW:
            1. Chuẩn hóa username (bỏ @)
            2. Gửi HTTP request
            3. Phân tích response
            4. Return kết quả
        """
        
        # Chuẩn hóa: bỏ @ ở đầu nếu có
        username = self._normalize_username(username)
        
        if not username:
            return CheckResult(
                uid=username,
                platform="tiktok",
                status="unknown",
                error="Username rỗng"
            )
        
        url = self.BASE_URL.format(username=username)
        
        try:
            async with httpx.AsyncClient(
                headers=self.HEADERS,
                timeout=self.TIMEOUT,
                follow_redirects=True,
            ) as client:
                response = await self._get_with_retry(client, url)
                
                logger.debug(f"TikTok check @{username}: HTTP {response.status_code}, URL={response.url}")
                
                if response.status_code == 200:
                    return self._parse_tiktok_page(username, response.text, str(response.url))
                
                elif response.status_code == 429:
                    return CheckResult(
                        uid=username,
                        platform="tiktok",
                        status=STATUS_ERROR,
                        username=f"@{username}",
                        error="Rate limited",
                        reason="rate_limited",
                        final_url=str(response.url),
                        status_code=response.status_code,
                    )
                
                elif response.status_code == 404:
                    return CheckResult(
                        uid=username,
                        platform="tiktok",
                        status=STATUS_DIE,
                        username=f"@{username}"
                    )
                
                else:
                    return CheckResult(
                        uid=username,
                        platform="tiktok",
                        status=STATUS_ERROR,
                        error=f"HTTP {response.status_code}",
                        final_url=str(response.url),
                        status_code=response.status_code,
                    )
        
        except httpx.TimeoutException:
            return CheckResult(
                uid=username,
                platform="tiktok",
                status=STATUS_ERROR,
                error="Timeout"
            )
        
        except Exception as e:
            logger.error(f"❌ Lỗi check TikTok @{username}: {e}")
            return CheckResult(
                uid=username,
                platform="tiktok",
                status=STATUS_ERROR,
                error=str(e)
            )
    
    async def _get_with_retry(self, client: httpx.AsyncClient, url: str) -> httpx.Response:
        response = await client.get(url)
        if response.status_code in {429, 503}:
            await asyncio.sleep(1.0)
            response = await client.get(url)
        return response
    
    def _parse_tiktok_page(
        self,
        username: str,
        html: str,
        final_url: str
    ) -> CheckResult:
        """Parse HTML của trang TikTok để xác định trạng thái."""
        
        # Các dấu hiệu account không tồn tại
        reason = self._detect_tiktok_page_state(html, final_url)
        logger.debug(f"TikTok parse @{username}: final_url={final_url}, reason={reason}")
        if reason in {"captcha", "verify", "login_wall"}:
            return CheckResult(
                uid=username,
                platform="tiktok",
                status=STATUS_ERROR,
                username=f"@{username}",
                error=reason,
                reason=reason,
                final_url=final_url,
            )
        
        not_found_patterns = [
            "Couldn't find this account",
            "This account doesn't exist",
            "account is suspended",
            "Video không tìm thấy",
        ]
        
        for pattern in not_found_patterns:
            if pattern.lower() in html.lower():
                return CheckResult(
                    uid=username,
                    platform="tiktok",
                    status=STATUS_DIE,
                    username=f"@{username}"
                )
        
        # Account bị suspend
        if "account is suspended" in html.lower():
            return CheckResult(
                uid=username,
                platform="tiktok",
                status=STATUS_DIE,
                username=f"@{username}",
                error="Account suspended"
            )
        
        # Parse username thực từ URL cuối (sau redirect nếu có)
        actual_username = self._extract_username_from_url(final_url) or username
        
        # Parse display name
        display_name = self._extract_display_name(html)
        if reason != "profile_marker" and not display_name:
            return CheckResult(
                uid=username,
                platform="tiktok",
                status=STATUS_UNKNOWN,
                username=f"@{username}",
                error="No public profile marker found",
                reason="no_profile_marker",
                final_url=final_url,
            )
        
        # Kiểm tra verified badge
        is_verified = '"verified":true' in html or '"isVerified":true' in html
        
        return CheckResult(
            uid=username,
            platform="tiktok",
            status=STATUS_LIVE,
            username=f"@{actual_username}",
            display_name=display_name,
            is_verified=is_verified,
            reason=reason,
            final_url=final_url,
        )
    
    def _extract_username_from_url(self, url: str) -> Optional[str]:
        """Trích xuất username từ TikTok URL."""
        # Pattern: tiktok.com/@username
        match = re.search(r'tiktok\.com/@([^/?&]+)', url)
        if match:
            return match.group(1)
        return None
    
    def _normalize_username(self, raw_username: str) -> str:
        value = raw_username.strip()
        if value.startswith(("http://", "https://")):
            parsed = urlparse(value)
            match = re.search(r'/@([^/?&]+)', parsed.path)
            if match:
                return match.group(1).strip()
        return value.lstrip("@").strip().strip("/")
    
    def _detect_tiktok_page_state(self, html: str, final_url: str) -> str:
        html_lower = html.lower()
        url_lower = final_url.lower()
        if "captcha" in html_lower or "verifycenter" in url_lower:
            return "captcha"
        if "verify" in url_lower or "verification" in html_lower:
            return "verify"
        if "/login" in url_lower:
            return "login_wall"
        if any(marker in html_lower for marker in ["couldn't find this account", "this account doesn't exist", "account is suspended"]):
            return "not_found"
        if any(marker in html for marker in ['"SIGI_STATE"', '"__UNIVERSAL_DATA_FOR_REHYDRATION__"', '"uniqueId"', '"nickname"']):
            return "profile_marker"
        return "unknown"
    
    def _extract_display_name(self, html: str) -> Optional[str]:
        """Trích xuất tên hiển thị từ HTML."""
        patterns = [
            r'"uniqueId"\s*:\s*"([^"]+)"',
            r'"nickname"\s*:\s*"([^"]+)"',
            r'<title>([^<]+)\s*\|',
        ]
        
        for pattern in patterns:
            match = re.search(pattern, html)
            if match:
                return match.group(1).strip()
        
        return None


# ═══════════════════════════════════════════════════════════
# INSTAGRAM SERVICE
# ═══════════════════════════════════════════════════════════

class InstagramService:
    """
    Service kiểm tra trạng thái Instagram username.
    
    Instagram profile URL: https://www.instagram.com/{username}/
    
    ĐẶC ĐIỂM INSTAGRAM:
    - Rất aggressively block bots → cần User-Agent tốt
    - Nhiều request có thể bị 429 (rate limited)
    - Private account: 200 nhưng không hiển thị content
    - Deactivated: "Sorry, this page isn't available"
    
    INSTAGRAM PUBLIC API (không cần auth):
    https://www.instagram.com/{username}/?__a=1&__d=dis
    → Trả về JSON với thông tin cơ bản (có thể bị block)
    """
    
    HEADERS = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/120.0.0.0 Safari/537.36"
        ),
        "Accept": "text/html,application/xhtml+xml",
        "Accept-Language": "en-US,en;q=0.9",
        "Sec-Fetch-Dest": "document",
        "Sec-Fetch-Mode": "navigate",
    }
    
    TIMEOUT = 15.0
    BASE_URL = "https://www.instagram.com/{username}/"
    
    async def check_username(self, username: str) -> CheckResult:
        """
        Kiểm tra Instagram username còn tồn tại không.
        
        STRATEGY: Thử 2 phương pháp
        1. Check qua JSON API (nếu hoạt động)
        2. Fallback: Check qua HTML page
        """
        
        username = username.lstrip("@").strip()
        
        if not username:
            return CheckResult(
                uid=username,
                platform="instagram",
                status="unknown",
                error="Username rỗng"
            )
        
        # Thử phương pháp 1: JSON API (ít tốn bandwidth hơn)
        result = await self._check_via_json_api(username)
        
        if result.status != "unknown":
            return result
        
        # Fallback: HTML page check
        return await self._check_via_html(username)
    
    async def _check_via_json_api(self, username: str) -> CheckResult:
        """
        Kiểm tra qua Instagram private-but-accessible JSON endpoint.
        
        Endpoint này có thể bị Instagram disable bất kỳ lúc nào.
        Đây là public endpoint, không cần đăng nhập.
        """
        
        # URL không chính thức nhưng public (không cần auth)
        url = f"https://www.instagram.com/{username}/?__a=1&__d=dis"
        
        try:
            async with httpx.AsyncClient(
                headers=self.HEADERS,
                timeout=self.TIMEOUT,
                follow_redirects=True,
            ) as client:
                response = await client.get(url)
                
                if response.status_code == 200:
                    try:
                        data = response.json()
                        user_data = data.get("graphql", {}).get("user", {})
                        
                        if user_data:
                            return CheckResult(
                                uid=username,
                                platform="instagram",
                                status="live",
                                username=f"@{user_data.get('username', username)}",
                                display_name=user_data.get("full_name"),
                                is_verified=user_data.get("is_verified", False),
                            )
                    except Exception:
                        pass  # JSON parse thất bại → thử HTML
                
                elif response.status_code == 404:
                    return CheckResult(
                        uid=username,
                        platform="instagram",
                        status="die",
                        username=f"@{username}"
                    )
        
        except Exception:
            pass
        
        return CheckResult(uid=username, platform="instagram", status="unknown")
    
    async def _check_via_html(self, username: str) -> CheckResult:
        """Kiểm tra qua HTML page của Instagram."""
        
        url = self.BASE_URL.format(username=username)
        
        try:
            async with httpx.AsyncClient(
                headers=self.HEADERS,
                timeout=self.TIMEOUT,
                follow_redirects=True,
            ) as client:
                response = await client.get(url)
                
                logger.debug(f"Instagram check @{username}: HTTP {response.status_code}")
                
                if response.status_code == 200:
                    html = response.text
                    
                    # Kiểm tra account không tồn tại
                    if "Sorry, this page isn't available" in html:
                        return CheckResult(
                            uid=username,
                            platform="instagram",
                            status="die",
                            username=f"@{username}"
                        )
                    
                    # Parse thông tin từ HTML
                    display_name = self._extract_display_name(html)
                    is_verified = (
                        '"is_verified":true' in html or
                        '"isVerified":true' in html
                    )
                    
                    return CheckResult(
                        uid=username,
                        platform="instagram",
                        status="live",
                        username=f"@{username}",
                        display_name=display_name,
                        is_verified=is_verified,
                    )
                
                elif response.status_code == 404:
                    return CheckResult(
                        uid=username,
                        platform="instagram",
                        status="die",
                        username=f"@{username}"
                    )
                
                else:
                    return CheckResult(
                        uid=username,
                        platform="instagram",
                        status="unknown",
                        error=f"HTTP {response.status_code}"
                    )
        
        except Exception as e:
            logger.error(f"❌ Lỗi check Instagram @{username}: {e}")
            return CheckResult(
                uid=username,
                platform="instagram",
                status="unknown",
                error=str(e)
            )
    
    def _extract_display_name(self, html: str) -> Optional[str]:
        """Trích xuất tên hiển thị từ Instagram HTML."""
        patterns = [
            r'"full_name"\s*:\s*"([^"]+)"',
            r'<title>([^(]+)\(',
            r'og:title" content="([^"]+)"',
        ]
        
        for pattern in patterns:
            match = re.search(pattern, html)
            if match:
                name = match.group(1).strip()
                # Bỏ " • Instagram" ở cuối
                name = re.sub(r'\s*[•|]\s*Instagram.*$', '', name)
                if name:
                    return name
        
        return None


# Singleton instances
tiktok_service = TikTokService()
instagram_service = InstagramService()
