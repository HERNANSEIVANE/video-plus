# Descarga y edición de videos (yt-dlp + ffmpeg de imageio-ffmpeg).
import os, re, subprocess, threading

import imageio_ffmpeg
import yt_dlp

FFMPEG = imageio_ffmpeg.get_ffmpeg_exe()
SIN_VENTANA = 0x08000000 if os.name == 'nt' else 0

# Formatos de salida: (ancho, alto, modo). modo: 'difuminado' encaja con fondo borroso, 'recorte' llena recortando.
FORMATOS = {
    'original':             None,
    'vertical_difuminado':  (1080, 1920, 'difuminado'),
    'vertical_recorte':     (1080, 1920, 'recorte'),
    'cuadrado_difuminado':  (1080, 1080, 'difuminado'),
    'horizontal_difuminado': (1920, 1080, 'difuminado'),
}

# Posiciones del logo: expresiones de overlay. m = margen en px.
POSICIONES = {
    'arriba_izq': ('{m}', '{m}'), 'arriba_der': ('W-w-{m}', '{m}'),
    'abajo_izq': ('{m}', 'H-h-{m}'), 'abajo_der': ('W-w-{m}', 'H-h-{m}'),
    'centro': ('(W-w)/2', '(H-h)/2'),
}


def descargar(url, carpeta, cookies=None):
    """Baja el video a carpeta/fuente.mp4 y devuelve (ruta, titulo)."""
    opciones = {
        'outtmpl': os.path.join(carpeta, 'fuente.%(ext)s'),
        'format': 'bv*[ext=mp4]+ba[ext=m4a]/b[ext=mp4]/bv*+ba/b',
        'merge_output_format': 'mp4',
        'ffmpeg_location': FFMPEG,
        'noplaylist': True,
        'quiet': True, 'no_warnings': True, 'noprogress': True,
        'max_filesize': 1_500_000_000,
    }
    if cookies and os.path.exists(cookies):
        opciones['cookiefile'] = cookies
    with yt_dlp.YoutubeDL(opciones) as ydl:
        info = ydl.extract_info(url, download=True)
        ruta = ydl.prepare_filename(info)
    if not os.path.exists(ruta):
        base = os.path.splitext(ruta)[0]
        for ext in ('.mp4', '.mkv', '.webm', '.mov'):
            if os.path.exists(base + ext):
                ruta = base + ext
                break
    titulo = (info.get('title') or '').strip()
    if titulo.lower().startswith('video by ') or titulo.lower() == 'video':
        titulo = ''
    return ruta, titulo, (info.get('description') or '').strip()


def sondear(ruta):
    """Devuelve dict con duracion (s), ancho, alto y si tiene audio, leyendo la salida de ffmpeg -i."""
    p = subprocess.run([FFMPEG, '-hide_banner', '-i', ruta], capture_output=True, text=True,
                       encoding='utf-8', errors='replace', creationflags=SIN_VENTANA)
    txt = p.stderr
    dur = 0.0
    m = re.search(r'Duration:\s*(\d+):(\d+):([\d.]+)', txt)
    if m:
        dur = int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))
    ancho = alto = 0
    m = re.search(r'Video:.*?(\d{2,5})x(\d{2,5})', txt)
    if m:
        ancho, alto = int(m.group(1)), int(m.group(2))
    rot = re.search(r'rotation of (-?\d+)', txt) or re.search(r'rotate\s*:\s*(-?\d+)', txt)
    if rot and abs(int(rot.group(1))) in (90, 270):
        ancho, alto = alto, ancho
    return {'duracion': dur, 'ancho': ancho, 'alto': alto, 'audio': 'Audio:' in txt}


def _par(n):
    n = int(n)
    return n - (n % 2)


