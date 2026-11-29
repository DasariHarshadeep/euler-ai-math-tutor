"""Security utilities: PBKDF2-SHA256 password hashing, JWT HMAC-SHA256, OTPs, validation."""
import base64
import hashlib
import hmac
import json
import re
import secrets
import time
from typing import Any, Dict, Optional, Tuple

from app.config import JWT_EXPIRY_SECONDS, JWT_SECRET

PBKDF2_ITERATIONS = 200_000


def hash_password(password: str) -> str:
    """Hash a password using PBKDF2-HMAC-SHA256 with a unique 16-byte salt."""
    salt = secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, PBKDF2_ITERATIONS)
    return (
        f"pbkdf2_sha256${PBKDF2_ITERATIONS}$"
        f"{base64.b64encode(salt).decode('ascii')}$"
        f"{base64.b64encode(dk).decode('ascii')}"
    )


def verify_password(password: str, stored_hash: str) -> bool:
    """Verify a password against a PBKDF2-HMAC-SHA256 hash using constant-time comparison."""
    try:
        parts = stored_hash.split("$")
        if len(parts) != 4 or parts[0] != "pbkdf2_sha256":
            return False
        iterations = int(parts[1])
        salt = base64.b64decode(parts[2])
        expected = base64.b64decode(parts[3])
        actual = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
        return hmac.compare_digest(actual, expected)
    except Exception:
        return False


def validate_password_strength(password: str) -> Tuple[bool, str]:
    """Validate strong password requirements."""
    if not password or len(password) < 8:
        return False, "Password must be at least 8 characters long."
    if len(password) > 128:
        return False, "Password must be 128 characters or fewer."
    if not re.search(r"[A-Z]", password):
        return False, "Password must include at least one uppercase letter."
    if not re.search(r"[a-z]", password):
        return False, "Password must include at least one lowercase letter."
    if not re.search(r"\d", password):
        return False, "Password must include at least one number."
    if not re.search(r"[^A-Za-z0-9]", password):
        return False, "Password must include at least one special character (e.g., !@#$%)."
    return True, "Strong password."


def validate_username(username: str) -> Tuple[bool, str]:
    """Validate unique username format."""
    if not username:
        return False, "Username is required."
    if not re.match(r"^[A-Za-z][A-Za-z0-9_.-]{2,29}$", username):
        return (
            False,
            "Username must be 3-30 characters, start with a letter, and use only letters, numbers, _, ., or -.",
        )
    if username.lower() in {"root", "system", "moderator", "support", "null", "undefined"}:
        return False, "This username is reserved."
    return True, "Valid username."


def normalize_contact(channel_type: str, value: str) -> Tuple[bool, str, str]:
    """Validate and normalize an email address or phone number.

    Returns (is_valid, normalized_value, provider_label_or_error).
    """
    raw = (value or "").strip()
    if channel_type == "email":
        email = raw.lower()
        if not re.match(r"^[a-z0-9._%+\-]+@[a-z0-9.\-]+\.[a-z]{2,}$", email):
            return False, "", "Please enter a valid email address (e.g., name@gmail.com)."
        domain = email.split("@", 1)[1]
        provider_map = {
            "gmail.com": "Gmail",
            "googlemail.com": "Gmail",
            "yahoo.com": "Yahoo Mail",
            "ymail.com": "Yahoo Mail",
            "outlook.com": "Outlook",
            "hotmail.com": "Outlook / Hotmail",
            "live.com": "Outlook Live",
            "icloud.com": "iCloud Mail",
            "proton.me": "Proton Mail",
            "protonmail.com": "Proton Mail",
        }
        provider = provider_map.get(domain, f"Email ({domain})")
        return True, email, provider

    if channel_type == "phone":
        cleaned = re.sub(r"[\s\-().]", "", raw)
        if not cleaned.startswith("+"):
            if cleaned.isdigit() and len(cleaned) == 10:
                cleaned = "+1" + cleaned
            elif cleaned.isdigit() and 7 <= len(cleaned) <= 15:
                cleaned = "+" + cleaned
        if not re.match(r"^\+\d{7,15}$", cleaned):
            return False, "", "Please enter a valid phone number with 7-15 digits (e.g., +15551234567)."
        return True, cleaned, "SMS Phone"

    return False, "", "Channel type must be 'email' or 'phone'."


def mask_contact(channel_type: str, value: str) -> str:
    """Return a privacy-preserving masked representation of an email or phone."""
    if not value:
        return ""
    if channel_type == "email" and "@" in value:
        local, domain = value.split("@", 1)
        if len(local) <= 2:
            masked_local = local[0] + "***"
        else:
            masked_local = local[0] + "***" + local[-1]
        return f"{masked_local}@{domain}"
    if channel_type == "phone":
        if len(value) <= 4:
            return "***" + value[-1:]
        return f"{value[:3]}••••{value[-4:]}"
    return "***"


def generate_otp() -> str:
    """Generate a cryptographically secure 6-digit OTP code."""
    return f"{secrets.randbelow(1_000_000):06d}"


def hash_otp(otp_code: str) -> str:
    """Hash an OTP code using HMAC-SHA256 with the app secret."""
    return hmac.new(JWT_SECRET.encode("utf-8"), otp_code.encode("utf-8"), hashlib.sha256).hexdigest()


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(data: str) -> bytes:
    padding = "=" * (-len(data) % 4)
    return base64.urlsafe_b64decode(data + padding)


def create_jwt(payload: Dict[str, Any], expires_in: int = JWT_EXPIRY_SECONDS) -> str:
    """Create an HS256 JWT token."""
    header = {"alg": "HS256", "typ": "JWT"}
    now = int(time.time())
    body = dict(payload)
    body.setdefault("iat", now)
    body["exp"] = now + expires_in
    header_b64 = _b64url_encode(json.dumps(header, separators=(",", ":")).encode("utf-8"))
    body_b64 = _b64url_encode(json.dumps(body, separators=(",", ":")).encode("utf-8"))
    signing_input = f"{header_b64}.{body_b64}".encode("ascii")
    sig = hmac.new(JWT_SECRET.encode("utf-8"), signing_input, hashlib.sha256).digest()
    return f"{header_b64}.{body_b64}.{_b64url_encode(sig)}"


def decode_jwt(token: str) -> Optional[Dict[str, Any]]:
    """Verify and decode an HS256 JWT token. Returns None if invalid or expired."""
    if not token or token.count(".") != 2:
        return None
    try:
        header_b64, body_b64, sig_b64 = token.split(".")
        signing_input = f"{header_b64}.{body_b64}".encode("ascii")
        expected_sig = hmac.new(JWT_SECRET.encode("utf-8"), signing_input, hashlib.sha256).digest()
        actual_sig = _b64url_decode(sig_b64)
        if not hmac.compare_digest(expected_sig, actual_sig):
            return None
        payload = json.loads(_b64url_decode(body_b64).decode("utf-8"))
        if int(payload.get("exp", 0)) < int(time.time()):
            return None
        return payload
    except Exception:
        return None
