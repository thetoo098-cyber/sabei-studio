"""Hardened Authentication, Atomic Invitations, Password Resets, CSRF & Three-Role RBAC Router (v1.1)."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any
from urllib.parse import urlencode

import requests
from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from fastapi.responses import RedirectResponse
from google.auth.transport import requests as google_auth_requests
from google.oauth2 import id_token as google_id_token
from pydantic import BaseModel, Field

from ..config import AppConfig
from ..db import DatabaseManager, new_id, utc_now_iso
from ..security import (
    CSRF_COOKIE_NAME,
    ROLE_BUSINESS_OWNER,
    ROLE_DEFINITIONS,
    ROLE_STAFF_MEMBER,
    ROLE_TECHNICAL_ADMIN,
    SESSION_COOKIE_NAME,
    STAFF_FORBIDDEN_PERMISSIONS,
    create_user_session,
    get_effective_permissions,
    get_session_user,
    hash_password,
    hash_token,
    rate_limiter,
    require_auth,
    require_permission,
    verify_password,
)
from ..services.financial_guard import evaluate_operation

router = APIRouter(prefix="/api/auth", tags=["auth"])


class LoginRequest(BaseModel):
    email: str = Field(..., min_length=3, max_length=200)
    password: str = Field(..., min_length=1, max_length=200)


class BootstrapAdminRequest(BaseModel):
    email: str = Field(..., min_length=3, max_length=200)
    password: str = Field(..., min_length=10, max_length=200)
    display_name: str = Field(default="Thet", min_length=1, max_length=100)
    preferred_address: str = Field(default="Thet", min_length=1, max_length=60)
    bootstrap_token: str = Field(default="")


class CreateInviteRequest(BaseModel):
    invitee_name: str = Field(..., min_length=1, max_length=100)
    preferred_address: str = Field(default="", max_length=60)
    invitee_email: str | None = None
    role_key: str = Field(default=ROLE_STAFF_MEMBER)
    staff_permissions: dict[str, bool] = Field(default_factory=dict)
    expires_days: int = Field(default=7, ge=1, le=30)


class RedeemInviteRequest(BaseModel):
    token: str = Field(..., min_length=10, max_length=200)
    email: str = Field(..., min_length=3, max_length=200)
    password: str = Field(..., min_length=10, max_length=200)
    display_name: str | None = None
    preferred_address: str | None = None


class UpdatePreferencesRequest(BaseModel):
    display_name: str | None = None
    preferred_address: str | None = None
    language: str | None = None
    theme: str | None = None
    numeral_style: str | None = None
    notification_prefs: dict[str, Any] | None = None


class UpdateUserAdminRequest(BaseModel):
    role_key: str | None = None
    staff_permissions: dict[str, bool] | None = None
    is_active: bool | None = None
    display_name: str | None = None
    preferred_address: str | None = None


class CreatePasswordResetRequest(BaseModel):
    target_user_id: str


class CompletePasswordResetRequest(BaseModel):
    token: str = Field(..., min_length=10, max_length=200)
    new_password: str = Field(..., min_length=10, max_length=200)


def _public_user(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": row["id"],
        "email": row["email"],
        "display_name": row["display_name"],
        "preferred_address": row.get("preferred_address") or row["display_name"],
        "role_key": row["role_key"],
        "role_name_my": (ROLE_DEFINITIONS.get(row["role_key"]) or {}).get("name_my", row["role_key"]),
        "role_name_en": (ROLE_DEFINITIONS.get(row["role_key"]) or {}).get("name_en", row["role_key"]),
        "language": row.get("language") or "my",
        "theme": row.get("theme") or "light",
        "numeral_style": row.get("numeral_style") or "arabic",
        "permissions": row.get("permissions") or [],
        "is_active": bool(row.get("is_active", 1)),
        "last_login_at": row.get("last_login_at"),
    }


def _set_auth_cookies(response: Response, raw_token: str, csrf_token: str, config: AppConfig) -> None:
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=raw_token,
        httponly=True,
        samesite="lax",
        secure=config.cookie_secure,
        max_age=config.session_ttl_hours * 3600,
        path="/",
    )
    response.set_cookie(
        key=CSRF_COOKIE_NAME,
        value=csrf_token,
        httponly=False,
        samesite="lax",
        secure=config.cookie_secure,
        max_age=config.session_ttl_hours * 3600,
        path="/",
    )


@router.get("/status")
def auth_status(request: Request) -> dict[str, Any]:
    db: DatabaseManager = request.app.state.prod_db
    config: AppConfig = request.app.state.config
    user_count = (db.fetch_one("SELECT COUNT(*) AS c FROM users") or {}).get("c", 0)
    user = get_session_user(request)
    demo_mode = request.cookies.get("sabei_demo_mode") == "1"
    google_ready = bool(config.google_oauth_configured and config.google_role_allowlist)
    return {
        "initialized": user_count > 0 or google_ready,
        "invite_only": True,
        "two_user_initial_release": not config.allow_staff_onboarding,
        "staff_onboarding_enabled": config.allow_staff_onboarding,
        "google_oauth_enabled": config.google_oauth_configured,
        "google_oauth_primary": google_ready,
        "bootstrap_requires_token": config.is_production,
        "authenticated": user is not None,
        "demo_mode": demo_mode,
        "user": _public_user(user) if user else None,
    }


@router.post("/bootstrap")
def bootstrap_initial_admin(payload: BootstrapAdminRequest, request: Request, response: Response) -> dict[str, Any]:
    """Atomic one-time Technical Administrator setup protected against races & unauthorized production takeover."""
    db: DatabaseManager = request.app.state.prod_db
    config: AppConfig = request.app.state.config

    # Section 7: In production, anonymous visitors can NEVER claim the initial admin account!
    if config.is_production:
        if not config.bootstrap_token:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Production administrator must be provisioned via environment variables before public access.",
            )
        if not hmac.compare_digest(payload.bootstrap_token.strip(), config.bootstrap_token):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Invalid or missing bootstrap provisioning token.",
            )

    email = payload.email.strip().lower()
    try:
        pw_hash = hash_password(payload.password)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    now = utc_now_iso()
    uid = new_id("usr")
    # Atomic exclusive transaction with PostgreSQL advisory lock prevents concurrent admin race
    with db.transaction(exclusive=True, lock_key="auth:bootstrap_admin") as tx:
        existing = (tx.fetch_one("SELECT COUNT(*) AS c FROM users") or {}).get("c", 0)
        if existing > 0:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="စနစ်တွင် စီမံခန့်ခွဲသူ ရှိပြီးသားဖြစ်ပါသည်။ ဖိတ်ကြားလင့်ခ်ဖြင့်သာ အကောင့်အသစ် ဖွင့်နိုင်ပါသည်။",
            )
        tx.execute(
            """
            INSERT INTO users (id, email, password_hash, display_name, preferred_address, role_key, language, theme, numeral_style, is_active, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, 'my', 'light', 'arabic', 1, ?, ?)
            """,
            (uid, email, pw_hash, payload.display_name.strip(), payload.preferred_address.strip(), ROLE_TECHNICAL_ADMIN, now, now),
        )

    raw_token, csrf_token, _ = create_user_session(db, uid, config, ip=(request.client.host if request.client else ""), ua=request.headers.get("user-agent", ""))
    _set_auth_cookies(response, raw_token, csrf_token, config)
    db.record_audit("auth.bootstrap_admin", "user", uid, user_id=uid, details={"email": email})
    user = db.fetch_one("SELECT * FROM users WHERE id = ?", (uid,))
    assert user is not None
    user["permissions"] = ROLE_DEFINITIONS[ROLE_TECHNICAL_ADMIN]["permissions"]
    return {"status": "ok", "user": _public_user(user)}


@router.post("/login")
def login(payload: LoginRequest, request: Request, response: Response) -> dict[str, Any]:
    ip = request.client.host if request.client else "unknown"
    if not rate_limiter.check(f"login:{ip}", limit=15, window_seconds=300):
        raise HTTPException(status_code=429, detail="ဝင်ရောက်ရန် ကြိုးစားမှု များလွန်းနေပါသည်။ ခဏအကြာတွင် ပြန်စမ်းပါ။")

    db: DatabaseManager = request.app.state.prod_db
    config: AppConfig = request.app.state.config
    email = payload.email.strip().lower()
    row = db.fetch_one("SELECT * FROM users WHERE email = ? AND is_active = 1", (email,))
    if not row or not verify_password(payload.password, row["password_hash"]):
        db.record_audit("auth.login_failed", "user", email, details={"reason": "invalid_credentials"}, ip_address=ip)
        raise HTTPException(status_code=401, detail="အီးမေးလ် သို့မဟုတ် စကားဝှက် မမှန်ကန်ပါ။")

    raw_token, csrf_token, _ = create_user_session(db, row["id"], config, ip=ip, ua=request.headers.get("user-agent", ""))
    _set_auth_cookies(response, raw_token, csrf_token, config)
    db.record_audit("auth.login_success", "user", row["id"], user_id=row["id"], ip_address=ip)
    row["permissions"] = sorted(get_effective_permissions(row))
    return {"status": "ok", "user": _public_user(row)}


@router.post("/logout")
def logout(request: Request, response: Response) -> dict[str, Any]:
    raw_token = request.cookies.get(SESSION_COOKIE_NAME)
    if raw_token:
        db: DatabaseManager = request.app.state.prod_db
        db.execute("UPDATE user_sessions SET revoked_at = ? WHERE token_hash = ?", (utc_now_iso(), hash_token(raw_token)))
    response.delete_cookie(SESSION_COOKIE_NAME, path="/")
    response.delete_cookie(CSRF_COOKIE_NAME, path="/")
    response.delete_cookie("sabei_demo_mode", path="/")
    return {"status": "ok", "message_my": "စနစ်မှ လုံခြုံစွာ ထွက်ပြီးပါပြီ။"}


@router.get("/me")
def get_me(user: dict[str, Any] = Depends(require_auth)) -> dict[str, Any]:
    return {"user": _public_user(user)}


@router.patch("/preferences")
def update_preferences(
    payload: UpdatePreferencesRequest,
    request: Request,
    user: dict[str, Any] = Depends(require_auth),
) -> dict[str, Any]:
    db: DatabaseManager = request.app.state.prod_db
    lang = payload.language if payload.language in {"my", "en"} else user.get("language", "my")
    theme = payload.theme if payload.theme in {"light", "dark"} else user.get("theme", "light")
    numerals = payload.numeral_style if payload.numeral_style in {"arabic", "burmese"} else user.get("numeral_style", "arabic")
    display_name = (payload.display_name or user["display_name"]).strip()[:100]
    preferred_address = (payload.preferred_address or user.get("preferred_address") or display_name).strip()[:60]
    notif_json = json.dumps(payload.notification_prefs, ensure_ascii=False) if payload.notification_prefs is not None else (user.get("notification_prefs_json") or "{}")

    db.execute(
        """
        UPDATE users SET display_name = ?, preferred_address = ?, language = ?, theme = ?,
            numeral_style = ?, notification_prefs_json = ?, updated_at = ?
        WHERE id = ?
        """,
        (display_name, preferred_address, lang, theme, numerals, notif_json, utc_now_iso(), user["id"]),
    )
    updated = db.fetch_one("SELECT * FROM users WHERE id = ?", (user["id"],))
    assert updated is not None
    updated["permissions"] = user["permissions"]
    return {"status": "ok", "user": _public_user(updated)}


# ---------------------------------------------------------------------------
# Invitations (Business Owner -> staff_member ONLY; Technical Admin -> any role)
# ---------------------------------------------------------------------------

@router.get("/invitations")
def list_invitations(request: Request, user: dict[str, Any] = Depends(require_permission("staff.manage"))) -> dict[str, Any]:
    db: DatabaseManager = request.app.state.prod_db
    if user["role_key"] == ROLE_TECHNICAL_ADMIN:
        rows = db.fetch_all(
            "SELECT id, invitee_name, preferred_address, invitee_email, role_key, expires_at, redeemed_at, revoked_at, created_at FROM invitations ORDER BY created_at DESC"
        )
    else:
        rows = db.fetch_all(
            "SELECT id, invitee_name, preferred_address, invitee_email, role_key, expires_at, redeemed_at, revoked_at, created_at FROM invitations WHERE role_key = ? ORDER BY created_at DESC",
            (ROLE_STAFF_MEMBER,),
        )
    return {"invitations": rows}


@router.post("/invitations")
def create_invitation(
    payload: CreateInviteRequest,
    request: Request,
    user: dict[str, Any] = Depends(require_permission("staff.manage")),
) -> dict[str, Any]:
    config: AppConfig = request.app.state.config
    if payload.role_key not in ROLE_DEFINITIONS:
        raise HTTPException(status_code=400, detail="Invalid role_key.")

    # Section 7 & 26: Initial release is restricted to TWO users (Thet & Mother) until staff onboarding is enabled
    if not config.allow_staff_onboarding:
        if payload.role_key == ROLE_STAFF_MEMBER:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="ကနဦး ၂ ဦးသီးသန့် ဗားရှင်းတွင် ရုံးဝန်ထမ်းအသစ် ဖိတ်ကြားမှုကို ပိတ်ထားပါသည်။ (Staff onboarding is disabled in the initial two-user release.)",
            )
        if user["role_key"] != ROLE_TECHNICAL_ADMIN:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="ကနဦး ၂ ဦးသီးသန့် ဗားရှင်းတွင် Technical Administrator မှသာ ဖိတ်ကြားလင့်ခ် ထုတ်ပေးနိုင်ပါသည်။",
            )
        db_chk: DatabaseManager = request.app.state.prod_db
        active_cnt = (db_chk.fetch_one("SELECT COUNT(*) AS c FROM users WHERE is_active = 1") or {}).get("c", 0)
        if active_cnt >= config.initial_max_users:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="ကနဦး ၂ ဦး (Thet နှင့် မေမေ) အကောင့်ပြည့်ပြီးဖြစ်ပါသည်။ နောက်ထပ်အကောင့်များအတွက် SABEI_ALLOW_STAFF_ONBOARDING=1 ဖွင့်ရန် လိုအပ်ပါသည်။",
            )

    # Section 8: Business Owner can invite ordinary staff ONLY — NEVER Technical Admin or Business Owner!
    if user["role_key"] != ROLE_TECHNICAL_ADMIN and payload.role_key != ROLE_STAFF_MEMBER:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="လုပ်ငန်းပိုင်ရှင်သည် ရုံးဝန်ထမ်း (Staff Member) ကိုသာ ဖိတ်ကြားနိုင်ပါသည်။ Technical Administrator ခွင့်ပြုချက် မပေးနိုင်ပါ။",
        )

    # Filter forbidden permissions out of staff_permissions
    safe_staff_perms = {
        k: bool(v) for k, v in (payload.staff_permissions or {}).items()
        if k not in STAFF_FORBIDDEN_PERMISSIONS
    }

    db: DatabaseManager = request.app.state.prod_db
    raw_token = secrets.token_urlsafe(28)
    inv_id = new_id("inv")
    now = utc_now_iso()
    exp = (datetime.now(timezone.utc) + timedelta(days=payload.expires_days)).replace(microsecond=0).isoformat()
    inv_email = payload.invitee_email.strip().lower() if payload.invitee_email else None
    pref_addr = (payload.preferred_address or payload.invitee_name).strip()

    db.execute(
        """
        INSERT INTO invitations (
            id, token_hash, invitee_name, preferred_address, invitee_email, role_key,
            staff_permissions_json, created_by, expires_at, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            inv_id, hash_token(raw_token), payload.invitee_name.strip(),
            pref_addr, inv_email, payload.role_key,
            json.dumps(safe_staff_perms, ensure_ascii=False),
            user["id"], exp, now,
        ),
    )
    base_url = str(request.base_url).rstrip("/")
    invite_url = f"{base_url}/?invite={raw_token}"
    db.record_audit("auth.invite_create", "invitation", inv_id, user_id=user["id"], details={"role_key": payload.role_key, "invitee_name": payload.invitee_name})
    return {"id": inv_id, "invite_token": raw_token, "invite_url": invite_url, "expires_at": exp, "role_key": payload.role_key}


