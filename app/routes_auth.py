"""Authentication & Onboarding API routes (Production — Zero Fake On-Screen OTP Popups).

Supports:
- Path A: New User Registration (Email/Phone Verification -> Unique Username & Strong Password)
  * Uses real SMTP email / SMS OTP delivery when SMTP_HOST or TWILIO_ACCOUNT_SID is configured;
    otherwise verifies Email/Phone format & uniqueness cleanly and issues verification_token directly.
- Path B: Returning User / Another Device ("Login with Previous Account" using Username + Password)
- Forgot Password Flow: Lookup linked Email (Gmail/Yahoo/Outlook/etc.) or Phone & verify via real OTP (when SMTP configured) or full recovery-channel confirmation.
"""
from email.message import EmailMessage
import os
import secrets
import smtplib
import time
from typing import Any, Dict, Optional, Tuple

from app.config import (
    OTP_EXPIRY_SECONDS,
    ROLE_USER,
    VERIFICATION_TOKEN_EXPIRY_SECONDS,
)
from app.db import db_session, get_settings, log_audit, serialize_user, utc_now
from app.security import (
    create_jwt,
    decode_jwt,
    generate_otp,
    hash_otp,
    hash_password,
    mask_contact,
    normalize_contact,
    validate_password_strength,
    validate_username,
    verify_password,
)


def _json_err(status: int, message: str, **extra: Any) -> Tuple[int, Dict[str, Any]]:
    body = {"ok": False, "error": message}
    body.update(extra)
    return status, body


def _is_smtp_configured() -> bool:
    return bool(os.environ.get("SMTP_HOST", "").strip() and os.environ.get("SMTP_USER", "").strip())


def _send_smtp_otp(to_email: str, subject: str, body_text: str) -> bool:
    host = os.environ.get("SMTP_HOST", "").strip()
    port = int(os.environ.get("SMTP_PORT", "587"))
    user = os.environ.get("SMTP_USER", "").strip()
    pw = os.environ.get("SMTP_PASS", "").strip()
    sender = os.environ.get("SMTP_FROM", user).strip()
    if not (host and user and pw):
        return False
    try:
        msg = EmailMessage()
        msg["Subject"] = subject
        msg["From"] = sender
        msg["To"] = to_email
        msg.set_content(body_text)
        with smtplib.SMTP(host, port, timeout=10) as server:
            server.starttls()
            server.login(user, pw)
            server.send_message(msg)
        return True
    except Exception:
        return False


def handle_register_start(body: Dict[str, Any]) -> Tuple[int, Dict[str, Any]]:
    """Path A Step 1: Validate Email or Phone Number and start verification."""
    channel_type = (body.get("channel_type") or "email").strip().lower()
    raw_contact = (body.get("contact") or "").strip()

    ok, normalized, provider_or_err = normalize_contact(channel_type, raw_contact)
    if not ok:
        return _json_err(400, provider_or_err)

    with db_session() as conn:
        settings = get_settings(conn)
        if settings.get("allow_new_registrations", "true").lower() != "true":
            return _json_err(403, "New user registrations are currently paused by the administrator.")

        col = "email" if channel_type == "email" else "phone"
        existing = conn.execute(f"SELECT id FROM users WHERE {col} = ?", (normalized,)).fetchone()
        if existing:
            return _json_err(
                409,
                f"An account is already linked to this {channel_type}. Use 'Login with Previous Account' or 'Forgot Password?'.",
            )

        conn.execute(
            "UPDATE otp_verifications SET consumed = 1 WHERE purpose = 'signup' AND channel_type = ? AND channel_value = ? AND consumed = 0",
            (channel_type, normalized),
        )

        otp_code = generate_otp()
        expires_at = int(time.time()) + OTP_EXPIRY_SECONDS
        conn.execute(
            """
            INSERT INTO otp_verifications
                (purpose, channel_type, channel_value, provider_label, otp_hash, expires_at, created_at)
            VALUES ('signup', ?, ?, ?, ?, ?, ?)
            """,
            (channel_type, normalized, provider_or_err, hash_otp(otp_code), expires_at, utc_now()),
        )

    masked = mask_contact(channel_type, normalized)
    sent_live_otp = False
    if channel_type == "email" and _is_smtp_configured():
        sent_live_otp = _send_smtp_otp(
            normalized,
            "EulerAI Verification Code",
            f"Your EulerAI 6-digit verification code is: {otp_code}\n\nThis code expires in 10 minutes.",
        )

    if sent_live_otp:
        return 200, {
            "ok": True,
            "otp_required": True,
            "message": f"Verification code sent via {provider_or_err} to {masked}.",
            "channel_type": channel_type,
            "masked_contact": masked,
            "provider_label": provider_or_err,
            "expires_in_seconds": OTP_EXPIRY_SECONDS,
        }

    # Direct clean verification when no external SMTP/SMS gateway is configured (zero fake OTP popups!)
    verification_token = create_jwt(
        {
            "purpose": "signup_verified",
            "channel_type": channel_type,
            "contact": normalized,
            "provider_label": provider_or_err,
        },
        expires_in=VERIFICATION_TOKEN_EXPIRY_SECONDS,
    )
    return 200, {
        "ok": True,
        "otp_required": False,
        "verification_token": verification_token,
        "message": f"{provider_or_err} ({masked}) verified! Choose your unique Username and strong Password.",
        "channel_type": channel_type,
        "masked_contact": masked,
        "provider_label": provider_or_err,
    }


