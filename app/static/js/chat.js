"use strict";
const box = $("#box"), msg = $("#msg");
const senMain = $("#sen-main"), senSay = $("#sen-say");
const AV = document.getElementById("sen-tpl");
function senMood(m, ms = 2200) {
  [senMain, $(".cw-badge .sen")].forEach(el => { if (!el) return; el.classList.remove("is-thinking", "is-happy", "is-confused", "is-calm", "is-listening", "is-wave"); if (m) el.classList.add("is-" + m); });
  clearTimeout(senMood.t); if (m && m !== "thinking" && m !== "listening") senMood.t = setTimeout(() => senMood(null), ms);
}
function bubble(who, html, meta) {
  const row = document.createElement("div");
  row.className = "row-msg " + who;
  if (who === "bot" && AV) { const a = document.createElement("div"); a.className = "av"; a.appendChild(AV.content.cloneNode(true)); row.appendChild(a); }
  const el = document.createElement("div");
  el.className = "msg " + who;
  el.innerHTML = html + (meta ? `<div class="meta">${esc(meta)}</div>` : "");
  row.appendChild(el); box.appendChild(row); box.scrollTop = box.scrollHeight;
  el.remove = () => row.remove();
  return el;
}
function typing() {
  const row = document.createElement("div"); row.className = "row-msg bot";
  if (AV) { const a = document.createElement("div"); a.className = "av"; a.appendChild(AV.content.cloneNode(true)); row.appendChild(a); }
  row.insertAdjacentHTML("beforeend", '<div class="msg bot typing" aria-label="Sen is typing"><i></i><i></i><i></i></div>');
  box.appendChild(row); box.scrollTop = box.scrollHeight; return row;
}
const MOODS = { execute: "happy", confirm: "thinking", clarify: "thinking", reject: "confused", cancel: null };
function moodFor(r) {
  if (/crisis|mood/.test(r.intent || "")) return "calm";
  if (r.intent === "unknown" || r.intent === "out_of_scope") return "confused";
  return MOODS[r.decision] ?? null;
}
async function stats() {
  try {
    const b = await api("/api/burn-rate");
    const bal = $("#cw-bal"); if (!bal) return;
    bal.innerHTML = `<small>RM</small>${Math.round(b.balance).toLocaleString("en-MY")}`;
    bal.classList.toggle("text-bad", b.balance < 0);
    $("#cw-safe").textContent = rm(b.safe_daily_limit).replace(".00", "");
    $("#cw-days").textContent = b.days_remaining;
    $("#cw-today").textContent = rm(b.spent_today).replace(".00", "");
    const st = { under: "You're spending under your safe limit. Nice! 🌱", on_track: "Right on track. Keep it up!", over: "A bit above your safe limit lately. Sen can help you plan.",
      out_of_budget: "Money is out for now. Ask Sen about support options.", no_data: "Log a few expenses so Sen can track your pace." }[b.status] || "";
    $("#cw-status").textContent = st;
  } catch (e) { }
}
function renderBot(r) {
  const meta = `${r.intent} · ${(r.confidence * 100).toFixed(0)}% · ${r.decision}${r.source && r.source !== "engine" ? " · " + r.source : ""}`;
  let html = esc(r.reply);
  if (r.items && r.items.length) html += "<ul class='mb-0 mt-1'>" + r.items.map(i => `<li>${esc(typeof i === "string" ? i : (i.text || JSON.stringify(i)))}</li>`).join("") + "</ul>";
  if (r.places && r.places.length) html += "<ul class='mb-0 mt-1'>" + r.places.map(p => `<li><a target="_blank" rel="noopener" href="${esc(p.url || "#")}">${esc(p.name)}</a>${p.price_level ? " · " + esc(p.price_level) : ""}${p.rating ? " · ⭐" + p.rating : ""}<br><small>${esc(p.address || "")}</small></li>`).join("") + "</ul>";
  if (r.link) html += `<div class="mt-1"><a target="_blank" rel="noopener" href="${esc(r.link)}">${esc(r.link_label || "Open")}</a></div>`;
  const el = bubble("bot", html, meta);
  if (r.confirmation) { el.remove(); const anchor = document.createElement("div"); box.appendChild(anchor); confirmCard(r.confirmation, anchor); }
  const q = $("#quick"); q.innerHTML = "";
  (r.quick || []).forEach(t => { const b = document.createElement("button"); b.className = "chip border-0"; b.textContent = t; b.onclick = () => send(t); q.appendChild(b); });
}
function confirmCard(c, after) {
  const rows = c.txns || [c.txn || {}];
  const card = document.createElement("div"); card.className = "confirm-card";
  const rowHtml = (t, i) => `<div class="row g-1 mb-2" data-row="${i}"><div class="col-4"><input class="form-control form-control-sm" data-k="amount" type="number" step="0.01" value="${esc(t.amount ?? "")}"></div>
   <div class="col-4"><select class="form-select form-select-sm" data-k="category">${catOptions(t.category)}</select></div>
   <div class="col-4"><input class="form-control form-control-sm" data-k="date" type="date" value="${esc(t.date ?? "")}"></div></div>`;
  const summary = esc(c.summary).split("\n").map(l => `<div>${l}</div>`).join("");
  card.innerHTML = `<div class="fw-semibold mb-1">Please confirm</div><div class="mb-2">${summary}</div>${rows.map(rowHtml).join("")}
   <button class="btn btn-sm btn-primary yes">Save</button> <button class="btn btn-sm btn-light no">Cancel</button>`;
  after.after(card); box.scrollTop = box.scrollHeight;
  const done = r => { card.remove(); renderBot(r); senMood(moodFor(r)); stats(); };
  card.querySelector(".yes").onclick = async () => {
    const read = row => { const e = {}; $$("[data-k]", row).forEach(i => { if (i.value) e[i.dataset.k] = i.value; }); return e; };
    let edits;
    if (c.txns) edits = { items: $$("[data-row]", card).map(read) };
    else { edits = read(card); if ((c.txn || {}).merchant) edits.merchant = c.txn.merchant; }
    try { done(await api("/api/chat/confirm", { method: "POST", body: { pending_id: c.pending_id, decision: "confirm", edits } })); } catch (e) { fail(e); }
  };
  card.querySelector(".no").onclick = async () => { try { done(await api("/api/chat/confirm", { method: "POST", body: { pending_id: c.pending_id, decision: "cancel" } })); } catch (e) { fail(e); } };
}
let viaVoice = false;
async function send(text, voice = false) {
  text = (text || "").trim(); if (!text) return;
  bubble("user", esc(text)); msg.value = ""; $("#quick").innerHTML = "";
  senMood("thinking"); const t = typing();
  try {
    const r = await api("/api/chat", { method: "POST", body: { message: text, voice } });
    t.remove(); renderBot(r); senMood(moodFor(r));
    if (r.decision === "execute" || r.refresh) stats();
  } catch (e) { t.remove(); bubble("bot", esc(e.message)); senMood("confused"); }
}
$$("[data-q]").forEach(b => b.addEventListener("click", () => send(b.dataset.q)));
const mic2 = $("#mic2"); if (mic2) mic2.addEventListener("click", () => $("#mic").click());
$("#form").addEventListener("submit", e => { e.preventDefault(); send(msg.value, viaVoice); viaVoice = false; });

