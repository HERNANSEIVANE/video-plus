# Conexión (OAuth) y publicación en cada red.
# Cada publicar_* recibe (cfg_red, ruta_mp4, titulo, texto, extra) y devuelve {'url':..., 'nota':...}.
# Si un token se renueva, se modifica cfg_red en el lugar; el servidor guarda la configuración después.
import base64, hashlib, hmac, json, os, secrets, time, urllib.parse

import requests

GRAPH = 'https://graph.facebook.com/v21.0'
LINKEDIN_VERSION = '202510'
T = 60  # timeout de cada pedido (las subidas usan uno mayor)


def _err(r, red):
    try:
        cuerpo = r.json()
    except Exception:
        cuerpo = r.text[:400]
    raise RuntimeError(f'{red}: HTTP {r.status_code} {json.dumps(cuerpo, ensure_ascii=False)[:500]}')


def _ok(r, red):
    if r.status_code >= 300:
        _err(r, red)
    return r


# ======================= OAuth: URL de autorización y canje del código =======================

def _desafio(verificador):
    return base64.urlsafe_b64encode(hashlib.sha256(verificador.encode()).digest()).decode().rstrip('=')


def url_autorizacion(red, cfg, redirect, state, verificador=''):
    q = urllib.parse.urlencode
    if red == 'x':  # OAuth 2.0 con PKCE: la cuenta se conecta con un botón, sin pegar claves
        return 'https://x.com/i/oauth2/authorize?' + q({
            'response_type': 'code', 'client_id': cfg['client_id'], 'redirect_uri': redirect, 'state': state,
            'scope': 'tweet.read tweet.write users.read media.write offline.access',
            'code_challenge': _desafio(verificador), 'code_challenge_method': 'S256'})
    if red == 'youtube':
        return 'https://accounts.google.com/o/oauth2/v2/auth?' + q({
            'client_id': cfg['client_id'], 'redirect_uri': redirect, 'response_type': 'code',
            'scope': 'https://www.googleapis.com/auth/youtube.upload https://www.googleapis.com/auth/youtube.readonly',
            'access_type': 'offline', 'prompt': 'consent', 'state': state})
    if red == 'meta':
        return 'https://www.facebook.com/v21.0/dialog/oauth?' + q({
            'client_id': cfg['app_id'], 'redirect_uri': redirect, 'state': state, 'response_type': 'code',
            'scope': 'pages_show_list,pages_read_engagement,pages_manage_posts,business_management,'
                     'instagram_basic,instagram_content_publish'})
    if red == 'tiktok':
        return 'https://www.tiktok.com/v2/auth/authorize/?' + q({
            'client_key': cfg['client_key'], 'redirect_uri': redirect, 'state': state, 'response_type': 'code',
            'scope': 'user.info.basic,video.upload,video.publish',
            # TikTok pide PKCE; su documentación usa el SHA256 en hexadecimal (no base64url)
            'code_challenge': hashlib.sha256(verificador.encode()).hexdigest(), 'code_challenge_method': 'S256'})
    if red == 'linkedin':
        return 'https://www.linkedin.com/oauth/v2/authorization?' + q({
            'client_id': cfg['client_id'], 'redirect_uri': redirect, 'state': state, 'response_type': 'code',
            'scope': 'openid profile w_member_social'})
    raise ValueError('red sin OAuth: ' + red)


