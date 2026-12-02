/**
 * Community Solution Sharing ("+" Add Picture via Camera or File Upload)
 * + Community Contributed Solutions gallery, upvotes, flagging & lightbox.
 */
import { apiRequest, escapeHtml, formatTime, showToast } from "./api.js";

let pendingImageDataUrl = "";
let uploadContextThreadId = null;
let onUploadSuccessCallback = null;

export function openUploadModal({ problemText = "", topic = "Algebra", threadId = null } = {}) {
  uploadContextThreadId = threadId;
  pendingImageDataUrl = "";
  document.getElementById("upload-problem-input").value = problemText;
  const topicSel = document.getElementById("upload-topic-input");
  if (topicSel) {
    const matchOpt = Array.from(topicSel.options).find((o) =>
      topic.toLowerCase().includes(o.value.toLowerCase()) || o.value.toLowerCase().includes(topic.toLowerCase())
    );
    topicSel.value = matchOpt ? matchOpt.value : "General Mathematics";
  }
  document.getElementById("upload-tags-input").value = "";
  document.getElementById("upload-caption-input").value = "";
  document.getElementById("upload-preview-wrap").classList.add("hidden");
  document.getElementById("upload-error").classList.add("hidden");
  document.getElementById("upload-camera-input").value = "";
  document.getElementById("upload-file-input").value = "";
  document.getElementById("upload-modal").classList.remove("hidden");
}

export function openLightbox(sol) {
  document.getElementById("lightbox-title").textContent = sol.problem_text;
  document.getElementById("lightbox-subtitle").textContent = `Contributed by @${sol.author?.username || sol.author_username || "student"} · ${sol.topic} · ${formatTime(sol.created_at)}`;
  document.getElementById("lightbox-img").src = sol.image_url;
  document.getElementById("lightbox-caption").textContent = sol.caption || "";
  document.getElementById("lightbox-modal").classList.remove("hidden");
}

export function renderCommunityCards(containerEl, solutions, currentUser, { onChanged } = {}) {
  if (!containerEl) return;
  if (!solutions || solutions.length === 0) {
    containerEl.innerHTML = `
      <div class="empty-mini" style="grid-column:1/-1;padding:1.25rem;text-align:center;border:1px dashed var(--border-strong);border-radius:12px;">
        No community answer photos shared for this question yet. Click <strong>➕ Upload Your Answer Photo (Contribute to Community)</strong> at the bottom of the solved Answer Card above to share yours!
      </div>
    `;
    return;
  }

  containerEl.innerHTML = "";
  solutions.forEach((sol) => {
    const card = document.createElement("article");
    card.className = "community-card";
    const matchLabel =
      sol.match_type === "exact"
        ? "Exact Match"
        : sol.match_type === "close"
        ? "Close Match"
        : sol.moderation_status === "pending"
        ? "Pending Review"
        : sol.topic;

    const canDelete = currentUser && (currentUser.id === sol.author?.id || ["admin", "sub_admin"].includes(currentUser.role));
    const isStaff = currentUser && ["admin", "sub_admin"].includes(currentUser.role);

    card.innerHTML = `
      <div class="comm-img-wrap" data-zoom="1">
        <img src="${escapeHtml(sol.image_url)}" alt="Community solution for ${escapeHtml(sol.problem_text)}" loading="lazy" />
        <span class="comm-match-badge">${escapeHtml(matchLabel)}</span>
        ${sol.is_verified_solution ? `<span class="comm-verified-badge">✓ Verified by Admin</span>` : ""}
      </div>
      <div class="comm-body">
        <div class="comm-problem">${escapeHtml(sol.problem_text)}</div>
        <div class="comm-caption">${escapeHtml(sol.caption || "Handwritten / worked solution")}</div>
        <div class="comm-footer">
          <span class="muted">@${escapeHtml(sol.author?.username || "member")}</span>
          <div class="comm-actions">
            <button type="button" class="upvote-btn ${sol.user_upvoted ? "active" : ""}" data-upvote="${sol.id}" title="Upvote helpful solution">
              ▲ <span>${sol.upvotes}</span>
            </button>
            ${
              isStaff
                ? `<button type="button" class="btn ${sol.is_verified_solution ? "btn-success" : "btn-outline"} btn-sm" data-verify="${sol.id}" data-verified="${sol.is_verified_solution ? "1" : "0"}" title="Toggle Admin/Sub-Admin Verified Solution badge">✓</button>`
                : ""
            }
            <button type="button" class="btn btn-ghost btn-sm" data-flag="${sol.id}" title="Flag for moderation">⚑</button>
            ${canDelete ? `<button type="button" class="btn btn-ghost btn-sm" data-del="${sol.id}" title="Delete">🗑</button>` : ""}
          </div>
        </div>
      </div>
    `;

    card.querySelector("[data-zoom]")?.addEventListener("click", () => openLightbox(sol));

    card.querySelector("[data-verify]")?.addEventListener("click", async (e) => {
      const btn = e.currentTarget;
      const currently = btn.dataset.verified === "1";
      try {
        const res = await apiRequest(`/api/admin/moderation/${sol.id}/verify`, {
          method: "PATCH",
          body: { verified: !currently },
        });
        showToast(res.message, "success");
        if (onChanged) onChanged();
      } catch (err) {
        showToast(err.message, "error");
      }
    });

    card.querySelector("[data-upvote]")?.addEventListener("click", async (e) => {
      const btn = e.currentTarget;
      try {
        const res = await apiRequest(`/api/community/solutions/${sol.id}/upvote`, { method: "POST" });
        btn.classList.toggle("active", res.user_upvoted);
        btn.querySelector("span").textContent = String(res.upvotes);
      } catch (err) {
        showToast(err.message, "error");
      }
    });

    card.querySelector("[data-flag]")?.addEventListener("click", async () => {
      const reason = prompt("Reason for flagging this image for Admin/Sub-Admin review:", "Incorrect or unclear solution");
      if (!reason) return;
      try {
        await apiRequest(`/api/community/solutions/${sol.id}/flag`, { method: "POST", body: { reason } });
        showToast("Flagged for Admin/Sub-Admin moderation.", "success");
        if (onChanged) onChanged();
      } catch (err) {
        showToast(err.message, "error");
      }
    });

    card.querySelector("[data-del]")?.addEventListener("click", async () => {
      if (!confirm("Delete this community solution picture?")) return;
      try {
        await apiRequest(`/api/community/solutions/${sol.id}`, { method: "DELETE" });
        showToast("Solution picture deleted.", "success");
        if (onChanged) onChanged();
      } catch (err) {
        showToast(err.message, "error");
      }
    });

    containerEl.appendChild(card);
  });
}

