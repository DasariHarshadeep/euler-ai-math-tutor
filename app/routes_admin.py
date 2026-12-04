"""Strict Role-Based Access Control (1 Primary Admin + max 3 Sub-Admins) Dashboard APIs."""
import secrets
import sqlite3
from typing import Any, Dict, Tuple

from app.config import (
    MAX_PRIMARY_ADMINS,
    MAX_SUB_ADMINS,
    ROLE_ADMIN,
    ROLE_SUB_ADMIN,
    ROLE_USER,
    UPLOADS_DIR,
)
from app.db import db_session, get_settings, log_audit, serialize_user, utc_now
from app.security import hash_password, validate_password_strength
from app.tutor_ai import (
    PROVIDER_META,
    build_failover_chain,
    get_effective_provider_key,
    get_provider_model,
    mask_api_key,
    test_ai_provider_connection,
)


_SECRET_SETTING_KEYS = ("gemini_api_key", "groq_api_key", "openrouter_api_key")


def _sanitize_settings_for_admin(settings: Dict[str, str]) -> Dict[str, Any]:
    out: Dict[str, Any] = {k: v for k, v in settings.items() if k not in _SECRET_SETTING_KEYS}
    for prov in ("gemini", "groq", "openrouter"):
        db_field = f"{prov}_api_key"
        eff = get_effective_provider_key(prov, settings)
        out[f"{prov}_api_key_configured"] = bool(eff)
        out[f"{prov}_api_key_masked"] = mask_api_key(eff) if eff else ""
        out[f"{prov}_api_key_source"] = "admin_console" if (settings.get(db_field) or "").strip() else ("env_var" if eff else "none")
        out[f"{prov}_model"] = get_provider_model(prov, settings)
    chain = build_failover_chain(settings, advance_rotation=False)
    out["active_failover_order"] = [p for p, _, _ in chain] + ["builtin"]
    out["provider_catalog"] = {
        k: {
            "name": v["name"],
            "key_url": v["key_url"],
            "env_var": v["env_var"],
            "models": v["models"],
            "default_model": v["default_model"],
            "capabilities": v["capabilities"],
        }
        for k, v in PROVIDER_META.items()
    }
    return out


def _err(status: int, message: str) -> Tuple[int, Dict[str, Any]]:
    return status, {"ok": False, "error": message}


def _require_staff(user: Dict[str, Any]) -> Tuple[bool, Tuple[int, Dict[str, Any]]]:
    if user["role"] not in (ROLE_ADMIN, ROLE_SUB_ADMIN):
        return False, _err(403, "Admin or Sub-Admin privileges required.")
    return True, (200, {})


def _require_primary_admin(user: Dict[str, Any]) -> Tuple[bool, Tuple[int, Dict[str, Any]]]:
    if user["role"] != ROLE_ADMIN:
        return False, _err(403, "Only the Primary Admin (Super Admin) can manage Sub-Admin role slots.")
    return True, (200, {})


