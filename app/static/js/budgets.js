"use strict";
async function load() {
  let b; try { b = await api("/api/budget"); } catch (e) { return fail(e); }
  $("#period").textContent = `${b.period_start} → ${b.period_end}`;
  const rows = [];
  if (b.total_limit) rows.push(`<div class="mb-3"><div class="d-flex justify-content-between"><strong>Overall</strong><span>${rm(b.spent)} / ${rm(b.total_limit)} · ${b.utilisation_pct}% · ${b.remaining >= 0 ? rm(b.remaining) + " left" : rm(-b.remaining) + " over"}</span></div>${bar(b.utilisation_pct, b.utilisation_pct >= 100 ? "over" : b.utilisation_pct >= 80 ? "warning" : "ok")}</div>`);
  b.categories.forEach(c => rows.push(`<div class="mb-3"><div class="d-flex justify-content-between"><strong>${esc(c.category)}</strong><span class="${c.state === "over" ? "text-bad" : ""}">${rm(c.spent)} / ${rm(c.limit)} · ${c.pct}% · ${c.remaining >= 0 ? rm(c.remaining) + " left" : rm(-c.remaining) + " over"} ${c.state === "over" ? "🚨 over" : c.state === "warning" ? "⚠️" : ""}</span></div>${bar(c.pct, c.state)}</div>`));
  $("#status").innerHTML = rows.join("") || '<div class="text-muted">No limits set for this period yet.</div>';
  $("#total").value = b.total_limit ?? "";
  const lim = Object.fromEntries(b.categories.map(c => [c.category, c.limit]));
  $("#cats").innerHTML = CATS.map(c => `<div class="input-group input-group-sm mb-1"><span class="input-group-text" style="width:110px">${c}</span><input class="form-control" data-c="${c}" type="number" step="0.01" min="0" value="${lim[c] ?? ""}"></div>`).join("");
}
$("#form").addEventListener("submit", async e => {
  e.preventDefault();
  const categories = {}; $$("[data-c]").forEach(i => { if (i.value) categories[i.dataset.c] = i.value; });
  try { await api("/api/budget", { method: "PUT", body: { total_limit: $("#total").value, categories } }); toast("Budget saved"); load(); } catch (x) { fail(x); }
});
load();
