"""Conversational AI Math Tutor engine with Zero-Prior-Knowledge Pedagogy & live Gemini API support.

Supports:
- Live GEMINI_API_KEY configured directly in Admin Console UI (app_settings) OR environment variable
- Zero-Prior-Knowledge Deep Concept tutoring (no condescending baby talk; names & explains every tool/symbol first)
- 3 Explanation Modes (Deep Concept Tutor, Exam Full-Marks Format, Hint-by-Hint Mode)
- Multimodal Gemini Vision OCR for "Scan Question to Solve" (photo upload or handwriting scratchpad canvas)
- Seamless deterministic symbolic fallback when no API key is configured or offline
"""
import json
import os
import re
import urllib.request
from typing import Any, Dict, List, Optional

from app.math_engine import solve_math_problem
from app.pedagogy import enrich_solution_pedagogy


ZERO_PRIOR_KNOWLEDGE_SYSTEM_PROMPT = """You are EulerAI, an extraordinary human math tutor who teaches with a "Zero-Prior-Knowledge" Deep Concept philosophy.
CRITICAL PEDAGOGICAL RULES:
1. Teach as if the learner is encountering THIS specific topic, rule, or theorem for the very first time—WITHOUT condescending "1+1=2" baby talk. Be respectful, intellectually rigorous, and crystal clear.
2. NAME & EXPLAIN EVERY TOOL BEFORE USING IT: Before applying any formula, identity, derivative rule, matrix theorem, or complex-number rule (e.g., completing the square, chain rule, De Moivre's theorem, integration by parts), first explain WHAT the rule is in plain English, WHY it applies to this exact problem, and WHAT every symbol in the formula represents.
3. SHOW THE "WHY" BEHIND EVERY STEP: Never jump from Step A to Step B by writing "simplify" or "by inspection." Explicitly show the intermediate algebraic substitution, geometric meaning, or logical transition so someone with zero background in that chapter follows 100% of the logic.
4. Always wrap mathematical expressions in LaTeX ($...$ inline, $$...$$ display)."""


def get_effective_gemini_key(settings: Optional[Dict[str, str]] = None) -> str:
    """Return GEMINI_API_KEY from Admin Settings first, falling back to environment variable."""
    if settings:
        db_key = (settings.get("gemini_api_key") or "").strip()
        if db_key:
            return db_key
    return os.environ.get("GEMINI_API_KEY", "").strip()


def mask_api_key(key: str) -> str:
    k = (key or "").strip()
    if not k:
        return ""
    if len(k) <= 10:
        return "••••••"
    return f"{k[:6]}••••••••{k[-4:]}"


def _call_gemini_text(api_key: str, model: str, prompt: str, temperature: float = 0.25, timeout: int = 18) -> Optional[str]:
    if not api_key:
        return None
    try:
        mdl = model or "gemini-2.0-flash"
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


