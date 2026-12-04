/**
 * Admin & Sub-Admin Console (Strict 1 Primary Admin + Max 3 Sub-Admins RBAC).
 * - Overview KPIs & RBAC Slot Meter
 * - User Management (Suspend/Ban/Activate, Reset Password, Assign/Revoke 3 Sub-Admin Slots)
 * - Community Image Moderation Queue (Approve, Flag, Reject, Permanent Delete)
 * - App Settings & Audit Logs
 */
import { apiRequest, escapeHtml, formatTime, showToast } from "./api.js";
import { openLightbox } from "./community.js";

let activeAdminTab = "overview";

export function initAdminConsole(getCurrentUser, onSettingsUpdated) {
  document.querySelectorAll("[data-admin-tab]").forEach((btn) => {
    btn.addEventListener("click", () => {
      activeAdminTab = btn.dataset.adminTab;
      document.querySelectorAll("[data-admin-tab]").forEach((b) => b.classList.toggle("active", b === btn));
      document.querySelectorAll(".admin-panel").forEach((p) => p.classList.remove("active"));
      document.getElementById(`admin-tab-${activeAdminTab}`)?.classList.add("active");
      refreshAdminTab(getCurrentUser(), onSettingsUpdated);
    });
  });
}

export async function loadAdminConsole(currentUser, onSettingsUpdated) {
  if (!currentUser || !["admin", "sub_admin"].includes(currentUser.role)) return;
  await refreshAdminTab(currentUser, onSettingsUpdated);
}

async function refreshAdminTab(currentUser, onSettingsUpdated) {
  try {
    const overview = await apiRequest("/api/admin/overview");
    renderSlotBadges(overview.rbac_slots);

    if (activeAdminTab === "overview") renderOverview(overview);
    else if (activeAdminTab === "users") await renderUsersTab(currentUser);
    else if (activeAdminTab === "moderation") await renderModerationTab();
    else if (activeAdminTab === "ai-engine") renderAiEngineTab(overview.settings, currentUser, onSettingsUpdated);
    else if (activeAdminTab === "settings") renderSettingsTab(overview.settings, currentUser, onSettingsUpdated);
    else if (activeAdminTab === "logs") await renderLogsTab();
  } catch (err) {
    showToast(err.message, "error");
  }
}

function renderSlotBadges(slots) {
  const host = document.getElementById("admin-rbac-badges");
  if (!host || !slots) return;
  const pa = slots.primary_admin;
  const sa = slots.sub_admins;
  host.innerHTML = `
    <div class="slot-pill">🛡️ Primary Admin: <strong>${pa.used} / ${pa.max}</strong></div>
    <div class="slot-pill">⭐ Sub-Admins: <strong>${sa.used} / ${sa.max}</strong> (${sa.remaining} open)</div>
  `;
}

function renderOverview(data) {
  const el = document.getElementById("admin-tab-overview");
  const s = data.stats;
  const pa = data.rbac_slots.primary_admin.holder;
  const subs = data.rbac_slots.sub_admins.holders || [];

  el.innerHTML = `
    <div class="kpi-grid">
      <div class="kpi-card">
        <div class="kpi-label">Total Users</div>
        <div class="kpi-val">${s.total_users}</div>
        <div class="kpi-sub">${s.active_users} active · ${s.suspended_users} suspended · ${s.banned_users} banned</div>
      </div>
      <div class="kpi-card">
        <div class="kpi-label">Tutor Threads</div>
        <div class="kpi-val">${s.total_threads}</div>
        <div class="kpi-sub">${s.total_messages} messages exchanged</div>
      </div>
      <div class="kpi-card">
        <div class="kpi-label">Community Pictures</div>
        <div class="kpi-val">${s.community_total}</div>
        <div class="kpi-sub">${s.community_approved} approved · ${s.community_pending} pending · ${s.community_flagged} flagged</div>
      </div>
      <div class="kpi-card">
        <div class="kpi-label">RBAC Staff Slots</div>
        <div class="kpi-val">${1 + subs.length} / 4</div>
        <div class="kpi-sub">1 Primary Admin + ${subs.length}/3 Sub-Admins</div>
      </div>
    </div>

    <div class="two-col" style="margin-bottom:1.25rem;">
      <div class="kpi-card">
        <div class="kpi-label" style="margin-bottom:0.5rem;">🛡️ Primary Admin (1 / 1 Fixed Slot)</div>
        ${pa ? `<strong>@${escapeHtml(pa.username)}</strong> (${escapeHtml(pa.masked_contact)})<div class="small muted">Full system &amp; role slot authority</div>` : "None"}
      </div>
      <div class="kpi-card">
        <div class="kpi-label" style="margin-bottom:0.5rem;">⭐ Active Sub-Admins (${subs.length} / 3 Slots)</div>
        ${
          subs.length
            ? subs.map((u) => `<div style="margin-bottom:0.25rem;"><strong>@${escapeHtml(u.username)}</strong> <span class="small muted">(${escapeHtml(u.masked_contact)})</span></div>`).join("")
            : `<span class="small muted">No sub-admins assigned yet.</span>`
        }
      </div>
    </div>

    <h3 style="margin:0 0 0.65rem;">Recent System Activity</h3>
    <div class="data-table-wrap">
      <table class="data-table">
        <thead><tr><th>Time</th><th>Actor</th><th>Action</th><th>Details</th></tr></thead>
        <tbody>
          ${data.recent_audit_logs
            .slice(0, 10)
            .map(
              (l) => `
              <tr>
                <td class="small muted">${escapeHtml(formatTime(l.created_at))}</td>
                <td><strong>@${escapeHtml(l.actor_username)}</strong> <span class="role-badge role-${escapeHtml(l.actor_role)}">${escapeHtml(l.actor_role)}</span></td>
                <td><code>${escapeHtml(l.action)}</code></td>
                <td class="small">${escapeHtml(l.details)}</td>
              </tr>`
            )
            .join("")}
        </tbody>
      </table>
    </div>
  `;
}