def canjear_codigo(red, cfg, redirect, code, verificador=''):
    """Canjea el código por tokens y completa cfg con lo necesario para publicar."""
    if red == 'x':
        r = _ok(requests.post('https://api.x.com/2/oauth2/token', data={
            'grant_type': 'authorization_code', 'code': code, 'redirect_uri': redirect, 'code_verifier': verificador,
            'client_id': cfg['client_id']}, auth=(cfg['client_id'], cfg['client_secret']), timeout=T), 'X').json()
        for k in ('consumer_key', 'consumer_secret', 'access_secret'):  # claves viejas (OAuth 1.0a): ya no hacen falta
            cfg.pop(k, None)
        _guardar_x(cfg, r)
        u = _ok(requests.get('https://api.x.com/2/users/me', headers={'Authorization': 'Bearer ' + cfg['access_token']},
                             timeout=T), 'X').json()
        cfg['cuenta'] = '@' + u['data']['username']
        return
    if red == 'youtube':
        r = _ok(requests.post('https://oauth2.googleapis.com/token', data={
            'code': code, 'client_id': cfg['client_id'], 'client_secret': cfg['client_secret'],
            'redirect_uri': redirect, 'grant_type': 'authorization_code'}, timeout=T), 'YouTube').json()
        if r.get('refresh_token'):
            cfg['refresh_token'] = r['refresh_token']
        cfg['access_token'], cfg['expira'] = r['access_token'], time.time() + r.get('expires_in', 3600) - 60
        c = _ok(requests.get('https://www.googleapis.com/youtube/v3/channels', params={'part': 'snippet', 'mine': 'true'},
                             headers={'Authorization': 'Bearer ' + cfg['access_token']}, timeout=T), 'YouTube').json()
        items = c.get('items') or []
        cfg['cuenta'] = items[0]['snippet']['title'] if items else '(canal sin nombre)'
        return
    if red == 'meta':
        r = _ok(requests.get(GRAPH + '/oauth/access_token', params={
            'client_id': cfg['app_id'], 'client_secret': cfg['app_secret'], 'redirect_uri': redirect, 'code': code},
            timeout=T), 'Meta').json()
        largo = _ok(requests.get(GRAPH + '/oauth/access_token', params={
            'grant_type': 'fb_exchange_token', 'client_id': cfg['app_id'], 'client_secret': cfg['app_secret'],
            'fb_exchange_token': r['access_token']}, timeout=T), 'Meta').json()
        cfg['user_token'] = largo['access_token']
        p = _ok(requests.get(GRAPH + '/me/accounts', params={
            'access_token': cfg['user_token'], 'limit': 100,
            'fields': 'id,name,access_token,instagram_business_account{id,username}'}, timeout=T), 'Meta').json()
        paginas = []
        for pg in p.get('data', []):
            ig = pg.get('instagram_business_account') or {}
            paginas.append({'id': pg['id'], 'nombre': pg['name'], 'token': pg['access_token'],
                            'ig_id': ig.get('id', ''), 'ig_usuario': ig.get('username', '')})
        if not paginas:
            raise RuntimeError('Meta: la cuenta no administra ninguna página de Facebook.')
        cfg['paginas'] = paginas
        if cfg.get('pagina_elegida') not in [x['id'] for x in paginas]:
            cfg['pagina_elegida'] = paginas[0]['id']
        return
    if red == 'tiktok':
        r = _ok(requests.post('https://open.tiktokapis.com/v2/oauth/token/', data={
            'client_key': cfg['client_key'], 'client_secret': cfg['client_secret'], 'code': code,
            'grant_type': 'authorization_code', 'redirect_uri': redirect, 'code_verifier': verificador},
            timeout=T), 'TikTok').json()
        if 'access_token' not in r:
            raise RuntimeError('TikTok: ' + json.dumps(r, ensure_ascii=False)[:400])
        _guardar_tiktok(cfg, r)
        u = requests.get('https://open.tiktokapis.com/v2/user/info/', params={'fields': 'display_name'},
                         headers={'Authorization': 'Bearer ' + cfg['access_token']}, timeout=T).json()
        cfg['cuenta'] = ((u.get('data') or {}).get('user') or {}).get('display_name', '(cuenta de TikTok)')
        return
    if red == 'linkedin':
        r = _ok(requests.post('https://www.linkedin.com/oauth/v2/accessToken', data={
            'grant_type': 'authorization_code', 'code': code, 'redirect_uri': redirect,
            'client_id': cfg['client_id'], 'client_secret': cfg['client_secret']}, timeout=T), 'LinkedIn').json()
        cfg['access_token'], cfg['expira'] = r['access_token'], time.time() + r.get('expires_in', 0)
        u = _ok(requests.get('https://api.linkedin.com/v2/userinfo',
                             headers={'Authorization': 'Bearer ' + cfg['access_token']}, timeout=T), 'LinkedIn').json()
        cfg['autor'] = 'urn:li:person:' + u['sub']
        cfg['cuenta'] = u.get('name', '(perfil de LinkedIn)')
        return
    raise ValueError(red)


