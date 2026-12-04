"""Math Solver, Conversational AI Tutor Threads, Snap-to-Solve Scan & Practice Quiz API routes."""
import json
import re
from typing import Any, Dict, List, Tuple

from app.db import db_session, get_settings, utc_now
from app.math_engine import normalize_problem_key
from app.pedagogy import generate_three_practice_problems
from app.tutor_ai import (
    check_student_rough_work,
    explain_single_step_deeply,
    generate_followup_reply,
    scan_math_image,
    solve_with_full_pedagogy,
)


def _err(status: int, message: str) -> Tuple[int, Dict[str, Any]]:
    return status, {"ok": False, "error": message}


def fetch_matching_community_solutions(
    conn, normalized_key: str, topic: str, current_user_id: int, limit: int = 12
) -> List[Dict[str, Any]]:
    """Find community-contributed solution images matching the same or closely related math problem."""
    rows = conn.execute(
        """
        SELECT cs.*, u.username AS author_username, u.display_name AS author_display_name, u.role AS author_role,
               v.username AS verified_by_username,
               EXISTS(SELECT 1 FROM community_upvotes cu WHERE cu.solution_id = cs.id AND cu.user_id = ?) AS user_upvoted,
               CASE
                   WHEN cs.normalized_key = ? THEN 100
                   WHEN cs.normalized_key LIKE ? OR ? LIKE '%' || cs.normalized_key || '%' THEN 60
                   WHEN lower(cs.topic) = lower(?) THEN 25
                   ELSE 10
               END AS match_score
        FROM community_solutions cs
        JOIN users u ON u.id = cs.user_id
        LEFT JOIN users v ON v.id = cs.verified_by
        WHERE (cs.moderation_status = 'approved' OR cs.user_id = ?)
          AND (
              cs.normalized_key = ?
              OR cs.normalized_key LIKE ?
              OR (? != '' AND length(cs.normalized_key) >= 4 AND ? LIKE '%' || cs.normalized_key || '%')
              OR lower(cs.topic) = lower(?)
          )
        ORDER BY match_score DESC, cs.is_verified_solution DESC, cs.upvotes DESC, cs.created_at DESC
        LIMIT ?
        """,
        (
            current_user_id,
            normalized_key,
            f"%{normalized_key}%" if len(normalized_key) >= 4 else "__none__",
            normalized_key,
            topic,
            current_user_id,
            normalized_key,
            f"%{normalized_key}%" if len(normalized_key) >= 4 else "__none__",
            normalized_key,
            normalized_key,
            topic,
            limit,
        ),
    ).fetchall()

    results = []
    for r in rows:
        results.append({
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
            "match_type": "exact" if r["match_score"] >= 100 else ("close" if r["match_score"] >= 60 else "topic"),
            "author": {
                "id": r["user_id"],
                "username": r["author_username"],
                "display_name": r["author_display_name"] or r["author_username"],
                "role": r["author_role"],
            },
            "created_at": r["created_at"],
        })
    return results


def _serialize_message(r) -> Dict[str, Any]:
    pedagogy_raw = r["pedagogy_json"] if "pedagogy_json" in r.keys() else "{}"
    return {
        "id": r["id"],
        "thread_id": r["thread_id"],
        "sender": r["sender"],
        "content": r["content"],
        "latex": r["latex"] or "",
        "steps": json.loads(r["steps_json"] or "[]"),
        "graph": json.loads(r["graph_json"] or "null"),
        "pedagogy": json.loads(pedagogy_raw or "{}"),
        "created_at": r["created_at"],
    }


