"use strict";
(async () => {
  let a; try { a = await api("/api/analytics?lang=en"); } catch (e) { return fail(e); }
  const f = a.forecast;
  $("#forecast").innerHTML = f.enough_data
    ? `<div class="kpi">${rm(f.projected_balance_at_allowance)} <span class="estimate">estimate</span></div><div class="small text-muted">expected balance on ${f.next_allowance_date}</div>
       <div class="mt-2 small">Daily rate used: <strong>${rm(f.daily_rate)}</strong> (blend of recent average and recent trend)<br>Range: ${rm(f.worst_case)} (worst) to ${rm(f.best_case)} (best)<br>Risk: <strong class="risk-${a.risk}">${a.risk.toUpperCase()}</strong>${f.run_out_date ? `<br><span class="text-bad">At this pace money runs out around ${f.run_out_date}.</span>` : ""}</div>`
    : `<div class="text-muted">${esc(f.reason || "Not enough data yet.")}</div><div class="small">Current balance: ${rm(f.balance)}</div>`;
  const t = a.trend;
  if (t.categories.length) {
    chart("c-trend", { type: "bar", data: { labels: t.categories.map(c => c.category), datasets: [{ label: "Previous", data: t.categories.map(c => c.previous), backgroundColor: "#adb5bd" }, { label: "Current", data: t.categories.map(c => c.current), backgroundColor: "#0f9d58" }] } });
    $("#trendtxt").textContent = `First ${t.elapsed_days} days of this period: ${rm(t.current_total)} vs ${rm(t.previous_total)} last period${t.change_pct != null ? ` (${t.change_pct >= 0 ? "+" : ""}${t.change_pct}%)` : ""}.`;
  } else $("#c-trend").parentElement.innerHTML = '<div class="text-muted small">No data for comparison yet.</div>';
  chart("c-periods", { type: "bar", data: { labels: a.periods.map(p => p.label), datasets: [{ label: "Spent", data: a.periods.map(p => p.spent), backgroundColor: "#0f9d58" }, { label: "Income", data: a.periods.map(p => p.income), backgroundColor: "#74c0fc" }] } });
  const ins = a.insights;
  $("#coach").innerHTML = ins.enough_data && ins.insights.filter(i => i.type !== "saving").length
    ? ins.insights.filter(i => i.type !== "saving").map(i => `<div class="alert alert-${i.severity === "warn" ? "warning" : i.severity === "good" ? "success" : "info"} py-2 mb-2 small">${esc(i.text)}</div>`).join("")
    : `<div class="text-muted small">${esc(ins.reason || "No notable patterns yet. Keep logging.")}</div>`;
  const u = a.unusual;
  $("#method").textContent = u.method === "isolation_forest" ? "Isolation Forest" : u.method === "robust_zscore" ? "robust z-score (small data)" : "needs more data";
  $("#unusual").innerHTML = !u.enough_data ? '<div class="text-muted small">Log at least 8 transactions to enable anomaly detection.</div>'
    : u.items.length ? `<table class="table table-sm"><tbody>${u.items.map(i => `<tr><td>${i.date}</td><td>${esc(i.category)}</td><td>${esc(i.description || "")}</td><td class="text-end">${rm(i.amount)}</td></tr>`).join("")}</tbody></table>` : '<div class="text-muted small">Nothing unusual found. 👍</div>';
  $("#savings").innerHTML = a.savings.length ? a.savings.map(s => `<div class="alert alert-success py-2 mb-2 small">${esc(s.text)}</div>`).join("") : '<div class="text-muted small">Suggestions appear when you repeat the same kind of purchase at least 4 times in 30 days.</div>';
})();
