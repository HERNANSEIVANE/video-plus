# Redacción de título y texto con un modelo de lenguaje local (Ollama). Todo queda en esta computadora.
import os, re, subprocess, time

import requests

OLLAMA = 'http://127.0.0.1:11434'
MODELO_DEF = 'qwen2.5:14b-instruct'
SIN_VENTANA = 0x08000000 if os.name == 'nt' else 0

REGLAS = (
    'Escribís en castellano rioplatense (Argentina) con voseo y con ortografía impecable: tildes bien puestas y palabras bien escritas. '
    'Voseo correcto: mirá, fijate, entrená, protegete, conocé, vení, hacé, decí, probá, sumate, animate, seguí, comentá, descubrí. '
    'Prohibido el tuteo y las formas de España o México: tú, mira, haz, entrena, conoce, descubre, ven. '
    'No ves el video: usá solo lo que está en la transcripción, el título y la descripción originales y las notas. '
    'No inventes hechos, personas, armas, lugares, motivos ni consecuencias; no agregues adjetivos que juzguen (falso, injusto, culpable) ni nada que no diga el material; si algo no consta, no lo afirmes. '
    'Respondés solo con lo pedido, sin comillas, sin etiquetas, sin saludos y sin aclaraciones.'
)


def sin_formato_de_salida(t):
    """Las instrucciones del perfil pueden traer un bloque 'Formato de salida': el formato lo arma el programa."""
    return re.split(r'\n\s*formato de salida', t or '', flags=re.I)[0].strip()


TUTEO = {'visita': 'visitá', 'entrena': 'entrená', 'mira': 'mirá', 'conoce': 'conocé', 'descubre': 'descubrí', 'ven': 'vení',
         'haz': 'hacé', 'únete': 'sumate', 'unete': 'sumate', 'comparte': 'compartí', 'sigue': 'seguí', 'comenta': 'comentá',
         'aprende': 'aprendé', 'prueba': 'probá', 'suscríbete': 'suscribite', 'suscribete': 'suscribite', 'apúntate': 'anotate',
         'inscríbete': 'inscribite', 'inscribete': 'inscribite', 'participa': 'participá', 'practica': 'practicá', 'defiéndete': 'defendete',
         'defiendete': 'defendete', 'protégete': 'protegete', 'prepárate': 'prepará', 'dime': 'decime', 'cuéntanos': 'contanos',
         'cuentanos': 'contanos', 'escríbenos': 'escribinos', 'escribenos': 'escribinos', 'déjanos': 'dejanos', 'dinos': 'decinos'}


def _tuteo(m):
    pal = m.group(2)
    nuevo = TUTEO.get(pal.lower())
    if not nuevo:
        return m.group(0)
    return m.group(1) + (nuevo.capitalize() if pal[0].isupper() else nuevo)


def arreglar_voseo(t):
    """Errores típicos: 'protegéte' -> 'protegete', 'fijáte' -> 'fijate'."""
    t = re.sub(r'\b([A-Za-zÁÉÍÓÚáéíóúñÑ]{3,})([áéí])(te|se)\b',
               lambda m: m.group(1) + {'á': 'a', 'é': 'e', 'í': 'i'}[m.group(2)] + m.group(3), t)
    # imperativos de tuteo al comienzo de una frase ("¡Visita...") o después de " y " / coma / punto
    return re.sub(r'((?:^|[¡¿.!?,\n]\s*|\sy\s|\so\s))([A-Za-zÁÉÍÓÚáéíóúñÑ]+)\b', _tuteo, t)


def _vivo(espera=0):
    fin = time.time() + espera
    while True:
        try:
            requests.get(OLLAMA + '/api/version', timeout=2)
            return True
        except requests.RequestException:
            if time.time() >= fin:
                return False
            time.sleep(1)


