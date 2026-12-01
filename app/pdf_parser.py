"""Pure-Python PDF Worksheet / Exam Parser & Math Question Extractor.

Supports:
- Native PDF binary stream parsing (FlateDecode zlib streams + BT/ET text operators + CMap)
- Optional `pypdf` if installed
- Optional Gemini multimodal PDF question extraction when GEMINI_API_KEY is configured (even for scanned PDFs!)
- Smart numbered/structured math question segmentation & deduplication
"""
import base64
import io
import json
import re
import urllib.request
import zlib
from typing import List, Optional, Tuple


def _decode_pdf_literal(raw: bytes) -> str:
    """Decode a PDF literal string (...) with escape sequences & octal codes."""
    out = bytearray()
    i = 0
    n = len(raw)
    while i < n:
        b = raw[i]
        if b == 92 and i + 1 < n:  # backslash
            nxt = raw[i + 1]
            esc_map = {ord("n"): 10, ord("r"): 13, ord("t"): 9, ord("b"): 8, ord("f"): 12, ord("("): 40, ord(")"): 41, ord("\\"): 92}
            if nxt in esc_map:
                out.append(esc_map[nxt])
                i += 2
                continue
            if 48 <= nxt <= 55:  # octal \ddd
                j = i + 1
                oct_digits = []
                while j < min(i + 4, n) and 48 <= raw[j] <= 55:
                    oct_digits.append(chr(raw[j]))
                    j += 1
                out.append(int("".join(oct_digits), 8) & 0xFF)
                i = j
                continue
            if nxt in (10, 13):  # line continuation
                i += 2
                if nxt == 13 and i < n and raw[i] == 10:
                    i += 1
                continue
            out.append(nxt)
            i += 2
        else:
            out.append(b)
            i += 1
    try:
        return out.decode("utf-8")
    except UnicodeDecodeError:
        return out.decode("latin-1", errors="replace")


def _decode_pdf_hex(hex_bytes: bytes) -> str:
    cleaned = re.sub(rb"\s+", b"", hex_bytes)
    if len(cleaned) % 2 == 1:
        cleaned += b"0"
    try:
        raw = bytes.fromhex(cleaned.decode("ascii"))
    except Exception:
        return ""
    if raw.startswith(b"\xfe\xff"):
        return raw[2:].decode("utf-16-be", errors="replace")
    if len(raw) >= 2 and raw[0] == 0:
        return raw.decode("utf-16-be", errors="replace")
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return raw.decode("latin-1", errors="replace")


def _extract_text_from_content_stream(stream_data: bytes) -> str:
    """Extract human-readable text lines from a PDF content stream (BT ... ET blocks)."""
    lines: List[str] = []
    # Find BT ... ET blocks, or scan entire stream if no explicit BT/ET
    blocks = re.findall(rb"BT\b(.*?)\bET", stream_data, re.S)
    if not blocks:
        blocks = [stream_data]

    for blk in blocks:
        buf: List[str] = []
        i = 0
        n = len(blk)
        while i < n:
            ch = blk[i]
            # Parenthesized literal string (...)
            if ch == 40:  # '('
                depth = 1
                j = i + 1
                while j < n and depth > 0:
                    if blk[j] == 92:  # backslash
                        j += 2
                        continue
                    if blk[j] == 40:
                        depth += 1
                    elif blk[j] == 41:
                        depth -= 1
                    j += 1
                literal = _decode_pdf_literal(blk[i + 1 : j - 1])
                buf.append(literal)
                i = j
                continue
            # Hex string <...> (not dictionary <<...>>)
            if ch == 60 and (i + 1 < n and blk[i + 1] != 60):
                j = blk.find(b">", i + 1)
                if j != -1:
                    buf.append(_decode_pdf_hex(blk[i + 1 : j]))
                    i = j + 1
                    continue
            # Array TJ [...]
            if ch == 91:  # '['
                j = i + 1
                parts: List[str] = []
                while j < n and blk[j] != 93:
                    if blk[j] == 40:
                        depth = 1
                        k = j + 1
                        while k < n and depth > 0:
                            if blk[k] == 92:
                                k += 2
                                continue
                            if blk[k] == 40:
                                depth += 1
                            elif blk[k] == 41:
                                depth -= 1
                            k += 1
                        parts.append(_decode_pdf_literal(blk[j + 1 : k - 1]))
                        j = k
                    elif blk[j] == 60 and j + 1 < n and blk[j + 1] != 60:
                        k = blk.find(b">", j + 1)
                        if k != -1:
                            parts.append(_decode_pdf_hex(blk[j + 1 : k]))
                            j = k + 1
                        else:
                            j += 1
                    else:
                        # Check negative kerning number indicating a word space (e.g. -180)
                        num_m = re.match(rb"-?\d+(?:\.\d+)?", blk[j:])
                        if num_m:
                            val = float(num_m.group(0))
                            if val < -120:
                                parts.append(" ")
                            j += len(num_m.group(0))
                        else:
                            j += 1
                buf.append("".join(parts))
                i = j + 1
                continue
            # Line break operators Td, TD, T*, Tm
            if blk[i : i + 2] in (b"T*", b"Td", b"TD", b"Tm") and (i == 0 or blk[i - 1] in (32, 10, 13, 9)):
                if buf:
                    line = "".join(buf).strip()
                    if line:
                        lines.append(line)
                    buf = []
                i += 2
                continue
            i += 1

        if buf:
            line = "".join(buf).strip()
            if line:
                lines.append(line)

    return "\n".join(lines)


