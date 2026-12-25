const params = new URLSearchParams(window.location.search);
const label = (params.get('label') || '').trim();
const count = Number(params.get('n') || 0);
const lang = (params.get('lang') || '').toLowerCase() === 'en' ? 'en' : 'de';

document.documentElement.lang = lang;
document.title = label
  ? `${label} · Ghost-Tab OS`
  : (lang === 'en' ? 'Ghost-Tab OS · 0-MB Sleep Cover' : 'Ghost-Tab OS · 0-MB Schlafmodus');

const labelEl = document.getElementById('winLabel');
const countEl = document.getElementById('tabCount');
const msgEl = document.getElementById('msg');

if (labelEl) labelEl.textContent = label || (lang === 'en' ? 'Sleeping Window' : 'Schlafendes Fenster');
if (countEl) {
  countEl.textContent = count > 0
    ? (lang === 'en' ? `⏸ ${count} tabs · 0 MB RAM` : `⏸ ${count} Tabs · 0 MB RAM`)
    : '⏸ 0 MB RAM';
}
if (msgEl) {
  msgEl.textContent = lang === 'en'
    ? 'Window in 0-MB sleep mode — click any tab above (this placeholder closes automatically).'
    : 'Fenster im 0-MB-Schlafmodus — klicke oben auf einen beliebigen Tab (dieser Platzhalter schließt sich automatisch).';
}

(async () => {
  try {
    const me = await chrome.tabs.getCurrent();
    if (!me?.id) return;
    const onActivated = (info) => {
      if (info.windowId === me.windowId && info.tabId !== me.id) {
        chrome.tabs.onActivated.removeListener(onActivated);
        chrome.tabs.remove(me.id).catch(() => {});
      }
    };
    chrome.tabs.onActivated.addListener(onActivated);
  } catch {}
})();
