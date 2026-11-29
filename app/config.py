"""Application configuration, paths, and strict RBAC constants."""
import os
import secrets
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
UPLOADS_DIR = BASE_DIR / "uploads"
STATIC_DIR = BASE_DIR / "static"

DATA_DIR.mkdir(parents=True, exist_ok=True)
UPLOADS_DIR.mkdir(parents=True, exist_ok=True)

DB_PATH = Path(os.environ.get("EULER_DB_PATH", str(DATA_DIR / "euler_tutor.db")))

# Persistent JWT signing key (stored in data/.secret_key so sessions survive restarts)
_SECRET_FILE = DATA_DIR / ".secret_key"


def _load_or_create_secret() -> str:
    env_secret = os.environ.get("EULER_JWT_SECRET")
    if env_secret:
        return env_secret
    if _SECRET_FILE.exists():
        key = _SECRET_FILE.read_text(encoding="utf-8").strip()
        if len(key) >= 32:
            return key
    key = secrets.token_hex(32)
    _SECRET_FILE.write_text(key, encoding="utf-8")
    try:
        os.chmod(_SECRET_FILE, 0o600)
    except OSError:
        pass
    return key


JWT_SECRET = _load_or_create_secret()
JWT_EXPIRY_SECONDS = int(os.environ.get("EULER_JWT_EXPIRY", str(7 * 24 * 3600)))
OTP_EXPIRY_SECONDS = 600  # 10 minutes
VERIFICATION_TOKEN_EXPIRY_SECONDS = 1800  # 30 minutes

# Strict Role-Based Access Control limits
ROLE_ADMIN = "admin"
ROLE_SUB_ADMIN = "sub_admin"
ROLE_USER = "user"
VALID_ROLES = (ROLE_ADMIN, ROLE_SUB_ADMIN, ROLE_USER)

MAX_PRIMARY_ADMINS = 1
MAX_SUB_ADMINS = 3

# Upload limits
MAX_UPLOAD_BYTES = 8 * 1024 * 1024  # 8 MB
ALLOWED_IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".svg"}

# Server host/port (0.0.0.0 allows LAN & cloud deployment; reads Render's PORT env var)
HOST = os.environ.get("EULER_HOST", "0.0.0.0")
PORT = int(os.environ.get("PORT") or os.environ.get("EULER_PORT") or "8080")
