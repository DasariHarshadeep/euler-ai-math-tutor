/**
 * Authentication & Onboarding UI controller.
 * - Path A: Multi-step New User Registration (Email/Phone OTP -> Unique Username & Strong Password)
 * - Path B: Returning User / Another Device ("Login with Previous Account")
 * - Forgot Password Flow: Recovery via original linked Email (Gmail/Yahoo/Outlook) or Phone
 */
import { apiRequest, escapeHtml, setToken, showToast } from "./api.js";

let regState = {
  channelType: "email",
  contact: "",
  verificationToken: "",
};

let forgotState = {
  username: "",
  resetToken: "",
};

function showAuthPanel(panelName) {
  ["welcome", "register", "login", "forgot"].forEach((name) => {
    const el = document.getElementById(`auth-view-${name}`);
    if (el) el.classList.toggle("active", name === panelName);
  });
}

function setRegStep(stepNum) {
  document.getElementById("form-reg-step1").classList.toggle("hidden", stepNum !== 1);
  document.getElementById("form-reg-step2").classList.toggle("hidden", stepNum !== 2);
  document.getElementById("form-reg-step3").classList.toggle("hidden", stepNum !== 3);
  document.querySelectorAll("#reg-stepper .step-dot").forEach((dot) => {
    const s = Number(dot.dataset.step);
    dot.classList.toggle("active", s === stepNum);
    dot.classList.toggle("done", s < stepNum);
  });
}

function showError(id, msg) {
  const el = document.getElementById(id);
  if (!el) return;
  if (!msg) {
    el.classList.add("hidden");
    el.textContent = "";
  } else {
    el.textContent = msg;
    el.classList.remove("hidden");
  }
}

function evaluatePasswordStrength(pw) {
  let score = 0;
  if (pw.length >= 8) score++;
  if (/[A-Z]/.test(pw)) score++;
  if (/[a-z]/.test(pw)) score++;
  if (/\d/.test(pw)) score++;
  if (/[^A-Za-z0-9]/.test(pw)) score++;
  const pct = (score / 5) * 100;
  const color = score <= 2 ? "#e11d48" : score <= 4 ? "#d97706" : "#059669";
  const label =
    score === 5
      ? "Strong password ✓"
      : "Include 8+ chars, uppercase, lowercase, number, and symbol (!@#$).";
  return { pct, color, label };
}