def solve_with_full_pedagogy(problem: str, settings: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
    """Master solve pipeline: exact symbolic/graph math engine + zero-prior-knowledge pedagogy + optional live Gemini enrichment."""
    sol = solve_math_problem(problem)
    sol = enrich_solution_pedagogy(problem, sol)

    settings = settings or {}
    gemini_key = get_effective_gemini_key(settings)
    provider = settings.get("ai_provider", "builtin")
    model = settings.get("ai_model", "gemini-2.0-flash")

    # Enhance with real Gemini API whenever key is configured and provider is gemini (or problem hit general fallback)
    if gemini_key and (provider == "gemini" or sol.get("topic") == "General Math Guidance"):
        prompt = f"""Solve and teach this math problem:
Problem: {problem}

Verified symbolic reference (keep mathematical accuracy consistent with this if applicable):
- Topic: {sol.get('topic')}
- Reference Answer LaTeX: {sol.get('final_answer_latex')}

Return ONLY valid JSON (no markdown fences) with this exact structure:
{{
  "topic": "Short topic name",
  "difficulty": "Beginner | Intermediate | Advanced",
  "summary": "2-sentence clear summary of the solution and key insight",
  "final_answer_latex": "Clean LaTeX of the final answer without surrounding $",
  "concept_brief": {{
    "concept_name": "Name of main theorem/tool",
    "plain_english": "Plain-English explanation of what this rule is",
    "why_it_applies": "Why this exact rule fits this problem",
    "governing_formula": "LaTeX formula without $",
    "symbols_legend": [{{"symbol": "x", "meaning": "what x stands for"}}]
  }},
  "steps": [
    {{
      "title": "Actionable step title",
      "tool_used": "Named rule/property used here",
      "explanation": "Explicit intermediate substitution and logic",
      "why_detail": "Why we perform this move (geometric or algebraic intuition)",
      "latex": "LaTeX equation without $"
    }}
  ],
  "exam_steps": [
    {{"label": "Given | Formula | Step 1 | Final Answer", "text": "Concise formal exam text", "latex": "LaTeX without $"}}
  ],
  "hints": [
    {{"level": "Hint 1 — Recognize the Tool", "text": "Non-spoiler hint 1"}},
    {{"level": "Hint 2 — Initial Setup", "text": "Non-spoiler hint 2"}},
    {{"level": "Hint 3 — Key Transformation", "text": "Non-spoiler hint 3"}},
    {{"level": "Hint 4 — Check Your Answer", "text": "Non-spoiler verification hint"}}
  ]
}}"""
        raw_reply = _call_gemini_text(gemini_key, model, prompt, temperature=0.2, timeout=22)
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
                        sol["pedagogy"] = {
                            "concept_brief": parsed.get("concept_brief") or sol["pedagogy"]["concept_brief"],
                            "exam_steps": parsed.get("exam_steps") or sol["pedagogy"]["exam_steps"],
                            "hints": parsed.get("hints") or sol["pedagogy"]["hints"],
                            "ai_engine": f"Gemini ({model})",
                        }
                        return sol
            except Exception:
                pass

    sol["pedagogy"]["ai_engine"] = "EulerAI Symbolic + Zero-Prior-Knowledge Engine"
    return sol


def scan_math_image(image_data_url: str, source_kind: str = "photo", settings: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
    """Extract a math equation/problem from a photo or handwriting canvas image.

    Uses Gemini Vision multimodal API when GEMINI_API_KEY is configured, with smart local
    fallback (SVG text inspection / canvas confirmation) when offline.
    """
    m = re.match(r"^data:(image/[a-zA-Z0-9.+\-]+);base64,(.+)$", (image_data_url or "").strip(), re.S)
    if not m:
        return {"ok": False, "error": "Invalid image format. Please upload or draw an image."}

    mime = m.group(1).lower()
    b64_data = m.group(2)
    settings = settings or {}
    gemini_key = get_effective_gemini_key(settings)
    model = settings.get("ai_model", "gemini-2.0-flash")

    # 1. Real Gemini Vision OCR when GEMINI_API_KEY is available
    if gemini_key:
        try:
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{model or 'gemini-2.0-flash'}:generateContent?key={gemini_key}"
            prompt = (
                "Read the handwritten or printed mathematics question/equation in this image. "
                "Return ONLY valid JSON: {\"extracted_math\": \"clean plain/LaTeX math problem ready to solve\", "
                "\"confidence\": \"high|medium|low\", \"notes\": \"brief note if anything was ambiguous\"}. "
                "Convert fractions, integrals, derivatives, powers, and word problems cleanly (e.g. 'x^2 - 5x + 6 = 0' or 'd/dx (x^3 - 3x)')."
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

    # 2. Local SVG text extraction fallback (for vector math worksheets/diagrams)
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

    # 3. Offline / No-Key Graceful Guided Fallback
    return {
        "ok": True,
        "extracted_math": "",
        "needs_confirmation": True,
        "engine": "Offline Guided Scanner",
        "confidence": "manual_confirm",
        "notes": (
            "Your image was captured! To enable automatic handwritten/photo OCR, paste a free GEMINI_API_KEY "
            "in Admin Console → App Settings. Meanwhile, type or tap the symbols below to confirm the equation and click 'Insert & Solve'."
        ),
    }


def _try_llm_followup(
    provider: str,
    model: str,
    thread: Dict[str, Any],
    history: List[Dict[str, Any]],
    user_message: str,
    settings: Dict[str, str],
) -> Optional[str]:
    """Live Gemini or OpenAI conversational follow-up with full Zero-Prior-Knowledge context."""
    gemini_key = get_effective_gemini_key(settings)
    if gemini_key and provider in ("gemini", "builtin"):
        convo = "\n".join(f"{m['sender'].upper()}: {m['content']}" for m in history[-8:])
        prompt = (
            f"Original Problem: {thread['original_problem']}\n"
            f"Topic: {thread['topic']}\n"
            f"Conversation so far:\n{convo}\n"
            f"Student follow-up question: {user_message}\n\n"
            "Answer with our Zero-Prior-Knowledge Deep Concept style: name the exact rule, explain WHY each step works, "
            "and use $...$ / $$...$$ LaTeX cleanly."
        )
        ans = _call_gemini_text(gemini_key, model or "gemini-2.0-flash", prompt, temperature=0.3, timeout=16)
        if ans:
            return ans

    if provider == "openai":
        api_key = os.environ.get("OPENAI_API_KEY", "").strip()
        if not api_key:
            return None
        try:
            url = "https://api.openai.com/v1/chat/completions"
            msgs = [
                {
                    "role": "system",
                    "content": ZERO_PRIOR_KNOWLEDGE_SYSTEM_PROMPT + f"\nOriginal problem: {thread['original_problem']} (Topic: {thread['topic']}).",
                }
            ]
            for m in history[-8:]:
                msgs.append({"role": "user" if m["sender"] == "user" else "assistant", "content": m["content"]})
            msgs.append({"role": "user", "content": user_message})
            payload = json.dumps({"model": model or "gpt-4o-mini", "messages": msgs, "temperature": 0.3}).encode("utf-8")
            req = urllib.request.Request(
                url,
                data=payload,
                headers={"Content-Type": "application/json", "Authorization": f"Bearer {api_key}"},
            )
            with urllib.request.urlopen(req, timeout=14) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                return data["choices"][0]["message"]["content"]
        except Exception:
            return None

    return None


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

    # 1. Optional live Gemini / OpenAI follow-up when API key is configured
    provider = settings.get("ai_provider", "builtin")
    llm_text = _try_llm_followup(provider, settings.get("ai_model", ""), thread, history, msg, settings)
    if llm_text:
        return {"content": llm_text, "latex": "", "steps": [], "graph": None}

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
                    "scales the equation uniformly without altering its solution set, isolating the target coefficient to 1."
                )
            elif "minus" in low or "negative" in low or "sign" in low:
                why_extra += (
                    "\n- **Inverse operation:** Moving a term across the equals sign applies its additive inverse "
                    "to both sides, which reverses its sign while keeping the equality exact."
                )
            elif "square root" in low or "sqrt" in low:
                why_extra += (
                    "\n- **Two branches (±):** Because both $(+k)^2$ and $(-k)^2$ equal $k^2$, taking a square root "
                    "requires $\\pm$; when the quantity inside is negative, $i = \\sqrt{-1}$ lifts the solution into the complex plane."
                )
            return {
                "content": (
                    f"Let's unpack **Step {idx + 1}: {st['title']}** from first principles!\n\n"
                    f"- **Named Tool Applied:** *{tool}*\n"
                    f"- **What happened:** {st['explanation']}\n"
                    f"- **Why it works here:** {why_extra}\n\n"
                    "If you'd like, ask me what any symbol in this step represents or click **Generate 3 Similar Practice Problems** to test your grasp."
                ),
                "latex": st.get("latex", ""),
                "steps": [],
                "graph": None,
            }

    # 3. Symbol / concept meaning question ("what does delta mean?", "what is i?", "what is gradient?")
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
            "View the problem geometrically as well as algebraically: every symbolic transformation corresponds to "
            "preserving the intersection, slope, or area shown in the interactive graph above. You can also drag "
            "the parameter sliders under the graph to see how each coefficient changes the solution in real time."
        )
        return {
            "content": (
                f"Here is an alternative, intuition-first perspective on `{original}`:\n\n"
                f"**Alternative Method:** {alt_text}\n\n"
                "**Verification Habit:** Always substitute your final answer back into the original equation—if the "
                "left-hand side and right-hand side evaluate identically, your solution is guaranteed correct."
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
            "content": (
                f"Here are **3 fresh {topic} practice problems** matched to your current level:\n\n"
                f"{lines}\n\n"
                "Try one yourself, or paste any of them into the top bar to walk through it step-by-step!"
            ),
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
            "- Or type any sub-expression to compute and visualize it right here!"
        ),
        "latex": final_latex,
        "steps": [],
        "graph": None,
    }
