/**
 * Dynamic Graph Engine: 2D (Cartesian, Polar, Conic, Inequalities), 3D (Surfaces, Curves, Vectors),
 * and Imaginary / Complex Plane (Argand Diagrams & Complex Mappings).
 *
 * Uses Plotly.js when loaded, with a built-in interactive HTML5 Canvas fallback (including drag-to-rotate 3D)
 * so graphs always render smoothly even completely offline.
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

export function renderGraph(containerEl, graphSpec) {
  if (!containerEl || !graphSpec) return;
  renderedGraphs.push({ el: containerEl, spec: graphSpec });
  _drawGraph(containerEl, graphSpec);
}

export function rerenderAllGraphsForTheme() {
  for (let i = renderedGraphs.length - 1; i >= 0; i--) {
    const item = renderedGraphs[i];
    if (!document.body.contains(item.el)) {
      renderedGraphs.splice(i, 1);
      continue;
    }
    _drawGraph(item.el, item.spec);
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

  // 1. 2D Polar Plot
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
    window.Plotly.newPlot(el, traces, layout, config);
    return;
  }

  // 2. 2D Cartesian / Conic / Inequality / Shaded Integral
  if (spec.dimension === "2d") {
    const traces = [];
    if (spec.shaded_region && spec.shaded_region.x) {
      const sr = spec.shaded_region;
      if (sr.y_to !== undefined) {
        traces.push({
          x: sr.x,
          y: sr.x.map(() => sr.y_to),
          mode: "lines",
          line: { width: 0 },
          showlegend: false,
          hoverinfo: "skip",
        });
        traces.push({
          x: sr.x,
          y: sr.y,
          mode: "lines",
          fill: "tonexty",
          fillcolor: "rgba(99, 102, 241, 0.22)",
          line: { width: 0 },
          name: sr.name || "Feasible Region",
        });
      } else {
        traces.push({
          x: sr.x,
          y: sr.y,
          mode: "lines",
          fill: "tozeroy",
          fillcolor: "rgba(16, 185, 129, 0.28)",
          line: { color: "#10b981", width: 1 },
          name: sr.name || "Shaded Area",
        });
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
    window.Plotly.newPlot(el, traces, layout, config);
    return;
  }

  // 3. Complex / Imaginary Plane (Argand Diagram & Mappings)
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
    window.Plotly.newPlot(el, traces, layout, config);
    return;
  }

  // 4. Interactive 3D Surface, Space Curve, or 3D Vectors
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
    window.Plotly.newPlot(el, traces, layout, config);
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
      // Draw 3D axes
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

  // 2D / Polar / Complex Canvas Fallback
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

  // Axes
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
      ctx.beginPath();
      ctx.moveTo(mapX(0), mapY(0));
      ctx.lineTo(mapX(p.re), mapY(p.im));
      ctx.stroke();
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
