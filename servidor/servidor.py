# Video Plus: toma un video (enlace o archivo), lo adapta y lo publica en otras redes/cuentas.
# Escucha solo en 127.0.0.1:8780. Desde afuera se entra por el túnel de Cloudflare con Cloudflare Access.
#
# Perfiles: cada perfil (ej. una marca o un cliente) tiene su logo, sus hashtags, sus valores por red (si va marcada
# y en qué formato sale) y SUS cuentas conectadas en cada red, sin mezclarse. La app de desarrollador de cada red se
# configura una sola vez (Ajustes) y sirve para todos; un perfil puede usar otra app propia (opcional).
import hashlib, html, json, os, queue, re, secrets, shutil, sys, threading, time, traceback, urllib.parse
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import proceso
import redes
import ia

PUERTO = 8780
AQUI = os.path.dirname(os.path.abspath(__file__))
WEB = os.path.join(os.path.dirname(AQUI), 'extension')  # la misma pantalla de la extensión
LOCAL = os.path.join(AQUI, 'local')
TRABAJOS_DIR = os.path.join(LOCAL, 'trabajos')
SUBIDAS = os.path.join(LOCAL, 'subidas')
LOGOS = os.path.join(LOCAL, 'logos')
CONFIG = os.path.join(AQUI, 'config.local.json')
APPS_LOCAL = os.path.join(AQUI, 'apps.local.json')
TRABAJOS = os.path.join(LOCAL, 'trabajos.json')
COOKIES = os.path.join(LOCAL, 'cookies.txt')
for d in (LOCAL, TRABAJOS_DIR, SUBIDAS, LOGOS):
    os.makedirs(d, exist_ok=True)

REDES = ['instagram', 'facebook', 'youtube', 'tiktok', 'linkedin', 'x']
BLOQUES = ['youtube', 'meta', 'tiktok', 'linkedin', 'x']
NOMBRE_RED = {'instagram': 'Instagram', 'facebook': 'Facebook', 'youtube': 'YouTube', 'tiktok': 'TikTok',
              'linkedin': 'LinkedIn', 'x': 'X'}
# campos secretos que nunca se mandan al navegador
SECRETOS = {'client_secret', 'app_secret', 'consumer_secret', 'access_secret', 'access_token', 'refresh_token',
            'user_token', 'token'}
# datos de cada red que se cargan desde la pantalla, por perfil: app propia opcional + opciones de la cuenta
OPCIONES_CUENTA = {
    'youtube': redes.CLAVES_APP['youtube'] + ('privacidad',),
    'meta': redes.CLAVES_APP['meta'] + ('pagina_elegida',),
    'tiktok': redes.CLAVES_APP['tiktok'] + ('modo', 'privacidad'),
    'linkedin': redes.CLAVES_APP['linkedin'],
    'x': redes.CLAVES_APP['x'],
}
SECRETO_LOCAL = secrets.token_hex(16)  # para derivar el verificador PKCE de X a partir del state
LOGO_DEF = {'posicion': 'arriba_der', 'tam': 18, 'opacidad': 90}
FORMATO_DEF = 'vertical_difuminado'


def por_red_def(formato=FORMATO_DEF, marcadas=None):
    """Valores por defecto de cada red: si va marcada al pasar un video y en qué formato sale."""
    return {r: {'marcada': (r in marcadas) if marcadas else False, 'formato': formato} for r in REDES}

candado = threading.RLock()
cola = queue.Queue()
oauth_pendientes = {}  # state -> (bloque, redirect, vence, perfil_id)


def log(*a):
    print(datetime.now().isoformat(timespec='seconds'), *a, flush=True)


def _leer(ruta, defecto):
    try:
        with open(ruta, encoding='utf-8') as f:
            return json.load(f)
    except FileNotFoundError:
        return defecto


def _escribir(ruta, datos):
    tmp = ruta + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(datos, f, ensure_ascii=False, indent=1)
    os.replace(tmp, ruta)


# ============================== Configuración y perfiles ==============================

def perfil_nuevo(nombre, base=None):
    p = {'id': secrets.token_hex(4), 'nombre': nombre, 'logo': dict(LOGO_DEF), 'hashtags': '', 'instr_titulo': '', 'instr_texto': '',
         'por_red': por_red_def(), 'cuentas': {b: {} for b in BLOQUES}}
    if base:  # duplicar: copia la apariencia y los valores por red, no las apps ni las cuentas
        for k in ('logo', 'hashtags', 'por_red', 'instr_titulo', 'instr_texto'):
            p[k] = json.loads(json.dumps(base.get(k) if base.get(k) is not None else ''))
    return p


def c_modelo_ia():
    return (_leer(CONFIG, {}) or {}).get('modelo_ia') or ia.MODELO_DEF


def cfg():
    with candado:
        c = _leer(CONFIG, {})
        cambio = False
        if 'redes' in c or 'perfiles' not in c:  # configuración vieja (sin perfiles) -> perfil "General"
            p = perfil_nuevo('General')
            for b, datos in (c.pop('redes', None) or {}).items():
                if b in BLOQUES:
                    p['cuentas'][b].update(datos)
            if isinstance(c.get('logo'), dict):
                p['logo'].update(c.pop('logo'))
            viejo = os.path.join(LOCAL, 'logo.png')
            if os.path.exists(viejo):
                os.replace(viejo, os.path.join(LOGOS, p['id'] + '.png'))
            c['perfiles'] = c.get('perfiles') or [p]
            cambio = True
        c.setdefault('apps', {})
        for b in BLOQUES:
            c['apps'].setdefault(b, {})
        # apps.local.json: los datos de las apps de Video Plus en cada red, cargados una sola vez (nunca en pantalla)
        for b, datos in (_leer(APPS_LOCAL, {}) or {}).items():
            if b in BLOQUES and isinstance(datos, dict):
                c['apps'][b].update({k: str(v).strip() for k, v in datos.items() if k in redes.CLAVES_APP[b] and str(v).strip()})
        for p in c['perfiles']:
            p.setdefault('cuentas', {})
            for b in BLOQUES:
                p['cuentas'].setdefault(b, {})
            if 'por_red' not in p:  # versión 1.1: un formato y una lista de redes -> valores por red
                p['por_red'] = por_red_def(p.pop('formato', FORMATO_DEF), p.pop('redes_marcadas', None))
                cambio = True
            for r in REDES:
                p['por_red'].setdefault(r, {'marcada': False, 'formato': FORMATO_DEF})
        if cambio:
            _escribir(CONFIG, c)
        return c


