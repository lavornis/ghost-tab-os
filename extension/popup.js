import { getAllGhostTabs, getSettings, saveSettings } from './db.js';
import { applyI18nDOM, getLang, setLang, t } from './i18n.js';

let allGhosts = [];
let curLang = getLang();

function showMsg(txt) {
  document.getElementById('msg').textContent = txt;
}

async function initPopupLang() {
  const s = await getSettings();
  curLang = getLang(s.lang);
  if (s.lang) setLang(s.lang);
  applyI18nDOM(document, curLang);
}

async function refreshStats() {
  const [live, ghosts] = await Promise.all([chrome.tabs.query({}), getAllGhostTabs()]);
  allGhosts = ghosts.filter((g) => g.status !== 'thawed');
  const discarded = live.filter((tb) => tb.discarded).length;
  document.getElementById('liveCount').textContent = String(live.length);
  document.getElementById('discardCount').textContent = discarded
    ? t('popupOpenTabsSleeping', { d: discarded }, curLang)
    : t('popupOpenTabs', {}, curLang);
  document.getElementById('ghostCount').textContent = String(allGhosts.length);
}

function renderSearch(q) {
  const box = document.getElementById('results');
  const ql = q.trim().toLowerCase();
  if (!ql) {
    box.style.display = 'none';
    box.innerHTML = '';
    return;
  }
  const hits = allGhosts
    .filter((g) => `${g.title} ${g.url} ${g.domain} ${g.excerpt} ${g.notes}`.toLowerCase().includes(ql))
    .slice(0, 8);
  box.style.display = 'flex';
  box.innerHTML = '';
  if (!hits.length) {
    const empty = document.createElement('div');
    empty.className = 'hint';
    empty.style.padding = '6px';
    empty.textContent = t('popupNoHits', {}, curLang);
    box.appendChild(empty);
    return;
  }
  for (const h of hits) {
    const row = document.createElement('div');
    row.className = 'res-item';
    if (h.screenshot) {
      const img = document.createElement('img');
      img.src = h.screenshot;
      row.appendChild(img);
    }
    const span = document.createElement('span');
    span.className = 't';
    span.textContent = h.title || h.url;
    row.appendChild(span);
    row.addEventListener('click', async () => {
      await chrome.runtime.sendMessage({ type: 'THAW_TAB', id: h.id, popFromGhost: true });
      window.close();
    });
    box.appendChild(row);
  }
}

document.getElementById('btnLang')?.addEventListener('click', async () => {
  curLang = setLang(curLang === 'de' ? 'en' : 'de');
  await saveSettings({ lang: curLang });
  applyI18nDOM(document, curLang);
  refreshStats();
});

document.getElementById('q').addEventListener('input', (e) => renderSearch(e.target.value));

document.getElementById('btnBoard').addEventListener('click', async () => {
  await chrome.runtime.sendMessage({ type: 'OPEN_BOARD' });
  window.close();
});

document.getElementById('btnSidePanel').addEventListener('click', async () => {
  try {
    if (chrome.sidePanel?.open) {
      const win = await chrome.windows.getCurrent();
      await chrome.sidePanel.open({ windowId: win.id });
    } else if (globalThis.browser?.sidebarAction?.open) {
      await globalThis.browser.sidebarAction.open();
    } else {
      chrome.runtime.sendMessage({ type: 'OPEN_BOARD' }).catch(() => {});
    }
    window.close();
  } catch (e) {
    showMsg(t('popupNoSidePanel', {}, curLang));
  }
});

document.getElementById('btnFreezeCur').addEventListener('click', async () => {
  const r = await chrome.runtime.sendMessage({ type: 'FREEZE_CURRENT_TAB' });
  showMsg(r?.ok ? t('popupTabFrozen', {}, curLang) : t('popupSpecialTab', {}, curLang));
  refreshStats();
});

document.getElementById('btnFreezeInactive').addEventListener('click', async () => {
  const r = await chrome.runtime.sendMessage({ type: 'FREEZE_INACTIVE_WINDOWS' });
  showMsg(t('toastFreezeInactive', { s: r.saved || 0, w: r.windowsClosed || 0 }, curLang));
  refreshStats();
});

document.getElementById('btnDiscard').addEventListener('click', async () => {
  const r = await chrome.runtime.sendMessage({ type: 'DISCARD_INACTIVE' });
  showMsg(t('popupDiscardMsg', { n: r.discarded || 0 }, curLang));
  refreshStats();
});

document.getElementById('btnDedup').addEventListener('click', async () => {
  const r = await chrome.runtime.sendMessage({ type: 'DEDUP_TABS' });
  showMsg(t('toastDedup', { n: r.closed || 0 }, curLang));
  refreshStats();
});

document.getElementById('btnMergeWindows')?.addEventListener('click', async () => {
  const r = await chrome.runtime.sendMessage({ type: 'MERGE_ALL_WINDOWS' });
  const msg = r?.movedTabs
    ? t('toastMergeWin', { t: r.movedTabs, w: r.mergedWindows || 1 }, curLang)
    : t('toastMergeNone', {}, curLang);
  showMsg(msg);
  refreshStats();
});

document.getElementById('btnRestoreSelect')?.addEventListener('click', async () => {
  await chrome.runtime.sendMessage({ type: 'OPEN_BOARD', query: '?tab=ghost&select=1', selectMode: true });
  window.close();
});

let folderTimer = null;
let lastPopupFolders = [];

async function saveActiveTabToFolder(folderPath) {
  const clean = String(folderPath || '').trim() || 'Inbox';
  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  if (!tab || !tab.url || (!tab.url.startsWith('http://') && !tab.url.startsWith('https://'))) {
    showMsg(t('popupSpecialTab', {}, curLang));
    return;
  }
  const r = await chrome.runtime.sendMessage({
    type: 'SAVE_BOOKMARK_TO_FOLDER',
    url: tab.url,
    title: tab.title || '',
    folder: clean,
  });
  showMsg(r?.ok ? t('popupSavedTo', { folder: r.folder || clean }, curLang) : `❌ ${r?.error || 'Error'}`);
}

async function loadPopupFolders(q = '') {
  const box = document.getElementById('folderChips');
  if (!box) return;
  const resp = await chrome.runtime.sendMessage({ type: 'SEARCH_FOLDERS', q, limit: 12 }).catch(() => null);
  const found = Array.isArray(resp?.folders) ? resp.folders : [];
  lastPopupFolders = found;
  box.innerHTML = '';
  const qTrim = String(q || '').trim();
  const list = found.slice(0, 8).map((f) => ({ label: `📁 ${f.name}`, path: f.path, title: f.path }));
  if (qTrim && !list.some((x) => x.path.toLowerCase() === qTrim.toLowerCase())) {
    list.push({ label: `＋ ${qTrim}`, path: qTrim, title: qTrim });
  }
  for (const item of list) {
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.className = 'f-chip';
    btn.textContent = item.label;
    btn.title = item.title;
    btn.addEventListener('click', () => saveActiveTabToFolder(item.path));
    box.appendChild(btn);
  }
}

document.getElementById('folderQ')?.addEventListener('input', (e) => {
  clearTimeout(folderTimer);
  folderTimer = setTimeout(() => loadPopupFolders(e.target.value), 80);
});

document.getElementById('folderQ')?.addEventListener('keydown', (e) => {
  if (e.key === 'Enter') {
    e.preventDefault();
    const chosen = lastPopupFolders[0]?.path || e.target.value.trim();
    if (chosen) saveActiveTabToFolder(chosen);
  }
});

initPopupLang().then(() => {
  refreshStats();
  loadPopupFolders('');
});
