/**
 * Interactive Student Tools:
 * 1. Web Speech API Voice Input (with spoken math phrase converter) & Read Aloud (TTS)
 * 2. Snap-to-Solve Modal (Photo OCR + Built-in HTML5 Handwriting Scratchpad Canvas)
 * 3. Download Solution as formatted PDF sheet
 */
import { apiRequest, escapeHtml, showToast } from "./api.js";
import { inputToPreviewLatex, renderLatex, renderTutorMarkdown } from "./math-render.js";

// ===========================================================================
// 1. VOICE INPUT & READ ALOUD (WEB SPEECH API)
// ===========================================================================
function spokenMathToExpression(transcript) {
  let s = String(transcript || "").trim();
  const replacements = [
    [/\bsquared\b/gi, "^2"],
    [/\bcubed\b/gi, "^3"],
    [/\bto the power of\s+(\w+)/gi, "^$1"],
    [/\bsquare root of\s+([a-z0-9]+)/gi, "sqrt($1)"],
    [/\bderivative of\b/gi, "d/dx"],
    [/\bintegral of\b/gi, "integrate"],
    [/\bplus\b/gi, "+"],
    [/\bminus\b/gi, "-"],
    [/\btimes\b|\bmultiplied by\b/gi, "*"],
    [/\bdivided by\b|\bover\b/gi, "/"],
    [/\bequals\b|\bequal to\b/gi, "="],
    [/\bpi\b/gi, "pi"],
    [/\btheta\b/gi, "theta"],
    [/\bless than or equal to\b/gi, "<="],
    [/\bgreater than or equal to\b/gi, ">="],
  ];
  replacements.forEach(([re, rep]) => {
    s = s.replace(re, rep);
  });
  return s.replace(/\s+/g, " ").trim();
}

export function attachVoiceInput(buttonEl, targetInput, { convertMath = true, onTranscript } = {}) {
  if (!buttonEl || !targetInput) return;
  const SpeechRec = window.SpeechRecognition || window.webkitSpeechRecognition;

  let activeRec = null;
  buttonEl.addEventListener("click", () => {
    if (!SpeechRec) {
      showToast("Voice input requires Chrome, Edge, or Safari with Web Speech API support.", "error");
      return;
    }
    if (activeRec) {
      activeRec.stop();
      return;
    }
    const rec = new SpeechRec();
    rec.lang = "en-US";
    rec.interimResults = false;
    rec.maxAlternatives = 1;
    activeRec = rec;
    buttonEl.classList.add("voice-active");
    buttonEl.textContent = "⏹";
    showToast("Listening... speak your math question now.", "info", 2400);

    rec.onresult = (event) => {
      const raw = event.results?.[0]?.[0]?.transcript || "";
      const text = convertMath ? spokenMathToExpression(raw) : raw;
      targetInput.value = text;
      targetInput.dispatchEvent(new Event("input", { bubbles: true }));
      targetInput.focus();
      showToast(`Heard: "${text}"`, "success", 2800);
      if (onTranscript) onTranscript(text);
    };
    rec.onerror = (ev) => {
      showToast(`Voice recognition error: ${ev.error}`, "error");
    };
    rec.onend = () => {
      activeRec = null;
      buttonEl.classList.remove("voice-active");
      buttonEl.textContent = "🎤";
    };
    rec.start();
  });
}

