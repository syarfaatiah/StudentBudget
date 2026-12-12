"use strict";
/* AI insights card (GET /api/ml/summary) + thumbs on advice actions (POST /api/ml/advice_feedback). */
(() => {
  const body = $("#ml-body"); if (!body) return;
  const rm = n => "RM" + Math.round(n).toLocaleString("en-MY");
  const pill = l => `<span class="ml-pill ml-${l}">${esc(l)}</span>`;
  const tile = (t, h) => `<div class="ml-tile"><h3>${esc(t)}</h3>${h}</div>`;
  async function load() {
    let s; try { s = await api("/api/ml/summary"); } catch (e) { body.textContent = "Could not load this. Please try again."; return; }
    const out = [];
    const r = s.risk;
    if (r.enough_data) {
      const b = r.bootstrap;
      out.push(tile("Will my money last?", `<div class="ml-big">${Math.round(b.p_run_out * 100)}%</div> ${pill(r.bootstrap_level)}
        <div class="ml-small mt-1">chance that your money finishes before your next allowance.</div>
        <div class="ml-small">You will probably have about ${rm(b.end_balance_p50)} left.</div>
        ${r.run_out_date_if_it_happens ? `<div class="ml-small">If it does, it may be around ${esc(r.run_out_date_if_it_happens)}.</div>` : ""}`));
    } else out.push(tile("Will my money last?", `<div class="ml-small">${esc(r.reason || "Add a few more days of spending.")}</div>`));
    const f = s.forecast;
    if (f.enough_data) {
      out.push(tile("Spending in the next few days", `<div class="ml-big">${rm(f.projected_spend)}</div>
        <div class="ml-small">is what you may spend in the next ${f.horizon_days} days. You may have about ${rm(f.projected_balance_at_allowance)} left when your next allowance comes.</div>
        <div class="ml-small mt-1">${f.by_category.slice(0, 3).map(c => `${esc(c.category)} ${rm(c.projected)}`).join(" · ")}</div>`));
    } else out.push(tile("Spending in the next few days", `<div class="ml-small">${esc(f.reason || "Need more data.")}</div>`));
    const p = s.profile;
    if (p.enough_data) {
      out.push(tile("Your spending style", `<div class="ml-big">${esc(p.profile)}</div>
        <div class="ml-small">You are also a little bit like: ${esc(p.second_closest)}.</div><div class="ml-small mt-1">${esc(p.tip)}</div>`));
    } else out.push(tile("Your spending style", `<div class="ml-small">${esc(p.reason || "Need about a month of spending.")}</div>`));
    const a = s.anomalies, items = (a.outliers.items || []).slice(0, 3), d = a.possible_duplicates || [];
    out.push(tile("Unusual spending", items.length || d.length
      ? items.map(i => `<div class="ml-small">⚠️ ${esc(i.date)} · ${esc(i.category)} · ${rm(i.amount)}</div>`).join("") + d.map(x => `<div class="ml-small">♻️ Maybe you paid twice: ${esc(x.merchant)} ${rm(x.amount)} on ${esc(x.date)}</div>`).join("")
      : `<div class="ml-small">${a.outliers.enough_data ? "Nothing unusual lately." : "Add a few more expenses to check this."}</div>`));
    body.innerHTML = out.join("");
  }
  /* thumbs on the advice card: add after dashboard_plus renders it */
  const adv = $("#dp-adv-body");
  if (adv) {
    const addThumbs = () => {
      const keys = window.SB_ADVICE_KEYS || [];
      adv.querySelectorAll(".dp-bub.tip").forEach((el, i) => {
        if (!keys[i] || el.querySelector(".ml-fb")) return;
        const fb = document.createElement("span"); fb.className = "ml-fb"; fb.dataset.key = keys[i];
        fb.innerHTML = '<button type="button" data-h="1" aria-label="Helpful">👍</button><button type="button" data-h="0" aria-label="Not helpful">👎</button>';
        el.appendChild(fb);
      });
    };
    adv.addEventListener("advice-rendered", addThumbs);
    addThumbs();
    adv.addEventListener("click", async e => {
      const b = e.target.closest(".ml-fb button"); if (!b) return;
      const fb = b.parentElement;
      try { await api("/api/ml/advice_feedback", { method: "POST", body: { key: fb.dataset.key, helpful: b.dataset.h === "1" } }); fb.querySelectorAll("button").forEach(x => x.disabled = true); toast("Thanks, I'll learn from that.", "success"); }
      catch (x) { fail(x); }
    });
  }
  load();
  const pf = $("#peer-form");
  if (pf) pf.addEventListener("submit", async e => {
    e.preventDefault(); const out = $("#peer-out"); out.textContent = "Comparing… (the first time may take a few seconds)";
    const body = {}; new FormData(pf).forEach((v, k) => { if (v) body[k] = v; });
    try {
      const r = await api("/api/ml/peer_index", { method: "POST", body });
      out.innerHTML = `<div class="ml-big">${r.vs_average_pct > 0 ? "+" : ""}${r.vs_average_pct}%</div><div class="ml-small">${esc(r.text)}</div>
        <div class="ml-small dp-muted mt-1">Based on ${r.n_students} students and ${r.answered} of your answers. This is only a rough guide.</div>`;
    } catch (err) { out.textContent = err.message; }
  });
})();