def create_solved_thread(
    user: Dict[str, Any],
    problem: str,
    title_prefix: str = "",
    exam_level: str = "auto",
) -> Dict[str, Any]:
    """Solve a single math problem with full zero-prior-knowledge pedagogy and persist thread."""
    with db_session() as conn:
        settings = get_settings(conn)

    clean_level = exam_level if exam_level in ("auto", "standard", "jee", "olympiad") else "auto"
    sol = solve_with_full_pedagogy(problem, settings, exam_level=clean_level)
    now = utc_now()
    base_title = f"{title_prefix}{problem}" if title_prefix else problem
    title = base_title if len(base_title) <= 78 else base_title[:75] + "..."
    norm_key = sol.get("normalized_key") or normalize_problem_key(problem)
    pedagogy = sol.get("pedagogy") or {}
    metadata = {
        "final_answer_latex": sol.get("final_answer_latex", ""),
        "steps": sol.get("steps", []),
        "concept_brief": pedagogy.get("concept_brief", {}),
        "alt_method": sol.get("alt_method", ""),
        "exam_level": pedagogy.get("exam_level", clean_level),
        "has_graph": sol.get("graph") is not None,
        "graph_dimension": sol["graph"]["dimension"] if sol.get("graph") else None,
    }

    with db_session() as conn:
        cur = conn.execute(
            """
            INSERT INTO math_threads
                (user_id, title, original_problem, normalized_key, topic, difficulty, solution_summary, metadata_json, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                user["id"],
                title,
                problem,
                norm_key,
                sol.get("topic", "General Mathematics"),
                sol.get("difficulty", "Intermediate"),
                sol.get("summary", ""),
                json.dumps(metadata),
                now,
                now,
            ),
        )
        thread_id = cur.lastrowid

        conn.execute(
            """
            INSERT INTO thread_messages (thread_id, sender, content, latex, steps_json, graph_json, pedagogy_json, created_at)
            VALUES (?, 'user', ?, '', '[]', 'null', '{}', ?)
            """,
            (thread_id, problem, now),
        )
        conn.execute(
            """
            INSERT INTO thread_messages (thread_id, sender, content, latex, steps_json, graph_json, pedagogy_json, created_at)
            VALUES (?, 'assistant', ?, ?, ?, ?, ?, ?)
            """,
            (
                thread_id,
                sol.get("summary", ""),
                sol.get("final_answer_latex", ""),
                json.dumps(sol.get("steps", [])),
                json.dumps(sol.get("graph")),
                json.dumps(pedagogy),
                now,
            ),
        )

        thread_row = conn.execute("SELECT * FROM math_threads WHERE id = ?", (thread_id,)).fetchone()
        msg_rows = conn.execute(
            "SELECT * FROM thread_messages WHERE thread_id = ? ORDER BY id ASC", (thread_id,)
        ).fetchall()
        community = fetch_matching_community_solutions(conn, norm_key, thread_row["topic"], user["id"])

    return {
        "thread": {
            "id": thread_row["id"],
            "title": thread_row["title"],
            "original_problem": thread_row["original_problem"],
            "normalized_key": thread_row["normalized_key"],
            "topic": thread_row["topic"],
            "difficulty": thread_row["difficulty"],
            "solution_summary": thread_row["solution_summary"],
            "created_at": thread_row["created_at"],
            "updated_at": thread_row["updated_at"],
        },
        "messages": [_serialize_message(m) for m in msg_rows],
        "community_solutions": community,
    }


def handle_solve(user: Dict[str, Any], body: Dict[str, Any]) -> Tuple[int, Dict[str, Any]]:
    problem = (body.get("problem") or "").strip()
    exam_level = (body.get("exam_level") or "auto").strip().lower()
    if exam_level not in ("auto", "standard", "jee", "olympiad"):
        exam_level = "auto"
    if not problem:
        return _err(400, "Please enter a math problem or equation to solve.")
    if len(problem) > 1500:
        return _err(400, "Problem input is too long (max 1,500 characters).")

    try:
        res = create_solved_thread(user, problem, exam_level=exam_level)
    except Exception as exc:
        return _err(400, f"Could not solve expression: {exc}")

    return 201, {"ok": True, **res}


def handle_list_threads(user: Dict[str, Any], query_params: Dict[str, Any]) -> Tuple[int, Dict[str, Any]]:
    q = (query_params.get("q") or "").strip().lower()
    with db_session() as conn:
        if q:
            rows = conn.execute(
                """
                SELECT id, title, original_problem, normalized_key, topic, difficulty, created_at, updated_at
                FROM math_threads
                WHERE user_id = ? AND (lower(title) LIKE ? OR lower(topic) LIKE ? OR lower(original_problem) LIKE ?)
                ORDER BY updated_at DESC LIMIT 50
                """,
                (user["id"], f"%{q}%", f"%{q}%", f"%{q}%"),
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT id, title, original_problem, normalized_key, topic, difficulty, created_at, updated_at
                FROM math_threads
                WHERE user_id = ?
                ORDER BY updated_at DESC LIMIT 50
                """,
                (user["id"],),
            ).fetchall()
    return 200, {"ok": True, "threads": [dict(r) for r in rows]}


