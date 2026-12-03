"""Symbolic & numerical math solver and dynamic 2D / 3D / Complex graph specification engine.

Supports:
- Algebra (linear, quadratic, polynomial, factoring, inequalities, systems of equations)
- Calculus (symbolic differentiation, integration, definite integrals, limits, multivariable partials)
- Trigonometry & Polar coordinates
- Geometry & Conic sections (circles, ellipses, hyperbolas, parabolas)
- Linear Algebra (matrices: det, inverse, transpose, eigenvalues; 2D/3D vectors: dot, cross)
- Complex Analysis (a + bi arithmetic, modulus/argument/Euler form, complex roots, Argand & mappings)
- Math Word Problems (distance/rate/time, compound interest, percentages, geometry, kinematics)
"""
import cmath
import math
import re
from dataclasses import dataclass
from fractions import Fraction
from typing import Any, Dict, List, Optional, Tuple, Union


# ---------------------------------------------------------------------------
# Normalization & LaTeX Pre-processing
# ---------------------------------------------------------------------------

UNICODE_REPLACEMENTS = {
    "−": "-",
    "–": "-",
    "—": "-",
    "×": "*",
    "·": "*",
    "÷": "/",
    "²": "^2",
    "³": "^3",
    "⁴": "^4",
    "⁵": "^5",
    "π": "pi",
    "θ": "theta",
    "∞": "oo",
    "≤": "<=",
    "≥": ">=",
    "≠": "!=",
    "√": "sqrt",
    "∫": "integrate ",
    "∑": "sum ",
    "∂": "d",
    "°": " deg",
}


def preprocess_math_input(text: str) -> str:
    """Convert common LaTeX and Unicode math notations into clean parseable math text."""
    s = (text or "").strip()
    s = s.replace("$", "")
    for k, v in UNICODE_REPLACEMENTS.items():
        s = s.replace(k, v)

    # LaTeX \frac{a}{b} -> ((a)/(b))
    for _ in range(5):
        new_s = re.sub(r"\\frac\{([^{}]+)\}\{([^{}]+)\}", r"((\1)/(\2))", s)
        if new_s == s:
            break
        s = new_s
    # LaTeX \sqrt{a} -> sqrt(a)
    for _ in range(4):
        new_s = re.sub(r"\\sqrt\{([^{}]+)\}", r"sqrt(\1)", s)
        if new_s == s:
            break
        s = new_s
    # LaTeX \left \right and common commands
    s = re.sub(r"\\(left|right)\b", "", s)
    s = re.sub(r"\\(sin|cos|tan|sec|csc|cot|asin|acos|atan|sinh|cosh|tanh|ln|log|exp|lim)\b", r"\1", s)
    s = s.replace(r"\pi", "pi").replace(r"\theta", "theta").replace(r"\cdot", "*").replace(r"\times", "*")
    s = s.replace(r"\le", "<=").replace(r"\ge", ">=").replace(r"\neq", "!=").replace(r"\infty", "oo")
    s = s.replace(r"\int", "integrate ").replace(r"\sum", "sum ")
    # Convert ^{...} to ^(...)
    s = re.sub(r"\^\{([^{}]+)\}", r"^(\1)", s)
    s = s.replace("{", "(").replace("}", ")")
    return s.strip()


def normalize_problem_key(problem: str) -> str:
    """Create a canonical matching key for indexing & retrieving Community Contributed Solutions."""
    s = preprocess_math_input(problem).lower()
    # Strip common leading verbs so "Solve x^2 - 5x + 6 = 0" matches "x^2 - 5x + 6 = 0"
    s = re.sub(
        r"^(please\s+)?(solve|find|calculate|compute|evaluate|simplify|graph|plot|sketch|what\s+is|determine)\s+",
        "",
        s,
    )
    s = re.sub(r"^(the\s+)?(roots?\s+of|solutions?\s+to|value\s+of)\s+", "", s)
    s = re.sub(r"^derivative\s+of\s+", "d/dx(", s)
    if s.startswith("d/dx(") and not s.endswith(")"):
        s = s + ")"
    s = s.replace("**", "^")
    s = re.sub(r"\s+", "", s)
    s = s.rstrip("?.!")
    return s[:180]


def fmt_num(val: float, digits: int = 4) -> str:
    """Format a real number cleanly (exact integer or nice fraction or rounded decimal)."""
    if not math.isfinite(val):
        return r"\infty" if val > 0 else r"-\infty"
    if abs(val) < 1e-10:
        return "0"
    if abs(val - round(val)) < 1e-9:
        return str(int(round(val)))
    try:
        frac = Fraction(val).limit_denominator(24)
        if abs(float(frac) - val) < 1e-9 and frac.denominator <= 16:
            return f"\\frac{{{frac.numerator}}}{{{frac.denominator}}}"
    except Exception:
        pass
    s = f"{val:.{digits}f}".rstrip("0").rstrip(".")
    return s


def fmt_num_plain(val: float, digits: int = 4) -> str:
    if not math.isfinite(val):
        return "∞" if val > 0 else "-∞"
    if abs(val) < 1e-10:
        return "0"
    if abs(val - round(val)) < 1e-9:
        return str(int(round(val)))
    return f"{val:.{digits}f}".rstrip("0").rstrip(".")


def fmt_complex_latex(z: complex) -> str:
    r, im = z.real, z.imag
    if abs(im) < 1e-9:
        return fmt_num(r)
    if abs(r) < 1e-9:
        if abs(im - 1) < 1e-9:
            return "i"
        if abs(im + 1) < 1e-9:
            return "-i"
        return f"{fmt_num(im)}i"
    sign = "+" if im >= 0 else "-"
    abs_im = abs(im)
    im_str = "i" if abs(abs_im - 1) < 1e-9 else f"{fmt_num(abs_im)}i"
    return f"{fmt_num(r)} {sign} {im_str}"


# ---------------------------------------------------------------------------
# Safe Symbolic Expression AST (Parser, Differentiator, Simplifier, Evaluator)
# ---------------------------------------------------------------------------

KNOWN_FUNCS = {
    "sin", "cos", "tan", "sec", "csc", "cot",
    "asin", "acos", "atan", "sinh", "cosh", "tanh",
    "exp", "ln", "log", "sqrt", "abs",
}


class Expr:
    def diff(self, var: str) -> "Expr":
        raise NotImplementedError

    def eval_c(self, env: Dict[str, complex]) -> complex:
        raise NotImplementedError

    def to_latex(self, parent_prec: int = 0) -> str:
        raise NotImplementedError

    def to_plain(self, parent_prec: int = 0) -> str:
        raise NotImplementedError

    def vars(self) -> set:
        return set()


@dataclass(frozen=True)
class Num(Expr):
    val: float

    def diff(self, var: str) -> Expr:
        return Num(0.0)

    def eval_c(self, env: Dict[str, complex]) -> complex:
        return complex(self.val, 0.0)

    def to_latex(self, parent_prec: int = 0) -> str:
        return fmt_num(self.val)

    def to_plain(self, parent_prec: int = 0) -> str:
        return fmt_num_plain(self.val)


@dataclass(frozen=True)
class Var(Expr):
    name: str

    def diff(self, var: str) -> Expr:
        return Num(1.0) if self.name == var else Num(0.0)

    def eval_c(self, env: Dict[str, complex]) -> complex:
        if self.name == "pi":
            return complex(math.pi, 0.0)
        if self.name == "e":
            return complex(math.e, 0.0)
        if self.name == "i":
            return complex(0.0, 1.0)
        if self.name in env:
            return complex(env[self.name])
        raise ValueError(f"Unbound variable '{self.name}'")

    def to_latex(self, parent_prec: int = 0) -> str:
        if self.name == "pi":
            return r"\pi"
        if self.name == "theta":
            return r"\theta"
        return self.name

    def to_plain(self, parent_prec: int = 0) -> str:
        return self.name

    def vars(self) -> set:
        if self.name in ("pi", "e", "i"):
            return set()
        return {self.name}


@dataclass(frozen=True)
class Neg(Expr):
    arg: Expr

    def diff(self, var: str) -> Expr:
        return simplify(Neg(self.arg.diff(var)))

    def eval_c(self, env: Dict[str, complex]) -> complex:
        return -self.arg.eval_c(env)

    def to_latex(self, parent_prec: int = 0) -> str:
        inner = self.arg.to_latex(3)
        s = f"-{inner}"
        return f"({s})" if parent_prec > 3 else s

    def to_plain(self, parent_prec: int = 0) -> str:
        inner = self.arg.to_plain(3)
        s = f"-{inner}"
        return f"({s})" if parent_prec > 3 else s

    def vars(self) -> set:
        return self.arg.vars()


@dataclass(frozen=True)
class BinOp(Expr):
    op: str  # '+', '-', '*', '/', '^'
    left: Expr
    right: Expr

    def diff(self, var: str) -> Expr:
        u, v = self.left, self.right
        du, dv = u.diff(var), v.diff(var)
        if self.op == "+":
            return simplify(BinOp("+", du, dv))
        if self.op == "-":
            return simplify(BinOp("-", du, dv))
        if self.op == "*":
            return simplify(BinOp("+", BinOp("*", du, v), BinOp("*", u, dv)))
        if self.op == "/":
            return simplify(
                BinOp("/", BinOp("-", BinOp("*", du, v), BinOp("*", u, dv)), BinOp("^", v, Num(2.0)))
            )
        if self.op == "^":
            if var not in v.vars():
                # Power rule + chain rule
                return simplify(
                    BinOp("*", BinOp("*", v, BinOp("^", u, BinOp("-", v, Num(1.0)))), du)
                )
            if var not in u.vars():
                # Exponential rule a^v -> a^v * ln(a) * v'
                return simplify(
                    BinOp("*", BinOp("*", self, Func("ln", u)), dv)
                )
            # General f(x)^g(x)
            term1 = BinOp("*", dv, Func("ln", u))
            term2 = BinOp("*", v, BinOp("/", du, u))
            return simplify(BinOp("*", self, BinOp("+", term1, term2)))
        raise ValueError(f"Unknown op {self.op}")

    def eval_c(self, env: Dict[str, complex]) -> complex:
        a = self.left.eval_c(env)
        b = self.right.eval_c(env)
        if self.op == "+":
            return a + b
        if self.op == "-":
            return a - b
        if self.op == "*":
            return a * b
        if self.op == "/":
            return a / b
        if self.op == "^":
            # Avoid negative real to integer power tiny imaginary noise
            if abs(a.imag) < 1e-12 and abs(b.imag) < 1e-12:
                if abs(b.real - round(b.real)) < 1e-12:
                    return complex(a.real ** int(round(b.real)), 0.0)
                if a.real >= 0:
                    return complex(a.real ** b.real, 0.0)
            return a ** b
        raise ValueError(f"Unknown op {self.op}")

    def _prec(self) -> int:
        return {"+": 1, "-": 1, "*": 2, "/": 2, "^": 4}[self.op]

    def to_latex(self, parent_prec: int = 0) -> str:
        p = self._prec()
        if self.op == "/":
            s = f"\\frac{{{self.left.to_latex(0)}}}{{{self.right.to_latex(0)}}}"
            return f"\\left({s}\\right)" if parent_prec > 2 else s
        if self.op == "^":
            base = self.left.to_latex(4)
            if isinstance(self.left, (BinOp, Neg)):
                base = f"\\left({self.left.to_latex(0)}\\right)"
            exp = self.right.to_latex(0)
            return f"{base}^{{{exp}}}"
        if self.op == "*":
            l_s = self.left.to_latex(2)
            r_s = self.right.to_latex(2)
            if isinstance(self.left, Num) and not isinstance(self.right, Num):
                if abs(self.left.val - 1.0) < 1e-9:
                    s = r_s
                elif abs(self.left.val + 1.0) < 1e-9:
                    s = f"-{r_s}"
                else:
                    s = f"{l_s}{r_s}" if isinstance(self.right, (Var, Func)) or (isinstance(self.right, BinOp) and self.right.op == "^" and isinstance(self.right.left, Var)) else f"{l_s} \\cdot {r_s}"
            else:
                s = f"{l_s} \\cdot {r_s}"
            return f"\\left({s}\\right)" if parent_prec > p else s
        l_s = self.left.to_latex(p)
        r_s = self.right.to_latex(p + (1 if self.op == "-" else 0))
        if self.op == "+" and r_s.startswith("-"):
            s = f"{l_s} - {r_s[1:]}"
        else:
            s = f"{l_s} {self.op} {r_s}"
        return f"\\left({s}\\right)" if parent_prec > p else s

    def to_plain(self, parent_prec: int = 0) -> str:
        p = self._prec()
        l_s = self.left.to_plain(p)
        r_s = self.right.to_plain(p + (1 if self.op in ("-", "/") else 0))
        s = f"{l_s}{self.op}{r_s}" if self.op == "^" else f"{l_s} {self.op} {r_s}"
        return f"({s})" if parent_prec > p else s

    def vars(self) -> set:
        return self.left.vars() | self.right.vars()


@dataclass(frozen=True)
class Func(Expr):
    name: str
    arg: Expr

    def diff(self, var: str) -> Expr:
        u = self.arg
        du = u.diff(var)
        n = self.name
        if n == "sin":
            outer = Func("cos", u)
        elif n == "cos":
            outer = Neg(Func("sin", u))
        elif n == "tan":
            outer = BinOp("^", Func("sec", u), Num(2.0))
        elif n == "sec":
            outer = BinOp("*", Func("sec", u), Func("tan", u))
        elif n == "csc":
            outer = Neg(BinOp("*", Func("csc", u), Func("cot", u)))
        elif n == "cot":
            outer = Neg(BinOp("^", Func("csc", u), Num(2.0)))
        elif n == "exp":
            outer = Func("exp", u)
        elif n == "ln":
            outer = BinOp("/", Num(1.0), u)
        elif n == "log":
            outer = BinOp("/", Num(1.0), BinOp("*", u, Func("ln", Num(10.0))))
        elif n == "sqrt":
            outer = BinOp("/", Num(1.0), BinOp("*", Num(2.0), Func("sqrt", u)))
        elif n == "asin":
            outer = BinOp("/", Num(1.0), Func("sqrt", BinOp("-", Num(1.0), BinOp("^", u, Num(2.0)))))
        elif n == "acos":
            outer = BinOp("/", Num(-1.0), Func("sqrt", BinOp("-", Num(1.0), BinOp("^", u, Num(2.0)))))
        elif n == "atan":
            outer = BinOp("/", Num(1.0), BinOp("+", Num(1.0), BinOp("^", u, Num(2.0))))
        elif n == "sinh":
            outer = Func("cosh", u)
        elif n == "cosh":
            outer = Func("sinh", u)
        elif n == "tanh":
            outer = BinOp("/", Num(1.0), BinOp("^", Func("cosh", u), Num(2.0)))
        else:
            outer = BinOp("/", Num(1.0), Num(1.0))
        return simplify(BinOp("*", outer, du))

    def eval_c(self, env: Dict[str, complex]) -> complex:
        v = self.arg.eval_c(env)
        n = self.name
        if n == "sin":
            return cmath.sin(v)
        if n == "cos":
            return cmath.cos(v)
        if n == "tan":
            return cmath.tan(v)
        if n == "sec":
            return 1.0 / cmath.cos(v)
        if n == "csc":
            return 1.0 / cmath.sin(v)
        if n == "cot":
            return 1.0 / cmath.tan(v)
        if n == "asin":
            return cmath.asin(v)
        if n == "acos":
            return cmath.acos(v)
        if n == "atan":
            return cmath.atan(v)
        if n == "sinh":
            return cmath.sinh(v)
        if n == "cosh":
            return cmath.cosh(v)
        if n == "tanh":
            return cmath.tanh(v)
        if n == "exp":
            return cmath.exp(v)
        if n == "ln":
            return cmath.log(v)
        if n == "log":
            return cmath.log10(v)
        if n == "sqrt":
            if abs(v.imag) < 1e-12 and v.real >= 0:
                return complex(math.sqrt(v.real), 0.0)
            return cmath.sqrt(v)
        if n == "abs":
            return complex(abs(v), 0.0)
        raise ValueError(f"Unknown function {n}")

    def to_latex(self, parent_prec: int = 0) -> str:
        if self.name == "sqrt":
            return f"\\sqrt{{{self.arg.to_latex(0)}}}"
        if self.name == "abs":
            return f"\\left|{self.arg.to_latex(0)}\\right|"
        if self.name == "exp":
            return f"e^{{{self.arg.to_latex(0)}}}"
        return f"\\{self.name}\\left({self.arg.to_latex(0)}\\right)"

    def to_plain(self, parent_prec: int = 0) -> str:
        return f"{self.name}({self.arg.to_plain(0)})"

    def vars(self) -> set:
        return self.arg.vars()


