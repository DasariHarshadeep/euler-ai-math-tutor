"""Conversational AI Math Tutor engine with full thread context & optional Gemini/OpenAI integration."""
import json
import os
import re
import urllib.request
from typing import Any, Dict, List, Optional

from app.math_engine import solve_math_problem


def _try_llm_followup(
    provider: str,
    model: str,
    thread: Dict[str, Any],
    history: List[Dict[str, Any]],
    user_message: str,
) -> Optional[str]:
    """Optional external LLM enhancement when an API key is configured by the admin/environment."""
    if provider == "gemini":
        api_key = os.environ.get("GEMINI_API_KEY", "").strip()
        if not api_key:
            return None
        try:
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{model or 'gemini-2.0-flash'}:generateContent?key={api_key}"
            convo = "\n".join(f"{m['sender'].upper()}: {m['content']}" for m in history[-8:])
            prompt = (
                "You are EulerAI, a patient, crystal-clear human math tutor. "
                "Use LaTeX wrapped in $...$ or $$...$$ for formulas. Keep answers pedagogical and concise.\n"
                f"Original Problem: {thread['original_problem']}\n"
                f"Topic: {thread['topic']}\n"
                f"Conversation so far:\n{convo}\n"
                f"Student follow-up: {user_message}"
            )
            payload = json.dumps({"contents": [{"parts": [{"text": prompt}]}]}).encode("utf-8")
            req = urllib.request.Request(url, data=payload, headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=12) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                return data["candidates"][0]["content"]["parts"][0]["text"]
        except Exception:
            return None

    if provider == "openai":
        api_key = os.environ.get("OPENAI_API_KEY", "").strip()
        if not api_key:
            return None
        try:
            url = "https://api.openai.com/v1/chat/completions"
            msgs = [
                {
                    "role": "system",
                    "content": (
                        "You are EulerAI, a patient math tutor. Use LaTeX ($...$ / $$...$$) clearly. "
                        f"Original problem: {thread['original_problem']} (Topic: {thread['topic']})."
                    ),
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
            with urllib.request.urlopen(req, timeout=12) as resp:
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
    """Generate a context-aware pedagogical tutor response for a follow-up question."""
    msg = (user_message or "").strip()
    low = msg.lower()
    meta = json.loads(thread.get("metadata_json") or "{}")
    steps: List[Dict[str, Any]] = meta.get("steps", [])
    final_latex = meta.get("final_answer_latex", "")
    alt_method = meta.get("alt_method", "")
    topic = thread.get("topic", "Mathematics")
    original = thread.get("original_problem", "")

    # 1. Optional live LLM if configured
    provider = settings.get("ai_provider", "builtin")
    if provider in ("gemini", "openai"):
        llm_text = _try_llm_followup(provider, settings.get("ai_model", ""), thread, history, msg)
        if llm_text:
            return {"content": llm_text, "latex": "", "steps": [], "graph": None}

    # 2. Check if user asks about a specific step (e.g., "Why did we divide by 2 in step 3?")
    step_m = re.search(r"step\s*(\d+)", low)
    if step_m:
        idx = int(step_m.group(1)) - 1
        if 0 <= idx < len(steps):
            st = steps[idx]
            why_extra = ""
            if "divide" in low:
                why_extra = (
                    " Dividing both sides (or the numerator) by the same non-zero number keeps the equation balanced "
                    "and isolates the target variable cleanly with coefficient 1."
                )
            elif "minus" in low or "negative" in low or "sign" in low:
                why_extra = (
                    " Whenever a term crosses the equals sign, we perform the inverse operation on both sides, "
                    "which flips its sign."
                )
            elif "square root" in low or "sqrt" in low:
                why_extra = (
                    " Taking the square root requires a ± sign because both a positive and a negative number "
                    "square to the same positive value (and a negative value inside √ introduces the imaginary unit i)."
                )
            return {
                "content": (
                    f"Great question about **Step {idx + 1}: {st['title']}**!\n\n"
                    f"In this step of solving `{original}`, here is what's happening:\n"
                    f"- **Core idea:** {st['explanation']}{why_extra}\n"
                    f"- **Why it matters:** This transforms the expression directly toward our final answer while preserving exact mathematical equivalence.\n\n"
                    f"Would you like me to walk through an even simpler numerical example of this exact rule?"
                ),
                "latex": st.get("latex", ""),
                "steps": [],
                "graph": None,
            }

    # 3. Simpler / alternative method request
    if any(k in low for k in ("simpler", "easier", "another method", "different way", "alternative", "intuitive", "intuition", "eli5")):
        alt_text = alt_method or (
            "Think of the equation like a balanced scale: every transformation does the exact same operation "
            "to both sides until the unknown stands completely alone. Checking by plugging our final answer back "
            "into the original expression confirms both sides match identically!"
        )
        return {
            "content": (
                f"Absolutely! Let's look at `{original}` from a simpler, more intuitive angle:\n\n"
                f"**Alternative / Intuitive Approach:**\n{alt_text}\n\n"
                f"**Quick Sanity Check:** Substitute the final result back into the original problem to verify that the left-hand side equals the right-hand side."
            ),
            "latex": final_latex,
            "steps": [],
            "graph": None,
        }

    # 4. Practice problem generator matching current topic
    if any(k in low for k in ("practice", "similar problem", "another example", "quiz me", "test me")):
        t_low = topic.lower()
        if "quadratic" in t_low and "complex" not in t_low:
            prob, hint = "x^2 - 7x + 12 = 0", "Look for two numbers that multiply to 12 and add to -7 (or use Δ = b² - 4ac)."
        elif "complex" in t_low:
            prob, hint = "x^2 + 4x + 13 = 0", "Complete the square: (x + 2)² + 9 = 0, then use i = √(-1)."
        elif "different" in t_low:
            prob, hint = "d/dx (2x^3 - 5x^2 + 4x - 1)", "Apply the Power Rule d/dx(xⁿ) = n·xⁿ⁻¹ to each term."
        elif "integral" in t_low:
            prob, hint = "integrate 3x^2 + 2x from 0 to 2", "Find F(x) = x³ + x² and evaluate F(2) - F(0)."
        elif "3d" in t_low or "surface" in t_low:
            prob, hint = "z = x^2 - y^2", "Notice how the saddle surface curves upward along x and downward along y."
        elif "polar" in t_low:
            prob, hint = "r = 3*cos(2*theta)", "A rose curve r = a·cos(nθ) has 2n petals when n is even!"
        elif "vector" in t_low:
            prob, hint = "<2, -1, 3> cross <1, 4, -2>", "Use the 3×3 determinant along i, j, k."
        else:
            prob, hint = "3x - 7 = 2x + 5", "Collect x terms on one side and constants on the other."
        return {
            "content": (
                f"Here is a fresh **{topic}** practice problem for you:\n\n"
                f"**Try solving:** `{prob}`\n\n"
                f"*Hint:* {hint}\n\n"
                f"Reply with your answer or paste `{prob}` into the top solver bar whenever you're ready to check it!"
            ),
            "latex": prob if "=" in prob else "",
            "steps": [],
            "graph": None,
        }

    # 5. User wants a graph / visual or pastes a new sub-expression to compute/plot
    if any(k in low for k in ("graph", "plot", "visualize", "3d", "complex", "argand", "polar")) or re.search(r"[=+\-*/^]", msg):
        # If the user entered a fresh math expression/equation inside follow-up chat, solve it directly!
        candidate = re.sub(r"^(?:what\s+about|now\s+solve|can\s+you\s+(?:solve|graph|plot)|check|try)\s+", "", msg, flags=re.I).strip(" ?.!")
        if candidate and (re.search(r"\d", candidate) or any(op in candidate for op in ("=", "d/dx", "sin", "cos", "x^", "z =", "r ="))):
            try:
                sub = solve_math_problem(candidate)
                if sub.get("topic") != "General Math Guidance":
                    return {
                        "content": f"Here is the breakdown for `{candidate}`:\n\n{sub['summary']}",
                        "latex": sub.get("final_answer_latex", ""),
                        "steps": sub.get("steps", []),
                        "graph": sub.get("graph"),
                    }
            except Exception:
                pass

    # 6. Check "why" questions referencing terms in the steps
    if low.startswith("why") or "how did" in low or "explain" in low or "don't understand" in low or "confused" in low:
        matched_step = None
        for idx, st in enumerate(steps):
            combined = (st.get("title", "") + " " + st.get("explanation", "") + " " + st.get("latex", "")).lower()
            keywords = [w for w in re.findall(r"[a-z]{4,}", low) if w not in ("this", "that", "what", "with", "from", "explain", "step", "does", "mean", "about", "there", "here")]
            if any(k in combined for k in keywords):
                matched_step = (idx, st)
                break
        if matched_step:
            idx, st = matched_step
            return {
                "content": (
                    f"Let's zoom in on **Step {idx + 1} ({st['title']})**:\n\n"
                    f"{st['explanation']}\n\n"
                    f"Every algebraic or calculus move preserves truth: if you plug a test number into the expression "
                    f"before and after this step, you get the exact same value. Let me know if you want another example!"
                ),
                "latex": st.get("latex", ""),
                "steps": [],
                "graph": None,
            }

    # 7. Default rich contextual tutor response
    step_overview = "\n".join(f"{i+1}. **{st['title']}**" for i, st in enumerate(steps[:5]))
    return {
        "content": (
            f"I'm right here with you on `{original}` (**{topic}**).\n\n"
            + (f"Here's our roadmap so far:\n{step_overview}\n\n" if step_overview else "")
            + "You can ask me things like:\n"
            "- *\"Why did we do that in step 2?\"*\n"
            "- *\"Can you explain this using a simpler method?\"*\n"
            "- *\"Give me a similar practice problem\"*\n"
            "- Or type any sub-expression (like `2*3 + 4` or `y = x^2 - 4`) to evaluate and graph it inline!"
        ),
        "latex": final_latex,
        "steps": [],
        "graph": None,
    }
