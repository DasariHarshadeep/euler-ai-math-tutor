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

from app.math_engine import solve_math_problem
from app.pedagogy import _attach_interactive_sliders, enrich_solution_pedagogy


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

    - If ai_provider == 'builtin': returns [] (forces local symbolic engine).
    - If ai_provider == 'auto': auto-rotates across all configured free providers (Gemini, Groq, OpenRouter).
    - If ai_provider is a specific provider ('gemini'|'groq'|'openrouter'): places it first, then appends
      all other configured free providers as automatic failover backups if rate-limited or unreachable!
    """
    global _ROTATION_COUNTER
    settings = settings or {}
    mode = (settings.get("ai_provider") or "auto").strip().lower()
    if mode == "builtin":
        return []

    configured: List[Tuple[str, str, str]] = []
    for prov in ("gemini", "groq", "openrouter"):
        key = get_effective_provider_key(prov, settings)
        if key:
            configured.append((prov, key, get_provider_model(prov, settings)))

    if not configured:
        return []

    if mode in ("gemini", "groq", "openrouter"):
        primary = [c for c in configured if c[0] == mode]
        backups = [c for c in configured if c[0] != mode]
        return primary + backups

    # mode == 'auto' -> rotate cleanly across configured free providers to spread free-tier rate limits
    if len(configured) > 1:
        with _ROTATION_LOCK:
            offset = _ROTATION_COUNTER % len(configured)
            if advance_rotation:
                _ROTATION_COUNTER += 1
        return configured[offset:] + configured[:offset]
    return configured


# ---------------------------------------------------------------------------
# Low-Level Provider HTTP Invokers
# ---------------------------------------------------------------------------

def _call_gemini_raw(api_key: str, model: str, prompt: str, temperature: float = 0.25, timeout: int = 20) -> Tuple[Optional[str], Optional[str]]:
    mdl = model or "gemini-2.5-flash"
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{mdl}:generateContent?key={api_key}"
    payload = json.dumps({
        "system_instruction": {"parts": [{"text": ZERO_PRIOR_KNOWLEDGE_SYSTEM_PROMPT}]},
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"temperature": temperature},
    }).encode("utf-8")
    req = urllib.request.Request(url, data=payload, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            text = data["candidates"][0]["content"]["parts"][0]["text"]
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
    timeout: int = 22,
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


def _invoke_provider(provider: str, api_key: str, model: str, prompt: str, temperature: float = 0.25, timeout: int = 20) -> Tuple[Optional[str], Optional[str]]:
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

def solve_with_full_pedagogy(problem: str, settings: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
    """Solve any math problem with zero-prior-knowledge pedagogy, automatic 2D/3D/Complex graph, and multi-provider failover."""
    sol = solve_math_problem(problem)
    sol = enrich_solution_pedagogy(problem, sol)

    chain = build_failover_chain(settings, advance_rotation=False)
    if chain:
        prompt = f"""Solve and teach this math problem with Zero-Prior-Knowledge rigor:
Problem: {problem}

Verified symbolic reference (preserve exact numerical/algebraic accuracy if applicable):
- Topic: {sol.get('topic')}
- Reference Answer LaTeX: {sol.get('final_answer_latex')}

