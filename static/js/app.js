/**
 * EulerAI Math Tutor & Community Knowledge App — Main Application Controller.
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

const state = {
  user: null,
  activeView: "tutor",
  threads: [],
  activeThread: null,
  activeMessages: [],
  activeCommunity: [],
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

  // Show Admin Console tab ONLY for Primary Admin & Sub-Admins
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
// TUTOR WORKSPACE, SMART SEARCH BAR, MATH KEYBOARD & FOLLOW-UP CHAT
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

  // "+" Add Picture triggers (next to search bar, in thread header, and in community panel)
  document.getElementById("btn-add-pic-search")?.addEventListener("click", () => {
    openUploadModal({
      problemText: searchInput.value.trim() || state.activeThread?.original_problem || "",
      topic: state.activeThread?.topic || "Algebra",
      threadId: state.activeThread?.id || null,
    });
  });
  const openThreadUpload = () => {
    openUploadModal({
      problemText: state.activeThread?.original_problem || searchInput.value.trim(),
      topic: state.activeThread?.topic || "Algebra",
      threadId: state.activeThread?.id || null,
    });
  };
  document.getElementById("btn-add-pic-thread")?.addEventListener("click", openThreadUpload);
  document.getElementById("btn-add-pic-panel")?.addEventListener("click", openThreadUpload);

  // New problem reset
  document.getElementById("btn-new-thread")?.addEventListener("click", () => {
    state.activeThread = null;
    document.getElementById("tutor-thread-container").classList.add("hidden");
    document.getElementById("tutor-welcome-state").classList.remove("hidden");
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

  // Render Community Contributed Solutions for this question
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

  // Assistant Tutor Message (Summary + Final Answer LaTeX + Steps + Dynamic 2D/3D/Complex Graph)
  let html = `
    <div class="msg-sender">🤖 EulerAI Tutor</div>
    <div class="msg-text">${renderTutorMarkdown(msg.content)}</div>
  `;

  if (msg.latex) {
    html += `
      <div class="final-answer-box">
        <div class="final-answer-label">Final Result</div>
        <div class="final-answer-math">${renderLatex(msg.latex, true)}</div>
      </div>
    `;
  }

  if (msg.steps && msg.steps.length) {
    html += `<div class="steps-list">`;
    msg.steps.forEach((st, idx) => {
      html += `
        <div class="step-card">
          <div class="step-head">
            <span class="step-num">${idx + 1}</span>
            <span class="step-title">${escapeHtml(st.title)}</span>
          </div>
          <p class="step-expl">${renderTutorMarkdown(st.explanation)}</p>
          ${st.latex ? `<div class="step-math">${renderLatex(st.latex, true)}</div>` : ""}
        </div>
      `;
    });
    html += `</div>`;
  }

  card.innerHTML = html;

  // Dynamic 2D / 3D / Complex Graph
  if (msg.graph) {
    const g = msg.graph;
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
    if (g.key_points && g.key_points.length) {
      const kpDiv = document.createElement("div");
      kpDiv.className = "graph-keypoints";
      kpDiv.innerHTML = g.key_points.map((p) => `<span class="kp-chip">${escapeHtml(p.label)}</span>`).join("");
      graphCard.appendChild(kpDiv);
    }
    card.appendChild(graphCard);

    // Mount Plotly / Canvas graph after element is attached to DOM
    requestAnimationFrame(() => {
      renderGraph(graphCard.querySelector(".graph-canvas-host"), g);
    });
  }

  return card;
}

async function sendFollowup(message) {
  if (!state.activeThread) return;
  try {
    const res = await apiRequest(`/api/tutor/threads/${state.activeThread.id}/messages`, {
      method: "POST",
      body: { message },
    });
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
