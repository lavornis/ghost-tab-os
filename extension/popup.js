import { getAllGhostTabs, getSettings, saveSettings } from './db.js';
import { applyI18nDOM, getLang, setLang, t } from './i18n.js';

let allGhosts = [];
let curLang = getLang();
let curSettings = null;

function showMsg(txt) {
  document.getElementById('msg').textContent = txt;
}

function clampMin(val, min, max, fallback) {
  const n = Math.round(Number(val));
  if (!Number.isFinite(n)) return fallback;
  return Math.min(max, Math.max(min, n));
}

function nextStepValue(cur, dir, min, max) {
  const step = dir > 0 ? (cur < 10 ? 1 : 5) : (cur <= 10 ? 1 : 5);
  return Math.min(max, Math.max(min, cur + dir * step));
}

function offloadModeShortLabel(mode) {
  if (mode === 'keep_active_tab') return t('offloadModeTabShort', {}, curLang);
  if (mode === 'keep_window_active_tabs_merge') return t('offloadModeMergeShort', {}, curLang);
  return t('offloadModeWinShort', {}, curLang);
}

function offloadModeDesc(mode) {
  if (mode === 'keep_active_tab') return t('offloadModeTabDesc', {}, curLang);
  if (mode === 'keep_window_active_tabs_merge') return t('offloadModeMergeDesc', {}, curLang);
  return t('offloadModeWinDesc', {}, curLang);
}

function renderAutoControls() {
  if (!curSettings) return;
  const s1On = !!curSettings.softDiscardEnabled;
  const s1Min = clampMin(curSettings.softDiscardMinutes, 2, 720, 15);
  const s2On = !!curSettings.autoFreezeEnabled;
  const s2Min = clampMin(curSettings.autoFreezeMinutes, 5, 1440, 45);
  const mode = curSettings.manualOffloadMode || 'keep_current_window';

  const b1 = document.getElementById('btnPopSleep');
  const i1 = document.getElementById('inpSleepMin');
  if (b1) {
    b1.textContent = s1On ? t('popOn', {}, curLang) : t('popOff', {}, curLang);
    b1.classList.toggle('is-on', s1On);
  }
  if (i1) i1.value = String(s1Min);

  const b2 = document.getElementById('btnPopOffload');
  const i2 = document.getElementById('inpOffloadMin');
  if (b2) {
    b2.textContent = s2On ? t('popOn', {}, curLang) : t('popOff', {}, curLang);
    b2.classList.toggle('is-on', s2On);
  }
  if (i2) i2.value = String(s2Min);

  const badge = document.getElementById('popOffloadModeBadge');
  if (badge) badge.textContent = offloadModeShortLabel(mode);
  const nowBtn = document.getElementById('btnOffloadNow');
  if (nowBtn) nowBtn.title = offloadModeDesc(mode);
  document.querySelectorAll('.mode-opt[data-offload-mode]').forEach((btn) => {
    btn.classList.toggle('active', btn.dataset.offloadMode === mode);
  });
}

async function patchAutoSetting(patch, stageKey) {
  curSettings = await saveSettings(patch);
  renderAutoControls();
  if (stageKey === 1) {
    const state = curSettings.softDiscardEnabled ? t('popOn', {}, curLang) : t('popOff', {}, curLang);
    showMsg(t('popUpdatedSleep', { state, min: curSettings.softDiscardMinutes }, curLang));
  } else if (stageKey === 2) {
    const state = curSettings.autoFreezeEnabled ? t('popOn', {}, curLang) : t('popOff', {}, curLang);
    showMsg(t('popUpdatedOffload', { state, min: curSettings.autoFreezeMinutes }, curLang));
  }
}

async function initPopupLang() {
  curSettings = await getSettings();
  curLang = getLang(curSettings.lang);
  if (curSettings.lang) setLang(curSettings.lang);
  applyI18nDOM(document, curLang);
  renderAutoControls();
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
  curSettings = await saveSettings({ lang: curLang });
  applyI18nDOM(document, curLang);
  renderAutoControls();
  refreshStats();
});

document.getElementById('btnPopSleep')?.addEventListener('click', () => {
  if (!curSettings) return;
  patchAutoSetting({ softDiscardEnabled: !curSettings.softDiscardEnabled }, 1);
});

document.getElementById('btnSleepMinus')?.addEventListener('click', () => {
  if (!curSettings) return;
  const cur = clampMin(curSettings.softDiscardMinutes, 2, 720, 15);
  patchAutoSetting({ softDiscardMinutes: nextStepValue(cur, -1, 2, 720) }, 1);
});

