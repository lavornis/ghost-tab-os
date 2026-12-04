import { getAllGhostTabs } from './db.js';

let allGhosts = [];

function showMsg(txt) {
  document.getElementById('msg').textContent = txt;
}

async function refreshStats() {
  const [live, ghosts] = await Promise.all([chrome.tabs.query({}), getAllGhostTabs()]);
  allGhosts = ghosts;
  const discarded = live.filter((t) => t.discarded).length;
  document.getElementById('liveCount').textContent = String(live.length);
  document.getElementById('discardCount').textContent = discarded ? `Offen (${discarded} schlafen)` : 'Offene Tabs';
  document.getElementById('ghostCount').textContent = String(ghosts.length);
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
    empty.textContent = 'Keine Ghost-Tabs gefunden.';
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
      await chrome.runtime.sendMessage({ type: 'THAW_TAB', id: h.id });
      window.close();
    });
    box.appendChild(row);
  }
}

document.getElementById('q').addEventListener('input', (e) => renderSearch(e.target.value));

document.getElementById('btnBoard').addEventListener('click', async () => {
  await chrome.runtime.sendMessage({ type: 'OPEN_BOARD' });
  window.close();
});

document.getElementById('btnSidePanel').addEventListener('click', async () => {
  try {
    const win = await chrome.windows.getCurrent();
    if (chrome.sidePanel?.open) await chrome.sidePanel.open({ windowId: win.id });
    window.close();
  } catch (e) {
    showMsg('Side Panel nicht unterstützt');
  }
});

document.getElementById('btnFreezeCur').addEventListener('click', async () => {
  const r = await chrome.runtime.sendMessage({ type: 'FREEZE_CURRENT_TAB' });
  showMsg(r?.ok ? '❄️ Tab mit Screenshot eingefroren!' : 'Spezial-Tab kann nicht eingefroren werden');
  refreshStats();
});

document.getElementById('btnFreezeInactive').addEventListener('click', async () => {
  const r = await chrome.runtime.sendMessage({ type: 'FREEZE_INACTIVE_WINDOWS' });
  showMsg(`🧊 ${r.saved || 0} Tabs aus ${r.windowsClosed || 0} Fenstern eingefroren!`);
  refreshStats();
});

document.getElementById('btnDiscard').addEventListener('click', async () => {
  const r = await chrome.runtime.sendMessage({ type: 'DISCARD_INACTIVE' });
  showMsg(`💤 ${r.discarded || 0} Tabs in 0-MB-Schlaf versetzt!`);
  refreshStats();
});

document.getElementById('btnDedup').addEventListener('click', async () => {
  const r = await chrome.runtime.sendMessage({ type: 'DEDUP_TABS' });
  showMsg(`🧹 ${r.closed || 0} doppelte Tabs geschlossen!`);
  refreshStats();
});

refreshStats();
