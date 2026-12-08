"use strict";
(async () => {
  let d; try { d = await api("/api/dashboard"); } catch (e) { return fail(e); }
  if (!d.has_data) $("#empty").classList.remove("d-none");
  const b = d.burn, bud = d.budget;
  const st = { over: ["Spending too fast", "text-bad"], under: ["Spending slowly", "text-ok"], on_track: ["On track", "text-ok"], out_of_budget: ["Out of money", "text-bad"], no_data: ["No data yet", ""] }[b.status];
  const risk = d.forecast.enough_data ? `<span class="risk-${d.risk}">${{low:"Looks safe",medium:"Be careful",high:"Money may run out"}[d.risk] || ""}</span>` : `<span class="text-muted small">Add 3 days of spending to see this</span>`;
  const k = (label, val, sub, cls = "") => `<div class="col-6 col-lg-3"><div class="card p-3 h-100"><div class="kpi-label">${label}</div><div class="kpi ${cls}">${val}</div><div class="small text-muted">${sub}</div></div></div>`;
  $("#kpis").innerHTML =
    k("Balance", rm(b.balance), `${b.days_remaining} day(s) until next allowance`, b.balance < 0 ? "text-bad" : "") +
    k("Safe to spend today", rm(b.safe_daily_limit), `Left today: ${rm(b.left_today)}`) +
    k("Daily average", rm(b.avg_daily_spending), `<span class="${st[1]}">${st[0]}</span>${b.difference_per_day != null ? ` (${b.difference_per_day >= 0 ? "+" : ""}${rm(b.difference_per_day)}/day)` : ""}`) +
    k("Spent so far", rm(d.spent), bud.utilisation_pct != null ? `${bud.utilisation_pct}% of your budget` : "Set a budget first") + `<div class="col-12"><div class="card p-2 px-3 small"><div>Money left at next allowance: ${d.forecast.enough_data ? `<strong>about ${rm(d.forecast.projected_balance_at_allowance)}</strong> ` : ""}${risk}</div></div></div>`;
  chart("c-daily", { type: "bar", data: { labels: d.daily.map(x => x.date.slice(5)), datasets: [{ label: "RM", data: d.daily.map(x => x.spent), backgroundColor: "#0f9d58" }, { type: "line", label: "Daily limit", data: d.daily.map(() => b.safe_daily_limit), borderColor: "#e8590c", borderDash: [6, 4], pointRadius: 0 }] }, options: { plugins: { legend: { display: true } } } });
  const cats = Object.entries(d.by_category);
  if (cats.length) chart("c-cat", { type: "doughnut", data: { labels: cats.map(c => c[0]), datasets: [{ data: cats.map(c => c[1]), backgroundColor: PALETTE }] } });
  else $("#c-cat").parentElement.innerHTML = '<div class="text-muted small">No spending this period yet.</div>';
  const rows = [];
  if (bud.total_limit) rows.push(`<div class="mb-2"><div class="d-flex justify-content-between small"><span>Overall</span><span>${rm(bud.spent)} / ${rm(bud.total_limit)} (${bud.utilisation_pct}%)</span></div>${bar(bud.utilisation_pct, bud.utilisation_pct >= 100 ? "over" : bud.utilisation_pct >= 80 ? "warning" : "ok")}</div>`);
  bud.categories.forEach(c => rows.push(`<div class="mb-2"><div class="d-flex justify-content-between small"><span>${esc(c.category)}</span><span>${rm(c.spent)} / ${rm(c.limit)} (${c.pct}%)</span></div>${bar(c.pct, c.state)}</div>`));
  $("#budget").innerHTML = rows.join("") || '<div class="text-muted small">No limits yet. Set them in <a href="/budgets">Budgets</a> or tell the chatbot "set food limit RM300".</div>';
  $("#recent").innerHTML = d.recent.length ? `<table class="table table-sm"><tbody>${d.recent.map(t => `<tr><td>${t.date.slice(5)}</td><td>${esc(t.category)}</td><td>${esc(t.description || t.merchant || "")}</td><td class="text-end">${rm(t.amount)}</td></tr>`).join("")}</tbody></table>` : '<div class="text-muted small">Nothing logged yet.</div>';
})();
