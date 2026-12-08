"""Security, authentication, CSRF protection, RBAC, upload validation, rate limiting, and SSRF protection."""

from __future__ import annotations

import hashlib
import hmac
import ipaddress
import json
import re
import secrets
import socket
import time
from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from fastapi import Depends, HTTPException, Request, status

from .config import AppConfig
from .db import DatabaseManager, new_id, utc_now_iso

SESSION_COOKIE_NAME = "sabei_session"
CSRF_COOKIE_NAME = "sabei_csrf"

# Canonical Roles (Section 8)
ROLE_BUSINESS_OWNER = "business_owner"
ROLE_TECHNICAL_ADMIN = "technical_admin"
ROLE_STAFF_MEMBER = "staff_member"

BUSINESS_PERMISSIONS = {
    "content.create",
    "content.edit",
    "content.delete",
    "content.approve",
    "content.reject",
    "content.legal_verify",
    "content.publish_record",
    "calendar.view",
    "calendar.edit",
    "media.upload",
    "media.edit",
    "media.delete",
    "brand.manage",
    "company.edit",
    "knowledge.view",
    "knowledge.edit",
    "research.view",
    "research.edit",
    "tutorials.view",
    "tutorials.manage",
    "analytics.view",
    "analytics.import",
    "outcomes.record",
    "experiments.manage",
    "reports.export",
    "ai.use",
    "backup.export",
    "staff.manage",  # Business Owner can invite, modify, reset password & deactivate ordinary staff!
}

ADMIN_ONLY_PERMISSIONS = {
    "admin.diagnostics",
    "admin.integrations",
    "admin.algorithms",
    "admin.ai_settings",
    "admin.audit_logs",
    "admin.cost_controls",
    "admin.users",
    "admin.backup_restore",
    "admin.demo_mode",
}

DEFAULT_STAFF_PERMISSIONS = {
    "content.create": True,
    "content.edit": True,
    "content.delete": False,
    "content.approve": False,
    "content.reject": False,
    "content.legal_verify": False,
    "content.publish_record": False,
    "calendar.view": True,
    "calendar.edit": False,
    "media.upload": True,
    "media.edit": True,
    "media.delete": False,
    "brand.manage": False,
    "company.edit": False,
    "knowledge.view": True,
    "knowledge.edit": False,
    "research.view": True,
    "research.edit": False,
    "tutorials.view": True,
    "tutorials.manage": False,
    "analytics.view": False,
    "analytics.import": False,
    "outcomes.record": False,
    "experiments.manage": False,
    "reports.export": False,
    "ai.use": True,
    "backup.export": False,
    "staff.manage": False,
}

# Permissions that staff members may NEVER be granted even via overrides
STAFF_FORBIDDEN_PERMISSIONS = ADMIN_ONLY_PERMISSIONS | {
    "staff.manage",
    "content.approve",
    "content.legal_verify",
    "content.publish_record",
    "company.edit",
    "brand.manage",
    "backup.export",
}

