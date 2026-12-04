"""SQLite3 database layer with strict RBAC triggers (1 Admin + 3 Sub-Admins) and seed data."""
import datetime
import json
import os
import secrets
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Dict, Generator, Optional

from app.config import (
    DB_PATH,
    MAX_PRIMARY_ADMINS,
    MAX_SUB_ADMINS,
    ROLE_ADMIN,
    ROLE_SUB_ADMIN,
    ROLE_USER,
    UPLOADS_DIR,
)
from app.security import hash_password, validate_password_strength


def utc_now() -> str:
    return datetime.datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ")


def get_connection(db_path: Optional[Path] = None) -> sqlite3.Connection:
    path = db_path or DB_PATH
    conn = sqlite3.connect(str(path), timeout=30.0, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.execute("PRAGMA journal_mode = WAL;")
    return conn


@contextmanager
def db_session(db_path: Optional[Path] = None) -> Generator[sqlite3.Connection, None, None]:
    conn = get_connection(db_path)
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


SCHEMA_SQL = f"""
-- Users table with strict role domain and status
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT NOT NULL UNIQUE COLLATE NOCASE,
    password_hash TEXT NOT NULL,
    email TEXT UNIQUE COLLATE NOCASE,
    phone TEXT UNIQUE,
    primary_channel TEXT NOT NULL CHECK(primary_channel IN ('email', 'phone')),
    contact_provider TEXT NOT NULL DEFAULT 'Email',
    is_verified INTEGER NOT NULL DEFAULT 1,
    role TEXT NOT NULL DEFAULT '{ROLE_USER}' CHECK(role IN ('{ROLE_ADMIN}', '{ROLE_SUB_ADMIN}', '{ROLE_USER}')),
    status TEXT NOT NULL DEFAULT 'active' CHECK(status IN ('active', 'suspended', 'banned')),
    display_name TEXT,
    bio TEXT DEFAULT '',
    created_at TEXT NOT NULL,
    last_login_at TEXT,
    password_reset_required INTEGER NOT NULL DEFAULT 0
);

-- Strict DB-level RBAC triggers: Max 1 Primary Admin, Max 3 Sub-Admins
CREATE TRIGGER IF NOT EXISTS enforce_single_primary_admin_insert
BEFORE INSERT ON users
WHEN NEW.role = '{ROLE_ADMIN}'
BEGIN
    SELECT CASE
        WHEN (SELECT COUNT(*) FROM users WHERE role = '{ROLE_ADMIN}') >= {MAX_PRIMARY_ADMINS}
        THEN RAISE(ABORT, 'RBAC_LIMIT: Maximum of 1 Primary Admin account is allowed.')
    END;
END;

CREATE TRIGGER IF NOT EXISTS enforce_single_primary_admin_update
BEFORE UPDATE OF role ON users
WHEN NEW.role = '{ROLE_ADMIN}' AND OLD.role != '{ROLE_ADMIN}'
BEGIN
    SELECT CASE
        WHEN (SELECT COUNT(*) FROM users WHERE role = '{ROLE_ADMIN}') >= {MAX_PRIMARY_ADMINS}
        THEN RAISE(ABORT, 'RBAC_LIMIT: Maximum of 1 Primary Admin account is allowed.')
    END;
END;

CREATE TRIGGER IF NOT EXISTS enforce_max_sub_admins_insert
BEFORE INSERT ON users
WHEN NEW.role = '{ROLE_SUB_ADMIN}'
BEGIN
    SELECT CASE
        WHEN (SELECT COUNT(*) FROM users WHERE role = '{ROLE_SUB_ADMIN}') >= {MAX_SUB_ADMINS}
        THEN RAISE(ABORT, 'RBAC_LIMIT: Maximum of 3 Sub-Admin accounts are allowed.')
    END;
END;

CREATE TRIGGER IF NOT EXISTS enforce_max_sub_admins_update
BEFORE UPDATE OF role ON users
WHEN NEW.role = '{ROLE_SUB_ADMIN}' AND OLD.role != '{ROLE_SUB_ADMIN}'
BEGIN
    SELECT CASE
        WHEN (SELECT COUNT(*) FROM users WHERE role = '{ROLE_SUB_ADMIN}') >= {MAX_SUB_ADMINS}
        THEN RAISE(ABORT, 'RBAC_LIMIT: Maximum of 3 Sub-Admin accounts are allowed.')
    END;
END;

-- OTP verifications (signup email/phone verification & forgot-password recovery)
CREATE TABLE IF NOT EXISTS otp_verifications (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    purpose TEXT NOT NULL CHECK(purpose IN ('signup', 'password_reset')),
    channel_type TEXT NOT NULL CHECK(channel_type IN ('email', 'phone')),
    channel_value TEXT NOT NULL,
    provider_label TEXT NOT NULL DEFAULT '',
    user_id INTEGER REFERENCES users(id) ON DELETE CASCADE,
    otp_hash TEXT NOT NULL,
    reset_token TEXT,
    expires_at INTEGER NOT NULL,
    consumed INTEGER NOT NULL DEFAULT 0,
    attempts INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_otp_lookup ON otp_verifications(purpose, channel_type, channel_value, consumed);

-- Math problem & conversational tutor threads
CREATE TABLE IF NOT EXISTS math_threads (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    title TEXT NOT NULL,
    original_problem TEXT NOT NULL,
    normalized_key TEXT NOT NULL,
    topic TEXT NOT NULL DEFAULT 'General Mathematics',
    difficulty TEXT NOT NULL DEFAULT 'Intermediate',
    solution_summary TEXT DEFAULT '',
    metadata_json TEXT NOT NULL DEFAULT '{{}}',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_threads_user ON math_threads(user_id, updated_at DESC);
CREATE INDEX IF NOT EXISTS idx_threads_norm ON math_threads(normalized_key);

-- Messages within a tutor thread
CREATE TABLE IF NOT EXISTS thread_messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    thread_id INTEGER NOT NULL REFERENCES math_threads(id) ON DELETE CASCADE,
    sender TEXT NOT NULL CHECK(sender IN ('user', 'assistant')),
    content TEXT NOT NULL,
    latex TEXT DEFAULT '',
    steps_json TEXT DEFAULT '[]',
    graph_json TEXT DEFAULT 'null',
    pedagogy_json TEXT DEFAULT '{{}}',
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_messages_thread ON thread_messages(thread_id, id ASC);

-- Guided One-by-One PDF Worksheet / Exam Sessions
CREATE TABLE IF NOT EXISTS pdf_sessions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    filename TEXT NOT NULL,
    questions_json TEXT NOT NULL,
    current_index INTEGER NOT NULL DEFAULT 0,
    solved_threads_json TEXT NOT NULL DEFAULT '{{}}',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_pdf_sessions_user ON pdf_sessions(user_id, updated_at DESC);

-- Community-contributed solution images ("+" Add Picture feature)
CREATE TABLE IF NOT EXISTS community_solutions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    thread_id INTEGER REFERENCES math_threads(id) ON DELETE SET NULL,
    problem_text TEXT NOT NULL,
    normalized_key TEXT NOT NULL,
    topic TEXT NOT NULL DEFAULT 'General Mathematics',
    tags TEXT NOT NULL DEFAULT '',
    caption TEXT DEFAULT '',
    image_filename TEXT NOT NULL,
    image_mime TEXT NOT NULL DEFAULT 'image/png',
    moderation_status TEXT NOT NULL DEFAULT 'approved' CHECK(moderation_status IN ('pending', 'approved', 'flagged', 'rejected')),
    moderation_note TEXT DEFAULT '',
    moderated_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
    moderated_at TEXT,
    is_verified_solution INTEGER NOT NULL DEFAULT 0,
    verified_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
    verified_at TEXT,
    upvotes INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_comm_norm ON community_solutions(normalized_key, moderation_status);
CREATE INDEX IF NOT EXISTS idx_comm_topic ON community_solutions(topic, moderation_status);

-- Upvotes tracking (1 per user per community solution)
CREATE TABLE IF NOT EXISTS community_upvotes (
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    solution_id INTEGER NOT NULL REFERENCES community_solutions(id) ON DELETE CASCADE,
    created_at TEXT NOT NULL,
    PRIMARY KEY (user_id, solution_id)
);

-- Application settings (managed by Admin / Sub-Admin)
CREATE TABLE IF NOT EXISTS app_settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL,
    updated_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
    updated_at TEXT NOT NULL
);

-- System activity & moderation audit logs
CREATE TABLE IF NOT EXISTS audit_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    actor_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
    actor_username TEXT NOT NULL DEFAULT 'system',
    actor_role TEXT NOT NULL DEFAULT 'system',
    action TEXT NOT NULL,
    target_type TEXT NOT NULL DEFAULT '',
    target_id TEXT NOT NULL DEFAULT '',
    details TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_audit_created ON audit_logs(created_at DESC);

-- External Developer API Keys (X-API-Key authentication)
CREATE TABLE IF NOT EXISTS api_keys (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    key_prefix TEXT NOT NULL,
    key_hash TEXT NOT NULL UNIQUE,
    is_active INTEGER NOT NULL DEFAULT 1,
    request_count INTEGER NOT NULL DEFAULT 0,
    last_used_at TEXT,
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_api_keys_hash ON api_keys(key_hash, is_active);
"""


DEFAULT_SETTINGS = {
    "app_name": "EulerAI Math Tutor",
    "community_auto_approve": "true",
    "allow_new_registrations": "true",
    "ai_provider": "auto",
    "ai_model": "gemini-2.5-flash",
    "gemini_model": "gemini-2.5-flash",
    "groq_model": "llama-3.3-70b-versatile",
    "openrouter_model": "deepseek/deepseek-r1:free",
    "gemini_api_key": "",
    "groq_api_key": "",
    "openrouter_api_key": "",
    "announcement_banner": "",
    "max_upload_mb": "8",
}


def _create_sample_svg_note(filename: str, title: str, lines: list) -> None:
    """Create a realistic notebook-style handwritten SVG solution image for seeded community examples."""
    path = UPLOADS_DIR / filename
    if path.exists():
        return
    y = 95
    line_elems = []
    for i, text in enumerate(lines):
        escaped = (
            text.replace("&", "&amp;")
            .replace("<", "&lt;")
            .replace(">", "&gt;")
        )
        color = "#1e3a8a" if i == 0 else ("#047857" if i == len(lines) - 1 else "#1f2937")
        weight = "700" if i in (0, len(lines) - 1) else "500"
        line_elems.append(
            f'<text x="72" y="{y}" font-family="\'Comic Sans MS\', \'Bradley Hand\', cursive, sans-serif" '
            f'font-size="22" font-weight="{weight}" fill="{color}">{escaped}</text>'
        )
        y += 42
    grid_lines = "\n".join(
        f'<line x1="0" y1="{gy}" x2="720" y2="{gy}" stroke="#dbeafe" stroke-width="1"/>'
        for gy in range(60, 440, 42)
    )
    svg = f"""<svg xmlns="http://www.w3.org/2000/svg" width="720" height="440" viewBox="0 0 720 440">
  <rect width="720" height="440" rx="12" fill="#fffdf7"/>
  {grid_lines}
  <line x1="56" y1="0" x2="56" y2="440" stroke="#fca5a5" stroke-width="2"/>
  <rect x="0" y="0" width="720" height="52" fill="#eff6ff"/>
  <text x="72" y="34" font-family="system-ui, sans-serif" font-size="18" font-weight="700" fill="#1d4ed8">{title}</text>
  {"".join(line_elems)}
  <rect x="64" y="{y - 30}" width="590" height="2" fill="#10b981" opacity="0.5"/>
  <text x="530" y="420" font-family="system-ui, sans-serif" font-size="12" fill="#64748b">EulerAI Community Note</text>
</svg>"""
    path.write_text(svg, encoding="utf-8")


def log_audit(
    conn: sqlite3.Connection,
    actor: Optional[Dict[str, Any]],
    action: str,
    target_type: str = "",
    target_id: Any = "",
    details: str = "",
) -> None:
    conn.execute(
        """
        INSERT INTO audit_logs (actor_id, actor_username, actor_role, action, target_type, target_id, details, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            actor["id"] if actor else None,
            actor["username"] if actor else "system",
            actor["role"] if actor else "system",
            action,
            target_type,
            str(target_id) if target_id is not None else "",
            details,
            utc_now(),
        ),
    )


def _run_migrations(conn: sqlite3.Connection) -> None:
    """Apply safe idempotent schema migrations for existing SQLite databases."""
    msg_cols = {r["name"] for r in conn.execute("PRAGMA table_info(thread_messages)").fetchall()}
    if "pedagogy_json" not in msg_cols:
        conn.execute("ALTER TABLE thread_messages ADD COLUMN pedagogy_json TEXT DEFAULT '{}'")

    cs_cols = {r["name"] for r in conn.execute("PRAGMA table_info(community_solutions)").fetchall()}
    if "is_verified_solution" not in cs_cols:
        conn.execute("ALTER TABLE community_solutions ADD COLUMN is_verified_solution INTEGER NOT NULL DEFAULT 0")
    if "verified_by" not in cs_cols:
        conn.execute("ALTER TABLE community_solutions ADD COLUMN verified_by INTEGER REFERENCES users(id) ON DELETE SET NULL")
    if "verified_at" not in cs_cols:
        conn.execute("ALTER TABLE community_solutions ADD COLUMN verified_at TEXT")


def init_db(db_path: Optional[Path] = None) -> None:
    """Initialize schema, RBAC triggers, default settings, and initial accounts/community examples."""
    with db_session(db_path) as conn:
        conn.executescript(SCHEMA_SQL)
        _run_migrations(conn)
        now = utc_now()

        for k, v in DEFAULT_SETTINGS.items():
            conn.execute(
                "INSERT OR IGNORE INTO app_settings (key, value, updated_at) VALUES (?, ?, ?)",
                (k, v, now),
            )
        # Upgrade legacy default ('builtin' + 'euler-symbolic-v2') to 'auto' so env var or Admin Console keys take effect automatically
        conn.execute(
            """
            UPDATE app_settings
            SET value = 'auto', updated_at = ?
            WHERE key = 'ai_provider' AND value = 'builtin'
              AND EXISTS (SELECT 1 FROM app_settings WHERE key = 'ai_model' AND value = 'euler-symbolic-v2')
            """,
            (now,),
        )
        conn.execute(
            "UPDATE app_settings SET value = 'gemini-2.5-flash', updated_at = ? WHERE key = 'ai_model' AND value = 'euler-symbolic-v2'",
            (now,),
        )

        # Ensure exactly 1 Primary Admin exists on fresh DB.
        # SECURITY: never ship a hardcoded admin password to production.
        #  - EULER_ADMIN_PASSWORD env var (recommended; set it in Render) is used when present.
        #  - EULER_SEED_DEMO=1 (local dev/tests only) keeps the documented demo credentials.
        #  - Otherwise a random password is generated, saved to data/.admin_initial_password (0600), and logged once.
        seed_demo = os.environ.get("EULER_SEED_DEMO", "").strip().lower() in ("1", "true", "yes")
        admin_row = conn.execute(
            "SELECT id FROM users WHERE role = ?", (ROLE_ADMIN,)
        ).fetchone()
        if not admin_row:
            env_pw = os.environ.get("EULER_ADMIN_PASSWORD", "").strip()
            generated_pw = None
            if env_pw:
                ok_pw, why_pw = validate_password_strength(env_pw)
                if not ok_pw:
                    raise RuntimeError(f"EULER_ADMIN_PASSWORD is too weak: {why_pw}")
                admin_pw = env_pw
            elif seed_demo:
                admin_pw = "Admin@1234!"
            else:
                generated_pw = "Ea1!" + secrets.token_urlsafe(14)
                admin_pw = generated_pw
            cur = conn.execute(
                """
                INSERT INTO users (username, password_hash, email, phone, primary_channel, contact_provider,
                                   is_verified, role, status, display_name, bio, created_at)
                VALUES (?, ?, ?, NULL, 'email', 'Gmail', 1, ?, 'active', ?, ?, ?)
                """,
                (
                    "admin",
                    hash_password(admin_pw),
                    "admin@gmail.com",
                    ROLE_ADMIN,
                    "Primary Admin",
                    "Platform Super Administrator (Slot 1 of 1)",
                    now,
                ),
            )
            admin_id = cur.lastrowid
            if generated_pw:
                pw_file = DB_PATH.parent / ".admin_initial_password"
                try:
                    pw_file.write_text(generated_pw, encoding="utf-8")
                    os.chmod(pw_file, 0o600)
                except OSError:
                    pass
                print(
                    "\n[EulerAI] First run: created Primary Admin 'admin' with a RANDOM password:\n"
                    f"          {generated_pw}\n"
                    "          Change it or set EULER_ADMIN_PASSWORD next time. (Also saved to data/.admin_initial_password)\n",
                    flush=True,
                )
            log_audit(
                conn,
                {"id": admin_id, "username": "admin", "role": ROLE_ADMIN},
                "system.bootstrap_admin",
                "user",
                admin_id,
                "Initialized Primary Super Admin account (1/1).",
            )

        # Seed demo Sub-Admin + Student + sample community notes ONLY when explicitly requested (local dev / tests)
        user_count = conn.execute("SELECT COUNT(*) AS c FROM users").fetchone()["c"]
        if user_count == 1 and seed_demo:
            conn.execute(
                """
                INSERT INTO users (username, password_hash, email, phone, primary_channel, contact_provider,
                                   is_verified, role, status, display_name, bio, created_at)
                VALUES (?, ?, ?, NULL, 'email', 'Outlook', 1, ?, 'active', ?, ?, ?)
                """,
                (
                    "maya_mod",
                    hash_password("SubAdmin@123!"),
                    "maya.mod@outlook.com",
                    ROLE_SUB_ADMIN,
                    "Maya Chen (Sub-Admin)",
                    "Calculus & Algebra Community Moderator",
                    now,
                ),
            )
            cur_s = conn.execute(
                """
                INSERT INTO users (username, password_hash, email, phone, primary_channel, contact_provider,
                                   is_verified, role, status, display_name, bio, created_at)
                VALUES (?, ?, ?, NULL, 'email', 'Gmail', 1, ?, 'active', ?, ?, ?)
                """,
                (
                    "alex_math",
                    hash_password("Student@123!"),
                    "alex.math@gmail.com",
                    ROLE_USER,
                    "Alex Rivera",
                    "AP Calculus & Linear Algebra student",
                    now,
                ),
            )
            student_id = cur_s.lastrowid

            # Seed sample community handwritten notes
            _create_sample_svg_note(
                "seed_quadratic_factoring.svg",
                "Handwritten Note: Factoring x² - 5x + 6 = 0",
                [
                    "Problem: Solve x² - 5x + 6 = 0",
                    "1. Find two numbers that multiply to +6 and add to -5:",
                    "   (-2) × (-3) = +6   and   (-2) + (-3) = -5",
                    "2. Rewrite in factored form:  (x - 2)(x - 3) = 0",
                    "3. Apply Zero Product Property:",
                    "   x - 2 = 0  ⇒  x = 2",
                    "   x - 3 = 0  ⇒  x = 3",
                    "Final Answer:  x = 2, 3  ✓ (Vertex at x = 2.5, y = -0.25)",
                ],
            )
            _create_sample_svg_note(
                "seed_derivative_cubic.svg",
                "Handwritten Note: Derivative of x³ - 3x",
                [
                    "Problem: Find d/dx (x³ - 3x)",
                    "1. Use Sum/Difference Rule: d/dx(x³) - d/dx(3x)",
                    "2. Apply Power Rule d/dx(xⁿ) = n·xⁿ⁻¹:",
                    "   d/dx(x³) = 3x²   and   d/dx(3x) = 3",
                    "3. Combine terms:  f'(x) = 3x² - 3 = 3(x - 1)(x + 1)",
                    "4. Critical points where f'(x) = 0:  x = -1 (local max), x = 1 (local min)",
                    "Final Answer:  f'(x) = 3x² - 3  ✓",
                ],
            )
            _create_sample_svg_note(
                "seed_complex_roots.svg",
                "Handwritten Note: Complex Roots of x² + 2x + 5 = 0",
                [
                    "Problem: Solve x² + 2x + 5 = 0",
                    "1. Complete the square: (x + 1)² + 4 = 0",
                    "2. Isolate squared term: (x + 1)² = -4",
                    "3. Take square root using i = √(-1):  x + 1 = ±2i",
                    "4. Solve for x:  x = -1 + 2i  or  x = -1 - 2i",
                    "5. Modulus |z| = √((-1)² + 2²) = √5 ≈ 2.236",
                    "Final Answer:  x = -1 ± 2i  (Complex Conjugate Pair) ✓",
                ],
            )

            seed_solutions = [
                (
                    student_id,
                    "x^2 - 5x + 6 = 0",
                    "x^2-5x+6=0",
                    "Algebra",
                    "quadratic,factoring,roots",
                    "Quick factoring trick using sum & product (-2 and -3) plus vertex check!",
                    "seed_quadratic_factoring.svg",
                    "image/svg+xml",
                    14,
                ),
                (
                    student_id,
                    "d/dx (x^3 - 3x)",
                    "d/dx(x^3-3x)",
                    "Calculus",
                    "derivative,power-rule,critical-points",
                    "Power rule breakdown showing where local max (-1) and local min (+1) occur.",
                    "seed_derivative_cubic.svg",
                    "image/svg+xml",
                    9,
                ),
                (
                    student_id,
                    "x^2 + 2x + 5 = 0",
                    "x^2+2x+5=0",
                    "Complex Analysis",
                    "complex,quadratic,completing-the-square,imaginary",
                    "Completing the square makes the complex conjugate roots -1 ± 2i super visual!",
                    "seed_complex_roots.svg",
                    "image/svg+xml",
                    11,
                ),
            ]
            for s in seed_solutions:
                conn.execute(
                    """
                    INSERT INTO community_solutions
                        (user_id, problem_text, normalized_key, topic, tags, caption,
                         image_filename, image_mime, moderation_status, upvotes, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'approved', ?, ?)
                    """,
                    (*s, now),
                )


def get_settings(conn: sqlite3.Connection) -> Dict[str, str]:
    rows = conn.execute("SELECT key, value FROM app_settings").fetchall()
    return {r["key"]: r["value"] for r in rows}


def serialize_user(row: sqlite3.Row, include_private: bool = False) -> Dict[str, Any]:
    from app.security import mask_contact

    data = {
        "id": row["id"],
        "username": row["username"],
        "role": row["role"],
        "status": row["status"],
        "display_name": row["display_name"] or row["username"],
        "bio": row["bio"] or "",
        "primary_channel": row["primary_channel"],
        "contact_provider": row["contact_provider"],
        "is_verified": bool(row["is_verified"]),
        "created_at": row["created_at"],
        "last_login_at": row["last_login_at"],
        "masked_contact": mask_contact(
            row["primary_channel"],
            row["email"] if row["primary_channel"] == "email" else (row["phone"] or ""),
        ),
    }
    if include_private:
        data["email"] = row["email"]
        data["phone"] = row["phone"]
        data["password_reset_required"] = bool(row["password_reset_required"])
    return data
