"""SABEI STUDIO v1.2 Final Security Correction & Release Regression Tests.

Verifies all v1.2 final security & release requirements with REAL RS256 cryptographic JWT signing:
- Official `google-auth` cryptographic signature verification (valid cert passes; tampered payload or wrong RSA key fails)
- Mandatory `exp` claim check (missing exp rejected; expired token rejected)
- Strict `aud`, `iss`, `email_verified`, and `sub` verification; missing `id_token` rejected
- PKCE (`S256`), OAuth `state` validation, minimal `openid email profile` scopes, secure sessions
- Exact two authorized Google identities (Thet & Mother) with auto-provisioning, role assignment, and unauthorized rejection
- Preserved emergency Technical Administrator recovery mechanism
- Optional Supabase permanent cloud storage strictly blocked until transactional upload accounting exists
- Complete removal of server video processing & privacy-safe public /api/health
"""

from __future__ import annotations

import datetime as dt
import json
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch
from urllib.parse import parse_qs, urlparse

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID
from fastapi.testclient import TestClient
from google.auth import crypt as google_crypt
from google.auth import jwt as google_jwt

from sabei_studio import __version__
from sabei_studio.config import AppConfig
from sabei_studio.routers.auth_router import verify_google_id_token
from sabei_studio.security import ROLE_BUSINESS_OWNER, ROLE_TECHNICAL_ADMIN, rate_limiter
from sabei_studio.services.storage_service import StorageBackendDisabledError, create_storage_backend
from sabei_studio.web import create_app


def _generate_rsa_signer_and_cert_pem(kid: str) -> tuple[google_crypt.RSASigner, str]:
    """Generate a real 2048-bit RSA keypair + self-signed X.509 cert PEM for deterministic RS256 testing."""
    priv_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    priv_pem = priv_key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    )
    subject = issuer = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, f"test-google-{kid}")])
    now = dt.datetime.now(dt.timezone.utc)
    cert = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(issuer)
        .public_key(priv_key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - dt.timedelta(days=1))
        .not_valid_after(now + dt.timedelta(days=30))
        .sign(priv_key, hashes.SHA256())
    )
    cert_pem = cert.public_bytes(serialization.Encoding.PEM).decode("ascii")
    signer = google_crypt.RSASigner.from_string(priv_pem, key_id=kid)
    return signer, cert_pem


class _CertsTransportAdapter:
    """Mock `google.auth.transport.Request` serving our real test X.509 public certificate map."""

    def __init__(self, certs_map: dict[str, str]) -> None:
        self._body = json.dumps(certs_map).encode("utf-8")

    def __call__(self, url: str, method: str = "GET", **kwargs):
        resp = MagicMock()
        resp.status = 200
        resp.data = self._body
        resp.headers = {"cache-control": "max-age=60"}
        return resp


