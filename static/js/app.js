/**
 * EulerAI Math Tutor & Community Knowledge App — Main Application Controller (V3).
 * Integrates:
 * - Clean Search Bar (`📷 Scan Question` auto-OCR-and-solve + `📄 Upload PDF` strict 1-by-1)
 * - Clean Left Sidebar (`Saved Threads` + `Resumable PDF Progress` — zero clutter)
 * - Zero-Prior-Knowledge `🧰 Formulas & Concepts Used` box BEFORE Step 1
 * - `❓ Why this step?` button on every individual step
 * - `🔍 Check My Rough Work` photo/text mistake finder
 * - `➕ Add Your Answer Photo (Share with Community)` strictly inside solved Answer Cards
 * - Interactive 2D / 3D / Complex Graphs with live Parameter Sliders
 */
import {
  apiRequest,
  applyTheme,
  escapeHtml,
  getSavedTheme,
  getToken,
  setToken,
  showToast,
  toggleTheme,
} from "./api.js";
import { initAuth } from "./auth.js";
import { initAdminConsole, loadAdminConsole } from "./admin.js?v=8";
import {
  initCommunityHandlers,
  loadCommunityRepository,
  openUploadModal,
  renderCommunityCards,
} from "./community.js";
import { highlightGraphForStep, renderGraph, rerenderAllGraphsForTheme } from "./graphing.js";
import { initMathKeyboard } from "./math-keyboard.js";
import { inputToPreviewLatex, renderLatex, renderTutorMarkdown } from "./math-render.js?v=8";
import {
  attachVoiceInput,
  downloadSolutionAsPdf,
  initCheckWorkModal,
  initScanModal,
  openCheckWorkModal,
  toggleSpeakTutor,
} from "./tools.js";

const state = {
  user: null,
  activeView: "tutor",
  threads: [],
  pdfSessions: [],
  activeThread: null,
  activeMessages: [],
  activeCommunity: [],
  activePdfSession: null,
  lastFocusedMathInput: null,
};

// ===========================================================================
// INITIALIZATION
// ===========================================================================
async function bootstrap() {
  applyTheme(getSavedTheme());

  document.getElementById("auth-theme-toggle")?.addEventListener("click", toggleTheme);
  document.getElementById("app-theme-toggle")?.addEventListener("click", toggleTheme);
  window.addEventListener("euler:theme-changed", () => rerenderAllGraphsForTheme());

  document.querySelectorAll("[data-close-modal]").forEach((el) => {
    el.addEventListener("click", () => {
      document.getElementById(el.dataset.closeModal)?.classList.add("hidden");
    });
  });

  const sidebar = document.getElementById("sidebar");
  const backdrop = document.getElementById("sidebar-backdrop");
  const closeSidebar = () => {
    sidebar?.classList.remove("open");
    backdrop?.classList.add("hidden");
  };
  document.getElementById("btn-mobile-sidebar")?.addEventListener("click", () => {
    const open = sidebar.classList.toggle("open");
    backdrop.classList.toggle("hidden", !open);
  });
  backdrop?.addEventListener("click", closeSidebar);

  document.querySelectorAll(".nav-tab").forEach((tab) => {
    tab.addEventListener("click", () => {
      switchView(tab.dataset.view);
      closeSidebar();
    });
  });

  document.getElementById("btn-logout")?.addEventListener("click", () => {
    setToken("");
    state.user = null;
    state.activeThread = null;
    state.activePdfSession = null;
    document.getElementById("app-shell").classList.add("hidden");
    document.getElementById("auth-screen").classList.remove("hidden");
    showToast("Signed out cleanly.", "info");
  });

  initAuth(onUserAuthenticated);
  initCommunityHandlers(
    () => state.user,
    async () => {
      if (state.activeThread) await openThread(state.activeThread.id);
      if (state.activeView === "community") await loadCommunityRepository(state.user);
    }
  );
  initAdminConsole(
    () => state.user,
    (settings) => applyAppSettings(settings)
  );
  initCheckWorkModal(() => state.activeThread);
  initTutorUI(closeSidebar);

  if (getToken()) {
    try {
      const res = await apiRequest("/api/auth/me");
      applyAppSettings(res.app_settings);
      await onUserAuthenticated(res.user);
      return;
    } catch {
      setToken("");
    }
  }
  document.getElementById("auth-screen").classList.remove("hidden");
  document.getElementById("app-shell").classList.add("hidden");
}

function applyAppSettings(settings) {
  if (!settings) return;
  if (settings.app_name) {
    const brandEl = document.getElementById("app-brand-name");
    if (brandEl) brandEl.textContent = settings.app_name;
  }
  const banner = document.getElementById("announcement-banner");
  if (banner) {
    if (settings.announcement_banner) {
      banner.textContent = settings.announcement_banner;
      banner.classList.remove("hidden");
    } else {
      banner.classList.add("hidden");
    }
  }
}

