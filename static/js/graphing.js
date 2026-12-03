/**
 * Dynamic Graph Engine: 2D (Cartesian, Polar, Conic, Inequalities), 3D (Surfaces, Curves, Vectors),
 * and Imaginary / Complex Plane (Argand Diagrams & Complex Mappings)
 * + Live Interactive Parameter Sliders (a, b, c, r, θ) that transform graphs in real time!
 */

const renderedGraphs = [];

function getThemeColors() {
  const dark = document.documentElement.getAttribute("data-theme") === "dark";
  return {
    dark,
    bg: dark ? "#0f172a" : "#ffffff",
    paper: dark ? "#0f172a" : "#ffffff",
    grid: dark ? "#1e293b" : "#e2e8f0",
    axis: dark ? "#64748b" : "#475569",
    text: dark ? "#e2e8f0" : "#0f172a",
  };
}

/**
 * Compute a transformed copy of graphSpec from interactive slider values.
 */
function applySliderTransform(baseSpec, params) {
  const sliders = baseSpec.sliders;
  if (!sliders || !params) return baseSpec;
  const mode = sliders.mode;

  // 1. Live Quadratic y = a*x^2 + b*x + c with live roots & vertex!
  if (mode === "quadratic") {
    const a = Number(params.a ?? 1);
    const b = Number(params.b ?? 0);
    const c = Number(params.c ?? 0);
    const vx = Math.abs(a) > 1e-6 ? -b / (2 * a) : 0;
    const vy = a * vx * vx + b * vx + c;
    const span = 8;
    const xs = [], ys = [];
    for (let i = 0; i <= 200; i++) {
      const xv = vx - span + (2 * span * i) / 200;
      xs.push(Number(xv.toFixed(4)));
      ys.push(Number((a * xv * xv + b * xv + c).toFixed(4)));
    }
    const kpts = [];
    if (Math.abs(a) > 1e-6) {
      kpts.push({ x: Number(vx.toFixed(3)), y: Number(vy.toFixed(3)), label: `Vertex (${vx.toFixed(2)}, ${vy.toFixed(2)})`, kind: "extremum" });
      const disc = b * b - 4 * a * c;
      if (disc >= 0) {
        const sq = Math.sqrt(disc);
        const r1 = (-b - sq) / (2 * a);
        const r2 = (-b + sq) / (2 * a);
        kpts.push({ x: Number(r1.toFixed(3)), y: 0, label: `Root (${r1.toFixed(2)}, 0)`, kind: "root" });
        if (Math.abs(r1 - r2) > 1e-4) {
          kpts.push({ x: Number(r2.toFixed(3)), y: 0, label: `Root (${r2.toFixed(2)}, 0)`, kind: "root" });
        }
      }
    }
    return {
      ...baseSpec,
      title: `y = ${a}x² ${b >= 0 ? "+" : "-"} ${Math.abs(b)}x ${c >= 0 ? "+" : "-"} ${Math.abs(c)}`,
      curves: [{ name: `y = ${a}x² + ${b}x + ${c}`, x: xs, y: ys, color: "#6366f1" }],
      key_points: kpts,
    };
  }

  // 2. General 2D Curve Transform: y' = a * y + k, x' = x + h
  if (mode === "transform2d") {
    const a = Number(params.a ?? 1);
    const h = Number(params.h ?? 0);
    const k = Number(params.k ?? 0);
    return {
      ...baseSpec,
      curves: (baseSpec.curves || []).map((cv) => ({
        ...cv,
        x: cv.x.map((xv) => (xv == null ? null : Number((xv + h).toFixed(4)))),
        y: cv.y.map((yv) => (yv == null ? null : Number((a * yv + k).toFixed(4)))),
      })),
      key_points: (baseSpec.key_points || []).map((p) => ({
        ...p,
        x: Number((p.x + h).toFixed(3)),
        y: Number((a * p.y + k).toFixed(3)),
      })),
      shaded_region: baseSpec.shaded_region
        ? {
            ...baseSpec.shaded_region,
            x: baseSpec.shaded_region.x.map((xv) => (xv == null ? null : Number((xv + h).toFixed(4)))),
            y: baseSpec.shaded_region.y.map((yv) => (yv == null ? null : Number((a * yv + k).toFixed(4)))),
          }
        : null,
    };
  }

  // 3. Polar Curve: r' = a * r + shift
  if (mode === "polar") {
    const a = Number(params.a ?? 1);
    const shift = Number(params.shift ?? 0);
    const newR = (baseSpec.r || []).map((rv) => (rv == null ? null : Number((a * rv + shift).toFixed(4))));
    const newX = newR.map((rv, i) => (rv == null ? null : Number((rv * Math.cos(((baseSpec.theta_deg[i] || 0) * Math.PI) / 180)).toFixed(4))));
    const newY = newR.map((rv, i) => (rv == null ? null : Number((rv * Math.sin(((baseSpec.theta_deg[i] || 0) * Math.PI) / 180)).toFixed(4))));
    return { ...baseSpec, r: newR, x: newX, y: newY };
  }

  // 4. 3D Surface: z' = a * z + c
  if (mode === "surface3d") {
    const a = Number(params.a ?? 1);
    const c = Number(params.c ?? 0);
    return {
      ...baseSpec,
      z: (baseSpec.z || []).map((row) => row.map((zv) => (zv == null ? null : Number((a * zv + c).toFixed(4))))),
    };
  }

  // 5. 3D Vectors: scale u by a, v by b, live recompute cross product!
  if (mode === "vectors3d") {
    const a = Number(params.a ?? 1);
    const b = Number(params.b ?? 1);
    const vecs = (baseSpec.vectors || []).map((v) => ({ ...v, to: [...v.to] }));
    if (vecs[0]) vecs[0].to = vecs[0].to.map((n) => Number((n * a).toFixed(3)));
    if (vecs[1]) vecs[1].to = vecs[1].to.map((n) => Number((n * b).toFixed(3)));
    if (vecs[2] && vecs[0] && vecs[1]) {
      const u = vecs[0].to, v = vecs[1].to;
      vecs[2].to = [
        Number((u[1] * v[2] - u[2] * v[1]).toFixed(3)),
        Number((u[2] * v[0] - u[0] * v[2]).toFixed(3)),
        Number((u[0] * v[1] - u[1] * v[0]).toFixed(3)),
      ];
    }
    return { ...baseSpec, vectors: vecs };
  }

  // 6. 3D Space Curve
  if (mode === "curve3d") {
    const a = Number(params.a ?? 1);
    const b = Number(params.b ?? 1);
    return {
      ...baseSpec,
      x: baseSpec.x.map((v) => Number((v * a).toFixed(4))),
      y: baseSpec.y.map((v) => Number((v * a).toFixed(4))),
      z: baseSpec.z.map((v) => Number((v * b).toFixed(4))),
    };
  }

  // 7. Complex Argand Plane: multiply by r * e^(i*theta)
  if (mode === "complex") {
    const r = Number(params.r ?? 1);
    const rad = (Number(params.theta ?? 0) * Math.PI) / 180;
    const cosT = Math.cos(rad);
    const sinT = Math.sin(rad);
    const newPts = (baseSpec.points || []).map((p) => {
      const re = r * (p.re * cosT - p.im * sinT);
      const im = r * (p.re * sinT + p.im * cosT);
      return {
        ...p,
        re: Number(re.toFixed(3)),
        im: Number(im.toFixed(3)),
        label: `${re.toFixed(2)} ${im >= 0 ? "+" : "-"} ${Math.abs(im).toFixed(2)}i`,
      };
    });
    return {
      ...baseSpec,
      points: newPts,
      circle_radius: baseSpec.circle_radius ? Number((baseSpec.circle_radius * r).toFixed(3)) : null,
    };
  }

  return baseSpec;
}