class TestV12FinalRelease(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.good_kid = "sabei-test-kid-1"
        cls.good_signer, cls.good_cert_pem = _generate_rsa_signer_and_cert_pem(cls.good_kid)
        cls.attacker_signer, _ = _generate_rsa_signer_and_cert_pem(cls.good_kid)
        cls.certs_adapter = _CertsTransportAdapter({cls.good_kid: cls.good_cert_pem})

    def setUp(self) -> None:
        rate_limiter.reset()
        self.tmp = tempfile.TemporaryDirectory()
        self.data_dir = Path(self.tmp.name)
        self.cfg = AppConfig(
            env="development",
            data_dir=self.data_dir,
            cookie_secure=False,
            csrf_enabled=True,
            allow_staff_onboarding=False,
            permanent_storage_enabled=False,
            google_drive_enabled=False,
            google_oauth_client_id="sabei-client-id-123.apps.googleusercontent.com",
            google_oauth_client_secret="sabei-secret-xyz",
            google_oauth_redirect_uri="http://testserver/api/auth/google/callback",
            thet_google_email="thet.owner@gmail.com",
            mother_google_email="mother.founder@gmail.com",
        )
        self.app = create_app(self.cfg)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def _sign_token(self, claims: dict, *, signer=None) -> str:
        raw = google_jwt.encode(signer or self.good_signer, claims)
        return raw.decode("ascii") if isinstance(raw, bytes) else raw

    def _oauth_sign_in(
        self,
        client: TestClient,
        *,
        email: str,
        sub: str,
        name: str = "User",
        id_token_override: str | None = None,
        omit_id_token: bool = False,
    ) -> int:
        r_start = client.get("/api/auth/google/start", follow_redirects=False)
        self.assertEqual(r_start.status_code, 302)
        loc = urlparse(r_start.headers["location"])
        qs = parse_qs(loc.query)
        state = qs["state"][0]
        # Verify minimal identity scopes ONLY & PKCE S256
        self.assertEqual(qs["scope"][0], "openid email profile")
        self.assertEqual(qs["code_challenge_method"][0], "S256")

        if omit_id_token:
            tok_payload = {"access_token": "ya29.fake_access"}
        else:
            id_tok = id_token_override or self._sign_token({
                "iss": "https://accounts.google.com",
                "aud": self.cfg.google_oauth_client_id,
                "iat": int(time.time()) - 10,
                "exp": int(time.time()) + 3600,
                "email": email,
                "email_verified": True,
                "sub": sub,
                "name": name,
            })
            tok_payload = {"access_token": "ya29.fake_access", "id_token": id_tok}

        tok_resp = MagicMock(status_code=200)
        tok_resp.json.return_value = tok_payload

        with patch("sabei_studio.routers.auth_router.requests.post", return_value=tok_resp), \
             patch("sabei_studio.routers.auth_router.google_auth_requests.Request", return_value=self.certs_adapter):
            r_cb = client.get(
                f"/api/auth/google/callback?code=auth_code_123&state={state}",
                follow_redirects=False,
            )
        return r_cb.status_code

    def test_01_public_health_is_privacy_safe_and_version_120(self) -> None:
        c = TestClient(self.app)
        r = c.get("/api/health")
        self.assertEqual(r.status_code, 200)
        body = r.json()
        self.assertEqual(body, {"status": "ok", "app": "SABEI STUDIO", "version": "1.2.0"})
        self.assertEqual(__version__, "1.2.0")
        for forbidden_key in ("database", "storage", "table_count", "migrations", "users", "secrets"):
            self.assertNotIn(forbidden_key, body)

    def test_02_cryptographic_id_token_rejects_bad_sig_missing_exp_expired_bad_aud_and_unverified(self) -> None:
        cid = self.cfg.google_oauth_client_id
        now = int(time.time())

        # Valid cryptographically signed token passes!
        good_tok = self._sign_token({
            "iss": "https://accounts.google.com", "aud": cid,
            "iat": now - 5, "exp": now + 600,
            "email": "mother.founder@gmail.com", "email_verified": True, "sub": "sub_123",
        })
        ok, err, claims = verify_google_id_token(good_tok, expected_client_id=cid, request_adapter=self.certs_adapter)
        self.assertTrue(ok, err)
        self.assertEqual(claims["sub"], "sub_123")

        # 1. Invalid signature (signed by wrong private key!) -> REJECTED
        forged_tok = self._sign_token(
            {
                "iss": "https://accounts.google.com", "aud": cid,
                "iat": now - 5, "exp": now + 600,
                "email": "thet.owner@gmail.com", "email_verified": True, "sub": "sub_forged",
            },
            signer=self.attacker_signer,
        )
        ok_sig, _, _ = verify_google_id_token(forged_tok, expected_client_id=cid, request_adapter=self.certs_adapter)
        self.assertFalse(ok_sig, "Token signed with attacker key must fail cryptographic verification")

        # 2. Tampered payload on valid token -> REJECTED
        parts = good_tok.split(".")
        tampered = f"{parts[0]}.{parts[1]}A.{parts[2]}"
        ok_tamp, _, _ = verify_google_id_token(tampered, expected_client_id=cid, request_adapter=self.certs_adapter)
        self.assertFalse(ok_tamp, "Tampered token must fail cryptographic verification")

        # 3. Missing mandatory `exp` claim (even with valid signature!) -> REJECTED by google-auth & explicit guard
        no_exp_tok = self._sign_token({
            "iss": "https://accounts.google.com", "aud": cid,
            "iat": now - 5,
            "email": "thet.owner@gmail.com", "email_verified": True, "sub": "sub_noexp",
        })
        ok_noexp, err_noexp, _ = verify_google_id_token(no_exp_tok, expected_client_id=cid, request_adapter=self.certs_adapter)
        self.assertFalse(ok_noexp, "Token missing mandatory exp claim must be rejected")
        self.assertTrue("exp" in err_noexp.lower() or "malformederror" in err_noexp.lower(), err_noexp)

        # 4. Expired token -> REJECTED
        expired_tok = self._sign_token({
            "iss": "https://accounts.google.com", "aud": cid,
            "iat": now - 7200, "exp": now - 600,
            "email": "thet.owner@gmail.com", "email_verified": True, "sub": "sub_exp",
        })
        ok_exp, _, _ = verify_google_id_token(expired_tok, expected_client_id=cid, request_adapter=self.certs_adapter)
        self.assertFalse(ok_exp, "Expired token must be rejected")

        # 5. Incorrect audience (`aud`) -> REJECTED
        bad_aud_tok = self._sign_token({
            "iss": "https://accounts.google.com", "aud": "another-app.apps.googleusercontent.com",
            "iat": now - 5, "exp": now + 600,
            "email": "thet.owner@gmail.com", "email_verified": True, "sub": "sub_aud",
        })
        ok_aud, _, _ = verify_google_id_token(bad_aud_tok, expected_client_id=cid, request_adapter=self.certs_adapter)
        self.assertFalse(ok_aud, "Token with incorrect audience must be rejected")

        # 6. Wrong issuer (`iss`) -> REJECTED
        bad_iss_tok = self._sign_token({
            "iss": "https://evil.example.com", "aud": cid,
            "iat": now - 5, "exp": now + 600,
            "email": "thet.owner@gmail.com", "email_verified": True, "sub": "sub_iss",
        })
        ok_iss, _, _ = verify_google_id_token(bad_iss_tok, expected_client_id=cid, request_adapter=self.certs_adapter)
        self.assertFalse(ok_iss)

        # 7. Unverified email -> REJECTED
        unver_tok = self._sign_token({
            "iss": "https://accounts.google.com", "aud": cid,
            "iat": now - 5, "exp": now + 600,
            "email": "thet.owner@gmail.com", "email_verified": False, "sub": "sub_unver",
        })
        ok_unv, _, _ = verify_google_id_token(unver_tok, expected_client_id=cid, request_adapter=self.certs_adapter)
        self.assertFalse(ok_unv)

    def test_03_google_oauth_callback_enforces_crypto_two_users_state_and_shared_calendar(self) -> None:
        # Missing ID token in OAuth callback -> 401
        c_missing = TestClient(self.app)
        self.assertEqual(
            self._oauth_sign_in(c_missing, email="thet.owner@gmail.com", sub="s1", omit_id_token=True),
            401,
        )

        # Forged signature in OAuth callback -> 401
        now = int(time.time())
        forged_tok = self._sign_token(
            {
                "iss": "https://accounts.google.com", "aud": self.cfg.google_oauth_client_id,
                "iat": now - 5, "exp": now + 600,
                "email": "thet.owner@gmail.com", "email_verified": True, "sub": "sub_bad",
            },
            signer=self.attacker_signer,
        )
        c_forged = TestClient(self.app)
        self.assertEqual(
            self._oauth_sign_in(c_forged, email="thet.owner@gmail.com", sub="sub_bad", id_token_override=forged_tok),
            401,
        )

        # Invalid OAuth state -> 400
        c_state = TestClient(self.app)
        c_state.get("/api/auth/google/start", follow_redirects=False)
        self.assertEqual(c_state.get("/api/auth/google/callback?code=abc&state=WRONG_STATE").status_code, 400)

        # Thet signs in via verified cryptographic Google ID token (zero invite!)
        thet_client = TestClient(self.app)
        self.assertEqual(
            self._oauth_sign_in(thet_client, email="thet.owner@gmail.com", sub="google_sub_thet_001", name="Thet"),
            302,
        )
        t_me = thet_client.get("/api/auth/me").json()["user"]
        self.assertEqual(t_me["role_key"], ROLE_TECHNICAL_ADMIN)
        self.assertEqual(t_me["language"], "en")
        self.assertEqual(
            thet_client.get("/api/dashboard/home").json()["greeting"]["headline"],
            "Hello, Thet! What problems are we creating today?",
        )

        # Mother signs in via verified cryptographic Google ID token (zero invite!)
        mother_client = TestClient(self.app)
        self.assertEqual(
            self._oauth_sign_in(mother_client, email="mother.founder@gmail.com", sub="google_sub_mother_002", name="Mother"),
            302,
        )
        m_me = mother_client.get("/api/auth/me").json()["user"]
        self.assertEqual(m_me["role_key"], ROLE_BUSINESS_OWNER)
        self.assertEqual(m_me["language"], "my")
        self.assertEqual(
            mother_client.get("/api/dashboard/home").json()["greeting"]["headline"],
            "မင်္ဂလာပါ မေမေ ❤️",
        )

        # Unauthorized 3rd Google account (even with valid cryptographic signature!) -> 403
        stranger = TestClient(self.app)
        self.assertEqual(
            self._oauth_sign_in(stranger, email="family.member@gmail.com", sub="google_sub_family_999"),
            403,
        )

        # Subject impersonation against allowlisted email -> 403
        imposter = TestClient(self.app)
        self.assertEqual(
            self._oauth_sign_in(imposter, email="thet.owner@gmail.com", sub="google_sub_imposter_777"),
            403,
        )

        # Shared two-user calendar: Mother schedules draft, Thet sees the exact same entry
        csrf_m = {"X-CSRF-Token": mother_client.cookies.get("sabei_csrf") or ""}
        drf = mother_client.post(
            "/api/content/drafts",
            headers=csrf_m,
            json={
                "title": "ဂရန်မြေ စစ်ဆေးခြင်း ဗီဒီယိုဇာတ်ညွှန်း",
                "platform": "tiktok",
                "caption_my": "TikTok ပညာပေး ဗီဒီယို အတိုချုပ်",
                "video_script_my": "[0-5s] ဂရန်မြေ စစ်ဆေးနည်း ၃ ချက်",
                "planned_date": "2026-12-22",
                "planned_time": "19:30",
            },
        )
        self.assertEqual(drf.status_code, 200, drf.text)
        cal_thet = thet_client.get("/api/calendar?year=2026&month=12").json()
        self.assertIn("ဂရန်မြေ စစ်ဆေးခြင်း ဗီဒီယိုဇာတ်ညွှန်း", [e.get("title") for e in cal_thet.get("entries", [])])

        # Logout invalidates session cleanly
        self.assertEqual(mother_client.post("/api/auth/logout", headers=csrf_m).status_code, 200)
        self.assertEqual(mother_client.get("/api/auth/me").status_code, 401)

    def test_04_emergency_admin_recovery_preserved_alongside_two_user_google_auth(self) -> None:
        td = tempfile.TemporaryDirectory()
        try:
            with patch.dict(os.environ, {
                "SABEI_ADMIN_EMAIL": "thet.recovery@sabei.test",
                "SABEI_ADMIN_PASSWORD": "EmergencyRecoveryPassword123!",
                "SABEI_ADMIN_NAME": "Thet",
            }):
                rec_cfg = AppConfig(
                    env="development",
                    data_dir=Path(td.name),
                    google_oauth_client_id="cid-123",
                    google_oauth_client_secret="sec-123",
                    thet_google_email="thet.owner@gmail.com",
                    mother_google_email="mother.founder@gmail.com",
                )
                rec_app = create_app(rec_cfg)
            rc = TestClient(rec_app)
            r_login = rc.post("/api/auth/login", json={
                "email": "thet.recovery@sabei.test",
                "password": "EmergencyRecoveryPassword123!",
            })
            self.assertEqual(r_login.status_code, 200)
            self.assertEqual(r_login.json()["user"]["role_key"], ROLE_TECHNICAL_ADMIN)
        finally:
            td.cleanup()

    def test_05_server_video_processing_removed_and_supabase_storage_blocked(self) -> None:
        client = TestClient(self.app)
        self.assertEqual(
            self._oauth_sign_in(client, email="mother.founder@gmail.com", sub="google_sub_mother_002"),
            302,
        )
        csrf = {"X-CSRF-Token": client.cookies.get("sabei_csrf") or ""}

        # Video upload rejected cleanly (400) and video routes return 404
        fake_mp4 = b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 100
        self.assertEqual(
            client.post("/api/media/upload", headers=csrf, files={"file": ("clip.mp4", fake_mp4, "video/mp4")}).status_code,
            400,
        )
        self.assertEqual(client.post("/api/media/med_123/video-brand", headers=csrf, json={}).status_code, 404)
        self.assertEqual(client.get("/api/media/video-jobs/vjb_123").status_code, 404)

        # Optional Supabase permanent storage backend MUST be blocked in BOTH readiness & factory!
        cfg_supa = AppConfig(
            env="production",
            data_dir=self.data_dir,
            database_url="postgresql://sabei_user:Str0ngPass99!@aws-0-ap-southeast-1.pooler.supabase.com:5432/postgres",
            session_secret="9f8e7d6c5b4a32109f8e7d6c5b4a32109f8e7d6c",
            cookie_secure=True,
            permanent_storage_enabled=True,
            storage_backend="supabase",
            supabase_url="https://realproj.supabase.co",
            supabase_service_role_key="service_role_key_long_enough_1234567890",
        )
        ok_prod, errs, _ = cfg_supa.validate_production_prerequisites()
        self.assertFalse(ok_prod)
        self.assertTrue(any("Supabase permanent cloud storage is disabled" in e for e in errs), errs)
        with self.assertRaises(StorageBackendDisabledError):
            create_storage_backend(cfg_supa, is_demo=False, db=self.app.state.prod_db)

        # Production Google OAuth without BOTH allowlisted emails rejected!
        cfg_missing_mother = AppConfig(
            env="production",
            data_dir=self.data_dir,
            database_url="postgresql://sabei_user:Str0ngPass99!@aws-0-ap-southeast-1.pooler.supabase.com:5432/postgres",
            session_secret="9f8e7d6c5b4a32109f8e7d6c5b4a32109f8e7d6c",
            cookie_secure=True,
            permanent_storage_enabled=False,
            google_oauth_client_id="cid-prod-123",
            google_oauth_client_secret="sec-prod-456",
            thet_google_email="thet@gmail.com",
            mother_google_email="",
        )
        ok_m, errs_m, _ = cfg_missing_mother.validate_production_prerequisites()
        self.assertFalse(ok_m)
        self.assertTrue(any("SABEI_MOTHER_GOOGLE_EMAIL" in e for e in errs_m), errs_m)


if __name__ == "__main__":
    unittest.main()
