"""Interfaz web local para operar SlQ_QR."""

from __future__ import annotations

import hashlib
import json
import math
import re
import tempfile
import zipfile
from collections import deque
from pathlib import Path
from typing import Any

import uvicorn
from fastapi import FastAPI, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse, HTMLResponse

from cuadratura_caja.cuadrador import calcular_cuadratura_evento
from ingesta_ofimatica.lector_ofimatica import procesar_archivo_ofimatica
from nucleo.motor_qr import _obtener_clave_maestra, generar_credencial_qr
from puerta_control.almacen_tickets import AlmacenTickets
from puerta_control.validador_puerta import ValidadorPuerta
from seguridad_defensiva.guardia_fraude import GuardiaDefensiva


ROOT = Path(__file__).resolve().parent
CARPETA_TICKETS = ROOT / "tickets_generados"
CARPETA_AUDITORIA = ROOT / "registros_auditoria"
MAX_TAMANO_INGESTA = 10 * 1024 * 1024
EXTENSIONES_INGESTA = {".csv", ".xlsx", ".xls", ".ods", ".docx"}
PATRON_EVENTO = re.compile(r"[\w][\w .-]{0,79}", re.UNICODE)

PAGINA = r"""<!doctype html>
<html lang="es">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <meta name="theme-color" content="#111827">
  <title>SlQ_QR · Panel de operación</title>
  <style>
    :root{color-scheme:dark;--bg:#0b1120;--panel:#111a2b;--panel2:#172238;--line:#26344c;--text:#e7edf7;--muted:#9aabc3;--green:#42d392;--blue:#77a9ff;--red:#ff7f87;--amber:#f6c76b}
    *{box-sizing:border-box}body{margin:0;background:radial-gradient(ellipse at 75% -10%,#1d3153 0,transparent 38%),var(--bg);color:var(--text);font:15px/1.5 system-ui,-apple-system,Segoe UI,sans-serif}
    button,input,select,textarea{font:inherit}button{cursor:pointer}.shell{max-width:1280px;margin:auto;padding:28px 24px 60px}.top{display:flex;align-items:center;justify-content:space-between;gap:20px;margin-bottom:26px}.brand{display:flex;align-items:center;gap:13px}.logo{width:44px;height:44px;border-radius:14px;background:linear-gradient(145deg,#45d49b,#2784e5);display:grid;place-items:center;color:#071321;font-weight:900;font-size:20px}.brand h1{font-size:20px;margin:0}.brand p,.muted{color:var(--muted);margin:2px 0 0}.status{border:1px solid var(--line);border-radius:999px;padding:8px 13px;color:var(--muted);font-size:13px}
    .hero{border:1px solid #263957;background:linear-gradient(120deg,rgba(31,51,82,.94),rgba(17,26,43,.9));padding:25px;border-radius:20px;display:flex;justify-content:space-between;align-items:center;gap:24px;margin-bottom:20px}.hero h2{margin:0 0 5px;font-size:24px}.hero p{margin:0;color:#b5c3d8}.stats{display:grid;grid-template-columns:repeat(3,minmax(100px,1fr));gap:10px;min-width:330px}.stat{padding:12px 15px;border-radius:13px;background:#0d1729;border:1px solid var(--line)}.stat strong{display:block;font-size:21px}.stat span{color:var(--muted);font-size:12px}
    .tabs{display:flex;gap:8px;overflow:auto;padding:4px 0 14px}.tab{border:1px solid var(--line);background:#101a2b;color:#b7c5d9;border-radius:10px;padding:10px 14px;white-space:nowrap}.tab.active{background:#1c3c39;border-color:#287e63;color:#8ce5b8}.panel{display:none}.panel.active{display:block}.grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:16px}.card{border:1px solid var(--line);border-radius:16px;background:rgba(17,26,43,.94);padding:21px}.card.wide{grid-column:1/-1}.card h3{margin:0 0 5px;font-size:18px}.card>p{margin:0 0 18px;color:var(--muted);font-size:13px}
    .fields{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:13px}.field{display:flex;flex-direction:column;gap:6px}.field.full{grid-column:1/-1}label{font-size:13px;color:#c5d1e2}.hint{font-size:12px;color:var(--muted)}input,select,textarea{width:100%;border:1px solid #32425d;border-radius:9px;background:#0b1424;color:var(--text);padding:10px 11px;outline:none}input:focus,select:focus,textarea:focus{border-color:var(--blue);box-shadow:0 0 0 3px #77a9ff22}input[type=file]{padding:8px}textarea{min-height:110px;resize:vertical}.actions{display:flex;align-items:center;gap:10px;margin-top:16px;flex-wrap:wrap}.primary{border:0;border-radius:9px;background:var(--green);color:#082117;font-weight:750;padding:10px 15px}.secondary{border:1px solid #344562;border-radius:9px;background:#18253b;color:var(--text);padding:9px 13px}.result{margin-top:14px;padding:13px;border:1px solid var(--line);border-radius:10px;background:#0b1424;white-space:pre-wrap;overflow-wrap:anywhere;min-height:42px;color:#c6d4e7;font-size:13px}.result:empty{display:none}.result.ok{border-color:#267754;color:#9ce7be}.result.error{border-color:#804049;color:#ffabb0}.qr{display:block;max-width:230px;margin:14px auto 0;border-radius:12px;background:white;padding:8px}.pill{display:inline-block;border:1px solid var(--line);border-radius:99px;padding:3px 8px;color:var(--muted);font-size:12px}.tablewrap{overflow:auto}table{width:100%;border-collapse:collapse;font-size:13px}th,td{text-align:left;padding:10px;border-bottom:1px solid var(--line);white-space:nowrap}th{color:var(--muted);font-weight:600}.empty{text-align:center;color:var(--muted);padding:22px}.security{display:grid;grid-template-columns:repeat(4,1fr);gap:10px}.security div{background:#0b1424;border:1px solid var(--line);border-radius:10px;padding:12px}.security strong{display:block;font-size:19px}.security span{font-size:12px;color:var(--muted)}footer{margin-top:24px;color:var(--muted);font-size:12px;text-align:center}
    @media(max-width:760px){.shell{padding:18px 14px 40px}.hero{align-items:flex-start;flex-direction:column}.stats{width:100%;min-width:0}.grid{grid-template-columns:1fr}.card.wide{grid-column:auto}.security{grid-template-columns:repeat(2,1fr)}}
    @media(max-width:450px){.fields{grid-template-columns:1fr}.field.full{grid-column:auto}.stats{grid-template-columns:1fr 1fr}.stat:last-child{grid-column:1/-1}}
  </style>
</head>
<body>
<main class="shell">
  <header class="top">
    <div class="brand"><div class="logo">Q</div><div><h1>SlQ_QR</h1><p>Panel local de operación de tickets</p></div></div>
    <div class="status" id="key-status">Comprobando clave...</div>
  </header>
  <section class="hero">
    <div><h2>Todo el evento, en un solo lugar</h2><p>Emite y valida tickets, procesa listas, registra ventas en puerta y cuadra la caja.</p></div>
    <div class="stats"><div class="stat"><strong id="stat-tickets">—</strong><span>tickets emitidos</span></div><div class="stat"><strong id="stat-entradas">—</strong><span>ingresos registrados</span></div><div class="stat"><strong id="stat-bloqueos">—</strong><span>orígenes bloqueados</span></div></div>
  </section>
  <nav class="tabs" aria-label="Secciones">
    <button class="tab active" data-tab="emitir">Emitir ticket</button><button class="tab" data-tab="ingesta">Importar lista</button><button class="tab" data-tab="puerta">Control de puerta</button><button class="tab" data-tab="caja">Cuadratura</button><button class="tab" data-tab="tickets">Tickets</button><button class="tab" data-tab="seguridad">Seguridad</button>
  </nav>
  <section class="panel active" id="panel-emitir">
    <div class="grid">
      <article class="card">
        <h3>Emitir ticket de preventa</h3><p>Genera el QR y registra el ticket como emitido, listo para validar en puerta.</p>
        <form data-endpoint="/api/tickets" data-result="emit-result">
          <div class="fields">
            <div class="field"><label>Nombre del asistente</label><input name="nombre" required maxlength="120" autocomplete="name"></div>
            <div class="field"><label>Correo o teléfono</label><input name="contacto" required maxlength="160" autocomplete="email"></div>
            <div class="field"><label>Evento</label><input name="evento" required maxlength="80" value="Evento_Principal"></div>
            <div class="field"><label>Tipo de entrada</label><input name="tipo_entrada" required maxlength="64" value="General"></div>
            <div class="field full"><label>Precio de entrada</label><input name="monto_entrada" type="number" min="0" step="1" value="0" required></div>
          </div><div class="actions"><button class="primary">Generar ticket y QR</button></div>
        </form><div class="result" id="emit-result"></div>
      </article>
      <article class="card">
        <h3>Resumen rápido</h3><p>Selecciona un evento existente para consultar su actividad.</p>
        <div class="field"><label>Evento</label><select id="quick-event"><option value="">Todos los eventos</option></select></div>
        <div class="actions"><button class="secondary" id="refresh-summary">Actualizar resumen</button></div>
        <div class="result" id="summary-result"></div>
      </article>
    </div>
  </section>
  <section class="panel" id="panel-ingesta">
    <div class="grid">
      <article class="card">
        <h3>Importar archivo y emitir tickets</h3><p>Formatos: CSV, XLSX, XLS, ODS y DOCX. El archivo se procesa temporalmente y se elimina al terminar. Máximo 10 MB.</p>
        <form data-endpoint="/api/ingesta" data-result="ingest-result">
          <div class="fields">
            <div class="field full"><label>Archivo de asistentes</label><input type="file" name="archivo" accept=".csv,.xlsx,.xls,.ods,.docx" required></div>
            <div class="field"><label>Evento</label><input name="evento" value="Evento_Principal" required maxlength="80"></div>
            <div class="field"><label>Precio por entrada</label><input name="monto_entrada" type="number" min="0" step="1" value="0" required></div>
          </div><div class="actions"><button class="primary">Procesar lista y emitir</button></div>
        </form><div class="result" id="ingest-result"></div>
      </article>
      <article class="card">
        <h3>Qué revisa la importación</h3><p>Usa la limpieza de datos incorporada en el sistema.</p>
        <ul class="muted"><li>Detecta nombres de columnas habituales en español e inglés.</li><li>Descarta filas incompletas o con contacto inválido.</li><li>Omite duplicados dentro del mismo archivo.</li><li>Emite un QR firmado para cada registro válido y guarda un reporte de auditoría.</li></ul>
      </article>
    </div>
  </section>
  <section class="panel" id="panel-puerta">
    <div class="grid">
      <article class="card">
        <h3>Validar un QR</h3><p>Pega el contenido del QR leído por un escáner o lector conectado como teclado.</p>
        <form data-endpoint="/api/puerta/validar" data-result="validate-result">
          <div class="fields"><div class="field full"><label>Contenido del QR</label><textarea name="payload_qr" required placeholder='{"v":1,"id":"SLQ-...","ev":"Evento","tp":"General","h":"..."}'></textarea></div><div class="field full"><label>Identificador de puerta o lector</label><input name="puerta" value="puerta_principal" required maxlength="80"></div></div>
          <div class="actions"><button class="primary">Validar e intentar ingreso</button></div>
        </form><div class="result" id="validate-result"></div>
      </article>
      <article class="card">
        <h3>Venta e ingreso sin QR</h3><p>Registra la venta presencial, genera el ticket y marca el ingreso inmediatamente.</p>
        <form data-endpoint="/api/puerta/venta" data-result="sale-result">
          <div class="fields">
            <div class="field"><label>Nombre</label><input name="nombre_asistente" required maxlength="120"></div><div class="field"><label>Correo o teléfono</label><input name="contacto_asistente" required maxlength="160"></div>
            <div class="field"><label>Evento</label><input name="evento" value="Evento_Principal" required maxlength="80"></div><div class="field"><label>Tipo de entrada</label><input name="tipo_entrada" value="General" required maxlength="64"></div>
            <div class="field"><label>Monto recibido</label><input name="monto_entrada" type="number" min="0" step="1" value="0" required></div>
            <div class="field"><label>Medio de pago</label><select name="medio_pago_puerta"><option value="PUERTA_DIGITAL">Transferencia / digital</option><option value="PUERTA_EFECTIVO">Efectivo</option></select></div>
          </div><div class="actions"><button class="primary">Registrar venta e ingreso</button></div>
        </form><div class="result" id="sale-result"></div>
      </article>
    </div>
  </section>
  <section class="panel" id="panel-caja">
    <div class="grid">
      <article class="card">
        <h3>Cuadratura del evento</h3><p>Calcula ventas, ingresos, efectivo a transferir y facturación del servicio usando la base de datos.</p>
        <form data-endpoint="/api/cuadratura" data-result="close-result">
          <div class="fields"><div class="field"><label>Evento</label><input name="evento" required maxlength="80" value="Evento_Principal"></div><div class="field"><label>Tarifa SlQ_QR por ingreso</label><input name="tarifa_slq_por_ticket" type="number" min="0" step="1" value="0" required></div><div class="field full"><label>Precio de referencia (para tickets sin monto)</label><input name="precio_entrada_referencia" type="number" min="0" step="1" value="0" required></div></div>
          <div class="actions"><button class="primary">Calcular cuadratura</button></div>
        </form><div class="result" id="close-result"></div>
      </article>
      <article class="card"><h3>Cómo leer el cierre</h3><p>La caja se calcula solo con tickets registrados como <strong>INGRESADO</strong>. El efectivo recibido en puerta se muestra aparte como monto íntegro a transferir al cliente. Los pagos digitales se registran como directos al cliente.</p></article>
    </div>
  </section>
  <section class="panel" id="panel-tickets">
    <article class="card wide">
      <h3>Tickets registrados</h3><p>Consulta códigos, tipo de entrada, estado y canal de venta. Los datos personales y firmas no se muestran aquí.</p>
      <div class="fields"><div class="field"><label>Evento (vacío para todos)</label><select id="ticket-event"><option value="">Todos los eventos</option></select></div></div>
      <div class="actions"><button class="secondary" id="load-tickets">Cargar tickets</button></div>
      <div class="tablewrap"><table><thead><tr><th>Código</th><th>Evento</th><th>Entrada</th><th>Estado</th><th>Venta</th><th>Monto</th><th>QR</th></tr></thead><tbody id="ticket-rows"><tr><td class="empty" colspan="7">Selecciona “Cargar tickets”.</td></tr></tbody></table></div>
    </article>
  </section>
  <section class="panel" id="panel-seguridad">
    <div class="grid">
      <article class="card">
        <h3>Controles antifraude</h3><p>El estado refleja la guardia activa de esta ejecución. Los bloqueos son temporales y están asociados al identificador de puerta.</p>
        <div class="security"><div><strong id="sec-honey">—</strong><span>señuelos activos</span></div><div><strong id="sec-blocked">—</strong><span>orígenes bloqueados</span></div><div><strong id="sec-rate">—</strong><span>consultas / ventana</span></div><div><strong id="sec-fails">—</strong><span>fallos para bloqueo</span></div></div>
        <div class="actions"><button class="secondary" id="refresh-security">Actualizar estado</button><button class="secondary" id="make-honey">Crear honeytoken</button></div><div class="result" id="security-result"></div>
      </article>
      <article class="card"><h3>Alertas recientes</h3><p>Últimos registros de defensa del archivo de auditoría.</p><div class="result" id="alerts-result"></div><div class="actions"><button class="secondary" id="load-alerts">Cargar alertas</button></div></article>
    </div>
  </section>
  <footer>SlQ_QR · Interfaz local · No publiques este servidor en Internet ni en una red compartida.</footer>
</main>
<script>
const $ = (id) => document.getElementById(id);
const money = (v) => new Intl.NumberFormat('es-CL',{style:'currency',currency:'CLP',maximumFractionDigits:0}).format(Number(v||0));
function showResult(id, value, ok=true) {
  const el=$(id); el.className='result '+(ok?'ok':'error');
  el.textContent=typeof value==='string'?value:JSON.stringify(value,null,2);
}
async function request(url, options={}) {
  const res=await fetch(url,options); let data;
  try { data=await res.json(); } catch { data={detail:await res.text()}; }
  if(!res.ok) throw new Error(data.detail||`Error HTTP ${res.status}`);
  return data;
}
document.querySelectorAll('.tab').forEach(button=>button.addEventListener('click',()=>{
  document.querySelectorAll('.tab').forEach(x=>x.classList.toggle('active',x===button));
  document.querySelectorAll('.panel').forEach(x=>x.classList.toggle('active',x.id===`panel-${button.dataset.tab}`));
}));
document.querySelectorAll('form[data-endpoint]').forEach(form=>form.addEventListener('submit',async event=>{
  event.preventDefault(); const resultId=form.dataset.result; const button=form.querySelector('button'); button.disabled=true; button.textContent='Procesando…';
  try {
    const data=await request(form.dataset.endpoint,{method:'POST',body:new FormData(form)});
    const printable={...data}; delete printable.payload_qr; delete printable.payloads_qr;
    showResult(resultId,printable,data.autorizado!==false);
    if(data.qr_url) { const image=document.createElement('img'); image.className='qr'; image.src=data.qr_url; image.alt='Código QR generado'; $(resultId).append(image); }
    if(data.tickets_generados) {
      showResult(resultId,`Importación completada: ${data.total_leidos} leídos, ${data.tickets_generados.length} tickets emitidos, ${data.duplicados_omitidos} duplicados omitidos, ${data.total_rechazados} rechazados.`);
      const links=document.createElement('div'); links.style.marginTop='10px';
      data.tickets_generados.forEach(t=>{const a=document.createElement('a');a.href=t.qr_url;a.textContent=`Abrir QR ${t.codigo_ticket}`;a.target='_blank';a.rel='noopener';a.style.display='block';links.append(a)});
      $(resultId).append(links);
    }
    await refreshDashboard(); await loadEvents();
  } catch(error) { showResult(resultId,error.message,false); }
  finally {button.disabled=false; button.textContent=form.dataset.endpoint==='/api/tickets'?'Generar ticket y QR':form.dataset.endpoint==='/api/ingesta'?'Procesar lista y emitir':form.dataset.endpoint==='/api/puerta/validar'?'Validar e intentar ingreso':form.dataset.endpoint==='/api/puerta/venta'?'Registrar venta e ingreso':'Calcular cuadratura';}
}));
async function refreshDashboard(evento='') {
  try {const d=await request('/api/resumen'+(evento?'?evento='+encodeURIComponent(evento):'')); $('stat-tickets').textContent=d.tickets_emitidos; $('stat-entradas').textContent=d.tickets_ingresados; $('stat-bloqueos').textContent=d.seguridad.origenes_bloqueados_ahora.length; $('key-status').textContent=d.clave_configurada?'● Clave de firma configurada':'● Falta configurar clave'; $('key-status').style.color=d.clave_configurada?'#8ce5b8':'#ffabb0';}
  catch(error){$('key-status').textContent='No se pudo conectar con el servidor';}
}
async function loadEvents() {
  try {const d=await request('/api/eventos'); for(const id of ['quick-event','ticket-event']) {const sel=$(id), value=sel.value; sel.innerHTML=id==='quick-event'?'<option value="">Todos los eventos</option>':'<option value="">Todos los eventos</option>'; d.eventos.forEach(e=>{const o=document.createElement('option');o.value=e;o.textContent=e;sel.append(o)});sel.value=value;}}
  catch(error) { showResult('summary-result',`No se pudieron cargar eventos: ${error.message}`,false); }
}
async function loadTickets() {
  const evento=$('ticket-event').value; const d=await request('/api/tickets'+(evento?'?evento='+encodeURIComponent(evento):'')); const tbody=$('ticket-rows'); tbody.replaceChildren();
  if(!d.tickets.length){tbody.innerHTML='<tr><td class="empty" colspan="7">No hay tickets registrados para este filtro.</td></tr>';return}
  d.tickets.forEach(t=>{const tr=document.createElement('tr'); [t.codigo_ticket,t.evento,t.tipo_entrada,t.estado,t.origen_venta,money(t.monto_entrada)].forEach(value=>{const td=document.createElement('td');td.textContent=value;tr.append(td)});const td=document.createElement('td');const a=document.createElement('a');a.href=t.qr_url;a.textContent='Abrir QR';a.target='_blank';a.rel='noopener';td.append(a);tr.append(td);tbody.append(tr)});
}
async function loadSecurity() {
  const d=await request('/api/seguridad'); $('sec-honey').textContent=d.honeytokens_activos; $('sec-blocked').textContent=d.origenes_bloqueados_ahora.length; $('sec-rate').textContent=`${d.max_consultas_ventana} / ${d.ventana_segundos}s`; $('sec-fails').textContent=d.max_fallos_para_bloqueo;
}
$('refresh-summary').onclick=async()=>{await refreshDashboard($('quick-event').value);showResult('summary-result',`Tickets: ${$('stat-tickets').textContent}\nIngresos: ${$('stat-entradas').textContent}`)};
$('load-tickets').onclick=()=>loadTickets().catch(e=>showResult('summary-result',e.message,false));
$('refresh-security').onclick=()=>loadSecurity().then(()=>showResult('security-result','Estado actualizado.'));
$('make-honey').onclick=async()=>{try{const d=await request('/api/seguridad/honeytoken',{method:'POST'});showResult('security-result',`Honeytoken creado: ${d.codigo_ticket}\nTrátalo como dato confidencial de prueba.`);await loadSecurity()}catch(e){showResult('security-result',e.message,false)}};
$('load-alerts').onclick=async()=>{try{const d=await request('/api/seguridad/alertas');showResult('alerts-result',d.alertas.length?d.alertas.map(a=>`${a.timestamp_utc} · ${a.nivel} · ${a.origen} · ${a.detalle}`).join('\n'):'No hay alertas registradas.')}catch(e){showResult('alerts-result',e.message,false)}};
refreshDashboard(); loadEvents(); loadSecurity();
</script>
</body>
</html>"""


