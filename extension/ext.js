// Arranque de la pantalla dentro de la extensión: lee la dirección del servidor y después carga app.js.
// (La versión web que sirve el servidor reemplaza este archivo por app.js directo.)
window.PASA_EXT = true;
const PASA_PREDETERMINADO = 'http://127.0.0.1:8780';

window.PASA_GUARDAR_SERVIDOR = async (texto) => {
  let u;
  try { u = new URL((texto || '').trim() || PASA_PREDETERMINADO); } catch (e) { return { ok: false, error: 'La dirección no es válida.' }; }
  if (u.hostname === 'localhost') u = new URL(u.href.replace('localhost', '127.0.0.1'));
  const local = u.hostname === '127.0.0.1';
  if (local && u.port !== '8780') return { ok: false, error: 'En esta PC el servidor está en http://127.0.0.1:8780' };
  if (!local && u.protocol !== 'https:') return { ok: false, error: 'Desde otra PC la dirección tiene que empezar con https://' };
  if (!local) {
    // permiso solo para esa dirección (se pide en el momento, con el clic)
    const ok = await chrome.permissions.request({ origins: [u.origin + '/*'] });
    if (!ok) return { ok: false, error: 'Sin ese permiso la extensión no puede hablar con el servidor.' };
  }
  try {
    const r = await fetch(u.origin + '/api/estado', { credentials: 'include', redirect: 'manual' });
    // opaqueredirect = Cloudflare Access pide iniciar sesión: el servidor existe, se guarda igual
    if (r.type !== 'opaqueredirect' && !r.ok) return { ok: false, error: 'El servidor respondió con error ' + r.status + '.' };
  } catch (e) {
    return { ok: false, error: 'No se pudo conectar con ' + u.origin + '. ¿Está prendido el servidor?' };
  }
  await chrome.storage.local.set({ servidor: u.origin });
  return { ok: true };
};

chrome.storage.local.get('servidor').then(({ servidor }) => {
  window.PASA_BASE = servidor || PASA_PREDETERMINADO;
  const s = document.createElement('script');
  s.src = 'app.js';
  document.body.appendChild(s);
});