def _guardar_tiktok(cfg, r):
    cfg['access_token'] = r['access_token']
    cfg['refresh_token'] = r.get('refresh_token', cfg.get('refresh_token', ''))
    cfg['expira'] = time.time() + r.get('expires_in', 86400) - 60


# ======================= YouTube =======================

def _token_youtube(cfg):
    if cfg.get('access_token') and cfg.get('expira', 0) > time.time():
        return cfg['access_token']
    r = _ok(requests.post('https://oauth2.googleapis.com/token', data={
        'client_id': cfg['client_id'], 'client_secret': cfg['client_secret'],
        'refresh_token': cfg['refresh_token'], 'grant_type': 'refresh_token'}, timeout=T), 'YouTube').json()
    cfg['access_token'], cfg['expira'] = r['access_token'], time.time() + r.get('expires_in', 3600) - 60
    return cfg['access_token']


def publicar_youtube(cfg, ruta, titulo, texto, extra):
    tok = _token_youtube(cfg)
    titulo = (titulo or 'Video').replace('<', '').replace('>', '')
    if extra.get('vertical') and extra.get('duracion', 0) <= 180 and '#shorts' not in (titulo + texto).lower():
        texto = (texto + '\n\n#Shorts').strip()
    meta = {'snippet': {'title': titulo[:100], 'description': texto[:4900].replace('<', '').replace('>', ''),
                        'categoryId': '22'},
            'status': {'privacyStatus': cfg.get('privacidad', 'public'), 'selfDeclaredMadeForKids': False}}
    tam = os.path.getsize(ruta)
    r = _ok(requests.post('https://www.googleapis.com/upload/youtube/v3/videos',
                          params={'uploadType': 'resumable', 'part': 'snippet,status'},
                          headers={'Authorization': 'Bearer ' + tok, 'Content-Type': 'application/json; charset=UTF-8',
                                   'X-Upload-Content-Type': 'video/mp4', 'X-Upload-Content-Length': str(tam)},
                          data=json.dumps(meta), timeout=T), 'YouTube')
    with open(ruta, 'rb') as f:
        v = _ok(requests.put(r.headers['Location'], data=f,
                             headers={'Authorization': 'Bearer ' + tok, 'Content-Type': 'video/mp4',
                                      'Content-Length': str(tam)}, timeout=3600), 'YouTube').json()
    nota = ''
    if v.get('status', {}).get('privacyStatus') != meta['status']['privacyStatus']:
        nota = 'YouTube lo dejó en ' + v.get('status', {}).get('privacyStatus', '?')
    return {'url': 'https://www.youtube.com/watch?v=' + v['id'], 'nota': nota}


# ======================= Facebook e Instagram (Meta) =======================

def _pagina(cfg):
    for p in cfg.get('paginas', []):
        if p['id'] == cfg.get('pagina_elegida'):
            return p
    if cfg.get('paginas'):
        return cfg['paginas'][0]
    raise RuntimeError('Meta: no hay página conectada.')


def publicar_facebook(cfg, ruta, titulo, texto, extra):
    pg = _pagina(cfg)
    with open(ruta, 'rb') as f:
        r = _ok(requests.post(f'https://graph-video.facebook.com/v21.0/{pg["id"]}/videos',
                              data={'access_token': pg['token'], 'title': titulo[:250], 'description': texto},
                              files={'source': ('video.mp4', f, 'video/mp4')}, timeout=3600), 'Facebook').json()
    return {'url': f'https://www.facebook.com/{pg["id"]}/videos/{r["id"]}', 'nota': ''}


