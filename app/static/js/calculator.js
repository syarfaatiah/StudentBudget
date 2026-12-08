"use strict";
$("#wcat").innerHTML = catOptions("food");
async function loadBurn() {
  const b = await api("/api/burn-rate");
  $("#burn").innerHTML = `<div class="kpi">${rm(b.safe_daily_limit)}<span class="fs-6 text-muted"> / day</span></div>
   <div class="small text-muted">${rm(b.balance)} ÷ ${b.days_remaining} day(s) until ${b.next_allowance_date}</div>
   <div class="mt-2 small">Left today: <strong>${rm(b.left_today)}</strong> · Average spend (last ${b.avg_window_days || 0}d): <strong>${rm(b.avg_daily_spending)}</strong>${b.status === "over" ? ' · <span class="text-bad">above your safe pace</span>' : b.status === "out_of_budget" ? ' · <span class="text-bad">no money left</span>' : b.status !== "no_data" ? ' · <span class="text-ok">within your safe pace</span>' : ""}</div>`;
}
async function loadGoals() {
  const a = await api("/api/analytics");
  $("#goals").innerHTML = a.goals.map(g => `<div class="small border-top py-2"><div class="d-flex justify-content-between"><span>🎯 ${esc(g.name)}: ${rm(g.saved)} of ${rm(g.target)} saved (${g.pct}%) · ${rm(g.remaining)} to go · <strong>${rm(g.monthly_needed)}/mo</strong> for ${g.months} mo</span><span class="text-nowrap"><button class="btn btn-sm btn-light add" data-id="${g.id}" aria-label="Add savings">＋</button> <button class="btn btn-sm btn-light del" data-id="${g.id}" aria-label="Delete goal">✕</button></span></div>${bar(g.pct, g.pct >= 100 ? "ok" : "warning")}</div>`).join("") || '<div class="text-muted small">No goals yet.</div>';
  $$("#goals .del").forEach(b => b.onclick = async () => { try { await api("/api/goals/" + b.dataset.id, { method: "DELETE" }); loadGoals(); } catch (e) { fail(e); } });
  $$("#goals .add").forEach(b => b.onclick = async () => {
    const v = prompt("How much did you set aside for this goal (RM)?\nThis tracks progress only. It is not an expense and does not change your balance.");
    if (!v) return;
    try { await api(`/api/goals/${b.dataset.id}/contribute`, { method: "POST", body: { amount: v } }); toast("Savings updated"); loadGoals(); } catch (e) { fail(e); }
  });
}
$("#afford").addEventListener("submit", async e => {
  e.preventDefault();
  try {
    const r = await api("/api/afford?amount=" + encodeURIComponent($("#aamt").value));
    const v = { yes: ["✅ Yes, it fits today's safe limit.", "success"], stretch: ["⚠️ You can pay, but it exceeds today's safe limit.", "warning"], no: ["❌ No, it is more than your balance.", "danger"] }[r.verdict];
    $("#aout").innerHTML = `<div class="alert alert-${v[1]} py-2 small mb-0">${v[0]}<br>Balance after: <strong>${rm(r.balance_after)}</strong> · New safe daily limit: <strong>${rm(r.new_safe_daily_limit)}</strong> for ${r.days_remaining} day(s).</div>`;
  } catch (x) { fail(x); }
});
$("#goal").addEventListener("submit", async e => {
  e.preventDefault();
  try { const r = await api("/api/goals", { method: "POST", body: Object.fromEntries(new FormData(e.target)) }); toast(`Save ${rm(r.monthly_needed)} per month`); e.target.reset(); loadGoals(); } catch (x) { fail(x); }
});
$("#whatif").addEventListener("submit", async e => {
  e.preventDefault();
  try {
    const r = await api("/api/what-if", { method: "POST", body: Object.fromEntries(new FormData(e.target)) });
    $("#wout").innerHTML = r ? `<div class="alert alert-success py-2 small mb-0">You spent ${rm(r.last30_spend)} on ${esc(r.category)} in the last 30 days (avg ${rm(r.avg_purchase)}). Cutting back could save about <strong>${rm(r.monthly_saving)}/month</strong> <span class="estimate">estimate</span>.</div>` : '<div class="text-muted small">No spending in that category in the last 30 days.</div>';
  } catch (x) { fail(x); }
});
loadBurn(); loadGoals();