@router.post("/invitations/{invite_id}/revoke")
def revoke_invitation(
    invite_id: str,
    request: Request,
    user: dict[str, Any] = Depends(require_permission("staff.manage")),
) -> dict[str, Any]:
    db: DatabaseManager = request.app.state.prod_db
    inv = db.fetch_one("SELECT * FROM invitations WHERE id = ?", (invite_id,))
    if not inv:
        raise HTTPException(status_code=404, detail="Invitation not found.")
    if user["role_key"] != ROLE_TECHNICAL_ADMIN and inv["role_key"] != ROLE_STAFF_MEMBER:
        raise HTTPException(status_code=403, detail="Cannot revoke non-staff invitation.")
    db.execute("UPDATE invitations SET revoked_at = ? WHERE id = ? AND redeemed_at IS NULL", (utc_now_iso(), invite_id))
    db.record_audit("auth.invite_revoke", "invitation", invite_id, user_id=user["id"])
    return {"status": "revoked"}


@router.get("/invitations/verify/{token}")
def verify_invitation_token(token: str, request: Request) -> dict[str, Any]:
    db: DatabaseManager = request.app.state.prod_db
    inv = db.fetch_one(
        "SELECT id, invitee_name, preferred_address, invitee_email, role_key, expires_at, redeemed_at, revoked_at FROM invitations WHERE token_hash = ?",
        (hash_token(token),),
    )
    if not inv:
        raise HTTPException(status_code=404, detail="ဖိတ်ကြားလင့်ခ် မမှန်ကန်ပါ။")
    if inv.get("redeemed_at") or inv.get("revoked_at"):
        raise HTTPException(status_code=400, detail="ဤဖိတ်ကြားလင့်ခ်ကို အသုံးပြုပြီးသား သို့မဟုတ် ပယ်ဖျက်ပြီးသား ဖြစ်ပါသည်။")
    exp = datetime.fromisoformat(inv["expires_at"])
    if exp.tzinfo is None:
        exp = exp.replace(tzinfo=timezone.utc)
    if exp < datetime.now(timezone.utc):
        raise HTTPException(status_code=400, detail="ဖိတ်ကြားလင့်ခ် သက်တမ်းကုန်ဆုံးသွားပါပြီ။")
    return {
        "valid": True,
        "invitee_name": inv["invitee_name"],
        "preferred_address": inv["preferred_address"],
        "invitee_email": inv["invitee_email"],
        "role_key": inv["role_key"],
        "role_name_my": ROLE_DEFINITIONS[inv["role_key"]]["name_my"],
    }