def guardar_cfg(c):
    with candado:
        _escribir(CONFIG, c)


def perfil(c, pid):
    for p in c['perfiles']:
        if p['id'] == pid:
            return p
    return None


def app_propia(p, b):
    cu = p['cuentas'].get(b, {})
    return all(cu.get(k) for k in redes.CLAVES_APP[b])


def bloque(c, p, b):
    """Datos de la red para ese perfil: la app (común, o la propia del perfil si la tiene) + su cuenta conectada."""
    cu = json.loads(json.dumps(p['cuentas'].get(b, {})))
    if app_propia(p, b):
        return cu
    return {**cu, **{k: v for k, v in c['apps'].get(b, {}).items() if k in redes.CLAVES_APP[b]}}


def guardar_bloque(c, p, b, datos):
    """Guarda en el perfil tokens y cuenta; la app común no se copia al perfil."""
    propia = app_propia(p, b)
    p['cuentas'][b] = {k: v for k, v in datos.items() if propia or k not in redes.CLAVES_APP[b]}


def formatos_de(t):
    """Formato de cada red de la publicación (las viejas tenían uno solo para todas)."""
    o = t['opciones']
    fs = o.get('formatos') or {}
    return {r: fs.get(r) or o.get('formato') or FORMATO_DEF for r in t['redes']}


def archivo_final(t, formato):
    carpeta = os.path.join(TRABAJOS_DIR, t['id'])
    ruta = os.path.join(carpeta, f'final_{formato}.mp4')
    viejo = os.path.join(carpeta, 'final.mp4')  # publicaciones de antes de la versión 1.2
    if not os.path.exists(ruta) and os.path.exists(viejo) and (t['opciones'].get('formato') or FORMATO_DEF) == formato:
        return viejo
    return ruta


def logo_de(pid):
    return os.path.join(LOGOS, re.sub(r'[^0-9a-f]', '', pid) + '.png')


# ============================== Trabajos ==============================

def trabajos():
    with candado:
        return _leer(TRABAJOS, [])


def actualizar(tid, **cambios):
    with candado:
        ts = _leer(TRABAJOS, [])
        for t in ts:
            if t['id'] == tid:
                t.update(cambios)
                _escribir(TRABAJOS, ts)
                return t


def actualizar_red(tid, red, **cambios):
    with candado:
        ts = _leer(TRABAJOS, [])
        for t in ts:
            if t['id'] == tid:
                t['redes'][red].update(cambios)
                _escribir(TRABAJOS, ts)
                return t


def buscar(tid):
    for t in trabajos():
        if t['id'] == tid:
            return t


LIMITE_TAGS = {'instagram': 30, 'facebook': 30, 'youtube': 15, 'tiktok': 5}  # máximo de hashtags de cada red


def armar_texto(t, red=None):
    """Título, texto y hashtags de la publicación; si esa red tiene los suyos, usa los suyos."""
    o = t['opciones']
    ov = ((o.get('por_red') or {}).get(red) or {}) if red else {}
    texto = (ov.get('texto') or '').strip() or (o.get('texto') or '').strip() or t.get('texto_fuente', '') or t.get('titulo_fuente', '')
    crudo = ov['hashtags'] if 'hashtags' in ov else (o.get('hashtags') or '')
    lista = [('#' + h.lstrip('#')) for h in re.split(r'[\s,]+', crudo or '') if h.strip('#')]
    if red in LIMITE_TAGS:
        lista = lista[:LIMITE_TAGS[red]]
    tags = ' '.join(lista)
    titulo = (ov.get('titulo') or '').strip() or (o.get('titulo') or '').strip() or t.get('titulo_fuente', '') or (texto.split('\n')[0][:90] if texto else 'Video')
    return titulo, texto, tags


def texto_para(red, texto, tags):
    tope = redes.TOPE_TEXTO[red]
    completo = (texto + ('\n\n' + tags if tags else '')).strip()
    if len(completo) <= tope:
        return completo
    lugar = tope - len(tags) - 3
    if tags and lugar > 20:
        return texto[:lugar].rstrip() + '…\n\n' + tags
    return completo[:tope - 1] + '…'