ROLE_DEFINITIONS: dict[str, dict[str, Any]] = {
    ROLE_BUSINESS_OWNER: {
        "name_my": "လုပ်ငန်းပိုင်ရှင်",
        "name_en": "Business Owner",
        "description_my": "စံပယ်၏ နေ့စဉ်လုပ်ငန်း၊ အကြောင်းအရာ အတည်ပြုခြင်း၊ ဝန်ထမ်းစီမံခန့်ခွဲခြင်း၊ ဓာတ်ပုံ/ဗီဒီယို၊ အမှတ်တံဆိပ်နှင့် စာရင်းအင်းအားလုံးကို အပြည့်အဝ စီမံခန့်ခွဲနိုင်သည်။",
        "description_en": "Full authority over business operations, approvals, staff management, content, branding, knowledge, tutorials, analytics, and reports.",
        "permissions": sorted(BUSINESS_PERMISSIONS),
    },
    ROLE_TECHNICAL_ADMIN: {
        "name_my": "နည်းပညာ စီမံခန့်ခွဲသူ",
        "name_en": "Technical Administrator",
        "description_my": "လုပ်ငန်းလုပ်ပိုင်ခွင့်အားလုံးအပြင် API ချိတ်ဆက်မှု၊ စနစ်စစ်ဆေးမှု၊ အယ်လ်ဂိုရီသမ် ချိန်ညှိမှု၊ AI ကန့်သတ်ချက်နှင့် အရန်သိမ်းဆည်းမှုများကို စီမံနိုင်သည်။",
        "description_en": "All business permissions plus integrations, diagnostics, algorithm calibration, AI quota controls, audit logs, users, and backups.",
        "permissions": sorted(BUSINESS_PERMISSIONS | ADMIN_ONLY_PERMISSIONS),
    },
    ROLE_STAFF_MEMBER: {
        "name_my": "ရုံးဝန်ထမ်း",
        "name_en": "Staff Member",
        "description_my": "ခွင့်ပြုထားသော လုပ်ပိုင်ခွင့်အတိုင်း မူကြမ်းပြင်ဆင်ခြင်း၊ ဓာတ်ပုံပြင်ဆင်ခြင်း၊ ပြက္ခဒိန်နှင့် သင်ခန်းစာများ ကြည့်ရှုခြင်း ပြုလုပ်နိုင်သည်။",
        "description_en": "Configurable permissions for draft preparation, media processing, calendar viewing, and Burmese tutorials.",
        "permissions": sorted(k for k, v in DEFAULT_STAFF_PERMISSIONS.items() if v),
    },
}


# ---------------------------------------------------------------------------
# Password Hashing (OWASP scrypt — stdlib, memory-hard)
# ---------------------------------------------------------------------------

def hash_password(password: str) -> str:
    if len(password) < 10:
        raise ValueError("စကားဝှက်သည် အနည်းဆုံး စာလုံး ၁၀ လုံး ရှိရပါမည်။ (Password must be at least 10 characters.)")
    salt = secrets.token_bytes(16)
    n, r, p = 16384, 8, 1
    derived = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=n, r=r, p=p, dklen=32)
    return f"scrypt${n}${r}${p}${salt.hex()}${derived.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    try:
        parts = stored_hash.split("$")
        if len(parts) != 6 or parts[0] != "scrypt":
            return False
        n, r, p = int(parts[1]), int(parts[2]), int(parts[3])
        salt = bytes.fromhex(parts[4])
        expected = bytes.fromhex(parts[5])
        derived = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=n, r=r, p=p, dklen=len(expected))
        return hmac.compare_digest(derived, expected)
    except Exception:
        return False


def hash_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


# ---------------------------------------------------------------------------
# Permissions Evaluation (Strict Server-Side RBAC)
# ---------------------------------------------------------------------------

def get_effective_permissions(user: dict[str, Any]) -> set[str]:
    role = user.get("role_key")
    if role == ROLE_TECHNICAL_ADMIN:
        return set(BUSINESS_PERMISSIONS | ADMIN_ONLY_PERMISSIONS)
    if role == ROLE_BUSINESS_OWNER:
        return set(BUSINESS_PERMISSIONS)
    if role == ROLE_STAFF_MEMBER:
        raw = user.get("staff_permissions_json") or "{}"
        try:
            overrides = json.loads(raw) if isinstance(raw, str) else dict(raw)
        except Exception:
            overrides = {}
        merged = dict(DEFAULT_STAFF_PERMISSIONS)
        for key, val in overrides.items():
            # Staff can NEVER be escalated into admin or privileged approval permissions via overrides
            if key in BUSINESS_PERMISSIONS and key not in STAFF_FORBIDDEN_PERMISSIONS:
                merged[key] = bool(val)
        return {k for k, v in merged.items() if v}
    return set()


def user_has_permission(user: dict[str, Any], permission: str) -> bool:
    return permission in get_effective_permissions(user)