async function renderUsersTab(currentUser) {
  const el = document.getElementById("admin-tab-users");
  const res = await apiRequest("/api/admin/users");
  const isPrimaryAdmin = currentUser.role === "admin";
  const slotsFull = res.sub_admin_slots.used >= res.sub_admin_slots.max;

  el.innerHTML = `
    <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:0.85rem;flex-wrap:wrap;gap:0.5rem;">
      <div class="small muted">
        <strong>Strict Hierarchy:</strong> Max <strong>1 Primary Admin</strong> + Max <strong>3 Sub-Admins</strong> (${res.sub_admin_slots.used}/3 assigned).
        ${isPrimaryAdmin ? "As Primary Admin, you can assign or revoke Sub-Admin slots below." : "Only the Primary Admin can change Sub-Admin slots."}
      </div>
    </div>
    <div class="data-table-wrap">
      <table class="data-table">
        <thead>
          <tr><th>User</th><th>Recovery Channel</th><th>Role</th><th>Status</th><th>Actions</th></tr>
        </thead>
        <tbody>
          ${res.users
            .map((u) => {
              const isSelf = u.id === currentUser.id;
              const canStatus = !isSelf && u.role !== "admin" && !(currentUser.role === "sub_admin" && u.role === "sub_admin");
              const canResetPw = !(u.role === "admin" && !isPrimaryAdmin) && !(currentUser.role === "sub_admin" && u.role === "sub_admin" && !isSelf);
              const statusPill =
                u.status === "active" ? "pill-emerald" : u.status === "suspended" ? "pill-amber" : "pill-rose";

              return `
                <tr>
                  <td>
                    <strong>@${escapeHtml(u.username)}</strong>
                    <div class="small muted">${escapeHtml(u.display_name)}</div>
                  </td>
                  <td class="small">
                    ${escapeHtml(u.contact_provider)}<br/>
                    <span class="muted">${escapeHtml(u.masked_contact)}</span>
                  </td>
                  <td><span class="role-badge role-${escapeHtml(u.role)}">${escapeHtml(u.role)}</span></td>
                  <td><span class="pill ${statusPill}">${escapeHtml(u.status)}</span></td>
                  <td>
                    <div class="table-actions">
                      ${
                        isPrimaryAdmin && u.role === "user" && u.status === "active"
                          ? `<button class="btn btn-outline btn-sm" data-role-user="${u.id}" data-new-role="sub_admin" ${slotsFull ? 'title="3/3 Sub-Admin slots full"' : ""}>+ Make Sub-Admin</button>`
                          : ""
                      }
                      ${
                        isPrimaryAdmin && u.role === "sub_admin"
                          ? `<button class="btn btn-amber btn-sm" data-role-user="${u.id}" data-new-role="user">Revoke Sub-Admin</button>`
                          : ""
                      }
                      ${
                        canStatus && u.status === "active"
                          ? `<button class="btn btn-amber btn-sm" data-status-user="${u.id}" data-new-status="suspended">Suspend</button>
                             <button class="btn btn-danger btn-sm" data-status-user="${u.id}" data-new-status="banned">Ban</button>`
                          : ""
                      }
                      ${
                        canStatus && u.status !== "active"
                          ? `<button class="btn btn-success btn-sm" data-status-user="${u.id}" data-new-status="active">Activate</button>`
                          : ""
                      }
                      ${
                        canResetPw
                          ? `<button class="btn btn-ghost btn-sm" data-reset-pw="${u.id}" data-uname="${escapeHtml(u.username)}">🔑 Reset PW</button>`
                          : ""
                      }
                    </div>
                  </td>
                </tr>
              `;
            })
            .join("")}
        </tbody>
      </table>
    </div>
  `;

  el.querySelectorAll("[data-role-user]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      try {
        const out = await apiRequest(`/api/admin/users/${btn.dataset.roleUser}/role`, {
          method: "PATCH",
          body: { role: btn.dataset.newRole },
        });
        showToast(out.message, "success");
        await refreshAdminTab(currentUser);
      } catch (err) {
        showToast(err.message, "error", 4500);
      }
    });
  });

  el.querySelectorAll("[data-status-user]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      try {
        const out = await apiRequest(`/api/admin/users/${btn.dataset.statusUser}/status`, {
          method: "PATCH",
          body: { status: btn.dataset.newStatus },
        });
        showToast(out.message, "success");
        await refreshAdminTab(currentUser);
      } catch (err) {
        showToast(err.message, "error");
      }
    });
  });

  el.querySelectorAll("[data-reset-pw]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      if (!confirm(`Generate a new temporary password for @${btn.dataset.uname}?`)) return;
      try {
        const out = await apiRequest(`/api/admin/users/${btn.dataset.resetPw}/reset-password`, {
          method: "POST",
          body: {},
        });
        alert(`Password reset for @${btn.dataset.uname}.\n\nTemporary Password: ${out.temporary_password}\n\nShare this securely with the user.`);
        showToast(out.message, "success");
      } catch (err) {
        showToast(err.message, "error");
      }
    });
  });
}

