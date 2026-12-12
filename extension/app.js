// Pantalla de Video Plus. La usan la extensión (panel.html, con ext.js) y la versión web que sirve el servidor.
// En la extensión, BASE es la dirección del servidor; en la web es '' (mismo origen).
const BASE = (window.PASA_BASE || '').replace(/\/+$/, '');
const EXT = !!window.PASA_EXT;
const $ = (s) => document.querySelector(s);
const $$ = (s) => [...document.querySelectorAll(s)];
const RED = { instagram: 'Instagram', facebook: 'Facebook', youtube: 'YouTube', tiktok: 'TikTok', linkedin: 'LinkedIn', x: 'X' };
const LETRA = { instagram: 'IG', facebook: 'f', youtube: '▶', tiktok: '♪', linkedin: 'in', x: '𝕏' };
const ESTADO = { en_cola: 'En cola', descargando: 'Descargando', editando: 'Adaptando', para_revisar: 'Para revisar',
  publicando: 'Publicando', listo: 'Publicado', parcial: 'Publicado en parte', error: 'Con error' };
const ESTADO_RED = { pendiente: 'Pendiente', subiendo: 'Subiendo…', publicado: 'Publicado', error: 'Error' };
const FORMATOS = [
  ['vertical_difuminado', 'Vertical 9:16 con fondo difuminado', 'Para Reels, TikTok y Shorts. No recorta.'],
  ['vertical_recorte', 'Vertical 9:16 recortado', 'Llena la pantalla, corta los costados.'],
  ['cuadrado_difuminado', 'Cuadrado 1:1', 'Con fondo difuminado.'],
  ['horizontal_difuminado', 'Horizontal 16:9', 'Para YouTube normal y LinkedIn.'],
  ['original', 'Como viene', 'Mismo formato que el original.'],
];
const NOMBRE_FORMATO = Object.fromEntries(FORMATOS.map(([v, n]) => [v, n]));
const POSICIONES = [['arriba_der', 'Arriba a la derecha'], ['arriba_izq', 'Arriba a la izquierda'],
  ['abajo_der', 'Abajo a la derecha'], ['abajo_izq', 'Abajo a la izquierda'], ['centro', 'Centro']];

let estado = { trabajos: [], config: { apps: {}, perfiles: [] }, base: '' };
let archivoSubido = null;
let editando = false;          // no redibujar la lista mientras se escribe en una revisión
// Memoria: lo último que se usó queda elegido la próxima vez.
const mem = {
  leer(k, def) { try { const v = JSON.parse(localStorage.getItem('vp_' + k)); return v === null || v === undefined ? def : v; } catch { return def; } },
  guardar(k, v) { try { localStorage.setItem('vp_' + k, JSON.stringify(v)); } catch { /* sin espacio */ } },
};
let perfilNuevo = localStorage.getItem('vp_perfil') || '';   // perfil elegido en "Nuevo"
let aplicadoPara = null;       // perfil cuyos valores por defecto ya se cargaron en "Nuevo"
let firmaRedes = '';           // para no redibujar las redes de "Nuevo" si no cambió nada
let perfilEdit = '';           // perfil abierto en "Perfiles"

const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
function toast(t) { const e = $('#toast'); e.textContent = t; e.style.display = 'block'; clearTimeout(toast.t); toast.t = setTimeout(() => e.style.display = 'none', 4500); }
const perfiles = () => estado.config.perfiles || [];
const perfilPorId = (id) => perfiles().find((p) => p.id === id);
const urlLogo = (p) => `${BASE}/logo/${p.id}.png?v=${logoVersion[p.id] || 0}`;
const logoVersion = {};

async function api(ruta, cuerpo, crudo, cabeceras) {
  const op = { method: cuerpo === undefined ? 'GET' : 'POST', headers: { 'X-Video-Plus': '1', ...(cabeceras || {}) } };
  if (cuerpo !== undefined) {
    if (crudo) op.body = cuerpo; else { op.body = JSON.stringify(cuerpo); op.headers['Content-Type'] = 'application/json'; }
  }
  op.credentials = 'include'; // cookie de Cloudflare Access
  op.redirect = 'manual';     // si Access pide login, redirige a su página: lo detectamos acá
  let r;
  try { r = await fetch(BASE + ruta, op); }
  catch (e) { throw new Error('No hay conexión con el servidor de Video Plus (' + (BASE || location.origin) + ').'); }
  if (r.type === 'opaqueredirect' || (r.status >= 300 && r.status < 400)) throw new Error('LOGIN');
  const tipo = r.headers.get('Content-Type') || '';
  if (!tipo.includes('application/json')) throw new Error(r.ok || r.status === 403 ? 'LOGIN' : 'Error ' + r.status);
  const d = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(d.error || ('Error ' + r.status));
  return d;
}

function avisoServidor(err) {
  const a = $('#aviso-servidor');
  if (!err) { a.style.display = 'none'; return; }
  a.style.display = 'block';
  if (err.message === 'LOGIN') {
    a.innerHTML = 'Tenés que iniciar sesión en el servidor de Video Plus. <a href="' + esc(BASE + '/') + '" target="_blank" rel="noopener"><button>Iniciar sesión</button></a>';
  } else {
    a.innerHTML = esc(err.message) + (EXT ? ' Revisá la dirección en <a href="#ajustes">Ajustes &gt; Servidor</a>.' : '');
  }
}

// ---------- pestañas ----------
function mostrar() {
  const tab = (location.hash || '#nuevo').slice(1);
  if (tab !== 'perfiles') guardarYa();
  $$('.tab').forEach((s) => s.classList.toggle('visible', s.id === 'tab-' + tab));
  $$('nav a').forEach((a) => a.classList.toggle('activa', a.dataset.tab === tab));
  if (tab === 'perfiles') dibujarPerfiles();
  if (tab === 'ajustes') dibujarAjustes();
}
window.addEventListener('hashchange', mostrar);

// ---------- carga ----------
async function cargar() {
  try {
    estado = await api('/api/estado');
    avisoServidor(null);
  } catch (e) { avisoServidor(e); return false; }
  $('#usuario').textContent = estado.usuario === 'local' ? '' : estado.usuario;
  if (!perfilPorId(perfilNuevo)) perfilNuevo = perfiles()[0]?.id || '';
  dibujarNuevo();
  if (!editando) dibujarLista();
  if (Date.now() - modelosT > 60000) cargarModelos();
  const activos = estado.trabajos.filter((t) => ['en_cola', 'descargando', 'editando', 'publicando', 'para_revisar'].includes(t.estado)).length;
  $('#contador').textContent = activos || '';
  return true;
}

// ====================== NUEVO ======================
const selFormato = (actual, extra) => `<select ${extra || ''}>${FORMATOS.map(([v, n]) => `<option value="${v}" ${actual === v ? 'selected' : ''}>${n}</option>`).join('')}</select>`;
const formatosDe = (t) => { const o = t.opciones || {}; return Object.fromEntries(Object.keys(t.redes).map((r) => [r, (o.formatos || {})[r] || o.formato || 'vertical_difuminado'])); };