export function renderGraph(containerEl, graphSpec, sliderHostEl = null) {
  if (!containerEl || !graphSpec) return;
  const entry = { el: containerEl, baseSpec: graphSpec, currentSpec: graphSpec };
  renderedGraphs.push(entry);
  _drawGraph(containerEl, graphSpec);

  if (sliderHostEl && graphSpec.sliders && graphSpec.sliders.controls?.length) {
    mountSliders(sliderHostEl, entry);
  }
}

function mountSliders(hostEl, entry) {
  const { controls, formula_label } = entry.baseSpec.sliders;
  const params = {};
  controls.forEach((c) => {
    params[c.id] = c.value;
  });

  hostEl.innerHTML = "";
  const header = document.createElement("div");
  header.className = "sliders-head";
  header.innerHTML = `
    <span class="sliders-title">🎛️ Interactive Parameters ${formula_label ? `<code>${formula_label}</code>` : ""}</span>
    <button type="button" class="btn btn-ghost btn-sm sliders-reset">↺ Reset</button>
  `;
  hostEl.appendChild(header);

  const grid = document.createElement("div");
  grid.className = "sliders-grid";

  const inputsMap = {};
  controls.forEach((ctrl) => {
    const wrap = document.createElement("div");
    wrap.className = "slider-item";
    wrap.innerHTML = `
      <div class="slider-label-row">
        <span>${ctrl.label}</span>
        <strong class="slider-val">${ctrl.value}</strong>
      </div>
      <input type="range" class="param-slider" min="${ctrl.min}" max="${ctrl.max}" step="${ctrl.step}" value="${ctrl.value}" />
    `;
    const inp = wrap.querySelector("input");
    const valEl = wrap.querySelector(".slider-val");
    inputsMap[ctrl.id] = { inp, valEl, def: ctrl.value };

    inp.addEventListener("input", () => {
      params[ctrl.id] = Number(inp.value);
      valEl.textContent = inp.value;
      entry.currentSpec = applySliderTransform(entry.baseSpec, params);
      _drawGraph(entry.el, entry.currentSpec);
    });
    grid.appendChild(wrap);
  });

  header.querySelector(".sliders-reset")?.addEventListener("click", () => {
    Object.entries(inputsMap).forEach(([id, item]) => {
      item.inp.value = item.def;
      item.valEl.textContent = String(item.def);
      params[id] = item.def;
    });
    entry.currentSpec = entry.baseSpec;
    _drawGraph(entry.el, entry.baseSpec);
  });

  hostEl.appendChild(grid);
}

