export const HISTORY_HEADERS=['CUIT_EMPRESA','CUIL','PERIODO','REMUNERATIVO','NR_COMPUTABLE','NR_NO_COMPUTABLE','DESCUENTOS','NETO'];
export const digits=v=>String(v??'').replace(/\D/g,'');
export function validTax(v){const d=digits(v);if(d.length!==11)return false;let c=11-Array.from(d.slice(0,10)).reduce((s,n,i)=>s+Number(n)*[5,4,3,2,7,6,5,4,3,2][i],0)%11;return Number(d[10])===(c===11?0:c===10?9:c);}
const tidy=s=>String(s??'').replace(/\s+/g,' ').trim();
function field(text,start,end){
 const m=text.match(new RegExp(start+'\\s*:?\\s*([\\s\\S]*?)(?='+end+'|$)','i'));
 return m?tidy(m[1]).replace(/^[:;\-–]+\s*/,''):'';
}
export function isoDate(s){
 const t=tidy(s);
 let m=t.match(/^(\d{1,2})[\/.\-](\d{1,2})[\/.\-](\d{4})$/),iso;
 if(m)iso=m[3]+'-'+m[2].padStart(2,'0')+'-'+m[1].padStart(2,'0');
 else if(/^\d{4}-\d{2}-\d{2}$/.test(t))iso=t;
 else return '';
 const d=new Date(iso+'T00:00:00Z');
 return !isNaN(d)&&d.toISOString().slice(0,10)===iso&&iso>='1900-01-01'?iso:'';
}
const labels='(?:CUIT|CUIL|Fecha\\s+(?:Inicio|Cese)|Obra\\s+Social|Modalidad\\s+de\\s+contrato|Situaci[oó]n\\s+de\\s+Revista|ART\\s+vigente|R[eé]gimen|Contrato|Agropecuario|Tipo\\s+servicio|Convenio\\s+colectivo|Categor[ií]a|Puesto|Retrib(?:\\.|uci[oó]n)?\\s*pactada|Mod\\.?\\s*Liq\\.?|Domicilio\\s+de\\s+explotaci[oó]n|Actividad\\s+econ[oó]mica|Clave|Fecha\\s*[-–]\\s*hora\\s+de\\s+env[ií]o)\\s*:';
const idPattern='(?:\\d{2}\\s*[-–]\\s*\\d{8}\\s*[-–]\\s*\\d|\\d{11})';
export function parseAltaText(text,employerCuit){
 const clean=tidy(text),target=digits(employerCuit);
 if(!validTax(target))throw Error('CUIT de la empresa no válido.');
 const parts=clean.split(/(?=CONSTANCIA\s+DEL\s+TRABAJADOR)/i).filter(t=>/CONSTANCIA\s+DEL\s+TRABAJADOR/i.test(t));
 if(!parts.length)throw Error('No se reconoció una constancia de alta de Simplificación Registral. Usá el PDF original de ARCA, no una foto o un recibo.');
 const rows=[],errors=[];
 for(let i=0;i<parts.length;i++){
  let p=parts[i];
  try{
   if(!/CONSTANCIA\s+DEL\s+TRABAJADOR\s*(?:[-–:]\s*)?ALTA\b/i.test(p))throw Error('El documento no es una constancia de alta.');
   const cuit=digits(p.match(new RegExp('\\bCUIT\\s*:?\\s*('+idPattern+')','i'))?.[1]);
   const cuil=digits(p.match(new RegExp('\\bCUIL\\s*:?\\s*('+idPattern+')','i'))?.[1]);
   if(cuit!==target||!validTax(cuit))throw Error('CUIT del empleador distinto de la empresa seleccionada o no legible.');
   if(!validTax(cuil))throw Error('CUIL del trabajador ausente o inválido.');
   const name=field(p,'(?:Apellido\\s+y\\s+nombre(?:s)?|Nombre\\s+y\\s+apellido)\\s*:', 'CUIL\\s*:');
   const dateRaw=p.match(/Fecha\s+(?:de\s+)?Inicio\s*:\s*(\d{1,2}[\/.\-]\d{1,2}[\/.\-]\d{4}|\d{4}-\d{2}-\d{2})/i)?.[1]||'';
   const date=isoDate(dateRaw);
   if(!name||name.length>190||/\bDatos del Empleado\b/i.test(name)||!date)throw Error('No se pudieron determinar nombre y fecha de ingreso con seguridad.');
   const health=field(p,'Obra\\s+Social\\s*:',labels),healthCode=health.match(/^\s*(\d{6})\b/)?.[1]||'';
   const row={employer_cuit:cuit,cuil,full_name:name,start_date:date,file_number:'',
    agreement:field(p,'Convenio\\s+colectivo\\s*:',labels),category:field(p,'Categor[ií]a\\s*:',labels),
    task_name:field(p,'Puesto\\s*:',labels),modality:field(p,'Modalidad\\s+de\\s+contrato\\s*:',labels),
    health_code:healthCode,health_name:healthCode?health.replace(/^\d{6}\s*[-–:]?\s*/,''):health,
    declared_pay:field(p,'Retrib(?:\\.|uci[oó]n)?\\s*pactada\\s*:',labels),
    payment_mode:field(p,'Mod\\.?\\s*Liq\\.?\\s*:',labels)};
   rows.push(row);
  }catch(e){errors.push('Constancia '+(i+1)+': '+e.message);}
 }
 return {rows,errors};
}
export function uniqueAltas(rows){
 const map=new Map(),errors=[];
 for(const row of rows){
  const prior=map.get(row.cuil);
  if(!prior)map.set(row.cuil,row);
  else if(JSON.stringify(prior)!==JSON.stringify(row))errors.push('El CUIL '+row.cuil+' aparece en constancias con datos distintos. Revisá cuál corresponde.');
 }
 return {rows:[...map.values()],errors};
}
export async function readAltaPdf(file,companyCuit){
 if(!/\.pdf$/i.test(file.name)||file.size>15*1024*1024||file.size<10)throw Error('Seleccioná un PDF original de hasta 15 MB.');
 const pdfjs=await import('./pdf.min.mjs');
 pdfjs.GlobalWorkerOptions.workerSrc=new URL('./pdf.worker.min.mjs',import.meta.url).toString();
 const task=pdfjs.getDocument({data:new Uint8Array(await file.arrayBuffer()),isEvalSupported:false,useWasm:false,disableFontFace:true,useSystemFonts:false,disableAutoFetch:true,disableStream:true,standardFontDataUrl:new URL("./fonts/",import.meta.url).toString()});
 let doc;
 try{
  doc=await task.promise;
  if(doc.numPages>200)throw Error('Máximo 200 páginas por archivo. Separá las constancias en varios PDF.');
  let records=[],errors=[];
  for(let i=1;i<=doc.numPages;i++){
   const page=await doc.getPage(i),content=await page.getTextContent();
   // Text extraction is local. Retain only text items; no image rendering or script execution.
   const text=content.items.filter(x=>typeof x.str==='string').map(x=>x.str).join(' ');
   if(!/CONSTANCIA\s+DEL\s+TRABAJADOR/i.test(text)){errors.push('Página '+i+': no se reconoció una constancia de alta con texto seleccionable.');continue;}
   try{const result=parseAltaText(text,companyCuit);records.push(...result.rows);errors.push(...result.errors.map(s=>'Página '+i+': '+s));}
   catch(e){errors.push('Página '+i+': '+e.message);}
  }
  const dedup=uniqueAltas(records);
  return {rows:dedup.rows,errors:[...errors,...dedup.errors]};
 }finally{await task.destroy().catch(()=>{});}
}
export function parseCsv(text){
 const s=String(text).replace(/^\uFEFF/,''); const first=s.split(/\r?\n/,1)[0];
 const candidates=[';','\t',','];const delim=candidates.map(d=>[d,first.split(d).length]).sort((a,b)=>b[1]-a[1])[0][0];
 let table=[],row=[],cell='',quoted=false,closed=false;
 for(let i=0;i<s.length;i++){
  const c=s[i];
  if(quoted){if(c==='"'&&s[i+1]==='"'){cell+='"';i++;}else if(c==='"'){quoted=false;closed=true;}else cell+=c;continue;}
  if(c==='\r'&&s[i+1]==='\n')continue;
  if(c===delim){row.push(cell);cell='';closed=false;continue;}
  if(c==='\n'||c==='\r'){row.push(cell);if(row.some(x=>tidy(x)))table.push(row);row=[];cell='';closed=false;continue;}
  if(closed&&c.trim())throw Error('CSV inválido: texto después de una comilla de cierre.');
  if(c==='"'){if(cell)throw Error('CSV inválido: comillas fuera de campo.');quoted=true;continue;}
  cell+=c;
 }
 if(quoted)throw Error('CSV inválido: comillas sin cerrar.');
 row.push(cell);if(row.some(x=>tidy(x)))table.push(row);
 return table;
}
export function normalizeAmount(value){
 if(typeof value==='number'){
  if(!Number.isFinite(value)||value<0||Math.abs(value*100-Math.round(value*100))>0.0001)throw Error('Importe inválido o con más de dos decimales.');
  return value.toFixed(2);
 }
 let s=tidy(value).replace(/^\$\s*/,'').replace(/\s/g,'');
 if(/^\d{1,3}(?:\.\d{3})+(?:,\d{1,2})?$/.test(s))s=s.replace(/\./g,'').replace(',','.');
 else if(/^\d{1,3}(?:,\d{3})+\.\d{1,2}$/.test(s))s=s.replace(/,/g,'');
 else if(/^\d+,\d{1,2}$/.test(s))s=s.replace(',','.');
 if(!/^\d{1,13}(?:\.\d{1,2})?$/.test(s))throw Error('Completá el importe numérico (0 si no corresponde), sin fórmulas.');
 const [a,b='']=s.split('.');return a.replace(/^0+(?=\d)/,'')+'.'+b.padEnd(2,'0');
}
export function normalizePeriod(value){
 const s=tidy(value);
 if(/^\d{6}$/.test(s)&&+s.slice(4)>=1&&+s.slice(4)<=12&&+s.slice(0,4)>=1900)return s;
 const m=s.match(/^(\d{4})[-\/](\d{1,2})$/)||s.match(/^(\d{1,2})[-\/](\d{4})$/);
 if(m){const year=m[1].length===4?m[1]:m[2],month=m[1].length===4?m[2]:m[1];if(+month>=1&&+month<=12&&+year>=1900)return year+month.padStart(2,'0');}
 throw Error('Período inválido: usá AAAAMM, AAAA-MM o MM/AAAA.');
}
export function parseHistoryTable(table,companyCuit){
 if(!table.length)throw Error('El archivo está vacío.');
 if(table.length>6001)throw Error('Máximo 6000 filas por archivo.');
 const h=table[0].map(v=>tidy(v).toUpperCase());
 const indexes=HISTORY_HEADERS.map(k=>h.indexOf(k));
 if(indexes.some(i=>i<0)||HISTORY_HEADERS.some(k=>h.filter(x=>x===k).length!==1))throw Error('Faltan encabezados o hay encabezados repetidos. Descargá la plantilla de historial.');
 const rows=[],errors=[],seen=new Set(),company=digits(companyCuit);
 for(let i=1;i<table.length;i++){
  const r=table[i]; if(!r.some(x=>tidy(x)))continue;
  try{
   const [cu,cuil,period,...amounts]=indexes.map(j=>r[j]);
   const cuit=digits(cu),worker=digits(cuil),month=normalizePeriod(period);
   if(cuit!==company||!validTax(cuit))throw Error('CUIT de empresa distinto o inválido.');
   if(!validTax(worker))throw Error('CUIL inválido.');
   const k=worker+'-'+month;if(seen.has(k))throw Error('CUIL y período repetidos. Consolidá el total mensual.');seen.add(k);
   const [rem,nr,ex,ded,net]=amounts.map(normalizeAmount);
   const cents=v=>BigInt(v.replace('.',''));
   const delta=cents(rem)+cents(nr)+cents(ex)-cents(ded)-cents(net);
   if(delta>1n||delta< -1n)throw Error('El neto no concilia con haberes menos descuentos.');
   rows.push({employer_cuit:cuit,cuil:worker,period:month,remunerative:rem,nr_computable:nr,nr_excluded:ex,deductions:ded,net_amount:net});
  }catch(e){errors.push('Fila '+(i+1)+': '+e.message);}
 }
 return {rows,errors};
}
let excelPromise;
export async function excelLibrary(){
 if(window.ExcelJS)return window.ExcelJS;
 if(!excelPromise)excelPromise=new Promise((resolve,reject)=>{
  const s=document.createElement('script');s.src=new URL('./exceljs.min.js',import.meta.url).toString();
  s.onload=()=>window.ExcelJS?resolve(window.ExcelJS):reject(Error('No se pudo leer Excel.'));s.onerror=()=>reject(Error('No se pudo cargar el lector Excel.'));document.head.append(s);
 });
 return excelPromise;
}
export async function readHistoryFile(file,companyCuit){
 if(file.size>4*1024*1024)throw Error('Máximo 4 MB por archivo. Dividí el historial en varios archivos.');
 if(/\.csv$/i.test(file.name))return parseHistoryTable(parseCsv(await file.text()),companyCuit);
 if(!/\.xlsx$/i.test(file.name))throw Error('Seleccioná un archivo .xlsx o .csv.');
 const Excel=await excelLibrary();const workbook=new Excel.Workbook();
 await workbook.xlsx.load(await file.arrayBuffer());
 const ws=workbook.getWorksheet('Historial')||workbook.worksheets[0];
 if(!ws||ws.rowCount>6001||ws.columnCount>100)throw Error('Planilla vacía o demasiado grande.');
 const table=[];
 for(let i=1;i<=ws.rowCount;i++){
  const r=ws.getRow(i),values=[];
  for(let j=1;j<=ws.columnCount;j++){
   const v=r.getCell(j).value;
   if(v==null)values.push('');
   else if(typeof v==='string'||typeof v==='number')values.push(v);
   else throw Error('Fila '+i+': usá valores simples, sin fórmulas, fechas de Excel ni objetos. El período debe ser texto AAAAMM.');
  }
  table.push(values);
 }
 return parseHistoryTable(table,companyCuit);
}
export function downloadBlob(blob,name){
 const a=document.createElement('a'),url=URL.createObjectURL(blob);a.href=url;a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
}
export async function historyTemplate(cuit){
 const Excel=await excelLibrary(),wb=new Excel.Workbook(),ws=wb.addWorksheet('Historial');
 ws.addRow(HISTORY_HEADERS);ws.getRow(1).font={bold:true,color:{argb:'FFFFFFFF'}};ws.getRow(1).fill={type:'pattern',pattern:'solid',fgColor:{argb:'FF16467D'}};
 ws.columns.forEach((column,i)=>{column.width=i<3?21:23;if(i<3)column.numFmt='@';else column.numFmt='#,##0.00';});
 ws.views=[{state:'frozen',ySplit:1}];
 const info=wb.addWorksheet('Instrucciones');
 info.addRows([['Empresa seleccionada',String(cuit)],['1','Una fila por trabajador y mes, únicamente liquidaciones mensuales consolidadas.'],['2','CUIT_EMPRESA, CUIL y PERIODO (AAAAMM) como texto.'],['3','NR_COMPUTABLE: sólo los importes no remunerativos computables para SAC/vacaciones según su acuerdo.'],['4','NR_NO_COMPUTABLE: otros no remunerativos (p. ej. viáticos excluidos).'],['5','DESCUENTOS positivos. NETO debe conciliar. Indicá 0 si no corresponde.'],['6','No recrea recibos ni presenta Libro de Sueldos Digital; alimenta las bases históricas.']]);
 info.getColumn(1).width=24;info.getColumn(2).width=110;
 const bytes=await wb.xlsx.writeBuffer();
 downloadBlob(new Blob([bytes],{type:'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'}),'plantilla-historial-sueldos.xlsx');
}
