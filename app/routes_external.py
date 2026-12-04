"""External Developer API (X-API-Key authenticated) for third-party app integrations."""
import hashlib
import os
import secrets
from typing import Any, Dict, Optional, Tuple

from app.config import DATA_DIR, ROLE_ADMIN
from app.db import db_session, get_settings, log_audit, utc_now
from app.math_engine import normalize_problem_key
from app.routes_tutor import fetch_matching_community_solutions
from app.tutor_ai import solve_with_full_pedagogy


DEFAULT_API_KEY_FILE = DATA_DIR / ".external_api_key"


def hash_api_key(raw_key: str) -> str:
    return hashlib.sha256(raw_key.encode("utf-8")).hexdigest()


def generate_raw_api_key() -> str:
    return f"euler_live_{secrets.token_hex(24)}"


def ensure_default_api_key() -> str:
    """Ensure the Primary Admin has a permanent API key stored in SQLite and return it.

    If EULER_EXTERNAL_API_KEY is configured in the environment (recommended for cloud hosting
    like Render.com), that exact key is registered and kept active across restarts/redeploys.
    """
    env_key = os.environ.get("EULER_EXTERNAL_API_KEY", "").strip()
    with db_session() as conn:
        admin_row = conn.execute("SELECT id, username, role FROM users WHERE role = ? LIMIT 1", (ROLE_ADMIN,)).fetchone()
        if not admin_row:
            raise RuntimeError("Primary Admin must exist before provisioning default API key.")

        if env_key:
            key_hash = hash_api_key(env_key)
            existing = conn.execute("SELECT id, is_active FROM api_keys WHERE key_hash = ?", (key_hash,)).fetchone()
            if existing:
                if not existing["is_active"]:
                    conn.execute("UPDATE api_keys SET is_active = 1 WHERE id = ?", (existing["id"],))
                return env_key
            prefix = env_key[:18] + "..." if len(env_key) > 18 else env_key
            cur = conn.execute(
                """
                INSERT INTO api_keys (user_id, name, key_prefix, key_hash, is_active, request_count, created_at)
                VALUES (?, ?, ?, ?, 1, 0, ?)
                """,
                (admin_row["id"], "Environment External Solver Key", prefix, key_hash, utc_now()),
            )
            log_audit(
                conn,
                dict(admin_row),
                "api_key.provision_env",
                "api_key",
                cur.lastrowid,
                f"Registered External API key from environment ({prefix}).",
            )
            return env_key

        if DEFAULT_API_KEY_FILE.exists():
            saved = DEFAULT_API_KEY_FILE.read_text(encoding="utf-8").strip()
            if saved:
                row = conn.execute(
                    "SELECT id FROM api_keys WHERE key_hash = ? AND is_active = 1",
                    (hash_api_key(saved),),
                ).fetchone()
                if row:
                    return saved

        raw_key = generate_raw_api_key()
        prefix = raw_key[:18] + "..."
        now = utc_now()
        cur = conn.execute(
            """
            INSERT INTO api_keys (user_id, name, key_prefix, key_hash, is_active, request_count, created_at)
            VALUES (?, ?, ?, ?, 1, 0, ?)
            """,
            (admin_row["id"], "Permanent External Solver Key", prefix, hash_api_key(raw_key), now),
        )
        log_audit(
            conn,
            dict(admin_row),
            "api_key.provision_default",
            "api_key",
            cur.lastrowid,
            f"Provisioned permanent External API key ({prefix}).",
        )

    DEFAULT_API_KEY_FILE.write_text(raw_key, encoding="utf-8")
    try:
        DEFAULT_API_KEY_FILE.chmod(0o600)
    except OSError:
        pass
    return raw_key


def authenticate_api_key(raw_key: Optional[str]) -> Tuple[Optional[Dict[str, Any]], Optional[Tuple[int, Dict[str, Any]]]]:
    """Validate X-API-Key header against active keys in SQLite."""
    key = (raw_key or "").strip()
    if not key:
        return None, (401, {"ok": False, "error": "Missing X-API-Key header."})

    key_hash = hash_api_key(key)
    with db_session() as conn:
        row = conn.execute(
            """
            SELECT ak.*, u.username, u.role, u.status AS user_status
            FROM api_keys ak
            JOIN users u ON u.id = ak.user_id
            WHERE ak.key_hash = ? AND ak.is_active = 1
            """,
            (key_hash,),
        ).fetchone()
        if not row:
            return None, (401, {"ok": False, "error": "Invalid or revoked X-API-Key."})
        if row["user_status"] != "active":
            return None, (403, {"ok": False, "error": "The account owning this API key is not active."})

        conn.execute(
            "UPDATE api_keys SET request_count = request_count + 1, last_used_at = ? WHERE id = ?",
            (utc_now(), row["id"]),
        )
        return dict(row), None


