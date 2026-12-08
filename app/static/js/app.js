"use strict";
const CSRF = document.querySelector('meta[name="csrf-token"]').content;
const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => [...r.querySelectorAll(s)];
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const rm = x => (x == null ? "–" : (x < 0 ? "-RM" : "RM") + Math.abs(x).toLocaleString("en-MY", { minimumFractionDigits: 2, maximumFractionDigits: 2 }));
const CATS = ["food", "transport", "study", "utilities", "entertainment", "shopping", "health", "rent", "saving", "other"];
const catOptions = (sel) => CATS.map(c => `<option value="${c}" ${c === sel ? "selected" : ""}>${c}</option>`).join("");

async function api(path, opts = {}) {
  const o = { method: opts.method || "GET", headers: { "X-CSRF-Token": CSRF }, credentials: "same-origin" };
  if (opts.body instanceof FormData) o.body = opts.body;
  else if (opts.body !== undefined) { o.headers["Content-Type"] = "application/json"; o.body = JSON.stringify(opts.body); }
  const r = await fetch(path, o);
  let data = null;
  try { data = await r.json(); } catch (e) { /* not json */ }
  if (r.status === 401) { location.href = "/login"; throw new Error("Please log in."); }
  if (!r.ok) throw new Error((data && data.error) || `Request failed (${r.status})`);
  return data;
}

function toast(msg, kind = "success") {
  const el = document.createElement("div");
  el.className = `toast align-items-center text-bg-${kind} border-0`;
  el.innerHTML = `<div class="d-flex"><div class="toast-body">${esc(msg)}</div><button class="btn-close btn-close-white me-2 m-auto" data-bs-dismiss="toast"></button></div>`;
  $("#toasts").appendChild(el);
  const t = new bootstrap.Toast(el, { delay: 5000 }); t.show();
  el.addEventListener("hidden.bs.toast", () => el.remove());
}
const fail = e => toast(e.message || String(e), "danger");

const charts = {};
function chart(id, cfg) {
  const el = document.getElementById(id); if (!el) return;
  if (charts[id]) charts[id].destroy();
  cfg.options = Object.assign({ responsive: true, maintainAspectRatio: false }, cfg.options || {});
  charts[id] = new Chart(el, cfg);
}
const PALETTE = ["#0f9d58", "#f59f00", "#e8590c", "#1c7ed6", "#7048e8", "#0c8599", "#c2255c", "#868e96", "#5c940d", "#364fc7"];

function bar(pct, state) {
  const cls = state === "over" ? "pb-over" : state === "warning" ? "pb-warn" : "pb-ok";
  return `<div class="progress"><div class="progress-bar ${cls}" style="width:${Math.min(pct, 100)}%"></div></div>`;
}

(async function nav() {
  const lo = $("#logout");
  if (lo) lo.addEventListener("click", async () => { await api("/api/auth/logout", { method: "POST" }); location.href = "/login"; });
  const u = $("#unread");
  if (u || $("[data-hello]")) {
    try {
      const m = await api("/api/me");
      if (u && m.unread > 0) { u.textContent = m.unread; u.classList.remove("d-none"); }
      const nm = (m.display_name || m.username || "").split(" ")[0];
      if (nm) $$("[data-hello]").forEach(e => { e.textContent = nm.charAt(0).toUpperCase() + nm.slice(1); });
    } catch (e) { }
  }
})();
