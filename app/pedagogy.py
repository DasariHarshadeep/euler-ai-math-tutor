"""Zero-Prior-Knowledge Pedagogy Engine, 3-Mode Solution Formatter, Graph Sliders & Practice Quiz Generator.

Builds for every solved problem:
1. concept_brief: Names the theorem/rule, explains WHAT it is in plain English, WHY it applies here,
   and defines EVERY symbol in its formula before using it (zero condescending baby talk).
2. Deep Concept Tutor steps (explicit tool name, intermediate substitution, geometric/logical "why").
3. Exam Full-Marks Format (clean formal derivation ready to write on an exam).
4. Hint-by-Hint Mode (4 progressive non-spoiler hints revealed one at a time).
5. Interactive Graph Parameter Sliders for 2D, 3D, and Complex Argand graphs.
6. 3 Similar Practice Problems with verified solutions and hints.
"""
import random
import re
from typing import Any, Dict, List, Optional

from app.math_engine import preprocess_math_input, solve_math_problem


# ---------------------------------------------------------------------------
# Topic-Specific Zero-Prior-Knowledge Concept Primers
# ---------------------------------------------------------------------------

def _build_concept_brief(raw_problem: str, sol: Dict[str, Any]) -> Dict[str, Any]:
    topic = (sol.get("topic") or "General Mathematics").lower()
    prob = raw_problem.strip()

    if "quadratic" in topic and "complex" in topic:
        return {
            "concept_name": "Quadratic Formula & Complex Conjugate Roots",
            "plain_english": (
                "A quadratic equation describes a parabola. When the curve never crosses the horizontal x-axis, "
                "its discriminant Δ = b² - 4ac is negative. Rather than stopping at 'no real solution', we introduce "
                "the imaginary unit i = √(-1) so the equation still has two exact solutions in the complex plane (ℂ)."
            ),
            "why_it_applies": (
                f"In `{prob}`, the highest power of the variable is 2 and b² - 4ac < 0, which guarantees a symmetric "
                "pair of complex conjugate roots a + bi and a - bi."
            ),
            "governing_formula": r"x = \frac{-b \pm \sqrt{b^2 - 4ac}}{2a}, \quad i = \sqrt{-1}",
            "symbols_legend": [
                {"symbol": "a, b, c", "meaning": "Numerical coefficients of x², x, and the constant term in ax² + bx + c = 0"},
                {"symbol": "Δ = b² - 4ac", "meaning": "The discriminant: its sign determines whether roots are real (Δ ≥ 0) or complex conjugates (Δ < 0)"},
                {"symbol": "i", "meaning": "The imaginary unit defined by i² = -1, representing a 90° rotation onto the vertical imaginary axis"},
                {"symbol": "|z|", "meaning": "Modulus (distance from the origin to the root in the Argand plane): √(Re² + Im²)"},
            ],
        }

    if "quadratic" in topic:
        return {
            "concept_name": "Quadratic Equations, Discriminant & Parabola Roots",
            "plain_english": (
                "A quadratic equation has the shape of a parabola (a U-shaped curve). Solving ax² + bx + c = 0 means "
                "finding the exact x-values where the parabola crosses the horizontal x-axis (where y = 0). "
                "The Quadratic Formula is derived by completing the square once in general so it works on every quadratic."
            ),
            "why_it_applies": (
                f"Because `{prob}` is a degree-2 polynomial equation, writing it in standard form ax² + bx + c = 0 "
                "lets us compute the discriminant Δ first and extract both exact roots and the vertex."
            ),
            "governing_formula": r"ax^2 + bx + c = 0 \implies x = \frac{-b \pm \sqrt{b^2 - 4ac}}{2a}",
            "symbols_legend": [
                {"symbol": "a", "meaning": "Leading coefficient on x² (controls whether the parabola opens upward a > 0 or downward a < 0)"},
                {"symbol": "b", "meaning": "Linear coefficient on x (shifts the axis of symmetry horizontally)"},
                {"symbol": "c", "meaning": "Constant term (equals the y-intercept where x = 0)"},
                {"symbol": "Δ = b² - 4ac", "meaning": "Discriminant telling us how many distinct real intersections exist"},
            ],
        }

    if "different" in topic:
        return {
            "concept_name": "Derivative Rules (Instantaneous Rate of Change)",
            "plain_english": (
                "The derivative f'(x) measures the exact slope of the tangent line touching a curve at any point x—"
                "equivalently, how fast the output changes per tiny unit change in the input. Instead of evaluating a "
                "limit from scratch each time, calculus gives us exact algebraic rules (Power, Sum, Product, Quotient, Chain)."
            ),
            "why_it_applies": (
                f"In `{prob}`, we differentiate term-by-term with respect to the variable, matching each algebraic "
                "structure (powers, products, or nested functions) to its exact differentiation rule."
            ),
            "governing_formula": r"\frac{d}{dx}(x^n) = n x^{n-1}, \quad \frac{d}{dx}[f(g(x))] = f'(g(x))\cdot g'(x)",
            "symbols_legend": [
                {"symbol": "d/dx", "meaning": "Differential operator: 'take the instantaneous rate of change with respect to x'"},
                {"symbol": "f'(x)", "meaning": "First derivative function giving the tangent slope at every x"},
                {"symbol": "n", "meaning": "Exponent in the Power Rule (brought down as a multiplier, then reduced by 1)"},
                {"symbol": "Critical point", "meaning": "Any x where f'(x) = 0, indicating a horizontal tangent (potential local peak or valley)"},
            ],
        }

    if "integral" in topic:
        return {
            "concept_name": "Integration & The Fundamental Theorem of Calculus",
            "plain_english": (
                "Integration reverses differentiation to recover an antiderivative F(x) whose slope equals f(x). "
                "Geometrically, a definite integral from a to b computes the exact signed area trapped between "
                "the curve y = f(x) and the x-axis over the interval [a, b]."
            ),
            "why_it_applies": (
                f"For `{prob}`, we apply the reverse power rule and elementary antiderivatives to construct F(x), "
                "then evaluate F(b) - F(a) if finite limits are specified."
            ),
            "governing_formula": r"\int x^n\,dx = \frac{x^{n+1}}{n+1} + C \;\;(n \neq -1), \quad \int_a^b f(x)\,dx = F(b) - F(a)",
            "symbols_legend": [
                {"symbol": "∫", "meaning": "Integral sign representing continuous summation of infinitesimal slices"},
                {"symbol": "dx", "meaning": "Variable of integration (width of each infinitesimal vertical strip)"},
                {"symbol": "F(x)", "meaning": "Antiderivative such that F'(x) = f(x)"},
                {"symbol": "+ C", "meaning": "Constant of integration (since any constant has derivative 0)"},
            ],
        }

    if "limit" in topic:
        return {
            "concept_name": "Limits & Indeterminate Forms (L'Hôpital's Rule)",
            "plain_english": (
                "A limit describes the value f(x) approaches as x gets arbitrarily close to a target point a—even if "
                "f(a) itself is undefined (like a 0/0 hole in the graph). If direct substitution gives 0/0 or ∞/∞, "
                "L'Hôpital's Rule compares the rates of change of the numerator and denominator."
            ),
            "why_it_applies": (
                f"In `{prob}`, we first test direct substitution at the target point; if an indeterminate form appears, "
                "we differentiate top and bottom separately or check left- and right-hand convergence."
            ),
            "governing_formula": r"\lim_{x \to a} \frac{f(x)}{g(x)} = \lim_{x \to a} \frac{f'(x)}{g'(x)} \;\;(\text{for } 0/0 \text{ or } \infty/\infty)",
            "symbols_legend": [
                {"symbol": "x → a", "meaning": "x approaches a from both left (a⁻) and right (a⁺) without needing to equal a"},
                {"symbol": "0/0", "meaning": "Indeterminate form: numerator and denominator both shrink to 0, so their ratio requires deeper analysis"},
                {"symbol": "L⁻, L⁺", "meaning": "Left-hand and right-hand limits; they must match for the two-sided limit to exist"},
            ],
        }

    if "3d surface" in topic:
        return {
            "concept_name": "Multivariable Surfaces, Partial Derivatives & The Gradient",
            "plain_english": (
                "A two-variable function z = f(x, y) assigns a height z above every (x, y) coordinate on a flat floor, "
                "creating a 3D landscape. A partial derivative ∂z/∂x slices the surface along one axis while freezing "
                "the other variable as a constant, revealing the directional slope."
            ),
            "why_it_applies": (
                f"Because `{prob}` depends on both x and y, we compute ∂z/∂x and ∂z/∂y separately and combine them "
                "into the gradient vector ∇f, which always points uphill in the direction of steepest ascent."
            ),
            "governing_formula": r"\nabla f(x, y) = \left\langle \frac{\partial z}{\partial x},\; \frac{\partial z}{\partial y} \right\rangle",
            "symbols_legend": [
                {"symbol": "z = f(x, y)", "meaning": "Height of the 3D surface directly above floor point (x, y)"},
                {"symbol": "∂z/∂x", "meaning": "Partial derivative with respect to x (treat y as a fixed number)"},
                {"symbol": "∂z/∂y", "meaning": "Partial derivative with respect to y (treat x as a fixed number)"},
                {"symbol": "∇f", "meaning": "Gradient vector pointing in the steepest uphill direction"},
            ],
        }

    if "3d vectors" in topic:
        return {
            "concept_name": "3D Vector Algebra (Cross Product & Dot Product)",
            "plain_english": (
                "Vectors in 3D space carry both magnitude (length) and direction. The dot product u·v measures how "
                "aligned two vectors are (returning a scalar related to cos θ), whereas the cross product u × v "
                "constructs a brand-new 3D vector perpendicular to the plane spanned by u and v."
            ),
            "why_it_applies": (
                f"In `{prob}`, we operate component-by-component on the 3D triples ⟨u₁, u₂, u₃⟩ and ⟨v₁, v₂, v₃⟩ "
                "using the 3×3 determinant expansion (cross product) or inner product sum (dot product)."
            ),
            "governing_formula": r"\vec{u} \cdot \vec{v} = \sum u_k v_k = \|\vec{u}\|\|\vec{v}\|\cos\theta, \quad \vec{u} \times \vec{v} \perp \vec{u}, \vec{v}",
            "symbols_legend": [
                {"symbol": "i, j, k", "meaning": "Unit basis vectors pointing along the positive X, Y, and Z axes"},
                {"symbol": "||u||", "meaning": "Euclidean length (magnitude) √(u₁² + u₂² + u₃²)"},
                {"symbol": "θ", "meaning": "Angle between vectors u and v when placed tail-to-tail"},
            ],
        }

    if "complex" in topic or "de moivre" in topic:
        return {
            "concept_name": "Complex Plane (Argand Diagram) & Polar/Euler Representation",
            "plain_english": (
                "Every complex number z = a + bi lives as a 2D point (or arrow) on the Argand plane: horizontal "
                "coordinate a is the Real part, and vertical coordinate b is the Imaginary part. Writing z in polar "
                "form r·e^(iθ) turns powers and roots into clean scaling and rotation."
            ),
            "why_it_applies": (
                f"Because `{prob}` involves the imaginary unit i (where i² = -1), we separate real and imaginary "
                "parts cleanly, compute modulus |z| and angle θ, and visualize z directly in the Argand plane."
            ),
            "governing_formula": r"z = a + bi = r(\cos\theta + i\sin\theta) = r e^{i\theta}, \quad r = \sqrt{a^2+b^2}",
            "symbols_legend": [
                {"symbol": "Re(z) = a", "meaning": "Horizontal coordinate along the Real axis"},
                {"symbol": "Im(z) = b", "meaning": "Vertical coordinate along the Imaginary axis"},
                {"symbol": "r = |z|", "meaning": "Modulus: Euclidean distance from the origin to z"},
                {"symbol": "θ = arg(z)", "meaning": "Argument: counterclockwise angle from the positive Real axis"},
            ],
        }

    if "polar" in topic:
        return {
            "concept_name": "Polar Coordinate Curves r = f(θ)",
            "plain_english": (
                "Instead of locating points by horizontal/vertical grid coordinates (x, y), polar coordinates specify "
                "a distance r from the origin and a rotation angle θ. Periodic trig functions like cos(nθ) naturally "
                "generate symmetric rose petals, cardioids, and spirals."
            ),
            "why_it_applies": (
                f"In `{prob}`, radius r is defined directly as a function of angle θ, so converting via "
                "x = r·cos(θ) and y = r·sin(θ) traces the full curve as θ sweeps from 0 to 2π."
            ),
            "governing_formula": r"x = r(\theta)\cos\theta, \quad y = r(\theta)\sin\theta, \quad r^2 = x^2 + y^2",
            "symbols_legend": [
                {"symbol": "r", "meaning": "Signed radial distance from the pole (origin)"},
                {"symbol": "θ", "meaning": "Angle measured counterclockwise from the positive polar axis"},
                {"symbol": "dr/dθ", "meaning": "Rate at which the curve moves away from or toward the origin as θ rotates"},
            ],
        }

    if "eigen" in topic or "matrix" in topic or "determinant" in topic:
        return {
            "concept_name": "Linear Transformations, Determinants & Eigenvalues",
            "plain_english": (
                "A 2×2 matrix A represents a linear transformation that stretches, rotates, or shears the 2D plane. "
                "Its determinant det(A) measures how much area scales (det = 0 collapses space so no inverse exists), "
                "and its eigenvalues λ are the special scaling factors along invariant directions."
            ),
            "why_it_applies": (
                f"For the matrix in `{prob}`, computing det(A) = ad - bc and trace tr(A) = a + d directly unlocks "
                "invertibility and the characteristic equation λ² - tr(A)λ + det(A) = 0."
            ),
            "governing_formula": r"\det\begin{pmatrix}a&b\\c&d\end{pmatrix} = ad - bc, \quad \det(A - \lambda I) = 0",
            "symbols_legend": [
                {"symbol": "det(A)", "meaning": "Determinant (signed area scale factor; non-zero iff A is invertible)"},
                {"symbol": "tr(A)", "meaning": "Trace (sum of main diagonal entries a + d, equal to λ₁ + λ₂)"},
                {"symbol": "λ", "meaning": "Eigenvalue: scalar factor by which an eigenvector stretches under A"},
            ],
        }

    if "system" in topic:
        return {
            "concept_name": "Systems of Linear Equations (Simultaneous Intersection)",
            "plain_english": (
                "Each linear equation in x and y draws a straight line in the 2D plane. Solving a system means "
                "finding the exact point (x, y) where both lines cross—satisfying both constraints simultaneously."
            ),
            "why_it_applies": (
                f"In `{prob}`, we align both equations in standard form a₁x + b₁y = d₁ and a₂x + b₂y = d₂, "
                "verify the system determinant D = a₁b₂ - a₂b₁ ≠ 0, and solve cleanly."
            ),
            "governing_formula": r"D = a_1 b_2 - a_2 b_1, \quad x = \frac{d_1 b_2 - d_2 b_1}{D}, \quad y = \frac{a_1 d_2 - a_2 d_1}{D}",
            "symbols_legend": [
                {"symbol": "D", "meaning": "System determinant: if D ≠ 0, lines have different slopes and cross at one unique point"},
                {"symbol": "(x, y)", "meaning": "Unique coordinates where both equations hold true at the same time"},
            ],
        }

    if "inequality" in topic:
        return {
            "concept_name": "Algebraic & Graphical Inequalities (Solution Intervals / Regions)",
            "plain_english": (
                "Unlike an equation that pins down isolated points, an inequality defines an entire range (interval "
                "or shaded half-plane) of valid solutions. Every balance rule of algebra still works, with one vital "
                "twist: multiplying or dividing by a negative number reverses the inequality direction."
            ),
            "why_it_applies": (
                f"For `{prob}`, we first locate the exact boundary where equality holds, then test which side "
                "satisfies the inequality sign."
            ),
            "governing_formula": r"a < b \text{ and } c < 0 \implies ac > bc",
            "symbols_legend": [
                {"symbol": "≤, ≥", "meaning": "Inclusive boundary (solid line / closed bracket [ ])"},
                {"symbol": "<, >", "meaning": "Strict boundary (dashed line / open parenthesis ( ))"},
            ],
        }

    if "conic" in topic or "circle" in topic or "ellipse" in topic or "hyperbola" in topic:
        return {
            "concept_name": "Conic Sections in Analytic Geometry",
            "plain_english": (
                "Circles, ellipses, parabolas, and hyperbolas are all cross-sections of a double cone. Writing their "
                "equations in standard form lets us read off the center, semi-axes, foci, and asymptotes directly "
                "from the coefficients."
            ),
            "why_it_applies": (
                f"In `{prob}`, the signs and denominators on the x² and y² terms immediately identify the conic type "
                "and give exact coordinates for its geometric landmarks."
            ),
            "governing_formula": r"\frac{(x-h)^2}{a^2} \pm \frac{(y-k)^2}{b^2} = 1",
            "symbols_legend": [
                {"symbol": "(h, k)", "meaning": "Center coordinates of the conic section"},
                {"symbol": "a, b", "meaning": "Horizontal and vertical semi-axes (or radius r when a = b)"},
                {"symbol": "c, e", "meaning": "Focal distance c and eccentricity e = c/a measuring how stretched the curve is"},
            ],
        }

    if "financial" in topic:
        return {
            "concept_name": "Exponential Growth & Compound Interest Modeling",
            "plain_english": (
                "Compound interest grows exponentially because each compounding period earns interest not just on "
                "your initial principal, but also on all previously accumulated interest."
            ),
            "why_it_applies": (
                f"In `{prob}`, extracting the principal P, decimal rate r, time t, and frequency n maps the word "
                "problem directly onto the exponential growth equation A = P(1 + r/n)^(nt)."
            ),
            "governing_formula": r"A = P\left(1 + \frac{r}{n}\right)^{nt}",
            "symbols_legend": [
                {"symbol": "P", "meaning": "Initial principal invested or borrowed"},
                {"symbol": "r", "meaning": "Annual interest rate expressed as a decimal (e.g., 6% = 0.06)"},
                {"symbol": "n", "meaning": "Number of compounding periods per year (12 = monthly, 4 = quarterly)"},
                {"symbol": "t", "meaning": "Total elapsed time in years"},
            ],
        }

    if "factor" in topic or "expansion" in topic:
        return {
            "concept_name": "Polynomial Factoring & Distributive Expansion",
            "plain_english": (
                "Factoring rewrites a sum of terms as a product of irreducible blocks so each root can be read off "
                "immediately via the Zero Product Property. Expanding reverses the process using the distributive law."
            ),
            "why_it_applies": f"For `{prob}`, writing the polynomial in descending powers reveals its roots and linear factors.",
            "governing_formula": r"a(x - r_1)(x - r_2)\cdots(x - r_n) = 0",
            "symbols_legend": [
                {"symbol": "r_k", "meaning": "A root (zero) where P(r_k) = 0, corresponding to factor (x - r_k)"},
                {"symbol": "a", "meaning": "Leading coefficient scaling the polynomial curve"},
            ],
        }

    if "trigonometry" in topic or "angle" in topic:
        return {
            "concept_name": "Unit Circle Trigonometry & Radian Measure",
            "plain_english": (
                "Trigonometric functions map an angle on the unit circle to exact horizontal (cos), vertical (sin), or "
                "slope (tan) coordinates. Because circling by 2π radians (360°) lands back on the same point, trig equations repeat periodically."
            ),
            "why_it_applies": f"In `{prob}`, converting cleanly between radians and degrees or inverting trig ratios locates all periodic solutions.",
            "governing_formula": r"180^\circ = \pi\text{ rad}, \quad \sin^2\theta + \cos^2\theta = 1",
            "symbols_legend": [
                {"symbol": "θ", "meaning": "Angle measured counterclockwise from the positive x-axis"},
                {"symbol": "k ∈ ℤ", "meaning": "Any integer representing full periodic revolutions"},
            ],
        }

    if "geometry" in topic or "coordinate" in topic or "mensuration" in topic:
        return {
            "concept_name": "Coordinate & Euclidean Geometry Formulas",
            "plain_english": (
                "Coordinate geometry connects algebra and space: Pythagorean differences Δx and Δy give exact lengths "
                "and slopes between points, while mensuration formulas measure planar areas and 3D volumes from dimensions."
            ),
            "why_it_applies": f"In `{prob}`, substituting the given coordinates or dimensions into standard geometric invariants yields exact measurements.",
            "governing_formula": r"d = \sqrt{(x_2-x_1)^2 + (y_2-y_1)^2}, \quad M = \left(\frac{x_1+x_2}{2}, \frac{y_1+y_2}{2}\right)",
            "symbols_legend": [
                {"symbol": "(x₁, y₁), (x₂, y₂)", "meaning": "Coordinates of the given points in the Cartesian plane"},
                {"symbol": "r, h, b", "meaning": "Geometric radius, perpendicular height, and base length"},
            ],
        }

    if "probability" in topic or "combinatorics" in topic:
        return {
            "concept_name": "Counting Principles (nCr / nPr) & Probability",
            "plain_english": (
                "Probability divides the number of favorable outcomes by the total equally likely sample space. "
                "Combinations C(n,r) count unordered selections, while permutations P(n,r) count ordered arrangements."
            ),
            "why_it_applies": f"In `{prob}`, enumerating the sample space or applying factorials counts every outcome without double-counting.",
            "governing_formula": r"P(E) = \frac{|E|}{|S|}, \quad \binom{n}{r} = \frac{n!}{r!(n-r)!}",
            "symbols_legend": [
                {"symbol": "|E|, |S|", "meaning": "Number of favorable outcomes |E| and total outcomes |S|"},
                {"symbol": "n!", "meaning": "n factorial = n·(n-1)·...·2·1 (number of full orderings of n items)"},
            ],
        }

    if "statistics" in topic or "data analysis" in topic:
        return {
            "concept_name": "Descriptive Statistics (Center & Spread)",
            "plain_english": (
                "Measures of center (mean and median) summarize the typical value of a dataset, while variance and "
                "standard deviation quantify how far values spread around the mean."
            ),
            "why_it_applies": f"For `{prob}`, summing values and squared deviations gives exact center and spread metrics.",
            "governing_formula": r"\bar{x} = \frac{1}{n}\sum_{i=1}^n x_i, \quad \sigma = \sqrt{\frac{1}{n}\sum_{i=1}^n (x_i - \bar{x})^2}",
            "symbols_legend": [
                {"symbol": "x̄", "meaning": "Arithmetic mean (average) of the dataset"},
                {"symbol": "σ, s", "meaning": "Population standard deviation (÷ n) and sample standard deviation (÷ (n-1))"},
            ],
        }

    if any(k in topic for k in ("exponential", "logarithmic", "radical", "absolute value")):
        return {
            "concept_name": f"Inverse Operations — {sol.get('topic', 'Algebra')}",
            "plain_english": (
                "Each non-polynomial operation has an exact inverse: exponentials and logarithms undo each other, "
                "squaring undoes a square root (requiring domain checks), and absolute value splits into ± branches."
            ),
            "why_it_applies": f"In `{prob}`, applying the matching inverse reduces the equation cleanly to linear algebra while checking domain constraints.",
            "governing_formula": r"b^u = c \iff u = \log_b(c), \quad |u| = c \iff u = \pm c \;(c \ge 0)",
            "symbols_legend": [
                {"symbol": "b", "meaning": "Exponential / logarithmic base (b > 0, b ≠ 1)"},
                {"symbol": "ln", "meaning": "Natural logarithm (base e ≈ 2.71828)"},
            ],
        }

    if "king" in topic:
        return {
            "concept_name": "King's Property in Definite Integration",
            "plain_english": (
                "Reversing the interval of integration via the substitution t = a + b - x leaves the definite integral's "
                "signed area identical. Adding I = ∫f(x)dx to I = ∫f(a+b-x)dx often collapses ugly trigonometric or fractional denominators to a constant."
            ),
            "why_it_applies": f"In `{prob}`, f(x) + f(a + b - x) cancels to a pure constant K over [a, b], immediately yielding I = K(b - a)/2.",
            "governing_formula": r"\int_a^b f(x)\,dx = \int_a^b f(a + b - x)\,dx = \frac{1}{2}\int_a^b \left[f(x) + f(a+b-x)\right]dx",
            "symbols_legend": [
                {"symbol": "a, b", "meaning": "Lower and upper bounds of the definite integral"},
                {"symbol": "a + b - x", "meaning": "Reflection of point x across the midpoint (a+b)/2"},
            ],
        }

    if "am-gm" in topic:
        return {
            "concept_name": "AM-GM Inequality (Arithmetic Mean ≥ Geometric Mean)",
            "plain_english": (
                "For any positive quantities, the arithmetic average (u + v)/2 is always at least their geometric mean √(uv). "
                "When the product u·v cancels a variable (like x · 1/x = 1), AM-GM yields an instant exact global minimum."
            ),
            "why_it_applies": f"In `{prob}`, multiplying the positive terms eliminates x, locking in an exact lower bound achieved when the two terms are equal.",
            "governing_formula": r"\frac{u + v}{2} \ge \sqrt{uv} \quad (u, v > 0,\text{ equality iff } u = v)",
            "symbols_legend": [
                {"symbol": "u, v", "meaning": "Positive additive terms whose product simplifies to a constant"},
            ],
        }

    if "vieta" in topic:
        return {
            "concept_name": "Vieta's Formulas (Symmetric Root Identities)",
            "plain_english": (
                "Vieta's Formulas connect polynomial coefficients straight to the sum and product of roots without ever "
                "solving for individual roots using radicals."
            ),
            "why_it_applies": f"In `{prob}`, any symmetric expression such as α² + β² or 1/α + 1/β rewrites cleanly using only α+β = -b/a and αβ = c/a.",
            "governing_formula": r"\alpha + \beta = -\frac{b}{a}, \quad \alpha\beta = \frac{c}{a}, \quad \alpha^2 + \beta^2 = (\alpha+\beta)^2 - 2\alpha\beta",
            "symbols_legend": [
                {"symbol": "α, β", "meaning": "The two roots (real or complex) of ax² + bx + c = 0"},
            ],
        }

    # General Algebraic / Function / Word Problem Primer
    return {
        "concept_name": f"Structured Problem Solving — {sol.get('topic', 'Mathematics')}",
        "plain_english": (
            "Every mathematical transformation preserves equivalence: we apply inverse operations, canonical "
            "identities, or structural decompositions step-by-step until the unknown quantity is completely isolated "
            "and independently verified."
        ),
        "why_it_applies": (
            f"In `{prob}`, breaking the problem into named rules ensures every transition is transparent, "
            "reversible, and geometrically or numerically checkable."
        ),
        "governing_formula": sol.get("final_answer_latex") or r"\text{LHS} = \text{RHS}",
        "symbols_legend": [
            {"symbol": "x, y, t", "meaning": "Variables representing unknown or varying quantities"},
            {"symbol": "f(x)", "meaning": "Output value assigned to input x by the rule f"},
        ],
    }