export function rerenderAllGraphsForTheme() {
  for (let i = renderedGraphs.length - 1; i >= 0; i--) {
    const item = renderedGraphs[i];
    if (!document.body.contains(item.el)) {
      renderedGraphs.splice(i, 1);
      continue;
    }
    _drawGraph(item.el, item.currentSpec || item.baseSpec);
  }
}

function _drawGraph(el, spec) {
  if (window.Plotly && typeof window.Plotly.newPlot === "function") {
    _renderWithPlotly(el, spec);
  } else {
    _renderWithCanvasFallback(el, spec);
  }
}

// ===========================================================================
// PLOTLY.JS INTERACTIVE RENDERER (2D, Polar, 3D WebGL, Complex Argand)
// ===========================================================================
function _renderWithPlotly(el, spec) {
  const c = getThemeColors();
  const baseLayout = {
    paper_bgcolor: c.paper,
    plot_bgcolor: c.bg,
    font: { color: c.text, family: "Inter, system-ui, sans-serif", size: 12 },
    margin: { t: 24, r: 22, b: 44, l: 50 },
    showlegend: true,
    legend: { orientation: "h", y: -0.18 },
    hovermode: "closest",
  };
  const config = { responsive: true, displaylogo: false, scrollZoom: true };

  if (spec.dimension === "2d" && spec.kind === "polar") {
    const traces = [{
      type: "scatterpolar",
      mode: "lines",
      r: spec.r,
      theta: spec.theta_deg,
      name: spec.title || "r(θ)",
      line: { color: "#6366f1", width: 2.8 },
    }];
    const layout = {
      ...baseLayout,
      polar: {
        bgcolor: c.bg,
        radialaxis: { gridcolor: c.grid, linecolor: c.axis },
        angularaxis: { gridcolor: c.grid, linecolor: c.axis },
      },
    };
    window.Plotly.react(el, traces, layout, config);
    return;
  }

  if (spec.dimension === "2d") {
    const traces = [];
    if (spec.shaded_region && spec.shaded_region.x) {
      const sr = spec.shaded_region;
      if (sr.y_to !== undefined) {
        traces.push({ x: sr.x, y: sr.x.map(() => sr.y_to), mode: "lines", line: { width: 0 }, showlegend: false, hoverinfo: "skip" });
        traces.push({ x: sr.x, y: sr.y, mode: "lines", fill: "tonexty", fillcolor: "rgba(99, 102, 241, 0.22)", line: { width: 0 }, name: sr.name || "Feasible Region" });
      } else {
        traces.push({ x: sr.x, y: sr.y, mode: "lines", fill: "tozeroy", fillcolor: "rgba(16, 185, 129, 0.28)", line: { color: "#10b981", width: 1 }, name: sr.name || "Shaded Area" });
      }
    }

    (spec.curves || []).forEach((cv) => {
      traces.push({
        type: "scatter",
        mode: "lines",
        name: cv.name,
        x: cv.x,
        y: cv.y,
        line: { color: cv.color || "#6366f1", width: 2.6, dash: cv.dash || "solid" },
      });
    });

    if (spec.key_points && spec.key_points.length) {
      traces.push({
        type: "scatter",
        mode: "markers+text",
        name: "Key Points",
        x: spec.key_points.map((p) => p.x),
        y: spec.key_points.map((p) => p.y),
        text: spec.key_points.map((p) => p.label),
        textposition: "top center",
        marker: {
          size: 9,
          color: spec.key_points.map((p) => (p.kind === "root" ? "#e11d48" : p.kind === "extremum" ? "#f59e0b" : "#10b981")),
          line: { color: "#ffffff", width: 1.5 },
        },
      });
    }

    const layout = {
      ...baseLayout,
      xaxis: { title: spec.x_label || "x", gridcolor: c.grid, zerolinecolor: c.axis, zerolinewidth: 1.8 },
      yaxis: { title: spec.y_label || "y", gridcolor: c.grid, zerolinecolor: c.axis, zerolinewidth: 1.8 },
    };
    window.Plotly.react(el, traces, layout, config);
    return;
  }

  if (spec.dimension === "complex") {
    const traces = [];
    if (spec.circle_radius && spec.circle_radius > 0) {
      const r = spec.circle_radius;
      const cx = [], cy = [];
      for (let k = 0; k <= 120; k++) {
        const th = (2 * Math.PI * k) / 120;
        cx.push(r * Math.cos(th));
        cy.push(r * Math.sin(th));
      }
      traces.push({
        type: "scatter",
        mode: "lines",
        name: `|z| = ${r}`,
        x: cx,
        y: cy,
        line: { color: "#94a3b8", dash: "dot", width: 1.5 },
        hoverinfo: "skip",
      });
    }

    const pts = spec.points || [];
    if (spec.vectors) {
      pts.forEach((p) => {
        traces.push({
          type: "scatter",
          mode: "lines+markers",
          name: p.label,
          x: [0, p.re],
          y: [0, p.im],
          line: { color: p.color || "#6366f1", width: 2.6 },
          marker: { size: [4, 10], color: p.color || "#6366f1" },
        });
      });
    } else {
      traces.push({
        type: "scatter",
        mode: "markers",
        name: "Mapped w = f(z)",
        x: pts.map((p) => p.re),
        y: pts.map((p) => p.im),
        text: pts.map((p) => p.label),
        marker: { size: 8, color: pts.map((p) => p.color || "#8b5cf6") },
      });
    }

    const layout = {
      ...baseLayout,
      xaxis: { title: "Real Axis (Re)", gridcolor: c.grid, zerolinecolor: c.axis, zerolinewidth: 2, scaleanchor: "y" },
      yaxis: { title: "Imaginary Axis (Im)", gridcolor: c.grid, zerolinecolor: c.axis, zerolinewidth: 2 },
    };
    window.Plotly.react(el, traces, layout, config);
    return;
  }

  if (spec.dimension === "3d") {
    const traces = [];
    if (spec.kind === "surface") {
      traces.push({
        type: "surface",
        x: spec.x,
        y: spec.y,
        z: spec.z,
        colorscale: "Viridis",
        opacity: 0.92,
        contours: { z: { show: true, usecolormap: true, project: { z: true } } },
      });
    } else if (spec.kind === "curve3d") {
      traces.push({
        type: "scatter3d",
        mode: "lines",
        name: spec.title || "r(t)",
        x: spec.x,
        y: spec.y,
        z: spec.z,
        line: { width: 5, color: spec.z, colorscale: "Plasma" },
      });
    } else if (spec.kind === "vectors3d") {
      (spec.vectors || []).forEach((v) => {
        traces.push({
          type: "scatter3d",
          mode: "lines+markers+text",
          name: v.name,
          x: [0, v.to[0]],
          y: [0, v.to[1]],
          z: [0, v.to[2]],
          text: ["", v.name],
          line: { width: 6, color: v.color || "#6366f1" },
          marker: { size: [3, 6], color: v.color || "#6366f1" },
        });
      });
    }

    const layout = {
      ...baseLayout,
      margin: { t: 10, r: 10, b: 10, l: 10 },
      scene: {
        bgcolor: c.bg,
        xaxis: { title: spec.x_label || "X", gridcolor: c.grid, color: c.text },
        yaxis: { title: spec.y_label || "Y", gridcolor: c.grid, color: c.text },
        zaxis: { title: spec.z_label || "Z", gridcolor: c.grid, color: c.text },
      },
    };
    window.Plotly.react(el, traces, layout, config);
  }
}