async function onUserAuthenticated(user) {
  state.user = user;
  document.getElementById("auth-screen").classList.add("hidden");
  document.getElementById("app-shell").classList.remove("hidden");

  document.getElementById("user-avatar").textContent = (user.display_name || user.username)[0].toUpperCase();
  document.getElementById("user-name-label").textContent = `@${user.username}`;
  const roleBadge = document.getElementById("user-role-badge");
  roleBadge.textContent = user.role === "admin" ? "Primary Admin" : user.role === "sub_admin" ? "Sub-Admin" : "Student";
  roleBadge.className = `role-badge role-${user.role}`;

  const adminTab = document.getElementById("nav-tab-admin");
  if (adminTab) {
    adminTab.classList.toggle("hidden", !["admin", "sub_admin"].includes(user.role));
  }

  switchView("tutor");
  await Promise.all([loadThreadList(), loadPdfSessions()]);
}

function switchView(viewName) {
  state.activeView = viewName;
  document.querySelectorAll(".nav-tab").forEach((t) => t.classList.toggle("active", t.dataset.view === viewName));
  document.querySelectorAll(".stage-view").forEach((v) => v.classList.toggle("active", v.id === `view-${viewName}`));
  if (viewName === "community") loadCommunityRepository(state.user);
  if (viewName === "admin") loadAdminConsole(state.user, applyAppSettings);
}

// ===========================================================================
// TUTOR WORKSPACE, SCAN QUESTION, 1-BY-1 PDF, WHY-STEP & CHECK ROUGH WORK
// ===========================================================================
function initTutorUI(closeSidebar) {
  const searchInput = document.getElementById("math-search-input");
  const followupInput = document.getElementById("followup-input");
  const liveWrap = document.getElementById("live-math-preview");
  const liveRender = document.getElementById("live-math-preview-render");
  const kbEl = document.getElementById("math-keyboard");

  state.lastFocusedMathInput = searchInput;
  searchInput?.addEventListener("focus", () => { state.lastFocusedMathInput = searchInput; });
  followupInput?.addEventListener("focus", () => { state.lastFocusedMathInput = followupInput; });

  const updateLivePreview = () => {
    const tex = inputToPreviewLatex(searchInput.value);
    if (!tex) {
      liveWrap.classList.add("hidden");
      return;
    }
    liveRender.innerHTML = renderLatex(tex, false);
    liveWrap.classList.remove("hidden");
  };
  searchInput?.addEventListener("input", updateLivePreview);

  initMathKeyboard(kbEl, () => state.lastFocusedMathInput || searchInput, (inp) => {
    if (inp === searchInput) updateLivePreview();
  });

  document.getElementById("btn-toggle-keyboard")?.addEventListener("click", () => {
    kbEl.classList.toggle("hidden");
  });

  attachVoiceInput(document.getElementById("btn-voice-search"), searchInput, { convertMath: true });
  attachVoiceInput(document.getElementById("btn-voice-followup"), followupInput, { convertMath: false });

  // Scan Question -> OCR/Vision -> Fills search bar & IMMEDIATELY SOLVES
  initScanModal(async (extractedExpr) => {
    searchInput.value = extractedExpr;
    updateLivePreview();
    switchView("tutor");
    await solveProblem(extractedExpr);
  });

  // PDF Upload -> Strict One-by-One Guided Solver (Question 1 of N first)
  document.getElementById("pdf-upload-input")?.addEventListener("change", async (e) => {
    const file = e.target.files?.[0];
    e.target.value = "";
    if (!file) return;
    if (file.size > 12 * 1024 * 1024) {
      showToast("PDF file exceeds 12 MB limit.", "error");
      return;
    }
    showToast(`Parsing "${file.name}" and extracting math questions...`, "info", 3200);
    const reader = new FileReader();
    reader.onload = async () => {
      try {
        const res = await apiRequest("/api/pdf/upload", {
          method: "POST",
          body: { filename: file.name, pdf_data: reader.result },
        });
        state.activePdfSession = res.session;
        state.activeThread = res.thread;
        state.activeMessages = res.messages;
        state.activeCommunity = res.community_solutions || [];
        searchInput.value = res.session.current_question;
        updateLivePreview();
        renderPdfBanner();
        renderActiveThread();
        await Promise.all([loadThreadList(), loadPdfSessions()]);
        showToast(`Extracted ${res.session.total_questions} questions! Showing Question 1 of ${res.session.total_questions} first.`, "success", 4200);
      } catch (err) {
        showToast(err.message, "error", 5000);
      }
    };
    reader.readAsDataURL(file);
  });

  document.getElementById("btn-pdf-prev")?.addEventListener("click", () => navigatePdfSession("prev"));
  document.getElementById("btn-pdf-next")?.addEventListener("click", () => navigatePdfSession("next"));
  document.getElementById("btn-pdf-close")?.addEventListener("click", () => {
    state.activePdfSession = null;
    renderPdfBanner();
    renderSidebarPdfSessions();
  });

  document.getElementById("btn-new-thread")?.addEventListener("click", () => {
    state.activeThread = null;
    state.activePdfSession = null;
    renderPdfBanner();
    document.getElementById("tutor-thread-container").classList.add("hidden");
    document.getElementById("tutor-welcome-state").classList.remove("hidden");
    document.getElementById("practice-quiz-panel")?.classList.add("hidden");
    searchInput.value = "";
    liveWrap.classList.add("hidden");
    switchView("tutor");
    renderSidebarThreads();
    renderSidebarPdfSessions();
    searchInput.focus();
    closeSidebar();
  });

  document.getElementById("form-solve")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const problem = searchInput.value.trim();
    if (!problem) return;
    await solveProblem(problem);
  });

  // Welcome state quick cards (only in empty center state, NOT cluttering sidebar)
  document.querySelectorAll("[data-example]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const ex = btn.dataset.example;
      searchInput.value = ex;
      updateLivePreview();
      switchView("tutor");
      closeSidebar();
      await solveProblem(ex);
    });
  });

  let histTimer = null;
  document.getElementById("thread-search-input")?.addEventListener("input", (e) => {
    clearTimeout(histTimer);
    histTimer = setTimeout(() => loadThreadList(e.target.value.trim()), 240);
  });

  document.querySelectorAll("[data-followup]").forEach((chip) => {
    chip.addEventListener("click", () => {
      if (!state.activeThread) return;
      sendFollowup(chip.dataset.followup);
    });
  });

  document.getElementById("form-followup")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const msg = followupInput.value.trim();
    if (!msg || !state.activeThread) return;
    followupInput.value = "";
    await sendFollowup(msg);
  });
}

