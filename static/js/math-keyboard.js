/**
 * Interactive Math Keyboard Helper (√, ∫, π, i, ∑, exponents, fractions, 3D/vectors).
 */

const MATH_KEYS = [
  { label: "x²", insert: "^2", title: "Square exponent" },
  { label: "xⁿ", insert: "^()", cursorBack: 1, title: "Power / Exponent" },
  { label: "√", insert: "sqrt()", cursorBack: 1, title: "Square root" },
  { label: "a/b", insert: "()/()", cursorBack: 4, title: "Fraction" },
  { label: "π", insert: "pi", title: "Pi (π)" },
  { label: "i", insert: "i", title: "Imaginary unit i = √(-1)" },
  { label: "θ", insert: "theta", title: "Theta (polar angle)" },
  { label: "∫", insert: "integrate  from 0 to 3", cursorBack: 12, title: "Definite Integral" },
  { label: "d/dx", insert: "d/dx ()", cursorBack: 1, title: "Derivative" },
  { label: "lim", insert: "lim_(x->0) ", title: "Limit" },
  { label: "∑", insert: "sum_(k=1)^(10) ", title: "Summation" },
  { label: "sin", insert: "sin()", cursorBack: 1, title: "Sine" },
  { label: "cos", insert: "cos()", cursorBack: 1, title: "Cosine" },
  { label: "tan", insert: "tan()", cursorBack: 1, title: "Tangent" },
  { label: "ln", insert: "ln()", cursorBack: 1, title: "Natural logarithm" },
  { label: "eˣ", insert: "exp()", cursorBack: 1, title: "Exponential" },
  { label: "≤", insert: " <= ", title: "Less than or equal" },
  { label: "≥", insert: " >= ", title: "Greater than or equal" },
  { label: "z=f(x,y)", insert: "z = ", title: "3D Surface" },
  { label: "⟨u,v,w⟩", insert: "<1, 2, 3> cross <4, 5, 6>", title: "3D Vector Cross Product" },
  { label: "[Matrix]", insert: "det([[2, 1], [5, 3]])", title: "2×2 Matrix" },
];

export function initMathKeyboard(containerEl, getTargetInput, onInsert) {
  if (!containerEl) return;
  containerEl.innerHTML = "";

  MATH_KEYS.forEach((k) => {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "mk-key";
    btn.textContent = k.label;
    btn.title = k.title;
    btn.addEventListener("click", () => {
      const input = getTargetInput();
      if (!input) return;
      const start = input.selectionStart ?? input.value.length;
      const end = input.selectionEnd ?? input.value.length;
      const before = input.value.slice(0, start);
      const after = input.value.slice(end);
      input.value = before + k.insert + after;
      const newPos = start + k.insert.length - (k.cursorBack || 0);
      input.focus();
      input.setSelectionRange(newPos, newPos);
      if (onInsert) onInsert(input);
    });
    containerEl.appendChild(btn);
  });
}