async function renderModerationTab(filterStatus = "all") {
  const el = document.getElementById("admin-tab-moderation");
  const res = await apiRequest(`/api/admin/moderation?status=${encodeURIComponent(filterStatus)}`);

  el.innerHTML = `
    <div style="display:flex;gap:0.45rem;margin-bottom:1rem;flex-wrap:wrap;">
      ${["all", "flagged", "pending", "approved", "rejected"]
        .map(
          (st) => `<button class="btn btn-sm ${filterStatus === st ? "btn-primary" : "btn-outline"}" data-mod-filter="${st}">${st.toUpperCase()}</button>`
        )
        .join("")}
    </div>
    <div class="community-grid">
      ${
        res.items.length
          ? res.items
              .map((item) => {
                const pillCls =
                  item.moderation_status === "approved"
                    ? "pill-emerald"
                    : item.moderation_status === "flagged"
                    ? "pill-rose"
                    : item.moderation_status === "pending"
                    ? "pill-amber"
                    : "";
                return `
                  <article class="community-card">
                    <div class="comm-img-wrap" data-mod-zoom="${item.id}">
                      <img src="${escapeHtml(item.image_url)}" alt="Solution" />
                      <span class="comm-match-badge">${escapeHtml(item.moderation_status)}</span>
                      ${item.is_verified_solution ? `<span class="comm-verified-badge">✓ Verified by Admin</span>` : ""}
                    </div>
                    <div class="comm-body">
                      <div style="display:flex;justify-content:space-between;align-items:center;">
                        <span class="pill ${pillCls}">${escapeHtml(item.moderation_status)}</span>
                        <span class="small muted">@${escapeHtml(item.author_username)}</span>
                      </div>
                      <div class="comm-problem">${escapeHtml(item.problem_text)}</div>
                      <div class="comm-caption">${escapeHtml(item.caption || "")}${item.moderation_note ? `<br/><strong>Note:</strong> ${escapeHtml(item.moderation_note)}` : ""}</div>
                      <div class="table-actions" style="padding-top:0.5rem;border-top:1px solid var(--border);">
                        <button class="btn ${item.is_verified_solution ? "btn-success" : "btn-outline"} btn-sm" data-mod-verify="${item.id}" data-verified="${item.is_verified_solution ? "1" : "0"}">${item.is_verified_solution ? "✓ Verified by Admin" : "✓ Verify by Admin"}</button>
                        <button class="btn btn-success btn-sm" data-mod-action="${item.id}" data-mod-status="approved">Approve</button>
                        <button class="btn btn-amber btn-sm" data-mod-action="${item.id}" data-mod-status="flagged">Flag</button>
                        <button class="btn btn-outline btn-sm" data-mod-action="${item.id}" data-mod-status="rejected">Reject</button>
                        <button class="btn btn-danger btn-sm" data-mod-delete="${item.id}">Delete</button>
                      </div>
                    </div>
                  </article>
                `;
              })
              .join("")
          : `<div class="empty-mini">No images in this moderation filter.</div>`
      }
    </div>
  `;

  el.querySelectorAll("[data-mod-filter]").forEach((btn) => {
    btn.addEventListener("click", () => renderModerationTab(btn.dataset.modFilter));
  });

  el.querySelectorAll("[data-mod-zoom]").forEach((wrap) => {
    wrap.addEventListener("click", () => {
      const item = res.items.find((i) => String(i.id) === wrap.dataset.modZoom);
      if (item) openLightbox(item);
    });
  });

  el.querySelectorAll("[data-mod-verify]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const cur = btn.dataset.verified === "1";
      try {
        const out = await apiRequest(`/api/admin/moderation/${btn.dataset.modVerify}/verify`, {
          method: "PATCH",
          body: { verified: !cur },
        });
        showToast(out.message, "success");
        await renderModerationTab(filterStatus);
      } catch (err) {
        showToast(err.message, "error");
      }
    });
  });

  el.querySelectorAll("[data-mod-action]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      try {
        const out = await apiRequest(`/api/admin/moderation/${btn.dataset.modAction}`, {
          method: "PATCH",
          body: { status: btn.dataset.modStatus },
        });
        showToast(out.message, "success");
        await renderModerationTab(filterStatus);
      } catch (err) {
        showToast(err.message, "error");
      }
    });
  });

  el.querySelectorAll("[data-mod-delete]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      if (!confirm("Permanently delete this community solution image?")) return;
      try {
        const out = await apiRequest(`/api/admin/moderation/${btn.dataset.modDelete}`, { method: "DELETE" });
        showToast(out.message, "success");
        await renderModerationTab(filterStatus);
      } catch (err) {
        showToast(err.message, "error");
      }
    });
  });
}