function renderPdfBanner() {
  const banner = document.getElementById("pdf-session-banner");
  const s = state.activePdfSession;
  if (!banner) return;
  if (!s) {
    banner.classList.add("hidden");
    return;
  }
  banner.classList.remove("hidden");
  document.getElementById("pdf-filename-label").textContent = s.filename;
  document.getElementById("pdf-progress-label").textContent = `Question ${s.current_number} of ${s.total_questions}`;
  const pct = s.total_questions ? Math.round((s.current_number / s.total_questions) * 100) : 0;
  document.getElementById("pdf-progress-fill").style.width = `${pct}%`;

  const prevBtn = document.getElementById("btn-pdf-prev");
  const nextBtn = document.getElementById("btn-pdf-next");
  prevBtn.disabled = !s.has_prev;
  nextBtn.disabled = !s.has_next;
  nextBtn.textContent = s.has_next ? `Next Question →` : "✓ Final Question";

  const pillsHost = document.getElementById("pdf-queue-pills");
  pillsHost.innerHTML = "";
  const solvedSet = new Set(s.solved_indices || []);
  (s.questions || []).forEach((qText, idx) => {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = `pdf-q-pill ${idx === s.current_index ? "active" : ""} ${solvedSet.has(idx) ? "solved" : ""}`;
    btn.textContent = `Q${idx + 1}${solvedSet.has(idx) && idx !== s.current_index ? " ✓" : ""}`;
    btn.title = qText;
    btn.addEventListener("click", () => navigatePdfSession("goto", idx));
    pillsHost.appendChild(btn);
  });
}

async function navigatePdfSession(action, index = null) {
  if (!state.activePdfSession) return;
  const nextBtn = document.getElementById("btn-pdf-next");
  const prevBtn = document.getElementById("btn-pdf-prev");
  if (nextBtn) nextBtn.disabled = true;
  if (prevBtn) prevBtn.disabled = true;

  try {
    const res = await apiRequest(`/api/pdf/sessions/${state.activePdfSession.id}/navigate`, {
      method: "POST",
      body: { action, index },
    });
    state.activePdfSession = res.session;
    state.activeThread = res.thread;
    state.activeMessages = res.messages;
    state.activeCommunity = res.community_solutions || [];
    document.getElementById("math-search-input").value = res.session.current_question;
    renderPdfBanner();
    renderActiveThread();
    await Promise.all([loadThreadList(), loadPdfSessions()]);
  } catch (err) {
    showToast(err.message, "error");
    renderPdfBanner();
  }
}

async function loadPdfSessions() {
  try {
    const res = await apiRequest("/api/pdf/sessions");
    state.pdfSessions = res.sessions || [];
    renderSidebarPdfSessions();
  } catch {
    // ignore
  }
}

function renderSidebarPdfSessions() {
  const host = document.getElementById("pdf-session-list");
  if (!host) return;
  if (!state.pdfSessions.length) {
    host.innerHTML = `<div class="empty-mini">Upload a PDF worksheet to track progress here.</div>`;
    return;
  }
  host.innerHTML = "";
  state.pdfSessions.forEach((s) => {
    const item = document.createElement("div");
    item.className = `thread-item ${state.activePdfSession?.id === s.id ? "active" : ""}`;
    item.innerHTML = `
      <div class="thread-item-main">
        <div class="thread-item-title">📄 ${escapeHtml(s.filename)}</div>
        <div class="thread-item-topic">Question ${s.current_number} of ${s.total_questions} (${s.solved_indices.length}/${s.total_questions} solved)</div>
      </div>
    `;
    item.addEventListener("click", async () => {
      try {
        const res = await apiRequest(`/api/pdf/sessions/${s.id}`);
        state.activePdfSession = res.session;
        state.activeThread = res.thread;
        state.activeMessages = res.messages;
        state.activeCommunity = res.community_solutions || [];
        document.getElementById("math-search-input").value = res.session.current_question;
        switchView("tutor");
        renderPdfBanner();
        renderActiveThread();
        renderSidebarPdfSessions();
      } catch (err) {
        showToast(err.message, "error");
      }
    });
    host.appendChild(item);
  });
}

