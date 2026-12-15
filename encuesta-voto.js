(() => {
  "use strict";
  const form = document.getElementById("encuesta-form");
  const status = document.getElementById("encuesta-status");
  if (!form || !status) return;
  const dialog = document.getElementById("encuesta-dialog");
  const button = form.querySelector("button");
  const endpoint = "/encuesta/voto";
  const missing = "Para votar, ingresá con tu cuenta de la calculadora y volvé a abrir la encuesta.";
  const saved = "Tu voto ya quedó registrado. Se permite un voto por cuenta.";
  let sent = false, submitting = false, seq = 0, focusBefore = null;
  const profiles = {empleado:"Empleado/a", estudio:"Estudio contable", empresa:"Empresa"};
  function tokenNow(){
    for(const kind of ["sessionStorage","localStorage"]){
      try{const v=window[kind].getItem("co_public_session_v1");if(v) return v;}catch(_){}
    }
    return "";
  }
  const headers = token => ({Authorization:"Bearer "+token});
  function completed(message){
    sent = true;
    form.hidden = true;
    status.textContent = message;
    if (dialog && dialog.open){
      const announcement = document.getElementById("encuesta-confirmacion");
      if (announcement) announcement.textContent = message;
      dialog.close();
      if (focusBefore && focusBefore.isConnected) focusBefore.focus();
    }
  }
  if (dialog) dialog.addEventListener("cancel", event => event.preventDefault());
  function explain(response,data){
    if(response.status===401) status.textContent = missing;
    else if(typeof data.detail==="string") status.textContent=data.detail;
    else if(response.status===403) status.textContent="Tu cuenta no puede participar en esta encuesta.";
    else status.textContent="No pudimos abrir la encuesta. Probá de nuevo.";
  }
  async function refresh(){
    if (sent || submitting || dialog?.open) return;
    const generation = ++seq;
    const token = tokenNow();
    if(!token){if(!dialog) status.textContent=missing;return;}
    try{
      const response=await fetch(endpoint,{headers:headers(token),cache:"no-store",credentials:"omit"});
      const data=await response.json().catch(()=>({}));
      if(generation!==seq || token!==tokenNow() || sent || submitting) return;
      if(!response.ok){if(!dialog) explain(response,data);return;}
      if(data.voted===true){completed(saved);return;}
      if(data.voted!==false || !profiles[data.profile]) return;
      document.getElementById("encuesta-profile").textContent = profiles[data.profile];
      status.textContent="";
      form.hidden=false;
      button.disabled=false;
      if(dialog && !dialog.open){
        focusBefore=document.activeElement;
        dialog.showModal();
        document.getElementById("encuesta-titulo").focus();
      }
    }catch(_){if(!dialog)status.textContent="No pudimos abrir la encuesta. Probá de nuevo.";}
  }
  form.addEventListener("submit", async event => {
    event.preventDefault();
    const token=tokenNow();
    if(!token){status.textContent=missing;return;}
    if(sent || submitting) return;
    submitting=true;
    button.disabled=true;
    try{
      const response=await fetch(endpoint,{method:"POST",headers:headers(token),body:new URLSearchParams(new FormData(form)),cache:"no-store",credentials:"omit"});
      const data=await response.json().catch(()=>({}));
      if(response.status===201 && data.voted===true) completed("Gracias, tu voto quedó guardado.");
      else if(response.status===409 && data.voted===true) completed(saved);
      else explain(response,data);
    }catch(_){
      status.textContent="No pudimos confirmar tu voto. Podés reintentar sin que se cuente dos veces.";
    }finally{
      submitting=false;
      button.disabled=sent;
    }
  });
  if(dialog) {
    document.addEventListener("co-account-updated",refresh);
    window.addEventListener("pageshow",event=>{if(event.persisted)refresh();});
  }
  refresh();
})();