def _validar_evento(evento: str) -> str:
    evento = evento.strip()
    if not PATRON_EVENTO.fullmatch(evento):
        raise HTTPException(
            status_code=422,
            detail="El evento debe tener hasta 80 caracteres y no incluir rutas ni símbolos especiales.",
        )
    return evento


def _validar_monto(monto: float, etiqueta: str = "monto") -> float:
    if not math.isfinite(monto) or monto < 0:
        raise HTTPException(
            status_code=422,
            detail=f"El {etiqueta} debe ser un número finito mayor o igual a cero.",
        )
    return monto


def _huella(nombre: str, contacto: str, tipo_entrada: str) -> str:
    base = f"{nombre.strip().lower()}|{contacto.strip().lower()}|{tipo_entrada.strip().lower()}"
    return hashlib.sha256(base.encode("utf-8")).hexdigest()


def _emitir_ticket(
    almacen: AlmacenTickets,
    carpeta_tickets: Path,
    nombre: str,
    contacto: str,
    evento: str,
    tipo_entrada: str,
    monto_entrada: float,
) -> dict[str, Any]:
    try:
        huella = _huella(nombre, contacto, tipo_entrada)
        credencial = generar_credencial_qr(
            huella_usuario=huella,
            tipo_entrada=tipo_entrada,
            evento=evento,
            carpeta_salida=carpeta_tickets,
        )
    except RuntimeError as error:
        raise HTTPException(status_code=503, detail=str(error)) from error

    guardado = almacen.guardar_ticket(
        codigo_ticket=credencial.codigo_ticket,
        evento=evento,
        tipo_entrada=tipo_entrada,
        huella_usuario=huella,
        hash_firma=credencial.hash_firma,
        origen_venta="PREVENTA",
        monto_entrada=monto_entrada,
    )
    if not guardado:
        raise HTTPException(status_code=409, detail="No se pudo guardar el ticket: código duplicado.")
    return {
        "codigo_ticket": credencial.codigo_ticket,
        "evento": evento,
        "tipo_entrada": tipo_entrada,
        "monto_entrada": monto_entrada,
        "qr_url": f"/api/tickets/{credencial.codigo_ticket}/qr",
        "payload_qr": credencial.payload_qr,
    }