@router.post("/invitations/redeem")
def redeem_invitation(payload: RedeemInviteRequest, request: Request, response: Response) -> dict[str, Any]:
    """Atomic single-use invitation redemption immune to concurrent double-redemption races."""
    db: DatabaseManager = request.app.state.prod_db
    config: AppConfig = request.app.state.config
    email = payload.email.strip().lower()
    try:
        pw_hash = hash_password(payload.password)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    now = utc_now_iso()
    uid = new_id("usr")
    tok_h = hash_token(payload.token)

    with db.transaction(exclusive=True, lock_key=f"auth:invite:{tok_h[:16]}") as tx:
        inv = tx.fetch_one("SELECT * FROM invitations WHERE token_hash = ?", (tok_h,))
        if not inv or inv.get("redeemed_at") or inv.get("revoked_at"):
            raise HTTPException(status_code=400, detail="ဖိတ်ကြားလင့်ခ် မမှန်ကန်ပါ သို့မဟုတ် အသုံးပြုပြီးသား ဖြစ်ပါသည်။")
        exp = datetime.fromisoformat(inv["expires_at"])
        if exp.tzinfo is None:
            exp = exp.replace(tzinfo=timezone.utc)
        if exp < datetime.now(timezone.utc):
            raise HTTPException(status_code=400, detail="ဖိတ်ကြားလင့်ခ် သက်တမ်းကုန်ဆုံးသွားပါပြီ။")
        if inv.get("invitee_email") and inv["invitee_email"].lower() != email:
            raise HTTPException(status_code=400, detail="ဤဖိတ်ကြားလင့်ခ်သည် သတ်မှတ်ထားသော အီးမေးလ်အတွက်သာ ဖြစ်ပါသည်။")
        if tx.fetch_one("SELECT id FROM users WHERE email = ?", (email,)):
            raise HTTPException(status_code=409, detail="ဤအီးမေးလ်ဖြင့် အကောင့်ရှိပြီးသား ဖြစ်ပါသည်။")

        # Atomic conditional consume: guarantees at most ONE concurrent request succeeds!
        consumed = tx.execute(
            "UPDATE invitations SET redeemed_at = ? WHERE id = ? AND redeemed_at IS NULL AND revoked_at IS NULL",
            (now, inv["id"]),
        )
        if consumed != 1:
            raise HTTPException(status_code=400, detail="ဤဖိတ်ကြားလင့်ခ်ကို အသုံးပြုပြီးသား ဖြစ်ပါသည်။")

        dname = (payload.display_name or inv["invitee_name"]).strip()
        paddr = (payload.preferred_address or inv.get("preferred_address") or dname).strip()
        tx.execute(
            """
            INSERT INTO users (
                id, email, password_hash, display_name, preferred_address, role_key,
                staff_permissions_json, language, theme, numeral_style, is_active, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, 'my', 'light', 'arabic', 1, ?, ?)
            """,
            (uid, email, pw_hash, dname, paddr, inv["role_key"], inv.get("staff_permissions_json") or "{}", now, now),
        )
        tx.execute("UPDATE invitations SET redeemed_by = ? WHERE id = ?", (uid, inv["id"]))

    raw_token, csrf_token, _ = create_user_session(db, uid, config, ip=(request.client.host if request.client else ""), ua=request.headers.get("user-agent", ""))
    _set_auth_cookies(response, raw_token, csrf_token, config)
    db.record_audit("auth.invite_redeem", "user", uid, user_id=uid, details={"role_key": inv["role_key"]})
    row = db.fetch_one("SELECT * FROM users WHERE id = ?", (uid,))
    assert row is not None
    row["permissions"] = sorted(get_effective_permissions(row))
    return {"status": "ok", "user": _public_user(row)}


