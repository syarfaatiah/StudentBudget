"use strict";
async function load() {
  const p = await api("/api/profile"), f = $("#form");
  for (const el of f.elements) {
    if (!el.name) continue;
    if (el.type === "checkbox") el.checked = !!p[el.name]; else el.value = p[el.name] ?? "";
  }
  $("#tg").innerHTML = !p.telegram_bot_configured ? '<div class="small text-muted">The Telegram bot is not configured on this server (admin: set TELEGRAM_BOT_TOKEN, see README). Alerts still appear in Notifications.</div>'
    : p.telegram_linked ? '<div class="text-ok small mb-2">✅ Telegram is linked.</div><button class="btn btn-sm btn-outline-primary" id="ttest">Send test message</button> <button class="btn btn-sm btn-light" id="tunlink">Unlink / new code</button>'
      : `<div class="small mb-2">1. Open the StudentBudget bot in Telegram.<br>2. Send: <code>/start ${esc(p.telegram_link_code)}</code></div><button class="btn btn-sm btn-light" id="tunlink">New code</button>`;
  const t = $("#ttest"); if (t) t.onclick = async () => { try { await api("/api/profile/telegram-test", { method: "POST" }); toast("Test message sent"); } catch (e) { fail(e); } };
  const u = $("#tunlink"); if (u) u.onclick = async () => { await api("/api/profile/telegram-code", { method: "POST" }); load(); };
}
$("#form").addEventListener("submit", async e => {
  e.preventDefault();
  const body = {};
  for (const el of e.target.elements) { if (!el.name) continue; body[el.name] = el.type === "checkbox" ? el.checked : el.value; }
  try { await api("/api/profile", { method: "PUT", body }); toast("Settings saved"); load(); } catch (x) { fail(x); }
});
async function rems() {
  const r = await api("/api/reminders");
  $("#rems").innerHTML = r.items.map(x => `<div class="d-flex justify-content-between small border-top py-1"><span>⏰ ${esc(x.title)} · ${x.due_date}${x.amount ? " · " + rm(x.amount) : ""}</span><button class="btn btn-sm btn-light" data-id="${x.id}">✕</button></div>`).join("") || '<div class="small text-muted">No reminders.</div>';
  $$("#rems button").forEach(b => b.onclick = async () => { try { await api("/api/reminders/" + b.dataset.id, { method: "DELETE" }); rems(); } catch (e) { fail(e); } });
}
$("#rem").addEventListener("submit", async e => { e.preventDefault(); try { await api("/api/reminders", { method: "POST", body: Object.fromEntries(new FormData(e.target)) }); e.target.reset(); rems(); } catch (x) { fail(x); } });
if (new URLSearchParams(location.search).get("welcome")) toast("Welcome! Start by setting your monthly allowance.");
load(); rems();