def simplify(e: Expr) -> Expr:
    """Recursively simplify an algebraic AST."""
    if isinstance(e, (Num, Var)):
        return e
    if isinstance(e, Neg):
        a = simplify(e.arg)
        if isinstance(a, Num):
            return Num(-a.val)
        if isinstance(a, Neg):
            return a.arg
        if isinstance(a, BinOp) and a.op == "*" and isinstance(a.left, Num):
            return simplify(BinOp("*", Num(-a.left.val), a.right))
        return Neg(a)
    if isinstance(e, Func):
        a = simplify(e.arg)
        if e.name == "ln" and isinstance(a, Var) and a.name == "e":
            return Num(1.0)
        return Func(e.name, a)
    if isinstance(e, BinOp):
        l = simplify(e.left)
        r = simplify(e.right)
        if isinstance(l, Num) and isinstance(r, Num):
            if e.op == "+":
                return Num(l.val + r.val)
            if e.op == "-":
                return Num(l.val - r.val)
            if e.op == "*":
                return Num(l.val * r.val)
            if e.op == "/" and abs(r.val) > 1e-12:
                return Num(l.val / r.val)
            if e.op == "^":
                if l.val >= 0 or abs(r.val - round(r.val)) < 1e-9:
                    return Num(l.val ** r.val)

        if e.op == "+":
            if isinstance(l, Num) and abs(l.val) < 1e-12:
                return r
            if isinstance(r, Num) and abs(r.val) < 1e-12:
                return l
            if isinstance(r, Neg):
                return simplify(BinOp("-", l, r.arg))
        elif e.op == "-":
            if isinstance(r, Num) and abs(r.val) < 1e-12:
                return l
            if isinstance(l, Num) and abs(l.val) < 1e-12:
                return simplify(Neg(r))
            if l == r:
                return Num(0.0)
        elif e.op == "*":
            if (isinstance(l, Num) and abs(l.val) < 1e-12) or (isinstance(r, Num) and abs(r.val) < 1e-12):
                return Num(0.0)
            if isinstance(l, Num) and abs(l.val - 1.0) < 1e-12:
                return r
            if isinstance(r, Num) and abs(r.val - 1.0) < 1e-12:
                return l
            if isinstance(l, Num) and abs(l.val + 1.0) < 1e-12:
                return simplify(Neg(r))
            if isinstance(r, Num) and abs(r.val + 1.0) < 1e-12:
                return simplify(Neg(l))
            if isinstance(r, Num) and not isinstance(l, Num):
                return simplify(BinOp("*", r, l))
            if isinstance(l, Num) and isinstance(r, BinOp) and r.op == "*" and isinstance(r.left, Num):
                return simplify(BinOp("*", Num(l.val * r.left.val), r.right))
            if isinstance(r, Neg):
                return simplify(Neg(BinOp("*", l, r.arg)))
            if isinstance(l, Neg):
                return simplify(Neg(BinOp("*", l.arg, r)))
        elif e.op == "/":
            if isinstance(l, Num) and abs(l.val) < 1e-12:
                return Num(0.0)
            if isinstance(r, Num) and abs(r.val - 1.0) < 1e-12:
                return l
        elif e.op == "^":
            if isinstance(r, Num) and abs(r.val) < 1e-12:
                return Num(1.0)
            if isinstance(r, Num) and abs(r.val - 1.0) < 1e-12:
                return l
            if isinstance(l, Num) and abs(l.val) < 1e-12:
                return Num(0.0)
            if isinstance(l, Num) and abs(l.val - 1.0) < 1e-12:
                return Num(1.0)
        return BinOp(e.op, l, r)
    return e


def _tokenize(expr_str: str) -> List[Tuple[str, str]]:
    s = preprocess_math_input(expr_str).replace("**", "^")
    tokens: List[Tuple[str, str]] = []
    i = 0
    n = len(s)
    while i < n:
        ch = s[i]
        if ch.isspace():
            i += 1
            continue
        if ch.isdigit() or (ch == "." and i + 1 < n and s[i + 1].isdigit()):
            j = i
            has_dot = False
            while j < n and (s[j].isdigit() or (s[j] == "." and not has_dot)):
                if s[j] == ".":
                    has_dot = True
                j += 1
            tokens.append(("NUM", s[i:j]))
            i = j
            continue
        if ch.isalpha():
            j = i
            while j < n and s[j].isalpha():
                j += 1
            word = s[i:j]
            lw = word.lower()
            if lw in KNOWN_FUNCS:
                tokens.append(("FUNC", lw))
            elif lw in ("pi", "theta"):
                tokens.append(("VAR", lw))
            elif len(word) > 1:
                # Split implicit product like xy, ix, ex, etc., unless it's a known prefix
                # Check if word starts with a known function like sinx -> sin, x
                matched_fn = None
                for fn in sorted(KNOWN_FUNCS, key=len, reverse=True):
                    if lw.startswith(fn) and len(lw) > len(fn):
                        matched_fn = fn
                        break
                if matched_fn:
                    tokens.append(("FUNC", matched_fn))
                    rest = word[len(matched_fn):]
                    for c in rest:
                        tokens.append(("VAR", c))
                else:
                    for c in word:
                        tokens.append(("VAR", c))
            else:
                tokens.append(("VAR", word))
            i = j
            continue
        if ch in "+-*/^()":
            tokens.append((ch, ch))
            i += 1
            continue
        raise ValueError(f"Unexpected character '{ch}' in expression '{expr_str}'")

    # Insert implicit multiplication tokens
    out: List[Tuple[str, str]] = []
    for tok in tokens:
        if out:
            prev_t = out[-1][0]
            curr_t = tok[0]
            if prev_t in ("NUM", "VAR", ")") and curr_t in ("VAR", "FUNC", "(", "NUM"):
                if not (prev_t == "NUM" and curr_t == "NUM"):
                    out.append(("*", "*"))
        out.append(tok)
    return out


class _Parser:
    def __init__(self, tokens: List[Tuple[str, str]]):
        self.tokens = tokens
        self.pos = 0

    def peek(self) -> Optional[Tuple[str, str]]:
        return self.tokens[self.pos] if self.pos < len(self.tokens) else None

    def consume(self, expected: Optional[str] = None) -> Tuple[str, str]:
        tok = self.peek()
        if not tok:
            raise ValueError("Unexpected end of expression")
        if expected and tok[0] != expected:
            raise ValueError(f"Expected '{expected}', got '{tok[1]}'")
        self.pos += 1
        return tok

    def parse(self) -> Expr:
        res = self.parse_add()
        if self.peek() is not None:
            raise ValueError(f"Unexpected token '{self.peek()[1]}'")
        return res

    def parse_add(self) -> Expr:
        node = self.parse_mul()
        while self.peek() and self.peek()[0] in ("+", "-"):
            op = self.consume()[0]
            right = self.parse_mul()
            node = BinOp(op, node, right)
        return node

    def parse_mul(self) -> Expr:
        node = self.parse_unary()
        while self.peek() and self.peek()[0] in ("*", "/"):
            op = self.consume()[0]
            right = self.parse_unary()
            node = BinOp(op, node, right)
        return node

    def parse_unary(self) -> Expr:
        if self.peek() and self.peek()[0] == "+":
            self.consume()
            return self.parse_unary()
        if self.peek() and self.peek()[0] == "-":
            self.consume()
            return Neg(self.parse_unary())
        return self.parse_pow()

    def parse_pow(self) -> Expr:
        base = self.parse_primary()
        if self.peek() and self.peek()[0] == "^":
            self.consume()
            exp = self.parse_unary()
            return BinOp("^", base, exp)
        return base

    def parse_primary(self) -> Expr:
        tok = self.peek()
        if not tok:
            raise ValueError("Unexpected end of expression")
        kind, val = tok
        if kind == "NUM":
            self.consume()
            return Num(float(val))
        if kind == "VAR":
            self.consume()
            return Var(val)
        if kind == "FUNC":
            self.consume()
            if self.peek() and self.peek()[0] == "(":
                self.consume("(")
                arg = self.parse_add()
                self.consume(")")
                return Func(val, arg)
            # Support shorthand like sin x or sin^2(x)
            if self.peek() and self.peek()[0] == "^":
                self.consume("^")
                pw = self.parse_primary()
                if self.peek() and self.peek()[0] == "(":
                    self.consume("(")
                    arg = self.parse_add()
                    self.consume(")")
                else:
                    arg = self.parse_primary()
                return BinOp("^", Func(val, arg), pw)
            arg = self.parse_primary()
            return Func(val, arg)
        if kind == "(":
            self.consume("(")
            node = self.parse_add()
            self.consume(")")
            return node
        raise ValueError(f"Unexpected token '{val}'")


def parse_expr(text: str) -> Expr:
    tokens = _tokenize(text)
    if not tokens:
        raise ValueError("Empty expression")
    return _Parser(tokens).parse()


def safe_eval_real(expr: Expr, env: Dict[str, float]) -> Optional[float]:
    try:
        z = expr.eval_c({k: complex(v, 0.0) for k, v in env.items()})
        if abs(z.imag) > 1e-6 or not math.isfinite(z.real):
            return None
        return float(z.real)
    except Exception:
        return None


# ---------------------------------------------------------------------------
# Polynomial Extraction & Root Finding
# ---------------------------------------------------------------------------

def extract_polynomial(expr: Expr, var: str = "x") -> Optional[Dict[int, float]]:
    """Return {degree: coeff} if expr is a polynomial in `var`, else None."""
    if isinstance(expr, Num):
        return {0: expr.val}
    if isinstance(expr, Var):
        if expr.name == var:
            return {1: 1.0}
        if expr.name == "pi":
            return {0: math.pi}
        if expr.name == "e":
            return {0: math.e}
        return None
    if isinstance(expr, Neg):
        p = extract_polynomial(expr.arg, var)
        return {k: -v for k, v in p.items()} if p is not None else None
    if isinstance(expr, BinOp):
        lp = extract_polynomial(expr.left, var)
        rp = extract_polynomial(expr.right, var)
        if lp is None or rp is None:
            return None
        if expr.op == "+":
            out = dict(lp)
            for k, v in rp.items():
                out[k] = out.get(k, 0.0) + v
            return {k: v for k, v in out.items() if abs(v) > 1e-12} or {0: 0.0}
        if expr.op == "-":
            out = dict(lp)
            for k, v in rp.items():
                out[k] = out.get(k, 0.0) - v
            return {k: v for k, v in out.items() if abs(v) > 1e-12} or {0: 0.0}
        if expr.op == "*":
            out: Dict[int, float] = {}
            for k1, v1 in lp.items():
                for k2, v2 in rp.items():
                    out[k1 + k2] = out.get(k1 + k2, 0.0) + v1 * v2
            return {k: v for k, v in out.items() if abs(v) > 1e-12} or {0: 0.0}
        if expr.op == "/":
            if set(rp.keys()) == {0} and abs(rp[0]) > 1e-12:
                return {k: v / rp[0] for k, v in lp.items()}
            return None
        if expr.op == "^":
            if set(rp.keys()) == {0}:
                n = rp[0]
                if abs(n - round(n)) < 1e-9 and 0 <= int(round(n)) <= 8:
                    deg = int(round(n))
                    res = {0: 1.0}
                    for _ in range(deg):
                        nxt: Dict[int, float] = {}
                        for k1, v1 in res.items():
                            for k2, v2 in lp.items():
                                nxt[k1 + k2] = nxt.get(k1 + k2, 0.0) + v1 * v2
                        res = nxt
                    return res
            return None
    return None


def durand_kerner_roots(coeffs: List[float]) -> List[complex]:
    """Find all complex roots of polynomial coeffs[0]*x^n + ... + coeffs[n] = 0."""
    while len(coeffs) > 1 and abs(coeffs[0]) < 1e-12:
        coeffs = coeffs[1:]
    n = len(coeffs) - 1
    if n <= 0:
        return []
    lead = coeffs[0]
    p = [c / lead for c in coeffs]

    def poly_eval(z: complex) -> complex:
        acc = complex(0.0, 0.0)
        for c in p:
            acc = acc * z + c
        return acc

    if n == 1:
        return [complex(-p[1], 0.0)]
    if n == 2:
        b, c = p[1], p[2]
        disc = cmath.sqrt(b * b - 4 * c)
        return [(-b + disc) / 2, (-b - disc) / 2]

    roots = [complex(0.4, 0.9) ** k for k in range(n)]
    for _ in range(250):
        max_delta = 0.0
        new_roots = list(roots)
        for i in range(n):
            denom = complex(1.0, 0.0)
            for j in range(n):
                if i != j:
                    denom *= (roots[i] - roots[j])
            if abs(denom) < 1e-14:
                continue
            delta = poly_eval(roots[i]) / denom
            new_roots[i] = roots[i] - delta
            max_delta = max(max_delta, abs(delta))
        roots = new_roots
        if max_delta < 1e-11:
            break
    # Clean near-zero imaginary parts
    cleaned = []
    for r in roots:
        re_v = 0.0 if abs(r.real) < 1e-8 else r.real
        im_v = 0.0 if abs(r.imag) < 1e-7 else r.imag
        cleaned.append(complex(re_v, im_v))
    return cleaned


def poly_to_latex(poly: Dict[int, float], var: str = "x") -> str:
    terms = []
    for deg in sorted(poly.keys(), reverse=True):
        c = poly[deg]
        if abs(c) < 1e-11:
            continue
        sign = "-" if c < 0 else "+"
        ac = abs(c)
        if deg == 0:
            body = fmt_num(ac)
        elif deg == 1:
            body = var if abs(ac - 1.0) < 1e-9 else f"{fmt_num(ac)}{var}"
        else:
            body = f"{var}^{{{deg}}}" if abs(ac - 1.0) < 1e-9 else f"{fmt_num(ac)}{var}^{{{deg}}}"
        if not terms:
            terms.append(f"-{body}" if sign == "-" else body)
        else:
            terms.append(f" {sign} {body}")
    return "".join(terms) or "0"


# ---------------------------------------------------------------------------
# Graph Builders (2D Cartesian, Polar, Conic, Inequality, 3D Surface/Vector/Curve, Complex)
# ---------------------------------------------------------------------------

def sample_2d_curve(
    expr: Expr,
    var: str = "x",
    x_min: float = -10.0,
    x_max: float = 10.0,
    samples: int = 240,
    y_clip: float = 120.0,
) -> Tuple[List[float], List[Optional[float]]]:
    xs: List[float] = []
    ys: List[Optional[float]] = []
    step = (x_max - x_min) / max(samples - 1, 1)
    for idx in range(samples):
        xv = x_min + idx * step
        yv = safe_eval_real(expr, {var: xv})
        xs.append(round(xv, 5))
        if yv is None or abs(yv) > y_clip:
            ys.append(None)
        else:
            ys.append(round(yv, 5))
    return xs, ys


def find_key_points_2d(expr: Expr, var: str = "x", x_min: float = -10.0, x_max: float = 10.0) -> List[Dict[str, Any]]:
    """Detect y-intercept, x-intercepts (zeros), and local extrema on [x_min, x_max]."""
    points: List[Dict[str, Any]] = []
    # y-intercept
    if x_min <= 0 <= x_max:
        y0 = safe_eval_real(expr, {var: 0.0})
        if y0 is not None and abs(y0) < 80:
            points.append({"x": 0.0, "y": round(y0, 4), "label": f"y-int (0, {fmt_num_plain(y0)})", "kind": "intercept"})

    # Scan for x-intercepts and local extrema
    n = 300
    step = (x_max - x_min) / n
    vals: List[Tuple[float, Optional[float]]] = [
        (x_min + k * step, safe_eval_real(expr, {var: x_min + k * step}))
        for k in range(n + 1)
    ]

    # Zeros via sign change + bisection
    zeros_found: List[float] = []
    for k in range(n):
        x1, y1 = vals[k]
        x2, y2 = vals[k + 1]
        if y1 is None or y2 is None:
            continue
        if abs(y1) < 1e-6:
            z = x1
        elif y1 * y2 < 0 and abs(y1 - y2) < 50:
            lo, hi, flo = x1, x2, y1
            for _ in range(28):
                mid = (lo + hi) / 2
                fm = safe_eval_real(expr, {var: mid})
                if fm is None:
                    break
                if flo * fm <= 0:
                    hi = mid
                else:
                    lo, flo = mid, fm
            z = (lo + hi) / 2
        else:
            continue
        if all(abs(z - prev) > 0.08 for prev in zeros_found):
            zeros_found.append(z)
            if len(zeros_found) <= 6:
                points.append({"x": round(z, 4), "y": 0.0, "label": f"Root ({fmt_num_plain(z)}, 0)", "kind": "root"})

    # Local extrema
    extrema_found: List[float] = []
    for k in range(1, n):
        _, y_prev = vals[k - 1]
        x_cur, y_cur = vals[k]
        _, y_next = vals[k + 1]
        if y_prev is None or y_cur is None or y_next is None:
            continue
        if abs(y_cur) > 80:
            continue
        is_max = y_cur > y_prev and y_cur > y_next
        is_min = y_cur < y_prev and y_cur < y_next
        if is_max or is_min:
            if all(abs(x_cur - prev) > 0.15 for prev in extrema_found):
                extrema_found.append(x_cur)
                kind = "Local Max" if is_max else "Local Min"
                if len(extrema_found) <= 4:
                    points.append({
                        "x": round(x_cur, 4),
                        "y": round(y_cur, 4),
                        "label": f"{kind} ({fmt_num_plain(x_cur)}, {fmt_num_plain(y_cur)})",
                        "kind": "extremum",
                    })
    return points