def handle_admin_overview(user: Dict[str, Any]) -> Tuple[int, Dict[str, Any]]:
    ok, err = _require_staff(user)
    if not ok:
        return err

    with db_session() as conn:
        role_counts = {
            r["role"]: r["c"]
            for r in conn.execute("SELECT role, COUNT(*) AS c FROM users GROUP BY role").fetchall()
        }
        status_counts = {
            r["status"]: r["c"]
            for r in conn.execute("SELECT status, COUNT(*) AS c FROM users GROUP BY status").fetchall()
        }
        mod_counts = {
            r["moderation_status"]: r["c"]
            for r in conn.execute("SELECT moderation_status, COUNT(*) AS c FROM community_solutions GROUP BY moderation_status").fetchall()
        }
        total_threads = conn.execute("SELECT COUNT(*) AS c FROM math_threads").fetchone()["c"]
        total_messages = conn.execute("SELECT COUNT(*) AS c FROM thread_messages").fetchone()["c"]
        sub_admins = [
            serialize_user(r, include_private=True)
            for r in conn.execute("SELECT * FROM users WHERE role = ? ORDER BY created_at ASC", (ROLE_SUB_ADMIN,)).fetchall()
        ]
        primary_admin = conn.execute("SELECT * FROM users WHERE role = ? LIMIT 1", (ROLE_ADMIN,)).fetchone()
        recent_logs = [
            dict(r)
            for r in conn.execute("SELECT * FROM audit_logs ORDER BY id DESC LIMIT 25").fetchall()
        ]
        settings = get_settings(conn)

    return 200, {
        "ok": True,
        "stats": {
            "total_users": sum(role_counts.values()),
            "active_users": status_counts.get("active", 0),
            "suspended_users": status_counts.get("suspended", 0),
            "banned_users": status_counts.get("banned", 0),
            "total_threads": total_threads,
            "total_messages": total_messages,
            "community_total": sum(mod_counts.values()),
            "community_approved": mod_counts.get("approved", 0),
            "community_pending": mod_counts.get("pending", 0),
            "community_flagged": mod_counts.get("flagged", 0),
            "community_rejected": mod_counts.get("rejected", 0),
        },
        "rbac_slots": {
            "primary_admin": {
                "used": role_counts.get(ROLE_ADMIN, 0),
                "max": MAX_PRIMARY_ADMINS,
                "holder": serialize_user(primary_admin, include_private=True) if primary_admin else None,
            },
            "sub_admins": {
                "used": role_counts.get(ROLE_SUB_ADMIN, 0),
                "max": MAX_SUB_ADMINS,
                "remaining": max(0, MAX_SUB_ADMINS - role_counts.get(ROLE_SUB_ADMIN, 0)),
                "holders": sub_admins,
            },
        },
        "recent_audit_logs": recent_logs,
        "settings": _sanitize_settings_for_admin(settings),
    }


def handle_admin_list_users(user: Dict[str, Any], query_params: Dict[str, Any]) -> Tuple[int, Dict[str, Any]]:
    ok, err = _require_staff(user)
    if not ok:
        return err

    q = (query_params.get("q") or "").strip().lower()
    role_filter = (query_params.get("role") or "").strip().lower()
    status_filter = (query_params.get("status") or "").strip().lower()

    sql = "SELECT * FROM users WHERE 1=1"
    params = []
    if q:
        sql += " AND (lower(username) LIKE ? OR lower(COALESCE(email,'')) LIKE ? OR lower(COALESCE(phone,'')) LIKE ? OR lower(COALESCE(display_name,'')) LIKE ?)"
        like = f"%{q}%"
        params.extend([like, like, like, like])
    if role_filter in (ROLE_ADMIN, ROLE_SUB_ADMIN, ROLE_USER):
        sql += " AND role = ?"
        params.append(role_filter)
    if status_filter in ("active", "suspended", "banned"):
        sql += " AND status = ?"
        params.append(status_filter)
    sql += " ORDER BY CASE role WHEN 'admin' THEN 0 WHEN 'sub_admin' THEN 1 ELSE 2 END, created_at DESC"

    with db_session() as conn:
        rows = conn.execute(sql, params).fetchall()
        sub_count = conn.execute("SELECT COUNT(*) AS c FROM users WHERE role = ?", (ROLE_SUB_ADMIN,)).fetchone()["c"]

    return 200, {
        "ok": True,
        "users": [serialize_user(r, include_private=True) for r in rows],
        "sub_admin_slots": {"used": sub_count, "max": MAX_SUB_ADMINS},
    }


