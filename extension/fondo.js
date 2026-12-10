// Ícono de la barra y menú del botón derecho: abren la pantalla con el enlace del video ya cargado.
const PANEL = chrome.runtime.getURL('panel.html');
const SITIOS_VIDEO = /(^|\.)(x\.com|twitter\.com|youtube\.com|youtu\.be|instagram\.com|tiktok\.com|facebook\.com|fb\.watch|linkedin\.com|vimeo\.com|twitch\.tv|kick\.com|dailymotion\.com)$/i;

function abrir(url) {
  const sirve = url && /^https?:\/\//.test(url);
  chrome.tabs.create({ url: sirve ? `${PANEL}?url=${encodeURIComponent(url)}` : `${PANEL}#nuevo` });
}

// Clic en el ícono: si estás en una página de video, la toma; si no, abre la pantalla vacía.
chrome.action.onClicked.addListener((tab) => {
  let url = '';
  try { if (SITIOS_VIDEO.test(new URL(tab.url).hostname)) url = tab.url; } catch (e) {}
  abrir(url);
});

chrome.runtime.onInstalled.addListener(() => {
  chrome.contextMenus.removeAll(() => {
    chrome.contextMenus.create({ id: 'pasar', title: 'Pasar este video con Video Plus', contexts: ['page', 'link', 'video'] });
  });
});

// Botón derecho: un enlace (ej. la fecha de un tuit), el video (si tiene dirección real) o la página.
chrome.contextMenus.onClicked.addListener((info) => {
  const src = info.srcUrl && /^https?:\/\//.test(info.srcUrl) ? info.srcUrl : '';
  abrir(info.linkUrl || src || info.pageUrl);
});