def extract_raw_text_from_pdf(pdf_bytes: bytes) -> str:
    """Extract text from PDF bytes using pypdf (if available) or built-in pure-Python parser."""
    if not pdf_bytes.startswith(b"%PDF"):
        # Maybe it's a plain text / markdown worksheet uploaded with .pdf or fallback
        try:
            return pdf_bytes.decode("utf-8", errors="ignore")
        except Exception:
            return ""

    # 1. Try pypdf if installed in runtime
    try:
        import pypdf  # type: ignore
        reader = pypdf.PdfReader(io.BytesIO(pdf_bytes))
        pages = [p.extract_text() or "" for p in reader.pages]
        joined = "\n\n".join(pages).strip()
        if len(joined) >= 15:
            return joined
    except Exception:
        pass

    # 2. Pure-Python PDF stream decompressor + content parser
    chunks: List[str] = []
    for match in re.finditer(rb"stream\r?\n(.*?)\r?\n?endstream", pdf_bytes, re.S):
        raw_stream = match.group(1)
        data = None
        for wbits in (zlib.MAX_WBITS, -zlib.MAX_WBITS, zlib.MAX_WBITS | 32):
            try:
                data = zlib.decompress(raw_stream, wbits)
                break
            except Exception:
                continue
        if data is None:
            data = raw_stream
        # Skip image/font binary streams
        if b"BT" in data or b"Tj" in data or b"TJ" in data:
            txt = _extract_text_from_content_stream(data)
            if txt.strip():
                chunks.append(txt)

    text = "\n".join(chunks).strip()
    # Clean control characters
    text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", text)
    return text


def _extract_questions_via_gemini(pdf_bytes: bytes, api_key: str, model: str = "gemini-2.0-flash") -> Optional[List[str]]:
    """Use Gemini's native PDF understanding when GEMINI_API_KEY is available (handles scanned PDFs too!)."""
    if not api_key or len(pdf_bytes) > 10 * 1024 * 1024:
        return None
    try:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model or 'gemini-2.0-flash'}:generateContent?key={api_key}"
        b64_pdf = base64.b64encode(pdf_bytes).decode("ascii")
        prompt = (
            "Extract ALL distinct mathematics questions/problems from this PDF worksheet or exam paper. "
            "Return ONLY a valid JSON array of strings, where each string is one self-contained math question "
            "in clean text/LaTeX (e.g., [\"Solve x^2 - 5x + 6 = 0\", \"Find d/dx (x^3 - 3x)\"]). "
            "Do NOT include answers, headers, page numbers, or student name lines."
        )
        payload = json.dumps({
            "contents": [{
                "parts": [
                    {"inline_data": {"mime_type": "application/pdf", "data": b64_pdf}},
                    {"text": prompt},
                ]
            }],
            "generationConfig": {"temperature": 0.1},
        }).encode("utf-8")
        req = urllib.request.Request(url, data=payload, headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=22) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            txt = data["candidates"][0]["content"]["parts"][0]["text"].strip()
            m = re.search(r"\[[\s\S]*\]", txt)
            if m:
                arr = json.loads(m.group(0))
                if isinstance(arr, list):
                    cleaned = [str(x).strip() for x in arr if str(x).strip()]
                    if cleaned:
                        return cleaned[:50]
    except Exception:
        return None
    return None