function renderAiEngineTab(settings, currentUser, onSettingsUpdated) {
  const el = document.getElementById("admin-tab-ai-engine");
  const isPrimaryAdmin = currentUser?.role === "admin";
  const catalog = settings.provider_catalog || {};
  const failoverOrder = (settings.active_failover_order || ["builtin"])
    .map((p) => (p === "builtin" ? "Built-in Symbolic Fallback" : p.toUpperCase()))
    .join("  →  ");

  if (!isPrimaryAdmin) {
    el.innerHTML = `
      <div class="settings-card">
        <h3 style="margin:0 0 0.5rem;">🤖 Multi-Provider Free AI Engine (Read-Only for Sub-Admins)</h3>
        <p class="muted small">Only the <strong>Primary Admin</strong> can paste, edit, or test free AI provider API keys.</p>
        <div class="setting-row">
          <div><strong>Active Routing Mode</strong></div>
          <span class="pill pill-accent">${escapeHtml((settings.ai_provider || "auto").toUpperCase())}</span>
        </div>
        <div class="setting-row">
          <div><strong>Live Failover Chain</strong></div>
          <span class="small"><code>${escapeHtml(failoverOrder)}</code></span>
        </div>
      </div>
    `;
    return;
  }

  const providers = [
    {
      id: "gemini",
      icon: "✨",
      title: "1. Google Gemini API (100% Free Tier)",
      url: "https://aistudio.google.com/apikey",
      placeholder: "Paste AIzaSy... Gemini key",
      desc: "Deep Zero-Prior-Knowledge tutoring, follow-up chat, reading uploaded PDF worksheets, and Photo/Canvas OCR.",
      models: catalog.gemini?.models || ["gemini-2.5-flash", "gemini-2.0-flash"],
    },
    {
      id: "groq",
      icon: "⚡",
      title: "2. Groq Cloud API (100% Free & Ultra-Fast)",
      url: "https://console.groq.com/keys",
      placeholder: "Paste gsk_... Groq key",
      desc: "Sub-second math reasoning, step-by-step explanations, and conversational follow-ups.",
      models: catalog.groq?.models || ["llama-3.3-70b-versatile", "deepseek-r1-distill-llama-70b"],
    },
    {
      id: "openrouter",
      icon: "🌐",
      title: "3. OpenRouter API (100% Free Models Collection)",
      url: "https://openrouter.ai/settings/keys",
      placeholder: "Paste sk-or-... OpenRouter key",
      desc: "Specialized DeepSeek R1 & Qwen Math 72B reasoning at $0 cost.",
      models: catalog.openrouter?.models || [
        "deepseek/deepseek-r1:free",
        "qwen/qwen-2.5-math-72b-instruct:free",
        "google/gemini-2.0-flash-exp:free",
      ],
    },
  ];

  el.innerHTML = `
    <div class="settings-card" style="max-width:860px;margin-bottom:1.1rem;">
      <div style="display:flex;justify-content:space-between;align-items:flex-start;gap:1rem;flex-wrap:wrap;">
        <div>
          <h3 style="margin:0 0 0.3rem;">🤖 Smart Auto-Routing &amp; Automatic Failover</h3>
          <p class="small muted" style="margin:0;">
            Configure 1, 2, or all 3 free AI providers below (or set <code>GEMINI_API_KEY</code>, <code>GROQ_API_KEY</code>, <code>OPENROUTER_API_KEY</code> in Render.com).
            If a provider hits a rate limit, EulerAI automatically fails over to the next free provider or falls back to the built-in Python symbolic engine.
          </p>
        </div>
        <div style="min-width:250px;">
          <label class="field-label" for="ai-routing-mode">Primary AI Tutor Mode</label>
          <select id="ai-routing-mode" class="input">
            <option value="auto" ${settings.ai_provider === "auto" ? "selected" : ""}>🔀 Auto-Rotate / Best Available</option>
            <option value="gemini" ${settings.ai_provider === "gemini" ? "selected" : ""}>✨ Google Gemini Primary (Failover enabled)</option>
            <option value="groq" ${settings.ai_provider === "groq" ? "selected" : ""}>⚡ Groq Cloud Primary (Failover enabled)</option>
            <option value="openrouter" ${settings.ai_provider === "openrouter" ? "selected" : ""}>🌐 OpenRouter Primary (Failover enabled)</option>
            <option value="builtin" ${settings.ai_provider === "builtin" ? "selected" : ""}>🧮 Built-in Symbolic Engine Only</option>
          </select>
        </div>
      </div>
      <div style="margin-top:0.85rem;padding:0.6rem 0.85rem;border-radius:10px;background:var(--bg-subtle);display:flex;align-items:center;justify-content:space-between;gap:0.75rem;flex-wrap:wrap;">
        <span class="small"><strong>Active Failover Order:</strong> <code>${escapeHtml(failoverOrder)}</code></span>
        <button type="button" id="btn-save-routing-mode" class="btn btn-primary btn-sm">Save Routing Mode</button>
      </div>
    </div>

    <div style="display:grid;gap:1rem;max-width:860px;">
      ${providers
        .map((p) => {
          const isCfg = Boolean(settings[`${p.id}_api_key_configured`]);
          const masked = settings[`${p.id}_api_key_masked`] || "";
          const src = settings[`${p.id}_api_key_source`] || "none";
          const curModel = settings[`${p.id}_model`] || p.models[0];
          return `
            <div class="settings-card" style="max-width:none;">
              <div style="display:flex;justify-content:space-between;align-items:flex-start;gap:0.75rem;flex-wrap:wrap;margin-bottom:0.7rem;">
                <div>
                  <div style="display:flex;align-items:center;gap:0.5rem;flex-wrap:wrap;">
                    <strong style="font-size:1rem;">${p.icon} ${escapeHtml(p.title)}</strong>
                    ${
                      isCfg
                        ? `<span class="pill pill-emerald">✓ Active (${escapeHtml(masked)} · ${escapeHtml(src)})</span>`
                        : `<span class="pill">Not configured</span>`
                    }
                  </div>
                  <p class="small muted" style="margin:0.3rem 0 0;">${escapeHtml(p.desc)}</p>
                </div>
                <a href="${p.url}" target="_blank" rel="noopener" class="btn btn-outline btn-sm" style="text-decoration:none;">
                  Get Free Key ↗
                </a>
              </div>

              <div class="two-col" style="margin-bottom:0.65rem;">
                <div>
                  <label class="field-label">API Key (${escapeHtml(p.id.toUpperCase())}_API_KEY)</label>
                  <input id="ai-key-${p.id}" type="password" class="input input-sm" placeholder="${isCfg ? "Paste new key to replace..." : p.placeholder}" autocomplete="off" />
                </div>
                <div>
                  <label class="field-label">Free Model</label>
                  <select id="ai-model-${p.id}" class="input input-sm">
                    ${p.models.map((m) => `<option value="${escapeHtml(m)}" ${m === curModel ? "selected" : ""}>${escapeHtml(m)}</option>`).join("")}
                  </select>
                </div>
              </div>

              <div style="display:flex;align-items:center;gap:0.5rem;flex-wrap:wrap;">
                <button type="button" class="btn btn-primary btn-sm" data-ai-save="${p.id}">💾 Save Key &amp; Model</button>
                <button type="button" class="btn btn-outline btn-sm" data-ai-test="${p.id}">⚡ Test Connection</button>
                ${isCfg ? `<button type="button" class="btn btn-danger btn-sm" data-ai-clear="${p.id}">Clear Key</button>` : ""}
                <span id="ai-test-result-${p.id}" class="small" style="margin-left:0.4rem;"></span>
              </div>
            </div>
          `;
        })
        .join("")}
    </div>
  `;

  document.getElementById("btn-save-routing-mode")?.addEventListener("click", async () => {
    const ai_provider = document.getElementById("ai-routing-mode").value;
    try {
      const res = await apiRequest("/api/admin/settings", { method: "PATCH", body: { ai_provider } });
      showToast(`AI routing updated to ${ai_provider.toUpperCase()}`, "success");
      renderAiEngineTab(res.settings, currentUser, onSettingsUpdated);
    } catch (err) {
      showToast(err.message, "error");
    }
  });

  el.querySelectorAll("[data-ai-save]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const prov = btn.dataset.aiSave;
      const keyVal = document.getElementById(`ai-key-${prov}`)?.value.trim() || "";
      const mdlVal = document.getElementById(`ai-model-${prov}`)?.value.trim() || "";
      const payload = { [`${prov}_model`]: mdlVal };
      if (keyVal) payload[`${prov}_api_key`] = keyVal;
      try {
        const res = await apiRequest("/api/admin/settings", { method: "PATCH", body: payload });
        showToast(`${prov.toUpperCase()} configuration saved live!`, "success");
        renderAiEngineTab(res.settings, currentUser, onSettingsUpdated);
        if (onSettingsUpdated) onSettingsUpdated(res.settings);
      } catch (err) {
        showToast(err.message, "error");
      }
    });
  });

  el.querySelectorAll("[data-ai-test]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const prov = btn.dataset.aiTest;
      const outEl = document.getElementById(`ai-test-result-${prov}`);
      const keyVal = document.getElementById(`ai-key-${prov}`)?.value.trim() || "";
      const mdlVal = document.getElementById(`ai-model-${prov}`)?.value.trim() || "";
      btn.disabled = true;
      btn.textContent = "Testing...";
      outEl.textContent = "Probing live endpoint...";
      outEl.style.color = "var(--text-muted)";
      try {
        const res = await apiRequest("/api/admin/ai/test", {
          method: "POST",
          body: { provider: prov, api_key: keyVal, model: mdlVal },
        });
        outEl.textContent = `✓ ${res.message}`;
        outEl.style.color = "var(--emerald)";
        showToast(res.message, "success");
      } catch (err) {
        outEl.textContent = `✕ ${err.message}`;
        outEl.style.color = "var(--rose)";
        showToast(err.message, "error", 4500);
      } finally {
        btn.disabled = false;
        btn.textContent = "⚡ Test Connection";
      }
    });
  });

  el.querySelectorAll("[data-ai-clear]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const prov = btn.dataset.aiClear;
      if (!confirm(`Clear the stored ${prov.toUpperCase()} API key?`)) return;
      try {
        const res = await apiRequest("/api/admin/settings", {
          method: "PATCH",
          body: { [`clear_${prov}_key`]: true },
        });
        showToast(`${prov.toUpperCase()} key removed.`, "success");
        renderAiEngineTab(res.settings, currentUser, onSettingsUpdated);
      } catch (err) {
        showToast(err.message, "error");
      }
    });
  });
}