export function initAuth(onAuthenticated) {
  // Entry path buttons on Welcome screen
  document.getElementById("btn-path-new")?.addEventListener("click", () => {
    setRegStep(1);
    showAuthPanel("register");
  });
  document.getElementById("btn-path-returning")?.addEventListener("click", () => {
    showAuthPanel("login");
    document.getElementById("login-username")?.focus();
  });

  // Back / switch links
  document.querySelectorAll("[data-auth-goto]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const target = btn.dataset.authGoto;
      if (target === "register") setRegStep(1);
      if (target === "forgot") {
        document.getElementById("form-forgot-step1").classList.remove("hidden");
        document.getElementById("form-forgot-step2").classList.add("hidden");
        showError("forgot-step1-error", "");
        showError("forgot-step2-error", "");
      }
      showAuthPanel(target);
    });
  });

  // Path A: Channel toggle (Email vs Phone)
  document.querySelectorAll(".channel-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      const ch = btn.dataset.channel;
      regState.channelType = ch;
      document.querySelectorAll(".channel-btn").forEach((b) => b.classList.toggle("active", b === btn));
      const inp = document.getElementById("reg-contact-input");
      const lbl = document.getElementById("reg-contact-label");
      const hint = document.getElementById("reg-contact-hint");
      if (ch === "email") {
        lbl.textContent = "Email Address";
        inp.type = "email";
        inp.placeholder = "you@gmail.com";
        hint.textContent = "Supports Gmail, Yahoo, Outlook, iCloud, Proton, or any valid email.";
      } else {
        lbl.textContent = "Phone Number";
        inp.type = "tel";
        inp.placeholder = "+1 555-234-5678";
        hint.textContent = "Include country code (e.g., +1 for US/Canada, +44 for UK, +91 for India).";
      }
      inp.value = "";
      showError("reg-step1-error", "");
    });
  });

  // Path A Step 1: Send OTP
  document.getElementById("form-reg-step1")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    showError("reg-step1-error", "");
    const contact = document.getElementById("reg-contact-input").value.trim();
    try {
      const res = await apiRequest("/api/auth/register/start", {
        method: "POST",
        body: { channel_type: regState.channelType, contact },
      });
      regState.contact = contact;
      const banner = document.getElementById("reg-otp-banner");
      const code = res.demo_delivery?.otp_code || "";
      banner.innerHTML = `
        <strong>${escapeHtml(res.message)}</strong><br/>
        <span>Inbox Preview (${escapeHtml(res.provider_label)}): Click code to auto-fill:</span>
        <span class="otp-code-pill" id="demo-reg-otp-pill" title="Click to fill">${escapeHtml(code)}</span>
      `;
      banner.classList.remove("hidden");
      document.getElementById("demo-reg-otp-pill")?.addEventListener("click", () => {
        document.getElementById("reg-otp-input").value = code;
      });
      document.getElementById("reg-otp-input").value = "";
      setRegStep(2);
      showToast("Verification code sent!", "success");
    } catch (err) {
      showError("reg-step1-error", err.message);
    }
  });

  document.getElementById("btn-reg-resend")?.addEventListener("click", () => {
    setRegStep(1);
    showError("reg-step2-error", "");
  });

  // Path A Step 2: Verify OTP
  document.getElementById("form-reg-step2")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    showError("reg-step2-error", "");
    const otp = document.getElementById("reg-otp-input").value.trim();
    try {
      const res = await apiRequest("/api/auth/register/verify", {
        method: "POST",
        body: { channel_type: regState.channelType, contact: regState.contact, otp },
      });
      regState.verificationToken = res.verification_token;
      document.getElementById("reg-verified-pill").textContent = `✓ Verified ${res.provider_label}: ${res.masked_contact}`;
      setRegStep(3);
      document.getElementById("reg-username-input")?.focus();
      showToast("Contact verified! Choose your username and password.", "success");
    } catch (err) {
      showError("reg-step2-error", err.message);
    }
  });

  // Live username availability check
  let userCheckTimer = null;
  document.getElementById("reg-username-input")?.addEventListener("input", (e) => {
    clearTimeout(userCheckTimer);
    const val = e.target.value.trim();
    const st = document.getElementById("reg-username-status");
    if (!val) {
      st.textContent = "";
      st.className = "field-status";
      return;
    }
    userCheckTimer = setTimeout(async () => {
      try {
        const res = await apiRequest(`/api/auth/check-username?username=${encodeURIComponent(val)}`);
        st.textContent = res.message;
        st.className = `field-status ${res.available ? "ok" : "bad"}`;
      } catch {
        st.textContent = "";
      }
    }, 260);
  });

  // Live password strength bar
  document.getElementById("reg-password-input")?.addEventListener("input", (e) => {
    const { pct, color, label } = evaluatePasswordStrength(e.target.value);
    const bar = document.getElementById("reg-strength-bar");
    const lbl = document.getElementById("reg-strength-label");
    if (bar) {
      bar.style.width = `${pct}%`;
      bar.style.background = color;
    }
    if (lbl) lbl.textContent = label;
  });

  // Path A Step 3: Complete Account Setup
  document.getElementById("form-reg-step3")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    showError("reg-step3-error", "");
    const username = document.getElementById("reg-username-input").value.trim();
    const display_name = document.getElementById("reg-displayname-input").value.trim();
    const password = document.getElementById("reg-password-input").value;
    try {
      const res = await apiRequest("/api/auth/register/complete", {
        method: "POST",
        body: {
          verification_token: regState.verificationToken,
          username,
          display_name,
          password,
        },
      });
      setToken(res.token);
      showToast(`Welcome, @${res.user.username}!`, "success");
      onAuthenticated(res.user);
    } catch (err) {
      showError("reg-step3-error", err.message);
    }
  });

  // Path B: Returning User Login (Username + Password only)
  document.getElementById("form-login")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    showError("login-error", "");
    const username = document.getElementById("login-username").value.trim();
    const password = document.getElementById("login-password").value;
    try {
      const res = await apiRequest("/api/auth/login", {
        method: "POST",
        body: { username, password },
      });
      setToken(res.token);
      showToast(`Welcome back, @${res.user.username}!`, "success");
      onAuthenticated(res.user);
    } catch (err) {
      showError("login-error", err.message);
    }
  });

  // Forgot Password Step 1: Lookup original linked Gmail/Yahoo/Outlook or Phone
  document.getElementById("form-forgot-step1")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    showError("forgot-step1-error", "");
    const username = document.getElementById("forgot-username").value.trim();
    try {
      const res = await apiRequest("/api/auth/forgot-password/start", {
        method: "POST",
        body: { username },
      });
      forgotState.username = res.username;
      forgotState.resetToken = res.demo_delivery?.reset_token || "";
      const otp = res.demo_delivery?.otp_code || "";
      const banner = document.getElementById("forgot-channel-banner");
      banner.innerHTML = `
        <strong>Recovery Channel Located: ${escapeHtml(res.provider_label)}</strong><br/>
        <span>Sent reset OTP &amp; link to <strong>${escapeHtml(res.masked_contact)}</strong></span><br/>
        <span>Click OTP to auto-fill:</span>
        <span class="otp-code-pill" id="demo-forgot-otp-pill">${escapeHtml(otp)}</span>
      `;
      document.getElementById("demo-forgot-otp-pill")?.addEventListener("click", () => {
        document.getElementById("forgot-otp").value = otp;
      });
      document.getElementById("form-forgot-step1").classList.add("hidden");
      document.getElementById("form-forgot-step2").classList.remove("hidden");
      showToast(`Reset code sent to ${res.provider_label} (${res.masked_contact})`, "success");
    } catch (err) {
      showError("forgot-step1-error", err.message);
    }
  });

  // Forgot Password Step 2: Reset Password
  document.getElementById("form-forgot-step2")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    showError("forgot-step2-error", "");
    const otp = document.getElementById("forgot-otp").value.trim();
    const new_password = document.getElementById("forgot-new-password").value;
    try {
      const res = await apiRequest("/api/auth/forgot-password/reset", {
        method: "POST",
        body: {
          username: forgotState.username,
          otp,
          new_password,
        },
      });
      showToast(res.message, "success", 4500);
      document.getElementById("login-username").value = forgotState.username;
      document.getElementById("login-password").value = "";
      showAuthPanel("login");
    } catch (err) {
      showError("forgot-step2-error", err.message);
    }
  });
}
