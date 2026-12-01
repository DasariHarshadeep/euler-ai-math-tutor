"""Conversational AI Math Tutor engine with Zero-Prior-Knowledge Pedagogy & 3 Free AI Providers.

Supported 100% Free AI Providers (editable live in Admin Console OR via env vars):
1. Google Gemini Free API (`gemini-2.5-flash` via Google AI Studio)
2. Groq Cloud Free API (`llama-3.3-70b-versatile` / `deepseek-r1-distill-llama-70b`)
3. OpenRouter Free Models API (`deepseek/deepseek-r1:free` / `qwen/qwen-2.5-math-72b-instruct`)
4. Built-in Symbolic + Zero-Prior-Knowledge Fallback (always works out of the box with no key)
"""
import json
import os
import re
import urllib.request
from typing import Any, Dict, List, Optional, Tuple

from app.pedagogy import enrich_solution_pedagogy
from app.math_engine import solve_math_problem


ZERO_PRIOR_KNOWLEDGE_SYSTEM_PROMPT = """You are EulerAI, an extraordinary human math tutor who teaches with a "Zero-Prior-Knowledge" Deep Concept philosophy.
CRITICAL PEDAGOGICAL RULES:
1. Teach as if the learner is encountering THIS specific chapter, formula, or theorem for the very first time—WITHOUT condescending "1+1=2" baby talk. Be respectful, rigorous, and crystal clear.
2. EXPLAIN EVERY FORMULA & THEOREM FIRST: Before applying any rule (quadratic formula, chain rule, integration by parts, De Moivre's theorem, matrix determinant, etc.), state WHAT the formula is in plain English, WHY we choose it for this exact problem, and WHAT every letter/symbol inside the formula represents.
3. NO SKIPPED ALGEBRAIC STEPS: Never jump from Step A to Step B by writing "simplify", "clearly", or "by inspection." Explicitly show the intermediate substitution, algebraic transition, and geometric/logical reason.
4. Always wrap mathematical expressions in LaTeX ($...$ inline, $$...$$ display)."""


PROVIDER_DEFAULTS = {
    "gemini": "gemini-2.5-flash",
    "groq": "llama-3.3-70b-versatile",
    "openrouter": "deepseek/deepseek-r1:free",
    "openai": "gpt-4o-mini",
}


def get_effective_provider_key(provider: str, settings: Optional[Dict[str, str]] = None) -> str:
    """Return active API key for gemini, groq, openrouter, or openai from Admin Settings or env var."""
    settings = settings or {}
    key_map = {
        "gemini": ("gemini_api_key", "GEMINI_API_KEY"),
        "groq": ("groq_api_key", "GROQ_API_KEY"),
        "openrouter": ("openrouter_api_key", "OPENROUTER_API_KEY"),
        "openai": ("openai_api_key", "OPENAI_API_KEY"),
    }
    db_field, env_name = key_map.get(provider, ("", ""))
    if db_field:
        val = (settings.get(db_field) or "").strip()
        if val:
            return val
    if env_name:
        return os.environ.get(env_name, "").strip()
    return ""


def get_effective_gemini_key(settings: Optional[Dict[str, str]] = None) -> str:
    return get_effective_provider_key("gemini", settings)


def mask_api_key(key: str) -> str:
    k = (key or "").strip()
    if not k:
        return ""
    if len(k) <= 10:
        return "••••••"
    return f"{k[:6]}••••••••{k[-4:]}"


def _resolve_active_llm(settings: Optional[Dict[str, str]] = None) -> Tuple[str, str, str]:
    """Resolve (provider, api_key, model) honoring explicit selection or first configured free provider."""
    settings = settings or {}
    preferred = (settings.get("ai_provider") or "builtin").strip().lower()
    configured_model = (settings.get("ai_model") or "").strip()

    if preferred in ("gemini", "groq", "openrouter", "openai"):
        k = get_effective_provider_key(preferred, settings)
        if k:
            return preferred, k, configured_model or PROVIDER_DEFAULTS[preferred]

    # Auto-fallback to any configured free provider if preferred key missing and not explicitly builtin
    if preferred != "builtin":
        for prov in ("gemini", "groq", "openrouter"):
            k = get_effective_provider_key(prov, settings)
            if k:
                return prov, k, PROVIDER_DEFAULTS[prov]

    return "builtin", "", ""