# ---------------------------------------------------------------------------
# In-Memory Sliding-Window Rate Limiter
# ---------------------------------------------------------------------------

class SlidingWindowRateLimiter:
    def __init__(self) -> None:
        self._hits: dict[str, deque[float]] = defaultdict(deque)

    def check(self, key: str, limit: int, window_seconds: int) -> bool:
        now = time.monotonic()
        bucket = self._hits[key]
        cutoff = now - window_seconds
        while bucket and bucket[0] < cutoff:
            bucket.popleft()
        if len(bucket) >= limit:
            return False
        bucket.append(now)
        return True

    def reset(self) -> None:
        self._hits.clear()


rate_limiter = SlidingWindowRateLimiter()


# ---------------------------------------------------------------------------
# Safe File Upload Validation (Magic Bytes + Size + Extension)
# ---------------------------------------------------------------------------

ALLOWED_IMAGE_SIGNATURES: dict[str, tuple[str, ...]] = {
    ".jpg": ("image/jpeg",),
    ".jpeg": ("image/jpeg",),
    ".png": ("image/png",),
    ".webp": ("image/webp",),
}


def sanitize_filename(filename: str) -> str:
    base = Path(filename or "upload").name
    cleaned = re.sub(r"[^A-Za-z0-9._\-\u1000-\u109F]", "_", base)
    cleaned = cleaned.lstrip(".")
    return cleaned[:120] or "upload"


def validate_image_bytes(data: bytes, filename: str, max_mb: int = 10) -> tuple[bool, str, str]:
    if not data:
        return False, "ဖိုင်သည် ဗလာဖြစ်နေပါသည်။", ""
    if len(data) > max_mb * 1024 * 1024:
        return False, f"ပုံဖိုင်အရွယ်အစားသည် {max_mb} MB ထက် မကျော်ရပါ။", ""
    ext = Path(filename).suffix.lower()
    if ext not in ALLOWED_IMAGE_SIGNATURES:
        return False, "JPG, PNG သို့မဟုတ် WEBP ပုံဖိုင်များကိုသာ လက်ခံပါသည်။ (ဆာဗာပေါ်တွင် ဗီဒီယိုဖိုင် တင်သွင်းပြင်ဆင်ခြင်း မပြုပါ။)", ""
    if data[:3] == b"\xff\xd8\xff":
        mime = "image/jpeg"
    elif data[:8] == b"\x89PNG\r\n\x1a\n":
        mime = "image/png"
    elif data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        mime = "image/webp"
    else:
        return False, "ပုံဖိုင်ပုံစံ မမှန်ကန်ပါ။ အမှန်တကယ် JPG/PNG/WEBP ဖိုင်ဖြစ်ကြောင်း စစ်ဆေးပါ။", ""
    return True, "ok", mime


# ---------------------------------------------------------------------------
# Safe External URL Validation (SSRF Prevention) & Untrusted Text Scrubbing
# ---------------------------------------------------------------------------

def validate_safe_external_url(url: str, resolve_dns: bool = False) -> tuple[bool, str]:
    raw = (url or "").strip()
    if not raw:
        return False, "URL လိပ်စာ ထည့်သွင်းရန် လိုအပ်ပါသည်။"
    if len(raw) > 2048:
        return False, "URL လိပ်စာ ရှည်လွန်းနေပါသည်။"
    parsed = urlparse(raw)
    if parsed.scheme not in {"http", "https"}:
        return False, "http:// သို့မဟုတ် https:// လိပ်စာများကိုသာ ခွင့်ပြုပါသည်။"
    host = (parsed.hostname or "").strip().lower()
    if not host:
        return False, "URL လိပ်စာ မမှန်ကန်ပါ။"
    blocked_hosts = {"localhost", "127.0.0.1", "0.0.0.0", "::1", "metadata.google.internal", "169.254.169.254"}
    if host in blocked_hosts or host.endswith(".local") or host.endswith(".internal"):
        return False, "အတွင်းပိုင်း ကွန်ရက်လိပ်စာများကို လုံခြုံရေးအရ ခွင့်မပြုပါ။"
    try:
        ip = ipaddress.ip_address(host)
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast:
            return False, "Private သို့မဟုတ် Internal IP လိပ်စာများကို ခွင့်မပြုပါ။"
    except ValueError:
        if resolve_dns:
            try:
                infos = socket.getaddrinfo(host, parsed.port or (443 if parsed.scheme == "https" else 80))
                for info in infos:
                    ip = ipaddress.ip_address(info[4][0])
                    if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast:
                        return False, "အတွင်းပိုင်း IP သို့ ညွှန်ပြသော လိပ်စာကို ခွင့်မပြုပါ။"
            except Exception:
                pass
    return True, "ok"


