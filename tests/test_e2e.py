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
        otp = d1["demo_delivery"]["otp_code"]

        st, d2 = self.req("POST", "/api/auth/register/verify", {"channel_type": channel_type, "contact": contact, "otp": otp})
        self.assertEqual(st, 200, d2)
        vtok = d2["verification_token"]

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

        # Forgot Password Flow -> must look up original Yahoo Mail channel
        st, fp1 = self.req("POST", "/api/auth/forgot-password/start", {"username": "jane_yahoo"})
        self.assertEqual(st, 200, fp1)
        self.assertEqual(fp1["provider_label"], "Yahoo Mail")
        self.assertIn("yahoo.com", fp1["masked_contact"])
        otp = fp1["demo_delivery"]["otp_code"]

        st, fp2 = self.req("POST", "/api/auth/forgot-password/reset", {
            "username": "jane_yahoo",
            "otp": otp,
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


if __name__ == "__main__":
    unittest.main(verbosity=2)
