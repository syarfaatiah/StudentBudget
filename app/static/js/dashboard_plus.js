"use strict";
/* Dashboard insights. All numbers come from GET /api/insights (computed server-side from the ledger). */
(() => {
  const root = $("#dp"); if (!root) return;
  const CAT_COLOR = { food: "#257de0", transport: "#f47230", study: "#00b894", utilities: "#f2a600", entertainment: "#6a4ce2", shopping: "#ee7fac", health: "#008a17", rent: "#8d6e63", other: "#ec4647" };
  const ICON = { food: "🍜", transport: "🚗", study: "📚", utilities: "📶", entertainment: "🎬", shopping: "🛍️", health: "💊", rent: "🏠", other: "🧩" };
  const TAG = { flow: ["dp-flow", "〰"], leak: ["dp-leak", "💧"], surge: ["dp-surge", "📈"], velocity: ["dp-velocity", "⚡"], buffer: ["dp-buffer", "🛡"] };
  const label = c => c.charAt(0).toUpperCase() + c.slice(1);
  const rm0 = n => "RM" + Math.round(n).toLocaleString("en-MY");
  const clamp = (x, a, b) => Math.max(a, Math.min(b, x));
  const S = { tf: "weekly", phase: "mid", cuts: {}, factor: "adherence", data: null, drawer: null, hl: null };
  const fmtDate = s => { const d = new Date(s + "T12:00:00"); return d.toLocaleDateString("en-GB", { weekday: "short", day: "numeric", month: "short" }); };
  const paceColor = (r, base) => r > 1.15 ? "var(--dp-bad)" : r > .95 ? "var(--dp-warn)" : base;
  const bar = (v, max, mark, color, sm) => `<div class="dp-b${sm ? " sm" : ""}"><span style="width:${clamp(v / Math.max(max, .01) * 100, 0, 100)}%;background:${color}"></span><em style="left:${clamp(mark / Math.max(max, .01) * 100, 0, 100)}%"></em></div>`;

  function spark(vals, color, lab) {
    const w = 120, h = 30, max = Math.max(...vals, 1), step = w / (vals.length - 1 || 1);
    const pts = vals.map((v, i) => [i * step, h - 3 - (v / max) * (h - 8)]);
    const d = pts.map((p, i) => (i ? "L" : "M") + p[0].toFixed(1) + " " + p[1].toFixed(1)).join(" "), l = pts[pts.length - 1];
    return `<svg viewBox="0 0 ${w} ${h}" preserveAspectRatio="none" role="img" aria-label="${esc(lab)}"><path d="${d}" fill="none" stroke="${color}" stroke-width="2" stroke-linejoin="round" stroke-linecap="round" vector-effect="non-scaling-stroke"/><circle cx="${l[0]}" cy="${l[1]}" r="3" fill="${color}" stroke="var(--dp-card)" stroke-width="2"/></svg>`;
  }
  const qs = () => `tf=${S.tf}&phase=${S.phase}` + (Object.values(S.cuts).some(v => v > 0) ? "&cuts=" + Object.entries(S.cuts).filter(([, v]) => v > 0).map(([k, v]) => `${k}:${Math.round(v * 100)}`).join(",") : "");
  let seq = 0, timer;
  async function load(keepFocus) {
    const my = ++seq; root.classList.add("dp-loading");
    try { const d = await api("/api/insights?" + qs()); if (my !== seq) return; S.data = d; render(keepFocus); } catch (e) { fail(e); } finally { if (my === seq) root.classList.remove("dp-loading"); }
  }

  function render(keepFocus) {
    const d = S.data;
    if (!d.has_data) { $("#dp-body").innerHTML = '<div class="card p-3 text-muted small">Add a few expenses to see your insights.</div>'; return; }
    $("#dp-body").innerHTML = `
      <div class="dp-grid dp-2"><article class="card p-3" id="dp-tva"></article><article class="card p-3" id="dp-run"></article></div>
      <div class="dp-grid dp-3"><article class="card p-3" id="dp-score"></article><article class="card p-3" id="dp-wi"></article></div>
      <section class="card p-3 mb-3"><h2 class="h6 mb-0">Spending categories</h2><div class="dp-muted dp-sm mb-2" id="dp-catsub"></div><div class="dp-cats" id="dp-cats"></div></section>`;
    tva(d); runway(d); score(d); whatif(d); cats(d);
    if (S.drawer) drawer();
    if (keepFocus) { const el = document.getElementById(keepFocus); if (el) el.focus(); }
  }
  function tva(d) {
    const t = d.totals, monthly = d.tf === "monthly", max = monthly ? d.basis.amount : t.target * 1.4, over = t.actual - t.target;
    const pill = t.ratio > 1.15 ? ["dp-velocity", "⚡ Too fast"] : t.ratio > .95 ? ["dp-leak", "〰 On pace"] : ["dp-buffer", "🛡 Under limit"];
    $("#dp-tva").innerHTML = `
      <div class="d-flex justify-content-between align-items-start gap-2"><div><h2 class="h6 mb-0">Spent vs. plan</h2><div class="dp-muted dp-sm">${esc(d.tf_label)}</div></div><span class="dp-pill ${pill[0]}">${pill[1]}</span></div>
      <div class="dp-row mt-2"><div><div class="dp-big">${rm(t.actual)}</div><div class="dp-muted dp-sm">spent</div></div><div class="text-end"><div class="dp-big dp-muted">${rm(t.target)}</div><div class="dp-muted dp-sm">planned</div></div></div>
      <div class="mt-2">${bar(t.actual, max, t.target, paceColor(t.ratio, "#0f9d58"))}</div>
      <div class="dp-row dp-sm mt-2"><span class="${over > 0 ? "dp-down" : "dp-up"}">${over > 0 ? "+" : "−"}${rm(Math.abs(over))} ${over > 0 ? "over" : "under"} plan</span><span class="dp-muted">Monthly budget ${rm0(d.basis.amount)}</span></div>
      <div class="dp-rows">${d.categories.map(c => `<div class="dp-line"><span>${ICON[c.category] || "•"} ${esc(label(c.category))}</span>${bar(c.actual, Math.max(c.target * 1.4, c.actual), c.target, paceColor(c.ratio, CAT_COLOR[c.category]), true)}<span class="dp-muted">${rm(c.actual)} / ${rm(c.target)}</span></div>`).join("")}</div>`;
  }
  function runway(d) {
    const r = d.runway, days = r.days == null ? 99 : r.days, maxD = Math.max(r.days_left * 1.6, days);
    const out = r.run_out_date ? new Date(r.run_out_date + "T12:00:00").toLocaleDateString("en-GB", { day: "numeric", month: "short" }) : "";
    $("#dp-run").innerHTML = `
      <div class="d-flex justify-content-between align-items-start gap-2"><div><h2 class="h6 mb-0">How long your money lasts</h2><div class="dp-muted dp-sm">You have ${rm(r.balance)} and spend about ${rm(r.burn)}/day</div></div><span class="dp-pill ${r.covers ? "dp-buffer" : "dp-velocity"}">${r.covers ? "🛡 Enough" : "⚡ Not enough"}</span></div>
      <div class="dp-big mt-2">${r.days == null ? "∞" : Math.floor(days)} <span class="dp-muted" style="font-size:.95rem;font-weight:600">${r.days != null && Math.floor(days) === 1 ? "day" : "days"} left</span></div>
      <div class="dp-muted dp-sm">${r.covers ? `Enough until your next allowance (${r.days_left} days).` : `Money may run out around <b>${esc(out)}</b>, ${Math.max(r.days_left - Math.floor(days), 0)} day(s) before your allowance.`}</div>
      <div class="mt-2">${bar(Math.min(days, maxD), maxD, r.days_left, r.covers ? "#0f9d58" : "var(--dp-bad)")}</div>
      <div class="dp-row dp-sm dp-muted mt-1"><span>Today</span><span>Allowance in ${r.days_left}d ▏</span></div>
      <div class="dp-advice"><b>${esc(d.phase_name)}:</b> ${esc(r.advice)}</div>`;
  }
  const bandColor = n => n >= 80 ? "var(--dp-ok)" : n >= 60 ? "var(--dp-info)" : n >= 40 ? "var(--dp-warn)" : "var(--dp-bad)";
  function score(d) {
    const sc = d.score, R = 48, C = 2 * Math.PI * R, f = sc.factors[S.factor];
    $("#dp-score").innerHTML = `
      <h2 class="h6 mb-0">Spending score</h2><div class="dp-muted dp-sm mb-2">${esc(d.tf_label)} · tap one to see why</div>
      <div class="d-flex gap-3 align-items-center flex-wrap">
        <div class="dp-ring" role="img" aria-label="Spending score ${sc.overall} out of 100"><svg width="112" height="112" viewBox="0 0 112 112"><circle cx="56" cy="56" r="${R}" fill="none" stroke="var(--dp-soft)" stroke-width="11"/><circle cx="56" cy="56" r="${R}" fill="none" stroke="${bandColor(sc.overall)}" stroke-width="11" stroke-linecap="round" stroke-dasharray="${C * sc.overall / 100} ${C}"/></svg><div class="n"><div style="width:84px">${sc.overall}<small>${esc(sc.band)}</small></div></div></div>
        <div class="dp-factors" role="group" aria-label="Score factors">${Object.entries(sc.factors).map(([k, x]) => `<button class="dp-factor" data-f="${k}" id="dpf-${k}" aria-pressed="${S.factor === k}"><div class="dp-row"><b class="dp-sm">${esc(x.label)}</b><span class="dp-muted dp-sm">${x.value}/100 · ${x.weight}%</span></div><div class="mt-1 dp-b sm"><span style="width:${x.value}%;background:${bandColor(x.value)}"></span></div></button>`).join("")}</div>
      </div>
      <div class="dp-explain"><div class="fw-semibold">${esc(f.label)}: ${f.value}/100</div><div class="dp-sm">${esc(f.why)}</div><div class="dp-tip">💡 ${esc(f.tip)}</div></div>`;
  }
  function delta(a, b, fmt, goodUp = true) {
    if (a == null || b == null) return "";
    const x = b - a; if (Math.abs(x) < .005) return '<span class="dp-muted">no change</span>';
    return `<span class="${(x > 0) === goodUp ? "dp-up" : "dp-down"}">${x > 0 ? "▲" : "▼"} ${fmt(Math.abs(x))}</span>`;
  }
  function whatif(d) {
    const w = d.whatif, b = w.baseline, s = w.simulated, any = Object.values(S.cuts).some(v => v > 0), sp = w.split;
    const run = x => x == null ? "∞" : `${Math.floor(x)} ${Math.floor(x) === 1 ? "day" : "days"}`;
    const cs = d.categories.map(c => c.category);
    $("#dp-wi").innerHTML = `
      <div class="d-flex justify-content-between align-items-start gap-2"><div><h2 class="h6 mb-0">Try cutting spending</h2><div class="dp-muted dp-sm">Move a slider to see what you could save</div></div><button class="dp-btn" id="dp-reset" ${any ? "" : "disabled"}>Reset</button></div>
      <div class="d-grid gap-2 mt-2">${cs.map(k => `<div class="dp-sl${S.hl === k ? " hl" : ""}"><label for="dpc-${k}">${ICON[k] || "•"} ${esc(label(k))}</label><input type="range" id="dpc-${k}" data-cut="${k}" min="0" max="50" step="5" value="${Math.round((S.cuts[k] || 0) * 100)}"><span class="pc">−${Math.round((S.cuts[k] || 0) * 100)}%</span></div>`).join("")}</div>
      <div class="dp-outs" aria-live="polite">
        <div class="dp-out"><div class="l">Left at next allowance</div><div class="v">${rm(s.end_balance)}</div><div class="d">${any ? delta(b.end_balance, s.end_balance, rm) + " vs " + rm(b.end_balance) : "baseline"}</div></div>
        <div class="dp-out"><div class="l">Runway</div><div class="v">${run(s.runway)}</div><div class="d">${any ? delta(b.runway, s.runway, x => x.toFixed(1) + " days") : "baseline"}</div></div>
        <div class="dp-out"><div class="l">Spending score</div><div class="v">${s.score}</div><div class="d">${any ? delta(b.score, s.score, x => Math.round(x) + " pts") : "baseline"}</div></div>
        <div class="dp-out"><div class="l">Weekly spending</div><div class="v">${rm(s.weekly)}</div><div class="d">${any ? delta(b.weekly, s.weekly, rm, false) : "baseline"}</div></div>
      </div>
      <div class="dp-split"><div class="dp-row"><b>Daily limit from now</b><span class="dp-muted dp-sm">keeps ${sp.buffer_pct}% spare</span></div>
        <div class="dp-row mt-2"><div class="fs-5 fw-bold">${rm(sp.daily)}<span class="dp-muted dp-sm"> /day</span></div><div class="fs-5 fw-bold">${rm(sp.weekly)}<span class="dp-muted dp-sm"> /week</span></div></div>
        <div class="dp-sm mt-1 ${sp.fits ? "dp-up" : "dp-down"}">${sp.fits ? `Your pace (${rm(s.daily)}/day) is within this limit.` : `Your pace (${rm(s.daily)}/day) is ${rm(s.daily - sp.daily)}/day too high.`}</div>
        <table aria-label="Daily limit per category"><tbody>${sp.categories.map(x => `<tr><td><span class="dp-dot" style="--cc:${CAT_COLOR[x.category]}"></span>${esc(label(x.category))}</td><td>${rm(x.daily)}/day</td></tr>`).join("")}</tbody></table></div>`;
  }
  function cats(d) {
    $("#dp-catsub").textContent = `${d.tf_label} · tap a card for details`;
    $("#dp-cats").innerHTML = d.categories.map(c => {
      const t = TAG[c.tag.key], lk = c.leak, col = CAT_COLOR[c.category];
      const unit = d.tf === "daily" ? "today" : d.tf === "weekly" ? "this week" : "this period";
      return `<button class="dp-cat" data-cat="${c.category}" style="--cc:${col}" aria-label="${esc(label(c.category))}: ${rm(c.actual)} of ${rm(c.target)}, ${esc(c.tag.name)}. Open details">
        <div class="fw-bold">${ICON[c.category] || "•"} ${esc(label(c.category))}</div>
        <div class="mt-1"><span class="dp-pill ${t[0]}"><span aria-hidden="true">${t[1]}</span> ${esc(c.tag.name)}</span></div>
        <div class="dp-row mt-2"><b class="fs-5">${rm(c.actual)}</b><span class="dp-muted dp-sm">of ${rm(c.target)}</span></div>
        <div class="mt-2">${bar(c.actual, Math.max(c.target * 1.4, c.actual), c.target, paceColor(c.ratio, col), true)}</div>
        ${spark(c.spark, col, `${label(c.category)} spending, recent days`)}
        ${lk.on ? `<div class="dp-leakbox">💧 <b>Small buys:</b> ${lk.count} buys, ${rm(lk.amount)} ${unit}</div>` : ""}</button>`;
    }).join("");
  }

  /* ---- drawer ---- */
  let lastFocus = null;
  function openDrawer(k) { lastFocus = document.activeElement; S.drawer = k; drawer(); $("#dp-drawer").classList.add("on"); $("#dp-scrim").classList.add("on"); $("#dp-drawer").setAttribute("aria-hidden", "false"); setTimeout(() => $("#dp-x").focus(), 50); }
  function closeDrawer() { S.drawer = null; $("#dp-drawer").classList.remove("on"); $("#dp-scrim").classList.remove("on"); $("#dp-drawer").setAttribute("aria-hidden", "true"); if (lastFocus) lastFocus.focus(); }
  function drawer() {
    const d = S.data, c = d.categories.find(x => x.category === S.drawer); if (!c) return closeDrawer();
    const t = TAG[c.tag.key], col = CAT_COLOR[c.category];
    $("#dp-dt").textContent = `${ICON[c.category] || ""} ${label(c.category)}`; $("#dp-ds").textContent = d.tf_label;
    $("#dp-db").innerHTML = `
      <div><span class="dp-pill ${t[0]}">${t[1]} ${esc(c.tag.name)}</span><div class="dp-sm mt-2">${esc(c.tag.why)}</div></div>
      <div><div class="dp-h3">Spent vs. plan</div><div class="dp-row"><b class="fs-5">${rm(c.actual)}</b><span class="dp-muted">plan ${rm(c.target)}</span></div>
        <div class="mt-2">${bar(c.actual, Math.max(c.target * 1.4, c.actual), c.target, paceColor(c.ratio, col))}</div>
        <div class="dp-muted dp-sm mt-2">This month: ${rm(c.period_actual)} so far. Heading for about <b>${rm0(c.period_projected)}</b> (budget ${rm0(c.budget)}).</div></div>
      <div><button class="dp-btn pri w-100" id="dp-sim">Try cutting 20%</button><div class="dp-muted dp-sm mt-1">Shows what you save on ${esc(label(c.category))}.</div></div>
      ${c.leak.on ? `<div><div class="dp-h3">Small buys</div><div class="dp-leakbox" style="margin:0">💧 ${c.leak.count} buys under RM10 add up to <b>${rm(c.leak.amount)}</b>. That is about <b>${rm0(c.leak.per_month)}</b> a month.</div></div>` : ""}
      <div><div class="dp-h3">Recent expenses</div>${c.samples.length ? c.samples.map(x => `<div class="mb-2"><div class="dp-bub u">${esc(x.description || x.merchant || c.category)}</div><div class="dp-bub b">✅ ${rm(x.amount)} for ${esc(c.category)} · ${fmtDate(x.date)}</div></div>`).join("") : '<div class="dp-muted dp-sm">No transactions yet.</div>'}</div>
`;
    $("#dp-sim").onclick = () => { S.cuts[c.category] = .2; S.hl = c.category; closeDrawer(); load().then(() => { $("#dp-wi").scrollIntoView({ behavior: "smooth", block: "center" }); setTimeout(() => { S.hl = null; if (S.data) whatif(S.data); }, 2200); }); };
  }

  /* ---- events ---- */
  $("#dp-tf").addEventListener("click", e => { const b = e.target.closest("button[data-tf]"); if (!b) return; S.tf = b.dataset.tf; $$("#dp-tf button").forEach(x => x.setAttribute("aria-pressed", x === b)); load(); });
  $("#dp-phase").addEventListener("change", e => { S.phase = e.target.value; load(); });
  root.addEventListener("click", e => {
    const f = e.target.closest(".dp-factor"); if (f) { S.factor = f.dataset.f; score(S.data); $("#dpf-" + S.factor).focus(); return; }
    const c = e.target.closest(".dp-cat"); if (c) { openDrawer(c.dataset.cat); return; }
    if (e.target.id === "dp-reset") { S.cuts = {}; load(); }
  });
  root.addEventListener("input", e => {
    const r = e.target.closest("[data-cut]"); if (!r) return;
    S.cuts[r.dataset.cut] = r.value / 100; $("span.pc", r.parentElement).textContent = "−" + r.value + "%";
    clearTimeout(timer); const id = r.id; timer = setTimeout(() => load(id), 180);
  });
  $("#dp-scrim").addEventListener("click", closeDrawer); $("#dp-x").addEventListener("click", closeDrawer);
  document.addEventListener("keydown", e => { if (e.key === "Escape" && S.drawer) closeDrawer(); });
  /* ---- advice card (English; the chatbot page is where voices mix) + send-to-notifications ---- */
  async function loadAdvice() {
    try {
      const a = await api("/api/advice?style=en");
      const acts = a.lines.filter(l => l.kind === "action" || l.kind === "empty");
      const facts = a.lines.filter(l => !["action", "actions_head", "empty"].includes(l.kind));
      $("#dp-adv-body").innerHTML =
        acts.map(l => `<div class="dp-bub b ${l.kind === "action" ? "tip" : ""}">${esc(l.text)}</div>`).join("") +
        (facts.length ? `<details class="dp-more"><summary>See your month</summary><div class="dp-adv-body mt-2">${facts.map(l => `<div class="dp-bub b ${l.kind === "hot" || l.kind === "leak" ? "hot" : ""}">${esc(l.text)}</div>`).join("")}</div></details>` : "");
      window.SB_ADVICE_KEYS = a.action_keys || [];
      $("#dp-adv-body").dispatchEvent(new CustomEvent("advice-rendered"));
      $("#dp-adv-send").disabled = !a.has_data;
    } catch (e) { fail(e); }
  }
  $("#dp-adv-send").addEventListener("click", async () => {
    try { const r = await api("/api/advice/notify", { method: "POST", body: { style: "en" } }); toast(r.created ? "Sent to your notifications (and Telegram if linked)." : "Already sent today.", r.created ? "success" : "secondary"); } catch (e) { fail(e); }
  });
  loadAdvice();
  load();
})();