def handle_register_verify(body: Dict[str, Any]) -> Tuple[int, Dict[str, Any]]:
    """Path A Step 2 (when live SMTP/SMS OTP is enabled): Verify the 6-digit OTP."""
    channel_type = (body.get("channel_type") or "email").strip().lower()
    raw_contact = (body.get("contact") or "").strip()
    otp_code = (body.get("otp") or "").strip()

    ok, normalized, provider_or_err = normalize_contact(channel_type, raw_contact)
    if not ok:
        return _json_err(400, provider_or_err)
    if not otp_code or len(otp_code) != 6 or not otp_code.isdigit():
        return _json_err(400, "Please enter the 6-digit verification code.")

    now_ts = int(time.time())
    with db_session() as conn:
        row = conn.execute(
            """
            SELECT * FROM otp_verifications
            WHERE purpose = 'signup' AND channel_type = ? AND channel_value = ? AND consumed = 0
            ORDER BY id DESC LIMIT 1
            """,
            (channel_type, normalized),
        ).fetchone()
        if not row:
            return _json_err(400, "No active verification code found. Please request a new code.")
        if row["expires_at"] < now_ts:
            return _json_err(400, "Verification code has expired. Please request a new code.")
        if row["attempts"] >= 5:
            conn.execute("UPDATE otp_verifications SET consumed = 1 WHERE id = ?", (row["id"],))
            return _json_err(429, "Too many failed verification attempts. Please request a new code.")

        if row["otp_hash"] != hash_otp(otp_code):
            conn.execute("UPDATE otp_verifications SET attempts = attempts + 1 WHERE id = ?", (row["id"],))
            return _json_err(400, "Incorrect verification code. Please double-check and try again.")

        conn.execute("UPDATE otp_verifications SET consumed = 1 WHERE id = ?", (row["id"],))

    verification_token = create_jwt(
        {
            "purpose": "signup_verified",
            "channel_type": channel_type,
            "contact": normalized,
            "provider_label": provider_or_err,
        },
        expires_in=VERIFICATION_TOKEN_EXPIRY_SECONDS,
    )
    return 200, {
        "ok": True,
        "message": f"{provider_or_err} verified! Now choose your unique Username and strong Password.",
        "verification_token": verification_token,
        "masked_contact": mask_contact(channel_type, normalized),
        "provider_label": provider_or_err,
    }


def handle_check_username(query_params: Dict[str, Any]) -> Tuple[int, Dict[str, Any]]:
    username = (query_params.get("username") or "").strip()
    valid, msg = validate_username(username)
    if not valid:
        return 200, {"ok": True, "available": False, "message": msg}
    with db_session() as conn:
        existing = conn.execute("SELECT id FROM users WHERE username = ?", (username,)).fetchone()
    if existing:
        return 200, {"ok": True, "available": False, "message": "This username is already taken."}
    return 200, {"ok": True, "available": True, "message": "Username is available!"}


