# Video Plus

Extensión de Chrome que toma un video, lo adapta y lo publica en otras redes o cuentas: Instagram, Facebook, YouTube, TikTok, LinkedIn y X. El video puede venir de la página que estás viendo, de un enlace o de un archivo.

La extensión es la pantalla. El trabajo (bajar, adaptar y publicar) lo hace el servidor que corre en esta PC. La misma pantalla funciona también como página web, servida por el servidor.

## Instalar

1. Arrancá el servidor con doble clic en `iniciar_servidor.cmd`. Queda en segundo plano en http://127.0.0.1:8780 y no arranca solo con Windows. Lo que pasa queda en `servidor/local/servidor.log`.
2. Para cargar la extensión, abrí `chrome://extensions`, activá el "Modo de desarrollador", tocá "Cargar descomprimida" y elegí la carpeta `extension`.
3. Para subirla a la Chrome Web Store, usá `video-plus-<versión>.zip`. Antes de cada versión nueva, subí `version` en `extension/manifest.json` y volvé a armar el zip.
4. Para usarla desde otra PC, en **Ajustes > Servidor** poné la dirección de Cloudflare (https://...). La extensión pide permiso solo para esa dirección. Si Cloudflare Access pide iniciar sesión, aparece un aviso con el botón para hacerlo.

## Uso

- **Ícono de la extensión**: si estás en una página de video (X, YouTube, Instagram, TikTok, Facebook, LinkedIn, Vimeo y otros), abre la pantalla con ese enlace ya cargado.
- **Botón derecho**: "Pasar este video con Video Plus" sobre un enlace (por ejemplo, la fecha de un tuit), un video o la página.
- **Nuevo**: elegí el perfil, pegá el enlace o subí el archivo. El logo, los hashtags, las redes marcadas y el formato de cada red vienen del perfil, y podés cambiarlos para ese video. Cada red recibe su propia versión del video. Tildá que tenés derechos sobre el video y tocá "Pasar video".
- **Publicaciones**: muestra el estado de cada video y de cada red, con el link a lo publicado. Si tildaste "Revisar antes de publicar", ahí ves el video adaptado, corregís el texto y lo aprobás.
- **Perfiles**: ver la sección siguiente.
- **Ajustes**: la dirección del servidor y las cookies para descargar.

## Perfiles

Cada perfil (por ejemplo, una marca o un cliente) tiene lo suyo, sin mezclarse con los demás:

- Su logo, con la ubicación, el tamaño y la opacidad.
- Sus hashtags y, red por red, si se marca de entrada y en qué formato sale.
- **Sus propias cuentas en cada red**. El YouTube, la página de Facebook, el Instagram, el TikTok, el LinkedIn y el X de un perfil no los usa otro.

- **Sus propias cuentas en cada red**: una fila por red con el botón "+ Conectar" y, debajo, la cuenta conectada ("Activa"). Al entrar se elige la cuenta o el canal de ese perfil.

La primera vez que se toca "+ Conectar" en una red, se piden los datos de la app de desarrollador de esa red (con las instrucciones) y después se conecta.

Los cambios se guardan solos, sin botón.

"Duplicar" copia el logo, los hashtags y los valores por red, pero no las cuentas: esas se conectan aparte. Cada publicación guarda en qué perfil se hizo, y en Publicaciones se puede filtrar por perfil.

## Qué hace con el video

- Lo baja con yt-dlp. Para videos que piden una sesión iniciada, se cargan cookies en Ajustes.
- Lo vuelve a codificar con ffmpeg (el de imageio-ffmpeg), una vez por cada formato distinto que se haya elegido para las redes: vertical 9:16 con fondo difuminado, vertical recortado, cuadrado, horizontal 16:9 o como viene.
- Si se le pide, le recorta el tramo y le pone el logo del perfil.
- Si el video supera el tope de una red, a esa red se sube solo el comienzo. X tiene un tope de 140 segundos, TikTok de 10 minutos e Instagram y LinkedIn de 15.
- Recorta el texto al largo que acepta cada red. En X son 280 caracteres.
- Procesa un video por vez, en orden. Si se apaga la PC, al volver a arrancar retoma los que quedaron a medias.

## Redes

Cada red necesita una app propia creada en su portal de desarrolladores. Se pide la primera vez que se toca "+ Conectar": el recuadro explica qué hay que crear y muestra la dirección de vuelta que hay que registrar. X también se conecta con un botón (OAuth 2.0).

| Red | Cómo se conecta | Limitación |
|---|---|---|
| YouTube | OAuth de Google (console.cloud.google.com) | Hasta que Google audite el proyecto, los videos suben como privados. |
| Facebook e Instagram | OAuth de Meta (developers.facebook.com) | El Instagram tiene que ser profesional y estar vinculado a la página. |
| TikTok | OAuth (developers.tiktok.com) | Exige https, así que se conecta desde la dirección de Cloudflare. Sin auditoría, el video llega como borrador. |
| LinkedIn | OAuth (linkedin.com/developers) | El permiso dura 60 días. |
| X | OAuth 2.0 (developer.x.com), con botón Conectar | Cada publicación se paga con créditos. |

La dirección de vuelta se arma con la dirección desde la que se abrió la app. Si conectás desde `127.0.0.1`, registrá `http://127.0.0.1:8780/oauth/vuelta/<red>`. Si conectás desde Cloudflare, registrá `https://<subdominio>/oauth/vuelta/<red>`.

## Acceso desde afuera (Cloudflare)

El túnel `cloudflared` ya corre como servicio de Windows y se administra desde el panel de Cloudflare.

1. En Zero Trust, andá a Networks > Tunnels, elegí el túnel y entrá en Public Hostname. Agregá un subdominio (por ejemplo, `videos.tudominio.com`) con el servicio `http://127.0.0.1:8780`.
2. En Access > Applications, creá una aplicación para ese subdominio con la política de los mails que pueden entrar.

La app muestra quién entró con el encabezado `Cf-Access-Authenticated-User-Email`.

## Seguridad

- El servidor escucha solo en 127.0.0.1. Desde afuera se llega únicamente por el túnel, que exige el login de Cloudflare Access.
- Los secretos se guardan en `servidor/config.local.json` y nunca se mandan al navegador.
- Los pedidos que cambian algo tienen que traer el encabezado `X-Pasa-Video`, así otra página no puede mandarlos.
- No se publica nada sin tildar que hay derechos sobre el video.

## Archivos

- `servidor/servidor.py`: el servidor HTTP, la cola y las conexiones OAuth.
- `servidor/proceso.py`: la descarga y la edición.
- `servidor/redes.py`: la publicación en cada red.
- `extension/`: la extensión. `panel.html`, `app.js` y `estilo.css` son la pantalla, y la versión web del servidor usa esos mismos archivos. `ext.js` lee la dirección del servidor (solo en la extensión). `fondo.js` maneja el ícono y el menú del botón derecho.
- `servidor/local/`: los videos, el registro de trabajos, los logos de cada perfil, las cookies y el log. Está en `.gitignore`.

## Título y texto con IA del navegador

Cada perfil guarda sus instrucciones para el título y para el texto. El botón "Escribir con IA" redacta ambos con esas instrucciones usando un modelo de lenguaje local (Ollama, modelo qwen2.5:14b-instruct, solo procesador; nada sale de la computadora). Si Ollama no está, usa la IA integrada de Chrome, que escribe bastante peor. Los hashtags salen directamente del perfil.

Instalación del motor: `winget install Ollama.Ollama`, variable de usuario `OLLAMA_LLM_LIBRARY=cpu` (si la placa de video es chica) y `ollama pull qwen2.5:14b-instruct`.

En la pantalla Nuevo, "Procesar y ver previsualización" descarga el video, saca la transcripción del audio (faster-whisper, en la computadora) y lo deja en Publicaciones para revisar. Ahí la IA del navegador puede escribir el título y el texto con la transcripción, el título y la descripción originales del video (cada uno es opcional) y las instrucciones del perfil.

En la previsualización hay una pestaña "Para todas" y una por red: cada red puede tener su propio título, texto y hashtags (Instagram y Facebook 30, YouTube 15, TikTok 5 como máximo). "Aplicar a todas las redes" hace que todas usen los mismos hashtags. "Generar de nuevo con IA" y "Mejorar con IA" actúan sobre la pestaña activa; el "Estilo de la IA" elige de qué perfil se toman las instrucciones.