def publicar_instagram(cfg, ruta, titulo, texto, extra):
    pg = _pagina(cfg)
    if not pg.get('ig_id'):
        raise RuntimeError('Instagram: la página elegida no tiene una cuenta de Instagram profesional vinculada.')
    tok = pg['token']
    c = _ok(requests.post(f'{GRAPH}/{pg["ig_id"]}/media', data={
        'media_type': 'REELS', 'upload_type': 'resumable', 'caption': texto[:2200],
        'share_to_feed': 'true', 'access_token': tok}, timeout=T), 'Instagram').json()
    cont, uri = c['id'], c['uri']
    tam = os.path.getsize(ruta)
    with open(ruta, 'rb') as f:
        _ok(requests.post(uri, data=f, headers={'Authorization': 'OAuth ' + tok, 'offset': '0',
                                                'file_size': str(tam)}, timeout=3600), 'Instagram')
    for _ in range(120):  # hasta 10 minutos
        s = _ok(requests.get(f'{GRAPH}/{cont}', params={'fields': 'status_code,status', 'access_token': tok},
                             timeout=T), 'Instagram').json()
        if s.get('status_code') == 'FINISHED':
            break
        if s.get('status_code') in ('ERROR', 'EXPIRED'):
            raise RuntimeError('Instagram rechazó el video: ' + str(s.get('status')))
        time.sleep(5)
    else:
        raise RuntimeError('Instagram: el video no terminó de procesarse en 10 minutos.')
    m = _ok(requests.post(f'{GRAPH}/{pg["ig_id"]}/media_publish', data={'creation_id': cont, 'access_token': tok},
                          timeout=T), 'Instagram').json()
    link = requests.get(f'{GRAPH}/{m["id"]}', params={'fields': 'permalink', 'access_token': tok}, timeout=T).json()
    return {'url': link.get('permalink', ''), 'nota': ''}


# ======================= TikTok =======================

def _token_tiktok(cfg):
    if cfg.get('access_token') and cfg.get('expira', 0) > time.time():
        return cfg['access_token']
    r = requests.post('https://open.tiktokapis.com/v2/oauth/token/', data={
        'client_key': cfg['client_key'], 'client_secret': cfg['client_secret'],
        'grant_type': 'refresh_token', 'refresh_token': cfg['refresh_token']}, timeout=T).json()
    if 'access_token' not in r:
        raise RuntimeError('TikTok: hay que volver a conectar la cuenta (' + str(r.get('error_description', r))[:200] + ')')
    _guardar_tiktok(cfg, r)
    return cfg['access_token']


