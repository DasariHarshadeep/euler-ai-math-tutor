"""Multi-Provider Free AI Math Tutor Engine with Smart Auto-Routing & Automatic Failover.

Supported 100% Free AI Providers (editable live in Admin Console OR Render env vars):
1. Google Gemini Free API (`gemini-2.5-flash` via aistudio.google.com) — Tutor, Chat, PDF & Vision OCR
2. Groq Cloud Free API (`llama-3.3-70b-versatile`, `deepseek-r1-distill-llama-70b` via console.groq.com)
3. OpenRouter Free Models (`deepseek/deepseek-r1:free`, `qwen/qwen-2.5-math-72b-instruct:free`, `google/gemini-2.0-flash-exp:free`)
4. Built-in Symbolic + Zero-Prior-Knowledge Python Engine Fallback (works 100% offline / with 0 keys)
"""
import json
import os
import re
import threading
import time
import urllib.error
import urllib.request
from typing import Any, Dict, List, Optional, Tuple

from app.archive_search import search_math_archives
from app.math_engine import (
    fmt_num_plain,
    parse_expr,
    safe_eval_real,
    solve_math_problem,
    sympy_verify_expression,
)
from app.pedagogy import _attach_interactive_sliders, enrich_solution_pedagogy


VALID_EXAM_LEVELS = ("auto", "standard", "jee", "olympiad")


def detect_exam_level(problem: str, requested_level: str = "auto") -> Tuple[str, bool]:
    """Automatically classify Standard/School vs JEE Mains/Advanced vs Math Olympiad."""
    req = (requested_level or "auto").strip().lower()
    if req in ("jee", "olympiad"):
        return req, False

    low = (problem or "").lower()
    if (
        re.search(
            r"\b(?:olympiad|imo|usamo|putnam|inmo|rmo|ioqm|amc\s*(?:8|10|12)?|aime|pigeonhole|cauchy[- ]?schwarz|"
            r"jensen'?s?|holder'?s?|functional\s+equation|diophantine|divisible\s+by|remainder\s+when|"
            r"congruent|find\s+all\s+(?:functions|integer\s+solutions|primes))\b",
            low,
        )
        or re.search(r"\b(?:prove|show)\s+that\b.*\b(?:positive|integer|prime|all|reals?|inequality|divides)\b", low)
        or re.search(r"\b(?:prove|show)\s+that\b.*(?:>=|<=|>|<)", low)
    ):
        return "olympiad", True

    if re.search(
        r"\b(?:jee|iit-?jee|kvpy|isi|cmi|king'?s\s+property|vieta|am[- ]?gm|sum\s+and\s+product\s+of\s+roots|"
        r"cube\s+roots\s+of\s+unity|de\s*moivre|eigenvalue|eccentricity|maximum\s+value\s+of)\b|"
        r"sin\(x\)/\(sin\(x\)\s*\+\s*cos\(x\)\)|integrate.*from\s+0\s+to\s+pi/2|"
        r"(?:minimum|least)\s+value\s+of.*x\s*>\s*0|alpha\^2\s*\+\s*beta\^2|1/alpha\s*\+\s*1/beta",
        low,
    ):
        return "jee", True

    return "standard", False


ZERO_PRIOR_KNOWLEDGE_SYSTEM_PROMPT = """You are EulerAI, an extraordinary human math tutor who teaches with a "Zero-Prior-Knowledge" Deep Concept philosophy.
CRITICAL PEDAGOGICAL RULES:
1. Teach as if the learner is encountering THIS specific chapter, formula, or theorem for the very first time—WITHOUT condescending "1+1=2" baby talk. Be respectful, rigorous, and crystal clear.
2. EXPLAIN EVERY FORMULA & THEOREM FIRST: Before applying any rule (quadratic formula, chain rule, integration by parts, De Moivre's theorem, matrix determinant, etc.), state WHAT the formula is in plain English, WHY we choose it for this exact problem, and WHAT every letter/symbol inside the formula represents.
3. NO SKIPPED ALGEBRAIC STEPS: Never jump from Step A to Step B by writing "simplify", "clearly", or "by inspection." Explicitly show the exact substitution, intermediate algebraic working, and geometric/logical reason.
4. Always wrap mathematical expressions in LaTeX ($...$ inline, $$...$$ display)."""


PROVIDER_META: Dict[str, Dict[str, Any]] = {
    "gemini": {
        "name": "Google Gemini (Free Tier)",
        "key_url": "https://aistudio.google.com/apikey",
        "env_var": "GEMINI_API_KEY",
        "db_key": "gemini_api_key",
        "db_model": "gemini_model",
        "default_model": "gemini-2.5-flash",
        "models": ["gemini-2.5-flash", "gemini-2.0-flash"],
        "endpoint_label": "generativelanguage.googleapis.com",
        "capabilities": "Tutoring, Follow-up Chat, PDF Worksheets & Photo/Canvas OCR",
    },
    "groq": {
        "name": "Groq Cloud (Free & Ultra-Fast)",
        "key_url": "https://console.groq.com/keys",
        "env_var": "GROQ_API_KEY",
        "db_key": "groq_api_key",
        "db_model": "groq_model",
        "default_model": "llama-3.3-70b-versatile",
        "models": ["llama-3.3-70b-versatile", "deepseek-r1-distill-llama-70b"],
        "endpoint_label": "api.groq.com/openai/v1/chat/completions",
        "capabilities": "Sub-second Math Reasoning, Step-by-Step Explanations & Follow-up Chat",
    },
    "openrouter": {
        "name": "OpenRouter (Free Models Collection)",
        "key_url": "https://openrouter.ai/settings/keys",
        "env_var": "OPENROUTER_API_KEY",
        "db_key": "openrouter_api_key",
        "db_model": "openrouter_model",
        "default_model": "deepseek/deepseek-r1:free",
        "models": [
            "deepseek/deepseek-r1:free",
            "qwen/qwen-2.5-math-72b-instruct:free",
            "google/gemini-2.0-flash-exp:free",
        ],
        "endpoint_label": "openrouter.ai/api/v1/chat/completions",
        "capabilities": "Specialized DeepSeek R1 & Qwen Math 72B Reasoning at $0 Cost",
    },
}

_ROTATION_LOCK = threading.Lock()
_ROTATION_COUNTER = 0


def get_effective_provider_key(provider: str, settings: Optional[Dict[str, str]] = None) -> str:
    """Return active API key for gemini, groq, or openrouter from Admin Settings or env var."""
    meta = PROVIDER_META.get(provider)
    if not meta:
        return ""
    settings = settings or {}
    val = (settings.get(meta["db_key"]) or "").strip()
    if val:
        return val
    return os.environ.get(meta["env_var"], "").strip()


def get_effective_gemini_key(settings: Optional[Dict[str, str]] = None) -> str:
    return get_effective_provider_key("gemini", settings)


def get_provider_model(provider: str, settings: Optional[Dict[str, str]] = None) -> str:
    meta = PROVIDER_META.get(provider)
    if not meta:
        return ""
    settings = settings or {}
    m = (settings.get(meta["db_model"]) or "").strip()
    return m or meta["default_model"]