// ===========================================================================
// RESILIENT OFFLINE HTML5 CANVAS FALLBACK (2D, Polar, Complex & Rotatable 3D)
// ===========================================================================
function _renderWithCanvasFallback(el, spec) {
  el.innerHTML = "";
  const canvas = document.createElement("canvas");
  canvas.style.width = "100%";
  canvas.style.height = "100%";
  canvas.style.display = "block";
  el.appendChild(canvas);

  const w = el.clientWidth || 640;
  const h = el.clientHeight || 360;
  const dpr = window.devicePixelRatio || 1;
  canvas.width = w * dpr;
  canvas.height = h * dpr;
  const ctx = canvas.getContext("2d");
  ctx.scale(dpr, dpr);

  const c = getThemeColors();

  if (spec.dimension === "3d") {
    let yaw = 0.75;
    let pitch = 0.52;
    let dragging = false;
    let lastX = 0, lastY = 0;

    const project = (x, y, z, scale) => {
      const cy = Math.cos(yaw), sy = Math.sin(yaw);
      const cp = Math.cos(pitch), sp = Math.sin(pitch);
      const x1 = x * cy - y * sy;
      const y1 = x * sy + y * cy;
      const y2 = y1 * cp - z * sp;
      return [w / 2 + x1 * scale, h / 2 - y2 * scale];
    };

    const draw3D = () => {
      ctx.fillStyle = c.bg;
      ctx.fillRect(0, 0, w, h);
      const scale = Math.min(w, h) * 0.065;
      [[5, 0, 0, "X", "#ef4444"], [0, 5, 0, "Y", "#10b981"], [0, 0, 5, "Z", "#6366f1"]].forEach(([ax, ay, az, lbl, col]) => {
        const [x0, y0] = project(0, 0, 0, scale);
        const [x1, y1] = project(ax, ay, az, scale);
        ctx.strokeStyle = col;
        ctx.lineWidth = 1.6;
        ctx.beginPath(); ctx.moveTo(x0, y0); ctx.lineTo(x1, y1); ctx.stroke();
        ctx.fillStyle = col; ctx.font = "bold 12px sans-serif"; ctx.fillText(lbl, x1 + 4, y1);
      });

      if (spec.kind === "surface" && spec.z) {
        const xs = spec.x, ys = spec.y, zg = spec.z;
        ctx.strokeStyle = "#6366f1";
        ctx.lineWidth = 0.9;
        for (let j = 0; j < ys.length; j += 2) {
          ctx.beginPath();
          let started = false;
          for (let i = 0; i < xs.length; i++) {
            const zv = zg[j][i];
            if (zv == null) { started = false; continue; }
            const [px, py] = project(xs[i], ys[j], Math.max(-5, Math.min(5, zv)), scale);
            if (!started) { ctx.moveTo(px, py); started = true; } else ctx.lineTo(px, py);
          }
          ctx.stroke();
        }
      } else if (spec.kind === "vectors3d") {
        (spec.vectors || []).forEach((v) => {
          const [x0, y0] = project(0, 0, 0, scale);
          const [x1, y1] = project(v.to[0], v.to[1], v.to[2], scale);
          ctx.strokeStyle = v.color || "#6366f1";
          ctx.lineWidth = 3;
          ctx.beginPath(); ctx.moveTo(x0, y0); ctx.lineTo(x1, y1); ctx.stroke();
          ctx.fillStyle = v.color || "#6366f1";
          ctx.fillText(v.name, x1 + 6, y1);
        });
      }
    };

    draw3D();
    canvas.style.cursor = "grab";
    canvas.addEventListener("pointerdown", (e) => { dragging = true; lastX = e.clientX; lastY = e.clientY; });
    window.addEventListener("pointerup", () => { dragging = false; });
    canvas.addEventListener("pointermove", (e) => {
      if (!dragging) return;
      yaw += (e.clientX - lastX) * 0.01;
      pitch += (e.clientY - lastY) * 0.01;
      lastX = e.clientX; lastY = e.clientY;
      draw3D();
    });
    return;
  }

  ctx.fillStyle = c.bg;
  ctx.fillRect(0, 0, w, h);

  const allX = [], allY = [];
  if (spec.dimension === "complex") {
    (spec.points || []).forEach((p) => { allX.push(p.re); allY.push(p.im); });
    if (spec.circle_radius) { allX.push(-spec.circle_radius, spec.circle_radius); allY.push(-spec.circle_radius, spec.circle_radius); }
  } else if (spec.kind === "polar") {
    (spec.x || []).forEach((v) => v != null && allX.push(v));
    (spec.y || []).forEach((v) => v != null && allY.push(v));
  } else {
    (spec.curves || []).forEach((cv) => {
      cv.x.forEach((v) => v != null && allX.push(v));
      cv.y.forEach((v) => v != null && allY.push(v));
    });
  }
  const minX = allX.length ? Math.min(-2, ...allX) : -8;
  const maxX = allX.length ? Math.max(2, ...allX) : 8;
  const minY = allY.length ? Math.min(-2, ...allY) : -8;
  const maxY = allY.length ? Math.max(2, ...allY) : 8;
  const pad = 42;
  const mapX = (x) => pad + ((x - minX) / (maxX - minX || 1)) * (w - 2 * pad);
  const mapY = (y) => h - pad - ((y - minY) / (maxY - minY || 1)) * (h - 2 * pad);

  ctx.strokeStyle = c.axis;
  ctx.lineWidth = 1.4;
  ctx.beginPath();
  ctx.moveTo(pad, mapY(0)); ctx.lineTo(w - pad, mapY(0));
  ctx.moveTo(mapX(0), pad); ctx.lineTo(mapX(0), h - pad);
  ctx.stroke();

  if (spec.dimension === "complex") {
    (spec.points || []).forEach((p) => {
      ctx.strokeStyle = p.color || "#6366f1";
      ctx.lineWidth = 2.4;
      ctx.beginPath(); ctx.moveTo(mapX(0), mapY(0)); ctx.lineTo(mapX(p.re), mapY(p.im)); ctx.stroke();
      ctx.fillStyle = p.color || "#6366f1";
      ctx.beginPath(); ctx.arc(mapX(p.re), mapY(p.im), 5, 0, Math.PI * 2); ctx.fill();
      ctx.fillStyle = c.text; ctx.font = "12px sans-serif";
      ctx.fillText(p.label, mapX(p.re) + 8, mapY(p.im) - 4);
    });
  } else if (spec.kind === "polar") {
    ctx.strokeStyle = "#6366f1"; ctx.lineWidth = 2.4;
    ctx.beginPath();
    let started = false;
    spec.x.forEach((xv, i) => {
      const yv = spec.y[i];
      if (xv == null || yv == null) { started = false; return; }
      if (!started) { ctx.moveTo(mapX(xv), mapY(yv)); started = true; } else ctx.lineTo(mapX(xv), mapY(yv));
    });
    ctx.stroke();
  } else {
    (spec.curves || []).forEach((cv) => {
      ctx.strokeStyle = cv.color || "#6366f1"; ctx.lineWidth = 2.4;
      ctx.beginPath();
      let started = false;
      cv.x.forEach((xv, i) => {
        const yv = cv.y[i];
        if (xv == null || yv == null) { started = false; return; }
        if (!started) { ctx.moveTo(mapX(xv), mapY(yv)); started = true; } else ctx.lineTo(mapX(xv), mapY(yv));
      });
      ctx.stroke();
    });
  }
}