def handle_admin_update_role(user: Dict[str, Any], target_id: int, body: Dict[str, Any]) -> Tuple[int, Dict[str, Any]]:
    """Strict 1 Primary Admin + Max 3 Sub-Admins enforcement (Primary Admin ONLY)."""
    ok, err = _require_primary_admin(user)
    if not ok:
        return err

    new_role = (body.get("role") or "").strip().lower()
    if new_role == ROLE_ADMIN:
        return _err(409, "RBAC Policy: Strictly 1 Primary Admin is allowed in the system.")
    if new_role not in (ROLE_SUB_ADMIN, ROLE_USER):
        return _err(400, "Role must be 'sub_admin' or 'user'.")

    with db_session() as conn:
        conn.execute("BEGIN IMMEDIATE")
        target = conn.execute("SELECT * FROM users WHERE id = ?", (target_id,)).fetchone()
        if not target:
            return _err(404, "Target user not found.")
        if target["role"] == ROLE_ADMIN:
            return _err(403, "The sole Primary Admin account cannot be demoted.")
        if target["role"] == new_role:
            return 200, {"ok": True, "message": "Role unchanged.", "user": serialize_user(target, include_private=True)}

        if new_role == ROLE_SUB_ADMIN:
            if target["status"] != "active":
                return _err(400, "Only active accounts can be assigned a Sub-Admin slot.")
            current_subs = conn.execute(
                "SELECT COUNT(*) AS c FROM users WHERE role = ?", (ROLE_SUB_ADMIN,)
            ).fetchone()["c"]
            if current_subs >= MAX_SUB_ADMINS:
                return _err(
                    409,
                    f"Sub-Admin limit reached ({current_subs}/{MAX_SUB_ADMINS}). Revoke an existing Sub-Admin slot before assigning a new one.",
                )

        try:
            conn.execute("UPDATE users SET role = ? WHERE id = ?", (new_role, target_id))
        except sqlite3.IntegrityError as exc:
            return _err(409, str(exc))

        updated = conn.execute("SELECT * FROM users WHERE id = ?", (target_id,)).fetchone()
        log_audit(
            conn,
            user,
            "admin.update_role",
            "user",
            target_id,
            f"Changed @{target['username']} role from '{target['role']}' to '{new_role}'.",
        )
        new_sub_count = conn.execute("SELECT COUNT(*) AS c FROM users WHERE role = ?", (ROLE_SUB_ADMIN,)).fetchone()["c"]

    return 200, {
        "ok": True,
        "message": f"Updated @{updated['username']} to {new_role}. Sub-Admin slots: {new_sub_count}/{MAX_SUB_ADMINS}.",
        "user": serialize_user(updated, include_private=True),
        "sub_admin_slots": {"used": new_sub_count, "max": MAX_SUB_ADMINS},
    }


def handle_admin_update_status(user: Dict[str, Any], target_id: int, body: Dict[str, Any]) -> Tuple[int, Dict[str, Any]]:
    ok, err = _require_staff(user)
    if not ok:
        return err

    new_status = (body.get("status") or "").strip().lower()
    reason = (body.get("reason") or "").strip()[:240]
    if new_status not in ("active", "suspended", "banned"):
        return _err(400, "Status must be 'active', 'suspended', or 'banned'.")

    with db_session() as conn:
        target = conn.execute("SELECT * FROM users WHERE id = ?", (target_id,)).fetchone()
        if not target:
            return _err(404, "Target user not found.")
        if target["id"] == user["id"]:
            return _err(400, "You cannot suspend or ban your own account.")
        if target["role"] == ROLE_ADMIN:
            return _err(403, "The Primary Admin account cannot be suspended or banned.")
        if user["role"] == ROLE_SUB_ADMIN and target["role"] == ROLE_SUB_ADMIN:
            return _err(403, "Sub-Admins cannot suspend or ban other Sub-Admins.")

        conn.execute("UPDATE users SET status = ? WHERE id = ?", (new_status, target_id))
        updated = conn.execute("SELECT * FROM users WHERE id = ?", (target_id,)).fetchone()
        log_audit(
            conn,
            user,
            "admin.update_user_status",
            "user",
            target_id,
            f"Set @{target['username']} status to '{new_status}'. {reason}".strip(),
        )

    return 200, {
        "ok": True,
        "message": f"Account @{updated['username']} is now {new_status}.",
        "user": serialize_user(updated, include_private=True),
    }