def handle_get_thread(user: Dict[str, Any], thread_id: int) -> Tuple[int, Dict[str, Any]]:
    with db_session() as conn:
        t = conn.execute("SELECT * FROM math_threads WHERE id = ?", (thread_id,)).fetchone()
        if not t:
            return _err(404, "Thread not found.")
        if t["user_id"] != user["id"] and user["role"] not in ("admin", "sub_admin"):
            return _err(403, "You do not have access to this thread.")

        msgs = conn.execute(
            "SELECT * FROM thread_messages WHERE thread_id = ? ORDER BY id ASC", (thread_id,)
        ).fetchall()
        community = fetch_matching_community_solutions(conn, t["normalized_key"], t["topic"], user["id"])

    return 200, {
        "ok": True,
        "thread": {
            "id": t["id"],
            "title": t["title"],
            "original_problem": t["original_problem"],
            "normalized_key": t["normalized_key"],
            "topic": t["topic"],
            "difficulty": t["difficulty"],
            "solution_summary": t["solution_summary"],
            "created_at": t["created_at"],
            "updated_at": t["updated_at"],
        },
        "messages": [_serialize_message(m) for m in msgs],
        "community_solutions": community,
    }


def handle_followup_message(user: Dict[str, Any], thread_id: int, body: Dict[str, Any]) -> Tuple[int, Dict[str, Any]]:
    content = (body.get("message") or "").strip()
    if not content:
        return _err(400, "Please type a follow-up question.")
    if len(content) > 2000:
        return _err(400, "Follow-up message is too long (max 2,000 characters).")

    # Detect PDF one-by-one chat navigation commands ("next", "next question", "prev", "previous")
    low = content.lower().strip(" .!?")
    if low in ("next", "next question", "go next", "next problem", "continue"):
        return 200, {"ok": True, "pdf_nav_action": "next"}
    if low in ("prev", "previous", "previous question", "go back", "previous problem"):
        return 200, {"ok": True, "pdf_nav_action": "prev"}

    now = utc_now()
    with db_session() as conn:
        t = conn.execute("SELECT * FROM math_threads WHERE id = ?", (thread_id,)).fetchone()
        if not t:
            return _err(404, "Thread not found.")
        if t["user_id"] != user["id"]:
            return _err(403, "You can only post follow-ups in your own threads.")

        history_rows = conn.execute(
            "SELECT sender, content FROM thread_messages WHERE thread_id = ? ORDER BY id ASC", (thread_id,)
        ).fetchall()
        history = [dict(r) for r in history_rows]
        settings = get_settings(conn)

        cur_u = conn.execute(
            """
            INSERT INTO thread_messages (thread_id, sender, content, latex, steps_json, graph_json, pedagogy_json, created_at)
            VALUES (?, 'user', ?, '', '[]', 'null', '{}', ?)
            """,
            (thread_id, content, now),
        )
        user_msg_id = cur_u.lastrowid

        reply = generate_followup_reply(dict(t), history, content, settings)

        cur_a = conn.execute(
            """
            INSERT INTO thread_messages (thread_id, sender, content, latex, steps_json, graph_json, pedagogy_json, created_at)
            VALUES (?, 'assistant', ?, ?, ?, ?, '{}', ?)
            """,
            (
                thread_id,
                reply.get("content", ""),
                reply.get("latex", ""),
                json.dumps(reply.get("steps", [])),
                json.dumps(reply.get("graph")),
                now,
            ),
        )
        asst_msg_id = cur_a.lastrowid
        conn.execute("UPDATE math_threads SET updated_at = ? WHERE id = ?", (now, thread_id))

        u_row = conn.execute("SELECT * FROM thread_messages WHERE id = ?", (user_msg_id,)).fetchone()
        a_row = conn.execute("SELECT * FROM thread_messages WHERE id = ?", (asst_msg_id,)).fetchone()

    return 201, {
        "ok": True,
        "user_message": _serialize_message(u_row),
        "assistant_message": _serialize_message(a_row),
    }


