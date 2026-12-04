"""Lightweight live past-paper & math archive lookup (Art of Problem Solving + public web search).

Queries public archives for matching JEE Mains/Advanced & Math Olympiad problems (1990-2026)
using Python standard library `urllib` with graceful offline/catalog fallback.
"""
import html as _html
import json
import os
import re
import urllib.parse
import urllib.request
from typing import Any, Dict, List


_ARCHIVE_KEYWORD_RE = re.compile(
    r"\b(?:jee|iit|imo|usamo|amc|aime|putnam|rmo|inmo|ioqm|kvpy|isi|cmi|olympiad|"
    r"am-gm|cauchy-schwarz|vieta|king'?s\s+property|pigeonhole|fermat|euler'?s\s+totient|"
    r"functional\s+equation|diophantine)\b|"
    r"\b(?:199\d|20[0-2]\d)\b|"
    r"sin\(x\)/\(sin\(x\)\s*\+\s*cos\(x\)\)|(?:minimum|least)\s+value\s+of.*x\s*>\s*0|"
    r"alpha\^2\s*\+\s*beta\^2|1/alpha\s*\+\s*1/beta",
    re.I,
)

# Canonical AoPS Wiki & competitive-math landmark references (fallback / supplemental)
_LANDMARK_ARCHIVE_CATALOG: List[Dict[str, Any]] = [
    {
        "patterns": (r"king'?s\s+property", r"sin\(x\)/\(sin\(x\)\s*\+\s*cos\(x\)\)", r"integrate.*from\s+0\s+to\s+pi/2"),
        "title": "King's Property in Definite Integration — JEE Mains / Advanced Landmark",
        "url": "https://artofproblemsolving.com/wiki/index.php/Definite_integral",
        "source": "Art of Problem Solving Wiki",
        "exam_tag": "JEE Calculus (1990–2026)",
        "snippet": "Apply ∫_a^b f(x) dx = ∫_a^b f(a + b - x) dx to pair symmetric integrand terms so denominators cancel.",
    },
    {
        "patterns": (r"\bam[- ]?gm\b", r"\+\s*\d*/[a-z]", r"minimum\s+value.*x\s*>\s*0"),
        "title": "Arithmetic Mean – Geometric Mean (AM-GM) Inequality — AoPS Archive",
        "url": "https://artofproblemsolving.com/wiki/index.php/Arithmetic_Mean-Geometric_Mean_Inequality",
        "source": "Art of Problem Solving Wiki",
        "exam_tag": "JEE / Olympiad Algebra",
        "snippet": "Classic inequality technique for positive reals: (x₁+...+xₙ)/n ≥ (x₁...xₙ)^(1/n), with equality iff all terms are equal.",
    },
    {
        "patterns": (r"cauchy[- ]?schwarz", r"\(a\+b\+c\)\(1/a\+1/b\+1/c\)", r"sum.*squares"),
        "title": "Cauchy–Schwarz Inequality & Titu's Lemma — Olympiad Reference",
        "url": "https://artofproblemsolving.com/wiki/index.php/Cauchy-Schwarz_Inequality",
        "source": "Art of Problem Solving Wiki",
        "exam_tag": "Olympiad / JEE Advanced",
        "snippet": "(Σ u_k²)(Σ v_k²) ≥ (Σ u_k v_k)²; routinely appears in IMO Shortlist, USAMO, and JEE Advanced algebra.",
    },
    {
        "patterns": (r"vieta", r"alpha.*beta", r"sum.*product.*roots"),
        "title": "Vieta's Formulas & Symmetric Root Polynomials — AoPS / JEE Archive",
        "url": "https://artofproblemsolving.com/wiki/index.php/Vieta%27s_Formulas",
        "source": "Art of Problem Solving Wiki",
        "exam_tag": "JEE / AMC / AIME (1990–2026)",
        "snippet": "Relates polynomial coefficients directly to elementary symmetric sums of roots (α+β = -b/a, αβ = c/a).",
    },
    {
        "patterns": (r"pigeonhole", r"at\s+least\s+two.*same"),
        "title": "Pigeonhole Principle — Math Olympiad Problem Archive",
        "url": "https://artofproblemsolving.com/wiki/index.php/Pigeonhole_Principle",
        "source": "Art of Problem Solving Wiki",
        "exam_tag": "IMO / RMO Combinatorics",
        "snippet": "Guarantees duplicate residues, pairs, or subsets when n+1 objects map into n containers.",
    },
    {
        "patterns": (r"de\s*moivre", r"roots?\s+of\s+unity", r"complex\s+rotation", r"z\^\d+\s*="),
        "title": "De Moivre's Theorem & Complex Roots of Unity — JEE / Olympiad Reference",
        "url": "https://artofproblemsolving.com/wiki/index.php/De_Moivre%27s_Theorem",
        "source": "Art of Problem Solving Wiki",
        "exam_tag": "JEE Advanced / Olympiad Geometry",
        "snippet": "Geometric rotation by e^(iθ) on the Argand plane links complex algebra directly to regular polygons and vector rotation.",
    },
    {
        "patterns": (r"functional\s+equation", r"f\(x\s*\+\s*y\)\s*="),
        "title": "Cauchy's Functional Equation & Substitution Tricks — Olympiad Archive",
        "url": "https://artofproblemsolving.com/wiki/index.php/Cauchy%27s_Functional_Equation",
        "source": "Art of Problem Solving Wiki",
        "exam_tag": "IMO / INMO / USAMO",
        "snippet": "Systematic substitution (x=0, y=0, x=-y) and injectivity/surjectivity tests for Olympiad functional equations.",
    },
]