def _enrich_steps_and_modes(raw_problem: str, sol: Dict[str, Any], concept: Dict[str, Any]) -> Dict[str, Any]:
    """Build Deep Concept steps, Exam Full-Marks Format, and Hint-by-Hint Mode."""
    orig_steps = sol.get("steps") or []
    deep_steps: List[Dict[str, Any]] = []
    exam_steps: List[Dict[str, Any]] = []

    # Exam Step 1: Given + Governing Formula
    exam_steps.append({
        "label": "Given",
        "text": f"Problem statement: {raw_problem}",
        "latex": "",
    })
    if concept.get("governing_formula"):
        exam_steps.append({
            "label": "Formula / Theorem",
            "text": f"By {concept['concept_name']}:",
            "latex": concept["governing_formula"],
        })

    for idx, st in enumerate(orig_steps, 1):
        title = st.get("title", f"Step {idx}")
        expl = st.get("explanation", "")
        latex = st.get("latex", "")
        tool_used = st.get("tool_used") or concept["concept_name"]
        why_note = st.get("why_detail") or (
            f"Why this step works: {expl} Each side/term is transformed using {tool_used} while preserving exact mathematical equivalence."
        )
        deep_steps.append({
            "title": title,
            "tool_used": tool_used,
            "explanation": expl,
            "why_detail": why_note,
            "latex": latex,
        })
        exam_steps.append({
            "label": f"Step {idx}",
            "text": title,
            "latex": latex,
        })

    exam_steps.append({
        "label": "Final Answer",
        "text": sol.get("summary", "Verified result."),
        "latex": sol.get("final_answer_latex", ""),
    })

    # Hint-by-Hint Mode (4 progressive non-spoiler hints)
    hints: List[Dict[str, str]] = [
        {
            "level": "Hint 1 — Recognize the Tool",
            "text": f"Start by identifying the mathematical framework: {concept['concept_name']}. {concept['why_it_applies']}",
        }
    ]
    if orig_steps:
        hints.append({
            "level": "Hint 2 — Initial Setup",
            "text": f"Begin with: {orig_steps[0]['title']}. {orig_steps[0]['explanation']}",
        })
    if len(orig_steps) >= 2:
        hints.append({
            "level": "Hint 3 — Key Transformation",
            "text": f"Next, perform: {orig_steps[1]['title']}. Think carefully about {orig_steps[1]['explanation']}",
        })
    if len(orig_steps) >= 3:
        hints.append({
            "level": "Hint 4 — Final Push & Sanity Check",
            "text": f"Almost there! Complete '{orig_steps[-1]['title']}' and substitute your answer back into the original equation to confirm both sides match.",
        })
    else:
        hints.append({
            "level": "Hint 4 — Verification Check",
            "text": "Substitute your result back into the original expression (or check a test point on the graph) before revealing the full solution.",
        })

    return {
        "deep_steps": deep_steps,
        "exam_steps": exam_steps,
        "hints": hints,
    }