async function solveProblem(problem) {
  const submitBtn = document.querySelector(".solver-submit");
  const examLevel = document.getElementById("exam-level-select")?.value || "standard";
  if (submitBtn) {
    submitBtn.disabled = true;
    submitBtn.textContent = "Solving...";
  }
  try {
    const res = await apiRequest("/api/tutor/solve", {
      method: "POST",
      body: { problem, exam_level: examLevel },
    });
    state.activeThread = res.thread;
    state.activeMessages = res.messages;
    state.activeCommunity = res.community_solutions || [];
    document.getElementById("practice-quiz-panel")?.classList.add("hidden");
    renderActiveThread();
    await loadThreadList();
  } catch (err) {
    showToast(err.message, "error");
  } finally {
    if (submitBtn) {
      submitBtn.disabled = false;
      submitBtn.textContent = "Solve";
    }
  }
}

async function loadThreadList(q = "") {
  try {
    const url = q ? `/api/tutor/threads?q=${encodeURIComponent(q)}` : "/api/tutor/threads";
    const res = await apiRequest(url);
    state.threads = res.threads || [];
    renderSidebarThreads();
  } catch {
    // ignore
  }
}

function renderSidebarThreads() {
  const listEl = document.getElementById("thread-list");
  if (!listEl) return;
  if (!state.threads.length) {
    listEl.innerHTML = `<div class="empty-mini">Solve a problem to start your history.</div>`;
    return;
  }
  listEl.innerHTML = "";
  state.threads.forEach((t) => {
    const item = document.createElement("div");
    item.className = `thread-item ${state.activeThread?.id === t.id ? "active" : ""}`;
    item.innerHTML = `
      <div class="thread-item-main">
        <div class="thread-item-title">${escapeHtml(t.title)}</div>
        <div class="thread-item-topic">${escapeHtml(t.topic)}</div>
      </div>
      <button type="button" class="thread-del-btn" title="Delete thread">✕</button>
    `;
    item.querySelector(".thread-item-main").addEventListener("click", () => {
      switchView("tutor");
      openThread(t.id);
    });
    item.querySelector(".thread-del-btn").addEventListener("click", async (e) => {
      e.stopPropagation();
      try {
        await apiRequest(`/api/tutor/threads/${t.id}`, { method: "DELETE" });
        if (state.activeThread?.id === t.id) {
          state.activeThread = null;
          document.getElementById("tutor-thread-container").classList.add("hidden");
          document.getElementById("tutor-welcome-state").classList.remove("hidden");
        }
        await loadThreadList();
      } catch (err) {
        showToast(err.message, "error");
      }
    });
    listEl.appendChild(item);
  });
}

async function openThread(threadId) {
  try {
    const res = await apiRequest(`/api/tutor/threads/${threadId}`);
    state.activeThread = res.thread;
    state.activeMessages = res.messages;
    state.activeCommunity = res.community_solutions || [];
    document.getElementById("math-search-input").value = res.thread.original_problem;
    document.getElementById("practice-quiz-panel")?.classList.add("hidden");
    renderActiveThread();
    renderSidebarThreads();
  } catch (err) {
    showToast(err.message, "error");
  }
}

function renderActiveThread() {
  const t = state.activeThread;
  if (!t) return;
  document.getElementById("tutor-welcome-state").classList.add("hidden");
  document.getElementById("tutor-thread-container").classList.remove("hidden");
  document.getElementById("thread-topic-badge").textContent = t.topic;
  document.getElementById("thread-diff-badge").textContent = t.difficulty;
  document.getElementById("thread-title").textContent = t.original_problem;

  const stream = document.getElementById("thread-messages");
  stream.innerHTML = "";
  state.activeMessages.forEach((msg) => stream.appendChild(buildMessageCard(msg)));

  renderCommunityCards(
    document.getElementById("thread-community-grid"),
    state.activeCommunity,
    state.user,
    { onChanged: () => openThread(t.id) }
  );
}

