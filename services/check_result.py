from dataclasses import dataclass
from typing import Optional


STATUS_LIVE = "live"
STATUS_DIE = "die"
STATUS_UNKNOWN = "unknown"
STATUS_ERROR = "error"
STATUS_RATE_LIMITED = "rate_limited"

DB_STATUSES = {STATUS_LIVE, STATUS_DIE, STATUS_UNKNOWN, STATUS_ERROR}


def normalize_status(status: Optional[str]) -> str:
    """Normalize checker status strings before persisting them."""
    value = (status or STATUS_UNKNOWN).strip().lower()
    aliases = {
        "live": STATUS_LIVE,
        "alive": STATUS_LIVE,
        "ok": STATUS_LIVE,
        "die": STATUS_DIE,
        "dead": STATUS_DIE,
        "not_found": STATUS_DIE,
        "unknown": STATUS_UNKNOWN,
        "rate_limited": STATUS_ERROR,
        "ratelimited": STATUS_ERROR,
        "error": STATUS_ERROR,
        "failed": STATUS_ERROR,
    }
    return aliases.get(value, STATUS_UNKNOWN)


def display_status_icon(status: Optional[str]) -> str:
    status = normalize_status(status)
    if status == STATUS_LIVE:
        return "🟢"
    if status == STATUS_DIE:
        return "🔴"
    if status == STATUS_ERROR:
        return "⚠️"
    return "⚪"


@dataclass(slots=True)
class CheckResult:
    uid: str
    platform: str
    status: str
    username: Optional[str] = None
    display_name: Optional[str] = None
    is_verified: bool = False
    error: Optional[str] = None
    reason: Optional[str] = None
    final_url: Optional[str] = None
    status_code: Optional[int] = None

    def __post_init__(self) -> None:
        self.status = normalize_status(self.status)