def mask_api_key(key: str) -> str:
    k = (key or "").strip()
    if not k:
        return ""
    if len(k) <= 10:
        return "••••••"
    return f"{k[:6]}••••••••{k[-4:]}"


def build_failover_chain(settings: Optional[Dict[str, str]] = None, advance_rotation: bool = True) -> List[Tuple[str, str, str]]:
    """Build ordered failover list of (provider, api_key, model) based on configured keys and routing mode.

    - Whenever any free AI provider key (Gemini, Groq, OpenRouter) is configured either in
      Environment Variables or in Admin Settings, requests are routed to the live AI model(s) first.
    - If ai_provider is a specific provider ('gemini'|'groq'|'openrouter'), it is placed first
      with all other configured providers appended as automatic failover backups.
    - If ai_provider is 'auto' (or keys exist alongside a legacy 'builtin' setting), traffic
      auto-rotates cleanly across all configured free providers.
    - Returns [] only when NO provider keys are configured anywhere (or force_builtin='true').
    """
    global _ROTATION_COUNTER
    settings = settings or {}
    if str(settings.get("force_builtin") or "").strip().lower() == "true":
        return []

    configured: List[Tuple[str, str, str]] = []
    for prov in ("gemini", "groq", "openrouter"):
        key = get_effective_provider_key(prov, settings)
        if key:
            configured.append((prov, key, get_provider_model(prov, settings)))

    if not configured:
        return []

    mode = (settings.get("ai_provider") or "auto").strip().lower()
    if mode in ("gemini", "groq", "openrouter"):
        primary = [c for c in configured if c[0] == mode]
        backups = [c for c in configured if c[0] != mode]
        if primary:
            return primary + backups

    # Rotate cleanly across configured free providers to spread free-tier rate limits
    if len(configured) > 1:
        with _ROTATION_LOCK:
            offset = _ROTATION_COUNTER % len(configured)
            if advance_rotation:
                _ROTATION_COUNTER += 1
        return configured[offset:] + configured[:offset]
    return configured


# ---------------------------------------------------------------------------
# Low-Level Provider HTTP Invokers & LaTeX-Safe JSON Extraction
# ---------------------------------------------------------------------------

def _extract_gemini_text(data: Dict[str, Any]) -> str:
    """Safely extract text across multi-part Gemini responses, skipping thinking parts."""
    candidates = data.get("candidates") or []
    if not candidates:
        return ""
    parts = (candidates[0].get("content") or {}).get("parts") or []
    chunks = []
    for part in parts:
        if not isinstance(part, dict):
            continue
        if part.get("thought") is True:
            continue
        txt = part.get("text")
        if isinstance(txt, str) and txt:
            chunks.append(txt)
    return "\n".join(chunks).strip()


def _escape_unescaped_latex_in_json(raw: str) -> str:
    """Escape raw LaTeX backslashes and literal newlines inside JSON string literals."""
    out: List[str] = []
    i = 0
    n = len(raw)
    in_str = False
    while i < n:
        ch = raw[i]
        if not in_str:
            if ch == '"':
                in_str = True
            out.append(ch)
            i += 1
            continue

        if ch == '"':
            in_str = False
            out.append(ch)
            i += 1
            continue

        if ch == "\n":
            out.append("\\n")
            i += 1
            continue
        if ch == "\r":
            out.append("\\r")
            i += 1
            continue
        if ch == "\t":
            out.append("\\t")
            i += 1
            continue

        if ch == "\\" and i + 1 < n:
            nxt = raw[i + 1]
            if nxt in ('"', "\\", "/"):
                out.append("\\" + nxt)
                i += 2
                continue
            if nxt == "u" and i + 5 < n and all(c in "0123456789abcdefABCDEF" for c in raw[i + 2 : i + 6]):
                out.append(raw[i : i + 6])
                i += 6
                continue
            if nxt in ("n", "r", "t", "b", "f"):
                after = raw[i + 2] if i + 2 < n else ""
                if after.isalpha():
                    out.append("\\\\" + nxt)
                else:
                    out.append("\\" + nxt)
                i += 2
                continue
            out.append("\\\\" + nxt)
            i += 2
            continue

        out.append(ch)
        i += 1
    return "".join(out)


def _restore_latex_control_chars(obj: Any, field_name: str = "") -> Any:
    """Restore LaTeX commands corrupted when JSON decoded \\f, \\b, \\t, \\r, \\n."""
    if isinstance(obj, dict):
        return {k: _restore_latex_control_chars(v, k) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_restore_latex_control_chars(item, field_name) for item in obj]
    if isinstance(obj, str):
        s = obj.replace("\x0c", r"\f").replace("\x08", r"\b")
        s = re.sub(r"\t([a-zA-Z])", r"\\t\1", s)
        s = re.sub(r"\r([a-zA-Z])", r"\\r\1", s)
        if any(tag in field_name for tag in ("latex", "formula", "answer", "graph")):
            s = re.sub(r"\n(eq\b|abla\b|ot\b|otin\b|u\b|exists\b|parallel\b|ewline\b)", r"\\n\1", s)
        return s
    return obj


def _extract_balanced_json_object(text: str) -> Optional[str]:
    """Find the outermost balanced `{...}` object while respecting JSON strings."""
    start = text.find("{")
    if start == -1:
        return None
    depth = 0
    in_str = False
    escape = False
    for idx in range(start, len(text)):
        ch = text[idx]
        if in_str:
            if escape:
                escape = False
            elif ch == "\\":
                escape = True
            elif ch == '"':
                in_str = False
            continue
        if ch == '"':
            in_str = True
        elif ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return text[start : idx + 1]
    return text[start:]


def _parse_llm_json(raw_reply: str) -> Optional[Dict[str, Any]]:
    """Robustly parse JSON returned by an LLM, tolerating markdown fences and LaTeX backslashes."""
    cleaned = re.sub(r"<think>[\s\S]*?</think>", "", raw_reply or "").strip()
    fence = re.search(r"```(?:json)?\s*([\s\S]*?)\s*```", cleaned, re.I)
    if fence:
        cleaned = fence.group(1).strip()

    candidate = _extract_balanced_json_object(cleaned) or cleaned
    if not candidate.startswith("{"):
        return None

    for attempt_text in (candidate, _escape_unescaped_latex_in_json(candidate)):
        try:
            parsed = json.loads(attempt_text)
            if isinstance(parsed, dict):
                return _restore_latex_control_chars(parsed)
        except Exception:
            continue
    return None