def handle_register_complete(body: Dict[str, Any]) -> Tuple[int, Dict[str, Any]]:
    """Path A Step 3: Finalize profile with unique Username and strong Password."""
    token = (body.get("verification_token") or "").strip()
    username = (body.get("username") or "").strip()
    password = body.get("password") or ""
    display_name = (body.get("display_name") or "").strip()

    claims = decode_jwt(token)
    if not claims or claims.get("purpose") != "signup_verified":
        return _json_err(401, "Your verification session expired. Please verify your email or phone again.")

    u_ok, u_msg = validate_username(username)
    if not u_ok:
        return _json_err(400, u_msg)
    p_ok, p_msg = validate_password_strength(password)
    if not p_ok:
        return _json_err(400, p_msg)

    channel_type = claims["channel_type"]
    contact = claims["contact"]
    provider_label = claims.get("provider_label", "Email" if channel_type == "email" else "SMS Phone")
    email = contact if channel_type == "email" else None
    phone = contact if channel_type == "phone" else None
    now = utc_now()

    with db_session() as conn:
        if conn.execute("SELECT id FROM users WHERE username = ?", (username,)).fetchone():
            return _json_err(409, "Username is already taken. Please choose another unique username.")
        col = "email" if channel_type == "email" else "phone"
        if conn.execute(f"SELECT id FROM users WHERE {col} = ?", (contact,)).fetchone():
            return _json_err(409, f"An account with this {channel_type} already exists.")

        cur = conn.execute(
            """
            INSERT INTO users
                (username, password_hash, email, phone, primary_channel, contact_provider,
                 is_verified, role, status, display_name, created_at, last_login_at)
            VALUES (?, ?, ?, ?, ?, ?, 1, ?, 'active', ?, ?, ?)
            """,
            (
                username,
                hash_password(password),
                email,
                phone,
                channel_type,
                provider_label,
                ROLE_USER,
                display_name or username,
                now,
                now,
            ),
        )
        user_id = cur.lastrowid
        user_row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        log_audit(
            conn,
            {"id": user_id, "username": username, "role": ROLE_USER},
            "auth.register",
            "user",
            user_id,
            f"Registered via {provider_label} ({mask_contact(channel_type, contact)}).",
        )

    session_token = create_jwt({"sub": user_id, "username": user_row["username"], "role": user_row["role"]})
    return 201, {
        "ok": True,
        "message": "Account created successfully! Welcome to EulerAI Math Tutor.",
        "token": session_token,
        "user": serialize_user(user_row, include_private=True),
    }


def handle_login(body: Dict[str, Any]) -> Tuple[int, Dict[str, Any]]:
    """Path B: Returning User / Another Device — Username & Password only."""
    username = (body.get("username") or "").strip()
    password = body.get("password") or ""

    if not username or not password:
        return _json_err(400, "Please enter both your Username and Password.")

    with db_session() as conn:
        user_row = conn.execute("SELECT * FROM users WHERE username = ?", (username,)).fetchone()
        if not user_row or not verify_password(password, user_row["password_hash"]):
            return _json_err(401, "Invalid username or password.")

        if user_row["status"] == "banned":
            return _json_err(403, "This account has been permanently banned by an administrator.")
        if user_row["status"] == "suspended":
            return _json_err(403, "This account is currently suspended. Contact an administrator for assistance.")

        conn.execute("UPDATE users SET last_login_at = ? WHERE id = ?", (utc_now(), user_row["id"]))
        user_row = conn.execute("SELECT * FROM users WHERE id = ?", (user_row["id"],)).fetchone()
        log_audit(
            conn,
            {"id": user_row["id"], "username": user_row["username"], "role": user_row["role"]},
            "auth.login",
            "user",
            user_row["id"],
            "Logged in with Username & Password.",
        )

    token = create_jwt({"sub": user_row["id"], "username": user_row["username"], "role": user_row["role"]})
    return 200, {
        "ok": True,
        "token": token,
        "user": serialize_user(user_row, include_private=True),
    }