def handle_external_solve(api_key_row: Dict[str, Any], body: Dict[str, Any]) -> Tuple[int, Dict[str, Any]]:
    """POST /api/v1/external/solve — Solve any math problem and return steps + 2D/3D/Complex graph data."""
    problem = (
        body.get("problem")
        or body.get("question")
        or body.get("expression")
        or ""
    ).strip()
    if not problem:
        return 400, {"ok": False, "error": "Field 'problem' is required (e.g. {\"problem\": \"x^2 - 5x + 6 = 0\"})."}
    if len(problem) > 1500:
        return 400, {"ok": False, "error": "Problem input exceeds 1,500 character limit."}

    include_community = bool(body.get("include_community", True))
    exam_level = (body.get("exam_level") or "auto").strip().lower()
    if exam_level not in ("auto", "standard", "jee", "olympiad"):
        exam_level = "auto"

    try:
        with db_session() as conn:
            settings = get_settings(conn)
        sol = solve_with_full_pedagogy(problem, settings, exam_level=exam_level)
    except Exception as exc:
        return 400, {"ok": False, "error": f"Could not solve expression: {exc}"}

    norm_key = sol.get("normalized_key") or normalize_problem_key(problem)
    community = []
    if include_community:
        with db_session() as conn:
            community = fetch_matching_community_solutions(
                conn, norm_key, sol.get("topic", "General Mathematics"), api_key_row["user_id"], limit=6
            )

    return 200, {
        "ok": True,
        "problem": problem,
        "normalized_key": norm_key,
        "topic": sol.get("topic", "General Mathematics"),
        "difficulty": sol.get("difficulty", "Intermediate"),
        "summary": sol.get("summary", ""),
        "final_answer_latex": sol.get("final_answer_latex", ""),
        "steps": sol.get("steps", []),
        "pedagogy": sol.get("pedagogy", {}),
        "graph": sol.get("graph"),
        "alt_method": sol.get("alt_method", ""),
        "community_solutions": community,
    }


def handle_admin_list_api_keys(user: Dict[str, Any]) -> Tuple[int, Dict[str, Any]]:
    if user["role"] != ROLE_ADMIN:
        return 403, {"ok": False, "error": "Only the Primary Admin can manage External API keys."}
    with db_session() as conn:
        rows = conn.execute(
            "SELECT id, name, key_prefix, is_active, request_count, last_used_at, created_at FROM api_keys ORDER BY id DESC"
        ).fetchall()
    return 200, {"ok": True, "api_keys": [dict(r) for r in rows]}


def handle_admin_create_api_key(user: Dict[str, Any], body: Dict[str, Any]) -> Tuple[int, Dict[str, Any]]:
    if user["role"] != ROLE_ADMIN:
        return 403, {"ok": False, "error": "Only the Primary Admin can create External API keys."}
    name = (body.get("name") or "External App Key").strip()[:80]
    raw_key = generate_raw_api_key()
    prefix = raw_key[:18] + "..."
    now = utc_now()
    with db_session() as conn:
        cur = conn.execute(
            """
            INSERT INTO api_keys (user_id, name, key_prefix, key_hash, is_active, request_count, created_at)
            VALUES (?, ?, ?, ?, 1, 0, ?)
            """,
            (user["id"], name, prefix, hash_api_key(raw_key), now),
        )
        key_id = cur.lastrowid
        log_audit(conn, user, "api_key.create", "api_key", key_id, f"Created API key '{name}' ({prefix}).")
    return 201, {
        "ok": True,
        "id": key_id,
        "name": name,
        "key_prefix": prefix,
        "api_key": raw_key,
        "created_at": now,
    }


def handle_admin_revoke_api_key(user: Dict[str, Any], key_id: int) -> Tuple[int, Dict[str, Any]]:
    if user["role"] != ROLE_ADMIN:
        return 403, {"ok": False, "error": "Only the Primary Admin can revoke External API keys."}
    with db_session() as conn:
        row = conn.execute("SELECT id, name FROM api_keys WHERE id = ?", (key_id,)).fetchone()
        if not row:
            return 404, {"ok": False, "error": "API key not found."}
        conn.execute("UPDATE api_keys SET is_active = 0 WHERE id = ?", (key_id,))
        log_audit(conn, user, "api_key.revoke", "api_key", key_id, f"Revoked API key '{row['name']}'.")
    return 200, {"ok": True, "message": f"API key #{key_id} revoked."}