function renderSettingsTab(settings, currentUser, onSettingsUpdated) {
  const el = document.getElementById("admin-tab-settings");
  const isPrimaryAdmin = currentUser?.role === "admin";

  const statusLine = (prov) => {
    const ok = Boolean(settings[`${prov}_api_key_configured`]);
    return ok
      ? `<span class="pill pill-emerald">Active: ${escapeHtml(settings[`${prov}_api_key_masked`])}</span>`
      : `<span class="pill">Not configured</span>`;
  };

  el.innerHTML = `
    <form id="form-admin-settings" class="settings-card" style="max-width:780px;">
      <div class="setting-row">
        <div><strong>Application Name</strong><div class="small muted">Displayed in the top navigation bar.</div></div>
        <input id="set-app-name" class="input" style="max-width:260px;" value="${escapeHtml(settings.app_name || "EulerAI Math Tutor")}" />
      </div>
      <div class="setting-row">
        <div><strong>Auto-Approve Community Pictures</strong><div class="small muted">If disabled, new uploads go to Pending Moderation Queue first.</div></div>
        <select id="set-auto-approve" class="input" style="max-width:170px;">
          <option value="true" ${settings.community_auto_approve === "true" ? "selected" : ""}>Enabled</option>
          <option value="false" ${settings.community_auto_approve === "false" ? "selected" : ""}>Require Approval</option>
        </select>
      </div>
      <div class="setting-row">
        <div><strong>Allow New Registrations</strong><div class="small muted">Enable or pause Path A onboarding for new users.</div></div>
        <select id="set-allow-reg" class="input" style="max-width:170px;">
          <option value="true" ${settings.allow_new_registrations === "true" ? "selected" : ""}>Open</option>
          <option value="false" ${settings.allow_new_registrations === "false" ? "selected" : ""}>Paused</option>
        </select>
      </div>

      <div class="setting-row" style="align-items:flex-start;">
        <div>
          <strong>🤖 Active AI Tutor Provider</strong>
          <div class="small muted">Choose any of the 3 best 100% free AI providers, or keep Built-in Symbolic Fallback.</div>
        </div>
        <div style="display:grid;gap:0.45rem;width:270px;">
          <select id="set-ai-provider" class="input">
            <option value="auto" ${settings.ai_provider === "auto" ? "selected" : ""}>🔀 Auto-Rotate / Best Available (Recommended)</option>
            <option value="gemini" ${settings.ai_provider === "gemini" ? "selected" : ""}>1. Google Gemini Free API</option>
            <option value="groq" ${settings.ai_provider === "groq" ? "selected" : ""}>2. Groq Cloud Free API</option>
            <option value="openrouter" ${settings.ai_provider === "openrouter" ? "selected" : ""}>3. OpenRouter Free Models</option>
            <option value="builtin" ${settings.ai_provider === "builtin" ? "selected" : ""}>Built-in Symbolic Fallback (No Key)</option>
          </select>
          <input id="set-ai-model" class="input input-sm" list="free-model-presets" value="${escapeHtml(settings.ai_model || "gemini-2.5-flash")}" placeholder="Model ID" />
          <datalist id="free-model-presets">
            <option value="gemini-2.5-flash">Google Gemini 2.5 Flash (Free)</option>
            <option value="llama-3.3-70b-versatile">Groq Llama 3.3 70B (Free)</option>
            <option value="deepseek-r1-distill-llama-70b">Groq DeepSeek R1 70B (Free)</option>
            <option value="deepseek/deepseek-r1:free">OpenRouter DeepSeek R1 (Free)</option>
            <option value="qwen/qwen-2.5-math-72b-instruct">OpenRouter Qwen 2.5 Math 72B</option>
          </datalist>
        </div>
      </div>

      ${
        isPrimaryAdmin
          ? `<div style="border-top:1px dashed var(--border-strong);margin-top:0.5rem;padding-top:0.85rem;">
              <div style="font-weight:800;margin-bottom:0.35rem;">🔑 100% Free AI Provider API Keys (Primary Admin Only · Live Without Restart)</div>
              <p class="small muted" style="margin:0 0 0.75rem;">Paste any free key below and click Save — updates immediately with zero server restart.</p>

              <div class="setting-row" style="align-items:flex-start;">
                <div>
                  <strong>1. Google Gemini Free API</strong> ${statusLine("gemini")}
                  <div class="small muted">Model: <code>gemini-2.5-flash</code> · Also unlocks Photo/Canvas OCR &amp; Scanned PDFs.<br/>
                  <a href="https://aistudio.google.com/apikey" target="_blank" rel="noopener" style="color:var(--accent);font-weight:600;">→ Get 100% Free Key at Google AI Studio</a></div>
                </div>
                <div style="display:grid;gap:0.35rem;width:250px;">
                  <input id="set-gemini-key" type="password" class="input input-sm" placeholder="${settings.gemini_api_key_configured ? "Paste new key to replace..." : "Paste AIzaSy... key"}" autocomplete="off" />
                  ${settings.gemini_api_key_configured ? `<button type="button" class="btn btn-danger btn-sm" data-clear-provider="gemini">Clear Gemini Key</button>` : ""}
                </div>
              </div>

              <div class="setting-row" style="align-items:flex-start;">
                <div>
                  <strong>2. Groq Cloud Free API</strong> ${statusLine("groq")}
                  <div class="small muted">Models: <code>llama-3.3-70b-versatile</code> or <code>deepseek-r1-distill-llama-70b</code> (Ultra-fast).<br/>
                  <a href="https://console.groq.com/keys" target="_blank" rel="noopener" style="color:var(--accent);font-weight:600;">→ Get 100% Free Key at Groq Console</a></div>
                </div>
                <div style="display:grid;gap:0.35rem;width:250px;">
                  <input id="set-groq-key" type="password" class="input input-sm" placeholder="${settings.groq_api_key_configured ? "Paste new key to replace..." : "Paste gsk_... key"}" autocomplete="off" />
                  ${settings.groq_api_key_configured ? `<button type="button" class="btn btn-danger btn-sm" data-clear-provider="groq">Clear Groq Key</button>` : ""}
                </div>
              </div>

              <div class="setting-row" style="align-items:flex-start;">
                <div>
                  <strong>3. OpenRouter Free Models API</strong> ${statusLine("openrouter")}
                  <div class="small muted">Models: <code>deepseek/deepseek-r1:free</code> or <code>qwen/qwen-2.5-math-72b-instruct</code>.<br/>
                  <a href="https://openrouter.ai/keys" target="_blank" rel="noopener" style="color:var(--accent);font-weight:600;">→ Get 100% Free Key at OpenRouter</a></div>
                </div>
                <div style="display:grid;gap:0.35rem;width:250px;">
                  <input id="set-openrouter-key" type="password" class="input input-sm" placeholder="${settings.openrouter_api_key_configured ? "Paste new key to replace..." : "Paste sk-or-... key"}" autocomplete="off" />
                  ${settings.openrouter_api_key_configured ? `<button type="button" class="btn btn-danger btn-sm" data-clear-provider="openrouter">Clear OpenRouter Key</button>` : ""}
                </div>
              </div>
            </div>`
          : `<div class="setting-row">
              <div><strong>🔑 Free AI Provider Keys</strong><div class="small muted">Gemini: ${statusLine("gemini")} · Groq: ${statusLine("groq")} · OpenRouter: ${statusLine("openrouter")} (Primary Admin edits keys)</div></div>
            </div>`
      }

      <div class="setting-row">
        <div><strong>Announcement Banner</strong><div class="small muted">Optional global notice shown to all signed-in learners.</div></div>
        <input id="set-banner" class="input" style="max-width:280px;" placeholder="Leave blank to hide" value="${escapeHtml(settings.announcement_banner || "")}" />
      </div>
      <div style="margin-top:1rem;">
        <button type="submit" class="btn btn-primary">Save Application Settings</button>
      </div>
    </form>
  `;

  // Auto-fill recommended model when switching provider dropdown
  const provSel = document.getElementById("set-ai-provider");
  const modelInp = document.getElementById("set-ai-model");
  const defaultModels = {
    auto: "gemini-2.5-flash",
    gemini: "gemini-2.5-flash",
    groq: "llama-3.3-70b-versatile",
    openrouter: "deepseek/deepseek-r1:free",
    builtin: "euler-symbolic-v2",
  };
  provSel?.addEventListener("change", () => {
    if (defaultModels[provSel.value] && modelInp) modelInp.value = defaultModels[provSel.value];
  });

  el.querySelectorAll("[data-clear-provider]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const prov = btn.dataset.clearProvider;
      if (!confirm(`Clear the stored ${prov.toUpperCase()} API key?`)) return;
      try {
        const res = await apiRequest("/api/admin/settings", {
          method: "PATCH",
          body: { [`clear_${prov}_key`]: true },
        });
        showToast(`${prov.toUpperCase()} key cleared.`, "success");
        renderSettingsTab(res.settings, currentUser, onSettingsUpdated);
      } catch (err) {
        showToast(err.message, "error");
      }
    });
  });

  document.getElementById("form-admin-settings")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const payload = {
      app_name: document.getElementById("set-app-name").value.trim(),
      community_auto_approve: document.getElementById("set-auto-approve").value,
      allow_new_registrations: document.getElementById("set-allow-reg").value,
      ai_provider: document.getElementById("set-ai-provider").value,
      ai_model: document.getElementById("set-ai-model").value.trim(),
      announcement_banner: document.getElementById("set-banner").value.trim(),
    };
    if (isPrimaryAdmin) {
      const gKey = document.getElementById("set-gemini-key")?.value.trim();
      const qKey = document.getElementById("set-groq-key")?.value.trim();
      const oKey = document.getElementById("set-openrouter-key")?.value.trim();
      if (gKey) payload.gemini_api_key = gKey;
      if (qKey) payload.groq_api_key = qKey;
      if (oKey) payload.openrouter_api_key = oKey;
    }
    try {
      const res = await apiRequest("/api/admin/settings", { method: "PATCH", body: payload });
      showToast(res.message, "success");
      renderSettingsTab(res.settings, currentUser, onSettingsUpdated);
      if (onSettingsUpdated) onSettingsUpdated(res.settings);
    } catch (err) {
      showToast(err.message, "error");
    }
  });
}

async function renderLogsTab() {
  const el = document.getElementById("admin-tab-logs");
  const res = await apiRequest("/api/admin/audit-logs");
  el.innerHTML = `
    <div class="data-table-wrap">
      <table class="data-table">
        <thead><tr><th>Timestamp</th><th>Actor</th><th>Action</th><th>Target</th><th>Details</th></tr></thead>
        <tbody>
          ${res.logs
            .map(
              (l) => `
              <tr>
                <td class="small muted">${escapeHtml(formatTime(l.created_at))}</td>
                <td><strong>@${escapeHtml(l.actor_username)}</strong> <span class="role-badge role-${escapeHtml(l.actor_role)}">${escapeHtml(l.actor_role)}</span></td>
                <td><code>${escapeHtml(l.action)}</code></td>
                <td class="small muted">${escapeHtml(l.target_type)} #${escapeHtml(l.target_id)}</td>
                <td class="small">${escapeHtml(l.details)}</td>
              </tr>`
            )
            .join("")}
        </tbody>
      </table>
    </div>
  `;
}