function dibujarNuevo() {
  $('#perfiles-elegir').innerHTML = perfiles().map((p) => `<label class="chip ${p.id === perfilNuevo ? 'activo' : ''}">
      <input type="radio" name="perfil" value="${p.id}" ${p.id === perfilNuevo ? 'checked' : ''}>
      ${p.hay_logo ? `<img src="${urlLogo(p)}" alt="">` : ''}<span>${esc(p.nombre)}</span></label>`).join('');
  const p = perfilPorId(perfilNuevo);
  if (!p) return;
  const nuevo = aplicadoPara !== p.id;
  const firma = JSON.stringify([p.id, p.nombre, p.conectadas, nuevo]);
  if (nuevo || firma !== firmaRedes) {
    // conservar lo que ya se eligió en pantalla (salvo al cambiar de perfil: ahí van los valores del perfil)
    const antes = {};
    $$('#redes-elegir .red').forEach((f) => { const c = f.querySelector('input'); antes[c.value] = { marcada: c.checked, formato: f.querySelector('select').value }; });
    $('#redes-elegir').innerHTML = Object.keys(RED).map((r) => {
      const k = p.conectadas[r] || {};
      const d = nuevo || !antes[r] ? (((mem.leer('u_redes', {})[p.id]) || {})[r] || p.por_red[r]) : antes[r];
      return `<div class="red ${k.ok ? '' : 'apagada'}"><label><input type="checkbox" value="${r}" ${k.ok ? '' : 'disabled'} ${k.ok && d.marcada ? 'checked' : ''}>
        <span class="ico ${r}">${LETRA[r]}</span><span>${RED[r]}<span class="cuenta">${k.ok ? esc(k.cuenta || 'Conectada') : 'Sin conectar en ' + esc(p.nombre)}</span></span></label>
        ${selFormato(d.formato, `data-formato="${r}" title="Formato para ${RED[r]}"`)}</div>`;
    }).join('');
    firmaRedes = JSON.stringify([p.id, p.nombre, p.conectadas, false]);
  }
  $('#logo-aviso').textContent = p.hay_logo ? `Se le pone el logo de ${p.nombre} (ubicación y tamaño en Perfiles).` : `${p.nombre} no tiene logo: se carga en Perfiles.`;
  if (nuevo) {
    aplicadoPara = p.id;
  }
}

// Redes y formatos: se recuerdan por perfil
function guardarUltimoRedes() {
  const todo = mem.leer('u_redes', {}), antes = todo[perfilNuevo] || {}, r = { ...antes };
  $$('#redes-elegir .red').forEach((f) => { const c = f.querySelector('input'); if (!c.disabled) r[c.value] = { marcada: c.checked, formato: f.querySelector('select').value }; });
  todo[perfilNuevo] = r; mem.guardar('u_redes', todo);
}
$('#redes-elegir').addEventListener('change', guardarUltimoRedes);
$('#revisar').checked = mem.leer('u_revisar', false);
$('#revisar').addEventListener('change', () => mem.guardar('u_revisar', $('#revisar').checked));
$('#op-transcribir').checked = mem.leer('u_transcribir', true);
$('#op-transcribir').addEventListener('change', () => mem.guardar('u_transcribir', $('#op-transcribir').checked));

$('#perfiles-elegir').addEventListener('change', (e) => {
  if (e.target.name !== 'perfil') return;
  perfilNuevo = e.target.value;
  localStorage.setItem('vp_perfil', perfilNuevo);
  dibujarNuevo();
});

$('#archivo').addEventListener('change', async (ev) => {
  const f = ev.target.files[0];
  archivoSubido = null;
  if (!f) return;
  $('#url').value = '';
  const est = $('#estado-subida');
  est.textContent = 'Subiendo…';
  $('#enviar').disabled = true;
  try {
    const d = await new Promise((ok, mal) => {
      const x = new XMLHttpRequest();
      x.open('POST', BASE + '/api/subir');
      x.withCredentials = true;
      x.setRequestHeader('X-Video-Plus', '1');
      x.setRequestHeader('X-Nombre', encodeURIComponent(f.name));
      x.upload.onprogress = (e) => { if (e.lengthComputable) est.textContent = 'Subiendo… ' + Math.round(e.loaded * 100 / e.total) + '%'; };
      x.onload = () => { let d = {}; try { d = JSON.parse(x.responseText); } catch (e) {} x.status < 300 ? ok(d) : mal(new Error(d.error || 'Error ' + x.status)); };
      x.onerror = () => mal(new Error('Se cortó la subida.'));
      x.send(f);
    });
    archivoSubido = d;
    est.textContent = 'Listo: ' + f.name;
  } catch (e) { est.textContent = e.message; }
  $('#enviar').disabled = false;
});
$('#url').addEventListener('input', () => { if ($('#url').value) { archivoSubido = null; $('#archivo').value = ''; $('#estado-subida').textContent = 'Hasta 1,5 GB.'; } });

// Redes del pedido. Para la previsualización no hace falta haber elegido: se usan las marcadas del perfil o la primera conectada.
function redesDe(soloPrevia) {
  const marcadas = $$('#redes-elegir input:checked').map((i) => i.value);
  if (marcadas.length || !soloPrevia) return marcadas;
  const p = perfilPorId(perfilNuevo) || {};
  const conectadas = Object.keys(RED).filter((r) => (p.conectadas[r] || {}).ok);
  const delPerfil = conectadas.filter((r) => p.por_red[r].marcada);
  return delPerfil.length ? delPerfil : conectadas.slice(0, 1);
}

async function enviarVideo(soloPrevia) {
  const msg = $('#msg-nuevo');
  msg.className = 'msg'; msg.textContent = '';
  const d = {
    perfil: perfilNuevo,
    url: $('#url').value.trim(), archivo: archivoSubido?.archivo || '', nombre_archivo: archivoSubido?.nombre || '',
    formatos: Object.fromEntries($$('#redes-elegir select[data-formato]').map((s) => [s.dataset.formato, s.value])),
    inicio: parseFloat($('#inicio').value) || 0, fin: parseFloat($('#fin').value) || 0,
    logo: !!(perfilPorId(perfilNuevo) || {}).hay_logo, titulo: '', texto: '', hashtags: (perfilPorId(perfilNuevo) || {}).hashtags || '',
    redes: redesDe(soloPrevia),
    previa: !!soloPrevia,
    revisar: soloPrevia || $('#revisar').checked,
    transcribir: $('#op-transcribir').checked,
  };
  $('#enviar').disabled = true; $('#previa').disabled = true;
  try {
    await api('/api/trabajo', d);
    ['#url', '#inicio', '#fin'].forEach((s) => $(s).value = '');
    $('#archivo').value = ''; archivoSubido = null; $('#estado-subida').textContent = 'Hasta 1,5 GB.';
    toast(soloPrevia ? 'Procesando. Cuando termine, ves la previsualización en Publicaciones.' : 'Video en cola. Lo ves en Publicaciones.');
    location.hash = '#publicaciones';
    cargar();
  } catch (e) { msg.className = 'msg error'; msg.textContent = e.message; }
  $('#enviar').disabled = false; $('#previa').disabled = false;
}
$('#enviar').addEventListener('click', () => enviarVideo(false));
$('#previa').addEventListener('click', () => enviarVideo(true));

