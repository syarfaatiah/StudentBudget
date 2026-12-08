"use strict";
/* Floating "Sen" chat widget on every student page (the full workspace lives at /chat). Same /api/chat backend. */
(() => {
  const launch = $("#sw-launch"), panel = $("#sw-panel"), thread = $("#sw-thread"), input = $("#sw-msg"), tip = $("#sw-tip");
  if (!launch) return;
  const peek = $(".sw-peek .sen"), lsen = $(".sw-launch .sen");
  const mood = (m, ms = 2000) => [peek, lsen].forEach(el => {
    if (!el) return; el.classList.remove("is-thinking", "is-happy", "is-confused", "is-calm", "is-wave"); if (m) el.classList.add("is-" + m);
    clearTimeout(el._t); if (m && m !== "thinking") el._t = setTimeout(() => el.classList.remove("is-" + m), ms);
  });
  const TIPS = ["Hi! Ask me anything 🌱", "Psst… how much did lunch cost?", "Tap me to check your balance", "Need a saving tip? 💡"];
  let ti = 0; const rot = setInterval(() => { if (panel.hidden) { ti = (ti + 1) % TIPS.length; tip.textContent = TIPS[ti]; tip.classList.remove("show"); void tip.offsetWidth; tip.classList.add("show"); } }, 9000);
  setTimeout(() => tip.classList.add("show"), 1200);

  const add = (who, text) => {
    const d = document.createElement("div"); d.className = "sw-m " + who; d.textContent = text;
    thread.appendChild(d); thread.scrollTop = thread.scrollHeight; return d;
  };
  async function bal() {
    try { const b = await api("/api/burn-rate"); $("#sw-bal").textContent = `${rm(b.balance)} · ${rm(b.safe_daily_limit)}/day for ${b.days_remaining} days`; } catch (e) { }
  }
  function confirmBox(c) {
    const d = document.createElement("div"); d.className = "sw-m bot sw-confirm";
    d.innerHTML = `<div class="fw-semibold mb-1">Please confirm</div><div>${esc(c.summary).replace(/\n/g, "<br>")}</div>
      <div class="mt-2 d-flex gap-2"><button class="btn btn-sm btn-primary">Save</button><button class="btn btn-sm btn-light">Cancel</button></div>`;
    const [yes, no] = d.querySelectorAll("button");
    const go = async decision => {
      yes.disabled = no.disabled = true;
      try { const r = await api("/api/chat/confirm", { method: "POST", body: { pending_id: c.pending_id, decision } }); d.remove(); show(r); bal(); }
      catch (e) { fail(e); yes.disabled = no.disabled = false; }
    };
    yes.onclick = () => go("confirm"); no.onclick = () => go("cancel");
    thread.appendChild(d); thread.scrollTop = thread.scrollHeight;
  }
  function show(r) {
    if (r.confirmation) confirmBox(r.confirmation); else add("bot", r.reply);
    mood(r.decision === "execute" ? "happy" : r.decision === "reject" ? "confused" : /mood|crisis/.test(r.intent || "") ? "calm" : null);
  }
  async function send(text) {
    text = (text || "").trim(); if (!text) return;
    add("user", text); input.value = ""; mood("thinking");
    const t = add("bot sw-typing", "Sen is typing…");
    try { const r = await api("/api/chat", { method: "POST", body: { message: text } }); t.remove(); show(r); if (r.decision === "execute") bal(); }
    catch (e) { t.remove(); add("bot", e.message); mood("confused"); }
  }
  const open = on => {
    panel.hidden = !on; launch.setAttribute("aria-expanded", on); launch.classList.toggle("open", on); tip.classList.remove("show");
    if (on) { bal(); if (!thread.children.length) add("bot", "Hi, I'm Sen 🌱 Tell me what you spent, or tap a topic below."); setTimeout(() => input.focus(), 50); mood("wave", 1500); }
  };
  launch.addEventListener("click", () => open(panel.hidden));
  $("#sw-x").addEventListener("click", () => open(false));
  document.addEventListener("keydown", e => { if (e.key === "Escape" && !panel.hidden) open(false); });
  $$("[data-sw]").forEach(b => b.addEventListener("click", () => send(b.dataset.sw)));
  $("#sw-form").addEventListener("submit", e => { e.preventDefault(); send(input.value); });
  input.addEventListener("keydown", e => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); send(input.value); } });
})();