// ===========================================================================
// STEP-TO-GRAPH HIGHLIGHTING: clicking a solution step emphasizes the matching
// points (roots / extrema / intercepts / complex points) on the live graph.
// ===========================================================================
export function kindsForStepText(rawText) {
  const t = String(rawText || "").toLowerCase();
  const kinds = new Set();
  if (/vertex|extrem|critical|turning|minimum|maximum|peak|valley|axis of symmetry|f'\(.*\)\s*=\s*0/.test(t)) kinds.add("extremum");
  if (/y-?intercept|\(0,\s*y\)|f\(0\)/.test(t)) kinds.add("intercept");
  if (/root|zero|solution|solve|factor|quadratic formula|discriminant|x-?intercept|intersection|boundary|limit|answer|apply/.test(t)) kinds.add("root");
  return Array.from(kinds);
}

export function highlightGraphForStep(containerEl, stepText) {
  const entry = renderedGraphs.find((g) => g.el === containerEl);
  if (!entry || !window.Plotly || !containerEl.data) return false;
  const spec = entry.currentSpec || entry.baseSpec;

  if (spec.dimension === "2d" && spec.kind !== "polar") {
    const idx = containerEl.data.findIndex((tr) => tr.name === "Key Points");
    const pts = spec.key_points || [];
    if (idx < 0 || !pts.length) return false;
    const kinds = kindsForStepText(stepText);
    const on = (p) => kinds.includes(p.kind);
    window.Plotly.restyle(
      containerEl,
      {
        "marker.size": [pts.map((p) => (on(p) ? 22 : 8))],
        "marker.line.width": [pts.map((p) => (on(p) ? 4 : 1.5))],
      },
      [idx]
    );
    return kinds.length > 0 && pts.some(on);
  }

  if (spec.dimension === "complex") {
    const t = String(stepText || "").toLowerCase();
    const hot = /root|solution|conjugate|modulus|argument|polar|euler|complex|apply|answer|evaluate/.test(t);
    containerEl.data.forEach((tr, i) => {
      if (tr.mode && String(tr.mode).includes("markers")) {
        const n = Array.isArray(tr.x) ? tr.x.length : 1;
        const base = n === 2 ? [4, 10] : 8;
        const big = n === 2 ? [6, 20] : 16;
        window.Plotly.restyle(containerEl, { "marker.size": [hot ? big : base] }, [i]);
      }
    });
    return hot;
  }
  return false;
}
