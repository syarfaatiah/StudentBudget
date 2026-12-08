"use strict";
async function load() {
  let d; try { d = await api("/api/admin/welfare"); } catch (e) { return fail(e); }
  const o = d.overview;
  if (o.suppressed) { $("#ov").innerHTML = `<div class="col-12"><div class="alert alert-info">${esc(o.reason)}</div></div>`; }
  else {
    const rb = o.risk_bands || {};
    const card = (l, v, s = "") => `<div class="col-6 col-lg-3"><div class="card p-3 h-100"><div class="kpi-label">${l}</div><div class="kpi">${v}</div><div class="small text-muted">${s}</div></div></div>`;
    $("#ov").innerHTML = card("Opted-in students", o.opted_in, "as of " + o.as_of) + card("Low risk", rb.low ?? "–", "forecast estimate") + card("Medium risk", rb.medium ?? "–", "forecast estimate") + card("High risk", rb.high ?? "–", "forecast estimate")
      + `<div class="col-12 small text-muted">${esc(o.risk_bands_note || "")} ${rb.unknown != null ? `${rb.unknown} students have too little data for a forecast.` : ""} ${o.out_of_money != null ? `Students with no money left: ${o.out_of_money}.` : esc(o.out_of_money_note || "")}</div>`;
    if (o.category_share_30d.length) chart("c-cat", { type: "doughnut", data: { labels: o.category_share_30d.map(c => c.category), datasets: [{ data: o.category_share_30d.map(c => c.share_pct), backgroundColor: PALETTE }] } });
  }
  const tr = d.trend.filter(x => x.avg_per_student != null);
  if (tr.length) chart("c-week", { type: "line", data: { labels: d.trend.map(x => x.week_start.slice(5)), datasets: [{ label: "RM / student / week", data: d.trend.map(x => x.avg_per_student), borderColor: "#0f9d58", tension: .3, spanGaps: false }] } });
  else $("#c-week").parentElement.innerHTML = '<div class="text-muted small">Not enough students to show a trend.</div>';
  $("#exam").innerHTML = d.exam_periods.length ? `<table class="table table-sm small"><thead><tr><th>Period</th><th>Dates</th><th>Avg/day during</th><th>Before</th><th>Change</th><th></th></tr></thead><tbody>${d.exam.map(x => `<tr><td>${esc(x.label)}</td><td>${x.start_date} → ${x.end_date}</td><td>${x.during != null ? rm(x.during) : "–"}</td><td>${x.before != null ? rm(x.before) : "–"}</td><td>${x.change_pct != null ? (x.change_pct >= 0 ? "+" : "") + x.change_pct + "%" : x.status === "upcoming" ? "upcoming" : "n/a"}</td><td><button class="btn btn-sm btn-light" data-id="${x.id}">✕</button></td></tr>`).join("")}</tbody></table>` : '<div class="text-muted small">No exam periods defined. Add one to compare spending during exams with the weeks before.</div>';
  $$("#exam button").forEach(b => b.onclick = async () => { try { await api("/api/admin/exam-periods/" + b.dataset.id, { method: "DELETE" }); load(); } catch (e) { fail(e); } });
}
$("#ef").addEventListener("submit", async e => { e.preventDefault(); try { await api("/api/admin/exam-periods", { method: "POST", body: Object.fromEntries(new FormData(e.target)) }); e.target.reset(); load(); } catch (x) { fail(x); } });
(async () => {
  try {
    const m = await api("/api/admin/chatbot-metrics");
    $("#cm").innerHTML = m.items.length ? `<div class="small mb-1">Intent backend: <strong>${esc(m.backend)}</strong></div><table class="table table-sm small"><thead><tr><th>Decision</th><th>Count</th><th>Avg confidence</th><th>Avg latency</th></tr></thead><tbody>${m.items.map(i => `<tr><td>${esc(i.decision)}</td><td>${i.count}</td><td>${i.avg_confidence}</td><td>${i.avg_latency_ms} ms</td></tr>`).join("")}</tbody></table>` : '<div class="text-muted small">No chatbot activity yet.</div>';
    const ev = await api("/api/admin/evaluation");
    $("#ev").innerHTML = ev.available ? `<pre class="small mb-0" style="max-height:320px;overflow:auto">${esc(JSON.stringify(ev.report.summary || ev.report, null, 2))}</pre>` : `<div class="text-muted small">${esc(ev.hint)}</div>`;
  } catch (e) { fail(e); }
})();
load();