def asegurar_ollama():
    """Devuelve None si Ollama responde; si no, un mensaje para mostrar."""
    if _vivo():
        return None
    exe = os.path.join(os.environ.get('LOCALAPPDATA', ''), 'Programs', 'Ollama', 'ollama.exe')
    if not os.path.exists(exe):
        return 'No está instalado Ollama (el motor de IA de esta computadora).'
    env = dict(os.environ, OLLAMA_LLM_LIBRARY='cpu')  # la placa de video chica no sirve: solo procesador
    subprocess.Popen([exe, 'serve'], env=env, creationflags=SIN_VENTANA, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return None if _vivo(25) else 'No pude iniciar Ollama (el motor de IA de esta computadora).'


def _chat(modelo, sistema, consulta, temperatura=0.3):
    r = requests.post(OLLAMA + '/api/chat', json={
        'model': modelo, 'stream': False, 'keep_alive': '30m',
        'options': {'temperature': temperatura, 'num_ctx': 4096},
        'messages': [{'role': 'system', 'content': sistema}, {'role': 'user', 'content': consulta}]}, timeout=900)
    d = r.json()
    if 'message' not in d:
        raise RuntimeError('La IA local falló: ' + str(d.get('error', d))[:200])
    return d['message']['content'].strip().strip('"“”').strip()


def _material(d):
    partes = []
    if d.get('transcripcion'):
        partes.append('Lo que se dice en el video (transcripción):\n' + d['transcripcion'][:3500])
    if d.get('original_titulo'):
        partes.append('Título original del video: ' + d['original_titulo'][:200])
    if d.get('original_descripcion'):
        partes.append('Descripción original del video:\n' + d['original_descripcion'][:1500])
    if d.get('notas'):
        partes.append('Ideas o notas de la persona:\n' + d['notas'][:800])
    return '\n\n'.join(partes)


def redactar(d, modelo=MODELO_DEF, revisar=False):
    """d: instr_titulo, instr_texto, transcripcion, original_titulo, original_descripcion, notas. Devuelve (titulo, texto)."""
    error = asegurar_ollama()
    if error:
        raise RuntimeError(error)
    material = _material(d)
    if not material:
        raise RuntimeError('No hay de qué escribir: usá la transcripción, el título y la descripción originales, o escribí unas notas.')
    destino = ''
    if d.get('red'):
        destino = f"\nEste texto se publica en {d['red']}." + (f" Máximo {d['limite']} caracteres contando emojis y espacios." if d.get('limite') else '')
    itit = sin_formato_de_salida(d.get('instr_titulo')) or 'Título corto, claro y con gancho.'
    itex = sin_formato_de_salida(d.get('instr_texto')) or 'Texto breve y claro.'
    titulo = _chat(modelo, REGLAS + '\n\nTu tarea: escribir SOLO el título de la publicación de un video. Sin hashtags.\n'
                   'Instrucciones para el título:\n' + itit, material + '\n\nEscribí el título.')
    texto = _chat(modelo, REGLAS + '\n\nTu tarea: escribir SOLO el texto (descripción) de la publicación de un video. Sin hashtags y sin repetir el título. '
                  'Ignorá cualquier formato de salida de las instrucciones: devolvé solo el texto.' + destino + '\nInstrucciones para el texto:\n' + itex,
                  'Título elegido: ' + titulo + '\n\n' + material + '\n\nEscribí el texto.')
    if not revisar:
        return arreglar_voseo(titulo)[:100], arreglar_voseo(texto)
    revisado = _chat(modelo, REGLAS + '\n\nTu tarea: revisar un texto. Corregí el voseo (todo en voseo rioplatense), la ortografía y los acentos. '
                     'Borrá cualquier hecho que NO conste en el material. No cambies el tono ni el largo, no agregues nada nuevo y mantené los emojis, '
                     'los párrafos y el cierre. Devolvé solo el texto revisado.',
                     'Material:\n' + material + '\n\nTexto a revisar:\n' + texto, temperatura=0.1)
    return arreglar_voseo(titulo)[:100], arreglar_voseo(revisado or texto)


def mejorar(d, modelo=MODELO_DEF):
    """Mejora el título y el texto que ya están escritos, con las instrucciones del estilo. Devuelve (titulo, texto)."""
    error = asegurar_ollama()
    if error:
        raise RuntimeError(error)
    if not (d.get('texto_actual') or '').strip():
        raise RuntimeError('No hay texto para mejorar: escribilo o usá "Generar de nuevo con IA".')
    material = _material(d)
    itit = sin_formato_de_salida(d.get('instr_titulo')) or 'Título corto, claro y con gancho.'
    itex = sin_formato_de_salida(d.get('instr_texto')) or 'Texto breve y claro.'
    destino = ''
    if d.get('red'):
        destino = f"\nEste texto se publica en {d['red']}." + (f" Máximo {d['limite']} caracteres contando emojis y espacios." if d.get('limite') else '')
    titulo = (d.get('titulo_actual') or '').strip()
    if titulo:
        titulo = _chat(modelo, REGLAS + '\n\nTu tarea: mejorar un título ya escrito, sin cambiar de qué trata. Sin hashtags.\nInstrucciones para el título:\n' + itit,
                       (material + '\n\n' if material else '') + 'Título actual: ' + titulo + '\n\nDevolvé el título mejorado.', temperatura=0.2)
    texto = _chat(modelo, REGLAS + '\n\nTu tarea: mejorar un texto ya escrito: ajustalo al estilo pedido, corregí ortografía, voseo y tildes, y hacelo más claro y atractivo. '
                  'Conservá los hechos y no agregues nada que no esté en el texto actual o en el material. Sin hashtags ni título. '
                  'Ignorá cualquier formato de salida de las instrucciones: devolvé solo el texto.' + destino + '\nInstrucciones para el texto:\n' + itex,
                  (material + '\n\n' if material else '') + 'Texto actual:\n' + d['texto_actual'] + '\n\nDevolvé el texto mejorado.', temperatura=0.2)
    return arreglar_voseo(titulo)[:100], arreglar_voseo(texto)


def modelos_instalados():
    """Nombres de los modelos que tiene Ollama (vacío si no está andando)."""
    try:
        return [m['name'] for m in requests.get(OLLAMA + '/api/tags', timeout=2).json().get('models', [])]
    except Exception:
        return []