function buildMessageCard(msg) {
  const card = document.createElement("div");
  card.className = `msg-card ${msg.sender === "user" ? "msg-user" : "msg-assistant"}`;

  if (msg.sender === "user") {
    card.innerHTML = `
      <div class="msg-sender">👤 You</div>
      <div class="msg-text">${renderTutorMarkdown(msg.content)}</div>
    `;
    return card;
  }

  const ped = msg.pedagogy || {};
  const concept = ped.concept_brief || null;
  const examSteps = ped.exam_steps || [];
  const hints = ped.hints || [];
  const hasModes = Boolean(concept || examSteps.length || hints.length);
  const examLvl = ped.exam_level || "standard";
  const examLvlBadge =
    examLvl === "jee"
      ? `<span class="pill pill-amber">🎯 JEE Mains / Advanced${ped.exam_level_auto_detected ? " · Auto" : ""}</span>`
      : examLvl === "olympiad"
      ? `<span class="pill pill-rose">🏆 Math Olympiad${ped.exam_level_auto_detected ? " · Auto" : ""}</span>`
      : "";
  const verifBadge =
    ped.verification && ped.verification.verified
      ? `<span class="pill verif-pill" title="${escapeHtml(ped.verification.summary || "")}">✓ Verified · ${escapeHtml(ped.verification.engine || "Symbolic")}</span>`
      : "";
  const aiEngineTag = ped.ai_engine ? `<span class="pill" style="font-size:0.68rem;">${escapeHtml(ped.ai_engine)}</span>` : "";

  const headerHtml = `
    <div class="msg-sender" style="flex-wrap:wrap;gap:0.4rem;">
      <span>🤖 EulerAI Tutor</span>
      <div style="margin-left:auto;display:flex;align-items:center;gap:0.35rem;flex-wrap:wrap;">
        ${examLvlBadge}${verifBadge}${aiEngineTag}
      </div>
    </div>
  `;

  if (!hasModes) {
    let html = `${headerHtml}<div class="msg-text">${renderTutorMarkdown(msg.content)}</div>`;
    if (msg.latex) {
      html += `<div class="final-answer-box"><div class="final-answer-label">Result</div><div class="final-answer-math">${renderLatex(msg.latex, true)}</div></div>`;
    }
    if (msg.steps && msg.steps.length) {
      html += `<div class="steps-list">${msg.steps
        .map(
          (st, idx) => `
          <div class="step-card">
            <div class="step-head"><span class="step-num">${idx + 1}</span><span class="step-title">${escapeHtml(st.title)}</span></div>
            <p class="step-expl">${renderTutorMarkdown(st.explanation)}</p>
            ${st.latex ? `<div class="step-math">${renderLatex(st.latex, true)}</div>` : ""}
          </div>`
        )
        .join("")}</div>`;
    }
    card.innerHTML = html;
    if (msg.graph) appendGraphBlock(card, msg.graph);
    return card;
  }

  const needsAiBannerHtml = ped.needs_ai_key
    ? `
      <div class="ai-key-notice-banner">
        <div>
          <strong>🔑 Live AI Key Required for This Problem</strong>
          <p class="small" style="margin:0.25rem 0 0;">
            ${escapeHtml(msg.content || "No GEMINI_API_KEY, GROQ_API_KEY, or OPENROUTER_API_KEY is configured yet, and this JEE/Olympiad question exceeds offline SymPy solving.")}
          </p>
        </div>
        ${
          ["admin", "sub_admin"].includes(state.user?.role || "")
            ? `<button type="button" class="btn btn-primary btn-sm" data-open-ai-settings="1">🛡️ Open AI Engine &amp; Free Keys</button>`
            : `<span class="small muted">Ask your Primary Admin to paste a free key in <strong>🛡️ Admin Console → 🤖 AI Engine &amp; Free Keys</strong>.</span>`
        }
      </div>
    `
    : "";

  const theoremsHtml =
    ped.competitive_theorems && ped.competitive_theorems.length
      ? `<div class="competitive-theorems-box">
          <div class="competitive-theorems-head">🏛️ Competitive Theorems &amp; Tricks Used</div>
          ${ped.competitive_theorems
            .map(
              (th) => `
              <div class="competitive-theorem-item">
                <strong>${escapeHtml(th.name || "")}:</strong> ${renderTutorMarkdown(th.zero_prior_explanation || "")}
                ${th.why_chosen ? `<div class="small muted"><em>Why chosen:</em> ${renderTutorMarkdown(th.why_chosen)}</div>` : ""}
              </div>`
            )
            .join("")}
          ${ped.exam_shortcut ? `<div class="small" style="margin-top:0.35rem;">⚡ <strong>Exam Shortcut:</strong> ${renderTutorMarkdown(ped.exam_shortcut)}</div>` : ""}
        </div>`
      : "";

  // AT THE TOP OF EVERY SOLUTION (BEFORE STEP 1): "🧰 Formulas & Concepts Used" box!
  const formulasBoxHtml = concept
    ? `
      ${needsAiBannerHtml}
      <div class="concept-primer">
        <div class="concept-primer-head">
          <h4>🧰 Formulas &amp; Concepts Used — ${escapeHtml(concept.concept_name || "")}</h4>
        </div>
        <p>${renderTutorMarkdown(concept.plain_english || "")}</p>
        <p><strong>Why we use this formula here:</strong> ${renderTutorMarkdown(concept.why_it_applies || "")}</p>
        ${concept.governing_formula ? `<div class="step-math" style="margin:0.5rem 0 0;">${renderLatex(concept.governing_formula, true)}</div>` : ""}
        ${
          concept.symbols_legend?.length
            ? `<div class="symbols-grid">
                ${concept.symbols_legend
                  .map(
                    (sym) => `<div class="symbol-item"><span class="symbol-key">${escapeHtml(sym.symbol)}</span>${escapeHtml(sym.meaning)}</div>`
                  )
                  .join("")}
              </div>`
            : ""
        }
        ${theoremsHtml}
      </div>
    `
    : needsAiBannerHtml;

  const archiveRefs = Array.isArray(ped.archive_references) ? ped.archive_references : [];
  const archiveRefsHtml = archiveRefs.length
    ? `
      <div class="archive-refs-card">
        <div class="archive-refs-head">
          <h4>📚 Related Past Exam / Archive References</h4>
          <span class="small muted">AoPS &amp; Public Math Archives (1990–2026)</span>
        </div>
        <div class="archive-refs-list">
          ${archiveRefs
            .filter((r) => typeof r.url === "string" && /^https?:\/\//i.test(r.url))
            .map(
              (r) => `
              <a class="archive-ref-item" href="${escapeHtml(r.url)}" target="_blank" rel="noopener noreferrer">
                <div class="archive-ref-top">
                  <span class="pill pill-accent">${escapeHtml(r.exam_tag || "Past Exam")}</span>
                  <span class="small muted">${escapeHtml(r.source || "Math Archive")} ↗</span>
                </div>
                <div class="archive-ref-title">${escapeHtml(r.title || r.url)}</div>
                ${r.snippet ? `<div class="archive-ref-snippet">${escapeHtml(r.snippet)}</div>` : ""}
              </a>`
            )
            .join("")}
        </div>
      </div>
    `
    : "";

  const deepStepsHtml = (msg.steps || [])
    .map(
      (st, idx) => `
      <div class="step-card">
        <div class="step-head">
          <span class="step-num">${idx + 1}</span>
          <span class="step-title">${escapeHtml(st.title)}</span>
          ${st.tool_used ? `<span class="step-tool-badge">${escapeHtml(st.tool_used)}</span>` : ""}
          <button type="button" class="why-step-btn" data-why-step="${idx}">❓ Why this step?</button>
        </div>
        <p class="step-expl">${renderTutorMarkdown(st.explanation)}</p>
        ${st.latex ? `<div class="step-math">${renderLatex(st.latex, true)}</div>` : ""}
        <div class="step-why hidden" data-why-box="${idx}"></div>
      </div>`
    )
    .join("");

  const examHtml = `
    <div class="exam-sheet">
      ${examSteps
        .map(
          (es) => `
          <div class="exam-row">
            <div class="exam-label">${escapeHtml(es.label)}</div>
            <div>${renderTutorMarkdown(es.text)}</div>
            ${es.latex ? `<div style="margin-top:0.35rem;overflow-x:auto;">${renderLatex(es.latex, true)}</div>` : ""}
          </div>`
        )
        .join("")}
    </div>
  `;

  card.innerHTML = `
    ${headerHtml}
    <div class="mode-tabs">
      <button type="button" class="mode-tab active" data-mode="deep">🧠 Deep Concept Tutor</button>
      <button type="button" class="mode-tab" data-mode="exam">📝 Exam Full-Marks Steps</button>
      <button type="button" class="mode-tab" data-mode="hints">💡 Hint-by-Hint Mode</button>
    </div>

    <!-- Mode 1: Deep Concept Tutor (Default — Formulas & Concepts Used BEFORE Step 1!) -->
    <div class="mode-pane active" data-pane="deep">
      ${formulasBoxHtml}
      <div class="steps-list">${deepStepsHtml}</div>
      ${
        msg.latex
          ? `<div class="final-answer-box" style="margin-top:1rem;">
              <div class="final-answer-label">Final Answer</div>
              <div class="final-answer-math">${renderLatex(msg.latex, true)}</div>
              <div class="small muted" style="margin-top:0.35rem;">${renderTutorMarkdown(msg.content)}</div>
            </div>`
          : `<div class="msg-text" style="margin-top:0.75rem;">${renderTutorMarkdown(msg.content)}</div>`
      }
      ${archiveRefsHtml}
    </div>

    <!-- Mode 2: Exam Full-Marks Steps -->
    <div class="mode-pane" data-pane="exam">
      <p class="muted small" style="margin:0 0 0.65rem;">Clean, formal derivation formatted exactly as you should write it on an exam paper for full marks.</p>
      ${examHtml}
    </div>

    <!-- Mode 3: Hint-by-Hint Mode -->
    <div class="mode-pane" data-pane="hints">
      <p class="muted small" style="margin:0 0 0.7rem;">Try solving it yourself first! Reveal one hint at a time without spoiling the final answer.</p>
      <div class="hints-stack" data-hints-stack="1"></div>
      <div class="hints-controls">
        <button type="button" class="btn btn-primary btn-sm" data-next-hint="1">💡 Reveal Hint 1 of ${hints.length}</button>
        <button type="button" class="btn btn-outline btn-sm" data-reveal-solution="1">Reveal Full Solution</button>
      </div>
    </div>
  `;

  // Wire 1-click Admin Console AI Key setup shortcut if shown in offline limit notice
  card.querySelector("[data-open-ai-settings]")?.addEventListener("click", () => {
    switchView("admin");
    setTimeout(() => {
      document.querySelector('[data-admin-tab="ai-engine"]')?.click();
    }, 120);
  });

  // Wire 3-Mode Tab switching
  const switchMode = (targetMode) => {
    card.querySelectorAll(".mode-tab").forEach((t) => t.classList.toggle("active", t.dataset.mode === targetMode));
    card.querySelectorAll(".mode-pane").forEach((p) => p.classList.toggle("active", p.dataset.pane === targetMode));
  };
  card.querySelectorAll(".mode-tab").forEach((btn) => {
    btn.addEventListener("click", () => switchMode(btn.dataset.mode));
  });

  // Wire "❓ Why this step?" buttons on every individual step
  card.querySelectorAll("[data-why-step]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const idx = Number(btn.dataset.whyStep);
      const whyBox = card.querySelector(`[data-why-box="${idx}"]`);
      if (!whyBox) return;
      if (!whyBox.classList.contains("hidden")) {
        whyBox.classList.add("hidden");
        return;
      }
      if (whyBox.dataset.loaded === "1") {
        whyBox.classList.remove("hidden");
        return;
      }
      btn.disabled = true;
      btn.textContent = "Explaining...";
      try {
        const res = await apiRequest(`/api/tutor/threads/${msg.thread_id}/explain-step`, {
          method: "POST",
          body: { step_index: idx },
        });
        whyBox.innerHTML = renderTutorMarkdown(res.explanation || "");
        whyBox.dataset.loaded = "1";
        whyBox.classList.remove("hidden");
      } catch (err) {
        showToast(err.message, "error");
      } finally {
        btn.disabled = false;
        btn.textContent = "❓ Why this step?";
      }
    });
  });

  // Wire progressive Hint-by-Hint reveal
  let revealedCount = 0;
  const hintsStack = card.querySelector("[data-hints-stack]");
  const nextHintBtn = card.querySelector("[data-next-hint]");
  const renderNextHint = () => {
    if (revealedCount >= hints.length) return;
    const h = hints[revealedCount];
    const div = document.createElement("div");
    div.className = "hint-card";
    div.innerHTML = `<strong>${escapeHtml(h.level)}</strong><div>${renderTutorMarkdown(h.text)}</div>`;
    hintsStack.appendChild(div);
    revealedCount++;
    if (revealedCount >= hints.length) {
      nextHintBtn.textContent = "All Hints Revealed ✓";
      nextHintBtn.disabled = true;
    } else {
      nextHintBtn.textContent = `💡 Reveal Hint ${revealedCount + 1} of ${hints.length}`;
    }
  };
  nextHintBtn?.addEventListener("click", renderNextHint);
  card.querySelector("[data-reveal-solution]")?.addEventListener("click", () => switchMode("deep"));

  // Dynamic 2D / 3D / Complex Graph + Interactive Parameter Sliders
  if (msg.graph) appendGraphBlock(card, msg.graph);

  // Step-to-graph highlighting: click any step card to emphasize its points on the graph
  if (msg.graph) {
    card.querySelectorAll(".step-card").forEach((stepEl, idx) => {
      stepEl.classList.add("step-clickable");
      stepEl.addEventListener("click", (ev) => {
        if (ev.target.closest("button")) return;
        const wasActive = stepEl.classList.contains("step-active");
        card.querySelectorAll(".step-card.step-active").forEach((el) => el.classList.remove("step-active"));
        const host = card._graphHost;
        if (!host) return;
        if (wasActive) {
          highlightGraphForStep(host, ""); // reset sizes
          return;
        }
        const st = (msg.steps || [])[idx] || {};
        stepEl.classList.add("step-active");
        const matched = highlightGraphForStep(host, `${st.title || ""} ${st.tool_used || ""} ${st.latex || ""}`);
        if (matched) host.scrollIntoView({ behavior: "smooth", block: "nearest" });
      });
    });
  }

  // Solved Answer Card Action Bar (ONLY shown inside solved Answer Card — NEVER in top search bar!)
  const actionBar = document.createElement("div");
  actionBar.className = "solution-action-bar";
  actionBar.style.borderTop = "1px solid var(--border)";
  actionBar.style.paddingTop = "0.85rem";
  actionBar.innerHTML = `
    <button type="button" class="btn btn-primary btn-sm" data-card-upload-ans="1">
      ➕ Add Your Answer Photo (Share with Community)
    </button>
    <button type="button" class="btn btn-amber btn-sm" data-card-check-work="1">
      🔍 Check My Rough Work
    </button>
    <button type="button" class="btn btn-outline btn-sm" data-card-practice="1">
      🎯 Generate 3 Similar Practice Questions
    </button>
    <button type="button" class="btn btn-outline btn-sm" data-card-pdf="1">
      📥 Download Solution as PDF
    </button>
    <button type="button" class="btn btn-outline btn-sm" data-card-listen="1">
      🔊 Listen Aloud
    </button>
  `;
  actionBar.querySelector("[data-card-upload-ans]")?.addEventListener("click", () => {
    if (!state.activeThread) return;
    openUploadModal({
      problemText: state.activeThread.original_problem,
      topic: state.activeThread.topic || "Algebra",
      threadId: state.activeThread.id,
    });
  });
  actionBar.querySelector("[data-card-check-work]")?.addEventListener("click", () => {
    openCheckWorkModal();
  });
  actionBar.querySelector("[data-card-practice]")?.addEventListener("click", async (e) => {
    if (!state.activeThread) return;
    const btn = e.currentTarget;
    btn.disabled = true;
    btn.textContent = "Generating...";
    try {
      const res = await apiRequest(`/api/tutor/threads/${state.activeThread.id}/practice`, { method: "POST" });
      renderPracticeQuiz(res.practice_problems || [], res.topic);
    } catch (err) {
      showToast(err.message, "error");
    } finally {
      btn.disabled = false;
      btn.textContent = "🎯 Generate 3 Similar Practice Questions";
    }
  });
  actionBar.querySelector("[data-card-pdf]")?.addEventListener("click", () => {
    downloadSolutionAsPdf(state.activeThread, state.activeMessages);
  });
  actionBar.querySelector("[data-card-listen]")?.addEventListener("click", (e) => {
    toggleSpeakTutor(e.currentTarget, state.activeThread, state.activeMessages);
  });
  card.appendChild(actionBar);

  return card;
}

