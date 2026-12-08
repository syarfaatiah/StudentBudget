"use strict";
async function load() {
  const r = await api("/api/notifications");
  $("#list").innerHTML = r.items.map(n => `<div class="border-bottom py-2 ${n.read_at ? "opacity-75" : ""}"><div class="d-flex justify-content-between"><strong>${n.read_at ? "" : "● "}${esc(n.title)}</strong><span class="small text-muted">${esc((n.created_at || "").replace("T", " ").slice(0, 16))}</span></div><div class="small">${esc(n.body)}</div><div class="small text-muted">${esc(n.type)} · Telegram: ${esc(n.telegram_status)}</div></div>`).join("") || '<div class="text-muted">No notifications yet. Budget alerts, low-balance warnings and daily summaries will appear here.</div>';
}
$("#readall").onclick = async () => { try { await api("/api/notifications/read", { method: "POST", body: {} }); load(); const u = $("#unread"); if (u) u.classList.add("d-none"); } catch (e) { fail(e); } };
load();
