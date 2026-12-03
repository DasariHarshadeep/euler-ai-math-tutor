#!/usr/bin/env python3
"""EulerAI Math Tutor & Community Knowledge App — Production HTTP Server."""
import json
import mimetypes
import re
import sys
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict, Tuple
from urllib.parse import parse_qs, urlparse

from app.config import HOST, PORT, STATIC_DIR, UPLOADS_DIR
from app.db import init_db
from app.routes_admin import (
    handle_admin_audit_logs,
    handle_admin_delete_solution,
    handle_admin_list_moderation,
    handle_admin_list_users,
    handle_admin_moderate_item,
    handle_admin_overview,
    handle_admin_reset_password,
    handle_admin_test_ai_provider,
    handle_admin_toggle_verify_solution,
    handle_admin_update_role,
    handle_admin_update_settings,
    handle_admin_update_status,
)
from app.routes_auth import (
    authenticate_request,
    handle_check_username,
    handle_forgot_password_reset,
    handle_forgot_password_start,
    handle_login,
    handle_me,
    handle_public_config,
    handle_register_complete,
    handle_register_start,
    handle_register_verify,
)
from app.routes_community import (
    handle_delete_solution,
    handle_flag_solution,
    handle_list_community,
    handle_toggle_upvote,
    handle_upload_solution,
)
from app.routes_external import (
    authenticate_api_key,
    ensure_default_api_key,
    handle_admin_create_api_key,
    handle_admin_list_api_keys,
    handle_admin_revoke_api_key,
    handle_external_solve,
)
from app.routes_pdf import (
    handle_pdf_get_session,
    handle_pdf_list_sessions,
    handle_pdf_navigate,
    handle_pdf_upload,
)
from app.routes_tutor import (
    handle_check_rough_work,
    handle_delete_thread,
    handle_explain_step,
    handle_followup_message,
    handle_generate_practice,
    handle_get_thread,
    handle_list_threads,
    handle_scan_question,
    handle_solve,
)

# Register common MIME types
mimetypes.add_type("application/javascript", ".js")
mimetypes.add_type("text/css", ".css")
mimetypes.add_type("image/svg+xml", ".svg")
mimetypes.add_type("image/webp", ".webp")