# ---------------------------------------------------------------------------
# User & Staff Management (Section 8)
# ---------------------------------------------------------------------------

@router.get("/users")
def list_users(request: Request, user: dict[str, Any] = Depends(require_permission("staff.manage"))) -> dict[str, Any]:
    db: DatabaseManager = request.app.state.prod_db
    if user["role_key"] == ROLE_TECHNICAL_ADMIN:
        rows = db.fetch_all("SELECT id, email, display_name, preferred_address, role_key, staff_permissions_json, language, theme, is_active, last_login_at, created_at FROM users ORDER BY created_at ASC")
        allowed_roles = ROLE_DEFINITIONS
    else:
        rows = db.fetch_all(
            "SELECT id, email, display_name, preferred_address, role_key, staff_permissions_json, language, theme, is_active, last_login_at, created_at FROM users WHERE role_key IN (?, ?) ORDER BY created_at ASC",
            (ROLE_BUSINESS_OWNER, ROLE_STAFF_MEMBER),
        )
        allowed_roles = {ROLE_STAFF_MEMBER: ROLE_DEFINITIONS[ROLE_STAFF_MEMBER]}
    return {"users": rows, "roles": allowed_roles}


@router.patch("/users/{target_user_id}")
def update_user_admin(
    target_user_id: str,
    payload: UpdateUserAdminRequest,
    request: Request,
    user: dict[str, Any] = Depends(require_permission("staff.manage")),
) -> dict[str, Any]:
    db: DatabaseManager = request.app.state.prod_db
    existing = db.fetch_one("SELECT * FROM users WHERE id = ?", (target_user_id,))
    if not existing:
        raise HTTPException(status_code=404, detail="User not found.")

    is_admin = user["role_key"] == ROLE_TECHNICAL_ADMIN

    # Business Owner can ONLY manage ordinary staff accounts and NEVER escalate roles!
    if not is_admin:
        if existing["role_key"] != ROLE_STAFF_MEMBER:
            raise HTTPException(
                status_code=403,
                detail="လုပ်ငန်းပိုင်ရှင်သည် ရုံးဝန်ထမ်း (Staff Member) အကောင့်များကိုသာ ပြင်ဆင်/ပိတ်သိမ်းနိုင်ပါသည်။",
            )
        if payload.role_key is not None and payload.role_key != ROLE_STAFF_MEMBER:
            raise HTTPException(
                status_code=403,
                detail="လုပ်ငန်းပိုင်ရှင်သည် Technical Administrator သို့မဟုတ် Business Owner အဆင့်သို့ တိုးမြှင့်ခွင့် မရှိပါ။",
            )

    new_role = payload.role_key if (payload.role_key in ROLE_DEFINITIONS and is_admin) else existing["role_key"]
    new_active = (1 if payload.is_active else 0) if payload.is_active is not None else existing["is_active"]

    # Section 8: Protect the FINAL active Technical Administrator against accidental demotion or deactivation!
    if existing["role_key"] == ROLE_TECHNICAL_ADMIN and (new_role != ROLE_TECHNICAL_ADMIN or new_active == 0):
        active_admins = (db.fetch_one(
            "SELECT COUNT(*) AS c FROM users WHERE role_key = ? AND is_active = 1 AND id != ?",
            (ROLE_TECHNICAL_ADMIN, target_user_id),
        ) or {}).get("c", 0)
        if active_admins < 1:
            raise HTTPException(
                status_code=400,
                detail="နောက်ဆုံးကျန်ရှိသော Technical Administrator အကောင့်ကို ပိတ်သိမ်းခြင်း သို့မဟုတ် အဆင့်လျှော့ခြင်း မပြုနိုင်ပါ။",
            )

    if payload.staff_permissions is not None:
        safe_perms = {k: bool(v) for k, v in payload.staff_permissions.items() if k not in STAFF_FORBIDDEN_PERMISSIONS}
        new_perms_json = json.dumps(safe_perms, ensure_ascii=False)
    else:
        new_perms_json = existing["staff_permissions_json"]

    new_dname = (payload.display_name or existing["display_name"]).strip()[:100]
    new_paddr = (payload.preferred_address or existing["preferred_address"]).strip()[:60]
    now = utc_now_iso()

    db.execute(
        """
        UPDATE users SET role_key = ?, staff_permissions_json = ?, is_active = ?,
            display_name = ?, preferred_address = ?, updated_at = ?
        WHERE id = ?
        """,
        (new_role, new_perms_json, new_active, new_dname, new_paddr, now, target_user_id),
    )

    # Deactivating a user immediately revokes all their active sessions!
    if new_active == 0:
        db.execute("UPDATE user_sessions SET revoked_at = ? WHERE user_id = ? AND revoked_at IS NULL", (now, target_user_id))

    db.record_audit("admin.user_update", "user", target_user_id, user_id=user["id"], details={"role_key": new_role, "is_active": bool(new_active)})
    return {"status": "ok"}