def procesar(tid):
    t = buscar(tid)
    if not t or t['estado'] in ('listo', 'borrado'):
        return
    carpeta = os.path.join(TRABAJOS_DIR, tid)
    os.makedirs(carpeta, exist_ok=True)
    o = t['opciones']
    hacen_falta = sorted({f for f in formatos_de(t).values() if not os.path.exists(archivo_final(t, f))})
    try:
        if hacen_falta:
            c = cfg()
            p = perfil(c, t.get('perfil', ''))
            if not p:
                raise RuntimeError('El perfil de esta publicación ya no existe.')
            if t.get('url'):
                actualizar(tid, estado='descargando', error='')
                ruta, titulo, desc = proceso.descargar(t['url'], carpeta, COOKIES)
                actualizar(tid, titulo_fuente=titulo, texto_fuente=desc[:2000])
            else:
                ruta = os.path.join(SUBIDAS, t['archivo'])
                if not os.path.exists(ruta):
                    raise RuntimeError('No encuentro el archivo subido.')
            if o.get('transcribir') and not buscar(tid).get('transcripcion') and proceso.sondear(ruta).get('audio'):
                actualizar(tid, estado='editando', error='', paso='Transcribiendo el audio')
                try:
                    texto_t = proceso.transcribir(ruta, float(o.get('inicio') or 0), float(o.get('fin') or 0), carpeta)[:20000]
                    actualizar(tid, transcripcion=texto_t,
                               transcripcion_error='' if texto_t else 'No se escuchó voz en el audio del video (puede ser solo música).')
                except Exception as e:
                    log(tid, 'transcripción', traceback.format_exc())
                    actualizar(tid, transcripcion='', transcripcion_error=str(e)[:300])
                actualizar(tid, paso='')
            lg = p['logo']
            infos = dict(buscar(tid).get('infos') or {})
            for i, f in enumerate(hacen_falta, 1):
                actualizar(tid, estado='editando', error='',
                           paso=f'{proceso.FORMATOS[f]} ({i} de {len(hacen_falta)})' if len(hacen_falta) > 1 else '')
                final = archivo_final(t, f)
                infos[f] = proceso.editar(ruta, final + '.tmp.mp4', f,
                                          float(o.get('inicio') or 0), float(o.get('fin') or 0),
                                          logo_de(p['id']) if o.get('logo') else None, lg.get('posicion', 'arriba_der'),
                                          int(lg.get('tam', 18)), int(lg.get('opacidad', 90)))
                os.replace(final + '.tmp.mp4', final)
                actualizar(tid, infos=infos, paso='')
            if t.get('url'):
                try:
                    os.remove(ruta)
                except OSError:
                    pass
        t = buscar(tid)
        if o.get('revisar') and not t.get('aprobado'):
            actualizar(tid, estado='para_revisar')
            log(tid, 'listo para revisar')
            return
        publicar_todas(tid)
    except Exception as e:
        log(tid, 'ERROR', traceback.format_exc())
        actualizar(tid, estado='error', error=str(e)[:800])


def publicar_todas(tid):
    actualizar(tid, estado='publicando', error='')
    t = buscar(tid)
    carpeta = os.path.join(TRABAJOS_DIR, tid)
    titulo, texto, tags = armar_texto(t)
    formatos = formatos_de(t)
    for red, r in t['redes'].items():
        if r.get('estado') == 'publicado':
            continue
        c = cfg()
        p = perfil(c, t.get('perfil', ''))
        b = redes.CFG_DE[red]
        datos = bloque(c, p, b) if p else {}
        if not p or not redes.conectada(red, datos):
            actualizar_red(tid, red, estado='error',
                           error=f'{NOMBRE_RED[red]} no está conectado en el perfil {t.get("perfil_nombre", "")}.')
            continue
        actualizar_red(tid, red, estado='subiendo', error='')
        try:
            final = archivo_final(t, formatos[red])
            info = (t.get('infos') or {}).get(formatos[red]) or t.get('info') or proceso.sondear(final)
            extra = {'vertical': info.get('alto', 0) > info.get('ancho', 0), 'duracion': info.get('duracion', 0)}
            ruta, nota_corte = final, ''
            if info.get('duracion', 0) > redes.TOPE[red] + 0.5:
                ruta = os.path.join(carpeta, f'corto_{red}_{formatos[red]}.mp4')
                if not os.path.exists(ruta):
                    proceso.acortar(final, ruta, redes.TOPE[red])
                nota_corte = f'Se subieron solo los primeros {redes.TOPE[red]} s (tope de {NOMBRE_RED[red]}). '
            titulo_r, texto_r, tags_r = armar_texto(buscar(tid), red)
            res = redes.PUBLICAR[red](datos, ruta, titulo_r, texto_para(red, texto_r, tags_r), extra)
            with candado:  # guardar tokens renovados en la cuenta de ese perfil
                c2 = cfg()
                p2 = perfil(c2, p['id'])
                if p2:
                    guardar_bloque(c2, p2, b, datos)
                    guardar_cfg(c2)
            actualizar_red(tid, red, estado='publicado', url=res.get('url', ''), cuenta=redes.nombre_cuenta(red, datos),
                           nota=(nota_corte + res.get('nota', '')).strip(), fecha=time.time())
            log(tid, red, 'publicado', res.get('url', ''))
        except Exception as e:
            log(tid, red, 'ERROR', traceback.format_exc())
            actualizar_red(tid, red, estado='error', error=str(e)[:800])
    t = buscar(tid)
    estados = [r['estado'] for r in t['redes'].values()]
    if all(s == 'publicado' for s in estados):
        actualizar(tid, estado='listo')
    elif any(s == 'publicado' for s in estados):
        actualizar(tid, estado='parcial')
    else:
        actualizar(tid, estado='error', error='No se pudo publicar en ninguna red.')


def trabajador():
    while True:
        tid = cola.get()
        try:
            procesar(tid)
        except Exception:
            log('trabajador', traceback.format_exc())


# ============================== Vista para el navegador (sin secretos) ==============================

def _sin_secretos(d):
    v = {}
    for k, val in d.items():
        if k in SECRETOS:
            v[k] = bool(val)
        elif k == 'paginas':
            v[k] = [{'id': x['id'], 'nombre': x['nombre'], 'ig_usuario': x.get('ig_usuario', '')} for x in val]
        else:
            v[k] = val
    return v