def should_search_archives(problem: str, exam_level: str = "standard") -> bool:
    """Only query exam archives when JEE/Olympiad mode is active or problem cites exam cues."""
    if exam_level in ("jee", "olympiad"):
        return True
    return bool(_ARCHIVE_KEYWORD_RE.search(problem or ""))


def _extract_search_keywords(problem: str) -> str:
    s = re.sub(r"[^a-zA-Z0-9\+\-\*/\^=\(\)\s']", " ", problem or "")
    s = re.sub(
        r"\b(?:please|solve|find|the|value|of|prove|that|show|for|positive|reals?|calculate|what|is)\b",
        " ",
        s,
        flags=re.I,
    )
    s = re.sub(r"\s+", " ", s).strip()
    return s[:90] or (problem or "")[:90]


def _detect_exam_tag(text: str, default_tag: str = "Past Exam Archive") -> str:
    m = re.search(
        r"\b((?:199\d|20[0-2]\d)\s+(?:IMO|USAMO|AIME|AMC\s*(?:8|10|12)?|Putnam|INMO|RMO|IOQM|JEE(?:\s+(?:Main|Mains|Advanced))?|IIT-?JEE)|"
        r"(?:IMO|USAMO|AIME|AMC|Putnam|INMO|RMO|IOQM|JEE(?:\s+(?:Main|Mains|Advanced))?|IIT-?JEE)\s+(?:199\d|20[0-2]\d))\b",
        text or "",
        re.I,
    )
    if m:
        return m.group(1).strip()
    return default_tag


def _query_aops_wiki(query: str, timeout: float = 3.5) -> List[Dict[str, Any]]:
    """Query public Art of Problem Solving MediaWiki search API."""
    if not query:
        return []
    url = (
        "https://artofproblemsolving.com/wiki/api.php?"
        + urllib.parse.urlencode({
            "action": "query",
            "list": "search",
            "srsearch": query,
            "format": "json",
            "srlimit": 4,
        })
    )
    req = urllib.request.Request(url, headers={"User-Agent": "EulerAI-Math-Tutor/3.0"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="ignore"))
    except Exception:
        return []

    hits = (data.get("query") or {}).get("search") or []
    out: List[Dict[str, Any]] = []
    for h in hits[:4]:
        title = (h.get("title") or "").strip()
        if not title:
            continue
        snippet_raw = re.sub(r"<[^>]+>", "", h.get("snippet") or "")
        snippet = re.sub(r"\s+", " ", _html.unescape(snippet_raw)).strip()[:220]
        wiki_url = "https://artofproblemsolving.com/wiki/index.php/" + urllib.parse.quote(title.replace(" ", "_"))
        out.append({
            "title": title,
            "url": wiki_url,
            "source": "Art of Problem Solving",
            "source_type": "live_web",
            "exam_tag": _detect_exam_tag(f"{title} {snippet}", "AoPS Olympiad / Exam Wiki"),
            "snippet": snippet or "Art of Problem Solving archive article matching your problem.",
        })
    return out


