"use strict";
function review(r) {
  const low = r.confidence < 0.6;
  $("#review").innerHTML = `${r.ocr_available === false ? '<div class="alert alert-warning small">OCR engine (Tesseract) is not installed on this server. Paste the receipt text instead, or fill the fields manually.</div>' : ""}
   <div class="mb-2 small">Engine: <strong>${esc(r.ocr_engine || r.engine || "?")}</strong> · Confidence: <strong class="${low ? "text-bad" : "text-ok"}">${Math.round((r.confidence || 0) * 100)}%</strong> ${low ? "– please check every field" : ""}${r.category_reason ? `<br>Category: ${esc(r.category_reason)}` : ""}</div>
   <form id="rf" class="row g-2"><div class="col-md-6"><label class="form-label small">Merchant</label><input class="form-control" name="merchant" value="${esc(r.merchant ?? "")}"></div>
   <div class="col-md-6"><label class="form-label small">Total (RM)</label><input class="form-control" name="total" type="number" step="0.01" min="0.01" required value="${esc(r.total ?? "")}"></div>
   <div class="col-md-6"><label class="form-label small">Date</label><input class="form-control" name="date" type="date" value="${esc(r.receipt_date ?? r.date ?? "")}"></div>
   <div class="col-md-6"><label class="form-label small">Category</label><select class="form-select" name="category">${catOptions(r.category_suggested || r.category || "other")}</select></div>
   ${r.raw_text ? `<div class="col-12"><details><summary class="small">Recognised text</summary><pre class="small">${esc(r.raw_text)}</pre></details></div>` : ""}
   <div class="col-12"><button class="btn btn-primary">Confirm &amp; save expense</button> <button type="button" class="btn btn-light" id="rdel">Discard</button></div></form>
   <div class="form-text">If you change the category, I remember it for this merchant next time.</div>`;
  $("#rf").onsubmit = async e => { e.preventDefault(); try { const t = await api(`/api/receipts/${r.id}/confirm`, { method: "POST", body: Object.fromEntries(new FormData(e.target)) }); (t.alerts || []).forEach(a => toast(a.message, "warning")); toast("Expense saved"); $("#review").textContent = "Saved. Scan another receipt."; hist(); } catch (x) { fail(x); } };
  $("#rdel").onclick = async () => { try { await api("/api/receipts/" + r.id, { method: "DELETE" }); $("#review").textContent = "Discarded."; hist(); } catch (x) { fail(x); } };
}
$("#up").addEventListener("submit", async e => { e.preventDefault(); $("#review").textContent = "Reading receipt…"; try { review(await api("/api/receipts", { method: "POST", body: new FormData(e.target) })); hist(); } catch (x) { fail(x); $("#review").textContent = ""; } });
$("#txt").addEventListener("submit", async e => { e.preventDefault(); try { review(await api("/api/receipts/text", { method: "POST", body: Object.fromEntries(new FormData(e.target)) })); hist(); } catch (x) { fail(x); } });
async function hist() {
  const r = await api("/api/receipts");
  $("#engine").textContent = r.ocr_available ? "Tesseract OCR is available. Always check the extracted fields before saving." : "Tesseract OCR is not installed on this server, so use the paste-text option (see README to install).";
  $("#hist").innerHTML = r.items.length ? `<table class="table table-sm small"><tbody>${r.items.map(i => `<tr><td>${esc(i.receipt_date || "")}</td><td>${esc(i.merchant || "?")}</td><td class="text-end">${i.total != null ? rm(i.total) : "–"}</td><td>${esc(i.status)}</td></tr>`).join("")}</tbody></table>` : '<div class="text-muted small">No receipts yet.</div>';
}
hist();
