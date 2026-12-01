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
                      ${item.is_verified_solution ? `<span class="comm-verified-badge">✓ Verified Solution</span>` : ""}
                    </div>
                    <div class="comm-body">
                      <div style="display:flex;justify-content:space-between;align-items:center;">
                        <span class="pill ${pillCls}">${escapeHtml(item.moderation_status)}</span>
                        <span class="small muted">@${escapeHtml(item.author_username)}</span>
                      </div>
                      <div class="comm-problem">${escapeHtml(item.problem_text)}</div>
                      <div class="comm-caption">${escapeHtml(item.caption || "")}${item.moderation_note ? `<br/><strong>Note:</strong> ${escapeHtml(item.moderation_note)}` : ""}</div>
                      <div class="table-actions" style="padding-top:0.5rem;border-top:1px solid var(--border);">
                        <button class="btn ${item.is_verified_solution ? "btn-success" : "btn-outline"} btn-sm" data-mod-verify="${item.id}" data-verified="${item.is_verified_solution ? "1" : "0"}">${item.is_verified_solution ? "✓ Verified" : "✓ Verify Solution"}</button>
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

function renderSettingsTab(settings, currentUser, onSettingsUpdated) {
  const el = document.getElementById("admin-tab-settings");
  const isPrimaryAdmin = currentUser?.role === "admin";
  const gemConfigured = Boolean(settings.gemini_api_key_configured);
  const gemStatusText = gemConfigured
    ? `Active (${settings.gemini_api_key_masked} via ${settings.gemini_api_key_source})`
    : "Not configured (using built-in Symbolic + Zero-Prior-Knowledge Engine)";

  el.innerHTML = `
    <form id="form-admin-settings" class="settings-card">
      <div class="setting-row">
        <div><strong>Application Name</strong><div class="small muted">Displayed in the top navigation bar.</div></div>
        <input id="set-app-name" class="input" style="max-width:260px;" value="${escapeHtml(settings.app_name || "EulerAI Math Tutor")}" />
      </div>
      <div class="setting-row">
        <div><strong>Auto-Approve Community Pictures</strong><div class="small muted">If disabled, new user uploads go to Pending Moderation Queue first.</div></div>
        <select id="set-auto-approve" class="input" style="max-width:160px;">
          <option value="true" ${settings.community_auto_approve === "true" ? "selected" : ""}>Enabled</option>
          <option value="false" ${settings.community_auto_approve === "false" ? "selected" : ""}>Require Approval</option>
        </select>
      </div>
      <div class="setting-row">
        <div><strong>Allow New Registrations</strong><div class="small muted">Enable or pause Path A onboarding for new users.</div></div>
        <select id="set-allow-reg" class="input" style="max-width:160px;">
          <option value="true" ${settings.allow_new_registrations === "true" ? "selected" : ""}>Open</option>
          <option value="false" ${settings.allow_new_registrations === "false" ? "selected" : ""}>Paused</option>
        </select>
      </div>
      <div class="setting-row">
        <div><strong>AI Tutor Engine</strong><div class="small muted">Built-in Symbolic Engine works offline; Gemini adds live AI tutoring, PDF Vision &amp; Photo OCR.</div></div>
        <select id="set-ai-provider" class="input" style="max-width:190px;">
          <option value="builtin" ${settings.ai_provider === "builtin" ? "selected" : ""}>Built-in Symbolic AI</option>
          <option value="gemini" ${settings.ai_provider === "gemini" ? "selected" : ""}>Gemini API + Fallback</option>
          <option value="openai" ${settings.ai_provider === "openai" ? "selected" : ""}>OpenAI API + Fallback</option>
        </select>
      </div>
      <div class="setting-row">
        <div><strong>Gemini Model</strong><div class="small muted">Used when Gemini API Key is active.</div></div>
        <input id="set-ai-model" class="input" style="max-width:220px;" value="${escapeHtml(settings.ai_model || "gemini-2.0-flash")}" />
      </div>
      ${
        isPrimaryAdmin
          ? `<div class="setting-row" style="align-items:flex-start;">
              <div>
                <strong>🔑 Live GEMINI_API_KEY (Primary Admin Only)</strong>
                <div class="small muted">Paste or update your Gemini API key live — takes effect immediately without restarting the server.<br/>Status: <strong>${escapeHtml(gemStatusText)}</strong></div>
              </div>
              <div style="display:grid;gap:0.4rem;width:260px;">
                <input id="set-gemini-key" type="password" class="input" placeholder="${gemConfigured ? "Paste new key to replace..." : "Paste AIzaSy... key"}" autocomplete="off" />
                ${gemConfigured ? `<button type="button" id="btn-clear-gemini-key" class="btn btn-danger btn-sm">Clear Stored Key</button>` : ""}
              </div>
            </div>`
          : `<div class="setting-row">
              <div><strong>🔑 GEMINI_API_KEY Status</strong><div class="small muted">${escapeHtml(gemStatusText)} (Only Primary Admin can edit)</div></div>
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

  document.getElementById("btn-clear-gemini-key")?.addEventListener("click", async () => {
    if (!confirm("Remove the stored GEMINI_API_KEY and revert to built-in symbolic mode?")) return;
    try {
      const res = await apiRequest("/api/admin/settings", {
        method: "PATCH",
        body: { clear_gemini_key: true, ai_provider: "builtin" },
      });
      showToast("Gemini API key cleared.", "success");
      renderSettingsTab(res.settings, currentUser, onSettingsUpdated);
    } catch (err) {
      showToast(err.message, "error");
    }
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
    const gemInput = document.getElementById("set-gemini-key");
    if (isPrimaryAdmin && gemInput && gemInput.value.trim()) {
      payload.gemini_api_key = gemInput.value.trim();
    }
    try {
      const res = await apiRequest("/api/admin/settings", {
        method: "PATCH",
        body: payload,
      });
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