export async function loadCommunityRepository(currentUser) {
  const q = document.getElementById("community-search")?.value.trim() || "";
  const topic = document.getElementById("community-topic-filter")?.value || "all";
  const params = new URLSearchParams();
  if (q) params.set("q", q);
  if (topic && topic !== "all") params.set("topic", topic);

  try {
    const res = await apiRequest(`/api/community/solutions?${params.toString()}`);
    renderCommunityCards(
      document.getElementById("community-repo-grid"),
      res.solutions,
      currentUser,
      { onChanged: () => loadCommunityRepository(currentUser) }
    );
  } catch (err) {
    showToast(err.message, "error");
  }
}

export function initCommunityHandlers(getCurrentUser, onUploaded) {
  onUploadSuccessCallback = onUploaded;

  const handleFileSelected = (file) => {
    if (!file) return;
    if (file.size > 8 * 1024 * 1024) {
      const err = document.getElementById("upload-error");
      err.textContent = "Image exceeds 8 MB limit. Please choose a smaller photo.";
      err.classList.remove("hidden");
      return;
    }
    const reader = new FileReader();
    reader.onload = () => {
      pendingImageDataUrl = reader.result;
      document.getElementById("upload-preview-img").src = pendingImageDataUrl;
      document.getElementById("upload-preview-wrap").classList.remove("hidden");
      document.getElementById("upload-error").classList.add("hidden");
    };
    reader.readAsDataURL(file);
  };

  document.getElementById("upload-camera-input")?.addEventListener("change", (e) => handleFileSelected(e.target.files?.[0]));
  document.getElementById("upload-file-input")?.addEventListener("change", (e) => handleFileSelected(e.target.files?.[0]));

  document.getElementById("btn-clear-upload-img")?.addEventListener("click", () => {
    pendingImageDataUrl = "";
    document.getElementById("upload-preview-wrap").classList.add("hidden");
    document.getElementById("upload-camera-input").value = "";
    document.getElementById("upload-file-input").value = "";
  });

  document.getElementById("form-upload-solution")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const errEl = document.getElementById("upload-error");
    errEl.classList.add("hidden");

    if (!pendingImageDataUrl) {
      errEl.textContent = "Please take a photo or select an image file of your solution.";
      errEl.classList.remove("hidden");
      return;
    }

    const payload = {
      problem_text: document.getElementById("upload-problem-input").value.trim(),
      topic: document.getElementById("upload-topic-input").value,
      tags: document.getElementById("upload-tags-input").value.trim(),
      caption: document.getElementById("upload-caption-input").value.trim(),
      thread_id: uploadContextThreadId,
      image_data: pendingImageDataUrl,
    };

    try {
      const res = await apiRequest("/api/community/solutions", { method: "POST", body: payload });
      document.getElementById("upload-modal").classList.add("hidden");
      showToast(res.message, "success", 4000);
      if (onUploadSuccessCallback) onUploadSuccessCallback(res.solution);
    } catch (err) {
      errEl.textContent = err.message;
      errEl.classList.remove("hidden");
    }
  });

  // Community repo search & filter
  let searchTimer = null;
  document.getElementById("community-search")?.addEventListener("input", () => {
    clearTimeout(searchTimer);
    searchTimer = setTimeout(() => loadCommunityRepository(getCurrentUser()), 240);
  });
  document.getElementById("community-topic-filter")?.addEventListener("change", () => {
    loadCommunityRepository(getCurrentUser());
  });
  document.getElementById("btn-community-upload")?.addEventListener("click", () => {
    openUploadModal({});
  });
}
