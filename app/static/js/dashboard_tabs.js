"use strict";
/* Dashboard sections: one visible at a time (keeps the page short). Remembers the tab in the URL hash. */
(() => {
  const bar = $("#dp-tabs"); if (!bar) return;
  const names = ["overview", "insights", "ai", "activity"];
  function show(name) {
    if (!names.includes(name)) name = "overview";
    names.forEach(n => { $("#pane-" + n).classList.toggle("d-none", n !== name); });
    bar.querySelectorAll("button").forEach(b => b.setAttribute("aria-selected", b.dataset.tab === name));
    if (history.replaceState) history.replaceState(null, "", "#" + name);
    window.dispatchEvent(new Event("resize"));   // charts drawn while hidden re-measure
  }
  bar.addEventListener("click", e => { const b = e.target.closest("button[data-tab]"); if (b) show(b.dataset.tab); });
  bar.addEventListener("keydown", e => {
    if (!["ArrowLeft", "ArrowRight"].includes(e.key)) return;
    const cur = names.indexOf((bar.querySelector("[aria-selected=true]") || {}).dataset?.tab);
    const nxt = names[(cur + (e.key === "ArrowRight" ? 1 : names.length - 1)) % names.length];
    show(nxt); bar.querySelector(`[data-tab=${nxt}]`).focus();
  });
  show(location.hash.slice(1));
})();