function appendGraphBlock(card, g) {
  const dimLabel =
    g.dimension === "3d"
      ? "Interactive 3D · Drag to Rotate"
      : g.dimension === "complex"
      ? "Complex / Argand Plane (Re vs Im)"
      : g.kind === "polar"
      ? "2D Polar Plot · Zoom/Pan"
      : "2D Interactive Graph · Scroll to Zoom";

  const graphCard = document.createElement("div");
  graphCard.className = "graph-card";
  graphCard.innerHTML = `
    <div class="graph-header">
      <div>
        <span class="pill pill-accent" style="margin-right:0.45rem;">${escapeHtml(g.dimension.toUpperCase())}</span>
        <span class="graph-title">${escapeHtml(g.title || "Interactive Visualization")}</span>
      </div>
      <span class="graph-hint">${escapeHtml(dimLabel)} · Click a step above to highlight it here</span>
    </div>
    <div class="graph-canvas-host"></div>
  `;

  let sliderHost = null;
  if (g.sliders && g.sliders.controls?.length) {
    sliderHost = document.createElement("div");
    sliderHost.className = "graph-sliders";
    graphCard.appendChild(sliderHost);
  }

  if (g.key_points && g.key_points.length) {
    const kpDiv = document.createElement("div");
    kpDiv.className = "graph-keypoints";
    kpDiv.innerHTML = g.key_points.map((p) => `<span class="kp-chip">${escapeHtml(p.label)}</span>`).join("");
    graphCard.appendChild(kpDiv);
  }
  card.appendChild(graphCard);

  requestAnimationFrame(() => {
    const host = graphCard.querySelector(".graph-canvas-host");
    card._graphHost = host;
    renderGraph(host, g, sliderHost);
  });
}

