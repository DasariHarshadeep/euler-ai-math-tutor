# EulerAI — AI Math Tutor & Community Knowledge App

A full-stack, responsive, production-ready AI Math Tutor and Community Knowledge platform featuring multi-step onboarding, interactive 2D/3D/Complex graphs, community handwritten solution sharing, and strict `1 Primary Admin + 3 Sub-Admins` Role-Based Access Control.

## Architecture Overview

- **Backend (`server.py` + `app/`)**: Threaded Python 3.9+ HTTP server with zero external runtime dependencies, persistent SQLite3 database (`WAL` mode + foreign keys + DB-level RBAC triggers), PBKDF2-HMAC-SHA256 password hashing (200k iterations), and HS256 JWT sessions.
- **Symbolic & Numerical Math Engine (`app/math_engine.py`)**: Pure-Python AST parser, symbolic differentiator, algebraic simplifier, symbolic & Simpson's integrator, polynomial root solver (real & complex conjugates), conic/polar analyzer, 3D surface & vector engine, matrix operations, and word-problem solver.
- **Conversational AI Tutor (`app/tutor_ai.py`)**: Context-aware follow-up engine supporting step explanations, alternative/simpler methods, practice problem generation, and optional live Gemini / OpenAI API integration (`GEMINI_API_KEY` or `OPENAI_API_KEY`).
- **Frontend (`static/`)**: Modular ES6 SPA with KaTeX formula rendering (with resilient offline fallback), interactive Math Keyboard (`√`, `∫`, `π`, `i`, `∑`, exponents, fractions, 3D/vectors), Plotly.js interactive 2D/3D/Complex Argand graphs (with drag-to-rotate HTML5 Canvas offline fallback), mobile camera picture uploads, and Dark/Light theme support.

## Core Features

1. **Dual-Path Authentication & Onboarding**
   - **Path A (New User Registration)**: Multi-step verification via Email (Gmail, Yahoo, Outlook, etc.) or Phone Number (6-digit OTP) → unique `Username` availability check & strong `Password` setup.
   - **Path B (Returning User / Another Device)**: Direct **"Login with Previous Account"** button asking only for `Username` and `Password`.
   - **Forgot Password Flow**: Looks up the account's original linked email provider or phone number and dispatches an OTP/reset link to that specific recovery channel.

2. **Core Math Solver & Conversational AI Tutor**
   - Prominent smart search bar with live LaTeX/KaTeX preview & interactive symbol keyboard.
   - Step-by-step pedagogical explanations and continuous context-preserving follow-up chat.

3. **Dynamic Graph Generation (2D, 3D & Complex/Imaginary)**
   - **2D**: Cartesian curves, polar plots (`r = 2*cos(3*theta)`), inequalities, conic sections, definite integral area shading, with highlighted roots & extrema.
   - **3D**: Interactive rotatable 3D surfaces (`z = sin(x)*cos(y)`), space curves (`(cos(t), sin(t), t)`), and 3D vectors (`<1, 2, 3> cross <4, 5, 6>`).
   - **Complex / Imaginary Plane**: Argand diagrams with vectors & modulus circles for complex expressions (`(3+4i)/(1-2i)`), De Moivre roots (`z^4 = 16`), complex mappings (`f(z) = z^2`), and quadratics with negative discriminant (`x^2 + 2x + 5 = 0`).

4. **Community Solution Sharing (`+` Add Picture)**
   - Clear **`+`** button next to the search bar and inside solution threads.
   - Mobile device camera capture (`capture="environment"`) or file upload, canonically indexed to the math problem so future learners searching the same question automatically see **"Community Contributed Solutions"**.

5. **Strict Role-Based Access Control (1 Primary Admin + Max 3 Sub-Admins)**
   - Enforced at **both** SQLite trigger level and backend transaction/middleware level.
   - Admin & Sub-Admin Dashboard for managing users (suspend/ban/activate, password reset), assigning/revoking up to 3 Sub-Admin slots (Primary Admin only), moderating community pictures (approve/flag/reject/delete), configuring app settings, and inspecting audit logs.

## Running Locally

```bash
cd euler-ai-math-tutor
python3 server.py
```

Then open **http://127.0.0.1:8080** in your browser.

### Pre-Seeded Demo Accounts

| Role | Username | Password |
| :--- | :--- | :--- |
| **Primary Admin (1/1)** | `admin` | `Admin@1234!` |
| **Sub-Admin (1/3 used)** | `maya_mod` | `SubAdmin@123!` |
| **Standard Student** | `alex_math` | `Student@123!` |

## Deploying Free 24/7 on Render.com

This repository includes `render.yaml` and `requirements.txt`, and `server.py` automatically reads Render's `PORT` environment variable.

1. Push this folder to a new GitHub repository.
2. Go to [Render.com](https://render.com) → **New +** → **Blueprint** (or **Web Service**), connect your GitHub repo, and click **Apply**.
3. *(Optional)* In Render → **Environment**, set `EULER_EXTERNAL_API_KEY` to your preferred permanent key so external apps can call `POST https://<your-app>.onrender.com/api/v1/external/solve` with header `X-API-Key`.

## Running Automated Tests

```bash
python3 -m unittest discover -s tests -v
```