def handle_admin_reset_password(user: Dict[str, Any], target_id: int, body: Dict[str, Any]) -> Tuple[int, Dict[str, Any]]:
    ok, err = _require_staff(user)
    if not ok:
        return err

    temp_password = (body.get("new_password") or "").strip()
    if not temp_password:
        # Generate a compliant temporary password automatically
        temp_password = f"Temp@{secrets.randbelow(9000) + 1000}Ax!"
    else:
        p_ok, p_msg = validate_password_strength(temp_password)
        if not p_ok:
            return _err(400, p_msg)

    with db_session() as conn:
        target = conn.execute("SELECT * FROM users WHERE id = ?", (target_id,)).fetchone()
        if not target:
            return _err(404, "Target user not found.")
        if target["role"] == ROLE_ADMIN and user["role"] != ROLE_ADMIN:
            return _err(403, "Sub-Admins cannot reset the Primary Admin's password.")
        if target["role"] == ROLE_SUB_ADMIN and user["role"] == ROLE_SUB_ADMIN and target["id"] != user["id"]:
            return _err(403, "Sub-Admins cannot reset another Sub-Admin's password.")

        conn.execute(
            "UPDATE users SET password_hash = ?, password_reset_required = 1 WHERE id = ?",
            (hash_password(temp_password), target_id),
        )
        log_audit(
            conn,
            user,
            "admin.reset_user_password",
            "user",
            target_id,
            f"Admin reset password for @{target['username']}.",
        )

    return 200, {
        "ok": True,
        "message": f"Password for @{target['username']} has been reset.",
        "temporary_password": temp_password,
    }


def handle_admin_list_moderation(user: Dict[str, Any], query_params: Dict[str, Any]) -> Tuple[int, Dict[str, Any]]:
    ok, err = _require_staff(user)
    if not ok:
        return err

    status_filter = (query_params.get("status") or "all").strip().lower()
    sql = """
        SELECT cs.*, u.username AS author_username, u.display_name AS author_display_name,
               m.username AS moderator_username, v.username AS verified_by_username
        FROM community_solutions cs
        JOIN users u ON u.id = cs.user_id
        LEFT JOIN users m ON m.id = cs.moderated_by
        LEFT JOIN users v ON v.id = cs.verified_by
        WHERE 1=1
    """
    params = []
    if status_filter in ("pending", "approved", "flagged", "rejected"):
        sql += " AND cs.moderation_status = ?"
        params.append(status_filter)
    sql += " ORDER BY CASE cs.moderation_status WHEN 'flagged' THEN 0 WHEN 'pending' THEN 1 WHEN 'approved' THEN 2 ELSE 3 END, cs.is_verified_solution DESC, cs.created_at DESC LIMIT 100"

    with db_session() as conn:
        rows = conn.execute(sql, params).fetchall()

    items = [
        {
            "id": r["id"],
            "problem_text": r["problem_text"],
            "normalized_key": r["normalized_key"],
            "topic": r["topic"],
            "tags": [t.strip() for t in (r["tags"] or "").split(",") if t.strip()],
            "caption": r["caption"] or "",
            "image_url": f"/uploads/{r['image_filename']}",
            "moderation_status": r["moderation_status"],
            "moderation_note": r["moderation_note"] or "",
            "moderated_by": r["moderator_username"],
            "moderated_at": r["moderated_at"],
            "is_verified_solution": bool(r["is_verified_solution"]),
            "verified_by": r["verified_by_username"] or "",
            "upvotes": r["upvotes"],
            "author_username": r["author_username"],
            "author_display_name": r["author_display_name"] or r["author_username"],
            "created_at": r["created_at"],
        }
        for r in rows
    ]
    return 200, {"ok": True, "items": items}


