# EulerAI — AI Math Tutor & Community Knowledge App

A zero-dependency (Python standard library only) full-stack math tutor: step-by-step zero-prior-knowledge explanations, interactive 2D / 3D / Complex graphs, one-by-one PDF worksheets, photo scanning, community answer photos, and strict `1 Primary Admin + 3 Sub-Admins` role-based access control.

## How the app works

- **Ask a question** (top search bar — only question-asking tools live here):
  - type / speak / use the math keyboard,
  - **📷 Scan Question** — snap or upload a photo (or draw on the scratchpad); the question is read (Gemini / Groq / OpenRouter vision when a key is configured, otherwise in-browser Tesseract OCR), put in the search bar, and solved immediately,
  - **📄 Upload PDF** — questions are extracted and solved strictly **one at a time** (`Question 1 of N`, `← Previous`, `Next Question →`, or type `next` in chat). Progress is resumable from the sidebar.
- **Every solved answer card** shows a `🧰 Formulas & Concepts Used` card *before* Step 1 (each formula and symbol defined), a `❓ Why this step?` button per step, three modes (Deep Concept / Exam Full-Marks / Hint-by-Hint), an interactive graph with parameter sliders (click a step to highlight its points on the graph), `🔍 Check My Rough Work`, practice questions, PDF export, and **➕ Add Your Answer Photo** (the only place community uploads are started from, besides the Community tab).
- **Admin Console** (Primary Admin + Sub-Admins): users, moderation (approve / flag / reject / ✓ Verified by Admin), audit logs, settings. **🤖 AI Engine & Free Keys** (Primary Admin only) manages Gemini, Groq and OpenRouter keys with *Test Connection*, auto-rotation and automatic failover, falling back to the built-in symbolic engine.

## Running locally

```bash
python3 server.py            # http://127.0.0.1:8080
```

### First-run admin account

The app **never ships a hardcoded admin password**. On a fresh database it creates user `admin` with:

1. the password in `EULER_ADMIN_PASSWORD` (must meet the strength rules), else
2. a **random password** printed once to the console and saved to `data/.admin_initial_password`.

Sign in, then change what you need from the Admin Console.

### Local demo data (development only)

```bash
EULER_SEED_DEMO=1 python3 server.py
```

seeds `admin / Admin@1234!`, `maya_mod / SubAdmin@123!`, `alex_math / Student@123!` and three sample community notes. **Do not use this in production.** The automated tests set it themselves.

## Environment variables

| Variable | Purpose |
| :--- | :--- |
| `PORT` / `EULER_PORT`, `EULER_HOST` | Bind address (Render sets `PORT`) |
| `EULER_ADMIN_PASSWORD` | Initial Primary Admin password (first run only) |
| `EULER_JWT_SECRET` | Session signing key (auto-generated if unset) |
| `EULER_EXTERNAL_API_KEY` | Permanent key for `POST /api/v1/external/solve` (`X-API-Key` header) |
| `GEMINI_API_KEY`, `GROQ_API_KEY`, `OPENROUTER_API_KEY` | Free AI providers (or paste them in the Admin Console) |
| `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASS`, `SMTP_FROM` | Real e-mail OTPs for sign-up / password reset |
| `EULER_SEED_DEMO` | `1` seeds demo accounts (dev only) |

## Deploying on Render.com

1. Push this folder to GitHub, then Render → **New +** → **Blueprint** → select the repo.
2. When prompted, set `EULER_ADMIN_PASSWORD` (and optionally `EULER_EXTERNAL_API_KEY`, the AI keys, SMTP settings).

### Know these limits before relying on it

- **Free-tier storage is ephemeral.** SQLite (`data/`) and `uploads/` live on the container disk; on Render's free plan they are **erased on every redeploy and when the service restarts**. For durable users/threads/photos, attach a persistent disk (paid plan) or move to an external database.
- **Free-tier services sleep** after inactivity, so the first request can take ~30–60 s.
- **Sign-up and password reset only prove ownership of an e-mail address when SMTP is configured.** Without SMTP, the contact is format-checked but *not* verified by a code, and password reset asks the user to retype their full linked e-mail/phone. Configure SMTP for real verification.
- **Uploads are locked down:** only real PNG/JPEG/WEBP/GIF images are accepted (SVG uploads are refused), and `/uploads` files are served inside a script-proof sandbox.

## Tests

```bash
python3 -m unittest discover -s tests -v
```
