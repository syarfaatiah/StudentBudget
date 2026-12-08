"use strict";
$("#form").addEventListener("submit", async ev => {
  ev.preventDefault();
  const d = Object.fromEntries(new FormData(ev.target));
  $("#err").textContent = "";
  try {
    const r = await api(ev.target.dataset.mode === "register" ? "/api/auth/register" : "/api/auth/login", { method: "POST", body: d });
    location.href = r.redirect || "/dashboard";
  } catch (e) { $("#err").textContent = e.message; }
});