def segment_math_questions(raw_text: str) -> List[str]:
    """Segment extracted worksheet/exam text into distinct, clean math questions."""
    if not raw_text:
        return []

    lines = [re.sub(r"\s+", " ", ln).strip() for ln in raw_text.splitlines()]
    lines = [ln for ln in lines if ln]

    # Filter out obvious worksheet metadata/headers
    ignore_re = re.compile(
        r"^(name\s*:|date\s*:|score\s*:|class\s*:|period\s*:|page\s+\d+|instructions?\s*:|worksheet|final\s+exam|midterm|chapter\s+\d+|section\s+\d+|show\s+all\s+work|total\s+marks|time\s+allowed)",
        re.I,
    )

    q_start_re = re.compile(
        r"^(?:Q\.?\s*\d+[\).:\-]?\s*|Question\s+\d+[\).:\-]?\s*|Problem\s+\d+[\).:\-]?\s*|\(\d+\)\s*|\d+[\).]\s+)",
        re.I,
    )

    questions: List[str] = []
    current: List[str] = []

    for ln in lines:
        if ignore_re.match(ln) and not re.search(r"[=+\-*/^∫√]|solve|find|evaluate|integrate|differentiate|graph|plot", ln, re.I):
            continue
        if q_start_re.match(ln):
            if current:
                q_str = " ".join(current).strip()
                if len(q_str) >= 3:
                    questions.append(q_str)
            cleaned = q_start_re.sub("", ln).strip()
            current = [cleaned] if cleaned else []
        else:
            if current:
                # Merge continuation line unless it looks like an independent standalone equation
                if len(current[-1]) < 140:
                    current.append(ln)
                else:
                    questions.append(" ".join(current).strip())
                    current = [ln]
            else:
                # Unnumbered line: keep if it contains math syntax or math verbs
                if re.search(r"[=^∫√<>]|d/dx|\b(solve|find|evaluate|integrate|differentiate|simplify|factor|graph|plot|limit|derivative|integral|matrix|eigenvalues|determinant|triangle|interest|speed)\b", ln, re.I):
                    questions.append(ln)

    if current:
        q_str = " ".join(current).strip()
        if len(q_str) >= 3:
            questions.append(q_str)

    # Deduplicate while preserving order
    seen = set()
    unique_qs: List[str] = []
    for q in questions:
        q_clean = re.sub(r"\s+", " ", q).strip()
        # Strip trailing point values like "(5 marks)" or "[10 pts]"
        q_clean = re.sub(r"\s*[\(\[]\s*\d+\s*(?:marks?|pts?|points?)\s*[\)\]]\s*$", "", q_clean, flags=re.I).strip()
        key = q_clean.lower()
        if len(q_clean) >= 3 and key not in seen:
            seen.add(key)
            unique_qs.append(q_clean)

    return unique_qs[:40]


def parse_pdf_worksheet(
    pdf_bytes: bytes,
    gemini_api_key: str = "",
    gemini_model: str = "gemini-2.0-flash",
) -> Tuple[List[str], str]:
    """Extract math questions from a PDF file. Returns (questions_list, extraction_source)."""
    # 1. Try native text extraction first (fast & zero-latency)
    raw_text = extract_raw_text_from_pdf(pdf_bytes)
    questions = segment_math_questions(raw_text)
    if questions:
        return questions, "pdf_text"

    # 2. If scanned/image-only PDF and Gemini key is configured, use Gemini PDF Vision!
    if gemini_api_key:
        gem_qs = _extract_questions_via_gemini(pdf_bytes, gemini_api_key, gemini_model)
        if gem_qs:
            return gem_qs, "gemini_pdf_vision"

    return [], "none"