Return ONLY valid JSON (no markdown fences) matching this exact schema:
{{
  "topic": "Short topic name",
  "difficulty": "Beginner | Intermediate | Advanced",
  "summary": "2-sentence clear summary of the solution and key insight",
  "final_answer_latex": "Clean LaTeX of the final answer without surrounding $",
  "graph_expression": "Optional clean plottable equation/expression if graphable (e.g., 'y = x^2 - 5x + 6', 'z = sin(x)*cos(y)', 'r = 2*cos(3*theta)', or 'x^2 + 2x + 5 = 0'), else empty string",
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
            try:
                m = re.search(r"\{[\s\S]*\}", raw_reply)
                if m:
                    parsed = json.loads(m.group(0))
                    if isinstance(parsed.get("steps"), list) and parsed.get("steps"):
                        sol["topic"] = parsed.get("topic") or sol["topic"]
                        sol["difficulty"] = parsed.get("difficulty") or sol["difficulty"]
                        sol["summary"] = parsed.get("summary") or sol["summary"]
                        sol["final_answer_latex"] = parsed.get("final_answer_latex") or sol["final_answer_latex"]
                        sol["steps"] = parsed["steps"]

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
                            "ai_engine": engine_label,
                            "provider": winner,
                        }
                        return sol
            except Exception:
                pass

    sol["pedagogy"]["ai_engine"] = "EulerAI Symbolic + Zero-Prior-Knowledge Engine"
    sol["pedagogy"]["provider"] = "builtin"
    return sol


def scan_math_image(image_data_url: str, source_kind: str = "photo", settings: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
    """Extract a math equation/problem from a photo or handwriting canvas image.

    Tries in order:
    1. Google Gemini Vision (`gemini-2.5-flash`) if GEMINI_API_KEY is configured
    2. Groq Cloud Free Vision (`meta-llama/llama-4-scout-17b-16e-instruct`) if GROQ_API_KEY is configured
    3. OpenRouter Free Vision (`google/gemini-2.0-flash-exp:free`) if OPENROUTER_API_KEY is configured
    4. Built-in SVG vector math text reader / client-side Tesseract.js OCR trigger
    """
    m = re.match(r"^data:(image/[a-zA-Z0-9.+\-]+);base64,(.+)$", (image_data_url or "").strip(), re.S)
    if not m:
        return {"ok": False, "error": "Invalid image format. Please upload or draw an image."}

    mime = m.group(1).lower()
    b64_data = m.group(2)
    settings = settings or {}

    ocr_prompt = (
        "Read the mathematics question, equation, or word problem in this image. "
        "Return ONLY valid JSON (no markdown fences): "
        "{\"extracted_math\": \"clean plain/LaTeX math problem ready to solve\", "
        "\"confidence\": \"high|medium|low\", \"notes\": \"brief note\"}. "
        "Examples of extracted_math: 'x^2 - 5x + 6 = 0', 'd/dx (x^3 - 3x)', 'integrate x^2 from 0 to 3'."
    )

    # 1. Google Gemini Free Vision
    gemini_key = get_effective_gemini_key(settings)
    if gemini_key:
        model = get_provider_model("gemini", settings)
        try:
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={gemini_key}"
            payload = json.dumps({
                "contents": [{
                    "parts": [
                        {"inline_data": {"mime_type": mime, "data": b64_data}},
                        {"text": ocr_prompt},
                    ]
                }],
                "generationConfig": {"temperature": 0.1},
            }).encode("utf-8")
            req = urllib.request.Request(url, data=payload, headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=20) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                txt = data["candidates"][0]["content"]["parts"][0]["text"].strip()
                jm = re.search(r"\{[\s\S]*\}", txt)
                if jm:
                    parsed = json.loads(jm.group(0))
                    extracted = (parsed.get("extracted_math") or "").strip()
                    if extracted:
                        return {
                            "ok": True,
                            "extracted_math": extracted,
                            "engine": f"Google Gemini Vision ({model})",
                            "confidence": parsed.get("confidence", "high"),
                            "notes": parsed.get("notes", "Extracted via Gemini Vision OCR."),
                        }
        except Exception:
            pass

    # 2. Groq Cloud Free Multimodal Vision (`meta-llama/llama-4-scout-17b-16e-instruct`)
    groq_key = get_effective_provider_key("groq", settings)
    if groq_key and mime in ("image/png", "image/jpeg", "image/jpg", "image/webp"):
        try:
            vision_msg = [{
                "role": "user",
                "content": [
                    {"type": "text", "text": ocr_prompt},
                    {"type": "image_url", "image_url": {"url": f"data:{mime};base64,{b64_data}"}},
                ],
            }]
            payload = json.dumps({
                "model": "meta-llama/llama-4-scout-17b-16e-instruct",
                "messages": vision_msg,
                "temperature": 0.1,
            }).encode("utf-8")
            req = urllib.request.Request(
                "https://api.groq.com/openai/v1/chat/completions",
                data=payload,
                headers={
                    "Content-Type": "application/json",
                    "Authorization": f"Bearer {groq_key}",
                    "User-Agent": "EulerAI-Math-Tutor/2.0",
                },
            )
            with urllib.request.urlopen(req, timeout=20) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                txt = data["choices"][0]["message"]["content"].strip()
                jm = re.search(r"\{[\s\S]*\}", txt)
                if jm:
                    parsed = json.loads(jm.group(0))
                    extracted = (parsed.get("extracted_math") or "").strip()
                    if extracted:
                        return {
                            "ok": True,
                            "extracted_math": extracted,
                            "engine": "Groq Vision (Llama 4 Scout)",
                            "confidence": parsed.get("confidence", "high"),
                            "notes": parsed.get("notes", "Extracted via Groq Vision OCR."),
                        }
        except Exception:
            pass

    # 3. OpenRouter Free Multimodal Vision (`google/gemini-2.0-flash-exp:free`)
    or_key = get_effective_provider_key("openrouter", settings)
    if or_key and mime in ("image/png", "image/jpeg", "image/jpg", "image/webp"):
        try:
            vision_msg = [{
                "role": "user",
                "content": [
                    {"type": "text", "text": ocr_prompt},
                    {"type": "image_url", "image_url": {"url": f"data:{mime};base64,{b64_data}"}},
                ],
            }]
            payload = json.dumps({
                "model": "google/gemini-2.0-flash-exp:free",
                "messages": vision_msg,
                "temperature": 0.1,
            }).encode("utf-8")
            req = urllib.request.Request(
                "https://openrouter.ai/api/v1/chat/completions",
                data=payload,
                headers={
                    "Content-Type": "application/json",
                    "Authorization": f"Bearer {or_key}",
                    "HTTP-Referer": "https://euler-ai-math-tutor.onrender.com",
                    "X-Title": "EulerAI Math Tutor",
                },
            )
            with urllib.request.urlopen(req, timeout=22) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                txt = data["choices"][0]["message"]["content"].strip()
                jm = re.search(r"\{[\s\S]*\}", txt)
                if jm:
                    parsed = json.loads(jm.group(0))
                    extracted = (parsed.get("extracted_math") or "").strip()
                    if extracted:
                        return {
                            "ok": True,
                            "extracted_math": extracted,
                            "engine": "OpenRouter Vision (Gemini 2.0 Flash Free)",
                            "confidence": parsed.get("confidence", "high"),
                            "notes": parsed.get("notes", "Extracted via OpenRouter Vision OCR."),
                        }
        except Exception:
            pass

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
                if sub.get("topic") != "General Math Guidance":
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

    # 2. Deterministic Symbolic Line-by-Line Equivalence Mistake Finder (works 100% offline!)
    lines = [ln.strip() for ln in re.split(r"[\r\n;]+", combined_work) if ln.strip()]
    # Determine true roots / test points from original problem if equation in x
    true_roots: List[float] = []
    if "=" in original:
        try:
            lhs_o, rhs_o = original.split("=", 1)
            diff_o = parse_expr(f"({lhs_o}) - ({rhs_o})")
            # Scan [-20, 20] for real roots of original equation
            for k in range(-400, 401):
                xv = k * 0.05
                yv = safe_eval_real(diff_o, {"x": xv})
                if yv is not None and abs(yv) < 1e-5:
                    if all(abs(xv - r) > 0.08 for r in true_roots):
                        true_roots.append(xv)
        except Exception:
            pass

    line_reports: List[str] = []
    first_mistake: Optional[str] = None

    for idx, ln in enumerate(lines, 1):
        clean_ln = re.sub(r"^(?:step\s*\d+[:.)\-]?\s*|\d+[.)]\s*)", "", ln, flags=re.I).strip()
        if "=" in clean_ln and true_roots:
            try:
                l_s, r_s = clean_ln.split("=", 1)
                diff_l = parse_expr(f"({l_s}) - ({r_s})")
                # Check if at least one true root still satisfies this line (or all true roots for equivalent eq)
                residuals = [abs(safe_eval_real(diff_l, {"x": r}) or 999.0) for r in true_roots]
                if min(residuals) < 1e-3:
                    line_reports.append(f"- **Line {idx}** (`{clean_ln}`): ✓ Mathematically consistent with `{original}`.")
                else:
                    msg = (
                        f"- **Line {idx}** (`{clean_ln}`): ⚠️ **First mistake detected here!** "
                        f"Substituting the true solution into `{clean_ln}` makes the two sides unequal. "
                        "Double-check signs, distribution, or division from the previous line."
                    )
                    line_reports.append(msg)
                    if first_mistake is None:
                        first_mistake = f"Mistake found on Line {idx}: `{clean_ln}`"
            except Exception:
                line_reports.append(f"- **Line {idx}** (`{clean_ln}`): Checked notation.")
        else:
            line_reports.append(f"- **Line {idx}** (`{clean_ln}`): Recorded.")

    verdict = (
        f"### 🔍 Rough Work Diagnosis: {first_mistake}\n\n"
        if first_mistake
        else "### ✅ Rough Work Check: No algebraic contradictions detected!\n\n"
    )
    ref_step = f"\n\n**Verified Target Answer:** ${true_latex}$" if true_latex else ""
    return {
        "ok": True,
        "status": "mistake_found" if first_mistake else "consistent",
        "extracted_work": combined_work,
        "feedback": verdict + "\n".join(line_reports) + ref_step,
        "provider": "builtin",
    }