def handle_generate_practice(user: Dict[str, Any], thread_id: int) -> Tuple[int, Dict[str, Any]]:
    """POST /api/tutor/threads/<id>/practice — Generate 3 verified similar practice problems."""
    with db_session() as conn:
        t = conn.execute("SELECT * FROM math_threads WHERE id = ?", (thread_id,)).fetchone()
        if not t:
            return _err(404, "Thread not found.")
        if t["user_id"] != user["id"] and user["role"] not in ("admin", "sub_admin"):
            return _err(403, "Forbidden.")

    problems = generate_three_practice_problems(t["topic"], t["original_problem"])
    return 200, {
        "ok": True,
        "topic": t["topic"],
        "practice_problems": problems,
    }


def handle_scan_question(user: Dict[str, Any], body: Dict[str, Any]) -> Tuple[int, Dict[str, Any]]:
    """POST /api/tutor/scan — Snap-to-Solve photo or handwriting canvas OCR extraction."""
    image_data = (body.get("image_data") or "").strip()
    source_kind = (body.get("source_kind") or "photo").strip()
    if not image_data:
        return _err(400, "Please capture/upload an image or draw an equation first.")

    with db_session() as conn:
        settings = get_settings(conn)

    res = scan_math_image(image_data, source_kind=source_kind, settings=settings)
    if not res.get("ok"):
        return _err(400, res.get("error", "Could not read image."))
    return 200, res


def handle_delete_thread(user: Dict[str, Any], thread_id: int) -> Tuple[int, Dict[str, Any]]:
    with db_session() as conn:
        t = conn.execute("SELECT id, user_id FROM math_threads WHERE id = ?", (thread_id,)).fetchone()
        if not t:
            return _err(404, "Thread not found.")
        if t["user_id"] != user["id"] and user["role"] not in ("admin", "sub_admin"):
            return _err(403, "Forbidden.")
        conn.execute("DELETE FROM math_threads WHERE id = ?", (thread_id,))
    return 200, {"ok": True, "deleted_id": thread_id}



def handle_explain_step(user: Dict[str, Any], thread_id: int, body: Dict[str, Any]) -> Tuple[int, Dict[str, Any]]:
    """POST /api/tutor/threads/<id>/explain-step — Deep 'Why this step?' explanation."""
    step_index = int(body.get("step_index", 0))
    with db_session() as conn:
        t = conn.execute("SELECT * FROM math_threads WHERE id = ?", (thread_id,)).fetchone()
        if not t:
            return _err(404, "Thread not found.")
        if t["user_id"] != user["id"] and user["role"] not in ("admin", "sub_admin"):
            return _err(403, "Forbidden.")
        settings = get_settings(conn)

    res = explain_single_step_deeply(dict(t), step_index, settings)
    return (200 if res.get("ok") else 400), res


def handle_check_rough_work(user: Dict[str, Any], thread_id: int, body: Dict[str, Any]) -> Tuple[int, Dict[str, Any]]:
    """POST /api/tutor/threads/<id>/check-work — Photo/text student rough-work mistake finder."""
    work_text = (body.get("work_text") or "").strip()
    image_data = (body.get("image_data") or "").strip()
    with db_session() as conn:
        t = conn.execute("SELECT * FROM math_threads WHERE id = ?", (thread_id,)).fetchone()
        if not t:
            return _err(404, "Thread not found.")
        if t["user_id"] != user["id"] and user["role"] not in ("admin", "sub_admin"):
            return _err(403, "Forbidden.")
        settings = get_settings(conn)

    res = check_student_rough_work(dict(t), work_text, image_data, settings)
    return (200 if res.get("ok") else 400), res