def editar(entrada, salida, formato='vertical_difuminado', inicio=0.0, fin=0.0,
           logo=None, logo_pos='arriba_der', logo_tam=18, logo_opacidad=90):
    """Re-codifica el video al formato pedido, con recorte de tiempo y logo opcional."""
    info = sondear(entrada)
    dest = FORMATOS.get(formato)
    if dest:
        W, H, modo = dest
    else:
        W, H, modo = info['ancho'] or 1080, info['alto'] or 1920, None
        f = min(1.0, 1920 / max(W, H))  # tope 1920 en el lado mayor
        W, H = _par(W * f), _par(H * f)

    cmd = [FFMPEG, '-hide_banner', '-y']
    if inicio and inicio > 0:
        cmd += ['-ss', f'{inicio:.2f}']
    cmd += ['-i', entrada]
    if fin and fin > (inicio or 0):
        cmd += ['-t', f'{fin - (inicio or 0):.2f}']
    usar_logo = bool(logo and os.path.exists(logo))
    if usar_logo:
        cmd += ['-i', logo]

    if modo == 'difuminado':
        base = (f'[0:v]split[a][b];'
                f'[a]scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},boxblur=25:2[fondo];'
                f'[b]scale={W}:{H}:force_original_aspect_ratio=decrease[frente];'
                f'[fondo][frente]overlay=(W-w)/2:(H-h)/2,setsar=1')
    elif modo == 'recorte':
        base = f'[0:v]scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},setsar=1'
    else:
        base = f'[0:v]scale={W}:{H},setsar=1'

    if usar_logo:
        lw = _par(W * max(5, min(50, logo_tam)) / 100)
        m = int(W * 0.04)
        x, y = POSICIONES.get(logo_pos, POSICIONES['arriba_der'])
        op = max(10, min(100, logo_opacidad)) / 100
        filtro = (f'{base}[v0];[1:v]scale={lw}:-1,format=rgba,colorchannelmixer=aa={op:.2f}[lg];'
                  f'[v0][lg]overlay={x.format(m=m)}:{y.format(m=m)}[v]')
    else:
        filtro = base + '[v]'

    cmd += ['-filter_complex', filtro, '-map', '[v]']
    if info['audio']:
        cmd += ['-map', '0:a:0', '-c:a', 'aac', '-b:a', '128k', '-ar', '44100']
    cmd += ['-c:v', 'libx264', '-preset', 'veryfast', '-crf', '21', '-pix_fmt', 'yuv420p',
            '-r', '30', '-movflags', '+faststart', salida]
    p = subprocess.run(cmd, capture_output=True, text=True, encoding='utf-8', errors='replace',
                       creationflags=SIN_VENTANA)
    if p.returncode != 0 or not os.path.exists(salida):
        raise RuntimeError('ffmpeg falló: ' + p.stderr.strip()[-600:])
    return sondear(salida)


def acortar(entrada, salida, segundos):
    """Copia recortada a los primeros N segundos (para redes con tope de duración)."""
    cmd = [FFMPEG, '-hide_banner', '-y', '-i', entrada, '-t', f'{segundos:.2f}',
           '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '21', '-pix_fmt', 'yuv420p',
           '-c:a', 'aac', '-b:a', '128k', '-movflags', '+faststart', salida]
    p = subprocess.run(cmd, capture_output=True, text=True, encoding='utf-8', errors='replace',
                       creationflags=SIN_VENTANA)
    if p.returncode != 0:
        raise RuntimeError('ffmpeg falló al acortar: ' + p.stderr.strip()[-400:])
    return salida


# ---------- Datos originales y transcripción ----------
def info_url(url, cookies=None):
    """Título y descripción del video original, sin descargarlo."""
    opciones = {'noplaylist': True, 'quiet': True, 'no_warnings': True, 'skip_download': True}
    if cookies and os.path.exists(cookies):
        opciones['cookiefile'] = cookies
    with yt_dlp.YoutubeDL(opciones) as ydl:
        info = ydl.extract_info(url, download=False)
    titulo = (info.get('title') or '').strip()
    if titulo.lower().startswith('video by ') or titulo.lower() == 'video':
        titulo = ''
    return titulo, (info.get('description') or '').strip()


_modelo = None
_candado_modelo = threading.Lock()


def transcribir(ruta, inicio=0.0, fin=0.0, carpeta=None):
    """Transcribe el audio (solo el tramo elegido) con faster-whisper, en el equipo. Devuelve el texto."""
    global _modelo
    carpeta = carpeta or os.path.dirname(ruta)
    wav = os.path.join(carpeta, 'audio_transcripcion.wav')
    cmd = [FFMPEG, '-y', '-hide_banner', '-loglevel', 'error']
    if inicio and inicio > 0:
        cmd += ['-ss', str(inicio)]
    if fin and fin > (inicio or 0):
        cmd += ['-to', str(fin)]
    cmd += ['-i', ruta, '-vn', '-ac', '1', '-ar', '16000', wav]
    r = subprocess.run(cmd, capture_output=True, text=True, encoding='utf-8', errors='replace', creationflags=SIN_VENTANA)
    if r.returncode != 0 or not os.path.exists(wav):
        raise RuntimeError('No se pudo sacar el audio del video.')
    try:
        with _candado_modelo:
            if _modelo is None:
                from faster_whisper import WhisperModel
                _modelo = WhisperModel('small', device='cpu', compute_type='int8')
        segmentos, _ = _modelo.transcribe(wav, vad_filter=True, beam_size=1)
        return ' '.join(sg.text.strip() for sg in segmentos).strip()
    finally:
        try:
            os.remove(wav)
        except OSError:
            pass