let isSpeaking = false;
export function toggleSpeakTutor(buttonEl, thread, messages) {
  if (!("speechSynthesis" in window)) {
    showToast("Speech synthesis is not supported in this browser.", "error");
    return;
  }
  if (isSpeaking) {
    window.speechSynthesis.cancel();
    isSpeaking = false;
    if (buttonEl) buttonEl.textContent = "🔊 Listen Aloud";
    return;
  }
  const asstMsg = (messages || []).find((m) => m.sender === "assistant");
  if (!asstMsg) return;

  const concept = asstMsg.pedagogy?.concept_brief || {};
  const parts = [
    `Problem: ${thread?.original_problem || ""}.`,
    concept.concept_name ? `Concept used: ${concept.concept_name}. ${concept.plain_english || ""}` : "",
    asstMsg.content || "",
  ];
  (asstMsg.steps || []).forEach((st, i) => {
    parts.push(`Step ${i + 1}: ${st.title}. ${st.explanation}`);
  });

  const cleanText = parts
    .join(" ")
    .replace(/\\frac\{([^{}]+)\}\{([^{}]+)\}/g, "$1 over $2")
    .replace(/[\$`*#]/g, "")
    .replace(/\^2/g, " squared ")
    .replace(/\^3/g, " cubed ")
    .replace(/Δ/g, "delta")
    .replace(/√/g, "square root of ");

  const utt = new SpeechSynthesisUtterance(cleanText);
  utt.rate = 0.98;
  utt.onend = () => {
    isSpeaking = false;
    if (buttonEl) buttonEl.textContent = "🔊 Listen Aloud";
  };
  utt.onerror = () => {
    isSpeaking = false;
    if (buttonEl) buttonEl.textContent = "🔊 Listen Aloud";
  };
  isSpeaking = true;
  if (buttonEl) buttonEl.textContent = "⏹ Stop Reading";
  window.speechSynthesis.cancel();
  window.speechSynthesis.speak(utt);
}

// ===========================================================================
// 2. DOWNLOAD SOLUTION AS PDF (PRINT-READY FORMATTED SHEET)
// ===========================================================================
export async function downloadSolutionAsPdf(thread, messages) {
  if (!thread || !messages?.length) return;
  const asst = messages.find((m) => m.sender === "assistant") || messages[messages.length - 1];
  const concept = asst.pedagogy?.concept_brief || {};
  const examSteps = asst.pedagogy?.exam_steps || [];

  // Capture rendered graph image if present
  let graphImgTag = "";
  const graphHost = document.querySelector("#thread-messages .graph-canvas-host");
  if (graphHost) {
    try {
      if (window.Plotly && graphHost.data) {
        const imgUrl = await window.Plotly.toImage(graphHost, { format: "png", width: 820, height: 420 });
        graphImgTag = `<div class="section"><h3>Interactive Graph Snapshot</h3><img src="${imgUrl}" style="max-width:100%;border:1px solid #cbd5e1;border-radius:8px;" /></div>`;
      } else {
        const cvs = graphHost.querySelector("canvas");
        if (cvs) {
          graphImgTag = `<div class="section"><h3>Graph Snapshot</h3><img src="${cvs.toDataURL("image/png")}" style="max-width:100%;border:1px solid #cbd5e1;border-radius:8px;" /></div>`;
        }
      }
    } catch {
      // skip graph image if unavailable
    }
  }

  const deepHtml = (asst.steps || [])
    .map(
      (st, i) => `
      <div class="step">
        <strong>Step ${i + 1}: ${escapeHtml(st.title)}</strong>
        ${st.tool_used ? `<span class="badge">${escapeHtml(st.tool_used)}</span>` : ""}
        <p>${escapeHtml(st.explanation)}</p>
        ${st.latex ? `<div class="math">${renderLatex(st.latex, true)}</div>` : ""}
      </div>`
    )
    .join("");

  const examHtml = examSteps
    .map(
      (es) => `
      <div class="exam-row">
        <strong>${escapeHtml(es.label)}:</strong> ${escapeHtml(es.text)}
        ${es.latex ? `<div class="math">${renderLatex(es.latex, true)}</div>` : ""}
      </div>`
    )
    .join("");

  const win = window.open("", "_blank", "width=920,height=780");
  if (!win) {
    showToast("Please allow pop-ups to export the solution PDF.", "error");
    return;
  }

  win.document.write(`<!DOCTYPE html>
<html>
<head>
  <meta charset="UTF-8" />
  <title>EulerAI Solution — ${escapeHtml(thread.original_problem)}</title>
  <link rel="stylesheet" href="https://cdn.jsdelivr.net/npm/katex@0.16.11/dist/katex.min.css" />
  <style>
    body { font-family: -apple-system, BlinkMacSystemFont, "Inter", sans-serif; color: #0f172a; max-width: 820px; margin: 28px auto; padding: 0 20px; line-height: 1.55; }
    .header { border-bottom: 2px solid #4f46e5; padding-bottom: 12px; margin-bottom: 18px; display: flex; justify-content: space-between; align-items: baseline; }
    .brand { font-weight: 800; color: #4f46e5; font-size: 1.15rem; }
    .meta { color: #64748b; font-size: 0.85rem; }
    .problem-box { background: #eef2ff; border-left: 4px solid #4f46e5; padding: 12px 16px; border-radius: 6px; margin-bottom: 16px; font-size: 1.08rem; font-weight: 700; }
    .answer-box { background: #ecfdf5; border: 1.5px solid #10b981; padding: 12px 16px; border-radius: 8px; margin-bottom: 18px; }
    .section { margin-bottom: 20px; }
    h3 { margin: 0 0 8px; color: #1e293b; border-bottom: 1px solid #e2e8f0; padding-bottom: 4px; }
    .step, .exam-row { border: 1px solid #e2e8f0; border-radius: 8px; padding: 10px 14px; margin-bottom: 10px; page-break-inside: avoid; }
    .badge { display: inline-block; margin-left: 8px; font-size: 0.74rem; background: #f1f5f9; color: #4f46e5; padding: 2px 8px; border-radius: 99px; font-weight: 600; }
    .math { margin-top: 6px; overflow-x: auto; }
    @media print { .no-print { display: none; } body { margin: 0; } }
  </style>
</head>
<body>
  <div class="header">
    <div class="brand">∑ EulerAI Math Tutor — Solution Sheet</div>
    <div class="meta">${escapeHtml(thread.topic)} · ${escapeHtml(thread.difficulty)}</div>
  </div>
  <div class="no-print" style="margin-bottom:14px;text-align:right;">
    <button onclick="window.print()" style="background:#4f46e5;color:#fff;border:none;padding:8px 16px;border-radius:8px;font-weight:700;cursor:pointer;">🖨️ Save as PDF / Print</button>
  </div>
  <div class="problem-box">Problem: ${escapeHtml(thread.original_problem)}</div>
  <div class="answer-box">
    <div style="font-size:0.75rem;font-weight:800;text-transform:uppercase;color:#059669;margin-bottom:4px;">Final Answer</div>
    <div>${renderLatex(asst.latex || "", true)}</div>
    <p style="margin:6px 0 0;font-size:0.92rem;color:#334155;">${escapeHtml(asst.content || "")}</p>
  </div>
  ${
    concept.concept_name
      ? `<div class="section">
          <h3>Concept Primer: ${escapeHtml(concept.concept_name)}</h3>
          <p>${escapeHtml(concept.plain_english || "")}</p>
          <p><strong>Why it applies:</strong> ${escapeHtml(concept.why_it_applies || "")}</p>
        </div>`
      : ""
  }
  <div class="section"><h3>Deep Concept Step-by-Step Solution</h3>${deepHtml}</div>
  ${examHtml ? `<div class="section"><h3>Exam Full-Marks Format</h3>${examHtml}</div>` : ""}
  ${graphImgTag}
  <script>setTimeout(() => window.print(), 450);</script>
</body>
</html>`);
  win.document.close();
}

// ===========================================================================
// 3. SNAP-TO-SOLVE MODAL (PHOTO SCAN + HANDWRITING SCRATCHPAD CANVAS)
// ===========================================================================
// Lazy-load Tesseract.js in the browser ONLY when no cloud Vision API key is configured yet
let _tesseractPromise = null;
function loadTesseract() {
  if (window.Tesseract) return Promise.resolve(window.Tesseract);
  if (_tesseractPromise) return _tesseractPromise;
  _tesseractPromise = new Promise((resolve, reject) => {
    const s = document.createElement("script");
    s.src = "https://cdn.jsdelivr.net/npm/tesseract.js@5/dist/tesseract.min.js";
    s.onload = () => resolve(window.Tesseract);
    s.onerror = () => reject(new Error("Could not load browser OCR library."));
    document.head.appendChild(s);
  });
  return _tesseractPromise;
}

function cleanOcrMathText(raw) {
  let s = String(raw || "")
    .replace(/\r?\n+/g, " ")
    .replace(/[—–−]/g, "-")
    .replace(/[×✕]/g, "*")
    .replace(/÷/g, "/")
    .replace(/²/g, "^2")
    .replace(/³/g, "^3")
    .replace(/\s+/g, " ")
    .trim();
  // Strip noisy leading bullet/question numbers like "1)" or "Q1."
  s = s.replace(/^(?:Q\.?\s*\d+[\).:\-]?\s*|\d+[\).]\s+)/i, "").trim();
  return s;
}

export function initScanModal(onSolveExtracted) {
  const modal = document.getElementById("scan-modal");
  const extractedInput = document.getElementById("scan-extracted-input");
  const statusNote = document.getElementById("scan-status-note");
  const previewWrap = document.getElementById("scan-latex-preview");
  const previewRender = document.getElementById("scan-latex-preview-render");

  let pendingPhotoDataUrl = "";
  let canvasHistory = [];
  let isDrawing = false;
  let mode = "pen";

  const updatePreview = () => {
    const tex = inputToPreviewLatex(extractedInput?.value || "");
    if (!tex) {
      previewWrap?.classList.add("hidden");
      return;
    }
    previewRender.innerHTML = renderLatex(tex, false);
    previewWrap?.classList.remove("hidden");
  };
  extractedInput?.addEventListener("input", updatePreview);

  // Open modal button in search bar
  document.getElementById("btn-scan-question")?.addEventListener("click", () => {
    modal?.classList.remove("hidden");
    initCanvasBlank();
  });

  // Tab switch (Photo vs Handwriting Canvas)
  document.querySelectorAll("[data-scan-tab]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const target = btn.dataset.scanTab;
      document.querySelectorAll("[data-scan-tab]").forEach((b) => b.classList.toggle("active", b === btn));
      document.querySelectorAll(".scan-pane").forEach((p) => p.classList.toggle("active", p.id === `scan-pane-${target}`));
    });
  });

  const runScanAndAutoSolve = async (imageData, sourceKind, btnEl = null) => {
    if (!imageData) {
      showToast("Please upload a photo or draw an equation first.", "error");
      return;
    }
    const origLabel = btnEl ? btnEl.textContent : "";
    if (btnEl) {
      btnEl.disabled = true;
      btnEl.textContent = "Reading math...";
    }
    statusNote.textContent = "Reading math question from image (Vision AI / OCR)...";
    showToast("Scanning math question from image...", "info", 2600);

    try {
      const res = await apiRequest("/api/tutor/scan", {
        method: "POST",
        body: { image_data: imageData, source_kind: sourceKind },
      });

      let extracted = (res.extracted_math || "").trim();

      // If no cloud Vision API key is set yet, run client-side Tesseract.js OCR automatically!
      if (!extracted && res.use_client_ocr) {
        statusNote.textContent = "Running built-in browser OCR on your image...";
        try {
          const Tesseract = await loadTesseract();
          const ocrResult = await Tesseract.recognize(imageData, "eng");
          extracted = cleanOcrMathText(ocrResult?.data?.text || "");
        } catch {
          // fallback to manual confirm below
        }
      }

      if (extracted) {
        extractedInput.value = extracted;
        updatePreview();
        modal?.classList.add("hidden");
        showToast(`Scanned: "${extracted}" — solving step-by-step now!`, "success", 3600);
        if (onSolveExtracted) await onSolveExtracted(extracted);
        return;
      }

      statusNote.textContent = res.notes || "Could not read clear text automatically — type or verify your equation below and click Solve.";
      extractedInput.focus();
      showToast("Please confirm or type the equation from your image below.", "info", 4000);
    } catch (err) {
      showToast(err.message, "error");
    } finally {
      if (btnEl) {
        btnEl.disabled = false;
        btnEl.textContent = origLabel;
      }
    }
  };

  // Photo / Camera file handlers -> IMMEDIATELY scan & solve step-by-step!
  const handlePhotoFile = (file, inputEl) => {
    if (!file) return;
    if (inputEl) inputEl.value = "";
    const reader = new FileReader();
    reader.onload = () => {
      pendingPhotoDataUrl = reader.result;
      document.getElementById("scan-photo-preview").src = pendingPhotoDataUrl;
      document.getElementById("scan-photo-preview-wrap").classList.remove("hidden");
      runScanAndAutoSolve(pendingPhotoDataUrl, "photo", document.getElementById("btn-run-photo-ocr"));
    };
    reader.readAsDataURL(file);
  };
  document.getElementById("scan-camera-input")?.addEventListener("change", (e) => handlePhotoFile(e.target.files?.[0], e.target));
  document.getElementById("scan-file-input")?.addEventListener("change", (e) => handlePhotoFile(e.target.files?.[0], e.target));

  document.getElementById("btn-run-photo-ocr")?.addEventListener("click", (e) => {
    runScanAndAutoSolve(pendingPhotoDataUrl, "photo", e.currentTarget);
  });

  // Handwriting Scratchpad Canvas
  const canvas = document.getElementById("math-scratchpad");
  const ctx = canvas?.getContext("2d");

  const initCanvasBlank = () => {
    if (!canvas || !ctx) return;
    ctx.fillStyle = "#ffffff";
    ctx.fillRect(0, 0, canvas.width, canvas.height);
    // Subtle light notebook grid
    ctx.strokeStyle = "#e2e8f0";
    ctx.lineWidth = 1;
    for (let y = 30; y < canvas.height; y += 30) {
      ctx.beginPath();
      ctx.moveTo(0, y);
      ctx.lineTo(canvas.width, y);
      ctx.stroke();
    }
    canvasHistory = [ctx.getImageData(0, 0, canvas.width, canvas.height)];
  };

  const getPos = (e) => {
    const rect = canvas.getBoundingClientRect();
    const scaleX = canvas.width / rect.width;
    const scaleY = canvas.height / rect.height;
    return [(e.clientX - rect.left) * scaleX, (e.clientY - rect.top) * scaleY];
  };

  if (canvas && ctx) {
    initCanvasBlank();
    canvas.addEventListener("pointerdown", (e) => {
      canvas.setPointerCapture(e.pointerId);
      isDrawing = true;
      const [x, y] = getPos(e);
      ctx.beginPath();
      ctx.moveTo(x, y);
      ctx.lineCap = "round";
      ctx.lineJoin = "round";
      ctx.strokeStyle = mode === "eraser" ? "#ffffff" : "#0f172a";
      ctx.lineWidth = mode === "eraser" ? 18 : 3.2;
    });
    canvas.addEventListener("pointermove", (e) => {
      if (!isDrawing) return;
      const [x, y] = getPos(e);
      ctx.lineTo(x, y);
      ctx.stroke();
    });
    const endStroke = () => {
      if (!isDrawing) return;
      isDrawing = false;
      canvasHistory.push(ctx.getImageData(0, 0, canvas.width, canvas.height));
      if (canvasHistory.length > 20) canvasHistory.shift();
    };
    canvas.addEventListener("pointerup", endStroke);
    canvas.addEventListener("pointercancel", endStroke);
  }

  document.getElementById("btn-canvas-pen")?.addEventListener("click", () => {
    mode = "pen";
    document.getElementById("btn-canvas-pen").className = "btn btn-primary btn-sm";
    document.getElementById("btn-canvas-eraser").className = "btn btn-outline btn-sm";
  });
  document.getElementById("btn-canvas-eraser")?.addEventListener("click", () => {
    mode = "eraser";
    document.getElementById("btn-canvas-eraser").className = "btn btn-primary btn-sm";
    document.getElementById("btn-canvas-pen").className = "btn btn-outline btn-sm";
  });
  document.getElementById("btn-canvas-undo")?.addEventListener("click", () => {
    if (canvasHistory.length > 1 && ctx) {
      canvasHistory.pop();
      ctx.putImageData(canvasHistory[canvasHistory.length - 1], 0, 0);
    }
  });
  document.getElementById("btn-canvas-clear")?.addEventListener("click", initCanvasBlank);

  document.getElementById("btn-run-canvas-ocr")?.addEventListener("click", (e) => {
    if (!canvas) return;
    runScanAndAutoSolve(canvas.toDataURL("image/png"), "handwriting_canvas", e.currentTarget);
  });

  // Insert & Solve CTA
  document.getElementById("btn-scan-insert-solve")?.addEventListener("click", () => {
    const expr = extractedInput.value.trim();
    if (!expr) {
      showToast("Please extract or enter the math expression first.", "error");
      extractedInput.focus();
      return;
    }
    modal?.classList.add("hidden");
    if (onSolveExtracted) onSolveExtracted(expr);
  });
}


// ===========================================================================
// 4. CHECK MY ROUGH WORK (PHOTO / TEXT MISTAKE FINDER)
// ===========================================================================
let _roughWorkImageData = "";

export function openCheckWorkModal() {
  _roughWorkImageData = "";
  const modal = document.getElementById("check-work-modal");
  document.getElementById("check-work-textarea").value = "";
  document.getElementById("check-work-preview-wrap")?.classList.add("hidden");
  const resBox = document.getElementById("check-work-result");
  if (resBox) {
    resBox.innerHTML = "";
    resBox.classList.add("hidden");
  }
  modal?.classList.remove("hidden");
  document.getElementById("check-work-textarea")?.focus();
}

export function initCheckWorkModal(getActiveThread) {
  const handleImg = (file, inp) => {
    if (!file) return;
    if (inp) inp.value = "";
    const reader = new FileReader();
    reader.onload = () => {
      _roughWorkImageData = reader.result;
      document.getElementById("check-work-preview-img").src = _roughWorkImageData;
      document.getElementById("check-work-preview-wrap").classList.remove("hidden");
    };
    reader.readAsDataURL(file);
  };

  document.getElementById("check-work-camera")?.addEventListener("change", (e) => handleImg(e.target.files?.[0], e.target));
  document.getElementById("check-work-file")?.addEventListener("change", (e) => handleImg(e.target.files?.[0], e.target));
  document.getElementById("btn-clear-check-work-img")?.addEventListener("click", () => {
    _roughWorkImageData = "";
    document.getElementById("check-work-preview-wrap")?.classList.add("hidden");
  });

  document.getElementById("form-check-work")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const thread = getActiveThread();
    if (!thread) return;

    const btn = document.getElementById("btn-submit-check-work");
    const resBox = document.getElementById("check-work-result");
    let workText = document.getElementById("check-work-textarea")?.value.trim() || "";

    btn.disabled = true;
    btn.textContent = "Analyzing steps...";
    try {
      // If photo attached and no text yet, also try browser OCR fallback if server has no Vision key
      const res = await apiRequest(`/api/tutor/threads/${thread.id}/check-work`, {
        method: "POST",
        body: { work_text: workText, image_data: _roughWorkImageData },
      });
      resBox.innerHTML = renderTutorMarkdown(res.feedback || "");
      resBox.classList.remove("hidden");
      showToast("Rough work checked!", "success");
    } catch (err) {
      if (_roughWorkImageData && !workText) {
        try {
          const Tesseract = await loadTesseract();
          const ocr = await Tesseract.recognize(_roughWorkImageData, "eng");
          workText = cleanOcrMathText(ocr?.data?.text || "");
          if (workText) {
            document.getElementById("check-work-textarea").value = workText;
            const retry = await apiRequest(`/api/tutor/threads/${thread.id}/check-work`, {
              method: "POST",
              body: { work_text: workText, image_data: "" },
            });
            resBox.innerHTML = renderTutorMarkdown(retry.feedback || "");
            resBox.classList.remove("hidden");
            return;
          }
        } catch {
          // fall through
        }
      }
      showToast(err.message, "error");
    } finally {
      btn.disabled = false;
      btn.textContent = "🔍 Analyze My Rough Work";
    }
  });
}