def build_2d_graph(
    title: str,
    curves: List[Dict[str, Any]],
    key_points: Optional[List[Dict[str, Any]]] = None,
    x_label: str = "x",
    y_label: str = "y",
    shaded_region: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    return {
        "dimension": "2d",
        "kind": "cartesian",
        "title": title,
        "x_label": x_label,
        "y_label": y_label,
        "curves": curves,
        "key_points": key_points or [],
        "shaded_region": shaded_region,
    }


def build_complex_graph(
    title: str,
    points: List[Dict[str, Any]],
    vectors: bool = True,
    circle_radius: Optional[float] = None,
    mapping_grid: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    return {
        "dimension": "complex",
        "kind": "argand",
        "title": title,
        "x_label": "Real Axis (Re)",
        "y_label": "Imaginary Axis (Im)",
        "points": points,
        "vectors": vectors,
        "circle_radius": circle_radius,
        "mapping_grid": mapping_grid,
    }


def build_3d_surface_graph(
    expr: Expr,
    title: str,
    x_range: Tuple[float, float] = (-5.0, 5.0),
    y_range: Tuple[float, float] = (-5.0, 5.0),
    grid_n: int = 34,
) -> Dict[str, Any]:
    xs = [round(x_range[0] + i * (x_range[1] - x_range[0]) / (grid_n - 1), 4) for i in range(grid_n)]
    ys = [round(y_range[0] + j * (y_range[1] - y_range[0]) / (grid_n - 1), 4) for j in range(grid_n)]
    z_grid: List[List[Optional[float]]] = []
    for yv in ys:
        row: List[Optional[float]] = []
        for xv in xs:
            zv = safe_eval_real(expr, {"x": xv, "y": yv})
            if zv is None or abs(zv) > 100:
                row.append(None)
            else:
                row.append(round(zv, 4))
        z_grid.append(row)
    return {
        "dimension": "3d",
        "kind": "surface",
        "title": title,
        "x": xs,
        "y": ys,
        "z": z_grid,
        "x_label": "x",
        "y_label": "y",
        "z_label": "z",
    }


# ---------------------------------------------------------------------------
# Specialized Solvers
# ---------------------------------------------------------------------------

def _solve_word_problem(raw: str) -> Optional[Dict[str, Any]]:
    low = raw.lower()
    words = raw.split()
    # Short percentage questions ("What is 15% of 240") are valid word problems too
    if len(words) < 6 and not re.search(r"\d+(?:\.\d+)?\s*%\s*(?:of|off)\s*\$?\d", low):
        return None

    # 1. Compound / Simple Interest
    if "interest" in low or "compounded" in low:
        nums = [float(x) for x in re.findall(r"\d+(?:\.\d+)?", raw)]
        p_match = re.search(r"\$\s*(\d+(?:,\d{3})*(?:\.\d+)?)", raw)
        r_match = re.search(r"(\d+(?:\.\d+)?)\s*%", raw)
        t_match = re.search(r"(\d+(?:\.\d+)?)\s*(?:years?|yrs?)", low)
        if p_match and r_match and t_match:
            P = float(p_match.group(1).replace(",", ""))
            r_pct = float(r_match.group(1))
            r = r_pct / 100.0
            t = float(t_match.group(1))
            is_compound = "compound" in low
            n = 12 if "month" in low else (4 if "quarter" in low else (365 if "daily" in low else 1))
            if is_compound:
                A = P * ((1 + r / n) ** (n * t))
                steps = [
                    {"title": "Identify the given parameters", "explanation": f"Principal P = ${P:,.2f}, annual rate r = {r_pct}% = {r}, time t = {t} years, compounding frequency n = {n}/yr.", "latex": f"P = {fmt_num(P)},\\; r = {r},\\; t = {fmt_num(t)},\\; n = {n}"},
                    {"title": "Apply the Compound Interest Formula", "explanation": "Use the standard compound interest formula.", "latex": r"A = P\left(1 + \frac{r}{n}\right)^{nt}"},
                    {"title": "Substitute and evaluate", "explanation": f"Compute the growth factor over {int(n*t)} compounding periods.", "latex": f"A = {fmt_num(P)}\\left(1 + \\frac{{{r}}}{{{n}}}\\right)^{{{fmt_num(n*t)}}} \\approx \\${A:,.2f}"},
                    {"title": "Find total interest earned", "explanation": "Subtract the initial principal from the final amount.", "latex": f"I = A - P = \\${A - P:,.2f}"},
                ]
                xs = [round(t * k / 40, 2) for k in range(41)]
                ys = [round(P * ((1 + r / n) ** (n * xv)), 2) for xv in xs]
                graph = build_2d_graph(
                    "Compound Interest Growth A(t)",
                    [{"name": "Balance ($)", "x": xs, "y": ys, "color": "#10b981"}],
                    [{"x": t, "y": round(A, 2), "label": f"Final (t={t}, ${A:,.2f})", "kind": "extremum"}],
                    x_label="Time (years)",
                    y_label="Amount ($)",
                )
                return {
                    "topic": "Financial Math (Word Problem)",
                    "difficulty": "Intermediate",
                    "final_answer_latex": f"A \\approx \\${A:,.2f}\\; (\\text{{Interest}} = \\${A-P:,.2f})",
                    "summary": f"After {t} years at {r_pct}% compounded {n}x/year, ${P:,.2f} grows to ${A:,.2f}.",
                    "steps": steps,
                    "graph": graph,
                    "alt_method": "Rule of 72 estimation: your investment approximately doubles every 72 / r_pct years.",
                }
            else:
                I = P * r * t
                A = P + I
                steps = [
                    {"title": "Identify parameters", "explanation": f"P = ${P:,.2f}, r = {r_pct}% = {r}, t = {t} years.", "latex": f"P = {fmt_num(P)},\\; r = {r},\\; t = {fmt_num(t)}"},
                    {"title": "Apply Simple Interest Formula", "explanation": "Simple interest grows linearly with time.", "latex": f"I = P \\cdot r \\cdot t = {fmt_num(P)} \\cdot {r} \\cdot {fmt_num(t)} = \\${I:,.2f}"},
                    {"title": "Compute total balance", "explanation": "Add the interest to the initial principal.", "latex": f"A = P + I = \\${A:,.2f}"},
                ]
                return {
                    "topic": "Financial Math (Word Problem)",
                    "difficulty": "Beginner",
                    "final_answer_latex": f"A = \\${A:,.2f}\\; (I = \\${I:,.2f})",
                    "summary": f"Simple interest earned is ${I:,.2f}, giving a total of ${A:,.2f}.",
                    "steps": steps,
                    "graph": None,
                }

    # 2. Distance / Speed / Time
    if any(k in low for k in ("mph", "km/h", "kmh", "m/s", "speed", "travels", "train", "car")):
        speed_m = re.search(r"(\d+(?:\.\d+)?)\s*(mph|km/h|kmh|m/s|miles per hour|kilometers per hour)", low)
        time_m = re.search(r"(\d+(?:\.\d+)?)\s*(hours?|hrs?|minutes?|mins?|seconds?|secs?)", low)
        dist_m = re.search(r"(\d+(?:\.\d+)?)\s*(miles?|km|kilometers?|meters?|m\b)", low)
        if speed_m and time_m and not dist_m:
            v = float(speed_m.group(1))
            t = float(time_m.group(1))
            t_unit = time_m.group(2)
            v_unit = speed_m.group(2)
            t_adj = t / 60.0 if ("min" in t_unit and "h" in v_unit) else t
            d = v * t_adj
            d_unit = "miles" if "mph" in v_unit or "miles" in v_unit else ("km" if "km" in v_unit else "m")
            xs = [round(t_adj * k / 20, 3) for k in range(21)]
            ys = [round(v * xv, 3) for xv in xs]
            return {
                "topic": "Kinematics & Rate Word Problem",
                "difficulty": "Beginner",
                "final_answer_latex": f"d = {fmt_num(d)}\\;\\text{{{d_unit}}}",
                "summary": f"Traveling at {v} {v_unit} for {t} {t_unit} covers {fmt_num_plain(d)} {d_unit}.",
                "steps": [
                    {"title": "Identify speed and time", "explanation": f"Speed v = {v} {v_unit}, elapsed time t = {fmt_num_plain(t_adj)} (matched to speed time unit).", "latex": f"v = {fmt_num(v)},\\; t = {fmt_num(t_adj)}"},
                    {"title": "Use the Distance-Rate-Time Formula", "explanation": "Distance equals rate multiplied by time.", "latex": r"d = v \cdot t"},
                    {"title": "Compute distance", "explanation": "Multiply rate and time to get total distance.", "latex": f"d = {fmt_num(v)} \\times {fmt_num(t_adj)} = {fmt_num(d)}\\;\\text{{{d_unit}}}"},
                ],
                "graph": build_2d_graph(
                    f"Distance vs Time (v = {v} {v_unit})",
                    [{"name": f"d(t) = {v}t", "x": xs, "y": ys, "color": "#6366f1"}],
                    [{"x": round(t_adj, 3), "y": round(d, 3), "label": f"Destination ({fmt_num_plain(t_adj)}, {fmt_num_plain(d)})", "kind": "extremum"}],
                    x_label="Time",
                    y_label=f"Distance ({d_unit})",
                ),
            }
        if dist_m and speed_m and not time_m:
            d = float(dist_m.group(1))
            v = float(speed_m.group(1))
            t = d / v
            return {
                "topic": "Kinematics & Rate Word Problem",
                "difficulty": "Beginner",
                "final_answer_latex": f"t = {fmt_num(t)}\\;\\text{{hours}}",
                "summary": f"Covering {d} at speed {v} takes {fmt_num_plain(t)} time units.",
                "steps": [
                    {"title": "Identify distance and speed", "explanation": f"Distance d = {d}, speed v = {v}.", "latex": f"d = {fmt_num(d)},\\; v = {fmt_num(v)}"},
                    {"title": "Rearrange d = v · t for time", "explanation": "Divide both sides by speed v.", "latex": f"t = \\frac{{d}}{{v}} = \\frac{{{fmt_num(d)}}}{{{fmt_num(v)}}} = {fmt_num(t)}"},
                ],
                "graph": None,
            }

    # 3. Percentage word problem ("what is 15% of 240", "discount of 20% on $80")
    pct_of = re.search(r"(\d+(?:\.\d+)?)\s*%\s*(?:of|off)\s*\$?(\d+(?:\.\d+)?)", low)
    if pct_of:
        pct = float(pct_of.group(1))
        base = float(pct_of.group(2))
        part = (pct / 100.0) * base
        is_off = "off" in pct_of.group(0) or "discount" in low
        final_val = base - part if is_off else part
        steps = [
            {"title": "Convert percentage to a decimal", "explanation": "Divide the percentage by 100.", "latex": f"{fmt_num(pct)}\\% = \\frac{{{fmt_num(pct)}}}{{100}} = {pct/100.0:.4g}"},
            {"title": "Multiply by the base value", "explanation": f"Calculate {pct}% of {base}.", "latex": f"{pct/100.0:.4g} \\times {fmt_num(base)} = {fmt_num(part)}"},
        ]
        if is_off:
            steps.append({"title": "Subtract discount from original price", "explanation": "Find the discounted final price.", "latex": f"{fmt_num(base)} - {fmt_num(part)} = {fmt_num(final_val)}"})
        return {
            "topic": "Percentages (Word Problem)",
            "difficulty": "Beginner",
            "final_answer_latex": fmt_num(final_val),
            "summary": f"{'After a ' + fmt_num_plain(pct) + '% discount, the value is' if is_off else fmt_num_plain(pct) + '% of ' + fmt_num_plain(base) + ' is'} {fmt_num_plain(final_val)}.",
            "steps": steps,
            "graph": None,
        }

    # 4. Pythagorean / Right Triangle word problem
    if ("triangle" in low or "hypotenuse" in low or "ladder" in low) and ("legs" in low or "sides" in low or "right" in low):
        nums = [float(x) for x in re.findall(r"\d+(?:\.\d+)?", raw)]
        if len(nums) >= 2:
            a, b = nums[0], nums[1]
            c = math.hypot(a, b)
            return {
                "topic": "Geometry (Pythagorean Theorem)",
                "difficulty": "Beginner",
                "final_answer_latex": f"c = {fmt_num(c)}",
                "summary": f"For legs a = {fmt_num_plain(a)} and b = {fmt_num_plain(b)}, the hypotenuse is c = {fmt_num_plain(c)}.",
                "steps": [
                    {"title": "State the Pythagorean Theorem", "explanation": "In a right triangle, the sum of the squares of the legs equals the square of the hypotenuse.", "latex": r"a^2 + b^2 = c^2"},
                    {"title": "Substitute the known leg lengths", "explanation": f"Plug in a = {fmt_num_plain(a)} and b = {fmt_num_plain(b)}.", "latex": f"{fmt_num(a)}^2 + {fmt_num(b)}^2 = {fmt_num(a*a)} + {fmt_num(b*b)} = {fmt_num(a*a + b*b)}"},
                    {"title": "Take the positive square root", "explanation": "Lengths must be positive.", "latex": f"c = \\sqrt{{{fmt_num(a*a + b*b)}}} = {fmt_num(c)}"},
                ],
                "graph": build_2d_graph(
                    f"Right Triangle (a={fmt_num_plain(a)}, b={fmt_num_plain(b)}, c={fmt_num_plain(c)})",
                    [{"name": "Triangle", "x": [0, a, 0, 0], "y": [0, 0, b, 0], "color": "#6366f1"}],
                    [
                        {"x": a, "y": 0, "label": f"({fmt_num_plain(a)}, 0)", "kind": "intercept"},
                        {"x": 0, "y": b, "label": f"(0, {fmt_num_plain(b)})", "kind": "intercept"},
                    ],
                ),
            }
    return None


def _solve_matrix_or_vector(raw: str) -> Optional[Dict[str, Any]]:
    low = raw.lower()
    # 3D Vector operations: <a,b,c> dot/cross <d,e,f> or (a,b,c) x (d,e,f)
    vec_matches = re.findall(r"[<\[\(]\s*(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)\s*[>\]\)]", raw)
    if len(vec_matches) == 2 and any(k in low for k in ("cross", "dot", "angle", "vector", "×", " x ", "·", "+")):
        v1 = [float(c) for c in vec_matches[0]]
        v2 = [float(c) for c in vec_matches[1]]
        dot_val = sum(a * b for a, b in zip(v1, v2))
        cross_val = [
            v1[1] * v2[2] - v1[2] * v2[1],
            v1[2] * v2[0] - v1[0] * v2[2],
            v1[0] * v2[1] - v1[1] * v2[0],
        ]
        m1 = math.sqrt(sum(a * a for a in v1))
        m2 = math.sqrt(sum(b * b for b in v2))
        cos_ang = max(-1.0, min(1.0, dot_val / (m1 * m2))) if m1 * m2 > 1e-12 else 0.0
        angle_deg = math.degrees(math.acos(cos_ang))

        is_cross = "cross" in low or "×" in raw or " x " in low
        steps = [
            {"title": "Identify the 3D vectors", "explanation": "Write both vectors in component form.", "latex": f"\\vec{{u}} = \\langle {fmt_num(v1[0])}, {fmt_num(v1[1])}, {fmt_num(v1[2])} \\rangle,\\quad \\vec{{v}} = \\langle {fmt_num(v2[0])}, {fmt_num(v2[1])}, {fmt_num(v2[2])} \\rangle"},
        ]
        if is_cross:
            steps.extend([
                {"title": "Set up the 3×3 determinant for the cross product", "explanation": "Expand along the first row (i, j, k).", "latex": r"\vec{u} \times \vec{v} = \begin{vmatrix}\mathbf{i} & \mathbf{j} & \mathbf{k} \\ u_1 & u_2 & u_3 \\ v_1 & v_2 & v_3\end{vmatrix}"},
                {"title": "Compute each component", "explanation": "Calculate the 2×2 minors carefully with alternating signs.", "latex": f"\\langle ({fmt_num(v1[1])})({fmt_num(v2[2])})-({fmt_num(v1[2])})({fmt_num(v2[1])}),\\; ({fmt_num(v1[2])})({fmt_num(v2[0])})-({fmt_num(v1[0])})({fmt_num(v2[2])}),\\; ({fmt_num(v1[0])})({fmt_num(v2[1])})-({fmt_num(v1[1])})({fmt_num(v2[0])}) \\rangle"},
                {"title": "Final Cross Product (Orthogonal Vector)", "explanation": f"This vector is perpendicular to both u and v. (Bonus: u·v = {fmt_num_plain(dot_val)}, angle = {angle_deg:.1f}°).", "latex": f"\\vec{{u}} \\times \\vec{{v}} = \\langle {fmt_num(cross_val[0])}, {fmt_num(cross_val[1])}, {fmt_num(cross_val[2])} \\rangle"},
            ])
            ans_latex = f"\\langle {fmt_num(cross_val[0])}, {fmt_num(cross_val[1])}, {fmt_num(cross_val[2])} \\rangle"
            summary = f"The cross product is <{fmt_num_plain(cross_val[0])}, {fmt_num_plain(cross_val[1])}, {fmt_num_plain(cross_val[2])}>, perpendicular to both vectors."
        else:
            steps.extend([
                {"title": "Multiply corresponding components and sum", "explanation": "Apply the dot product formula u·v = u₁v₁ + u₂v₂ + u₃v₃.", "latex": f"\\vec{{u}} \\cdot \\vec{{v}} = ({fmt_num(v1[0])})({fmt_num(v2[0])}) + ({fmt_num(v1[1])})({fmt_num(v2[1])}) + ({fmt_num(v1[2])})({fmt_num(v2[2])}) = {fmt_num(dot_val)}"},
                {"title": "Geometric interpretation (Angle)", "explanation": f"Using ||u|| = {fmt_num_plain(m1)} and ||v|| = {fmt_num_plain(m2)}, the angle between them is θ ≈ {angle_deg:.2f}°.", "latex": f"\\theta = \\arccos\\left(\\frac{{{fmt_num(dot_val)}}}{{{fmt_num(m1*m2)}}}\\right) \\approx {angle_deg:.2f}^\\circ"},
            ])
            ans_latex = f"\\vec{{u}} \\cdot \\vec{{v}} = {fmt_num(dot_val)}\\; (\\theta \\approx {angle_deg:.1f}^\\circ)"
            summary = f"The dot product is {fmt_num_plain(dot_val)} and the angle between the 3D vectors is {angle_deg:.1f}°."

        vectors_3d = [
            {"name": "u", "to": v1, "color": "#6366f1"},
            {"name": "v", "to": v2, "color": "#10b981"},
        ]
        if is_cross:
            vectors_3d.append({"name": "u × v", "to": cross_val, "color": "#f43f5e"})
        graph = {
            "dimension": "3d",
            "kind": "vectors3d",
            "title": "Interactive 3D Vector Space",
            "vectors": vectors_3d,
            "x_label": "X",
            "y_label": "Y",
            "z_label": "Z",
        }
        return {
            "topic": "Linear Algebra (3D Vectors)",
            "difficulty": "Intermediate",
            "final_answer_latex": ans_latex,
            "summary": summary,
            "steps": steps,
            "graph": graph,
        }

    # 2x2 Matrix operations: [[a,b],[c,d]]
    mat_m = re.search(r"\[\s*\[\s*(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)\s*\]\s*,\s*\[\s*(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)\s*\]\s*\]", raw)
    if mat_m:
        a, b, c, d = [float(x) for x in mat_m.groups()]
        det = a * d - b * c
        tr = a + d
        mat_l = f"\\begin{{pmatrix}} {fmt_num(a)} & {fmt_num(b)} \\\\ {fmt_num(c)} & {fmt_num(d)} \\end{{pmatrix}}"
        steps = [
            {"title": "Identify the 2×2 matrix A", "explanation": "Read the entries a, b, c, d.", "latex": f"A = {mat_l}"},
            {"title": "Compute the Determinant", "explanation": "For a 2×2 matrix, det(A) = ad - bc.", "latex": f"\\det(A) = ({fmt_num(a)})({fmt_num(d)}) - ({fmt_num(b)})({fmt_num(c)}) = {fmt_num(det)}"},
        ]
        if "eigen" in low:
            disc = tr * tr - 4 * det
            if disc >= 0:
                l1 = (tr + math.sqrt(disc)) / 2
                l2 = (tr - math.sqrt(disc)) / 2
                ans = f"\\lambda_1 = {fmt_num(l1)},\\; \\lambda_2 = {fmt_num(l2)}"
                graph = None
            else:
                z1 = complex(tr / 2, math.sqrt(-disc) / 2)
                z2 = complex(tr / 2, -math.sqrt(-disc) / 2)
                ans = f"\\lambda_1 = {fmt_complex_latex(z1)},\\; \\lambda_2 = {fmt_complex_latex(z2)}"
                graph = build_complex_graph(
                    "Complex Eigenvalues in the Argand Plane",
                    [
                        {"re": z1.real, "im": z1.imag, "label": f"λ₁ = {fmt_num_plain(z1.real)}+{fmt_num_plain(z1.imag)}i", "color": "#6366f1"},
                        {"re": z2.real, "im": z2.imag, "label": f"λ₂ = {fmt_num_plain(z2.real)}{fmt_num_plain(z2.imag)}i", "color": "#ec4899"},
                    ],
                )
            steps.extend([
                {"title": "Form the Characteristic Polynomial", "explanation": "Solve det(A - λI) = λ² - tr(A)λ + det(A) = 0.", "latex": f"\\lambda^2 - ({fmt_num(tr)})\\lambda + ({fmt_num(det)}) = 0"},
                {"title": "Solve for Eigenvalues", "explanation": "Apply the quadratic formula to the characteristic polynomial.", "latex": ans},
            ])
            return {
                "topic": "Linear Algebra (Eigenvalues)",
                "difficulty": "Advanced",
                "final_answer_latex": ans,
                "summary": f"Characteristic polynomial is λ² - ({fmt_num_plain(tr)})λ + ({fmt_num_plain(det)}) = 0.",
                "steps": steps,
                "graph": graph,
            }
        if "inv" in low:
            if abs(det) < 1e-12:
                steps.append({"title": "Singular Matrix Check", "explanation": "Because det(A) = 0, the matrix is singular and has no inverse.", "latex": r"A^{-1}\;\text{does not exist}"})
                return {
                    "topic": "Linear Algebra (Matrix Inverse)",
                    "difficulty": "Intermediate",
                    "final_answer_latex": r"\text{No inverse (}\det(A)=0\text{)}",
                    "summary": "The matrix is singular (determinant is 0), so no inverse exists.",
                    "steps": steps,
                    "graph": None,
                }
            inv_l = f"\\begin{{pmatrix}} {fmt_num(d/det)} & {fmt_num(-b/det)} \\\\ {fmt_num(-c/det)} & {fmt_num(a/det)} \\end{{pmatrix}}"
            steps.append({
                "title": "Apply the 2×2 Inverse Formula",
                "explanation": "Swap diagonal entries, negate off-diagonal entries, and divide by det(A).",
                "latex": f"A^{{-1}} = \\frac{{1}}{{{fmt_num(det)}}}\\begin{{pmatrix}} {fmt_num(d)} & {fmt_num(-b)} \\\\ {fmt_num(-c)} & {fmt_num(a)} \\end{{pmatrix}} = {inv_l}",
            })
            return {
                "topic": "Linear Algebra (Matrix Inverse)",
                "difficulty": "Intermediate",
                "final_answer_latex": f"A^{{-1}} = {inv_l}",
                "summary": f"Determinant is {fmt_num_plain(det)}, so A is invertible.",
                "steps": steps,
                "graph": None,
            }
        return {
            "topic": "Linear Algebra (Determinant & Trace)",
            "difficulty": "Intermediate",
            "final_answer_latex": f"\\det(A) = {fmt_num(det)},\\quad \\operatorname{{tr}}(A) = {fmt_num(tr)}",
            "summary": f"For the 2×2 matrix A, det(A) = {fmt_num_plain(det)} and trace = {fmt_num_plain(tr)}.",
            "steps": steps,
            "graph": None,
        }
    return None


def _solve_3d_surface_or_curve(raw: str) -> Optional[Dict[str, Any]]:
    s = preprocess_math_input(raw)
    # Parametric 3D curve: (cos(t), sin(t), t)
    pm = re.match(r"^(?:curve|plot|graph|parametric)?\s*(?:r\(t\)\s*=\s*)?[\(\[]\s*([^,]+)\s*,\s*([^,]+)\s*,\s*([^,\)\]]+)\s*[\)\]]$", s, re.I)
    if pm and "t" in s.lower():
        try:
            ex, ey, ez = parse_expr(pm.group(1)), parse_expr(pm.group(2)), parse_expr(pm.group(3))
            ts = [k * (4 * math.pi) / 160 for k in range(161)]
            xs = [round(safe_eval_real(ex, {"t": tv}) or 0.0, 4) for tv in ts]
            ys = [round(safe_eval_real(ey, {"t": tv}) or 0.0, 4) for tv in ts]
            zs = [round(safe_eval_real(ez, {"t": tv}) or 0.0, 4) for tv in ts]
            dx, dy, dz = simplify(ex.diff("t")), simplify(ey.diff("t")), simplify(ez.diff("t"))
            return {
                "topic": "Multivariable Calculus (3D Space Curve)",
                "difficulty": "Advanced",
                "final_answer_latex": f"\\vec{{r}}'(t) = \\left\\langle {dx.to_latex()},\\; {dy.to_latex()},\\; {dz.to_latex()} \\right\\rangle",
                "summary": "Computed tangent velocity vector r'(t) and rendered the interactive 3D spatial curve.",
                "steps": [
                    {"title": "Identify parametric components", "explanation": "Extract x(t), y(t), and z(t) from the space curve.", "latex": f"x(t) = {ex.to_latex()},\\quad y(t) = {ey.to_latex()},\\quad z(t) = {ez.to_latex()}"},
                    {"title": "Differentiate component-wise for tangent vector", "explanation": "Find the velocity vector r'(t) = <x'(t), y'(t), z'(t)>.", "latex": f"\\vec{{r}}'(t) = \\left\\langle {dx.to_latex()},\\; {dy.to_latex()},\\; {dz.to_latex()} \\right\\rangle"},
                ],
                "graph": {
                    "dimension": "3d",
                    "kind": "curve3d",
                    "title": f"3D Space Curve r(t) = ({ex.to_plain()}, {ey.to_plain()}, {ez.to_plain()})",
                    "x": xs,
                    "y": ys,
                    "z": zs,
                    "x_label": "x(t)",
                    "y_label": "y(t)",
                    "z_label": "z(t)",
                },
            }
        except Exception:
            pass

    # 3D surface: z = f(x, y) or f(x, y) = ...
    m = re.match(r"^(?:plot|graph|sketch|surface|3d)?\s*(?:z|f\s*\(\s*x\s*,\s*y\s*\))\s*=\s*(.+)$", s, re.I)
    if m:
        rhs = m.group(1).strip()
        try:
            expr = parse_expr(rhs)
            vs = expr.vars()
            if vs <= {"x", "y"} and ("x" in vs or "y" in vs):
                fx = simplify(expr.diff("x"))
                fy = simplify(expr.diff("y"))
                graph = build_3d_surface_graph(expr, f"3D Surface: z = {expr.to_plain()}")
                return {
                    "topic": "Multivariable Calculus (3D Surface)",
                    "difficulty": "Advanced",
                    "final_answer_latex": f"\\nabla f(x,y) = \\left\\langle {fx.to_latex()},\\; {fy.to_latex()} \\right\\rangle",
                    "summary": f"Analyzed 3D surface z = {expr.to_plain()}, computed partial derivatives ∂z/∂x and ∂z/∂y, and generated a rotatable 3D surface.",
                    "steps": [
                        {"title": "Define the two-variable surface", "explanation": "Each (x, y) point on the base plane maps to height z = f(x, y).", "latex": f"z = f(x, y) = {expr.to_latex()}"},
                        {"title": "Compute partial derivative with respect to x", "explanation": "Hold y constant and differentiate with respect to x.", "latex": f"\\frac{{\\partial z}}{{\\partial x}} = {fx.to_latex()}"},
                        {"title": "Compute partial derivative with respect to y", "explanation": "Hold x constant and differentiate with respect to y.", "latex": f"\\frac{{\\partial z}}{{\\partial y}} = {fy.to_latex()}"},
                        {"title": "Form the Gradient Vector", "explanation": "The gradient points in the direction of steepest ascent on the 3D surface.", "latex": f"\\nabla f(x,y) = \\left\\langle {fx.to_latex()},\\; {fy.to_latex()} \\right\\rangle"},
                    ],
                    "graph": graph,
                }
        except Exception:
            pass
    return None


def _solve_polar(raw: str) -> Optional[Dict[str, Any]]:
    s = preprocess_math_input(raw)
    m = re.match(r"^(?:plot|graph|sketch|polar)?\s*r(?:\s*\(\s*theta\s*\))?\s*=\s*(.+)$", s, re.I)
    if not m:
        return None
    rhs = m.group(1).strip()
    try:
        expr = parse_expr(rhs)
        if not (expr.vars() <= {"theta", "t"}):
            return None
        var = "theta" if "theta" in expr.vars() else ("t" if "t" in expr.vars() else "theta")
        n = 360
        thetas = [2 * math.pi * k / n for k in range(n + 1)]
        rs = []
        xs = []
        ys = []
        max_r = 0.0
        for th in thetas:
            rv = safe_eval_real(expr, {var: th})
            if rv is None:
                rs.append(None)
                xs.append(None)
                ys.append(None)
            else:
                rs.append(round(rv, 4))
                xs.append(round(rv * math.cos(th), 4))
                ys.append(round(rv * math.sin(th), 4))
                max_r = max(max_r, abs(rv))
        dr = simplify(expr.diff(var))
        return {
            "topic": "Trigonometry & Polar Coordinates",
            "difficulty": "Intermediate",
            "final_answer_latex": f"r(\\theta) = {expr.to_latex()},\\quad \\frac{{dr}}{{d\\theta}} = {dr.to_latex()}",
            "summary": f"Plotted the polar curve r(θ) = {expr.to_plain()} with maximum radius {fmt_num_plain(max_r)}.",
            "steps": [
                {"title": "Identify the Polar Equation", "explanation": "In polar coordinates, r is the signed distance from the origin at angle θ.", "latex": f"r(\\theta) = {expr.to_latex()}"},
                {"title": "Convert to Cartesian Parametric Form", "explanation": "Map polar coordinates (r, θ) to Cartesian (x, y) for plotting.", "latex": r"x(\theta) = r(\theta)\cos\theta,\quad y(\theta) = r(\theta)\sin\theta"},
                {"title": "Compute Rate of Change dr/dθ", "explanation": "Differentiate r with respect to θ to locate petals and maximum distance.", "latex": f"\\frac{{dr}}{{d\\theta}} = {dr.to_latex()},\\quad r_{{\\max}} \\approx {fmt_num(max_r)}"},
            ],
            "graph": {
                "dimension": "2d",
                "kind": "polar",
                "title": f"Polar Plot: r = {expr.to_plain()}",
                "r": rs,
                "theta_deg": [round(math.degrees(th), 2) for th in thetas],
                "x": xs,
                "y": ys,
            },
        }
    except Exception:
        return None


def _solve_conic_section(raw: str) -> Optional[Dict[str, Any]]:
    s = preprocess_math_input(raw)
    s_clean = re.sub(r"^(?:plot|graph|sketch|identify|conic)\s+", "", s, flags=re.I)
    if "=" not in s_clean or "x" not in s_clean.lower() or "y" not in s_clean.lower():
        return None

    # Circle: (x-h)^2 + (y-k)^2 = r^2  or  x^2 + y^2 = r^2
    m_circle = re.match(
        r"^(?:\(\s*x\s*([+-]\s*\d+(?:\.\d+)?)?\s*\)\^2|x\^2)\s*\+\s*(?:\(\s*y\s*([+-]\s*\d+(?:\.\d+)?)?\s*\)\^2|y\^2)\s*=\s*(\d+(?:\.\d+)?)$",
        s_clean.replace(" ", ""),
    )
    if m_circle:
        h = -float(m_circle.group(1)) if m_circle.group(1) else 0.0
        k = -float(m_circle.group(2)) if m_circle.group(2) else 0.0
        r2 = float(m_circle.group(3))
        r = math.sqrt(r2)
        ts = [2 * math.pi * i / 180 for i in range(181)]
        xs = [round(h + r * math.cos(t), 4) for t in ts]
        ys = [round(k + r * math.sin(t), 4) for t in ts]
        return {
            "topic": "Analytic Geometry (Circle)",
            "difficulty": "Beginner",
            "final_answer_latex": f"\\text{{Center }}\\left({fmt_num(h)}, {fmt_num(k)}\\right),\\; r = {fmt_num(r)}",
            "summary": f"This is a circle centered at ({fmt_num_plain(h)}, {fmt_num_plain(k)}) with radius r = {fmt_num_plain(r)}.",
            "steps": [
                {"title": "Compare with standard circle equation", "explanation": "A circle has the standard form (x - h)² + (y - k)² = r².", "latex": r"(x - h)^2 + (y - k)^2 = r^2"},
                {"title": "Extract center and radius", "explanation": f"Read h = {fmt_num_plain(h)}, k = {fmt_num_plain(k)}, and r = √{fmt_num_plain(r2)} = {fmt_num_plain(r)}.", "latex": f"C = ({fmt_num(h)}, {fmt_num(k)}),\\quad r = \\sqrt{{{fmt_num(r2)}}} = {fmt_num(r)}"},
                {"title": "Key geometric properties", "explanation": f"Diameter d = {fmt_num_plain(2*r)}, Area = πr² ≈ {math.pi*r2:.2f}, Circumference = 2πr ≈ {2*math.pi*r:.2f}.", "latex": f"\\text{{Area}} = {fmt_num(r2)}\\pi,\\quad C = {fmt_num(2*r)}\\pi"},
            ],
            "graph": build_2d_graph(
                f"Circle: Center ({fmt_num_plain(h)}, {fmt_num_plain(k)}), r = {fmt_num_plain(r)}",
                [{"name": "Circle", "x": xs, "y": ys, "color": "#6366f1"}],
                [
                    {"x": h, "y": k, "label": f"Center ({fmt_num_plain(h)}, {fmt_num_plain(k)})", "kind": "extremum"},
                    {"x": h + r, "y": k, "label": f"({fmt_num_plain(h+r)}, {fmt_num_plain(k)})", "kind": "intercept"},
                    {"x": h, "y": k + r, "label": f"({fmt_num_plain(h)}, {fmt_num_plain(k+r)})", "kind": "intercept"},
                ],
            ),
        }

    # Ellipse or Hyperbola: x^2/A ± y^2/B = 1
    m_eh = re.match(
        r"^x\^2/(\d+(?:\.\d+)?)\s*([+-])\s*y\^2/(\d+(?:\.\d+)?)\s*=\s*1$",
        s_clean.replace(" ", ""),
    )
    if m_eh:
        A, sign, B = float(m_eh.group(1)), m_eh.group(2), float(m_eh.group(3))
        a, b = math.sqrt(A), math.sqrt(B)
        if sign == "+":
            c = math.sqrt(abs(A - B))
            ecc = c / max(a, b)
            ts = [2 * math.pi * i / 180 for i in range(181)]
            xs = [round(a * math.cos(t), 4) for t in ts]
            ys = [round(b * math.sin(t), 4) for t in ts]
            foci = [(c, 0), (-c, 0)] if a >= b else [(0, c), (0, -c)]
            return {
                "topic": "Analytic Geometry (Ellipse)",
                "difficulty": "Intermediate",
                "final_answer_latex": f"a = {fmt_num(a)},\\; b = {fmt_num(b)},\\; c = {fmt_num(c)},\\; e \\approx {ecc:.3f}",
                "summary": f"Ellipse centered at (0,0) with semi-axes a = {fmt_num_plain(a)}, b = {fmt_num_plain(b)}, eccentricity e ≈ {ecc:.3f}.",
                "steps": [
                    {"title": "Identify Ellipse Standard Form", "explanation": "Both squared terms are positive and equal 1.", "latex": f"\\frac{{x^2}}{{{fmt_num(A)}}} + \\frac{{y^2}}{{{fmt_num(B)}}} = 1"},
                    {"title": "Find Semi-Axes", "explanation": "Take square roots of the denominators.", "latex": f"a = \\sqrt{{{fmt_num(A)}}} = {fmt_num(a)},\\quad b = \\sqrt{{{fmt_num(B)}}} = {fmt_num(b)}"},
                    {"title": "Locate Foci and Eccentricity", "explanation": "Compute c = √|a² - b²| and e = c / max(a, b).", "latex": f"c = \\sqrt{{|{fmt_num(A)} - {fmt_num(B)}|}} = {fmt_num(c)},\\quad e = {ecc:.3f}"},
                ],
                "graph": build_2d_graph(
                    f"Ellipse: x²/{fmt_num_plain(A)} + y²/{fmt_num_plain(B)} = 1",
                    [{"name": "Ellipse", "x": xs, "y": ys, "color": "#8b5cf6"}],
                    [
                        {"x": round(foci[0][0], 3), "y": round(foci[0][1], 3), "label": "Focus F₁", "kind": "extremum"},
                        {"x": round(foci[1][0], 3), "y": round(foci[1][1], 3), "label": "Focus F₂", "kind": "extremum"},
                    ],
                ),
            }
        else:
            c = math.sqrt(A + B)
            ecc = c / a
            ts = [-2.0 + 4.0 * i / 120 for i in range(121)]
            xr = [round(a * math.cosh(t), 4) for t in ts]
            yr = [round(b * math.sinh(t), 4) for t in ts]
            xl = [round(-a * math.cosh(t), 4) for t in ts]
            yl = [round(b * math.sinh(t), 4) for t in ts]
            ax = [-2.5 * a, 2.5 * a]
            ay1 = [round((b / a) * xv, 4) for xv in ax]
            ay2 = [round(-(b / a) * xv, 4) for xv in ax]
            return {
                "topic": "Analytic Geometry (Hyperbola)",
                "difficulty": "Intermediate",
                "final_answer_latex": f"a = {fmt_num(a)},\\; b = {fmt_num(b)},\\; y = \\pm\\frac{{{fmt_num(b)}}}{{{fmt_num(a)}}}x",
                "summary": f"Horizontal hyperbola with vertices (±{fmt_num_plain(a)}, 0), foci (±{fmt_num_plain(c)}, 0), and asymptotes y = ±({fmt_num_plain(b)}/{fmt_num_plain(a)})x.",
                "steps": [
                    {"title": "Identify Hyperbola Standard Form", "explanation": "Opposite signs between x² and y² produce a hyperbola.", "latex": f"\\frac{{x^2}}{{{fmt_num(A)}}} - \\frac{{y^2}}{{{fmt_num(B)}}} = 1"},
                    {"title": "Compute Vertices and Foci", "explanation": "c = √(a² + b²) gives the foci along the x-axis.", "latex": f"a = {fmt_num(a)},\\; b = {fmt_num(b)},\\; c = \\sqrt{{{fmt_num(A+B)}}} = {fmt_num(c)},\\; e = {ecc:.3f}"},
                    {"title": "Determine Asymptotes", "explanation": "Asymptotes pass through the origin with slope ±b/a.", "latex": f"y = \\pm \\frac{{{fmt_num(b)}}}{{{fmt_num(a)}}} x"},
                ],
                "graph": build_2d_graph(
                    f"Hyperbola: x²/{fmt_num_plain(A)} - y²/{fmt_num_plain(B)} = 1",
                    [
                        {"name": "Right Branch", "x": xr, "y": yr, "color": "#ec4899"},
                        {"name": "Left Branch", "x": xl, "y": yl, "color": "#ec4899"},
                        {"name": "Asymptote +", "x": ax, "y": ay1, "color": "#94a3b8", "dash": "dash"},
                        {"name": "Asymptote -", "x": ax, "y": ay2, "color": "#94a3b8", "dash": "dash"},
                    ],
                    [
                        {"x": round(a, 3), "y": 0, "label": f"Vertex ({fmt_num_plain(a)}, 0)", "kind": "root"},
                        {"x": round(-a, 3), "y": 0, "label": f"Vertex (-{fmt_num_plain(a)}, 0)", "kind": "root"},
                    ],
                ),
            }
    return None


def _solve_calculus(raw: str) -> Optional[Dict[str, Any]]:
    s = preprocess_math_input(raw)
    low = s.lower()

    # 1. Derivative
    dm = re.match(
        r"^(?:find\s+(?:the\s+)?)?(?:d/d([a-z])|derivative\s+of|differentiate)\s*\(?(.+?)\)?(?:\s+with\s+respect\s+to\s+([a-z]))?$",
        s,
        re.I,
    )
    if dm:
        var = dm.group(1) or dm.group(3) or "x"
        expr_str = dm.group(2).strip()
        # Strip unmatched outer parens if d/dx(expr)
        if expr_str.startswith("(") and expr_str.endswith(")"):
            depth = 0
            balanced = True
            for i, c in enumerate(expr_str):
                if c == "(":
                    depth += 1
                elif c == ")":
                    depth -= 1
                if depth == 0 and i < len(expr_str) - 1:
                    balanced = False
                    break
            if balanced:
                expr_str = expr_str[1:-1]
        try:
            expr = parse_expr(expr_str)
            deriv = simplify(expr.diff(var))
            rules_used = []
            if isinstance(expr, BinOp) and expr.op in ("+", "-"):
                rules_used.append("Sum/Difference Rule: $(u \\pm v)' = u' \\pm v'$")
            if "^" in expr_str:
                rules_used.append("Power Rule: $\\frac{d}{dx}(x^n) = nx^{n-1}$")
            if isinstance(expr, BinOp) and expr.op == "*":
                rules_used.append("Product Rule: $(uv)' = u'v + uv'$")
            if isinstance(expr, BinOp) and expr.op == "/":
                rules_used.append("Quotient Rule: $(u/v)' = (u'v - uv')/v^2$")
            if any(fn in low for fn in ("sin", "cos", "tan", "exp", "ln", "sqrt")):
                rules_used.append("Chain & Elementary Function Rules")
            if not rules_used:
                rules_used.append("Basic Differentiation Rules")

            steps = [
                {"title": "Identify the function to differentiate", "explanation": f"We want the derivative with respect to {var}.", "latex": f"f({var}) = {expr.to_latex()}"},
                {"title": "Select applicable differentiation rules", "explanation": "Apply: " + "; ".join(rules_used), "latex": f"\\frac{{d}}{{d{var}}}\\left[{expr.to_latex()}\\right]"},
                {"title": "Compute and simplify the derivative", "explanation": "Differentiate term-by-term and simplify coefficients.", "latex": f"f'({var}) = {deriv.to_latex()}"},
            ]

            graph = None
            if expr.vars() <= {var}:
                xs, ys = sample_2d_curve(expr, var, -6.0, 6.0)
                dxs, dys = sample_2d_curve(deriv, var, -6.0, 6.0)
                kpts = find_key_points_2d(expr, var, -6.0, 6.0)
                crit_pts = [p for p in kpts if p["kind"] == "extremum"]
                if crit_pts:
                    pts_txt = ", ".join(f"{var} ≈ {fmt_num_plain(p['x'])}" for p in crit_pts[:3])
                    steps.append({
                        "title": "Critical Points & Geometric Meaning",
                        "explanation": f"Where f'({var}) = 0, the tangent line is horizontal (local extrema near {pts_txt}).",
                        "latex": f"f'({var}) = 0 \\implies {pts_txt}",
                    })
                graph = build_2d_graph(
                    f"Function f({var}) and Derivative f'({var})",
                    [
                        {"name": f"f({var})", "x": xs, "y": ys, "color": "#6366f1"},
                        {"name": f"f'({var})", "x": dxs, "y": dys, "color": "#10b981", "dash": "dash"},
                    ],
                    kpts,
                    x_label=var,
                    y_label="y",
                )
            return {
                "topic": "Calculus (Differentiation)",
                "difficulty": "Intermediate",
                "final_answer_latex": f"f'({var}) = {deriv.to_latex()}",
                "summary": f"The derivative of {expr.to_plain()} with respect to {var} is {deriv.to_plain()}.",
                "steps": steps,
                "graph": graph,
                "alt_method": f"You can verify this using the limit definition: f'({var}) = lim_(h→0) [f({var}+h) - f({var})]/h.",
            }
        except Exception:
            pass

    # 2. Integral (Definite or Indefinite)
    im = re.match(
        r"^(?:find\s+(?:the\s+)?)?(?:integrate|integral\s+of)\s+(.+?)(?:\s+d([a-z]))?(?:\s+from\s+(-?\S+)\s+to\s+(-?\S+))?$",
        s,
        re.I,
    )
    if im:
        body = im.group(1).strip()
        var = im.group(2) or "x"
        a_str, b_str = im.group(3), im.group(4)
        # Also support _a^b notation like integrate _0^3 x^2 dx
        bound_m = re.match(r"^_?\(?(-?[^^_\s]+)\)?\^\(?(-?[^\s]+)\)?\s+(.+)$", body)
        if bound_m and not a_str:
            a_str, b_str, body = bound_m.group(1), bound_m.group(2), bound_m.group(3)
        body = re.sub(r"\s*d([a-z])$", "", body).strip()
        try:
            expr = parse_expr(body)
            anti = _symbolic_integrate(expr, var)
            steps = [
                {"title": "Set up the integral", "explanation": f"Integrate f({var}) with respect to {var}.", "latex": f"\\int {expr.to_latex()}\\,d{var}"},
            ]
            if anti is not None:
                steps.append({
                    "title": "Find the Antiderivative F(x)",
                    "explanation": "Apply the reverse power rule and elementary antiderivatives.",
                    "latex": f"F({var}) = {anti.to_latex()} + C",
                })
            if a_str and b_str:
                a_val = safe_eval_real(parse_expr(a_str), {})
                b_val = safe_eval_real(parse_expr(b_str), {})
                if a_val is not None and b_val is not None:
                    area = _simpson_integrate(expr, var, a_val, b_val)
                    steps.append({
                        "title": "Apply Fundamental Theorem of Calculus",
                        "explanation": f"Evaluate F({fmt_num_plain(b_val)}) - F({fmt_num_plain(a_val)}) to find the exact signed area.",
                        "latex": f"\\int_{{{fmt_num(a_val)}}}^{{{fmt_num(b_val)}}} {expr.to_latex()}\\,d{var} = {fmt_num(area)}",
                    })
                    lo, hi = min(a_val, b_val), max(a_val, b_val)
                    pad = max(2.0, (hi - lo) * 0.5)
                    xs, ys = sample_2d_curve(expr, var, lo - pad, hi + pad)
                    sxs, sys_ = sample_2d_curve(expr, var, lo, hi, samples=80)
                    graph = build_2d_graph(
                        f"Definite Integral from {fmt_num_plain(a_val)} to {fmt_num_plain(b_val)} (Area = {fmt_num_plain(area)})",
                        [{"name": f"f({var})", "x": xs, "y": ys, "color": "#6366f1"}],
                        [],
                        x_label=var,
                        y_label="y",
                        shaded_region={"x": sxs, "y": sys_, "name": f"Area = {fmt_num_plain(area)}"},
                    )
                    return {
                        "topic": "Calculus (Definite Integral)",
                        "difficulty": "Intermediate",
                        "final_answer_latex": fmt_num(area),
                        "summary": f"The definite integral of {expr.to_plain()} from {fmt_num_plain(a_val)} to {fmt_num_plain(b_val)} is {fmt_num_plain(area)}.",
                        "steps": steps,
                        "graph": graph,
                    }
            if anti is not None:
                xs, ys = sample_2d_curve(expr, var, -6.0, 6.0)
                axs, ays = sample_2d_curve(anti, var, -6.0, 6.0)
                return {
                    "topic": "Calculus (Indefinite Integral)",
                    "difficulty": "Intermediate",
                    "final_answer_latex": f"{anti.to_latex()} + C",
                    "summary": f"The indefinite integral is {anti.to_plain()} + C.",
                    "steps": steps,
                    "graph": build_2d_graph(
                        f"Integrand f({var}) and Antiderivative F({var})",
                        [
                            {"name": f"f({var})", "x": xs, "y": ys, "color": "#6366f1"},
                            {"name": f"F({var})", "x": axs, "y": ays, "color": "#f59e0b"},
                        ],
                        x_label=var,
                        y_label="y",
                    ),
                }
        except Exception:
            pass

    # 3. Limits: lim_{x->a} f(x) or limit of f(x) as x -> a
    lm = re.search(r"(?:limit\s+of\s+(.+?)\s+as\s+([a-z])\s*->\s*([^\s]+)|lim_?\(?([a-z])\s*->\s*([^\s\)]+)\)?\s+(.+))", s, re.I)
    if lm:
        if lm.group(1):
            expr_str, var, target_str = lm.group(1), lm.group(2), lm.group(3)
        else:
            var, target_str, expr_str = lm.group(4), lm.group(5), lm.group(6)
        try:
            expr = parse_expr(expr_str.strip())
            if target_str.lower() in ("oo", "inf", "infinity"):
                v_big = safe_eval_real(expr, {var: 1e5})
                v_bigger = safe_eval_real(expr, {var: 1e6})
                val = v_bigger if (v_big is not None and v_bigger is not None and abs(v_bigger - v_big) < 1e-2) else None
                ans = fmt_num(val) if val is not None else r"\infty"
                xs, ys = sample_2d_curve(expr, var, 0.5, 25.0)
                return {
                    "topic": "Calculus (Limit at Infinity)",
                    "difficulty": "Intermediate",
                    "final_answer_latex": f"\\lim_{{{var} \\to \\infty}} {expr.to_latex()} = {ans}",
                    "summary": f"As {var} → ∞, the expression approaches {fmt_num_plain(val) if val is not None else '∞'}.",
                    "steps": [
                        {"title": "Analyze end-behavior", "explanation": f"Evaluate {expr.to_plain()} for increasingly large values of {var}.", "latex": f"\\lim_{{{var} \\to \\infty}} {expr.to_latex()}"},
                        {"title": "Determine limiting value", "explanation": "The horizontal asymptote gives the limit.", "latex": f"L = {ans}"},
                    ],
                    "graph": build_2d_graph(f"Limit as {var} → ∞", [{"name": f"f({var})", "x": xs, "y": ys, "color": "#6366f1"}]),
                }
            a = safe_eval_real(parse_expr(target_str), {})
            if a is not None:
                direct = safe_eval_real(expr, {var: a})
                left_v = safe_eval_real(expr, {var: a - 1e-6})
                right_v = safe_eval_real(expr, {var: a + 1e-6})
                steps = [
                    {"title": "Attempt Direct Substitution", "explanation": f"Substitute {var} = {fmt_num_plain(a)} into the expression.", "latex": f"\\lim_{{{var} \\to {fmt_num(a)}}} {expr.to_latex()}"},
                ]
                if direct is not None:
                    lim_val = direct
                    steps.append({"title": "Continuous at target point", "explanation": "Direct substitution yields a finite value directly.", "latex": f"f({fmt_num(a)}) = {fmt_num(lim_val)}"})
                elif left_v is not None and right_v is not None and abs(left_v - right_v) < 1e-3:
                    lim_val = (left_v + right_v) / 2.0
                    # Check if L'Hopital applies (quotient)
                    if isinstance(expr, BinOp) and expr.op == "/":
                        dn = simplify(expr.left.diff(var))
                        dd = simplify(expr.right.diff(var))
                        steps.append({
                            "title": "Apply L'Hôpital's Rule (Indeterminate 0/0 form)",
                            "explanation": "Differentiate numerator and denominator separately, then re-evaluate.",
                            "latex": f"\\lim_{{{var} \\to {fmt_num(a)}}} \\frac{{{dn.to_latex()}}}{{{dd.to_latex()}}} = {fmt_num(lim_val)}",
                        })
                    else:
                        steps.append({"title": "Verify Left- and Right-Hand Limits", "explanation": f"Both sides converge to {fmt_num_plain(lim_val)}.", "latex": f"L^- = L^+ = {fmt_num(lim_val)}"})
                else:
                    lim_val = None
                    steps.append({"title": "Compare One-Sided Limits", "explanation": "Left and right limits diverge or blow up, so the two-sided limit does not exist.", "latex": r"\text{Limit Does Not Exist (DNE)}"})

                xs, ys = sample_2d_curve(expr, var, a - 5.0, a + 5.0)
                kpts = [{"x": round(a, 4), "y": round(lim_val, 4), "label": f"Limit ({fmt_num_plain(a)}, {fmt_num_plain(lim_val)})", "kind": "extremum"}] if lim_val is not None else []
                return {
                    "topic": "Calculus (Limits)",
                    "difficulty": "Intermediate",
                    "final_answer_latex": fmt_num(lim_val) if lim_val is not None else r"\text{DNE}",
                    "summary": f"The limit as {var} → {fmt_num_plain(a)} is {fmt_num_plain(lim_val) if lim_val is not None else 'DNE'}.",
                    "steps": steps,
                    "graph": build_2d_graph(f"Limit of f({var}) as {var} → {fmt_num_plain(a)}", [{"name": f"f({var})", "x": xs, "y": ys, "color": "#6366f1"}], kpts),
                }
        except Exception:
            pass
    return None


def _symbolic_integrate(expr: Expr, var: str) -> Optional[Expr]:
    """Symbolic antiderivative for polynomials, trig, exp, 1/x, and sums/constant multiples."""
    poly = extract_polynomial(expr, var)
    if poly is not None:
        acc: Optional[Expr] = None
        for deg in sorted(poly.keys(), reverse=True):
            c = poly[deg]
            if abs(c) < 1e-12:
                continue
            new_deg = deg + 1
            term = BinOp("*", Num(c / new_deg), BinOp("^", Var(var), Num(float(new_deg))))
            acc = term if acc is None else BinOp("+", acc, term)
        return simplify(acc or Num(0.0))
    if isinstance(expr, BinOp) and expr.op in ("+", "-"):
        li = _symbolic_integrate(expr.left, var)
        ri = _symbolic_integrate(expr.right, var)
        if li is not None and ri is not None:
            return simplify(BinOp(expr.op, li, ri))
    if isinstance(expr, BinOp) and expr.op == "*" and isinstance(expr.left, Num):
        ri = _symbolic_integrate(expr.right, var)
        if ri is not None:
            return simplify(BinOp("*", expr.left, ri))
    if isinstance(expr, Func) and isinstance(expr.arg, Var) and expr.arg.name == var:
        if expr.name == "sin":
            return Neg(Func("cos", Var(var)))
        if expr.name == "cos":
            return Func("sin", Var(var))
        if expr.name == "exp":
            return Func("exp", Var(var))
    if isinstance(expr, BinOp) and expr.op == "/" and isinstance(expr.left, Num) and isinstance(expr.right, Var) and expr.right.name == var:
        return simplify(BinOp("*", expr.left, Func("ln", Func("abs", Var(var)))))
    return None


def _simpson_integrate(expr: Expr, var: str, a: float, b: float, n: int = 200) -> float:
    if n % 2 == 1:
        n += 1
    h = (b - a) / n
    total = (safe_eval_real(expr, {var: a}) or 0.0) + (safe_eval_real(expr, {var: b}) or 0.0)
    for i in range(1, n):
        xv = a + i * h
        yv = safe_eval_real(expr, {var: xv}) or 0.0
        total += (4.0 if i % 2 == 1 else 2.0) * yv
    return total * h / 3.0


def _solve_complex(raw: str) -> Optional[Dict[str, Any]]:
    s = preprocess_math_input(raw)
    low = s.lower()

    # Check if complex nth roots: z^n = w
    rm = re.match(r"^(?:solve\s+)?z\^(\d+)\s*=\s*(.+)$", s, re.I)
    if rm:
        n = int(rm.group(1))
        if 2 <= n <= 12:
            try:
                w = parse_expr(rm.group(2)).eval_c({})
                r = abs(w)
                theta = cmath.phase(w)
                root_r = r ** (1.0 / n)
                roots = [cmath.rect(root_r, (theta + 2 * math.pi * k) / n) for k in range(n)]
                pts = [
                    {"re": round(z.real, 4), "im": round(z.imag, 4), "label": f"z_{k} = {fmt_num_plain(z.real)}{'+' if z.imag>=0 else ''}{fmt_num_plain(z.imag)}i", "color": "#6366f1"}
                    for k, z in enumerate(roots)
                ]
                roots_latex = ",\\; ".join(fmt_complex_latex(z) for z in roots)
                return {
                    "topic": "Complex Analysis (De Moivre's Roots)",
                    "difficulty": "Advanced",
                    "final_answer_latex": roots_latex,
                    "summary": f"Found all {n} complex roots evenly spaced on the circle of radius {fmt_num_plain(root_r)} in the Argand plane.",
                    "steps": [
                        {"title": "Convert right-hand side to Polar Form", "explanation": f"Compute modulus r = |w| = {fmt_num_plain(r)} and argument θ = {math.degrees(theta):.1f}°.", "latex": f"w = {fmt_num(r)} e^{{i({fmt_num(theta)})}}"},
                        {"title": "Apply De Moivre's Root Formula", "explanation": f"Generate k = 0, 1, ..., {n-1} evenly spaced angles.", "latex": f"z_k = {fmt_num(root_r)} e^{{i\\frac{{{fmt_num(theta)} + 2\\pi k}}{{{n}}}}},\\quad k=0,\\dots,{n-1}"},
                        {"title": "List all complex roots", "explanation": "Convert each polar root back to rectangular form a + bi.", "latex": roots_latex},
                    ],
                    "graph": build_complex_graph(f"{n}-th Complex Roots of {rm.group(2)}", pts, vectors=True, circle_radius=round(root_r, 4)),
                }
            except Exception:
                pass

    # Complex mapping f(z) = ...
    fm = re.match(r"^(?:plot|graph|map)?\s*f\s*\(\s*z\s*\)\s*=\s*(.+)$", s, re.I)
    if fm:
        try:
            expr = parse_expr(fm.group(1))
            if expr.vars() <= {"z"}:
                # Map concentric circles & radial rays under w = f(z)
                sample_pts = []
                for rad in (0.5, 1.0, 1.5):
                    for k in range(16):
                        ang = 2 * math.pi * k / 16
                        z = complex(rad * math.cos(ang), rad * math.sin(ang))
                        w = expr.eval_c({"z": z})
                        if math.isfinite(w.real) and math.isfinite(w.imag) and abs(w) < 30:
                            sample_pts.append({
                                "re": round(w.real, 3),
                                "im": round(w.imag, 3),
                                "label": f"f({z.real:.1f}+{z.imag:.1f}i)={w.real:.1f}+{w.imag:.1f}i",
                                "color": "#8b5cf6" if rad == 1.0 else ("#06b6d4" if rad < 1 else "#ec4899"),
                            })
                deriv = simplify(expr.diff("z"))
                return {
                    "topic": "Complex Analysis (Complex Mapping)",
                    "difficulty": "Advanced",
                    "final_answer_latex": f"f(z) = {expr.to_latex()},\\quad f'(z) = {deriv.to_latex()}",
                    "summary": f"Mapped the complex z-plane through w = {expr.to_plain()} and plotted the resulting image points in the Argand plane.",
                    "steps": [
                        {"title": "Analyze the complex function", "explanation": "Evaluate w = u(x,y) + i·v(x,y) for z = x + iy.", "latex": f"w = f(z) = {expr.to_latex()}"},
                        {"title": "Compute complex derivative", "explanation": "Since f(z) is holomorphic, apply standard differentiation rules.", "latex": f"f'(z) = {deriv.to_latex()}"},
                        {"title": "Visualize conformal mapping", "explanation": "Sampled circles |z| = 0.5, 1.0, 1.5 are transformed in the w-plane below.", "latex": r"|z| \in \{0.5, 1.0, 1.5\} \mapsto w = f(z)"},
                    ],
                    "graph": build_complex_graph(f"Complex Mapping: w = {expr.to_plain()}", sample_pts, vectors=False),
                }
        except Exception:
            pass

    # Pure complex expression (contains standalone 'i' or sqrt of negative)
    has_imag = bool(re.search(r"(?<![a-zA-Z])i(?![a-zA-Z])", s)) or bool(re.search(r"sqrt\s*\(\s*-", s))
    if has_imag and "=" not in s and not any(v in re.findall(r"\b[a-z]\b", low) for v in ("x", "y", "t")):
        clean_s = re.sub(r"^(?:simplify|evaluate|calculate|compute|plot|graph|modulus\s+of)\s+", "", s, flags=re.I)
        try:
            expr = parse_expr(clean_s)
            z = expr.eval_c({})
            mod = abs(z)
            arg_rad = cmath.phase(z)
            arg_deg = math.degrees(arg_rad)
            conj = z.conjugate()
            pts = [
                {"re": round(z.real, 4), "im": round(z.imag, 4), "label": f"z = {fmt_num_plain(z.real)}{'+' if z.imag>=0 else ''}{fmt_num_plain(z.imag)}i", "color": "#6366f1"},
            ]
            if abs(z.imag) > 1e-9:
                pts.append({"re": round(conj.real, 4), "im": round(conj.imag, 4), "label": f"z̄ = {fmt_num_plain(conj.real)}{'+' if conj.imag>=0 else ''}{fmt_num_plain(conj.imag)}i", "color": "#94a3b8"})
            return {
                "topic": "Complex Numbers (Argand Plane)",
                "difficulty": "Intermediate",
                "final_answer_latex": fmt_complex_latex(z),
                "summary": f"Result is {fmt_num_plain(z.real)} {'+' if z.imag >= 0 else '-'} {fmt_num_plain(abs(z.imag))}i, with modulus |z| = {fmt_num_plain(mod)} and argument θ = {arg_deg:.1f}°.",
                "steps": [
                    {"title": "Evaluate the complex expression", "explanation": "Use i² = -1 and separate Real and Imaginary components.", "latex": f"z = {expr.to_latex()} = {fmt_complex_latex(z)}"},
                    {"title": "Compute Modulus |z| and Argument θ", "explanation": "Distance from origin is √(a² + b²), angle is atan2(b, a).", "latex": f"|z| = \\sqrt{{{fmt_num(z.real)}^2 + {fmt_num(z.imag)}^2}} = {fmt_num(mod)},\\quad \\theta = {arg_deg:.2f}^\\circ"},
                    {"title": "Polar & Euler Form", "explanation": "Express z in exponential form r·e^(iθ) and note its complex conjugate.", "latex": f"z = {fmt_num(mod)} e^{{i({arg_rad:.3f})}},\\quad \\bar{{z}} = {fmt_complex_latex(conj)}"},
                ],
                "graph": build_complex_graph(
                    f"Argand Diagram: z = {fmt_num_plain(z.real)} {'+' if z.imag>=0 else '-'} {fmt_num_plain(abs(z.imag))}i",
                    pts,
                    vectors=True,
                    circle_radius=round(mod, 4) if mod > 0 else None,
                ),
            }
        except Exception:
            pass
    return None


def _solve_system_of_equations(raw: str) -> Optional[Dict[str, Any]]:
    s = preprocess_math_input(raw)
    s = re.sub(r"^(?:solve\s+(?:the\s+)?system(?:\s+of\s+equations)?[:\s]*)", "", s, flags=re.I)
    parts = [p.strip() for p in re.split(r"[;,\n]+|\band\b", s) if "=" in p]
    if len(parts) != 2:
        return None
    try:
        rows = []
        for eq in parts:
            lhs_s, rhs_s = eq.split("=", 1)
            diff_e = BinOp("-", parse_expr(lhs_s), parse_expr(rhs_s))
            # Evaluate linearly: c + ax + by = 0
            c = safe_eval_real(diff_e, {"x": 0.0, "y": 0.0})
            cx = safe_eval_real(diff_e, {"x": 1.0, "y": 0.0})
            cy = safe_eval_real(diff_e, {"x": 0.0, "y": 1.0})
            if c is None or cx is None or cy is None:
                return None
            a = cx - c
            b = cy - c
            # Verify linearity at (2, 3)
            chk = safe_eval_real(diff_e, {"x": 2.0, "y": 3.0})
            if chk is None or abs(chk - (c + 2 * a + 3 * b)) > 1e-6:
                return None
            rows.append((a, b, -c))  # ax + by = d
        (a1, b1, d1), (a2, b2, d2) = rows
        det = a1 * b2 - a2 * b1
        if abs(det) < 1e-11:
            return {
                "topic": "Algebra (Linear System)",
                "difficulty": "Intermediate",
                "final_answer_latex": r"\text{No unique solution (parallel or coincident lines)}",
                "summary": "The determinant is 0, meaning the two lines are either parallel (no solution) or identical (infinitely many solutions).",
                "steps": [
                    {"title": "Write in standard form", "explanation": "Align x and y terms.", "latex": f"{fmt_num(a1)}x + {fmt_num(b1)}y = {fmt_num(d1)},\\quad {fmt_num(a2)}x + {fmt_num(b2)}y = {fmt_num(d2)}"},
                    {"title": "Check determinant", "explanation": "D = a₁b₂ - a₂b₁ = 0.", "latex": r"D = 0 \implies \text{No unique intersection}"},
                ],
                "graph": None,
            }
        x_sol = (d1 * b2 - d2 * b1) / det
        y_sol = (a1 * d2 - a2 * d1) / det
        x_lo, x_hi = x_sol - 6.0, x_sol + 6.0
        curves = []
        for idx, (a, b, d, col) in enumerate([(a1, b1, d1, "#6366f1"), (a2, b2, d2, "#10b981")], 1):
            if abs(b) > 1e-9:
                xs = [x_lo, x_hi]
                ys = [round((d - a * xv) / b, 4) for xv in xs]
            else:
                xv = d / a
                xs = [xv, xv]
                ys = [y_sol - 6.0, y_sol + 6.0]
            curves.append({"name": f"Eq {idx}: {parts[idx-1]}", "x": xs, "y": ys, "color": col})
        return {
            "topic": "Algebra (System of Linear Equations)",
            "difficulty": "Intermediate",
            "final_answer_latex": f"x = {fmt_num(x_sol)},\\quad y = {fmt_num(y_sol)}",
            "summary": f"The two lines intersect at the unique solution (x, y) = ({fmt_num_plain(x_sol)}, {fmt_num_plain(y_sol)}).",
            "steps": [
                {"title": "Write both equations in standard form", "explanation": "Collect coefficients of x and y.", "latex": f"\\begin{{cases}} {fmt_num(a1)}x + {fmt_num(b1)}y = {fmt_num(d1)} \\\\ {fmt_num(a2)}x + {fmt_num(b2)}y = {fmt_num(d2)} \\end{{cases}}"},
                {"title": "Compute system determinant (Cramer's Rule / Elimination)", "explanation": "Calculate D = a₁b₂ - a₂b₁ to confirm a unique intersection.", "latex": f"D = ({fmt_num(a1)})({fmt_num(b2)}) - ({fmt_num(a2)})({fmt_num(b1)}) = {fmt_num(det)}"},
                {"title": "Solve for x and y", "explanation": "Substitute back to obtain exact coordinates.", "latex": f"x = \\frac{{{fmt_num(d1*b2 - d2*b1)}}}{{{fmt_num(det)}}} = {fmt_num(x_sol)},\\quad y = \\frac{{{fmt_num(a1*d2 - a2*d1)}}}{{{fmt_num(det)}}} = {fmt_num(y_sol)}"},
            ],
            "graph": build_2d_graph(
                f"System Intersection at ({fmt_num_plain(x_sol)}, {fmt_num_plain(y_sol)})",
                curves,
                [{"x": round(x_sol, 4), "y": round(y_sol, 4), "label": f"Solution ({fmt_num_plain(x_sol)}, {fmt_num_plain(y_sol)})", "kind": "root"}],
            ),
        }
    except Exception:
        return None


def _solve_inequality(raw: str) -> Optional[Dict[str, Any]]:
    s = preprocess_math_input(raw)
    s = re.sub(r"^(?:solve|graph|plot)\s+", "", s, flags=re.I)
    m = re.search(r"(.+?)(<=|>=|<|>)(.+)", s)
    if not m:
        return None
    lhs_s, op, rhs_s = m.group(1).strip(), m.group(2), m.group(3).strip()
    try:
        # 2D region inequality: y >= f(x) or y < f(x)
        if lhs_s.lower() == "y":
            rhs_e = parse_expr(rhs_s)
            xs, ys = sample_2d_curve(rhs_e, "x", -8.0, 8.0)
            y_bound = 15.0 if ">" in op else -15.0
            op_latex = op.replace("<=", r"\le").replace(">=", r"\ge")
            return {
                "topic": "Algebra (2D Inequality)",
                "difficulty": "Intermediate",
                "final_answer_latex": f"y {op_latex} {rhs_e.to_latex()}",
                "summary": f"Shaded the feasible region {'above' if '>' in op else 'below'} the boundary curve y = {rhs_e.to_plain()}.",
                "steps": [
                    {"title": "Graph the boundary curve", "explanation": f"Use a {'solid' if '=' in op else 'dashed'} line for y = {rhs_e.to_plain()}.", "latex": f"y = {rhs_e.to_latex()}"},
                    {"title": "Shade the solution half-plane", "explanation": f"Since y {op} f(x), shade all points {'above' if '>' in op else 'below'} the curve.", "latex": f"y {op_latex} {rhs_e.to_latex()}"},
                ],
                "graph": build_2d_graph(
                    f"Inequality: y {op} {rhs_e.to_plain()}",
                    [{"name": f"Boundary y = {rhs_e.to_plain()}", "x": xs, "y": ys, "color": "#6366f1", "dash": "solid" if "=" in op else "dash"}],
                    find_key_points_2d(rhs_e, "x", -8.0, 8.0),
                    shaded_region={"x": xs, "y": ys, "y_to": y_bound, "name": "Feasible Region"},
                ),
            }

        # 1D algebraic inequality in x
        diff_e = BinOp("-", parse_expr(lhs_s), parse_expr(rhs_s))
        poly = extract_polynomial(diff_e, "x")
        if poly is None:
            return None
        deg = max(poly.keys())
        op_l = op.replace("<=", r"\le").replace(">=", r"\ge")
        if deg == 1:
            a, b = poly.get(1, 0.0), poly.get(0, 0.0)
            bound = -b / a
            flipped = a < 0
            flip_map = {"<": ">", ">": "<", "<=": ">=", ">=": "<="}
            final_op = flip_map[op] if flipped else op
            fop_l = final_op.replace("<=", r"\le").replace(">=", r"\ge")
            interval = f"({fmt_num(bound)}, \\infty)" if final_op == ">" else (
                f"[{fmt_num(bound)}, \\infty)" if final_op == ">=" else (
                    f"(-\\infty, {fmt_num(bound)})" if final_op == "<" else f"(-\\infty, {fmt_num(bound)}]"
                )
            )
            xs, ys = sample_2d_curve(diff_e, "x", bound - 6, bound + 6)
            return {
                "topic": "Algebra (Linear Inequality)",
                "difficulty": "Beginner",
                "final_answer_latex": f"x {fop_l} {fmt_num(bound)}\\quad \\left({interval}\\right)",
                "summary": f"Solution is x {final_op} {fmt_num_plain(bound)}.",
                "steps": [
                    {"title": "Move all terms to one side", "explanation": "Rewrite as ax + b compared to 0.", "latex": f"{poly_to_latex(poly)} {op_l} 0"},
                    {"title": "Isolate x", "explanation": "Divide by the coefficient of x" + (" (reversing the inequality sign because we divided by a negative number!)." if flipped else "."), "latex": f"x {fop_l} {fmt_num(bound)}"},
                    {"title": "Write in Interval Notation", "explanation": "Represent the solution set on the real number line.", "latex": f"x \\in {interval}"},
                ],
                "graph": build_2d_graph(
                    f"Inequality: {lhs_s} {op} {rhs_s}",
                    [{"name": "f(x) = LHS - RHS", "x": xs, "y": ys, "color": "#6366f1"}],
                    [{"x": round(bound, 4), "y": 0.0, "label": f"Boundary x = {fmt_num_plain(bound)}", "kind": "root"}],
                ),
            }
        if deg == 2:
            a, b, c = poly.get(2, 0.0), poly.get(1, 0.0), poly.get(0, 0.0)
            disc = b * b - 4 * a * c
            xs, ys = sample_2d_curve(diff_e, "x", -8.0, 8.0)
            if disc >= 0:
                r1, r2 = sorted([(-b - math.sqrt(disc)) / (2 * a), (-b + math.sqrt(disc)) / (2 * a)])
                # Test midpoint
                mid_val = a * ((r1 + r2) / 2) ** 2 + b * ((r1 + r2) / 2) + c
                mid_ok = (mid_val < 0 if op == "<" else mid_val <= 0 if op == "<=" else mid_val > 0 if op == ">" else mid_val >= 0)
                lb, rb = ("[", "]") if "=" in op else ("(", ")")
                sol_l = f"x \\in {lb}{fmt_num(r1)}, {fmt_num(r2)}{rb}" if mid_ok else f"x \\in (-\\infty, {fmt_num(r1)}{rb} \\cup {lb}{fmt_num(r2)}, \\infty)"
                return {
                    "topic": "Algebra (Quadratic Inequality)",
                    "difficulty": "Intermediate",
                    "final_answer_latex": sol_l,
                    "summary": f"Found critical roots x = {fmt_num_plain(r1)} and x = {fmt_num_plain(r2)} and tested sign intervals.",
                    "steps": [
                        {"title": "Move all terms to one side", "explanation": "Form standard quadratic inequality.", "latex": f"{poly_to_latex(poly)} {op_l} 0"},
                        {"title": "Find the boundary roots", "explanation": "Solve the corresponding quadratic equation.", "latex": f"x_1 = {fmt_num(r1)},\\quad x_2 = {fmt_num(r2)}"},
                        {"title": "Test intervals around the roots", "explanation": f"Testing x = {fmt_num_plain((r1+r2)/2)} gives {fmt_num_plain(mid_val)}, which {'satisfies' if mid_ok else 'does not satisfy'} the inequality.", "latex": sol_l},
                    ],
                    "graph": build_2d_graph(
                        f"Quadratic Inequality: {poly_to_latex(poly)} {op} 0",
                        [{"name": "f(x)", "x": xs, "y": ys, "color": "#6366f1"}],
                        [
                            {"x": round(r1, 4), "y": 0, "label": f"Root {fmt_num_plain(r1)}", "kind": "root"},
                            {"x": round(r2, 4), "y": 0, "label": f"Root {fmt_num_plain(r2)}", "kind": "root"},
                        ],
                    ),
                }
    except Exception:
        return None
    return None


def _solve_equation_or_function(raw: str) -> Optional[Dict[str, Any]]:
    s = preprocess_math_input(raw)
    s_clean = re.sub(
        r"^(?:please\s+)?(?:solve|find|graph|plot|sketch|factor|simplify|evaluate|calculate|compute)\s+(?:for\s+[a-z]\s*:\s*)?",
        "",
        s,
        flags=re.I,
    ).strip()

    # Summation: sum_{k=1}^{10} k^2 or sum k=1 to 10 of k^2
    sm = re.match(r"^sum\s*_?\(?([a-z])\s*=\s*(-?\d+)\)?\s*(?:\^|\s+to\s+)\(?(-?\d+)\)?\s*(?:of\s+)?(.+)$", s_clean, re.I)
    if sm:
        var, lo, hi, body = sm.group(1), int(sm.group(2)), int(sm.group(3)), sm.group(4)
        if abs(hi - lo) <= 10000:
            try:
                expr = parse_expr(body)
                total = 0.0
                first_terms = []
                for k in range(lo, hi + 1):
                    v = safe_eval_real(expr, {var: float(k)}) or 0.0
                    total += v
                    if len(first_terms) < 4:
                        first_terms.append(fmt_num(v))
                return {
                    "topic": "Series & Summations",
                    "difficulty": "Intermediate",
                    "final_answer_latex": fmt_num(total),
                    "summary": f"Summing {expr.to_plain()} from {var} = {lo} to {hi} yields {fmt_num_plain(total)}.",
                    "steps": [
                        {"title": "Write the summation bounds", "explanation": f"Sum over integer index {var} from {lo} to {hi} ({hi - lo + 1} terms).", "latex": f"\\sum_{{{var}={lo}}}^{{{hi}}} {expr.to_latex()}"},
                        {"title": "Expand initial terms", "explanation": "Evaluate the first few terms to verify the pattern.", "latex": " + ".join(first_terms) + (" + \\cdots" if hi - lo + 1 > 4 else "")},
                        {"title": "Total Sum", "explanation": "Accumulate all terms across the range.", "latex": f"S = {fmt_num(total)}"},
                    ],
                    "graph": None,
                }
            except Exception:
                pass

    # Function plotting: y = f(x) or f(x) = ...
    fm = re.match(r"^(?:y|f\s*\(\s*x\s*\)|g\s*\(\s*x\s*\))\s*=\s*(.+)$", s_clean, re.I)
    if fm:
        rhs = fm.group(1).strip()
        try:
            expr = parse_expr(rhs)
            if expr.vars() <= {"x"}:
                deriv = simplify(expr.diff("x"))
                xs, ys = sample_2d_curve(expr, "x", -8.0, 8.0)
                kpts = find_key_points_2d(expr, "x", -8.0, 8.0)
                roots_txt = ", ".join(p["label"] for p in kpts if p["kind"] == "root") or "None in [-8, 8]"
                ext_txt = ", ".join(p["label"] for p in kpts if p["kind"] == "extremum") or "None in [-8, 8]"
                return {
                    "topic": "Functions & Graphing",
                    "difficulty": "Intermediate",
                    "final_answer_latex": f"f(x) = {expr.to_latex()},\\quad f'(x) = {deriv.to_latex()}",
                    "summary": f"Plotted y = {expr.to_plain()} with highlighted intercepts and extrema.",
                    "steps": [
                        {"title": "Analyze the function", "explanation": "Identify the algebraic/transcendental form and domain.", "latex": f"y = f(x) = {expr.to_latex()}"},
                        {"title": "Compute the first derivative", "explanation": "Used to understand slope, monotonicity, and turning points.", "latex": f"f'(x) = {deriv.to_latex()}"},
                        {"title": "Identify Key Graph Features", "explanation": f"x-intercepts: {roots_txt}. Turning points: {ext_txt}.", "latex": f"f(0) = {fmt_num(safe_eval_real(expr, {'x': 0.0}) or 0.0)}"},
                    ],
                    "graph": build_2d_graph(
                        f"Graph of y = {expr.to_plain()}",
                        [{"name": f"y = {expr.to_plain()}", "x": xs, "y": ys, "color": "#6366f1"}],
                        kpts,
                    ),
                }
        except Exception:
            pass

    # Algebraic Equation: LHS = RHS
    if "=" in s_clean:
        lhs_s, rhs_s = s_clean.split("=", 1)
        try:
            lhs_e = parse_expr(lhs_s)
            rhs_e = parse_expr(rhs_s)
            all_vars = sorted(lhs_e.vars() | rhs_e.vars())
            var = all_vars[0] if all_vars else "x"
            diff_e = BinOp("-", lhs_e, rhs_e)
            poly = extract_polynomial(diff_e, var)
            if poly is not None:
                deg = max(poly.keys())
                if deg == 0:
                    c0 = poly.get(0, 0.0)
                    is_id = abs(c0) < 1e-10
                    return {
                        "topic": "Algebra (Equation Check)",
                        "difficulty": "Beginner",
                        "final_answer_latex": r"\text{Identity (All real numbers)}" if is_id else r"\text{No solution (Contradiction)}",
                        "summary": "Both sides are identically equal." if is_id else "The equation reduces to a contradiction.",
                        "steps": [{"title": "Simplify both sides", "explanation": "Subtract RHS from LHS.", "latex": f"{fmt_num(c0)} = 0"}],
                        "graph": None,
                    }
                if deg == 1:
                    a, b = poly.get(1, 0.0), poly.get(0, 0.0)
                    sol = -b / a
                    xs, ys = sample_2d_curve(diff_e, var, sol - 6, sol + 6)
                    return {
                        "topic": "Algebra (Linear Equation)",
                        "difficulty": "Beginner",
                        "final_answer_latex": f"{var} = {fmt_num(sol)}",
                        "summary": f"Solving the linear equation gives {var} = {fmt_num_plain(sol)}.",
                        "steps": [
                            {"title": "Bring all terms to the left side", "explanation": "Subtract the right-hand side from both sides.", "latex": f"{poly_to_latex(poly, var)} = 0"},
                            {"title": "Isolate the variable term", "explanation": f"Move the constant term {fmt_num_plain(b)} to the right side.", "latex": f"{fmt_num(a)}{var} = {fmt_num(-b)}"},
                            {"title": f"Divide both sides by {fmt_num_plain(a)}", "explanation": f"Divide by the coefficient of {var} to isolate {var}.", "latex": f"{var} = \\frac{{{fmt_num(-b)}}}{{{fmt_num(a)}}} = {fmt_num(sol)}"},
                        ],
                        "graph": build_2d_graph(
                            f"Linear Root at {var} = {fmt_num_plain(sol)}",
                            [{"name": f"f({var}) = {poly_to_latex(poly, var)}", "x": xs, "y": ys, "color": "#6366f1"}],
                            [{"x": round(sol, 4), "y": 0.0, "label": f"Solution ({fmt_num_plain(sol)}, 0)", "kind": "root"}],
                            x_label=var,
                            y_label=f"f({var})",
                        ),
                    }
                if deg == 2:
                    a, b, c = poly.get(2, 0.0), poly.get(1, 0.0), poly.get(0, 0.0)
                    disc = b * b - 4 * a * c
                    vx = -b / (2 * a)
                    vy = a * vx * vx + b * vx + c
                    steps = [
                        {"title": "Write in Standard Quadratic Form", "explanation": f"Identify coefficients a = {fmt_num_plain(a)}, b = {fmt_num_plain(b)}, c = {fmt_num_plain(c)}.", "latex": f"{poly_to_latex(poly, var)} = 0"},
                        {"title": "Compute the Discriminant Δ = b² - 4ac", "explanation": "The discriminant tells us whether roots are real and distinct (Δ > 0), repeated (Δ = 0), or complex conjugates (Δ < 0).", "latex": f"\\Delta = ({fmt_num(b)})^2 - 4({fmt_num(a)})({fmt_num(c)}) = {fmt_num(disc)}"},
                    ]
                    if disc >= 0:
                        sq = math.sqrt(disc)
                        r1 = (-b + sq) / (2 * a)
                        r2 = (-b - sq) / (2 * a)
                        steps.append({
                            "title": "Apply the Quadratic Formula",
                            "explanation": f"Divide by 2a = {fmt_num_plain(2*a)} to compute both real roots.",
                            "latex": f"{var} = \\frac{{-({fmt_num(b)}) \\pm \\sqrt{{{fmt_num(disc)}}}}}{{2({fmt_num(a)})}} = \\frac{{{fmt_num(-b)} \\pm {fmt_num(sq)}}}{{{fmt_num(2*a)}}}",
                        })
                        if abs(r1 - r2) < 1e-9:
                            ans_l = f"{var} = {fmt_num(r1)}\\;(\\text{{double root}})"
                            summary = f"Repeated real root at {var} = {fmt_num_plain(r1)} (parabola vertex touches x-axis)."
                            kpts = [{"x": round(r1, 4), "y": 0.0, "label": f"Double Root ({fmt_num_plain(r1)}, 0)", "kind": "root"}]
                        else:
                            ans_l = f"{var}_1 = {fmt_num(r1)},\\quad {var}_2 = {fmt_num(r2)}"
                            summary = f"Two real roots: {var} = {fmt_num_plain(r1)} and {var} = {fmt_num_plain(r2)}. Vertex at ({fmt_num_plain(vx)}, {fmt_num_plain(vy)})."
                            kpts = [
                                {"x": round(r1, 4), "y": 0.0, "label": f"Root ({fmt_num_plain(r1)}, 0)", "kind": "root"},
                                {"x": round(r2, 4), "y": 0.0, "label": f"Root ({fmt_num_plain(r2)}, 0)", "kind": "root"},
                                {"x": round(vx, 4), "y": round(vy, 4), "label": f"Vertex ({fmt_num_plain(vx)}, {fmt_num_plain(vy)})", "kind": "extremum"},
                            ]
                        steps.append({"title": "Simplify the Final Roots & Vertex", "explanation": f"Parabola vertex is at ({fmt_num_plain(vx)}, {fmt_num_plain(vy)}).", "latex": ans_l})
                        span = max(4.0, abs(r1 - r2) * 1.4 + 2.0)
                        xs, ys = sample_2d_curve(diff_e, var, vx - span, vx + span)
                        graph = build_2d_graph(
                            f"Parabola: y = {poly_to_latex(poly, var)}",
                            [{"name": f"y = {poly_to_latex(poly, var)}", "x": xs, "y": ys, "color": "#6366f1"}],
                            kpts,
                            x_label=var,
                            y_label="y",
                        )
                        return {
                            "topic": "Algebra (Quadratic Equation)",
                            "difficulty": "Intermediate",
                            "final_answer_latex": ans_l,
                            "summary": summary,
                            "steps": steps,
                            "graph": graph,
                            "alt_method": f"Completing the square: {fmt_num_plain(a)}({var} {'+' if -vx >= 0 else '-'} {fmt_num_plain(abs(vx))})² {'+' if vy >= 0 else '-'} {fmt_num_plain(abs(vy))} = 0.",
                        }
                    else:
                        # Negative discriminant -> Complex conjugate roots + Argand Plane!
                        re_p = -b / (2 * a)
                        im_p = math.sqrt(-disc) / (2 * abs(a))
                        z1 = complex(re_p, im_p)
                        z2 = complex(re_p, -im_p)
                        steps.append({
                            "title": "Use i = √(-1) for the Negative Discriminant",
                            "explanation": f"Since Δ = {fmt_num_plain(disc)} < 0, there are no real x-intercepts; the solutions are complex conjugates.",
                            "latex": f"{var} = \\frac{{{fmt_num(-b)} \\pm i\\sqrt{{{fmt_num(-disc)}}}}}{{{fmt_num(2*a)}}}",
                        })
                        ans_l = f"{var}_1 = {fmt_complex_latex(z1)},\\quad {var}_2 = {fmt_complex_latex(z2)}"
                        steps.append({"title": "Complex Conjugate Solutions", "explanation": f"Both roots lie symmetrically across the Real axis at radius |z| = {fmt_num_plain(abs(z1))}.", "latex": ans_l})
                        return {
                            "topic": "Complex Analysis (Quadratic with Complex Roots)",
                            "difficulty": "Intermediate",
                            "final_answer_latex": ans_l,
                            "summary": f"Since Δ = {fmt_num_plain(disc)} < 0, the roots are complex conjugates {fmt_num_plain(re_p)} ± {fmt_num_plain(im_p)}i, plotted in the Argand plane.",
                            "steps": steps,
                            "graph": build_complex_graph(
                                f"Argand Plane: Complex Roots of {poly_to_latex(poly, var)} = 0",
                                [
                                    {"re": round(z1.real, 4), "im": round(z1.imag, 4), "label": f"z₁ = {fmt_num_plain(z1.real)} + {fmt_num_plain(z1.imag)}i", "color": "#6366f1"},
                                    {"re": round(z2.real, 4), "im": round(z2.imag, 4), "label": f"z₂ = {fmt_num_plain(z2.real)} - {fmt_num_plain(abs(z2.imag))}i", "color": "#ec4899"},
                                ],
                                vectors=True,
                                circle_radius=round(abs(z1), 4),
                            ),
                            "alt_method": f"Completing the square gives ({var} {'+' if -vx>=0 else '-'} {fmt_num_plain(abs(vx))})² = {fmt_num_plain(-vy/a)}, then take ±i√({fmt_num_plain(abs(vy/a))}).",
                        }
                if deg >= 3:
                    coeffs = [poly.get(d, 0.0) for d in range(deg, -1, -1)]
                    roots = durand_kerner_roots(coeffs)
                    real_roots = [r.real for r in roots if abs(r.imag) < 1e-6]
                    has_complex = any(abs(r.imag) >= 1e-6 for r in roots)
                    ans_l = ",\\; ".join(fmt_complex_latex(r) for r in roots)
                    steps = [
                        {"title": f"Write Degree-{deg} Polynomial in Standard Form", "explanation": "Collect all terms on the left-hand side.", "latex": f"{poly_to_latex(poly, var)} = 0"},
                        {"title": "Compute All Roots (Fundamental Theorem of Algebra)", "explanation": f"A degree-{deg} polynomial has exactly {deg} roots in ℂ (counting multiplicity).", "latex": ans_l},
                    ]
                    if has_complex:
                        graph = build_complex_graph(
                            f"Complex Plane Roots of Degree-{deg} Polynomial",
                            [{"re": round(r.real, 4), "im": round(r.imag, 4), "label": f"r_{idx+1}", "color": "#6366f1" if abs(r.imag) < 1e-6 else "#ec4899"} for idx, r in enumerate(roots)],
                        )
                    else:
                        lo = min(real_roots) - 2.5
                        hi = max(real_roots) + 2.5
                        xs, ys = sample_2d_curve(diff_e, var, lo, hi)
                        kpts = [{"x": round(rv, 4), "y": 0.0, "label": f"Root ({fmt_num_plain(rv)}, 0)", "kind": "root"} for rv in real_roots]
                        graph = build_2d_graph(f"Polynomial Graph: y = {poly_to_latex(poly, var)}", [{"name": "P(x)", "x": xs, "y": ys, "color": "#6366f1"}], kpts)
                    return {
                        "topic": f"Algebra (Degree-{deg} Polynomial)",
                        "difficulty": "Advanced",
                        "final_answer_latex": ans_l,
                        "summary": f"Found all {deg} roots of the degree-{deg} polynomial.",
                        "steps": steps,
                        "graph": graph,
                    }

            # Non-polynomial equation in 1 variable -> numerical root finder + 2D plot
            xs, ys = sample_2d_curve(diff_e, var, -10.0, 10.0)
            kpts = find_key_points_2d(diff_e, var, -10.0, 10.0)
            roots_pts = [p for p in kpts if p["kind"] == "root"]
            ans_l = ",\\; ".join(f"{var} \\approx {fmt_num(p['x'])}" for p in roots_pts) or r"\text{No real roots in }[-10, 10]"
            return {
                "topic": "Equations & Numerical Analysis",
                "difficulty": "Intermediate",
                "final_answer_latex": ans_l,
                "summary": f"Solved {lhs_e.to_plain()} = {rhs_e.to_plain()} graphically and numerically on [-10, 10].",
                "steps": [
                    {"title": "Rewrite as a root-finding problem", "explanation": "Move all terms to one side so we look for where f(x) = 0.", "latex": f"f({var}) = {lhs_e.to_latex()} - \\left({rhs_e.to_latex()}\\right) = 0"},
                    {"title": "Locate intersections via bracketed bisection", "explanation": "Find sign changes and refine each root to high precision.", "latex": ans_l},
                ],
                "graph": build_2d_graph(
                    f"Solutions of {lhs_e.to_plain()} = {rhs_e.to_plain()}",
                    [
                        {"name": f"LHS: {lhs_e.to_plain()}", "x": xs, "y": sample_2d_curve(lhs_e, var, -10.0, 10.0)[1], "color": "#6366f1"},
                        {"name": f"RHS: {rhs_e.to_plain()}", "x": xs, "y": sample_2d_curve(rhs_e, var, -10.0, 10.0)[1], "color": "#10b981"},
                    ],
                    roots_pts,
                ),
            }
        except Exception:
            pass

    # Standalone expression (either function of x, x & y, or numerical evaluation)
    try:
        expr = parse_expr(s_clean)
        vs = expr.vars()
        if not vs:
            val = expr.eval_c({})
            if abs(val.imag) > 1e-8:
                return _solve_complex(s_clean)
            return {
                "topic": "Arithmetic & Numerical Evaluation",
                "difficulty": "Beginner",
                "final_answer_latex": fmt_num(val.real),
                "summary": f"{expr.to_plain()} evaluates to {fmt_num_plain(val.real)}.",
                "steps": [
                    {"title": "Parse the mathematical expression", "explanation": "Respect standard order of operations (PEMDAS).", "latex": expr.to_latex()},
                    {"title": "Evaluate accurately", "explanation": "Compute the final exact/decimal value.", "latex": f"{expr.to_latex()} = {fmt_num(val.real)}"},
                ],
                "graph": None,
            }
        if vs == {"x", "y"}:
            return _solve_3d_surface_or_curve(f"z = {s_clean}")
        if len(vs) == 1:
            v = next(iter(vs))
            if v == "theta":
                return _solve_polar(f"r = {s_clean}")
            simp = simplify(expr)
            deriv = simplify(expr.diff(v))
            xs, ys = sample_2d_curve(simp, v, -8.0, 8.0)
            kpts = find_key_points_2d(simp, v, -8.0, 8.0)
            return {
                "topic": "Algebra & Functions",
                "difficulty": "Intermediate",
                "final_answer_latex": f"f({v}) = {simp.to_latex()},\\quad f'({v}) = {deriv.to_latex()}",
                "summary": f"Analyzed expression f({v}) = {simp.to_plain()}, computed its derivative, and plotted the 2D graph with key points.",
                "steps": [
                    {"title": "Simplify the expression", "explanation": "Combine constants and write in clean canonical form.", "latex": f"f({v}) = {simp.to_latex()}"},
                    {"title": "Find rate of change (derivative)", "explanation": "Compute f' to inspect slope and extrema.", "latex": f"f'({v}) = {deriv.to_latex()}"},
                ],
                "graph": build_2d_graph(
                    f"Graph of f({v}) = {simp.to_plain()}",
                    [{"name": f"f({v})", "x": xs, "y": ys, "color": "#6366f1"}],
                    kpts,
                    x_label=v,
                    y_label=f"f({v})",
                ),
            }
    except Exception:
        pass
    return None


# ---------------------------------------------------------------------------
# Public Entry Point
# ---------------------------------------------------------------------------

def solve_math_problem(raw_problem: str) -> Dict[str, Any]:
    """Master solver pipeline routing any math question to the optimal specialized engine."""
    text = (raw_problem or "").strip()
    if not text:
        raise ValueError("Please enter a math problem to solve.")

    solvers = [
        _solve_word_problem,
        _solve_matrix_or_vector,
        _solve_calculus,
        _solve_3d_surface_or_curve,
        _solve_polar,
        _solve_conic_section,
        _solve_system_of_equations,
        _solve_inequality,
        _solve_complex,
        _solve_equation_or_function,
    ]
    for solver in solvers:
        res = solver(text)
        if res is not None:
            res.setdefault("normalized_key", normalize_problem_key(text))
            res.setdefault("original_problem", text)
            res.setdefault("alt_method", "")
            return res

    # Fallback: try extracting an embedded equation or expression from prose
    eq_match = re.search(r"([a-zA-Z0-9\^\(\)\+\-\*/\.\s]+=[a-zA-Z0-9\^\(\)\+\-\*/\.\s]+)", text)
    if eq_match:
        res = _solve_equation_or_function(eq_match.group(1))
        if res is not None:
            res["normalized_key"] = normalize_problem_key(text)
            res["original_problem"] = text
            return res

    return {
        "topic": "General Math Guidance",
        "difficulty": "Intermediate",
        "original_problem": text,
        "normalized_key": normalize_problem_key(text),
        "final_answer_latex": r"\text{Let's break this problem down together!}",
        "summary": "I've structured a step-by-step problem-solving strategy below. You can also share an explicit equation (e.g., `x^2 - 5x + 6 = 0`, `d/dx(sin(x)*x^2)`, `z = x^2 - y^2`, or `(3+4i)/(1-2i)`) for exact symbolic solving and live interactive graphs.",
        "steps": [
            {"title": "Step 1: Identify Knowns and Unknowns", "explanation": f"Read the prompt carefully: \"{text}\". Assign variables (like x, y, or t) to every unknown quantity.", "latex": r"\text{Define variables: } x, y, \dots"},
            {"title": "Step 2: Translate Relationships into Equations", "explanation": "Write down the mathematical constraints connecting your knowns and unknowns.", "latex": r"\text{LHS}(x) = \text{RHS}(x)"},
            {"title": "Step 3: Ask a Specific Follow-up or Share a Photo", "explanation": "Reply in this thread with the equation you want to check, or click the '+' button to upload a handwritten note!", "latex": r"\text{Ready for your follow-up! } \checkmark"},
        ],
        "graph": None,
        "alt_method": "Try rephrasing with explicit math syntax or using the interactive math keyboard below the search bar.",
    }