def handle_admin_toggle_verify_solution(user: Dict[str, Any], solution_id: int, body: Dict[str, Any]) -> Tuple[int, Dict[str, Any]]:
    """Allow the 1 Primary Admin and 3 Sub-Admins to award/remove the '✓ Verified Solution' badge."""
    ok, err = _require_staff(user)
    if not ok:
        return err

    now = utc_now()
    with db_session() as conn:
        sol = conn.execute("SELECT * FROM community_solutions WHERE id = ?", (solution_id,)).fetchone()
        if not sol:
            return _err(404, "Community solution not found.")
        desired = body.get("verified")
        new_val = (0 if sol["is_verified_solution"] else 1) if desired is None else (1 if bool(desired) else 0)
        if new_val == 1:
            conn.execute(
                """
                UPDATE community_solutions
                SET is_verified_solution = 1, verified_by = ?, verified_at = ?, moderation_status = 'approved'
                WHERE id = ?
                """,
                (user["id"], now, solution_id),
            )
            action_name = "moderation.verify_solution"
            msg = f"Solution #{solution_id} awarded the ✓ Verified Solution badge!"
        else:
            conn.execute(
                "UPDATE community_solutions SET is_verified_solution = 0, verified_by = NULL, verified_at = NULL WHERE id = ?",
                (solution_id,),
            )
            action_name = "moderation.unverify_solution"
            msg = f"Removed Verified Solution badge from solution #{solution_id}."
        log_audit(conn, user, action_name, "community_solution", solution_id, msg)

    return 200, {"ok": True, "solution_id": solution_id, "is_verified_solution": bool(new_val), "message": msg}


def handle_admin_moderate_item(user: Dict[str, Any], solution_id: int, body: Dict[str, Any]) -> Tuple[int, Dict[str, Any]]:
    ok, err = _require_staff(user)
    if not ok:
        return err

    action_status = (body.get("status") or "").strip().lower()
    note = (body.get("note") or "").strip()[:240]
    if action_status not in ("approved", "flagged", "rejected", "pending"):
        return _err(400, "Moderation status must be 'approved', 'flagged', 'rejected', or 'pending'.")

    now = utc_now()
    with db_session() as conn:
        sol = conn.execute("SELECT * FROM community_solutions WHERE id = ?", (solution_id,)).fetchone()
        if not sol:
            return _err(404, "Community solution not found.")
        conn.execute(
            """
            UPDATE community_solutions
            SET moderation_status = ?, moderation_note = ?, moderated_by = ?, moderated_at = ?
            WHERE id = ?
            """,
            (action_status, note, user["id"], now, solution_id),
        )
        log_audit(
            conn,
            user,
            f"moderation.{action_status}",
            "community_solution",
            solution_id,
            f"Set solution #{solution_id} ('{sol['problem_text'][:40]}') to {action_status}. {note}".strip(),
        )
    return 200, {"ok": True, "message": f"Solution #{solution_id} marked as {action_status}.", "status": action_status}


def handle_admin_delete_solution(user: Dict[str, Any], solution_id: int) -> Tuple[int, Dict[str, Any]]:
    ok, err = _require_staff(user)
    if not ok:
        return err

    with db_session() as conn:
        sol = conn.execute("SELECT * FROM community_solutions WHERE id = ?", (solution_id,)).fetchone()
        if not sol:
            return _err(404, "Community solution not found.")
        filename = sol["image_filename"]
        conn.execute("DELETE FROM community_solutions WHERE id = ?", (solution_id,))
        log_audit(
            conn,
            user,
            "moderation.delete",
            "community_solution",
            solution_id,
            f"Permanently deleted solution #{solution_id} ({filename}).",
        )

    if filename and not filename.startswith("seed_"):
        try:
            (UPLOADS_DIR / filename).unlink(missing_ok=True)
        except OSError:
            pass
    return 200, {"ok": True, "message": f"Solution #{solution_id} permanently deleted."}