def crear_app(
    almacen: AlmacenTickets | None = None,
    guardia: GuardiaDefensiva | None = None,
    carpeta_tickets: Path = CARPETA_TICKETS,
    carpeta_auditoria: Path = CARPETA_AUDITORIA,
) -> FastAPI:
    app = FastAPI(title="SlQ_QR · Panel de operación", docs_url=None, redoc_url=None)
    almacen = almacen or AlmacenTickets(ROOT / "datos" / "slq_qr.db")
    guardia = guardia or GuardiaDefensiva(ruta_alertas=carpeta_auditoria / "alertas_seguridad.jsonl")
    validador = ValidadorPuerta(almacen=almacen, guardia=guardia)

    @app.get("/", response_class=HTMLResponse)
    def inicio() -> str:
        return PAGINA

    @app.get("/api/resumen")
    def resumen(evento: str | None = None) -> dict[str, Any]:
        tickets = almacen.listar_tickets_evento(_validar_evento(evento) if evento else None)
        return {
            "tickets_emitidos": len(tickets),
            "tickets_ingresados": sum(ticket["estado"] == "INGRESADO" for ticket in tickets),
            "clave_configurada": _clave_configurada(),
            "seguridad": guardia.resumen_estado(),
        }

    @app.get("/api/eventos")
    def eventos() -> dict[str, list[str]]:
        return {"eventos": sorted({ticket["evento"] for ticket in almacen.listar_tickets_evento()})}

    @app.get("/api/tickets")
    def tickets(
        evento: str | None = None,
        limite: int = Query(default=200, ge=1, le=500),
    ) -> dict[str, Any]:
        registros = almacen.listar_tickets_evento(_validar_evento(evento) if evento else None)
        registros = registros[-limite:]
        return {
            "tickets": [
                {
                    "codigo_ticket": ticket["codigo_ticket"],
                    "evento": ticket["evento"],
                    "tipo_entrada": ticket["tipo_entrada"],
                    "estado": ticket["estado"],
                    "origen_venta": ticket["origen_venta"],
                    "monto_entrada": ticket["monto_entrada"],
                    "qr_url": f"/api/tickets/{ticket['codigo_ticket']}/qr",
                }
                for ticket in reversed(registros)
            ]
        }

    @app.get("/api/tickets/{codigo_ticket}/qr")
    def obtener_qr(codigo_ticket: str) -> FileResponse:
        ticket = almacen.obtener_ticket(codigo_ticket)
        if not ticket:
            raise HTTPException(status_code=404, detail="Ticket no encontrado.")
        evento = ticket["evento"]
        if not PATRON_EVENTO.fullmatch(evento):
            raise HTTPException(status_code=404, detail="Imagen QR no disponible para este ticket.")
        ruta = (carpeta_tickets / evento / f"{codigo_ticket}.png").resolve()
        if not ruta.is_relative_to(carpeta_tickets.resolve()) or not ruta.is_file():
            raise HTTPException(status_code=404, detail="Imagen QR no encontrada.")
        return FileResponse(ruta, media_type="image/png", filename=f"{codigo_ticket}.png")

    @app.post("/api/tickets")
    def emitir_ticket(
        nombre: str = Form(..., min_length=2, max_length=120),
        contacto: str = Form(..., min_length=3, max_length=160),
        evento: str = Form(...),
        tipo_entrada: str = Form("General", min_length=1, max_length=64),
        monto_entrada: float = Form(0),
    ) -> dict[str, Any]:
        evento = _validar_evento(evento)
        monto_entrada = _validar_monto(monto_entrada)
        if not nombre.strip() or not contacto.strip() or not tipo_entrada.strip():
            raise HTTPException(status_code=422, detail="Nombre, contacto y tipo de entrada son obligatorios.")
        return _emitir_ticket(
            almacen,
            carpeta_tickets,
            nombre.strip(),
            contacto.strip(),
            evento,
            tipo_entrada.strip(),
            monto_entrada,
        )

    @app.post("/api/ingesta")
    async def ingesta(
        archivo: UploadFile = File(...),
        evento: str = Form(...),
        monto_entrada: float = Form(0),
    ) -> dict[str, Any]:
        evento = _validar_evento(evento)
        monto_entrada = _validar_monto(monto_entrada)
        nombre_archivo = Path(archivo.filename or "").name
        extension = Path(nombre_archivo).suffix.lower()
        if extension not in EXTENSIONES_INGESTA:
            raise HTTPException(status_code=422, detail="Formato no permitido. Use CSV, XLSX, XLS, ODS o DOCX.")
        contenido = await archivo.read(MAX_TAMANO_INGESTA + 1)
        if len(contenido) > MAX_TAMANO_INGESTA:
            raise HTTPException(status_code=413, detail="El archivo supera el límite de 10 MB.")
        with tempfile.TemporaryDirectory(prefix="slq_ingesta_") as temporal:
            nombre_temporal = Path(temporal).name
            ruta_temporal = Path(temporal) / f"{nombre_temporal}{extension}"
            ruta_temporal.write_bytes(contenido)
            try:
                resultado = procesar_archivo_ofimatica(
                    ruta_temporal,
                    carpeta_auditoria=carpeta_auditoria,
                )
            except (ValueError, OSError, UnicodeError, zipfile.BadZipFile) as error:
                raise HTTPException(status_code=422, detail=f"No se pudo procesar el archivo: {error}") from error

        emitidos: list[dict[str, str]] = []
        for usuario in resultado.validos:
            try:
                credencial = generar_credencial_qr(
                    huella_usuario=usuario.huella_registro,
                    tipo_entrada=usuario.tipo_entrada,
                    evento=evento,
                    carpeta_salida=carpeta_tickets,
                )
            except RuntimeError as error:
                raise HTTPException(status_code=503, detail=str(error)) from error
            guardado = almacen.guardar_ticket(
                codigo_ticket=credencial.codigo_ticket,
                evento=evento,
                tipo_entrada=usuario.tipo_entrada,
                huella_usuario=usuario.huella_registro,
                hash_firma=credencial.hash_firma,
                origen_venta="PREVENTA",
                monto_entrada=monto_entrada,
            )
            if not guardado:
                raise HTTPException(
                    status_code=409,
                    detail=f"No se pudo guardar el ticket {credencial.codigo_ticket}: código duplicado.",
                )
            emitidos.append(
                {
                    "codigo_ticket": credencial.codigo_ticket,
                    "qr_url": f"/api/tickets/{credencial.codigo_ticket}/qr",
                }
            )
        return {
            "archivo": nombre_archivo,
            "evento": evento,
            "total_leidos": resultado.total_leidos,
            "total_validos": len(resultado.validos),
            "total_rechazados": len(resultado.rechazados),
            "duplicados_omitidos": resultado.duplicados_omitidos,
            "tickets_generados": emitidos,
        }

    @app.post("/api/puerta/validar")
    def validar_qr(
        payload_qr: str = Form(..., min_length=1, max_length=10000),
        puerta: str = Form("puerta_principal", min_length=1, max_length=80),
    ) -> dict[str, Any]:
        respuesta = validador.validar_qr_en_puerta(payload_qr, puerta.strip())
        return {
            "autorizado": respuesta.autorizado,
            "estado_final": respuesta.estado_final,
            "mensaje": respuesta.mensaje,
            "codigo_ticket": respuesta.codigo_ticket,
            "origen_venta": respuesta.origen_venta,
        }

    @app.post("/api/puerta/venta")
    def venta_puerta(
        nombre_asistente: str = Form(..., min_length=2, max_length=120),
        contacto_asistente: str = Form(..., min_length=3, max_length=160),
        evento: str = Form(...),
        tipo_entrada: str = Form("General", min_length=1, max_length=64),
        monto_entrada: float = Form(0),
        medio_pago_puerta: str = Form(...),
    ) -> dict[str, Any]:
        evento = _validar_evento(evento)
        monto_entrada = _validar_monto(monto_entrada)
        if not nombre_asistente.strip() or not contacto_asistente.strip() or not tipo_entrada.strip():
            raise HTTPException(status_code=422, detail="Nombre, contacto y tipo de entrada son obligatorios.")
        try:
            respuesta = validador.registrar_ingreso_sin_qr_en_puerta(
                nombre_asistente=nombre_asistente.strip(),
                contacto_asistente=contacto_asistente.strip(),
                evento=evento,
                tipo_entrada=tipo_entrada.strip(),
                monto_entrada=monto_entrada,
                medio_pago_puerta=medio_pago_puerta,
                carpeta_salida=carpeta_tickets,
            )
            respuesta["qr_url"] = f"/api/tickets/{respuesta['codigo_ticket']}/qr"
            return respuesta
        except ValueError as error:
            raise HTTPException(status_code=422, detail=str(error)) from error

    @app.post("/api/cuadratura")
    def cuadratura(
        evento: str = Form(...),
        tarifa_slq_por_ticket: float = Form(0),
        precio_entrada_referencia: float = Form(0),
    ) -> dict[str, Any]:
        evento = _validar_evento(evento)
        tarifa_slq_por_ticket = _validar_monto(tarifa_slq_por_ticket, "tarifa")
        precio_entrada_referencia = _validar_monto(precio_entrada_referencia, "precio de referencia")
        reporte = calcular_cuadratura_evento(
            almacen=almacen,
            evento=evento,
            precio_entrada_referencia=precio_entrada_referencia,
            tarifa_slq_por_ticket=tarifa_slq_por_ticket,
        )
        return {
            "evento": reporte.evento,
            "tickets_emitidos": reporte.tickets_emitidos,
            "tickets_ingresados_facturables": reporte.tickets_ingresados_facturables,
            "ingresos_preventa": reporte.ingresos_preventa,
            "ingresos_puerta_digital": reporte.ingresos_puerta_digital,
            "ingresos_puerta_efectivo": reporte.ingresos_puerta_efectivo,
            "recaudacion_total_cliente": reporte.recaudacion_total_cliente,
            "efectivo_a_transferir_cliente": reporte.efectivo_a_transferir_cliente,
            "tarifa_slq_por_ticket": reporte.tarifa_slq_por_ticket,
            "facturacion_slq_qr": reporte.facturacion_slq_qr,
            "caja_cuadrada": reporte.caja_cuadrada,
        }

    @app.get("/api/seguridad")
    def estado_seguridad() -> dict[str, Any]:
        estado = guardia.resumen_estado()
        return {
            **estado,
            "ventana_segundos": guardia.ventana_segundos,
            "max_consultas_ventana": guardia.max_consultas_ventana,
            "max_fallos_para_bloqueo": guardia.max_fallos_para_bloqueo,
            "duracion_bloqueo_segundos": guardia.duracion_bloqueo_segundos,
        }

    @app.post("/api/seguridad/honeytoken")
    def crear_honeytoken() -> dict[str, str]:
        return {"codigo_ticket": guardia.registrar_honeytoken()}

    @app.get("/api/seguridad/alertas")
    def alertas() -> dict[str, list[dict[str, Any]]]:
        ruta = guardia.ruta_alertas
        if not ruta.is_file():
            return {"alertas": []}
        ultimas_lineas: deque[str] = deque(maxlen=50)
        with ruta.open(encoding="utf-8") as archivo:
            ultimas_lineas.extend(archivo)
        registros: list[dict[str, Any]] = []
        for linea in ultimas_lineas:
            try:
                registro = json.loads(linea)
            except json.JSONDecodeError:
                continue
            if isinstance(registro, dict):
                registros.append(registro)
        return {"alertas": registros}

    return app


def _clave_configurada() -> bool:
    try:
        _obtener_clave_maestra()
    except RuntimeError:
        return False
    return True


app = crear_app()


if __name__ == "__main__":
    uvicorn.run("interfaz:app", host="127.0.0.1", port=8000, reload=False)