// voice-to-text: browser Web Speech API (Chrome/Edge). Manual typing always works. Transcript is editable before sending.
const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
const mic = $("#mic");
if (!SR) { mic.disabled = true; if (mic2) mic2.disabled = true; mic.title = "Voice input is not supported in this browser"; $("#voicehint").textContent = "Voice input needs Chrome or Edge. You can still type."; }
else {
  const rec = new SR(); rec.lang = "ms-MY"; rec.interimResults = false; rec.maxAlternatives = 1;
  let on = false;
  mic.onclick = () => { if (on) return rec.stop(); try { rec.lang = (navigator.language || "").startsWith("ms") ? "ms-MY" : "en-MY"; rec.start(); } catch (e) { } };
  rec.onstart = () => { on = true; mic.classList.add("mic-on"); senMood("listening"); $("#wave") && $("#wave").classList.add("on"); $("#voicehint").textContent = "Listening…"; };
  rec.onend = () => { on = false; mic.classList.remove("mic-on"); senMood(null); $("#wave") && $("#wave").classList.remove("on"); };
  rec.onresult = ev => { msg.value = ev.results[0][0].transcript; viaVoice = true; $("#voicehint").textContent = "Check the text, then press Send (voice entries always ask for confirmation)."; msg.focus(); };
  rec.onerror = ev => { $("#voicehint").textContent = ev.error === "not-allowed" ? "Microphone permission denied. Type instead." : "Voice input failed (" + ev.error + "). Type instead."; };
}
msg.addEventListener("input", () => { if (!msg.value) viaVoice = false; });
(async () => {
  try { (await api("/api/chat/history")).items.forEach(h => { bubble("user", esc(h.message)); bubble("bot", esc(h.response)); }); } catch (e) { }
  if (!box.children.length) bubble("bot", "Hi, I'm Sen 🌱, your coin buddy! Tell me what you spent, ask how much you can spend today, or tap a topic below.");
  stats(); senMood("wave", 1600);
})();
