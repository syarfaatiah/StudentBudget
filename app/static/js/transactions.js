"use strict";
let offset = 0, last = {};
$("select[name=category]").insertAdjacentHTML("beforeend", catOptions());
async function load(reset = true) {
  if (reset) { offset = 0; $("#rows").innerHTML = ""; }
  const p = new URLSearchParams({ ...last, limit: 30, offset });
  [...p.keys()].forEach(k => { if (!p.get(k)) p.delete(k); });
  let r; try { r = await api("/api/transactions?" + p); } catch (e) { return fail(e); }
  $("#summary").textContent = `${r.count} transaction(s) matching · total ${rm(r.total)}`;
  r.items.forEach(t => {
    const tr = document.createElement("tr");
    tr.innerHTML = `<td>${t.date}</td><td><span class="chip">${esc(t.category)}</span></td><td>${esc(t.description || t.merchant || "")}${t.source !== "manual" ? ` <span class="badge text-bg-light">${esc(t.source)}</span>` : ""}${t.is_sample ? ' <span class="badge text-bg-warning">sample</span>' : ""}</td>
      <td class="small">${t.place_id ? `<a target="_blank" rel="noopener" href="https://www.google.com/maps/place/?q=place_id:${encodeURIComponent(t.place_id)}">${esc(t.location_name || "map")}</a>` : esc(t.location_name || "")}</td>
      <td class="text-end">${rm(t.amount)}</td><td class="text-end text-nowrap">${t.source === "group" ? "" : '<button class="btn btn-sm btn-light e">✏️</button> <button class="btn btn-sm btn-light d">🗑️</button>'}</td>`;
    const e = tr.querySelector(".e"), d = tr.querySelector(".d");
    if (e) e.onclick = () => form("Edit expense", t);
    if (d) d.onclick = async () => { if (confirm("Delete this transaction?")) try { await api("/api/transactions/" + t.id, { method: "DELETE" }); toast("Deleted"); load(); } catch (x) { fail(x); } };
    $("#rows").appendChild(tr);
  });
  offset += r.items.length; $("#more").classList.toggle("d-none", offset >= r.count);
  if (!r.items.length && reset) $("#rows").innerHTML = '<tr><td colspan="6" class="text-muted">No transactions match.</td></tr>';
}
$("#filter").addEventListener("submit", e => { e.preventDefault(); last = Object.fromEntries(new FormData(e.target)); load(); });
$("#reset").addEventListener("click", () => { last = {}; setTimeout(() => load(), 0); });
$("#more").onclick = () => load(false);
const modal = new bootstrap.Modal($("#modal")); let mode = null;
function form(title, t = {}) {
  mode = { kind: "tx", id: t.id };
  $("#mtitle").textContent = title;
  $("#mbody").innerHTML = `<div class="row g-2"><div class="col-6"><label class="form-label small">Amount (RM)</label><input class="form-control" name="amount" type="number" step="0.01" min="0.01" required value="${esc(t.amount ?? "")}"></div>
   <div class="col-6"><label class="form-label small">Category</label><select class="form-select" name="category">${catOptions(t.category || "food")}</select></div>
   <div class="col-6"><label class="form-label small">Date</label><input class="form-control" name="date" type="date" value="${esc(t.date || new Date().toISOString().slice(0, 10))}"></div>
   <div class="col-6"><label class="form-label small">Merchant</label><input class="form-control" name="merchant" maxlength="60" value="${esc(t.merchant ?? "")}"></div>
   <div class="col-12"><label class="form-label small">Description</label><input class="form-control" name="description" maxlength="120" value="${esc(t.description ?? "")}"></div>
   </div>`;
  modal.show();
}
$("#add-btn").onclick = () => form("Add expense");
$("#inc-btn").onclick = () => incForm();
function incForm(i = {}) {
  mode = { kind: "inc", id: i.id }; $("#mtitle").textContent = i.id ? "Edit income" : "Add income";
  $("#mbody").innerHTML = `<div class="row g-2"><div class="col-6"><label class="form-label small">Amount (RM)</label><input class="form-control" name="amount" type="number" step="0.01" min="0.01" required value="${esc(i.amount ?? "")}"></div><div class="col-6"><label class="form-label small">Date</label><input class="form-control" name="date" type="date" value="${esc(i.date || new Date().toISOString().slice(0, 10))}"></div><div class="col-6"><label class="form-label small">Source</label><input class="form-control" name="source" value="${esc(i.source || "allowance")}" maxlength="40"></div><div class="col-6"><label class="form-label small">Note</label><input class="form-control" name="note" value="${esc(i.note || "")}" maxlength="120"></div></div>`;
  modal.show();
}
$("#mform").addEventListener("submit", async e => {
  e.preventDefault();
  const body = Object.fromEntries(new FormData(e.target));
  try {
    if (mode.kind === "inc") await api(mode.id ? "/api/income/" + mode.id : "/api/income", { method: mode.id ? "PUT" : "POST", body });
    else {
      let r;
      try { r = await api(mode.id ? "/api/transactions/" + mode.id : "/api/transactions", { method: mode.id ? "PUT" : "POST", body }); }
      catch (x) {   // double-submit guard: the same expense was saved seconds ago; ask before saving a second one
        if (!mode.id && /^Duplicate/.test(x.message) && confirm("You just saved an identical expense. Save it again?")) r = await api("/api/transactions", { method: "POST", body: { ...body, force: true } });
        else throw x;
      }
      (r.alerts || []).forEach(a => toast(a.message, a.level >= 100 ? "danger" : "warning"));
    }
    modal.hide(); toast("Saved"); load(); loadIncome();
  } catch (x) { fail(x); }
});
async function loadIncome() {
  const r = await api("/api/income");
  $("#income").innerHTML = r.items.length ? `<table class="table table-sm"><tbody>${r.items.slice(0, 10).map(i => `<tr><td>${i.date}</td><td>${esc(i.source)}</td><td>${esc(i.note || "")}</td><td class="text-end text-ok">${rm(i.amount)}</td><td class="text-end text-nowrap"><button class="btn btn-sm btn-light ei" data-id="${i.id}" aria-label="Edit income">✏️</button> <button class="btn btn-sm btn-light" data-id="${i.id}" aria-label="Delete income">🗑️</button></td></tr>`).join("")}</tbody></table>` : '<div class="text-muted small">No income recorded. Set your allowance in Profile or add income here.</div>';
  $$("#income .ei").forEach(b => b.onclick = () => incForm(r.items.find(x => String(x.id) === b.dataset.id)));
  $$("#income button:not(.ei)").forEach(b => b.onclick = async () => { if (confirm("Delete this income entry?")) { try { await api("/api/income/" + b.dataset.id, { method: "DELETE" }); loadIncome(); } catch (e) { fail(e); } } });
}
load(); loadIncome();