def _attach_interactive_sliders(raw_problem: str, sol: Dict[str, Any]) -> None:
    """Attach interactive parameter sliders metadata to 2D, 3D, and Complex graphs."""
    graph = sol.get("graph")
    if not graph or not isinstance(graph, dict):
        return

    dim = graph.get("dimension")
    kind = graph.get("kind")
    topic = (sol.get("topic") or "").lower()

    if dim == "2d" and kind == "polar":
        graph["sliders"] = {
            "mode": "polar",
            "controls": [
                {"id": "a", "label": "Radius Scale (a)", "min": 0.2, "max": 4.0, "step": 0.1, "value": 1.0},
                {"id": "shift", "label": "Radial Offset (b)", "min": -2.0, "max": 2.0, "step": 0.1, "value": 0.0},
            ],
        }
        return

    if dim == "2d":
        if "quadratic" in topic:
            # Try extracting exact a, b, c from step 1 explanation
            a, b, c = 1.0, -5.0, 6.0
            for st in sol.get("steps", []):
                m = re.search(r"a\s*=\s*(-?\d+(?:\.\d+)?),\s*b\s*=\s*(-?\d+(?:\.\d+)?),\s*c\s*=\s*(-?\d+(?:\.\d+)?)", st.get("explanation", ""))
                if m:
                    a, b, c = float(m.group(1)), float(m.group(2)), float(m.group(3))
                    break
            graph["sliders"] = {
                "mode": "quadratic",
                "formula_label": "y = a·x² + b·x + c",
                "controls": [
                    {"id": "a", "label": "a (curvature)", "min": -5.0, "max": 5.0, "step": 0.25, "value": a},
                    {"id": "b", "label": "b (slope/shift)", "min": -10.0, "max": 10.0, "step": 0.5, "value": b},
                    {"id": "c", "label": "c (y-intercept)", "min": -10.0, "max": 10.0, "step": 0.5, "value": c},
                ],
            }
        else:
            graph["sliders"] = {
                "mode": "transform2d",
                "formula_label": "y = a · f(x - h) + k",
                "controls": [
                    {"id": "a", "label": "Vertical Scale (a)", "min": -3.0, "max": 3.0, "step": 0.1, "value": 1.0},
                    {"id": "h", "label": "Horizontal Shift (h)", "min": -5.0, "max": 5.0, "step": 0.25, "value": 0.0},
                    {"id": "k", "label": "Vertical Shift (k)", "min": -6.0, "max": 6.0, "step": 0.25, "value": 0.0},
                ],
            }
        return

    if dim == "3d":
        if kind == "surface":
            graph["sliders"] = {
                "mode": "surface3d",
                "formula_label": "z = a · f(x, y) + c",
                "controls": [
                    {"id": "a", "label": "Amplitude (a)", "min": -3.0, "max": 3.0, "step": 0.1, "value": 1.0},
                    {"id": "c", "label": "Elevation Shift (c)", "min": -4.0, "max": 4.0, "step": 0.25, "value": 0.0},
                ],
            }
        elif kind == "vectors3d":
            graph["sliders"] = {
                "mode": "vectors3d",
                "formula_label": "(a·u) × (b·v)",
                "controls": [
                    {"id": "a", "label": "Scale u (a)", "min": 0.2, "max": 3.0, "step": 0.1, "value": 1.0},
                    {"id": "b", "label": "Scale v (b)", "min": 0.2, "max": 3.0, "step": 0.1, "value": 1.0},
                ],
            }
        elif kind == "curve3d":
            graph["sliders"] = {
                "mode": "curve3d",
                "formula_label": "Scale (a·x, a·y, b·z)",
                "controls": [
                    {"id": "a", "label": "XY Radius (a)", "min": 0.2, "max": 3.0, "step": 0.1, "value": 1.0},
                    {"id": "b", "label": "Z Pitch (b)", "min": 0.2, "max": 3.0, "step": 0.1, "value": 1.0},
                ],
            }
        return

    if dim == "complex":
        graph["sliders"] = {
            "mode": "complex",
            "formula_label": "z' = r · e^(iθ) · z",
            "controls": [
                {"id": "r", "label": "Modulus Scale (r)", "min": 0.2, "max": 3.0, "step": 0.1, "value": 1.0},
                {"id": "theta", "label": "Phase Rotation θ (°)", "min": -180, "max": 180, "step": 5, "value": 0},
            ],
        }