function renderPracticeQuiz(problems, topic) {
  const panel = document.getElementById("practice-quiz-panel");
  if (!panel) return;
  panel.classList.remove("hidden");
  panel.innerHTML = `
    <div style="display:flex;justify-content:space-between;align-items:center;gap:0.5rem;">
      <div>
        <h3 style="margin:0;font-size:1rem;">🎯 3 Similar Practice Questions (${escapeHtml(topic)})</h3>
        <p class="muted small" style="margin:0.15rem 0 0;">Test your understanding! Try each problem before revealing the verified answer.</p>
      </div>
      <button type="button" class="icon-btn" id="btn-close-practice">✕</button>
    </div>
    <div class="practice-grid">
      ${problems
        .map(
          (p, i) => `
          <div class="practice-card">
            <div style="display:flex;justify-content:space-between;align-items:center;">
              <span class="pill pill-accent">Practice #${i + 1}</span>
              <span class="small muted">${escapeHtml(p.difficulty)}</span>
            </div>
            <div class="practice-problem">${escapeHtml(p.problem)}</div>
            <div class="small muted"><strong>Hint:</strong> ${escapeHtml(p.hint)}</div>
            <div class="practice-reveal hidden" data-prac-ans="${i}">
              <strong>Answer:</strong> ${renderLatex(p.answer_latex, false)}<br/>
              <span class="small">${escapeHtml(p.answer_summary)}</span>
            </div>
            <div style="display:flex;gap:0.4rem;margin-top:auto;">
              <button type="button" class="btn btn-outline btn-sm" data-toggle-ans="${i}">Reveal Answer</button>
              <button type="button" class="btn btn-primary btn-sm" data-solve-prac="${escapeHtml(p.problem)}">Solve Step-by-Step</button>
            </div>
          </div>`
        )
        .join("")}
    </div>
  `;

  document.getElementById("btn-close-practice")?.addEventListener("click", () => panel.classList.add("hidden"));
  panel.querySelectorAll("[data-toggle-ans]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const box = panel.querySelector(`[data-prac-ans="${btn.dataset.toggleAns}"]`);
      const hidden = box.classList.toggle("hidden");
      btn.textContent = hidden ? "Reveal Answer" : "Hide Answer";
    });
  });
  panel.querySelectorAll("[data-solve-prac]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const expr = btn.dataset.solvePrac;
      document.getElementById("math-search-input").value = expr;
      await solveProblem(expr);
    });
  });
  panel.scrollIntoView({ behavior: "smooth", block: "nearest" });
}

async function sendFollowup(message) {
  if (!state.activeThread) return;
  try {
    const res = await apiRequest(`/api/tutor/threads/${state.activeThread.id}/messages`, {
      method: "POST",
      body: { message },
    });
    if (res.pdf_nav_action) {
      if (state.activePdfSession) {
        await navigatePdfSession(res.pdf_nav_action);
        return;
      }
      showToast("Upload a PDF worksheet first to use 'next' / 'previous' navigation.", "info");
      return;
    }
    state.activeMessages.push(res.user_message, res.assistant_message);
    const stream = document.getElementById("thread-messages");
    stream.appendChild(buildMessageCard(res.user_message));
    stream.appendChild(buildMessageCard(res.assistant_message));
    stream.lastElementChild?.scrollIntoView({ behavior: "smooth", block: "nearest" });
  } catch (err) {
    showToast(err.message, "error");
  }
}

document.addEventListener("DOMContentLoaded", bootstrap);