def vista_cfg(c):
    out = {'hay_cookies': os.path.exists(COOKIES), 'apps': {b: _sin_secretos(c['apps'][b]) for b in BLOQUES},
           'perfiles': []}
    for p in c['perfiles']:
        out['perfiles'].append({
            'id': p['id'], 'nombre': p['nombre'], 'logo': p['logo'], 'hay_logo': os.path.exists(logo_de(p['id'])),
            'hashtags': p.get('hashtags', ''), 'por_red': p['por_red'],
            'instr_titulo': p.get('instr_titulo', ''), 'instr_texto': p.get('instr_texto', ''),
            'app_propia': {b: app_propia(p, b) for b in BLOQUES},
            'hay_app': {b: all(bloque(c, p, b).get(k) for k in redes.CLAVES_APP[b]) for b in BLOQUES},
            'cuentas': {b: _sin_secretos(p['cuentas'][b]) for b in BLOQUES},
            'conectadas': {r: {'ok': redes.conectada(r, bloque(c, p, redes.CFG_DE[r])),
                               'cuenta': redes.nombre_cuenta(r, bloque(c, p, redes.CFG_DE[r]))} for r in REDES},
        })
    return out


# ============================== HTTP ==============================

TIPOS = {'.txt': 'text/plain; charset=utf-8', '.html': 'text/html; charset=utf-8', '.js': 'application/javascript; charset=utf-8',
         '.css': 'text/css; charset=utf-8', '.png': 'image/png', '.svg': 'image/svg+xml'}


