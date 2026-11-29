/**
 * LaTeX / KaTeX rendering helper with graceful offline math pretty-printer fallback.
 */
import { escapeHtml } from "./api.js";

function fallbackLatexToReadable(latex) {
  let s = String(latex || "");
  s = s.replace(/\\frac\{([^{}]+)\}\{([^{}]+)\}/g, "($1)/($2)");
  s = s.replace(/\\sqrt\{([^{}]+)\}/g, "√($1)");
  s = s.replace(/\\pi/g, "π").replace(/\\theta/g, "θ").replace(/\\lambda/g, "λ")
       .replace(/\\Delta/g, "Δ").replace(/\\infty/g, "∞").replace(/\\pm/g, "±")
       .replace(/\\le/g, "≤").replace(/\\ge/g, "≥").replace(/\\neq/g, "≠")
       .replace(/\\cdot/g, "·").replace(/\\times/g, "×").replace(/\\implies/g, "⇒")
       .replace(/\\to/g, "→").replace(/\\approx/g, "≈").replace(/\\in/g, "∈")
       .replace(/\\cup/g, "∪").replace(/\\nabla/g, "∇").replace(/\\partial/g, "∂")
       .replace(/\\int/g, "∫").replace(/\\sum/g, "∑").replace(/\\vec\{([^{}]+)\}/g, "$1⃗")
       .replace(/\\bar\{([^{}]+)\}/g, "$1̄").replace(/\\text\{([^{}]+)\}/g, "$1")
       .replace(/\\left|\\right|\\quad|\\;|\\,/g, " ");
  s = s.replace(/\\(sin|cos|tan|sec|csc|cot|ln|log|lim|det|arccos)\b/g, "$1");
  return s.replace(/[{}]/g, "").replace(/\s+/g, " ").trim();
}

export function renderLatex(latex, displayMode = false) {
  const clean = String(latex || "").trim();
  if (!clean) return "";
  if (window.katex && typeof window.katex.renderToString === "function") {
    try {
      return window.katex.renderToString(clean, {
        displayMode,
        throwOnError: false,
        strict: false,
      });
    } catch {
      // fall through
    }
  }
  return `<span class="math-fallback" style="font-family:var(--font-mono);font-weight:600;">${escapeHtml(fallbackLatexToReadable(clean))}</span>`;
}

/**
 * Convert plain user math input into clean LaTeX for live preview.
 */
export function inputToPreviewLatex(raw) {
  const text = (raw || "").trim();
  if (!text) return "";
  // Skip live math preview for long pure English sentences without math operators
  if (text.split(/\s+/).length > 10 && !/[=^∫∑√\\]|d\/dx/.test(text)) return "";
  let s = text
    .replace(/√\(([^)]+)\)/g, "\\sqrt{$1}")
    .replace(/√([a-zA-Z0-9]+)/g, "\\sqrt{$1}")
    .replace(/sqrt\(([^)]+)\)/g, "\\sqrt{$1}")
    .replace(/pi\b|π/g, "\\pi ")
    .replace(/theta\b|θ/g, "\\theta ")
    .replace(/<=/g, "\\le ")
    .replace(/>=/g, "\\ge ")
    .replace(/!=/g, "\\neq ")
    .replace(/\*/g, " \\cdot ")
    .replace(/->/g, "\\to ")
    .replace(/integrate\s+/gi, "\\int ")
    .replace(/d\/dx/gi, "\\frac{d}{dx}");
  return s;
}

/**
 * Render prose containing inline $...$, $$...$$, **bold**, and `code`.
 */
export function renderTutorMarkdown(text) {
  if (!text) return "";
  const safe = escapeHtml(text);
  // Display math $$...$$
  let html = safe.replace(/\$\$([\s\S]+?)\$\$/g, (_, expr) => `<div style="margin:0.5rem 0;">${renderLatex(expr, true)}</div>`);
  // Inline math $...$
  html = html.replace(/\$([^$\n]+?)\$/g, (_, expr) => renderLatex(expr, false));
  // Bold **...**
  html = html.replace(/\*\*([^*\n]+?)\*\*/g, "<strong>$1</strong>");
  // Inline code `...`
  html = html.replace(/`([^`\n]+?)`/g, "<code>$1</code>");
  return html;
}