# ---------------------------------------------------------------------------
# Safe Single-Use Password Reset Workflow (Section 7)
# ---------------------------------------------------------------------------

@router.post("/password-reset/create")
def create_password_reset_token(
    payload: CreatePasswordResetRequest,
    request: Request,
    user: dict[str, Any] = Depends(require_permission("staff.manage")),
) -> dict[str, Any]:
    db: DatabaseManager = request.app.state.prod_db
    target = db.fetch_one("SELECT id, role_key, display_name FROM users WHERE id = ?", (payload.target_user_id,))
    if not target:
        raise HTTPException(status_code=404, detail="User not found.")
    if user["role_key"] != ROLE_TECHNICAL_ADMIN and target["role_key"] != ROLE_STAFF_MEMBER:
        raise HTTPException(status_code=403, detail="Only staff passwords may be reset by Business Owner.")

    raw_token = secrets.token_urlsafe(28)
    now = utc_now_iso()
    exp = (datetime.now(timezone.utc) + timedelta(hours=1)).replace(microsecond=0).isoformat()
    rid = new_id("pwr")
    db.execute(
        "INSERT INTO password_reset_tokens (id, user_id, token_hash, expires_at, created_by, created_at) VALUES (?, ?, ?, ?, ?, ?)",
        (rid, target["id"], hash_token(raw_token), exp, user["id"], now),
    )
    base_url = str(request.base_url).rstrip("/")
    db.record_audit("auth.password_reset_issued", "user", target["id"], user_id=user["id"])
    return {
        "reset_id": rid,
        "reset_token": raw_token,
        "reset_url": f"{base_url}/?reset={raw_token}",
        "expires_at": exp,
    }