def _call_gemini_text(api_key: str, model: str, prompt: str, temperature: float = 0.25, timeout: int = 20) -> Optional[str]:
    if not api_key:
        return None
    try:
        mdl = model or "gemini-2.5-flash"
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{mdl}:generateContent?key={api_key}"
        payload = json.dumps({
            "system_instruction": {"parts": [{"text": ZERO_PRIOR_KNOWLEDGE_SYSTEM_PROMPT}]},
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {"temperature": temperature},
        }).encode("utf-8")
        req = urllib.request.Request(url, data=payload, headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            return data["candidates"][0]["content"]["parts"][0]["text"]
    except Exception:
        return None


def _call_openai_compat(
    base_url: str,
    api_key: str,
    model: str,
    messages: List[Dict[str, str]],
    extra_headers: Optional[Dict[str, str]] = None,
    temperature: float = 0.25,
    timeout: int = 22,
) -> Optional[str]:
    """Call Groq, OpenRouter, or OpenAI chat completions endpoint."""
    if not api_key:
        return None
    try:
        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key}",
            "User-Agent": "EulerAI-Math-Tutor/2.0",
        }
        if extra_headers:
            headers.update(extra_headers)
        payload = json.dumps({
            "model": model,
            "messages": messages,
            "temperature": temperature,
        }).encode("utf-8")
        req = urllib.request.Request(base_url, data=payload, headers=headers)
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            content = data["choices"][0]["message"]["content"]
            # Strip <think>...</think> blocks from DeepSeek R1 reasoning models cleanly
            content = re.sub(r"<think>[\s\S]*?</think>", "", content).strip()
            return content
    except Exception:
        return None


def _call_active_llm(provider: str, api_key: str, model: str, user_prompt: str, history: Optional[List[Dict[str, str]]] = None, temperature: float = 0.25) -> Optional[str]:
    if provider == "gemini":
        return _call_gemini_text(api_key, model, user_prompt, temperature=temperature)

    msgs: List[Dict[str, str]] = [{"role": "system", "content": ZERO_PRIOR_KNOWLEDGE_SYSTEM_PROMPT}]
    if history:
        msgs.extend(history)
    msgs.append({"role": "user", "content": user_prompt})

    if provider == "groq":
        return _call_openai_compat(
            "https://api.groq.com/openai/v1/chat/completions",
            api_key,
            model or "llama-3.3-70b-versatile",
            msgs,
            temperature=temperature,
        )
    if provider == "openrouter":
        return _call_openai_compat(
            "https://openrouter.ai/api/v1/chat/completions",
            api_key,
            model or "deepseek/deepseek-r1:free",
            msgs,
            extra_headers={"HTTP-Referer": "https://euler-ai-math-tutor.onrender.com", "X-Title": "EulerAI Math Tutor"},
            temperature=temperature,
        )
    if provider == "openai":
        return _call_openai_compat(
            "https://api.openai.com/v1/chat/completions",
            api_key,
            model or "gpt-4o-mini",
            msgs,
            temperature=temperature,
        )
    return None


