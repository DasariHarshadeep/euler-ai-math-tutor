"""Community Solution Sharing ("+" Add Picture) API routes."""
import base64
import re
import uuid
from typing import Any, Dict, Tuple

from app.config import MAX_UPLOAD_BYTES, UPLOADS_DIR
from app.db import db_session, get_settings, log_audit, utc_now
from app.math_engine import normalize_problem_key
from app.routes_tutor import fetch_matching_community_solutions


MIME_TO_EXT = {
    "image/png": ".png",
    "image/jpeg": ".jpg",
    "image/jpg": ".jpg",
    "image/webp": ".webp",
    "image/gif": ".gif",
}

# SECURITY: user uploads are raster images only (SVG can embed <script> => stored XSS). Verify real magic bytes.
_MAGIC_SIGNATURES = {
    ".png": (b"\x89PNG\r\n\x1a\n",),
    ".jpg": (b"\xff\xd8\xff",),
    ".gif": (b"GIF87a", b"GIF89a"),
    ".webp": (b"RIFF",),
}


def _looks_like_image(ext: str, data: bytes) -> bool:
    sigs = _MAGIC_SIGNATURES.get(ext, ())
    if not any(data.startswith(s) for s in sigs):
        return False
    if ext == ".webp" and data[8:12] != b"WEBP":
        return False
    return True


def _err(status: int, message: str) -> Tuple[int, Dict[str, Any]]:
    return status, {"ok": False, "error": message}


def handle_list_community(user: Dict[str, Any], query_params: Dict[str, Any]) -> Tuple[int, Dict[str, Any]]:
    problem = (query_params.get("problem") or "").strip()
    topic = (query_params.get("topic") or "").strip()
    q = (query_params.get("q") or "").strip().lower()

    with db_session() as conn:
        if problem:
            norm = normalize_problem_key(problem)
            items = fetch_matching_community_solutions(conn, norm, topic or "General Mathematics", user["id"], limit=20)
            return 200, {"ok": True, "solutions": items, "normalized_key": norm}

        sql = """
            SELECT cs.*, u.username AS author_username, u.display_name AS author_display_name, u.role AS author_role,
                   v.username AS verified_by_username,
                   EXISTS(SELECT 1 FROM community_upvotes cu WHERE cu.solution_id = cs.id AND cu.user_id = ?) AS user_upvoted
            FROM community_solutions cs
            JOIN users u ON u.id = cs.user_id
            LEFT JOIN users v ON v.id = cs.verified_by
            WHERE (cs.moderation_status = 'approved' OR cs.user_id = ?)
        """
        params = [user["id"], user["id"]]
        if topic and topic.lower() != "all":
            sql += " AND lower(cs.topic) = lower(?)"
            params.append(topic)
        if q:
            sql += " AND (lower(cs.problem_text) LIKE ? OR lower(cs.tags) LIKE ? OR lower(cs.caption) LIKE ? OR lower(cs.topic) LIKE ?)"
            like = f"%{q}%"
            params.extend([like, like, like, like])
        sql += " ORDER BY cs.is_verified_solution DESC, cs.upvotes DESC, cs.created_at DESC LIMIT 40"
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
            "is_verified_solution": bool(r["is_verified_solution"]),
            "verified_by_username": r["verified_by_username"] or "",
            "upvotes": r["upvotes"],
            "user_upvoted": bool(r["user_upvoted"]),
            "author": {
                "id": r["user_id"],
                "username": r["author_username"],
                "display_name": r["author_display_name"] or r["author_username"],
                "role": r["author_role"],
            },
            "created_at": r["created_at"],
        }
        for r in rows
    ]
    return 200, {"ok": True, "solutions": items}


