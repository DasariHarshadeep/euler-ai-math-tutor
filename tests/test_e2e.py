"""End-to-end integration test suite for EulerAI Math Tutor & Community Knowledge App."""
import os
import sqlite3
import tempfile
import unittest
from pathlib import Path
from urllib.parse import parse_qs, urlparse

# Use an isolated temporary SQLite database for tests
_TMP_DIR = tempfile.TemporaryDirectory()
os.environ["EULER_DB_PATH"] = str(Path(_TMP_DIR.name) / "test_euler.db")
os.environ["EULER_SEED_DEMO"] = "1"  # tests rely on the documented demo accounts; production never seeds them
os.environ.setdefault("EULER_DISABLE_LIVE_ARCHIVE", "1")  # keep offline test suite deterministic unless explicitly mocked

from app.config import STATIC_DIR, UPLOADS_DIR
from app.db import get_connection, init_db
from server import EulerRequestHandler


TINY_PNG_B64 = (
    "data:image/png;base64,"
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="
)


class _InProcessHandler(EulerRequestHandler):
    """Lightweight in-process adapter to invoke EulerRequestHandler._route_api directly."""
    def __init__(self, headers):
        self.headers = headers


class EulerAIE2ETests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        init_db()

    @classmethod
    def tearDownClass(cls) -> None:
        _TMP_DIR.cleanup()

    def req(self, method: str, path: str, body=None, token: str = "", extra_headers=None):
        parsed = urlparse(path)
        qs = {k: v[0] for k, v in parse_qs(parsed.query).items()}
        headers = dict(extra_headers or {})
        if token:
            headers["Authorization"] = f"Bearer {token}"
        handler = _InProcessHandler(headers)
        return handler._route_api(method, parsed.path, qs, body or {})

    def register_user(self, channel_type: str, contact: str, username: str, password: str = "Strong@123!"):
        st, d1 = self.req("POST", "/api/auth/register/start", {"channel_type": channel_type, "contact": contact})
        self.assertEqual(st, 200, d1)
        self.assertNotIn("demo_delivery", d1, "Must NEVER leak fake Demo OTP popup in JSON response")
        vtok = d1["verification_token"]

        st, d3 = self.req("POST", "/api/auth/register/complete", {
            "verification_token": vtok,
            "username": username,
            "password": password,
            "display_name": username.title(),
        })
        self.assertEqual(st, 201, d3)
        return d3["token"], d3["user"]

    def test_01_auth_onboarding_login_and_forgot_password(self):
        # Path A (Email - Yahoo Mail)
        tok_email, user_email = self.register_user("email", "jane.doe@yahoo.com", "jane_yahoo", "Secure@2026!")
        self.assertEqual(user_email["contact_provider"], "Yahoo Mail")
        self.assertEqual(user_email["role"], "user")

        # Path A (Phone Number)
        tok_phone, user_phone = self.register_user("phone", "+15559876543", "phone_learner", "Phone@2026!")
        self.assertEqual(user_phone["primary_channel"], "phone")

        # Path B: Returning User ("Login with Previous Account" - Username + Password only)
        st, login_res = self.req("POST", "/api/auth/login", {"username": "jane_yahoo", "password": "Secure@2026!"})
        self.assertEqual(st, 200, login_res)
        self.assertEqual(login_res["user"]["username"], "jane_yahoo")

        # Forgot Password Flow -> must look up original Yahoo Mail channel without fake OTP popup
        st, fp1 = self.req("POST", "/api/auth/forgot-password/start", {"username": "jane_yahoo"})
        self.assertEqual(st, 200, fp1)
        self.assertEqual(fp1["provider_label"], "Yahoo Mail")
        self.assertIn("yahoo.com", fp1["masked_contact"])
        self.assertNotIn("demo_delivery", fp1)

        # Wrong recovery email rejected, exact linked recovery email succeeds
        st_bad, _ = self.req("POST", "/api/auth/forgot-password/reset", {
            "username": "jane_yahoo",
            "recovery_contact": "wrong@yahoo.com",
            "new_password": "NewStrong@99!",
        })
        self.assertEqual(st_bad, 400)

        st, fp2 = self.req("POST", "/api/auth/forgot-password/reset", {
            "username": "jane_yahoo",
            "recovery_contact": "jane.doe@yahoo.com",
            "new_password": "NewStrong@99!",
        })
        self.assertEqual(st, 200, fp2)

        # Old password rejected, new password succeeds
        st_old, _ = self.req("POST", "/api/auth/login", {"username": "jane_yahoo", "password": "Secure@2026!"})
        self.assertEqual(st_old, 401)
        st_new, _ = self.req("POST", "/api/auth/login", {"username": "jane_yahoo", "password": "NewStrong@99!"})
        self.assertEqual(st_new, 200)

        # Forgot Password on Phone-registered account -> must route to SMS Phone
        st, fp_p = self.req("POST", "/api/auth/forgot-password/start", {"username": "phone_learner"})
        self.assertEqual(st, 200, fp_p)
        self.assertEqual(fp_p["channel_type"], "phone")
        self.assertEqual(fp_p["provider_label"], "SMS Phone")

    def test_02_math_solver_graphs_and_followup_chat(self):
        st, login = self.req("POST", "/api/auth/login", {"username": "alex_math", "password": "Student@123!"})
        self.assertEqual(st, 200)
        tok = login["token"]

        # 2D Quadratic + Seeded Community Solution auto-match
        st, res2d = self.req("POST", "/api/tutor/solve", {"problem": "Solve x^2 - 5x + 6 = 0"}, tok)
        self.assertEqual(st, 201, res2d)
        asst = res2d["messages"][1]
        self.assertEqual(asst["graph"]["dimension"], "2d")
        self.assertGreaterEqual(len(asst["steps"]), 3)
        self.assertGreaterEqual(len(res2d["community_solutions"]), 1, "Should auto-display seeded community solution")

        # Continuous Follow-up Chat with step context
        tid = res2d["thread"]["id"]
        st, fu1 = self.req("POST", f"/api/tutor/threads/{tid}/messages", {"message": "Why did we divide by 2 in step 3?"}, tok)
        self.assertEqual(st, 201, fu1)
        self.assertIn("Step 3", fu1["assistant_message"]["content"])

        st, fu2 = self.req("POST", f"/api/tutor/threads/{tid}/messages", {"message": "Can you explain this using a simpler method?"}, tok)
        self.assertEqual(st, 201, fu2)
        self.assertIn("Completing the square", fu2["assistant_message"]["content"])

        # 3D Surface Graph
        st, res3d = self.req("POST", "/api/tutor/solve", {"problem": "z = sin(x)*cos(y)"}, tok)
        self.assertEqual(st, 201, res3d)
        self.assertEqual(res3d["messages"][1]["graph"]["dimension"], "3d")
        self.assertEqual(res3d["messages"][1]["graph"]["kind"], "surface")

        # 3D Vectors Cross Product
        st, res_vec = self.req("POST", "/api/tutor/solve", {"problem": "<1, 2, 3> cross <4, 5, 6>"}, tok)
        self.assertEqual(st, 201, res_vec)
        self.assertEqual(res_vec["messages"][1]["graph"]["dimension"], "3d")
        self.assertEqual(res_vec["messages"][1]["graph"]["kind"], "vectors3d")

        # Complex / Imaginary Plane (Argand Diagram)
        st, res_c = self.req("POST", "/api/tutor/solve", {"problem": "x^2 + 2x + 5 = 0"}, tok)
        self.assertEqual(st, 201, res_c)
        self.assertEqual(res_c["messages"][1]["graph"]["dimension"], "complex")

        st, res_c2 = self.req("POST", "/api/tutor/solve", {"problem": "(3 + 4i) / (1 - 2i)"}, tok)
        self.assertEqual(st, 201, res_c2)
        self.assertEqual(res_c2["messages"][1]["graph"]["dimension"], "complex")

        # Polar Curve
        st, res_pol = self.req("POST", "/api/tutor/solve", {"problem": "r = 2*cos(3*theta)"}, tok)
        self.assertEqual(st, 201, res_pol)
        self.assertEqual(res_pol["messages"][1]["graph"]["kind"], "polar")

        # Calculus Definite Integral
        st, res_int = self.req("POST", "/api/tutor/solve", {"problem": "integrate x^2 from 0 to 3"}, tok)
        self.assertEqual(st, 201, res_int)
        self.assertEqual(res_int["messages"][1]["latex"], "9")

        # Word Problem
        st, res_wp = self.req("POST", "/api/tutor/solve", {"problem": "If $5000 is invested at 6% compounded monthly for 10 years, what is the final amount?"}, tok)
        self.assertEqual(st, 201, res_wp)
        self.assertIn("Financial Math", res_wp["thread"]["topic"])

    def test_03_community_picture_upload_and_cross_user_discovery(self):
        _, u1 = self.register_user("email", "contrib1@gmail.com", "contrib_one")
        tok1, _ = self.req("POST", "/api/auth/login", {"username": "contrib_one", "password": "Strong@123!"})
        tok1 = tok1["token"] if isinstance(tok1, dict) else ""
        # Re-login properly
        _, l1 = self.req("POST", "/api/auth/login", {"username": "contrib_one", "password": "Strong@123!"})
        tok1 = l1["token"]

        # Upload a solution picture for a unique equation
        st, up = self.req("POST", "/api/community/solutions", {
            "problem_text": "2x^2 - 8x + 6 = 0",
            "topic": "Algebra",
            "tags": "quadratic,factoring",
            "caption": "Divide by 2 first to simplify to x^2 - 4x + 3 = 0!",
            "image_data": TINY_PNG_B64,
        }, tok1)
        self.assertEqual(st, 201, up)
        sol_id = up["solution"]["id"]

        # Another user searches for that exact question and automatically receives the uploaded picture!
        _, l2 = self.req("POST", "/api/auth/login", {"username": "alex_math", "password": "Student@123!"})
        tok2 = l2["token"]
        st, solve_res = self.req("POST", "/api/tutor/solve", {"problem": "Solve 2x^2 - 8x + 6 = 0"}, tok2)
        self.assertEqual(st, 201, solve_res)
        matched_ids = [c["id"] for c in solve_res["community_solutions"]]
        self.assertIn(sol_id, matched_ids)

        # Upvote & Flag
        st, uv = self.req("POST", f"/api/community/solutions/{sol_id}/upvote", {}, tok2)
        self.assertEqual(st, 200)
        self.assertEqual(uv["upvotes"], 1)

        st, fl = self.req("POST", f"/api/community/solutions/{sol_id}/flag", {"reason": "Blurry photo test"}, tok2)
        self.assertEqual(st, 200)

    def test_04_strict_rbac_1_admin_3_subadmins_and_moderation(self):
        # Login as Primary Admin, Sub-Admin, and Student
        _, admin_l = self.req("POST", "/api/auth/login", {"username": "admin", "password": "Admin@1234!"})
        admin_tok = admin_l["token"]

        _, sub_l = self.req("POST", "/api/auth/login", {"username": "maya_mod", "password": "SubAdmin@123!"})
        sub_tok = sub_l["token"]

        _, stu_l = self.req("POST", "/api/auth/login", {"username": "alex_math", "password": "Student@123!"})
        stu_tok = stu_l["token"]

        # Standard user blocked from Admin routes
        st, _ = self.req("GET", "/api/admin/overview", token=stu_tok)
        self.assertEqual(st, 403)

        # Create 3 extra standard users to test the 3 Sub-Admin ceiling (maya_mod already occupies slot 1/3)
        _, u_s2 = self.register_user("email", "sub2@outlook.com", "sub_cand_2")
        _, u_s3 = self.register_user("email", "sub3@outlook.com", "sub_cand_3")
        _, u_s4 = self.register_user("email", "sub4@outlook.com", "sub_cand_4")

        # Sub-Admin CANNOT promote anyone (Primary Admin only)
        st, _ = self.req("PATCH", f"/api/admin/users/{u_s2['id']}/role", {"role": "sub_admin"}, sub_tok)
        self.assertEqual(st, 403)

        # Nobody can create a 2nd Primary Admin (HTTP 409)
        st, err_pa = self.req("PATCH", f"/api/admin/users/{u_s2['id']}/role", {"role": "admin"}, admin_tok)
        self.assertEqual(st, 409, err_pa)

        # Primary Admin assigns slot 2/3 and slot 3/3 -> succeeds
        st, r2 = self.req("PATCH", f"/api/admin/users/{u_s2['id']}/role", {"role": "sub_admin"}, admin_tok)
        self.assertEqual(st, 200, r2)
        self.assertEqual(r2["sub_admin_slots"]["used"], 2)

        st, r3 = self.req("PATCH", f"/api/admin/users/{u_s3['id']}/role", {"role": "sub_admin"}, admin_tok)
        self.assertEqual(st, 200, r3)
        self.assertEqual(r3["sub_admin_slots"]["used"], 3)

        # Attempting to assign a 4th Sub-Admin -> MUST FAIL with HTTP 409!
        st, r4 = self.req("PATCH", f"/api/admin/users/{u_s4['id']}/role", {"role": "sub_admin"}, admin_tok)
        self.assertEqual(st, 409, r4)
        self.assertIn("limit reached", r4["error"].lower())

        # Verify SQLite DB trigger ALSO enforces max 3 Sub-Admins & max 1 Primary Admin directly!
        conn = get_connection()
        try:
            with self.assertRaises(sqlite3.IntegrityError):
                conn.execute("UPDATE users SET role = 'sub_admin' WHERE id = ?", (u_s4["id"],))
            with self.assertRaises(sqlite3.IntegrityError):
                conn.execute("UPDATE users SET role = 'admin' WHERE id = ?", (u_s4["id"],))
        finally:
            conn.close()

        # Sub-Admin cannot suspend Primary Admin or another Sub-Admin
        st, _ = self.req("PATCH", f"/api/admin/users/{admin_l['user']['id']}/status", {"status": "suspended"}, sub_tok)
        self.assertEqual(st, 403)
        st, _ = self.req("PATCH", f"/api/admin/users/{u_s2['id']}/status", {"status": "banned"}, sub_tok)
        self.assertEqual(st, 403)

        # Sub-Admin CAN suspend a standard user, and suspended user is immediately blocked from logging in
        st, _ = self.req("PATCH", f"/api/admin/users/{u_s4['id']}/status", {"status": "suspended"}, sub_tok)
        self.assertEqual(st, 200)
        st_blk, _ = self.req("POST", "/api/auth/login", {"username": "sub_cand_4", "password": "Strong@123!"})
        self.assertEqual(st_blk, 403)

        # Sub-Admin CAN moderate community images & update settings
        st, mod_list = self.req("GET", "/api/admin/moderation?status=flagged", token=sub_tok)
        self.assertEqual(st, 200)
        if mod_list["items"]:
            mid = mod_list["items"][0]["id"]
            st, _ = self.req("PATCH", f"/api/admin/moderation/{mid}", {"status": "approved", "note": "Verified accurate"}, sub_tok)
            self.assertEqual(st, 200)

        st, set_res = self.req("PATCH", "/api/admin/settings", {"announcement_banner": "Midterm Week Tutoring Live!"}, sub_tok)
        self.assertEqual(st, 200, set_res)
        self.assertEqual(set_res["settings"]["announcement_banner"], "Midterm Week Tutoring Live!")

    def test_05_external_api_key_solve(self):
        # Missing or invalid X-API-Key -> 401
        st, _ = self.req("POST", "/api/v1/external/solve", {"problem": "x^2 - 5x + 6 = 0"})
        self.assertEqual(st, 401)
        st, _ = self.req("POST", "/api/v1/external/solve", {"problem": "x^2 - 5x + 6 = 0"}, extra_headers={"X-API-Key": "invalid_key"})
        self.assertEqual(st, 401)

        # Primary Admin creates a new API key
        _, admin_l = self.req("POST", "/api/auth/login", {"username": "admin", "password": "Admin@1234!"})
        admin_tok = admin_l["token"]
        st, created = self.req("POST", "/api/admin/api-keys", {"name": "Mobile Partner App"}, admin_tok)
        self.assertEqual(st, 201, created)
        raw_key = created["api_key"]
        self.assertTrue(raw_key.startswith("euler_live_"))

        # Valid X-API-Key solves 2D & 3D math problems
        st, res = self.req(
            "POST",
            "/api/v1/external/solve",
            {"problem": "z = sin(x)*cos(y)"},
            extra_headers={"X-API-Key": raw_key},
        )
        self.assertEqual(st, 200, res)
        self.assertTrue(res["ok"])
        self.assertEqual(res["graph"]["dimension"], "3d")
        self.assertGreaterEqual(len(res["steps"]), 3)

        # Revoking key immediately blocks further requests
        st, _ = self.req("DELETE", f"/api/admin/api-keys/{created['id']}", token=admin_tok)
        self.assertEqual(st, 200)
        st, _ = self.req("POST", "/api/v1/external/solve", {"problem": "2+2"}, extra_headers={"X-API-Key": raw_key})
        self.assertEqual(st, 401)

    def test_06_pdf_upload_and_strict_one_by_one_solver(self):
        import base64
        import zlib

        _, stu_l = self.req("POST", "/api/auth/login", {"username": "alex_math", "password": "Student@123!"})
        tok = stu_l["token"]

        # Build a genuine compressed binary PDF with 3 distinct math questions
        content_stream = (
            b"BT /F1 12 Tf "
            b"(Math Midterm Worksheet) Tj T* "
            b"(1. Solve x^2 - 5x + 6 = 0) Tj T* "
            b"(2. Find d/dx (x^3 - 3x)) Tj T* "
            b"(3. Plot z = sin(x)*cos(y)) Tj ET"
        )
        compressed = zlib.compress(content_stream)
        pdf_bytes = (
            b"%PDF-1.4\n"
            b"1 0 obj << /Type /Catalog >> endobj\n"
            b"2 0 obj << /Filter /FlateDecode /Length " + str(len(compressed)).encode() + b" >>\n"
            b"stream\n" + compressed + b"\nendstream\nendobj\n%%EOF"
        )
        pdf_b64 = "data:application/pdf;base64," + base64.b64encode(pdf_bytes).decode("ascii")

        st, up = self.req("POST", "/api/pdf/upload", {"filename": "midterm_exam.pdf", "pdf_data": pdf_b64}, tok)
        self.assertEqual(st, 201, up)
        sess = up["session"]
        self.assertEqual(sess["total_questions"], 3)
        self.assertEqual(sess["current_number"], 1)
        # Strict one-by-one: ONLY Question 1 (index 0) should be solved initially!
        self.assertEqual(sess["solved_indices"], [0])
        self.assertIn("x^2 - 5x + 6 = 0", up["thread"]["original_problem"])

        # Typing "next" in follow-up chat triggers PDF navigation
        st, fu_next = self.req("POST", f"/api/tutor/threads/{up['thread']['id']}/messages", {"message": "next"}, tok)
        self.assertEqual(st, 200, fu_next)
        self.assertEqual(fu_next["pdf_nav_action"], "next")

        # Navigate to Question 2
        st, q2 = self.req("POST", f"/api/pdf/sessions/{sess['id']}/navigate", {"action": "next"}, tok)
        self.assertEqual(st, 200, q2)
        self.assertEqual(q2["session"]["current_number"], 2)
        self.assertEqual(q2["session"]["solved_indices"], [0, 1])
        self.assertIn("d/dx", q2["thread"]["original_problem"])

        # Navigate back to Question 1 -> preserves original thread ID
        st, q1_again = self.req("POST", f"/api/pdf/sessions/{sess['id']}/navigate", {"action": "prev"}, tok)
        self.assertEqual(st, 200, q1_again)
        self.assertEqual(q1_again["thread"]["id"], up["thread"]["id"])

    def test_07_zero_prior_knowledge_pedagogy_sliders_practice_and_scan(self):
        import base64

        _, stu_l = self.req("POST", "/api/auth/login", {"username": "alex_math", "password": "Student@123!"})
        tok = stu_l["token"]

        # Check 3 modes + concept primer + interactive sliders on 2D, 3D, Complex
        for expr, expected_dim in [
            ("x^2 - 5x + 6 = 0", "2d"),
            ("z = sin(x)*cos(y)", "3d"),
            ("x^2 + 2x + 5 = 0", "complex"),
        ]:
            st, res = self.req("POST", "/api/tutor/solve", {"problem": expr}, tok)
            self.assertEqual(st, 201, res)
            asst = res["messages"][1]
            ped = asst["pedagogy"]
            self.assertTrue(ped["concept_brief"]["concept_name"])
            self.assertTrue(ped["concept_brief"]["plain_english"])
            self.assertTrue(ped["concept_brief"]["symbols_legend"])
            self.assertGreaterEqual(len(ped["exam_steps"]), 3)
            self.assertGreaterEqual(len(ped["hints"]), 3)
            self.assertEqual(asst["graph"]["dimension"], expected_dim)
            self.assertGreaterEqual(len(asst["graph"]["sliders"]["controls"]), 2)

        # Generate 3 Similar Practice Problems
        tid = res["thread"]["id"]
        st, prac = self.req("POST", f"/api/tutor/threads/{tid}/practice", {}, tok)
        self.assertEqual(st, 200, prac)
        self.assertEqual(len(prac["practice_problems"]), 3)
        self.assertTrue(prac["practice_problems"][0]["answer_latex"])

        # Snap-to-Solve Scan endpoint (SVG diagram extraction & PNG canvas fallback)
        svg_sample = b'<svg xmlns="http://www.w3.org/2000/svg"><text>Problem: d/dx (x^3 - 3x)</text></svg>'
        svg_url = "data:image/svg+xml;base64," + base64.b64encode(svg_sample).decode("ascii")
        st, sc1 = self.req("POST", "/api/tutor/scan", {"image_data": svg_url, "source_kind": "photo"}, tok)
        self.assertEqual(st, 200, sc1)
        self.assertIn("d/dx", sc1["extracted_math"])

        st, sc2 = self.req("POST", "/api/tutor/scan", {"image_data": TINY_PNG_B64, "source_kind": "handwriting_canvas"}, tok)
        self.assertEqual(st, 200, sc2)
        self.assertTrue(sc2["ok"])

    def test_08_admin_verified_solution_badge_and_live_gemini_key(self):
        _, admin_l = self.req("POST", "/api/auth/login", {"username": "admin", "password": "Admin@1234!"})
        admin_tok = admin_l["token"]
        _, sub_l = self.req("POST", "/api/auth/login", {"username": "maya_mod", "password": "SubAdmin@123!"})
        sub_tok = sub_l["token"]
        _, stu_l = self.req("POST", "/api/auth/login", {"username": "alex_math", "password": "Student@123!"})
        stu_tok = stu_l["token"]

        # Get first community solution ID
        st, comm = self.req("GET", "/api/community/solutions", token=stu_tok)
        self.assertEqual(st, 200)
        sid = comm["solutions"][0]["id"]

        # Student CANNOT verify solutions
        st, _ = self.req("PATCH", f"/api/admin/moderation/{sid}/verify", {"verified": True}, stu_tok)
        self.assertEqual(st, 403)

        # Sub-Admin CAN verify solutions
        st, vres = self.req("PATCH", f"/api/admin/moderation/{sid}/verify", {"verified": True}, sub_tok)
        self.assertEqual(st, 200, vres)
        self.assertTrue(vres["is_verified_solution"])

        # Sub-Admin CANNOT edit live GEMINI_API_KEY (Primary Admin only!)
        st, _ = self.req("PATCH", "/api/admin/settings", {"gemini_api_key": "AIzaSyFakeTestKey123456"}, sub_tok)
        self.assertEqual(st, 403)

        # Primary Admin CAN update live Gemini, Groq, and OpenRouter free API keys without restart (all masked!)
        st, sres = self.req("PATCH", "/api/admin/settings", {
            "gemini_api_key": "AIzaSyTestLiveKey987654",
            "groq_api_key": "gsk_TestGroqFreeKey1234",
            "openrouter_api_key": "sk-or-v1-TestRouter5678",
        }, admin_tok)
        self.assertEqual(st, 200, sres)
        self.assertTrue(sres["settings"]["gemini_api_key_configured"])
        self.assertTrue(sres["settings"]["groq_api_key_configured"])
        self.assertTrue(sres["settings"]["openrouter_api_key_configured"])
        self.assertNotIn("gemini_api_key", sres["settings"])
        self.assertNotIn("groq_api_key", sres["settings"])
        self.assertNotIn("openrouter_api_key", sres["settings"])
        self.assertIn("7654", sres["settings"]["gemini_api_key_masked"])
        self.assertIn("1234", sres["settings"]["groq_api_key_masked"])
        self.assertIn("5678", sres["settings"]["openrouter_api_key_masked"])

        # Verify top search bar, clean sidebar, Formulas box, Why-this-step, Check Rough Work, and zero demo clutter
        index_html = (STATIC_DIR / "index.html").read_text(encoding="utf-8")
        self.assertIn("btn-scan-question", index_html)
        self.assertIn("pdf-upload-input", index_html)
        self.assertIn("pdf-session-list", index_html)
        self.assertIn("check-work-modal", index_html)
        self.assertNotIn("example-pill", index_html)
        self.assertNotIn("data-demo-user", index_html)
        self.assertNotIn("btn-add-pic-search", index_html)
        self.assertNotIn("btn-share-solution-strip", index_html)
        self.assertNotIn("btn-add-pic-panel", index_html)
        app_js = (STATIC_DIR / "js" / "app.js").read_text(encoding="utf-8")
        self.assertIn("🧰 Formulas &amp; Concepts Used", app_js)
        self.assertIn("❓ Why this step?", app_js)
        self.assertIn("🔍 Check My Rough Work", app_js)
        self.assertIn("➕ Add Your Answer Photo (Share with Community)", app_js)
        auth_js = (STATIC_DIR / "js" / "auth.js").read_text(encoding="utf-8")
        self.assertNotIn("demo_delivery", auth_js)
        self.assertNotIn("Inbox Preview", auth_js)

        # Test "Why this step?" & "Check My Rough Work" endpoints directly
        _, quad_res = self.req("POST", "/api/tutor/solve", {"problem": "x^2 - 5x + 6 = 0"}, stu_tok)
        qtid = quad_res["thread"]["id"]
        st_why, why_res = self.req("POST", f"/api/tutor/threads/{qtid}/explain-step", {"step_index": 1}, stu_tok)
        self.assertEqual(st_why, 200, why_res)
        self.assertTrue(why_res["explanation"])

        st_cw, cw_res = self.req(
            "POST",
            f"/api/tutor/threads/{qtid}/check-work",
            {"work_text": "x^2 - 5x + 6 = 0\n(x - 2)(x + 3) = 0"},
            stu_tok,
        )
        self.assertEqual(st_cw, 200, cw_res)
        self.assertEqual(cw_res["status"], "mistake_found")
        self.assertIn("Line 2", cw_res["feedback"])

        # Clean up keys back to builtin mode
        st, cres = self.req("PATCH", "/api/admin/settings", {
            "clear_gemini_key": True,
            "clear_groq_key": True,
            "clear_openrouter_key": True,
            "ai_provider": "builtin",
        }, admin_tok)
        self.assertEqual(st, 200, cres)
        self.assertFalse(cres["settings"]["gemini_api_key_configured"])
        self.assertFalse(cres["settings"]["groq_api_key_configured"])
        self.assertFalse(cres["settings"]["openrouter_api_key_configured"])

    def test_10_rough_work_checker_is_accurate(self):
        """Regression: correct work must NOT be flagged (old bug: 0.0 residual treated as falsy)."""
        _, stu_l = self.req("POST", "/api/auth/login", {"username": "alex_math", "password": "Student@123!"})
        tok = stu_l["token"]
        _, solved = self.req("POST", "/api/tutor/solve", {"problem": "Solve x^2 - 5x + 6 = 0"}, tok)
        tid = solved["thread"]["id"]

        def check(work):
            st, res = self.req("POST", f"/api/tutor/threads/{tid}/check-work", {"work_text": work}, tok)
            self.assertEqual(st, 200, res)
            return res

        # Fully correct, complete work
        ok = check("x^2 - 5x + 6 = 0\n(x - 2)(x - 3) = 0\nx - 2 = 0 or x - 3 = 0\nx = 2 or x = 3")
        self.assertEqual(ok["status"], "consistent", ok["feedback"])
        self.assertNotIn("First mistake", ok["feedback"])

        # Wrong factorisation -> mistake on exactly line 2
        bad = check("x^2 - 5x + 6 = 0\n(x - 2)(x + 3) = 0\nx = 2 or x = -3")
        self.assertEqual(bad["status"], "mistake_found")
        self.assertIn("Mistake found on Line 2", bad["feedback"])
        self.assertIn("-3", bad["feedback"])

        # Valid steps but only one root reported -> incomplete (not a false 'mistake')
        part = check("(x - 2)(x - 3) = 0\nx = 2")
        self.assertEqual(part["status"], "incomplete")
        self.assertIn("3", part["feedback"])

        # Sign error in a later line is caught, earlier correct lines are not blamed
        late = check("x^2 - 5x + 6 = 0\nx^2 - 5x = -6\nx^2 - 5x = 6")
        self.assertEqual(late["status"], "mistake_found")
        self.assertIn("Line 3", late["feedback"])

        # Non-equation problems are honestly reported as unverifiable offline
        _, cal = self.req("POST", "/api/tutor/solve", {"problem": "d/dx (x^3 - 3x)"}, tok)
        st, un = self.req("POST", f"/api/tutor/threads/{cal['thread']['id']}/check-work", {"work_text": "3x^2 - 3"}, tok)
        self.assertEqual(st, 200)
        self.assertEqual(un["status"], "unverified")

    def test_11_short_percentage_word_problem(self):
        from app.math_engine import solve_math_problem
        res = solve_math_problem("What is 15% of 240")
        self.assertIn("Percentages", res["topic"])
        self.assertEqual(res["final_answer_latex"], "36")

    def test_12_security_hardening(self):
        import base64
        from unittest.mock import patch
        from io import BytesIO
        from app.db import init_db as _init_db
        from app.security import verify_password

        _, stu_l = self.req("POST", "/api/auth/login", {"username": "alex_math", "password": "Student@123!"})
        tok = stu_l["token"]

        # SVG (stored-XSS vector) is rejected for community uploads
        evil_svg = b'<svg xmlns="http://www.w3.org/2000/svg" onload="alert(1)"><script>alert(1)</script></svg>' + b" " * 40
        st, r = self.req("POST", "/api/community/solutions", {
            "problem_text": "x+1=2", "image_data": "data:image/svg+xml;base64," + base64.b64encode(evil_svg).decode(),
        }, tok)
        self.assertEqual(st, 400, r)

        # Bytes that are not really a PNG are rejected even with a PNG mime type
        fake = b"<html><script>alert(1)</script></html>" + b" " * 40
        st, r = self.req("POST", "/api/community/solutions", {
            "problem_text": "x+1=2", "image_data": "data:image/png;base64," + base64.b64encode(fake).decode(),
        }, tok)
        self.assertEqual(st, 400, r)
        self.assertIn("does not match", r["error"])

        # Invalid admin settings are rejected instead of silently breaking routing
        _, admin_l = self.req("POST", "/api/auth/login", {"username": "admin", "password": "Admin@1234!"})
        st, _ = self.req("PATCH", "/api/admin/settings", {"ai_provider": "totally-bogus"}, admin_l["token"])
        self.assertEqual(st, 400)
        st, _ = self.req("PATCH", "/api/admin/settings", {"allow_new_registrations": "maybe"}, admin_l["token"])
        self.assertEqual(st, 400)

        # Uploaded files are served inside a script-proof sandbox
        class _StubHandler(EulerRequestHandler):
            def __init__(self):
                self.sent = {}
                self.wfile = BytesIO()
            def send_response(self, code, message=None):
                self.sent["code"] = code
            def send_header(self, k, v):
                self.sent[k] = v
            def end_headers(self):
                pass
        h = _StubHandler()
        seed = UPLOADS_DIR / "seed_quadratic_factoring.svg"
        h._send_file(seed, sandbox=True)
        self.assertIn("sandbox", h.sent.get("Content-Security-Policy", ""))
        self.assertEqual(h.sent.get("X-Content-Type-Options"), "nosniff")

        # Production bootstrap: NO hardcoded password and NO demo accounts
        import sqlite3 as _sq
        prod_db = Path(_TMP_DIR.name) / "prod_like.db"
        with patch.dict(os.environ, {"EULER_SEED_DEMO": "", "EULER_ADMIN_PASSWORD": ""}):
            _init_db(prod_db)
        conn = _sq.connect(str(prod_db))
        conn.row_factory = _sq.Row
        users = conn.execute("SELECT username, role, password_hash FROM users").fetchall()
        conn.close()
        self.assertEqual([u["username"] for u in users], ["admin"])
        self.assertFalse(verify_password("Admin@1234!", users[0]["password_hash"]))

        # ...and an explicit EULER_ADMIN_PASSWORD is honoured (weak ones are refused)
        env_db = Path(_TMP_DIR.name) / "env_pw.db"
        with patch.dict(os.environ, {"EULER_SEED_DEMO": "", "EULER_ADMIN_PASSWORD": "Render#Secret2026"}):
            _init_db(env_db)
        conn = _sq.connect(str(env_db))
        conn.row_factory = _sq.Row
        h_ = conn.execute("SELECT password_hash FROM users WHERE role='admin'").fetchone()["password_hash"]
        conn.close()
        self.assertTrue(verify_password("Render#Secret2026", h_))
        weak_db = Path(_TMP_DIR.name) / "weak_pw.db"
        with patch.dict(os.environ, {"EULER_SEED_DEMO": "", "EULER_ADMIN_PASSWORD": "weak"}):
            with self.assertRaises(RuntimeError):
                _init_db(weak_db)

    def test_13_step_to_graph_highlighting_wired(self):
        graphing = (STATIC_DIR / "js" / "graphing.js").read_text(encoding="utf-8")
        app_js = (STATIC_DIR / "js" / "app.js").read_text(encoding="utf-8")
        self.assertIn("export function highlightGraphForStep", graphing)
        self.assertIn("highlightGraphForStep(host,", app_js)
        self.assertIn("step-active", app_js)
        index_html = (STATIC_DIR / "index.html").read_text(encoding="utf-8")
        self.assertNotIn("image/svg+xml", index_html.split('id="upload-file-input"')[1].split("/>")[0])

    def test_09_multi_provider_auto_routing_failover_and_test_endpoint(self):
        from unittest.mock import patch
        from app.tutor_ai import build_failover_chain, solve_with_full_pedagogy

        # 1. Verify smart failover ordering for explicit primary vs auto-rotate
        s_all = {
            "ai_provider": "groq",
            "gemini_api_key": "AIzaSyTest1111111111",
            "groq_api_key": "gsk_Test2222222222",
            "openrouter_api_key": "sk-or-Test3333333333",
            "gemini_model": "gemini-2.5-flash",
            "groq_model": "deepseek-r1-distill-llama-70b",
            "openrouter_model": "qwen/qwen-2.5-math-72b-instruct:free",
        }
        chain_groq = build_failover_chain(s_all, advance_rotation=False)
        self.assertEqual([p for p, _, _ in chain_groq], ["groq", "gemini", "openrouter"])
        self.assertEqual(chain_groq[0][2], "deepseek-r1-distill-llama-70b")
        self.assertEqual(chain_groq[2][2], "qwen/qwen-2.5-math-72b-instruct:free")

        # Auto-rotate shifts starting provider cleanly across requests
        s_auto = {**s_all, "ai_provider": "auto"}
        c1 = [p for p, _, _ in build_failover_chain(s_auto, advance_rotation=True)]
        c2 = [p for p, _, _ in build_failover_chain(s_auto, advance_rotation=True)]
        self.assertEqual(len(c1), 3)
        self.assertNotEqual(c1[0], c2[0])

        # 2. Simulate Groq 429 rate-limit -> automatic failover to Gemini + auto graph from AI graph_expression!
        fake_ai_json = (
            '{"topic":"Calculus","difficulty":"Intermediate","summary":"Parabola vertex analysis.",'
            '"final_answer_latex":"x = 2","graph_expression":"y = x^2 - 4x + 4",'
            '"concept_brief":{"concept_name":"Vertex Form","plain_english":"Test","why_it_applies":"Test","governing_formula":"y=(x-2)^2","symbols_legend":[{"symbol":"x","meaning":"input"}]},'
            '"steps":[{"title":"Factor","tool_used":"Perfect Square","explanation":"Rewrite as (x-2)^2","why_detail":"Reveals vertex at x=2","latex":"(x-2)^2 = 0"}],'
            '"exam_steps":[{"label":"Step 1","text":"Factor","latex":"(x-2)^2=0"}],'
            '"hints":[{"level":"Hint 1","text":"Notice perfect square"}]}'
        )

        def _mock_invoke(provider, api_key, model, prompt, temperature=0.25, timeout=20):
            if provider == "groq":
                return None, "HTTP 429: Rate limit exceeded"
            if provider == "gemini":
                return fake_ai_json, None
            return None, "unexpected"

        with patch("app.tutor_ai._invoke_provider", side_effect=_mock_invoke):
            solved = solve_with_full_pedagogy("Explain the vertex of a ball trajectory", s_all)
            self.assertEqual(solved["pedagogy"]["provider"], "gemini")
            self.assertIn("Auto-Failover", solved["pedagogy"]["ai_engine"])
            self.assertIsNotNone(solved["graph"], "AI graph_expression should auto-render interactive graph")
            self.assertEqual(solved["graph"]["dimension"], "2d")

        # 3. Verify POST /api/admin/ai/test RBAC (Primary Admin ONLY!)
        _, admin_l = self.req("POST", "/api/auth/login", {"username": "admin", "password": "Admin@1234!"})
        _, sub_l = self.req("POST", "/api/auth/login", {"username": "maya_mod", "password": "SubAdmin@123!"})
        st_sub, _ = self.req("POST", "/api/admin/ai/test", {"provider": "gemini"}, sub_l["token"])
        self.assertEqual(st_sub, 403)

        st_adm, res_adm = self.req("POST", "/api/admin/ai/test", {"provider": "groq"}, admin_l["token"])
        self.assertEqual(st_adm, 400)  # No Groq key configured -> clear diagnostic error
        self.assertIn("No API key configured", res_adm["error"])

    def test_14_custom_questions_across_all_math_domains(self):
        from app.math_engine import solve_math_problem

        cases = [
            ("Solve the equation 3x - 7 = 14?", "x = 7", "2d"),
            ("Factor x^2 - 9", "(x - 3)(x + 3)", "2d"),
            ("Expand (x + 3)(x - 4)", "x^{2} - x - 12", "2d"),
            ("Solve |2x - 3| = 7", "x = -2,\\; x = 5", "2d"),
            ("Solve 2^x = 16", "x = 4", "2d"),
            ("Solve sqrt(x + 5) = 4", "x = 11", "2d"),
            ("What is sin(30 degrees) + cos(60 degrees)?", "1", None),
            ("Convert 180 degrees to radians", "\\pi", None),
            ("Solve sin(x) = 0.5", "\\frac{\\pi}{6}", "2d"),
            ("What is the derivative of (x+1)(x-1)?", "f'(x) =", "2d"),
            ("Evaluate the integral of e^(2x) from 0 to 1", "3.1945", "2d"),
            ("Find the limit of (x^2 - 9)/(x - 3) as x approaches 3", "6", "2d"),
            ("det([[1,2,3],[0,4,5],[1,0,6]])", "\\det(A) = 22", None),
            ("[[1,2],[3,4]] * [[5,6],[7,8]]", "19 & 22", None),
            ("magnitude of <3, 4, 12>", "13", "3d"),
            ("Find the area of a circle with radius 7", "49\\pi", "2d"),
            ("Distance between (1, 2) and (4, 6)", "d = 5", "2d"),
            ("Equation of the line through (1, 2) and (3, 6)", "y = 2x", "2d"),
            ("Calculate 10 choose 3", "120", None),
            ("Find the mean and standard deviation of 4, 8, 6, 5, 3", "\\bar{x} = \\frac{26}{5}", "2d"),
            ("What is the probability of rolling a sum of 7 with two dice?", "\\frac{1}{6}", None),
            ("A bag has 3 red balls and 5 blue balls. What is the probability of drawing a red ball?", "\\frac{3}{8}", "2d"),
            ("A train travels 180 km in 3 hours. What is its speed?", "v = 60", "2d"),
            ("A shirt costs $80 and is on sale for 25% off. What is the sale price?", "60", None),
            ("If 3 apples cost $6, how much do 7 apples cost?", "14", None),
            ("Find two numbers whose sum is 20 and difference is 4.", "x = 12,\\quad y = 8", "2d"),
        ]
        for query, expected_substr, expected_dim in cases:
            res = solve_math_problem(query)
            self.assertTrue(res.get("solved_offline"), f"Failed offline solve for: {query} -> {res}")
            self.assertIn(expected_substr, res["final_answer_latex"], f"Wrong answer for {query}: {res['final_answer_latex']}")
            if expected_dim is not None:
                self.assertIsNotNone(res.get("graph"), f"Expected {expected_dim} graph for: {query}")
                self.assertEqual(res["graph"]["dimension"], expected_dim, f"Graph dim mismatch for: {query}")

    def test_15_honest_offline_limit_and_live_ai_latex_json_parsing(self):
        from unittest.mock import patch
        from app.tutor_ai import _parse_llm_json, build_failover_chain, solve_with_full_pedagogy

        # 1. Open-ended proof exceeds offline CAS -> honest AI-key prompt (NO 'General Math Guidance')
        res = solve_with_full_pedagogy("Prove that there are infinitely many prime numbers", {"ai_provider": "builtin"})
        self.assertFalse(res.get("solved_offline"))
        self.assertNotEqual(res.get("topic"), "General Math Guidance")
        self.assertIn("Offline Limit", res.get("topic"))
        self.assertIn("GEMINI_API_KEY", res["steps"][1]["explanation"])

        # 2. If GEMINI_API_KEY is set in env vars, build_failover_chain routes to Gemini even with legacy 'builtin' DB value
        with patch.dict(os.environ, {"GEMINI_API_KEY": "AIzaSyEnvPriorityKey9999"}):
            chain = build_failover_chain({"ai_provider": "builtin"}, advance_rotation=False)
            self.assertEqual([p for p, _, _ in chain], ["gemini"])

        # 3. Robust parser rescues unescaped LaTeX backslashes (\frac, \text, \right, \sqrt) in fenced LLM JSON
        fenced_latex_json = (
            "```json\n"
            "{\n"
            '  "topic": "Calculus",\n'
            '  "difficulty": "Intermediate",\n'
            '  "summary": "Evaluate using \\frac{1}{2} factor.",\n'
            '  "final_answer_latex": "\\frac{1}{2} \\text{ rad} + \\sqrt{3} \\right)",\n'
            '  "steps": [{"title": "Simplify", "tool_used": "Rule", "explanation": "Use \\theta", "why_detail": "Clear", "latex": "\\begin{pmatrix} 1 \\\\ 2 \\end{pmatrix}"}]\n'
            "}\n"
            "```"
        )
        parsed = _parse_llm_json(fenced_latex_json)
        self.assertIsNotNone(parsed)
        self.assertIn(r"\frac{1}{2}", parsed["final_answer_latex"])
        self.assertIn(r"\text{ rad}", parsed["final_answer_latex"])
        self.assertIn(r"\right)", parsed["final_answer_latex"])
        self.assertIn(r"\sqrt{3}", parsed["final_answer_latex"])
        self.assertIn(r"\begin{pmatrix}", parsed["steps"][0]["latex"])

    def test_16_jee_olympiad_mode_sympy_and_archive_search(self):
        import json
        from unittest.mock import patch
        from app.archive_search import search_math_archives
        from app.tutor_ai import detect_exam_level, solve_with_full_pedagogy

        # 1. Auto-detection accurately separates School vs JEE vs Math Olympiad with zero manual switch
        self.assertEqual(detect_exam_level("Solve x^2 - 5x + 6 = 0"), ("standard", False))
        self.assertEqual(detect_exam_level("What is 15% of 240?"), ("standard", False))
        self.assertEqual(detect_exam_level("integrate sin(x)/(sin(x)+cos(x)) from 0 to pi/2"), ("jee", True))
        self.assertEqual(detect_exam_level("Find the minimum value of x + 4/x for x > 0"), ("jee", True))
        self.assertEqual(detect_exam_level("Prove that for positive reals a, b, c, (a+b+c)(1/a+1/b+1/c) >= 9"), ("olympiad", True))

        _, stu_l = self.req("POST", "/api/auth/login", {"username": "alex_math", "password": "Student@123!"})
        tok = stu_l["token"]

        # 2. School problem stays 'standard' with no archive clutter
        st_s, s_res = self.req("POST", "/api/tutor/solve", {"problem": "Solve 3x - 7 = 14"}, tok)
        self.assertEqual(st_s, 201, s_res)
        self.assertEqual(s_res["messages"][1]["pedagogy"]["exam_level"], "standard")
        self.assertEqual(s_res["messages"][1]["pedagogy"]["archive_references"], [])

        # 3. JEE King's Property, AM-GM, and Vieta's Formulas auto-detect as 'jee' (NO exam_level param sent!)
        st, k_res = self.req("POST", "/api/tutor/solve", {
            "problem": "integrate sin(x)/(sin(x)+cos(x)) from 0 to pi/2",
        }, tok)
        self.assertEqual(st, 201, k_res)
        asst_k = k_res["messages"][1]
        self.assertIn(r"\frac{\pi}{4}", asst_k["latex"])
        self.assertEqual(asst_k["pedagogy"]["exam_level"], "jee")
        self.assertTrue(asst_k["pedagogy"]["verification"]["verified"])
        self.assertIn("checks_total", asst_k["pedagogy"]["verification"])
        self.assertGreaterEqual(len(asst_k["pedagogy"]["archive_references"]), 1)
        self.assertTrue(asst_k["pedagogy"].get("competitive_theorems"))
        self.assertIsNotNone(asst_k["graph"])

        st_am, am_res = self.req("POST", "/api/tutor/solve", {
            "problem": "Find the minimum value of x + 4/x for x > 0",
        }, tok)
        self.assertEqual(st_am, 201, am_res)
        self.assertIn("4", am_res["messages"][1]["latex"])
        self.assertEqual(am_res["messages"][1]["pedagogy"]["exam_level"], "jee")
        self.assertEqual(am_res["messages"][1]["graph"]["dimension"], "2d")

        st_v, v_res = self.req("POST", "/api/tutor/solve", {
            "problem": "If alpha and beta are roots of x^2 - 5x + 6 = 0, find alpha^2 + beta^2",
        }, tok)
        self.assertEqual(st_v, 201, v_res)
        self.assertIn("13", v_res["messages"][1]["latex"])
        self.assertEqual(v_res["messages"][1]["pedagogy"]["exam_level"], "jee")

        # 4. Olympiad proof auto-detects 'olympiad' and shows honest Admin Console key notice (NO fake template)
        st_ol, ol_res = self.req("POST", "/api/tutor/solve", {
            "problem": "Prove that for positive reals a, b, c, (a+b+c)(1/a+1/b+1/c) >= 9",
        }, tok)
        self.assertEqual(st_ol, 201, ol_res)
        ol_ped = ol_res["messages"][1]["pedagogy"]
        self.assertTrue(ol_ped["needs_ai_key"])
        self.assertEqual(ol_ped["exam_level"], "olympiad")
        self.assertIn("Admin Console", ol_res["messages"][1]["content"])
        self.assertGreaterEqual(len(ol_ped["archive_references"]), 1)

        # 5. Live Archive Search (mocking public AoPS MediaWiki API JSON + checking DDG graceful handling)
        class _FakeResp:
            def __init__(self, payload: bytes):
                self._payload = payload
            def read(self):
                return self._payload
            def __enter__(self):
                return self
            def __exit__(self, *args):
                return False

        aops_payload = json.dumps({
            "query": {
                "search": [{
                    "title": "2019 IMO Problems/Problem 1",
                    "snippet": "Find all functions <span>f</span> from integers to integers (IMO 2019).",
                }]
            }
        }).encode("utf-8")

        def _mock_urlopen(req_obj, timeout=3.0):
            url_s = req_obj.full_url if hasattr(req_obj, "full_url") else str(req_obj)
            if "artofproblemsolving.com" in url_s:
                return _FakeResp(aops_payload)
            return _FakeResp(b"<html></html>")

        with patch.dict(os.environ, {"EULER_DISABLE_LIVE_ARCHIVE": "0"}):
            with patch("urllib.request.urlopen", side_effect=_mock_urlopen):
                refs = search_math_archives("Find all functions f: Z -> Z", exam_level="olympiad")
                self.assertEqual(refs[0]["source"], "Art of Problem Solving")
                self.assertEqual(refs[0]["source_type"], "live_web")
                self.assertIn("artofproblemsolving.com/wiki/index.php/2019_IMO_Problems", refs[0]["url"])

        # 6. Unified Neuro-Symbolic Live AI Prompt check (zero manual switches)
        captured_prompts = []

        def _capture_invoke(provider, api_key, model, prompt, temperature=0.25, timeout=20):
            captured_prompts.append(prompt)
            return json.dumps({
                "topic": "Olympiad Inequality (Cauchy-Schwarz)",
                "detected_exam_level": "olympiad",
                "difficulty": "Advanced",
                "summary": "Proved via Cauchy-Schwarz inequality in Engel form.",
                "final_answer_latex": r"\text{Proved: } \ge 9",
                "competitive_theorems": [{
                    "name": "Cauchy-Schwarz Inequality",
                    "zero_prior_explanation": "Squares of differences sum >= 0 yields (Σ u_i^2)(Σ v_i^2) >= (Σ u_i v_i)^2.",
                    "why_chosen": "Matches product of sum and sum of reciprocals cleanly.",
                }],
                "exam_shortcut": "Also follows immediately from AM-HM >= 1.",
                "concept_brief": {
                    "concept_name": "Cauchy-Schwarz Inequality",
                    "plain_english": "Dot product squared <= product of squared lengths.",
                    "why_it_applies": "Pair sqrt(a) and 1/sqrt(a).",
                    "governing_formula": r"(a+b+c)(1/a+1/b+1/c) \ge 9",
                    "symbols_legend": [{"symbol": "a, b, c", "meaning": "Positive real numbers"}],
                },
                "steps": [{
                    "title": "Apply Cauchy-Schwarz",
                    "tool_used": "Cauchy-Schwarz Inequality",
                    "explanation": "Take u = (√a, √b, √c) and v = (1/√a, 1/√b, 1/√c).",
                    "why_detail": "Their dot product is 1 + 1 + 1 = 3, giving 3^2 = 9.",
                    "latex": r"(a+b+c)\left(\frac{1}{a}+\frac{1}{b}+\frac{1}{c}\right) \ge (\sqrt{a}\cdot\frac{1}{\sqrt{a}}+\dots)^2 = 9",
                }],
                "exam_steps": [{"label": "Step 1", "text": "Cauchy-Schwarz", "latex": "3^2 = 9"}],
                "hints": [{"level": "Hint 1", "text": "Try sqrt(a) and 1/sqrt(a)."}],
            }), None

        with patch("app.tutor_ai._invoke_provider", side_effect=_capture_invoke):
            ai_sol = solve_with_full_pedagogy(
                "Prove (a+b+c)(1/a+1/b+1/c) >= 9",
                {"ai_provider": "gemini", "gemini_api_key": "AIzaSyTestCompetitive123"},
            )
            self.assertTrue(captured_prompts)
            self.assertIn("King's Property", captured_prompts[0])
            self.assertIn("Cauchy-Schwarz", captured_prompts[0])
            self.assertEqual(ai_sol["pedagogy"]["exam_level"], "olympiad")
            self.assertFalse(ai_sol["pedagogy"]["needs_ai_key"])
            self.assertEqual(ai_sol["pedagogy"]["competitive_theorems"][0]["name"], "Cauchy-Schwarz Inequality")

        # 7. UI & CSS wiring checks: ZERO manual difficulty dropdown!
        index_html = (STATIC_DIR / "index.html").read_text(encoding="utf-8")
        app_js = (STATIC_DIR / "js" / "app.js").read_text(encoding="utf-8")
        self.assertNotIn("exam-level-select", index_html)
        self.assertNotIn("exam-level-select", app_js)
        self.assertIn("Related Past Exam / Archive References", app_js)
        self.assertIn("ai-key-notice-banner", app_js)


if __name__ == "__main__":
    unittest.main(verbosity=2)