class H(BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'

    def log_message(self, *a):
        pass

    def usuario(self):
        return self.headers.get('Cf-Access-Authenticated-User-Email', '') or 'local'

    def base_publica(self):
        host = self.headers.get('Host', f'127.0.0.1:{PUERTO}')
        local = host.startswith('127.0.0.1') or host.startswith('localhost')
        return ('http://' if local else 'https://') + host

    def end_headers(self):
        self.send_header('X-Robots-Tag', 'noindex, nofollow, noarchive')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('X-Frame-Options', 'DENY')
        super().end_headers()

    def json(self, cod, datos):
        b = json.dumps(datos, ensure_ascii=False).encode('utf-8')
        self.send_response(cod)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(b)))
        self.send_header('Cache-Control', 'no-store')
        self.end_headers()
        self.wfile.write(b)

    def html(self, cod, texto):
        b = texto.encode('utf-8')
        self.send_response(cod)
        self.send_header('Content-Type', 'text/html; charset=utf-8')
        self.send_header('Content-Length', str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def redirigir(self, url):
        self.send_response(302)
        self.send_header('Location', url)
        self.send_header('Content-Length', '0')
        self.end_headers()

    def cuerpo_json(self):
        n = int(self.headers.get('Content-Length') or 0)
        if n > 2_000_000:
            raise ValueError('pedido muy grande')
        return json.loads(self.rfile.read(n) or b'{}')

    def guardar_cuerpo(self, destino, tope):
        n = int(self.headers.get('Content-Length') or 0)
        if n <= 0 or n > tope:
            raise ValueError(f'El archivo tiene que pesar menos de {tope // 1_000_000} MB.')
        with open(destino, 'wb') as f:
            falta = n
            while falta:
                pedazo = self.rfile.read(min(1 << 20, falta))
                if not pedazo:
                    raise ValueError('La subida se cortó.')
                f.write(pedazo)
                falta -= len(pedazo)

    def archivo(self, ruta, b=None, cache='no-cache'):
        if b is None:
            with open(ruta, 'rb') as f:
                b = f.read()
        self.send_response(200)
        self.send_header('Content-Type', TIPOS.get(os.path.splitext(ruta)[1], 'application/octet-stream'))
        self.send_header('Content-Length', str(len(b)))
        self.send_header('Cache-Control', cache)
        self.end_headers()
        self.wfile.write(b)

    # ---------- GET ----------
    def do_GET(self):
        u = urllib.parse.urlparse(self.path)
        ruta, q = u.path, urllib.parse.parse_qs(u.query)
        try:
            if ruta in ('/', '/index.html', '/panel.html'):
                # versión web: la pantalla de la extensión, cargando app.js directo (sin ext.js)
                with open(os.path.join(WEB, 'panel.html'), encoding='utf-8') as f:
                    h = f.read().replace('<script src="ext.js"></script>', '<script src="app.js"></script>')
                return self.archivo('panel.html', h.encode('utf-8'))
            if ruta in ('/app.js', '/estilo.css') or re.fullmatch(r'/iconos/icono(16|32|48|128)\.png', ruta):
                return self.archivo(os.path.join(WEB, ruta[1:]))
            m = re.fullmatch(r'/legal/([a-zA-Z0-9_-]*(?:\.(?:html|txt))?)', ruta)
            if m:  # páginas públicas (privacidad, condiciones, archivos de verificación de dominio): servidor/local/legal/
                nombre = m.group(1) or 'index.html'
                if '.' not in nombre:
                    nombre += '.html'
                ruta_legal = os.path.join(LOCAL, 'legal', nombre)
                if os.path.exists(ruta_legal):
                    return self.archivo(ruta_legal, cache='public, max-age=300')
                return self.json(404, {'error': 'no existe'})
            if ruta == '/robots.txt':
                return self.html(200, 'User-agent: *\nDisallow: /\n')
            if ruta == '/api/info':
                url = (q.get('url') or [''])[0].strip()
                if not re.match(r'https?://', url):
                    return self.json(400, {'error': 'Pegá un enlace válido.'})
                try:
                    titulo, desc = proceso.info_url(url, COOKIES)
                except Exception as e:
                    return self.json(400, {'error': 'No pude leer los datos del video: ' + str(e)[:200]})
                return self.json(200, {'titulo': titulo, 'descripcion': desc[:3000]})
            if ruta == '/api/estado':
                ts = [t for t in trabajos() if t['estado'] != 'borrado']
                ts.sort(key=lambda t: t['creado'], reverse=True)
                return self.json(200, {'trabajos': ts[:200], 'config': vista_cfg(cfg()), 'usuario': self.usuario(),
                                       'base': self.base_publica()})
            m = re.fullmatch(r'/logo/([0-9a-f]{8})\.png', ruta)
            if m:
                if os.path.exists(logo_de(m.group(1))):
                    return self.archivo(logo_de(m.group(1)))
                return self.json(404, {'error': 'sin logo'})
            m = re.fullmatch(r'/api/trabajo/(\w+)/video', ruta)
            if m:
                t = buscar(m.group(1))
                if not t:
                    return self.json(404, {'error': 'no existe'})
                fs = formatos_de(t)
                f = (q.get('formato') or [''])[0]
                if f not in fs.values():
                    f = next(iter(fs.values()), FORMATO_DEF)
                return self.video(archivo_final(t, f))
            m = re.fullmatch(r'/oauth/inicio/(youtube|meta|tiktok|linkedin|x)', ruta)
            if m:
                return self.oauth_inicio(m.group(1), (q.get('perfil') or [''])[0], (q.get('cola') or [''])[0])
            m = re.fullmatch(r'/oauth/vuelta/(youtube|meta|tiktok|linkedin|x)', ruta)
            if m:
                return self.oauth_vuelta(m.group(1), q)
            return self.json(404, {'error': 'no existe'})
        except Exception as e:
            log('GET', ruta, traceback.format_exc())
            return self.json(500, {'error': str(e)})

    def video(self, ruta):
        if not os.path.exists(ruta):
            return self.json(404, {'error': 'todavía no hay video'})
        tam = os.path.getsize(ruta)
        ini, fin = 0, tam - 1
        m = re.match(r'bytes=(\d*)-(\d*)', self.headers.get('Range', ''))
        if m and (m.group(1) or m.group(2)):
            if m.group(1):
                ini = int(m.group(1))
                fin = int(m.group(2)) if m.group(2) else tam - 1
            else:
                ini = max(0, tam - int(m.group(2)))
            fin = min(fin, tam - 1)
            self.send_response(206)
            self.send_header('Content-Range', f'bytes {ini}-{fin}/{tam}')
        else:
            self.send_response(200)
        self.send_header('Content-Type', 'video/mp4')
        self.send_header('Accept-Ranges', 'bytes')
        self.send_header('Content-Length', str(fin - ini + 1))
        self.end_headers()
        with open(ruta, 'rb') as f:
            f.seek(ini)
            falta = fin - ini + 1
            try:
                while falta > 0:
                    b = f.read(min(1 << 20, falta))
                    if not b:
                        break
                    self.wfile.write(b)
                    falta -= len(b)
            except (ConnectionResetError, BrokenPipeError, ConnectionAbortedError):
                pass

    NOMBRE_BLOQUE = {'youtube': 'YouTube', 'meta': 'Facebook e Instagram', 'tiktok': 'TikTok', 'linkedin': 'LinkedIn', 'x': 'X'}

    def pagina_conexion(self, cod, titulo, texto, siguiente=''):
        """Página que se ve en la pestaña de conexión. Si hay otra red en la cola, sigue sola a los 2 segundos."""
        sigue = ''
        if siguiente:
            sigue = (f'<meta http-equiv="refresh" content="2;url={siguiente}">'
                     f'<p>Sigue con la próxima red… <a href="{siguiente}">seguir ahora</a></p>')
        else:
            sigue = '<p>Ya podés cerrar esta pestaña y volver a Video Plus.</p>'
        return self.html(200 if siguiente else cod, f"""<!DOCTYPE html><html lang="es"><head><meta charset="utf-8"><title>Video Plus</title>
<style>body{{font-family:system-ui,sans-serif;max-width:520px;margin:80px auto;padding:0 20px;color:#1d2433}}
h1{{font-size:22px}} a{{color:#2880d2}}</style></head><body><h1>{titulo}</h1>{texto}{sigue}</body></html>""")

    def url_siguiente(self, pid, cola):
        cola = [x for x in cola.split(',') if x in BLOQUES]
        if not cola:
            return ''
        resto = ','.join(cola[1:])
        return f'/oauth/inicio/{cola[0]}?perfil={pid}' + (f'&cola={resto}' if resto else '')

    def oauth_inicio(self, b, pid, cola=''):
        c = cfg()
        p = perfil(c, pid)
        if not p:
            return self.pagina_conexion(400, 'Falta el perfil', '<p>Elegí un perfil antes de conectar.</p>')
        app = bloque(c, p, b)
        if not all(app.get(k) for k in redes.CLAVES_APP[b]):
            return self.pagina_conexion(400, f'{self.NOMBRE_BLOQUE[b]}: falta la app',
                                        f'<p>Falta configurar la app de {self.NOMBRE_BLOQUE[b]} en Ajustes (se hace una sola vez).</p>',
                                        self.url_siguiente(pid, cola))
        base = self.base_publica()
        if b in ('tiktok', 'meta') and base.startswith('http://') and c.get('direccion_publica'):
            base = c['direccion_publica'].rstrip('/')  # TikTok y Meta solo aceptan direcciones de vuelta https (Cloudflare)
        redirect = base + '/oauth/vuelta/' + b
        state = secrets.token_urlsafe(24)
        verificador = hashlib.sha256((state + SECRETO_LOCAL).encode()).hexdigest()
        with candado:
            ahora = time.time()
            for k in [k for k, v in oauth_pendientes.items() if v[2] < ahora]:
                oauth_pendientes.pop(k, None)
            oauth_pendientes[state] = (b, redirect, ahora + 900, p['id'], cola)
        return self.redirigir(redes.url_autorizacion(b, app, redirect, state, verificador))

    def oauth_vuelta(self, b, q):
        state = (q.get('state') or [''])[0]
        with candado:
            pend = oauth_pendientes.pop(state, None)
        if not pend or pend[0] != b:
            return self.pagina_conexion(400, 'La conexión venció', '<p>El pedido de conexión venció o no es válido. Probá de nuevo.</p>')
        nombre = self.NOMBRE_BLOQUE[b]
        siguiente = self.url_siguiente(pend[3], pend[4])
        if 'error' in q or 'code' not in q:
            msg = html.escape((q.get('error_description') or q.get('error') or ['cancelado'])[0])
            return self.pagina_conexion(400, f'{nombre}: no se conectó', f'<p>{msg}</p>', siguiente)
        c = cfg()
        p = perfil(c, pend[3])
        if not p:
            return self.pagina_conexion(400, 'El perfil ya no existe', '')
        datos = bloque(c, p, b)
        try:
            redes.canjear_codigo(b, datos, pend[1], q['code'][0],
                                 hashlib.sha256((state + SECRETO_LOCAL).encode()).hexdigest())
        except Exception as e:
            log('oauth', b, traceback.format_exc())
            return self.pagina_conexion(500, f'{nombre}: error al conectar', f'<p>{html.escape(str(e))}</p>', siguiente)
        with candado:
            c = cfg()
            p = perfil(c, pend[3])
            guardar_bloque(c, p, b, datos)
            guardar_cfg(c)
            cuentas = ', '.join(filter(None, (redes.nombre_cuenta(r, bloque(c, p, b)) for r in REDES if redes.CFG_DE[r] == b)))
        log('oauth', b, 'conectado en perfil', p['nombre'], 'por', self.usuario())
        return self.pagina_conexion(200, f'{nombre} conectado ✓',
                                    f'<p>Perfil <b>{html.escape(p["nombre"])}</b>' + (f': {html.escape(cuentas)}' if cuentas else '') + '.</p>',
                                    siguiente)

    # ---------- POST ----------
    def do_POST(self):
        ruta = urllib.parse.urlparse(self.path).path
        # protección contra envíos desde otras páginas: solo acepta pedidos hechos por app.js
        if self.headers.get('X-Video-Plus') != '1':
            return self.json(403, {'error': 'pedido no permitido'})
        try:
            if ruta == '/api/subir':
                nombre = urllib.parse.unquote(self.headers.get('X-Nombre', 'video.mp4'))
                ext = os.path.splitext(nombre)[1].lower()
                if ext not in ('.mp4', '.mov', '.m4v', '.webm', '.mkv', '.avi'):
                    return self.json(400, {'error': 'Formato no admitido. Usá mp4, mov, webm, mkv o avi.'})
                aid = secrets.token_hex(8) + ext
                self.guardar_cuerpo(os.path.join(SUBIDAS, aid), 1_500_000_000)
                return self.json(200, {'archivo': aid, 'nombre': nombre})
            if ruta == '/api/redactar':
                d = self.cuerpo_json()
                p = perfil(cfg(), d.get('perfil') or '')
                if not p:
                    return self.json(400, {'error': 'Elegí un perfil.'})
                pedido = {'instr_titulo': p.get('instr_titulo', ''), 'instr_texto': p.get('instr_texto', '')}
                t = buscar(d.get('trabajo') or '') if d.get('trabajo') else None
                if d.get('usar_transcripcion') and t:
                    pedido['transcripcion'] = t.get('transcripcion', '')
                if d.get('usar_original'):
                    if t:
                        pedido['original_titulo'], pedido['original_descripcion'] = t.get('titulo_fuente', ''), t.get('texto_fuente', '')
                    else:
                        pedido['original_titulo'], pedido['original_descripcion'] = d.get('original_titulo', ''), d.get('original_descripcion', '')
                pedido['notas'] = (d.get('notas') or '')
                if d.get('red') in REDES:
                    pedido['red'] = NOMBRE_RED[d['red']]
                    pedido['limite'] = redes.TOPE_TEXTO[d['red']]
                try:
                    if d.get('modo') == 'mejorar':
                        pedido['titulo_actual'], pedido['texto_actual'] = d.get('titulo_actual') or '', d.get('texto_actual') or ''
                        titulo, texto = ia.mejorar(pedido, c_modelo_ia())
                    else:
                        titulo, texto = ia.redactar(pedido, c_modelo_ia())
                except Exception as e:
                    log('redactar', traceback.format_exc())
                    return self.json(400, {'error': str(e)[:300]})
                return self.json(200, {'titulo': titulo, 'texto': texto})
            if ruta == '/api/trabajo':
                return self.nuevo_trabajo(self.cuerpo_json())
            m = re.fullmatch(r'/api/trabajo/(\w+)/(aprobar|reintentar|borrar|texto)', ruta)
            if m:
                return self.accion(m.group(1), m.group(2))
            if ruta == '/api/apps':
                return self.apps_guardar(self.cuerpo_json())
            if ruta == '/api/perfil':
                return self.perfil_crear(self.cuerpo_json())
            m = re.fullmatch(r'/api/perfil/([0-9a-f]{8})(?:/(borrar|logo|logo/quitar|desconectar/(youtube|meta|tiktok|linkedin|x)))?', ruta)
            if m:
                return self.perfil_accion(m.group(1), m.group(2) or 'guardar', m.group(3))
            if ruta == '/api/cookies':
                self.guardar_cuerpo(COOKIES, 5_000_000)
                return self.json(200, {'ok': True})
            if ruta == '/api/cookies/quitar':
                if os.path.exists(COOKIES):
                    os.remove(COOKIES)
                return self.json(200, {'ok': True})
            return self.json(404, {'error': 'no existe'})
        except ValueError as e:
            return self.json(400, {'error': str(e)})
        except Exception as e:
            log('POST', ruta, traceback.format_exc())
            return self.json(500, {'error': str(e)})

    def nuevo_trabajo(self, d):
        url = (d.get('url') or '').strip()
        archivo = (d.get('archivo') or '').strip()
        if not url and not archivo:
            return self.json(400, {'error': 'Pegá un enlace o subí un archivo.'})
        if url and not re.match(r'https?://', url):
            return self.json(400, {'error': 'El enlace tiene que empezar con http:// o https://'})
        if archivo and (not re.fullmatch(r'[0-9a-f]{16}\.\w+', archivo) or not os.path.exists(os.path.join(SUBIDAS, archivo))):
            return self.json(400, {'error': 'No encuentro el archivo subido.'})
        p = perfil(cfg(), d.get('perfil') or '')
        if not p:
            return self.json(400, {'error': 'Elegí un perfil.'})
        rs = [r for r in d.get('redes') or [] if r in REDES]
        if not rs:
            return self.json(400, {'error': 'Elegí al menos una red.'})
        if not d.get('derechos'):
            return self.json(400, {'error': 'Confirmá que tenés derechos o permiso para republicar el video.'})
        pedidos = d.get('formatos') if isinstance(d.get('formatos'), dict) else {}
        d['formatos'] = {r: pedidos.get(r) if pedidos.get(r) in proceso.FORMATOS else p['por_red'][r]['formato']
                         for r in rs}
        tid = datetime.now().strftime('%Y%m%d%H%M%S') + secrets.token_hex(3)
        t = {'id': tid, 'creado': time.time(), 'usuario': self.usuario(), 'url': url, 'archivo': archivo,
             'nombre_archivo': d.get('nombre_archivo', ''), 'perfil': p['id'], 'perfil_nombre': p['nombre'],
             'estado': 'en_cola', 'error': '',
             'opciones': {k: d.get(k) for k in ('formatos', 'inicio', 'fin', 'logo', 'titulo', 'texto', 'hashtags', 'revisar',
                                                  'transcribir', 'usar_original', 'derechos')},
             'redes': {r: {'estado': 'pendiente'} for r in rs}}
        with candado:
            ts = _leer(TRABAJOS, [])
            ts.append(t)
            _escribir(TRABAJOS, ts)
        cola.put(tid)
        log(tid, 'nuevo por', self.usuario(), 'perfil', p['nombre'], url or archivo, rs)
        return self.json(200, {'id': tid})

    def accion(self, tid, que):
        t = buscar(tid)
        if not t:
            return self.json(404, {'error': 'no existe'})
        if que == 'texto':
            d = self.cuerpo_json()
            o = t['opciones']
            for k in ('titulo', 'texto', 'hashtags'):
                if k in d:
                    o[k] = d[k]
            pr = d.get('por_red')
            if isinstance(pr, dict):  # texto propio de una red; null o '' = igual que "para todas"
                dest = o.setdefault('por_red', {})
                for rd, vals in pr.items():
                    if rd not in REDES or not isinstance(vals, dict):
                        continue
                    for k in ('titulo', 'texto', 'hashtags'):
                        if k in vals:
                            if vals[k] is None or (vals[k] == '' and k != 'hashtags'):
                                dest.get(rd, {}).pop(k, None)
                            else:
                                dest.setdefault(rd, {})[k] = str(vals[k])[:5000]
            if isinstance(d.get('limpiar_por_red'), list):
                for rd in (o.get('por_red') or {}).values():
                    for k in d['limpiar_por_red']:
                        rd.pop(k, None)
            actualizar(tid, opciones=o)
            return self.json(200, {'ok': True})
        if que == 'aprobar':
            if t['estado'] != 'para_revisar':
                return self.json(400, {'error': 'No está esperando aprobación.'})
            d = self.cuerpo_json()
            if not t['opciones'].get('derechos'):
                if not d.get('derechos'):
                    return self.json(400, {'error': 'Confirmá que tenés derechos o permiso para republicar el video.'})
                t['opciones']['derechos'] = True
                actualizar(tid, opciones=t['opciones'])
            actualizar(tid, aprobado=True, estado='en_cola')
            cola.put(tid)
            return self.json(200, {'ok': True})
        if que == 'reintentar':
            if t['estado'] in ('en_cola', 'descargando', 'editando', 'publicando'):
                return self.json(400, {'error': 'Ya se está procesando.'})
            rs = t['redes']
            for r in rs.values():
                if r.get('estado') != 'publicado':
                    r.update(estado='pendiente', error='')
            actualizar(tid, redes=rs, estado='en_cola', error='')
            cola.put(tid)
            return self.json(200, {'ok': True})
        if que == 'borrar':
            if t['estado'] in ('descargando', 'editando', 'publicando'):
                return self.json(400, {'error': 'Esperá a que termine de procesarse.'})
            actualizar(tid, estado='borrado')
            shutil.rmtree(os.path.join(TRABAJOS_DIR, tid), ignore_errors=True)
            if t.get('archivo'):
                try:
                    os.remove(os.path.join(SUBIDAS, t['archivo']))
                except OSError:
                    pass
            return self.json(200, {'ok': True})

    def apps_guardar(self, d):
        with candado:
            c = cfg()
            for b, campos in d.items():
                if b not in BLOQUES or not isinstance(campos, dict):
                    continue
                for k, v in campos.items():
                    if k not in redes.CLAVES_APP[b] or not isinstance(v, str):
                        continue
                    v = v.strip()
                    if v == '' and k in SECRETOS:
                        continue  # vacío = no cambiar el secreto guardado
                    c['apps'][b][k] = v
            guardar_cfg(c)
        return self.json(200, {'ok': True})

    def perfil_crear(self, d):
        nombre = (d.get('nombre') or '').strip()[:60]
        if not nombre:
            return self.json(400, {'error': 'Poné un nombre para el perfil.'})
        with candado:
            c = cfg()
            if any(p['nombre'].lower() == nombre.lower() for p in c['perfiles']):
                return self.json(400, {'error': 'Ya hay un perfil con ese nombre.'})
            base = perfil(c, d.get('copiar_de') or '')
            p = perfil_nuevo(nombre, base)
            c['perfiles'].append(p)
            guardar_cfg(c)
            if base and os.path.exists(logo_de(base['id'])):
                shutil.copyfile(logo_de(base['id']), logo_de(p['id']))
        return self.json(200, {'id': p['id']})

    def perfil_accion(self, pid, que, b):
        with candado:
            c = cfg()
            p = perfil(c, pid)
            if not p:
                return self.json(404, {'error': 'El perfil no existe.'})
            if que == 'guardar':
                d = self.cuerpo_json()
                if 'nombre' in d:
                    n = (d['nombre'] or '').strip()[:60]
                    if not n:
                        return self.json(400, {'error': 'El nombre no puede quedar vacío.'})
                    if any(x['nombre'].lower() == n.lower() and x['id'] != pid for x in c['perfiles']):
                        return self.json(400, {'error': 'Ya hay un perfil con ese nombre.'})
                    p['nombre'] = n
                if isinstance(d.get('logo'), dict):
                    lg = d['logo']
                    if lg.get('posicion') in proceso.POSICIONES:
                        p['logo']['posicion'] = lg['posicion']
                    for k, lo, hi in (('tam', 5, 50), ('opacidad', 10, 100)):
                        if k in lg:
                            p['logo'][k] = max(lo, min(hi, int(lg[k])))
                if 'hashtags' in d:
                    p['hashtags'] = str(d['hashtags'])[:1000]
                for k in ('instr_titulo', 'instr_texto'):
                    if k in d:
                        p[k] = str(d[k])[:3000]
                for r, v in (d.get('por_red') or {}).items():
                    if r not in REDES or not isinstance(v, dict):
                        continue
                    if 'marcada' in v:
                        p['por_red'][r]['marcada'] = bool(v['marcada'])
                    if v.get('formato') in proceso.FORMATOS:
                        p['por_red'][r]['formato'] = v['formato']
                for bl, campos in (d.get('cuentas') or {}).items():
                    if bl not in BLOQUES or not isinstance(campos, dict):
                        continue
                    for k, v in campos.items():
                        if k not in OPCIONES_CUENTA[bl] or not isinstance(v, str):
                            continue
                        v = v.strip()
                        if v == '' and k in SECRETOS:
                            continue
                        p['cuentas'][bl][k] = v
                guardar_cfg(c)
                return self.json(200, {'ok': True})
            if que == 'borrar':
                if len(c['perfiles']) == 1:
                    return self.json(400, {'error': 'Tiene que quedar al menos un perfil.'})
                c['perfiles'] = [x for x in c['perfiles'] if x['id'] != pid]
                guardar_cfg(c)
                if os.path.exists(logo_de(pid)):
                    os.remove(logo_de(pid))
                return self.json(200, {'ok': True})
            if que == 'logo':
                tmp = logo_de(pid) + '.tmp'
                self.guardar_cuerpo(tmp, 10_000_000)
                with open(tmp, 'rb') as f:
                    es_png = f.read(8) == b'\x89PNG\r\n\x1a\n'
                if not es_png:
                    os.remove(tmp)
                    return self.json(400, {'error': 'El logo tiene que ser PNG.'})
                os.replace(tmp, logo_de(pid))
                return self.json(200, {'ok': True})
            if que == 'logo/quitar':
                if os.path.exists(logo_de(pid)):
                    os.remove(logo_de(pid))
                return self.json(200, {'ok': True})
            if que.startswith('desconectar/'):
                cu = p['cuentas'][b]
                for k in ('access_token', 'refresh_token', 'user_token', 'paginas', 'cuenta', 'autor', 'expira',
                          'access_secret', 'consumer_key', 'consumer_secret', 'pagina_elegida'):
                    cu.pop(k, None)
                guardar_cfg(c)
                return self.json(200, {'ok': True})
        return self.json(404, {'error': 'no existe'})


def main():
    if sys.stdout is None or 'pythonw' in os.path.basename(sys.executable).lower():
        sys.stdout = sys.stderr = open(os.path.join(LOCAL, 'servidor.log'), 'a', encoding='utf-8', buffering=1)
    cfg()  # pasa la configuración vieja a perfiles, si hace falta
    # trabajos que quedaron a medias si se apagó la PC: vuelven a la cola
    with candado:
        ts = _leer(TRABAJOS, [])
        pend = [t['id'] for t in ts if t['estado'] in ('en_cola', 'descargando', 'editando', 'publicando')]
        for t in ts:
            for r in t.get('redes', {}).values():
                if r.get('estado') == 'subiendo':
                    r['estado'] = 'pendiente'
        _escribir(TRABAJOS, ts)
    for tid in pend:
        cola.put(tid)
    threading.Thread(target=trabajador, daemon=True).start()
    srv = ThreadingHTTPServer(('127.0.0.1', PUERTO), H)
    log(f'Video Plus en http://127.0.0.1:{PUERTO}')
    srv.serve_forever()


if __name__ == '__main__':
    if '--prueba' in sys.argv:
        c = cfg()
        print('ffmpeg:', proceso.FFMPEG)
        for p in c['perfiles']:
            print('perfil', p['nombre'], {r: redes.conectada(r, bloque(c, p, redes.CFG_DE[r])) for r in REDES})
    else:
        main()