def handle_admin_update_settings(user: Dict[str, Any], body: Dict[str, Any]) -> Tuple[int, Dict[str, Any]]:
    ok, err = _require_staff(user)
    if not ok:
        return err

    allowed_keys = {
        "app_name",
        "community_auto_approve",
        "allow_new_registrations",
        "ai_provider",
        "ai_model",
        "gemini_model",
        "groq_model",
        "openrouter_model",
        "announcement_banner",
        "max_upload_mb",
    }
    updates = {k: str(v).strip() for k, v in body.items() if k in allowed_keys}

    # Validate enumerated settings so a bad value can never break routing or registration
    if "ai_provider" in updates and updates["ai_provider"] not in ("auto", "builtin", "gemini", "groq", "openrouter"):
        return _err(400, "ai_provider must be one of: auto, builtin, gemini, groq, openrouter.")
    for bool_key in ("community_auto_approve", "allow_new_registrations"):
        if bool_key in updates and updates[bool_key].lower() not in ("true", "false"):
            return _err(400, f"{bool_key} must be 'true' or 'false'.")
        if bool_key in updates:
            updates[bool_key] = updates[bool_key].lower()
    if "app_name" in updates and not updates["app_name"]:
        return _err(400, "app_name cannot be empty.")
    for k in ("app_name", "announcement_banner", "ai_model", "gemini_model", "groq_model", "openrouter_model"):
        if k in updates and len(updates[k]) > 200:
            return _err(400, f"{k} is too long (max 200 characters).")

    # Primary Admin ONLY can set or clear live free AI provider keys (Gemini, Groq, OpenRouter) without restart!
    secret_actions_requested = any(
        (f"{p}_api_key" in body) or body.get(f"clear_{p}_key")
        for p in ("gemini", "groq", "openrouter")
    )
    if secret_actions_requested:
        if user["role"] != ROLE_ADMIN:
            return _err(403, "Only the Primary Admin can configure or clear AI provider API keys.")
        for prov in ("gemini", "groq", "openrouter"):
            field = f"{prov}_api_key"
            if body.get(f"clear_{prov}_key"):
                updates[field] = ""
            elif field in body:
                raw_k = str(body.get(field) or "").strip()
                if raw_k:
                    updates[field] = raw_k
                    if updates.get("ai_provider") in (None, "", "builtin"):
                        updates["ai_provider"] = "auto"

    if not updates:
        return _err(400, "No valid settings provided.")

    now = utc_now()
    with db_session() as conn:
        for k, v in updates.items():
            conn.execute(
                """
                INSERT INTO app_settings (key, value, updated_by, updated_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_by = excluded.updated_by, updated_at = excluded.updated_at
                """,
                (k, v, user["id"], now),
            )
        safe_log = {k: (mask_api_key(v) if k in _SECRET_SETTING_KEYS else v) for k, v in updates.items()}
        log_audit(
            conn,
            user,
            "admin.update_settings",
            "app_settings",
            ",".join(sorted(updates.keys())),
            f"Updated settings: {safe_log}",
        )
        new_settings = get_settings(conn)

    return 200, {"ok": True, "message": "Application settings saved (live without restart).", "settings": _sanitize_settings_for_admin(new_settings)}


def handle_admin_test_ai_provider(user: Dict[str, Any], body: Dict[str, Any]) -> Tuple[int, Dict[str, Any]]:
    """POST /api/admin/ai/test — Primary Admin live connection probe for Gemini, Groq, or OpenRouter."""
    ok, err = _require_primary_admin(user)
    if not ok:
        return err

    provider = (body.get("provider") or "").strip().lower()
    override_key = (body.get("api_key") or "").strip()
    override_model = (body.get("model") or "").strip()
    with db_session() as conn:
        settings = get_settings(conn)

    res = test_ai_provider_connection(provider, settings=settings, override_key=override_key, override_model=override_model)
    with db_session() as conn:
        log_audit(
            conn,
            user,
            "admin.test_ai_provider",
            "ai_provider",
            provider,
            f"Tested {provider} ({res.get('model','')}): {'SUCCESS' if res.get('ok') else 'FAILED'}",
        )
    return (200 if res.get("ok") else 400), res


def handle_admin_audit_logs(user: Dict[str, Any]) -> Tuple[int, Dict[str, Any]]:
    ok, err = _require_staff(user)
    if not ok:
        return err

    with db_session() as conn:
        rows = conn.execute("SELECT * FROM audit_logs ORDER BY id DESC LIMIT 100").fetchall()
    return 200, {"ok": True, "logs": [dict(r) for r in rows]}