def enrich_solution_pedagogy(raw_problem: str, sol: Dict[str, Any]) -> Dict[str, Any]:
    """Attach zero-prior-knowledge concept primer, 3 modes, and interactive graph sliders."""
    if sol.get("solved_offline") is False:
        sol["pedagogy"] = {
            "needs_ai_key": True,
            "concept_brief": {
                "concept_name": "Live AI Key Required for Open-Ended / Advanced Reasoning",
                "plain_english": (
                    "The built-in SymPy / offline engine solves deterministic math problems directly without internet access, "
                    "but open-ended JEE/Olympiad proofs beyond deterministic CAS parsing need a live AI model."
                ),
                "why_it_applies": f"Adding any free API key (Gemini, Groq, or OpenRouter) lets EulerAI tutor `{raw_problem.strip()}` with full step-by-step rigor.",
                "governing_formula": r"\text{Admin Console} \rightarrow \text{AI Engine \& Free Keys}",
                "symbols_legend": [
                    {"symbol": "GEMINI_API_KEY", "meaning": "Free key from aistudio.google.com/apikey"},
                    {"symbol": "GROQ_API_KEY / OPENROUTER_API_KEY", "meaning": "Free fast inference keys from console.groq.com / openrouter.ai"},
                ],
            },
            "exam_steps": [
                {"label": "Status", "text": sol.get("summary", "Requires live AI provider."), "latex": sol.get("final_answer_latex", "")},
            ],
            "hints": [
                {"level": "Setup Tip", "text": "Primary Admin: open 🛡️ Admin Console → 🤖 AI Engine & Free Keys to paste a free Gemini, Groq, or OpenRouter key."},
            ],
        }
        return sol

    concept = _build_concept_brief(raw_problem, sol)
    modes = _enrich_steps_and_modes(raw_problem, sol, concept)
    _attach_interactive_sliders(raw_problem, sol)

    sol["steps"] = modes["deep_steps"]
    ped: Dict[str, Any] = {
        "needs_ai_key": False,
        "concept_brief": concept,
        "exam_steps": modes["exam_steps"],
        "hints": modes["hints"],
    }
    if sol.get("competitive_theorems"):
        ped["competitive_theorems"] = sol["competitive_theorems"]
    if sol.get("exam_shortcut"):
        ped["exam_shortcut"] = sol["exam_shortcut"]
    sol["pedagogy"] = ped
    return sol