def _call_gemini_raw(api_key: str, model: str, prompt: str, temperature: float = 0.25, timeout: int = 28) -> Tuple[Optional[str], Optional[str]]:
    mdl = model or "gemini-2.5-flash"
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{mdl}:generateContent?key={api_key}"
    gen_cfg: Dict[str, Any] = {"temperature": temperature}
    if "Return ONLY valid JSON" in prompt:
        gen_cfg["responseMimeType"] = "application/json"
    payload = json.dumps({
        "system_instruction": {"parts": [{"text": ZERO_PRIOR_KNOWLEDGE_SYSTEM_PROMPT}]},
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": gen_cfg,
    }).encode("utf-8")
    req = urllib.request.Request(url, data=payload, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            text = _extract_gemini_text(data)
            if not text:
                return None, "Empty candidate text from Gemini"
            return text, None
    except urllib.error.HTTPError as e:
        err_body = ""
        try:
            err_body = e.read().decode("utf-8", errors="ignore")[:220]
        except Exception:
            pass
        return None, f"HTTP {e.code}: {err_body or e.reason}"
    except Exception as exc:
        return None, str(exc)


def _call_openai_compat_raw(
    base_url: str,
    api_key: str,
    model: str,
    user_prompt: str,
    extra_headers: Optional[Dict[str, str]] = None,
    temperature: float = 0.25,
    timeout: int = 28,
) -> Tuple[Optional[str], Optional[str]]:
    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {api_key}",
        "User-Agent": "EulerAI-Math-Tutor/2.0",
    }
    if extra_headers:
        headers.update(extra_headers)
    payload = json.dumps({
        "model": model,
        "messages": [
            {"role": "system", "content": ZERO_PRIOR_KNOWLEDGE_SYSTEM_PROMPT},
            {"role": "user", "content": user_prompt},
        ],
        "temperature": temperature,
    }).encode("utf-8")
    req = urllib.request.Request(base_url, data=payload, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            content = data["choices"][0]["message"]["content"]
            content = re.sub(r"<think>[\s\S]*?</think>", "", content).strip()
            return content, None
    except urllib.error.HTTPError as e:
        err_body = ""
        try:
            err_body = e.read().decode("utf-8", errors="ignore")[:220]
        except Exception:
            pass
        return None, f"HTTP {e.code}: {err_body or e.reason}"
    except Exception as exc:
        return None, str(exc)


def _invoke_provider(provider: str, api_key: str, model: str, prompt: str, temperature: float = 0.25, timeout: int = 28) -> Tuple[Optional[str], Optional[str]]:
    if provider == "gemini":
        return _call_gemini_raw(api_key, model, prompt, temperature=temperature, timeout=timeout)
    if provider == "groq":
        return _call_openai_compat_raw(
            "https://api.groq.com/openai/v1/chat/completions",
            api_key,
            model or "llama-3.3-70b-versatile",
            prompt,
            temperature=temperature,
            timeout=timeout,
        )
    if provider == "openrouter":
        return _call_openai_compat_raw(
            "https://openrouter.ai/api/v1/chat/completions",
            api_key,
            model or "deepseek/deepseek-r1:free",
            prompt,
            extra_headers={"HTTP-Referer": "https://euler-ai-math-tutor.onrender.com", "X-Title": "EulerAI Math Tutor"},
            temperature=temperature,
            timeout=timeout,
        )
    return None, f"Unsupported provider '{provider}'"


def invoke_with_failover(
    prompt: str,
    settings: Optional[Dict[str, str]] = None,
    temperature: float = 0.25,
) -> Tuple[Optional[str], str, str, List[str]]:
    """Try providers in failover order until one succeeds.

    Returns (reply_text_or_None, winning_provider, winning_model, errors_log).
    """
    chain = build_failover_chain(settings, advance_rotation=True)
    errors: List[str] = []
    for prov, key, mdl in chain:
        text, err = _invoke_provider(prov, key, mdl, prompt, temperature=temperature)
        if text:
            return text, prov, mdl, errors
        errors.append(f"{prov}({mdl}): {err}")
    return None, "builtin", "euler-symbolic-v2", errors


def test_ai_provider_connection(
    provider: str,
    settings: Optional[Dict[str, str]] = None,
    override_key: str = "",
    override_model: str = "",
) -> Dict[str, Any]:
    """Live connection test for Admin Console 'Test Connection' button."""
    prov = (provider or "").strip().lower()
    if prov not in PROVIDER_META:
        return {"ok": False, "error": f"Unknown provider '{provider}'. Expected gemini, groq, or openrouter."}

    key = (override_key or "").strip() or get_effective_provider_key(prov, settings)
    model = (override_model or "").strip() or get_provider_model(prov, settings)
    if not key:
        return {
            "ok": False,
            "provider": prov,
            "model": model,
            "error": f"No API key configured for {PROVIDER_META[prov]['name']}. Paste a free key first.",
        }

    t0 = time.monotonic()
    text, err = _invoke_provider(
        prov,
        key,
        model,
        "Reply with ONLY the exact text: EULER_OK (and the result of 2x = 10 as x = 5).",
        temperature=0.0,
        timeout=15,
    )
    latency_ms = int((time.monotonic() - t0) * 1000)
    if text:
        return {
            "ok": True,
            "provider": prov,
            "provider_name": PROVIDER_META[prov]["name"],
            "model": model,
            "latency_ms": latency_ms,
            "sample_reply": text[:140],
            "message": f"Connected to {PROVIDER_META[prov]['name']} ({model}) in {latency_ms}ms!",
        }
    return {
        "ok": False,
        "provider": prov,
        "provider_name": PROVIDER_META[prov]["name"],
        "model": model,
        "latency_ms": latency_ms,
        "error": f"Connection failed ({latency_ms}ms): {err}",
    }


# ---------------------------------------------------------------------------
# Master Solve Pipeline (Symbolic + Graph + Multi-Provider AI Failover)
# ---------------------------------------------------------------------------

def _sanitize_provider_error(err: str) -> str:
    """Strip any accidental key-like tokens before showing diagnostic info."""
    s = re.sub(r"(?:AIza|gsk_|sk-or-)[A-Za-z0-9_\-]+", "[REDACTED_KEY]", str(err or ""))
    return s[:160]


def _wrap_prose_as_solution(problem: str, raw_reply: str, sol: Dict[str, Any]) -> Dict[str, Any]:
    """Convert non-JSON AI prose response into structured steps so a live AI answer is never discarded."""
    cleaned = re.sub(r"<think>[\s\S]*?</think>", "", raw_reply or "").strip()
    paragraphs = [p.strip() for p in re.split(r"\n{2,}", cleaned) if p.strip()]
    steps = []
    for idx, para in enumerate(paragraphs[:8], 1):
        first_line = para.splitlines()[0].lstrip("#*-0123456789. ").strip()[:72]
        steps.append({
            "title": first_line or f"Step {idx}",
            "tool_used": sol.get("topic") or "AI Mathematical Reasoning",
            "explanation": para,
            "why_detail": "Direct explanation generated by the live AI tutor.",
            "latex": "",
        })
    sol["summary"] = paragraphs[-1][:360] if paragraphs else cleaned[:360]
    if steps:
        sol["steps"] = steps
    return sol


def _attach_competitive_and_archive_meta(
    problem: str,
    sol: Dict[str, Any],
    eff_level: str,
    auto_detected: bool,
    archive_refs: List[Dict[str, Any]],
) -> None:
    """Attach Exam Level, SymPy/Symbolic verification badge, and Live Archive References to pedagogy."""
    ped = sol.setdefault("pedagogy", {})
    ped["exam_level"] = eff_level
    ped["exam_level_auto_detected"] = auto_detected
    ped["archive_references"] = archive_refs
    solved_flag = bool(sol.get("solved_offline", True))
    ped["needs_ai_key"] = not solved_flag
    if solved_flag:
        ped["verification"] = sympy_verify_expression(
            problem,
            sol.get("final_answer_latex", ""),
            sol.get("steps", []),
        )
    else:
        ped["verification"] = None


def solve_with_full_pedagogy(
    problem: str,
    settings: Optional[Dict[str, str]] = None,
    exam_level: str = "auto",
) -> Dict[str, Any]:
    """Unified auto-detect neuro-symbolic solver: School -> Multivariable Calculus -> JEE -> Math Olympiad."""
    eff_level, auto_detected = detect_exam_level(problem, exam_level)

    sol = solve_math_problem(problem)
    solved_offline = bool(sol.get("solved_offline", True))
    if eff_level == "standard":
        topic_low = (sol.get("topic") or "").lower()
        if any(k in topic_low for k in ("king's property", "am-gm", "vieta", "de moivre")):
            eff_level = "jee"
            auto_detected = True

    try:
        archive_refs = search_math_archives(problem, eff_level)
    except Exception:
        archive_refs = []

    sol = enrich_solution_pedagogy(problem, sol)

    chain = build_failover_chain(settings, advance_rotation=False)
    if chain:
        ref_block = (
            f"\nVerified symbolic reference (preserve exact numerical/algebraic accuracy if applicable):\n"
            f"- Topic: {sol.get('topic')}\n"
            f"- Reference Answer LaTeX: {sol.get('final_answer_latex')}\n"
            if solved_offline
            else "\nNote: Solve this custom problem completely from scratch with full mathematical rigor.\n"
        )
        prompt = f"""Unified Neuro-Symbolic Math Tutor — automatically assess mathematical level (Standard / School, Multivariable Calculus, JEE Mains/Advanced, or Math Olympiad) and teach with Zero-Prior-Knowledge rigor:
Problem: {problem}
Auto-Detected Baseline Level: {eff_level.upper()}
{ref_block}
UNIFIED RIGOR INSTRUCTIONS:
- Identify what theorem(s) or competitive trick(s) this problem requires (e.g., AM-GM Inequality, Cauchy-Schwarz, Vieta's Formulas, King's Property in definite integrals, Complex Rotation, Pigeonhole Principle, Modular Arithmetic, or standard algebraic/calculus rules).
- Explain EVERY formula, theorem, and symbol in plain English BEFORE applying it (Zero-Prior-Knowledge, zero baby talk).
- Write explicit algebraic equations in each step so our SymPy symbolic verifier can cross-check your derivations.
- For JEE / Olympiad problems, include `"competitive_theorems"` and `"exam_shortcut"` (leave empty list/string for basic school math).

Return ONLY valid JSON (escape all backslashes in LaTeX as \\\\, no markdown fences) matching this exact schema:
{{
  "topic": "Short topic name",
  "detected_exam_level": "standard | jee | olympiad",
  "difficulty": "Beginner | Intermediate | Advanced",
  "summary": "2-sentence clear summary of the solution and key insight",
  "final_answer_latex": "Clean LaTeX of the final answer without surrounding $",
  "graph_expression": "Optional clean plottable equation/expression if graphable (e.g., 'y = x^2 - 5x + 6', 'z = sin(x)*cos(y)', 'r = 2*cos(3*theta)', or 'x^2 + 2x + 5 = 0'), else empty string",
  "competitive_theorems": [{{"name": "Theorem name", "zero_prior_explanation": "Plain-English theorem definition", "why_chosen": "Why this theorem fits"}}],
  "exam_shortcut": "Optional concise exam-hall trick or verification tip",
  "concept_brief": {{
    "concept_name": "Name of main theorem/formula",
    "plain_english": "Plain-English explanation of what this rule is",
    "why_it_applies": "Why we choose this rule for this specific equation",
    "governing_formula": "LaTeX formula without $",
    "symbols_legend": [{{"symbol": "x", "meaning": "what x represents"}}]
  }},
  "steps": [
    {{
      "title": "Actionable step title",
      "tool_used": "Named rule/theorem used in this step",
      "explanation": "Explicit intermediate substitution and algebraic working (no skipped steps)",
      "why_detail": "Why we perform this move (geometric or algebraic intuition)",
      "latex": "LaTeX equation without $"
    }}
  ],
  "exam_steps": [
    {{"label": "Given | Formula | Step 1 | Final Answer", "text": "Concise formal exam-paper step", "latex": "LaTeX without $"}}
  ],
  "hints": [
    {{"level": "Hint 1 — Recognize the Tool", "text": "Non-spoiler hint 1"}},
    {{"level": "Hint 2 — Initial Setup", "text": "Non-spoiler hint 2"}},
    {{"level": "Hint 3 — Key Transformation", "text": "Non-spoiler hint 3"}},
    {{"level": "Hint 4 — Verify Your Answer", "text": "Non-spoiler verification hint"}}
  ]
}}"""
        raw_reply, winner, winner_model, failover_errors = invoke_with_failover(prompt, settings, temperature=0.2)
        if raw_reply and winner != "builtin":
            parsed = _parse_llm_json(raw_reply)
            if parsed and isinstance(parsed.get("steps"), list) and parsed.get("steps"):
                sol["topic"] = parsed.get("topic") or sol["topic"]
                sol["difficulty"] = parsed.get("difficulty") or sol["difficulty"]
                sol["summary"] = parsed.get("summary") or sol["summary"]
                sol["final_answer_latex"] = parsed.get("final_answer_latex") or sol["final_answer_latex"]
                sol["steps"] = parsed["steps"]
                sol["solved_offline"] = True

                ai_lvl = str(parsed.get("detected_exam_level") or "").strip().lower()
                if ai_lvl in ("jee", "olympiad") and eff_level == "standard":
                    eff_level = ai_lvl
                    auto_detected = True
                    if not archive_refs:
                        try:
                            archive_refs = search_math_archives(problem, eff_level)
                        except Exception:
                            archive_refs = []

                # Auto-generate interactive 2D/3D/Complex graph from AI's graph_expression if local solver didn't produce one!
                ai_graph_expr = (parsed.get("graph_expression") or "").strip()
                if not sol.get("graph") and ai_graph_expr:
                    try:
                        g_sol = solve_math_problem(ai_graph_expr)
                        if g_sol.get("graph"):
                            sol["graph"] = g_sol["graph"]
                            _attach_interactive_sliders(ai_graph_expr, sol)
                    except Exception:
                        pass

                engine_label = f"{PROVIDER_META[winner]['name'].split(' (')[0]} · {winner_model}"
                if failover_errors:
                    engine_label += " (Auto-Failover)"
                sol["pedagogy"] = {
                    "concept_brief": parsed.get("concept_brief") or sol["pedagogy"]["concept_brief"],
                    "exam_steps": parsed.get("exam_steps") or sol["pedagogy"]["exam_steps"],
                    "hints": parsed.get("hints") or sol["pedagogy"]["hints"],
                    "competitive_theorems": parsed.get("competitive_theorems") or sol["pedagogy"].get("competitive_theorems", []),
                    "exam_shortcut": parsed.get("exam_shortcut") or sol["pedagogy"].get("exam_shortcut", ""),
                    "ai_engine": engine_label,
                    "provider": winner,
                }
                _attach_competitive_and_archive_meta(problem, sol, eff_level, auto_detected, archive_refs)
                return sol

            # Graceful fallback if LLM replied with prose rather than JSON
            if len(raw_reply.strip()) >= 15:
                sol = _wrap_prose_as_solution(problem, raw_reply, sol)
                sol["solved_offline"] = True
                engine_label = f"{PROVIDER_META[winner]['name'].split(' (')[0]} · {winner_model}"
                sol["pedagogy"]["ai_engine"] = engine_label
                sol["pedagogy"]["provider"] = winner
                _attach_competitive_and_archive_meta(problem, sol, eff_level, auto_detected, archive_refs)
                return sol

        if failover_errors and not solved_offline:
            diag = "; ".join(_sanitize_provider_error(e) for e in failover_errors[:3])
            sol["summary"] = (
                f"{sol['summary']} (Live AI call attempted and failed: {diag}. "
                "Verify your API key/quota in 🛡️ Admin Console → 🤖 AI Engine & Free Keys.)"
            )

    if not solved_offline and eff_level in ("jee", "olympiad"):
        lbl = "JEE Mains / Advanced" if eff_level == "jee" else "Math Olympiad"
        sol["topic"] = f"{lbl} · Requires Live AI Key (Offline Limit)"
        sol["summary"] = (
            f"This {lbl} proof/word problem exceeds the offline SymPy / symbolic solver. "
            "No live AI key (GEMINI_API_KEY, GROQ_API_KEY, or OPENROUTER_API_KEY) is configured yet — "
            "ask the Primary Admin to add a free key in 🛡️ Admin Console → 🤖 AI Engine & Free Keys."
        )

    sol["pedagogy"]["ai_engine"] = "EulerAI Symbolic + Zero-Prior-Knowledge Engine"
    sol["pedagogy"]["provider"] = "builtin"
    _attach_competitive_and_archive_meta(problem, sol, eff_level, auto_detected, archive_refs)
    return sol


def _vision_ocr_gemini(api_key: str, model: str, mime: str, b64_data: str, ocr_prompt: str) -> Optional[Dict[str, Any]]:
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
    payload = json.dumps({
        "contents": [{
            "parts": [
                {"inline_data": {"mime_type": mime, "data": b64_data}},
                {"text": ocr_prompt},
            ]
        }],
        "generationConfig": {"temperature": 0.1, "responseMimeType": "application/json"},
    }).encode("utf-8")
    req = urllib.request.Request(url, data=payload, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=28) as resp:
        data = json.loads(resp.read().decode("utf-8"))
        txt = _extract_gemini_text(data)
        parsed = _parse_llm_json(txt)
        extracted = (parsed.get("extracted_math") or "").strip() if parsed else txt.strip()
        if extracted:
            return {
                "ok": True,
                "extracted_math": extracted,
                "engine": f"Google Gemini Vision ({model})",
                "confidence": (parsed or {}).get("confidence", "high"),
                "notes": (parsed or {}).get("notes", "Extracted via Gemini Vision OCR."),
            }
    return None


def _vision_ocr_openai(prov: str, api_key: str, mime: str, b64_data: str, ocr_prompt: str) -> Optional[Dict[str, Any]]:
    if mime not in ("image/png", "image/jpeg", "image/jpg", "image/webp"):
        return None
    if prov == "groq":
        url = "https://api.groq.com/openai/v1/chat/completions"
        mdl = "meta-llama/llama-4-scout-17b-16e-instruct"
        engine = "Groq Vision (Llama 4 Scout)"
        headers = {"Content-Type": "application/json", "Authorization": f"Bearer {api_key}", "User-Agent": "EulerAI-Math-Tutor/2.0"}
    else:
        url = "https://openrouter.ai/api/v1/chat/completions"
        mdl = "google/gemini-2.0-flash-exp:free"
        engine = "OpenRouter Vision (Gemini 2.0 Flash Free)"
        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key}",
            "HTTP-Referer": "https://euler-ai-math-tutor.onrender.com",
            "X-Title": "EulerAI Math Tutor",
        }
    payload = json.dumps({
        "model": mdl,
        "messages": [{
            "role": "user",
            "content": [
                {"type": "text", "text": ocr_prompt},
                {"type": "image_url", "image_url": {"url": f"data:{mime};base64,{b64_data}"}},
            ],
        }],
        "temperature": 0.1,
    }).encode("utf-8")
    req = urllib.request.Request(url, data=payload, headers=headers)
    with urllib.request.urlopen(req, timeout=28) as resp:
        data = json.loads(resp.read().decode("utf-8"))
        txt = data["choices"][0]["message"]["content"].strip()
        parsed = _parse_llm_json(txt)
        extracted = (parsed.get("extracted_math") or "").strip() if parsed else txt.strip()
        if extracted:
            return {
                "ok": True,
                "extracted_math": extracted,
                "engine": engine,
                "confidence": (parsed or {}).get("confidence", "high"),
                "notes": (parsed or {}).get("notes", f"Extracted via {engine}."),
            }
    return None