def publicar_tiktok(cfg, ruta, titulo, texto, extra):
    tok = _token_tiktok(cfg)
    tam = os.path.getsize(ruta)
    MB = 1024 * 1024
    if tam <= 64 * MB:
        trozo, cant = tam, 1
    else:
        trozo = 10 * MB
        cant = tam // trozo
    fuente = {'source': 'FILE_UPLOAD', 'video_size': tam, 'chunk_size': trozo, 'total_chunk_count': cant}
    directo = cfg.get('modo') == 'directo'
    if directo:
        url = 'https://open.tiktokapis.com/v2/post/publish/video/init/'
        cuerpo = {'post_info': {'title': (texto or titulo)[:2200], 'privacy_level': cfg.get('privacidad', 'SELF_ONLY'),
                                'disable_comment': False, 'disable_duet': False, 'disable_stitch': False},
                  'source_info': fuente}
    else:
        url = 'https://open.tiktokapis.com/v2/post/publish/inbox/video/init/'
        cuerpo = {'source_info': fuente}
    r = _ok(requests.post(url, json=cuerpo, timeout=T,
                          headers={'Authorization': 'Bearer ' + tok, 'Content-Type': 'application/json; charset=UTF-8'}),
            'TikTok').json()
    if (r.get('error') or {}).get('code', 'ok') != 'ok':
        raise RuntimeError('TikTok: ' + json.dumps(r['error'], ensure_ascii=False)[:300])
    destino = r['data']['upload_url']
    with open(ruta, 'rb') as f:
        for i in range(cant):
            ini = i * trozo
            fin = tam - 1 if i == cant - 1 else ini + trozo - 1
            f.seek(ini)
            datos = f.read(fin - ini + 1)
            _ok(requests.put(destino, data=datos, timeout=1800, headers={
                'Content-Type': 'video/mp4', 'Content-Length': str(len(datos)),
                'Content-Range': f'bytes {ini}-{fin}/{tam}'}), 'TikTok')
    if directo:
        return {'url': '', 'nota': 'Enviado a TikTok para publicar (privacidad: ' + cfg.get('privacidad', 'SELF_ONLY') + ').'}
    return {'url': '', 'nota': 'Llegó como borrador a la app de TikTok: publicalo desde el celular.'}


# ======================= LinkedIn =======================

def _escapar_linkedin(t):
    # "little text format": estos caracteres tienen que ir escapados en commentary
    for c in '\\|{}@[]()<>#*_~':
        t = t.replace(c, '\\' + c)
    return t


def publicar_linkedin(cfg, ruta, titulo, texto, extra):
    if cfg.get('expira', 0) and cfg['expira'] < time.time():
        raise RuntimeError('LinkedIn: el permiso venció, volvé a conectar la cuenta.')
    h = {'Authorization': 'Bearer ' + cfg['access_token'], 'LinkedIn-Version': LINKEDIN_VERSION,
         'X-Restli-Protocol-Version': '2.0.0', 'Content-Type': 'application/json'}
    tam = os.path.getsize(ruta)
    ini = _ok(requests.post('https://api.linkedin.com/rest/videos?action=initializeUpload', headers=h, timeout=T,
                            json={'initializeUploadRequest': {'owner': cfg['autor'], 'fileSizeBytes': tam,
                                                              'uploadCaptions': False, 'uploadThumbnail': False}}),
              'LinkedIn').json()['value']
    etags = []
    with open(ruta, 'rb') as f:
        for parte in ini['uploadInstructions']:
            f.seek(parte['firstByte'])
            datos = f.read(parte['lastByte'] - parte['firstByte'] + 1)
            r = _ok(requests.put(parte['uploadUrl'], data=datos, timeout=1800,
                                 headers={'Content-Type': 'application/octet-stream'}), 'LinkedIn')
            etags.append(r.headers.get('ETag', '').strip('"'))
    _ok(requests.post('https://api.linkedin.com/rest/videos?action=finalizeUpload', headers=h, timeout=T,
                      json={'finalizeUploadRequest': {'video': ini['video'], 'uploadToken': ini.get('uploadToken', ''),
                                                      'uploadedPartIds': etags}}), 'LinkedIn')
    for _ in range(60):  # espera a que LinkedIn procese el video (hasta 5 min)
        e = requests.get('https://api.linkedin.com/rest/videos/' + urllib.parse.quote(ini['video'], safe=''),
                         headers=h, timeout=T)
        estado = e.json().get('status') if e.status_code == 200 else ''
        if estado == 'AVAILABLE':
            break
        if estado == 'PROCESSING_FAILED':
            raise RuntimeError('LinkedIn no pudo procesar el video.')
        time.sleep(5)
    post = {'author': cfg['autor'], 'commentary': _escapar_linkedin(texto or titulo), 'visibility': 'PUBLIC',
            'distribution': {'feedDistribution': 'MAIN_FEED', 'targetEntities': [], 'thirdPartyDistributionChannels': []},
            'content': {'media': {'title': titulo[:200], 'id': ini['video']}},
            'lifecycleState': 'PUBLISHED', 'isReshareDisabledByAuthor': False}
    r = _ok(requests.post('https://api.linkedin.com/rest/posts', headers=h, json=post, timeout=T), 'LinkedIn')
    urn = r.headers.get('x-restli-id', '')
    return {'url': ('https://www.linkedin.com/feed/update/' + urn) if urn else '', 'nota': ''}