@router.post("/password-reset/complete")
def complete_password_reset(payload: CompletePasswordResetRequest, request: Request) -> dict[str, Any]:
    db: DatabaseManager = request.app.state.prod_db
    try:
        new_hash = hash_password(payload.new_password)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    now = utc_now_iso()
    tok_h = hash_token(payload.token)
    with db.transaction(exclusive=True, lock_key=f"auth:pwreset:{tok_h[:16]}") as tx:
        rec = tx.fetch_one("SELECT * FROM password_reset_tokens WHERE token_hash = ?", (tok_h,))
        if not rec or rec.get("used_at"):
            raise HTTPException(status_code=400, detail="စကားဝှက်ပြန်လည်သတ်မှတ်ရန် လင့်ခ် မမှန်ကန်ပါ သို့မဟုတ် အသုံးပြုပြီးသားဖြစ်ပါသည်။")
        exp = datetime.fromisoformat(rec["expires_at"])
        if exp.tzinfo is None:
            exp = exp.replace(tzinfo=timezone.utc)
        if exp < datetime.now(timezone.utc):
            raise HTTPException(status_code=400, detail="စကားဝှက်ပြန်လည်သတ်မှတ်ရန် လင့်ခ် သက်တမ်းကုန်ဆုံးသွားပါပြီ။")
        consumed = tx.execute(
            "UPDATE password_reset_tokens SET used_at = ? WHERE id = ? AND used_at IS NULL",
            (now, rec["id"]),
        )
        if consumed != 1:
            raise HTTPException(status_code=400, detail="Token already used.")
        tx.execute("UPDATE users SET password_hash = ?, updated_at = ? WHERE id = ?", (new_hash, now, rec["user_id"]))
        # Revoke all existing sessions on password reset
        tx.execute("UPDATE user_sessions SET revoked_at = ? WHERE user_id = ? AND revoked_at IS NULL", (now, rec["user_id"]))

    db.record_audit("auth.password_reset_completed", "user", rec["user_id"], user_id=rec["user_id"])
    return {"status": "ok", "message_my": "စကားဝှက်အသစ် သတ်မှတ်ပြီးပါပြီ။ စကားဝှက်အသစ်ဖြင့် ပြန်လည်ဝင်ရောက်ပါ။"}


# ---------------------------------------------------------------------------
# Primary Zero-Cost Google OAuth 2.0 Sign-In (Exact Two-User Allowlist — Section 6)
# ---------------------------------------------------------------------------