def handle_upload_solution(user: Dict[str, Any], body: Dict[str, Any]) -> Tuple[int, Dict[str, Any]]:
    """Upload a handwritten or printed solution picture (via device camera or file picker)."""
    problem_text = (body.get("problem_text") or "").strip()
    topic = (body.get("topic") or "General Mathematics").strip()[:80]
    tags = (body.get("tags") or "").strip()[:200]
    caption = (body.get("caption") or "").strip()[:400]
    thread_id = body.get("thread_id")
    image_data_url = (body.get("image_data") or "").strip()

    if not problem_text:
        return _err(400, "Please specify the math problem this solution answers.")
    if not image_data_url:
        return _err(400, "Please attach or capture a photo of your solution.")

    # Parse data URL: data:image/png;base64,...
    m = re.match(r"^data:(image/[a-zA-Z0-9.+\-]+);base64,(.+)$", image_data_url, re.S)
    if not m:
        return _err(400, "Invalid image upload format. Please upload a PNG, JPG, WEBP, GIF, or SVG image.")

    mime = m.group(1).lower()
    ext = MIME_TO_EXT.get(mime)
    if not ext:
        return _err(400, f"Unsupported image type '{mime}'. Allowed: PNG, JPG, WEBP, GIF, SVG.")

    try:
        raw_bytes = base64.b64decode(m.group(2), validate=True)
    except Exception:
        return _err(400, "Image data is corrupted or invalid base64.")

    if len(raw_bytes) < 32:
        return _err(400, "Image file is empty or too small.")
    if not _looks_like_image(ext, raw_bytes):
        return _err(400, "File content does not match a real PNG, JPG, WEBP, or GIF image.")
    if len(raw_bytes) > MAX_UPLOAD_BYTES:
        return _err(413, f"Image exceeds the maximum allowed size ({MAX_UPLOAD_BYTES // (1024*1024)} MB).")

    filename = f"sol_{uuid.uuid4().hex[:16]}{ext}"
    filepath = UPLOADS_DIR / filename
    filepath.write_bytes(raw_bytes)

    norm_key = normalize_problem_key(problem_text)
    now = utc_now()

    with db_session() as conn:
        settings = get_settings(conn)
        auto_approve = settings.get("community_auto_approve", "true").lower() == "true"
        mod_status = "approved" if (auto_approve or user["role"] in ("admin", "sub_admin")) else "pending"

        cur = conn.execute(
            """
            INSERT INTO community_solutions
                (user_id, thread_id, problem_text, normalized_key, topic, tags, caption,
                 image_filename, image_mime, moderation_status, upvotes, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?)
            """,
            (
                user["id"],
                int(thread_id) if thread_id else None,
                problem_text,
                norm_key,
                topic,
                tags,
                caption,
                filename,
                mime,
                mod_status,
                now,
            ),
        )
        sol_id = cur.lastrowid
        log_audit(
            conn,
            user,
            "community.upload_solution",
            "community_solution",
            sol_id,
            f"Uploaded solution image for '{problem_text[:60]}' (status={mod_status}).",
        )

    return 201, {
        "ok": True,
        "message": (
            "Your solution picture has been published to the Community Repository!"
            if mod_status == "approved"
            else "Your solution picture has been submitted and is awaiting moderator approval."
        ),
        "solution": {
            "id": sol_id,
            "problem_text": problem_text,
            "normalized_key": norm_key,
            "topic": topic,
            "tags": [t.strip() for t in tags.split(",") if t.strip()],
            "caption": caption,
            "image_url": f"/uploads/{filename}",
            "moderation_status": mod_status,
            "upvotes": 0,
            "user_upvoted": False,
            "author": {
                "id": user["id"],
                "username": user["username"],
                "display_name": user.get("display_name") or user["username"],
                "role": user["role"],
            },
            "created_at": now,
        },
    }


def handle_toggle_upvote(user: Dict[str, Any], solution_id: int) -> Tuple[int, Dict[str, Any]]:
    with db_session() as conn:
        sol = conn.execute("SELECT id, upvotes FROM community_solutions WHERE id = ?", (solution_id,)).fetchone()
        if not sol:
            return _err(404, "Community solution not found.")
        existing = conn.execute(
            "SELECT 1 FROM community_upvotes WHERE user_id = ? AND solution_id = ?",
            (user["id"], solution_id),
        ).fetchone()
        if existing:
            conn.execute(
                "DELETE FROM community_upvotes WHERE user_id = ? AND solution_id = ?",
                (user["id"], solution_id),
            )
            conn.execute("UPDATE community_solutions SET upvotes = MAX(0, upvotes - 1) WHERE id = ?", (solution_id,))
            upvoted = False
        else:
            conn.execute(
                "INSERT INTO community_upvotes (user_id, solution_id, created_at) VALUES (?, ?, ?)",
                (user["id"], solution_id, utc_now()),
            )
            conn.execute("UPDATE community_solutions SET upvotes = upvotes + 1 WHERE id = ?", (solution_id,))
            upvoted = True
        new_count = conn.execute("SELECT upvotes FROM community_solutions WHERE id = ?", (solution_id,)).fetchone()["upvotes"]
    return 200, {"ok": True, "solution_id": solution_id, "upvotes": new_count, "user_upvoted": upvoted}


def handle_flag_solution(user: Dict[str, Any], solution_id: int, body: Dict[str, Any]) -> Tuple[int, Dict[str, Any]]:
    reason = (body.get("reason") or "Flagged by community member for review").strip()[:240]
    with db_session() as conn:
        sol = conn.execute("SELECT id FROM community_solutions WHERE id = ?", (solution_id,)).fetchone()
        if not sol:
            return _err(404, "Solution not found.")
        conn.execute(
            "UPDATE community_solutions SET moderation_status = 'flagged', moderation_note = ? WHERE id = ?",
            (reason, solution_id),
        )
        log_audit(conn, user, "community.flag_solution", "community_solution", solution_id, reason)
    return 200, {"ok": True, "message": "Solution flagged for Admin/Sub-Admin moderation review."}


def handle_delete_solution(user: Dict[str, Any], solution_id: int) -> Tuple[int, Dict[str, Any]]:
    with db_session() as conn:
        sol = conn.execute("SELECT * FROM community_solutions WHERE id = ?", (solution_id,)).fetchone()
        if not sol:
            return _err(404, "Solution not found.")
        if sol["user_id"] != user["id"] and user["role"] not in ("admin", "sub_admin"):
            return _err(403, "You do not have permission to delete this solution.")
        filename = sol["image_filename"]
        conn.execute("DELETE FROM community_solutions WHERE id = ?", (solution_id,))
        log_audit(conn, user, "community.delete_solution", "community_solution", solution_id, f"Deleted image {filename}")

    if filename and not filename.startswith("seed_"):
        try:
            (UPLOADS_DIR / filename).unlink(missing_ok=True)
        except OSError:
            pass
    return 200, {"ok": True, "deleted_id": solution_id}
