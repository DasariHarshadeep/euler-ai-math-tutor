/**
 * EulerAI Math Tutor & Community Knowledge App — Main Application Controller (V2).
 * Integrates:
 * - PDF Upload & Strict One-by-One Guided Question Solver
 * - Zero-Prior-Knowledge Deep Concept Tutor + Exam Full-Marks Format + Hint-by-Hint Mode
 * - Interactive 2D / 3D / Complex Graphs with live Parameter Sliders
 * - Snap-to-Solve (Photo OCR + Handwriting Canvas), Voice I/O, Practice Quiz & PDF Export
 * - Community Contributed Solutions (Upvotes + Admin/Sub-Admin Verified Badge)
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
import { initAdminConsole, loadAdminConsole } from "./admin.js";
import {
  initCommunityHandlers,
  loadCommunityRepository,
  openUploadModal,
  renderCommunityCards,
} from "./community.js";
import { renderGraph, rerenderAllGraphsForTheme } from "./graphing.js";
import { initMathKeyboard } from "./math-keyboard.js";
import { inputToPreviewLatex, renderLatex, renderTutorMarkdown } from "./math-render.js";
import {
  attachVoiceInput,
  downloadSolutionAsPdf,
  initScanModal,
  toggleSpeakTutor,
} from "./tools.js";

const state = {
  user: null,
  activeView: "tutor",
  threads: [],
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

  // Close modals
  document.querySelectorAll("[data-close-modal]").forEach((el) => {
    el.addEventListener("click", () => {
      document.getElementById(el.dataset.closeModal)?.classList.add("hidden");
    });
  });

  // Mobile sidebar drawer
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

  // Navigation tabs
  document.querySelectorAll(".nav-tab").forEach((tab) => {
    tab.addEventListener("click", () => {
      switchView(tab.dataset.view);
      closeSidebar();
    });
  });

  // Sign out
  document.getElementById("btn-logout")?.addEventListener("click", () => {
    setToken("");
    state.user = null;
    state.activeThread = null;
    state.activePdfSession = null;
    document.getElementById("app-shell").classList.add("hidden");
    document.getElementById("auth-screen").classList.remove("hidden");
    showToast("Signed out cleanly.", "info");
  });

  // Wire sub-modules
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
  initTutorUI(closeSidebar);

  // Restore session if token exists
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
  await loadThreadList();
}

function switchView(viewName) {
  state.activeView = viewName;
  document.querySelectorAll(".nav-tab").forEach((t) => t.classList.toggle("active", t.dataset.view === viewName));
  document.querySelectorAll(".stage-view").forEach((v) => v.classList.toggle("active", v.id === `view-${viewName}`));
  if (viewName === "community") loadCommunityRepository(state.user);
  if (viewName === "admin") loadAdminConsole(state.user, applyAppSettings);
}

// ===========================================================================
// TUTOR WORKSPACE, PDF ONE-BY-ONE, SNAP-TO-SOLVE, VOICE, PRACTICE & PDF EXPORT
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

  // Voice Input (Search Bar & Follow-up Bar)
  attachVoiceInput(document.getElementById("btn-voice-search"), searchInput, { convertMath: true });
  attachVoiceInput(document.getElementById("btn-voice-followup"), followupInput, { convertMath: false });

  // Snap-to-Solve Modal (Photo OCR + Handwriting Canvas)
  initScanModal(async (extractedExpr) => {
    searchInput.value = extractedExpr;
    updateLivePreview();
    switchView("tutor");
    await solveProblem(extractedExpr);
  });

  // PDF Upload Worksheet / Exam -> Strict One-by-One Guided Solver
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
        await loadThreadList();
        showToast(`Extracted ${res.session.total_questions} questions! Solving Question 1 of ${res.session.total_questions} first.`, "success", 4200);
      } catch (err) {
        showToast(err.message, "error", 5000);
      }
    };
    reader.readAsDataURL(file);
  });

  // PDF Navigation Buttons
  document.getElementById("btn-pdf-prev")?.addEventListener("click", () => navigatePdfSession("prev"));
  document.getElementById("btn-pdf-next")?.addEventListener("click", () => navigatePdfSession("next"));
  document.getElementById("btn-pdf-close")?.addEventListener("click", () => {
    state.activePdfSession = null;
    renderPdfBanner();
  });

  // ONLY after a question is solved: Community upload panel button
  document.getElementById("btn-add-pic-panel")?.addEventListener("click", () => {
    if (!state.activeThread) return;
    openUploadModal({
      problemText: state.activeThread.original_problem,
      topic: state.activeThread.topic || "Algebra",
      threadId: state.activeThread.id,
    });
  });

  // New problem reset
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
    searchInput.focus();
    closeSidebar();
  });

  // Solve form submit
  document.getElementById("form-solve")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const problem = searchInput.value.trim();
    if (!problem) return;
    await solveProblem(problem);
  });

  // Example pills & quick cards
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

  // Thread history search
  let histTimer = null;
  document.getElementById("thread-search-input")?.addEventListener("input", (e) => {
    clearTimeout(histTimer);
    histTimer = setTimeout(() => loadThreadList(e.target.value.trim()), 240);
  });

  // Follow-up suggestions & composer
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
  nextBtn.textContent = s.has_next ? `Next Question (Question ${s.current_number + 1} →)` : "✓ Final Question";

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
    await loadThreadList();
  } catch (err) {
    showToast(err.message, "error");
    renderPdfBanner();
  }
}

async function solveProblem(problem) {
  const submitBtn = document.querySelector(".solver-submit");
  if (submitBtn) {
    submitBtn.disabled = true;
    submitBtn.textContent = "Solving...";
  }
  try {
    const res = await apiRequest("/api/tutor/solve", {
      method: "POST",
      body: { problem },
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
  const aiEngineTag = ped.ai_engine ? `<span class="pill" style="margin-left:auto;font-size:0.68rem;">${escapeHtml(ped.ai_engine)}</span>` : "";

  const headerHtml = `<div class="msg-sender">🤖 EulerAI Tutor ${aiEngineTag}</div>`;

  // Simple follow-up message (no full 3-mode breakdown)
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

  // Full 3-Mode Zero-Prior-Knowledge Solution Card!
  const conceptHtml = concept
    ? `
      <div class="concept-primer">
        <div class="concept-primer-head">
          <h4>🧭 Concept &amp; Tool Primer: ${escapeHtml(concept.concept_name || "")}</h4>
        </div>
        <p>${renderTutorMarkdown(concept.plain_english || "")}</p>
        <p><strong>Why it applies here:</strong> ${renderTutorMarkdown(concept.why_it_applies || "")}</p>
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
        </div>
        <p class="step-expl">${renderTutorMarkdown(st.explanation)}</p>
        ${st.why_detail && st.why_detail !== st.explanation ? `<div class="step-why">${renderTutorMarkdown(st.why_detail)}</div>` : ""}
        ${st.latex ? `<div class="step-math">${renderLatex(st.latex, true)}</div>` : ""}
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

    <!-- Mode 1: Deep Concept Tutor (Default) -->
    <div class="mode-pane active" data-pane="deep">
      <div class="msg-text">${renderTutorMarkdown(msg.content)}</div>
      ${
        msg.latex
          ? `<div class="final-answer-box">
              <div class="final-answer-label">Final Result</div>
              <div class="final-answer-math">${renderLatex(msg.latex, true)}</div>
            </div>`
          : ""
      }
      ${conceptHtml}
      <div class="steps-list">${deepStepsHtml}</div>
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

  // Wire 3-Mode Tab switching
  const switchMode = (targetMode) => {
    card.querySelectorAll(".mode-tab").forEach((t) => t.classList.toggle("active", t.dataset.mode === targetMode));
    card.querySelectorAll(".mode-pane").forEach((p) => p.classList.toggle("active", p.dataset.pane === targetMode));
  };
  card.querySelectorAll(".mode-tab").forEach((btn) => {
    btn.addEventListener("click", () => switchMode(btn.dataset.mode));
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

  // Answer Card Action Bar (ONLY shown inside solved Answer Card — NEVER in top search bar!)
  const actionBar = document.createElement("div");
  actionBar.className = "solution-action-bar";
  actionBar.style.borderTop = "1px solid var(--border)";
  actionBar.style.paddingTop = "0.85rem";
  actionBar.innerHTML = `
    <button type="button" class="btn btn-primary btn-sm" data-card-upload-ans="1">
      ➕ Upload Your Handwritten Answer Photo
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
      <span class="graph-hint">${escapeHtml(dimLabel)}</span>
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
    renderGraph(graphCard.querySelector(".graph-canvas-host"), g, sliderHost);
  });
}

function renderPracticeQuiz(problems, topic) {
  const panel = document.getElementById("practice-quiz-panel");
  if (!panel) return;
  panel.classList.remove("hidden");
  panel.innerHTML = `
    <div style="display:flex;justify-content:space-between;align-items:center;gap:0.5rem;">
      <div>
        <h3 style="margin:0;font-size:1rem;">🎯 3 Similar Practice Problems (${escapeHtml(topic)})</h3>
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
    // Support typing "next" / "prev" in chat to advance PDF worksheet strictly one-by-one!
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