def verify_google_id_token(
    raw_id_token: str,
    *,
    expected_client_id: str,
    expected_email: str | None = None,
    expected_sub: str | None = None,
    request_adapter: Any = None,
    certs_url: str | None = None,
) -> tuple[bool, str, dict[str, Any] | None]:
    """Cryptographically verify a Google OIDC ID token using Google's official `google-auth` library.

    Validates:
    1. Cryptographic RS256 signature against Google's official public certificates (JWKS/certs)
    2. Issuer (`iss` must be https://accounts.google.com or accounts.google.com)
    3. Audience (`aud` must strictly equal expected_client_id)
    4. Mandatory expiration (`exp` must be present, numeric, and strictly unexpired)
    5. Verified email (`email_verified` must be True and `email` non-empty)
    6. Unique subject identifier (`sub` must be non-empty and match expected_sub if provided)
    """
    if not raw_id_token or not isinstance(raw_id_token, str):
        return False, "Missing Google ID token.", None
    if not expected_client_id:
        return False, "Google OAuth client ID is not configured.", None

    adapter = request_adapter or google_auth_requests.Request()
    verify_kwargs: dict[str, Any] = {"audience": expected_client_id}
    if certs_url:
        verify_kwargs["certs_url"] = certs_url

    try:
        claims = google_id_token.verify_oauth2_token(raw_id_token, adapter, **verify_kwargs)
    except Exception as exc:
        return False, f"Google ID token cryptographic verification failed: {type(exc).__name__}.", None

    if not isinstance(claims, dict):
        return False, "Invalid Google ID token claims payload.", None

    # 1. Explicit issuer check
    if claims.get("iss") not in {"https://accounts.google.com", "accounts.google.com"}:
        return False, "Invalid Google ID token issuer.", None

    # 2. Explicit audience check
    if claims.get("aud") != expected_client_id:
        return False, "Google ID token audience mismatch.", None

    # 3. Mandatory expiration (`exp` must exist and be strictly in the future)
    exp = claims.get("exp")
    if exp is None or isinstance(exp, bool) or not isinstance(exp, (int, float)):
        return False, "Google ID token is missing mandatory expiration (exp) claim.", None
    now_ts = int(datetime.now(timezone.utc).timestamp())
    if int(exp) <= now_ts:
        return False, "Google ID token has expired.", None

    # 4. Verified email & unique subject identifier
    if claims.get("email_verified") is not True:
        return False, "Google ID token email is not verified.", None
    email = str(claims.get("email") or "").strip().lower()
    sub = str(claims.get("sub") or "").strip()
    if not email or not sub:
        return False, "Google ID token is missing required email or subject identifier.", None

    if expected_email and email != expected_email.strip().lower():
        return False, "Google ID token email mismatch.", None
    if expected_sub and sub != expected_sub.strip():
        return False, "Google ID token subject mismatch.", None

    return True, "ok", claims


def resolve_allowlisted_google_user(
    db: DatabaseManager,
    config: AppConfig,
    *,
    verified_email: str,
    google_sub: str,
    google_name: str = "",
) -> dict[str, Any] | None:
    """Strictly allow ONLY the two pre-authorized Google accounts (Thet & Mother) or existing allowlisted users.

    - Auto-provisions Thet (technical_admin, default en) or Mother (business_owner, default my) on first
      verified Google sign-in without requiring manual invitations or separate Sabei passwords.
    - Binds and verifies unique Google subject identifier (`google_sub`) to prevent impersonation.
    - Google One family membership NEVER grants access.
    """
    email = (verified_email or "").strip().lower()
    sub = (google_sub or "").strip()
    if not email or not sub:
        return None

    role_map = config.google_role_allowlist
    assigned_role: str | None = role_map.get(email)

    # When exact two-user Google allowlist env vars are configured, enforce strict membership!
    if role_map and assigned_role is None:
        return None
    if config.allowed_emails and email not in config.allowed_emails and assigned_role is None:
        return None

    with db.transaction(exclusive=True, lock_key=f"auth:google:{email}") as tx:
        user = tx.fetch_one("SELECT * FROM users WHERE email = ?", (email,))
        now = utc_now_iso()
        if user:
            if not user.get("is_active"):
                return None
            if user.get("google_sub") and user["google_sub"] != sub:
                # Subject mismatch protection against account impersonation
                return None
            updates: list[str] = []
            params: list[Any] = []
            if not user.get("google_sub"):
                updates.append("google_sub = ?")
                params.append(sub)
            if assigned_role and user.get("role_key") != assigned_role:
                updates.append("role_key = ?")
                params.append(assigned_role)
            if updates:
                updates.append("updated_at = ?")
                params.extend([now, user["id"]])
                tx.execute(f"UPDATE users SET {', '.join(updates)} WHERE id = ?", tuple(params))
                user = tx.fetch_one("SELECT * FROM users WHERE id = ?", (user["id"],))
        else:
            # Auto-provision ONLY if email is explicitly in the two-user Google allowlist
            if not assigned_role:
                return None
            is_thet = assigned_role == ROLE_TECHNICAL_ADMIN
            uid = new_id("usr")
            dname = "Thet" if is_thet else "Mother"
            paddr = "Thet" if is_thet else "မေမေ"
            default_lang = "en" if is_thet else "my"
            tx.execute(
                """
                INSERT INTO users (
                    id, email, password_hash, display_name, preferred_address, role_key,
                    staff_permissions_json, language, theme, numeral_style, is_active,
                    google_sub, created_at, updated_at
                ) VALUES (?, ?, '!google_oauth_only!', ?, ?, ?, '{}', ?, 'light', 'arabic', 1, ?, ?, ?)
                """,
                (uid, email, dname, paddr, assigned_role, default_lang, sub, now, now),
            )
            user = tx.fetch_one("SELECT * FROM users WHERE id = ?", (uid,))

    if not user:
        return None
    user["permissions"] = sorted(get_effective_permissions(user))
    return user