class EulerRequestHandler(BaseHTTPRequestHandler):
    server_version = "EulerAI/2.0"

    def log_message(self, format: str, *args: Any) -> None:
        sys.stderr.write(f"[EulerAI] {self.address_string()} - {format % args}\n")

    def _send_cors_headers(self) -> None:
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization, X-API-Key")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, PUT, PATCH, DELETE, OPTIONS")

    def _send_json(self, status: int, payload: Dict[str, Any]) -> None:
        raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self._send_cors_headers()
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(raw)

    def _send_file(self, filepath: Path, cache_control: str = "no-cache", sandbox: bool = False) -> None:
        if not filepath.exists() or not filepath.is_file():
            self._send_json(404, {"ok": False, "error": "File not found."})
            return
        mime, _ = mimetypes.guess_type(str(filepath))
        data = filepath.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", mime or "application/octet-stream")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", cache_control)
        self.send_header("X-Content-Type-Options", "nosniff")
        if sandbox:
            # Defense in depth: uploaded files can never run scripts in the app's origin.
            self.send_header("Content-Security-Policy", "default-src 'none'; img-src 'self' data:; style-src 'unsafe-inline'; sandbox")
        self.end_headers()
        self.wfile.write(data)

    def _read_json_body(self) -> Dict[str, Any]:
        length = int(self.headers.get("Content-Length", "0") or "0")
        if length <= 0:
            return {}
        if length > 20 * 1024 * 1024:
            raise ValueError("Request payload too large.")
        raw = self.rfile.read(length)
        return json.loads(raw.decode("utf-8"))

    def _dispatch(self, method: str) -> None:
        parsed = urlparse(self.path)
        path = parsed.path
        qs = {k: v[0] for k, v in parse_qs(parsed.query).items()}

        # Static & Upload files
        if method == "GET" and not path.startswith("/api/"):
            if path.startswith("/uploads/"):
                rel = path[len("/uploads/"):].lstrip("/")
                target = (UPLOADS_DIR / rel).resolve()
                if target.is_relative_to(UPLOADS_DIR.resolve()):
                    self._send_file(target, cache_control="public, max-age=3600", sandbox=True)
                    return
                self._send_json(403, {"ok": False, "error": "Forbidden path."})
                return

            if path == "/" or path == "/index.html":
                self._send_file(STATIC_DIR / "index.html")
                return
            rel = path.lstrip("/")
            candidate = (STATIC_DIR / rel).resolve()
            if candidate.is_relative_to(STATIC_DIR.resolve()) and candidate.is_file():
                self._send_file(candidate)
                return
            # SPA fallback
            self._send_file(STATIC_DIR / "index.html")
            return

        # Parse JSON body for write methods
        body: Dict[str, Any] = {}
        if method in ("POST", "PUT", "PATCH"):
            try:
                body = self._read_json_body()
            except Exception as exc:
                self._send_json(400, {"ok": False, "error": f"Invalid JSON body: {exc}"})
                return

        try:
            status, payload = self._route_api(method, path, qs, body)
        except Exception as exc:
            traceback.print_exc()
            status, payload = 500, {"ok": False, "error": f"Internal server error: {exc}"}

        self._send_json(status, payload)

    def _route_api(self, method: str, path: str, qs: Dict[str, str], body: Dict[str, Any]) -> Tuple[int, Dict[str, Any]]:
        # ---- Public Config & Auth Endpoints ----
        if method == "GET" and path == "/api/health":
            return 200, {"ok": True, "status": "healthy"}
        if method == "GET" and path == "/api/config":
            return handle_public_config()
        if method == "GET" and path == "/api/auth/check-username":
            return handle_check_username(qs)
        if method == "POST" and path == "/api/auth/register/start":
            return handle_register_start(body)
        if method == "POST" and path == "/api/auth/register/verify":
            return handle_register_verify(body)
        if method == "POST" and path == "/api/auth/register/complete":
            return handle_register_complete(body)
        if method == "POST" and path == "/api/auth/login":
            return handle_login(body)
        if method == "POST" and path == "/api/auth/forgot-password/start":
            return handle_forgot_password_start(body)
        if method == "POST" and path == "/api/auth/forgot-password/reset":
            return handle_forgot_password_reset(body)

        # ---- External Developer API (X-API-Key Header) ----
        if method == "POST" and path == "/api/v1/external/solve":
            api_key_row, key_err = authenticate_api_key(self.headers.get("X-API-Key"))
            if key_err is not None or api_key_row is None:
                return key_err or (401, {"ok": False, "error": "Invalid API key."})
            return handle_external_solve(api_key_row, body)

        # ---- Authenticated Endpoints ----
        user, auth_err = authenticate_request(self.headers.get("Authorization"))
        if auth_err is not None or user is None:
            return auth_err or (401, {"ok": False, "error": "Unauthorized"})

        if method == "GET" and path == "/api/auth/me":
            return handle_me(user)

        # ---- Tutor & Math Solver ----
        if method == "POST" and path == "/api/tutor/solve":
            return handle_solve(user, body)
        if method == "POST" and path == "/api/tutor/scan":
            return handle_scan_question(user, body)
        if method == "GET" and path == "/api/tutor/threads":
            return handle_list_threads(user, qs)

        m = re.match(r"^/api/tutor/threads/(\d+)$", path)
        if m:
            tid = int(m.group(1))
            if method == "GET":
                return handle_get_thread(user, tid)
            if method == "DELETE":
                return handle_delete_thread(user, tid)

        m = re.match(r"^/api/tutor/threads/(\d+)/messages$", path)
        if m and method == "POST":
            return handle_followup_message(user, int(m.group(1)), body)

        m = re.match(r"^/api/tutor/threads/(\d+)/practice$", path)
        if m and method == "POST":
            return handle_generate_practice(user, int(m.group(1)))

        m = re.match(r"^/api/tutor/threads/(\d+)/explain-step$", path)
        if m and method == "POST":
            return handle_explain_step(user, int(m.group(1)), body)

        m = re.match(r"^/api/tutor/threads/(\d+)/check-work$", path)
        if m and method == "POST":
            return handle_check_rough_work(user, int(m.group(1)), body)

        # ---- PDF Worksheet One-by-One Guided Solver ----
        if method == "POST" and path == "/api/pdf/upload":
            return handle_pdf_upload(user, body)
        if method == "GET" and path == "/api/pdf/sessions":
            return handle_pdf_list_sessions(user)
        m = re.match(r"^/api/pdf/sessions/(\d+)$", path)
        if m and method == "GET":
            return handle_pdf_get_session(user, int(m.group(1)))
        m = re.match(r"^/api/pdf/sessions/(\d+)/navigate$", path)
        if m and method == "POST":
            return handle_pdf_navigate(user, int(m.group(1)), body)

        # ---- Community Solutions ("+" Add Picture) ----
        if path == "/api/community/solutions":
            if method == "GET":
                return handle_list_community(user, qs)
            if method == "POST":
                return handle_upload_solution(user, body)

        m = re.match(r"^/api/community/solutions/(\d+)/upvote$", path)
        if m and method == "POST":
            return handle_toggle_upvote(user, int(m.group(1)))

        m = re.match(r"^/api/community/solutions/(\d+)/flag$", path)
        if m and method == "POST":
            return handle_flag_solution(user, int(m.group(1)), body)

        m = re.match(r"^/api/community/solutions/(\d+)$", path)
        if m and method == "DELETE":
            return handle_delete_solution(user, int(m.group(1)))

        # ---- Admin & Sub-Admin Dashboard (Strict 1 + 3 RBAC) ----
        if method == "GET" and path == "/api/admin/overview":
            return handle_admin_overview(user)
        if method == "GET" and path == "/api/admin/users":
            return handle_admin_list_users(user, qs)
        if method == "GET" and path == "/api/admin/moderation":
            return handle_admin_list_moderation(user, qs)
        if method == "GET" and path == "/api/admin/audit-logs":
            return handle_admin_audit_logs(user)
        if method == "PATCH" and path == "/api/admin/settings":
            return handle_admin_update_settings(user, body)
        if method == "POST" and path == "/api/admin/ai/test":
            return handle_admin_test_ai_provider(user, body)

        m = re.match(r"^/api/admin/users/(\d+)/role$", path)
        if m and method == "PATCH":
            return handle_admin_update_role(user, int(m.group(1)), body)

        m = re.match(r"^/api/admin/users/(\d+)/status$", path)
        if m and method == "PATCH":
            return handle_admin_update_status(user, int(m.group(1)), body)

        m = re.match(r"^/api/admin/users/(\d+)/reset-password$", path)
        if m and method == "POST":
            return handle_admin_reset_password(user, int(m.group(1)), body)

        m = re.match(r"^/api/admin/moderation/(\d+)/verify$", path)
        if m and method == "PATCH":
            return handle_admin_toggle_verify_solution(user, int(m.group(1)), body)

        m = re.match(r"^/api/admin/moderation/(\d+)$", path)
        if m:
            sid = int(m.group(1))
            if method == "PATCH":
                return handle_admin_moderate_item(user, sid, body)
            if method == "DELETE":
                return handle_admin_delete_solution(user, sid)

        # ---- External API Key Management (Primary Admin Only) ----
        if path == "/api/admin/api-keys":
            if method == "GET":
                return handle_admin_list_api_keys(user)
            if method == "POST":
                return handle_admin_create_api_key(user, body)

        m = re.match(r"^/api/admin/api-keys/(\d+)$", path)
        if m and method == "DELETE":
            return handle_admin_revoke_api_key(user, int(m.group(1)))

        return 404, {"ok": False, "error": f"Endpoint not found: {method} {path}"}

    def do_OPTIONS(self) -> None:
        self.send_response(204)
        self._send_cors_headers()
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_GET(self) -> None:
        self._dispatch("GET")

    def do_POST(self) -> None:
        self._dispatch("POST")

    def do_PUT(self) -> None:
        self._dispatch("PUT")

    def do_PATCH(self) -> None:
        self._dispatch("PATCH")

    def do_DELETE(self) -> None:
        self._dispatch("DELETE")


def create_server(host: str = HOST, port: int = PORT) -> ThreadingHTTPServer:
    init_db()
    ensure_default_api_key()
    return ThreadingHTTPServer((host, port), EulerRequestHandler)


if __name__ == "__main__":
    srv = create_server()
    print(f"EulerAI Math Tutor running at http://{HOST}:{PORT}", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down EulerAI Math Tutor...")
        srv.server_close()