# ======================= X =======================
# Conexión nueva: OAuth 2.0 (botón Conectar). Si hay claves viejas de OAuth 1.0a, se siguen usando.

def _guardar_x(cfg, r):
    cfg['access_token'] = r['access_token']
    cfg['refresh_token'] = r.get('refresh_token', cfg.get('refresh_token', ''))
    cfg['expira'] = time.time() + r.get('expires_in', 7200) - 60


def _auth_x(cfg, metodo, url, params=None):
    if cfg.get('access_secret'):  # OAuth 1.0a (versiones anteriores)
        return _firma_x(cfg, metodo, url, params)
    if not (cfg.get('expira', 0) > time.time()):
        r = requests.post('https://api.x.com/2/oauth2/token', data={
            'grant_type': 'refresh_token', 'refresh_token': cfg.get('refresh_token', ''), 'client_id': cfg['client_id']},
            auth=(cfg['client_id'], cfg['client_secret']), timeout=T)
        if r.status_code >= 300:
            raise RuntimeError('X: hay que volver a conectar la cuenta (' + r.text[:200] + ')')
        _guardar_x(cfg, r.json())
    return 'Bearer ' + cfg['access_token']


def _firma_x(cfg, metodo, url, params=None):
    oauth = {'oauth_consumer_key': cfg['consumer_key'], 'oauth_nonce': secrets.token_hex(16),
             'oauth_signature_method': 'HMAC-SHA1', 'oauth_timestamp': str(int(time.time())),
             'oauth_token': cfg['access_token'], 'oauth_version': '1.0'}
    todos = {**(params or {}), **oauth}
    pc = lambda s: urllib.parse.quote(str(s), safe='~')
    base_params = '&'.join(f'{pc(k)}={pc(v)}' for k, v in sorted(todos.items()))
    base = '&'.join([metodo.upper(), pc(url), pc(base_params)])
    clave = f'{pc(cfg["consumer_secret"])}&{pc(cfg["access_secret"])}'
    oauth['oauth_signature'] = base64.b64encode(hmac.new(clave.encode(), base.encode(), hashlib.sha1).digest()).decode()
    return 'OAuth ' + ', '.join(f'{pc(k)}="{pc(v)}"' for k, v in sorted(oauth.items()))


def verificar_x(cfg):
    url = 'https://api.x.com/2/users/me'
    r = _ok(requests.get(url, headers={'Authorization': _auth_x(cfg, 'GET', url)}, timeout=T), 'X').json()
    cfg['cuenta'] = '@' + r['data']['username']