def _query_ddg_public(query: str, exam_level: str, timeout: float = 3.5) -> List[Dict[str, Any]]:
    """Query public DuckDuckGo HTML search for JEE / Olympiad past-paper archive matches."""
    if not query:
        return []
    scope = '"JEE" OR "IIT"' if exam_level == "jee" else 'site:artofproblemsolving.com OR "Olympiad" OR "JEE"'
    full_q = f"{scope} {query}".strip()
    url = "https://html.duckduckgo.com/html/?" + urllib.parse.urlencode({"q": full_q})
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (compatible; EulerAI-Math-Tutor/3.0)"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw_html = resp.read().decode("utf-8", errors="ignore")
    except Exception:
        return []

    out: List[Dict[str, Any]] = []
    # Match result links (<a class="result__a" href="...">Title</a>) and optional snippet
    for m in re.finditer(r'<a[^>]+class="result__a"[^>]+href="([^"]+)"[^>]*>(.*?)</a>', raw_html, re.S | re.I):
        href = _html.unescape(m.group(1)).strip()
        if "uddg=" in href:
            qs = urllib.parse.parse_qs(urllib.parse.urlparse(href).query)
            href = (qs.get("uddg") or [""])[0]
        if not href.startswith(("https://", "http://")):
            continue
        title = re.sub(r"\s+", " ", _html.unescape(re.sub(r"<[^>]+>", "", m.group(2)))).strip()
        if not title:
            continue
        out.append({
            "title": title[:140],
            "url": href,
            "source": "Public Math Web Archive",
            "source_type": "live_web",
            "exam_tag": _detect_exam_tag(title, "Past Paper Search (1990–2026)"),
            "snippet": f"Matched public math archive result for '{query}'.",
        })
        if len(out) >= 3:
            break
    return out


def _match_landmark_archive_catalog(problem: str, exam_level: str) -> List[Dict[str, Any]]:
    """Return canonical AoPS/JEE reference entries matching known competitive problem archetypes."""
    low = (problem or "").lower()
    matched: List[Dict[str, Any]] = []
    for entry in _LANDMARK_ARCHIVE_CATALOG:
        if any(re.search(pat, low, re.I) for pat in entry["patterns"]):
            matched.append({
                "title": entry["title"],
                "url": entry["url"],
                "source": entry["source"],
                "source_type": "archive_catalog",
                "exam_tag": entry["exam_tag"],
                "snippet": entry["snippet"],
            })
    if not matched and exam_level in ("jee", "olympiad"):
        if exam_level == "jee":
            matched.append({
                "title": "JEE Advanced & IIT-JEE Problem Solving Compendium",
                "url": "https://artofproblemsolving.com/wiki/index.php/Joint_Entrance_Examination",
                "source": "Art of Problem Solving Wiki",
                "source_type": "archive_catalog",
                "exam_tag": "JEE Mains / Advanced",
                "snippet": "Canonical past exam methods covering calculus symmetry properties, bounding inequalities, and complex loci.",
            })
        else:
            matched.append({
                "title": "AoPS Math Olympiad Problem & Contest Archive (1990–2026)",
                "url": "https://artofproblemsolving.com/wiki/index.php/Olympiad_problems",
                "source": "Art of Problem Solving Wiki",
                "source_type": "archive_catalog",
                "exam_tag": "IMO / USAMO / INMO Archive",
                "snippet": "Indexed archive of international & national Mathematical Olympiad problems and official solutions.",
            })
    return matched[:3]


def search_math_archives(
    problem: str,
    exam_level: str = "standard",
    timeout: float = 3.0,
    allow_live: bool = True,
) -> List[Dict[str, Any]]:
    """Search public math archives for related JEE / Olympiad past problems and references."""
    if not should_search_archives(problem, exam_level):
        return []

    keywords = _extract_search_keywords(problem)
    live_disabled = os.environ.get("EULER_DISABLE_LIVE_ARCHIVE", "").strip().lower() in ("1", "true", "yes")
    results: List[Dict[str, Any]] = []
    seen_urls = set()

    if allow_live and not live_disabled:
        for item in _query_aops_wiki(keywords, timeout=timeout) + _query_ddg_public(keywords, exam_level, timeout=timeout):
            u = item.get("url", "")
            if u and u not in seen_urls:
                seen_urls.add(u)
                results.append(item)

    if len(results) < 3:
        for cat in _match_landmark_archive_catalog(problem, exam_level):
            u = cat["url"]
            if u not in seen_urls:
                seen_urls.add(u)
                results.append(cat)

    return results[:5]
