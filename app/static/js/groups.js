"use strict";
let cur = null;
async function loadList() {
  const r = await api("/api/groups");
  $("#glist").innerHTML = r.items.map(g => g.status === "invited"
    ? `<div class="border-top py-2 small">📨 <strong>${esc(g.name)}</strong> (from ${esc(g.invited_by || "?")})<br><button class="btn btn-sm btn-primary" data-a="1" data-id="${g.id}">Accept</button> <button class="btn btn-sm btn-light" data-a="0" data-id="${g.id}">Decline</button></div>`
    : `<div class="border-top py-2"><a href="#" data-open="${g.id}"><strong>${esc(g.name)}</strong></a> <span class="small text-muted">${g.members} members</span><div class="small ${g.my_balance < 0 ? "text-bad" : "text-ok"}">${g.my_balance < 0 ? "You owe " + rm(-g.my_balance) : g.my_balance > 0 ? "You are owed " + rm(g.my_balance) : "Settled"}</div></div>`).join("") || '<div class="text-muted small">No groups yet.</div>';
  $$("[data-open]").forEach(a => a.onclick = e => { e.preventDefault(); open(a.dataset.open); });
  $$("[data-a]").forEach(b => b.onclick = async () => { try { await api(`/api/groups/${b.dataset.id}/respond`, { method: "POST", body: { accept: b.dataset.a === "1" } }); loadList(); } catch (x) { fail(x); } });
}
async function open(id) {
  cur = id;
  let d; try { d = await api("/api/groups/" + id); } catch (e) { return fail(e); }
  const name = Object.fromEntries(d.members.map(m => [m.user_id, m.name]));
  $("#detail").innerHTML = `<div class="card p-3 mb-3"><h2 class="h5">${esc(d.group.name)}</h2>
   <div class="row g-2 mb-2">${d.members.map(m => `<div class="col-6 col-md-4"><div class="border rounded p-2 small"><strong>${esc(m.name)}</strong><br><span class="${m.balance < 0 ? "text-bad" : "text-ok"}">${m.balance < 0 ? "owes " + rm(-m.balance) : m.balance > 0 ? "is owed " + rm(m.balance) : "settled"}</span></div></div>`).join("")}</div>
   ${d.invited.length ? `<div class="small text-muted">Pending invites: ${d.invited.map(esc).join(", ")}</div>` : ""}
   <div class="small mt-2">Invite code: <code class="fs-6" id="icode">${esc(d.group.invite_code)}</code> <button type="button" class="btn btn-sm btn-light" id="ccopy">Copy</button>${d.is_owner ? ' <button type="button" class="btn btn-sm btn-light" id="creset">New code</button>' : ""}<div class="text-muted">Share this code with friends. They paste it under "Join with a code".</div></div>
   <form id="inv" class="input-group input-group-sm mt-2"><input class="form-control" name="identifier" placeholder="Invite by username or email" required><button class="btn btn-outline-primary">Invite</button></form></div>
  <div class="card p-3 mb-3"><h3 class="h6">Add shared expense</h3><form id="gx" class="row g-2">
   <div class="col-md-4"><input class="form-control form-control-sm" name="description" placeholder="Dinner" required maxlength="100"></div>
   <div class="col-md-3"><input class="form-control form-control-sm" name="amount" type="number" step="0.01" min="0.01" placeholder="Total RM" required></div>
   <div class="col-md-3"><select class="form-select form-select-sm" name="paid_by">${d.members.map(m => `<option value="${m.user_id}" ${m.user_id === d.me ? "selected" : ""}>Paid by ${esc(m.name)}</option>`).join("")}</select></div>
   <div class="col-md-2"><select class="form-select form-select-sm" name="category">${catOptions("food")}</select></div>
   <div class="col-md-4"><select class="form-select form-select-sm" name="split_type" id="st"><option value="equal">Split equally</option><option value="custom">Custom amounts</option></select></div>
   <div class="col-12" id="parts">${d.members.map(m => `<label class="me-3 small"><input type="checkbox" checked data-p="${m.user_id}"> ${esc(m.name)}</label>`).join("")}</div>
   <div class="col-12 d-none" id="custom">${d.members.map(m => `<div class="input-group input-group-sm mb-1"><span class="input-group-text" style="width:120px">${esc(m.name)}</span><input class="form-control" type="number" step="0.01" min="0" data-c="${m.user_id}" placeholder="0.00"></div>`).join("")}</div>
   <div class="col-12"><button class="btn btn-sm btn-primary">Add &amp; split</button> <span class="small text-muted">Each person's personal ledger gets only their share.</span></div></form></div>
  <div class="card p-3 mb-3"><h3 class="h6">Settle up</h3>${d.suggested.length ? d.suggested.map(s => `<div class="d-flex justify-content-between align-items-center small border-top py-1"><span>${esc(s.from_name)} → ${esc(s.to_name)}: <strong>${rm(s.amount)}</strong></span>${s.from_user === d.me || s.to_user === d.me ? `<button class="btn btn-sm btn-outline-primary" data-s='${JSON.stringify(s)}'>${s.to_user === d.me ? "Mark received" : "I paid"}</button>` : ""}</div>`).join("") : '<div class="text-muted small">Everyone is settled. 🎉</div>'}
   ${d.settlements.length ? '<h4 class="h6 mt-3">Payments</h4>' + d.settlements.map(s => `<div class="small border-top py-1">${esc(s.from_name)} → ${esc(s.to_name)} ${rm(s.amount)} · ${s.status}${s.can_confirm ? ` <button class="btn btn-sm btn-primary" data-pay="${s.id}">Confirm received</button>` : ""}</div>`).join("") : ""}</div>
  <div class="card p-3"><h3 class="h6">Expenses</h3>${d.expenses.map(e => `<div class="border-top py-2 small"><div class="d-flex justify-content-between"><span><strong>${esc(e.description)}</strong> · ${e.date} · paid by ${esc(e.paid_by_name)}</span><span>${rm(e.amount)} ${e.can_delete ? `<button class="btn btn-sm btn-light" data-del="${e.id}">🗑️</button>` : ""}</span></div><div class="text-muted">${e.splits.map(s => `${esc(s.name)} ${rm(s.share)}`).join(" · ")}</div></div>`).join("") || '<div class="text-muted small">No shared expenses yet.</div>'}</div>`;
  const rel = fn => async ev => { try { await fn(ev); open(id); loadList(); } catch (x) { fail(x); } };
  $("#inv").onsubmit = ev => { ev.preventDefault(); rel(async () => { await api(`/api/groups/${id}/invite`, { method: "POST", body: Object.fromEntries(new FormData(ev.target)) }); toast("Invitation sent"); })(ev); };
  $("#ccopy").onclick = async () => { const t = $("#icode").textContent; try { await navigator.clipboard.writeText(t); } catch (x) { } toast("Code copied: " + t); };
  if ($("#creset")) $("#creset").onclick = e => confirm("Make a new code? The old code stops working.") && rel(async () => { await api(`/api/groups/${id}/code/reset`, { method: "POST" }); toast("New code made"); })(e);
  $("#st").onchange = () => { const c = $("#st").value === "custom"; $("#custom").classList.toggle("d-none", !c); $("#parts").classList.toggle("d-none", c); };
  $("#gx").onsubmit = ev => {
    ev.preventDefault();
    rel(async () => {
      const b = Object.fromEntries(new FormData(ev.target));
      if (b.split_type === "custom") { b.custom_shares = {}; $$("[data-c]").forEach(i => { if (i.value) b.custom_shares[i.dataset.c] = i.value; }); }
      else b.participants = $$("[data-p]").filter(i => i.checked).map(i => +i.dataset.p);
      await api(`/api/groups/${id}/expenses`, { method: "POST", body: b }); toast("Expense split");
    })(ev);
  };
  $$("[data-del]").forEach(b => b.onclick = e => confirm("Delete this expense for everyone?") && rel(() => api(`/api/groups/${id}/expenses/${b.dataset.del}`, { method: "DELETE" }))(e));
  $$("[data-s]").forEach(b => b.onclick = e => { const s = JSON.parse(b.dataset.s); rel(() => api(`/api/groups/${id}/settlements`, { method: "POST", body: { from_user: s.from_user, to_user: s.to_user, amount: s.amount } }))(e); });
  $$("[data-pay]").forEach(b => b.onclick = e => rel(() => api(`/api/settlements/${b.dataset.pay}/paid`, { method: "POST" }))(e));
}
$("#gnew").addEventListener("submit", async e => {
  e.preventDefault();
  try { const r = await api("/api/groups", { method: "POST", body: Object.fromEntries(new FormData(e.target)) }); e.target.reset(); await loadList(); open(r.id); } catch (x) { fail(x); }
});
$("#gjoin").addEventListener("submit", async e => {
  e.preventDefault();
  try { const r = await api("/api/groups/join", { method: "POST", body: Object.fromEntries(new FormData(e.target)) }); e.target.reset(); toast("Joined the group"); await loadList(); open(r.id); } catch (x) { fail(x); }
});
loadList();