@router.get("/google/start")
def google_oauth_start(request: Request) -> RedirectResponse:
    """Initiate PKCE Google OAuth 2.0 sign-in with minimal `openid email profile` scope."""
    ip = request.client.host if request.client else "unknown"
    if not rate_limiter.check(f"oauth:{ip}", limit=25, window_seconds=300):
        raise HTTPException(status_code=429, detail="ဝင်ရောက်ရန် ကြိုးစားမှု များလွန်းနေပါသည်။ ခဏအကြာတွင် ပြန်စမ်းပါ။")

    config: AppConfig = request.app.state.config
    db: DatabaseManager = request.app.state.prod_db
    if not config.google_oauth_configured:
        raise HTTPException(status_code=503, detail="Google OAuth is not configured on this server.")
    decision = evaluate_operation(
        db, config, provider_key="google_oauth_free", operation="oauth_start",
        estimated_cost_usd=0.0, pricing_verified_free=True,
    )
    if not decision.allowed:
        raise HTTPException(status_code=503, detail=decision.reason_my)

    state = secrets.token_urlsafe(24)
    verifier = secrets.token_urlsafe(48)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode("ascii")).digest()).rstrip(b"=").decode("ascii")
    redirect_uri = config.google_oauth_redirect_uri or f"{str(request.base_url).rstrip('/')}/api/auth/google/callback"
    params = urlencode({
        "client_id": config.google_oauth_client_id,
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "scope": "openid email profile",
        "state": state,
        "code_challenge": challenge,
        "code_challenge_method": "S256",
        "prompt": "select_account",
    })
    resp = RedirectResponse(url=f"https://accounts.google.com/o/oauth2/v2/auth?{params}", status_code=302)
    resp.set_cookie("sabei_oauth_state", state, httponly=True, samesite="lax", secure=config.cookie_secure, max_age=600, path="/api/auth/google")
    resp.set_cookie("sabei_oauth_verifier", verifier, httponly=True, samesite="lax", secure=config.cookie_secure, max_age=600, path="/api/auth/google")
    return resp


@router.get("/google/callback")
def google_oauth_callback(
    request: Request,
    code: str = "",
    state: str = "",
    error: str = "",
) -> RedirectResponse:
    """Verify Google OAuth code + PKCE + state + ID token claims + strict two-user allowlist."""
    ip = request.client.host if request.client else "unknown"
    if not rate_limiter.check(f"oauth_cb:{ip}", limit=25, window_seconds=300):
        raise HTTPException(status_code=429, detail="ဝင်ရောက်ရန် ကြိုးစားမှု များလွန်းနေပါသည်။ ခဏအကြာတွင် ပြန်စမ်းပါ။")

    config: AppConfig = request.app.state.config
    db: DatabaseManager = request.app.state.prod_db
    if error or not code:
        raise HTTPException(status_code=400, detail="Google sign-in was cancelled or failed.")
    cookie_state = request.cookies.get("sabei_oauth_state", "")
    verifier = request.cookies.get("sabei_oauth_verifier", "")
    if not cookie_state or not state or not hmac.compare_digest(cookie_state, state):
        raise HTTPException(status_code=400, detail="Invalid OAuth state parameter.")

    redirect_uri = config.google_oauth_redirect_uri or f"{str(request.base_url).rstrip('/')}/api/auth/google/callback"
    tok_resp = requests.post(
        "https://oauth2.googleapis.com/token",
        data={
            "client_id": config.google_oauth_client_id,
            "client_secret": config.google_oauth_client_secret,
            "code": code,
            "code_verifier": verifier,
            "grant_type": "authorization_code",
            "redirect_uri": redirect_uri,
        },
        timeout=15,
    )
    if tok_resp.status_code >= 400:
        raise HTTPException(status_code=401, detail="Unable to verify Google OAuth token.")
    tok_data = tok_resp.json() or {}
    id_token_raw = tok_data.get("id_token", "")
    if not id_token_raw:
        raise HTTPException(status_code=401, detail="Google OAuth response is missing mandatory ID token.")

    # Cryptographically verify Google ID token signature, iss, aud, mandatory exp, email_verified, and sub
    ok_idt, idt_err, verified_claims = verify_google_id_token(
        id_token_raw,
        expected_client_id=config.google_oauth_client_id,
    )
    if not ok_idt or not verified_claims:
        db.record_audit(
            "auth.google_id_token_invalid",
            "oauth",
            "google",
            details={"reason": idt_err},
            ip_address=ip,
        )
        raise HTTPException(status_code=401, detail=idt_err)

    verified_email = str(verified_claims.get("email", "")).strip().lower()
    verified_sub = str(verified_claims.get("sub", "")).strip()
    verified_name = str(verified_claims.get("name", "")).strip()

    user = resolve_allowlisted_google_user(
        db,
        config,
        verified_email=verified_email,
        google_sub=verified_sub,
        google_name=verified_name,
    )
    if not user:
        db.record_audit(
            "auth.google_oauth_denied",
            "user",
            verified_email or "unknown",
            details={"reason": "not_in_authorized_allowlist"},
            ip_address=ip,
        )
        raise HTTPException(
            status_code=403,
            detail="ဤ Google အကောင့်သည် Sabei Studio တွင် ခွင့်ပြုထားသော အသုံးပြုသူစာရင်း၌ မပါဝင်ပါ။ (Account not allowlisted.)",
        )

    raw_token, csrf_token, _ = create_user_session(
        db, user["id"], config, ip=ip, ua=request.headers.get("user-agent", "")
    )
    resp = RedirectResponse(url="/", status_code=302)
    _set_auth_cookies(resp, raw_token, csrf_token, config)
    resp.delete_cookie("sabei_oauth_state", path="/api/auth/google")
    resp.delete_cookie("sabei_oauth_verifier", path="/api/auth/google")
    db.record_audit("auth.google_oauth_success", "user", user["id"], user_id=user["id"], ip_address=ip)
    return resp