# ---------------------------------------------------------------------------
# Generate 3 Similar Practice Problems (with verified answers & hints)
# ---------------------------------------------------------------------------

def generate_three_practice_problems(topic: str, original_problem: str = "") -> List[Dict[str, Any]]:
    """Generate 3 fresh, verified practice problems matching the current topic."""
    t = (topic or "").lower()
    candidates: List[Dict[str, str]] = []

    if "complex" in t and "quadratic" in t:
        pairs = [(-1, 2), (2, 3), (-3, 1), (1, 4), (-2, 5)]
        random.shuffle(pairs)
        for p, q in pairs[:3]:
            b = -2 * p
            c = p * p + q * q
            sign_b = "+" if b >= 0 else "-"
            prob = f"x^2 {sign_b} {abs(b)}x + {c} = 0"
            candidates.append({
                "problem": prob,
                "hint": f"Complete the square or use the discriminant Δ = b² - 4ac; expect complex conjugates {p} ± {q}i.",
            })
    elif "quadratic" in t:
        root_pairs = [(1, 4), (-2, 5), (3, 6), (-3, 2), (2, 7), (-4, -1)]
        random.shuffle(root_pairs)
        for r1, r2 in root_pairs[:3]:
            b = -(r1 + r2)
            c = r1 * r2
            sb = f"+ {b}x" if b > 0 else (f"- {abs(b)}x" if b < 0 else "")
            sc = f"+ {c}" if c > 0 else (f"- {abs(c)}" if c < 0 else "")
            prob = f"x^2 {sb} {sc} = 0".replace("  ", " ")
            candidates.append({
                "problem": prob,
                "hint": f"Look for two numbers that multiply to {c} and add to {b}, or compute Δ = b² - 4ac.",
            })
    elif "different" in t:
        templates = [
            ("d/dx (2x^3 - 6x + 4)", "Apply the Power Rule d/dx(xⁿ) = n·xⁿ⁻¹ term by term."),
            ("d/dx (x^4 - 4x^2 + 3)", "Differentiate each power separately and factor to find critical points."),
            ("d/dx (sin(x) + 3x^2)", "Use d/dx(sin x) = cos x together with the Power Rule."),
            ("d/dx (x^2 * exp(x))", "Apply the Product Rule: (u·v)' = u'v + uv'."),
        ]
        random.shuffle(templates)
        for p, h in templates[:3]:
            candidates.append({"problem": p, "hint": h})
    elif "integral" in t:
        templates = [
            ("integrate 3x^2 + 2x from 0 to 2", "Find F(x) = x³ + x², then evaluate F(2) - F(0)."),
            ("integrate 4x^3 - 2x from 1 to 3", "Use the reverse Power Rule ∫xⁿ dx = xⁿ⁺¹/(n+1)."),
            ("integrate sin(x) from 0 to pi", "Recall ∫sin(x) dx = -cos(x) + C."),
            ("integrate 6x^2 + 1", "Integrate term by term and include + C."),
        ]
        random.shuffle(templates)
        for p, h in templates[:3]:
            candidates.append({"problem": p, "hint": h})
    elif "3d" in t or "surface" in t:
        templates = [
            ("z = x^2 - y^2", "Compute ∂z/∂x treating y as constant, and ∂z/∂y treating x as constant."),
            ("z = x^2 + 2*y^2", "An elliptic paraboloid opening upward—find its gradient ∇f."),
            ("z = cos(x) * sin(y)", "Differentiate the trig factor matching each partial variable."),
        ]
        for p, h in templates:
            candidates.append({"problem": p, "hint": h})
    elif "vector" in t:
        templates = [
            ("<2, 1, -1> cross <1, 3, 2>", "Set up the 3×3 determinant with i, j, k in the top row."),
            ("<3, -2, 1> dot <4, 1, 5>", "Multiply matching components and sum them."),
            ("<1, 0, 2> cross <0, 4, -1>", "Watch the negative sign on the middle j-component!"),
        ]
        for p, h in templates:
            candidates.append({"problem": p, "hint": h})
    elif "complex" in t:
        templates = [
            ("(2 + 3i) * (1 - 4i)", "Expand using FOIL and replace i² with -1."),
            ("(4 + 2i) / (1 + i)", "Multiply numerator and denominator by the conjugate (1 - i)."),
            ("z^3 = 8", "Write 8 in polar form 8·e^(i·0) and apply De Moivre's Root Formula."),
        ]
        for p, h in templates:
            candidates.append({"problem": p, "hint": h})
    elif "polar" in t:
        templates = [
            ("r = 3*cos(2*theta)", "Notice cos(2θ) produces a symmetric 4-petal rose."),
            ("r = 2 + 2*cos(theta)", "When a = b in a + b·cos(θ), the curve forms a cardioid."),
            ("r = 4*sin(3*theta)", "An odd multiplier n = 3 produces exactly 3 petals."),
        ]
        for p, h in templates:
            candidates.append({"problem": p, "hint": h})
    elif "limit" in t:
        templates = [
            ("lim_(x->0) sin(2*x)/x", "Check 0/0 indeterminate form, then apply L'Hôpital's Rule."),
            ("lim_(x->2) (x^2 - 4)/(x - 2)", "Factor the numerator (x-2)(x+2) or use L'Hôpital's Rule."),
            ("lim_(x->oo) (3*x^2 + 1)/(x^2 + 5)", "Compare leading terms of numerator and denominator."),
        ]
        for p, h in templates:
            candidates.append({"problem": p, "hint": h})
    else:
        templates = [
            ("3x - 7 = 2x + 5", "Collect variable terms on the left and constants on the right."),
            ("x^2 - 7x + 12 = 0", "Factor into (x - p)(x - q) = 0 or apply the Quadratic Formula."),
            ("2x + y = 7, x - y = 2", "Add the two equations together to eliminate y immediately."),
        ]
        for p, h in templates:
            candidates.append({"problem": p, "hint": h})

    results: List[Dict[str, Any]] = []
    for item in candidates[:3]:
        solved = solve_math_problem(item["problem"])
        results.append({
            "problem": item["problem"],
            "topic": solved.get("topic", topic),
            "difficulty": solved.get("difficulty", "Intermediate"),
            "hint": item["hint"],
            "answer_latex": solved.get("final_answer_latex", ""),
            "answer_summary": solved.get("summary", ""),
        })
    return results
