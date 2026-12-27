/* Calculadora de Comercio. Generación local, sin enviar recibos a otros servidores. */
(function () {
  "use strict";
  const VERSION = "/receipt-export/v1/";
  const vendors = ["html2canvas.min.js", "jspdf.umd.min.js", "jszip.min.js"];
  let loading;
  function loadScript(name) {
    return new Promise((resolve, reject) => {
      const script = document.createElement("script");
      script.src = VERSION + name;
      script.async = false;
      script.onload = resolve;
      script.onerror = () => { script.remove(); reject(new Error("No se pudo cargar el generador de recibos. Volvé a intentar.")); };
      document.head.appendChild(script);
    });
  }
  async function libraries() {
    if (window.html2canvas && window.jspdf?.jsPDF && window.JSZip) return;
    if (!loading) loading = (async () => {
      for (let i=0;i<vendors.length;i++) {
        if (![window.html2canvas, window.jspdf?.jsPDF, window.JSZip][i]) await loadScript(vendors[i]);
      }
      if (!window.html2canvas || !window.jspdf?.jsPDF || !window.JSZip) throw new Error("No se pudo iniciar el generador de recibos.");
    })().catch(err => { loading = null; throw err; });
    return loading;
  }
  function safePart(value, fallback) {
    const part = String(value || "").normalize("NFD").replace(/[\u0300-\u036f]/g,"").replace(/[^A-Za-z0-9_-]+/g,"_").replace(/^_+|_+$/g,"").slice(0,65);
    return part || fallback;
  }
  function uniqueFileName(used, record, employee, period, index) {
    const legajo = safePart(employee.file_number,"sin-legajo");
    const name = safePart(employee.full_name || record.full_name,"empleado");
    const month = safePart(period.period || record.period,"periodo");
    const type = safePart(({monthly:"mensual",sac:"sac",vacation:"vacaciones",final:"final"})[period.payroll_type] || period.payroll_type,"recibo");
    const base = "Legajo-" + legajo + "_" + name + "_" + month + "_" + type;
    let filename = base + ".pdf";
    for (let n=2;used.has(filename.toLowerCase());n++) filename = base+"_"+n+".pdf";
    used.add(filename.toLowerCase());
    return filename;
  }
  function assertAsset(source) {
    if (!source) return;
    if (/^data:image\/(?:png|jpe?g|webp);base64,[A-Za-z0-9+/=\r\n]+$/i.test(source)) return;
    let url;
    try { url = new URL(String(source), location.origin); } catch (_) { throw new Error("Una imagen del recibo no es válida."); }
    if (url.origin !== location.origin || !/^https?:$/.test(url.protocol)) throw new Error("Un recibo tiene un logo o firma externa. Cargá la imagen desde la ficha de la empresa o usá la impresión habitual.");
  }
  function safeAssets(snapshot) {
    const settings = snapshot.company.settings || {};
    assertAsset(settings.logo_image || settings.logo_url);
    if (settings.signature_enabled) assertAsset(settings.signature_image);
  }
  async function receiptFrame(html) {
    const frame = document.createElement("iframe");
    frame.setAttribute("aria-hidden","true");
    frame.setAttribute("tabindex","-1");
    frame.setAttribute("sandbox","allow-same-origin");
    frame.style.cssText="position:fixed;left:-10000px;top:0;width:820px;height:1300px;border:0;pointer-events:none";
    // Sólo estilos e imágenes locales; el modelo no ejecuta scripts.
    frame.srcdoc = html.replace("<head>","<head><meta http-equiv=\"Content-Security-Policy\" content=\"default-src 'none'; img-src data: 'self'; style-src 'unsafe-inline'; font-src 'self'\">");
    const ready = new Promise((resolve,reject) => {
      const timer=setTimeout(()=>reject(new Error("El recibo tardó demasiado en abrirse.")),15000);
      frame.onload=()=>{clearTimeout(timer);resolve();};
      frame.onerror=()=>{clearTimeout(timer);reject(new Error("No se pudo abrir la vista imprimible."));};
    });
    document.body.appendChild(frame);
    try {
      await ready;
      const doc=frame.contentDocument;
      if(!doc || doc.querySelectorAll(".sheet").length!==2) throw new Error("No se pudieron preparar el original y el duplicado.");
      await doc.fonts?.ready;
      for(const img of doc.images) {
        try { await img.decode(); } catch (_) { throw new Error("No se pudo cargar el logo o la firma del recibo."); }
        if(!img.naturalWidth) throw new Error("No se pudo cargar una imagen del recibo.");
      }
      return frame;
    } catch(err) { frame.remove(); throw err; }
  }
  function pageCuts(sheet, canvas) {
    const rect=sheet.getBoundingClientRect();
    const ratio=canvas.height/rect.height;
    const pagePixels=Math.floor(canvas.width*285/198);
    const candidates=[0,canvas.height];
    for (const block of sheet.querySelectorAll(".admin-sheet > *,tr,.receipt-head,.receipt-period-grid,.receipt-employee-grid,.receipt-labor-grid")) {
      const b=block.getBoundingClientRect();
      if(b.height>0) candidates.push(Math.max(0,Math.min(canvas.height,Math.round((b.bottom-rect.top)*ratio))));
    }
    const cuts=[0];let pos=0;
    while(canvas.height-pos>pagePixels){
      const valid=candidates.filter(v=>v>pos+4 && v<=pos+pagePixels);
      if(!valid.length) throw new Error("El recibo es demasiado extenso para dividirlo sin cortar datos. Usá la impresión habitual.");
      pos=Math.max(...valid);cuts.push(pos);
    }
    cuts.push(canvas.height);
    return cuts;
  }
  function getTextLayer(sheet) {
    const doc=sheet.ownerDocument,win=doc.defaultView,root=sheet.getBoundingClientRect(),walker=doc.createTreeWalker(sheet,win.NodeFilter.SHOW_TEXT);
    const values=[];
    while(walker.nextNode()) {
      const node=walker.currentNode,parent=node.parentElement;
      if(!parent||parent.closest("style,script")||!node.nodeValue.trim()) continue;
      const style=win.getComputedStyle(parent);
      if(style.display==="none"||style.visibility==="hidden") continue;
      const range=doc.createRange();range.selectNodeContents(node);
      const r=range.getBoundingClientRect();
      const text=node.nodeValue.replace(/\s+/g," ").trim().replace(/[\u0000-\u001F\u007F]/g,"");
      if(r.width>0&&r.height>0&&text)values.push({text,x:r.left-root.left,y:r.top-root.top,font:parseFloat(style.fontSize)||8,bold:parseInt(style.fontWeight,10)>=700,copyText:!!parent.closest(".receipt-copy-label,.receipt-copy-role")});
    }
    return {values,width:root.width,height:root.height};
  }
  async function rasterizeReceiptChart(sheet) {
    for(const svg of sheet.querySelectorAll("svg.anexo-pie-svg")){
      const rect=svg.getBoundingClientRect(),clone=svg.cloneNode(true);
      clone.setAttribute("xmlns","http://www.w3.org/2000/svg");
      clone.setAttribute("width","480");clone.setAttribute("height","480");
      const xml=new XMLSerializer().serializeToString(clone);
      const image=new Image();
      image.src="data:image/svg+xml;charset=utf-8,"+encodeURIComponent(xml);
      await image.decode();
      const chart=document.createElement("canvas");chart.width=480;chart.height=480;
      chart.getContext("2d").drawImage(image,0,0,480,480);
      const png=sheet.ownerDocument.createElement("img");
      png.className="anexo-pie-svg";png.alt="Gráfico de composición salarial";
      png.style.width=rect.width+"px";png.style.height=rect.height+"px";
      png.src=chart.toDataURL("image/png");svg.replaceWith(png);await png.decode();
      chart.width=0;chart.height=0;
    }
  }
  function copyIndependentMarkup(sheet){
    const clone=sheet.cloneNode(true);
    for(const n of clone.querySelectorAll(".receipt-copy-label,.receipt-copy-role"))n.textContent="";
    return clone.innerHTML;
  }
  async function renderReceiptSheet(sheet,hideCopyLabels) {
    await rasterizeReceiptChart(sheet);
    if(hideCopyLabels)for(const n of sheet.querySelectorAll(".receipt-copy-label,.receipt-copy-role"))n.style.visibility="hidden";
    const geometry=sheet.getBoundingClientRect();
    if(geometry.height*3>24000)throw new Error("El recibo es demasiado extenso para exportar. Usá la impresión habitual.");
    const canvas=await window.html2canvas(sheet,{scale:3,backgroundColor:"#fff",logging:false,useCORS:false,allowTaint:false,imageTimeout:15000,windowWidth:820,windowHeight:1300});
    if(!canvas.width||!canvas.height)throw new Error("No se pudo renderizar el recibo.");
    return {canvas,cuts:pageCuts(sheet,canvas)};
  }
  async function receiptPdf(html, assertCurrent) {
    const frame=await receiptFrame(html);
    try {
      const pdf=new window.jspdf.jsPDF({orientation:"portrait",unit:"mm",format:"a4",compress:true,putOnlyUsedFonts:true});
      pdf.setProperties({title:"Recibo de haberes",creator:"Calculadora de Comercio"});
      const sheets=[...frame.contentDocument.querySelectorAll(".sheet")];
      const layers=sheets.map(getTextLayer);
      const shared=copyIndependentMarkup(sheets[0])===copyIndependentMarkup(sheets[1])&&Math.abs(layers[0].height-layers[1].height)<1;
      let page=0,rendered=null;const pngs=new Map();
      for(let copy=0;copy<sheets.length;copy++){
        assertCurrent();
        const sheet=sheets[copy],layer=layers[copy];
        if(!rendered||!shared)rendered=await renderReceiptSheet(sheet,shared);
        const {canvas,cuts}=rendered,mmPerPixel=198/canvas.width,cssToMm=198/layer.width,py=canvas.height/layer.height;
        for(let i=0;i<cuts.length-1;i++){
          assertCurrent();
          const top=cuts[i],height=cuts[i+1]-top;
          if(page++)pdf.addPage();
          const alias="recibo-"+(shared?0:copy)+"-"+i;
          if(!shared||copy===0){
            let pageCanvas=canvas;
            if(top!==0||height!==canvas.height){
              pageCanvas=document.createElement("canvas");pageCanvas.width=canvas.width;pageCanvas.height=height;
              pageCanvas.getContext("2d").drawImage(canvas,0,top,canvas.width,height,0,0,canvas.width,height);
            }
            const encoded=pageCanvas.toDataURL("image/png");if(shared)pngs.set(i,encoded);pdf.addImage(encoded,"PNG",6,6,198,height*mmPerPixel,alias,"FAST");
            if(pageCanvas!==canvas){pageCanvas.width=0;pageCanvas.height=0;}
          }else{
            pdf.addImage(pngs.get(i),"PNG",6,6,198,height*mmPerPixel,alias,"FAST");
          }
          for(const item of layer.values){
            const y=item.y*py;
            if(y<top||y>=top+height)continue;
            pdf.setFont("helvetica",item.bold?"bold":"normal");
            pdf.setFontSize(Math.max(4,Math.min(30,item.font*cssToMm*72/25.4)));
            pdf.setTextColor(17,17,17);
            pdf.text(item.text,6+Math.max(0,item.x)*cssToMm,6+(y-top)*mmPerPixel,{baseline:"top",renderingMode:shared&&item.copyText?"fill":"invisible"});
          }
        }
        if(!shared||copy===sheets.length-1){canvas.width=0;canvas.height=0;rendered=null;}
      }
      if(page<2)throw new Error("El PDF no contiene ambos ejemplares.");
      return pdf.output("arraybuffer");
    } finally { frame.remove(); }
  }
  async function buildArchive({records,snapshotFor,documentFor,assertCurrent,progress}){
    await libraries();assertCurrent();
    const zip=new window.JSZip(),used=new Set();
    for(let index=0;index<records.length;index++){
      assertCurrent();
      const record=records[index],snapshot=snapshotFor(record);
      safeAssets(snapshot);
      progress(index,records.length,"pdf");
      let bytes;
      try { bytes=await receiptPdf(documentFor(record),assertCurrent); }
      catch(err){ throw new Error("Legajo "+safePart(snapshot.employee.file_number,String(index+1))+": "+err.message); }
      assertCurrent();
      zip.file(uniqueFileName(used,record,snapshot.employee,snapshot.period,index),bytes);
      progress(index+1,records.length,"pdf");
      await new Promise(resolve=>setTimeout(resolve,0));
    }
    assertCurrent();
    const blob=await zip.generateAsync({type:"blob",compression:"STORE",streamFiles:true},meta=>{
      assertCurrent();progress(meta.percent,100,"zip");
    });
    assertCurrent();return blob;
  }
  function saveBlob(blob,filename){
    const url=URL.createObjectURL(blob),a=document.createElement("a");
    a.href=url;a.download=filename;document.body.appendChild(a);a.click();a.remove();
    setTimeout(()=>URL.revokeObjectURL(url),60000);
  }
  window.ReceiptZipExport={buildArchive,saveBlob,safePart};
})();