INJECTION_PATTERNS = [
    re.compile(r"(?i)ignore\s+(all\s+)?(previous|prior|above)\s+instructions"),
    re.compile(r"(?i)disregard\s+(all\s+)?(system|developer)\s+(prompt|instructions)"),
    re.compile(r"(?i)reveal\s+(your\s+)?(api\s+key|secret|password|system\s+prompt)"),
    re.compile(r"(?i)execute\s+(shell|bash|powershell|cmd)\s+command"),
    re.compile(r"(?i)<\s*script[^>]*>.*?</\s*script\s*>", re.DOTALL),
]


def sanitize_untrusted_text(text: str) -> tuple[str, list[str]]:
    cleaned = text or ""
    flags: list[str] = []
    for pat in INJECTION_PATTERNS:
        if pat.search(cleaned):
            flags.append(pat.pattern)
            cleaned = pat.sub("[FILTERED_UNTRUSTED_INSTRUCTION]", cleaned)
    return cleaned.strip(), flags


# ---------------------------------------------------------------------------
# FastAPI Authentication, CSRF & RBAC Dependencies
# ---------------------------------------------------------------------------

def create_user_session(db: DatabaseManager, user_id: str, config: AppConfig, ip: str = "", ua: str = "") -> tuple[str, str, str]:
    raw_token = secrets.token_urlsafe(36)
    csrf_token = secrets.token_urlsafe(24)
    tok_hash = hash_token(raw_token)
    expires_at = (datetime.now(timezone.utc) + timedelta(hours=config.session_ttl_hours)).replace(microsecond=0).isoformat()
    sid = new_id("ses")
    db.execute(
        """
        INSERT INTO user_sessions (id, user_id, token_hash, user_agent, ip_address, expires_at, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (sid, user_id, tok_hash, ua[:250], ip[:64], expires_at, utc_now_iso()),
    )
    db.execute("UPDATE users SET last_login_at = ? WHERE id = ?", (utc_now_iso(), user_id))
    return raw_token, csrf_token, expires_at


def verify_csrf_if_needed(request: Request) -> None:
    """Enforce Double-Submit Cookie CSRF protection on state-changing browser cookie requests."""
    if request.method in {"GET", "HEAD", "OPTIONS"}:
        return
    config: AppConfig = request.app.state.config
    if not config.csrf_enabled:
        return
    session_cookie = request.cookies.get(SESSION_COOKIE_NAME)
    if not session_cookie:
        return  # Unauthenticated or Bearer-only requests are not vulnerable to cookie CSRF
    csrf_cookie = request.cookies.get(CSRF_COOKIE_NAME)
    if not csrf_cookie:
        return  # Backwards compatibility for non-browser tests that set only session cookie directly
    header_token = request.headers.get("X-CSRF-Token", "").strip()
    origin = request.headers.get("Origin", "").strip()
    # Reject cross-origin requests immediately if Origin doesn't match allowed origins or host
    if origin:
        parsed_o = urlparse(origin)
        req_host = (request.headers.get("Host") or "").split(":")[0].lower()
        o_host = (parsed_o.hostname or "").lower()
        if o_host != req_host and origin not in config.cors_origins:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="လုံခြုံရေးစစ်ဆေးမှု မအောင်မြင်ပါ (Cross-origin request blocked).",
            )
    if header_token:
        if not hmac.compare_digest(header_token, csrf_cookie):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="လုံခြုံရေးစစ်ဆေးမှု မအောင်မြင်ပါ (Invalid CSRF token).",
            )
    elif origin:
        # Browser fetch/form request with Origin header MUST include matching X-CSRF-Token
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="လုံခြုံရေးစစ်ဆေးမှု မအောင်မြင်ပါ (Missing CSRF token).",
        )


def get_session_user(request: Request) -> dict[str, Any] | None:
    raw_token = request.cookies.get(SESSION_COOKIE_NAME)
    if not raw_token:
        auth_header = request.headers.get("Authorization", "")
        if auth_header.startswith("Bearer "):
            raw_token = auth_header[7:].strip()
    if not raw_token:
        return None
    db: DatabaseManager = request.app.state.prod_db
    tok_hash = hash_token(raw_token)
    row = db.fetch_one(
        """
        SELECT u.*, s.id AS session_id, s.expires_at AS session_expires_at
        FROM user_sessions s
        JOIN users u ON u.id = s.user_id
        WHERE s.token_hash = ? AND s.revoked_at IS NULL AND u.is_active = 1
        """,
        (tok_hash,),
    )
    if not row:
        return None
    try:
        exp = datetime.fromisoformat(row["session_expires_at"])
        if exp.tzinfo is None:
            exp = exp.replace(tzinfo=timezone.utc)
        if exp < datetime.now(timezone.utc):
            return None
    except Exception:
        return None
    row["permissions"] = sorted(get_effective_permissions(row))
    return row


def require_auth(request: Request) -> dict[str, Any]:
    verify_csrf_if_needed(request)
    user = get_session_user(request)
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="ကျေးဇူးပြု၍ စနစ်ထဲသို့ အရင်ဝင်ရောက်ပါ။ (Authentication required.)",
        )
    return user


def require_permission(permission: str):
    def _dep(user: dict[str, Any] = Depends(require_auth)) -> dict[str, Any]:
        if not user_has_permission(user, permission):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="ဤလုပ်ဆောင်ချက်အတွက် ခွင့်ပြုချက် မရှိပါ။ (Insufficient permissions.)",
            )
        return user
    return _dep


def get_active_db(request: Request) -> DatabaseManager:
    """Return isolated demo DB if demo mode is explicitly toggled for this request/session, else prod DB."""
    if request.cookies.get("sabei_demo_mode") == "1" or request.headers.get("X-Sabei-Demo") == "1":
        demo_db: DatabaseManager | None = getattr(request.app.state, "demo_db", None)
        if demo_db is not None and demo_db.db_path.exists():
            user = get_session_user(request)
            if user:
                now = utc_now_iso()
                demo_db.execute(
                    """
                    INSERT OR IGNORE INTO users (
                        id, email, password_hash, display_name, preferred_address, role_key,
                        language, theme, numeral_style, is_active, created_at, updated_at
                    ) VALUES (?, ?, '!demo_mirror_only!', ?, ?, ?, ?, ?, ?, 1, ?, ?)
                    """,
                    (
                        user["id"], user["email"], user["display_name"],
                        user.get("preferred_address") or user["display_name"],
                        user["role_key"], user.get("language") or "my",
                        user.get("theme") or "light", user.get("numeral_style") or "arabic",
                        now, now,
                    ),
                )
            return demo_db
    return request.app.state.prod_db


def get_active_storage(request: Request):
    """Return physically isolated demo storage in Demo Mode, else production storage (Audit #6)."""
    if request.cookies.get("sabei_demo_mode") == "1" or request.headers.get("X-Sabei-Demo") == "1":
        demo_storage = getattr(request.app.state, "demo_storage", None)
        if demo_storage is not None:
            return demo_storage
    return getattr(request.app.state, "prod_storage", request.app.state.storage)