document.getElementById('btnSleepPlus')?.addEventListener('click', () => {
  if (!curSettings) return;
  const cur = clampMin(curSettings.softDiscardMinutes, 2, 720, 15);
  patchAutoSetting({ softDiscardMinutes: nextStepValue(cur, 1, 2, 720) }, 1);
});

document.getElementById('inpSleepMin')?.addEventListener('change', (e) => {
  const next = clampMin(e.target.value, 2, 720, 15);
  patchAutoSetting({ softDiscardMinutes: next }, 1);
});

document.getElementById('btnPopOffload')?.addEventListener('click', () => {
  if (!curSettings) return;
  patchAutoSetting({ autoFreezeEnabled: !curSettings.autoFreezeEnabled }, 2);
});

document.getElementById('btnOffloadMinus')?.addEventListener('click', () => {
  if (!curSettings) return;
  const cur = clampMin(curSettings.autoFreezeMinutes, 5, 1440, 45);
  patchAutoSetting({ autoFreezeMinutes: nextStepValue(cur, -1, 5, 1440) }, 2);
});

document.getElementById('btnOffloadPlus')?.addEventListener('click', () => {
  if (!curSettings) return;
  const cur = clampMin(curSettings.autoFreezeMinutes, 5, 1440, 45);
  patchAutoSetting({ autoFreezeMinutes: nextStepValue(cur, 1, 5, 1440) }, 2);
});

document.getElementById('inpOffloadMin')?.addEventListener('change', (e) => {
  const next = clampMin(e.target.value, 5, 1440, 45);
  patchAutoSetting({ autoFreezeMinutes: next }, 2);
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

document.querySelectorAll('.mode-opt[data-offload-mode]').forEach((btn) => {
  btn.addEventListener('click', async () => {
    const mode = btn.dataset.offloadMode || 'keep_current_window';
    curSettings = await saveSettings({ manualOffloadMode: mode });
    renderAutoControls();
    showMsg(t('toastOffloadModeSet', { mode: offloadModeShortLabel(mode) }, curLang));
  });
});

document.getElementById('btnOffloadNow')?.addEventListener('click', async () => {
  const btn = document.getElementById('btnOffloadNow');
  const mode = curSettings?.manualOffloadMode || 'keep_current_window';
  if (btn) btn.disabled = true;
  showMsg(t('offloadRunning', {}, curLang));
  try {
    const curWin = await chrome.windows.getCurrent().catch(() => null);
    const r = await chrome.runtime.sendMessage({
      type: 'MANUAL_OFFLOAD_NOW',
      mode,
      windowId: curWin?.id || 0
    });
    if (r?.busy) {
      showMsg(t('offloadBusy', {}, curLang));
      return;
    }
    const protSuffix = r?.skippedProtected > 0 ? t('offloadProtectedSuffix', { p: r.skippedProtected }, curLang) : '';
    if (r?.saved || r?.movedActiveTabs || r?.windowsClosed) {
      if (mode === 'keep_window_active_tabs_merge') {
        showMsg(t('toastOffloadMerged', { s: r.saved || 0, m: r.movedActiveTabs || 0 }, curLang) + protSuffix);
      } else {
        showMsg(t('toastOffloadDone', { s: r.saved || 0, w: r.windowsClosed || 0 }, curLang) + protSuffix);
      }
    } else {
      showMsg(t('toastOffloadNone', { mode: offloadModeShortLabel(mode) }, curLang) + protSuffix);
    }
    refreshStats();
  } finally {
    if (btn) btn.disabled = false;
  }
});

document.getElementById('btnFreezeCur').addEventListener('click', async () => {
  const r = await chrome.runtime.sendMessage({ type: 'FREEZE_CURRENT_TAB' });
  showMsg(r?.ok ? t('popupTabFrozen', {}, curLang) : t('popupSpecialTab', {}, curLang));
  refreshStats();
});

document.getElementById('btnSnapshotAll')?.addEventListener('click', async () => {
  const r = await chrome.runtime.sendMessage({ type: 'SNAPSHOT_ALL_WINDOWS' });
  showMsg(t('toastSnapAll', { s: r.saved || 0, w: r.windows || 0 }, curLang));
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
  await chrome.runtime.sendMessage({ type: 'OPEN_BOARD', query: '?tab=snapshots', selectMode: false });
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
  const list = found.slice(0, 6).map((f) => ({ label: `📁 ${f.name}`, path: f.path, title: f.path }));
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