// ====================== PUBLICACIONES ======================
const RED_TOPE = { x: 280, instagram: 2200, tiktok: 2200, linkedin: 3000, facebook: 60000, youtube: 4900 }; // largo máximo del texto
const LIM_TAGS = { instagram: 30, facebook: 30, youtube: 15, tiktok: 5 }; // máximo de hashtags de cada red
const pestana = {};   // pestaña activa de cada publicación en revisión ("todas" o una red)
const estiloIA = {};  // estilo de la IA (el perfil cuyas instrucciones se usan) elegido en cada publicación
const comunDe = (t, campo) => (t.opciones[campo] || (campo === 'titulo' ? t.titulo_fuente : campo === 'texto' ? t.texto_fuente : '') || '');
const pestanaDe = (t) => (['todas', ...Object.keys(t.redes)].includes(pestana[t.id]) ? pestana[t.id] : 'todas');
function valorDe(t, red, campo) {
  const ov = red && red !== 'todas' ? ((t.opciones.por_red || {})[red] || {}) : {};
  if (campo === 'hashtags') return 'hashtags' in ov ? ov.hashtags : (t.opciones.hashtags || '');
  return ov[campo] || comunDe(t, campo);
}
const listaTags = (s) => (s || '').split(/[\s,]+/).map((h) => h.replace(/^#+/, '')).filter(Boolean).map((h) => '#' + h);

let modelosIA = [], modelosT = 0;
const nombreModelo = (n) => { const m = n.match(/^qwen2\.5:(\d+(?:\.\d+)?)b/i); return m ? `Qwen 2.5 de ${m[1]} mil millones` : n; };
const motoresIA = () => [...(modelosIA.length ? modelosIA : ['qwen2.5:14b-instruct']).map((n) => ['ollama:' + n, nombreModelo(n) + ' (en esta computadora)']),
  ['navegador', 'IA del navegador (Chrome)']];
async function cargarModelos() {
  modelosT = Date.now();
  try { const d = await api('/api/modelos'); const n = d.modelos || []; if (JSON.stringify(n) !== JSON.stringify(modelosIA)) { modelosIA = n; if (!editando) dibujarLista(); } } catch { /* sin servidor */ }
}

function editorTextos(t) {
  const o = t.opciones, act = pestanaDe(t), todas = act === 'todas', lim = LIM_TAGS[act];
  const tags = listaTags(valorDe(t, act, 'hashtags'));
  const conEstilo = perfiles().filter((p) => p.instr_titulo || p.instr_texto || p.id === t.perfil);
  const guardadoE = mem.leer('u_estilo', '');
  const estilo = estiloIA[t.id] || (conEstilo.some((p) => p.id === guardadoE) ? guardadoE : t.perfil);
  const motores = motoresIA().map((m) => m[0]), guardadoM = mem.leer('u_motor', '');
  const motor = motores.includes(guardadoM) ? guardadoM : motores[0];
  const usarT = mem.leer('u_usarT', true), usarO = mem.leer('u_usarO', true), oculto = mem.leer('u_oculto', {});
  const ocultoT = !!oculto.trans, ocultoO = !!oculto.orig;
  const texto = valorDe(t, act, 'texto');
  return `<div class="pestanas">${['todas', ...Object.keys(t.redes)].map((x) =>
      `<button type="button" class="${x === act ? 'on' : ''}" data-pest="${x}" data-id="${t.id}">${x === 'todas' ? 'Para todas' : RED[x]}</button>`).join('')}</div>
    ${todas ? '' : `<p class="sub">Texto propio de ${RED[act]}. Si lo dejás igual que "Para todas", sigue a ese.</p>`}
    <label>Título <small>(YouTube, Facebook y LinkedIn)</small><input data-c="titulo" data-r="${act}" data-id="${t.id}" value="${esc(valorDe(t, act, 'titulo'))}"></label>
    <label>Texto <small data-cuenta="${t.id}">${texto.length} caracteres${RED_TOPE[act] ? ' · máximo ' + RED_TOPE[act] + ' en ' + RED[act] : ''}</small>
      <textarea data-c="texto" data-r="${act}" data-id="${t.id}" rows="7">${esc(texto)}</textarea></label>
    <div class="et-tags"><span class="rotulo">Hashtags ${lim ? `<small>(máximo ${lim} en ${RED[act]})</small>` : ''}</span>
      <div class="chips-tags" data-tags="${act}" data-id="${t.id}">${tags.map((h) => `<span class="chip">${esc(h)}<button type="button" data-quitar="${esc(h)}" data-id="${t.id}" data-r="${act}" aria-label="Quitar ${esc(h)}">×</button></span>`).join('')}
        <input data-nuevo-tag data-id="${t.id}" data-r="${act}" placeholder="Escribí un hashtag y pulsá Enter"></div>
      ${todas ? `<div class="fila"><button type="button" class="sec" data-aplicar="${t.id}">Aplicar a todas las redes</button>
        <small>Todas usan estos hashtags, respetando el máximo de cada red (Instagram y Facebook 30, YouTube 15, TikTok 5).</small></div>` : ''}</div>
    <div class="ia-fila"><label>Motor de IA <select data-motor="${t.id}">${motoresIA().map(([v, n]) => `<option value="${esc(v)}" ${v === motor ? 'selected' : ''}>${esc(n)}</option>`).join('')}</select></label>
      <label>Estilo de la IA <select data-estilo="${t.id}">${conEstilo.map((p) => `<option value="${p.id}" ${p.id === estilo ? 'selected' : ''}>${esc(p.nombre)}</option>`).join('')}</select></label></div>
    <small class="sub">El estilo son las instrucciones de ese perfil. Se usan al pulsar "Generar de nuevo con IA" y "Mejorar con IA".</small>
    <div class="ia-fila"><button type="button" class="sec" data-ia="${t.id}" data-modo="gen">Generar de nuevo con IA</button>
      <button type="button" class="sec" data-ia="${t.id}" data-modo="mej">Mejorar con IA</button></div>
    <small data-iaest="${t.id}"></small>
    <div class="fuente"><div class="fuente-cab"><label class="check"><input type="checkbox" data-iat="${t.id}" ${t.transcripcion ? (usarT ? 'checked' : '') : 'disabled'}> Usar la transcripción</label>
        <button type="button" class="enlace" data-ver="trans">${ocultoT ? 'Mostrar' : 'Ocultar'}</button></div>
      ${ocultoT ? '' : `<div class="fuente-cuerpo">${t.transcripcion ? esc(t.transcripcion) : `<i>${esc(t.transcripcion_error || 'Este video no tiene transcripción (se pide al procesarlo, en el paso 2).')}</i>`}</div>`}</div>
    <div class="fuente"><div class="fuente-cab"><label class="check"><input type="checkbox" data-iao="${t.id}" ${(t.titulo_fuente || t.texto_fuente) ? (usarO ? 'checked' : '') : 'disabled'}> Usar el título y la descripción originales</label>
        <button type="button" class="enlace" data-ver="orig">${ocultoO ? 'Mostrar' : 'Ocultar'}</button></div>
      ${ocultoO ? '' : `<div class="fuente-cuerpo">${(t.titulo_fuente || t.texto_fuente) ? `<b>${esc(t.titulo_fuente || '')}</b>\n${esc(t.texto_fuente || '')}` : '<i>El video original no trae título ni descripción.</i>'}</div>`}</div>`;
}

function dibujarLista() {
  const sel = $('#filtro-perfil');
  const actual = sel.value;
  sel.innerHTML = '<option value="">Todos los perfiles</option>' + perfiles().map((p) => `<option value="${p.id}">${esc(p.nombre)}</option>`).join('');
  sel.value = perfilPorId(actual) ? actual : '';
  const ts = estado.trabajos.filter((t) => !sel.value || t.perfil === sel.value);
  if (!ts.length) { $('#lista').innerHTML = '<div class="vacio">Todavía no hay videos.</div>'; return; }
  $('#lista').innerHTML = ts.map((t) => {
    const o = t.opciones || {};
    const tit = o.titulo || t.titulo_fuente || t.nombre_archivo || t.url || '(sin título)';
    const fs = formatosDe(t);
    const distintos = [...new Set(Object.values(fs))];
    const filas = Object.entries(t.redes).map(([r, x]) => `<div class="fila-red"><span class="ico ${r}">${LETRA[r]}</span>
        <b>${RED[r]}</b> <span>${ESTADO_RED[x.estado] || x.estado}</span>
        ${distintos.length > 1 ? `<span class="det">${NOMBRE_FORMATO[fs[r]] || ''}</span>` : ''}
        ${x.cuenta ? `<span class="det">${esc(x.cuenta)}</span>` : ''}
        ${x.url ? `<a href="${esc(x.url)}" target="_blank" rel="noopener">ver</a>` : ''}
        ${x.nota ? `<span class="det">${esc(x.nota)}</span>` : ''}
        ${x.error ? `<span class="err">${esc(x.error)}</span>` : ''}</div>`).join('');
    const fecha = new Date(t.creado * 1000).toLocaleString('es-AR', { dateStyle: 'short', timeStyle: 'short' });
    const info = Object.values(t.infos || {})[0] || t.info;
    const dur = info?.duracion ? ` · ${Math.round(info.duracion)} s` : '';
    const urlVideo = (f) => `${BASE}/api/trabajo/${t.id}/video?formato=${f}`;
    let revision = '';
    if (t.estado === 'para_revisar') {
      revision = `<div class="revision"><div class="videos">${distintos.map((f) => `<figure><video src="${urlVideo(f)}" controls preload="metadata"></video>
        <figcaption>${NOMBRE_FORMATO[f] || f}: ${Object.keys(fs).filter((r) => fs[r] === f).map((r) => RED[r]).join(', ')}</figcaption></figure>`).join('')}</div>
        <div>${editorTextos(t)}</div></div>`;
    }
    const puedeVer = ['publicando', 'listo', 'parcial'].includes(t.estado) || (t.estado === 'error' && info);
    const acciones = [
      t.estado === 'para_revisar' ? `<button class="principal" data-a="aprobar" data-id="${t.id}">Aprobar y publicar</button>` : '',
      ['error', 'parcial'].includes(t.estado) ? `<button data-a="reintentar" data-id="${t.id}">Reintentar lo que falló</button>` : '',
      ...(puedeVer ? distintos.map((f) => `<a href="${urlVideo(f)}" target="_blank" rel="noopener"><button>Ver ${distintos.length > 1 ? esc(NOMBRE_FORMATO[f] || f) : 'video adaptado'}</button></a>`) : []),
      !['descargando', 'editando', 'publicando'].includes(t.estado) ? `<button class="peligro" data-a="borrar" data-id="${t.id}">Borrar</button>` : '',
    ].join('');
    return `<div class="item"><div class="cab"><div><div class="tit"><span class="etiqueta">${esc(t.perfil_nombre || '')}</span> ${esc(tit)}</div>
        <div class="origen">${esc(t.url || ('Archivo: ' + (t.nombre_archivo || '')))} · ${distintos.map((f) => NOMBRE_FORMATO[f] || f).join(' + ')}${dur} · ${fecha}${t.usuario && t.usuario !== 'local' ? ' · ' + esc(t.usuario) : ''}</div></div>
        <span class="estado e-${t.estado}">${ESTADO[t.estado] || t.estado}${t.paso ? ' · ' + esc(t.paso) : ''}</span></div>
      ${t.error ? `<p class="msg error">${esc(t.error)}</p>` : ''}
      ${revision}<div class="filas-redes">${filas}</div><div class="acciones">${acciones}</div></div>`;
  }).join('');
}
$('#filtro-perfil').addEventListener('change', dibujarLista);

$('#lista').addEventListener('focusin', (e) => { if (e.target.dataset.c || e.target.matches('[data-nuevo-tag]')) editando = true; });

// Guarda un campo del editor: en "Para todas" es el valor común; en una red, su valor propio (o ninguno si queda igual al común).
async function guardarCampo(el) {
  const id = el.dataset.id, campo = el.dataset.c, red = el.dataset.r || 'todas';
  const t = estado.trabajos.find((x) => x.id === id);
  if (!t) return;
  const cuerpo = red === 'todas' ? { [campo]: el.value }
    : { por_red: { [red]: { [campo]: el.value.trim() === comunDe(t, campo).trim() ? null : el.value } } };
  await api(`/api/trabajo/${id}/texto`, cuerpo);
}
$('#lista').addEventListener('focusout', async (e) => {
  const el = e.target;
  if (el.matches('[data-nuevo-tag]')) { editando = false; return; }
  if (!el.dataset.c) return;
  editando = false;
  try { await guardarCampo(el); await cargar(); } catch (err) { toast(err.message); }
});
$('#lista').addEventListener('input', (e) => {
  const el = e.target;
  if (el.matches('textarea[data-c="texto"]')) {
    const c = $(`[data-cuenta="${el.dataset.id}"]`), r = el.dataset.r;
    if (c) c.textContent = `${el.value.length} caracteres${RED_TOPE[r] ? ' · máximo ' + RED_TOPE[r] + ' en ' + RED[r] : ''}`;
  }
});

async function guardarTags(id, red, lista) {
  const s = lista.join(' ');
  await api(`/api/trabajo/${id}/texto`, red === 'todas' ? { hashtags: s } : { por_red: { [red]: { hashtags: s } } });
  editando = false; await cargar();
}
$('#lista').addEventListener('keydown', async (e) => {
  const el = e.target;
  if (!el.matches('[data-nuevo-tag]') || !['Enter', ',', ' '].includes(e.key)) return;
  e.preventDefault();
  const nuevo = listaTags(el.value);
  if (!nuevo.length) return;
  const t = estado.trabajos.find((x) => x.id === el.dataset.id);
  const lista = [...new Set([...listaTags(valorDe(t, el.dataset.r, 'hashtags')), ...nuevo])];
  try { await guardarTags(t.id, el.dataset.r, lista); } catch (err) { toast(err.message); }
});
$('#lista').addEventListener('click', async (e) => {
  const q = e.target.closest('button[data-quitar]');
  if (q) {
    const t = estado.trabajos.find((x) => x.id === q.dataset.id);
    try { await guardarTags(t.id, q.dataset.r, listaTags(valorDe(t, q.dataset.r, 'hashtags')).filter((h) => h !== q.dataset.quitar)); } catch (err) { toast(err.message); }
    return;
  }
  const pe = e.target.closest('button[data-pest]');
  if (pe) { pestana[pe.dataset.id] = pe.dataset.pest; dibujarLista(); return; }
  const ap = e.target.closest('button[data-aplicar]');
  if (ap) {
    try { await api(`/api/trabajo/${ap.dataset.aplicar}/texto`, { limpiar_por_red: ['hashtags'] }); toast('Todas las redes usan estos hashtags.'); await cargar(); } catch (err) { toast(err.message); }
  }
});
$('#lista').addEventListener('change', (e) => {
  const el = e.target;
  if (el.dataset.estilo) { estiloIA[el.dataset.estilo] = el.value; mem.guardar('u_estilo', el.value); }
  if (el.dataset.motor) mem.guardar('u_motor', el.value);
  if (el.dataset.iat) mem.guardar('u_usarT', el.checked);
  if (el.dataset.iao) mem.guardar('u_usarO', el.checked);
});
$('#lista').addEventListener('click', (e) => {
  const b = e.target.closest('button[data-ver]');
  if (!b) return;
  const o = mem.leer('u_oculto', {}); o[b.dataset.ver] = !o[b.dataset.ver]; mem.guardar('u_oculto', o); dibujarLista();
});

$('#lista').addEventListener('click', async (e) => {
  const b = e.target.closest('button[data-a]');
  if (!b) return;
  const a = b.dataset.a;
  if (a === 'borrar' && !confirm('¿Borrar esta publicación de la lista? No la borra de las redes.')) return;
  b.disabled = true;
  try {
    if (a === 'aprobar') { // guardar lo que esté escrito antes de aprobar
      for (const campo of $$(`[data-id="${b.dataset.id}"][data-c]`)) await guardarCampo(campo);
    }
    await api(`/api/trabajo/${b.dataset.id}/${a}`, {});
    editando = false;
    cargar();
  } catch (err) { toast(err.message); b.disabled = false; }
});

// ====================== PERFILES ======================
// Datos técnicos de la app de cada red: se piden solo la primera vez que se toca "+ Conectar" en un perfil.
const CUENTAS = [
  { b: 'youtube', redes: ['youtube'], titulo: 'YouTube', portal: 'console.cloud.google.com', oauth: true,
    pasos: 'Creá un proyecto, activá "YouTube Data API v3", configurá la pantalla de consentimiento y creá un ID de cliente OAuth de tipo "Aplicación web" con esta dirección de vuelta. Hasta que Google audite el proyecto, los videos suben como privados.',
    campos: [['client_id', 'ID de cliente'], ['client_secret', 'Secreto del cliente', 1]] },
  { b: 'meta', redes: ['facebook', 'instagram'], titulo: 'Facebook e Instagram', portal: 'developers.facebook.com', oauth: true,
    pasos: 'Creá una app de tipo "Empresa", agregá "Inicio de sesión con Facebook para empresas" y la API de Instagram con inicio de sesión de Facebook, y cargá esta dirección de vuelta en "URI de redireccionamiento de OAuth válidos". El Instagram tiene que ser profesional y estar vinculado a la página.',
    campos: [['app_id', 'Identificador de la app'], ['app_secret', 'Clave secreta de la app', 1]] },
  { b: 'tiktok', redes: ['tiktok'], titulo: 'TikTok', portal: 'developers.tiktok.com', oauth: true,
    pasos: 'Creá una app, agregá "Login Kit" y "Content Posting API" y registrá esta dirección de vuelta. TikTok exige https: conectá la cuenta entrando por la dirección de Cloudflare. Hasta que TikTok audite la app, el video llega como borrador.',
    campos: [['client_key', 'Client key'], ['client_secret', 'Client secret', 1]] },
  { b: 'linkedin', redes: ['linkedin'], titulo: 'LinkedIn', portal: 'linkedin.com/developers', oauth: true,
    pasos: 'Creá una app (pide una página de empresa), agregá "Share on LinkedIn" y "Sign In with LinkedIn using OpenID Connect" y cargá esta dirección de vuelta en "Authorized redirect URLs". El permiso dura 60 días.',
    campos: [['client_id', 'Client ID'], ['client_secret', 'Client secret', 1]] },
  { b: 'x', redes: ['x'], titulo: 'X', portal: 'developer.x.com', oauth: true,
    pasos: 'X cobra cada publicación con créditos. En la app, en "User authentication settings", activá OAuth 2.0 de tipo "Web App", permisos de "Lectura y escritura" y esta dirección de vuelta. Después copiá el "OAuth 2.0 Client ID" y su "Client Secret".',
    campos: [['client_id', 'OAuth 2.0 Client ID'], ['client_secret', 'Client Secret', 1]] },
];
const opcionesSel = (pares, actual) => pares.map(([v, n]) => `<option value="${v}" ${actual === v ? 'selected' : ''}>${n}</option>`).join('');

const appCargada = (p, b) => !!p.hay_app[b];
// campos de los datos de una app: en Ajustes (común) o en un perfil (propia, opcional)
function camposApp(t, datos, atributo) {
  return `<div class="dos">${t.campos.map(([k, n, secreto]) => `<label>${n}<input ${secreto ? 'type="password"' : ''} ${atributo}="${t.b}" data-k="${k}"
      value="${secreto ? '' : esc(datos[k] || '')}" placeholder="${secreto && datos[k] ? 'Guardado (dejalo vacío para no cambiarlo)' : ''}" autocomplete="off"></label>`).join('')}</div>`;
}

function dibujarListaPerfiles() {
  $('#perfiles-lista').innerHTML = perfiles().map((p) => {
    const n = Object.values(p.conectadas).filter((k) => k.ok).length;
    return `<button class="perfil-item ${p.id === perfilEdit ? 'activo' : ''}" data-perfil="${p.id}">
      ${p.hay_logo ? `<img src="${urlLogo(p)}" alt="">` : '<span class="sin-logo">—</span>'}
      <span><b>${esc(p.nombre)}</b><small>${n} ${n === 1 ? 'red conectada' : 'redes conectadas'}</small></span></button>`;
  }).join('');
}

function dibujarPerfiles() {
  if (!perfilPorId(perfilEdit)) perfilEdit = perfilNuevo || perfiles()[0]?.id || '';
  dibujarListaPerfiles();
  const p = perfilPorId(perfilEdit);
  if (!p) { $('#perfil-editor').innerHTML = ''; return; }
  const lg = p.logo || {};
  $('#perfil-editor').innerHTML = `
    <div class="tarjeta">
      <div class="cab-perfil">
        <label class="nombre-perfil">Nombre<input id="pe-nombre" data-g="nombre" value="${esc(p.nombre)}"></label>
        <div class="acciones"><button id="pe-duplicar">Duplicar</button><button id="pe-borrar" class="peligro">Borrar</button></div>
      </div>
      <small id="pe-guardado" class="guardado">Los cambios se guardan solos.</small>
    </div>
    <div class="tarjeta">
      <h2>Logo</h2>
      <div class="logo-editor">
        <div class="mock"><div class="mock-video"></div>${p.hay_logo ? `<img id="pe-mock-logo" src="${urlLogo(p)}" alt="">` : ''}</div>
        <div>
          <label>Archivo PNG (mejor con fondo transparente)<input id="pe-logo-archivo" type="file" accept="image/png"></label>
          ${p.hay_logo ? '<button id="pe-logo-quitar" class="sec">Quitar logo</button>' : ''}
          <label>Ubicación<select id="pe-pos">${opcionesSel(POSICIONES, lg.posicion || 'arriba_der')}</select></label>
          <label>Tamaño (% del ancho): <span id="pe-tam-v">${lg.tam || 18}</span><input id="pe-tam" type="range" min="5" max="50" value="${lg.tam || 18}"></label>
          <label>Opacidad (%): <span id="pe-op-v">${lg.opacidad || 90}</span><input id="pe-op" type="range" min="10" max="100" value="${lg.opacidad || 90}"></label>
        </div>
      </div>
    </div>
    <div class="tarjeta">
      <h2>Valores por defecto al pasar un video</h2>
      <label>Hashtags<input id="pe-hashtags" data-g="hashtags" value="${esc(p.hashtags || '')}" placeholder="#reformalaboral #pymes"></label>
      <label>Instrucciones para el título <small>La IA las sigue al escribir el título de cada video.</small>
        <textarea id="pe-instr-titulo" data-g="instr_titulo" rows="3" placeholder="Ej.: corto, en castellano rioplatense, con gancho, sin emojis">${esc(p.instr_titulo || '')}</textarea></label>
      <label>Instrucciones para el texto <small>Y para la descripción de la publicación.</small>
        <textarea id="pe-instr-texto" data-g="instr_texto" rows="4" placeholder="Ej.: tono cercano, 2 o 3 líneas, terminar invitando a seguir la cuenta">${esc(p.instr_texto || '')}</textarea></label>
      <p class="sub">Red por red: si viene marcada al pasar un video y en qué formato sale. Cada red recibe su propia versión.</p>
      <table class="por-red"><thead><tr><th>Red</th><th>Marcada de entrada</th><th>Formato</th></tr></thead><tbody>
      ${Object.keys(RED).map((r) => `<tr><td><span class="ico ${r}">${LETRA[r]}</span> ${RED[r]}</td>
        <td><input type="checkbox" data-pr="${r}" data-campo="marcada" ${p.por_red[r].marcada ? 'checked' : ''}></td>
        <td>${selFormato(p.por_red[r].formato, `data-pr="${r}" data-campo="formato"`)}</td></tr>`).join('')}
      </tbody></table>
    </div>
    <h2 class="titulo-seccion">Cuentas de ${esc(p.nombre)}</h2>
    <p class="sub">Tocá "+ Conectar" y entrá con la cuenta de ${esc(p.nombre)} (si tenés varios canales, elegí el de ${esc(p.nombre)}).</p>
    <div id="pe-cuentas">${dibujarCuentasHtml(p)}</div>`;
  posicionarMock();
}

const ORDEN_CONEXION = ['linkedin', 'tiktok', 'youtube', 'facebook', 'instagram', 'x'];
const BLOQUE_DE = { youtube: 'youtube', facebook: 'meta', instagram: 'meta', tiktok: 'tiktok', linkedin: 'linkedin', x: 'x' };
const urlConectar = (p, b) => `${BASE}/oauth/inicio/${b}?perfil=${p.id}`;

function dibujarCuentasHtml(p) {
  return ORDEN_CONEXION.map((r) => {
    const b = BLOQUE_DE[r], t = CUENTAS.find((x) => x.b === b);
    const cu = p.cuentas[b] || {}, k = p.conectadas[r] || {};
    let opciones = '';
    if (r === 'youtube') opciones = `<label>Visibilidad<select data-cb="youtube" data-k="privacidad">${opcionesSel([['public', 'Público'], ['unlisted', 'No listado'], ['private', 'Privado']], cu.privacidad || 'public')}</select></label>`;
    if (r === 'facebook' && cu.paginas?.length > 1) opciones = `<label>Página<select data-cb="meta" data-k="pagina_elegida">${opcionesSel(cu.paginas.map((x) => [x.id, x.nombre + (x.ig_usuario ? ' · Instagram @' + x.ig_usuario : '')]), cu.pagina_elegida)}</select></label>`;
    if (r === 'tiktok') opciones = `<label>Cómo publicar<select data-cb="tiktok" data-k="modo">${opcionesSel([['borrador', 'Borrador en TikTok'], ['directo', 'Publicar directo (app auditada)']], cu.modo || 'borrador')}</select></label>`;
    const avatar = p.hay_logo ? `<img src="${urlLogo(p)}" alt="">` : `<span class="ico ${r}">${LETRA[r]}</span>`;
    const caja = k.ok ? `<div class="cuenta-box">${avatar}<div><b>${esc(k.cuenta || p.nombre)}</b><span class="activa">Activa</span></div>
        <div class="cuenta-acciones">${opciones}<button class="enlace" data-desconectar="${b}">Desconectar</button></div></div>`
      : (r === 'instagram' && (p.conectadas.facebook || {}).ok ? '<p class="sub">La página de Facebook conectada no tiene un Instagram profesional vinculado.</p>' : '');
    return `<div class="tarjeta red-con" data-red="${r}">
      <div class="cab-red"><span class="ico ${r}">${LETRA[r]}</span><b>${RED[r]}</b>
        <button class="conectar" data-conectar="${r}">+ ${k.ok ? 'Volver a conectar' : 'Conectar'}</button></div>
      ${caja}
    </div>`;
  }).join('');
}

function posicionarMock() {
  const img = $('#pe-mock-logo');
  if (!img) return;
  const pos = $('#pe-pos').value, tam = +$('#pe-tam').value, op = +$('#pe-op').value;
  img.style.width = tam + '%';
  img.style.opacity = op / 100;
  const m = '4%';
  Object.assign(img.style, { top: '', bottom: '', left: '', right: '', transform: '' });
  if (pos === 'centro') Object.assign(img.style, { top: '50%', left: '50%', transform: 'translate(-50%,-50%)' });
  else {
    img.style[pos.startsWith('arriba') ? 'top' : 'bottom'] = m;
    img.style[pos.endsWith('der') ? 'right' : 'left'] = m;
  }
}

$('#perfiles-lista').addEventListener('click', async (e) => {
  const b = e.target.closest('[data-perfil]');
  if (!b) return;
  await guardarYa();
  perfilEdit = b.dataset.perfil;
  dibujarPerfiles();
});

$('#perfil-crear').addEventListener('click', async () => {
  try {
    await guardarYa();
    const r = await api('/api/perfil', { nombre: $('#perfil-nuevo-nombre').value });
    $('#perfil-nuevo-nombre').value = '';
    perfilEdit = r.id;
    await cargar(); dibujarPerfiles();
    toast('Perfil creado. Cargale el logo y conectá sus cuentas.');
  } catch (e) { toast(e.message); }
});

// ---- guardado automático: cada cambio se graba solo, sin botón ----
let pendientes = {}, reloj = null, guardando = Promise.resolve();
function marcarGuardado(t, error) { const g = $('#pe-guardado'); if (g) { g.textContent = t; g.classList.toggle('error', !!error); } }
function mezclar(a, b) { for (const [k, v] of Object.entries(b)) a[k] = (v && typeof v === 'object' && !Array.isArray(v)) ? mezclar(a[k] || {}, v) : v; return a; }
function programar(cambio, ya) {
  mezclar(pendientes, cambio);
  marcarGuardado('Guardando…');
  clearTimeout(reloj);
  reloj = setTimeout(guardarYa, ya ? 0 : 700);
}
function guardarYa() {
  clearTimeout(reloj);
  const pid = perfilEdit, d = pendientes;
  pendientes = {};
  if (!Object.keys(d).length) return guardando;
  guardando = guardando.then(async () => {
    try {
      await api(`/api/perfil/${pid}`, d);
      marcarGuardado('Guardado ✓');
      if (aplicadoPara === pid) aplicadoPara = null; // que "Nuevo" tome los valores nuevos
      const antes = perfilPorId(pid);
      const appAntes = antes && CUENTAS.map((t) => appCargada(antes, t.b)).join();
      await cargar();
      const p = perfilPorId(pid);
      if (perfilEdit === pid && p) {
        dibujarListaPerfiles();
        if (d.cuentas && CUENTAS.map((t) => appCargada(p, t.b)).join() !== appAntes) refrescarCuentas();
      }
    } catch (err) { marcarGuardado('No se guardó: ' + err.message, true); toast(err.message); }
  });
  return guardando;
}
function cambioDe(el) {
  if (el.dataset.g) return { [el.dataset.g]: el.value };
  if (el.dataset.pr) return { por_red: { [el.dataset.pr]: { [el.dataset.campo]: el.type === 'checkbox' ? el.checked : el.value } } };
  if (el.dataset.cb) {
    if (el.type === 'password' && !el.value.trim()) return null; // vacío = no cambiar el secreto guardado
    return { cuentas: { [el.dataset.cb]: { [el.dataset.k]: el.value } } };
  }
  if (['pe-pos', 'pe-tam', 'pe-op'].includes(el.id)) return { logo: { posicion: $('#pe-pos').value, tam: +$('#pe-tam').value, opacidad: +$('#pe-op').value } };
  return null;
}

$('#perfil-editor').addEventListener('input', (e) => {
  const el = e.target;
  if (['pe-pos', 'pe-tam', 'pe-op'].includes(el.id)) {
    if (el.id === 'pe-tam') $('#pe-tam-v').textContent = el.value;
    if (el.id === 'pe-op') $('#pe-op-v').textContent = el.value;
    posicionarMock();
  }
  // texto común: se guarda al dejar de escribir; las claves, al salir del campo
  if ((el.dataset.g || (el.dataset.cb && el.type !== 'password')) && (el.tagName === 'INPUT' || el.tagName === 'TEXTAREA')) {
    if (el.dataset.g === 'nombre' && !el.value.trim()) return;
    const c = cambioDe(el); if (c) programar(c);
  }
});

$('#perfil-editor').addEventListener('change', async (e) => {
  const el = e.target;
  if (el.id === 'pe-logo-archivo') {
    const f = el.files[0]; if (!f) return;
    try {
      await guardarYa(); // primero lo que esté escrito, así no se pierde nada al redibujar
      await api(`/api/perfil/${perfilEdit}/logo`, f, true);
      logoVersion[perfilEdit] = Date.now();
      toast('Logo cargado.');
      await cargar(); dibujarPerfiles();
    } catch (err) { toast(err.message); }
    return;
  }
  if (el.dataset.g === 'nombre' && !el.value.trim()) { toast('El nombre no puede quedar vacío.'); el.value = perfilPorId(perfilEdit)?.nombre || ''; return; }
  const c = cambioDe(el);
  if (c) programar(c, true);
});

$('#perfil-editor').addEventListener('click', async (e) => {
  const id = e.target.id;
  const p = perfilPorId(perfilEdit);
  if (!p) return;
  try {
    const con = e.target.closest('[data-conectar]');
    if (con) {
      const r = con.dataset.conectar, b = BLOQUE_DE[r];
      if (appCargada(p, b)) { window.open(urlConectar(p, b), '_blank'); return; }
      toast(`${RED[r]} todavía no está habilitado en el servidor de Video Plus.`);
      return;
    }
    const gc = e.target.closest('[data-guardar-conectar]');
    if (gc) {
      const r = gc.dataset.guardarConectar, b = BLOQUE_DE[r], campos = {};
      document.querySelectorAll(`[data-app="${r}"] [data-app-b]`).forEach((i) => { if (i.value.trim()) campos[i.dataset.k] = i.value.trim(); });
      const faltan = CUENTAS.find((t) => t.b === b).campos.filter(([k]) => !campos[k] && !(p.cuentas[b] || {})[k]);
      if (faltan.length) { toast('Faltan: ' + faltan.map(([, n]) => n).join(', ')); return; }
      const w = window.open('about:blank', '_blank'); // se abre ya, con el clic, para que el navegador no la bloquee
      try {
        await api(`/api/perfil/${p.id}`, { cuentas: { [b]: campos } });
        await cargar();
        if (w) w.location = urlConectar(p, b);
        refrescarCuentas();
      } catch (err) { if (w) w.close(); throw err; }
      return;
    }
    if (id === 'pe-duplicar') {
      await guardarYa();
      const nombre = prompt('Nombre del perfil nuevo (copia logo, hashtags y valores por red; las cuentas se conectan aparte):', p.nombre + ' (copia)');
      if (!nombre) return;
      const r = await api('/api/perfil', { nombre, copiar_de: p.id });
      perfilEdit = r.id;
      await cargar(); dibujarPerfiles();
    }
    if (id === 'pe-borrar') {
      if (!confirm(`¿Borrar el perfil ${p.nombre}? Se desconectan sus cuentas y se borra su logo. Las publicaciones ya hechas quedan.`)) return;
      pendientes = {}; clearTimeout(reloj);
      await api(`/api/perfil/${p.id}/borrar`, {});
      perfilEdit = '';
      await cargar(); dibujarPerfiles();
    }
    if (id === 'pe-logo-quitar') {
      await guardarYa();
      await api(`/api/perfil/${p.id}/logo/quitar`, {});
      await cargar(); dibujarPerfiles();
    }
    const d = e.target.closest('[data-desconectar]');
    if (d) {
      if (!confirm('¿Desconectar esta cuenta del perfil ' + p.nombre + '?')) return;
      await guardarYa();
      await api(`/api/perfil/${p.id}/desconectar/${d.dataset.desconectar}`, {});
      await cargar(); refrescarCuentas();
    }
  } catch (err) { toast(err.message); }
});

function refrescarCuentas() {
  const p = perfilPorId(perfilEdit);
  if (!p || !$('#pe-cuentas')) return;
  // conservar el campo donde se está escribiendo y qué datos de app estaban abiertos
  const a = document.activeElement, foco = a?.dataset?.cb ? `[data-cb="${a.dataset.cb}"][data-k="${a.dataset.k}"]` : '';
  $('#pe-cuentas').innerHTML = dibujarCuentasHtml(p);
  if (foco) document.querySelector('#pe-cuentas ' + foco)?.focus();
}
// al volver de la pestaña de conexión (OAuth), actualizar el estado de las cuentas
window.addEventListener('focus', async () => { if (location.hash === '#perfiles' && !Object.keys(pendientes).length && await cargar()) { dibujarListaPerfiles(); refrescarCuentas(); } });

// ====================== AJUSTES ======================
function dibujarAjustes() {
  $('#cookies-estado').textContent = estado.config.hay_cookies ? 'Hay cookies cargadas.' : 'No hay cookies cargadas.';
}

$('#cookies-archivo').addEventListener('change', async (e) => {
  const f = e.target.files[0]; if (!f) return;
  try { await api('/api/cookies', f, true); toast('Cookies cargadas.'); } catch (err) { toast(err.message); }
  e.target.value = ''; await cargar(); dibujarAjustes();
});
$('#cookies-quitar').addEventListener('click', async () => { await api('/api/cookies/quitar', {}); await cargar(); dibujarAjustes(); });

// ---------- servidor (solo en la extensión) ----------
if (EXT) {
  $('#tarjeta-servidor').style.display = 'block';
  $('#servidor-url').value = BASE;
  $('#servidor-guardar').addEventListener('click', async () => {
    const est = $('#servidor-estado');
    est.className = 'msg'; est.textContent = 'Probando…';
    try {
      const r = await window.PASA_GUARDAR_SERVIDOR($('#servidor-url').value);
      if (!r.ok) throw new Error(r.error);
      location.reload();
    } catch (e) { est.className = 'msg error'; est.textContent = e.message; }
  });
}

// enlace que llega desde el botón de la extensión o el menú del botón derecho
const pedido = new URLSearchParams(location.search).get('url');
if (pedido && /^https?:\/\//.test(pedido)) {
  $('#url').value = pedido;
  history.replaceState(null, '', location.pathname + '#nuevo');
}

// ---------- arranque ----------
cargar().then(mostrar);
setInterval(() => { if (!document.hidden && location.hash !== '#perfiles' && location.hash !== '#ajustes') cargar(); }, 4000);


// ---------- Escribir título y texto con la IA del navegador (Gemini Nano, sin enviar nada a internet) ----------
const recortar = (t, n) => (t.length > n ? t.slice(0, n) + '…' : t);

// Quita de las instrucciones del perfil el bloque "Formato de salida": el formato lo arma el programa.
const sinFormatoDeSalida = (t) => (t || '').split(/\n\s*formato de salida/i)[0].trim();

// Errores de voseo que comete seguido la IA chica: "protegéte" -> "protegete", "fijáte" -> "fijate".
function arreglarVoseo(t) {
  return t.replace(/\b([A-Za-zÁÉÍÓÚáéíóúñÑ]{3,})([áéí])(te|se)\b/g, (m, a, v, c) => a + { á: 'a', é: 'e', í: 'i' }[v] + c);
}

const REGLAS_FIJAS = 'Escribís en castellano rioplatense con voseo y con ortografía impecable: tildes bien puestas y palabras bien escritas. '
  + 'Voseo correcto: mirá, fijate, entrená, protegete, conocé, vení, hacé, decí, probá, sumate, animate, seguí, comentá. '
  + 'Incorrecto (no lo uses): protegéte, fijáte, conozé, tú, mira, haz, entrena, descubre. '
  + 'No ves el video: usá solo lo que está en la transcripción, el título y la descripción originales y las notas. '
  + 'No inventes hechos, nombres, armas ni lugares; si falta información, hablá en general de combate y defensa sin afirmar nada que no conste. '
  + 'Respondés solo con JSON, sin saludos ni aclaraciones.';

// Devuelve { titulo, texto } o lanza un error con un mensaje en castellano. aviso(texto) muestra el avance.
// Hace dos pedidos cortos (título y después texto), cada uno con sus propias instrucciones: a la IA chica le cuesta seguir muchas reglas juntas.
async function redactarConIA({ perfil, tema, original, transcripcion, url }, aviso) {
  if (typeof LanguageModel === 'undefined') throw new Error('Este Chrome no tiene la IA del navegador. Hace falta Chrome 138 o más nuevo con la IA integrada activada.');
  const opc = { expectedInputs: [{ type: 'text', languages: ['es'] }], expectedOutputs: [{ type: 'text', languages: ['es'] }] };
  const disp = await LanguageModel.availability(opc);
  if (disp === 'unavailable') throw new Error('La IA del navegador no está disponible en esta computadora.');
  aviso(disp === 'available' ? 'Escribiendo…' : 'Descargando la IA del navegador (una sola vez)…');
  let ajustes = {};
  try { const pr = await LanguageModel.params(); ajustes = { temperature: Math.min(0.4, pr.maxTemperature || 0.4), topK: pr.defaultTopK || 3 }; } catch { /* usa los valores de Chrome */ }
  const material = [
    transcripcion ? 'Lo que se dice en el video (transcripción):\n' + recortar(transcripcion, 3500) : '',
    original && original.titulo ? 'Título original del video: ' + recortar(original.titulo, 200) : '',
    original && original.descripcion ? 'Descripción original del video:\n' + recortar(original.descripcion, 1200) : '',
    tema ? 'Ideas o notas de la persona:\n' + recortar(tema, 800) : '',
    url ? 'Enlace del video: ' + url : '',
  ].filter(Boolean).join('\n\n');

  async function pedir(sistema, consulta, campo) {
    const sesion = await LanguageModel.create({
      ...opc, ...ajustes,
      monitor(m) { m.addEventListener('downloadprogress', (e) => aviso('Descargando la IA del navegador: ' + Math.round(e.loaded * 100) + ' %')); },
      initialPrompts: [{ role: 'system', content: sistema }],
    });
    try {
      const esquema = { type: 'object', properties: { [campo]: { type: 'string' } }, required: [campo] };
      const crudo = await sesion.prompt(consulta, { responseConstraint: esquema });
      let r; try { r = JSON.parse(crudo); } catch { const m = crudo.match(/\{[\s\S]*\}/); r = m ? JSON.parse(m[0]) : null; }
      if (!r || !String(r[campo] || '').trim()) throw new Error('La IA no devolvió un resultado que se pueda usar.');
      return arreglarVoseo(String(r[campo]).trim());
    } finally { sesion.destroy(); }
  }

  aviso('Escribiendo el título…');
  const itit = sinFormatoDeSalida(perfil.instr_titulo) || 'Título corto, claro y con gancho.';
  const titulo = (await pedir(
    REGLAS_FIJAS + '\n\nTu tarea: escribir SOLO el título de la publicación de un video. No incluyas hashtags.\nInstrucciones para el título:\n' + itit,
    material + '\n\nEscribí el título. Devolvé {"titulo": "..."}.', 'titulo')).replace(/^["“]|["”]$/g, '');
  aviso('Escribiendo el texto…');
  const itex = sinFormatoDeSalida(perfil.instr_texto) || 'Texto breve y claro.';
  const texto = await pedir(
    REGLAS_FIJAS + '\n\nTu tarea: escribir SOLO el texto (descripción) de la publicación de un video. No incluyas hashtags ni el título. '
      + 'Ignorá cualquier formato de salida que figure en las instrucciones: devolvé solo el texto.\nInstrucciones para el texto:\n' + itex,
    'Título elegido: ' + titulo + '\n\n' + material + '\n\nEscribí el texto. Devolvé {"texto": "..."}.', 'texto');
  return { titulo: titulo.slice(0, 100), texto };
}

// Escribe con la IA de esta computadora (el servidor usa Ollama); si no está, usa la de Chrome.
async function redactar(pedido, datosChrome, aviso) {
  aviso('Escribiendo con la IA de esta computadora… puede tardar uno o dos minutos.');
  try { return await api('/api/redactar', pedido); }
  catch (e) {
    if (/Ollama/.test(e.message) && datosChrome && typeof LanguageModel !== 'undefined') { aviso('Sin la IA de esta computadora; uso la de Chrome (escribe peor).'); return redactarConIA(datosChrome, aviso); }
    throw e;
  }
}

// En la previsualización: ya hay transcripción y datos originales del video. Actúa sobre la pestaña activa.
$('#lista').addEventListener('click', async (e) => {
  const b = e.target.closest('button[data-ia]');
  if (!b) return;
  const id = b.dataset.ia, mejorar = b.dataset.modo === 'mej', t = estado.trabajos.find((x) => x.id === id);
  if (!t) return;
  const est = $(`[data-iaest="${id}"]`), act = pestanaDe(t);
  const usarT = $(`[data-iat="${id}"]`).checked, usarO = $(`[data-iao="${id}"]`).checked;
  const estilo = ($(`[data-estilo="${id}"]`) || {}).value || t.perfil;
  const campoT = $(`[data-c="titulo"][data-id="${id}"]`), campoX = $(`[data-c="texto"][data-id="${id}"]`);
  b.disabled = true; editando = true;
  try {
    const motor = ($(`[data-motor="${id}"]`) || {}).value || 'ollama:qwen2.5:14b-instruct';
    const datosChrome = {
      perfil: perfilPorId(estilo) || {}, transcripcion: usarT ? t.transcripcion : '',
      original: usarO ? { titulo: t.titulo_fuente, descripcion: t.texto_fuente } : null, url: t.url,
      tema: mejorar ? 'Mejorá este texto sin cambiar los hechos.\nTítulo: ' + campoT.value + '\nTexto: ' + campoX.value : '',
    };
    let r;
    if (motor === 'navegador') {
      est.textContent = 'Escribiendo con la IA del navegador…';
      r = await redactarConIA(datosChrome, (x) => { est.textContent = x; });
    } else {
      const pedido = { perfil: estilo, trabajo: id, usar_transcripcion: usarT, usar_original: usarO, red: act === 'todas' ? '' : act,
        modo: mejorar ? 'mejorar' : 'generar', titulo_actual: campoT.value, texto_actual: campoX.value, modelo: motor.replace(/^ollama:/, '') };
      r = await redactar(pedido, mejorar ? null : datosChrome, (x) => { est.textContent = x; });
    }
    campoT.value = r.titulo || campoT.value; campoX.value = r.texto;
    await guardarCampo(campoT); await guardarCampo(campoX);
    est.textContent = 'Listo. Revisalo y cambiá lo que quieras.';
    await cargar();
  } catch (err) { est.textContent = 'No se pudo escribir con la IA: ' + err.message; }
  finally { b.disabled = false; editando = false; }
});