def scan_math_image(image_data_url: str, source_kind: str = "photo", settings: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
    """Extract a math equation/problem (or multi-line rough work) from a photo or handwriting canvas image.

    Tries configured free AI Vision providers in active failover order, then SVG vector text / browser OCR fallback.
    """
    m = re.match(r"^data:(image/[a-zA-Z0-9.+\-]+);base64,(.+)$", (image_data_url or "").strip(), re.S)
    if not m:
        return {"ok": False, "error": "Invalid image format. Please upload or draw an image."}

    mime = m.group(1).lower()
    b64_data = m.group(2)
    settings = settings or {}

    if source_kind == "rough_work":
        ocr_prompt = (
            "Transcribe EVERY line of the student's handwritten math rough work in this image verbatim, separated by newlines. "
            "Do NOT correct mistakes or solve it. Return ONLY valid JSON (no markdown fences): "
            '{"extracted_math": "line 1\\nline 2\\n...", "confidence": "high|medium|low", "notes": "brief note"}.'
        )
    else:
        ocr_prompt = (
            "Read the mathematics question, equation, or word problem in this image. "
            "Return ONLY valid JSON (no markdown fences): "
            '{"extracted_math": "clean plain/LaTeX math problem ready to solve", '
            '"confidence": "high|medium|low", "notes": "brief note"}. '
            "Examples of extracted_math: 'x^2 - 5x + 6 = 0', 'd/dx (x^3 - 3x)', 'integrate x^2 from 0 to 3'."
        )

    chain = build_failover_chain(settings, advance_rotation=False)
    ordered_providers: List[Tuple[str, str, str]] = list(chain)
    seen = {p for p, _, _ in ordered_providers}
    for prov in ("gemini", "groq", "openrouter"):
        if prov not in seen:
            k = get_effective_provider_key(prov, settings)
            if k:
                ordered_providers.append((prov, k, get_provider_model(prov, settings)))

    for prov, key, model in ordered_providers:
        try:
            if prov == "gemini":
                res = _vision_ocr_gemini(key, model, mime, b64_data, ocr_prompt)
            else:
                res = _vision_ocr_openai(prov, key, mime, b64_data, ocr_prompt)
            if res:
                return res
        except Exception:
            continue

    # 4. Built-in SVG vector math text reader
    if mime == "image/svg+xml":
        try:
            import base64
            raw_svg = base64.b64decode(b64_data).decode("utf-8", errors="ignore")
            texts = re.findall(r"<text[^>]*>(.*?)</text>", raw_svg, re.S)
            cleaned = [re.sub(r"<[^>]+>", "", t).strip() for t in texts if t.strip()]
            for line in cleaned:
                if re.search(r"[=^∫√]|d/dx|solve", line, re.I):
                    expr = re.sub(r"^(?:Problem|Solve|Find)\s*:\s*", "", line, flags=re.I).strip()
                    return {
                        "ok": True,
                        "extracted_math": expr,
                        "engine": "Built-in Vector Math Reader",
                        "confidence": "high",
                        "notes": "Extracted math expression directly from uploaded diagram.",
                    }
        except Exception:
            pass

    return {
        "ok": True,
        "extracted_math": "",
        "use_client_ocr": True,
        "needs_confirmation": True,
        "engine": "Browser OCR Fallback",
        "confidence": "manual_confirm",
        "notes": (
            "Running local browser OCR... (Tip: paste a free Gemini, Groq, or OpenRouter API key in "
            "Admin Console → AI Engine & Free Keys for instant handwritten math Vision AI!)"
        ),
    }


def generate_followup_reply(
    thread: Dict[str, Any],
    history: List[Dict[str, Any]],
    user_message: str,
    settings: Dict[str, str],
) -> Dict[str, Any]:
    """Generate a context-aware Zero-Prior-Knowledge follow-up reply using auto-routing failover + symbolic fallback."""
    msg = (user_message or "").strip()
    low = msg.lower()
    meta = json.loads(thread.get("metadata_json") or "{}")
    steps: List[Dict[str, Any]] = meta.get("steps", [])
    concept = meta.get("concept_brief") or {}
    final_latex = meta.get("final_answer_latex", "")
    alt_method = meta.get("alt_method", "")
    topic = thread.get("topic", "Mathematics")
    original = thread.get("original_problem", "")

    # 1. Try Multi-Provider Free AI with Automatic Failover (Gemini -> Groq -> OpenRouter)
    if build_failover_chain(settings, advance_rotation=False):
        convo_text = "\n".join(f"{m['sender'].upper()}: {m['content']}" for m in history[-8:])
        prompt = (
            f"Original Problem: {original}\nTopic: {topic}\n"
            f"Conversation so far:\n{convo_text}\n"
            f"Student follow-up doubt: {msg}\n\n"
            "Explain clearly with Zero-Prior-Knowledge rigor (name every rule/symbol, show exact intermediate algebra, no baby talk). "
            "Use $...$ or $$...$$ LaTeX for math."
        )
        ans, winner, _, _ = invoke_with_failover(prompt, settings, temperature=0.3)
        if ans and winner != "builtin":
            return {"content": ans, "latex": "", "steps": [], "graph": None}

    # 2. Specific step question (e.g., "Why did we divide by 2 in step 3?")
    step_m = re.search(r"step\s*(\d+)", low)
    if step_m:
        idx = int(step_m.group(1)) - 1
        if 0 <= idx < len(steps):
            st = steps[idx]
            tool = st.get("tool_used") or concept.get("concept_name", "Algebraic Equivalence")
            why_extra = st.get("why_detail") or st.get("explanation", "")
            if "divide" in low:
                why_extra += (
                    "\n- **Algebraic balance:** Dividing every term on both sides by the same non-zero factor "
                    "scales the equation uniformly without altering its solution set, isolating the coefficient to 1."
                )
            elif "minus" in low or "negative" in low or "sign" in low:
                why_extra += (
                    "\n- **Inverse operation:** Moving a term across the equals sign applies its additive inverse "
                    "to both sides, reversing its sign while keeping equality exact."
                )
            elif "square root" in low or "sqrt" in low:
                why_extra += (
                    "\n- **Two branches (±):** Because both $(+k)^2$ and $(-k)^2$ equal $k^2$, taking a square root "
                    "introduces $\\pm$; when negative inside, $i = \\sqrt{-1}$ lifts the solution into the complex plane."
                )
            return {
                "content": (
                    f"Let's unpack **Step {idx + 1}: {st['title']}** from first principles!\n\n"
                    f"- **Named Tool Applied:** *{tool}*\n"
                    f"- **What happened:** {st['explanation']}\n"
                    f"- **Why it works here:** {why_extra}\n\n"
                    "Ask me what any symbol represents, or click **Generate 3 Similar Practice Questions** to practice!"
                ),
                "latex": st.get("latex", ""),
                "steps": [],
                "graph": None,
            }

    # 3. Symbol / concept meaning question
    if any(k in low for k in ("what is", "what does", "symbol", "mean", "concept", "rule", "theorem")):
        legend = concept.get("symbols_legend") or []
        legend_lines = "\n".join(f"- **`{item['symbol']}`**: {item['meaning']}" for item in legend)
        if concept.get("concept_name"):
            return {
                "content": (
                    f"Here is the zero-prior-knowledge breakdown of **{concept['concept_name']}**:\n\n"
                    f"{concept.get('plain_english', '')}\n\n"
                    f"**Why it fits `{original}`:** {concept.get('why_it_applies', '')}\n\n"
                    + (f"**Symbol-by-Symbol Legend:**\n{legend_lines}" if legend_lines else "")
                ),
                "latex": concept.get("governing_formula", ""),
                "steps": [],
                "graph": None,
            }

    # 4. Simpler / alternative method request
    if any(k in low for k in ("simpler", "easier", "another method", "different way", "alternative", "intuitive", "intuition")):
        alt_text = alt_method or (
            "View the problem both algebraically and geometrically: every symbolic transformation corresponds directly "
            "to the intersection, tangent slope, or area in the interactive graph above. Try dragging the parameter "
            "sliders below the graph to see how each coefficient affects the solution live."
        )
        return {
            "content": (
                f"Here is an alternative, intuition-first perspective on `{original}`:\n\n"
                f"**Alternative Method:** {alt_text}\n\n"
                "**Verification Habit:** Substitute your final answer back into the original equation—matching LHS and RHS confirms correctness."
            ),
            "latex": final_latex,
            "steps": [],
            "graph": None,
        }

    # 5. Practice problem request
    if any(k in low for k in ("practice", "similar problem", "another example", "quiz me", "test me")):
        from app.pedagogy import generate_three_practice_problems
        qs = generate_three_practice_problems(topic, original)
        lines = "\n".join(f"{i+1}. `{q['problem']}` — *Hint:* {q['hint']}" for i, q in enumerate(qs))
        return {
            "content": f"Here are **3 fresh {topic} practice questions**:\n\n{lines}\n\nPaste any of them into the search bar to solve step-by-step!",
            "latex": "",
            "steps": [],
            "graph": None,
        }

    # 6. Inline math sub-expression or graph request
    if any(k in low for k in ("graph", "plot", "visualize", "3d", "complex", "argand", "polar")) or re.search(r"[=+\-*/^]", msg):
        candidate = re.sub(r"^(?:what\s+about|now\s+solve|can\s+you\s+(?:solve|graph|plot)|check|try)\s+", "", msg, flags=re.I).strip(" ?.!")
        if candidate and (re.search(r"\d", candidate) or any(op in candidate for op in ("=", "d/dx", "sin", "cos", "x^", "z =", "r ="))):
            try:
                sub = solve_with_full_pedagogy(candidate, settings)
                if sub.get("solved_offline", True):
                    return {
                        "content": f"Here is the deep breakdown for `{candidate}`:\n\n{sub['summary']}",
                        "latex": sub.get("final_answer_latex", ""),
                        "steps": sub.get("steps", []),
                        "graph": sub.get("graph"),
                    }
            except Exception:
                pass

    # 7. Contextual roadmap fallback
    step_overview = "\n".join(f"{i+1}. **{st['title']}** (*{st.get('tool_used', topic)}*)" for i, st in enumerate(steps[:5]))
    return {
        "content": (
            f"I'm right here with you on `{original}` (**{topic}**).\n\n"
            + (f"Here is the exact logical chain we used:\n{step_overview}\n\n" if step_overview else "")
            + "Ask me anything specific, such as:\n"
            "- *\"Why did we do that in step 2?\"*\n"
            "- *\"What do the symbols in this formula mean?\"*\n"
            "- *\"Can you explain this using a simpler method?\"*\n"
            "- Or type `next` if you are working through an uploaded PDF worksheet!"
        ),
        "latex": final_latex,
        "steps": [],
        "graph": None,
    }



# ---------------------------------------------------------------------------
# V3: "Why This Step?" Deep Explainer & "Check My Rough Work" Mistake Finder
# ---------------------------------------------------------------------------

def explain_single_step_deeply(
    thread: Dict[str, Any],
    step_index: int,
    settings: Dict[str, str],
) -> Dict[str, Any]:
    """Generate a deep, zero-prior-knowledge explanation for a single step ('❓ Why this step?')."""
    meta = json.loads(thread.get("metadata_json") or "{}")
    steps: List[Dict[str, Any]] = meta.get("steps", [])
    concept = meta.get("concept_brief") or {}
    original = thread.get("original_problem", "")

    if not (0 <= step_index < len(steps)):
        return {"ok": False, "error": "Step index out of range."}

    st = steps[step_index]
    prev_st = steps[step_index - 1] if step_index > 0 else None

    if build_failover_chain(settings, advance_rotation=False):
        prompt = (
            f"Original Problem: {original}\n"
            f"Previous Step: {prev_st['title'] + ' -> ' + prev_st.get('latex','') if prev_st else 'Problem Statement'}\n"
            f"Target Step {step_index + 1}: {st['title']} (Formula/Result: {st.get('latex','')})\n\n"
            "Explain in 3 concise bullet points (Zero-Prior-Knowledge style, no baby talk):\n"
            "1. Which exact mathematical property/rule justifies this move.\n"
            "2. Why we perform it right now (how it gets us closer to isolating the answer).\n"
            "3. A quick mental or numerical check proving nothing changed value illegally."
        )
        ans, winner, _, _ = invoke_with_failover(prompt, settings, temperature=0.25)
        if ans and winner != "builtin":
            return {"ok": True, "step_number": step_index + 1, "explanation": ans, "provider": winner}

    tool = st.get("tool_used") or concept.get("concept_name", "Equivalence Preservation")
    why_base = st.get("why_detail") or st.get("explanation", "")
    prev_note = (
        f"Building directly on **Step {step_index}** (`{prev_st['title']}`), this step transforms the expression one stage closer to our target."
        if prev_st
        else f"Starting directly from `{original}`, this establishes a clean canonical structure so rules apply without sign or grouping errors."
    )
    return {
        "ok": True,
        "step_number": step_index + 1,
        "provider": "builtin",
        "explanation": (
            f"- **Rule / Property Applied:** *{tool}*\n"
            f"- **Why right here:** {prev_note} {why_base}\n"
            f"- **Equivalence Guarantee:** Every operation performed here is reversible—plugging a test value into the expression before and after this step yields the exact same output."
        ),
    }


def check_student_rough_work(
    thread: Dict[str, Any],
    work_text: str,
    image_data_url: str,
    settings: Dict[str, str],
) -> Dict[str, Any]:
    """Analyze a student's rough work (text lines and/or photo) to pinpoint the exact first mistake."""
    from app.math_engine import parse_expr, safe_eval_real

    original = thread.get("original_problem", "")
    meta = json.loads(thread.get("metadata_json") or "{}")
    true_latex = meta.get("final_answer_latex", "")
    steps = meta.get("steps", [])

    extracted_from_photo = ""
    if image_data_url:
        scan_res = scan_math_image(image_data_url, source_kind="rough_work", settings=settings)
        extracted_from_photo = (scan_res.get("extracted_math") or "").strip()

    combined_work = "\n".join(x for x in [work_text.strip(), extracted_from_photo] if x).strip()
    if not combined_work:
        return {
            "ok": False,
            "error": "Please type/paste your rough work lines (or upload a clear photo with a Vision key configured) so I can check your steps.",
        }

    # 1. Multi-Provider Free AI Rough Work Checker (when configured)
    if build_failover_chain(settings, advance_rotation=False):
        prompt = (
            f"Original Math Problem: {original}\n"
            f"Verified Correct Final Answer: {true_latex}\n"
            f"Student's Rough Work:\n{combined_work}\n\n"
            "Act as a supportive, eagle-eyed math tutor checking the student's rough work line by line:\n"
            "1. State clearly whether their final result is Correct or where the EXACT first mistake occurred (quote the exact line!).\n"
            "2. Explain WHY that specific move had an error (e.g., sign flip, distribution slip, derivative/integral rule error).\n"
            "3. Show the corrected line in LaTeX ($...$) so they can finish solving cleanly."
        )
        ans, winner, _, _ = invoke_with_failover(prompt, settings, temperature=0.2)
        if ans and winner != "builtin":
            return {
                "ok": True,
                "status": "checked",
                "extracted_work": combined_work,
                "feedback": ans,
                "provider": winner,
            }

    return _offline_rough_work_check(original, combined_work, true_latex)


# ---------------------------------------------------------------------------
# Deterministic offline rough-work checker (solution-set comparison, no AI key required)
# ---------------------------------------------------------------------------

_LEADING_VERBS = re.compile(
    r"^(?:please\s+)?(?:solve|find|calculate|compute|evaluate|determine)\s+(?:for\s+[a-z]\s*:\s*)?", re.I
)


def _real_roots_1var(expr, var: str, lo: float = -30.0, hi: float = 30.0, n: int = 1500) -> Tuple[List[float], bool]:
    """Find real roots of expr(var)=0 on [lo, hi]. Returns (roots, is_identity)."""
    xs = [lo + (hi - lo) * i / n for i in range(n + 1)]
    ys = [safe_eval_real(expr, {var: x}) for x in xs]
    finite = [y for y in ys if y is not None]
    if finite and all(abs(y) < 1e-9 for y in finite):
        return [], True  # 0 = 0 style identity

    roots: List[float] = []

    def add(r: float) -> None:
        if all(abs(r - q) > 1e-3 for q in roots):
            roots.append(r)

    for i in range(len(xs)):
        y = ys[i]
        if y is not None and abs(y) < 1e-9:
            add(xs[i])
            continue
        if i == 0:
            continue
        y0 = ys[i - 1]
        if y is not None and y0 is not None and y0 * y < 0 and abs(y0 - y) < 1e4:
            a, b, fa = xs[i - 1], xs[i], y0
            for _ in range(70):
                m = (a + b) / 2
                fm = safe_eval_real(expr, {var: m})
                if fm is None:
                    break
                if fa * fm <= 0:
                    b = m
                else:
                    a, fa = m, fm
            m = (a + b) / 2
            fm = safe_eval_real(expr, {var: m})
            if fm is not None and abs(fm) < 1e-5:  # reject poles / discontinuities
                add(m)
        # Double roots: |f| has a tiny local minimum without a sign change
        if 2 <= i and ys[i - 2] is not None and ys[i - 1] is not None and y is not None:
            a2, a1, a0 = abs(ys[i - 2]), abs(ys[i - 1]), abs(y)
            if a1 < a2 and a1 < a0 and a1 < 1e-2:
                a, b = xs[i - 2], xs[i]
                for _ in range(80):
                    m1, m2 = a + (b - a) / 3, b - (b - a) / 3
                    f1, f2 = safe_eval_real(expr, {var: m1}), safe_eval_real(expr, {var: m2})
                    if f1 is None or f2 is None:
                        break
                    if abs(f1) < abs(f2):
                        b = m2
                    else:
                        a = m1
                m = (a + b) / 2
                fm = safe_eval_real(expr, {var: m})
                if fm is not None and abs(fm) < 1e-7:
                    add(m)
    return sorted(roots), False


def _fmt_set(vals: List[float]) -> str:
    return "{" + ", ".join(fmt_num_plain(round(v, 4)) for v in vals) + "}" if vals else "{ } (none)"


def _same_set(a: List[float], b: List[float]) -> bool:
    return len(a) == len(b) and all(any(abs(x - y) < 2e-3 for y in b) for x in a)


def _subset(a: List[float], b: List[float]) -> bool:
    return all(any(abs(x - y) < 2e-3 for y in b) for x in a)


def _equation_to_expr(eq_text: str):
    lhs, rhs = eq_text.split("=", 1)
    return parse_expr(f"({lhs}) - ({rhs})")


def _offline_rough_work_check(original: str, work: str, true_latex: str) -> Dict[str, Any]:
    """Compare each line's real solution set with the original problem's solution set."""
    lines = [ln.strip() for ln in re.split(r"[\r\n]+", work) if ln.strip()]
    ref_ref = f"\n\n**Verified Target Answer:** ${true_latex}$" if true_latex else ""

    def unverified(reason: str) -> Dict[str, Any]:
        return {
            "ok": True,
            "status": "unverified",
            "extracted_work": work,
            "feedback": (
                "### ℹ️ Offline check could not verify this work\n\n"
                f"{reason}\n\nTip: add a free Gemini, Groq, or OpenRouter key in **Admin Console → AI Engine & Free Keys** "
                "for line-by-line checking of any topic." + ref_ref
            ),
            "provider": "builtin",
        }

    problem = _LEADING_VERBS.sub("", original.strip())
    if "=" not in problem:
        return unverified("The offline checker verifies equations (e.g. `x^2 - 5x + 6 = 0`). This problem is not a single equation.")
    try:
        orig_expr = _equation_to_expr(problem)
    except Exception:
        return unverified("I could not parse the original equation.")
    vars_o = sorted(orig_expr.vars())
    if len(vars_o) != 1:
        return unverified("The offline checker supports equations in exactly one variable.")
    var = vars_o[0]
    true_roots, orig_identity = _real_roots_1var(orig_expr, var)
    if orig_identity or not true_roots:
        return unverified("The original equation has no real solutions to compare against (or is an identity).")

    reports: List[str] = []
    first_mistake: Optional[str] = None
    last_union: Optional[List[float]] = None

    for idx, raw_ln in enumerate(lines, 1):
        ln = re.sub(r"^(?:step\s*\d+\s*[:.)\-]\s*|\d+\s*[.)]\s+)", "", raw_ln, flags=re.I).strip().rstrip(".,;")
        ln = ln.replace("⇒", "").replace("=>", "").replace("→", "").strip()
        alts = [a.strip() for a in re.split(r"\s+or\s+|\s+and\s+|,\s*(?=[A-Za-z]\s*=)", ln, flags=re.I) if a.strip()]
        if not alts or any("=" not in a for a in alts):
            reports.append(f"- **Line {idx}** (`{ln}`): not an equation — skipped.")
            continue
        union: List[float] = []
        identity_line = False
        try:
            for a in alts:
                expr = _equation_to_expr(a)
                if set(expr.vars()) - {var}:
                    raise ValueError("other variable")
                r, ident = _real_roots_1var(expr, var)
                identity_line = identity_line or ident
                for v in r:
                    if all(abs(v - u) > 1e-3 for u in union):
                        union.append(v)
        except Exception:
            reports.append(f"- **Line {idx}** (`{ln}`): could not be parsed in `{var}` — skipped.")
            continue

        if identity_line:
            reports.append(f"- **Line {idx}** (`{ln}`): ✓ always true (keeps every solution).")
            continue
        union.sort()
        last_union = union
        if _same_set(union, true_roots):
            reports.append(f"- **Line {idx}** (`{ln}`): ✓ equivalent — solutions {_fmt_set(union)} match the original.")
        elif union and _subset(union, true_roots):
            reports.append(
                f"- **Line {idx}** (`{ln}`): ✓ valid — a correct case/branch with solutions {_fmt_set(union)} "
                f"(full set is {_fmt_set(true_roots)})."
            )
        else:
            extra = [u for u in union if not any(abs(u - t) < 2e-3 for t in true_roots)]
            lost = [t for t in true_roots if not any(abs(t - u) < 2e-3 for u in union)]
            detail = []
            if extra:
                detail.append(f"it introduces wrong solution(s) {_fmt_set(extra)}")
            if lost and not union:
                detail.append("it has no real solutions, so every true solution was lost")
            elif lost and extra:
                detail.append(f"and it loses true solution(s) {_fmt_set(lost)}")
            reports.append(
                f"- **Line {idx}** (`{ln}`): ⚠️ **First mistake detected here!** Compared with the original, "
                + "; ".join(detail or ["its solutions differ from the original"])
                + ". Re-check signs, distribution, or factoring in the step that produced this line."
            )
            if first_mistake is None:
                first_mistake = f"Mistake found on Line {idx}: `{ln}`"

    if first_mistake:
        status, head = "mistake_found", f"### 🔍 Rough Work Diagnosis: {first_mistake}\n\n"
    elif last_union is not None and not _same_set(last_union, true_roots) and _subset(last_union, true_roots):
        missing = [t for t in true_roots if not any(abs(t - u) < 2e-3 for u in last_union)]
        status = "incomplete"
        head = f"### ⚠️ Your steps are valid, but the work is incomplete — missing solution(s) {_fmt_set(missing)}\n\n"
    else:
        status, head = "consistent", "### ✅ Rough Work Check: every line is consistent with the original equation!\n\n"
    return {
        "ok": True,
        "status": status,
        "extracted_work": work,
        "feedback": head + "\n".join(reports) + ref_ref,
        "provider": "builtin",
    }