def publicar_x(cfg, ruta, titulo, texto, extra):
    tam = os.path.getsize(ruta)
    url = 'https://api.x.com/2/media/upload/initialize'
    r = _ok(requests.post(url, json={'media_type': 'video/mp4', 'total_bytes': tam, 'media_category': 'tweet_video'},
                          headers={'Authorization': _auth_x(cfg, 'POST', url)}, timeout=T), 'X').json()
    mid = r['data']['id']
    trozo = 4 * 1024 * 1024
    with open(ruta, 'rb') as f:
        i = 0
        while True:
            datos = f.read(trozo)
            if not datos:
                break
            url = f'https://api.x.com/2/media/upload/{mid}/append'
            _ok(requests.post(url, data={'segment_index': str(i)}, files={'media': ('video.mp4', datos, 'video/mp4')},
                              headers={'Authorization': _auth_x(cfg, 'POST', url)}, timeout=600), 'X')
            i += 1
    url = f'https://api.x.com/2/media/upload/{mid}/finalize'
    r = _ok(requests.post(url, headers={'Authorization': _auth_x(cfg, 'POST', url)}, timeout=T), 'X').json()
    proc = (r.get('data') or {}).get('processing_info')
    while proc and proc.get('state') in ('pending', 'in_progress'):
        time.sleep(max(2, proc.get('check_after_secs', 5)))
        url = 'https://api.x.com/2/media/upload'
        q = {'command': 'STATUS', 'media_id': mid}
        s = _ok(requests.get(url, params=q, headers={'Authorization': _auth_x(cfg, 'GET', url, q)}, timeout=T), 'X').json()
        proc = (s.get('data') or {}).get('processing_info')
    if proc and proc.get('state') == 'failed':
        raise RuntimeError('X no pudo procesar el video: ' + json.dumps(proc.get('error', {}), ensure_ascii=False))
    url = 'https://api.x.com/2/tweets'
    t = _ok(requests.post(url, json={'text': (texto or titulo)[:280], 'media': {'media_ids': [mid]}},
                          headers={'Authorization': _auth_x(cfg, 'POST', url)}, timeout=T), 'X').json()
    return {'url': f'https://x.com/i/status/{t["data"]["id"]}', 'nota': ''}


PUBLICAR = {'youtube': publicar_youtube, 'facebook': publicar_facebook, 'instagram': publicar_instagram,
            'tiktok': publicar_tiktok, 'linkedin': publicar_linkedin, 'x': publicar_x}
# red de publicación -> bloque de configuración
CFG_DE = {'youtube': 'youtube', 'facebook': 'meta', 'instagram': 'meta', 'tiktok': 'tiktok',
          'linkedin': 'linkedin', 'x': 'x'}
# tope de duración por red, en segundos (si el video es más largo se sube una copia recortada)
TOPE = {'x': 140, 'instagram': 900, 'tiktok': 600, 'linkedin': 900, 'facebook': 14400, 'youtube': 43200}
# tope de caracteres del texto
TOPE_TEXTO = {'x': 280, 'instagram': 2200, 'tiktok': 2200, 'linkedin': 3000, 'facebook': 60000, 'youtube': 4900}


# Datos de la app de desarrollador de cada bloque. Una sola app por red sirve para todos los perfiles y canales:
# la cuenta se elige al iniciar sesión. Un perfil puede tener otra app propia (opcional).
# El resto (tokens, cuenta, página elegida, opciones) es de cada perfil.
CLAVES_APP = {'youtube': ('client_id', 'client_secret'), 'meta': ('app_id', 'app_secret'),
              'tiktok': ('client_key', 'client_secret'), 'linkedin': ('client_id', 'client_secret'),
              'x': ('client_id', 'client_secret')}


def conectada(red, c):
    """c = datos del bloque de esa red ya combinados (app + cuenta del perfil)."""
    c = c or {}
    if red == 'youtube':
        return bool(c.get('refresh_token'))
    if red == 'facebook':
        return bool(c.get('paginas'))
    if red == 'instagram':
        try:
            return bool(_pagina(c).get('ig_id'))
        except Exception:
            return False
    if red == 'tiktok':
        return bool(c.get('refresh_token') or c.get('access_token'))
    if red == 'linkedin':
        return bool(c.get('access_token') and c.get('autor'))
    if red == 'x':
        if c.get('access_secret'):  # claves viejas de OAuth 1.0a
            return all(c.get(k) for k in ('consumer_key', 'consumer_secret', 'access_token'))
        return bool(c.get('refresh_token'))
    return False


def nombre_cuenta(red, c):
    c = c or {}
    if red in ('facebook', 'instagram'):
        try:
            p = _pagina(c)
            return p['nombre'] if red == 'facebook' else ('@' + p['ig_usuario'] if p.get('ig_usuario') else '')
        except Exception:
            return ''
    return c.get('cuenta', '')
