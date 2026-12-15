(() => {
  "use strict";
  const form = document.getElementById("encuesta-form");
  const status = document.getElementById("encuesta-status");
  const button = form.querySelector("button");
  let token = "";
  for (const kind of ["sessionStorage", "localStorage"]) {
    try { token = window[kind].getItem("co_public_session_v1") || ""; } catch (_) {}
    if (token) break;
  }
  const endpoint = "/encuesta/voto";
  const missing = "Para votar, ingresá con tu cuenta de la calculadora y volvé a abrir la encuesta.";
  const saved = "Tu voto ya quedó registrado. Se permite un voto por cuenta.";
  const headers = () => ({Authorization: "Bearer " + token});
  const report = (response, data) => {
    if (response.status === 401) status.textContent = missing;
    else if (response.status === 403) status.textContent = typeof data.detail === "string" ? data.detail : "Tu cuenta no puede participar en esta encuesta.";
    else if (response.status === 409 || (response.ok && data.voted)) status.textContent = saved;
    else if (!response.ok) status.textContent = typeof data.detail === "string" ? data.detail : "No pudimos abrir la encuesta. Probá de nuevo.";
    else status.textContent = "";
  };
  form.addEventListener("submit", async event => {
    event.preventDefault();
    button.disabled = true;
    let locked = false;
    try {
      const response = await fetch(endpoint, {method:"POST", headers:headers(), body:new URLSearchParams(new FormData(form)), cache:"no-store", credentials:"omit"});
      const data = await response.json().catch(() => ({}));
      if (response.status === 201) status.textContent = "Gracias, tu voto quedó guardado.";
      else report(response, data);
      locked = [201,401,403,409].includes(response.status);
      if (locked) form.hidden = true;
    } catch (_) {
      status.textContent = "No pudimos confirmar tu voto. Podés reintentar sin que se cuente dos veces.";
    } finally {
      button.disabled = locked;
    }
  });
  if (!token) { status.textContent = missing; return; }
  fetch(endpoint, {headers:headers(), cache:"no-store", credentials:"omit"})
    .then(async response => {
      const data = await response.json().catch(() => ({}));
      report(response, data);
      if (response.ok && data.voted === false) {
        const profiles = {empleado:"Empleado/a", estudio:"Estudio contable", empresa:"Empresa"};
        document.getElementById("encuesta-profile").textContent = profiles[data.profile] || "";
        form.hidden = false;
        button.disabled = false;
      }
    })
    .catch(() => { status.textContent = "No pudimos abrir la encuesta. Probá de nuevo."; });
})();