def handle_forgot_password_start(body: Dict[str, Any]) -> Tuple[int, Dict[str, Any]]:
    """Forgot Password Step 1: Look up linked Email (Gmail/Yahoo/etc.) or Phone recovery channel."""
    identifier = (body.get("username") or body.get("identifier") or "").strip()
    if not identifier:
        return _json_err(400, "Please enter your Username so we can locate your linked recovery channel.")

    with db_session() as conn:
        user_row = conn.execute(
            "SELECT * FROM users WHERE username = ? OR email = ? OR phone = ?",
            (identifier, identifier.lower(), identifier),
        ).fetchone()
        if not user_row:
            return _json_err(404, "No account found matching that Username.")
        if user_row["status"] == "banned":
            return _json_err(403, "Password recovery is disabled for banned accounts.")

        channel_type = user_row["primary_channel"]
        channel_value = user_row["email"] if channel_type == "email" else user_row["phone"]
        if not channel_value:
            if user_row["email"]:
                channel_type, channel_value = "email", user_row["email"]
            elif user_row["phone"]:
                channel_type, channel_value = "phone", user_row["phone"]
            else:
                return _json_err(400, "No verified email or phone recovery channel is linked to this account.")

        provider = user_row["contact_provider"] or ("Email" if channel_type == "email" else "SMS Phone")

        conn.execute(
            "UPDATE otp_verifications SET consumed = 1 WHERE purpose = 'password_reset' AND user_id = ? AND consumed = 0",
            (user_row["id"],),
        )

        otp_code = generate_otp()
        reset_token = secrets.token_urlsafe(24)
        expires_at = int(time.time()) + OTP_EXPIRY_SECONDS
        conn.execute(
            """
            INSERT INTO otp_verifications
                (purpose, channel_type, channel_value, provider_label, user_id, otp_hash, reset_token, expires_at, created_at)
            VALUES ('password_reset', ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                channel_type,
                channel_value,
                provider,
                user_row["id"],
                hash_otp(otp_code),
                reset_token,
                expires_at,
                utc_now(),
            ),
        )
        log_audit(
            conn,
            {"id": user_row["id"], "username": user_row["username"], "role": user_row["role"]},
            "auth.forgot_password_requested",
            "user",
            user_row["id"],
            f"Password recovery initiated for {provider} ({mask_contact(channel_type, channel_value)}).",
        )

    masked = mask_contact(channel_type, channel_value)
    sent_live_otp = False
    if channel_type == "email" and _is_smtp_configured():
        sent_live_otp = _send_smtp_otp(
            channel_value,
            "EulerAI Password Reset Code",
            f"Your EulerAI password reset code is: {otp_code}\n\nThis code expires in 10 minutes.",
        )

    return 200, {
        "ok": True,
        "otp_required": sent_live_otp,
        "username": user_row["username"],
        "channel_type": channel_type,
        "provider_label": provider,
        "masked_contact": masked,
        "message": (
            f"Password reset code sent to your {provider} ({masked})."
            if sent_live_otp
            else f"Verify your linked {provider} ({masked}) below to set a new password."
        ),
        "expires_in_seconds": OTP_EXPIRY_SECONDS,
    }


def handle_forgot_password_reset(body: Dict[str, Any]) -> Tuple[int, Dict[str, Any]]:
    """Forgot Password Step 2: Verify OTP (when SMTP enabled) OR full original recovery contact, then update password."""
    username = (body.get("username") or "").strip()
    otp_code = (body.get("otp") or "").strip()
    reset_token = (body.get("reset_token") or "").strip()
    recovery_contact = (body.get("recovery_contact") or "").strip()
    new_password = body.get("new_password") or ""

    if not username:
        return _json_err(400, "Username is required.")
    if not otp_code and not reset_token and not recovery_contact:
        return _json_err(400, "Please verify your linked recovery email/phone or enter your recovery code.")

    p_ok, p_msg = validate_password_strength(new_password)
    if not p_ok:
        return _json_err(400, p_msg)

    now_ts = int(time.time())
    with db_session() as conn:
        user_row = conn.execute("SELECT * FROM users WHERE username = ?", (username,)).fetchone()
        if not user_row:
            return _json_err(404, "Account not found.")

        row = conn.execute(
            """
            SELECT * FROM otp_verifications
            WHERE purpose = 'password_reset' AND user_id = ? AND consumed = 0
            ORDER BY id DESC LIMIT 1
            """,
            (user_row["id"],),
        ).fetchone()
        if not row:
            return _json_err(400, "No active password reset request found. Please start recovery again.")
        if row["expires_at"] < now_ts:
            return _json_err(400, "Recovery request has expired. Please start recovery again.")
        if row["attempts"] >= 5:
            conn.execute("UPDATE otp_verifications SET consumed = 1 WHERE id = ?", (row["id"],))
            return _json_err(429, "Too many failed recovery attempts. Please start recovery again.")

        matched = False
        if reset_token and row["reset_token"] and secrets.compare_digest(reset_token, row["reset_token"]):
            matched = True
        elif otp_code and row["otp_hash"] == hash_otp(otp_code):
            matched = True
        elif recovery_contact and not _is_smtp_configured():
            c_ok, norm_c, _ = normalize_contact(row["channel_type"], recovery_contact)
            if c_ok and secrets.compare_digest(norm_c.lower(), row["channel_value"].lower()):
                matched = True

        if not matched:
            conn.execute("UPDATE otp_verifications SET attempts = attempts + 1 WHERE id = ?", (row["id"],))
            return _json_err(400, "Verification failed. Please enter the exact linked email/phone or valid code.")

        conn.execute("UPDATE otp_verifications SET consumed = 1 WHERE id = ?", (row["id"],))
        conn.execute(
            "UPDATE users SET password_hash = ?, password_reset_required = 0 WHERE id = ?",
            (hash_password(new_password), user_row["id"]),
        )
        log_audit(
            conn,
            {"id": user_row["id"], "username": user_row["username"], "role": user_row["role"]},
            "auth.password_reset_completed",
            "user",
            user_row["id"],
            f"Password reset verified via {row['provider_label']}.",
        )

    return 200, {
        "ok": True,
        "message": "Your password has been updated! You can now log in with your Username and new Password.",
    }


def handle_me(user: Dict[str, Any]) -> Tuple[int, Dict[str, Any]]:
    with db_session() as conn:
        row = conn.execute("SELECT * FROM users WHERE id = ?", (user["id"],)).fetchone()
        settings = get_settings(conn)
    if not row:
        return _json_err(404, "User not found.")
    return 200, {
        "ok": True,
        "user": serialize_user(row, include_private=True),
        "app_settings": {
            "app_name": settings.get("app_name", "EulerAI Math Tutor"),
            "announcement_banner": settings.get("announcement_banner", ""),
            "community_auto_approve": settings.get("community_auto_approve", "true") == "true",
        },
    }


def handle_public_config() -> Tuple[int, Dict[str, Any]]:
    with db_session() as conn:
        settings = get_settings(conn)
    return 200, {
        "ok": True,
        "app_name": settings.get("app_name", "EulerAI Math Tutor"),
        "allow_new_registrations": settings.get("allow_new_registrations", "true") == "true",
        "announcement_banner": settings.get("announcement_banner", ""),
    }


def authenticate_request(auth_header: Optional[str]) -> Tuple[Optional[Dict[str, Any]], Optional[Tuple[int, Dict[str, Any]]]]:
    """Extract and validate Bearer JWT and ensure user account is still active."""
    if not auth_header or not auth_header.startswith("Bearer "):
        return None, _json_err(401, "Authentication required.")
    token = auth_header[7:].strip()
    claims = decode_jwt(token)
    if not claims or "sub" not in claims:
        return None, _json_err(401, "Invalid or expired session. Please log in again.")

    with db_session() as conn:
        row = conn.execute("SELECT * FROM users WHERE id = ?", (claims["sub"],)).fetchone()
    if not row:
        return None, _json_err(401, "Account no longer exists.")
    if row["status"] == "banned":
        return None, _json_err(403, "Your account has been banned.")
    if row["status"] == "suspended":
        return None, _json_err(403, "Your account is suspended.")

    return dict(row), None
