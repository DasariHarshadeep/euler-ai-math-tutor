"""PDF Upload & Strict One-by-One Guided Question Solver API routes."""
import base64
import json
import re
from typing import Any, Dict, Tuple

from app.db import db_session, get_settings, log_audit, utc_now
from app.pdf_parser import parse_pdf_worksheet
from app.routes_tutor import create_solved_thread, handle_get_thread
from app.tutor_ai import get_effective_gemini_key, get_provider_model

MAX_PDF_BYTES = 12 * 1024 * 1024  # 12 MB


def _err(status: int, message: str) -> Tuple[int, Dict[str, Any]]:
    return status, {"ok": False, "error": message}


def _serialize_session(row) -> Dict[str, Any]:
    questions = json.loads(row["questions_json"] or "[]")
    solved_map = json.loads(row["solved_threads_json"] or "{}")
    idx = int(row["current_index"])
    return {
        "id": row["id"],
        "filename": row["filename"],
        "total_questions": len(questions),
        "current_index": idx,
        "current_number": idx + 1,
        "current_question": questions[idx] if 0 <= idx < len(questions) else "",
        "questions": questions,
        "solved_indices": sorted(int(k) for k in solved_map.keys()),
        "has_prev": idx > 0,
        "has_next": idx + 1 < len(questions),
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def handle_pdf_upload(user: Dict[str, Any], body: Dict[str, Any]) -> Tuple[int, Dict[str, Any]]:
    """Upload a PDF worksheet/exam, extract distinct questions, and solve ONLY Question 1 first."""
    filename = (body.get("filename") or "worksheet.pdf").strip()[:120]
    pdf_data = (body.get("pdf_data") or "").strip()

    if not pdf_data:
        return _err(400, "Please upload a PDF file.")

    # Accept data URL or raw base64
    m = re.match(r"^data:[^;]+;base64,(.+)$", pdf_data, re.S)
    b64_str = m.group(1) if m else pdf_data
    try:
        pdf_bytes = base64.b64decode(b64_str, validate=True)
    except Exception:
        return _err(400, "Invalid PDF file encoding.")

    if len(pdf_bytes) < 20:
        return _err(400, "Uploaded PDF file appears to be empty.")
    if len(pdf_bytes) > MAX_PDF_BYTES:
        return _err(413, "PDF exceeds maximum allowed size (12 MB).")

    with db_session() as conn:
        settings = get_settings(conn)
    gemini_key = get_effective_gemini_key(settings)
    model = get_provider_model("gemini", settings)

    questions, source = parse_pdf_worksheet(pdf_bytes, gemini_api_key=gemini_key, gemini_model=model)
    if not questions:
        return _err(
            422,
            "Could not detect text math questions inside this PDF. If it is a scanned image PDF, configure a GEMINI_API_KEY in Admin Settings or use 'Scan Question' on a screenshot.",
        )

    # STRICT ONE-BY-ONE FLOW: Solve ONLY Question 1 (index 0) now!
    q1_result = create_solved_thread(user, questions[0], title_prefix=f"[PDF Q1/{len(questions)}] ")
    solved_map = {"0": q1_result["thread"]["id"]}
    now = utc_now()

    with db_session() as conn:
        cur = conn.execute(
            """
            INSERT INTO pdf_sessions (user_id, filename, questions_json, current_index, solved_threads_json, created_at, updated_at)
            VALUES (?, ?, ?, 0, ?, ?, ?)
            """,
            (user["id"], filename, json.dumps(questions), json.dumps(solved_map), now, now),
        )
        sid = cur.lastrowid
        row = conn.execute("SELECT * FROM pdf_sessions WHERE id = ?", (sid,)).fetchone()
        log_audit(
            conn,
            user,
            "pdf.upload_worksheet",
            "pdf_session",
            sid,
            f"Uploaded '{filename}' ({len(questions)} questions extracted via {source}; solved Q1 only).",
        )

    return 201, {
        "ok": True,
        "extraction_source": source,
        "session": _serialize_session(row),
        "thread": q1_result["thread"],
        "messages": q1_result["messages"],
        "community_solutions": q1_result["community_solutions"],
    }


def handle_pdf_list_sessions(user: Dict[str, Any]) -> Tuple[int, Dict[str, Any]]:
    with db_session() as conn:
        rows = conn.execute(
            "SELECT * FROM pdf_sessions WHERE user_id = ? ORDER BY updated_at DESC LIMIT 20",
            (user["id"],),
        ).fetchall()
    return 200, {"ok": True, "sessions": [_serialize_session(r) for r in rows]}


def handle_pdf_navigate(user: Dict[str, Any], session_id: int, body: Dict[str, Any]) -> Tuple[int, Dict[str, Any]]:
    """Advance/rewind strictly one question at a time (lazily solving each question on first visit)."""
    action = (body.get("action") or "next").strip().lower()
    target_idx_raw = body.get("index")

    with db_session() as conn:
        row = conn.execute("SELECT * FROM pdf_sessions WHERE id = ?", (session_id,)).fetchone()
        if not row:
            return _err(404, "PDF session not found.")
        if row["user_id"] != user["id"]:
            return _err(403, "Forbidden.")

        questions = json.loads(row["questions_json"] or "[]")
        solved_map = json.loads(row["solved_threads_json"] or "{}")
        cur_idx = int(row["current_index"])

    if not questions:
        return _err(400, "No questions in this PDF session.")

    if action == "next":
        new_idx = cur_idx + 1
    elif action == "prev":
        new_idx = cur_idx - 1
    elif action == "goto" and target_idx_raw is not None:
        new_idx = int(target_idx_raw)
    else:
        new_idx = cur_idx

    if new_idx < 0:
        return _err(400, "You are already on Question 1.")
    if new_idx >= len(questions):
        return _err(400, f"You have reached the final question (Question {len(questions)} of {len(questions)})!")

    key = str(new_idx)
    thread_payload = None
    if key in solved_map:
        st, existing = handle_get_thread(user, int(solved_map[key]))
        if st == 200 and existing.get("ok"):
            thread_payload = existing

    if thread_payload is None:
        # Lazily solve ONLY this single question now!
        solved = create_solved_thread(user, questions[new_idx], title_prefix=f"[PDF Q{new_idx + 1}/{len(questions)}] ")
        solved_map[key] = solved["thread"]["id"]
        thread_payload = solved

    now = utc_now()
    with db_session() as conn:
        conn.execute(
            "UPDATE pdf_sessions SET current_index = ?, solved_threads_json = ?, updated_at = ? WHERE id = ?",
            (new_idx, json.dumps(solved_map), now, session_id),
        )
        updated_row = conn.execute("SELECT * FROM pdf_sessions WHERE id = ?", (session_id,)).fetchone()

    return 200, {
        "ok": True,
        "session": _serialize_session(updated_row),
        "thread": thread_payload["thread"],
        "messages": thread_payload["messages"],
        "community_solutions": thread_payload["community_solutions"],
    }



def handle_pdf_get_session(user: Dict[str, Any], session_id: int) -> Tuple[int, Dict[str, Any]]:
    """GET /api/pdf/sessions/<id> — Resume a saved PDF worksheet session at its current question."""
    with db_session() as conn:
        row = conn.execute("SELECT * FROM pdf_sessions WHERE id = ?", (session_id,)).fetchone()
        if not row:
            return _err(404, "PDF session not found.")
        if row["user_id"] != user["id"]:
            return _err(403, "Forbidden.")
    return handle_pdf_navigate(user, session_id, {"action": "goto", "index": int(row["current_index"])})
