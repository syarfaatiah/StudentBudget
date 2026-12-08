"use strict";
async function load() {
  const r = await api("/api/debts");
  $("#iowe").textContent = rm(r.i_owe);
  $("#owedme").textContent = rm(r.owed_to_me);
  $("#list").innerHTML = r.items.map(d => {
    const settled = !!d.settled_at;
    const who = d.direction === "owe" ? `You owe <strong>${esc(d.person)}</strong>` : `<strong>${esc(d.person)}</strong> owes you`;
    const amt = settled ? `${rm(d.amount)} · settled ${esc(d.settled_at)}` : `${rm(d.remaining)} left` + (d.paid > 0 ? ` of ${rm(d.amount)}` : "");
    const act = settled ? "" : `<button class="btn btn-sm btn-outline-success me-1" data-pay="${d.id}">Settle</button>`;
    return `<div class="d-flex justify-content-between align-items-center border-bottom py-2 ${settled ? "opacity-50" : ""}"><div>${who}<div class="small text-muted">${amt} · added ${esc(d.created_at)}</div></div><div>${act}<button class="btn btn-sm btn-light" data-del="${d.id}" title="Delete">✕</button></div></div>`;
  }).join("") || '<div class="text-muted">No debts recorded.</div>';
  $$("[data-pay]").forEach(b => b.onclick = async () => {
    const v = prompt("Amount paid (RM)? Leave empty to settle in full.\nThis is recorded in your ledger: money you paid is an expense, money you received is income.", "");
    if (v === null) return;
    try {
      const r = await api(`/api/debts/${b.dataset.pay}/pay`, { method: "POST", body: { amount: v } });
      toast(`${r.direction === "owe" ? "Paid" : "Received"} ${rm(r.paid)}. New balance ${rm(r.balance)}.`);
      load();
    } catch (e) { fail(e); }
  });
  $$("[data-del]").forEach(b => b.onclick = async () => {
    if (!confirm("Delete this entry?")) return;
    try { await api(`/api/debts/${b.dataset.del}`, { method: "DELETE" }); load(); } catch (e) { fail(e); }
  });
}
$("#add").addEventListener("submit", async e => {
  e.preventDefault();
  try { await api("/api/debts", { method: "POST", body: Object.fromEntries(new FormData(e.target)) }); e.target.reset(); load(); toast("Debt saved."); } catch (x) { fail(x); }
});
load();