def solve_with_full_pedagogy(problem: str, settings: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
    """Master solve pipeline: exact symbolic/graph math engine + zero-prior-knowledge pedagogy + live Gemini/Groq/OpenRouter AI."""
    sol = solve_math_problem(problem)
    sol = enrich_solution_pedagogy(problem, sol)

    provider, api_key, model = _resolve_active_llm(settings)
    if provider != "builtin" and api_key:
        prompt = f"""Solve and teach this math problem with Zero-Prior-Knowledge rigor:
Problem: {problem}

Verified symbolic reference (preserve exact numerical/algebraic accuracy):
- Topic: {sol.get('topic')}
- Reference Answer LaTeX: {sol.get('final_answer_latex')}

Return ONLY valid JSON (no markdown fences) with this exact structure:
{{
  "topic": "Short topic name",
  "difficulty": "Beginner | Intermediate | Advanced",
  "summary": "2-sentence clear summary of the solution and key insight",
  "final_answer_latex": "Clean LaTeX of the final answer without surrounding $",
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
        raw_reply = _call_active_llm(provider, api_key, model, prompt, temperature=0.2)
        if raw_reply:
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
                        label_map = {"gemini": "Google Gemini", "groq": "Groq Cloud", "openrouter": "OpenRouter", "openai": "OpenAI"}
                        sol["pedagogy"] = {
                            "concept_brief": parsed.get("concept_brief") or sol["pedagogy"]["concept_brief"],
                            "exam_steps": parsed.get("exam_steps") or sol["pedagogy"]["exam_steps"],
                            "hints": parsed.get("hints") or sol["pedagogy"]["hints"],
                            "ai_engine": f"{label_map.get(provider, provider)} ({model})",
                        }
                        return sol
            except Exception:
                pass

    sol["pedagogy"]["ai_engine"] = "EulerAI Symbolic + Zero-Prior-Knowledge Engine"
    return sol


def scan_math_image(image_data_url: str, source_kind: str = "photo", settings: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
    """Extract a math equation/problem from a photo or handwriting canvas image (Gemini Vision + local fallback)."""
    m = re.match(r"^data:(image/[a-zA-Z0-9.+\-]+);base64,(.+)$", (image_data_url or "").strip(), re.S)
    if not m:
        return {"ok": False, "error": "Invalid image format. Please upload or draw an image."}

    mime = m.group(1).lower()
    b64_data = m.group(2)
    settings = settings or {}
    gemini_key = get_effective_gemini_key(settings)
    model = settings.get("ai_model", "gemini-2.5-flash") if settings.get("ai_provider") == "gemini" else "gemini-2.5-flash"

    # 1. Real Gemini Vision OCR when Google Gemini Free API Key is configured
    if gemini_key:
        try:
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={gemini_key}"
            prompt = (
                "Read the handwritten or printed mathematics question/equation in this image. "
                "Return ONLY valid JSON: {\"extracted_math\": \"clean plain/LaTeX math problem ready to solve\", "
                "\"confidence\": \"high|medium|low\", \"notes\": \"brief note if anything was ambiguous\"}. "
                "Convert fractions, integrals, derivatives, powers, and word problems cleanly."
            )
            payload = json.dumps({
                "contents": [{
                    "parts": [
                        {"inline_data": {"mime_type": mime, "data": b64_data}},
                        {"text": prompt},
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
                            "engine": f"Gemini Vision ({model})",
                            "confidence": parsed.get("confidence", "high"),
                            "notes": parsed.get("notes", "Extracted via Gemini Vision OCR."),
                        }
        except Exception:
            pass

    # 2. Local SVG text extraction fallback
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

    # 3. Offline / No-Key Guided Fallback
    return {
        "ok": True,
        "extracted_math": "",
        "needs_confirmation": True,
        "engine": "Offline Guided Scanner",
        "confidence": "manual_confirm",
        "notes": (
            "Image captured! Paste a 100% free Google Gemini API key in Admin Console → App Settings "
            "to unlock automatic photo/handwriting OCR, or type/verify your equation below and click 'Insert & Solve Now'."
        ),
    }


def generate_followup_reply(
    thread: Dict[str, Any],
    history: List[Dict[str, Any]],
    user_message: str,
    settings: Dict[str, str],
) -> Dict[str, Any]:
    """Generate a context-aware Zero-Prior-Knowledge tutor response for a follow-up question."""
    msg = (user_message or "").strip()
    low = msg.lower()
    meta = json.loads(thread.get("metadata_json") or "{}")
    steps: List[Dict[str, Any]] = meta.get("steps", [])
    concept = meta.get("concept_brief") or {}
    final_latex = meta.get("final_answer_latex", "")
    alt_method = meta.get("alt_method", "")
    topic = thread.get("topic", "Mathematics")
    original = thread.get("original_problem", "")

    # 1. Active Free LLM Provider (Gemini / Groq / OpenRouter) if configured
    provider, api_key, model = _resolve_active_llm(settings)
    if provider != "builtin" and api_key:
        convo_text = "\n".join(f"{m['sender'].upper()}: {m['content']}" for m in history[-8:])
        prompt = (
            f"Original Problem: {original}\nTopic: {topic}\n"
            f"Conversation so far:\n{convo_text}\n"
            f"Student follow-up doubt: {msg}\n\n"
            "Explain clearly with Zero-Prior-Knowledge rigor (name every rule/symbol, show exact intermediate algebra, no baby talk)."
        )
        ans = _call_active_llm(provider, api_key, model, prompt, temperature=0.3)
        if ans:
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
                    "introduces $\\pm$; when the quantity inside is negative, $i = \\sqrt{-1}$ lifts the solution into the complex plane."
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
                "**Verification Habit:** Always substitute your final answer back into the original equation—matching LHS and RHS confirms correctness."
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
