import {
  deleteGhostTab,
  deleteWorkspace,
  exportAsMarkdown,
  exportFullBackup,
  extractDomain,
  getAllGhostTabs,
  getAllLiveThumbsMap,
  getAllWorkspaces,
  getCrashSnapshots,
  getSettings,
  importFullBackup,
  makeId,
  putWorkspace,
  saveSettings,
  updateGhostTab
} from './db.js';

const params = new URLSearchParams(window.location.search);
if (params.get('mode') === 'sidepanel' || window.innerWidth < 680) {
  document.body.classList.add('sidepanel');
}

let settings = null;
let currentTab = params.get('tab') || 'ghost';
let filter = { tag: '', workspaceId: '' };
let ghosts = [];
let allLocalGhosts = [];
let workspaces = [];
let snapshots = [];
let liveTabs = [];
let liveThumbs = new Map();
let companionStatus = null;
let companionGhosts = [];
let companionSearchTimer = null;
let bgOpenMode = localStorage.getItem('gt_ext_bg_open') !== '0'; // default ON: focus stays in Side Panel / Board
const openedIds = new Set();
let currentVisibleGhosts = [];

async function probeCompanion() {
  if (!settings?.companionEnabled || !settings?.companionUrl) {
    companionStatus = null;
    companionGhosts = [];
    updateCompanionUI();
    return;
  }
  try {
    const base = settings.companionUrl.replace(/\/$/, '');
    const ctrl = new AbortController();
    setTimeout(() => ctrl.abort(), 1500);
    const r = await fetch(`${base}/api/bridge/status`, { signal: ctrl.signal });
    const d = await r.json();
    companionStatus = d?.ok ? d : null;
    if (companionStatus) {
      // Pull currently parked Companion Ghost-Tabs so the Side Panel mirrors the active vault
      const gr = await fetch(`${base}/api/search?kind=ghost_tab&limit=100`);
      const gd = await gr.json();
      companionGhosts = (gd.items || []).map((it) => ({
        id: `cmp_${it.id}`,
        numericId: Number(it.id),
        _companion: true,
        url: it.url,
        title: it.title,
        domain: it.domain,
        excerpt: it.excerpt || '',
        workspaceName: it.folder || it.domain,
        groupCount: Number(it.group_count || 1),
        groupType: it.group_type || '',
        groupKey: it.group_key || '',
        frozenAt: (it.frozen_at || it.created_at || 0) * 1000,
        screenshot: it.thumb ? `${base}/thumbs/${encodeURIComponent(it.thumb)}` : '',
        favIconUrl: it.domain ? `${base}/api/favicon?domain=${encodeURIComponent(it.domain)}` : '',
        tags: (it.tags || '').split(/\s+/).filter(Boolean),
        pinned: !!it.pinned
      }));
    } else {
      companionGhosts = [];
    }
  } catch {
    companionStatus = null;
    companionGhosts = [];
  }
  updateCompanionUI();
  renderSidebar();
  if (currentTab === 'ghost' && !document.getElementById('searchInput').value.trim()) {
    renderMain();
  }
}

function getMergedGhosts() {
  if (!companionGhosts.length) return ghosts;
  const seen = new Set(ghosts.map((g) => g.url));
  return [...ghosts, ...companionGhosts.filter((c) => !seen.has(c.url))].sort(
    (a, b) => (b.frozenAt || 0) - (a.frozenAt || 0)
  );
}

function updateCompanionUI() {
  const pill = document.getElementById('companionPill');
  const obsBtn = document.getElementById('btnObsidianSync');
  if (!pill) return;
  if (companionStatus) {
    pill.textContent = `🟢 Companion v${companionStatus.version} (${(companionStatus.bookmarks || 0).toLocaleString('de-DE')} BM)`;
    pill.className = 'pill';
    if (obsBtn) obsBtn.style.display = companionStatus.obsidian_vault ? 'inline-flex' : 'none';
  } else {
    pill.textContent = '⚪ Standalone (IndexedDB)';
    pill.className = 'pill warn';
    if (obsBtn) obsBtn.style.display = 'none';
  }
}

function toast(msg) {
  const el = document.getElementById('toast');
  el.textContent = msg;
  el.classList.add('show');
  setTimeout(() => el.classList.remove('show'), 3000);
}

function fmtTime(ms) {
  if (!ms) return '';
  const diff = (Date.now() - ms) / 1000;
  if (diff < 3600) return `vor ${Math.max(1, Math.round(diff / 60))} Min`;
  if (diff < 86400) return `vor ${Math.round(diff / 3600)} Std`;
  return new Date(ms).toLocaleDateString('de-DE', { day: '2-digit', month: '2-digit', year: '2-digit' });
}

function timeBucket(ms) {
  if (!ms) return 'Gespeichert';
  const today = new Date();
  today.setHours(0, 0, 0, 0);
  const d = new Date(ms);
  d.setHours(0, 0, 0, 0);
  const days = Math.round((today - d) / 86400000);
  if (days <= 0) return 'Heute';
  if (days === 1) return 'Gestern';
  if (days <= 7) return 'Diese Woche';
  return 'Älter';
}

function ytThumb(url) {
  try {
    const u = new URL(url);
    if (u.hostname.includes('youtu.be')) return `https://i.ytimg.com/vi/${u.pathname.slice(1).split('/')[0]}/mqdefault.jpg`;
    if (u.hostname.includes('youtube.com')) {
      const v = u.searchParams.get('v') || (u.pathname.match(/^\/(?:shorts|embed|live)\/([A-Za-z0-9_-]{11})/) || [])[1];
      if (v && v.length === 11) return `https://i.ytimg.com/vi/${v}/mqdefault.jpg`;
    }
  } catch {}
  return '';
}

function pastelFor(dom) {
  const pals = [['#eff6ff', '#e0ecff'], ['#ecfdf5', '#d1fae5'], ['#f5f3ff', '#ede9fe'], ['#fffbeb', '#fef3c7'], ['#f0f9ff', '#e0f2fe']];
  let h = 0;
  for (const ch of (dom || 'x')) h = (h * 31 + ch.charCodeAt(0)) & 0xffff;
  return pals[h % pals.length];
}

function applyThemeAndView() {
  document.documentElement.setAttribute('data-theme', settings.theme || 'light');
  document.getElementById('btnTheme').textContent = (settings.theme || 'light') === 'light' ? '🌙' : '☀️';
  document.getElementById('btnCards').classList.toggle('active', settings.viewMode !== 'list');
  document.getElementById('btnList').classList.toggle('active', settings.viewMode === 'list');
}

async function refreshAll() {
  let rawLocal = [];
  [settings, rawLocal, workspaces, snapshots, liveTabs, liveThumbs] = await Promise.all([
    getSettings(),
    getAllGhostTabs(),
    getAllWorkspaces(),
    getCrashSnapshots(),
    chrome.tabs.query({}),
    getAllLiveThumbsMap()
  ]);
  allLocalGhosts = rawLocal;
  // Active Side Panel / Ghost-Tabs view hides already-thawed tabs so nothing appears twice!
  ghosts = rawLocal.filter((g) => g.status !== 'thawed');
  applyThemeAndView();
  renderSidebar();
  renderMain();
  probeCompanion();
}

function renderSidebar() {
  const pill = document.getElementById('livePill');
  const disc = liveTabs.filter((t) => t.discarded).length;
  pill.textContent = disc ? `${liveTabs.length} Tabs (${disc} 💤)` : `${liveTabs.length} offene Tabs`;
  pill.className = 'pill' + (liveTabs.length > 35 ? ' warn' : '');

  document.getElementById('cnt-ghost').textContent = getMergedGhosts().length;
  document.getElementById('cnt-live').textContent = liveTabs.length;
  document.getElementById('cnt-ws').textContent = workspaces.length;
  document.getElementById('cnt-snaps').textContent = snapshots.length;

  document.querySelectorAll('.sb-item[data-tab]').forEach((el) => {
    el.classList.toggle('active', el.dataset.tab === currentTab && !filter.tag && !filter.workspaceId);
  });

  // Workspaces drop targets
  const wsBox = document.getElementById('sbWorkspaces');
  wsBox.innerHTML = '';
  for (const ws of workspaces.slice(0, 12)) {
    const cnt = ghosts.filter((g) => g.workspaceId === ws.id).length;
    const el = document.createElement('div');
    el.className = 'sb-item' + (filter.workspaceId === ws.id ? ' active' : '');
    el.innerHTML = `<div class="sb-left"><span>📁</span><span></span></div><span class="sb-cnt">${cnt}</span>`;
    el.querySelector('.sb-left span:last-child').textContent = ws.name;
    el.addEventListener('click', () => {
      currentTab = 'ghost';
      filter = { tag: '', workspaceId: ws.id };
      renderSidebar();
      renderMain();
    });
    // Drag & Drop support (drop a Ghost-Tab card onto any workspace!)
    el.addEventListener('dragover', (e) => { e.preventDefault(); el.classList.add('drop-over'); });
    el.addEventListener('dragleave', () => el.classList.remove('drop-over'));
    el.addEventListener('drop', async (e) => {
      e.preventDefault();
      el.classList.remove('drop-over');
      const tabId = e.dataTransfer.getData('text/plain');
      if (tabId) {
        await updateGhostTab(tabId, { workspaceId: ws.id, workspaceName: ws.name });
        toast(`Verschoben nach „${ws.name}“`);
        refreshAll();
      }
    });
    wsBox.appendChild(el);
  }

  // Tags
  const tagCounts = {};
  for (const g of ghosts) for (const t of (g.tags || [])) tagCounts[t] = (tagCounts[t] || 0) + 1;
  const tagBox = document.getElementById('sbTags');
  tagBox.innerHTML = '';
  for (const [tag, cnt] of Object.entries(tagCounts).sort((a, b) => b[1] - a[1]).slice(0, 10)) {
    const el = document.createElement('div');
    el.className = 'sb-item' + (filter.tag === tag ? ' active' : '');
    el.innerHTML = `<div class="sb-left"><span>#</span><span></span></div><span class="sb-cnt">${cnt}</span>`;
    el.querySelector('.sb-left span:last-child').textContent = tag;
    el.addEventListener('click', () => {
      currentTab = 'ghost';
      filter = { tag, workspaceId: '' };
      renderSidebar();
      renderMain();
    });
    tagBox.appendChild(el);
  }
}

function buildCardElement(item) {
  const shot = item.screenshot || ytThumb(item.url);
  const [c1, c2] = pastelFor(item.domain);

  if (settings.viewMode === 'list') {
    const row = document.createElement('div');
    row.className = 'l-row' + (openedIds.has(item.id) ? ' is-opened' : '');
    row.draggable = true;
    row.addEventListener('dragstart', (e) => e.dataTransfer.setData('text/plain', item.id));

    const thumb = document.createElement('div');
    thumb.className = 'l-thumb';
    if (shot) {
      const img = document.createElement('img');
      img.className = 'shot';
      img.src = shot;
      thumb.appendChild(img);
    } else if (item.favIconUrl) {
      const img = document.createElement('img');
      img.style.width = '22px';
      img.src = item.favIconUrl;
      thumb.appendChild(img);
    }

    const main = document.createElement('div');
    main.className = 'l-main';
    const ttl = document.createElement('div');
    ttl.className = 'l-title';
    ttl.textContent = (openedIds.has(item.id) ? '✓ ' : '') + (item.pinned ? '📌 ' : '') + (item.title || item.url);
    const sub = document.createElement('div');
    sub.className = 'l-sub';
    sub.textContent = `${item.domain} · ${fmtTime(item.frozenAt)}${item.notes ? ' · 📝 ' + item.notes : ''}`;
    main.append(ttl, sub);

    const acts = buildCardActions(item);
    row.append(thumb, main, acts);
    row.addEventListener('click', () => thawItemObj(item, bgOpenMode));
    return row;
  }

  const card = document.createElement('div');
  card.className = 'v-card' + (openedIds.has(item.id) ? ' is-opened' : '');
  card.draggable = true;
  card.addEventListener('dragstart', (e) => e.dataTransfer.setData('text/plain', item.id));

  const thumb = document.createElement('div');
  thumb.className = 'v-thumb';
  if (shot) {
    const img = document.createElement('img');
    img.className = 'shot';
    img.loading = 'lazy';
    img.src = shot;
    thumb.appendChild(img);

    const domBadge = document.createElement('span');
    domBadge.className = 'badge-dom';
    if (item.favIconUrl) {
      const f = document.createElement('img');
      f.src = item.favIconUrl;
      domBadge.appendChild(f);
    }
    const dt = document.createElement('span');
    dt.textContent = item.domain;
    domBadge.appendChild(dt);
    thumb.appendChild(domBadge);
  } else {
    const fb = document.createElement('div');
    fb.className = 'v-fallback';
    fb.style.setProperty('--fb1', c1);
    fb.style.setProperty('--fb2', c2);
    const fbh = document.createElement('div');
    fbh.className = 'v-fb-head';
    if (item.favIconUrl) {
      const f = document.createElement('img');
      f.src = item.favIconUrl;
      fbh.appendChild(f);
    }
    const ds = document.createElement('span');
    ds.textContent = item.domain;
    fbh.appendChild(ds);
    const fbt = document.createElement('div');
    fbt.className = 'v-fb-text';
    fbt.textContent = (item.excerpt || item.title || item.url).slice(0, 170);
    fb.append(fbh, fbt);
    thumb.appendChild(fb);
  }

  if (item.groupTitle) {
    const gb = document.createElement('span');
    gb.className = 'badge-group';
    gb.textContent = item.groupTitle;
    thumb.appendChild(gb);
  }
  const tb = document.createElement('span');
  tb.className = 'badge-time';
  tb.textContent = fmtTime(item.frozenAt);
  thumb.appendChild(tb);

  const body = document.createElement('div');
  body.className = 'v-body';
  const title = document.createElement('div');
  title.className = 'v-title';
  title.textContent = (item.pinned ? '📌 ' : '') + (item.title || item.url);
  title.title = item.title || item.url;
  body.appendChild(title);

  if (shot && item.excerpt) {
    const exc = document.createElement('div');
    exc.className = 'v-exc';
    exc.textContent = item.excerpt.slice(0, 130);
    body.appendChild(exc);
  }
  if (item.notes) {
    const nt = document.createElement('div');
    nt.className = 'v-note';
    nt.textContent = '📝 ' + item.notes;
    body.appendChild(nt);
  }

  const foot = document.createElement('div');
  foot.className = 'v-foot';
  const wsPill = document.createElement('span');
  wsPill.className = 'v-ws';
  wsPill.textContent = item.workspaceName || item.domain;
  foot.append(wsPill, buildCardActions(item));
  body.appendChild(foot);

  card.append(thumb, body);
  card.addEventListener('click', () => thawItemObj(item, bgOpenMode));
  return card;
}

function buildCardActions(item) {
  const acts = document.createElement('div');
  acts.className = 'v-acts';
  acts.addEventListener('click', (e) => e.stopPropagation());

  const bBg = document.createElement('button');
  bBg.className = 'sm primary';
  bBg.textContent = '+ Tab';
  bBg.title = 'Im Hintergrund öffnen & aus Seitenleiste entfernen';
  bBg.addEventListener('click', () => thawItemObj(item, true));

  const bFg = document.createElement('button');
  bFg.className = 'sm';
  bFg.textContent = '↗';
  bFg.title = 'Öffnen, sofort wechseln & aus Seitenleiste entfernen';
  bFg.addEventListener('click', () => thawItemObj(item, false));

  // Whole-constellation preview & restore button if tab belongs to a group
  const localGrpCnt = !item._companion && item.workspaceId
    ? allLocalGhosts.filter((g) => g.workspaceId === item.workspaceId).length
    : 0;
  const grpCount = item._companion ? Number(item.groupCount || 1) : localGrpCnt;
  if (grpCount >= 2) {
    const bGrp = document.createElement('button');
    bGrp.className = 'sm group-pill';
    bGrp.textContent = `🪟 ${grpCount}`;
    bGrp.title = `Ganze Tab-Gruppe (${grpCount} Tabs) als Browser-Konstellation ansehen & öffnen`;
    bGrp.addEventListener('click', () => openExtConstellation(item));
    acts.append(bGrp);
  }

  acts.append(bBg, bFg);

  if (!item._companion) {
    const bNote = document.createElement('button');
    bNote.className = 'sm';
    bNote.textContent = '📝';
    bNote.title = 'Notiz bearbeiten';
    bNote.addEventListener('click', async () => {
      const val = prompt('Notiz zu diesem Tab:', item.notes || '');
      if (val !== null) {
        await updateGhostTab(item.id, { notes: val.trim() });
        refreshAll();
      }
    });

    const bPin = document.createElement('button');
    bPin.className = 'sm';
    bPin.textContent = '📌';
    bPin.title = 'Anpinnen';
    bPin.addEventListener('click', async () => {
      await updateGhostTab(item.id, { pinned: !item.pinned });
      refreshAll();
    });

    const bDel = document.createElement('button');
    bDel.className = 'sm danger';
    bDel.textContent = '✕';
    bDel.title = 'Löschen';
    bDel.addEventListener('click', async () => {
      await deleteGhostTab(item.id);
      refreshAll();
    });

    acts.append(bNote, bPin, bDel);
  }
  return acts;
}

async function thawItemObj(item, background = bgOpenMode) {
  const isCmp = item._companion || String(item.id || '').startsWith('cmp_');
  if (isCmp) {
    await chrome.runtime.sendMessage({ type: 'OPEN_URL', url: item.url, background: !!background });
    // Mark as thawed in local Companion so it disappears cleanly from Side Panel & Board (no duplicates!)
    const numId = item.numericId || Number(String(item.id).replace(/^cmp_/, ''));
    if (companionStatus && numId && !item._isBookmark) {
      const base = settings.companionUrl.replace(/\/$/, '');
      fetch(`${base}/api/item-action`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ id: numId, action: 'thawed' })
      }).catch(() => {});
      companionGhosts = companionGhosts.filter((c) => c.id !== item.id);
    } else {
      openedIds.add(item.id);
    }
  } else {
    await chrome.runtime.sendMessage({ type: 'THAW_TAB', id: item.id, background: !!background, popFromGhost: true });
    // Immediately remove from active Side Panel list so there are zero duplicates!
    ghosts = ghosts.filter((g) => g.id !== item.id);
    const localRef = allLocalGhosts.find((g) => g.id === item.id);
    if (localRef) localRef.status = 'thawed';
  }
  toast(background ? `🧲 Geöffnet & aus Leiste entfernt: ${(item.title || item.domain).slice(0, 38)}` : '🔥 Geöffnet & aus Leiste entfernt!');
  renderSidebar();
  renderMain();
}

async function openExtConstellation(item) {
  let label = item.workspaceName || item.domain || 'Tab-Konstellation';
  let tabs = [];
  const isCmp = item._companion || String(item.id || '').startsWith('cmp_');
  const numId = item.numericId || Number(String(item.id).replace(/^cmp_/, ''));
  const base = (settings?.companionUrl || 'http://127.0.0.1:4884').replace(/\/$/, '');

  if (isCmp && companionStatus && numId) {
    try {
      const r = await fetch(`${base}/api/constellation?item_id=${numId}`);
      const d = await r.json();
      if (d?.ok && d.items?.length) {
        label = d.label || label;
        tabs = d.items.map((it) => ({
          id: `cmp_${it.id}`,
          numericId: Number(it.id),
          _companion: true,
          url: it.url,
          title: it.title,
          domain: it.domain,
          excerpt: it.excerpt || '',
          screenshot: it.thumb ? `${base}/thumbs/${encodeURIComponent(it.thumb)}` : ytThumb(it.url),
          favIconUrl: `${base}/api/favicon?domain=${encodeURIComponent(it.domain || '')}`,
          status: it.status
        }));
      }
    } catch {}
  } else if (item.workspaceId) {
    tabs = allLocalGhosts
      .filter((g) => g.workspaceId === item.workspaceId)
      .map((g) => ({ ...g, screenshot: g.screenshot || ytThumb(g.url) }));
  }
  if (!tabs.length) {
    toast('Keine weiteren Tabs in dieser Gruppe');
    return;
  }

  let ov = document.getElementById('extConOverlay');
  if (!ov) {
    ov = document.createElement('div');
    ov.id = 'extConOverlay';
    ov.className = 'ext-con-overlay';
    ov.addEventListener('click', (e) => { if (e.target === ov) ov.classList.remove('show'); });
    document.body.appendChild(ov);
  }
  let activeIdx = Math.max(0, tabs.findIndex((t) => t.id === item.id));

  const renderOv = () => {
    const cur = tabs[activeIdx] || tabs[0];
    ov.innerHTML = '';
    const box = document.createElement('div');
    box.className = 'ext-con-box';

    const head = document.createElement('div');
    head.className = 'ext-con-head';
    const titleEl = document.createElement('strong');
    titleEl.textContent = `🪟 ${label} (${tabs.length} Tabs)`;
    const closeBtn = document.createElement('button');
    closeBtn.className = 'sm';
    closeBtn.textContent = '✕';
    closeBtn.onclick = () => ov.classList.remove('show');
    head.append(titleEl, closeBtn);

    const strip = document.createElement('div');
    strip.className = 'ext-con-strip';
    tabs.forEach((t, idx) => {
      const pill = document.createElement('div');
      pill.className = 'ext-con-tab' + (idx === activeIdx ? ' active' : '') + (t.status === 'thawed' ? ' thawed' : '');
      if (t.favIconUrl) {
        const im = document.createElement('img');
        im.src = t.favIconUrl;
        pill.appendChild(im);
      }
      const sp = document.createElement('span');
      sp.textContent = t.title || t.domain;
      pill.appendChild(sp);
      pill.addEventListener('mouseenter', () => { activeIdx = idx; renderOv(); });
      pill.addEventListener('click', () => { activeIdx = idx; renderOv(); });
      strip.appendChild(pill);
    });

    const stage = document.createElement('div');
    stage.className = 'ext-con-stage';
    if (cur.screenshot) {
      const img = document.createElement('img');
      img.className = 'ext-con-shot';
      img.src = cur.screenshot;
      img.onclick = () => { thawItemObj(cur, bgOpenMode); cur.status = 'thawed'; renderOv(); };
      stage.appendChild(img);
    }
    const meta = document.createElement('div');
    meta.className = 'ext-con-meta';
    const mt = document.createElement('div');
    mt.style.fontWeight = '700';
    mt.textContent = `${activeIdx + 1}/${tabs.length} · ${cur.title || cur.url}`;
    const mu = document.createElement('div');
    mu.style.fontSize = '11px';
    mu.style.opacity = '0.72';
    mu.textContent = cur.url;
    meta.append(mt, mu);
    stage.appendChild(meta);

    const foot = document.createElement('div');
    foot.className = 'ext-con-foot';
    const bOne = document.createElement('button');
    bOne.className = 'sm';
    bOne.textContent = '+ Diesen Tab öffnen';
    bOne.onclick = async () => {
      await thawItemObj(cur, bgOpenMode);
      cur.status = 'thawed';
      renderOv();
    };
    const bAll = document.createElement('button');
    bAll.className = 'sm primary';
    bAll.textContent = `🪟 Alle ${tabs.length} als Fenster öffnen`;
    bAll.onclick = async () => {
      if (tabs.length > 15 && !confirm(`Alle ${tabs.length} Tabs gemeinsam in einem neuen Fenster öffnen?`)) return;
      await chrome.runtime.sendMessage({ type: 'OPEN_URLS_WINDOW', urls: tabs.map((t) => t.url), newWindow: true, background: false });
      for (const t of tabs) {
        if (t._companion && companionStatus && t.numericId) {
          fetch(`${base}/api/item-action`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ id: t.numericId, action: 'thawed' })
          }).catch(() => {});
          companionGhosts = companionGhosts.filter((c) => c.id !== t.id);
        } else if (!t._companion) {
          await updateGhostTab(t.id, { status: 'thawed', lastOpenedAt: Date.now() });
          ghosts = ghosts.filter((g) => g.id !== t.id);
        }
      }
      ov.classList.remove('show');
      toast(`🪟 Ganze Konstellation (${tabs.length} Tabs) wiederhergestellt!`);
      renderSidebar();
      renderMain();
    };
    foot.append(bOne, bAll);

    box.append(head, strip, stage, foot);
    ov.appendChild(box);
  };

  renderOv();
  ov.classList.add('show');
}

async function activateNextGhost() {
  const next = currentVisibleGhosts.find((it) => !openedIds.has(it.id));
  if (!next) {
    toast('✅ Alle sichtbaren Tabs wurden bereits aktiviert');
    return;
  }
  await thawItemObj(next, bgOpenMode);
}

function appendQueueControls(stageActions, list) {
  currentVisibleGhosts = list;
  const remaining = list.filter((it) => !openedIds.has(it.id)).length;

  const bMode = document.createElement('button');
  bMode.className = 'sm' + (bgOpenMode ? ' primary' : '');
  bMode.textContent = bgOpenMode ? '🧲 Hintergrund: AN' : '↗ Fokus-Sprung';
  bMode.title = 'Wenn AN, öffnen sich Tabs im Hintergrund und du bleibst in der Übersicht';
  bMode.addEventListener('click', () => {
    bgOpenMode = !bgOpenMode;
    localStorage.setItem('gt_ext_bg_open', bgOpenMode ? '1' : '0');
    renderMain();
  });

  const bNext = document.createElement('button');
  bNext.className = 'sm primary';
  bNext.textContent = `⏭ Nächster (${remaining})`;
  bNext.disabled = remaining === 0;
  bNext.addEventListener('click', activateNextGhost);

  stageActions.append(bMode, bNext);

  if (openedIds.size > 0) {
    const bRst = document.createElement('button');
    bRst.className = 'sm';
    bRst.textContent = `↺ ${openedIds.size} ✓`;
    bRst.title = 'Aktiviert-Markierungen zurücksetzen';
    bRst.addEventListener('click', () => { openedIds.clear(); renderMain(); });
    stageActions.appendChild(bRst);
  }
}

function renderMain() {
  const q = document.getElementById('searchInput').value.trim().toLowerCase();
  const stageActions = document.getElementById('stageActions');
  stageActions.innerHTML = '';
  const container = document.getElementById('content');
  container.innerHTML = '';

  if (q) {
    const t0 = performance.now();
    const hits = ghosts.filter((g) =>
      `${g.title} ${g.url} ${g.domain} ${g.excerpt} ${g.notes} ${g.workspaceName} ${(g.tags || []).join(' ')}`
        .toLowerCase()
        .includes(q)
    );
    document.getElementById('stageTitle').textContent = `🔍 Suche: „${q}“`;
    document.getElementById('stageSub').textContent = companionStatus
      ? `${hits.length} lokale Ghost-Tabs + Companion-SQLite-Vault (${companionStatus.bookmarks.toLocaleString('de-DE')} Bookmarks)`
      : `${hits.length} Treffer in deinem lokalen IndexedDB-Vault`;
    document.getElementById('searchMeta').textContent = `${hits.length} · ${(performance.now() - t0).toFixed(1)} ms`;
    renderItemsContainer(container, hits, false);

    // If Companion is connected, append ultra-fast SQLite-FTS5 hits (including 179k+ Bookmarks!)
    if (companionStatus) {
      clearTimeout(companionSearchTimer);
      companionSearchTimer = setTimeout(async () => {
        try {
          const base = settings.companionUrl.replace(/\/$/, '');
          const r = await fetch(`${base}/api/search?q=${encodeURIComponent(q)}&limit=36`);
          const data = await r.json();
          const seenUrls = new Set(hits.map((h) => h.url));
          const extra = (data.items || [])
            .filter((it) => !seenUrls.has(it.url))
            .map((it) => ({
              id: `cmp_${it.id}`,
              numericId: Number(it.id),
              url: it.url,
              title: it.title,
              domain: it.domain,
              screenshot: it.thumb ? `${base}/thumbs/${encodeURIComponent(it.thumb)}` : '',
              favIconUrl: `${base}/api/favicon?domain=${encodeURIComponent(it.domain || '')}`,
              excerpt: it.excerpt || '',
              notes: it.notes || '',
              workspaceName: it.folder || (it.kind === 'bookmark' ? 'Companion Bookmark' : 'Companion Vault'),
              groupCount: Number(it.group_count || 1),
              groupType: it.group_type || '',
              groupKey: it.group_key || '',
              _isBookmark: it.kind === 'bookmark',
              frozenAt: (it.frozen_at || it.created_at || 0) * 1000,
              _companion: true
            }));
          if (extra.length && document.getElementById('searchInput').value.trim().toLowerCase() === q) {
            const div = document.createElement('div');
            div.className = 'divider';
            div.textContent = `🟢 Companion Vault (Bookmarks & Archiv) · ${extra.length} in ${data.elapsed_ms} ms`;
            container.appendChild(div);
            const wrap = document.createElement('div');
            wrap.className = settings.viewMode === 'list' ? 'list-view' : 'cards-grid';
            for (const ex of extra) {
              wrap.appendChild(buildCardElement(ex));
            }
            container.appendChild(wrap);
          }
        } catch {}
      }, 90);
    }
    return;
  }
  document.getElementById('searchMeta').textContent = '';

  if (currentTab === 'ghost') {
    let list = getMergedGhosts();
    let sub = companionStatus
      ? 'Lokale + Companion-Ghost-Tabs · Klick sammelt im Hintergrund, ⏭ öffnet der Reihe nach'
      : 'Eingefrorene Seiten mit echten WebP-Vorschaubildern · 0 MB Browser-RAM';
    if (filter.tag) {
      list = list.filter((g) => (g.tags || []).includes(filter.tag));
      sub = `Thema #${filter.tag}`;
    } else if (filter.workspaceId) {
      const ws = workspaces.find((w) => w.id === filter.workspaceId);
      list = list.filter((g) => g.workspaceId === filter.workspaceId);
      sub = `Workspace: ${ws?.name || ''}`;
    }
    document.getElementById('stageTitle').textContent = '👻 Ghost-Tabs';
    document.getElementById('stageSub').textContent = sub;
    if (filter.tag || filter.workspaceId) {
      const rst = document.createElement('button');
      rst.textContent = '✕ Filter aufheben';
      rst.addEventListener('click', () => { filter = { tag: '', workspaceId: '' }; renderSidebar(); renderMain(); });
      stageActions.appendChild(rst);
    }
    appendQueueControls(stageActions, list);
    renderItemsContainer(container, list, true);
    return;
  }

  if (currentTab === 'live') {
    document.getElementById('stageTitle').textContent = '⚡ Live-Tabs';
    document.getElementById('stageSub').textContent = `${liveTabs.length} offene Tabs · Klick fokussiert, ❄️ friert mit Screenshot ein`;
    const grid = document.createElement('div');
    grid.className = 'win-grid';
    const byWin = new Map();
    for (const t of liveTabs) {
      if (!byWin.has(t.windowId)) byWin.set(t.windowId, []);
      byWin.get(t.windowId).push(t);
    }
    let idx = 0;
    for (const [wid, tabs] of byWin.entries()) {
      idx++;
      const card = document.createElement('div');
      card.className = 'win-card';
      const head = document.createElement('div');
      head.className = 'win-head';
      head.innerHTML = `<strong>Fenster ${idx} (${tabs.length} Tabs)</strong>`;
      const bFw = document.createElement('button');
      bFw.className = 'sm freeze';
      bFw.textContent = '❄️ Fenster einfrieren';
      bFw.addEventListener('click', async () => {
        await chrome.runtime.sendMessage({ type: 'FREEZE_WINDOW', windowId: wid, closeAfter: true });
        toast(`❄️ Fenster ${idx} eingefroren!`);
        refreshAll();
      });
      head.appendChild(bFw);
      card.appendChild(head);

      const lst = document.createElement('div');
      lst.className = 'win-list';
      for (const t of tabs) {
        const row = document.createElement('div');
        row.className = 'mini-tab' + (t.discarded ? ' discarded' : '');
        const cached = liveThumbs.get(t.id);
        if (cached?.screenshot) {
          const im = document.createElement('img');
          im.src = cached.screenshot;
          im.style.width = '40px';
          im.style.height = '23px';
          im.style.objectFit = 'cover';
          row.appendChild(im);
        } else if (t.favIconUrl) {
          const im = document.createElement('img');
          im.src = t.favIconUrl;
          row.appendChild(im);
        }
        const mt = document.createElement('span');
        mt.className = 'mt';
        mt.textContent = (t.discarded ? '💤 ' : '') + (t.title || t.url);
        const bf = document.createElement('button');
        bf.className = 'sm';
        bf.textContent = '❄️';
        bf.addEventListener('click', async (e) => {
          e.stopPropagation();
          await chrome.runtime.sendMessage({ type: 'FREEZE_TAB_ID', tabId: t.id, closeAfter: true });
          toast('❄️ Tab eingefroren!');
          refreshAll();
        });
        row.append(mt, bf);
        row.addEventListener('click', async () => {
          await chrome.windows.update(t.windowId, { focused: true });
          await chrome.tabs.update(t.id, { active: true });
        });
        lst.appendChild(row);
      }
      card.appendChild(lst);
      grid.appendChild(card);
    }
    container.appendChild(grid);
    return;
  }

  if (currentTab === 'workspaces') {
    document.getElementById('stageTitle').textContent = '📦 Workspaces & Context-Swap';
    document.getElementById('stageSub').textContent = 'Wechsle ganze Arbeitsfenster mit 1 Klick — inaktive Projekte verbrauchen 0 MB RAM';
    if (!workspaces.length) {
      container.innerHTML = '<div class="empty">Noch keine Workspaces. Friere ein Fenster ein oder klicke links auf „＋ Neuer Workspace“.</div>';
      return;
    }
    const grid = document.createElement('div');
    grid.className = 'win-grid';
    for (const ws of workspaces) {
      const items = ghosts.filter((g) => g.workspaceId === ws.id);
      const card = document.createElement('div');
      card.className = 'win-card';
      const head = document.createElement('div');
      head.className = 'win-head';
      head.innerHTML = `<div><strong>📦 ${ws.name.replace(/</g, '&lt;')}</strong><div style="font-size:11.5px;color:var(--muted)">${items.length} Tabs · ${fmtTime(ws.createdAt)}</div></div>`;
      const acts = document.createElement('div');
      acts.style.display = 'flex';
      acts.style.gap = '6px';
      acts.style.flexWrap = 'wrap';

      const bSwap = document.createElement('button');
      bSwap.className = 'sm primary';
      bSwap.textContent = '🔄 Context-Swap';
      bSwap.addEventListener('click', async () => {
        const r = await chrome.runtime.sendMessage({ type: 'CONTEXT_SWAP', workspaceId: ws.id, freezeCurrent: true });
        toast(`🔄 ${r.opened || 0} Tabs inkl. Tab-Gruppen geöffnet!`);
        refreshAll();
      });
      const bOpen = document.createElement('button');
      bOpen.className = 'sm';
      bOpen.textContent = '🔥 Neues Fenster';
      bOpen.addEventListener('click', async () => {
        const r = await chrome.runtime.sendMessage({ type: 'CONTEXT_SWAP', workspaceId: ws.id, freezeCurrent: false });
        toast(`🔥 ${r.opened || 0} Tabs geöffnet!`);
      });
      const bView = document.createElement('button');
      bView.className = 'sm';
      bView.textContent = '👁 Karten';
      bView.addEventListener('click', () => {
        currentTab = 'ghost';
        filter = { tag: '', workspaceId: ws.id };
        renderSidebar();
        renderMain();
      });
      const bDel = document.createElement('button');
      bDel.className = 'sm danger';
      bDel.textContent = '✕';
      bDel.addEventListener('click', async () => {
        await deleteWorkspace(ws.id);
        refreshAll();
      });
      acts.append(bSwap, bOpen, bView, bDel);
      card.append(head, acts);
      grid.appendChild(card);
    }
    container.appendChild(grid);
    return;
  }

  if (currentTab === 'snapshots') {
    document.getElementById('stageTitle').textContent = '🛡 Auto Crash-Recovery';
    document.getElementById('stageSub').textContent = 'Automatische Sicherheits-Snapshots aller Fenster alle 10 Minuten';
    if (!snapshots.length) {
      container.innerHTML = '<div class="empty">Der erste automatische Snapshot wird in wenigen Minuten angelegt.</div>';
      return;
    }
    const grid = document.createElement('div');
    grid.className = 'win-grid';
    for (const s of snapshots) {
      const card = document.createElement('div');
      card.className = 'win-card';
      card.innerHTML = `<div class="win-head"><div><strong>🛡 ${new Date(s.createdAt).toLocaleString('de-DE')}</strong><div style="font-size:12px;color:var(--muted)">${s.windowCount} Fenster · ${s.tabCount} Tabs</div></div></div>`;
      const bRest = document.createElement('button');
      bRest.className = 'sm primary';
      bRest.textContent = '♻️ Alle Fenster wiederherstellen';
      bRest.addEventListener('click', async () => {
        const r = await chrome.runtime.sendMessage({ type: 'RESTORE_SNAPSHOT', snapshot: s });
        toast(`♻️ ${r.opened || 0} Tabs wiederhergestellt!`);
      });
      card.appendChild(bRest);
      grid.appendChild(card);
    }
    container.appendChild(grid);
    return;
  }

  if (currentTab === 'settings') {
    document.getElementById('stageTitle').textContent = '⚙️ Einstellungen & Backup';
    document.getElementById('stageSub').textContent = '2-Stufen-RAM-Schutz · 100 % lokal gespeichert';
    const box = document.createElement('div');
    box.className = 'settings-box';
    box.innerHTML = `
      <label class="row-check"><input type="checkbox" id="sDiscard" ${settings.softDiscardEnabled ? 'checked' : ''} /> <strong>Stufe 1: Auto Soft-Sleep</strong> (natives chrome.tabs.discard — 0 MB RAM, Tab bleibt sichtbar)</label>
      <div><label>Stufe 1 nach Minuten</label><input type="number" id="sDiscardMin" min="2" max="720" value="${settings.softDiscardMinutes}" /></div>
      <label class="row-check"><input type="checkbox" id="sFreeze" ${settings.autoFreezeEnabled ? 'checked' : ''} /> <strong>Stufe 2: Auto Ghost-Freeze</strong> (Screenshot speichern + Tab in IndexedDB verschieben)</label>
      <div><label>Stufe 2 nach Minuten</label><input type="number" id="sFreezeMin" min="5" max="1440" value="${settings.autoFreezeMinutes}" /></div>
      <label class="row-check"><input type="checkbox" id="sShots" ${settings.captureScreenshots ? 'checked' : ''} /> Echte Seiten-Vorschaubilder (WebP, ~15 KB/Tab) aufnehmen</label>
      <label class="row-check"><input type="checkbox" id="sPin" ${settings.keepPinned ? 'checked' : ''} /> Angepinnte Tabs schützen</label>
      <label class="row-check"><input type="checkbox" id="sAud" ${settings.keepAudible ? 'checked' : ''} /> Tabs mit Audio/Video schützen</label>
      <div><label>Whitelist-Domains (eine pro Zeile)</label><textarea id="sWl" rows="5">${(settings.whitelistDomains || []).join('\n')}</textarea></div>
      <div style="display:flex;gap:8px;flex-wrap:wrap">
        <button id="sSave" class="primary">💾 Speichern</button>
        <button id="sExpJson">⬇️ JSON-Backup exportieren</button>
        <button id="sExpMd">📝 Als Obsidian Markdown exportieren</button>
        <button id="sImpJson">⬆️ JSON-Backup importieren</button>
      </div>
    `;
    container.appendChild(box);

    box.querySelector('#sSave').addEventListener('click', async () => {
      await saveSettings({
        softDiscardEnabled: box.querySelector('#sDiscard').checked,
        softDiscardMinutes: Math.max(2, Number(box.querySelector('#sDiscardMin').value) || 15),
        autoFreezeEnabled: box.querySelector('#sFreeze').checked,
        autoFreezeMinutes: Math.max(5, Number(box.querySelector('#sFreezeMin').value) || 45),
        captureScreenshots: box.querySelector('#sShots').checked,
        keepPinned: box.querySelector('#sPin').checked,
        keepAudible: box.querySelector('#sAud').checked,
        whitelistDomains: box.querySelector('#sWl').value.split('\n').map((s) => s.trim()).filter(Boolean)
      });
      toast('💾 Einstellungen gespeichert!');
      refreshAll();
    });

    box.querySelector('#sExpJson').addEventListener('click', async () => {
      const data = await exportFullBackup();
      downloadFile(`ghost-tab-os-backup-${Date.now()}.json`, JSON.stringify(data, null, 2), 'application/json');
    });

    box.querySelector('#sExpMd').addEventListener('click', async () => {
      const md = exportAsMarkdown(ghosts);
      downloadFile(`ghost-tabs-${new Date().toISOString().slice(0, 10)}.md`, md, 'text/markdown');
    });

    box.querySelector('#sImpJson').addEventListener('click', () => document.getElementById('importFile').click());
  }
}

function renderItemsContainer(container, items, groupByTime) {
  if (!items.length) {
    container.innerHTML = '<div class="empty">Noch keine Ghost-Tabs hier. Klicke oben auf „❄️ Inaktive einfrieren“ oder drücke ⌥⇧F auf einem beliebigen Tab!</div>';
    return;
  }
  const wrapCls = settings.viewMode === 'list' ? 'list-view' : 'cards-grid';
  if (!groupByTime) {
    const wrap = document.createElement('div');
    wrap.className = wrapCls;
    for (const it of items) wrap.appendChild(buildCardElement(it));
    container.appendChild(wrap);
    return;
  }
  const order = ['Heute', 'Gestern', 'Diese Woche', 'Älter', 'Gespeichert'];
  const groups = {};
  for (const it of items) {
    const b = timeBucket(it.frozenAt);
    (groups[b] ||= []).push(it);
  }
  for (const b of order) {
    if (!groups[b]?.length) continue;
    const div = document.createElement('div');
    div.className = 'divider';
    div.textContent = `${b} · ${groups[b].length}`;
    container.appendChild(div);
    const wrap = document.createElement('div');
    wrap.className = wrapCls;
    for (const it of groups[b]) wrap.appendChild(buildCardElement(it));
    container.appendChild(wrap);
  }
}

function downloadFile(filename, content, mime) {
  const blob = new Blob([content], { type: mime });
  const a = document.createElement('a');
  a.href = URL.createObjectURL(blob);
  a.download = filename;
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 5000);
}

// --- Static UI Listeners ---

document.getElementById('brandHome').addEventListener('click', () => {
  currentTab = 'ghost';
  filter = { tag: '', workspaceId: '' };
  renderSidebar();
  renderMain();
});

document.querySelectorAll('.sb-item[data-tab], #spNav button[data-tab]').forEach((el) => {
  el.addEventListener('click', () => {
    currentTab = el.dataset.tab;
    filter = { tag: '', workspaceId: '' };
    renderSidebar();
    renderMain();
  });
});

document.getElementById('btnTheme').addEventListener('click', async () => {
  settings = await saveSettings({ theme: settings.theme === 'light' ? 'dark' : 'light' });
  applyThemeAndView();
});

document.getElementById('btnCards').addEventListener('click', async () => {
  settings = await saveSettings({ viewMode: 'cards' });
  applyThemeAndView();
  renderMain();
});

document.getElementById('btnList').addEventListener('click', async () => {
  settings = await saveSettings({ viewMode: 'list' });
  applyThemeAndView();
  renderMain();
});

document.getElementById('btnFreezeInactive').addEventListener('click', async () => {
  if (!confirm('Alle inaktiven Fenster jetzt einfrieren & schließen?')) return;
  const r = await chrome.runtime.sendMessage({ type: 'FREEZE_INACTIVE_WINDOWS' });
  toast(`❄️ ${r.saved || 0} Tabs aus ${r.windowsClosed || 0} Fenstern eingefroren!`);
  refreshAll();
});

document.getElementById('btnObsidianSync')?.addEventListener('click', async () => {
  if (!companionStatus) return;
  toast('📝 Schreibe Obsidian-Digest...');
  try {
    const r = await fetch(`${settings.companionUrl.replace(/\/$/, '')}/api/bridge/obsidian-sync`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ days: 14 })
    });
    const d = await r.json();
    toast(d.ok ? `✅ ${d.tabs_exported} Tabs nach Obsidian exportiert!` : `Fehler: ${d.error}`);
  } catch (e) {
    toast('Companion nicht erreichbar');
  }
});

document.getElementById('btnSnapshotAll').addEventListener('click', async () => {
  const r = await chrome.runtime.sendMessage({ type: 'SNAPSHOT_ALL_WINDOWS' });
  toast(`📸 ${r.saved || 0} Tabs aus ${r.windows || 0} Fenstern gesichert!`);
  refreshAll();
});

document.getElementById('btnDiscard').addEventListener('click', async () => {
  const r = await chrome.runtime.sendMessage({ type: 'DISCARD_INACTIVE' });
  toast(`💤 ${r.discarded || 0} Tabs schlafen gelegt!`);
  refreshAll();
});

document.getElementById('btnDedup').addEventListener('click', async () => {
  const r = await chrome.runtime.sendMessage({ type: 'DEDUP_TABS' });
  toast(`🧹 ${r.closed || 0} doppelte Tabs geschlossen!`);
  refreshAll();
});

document.getElementById('btnNewWs').addEventListener('click', async () => {
  const name = prompt('Name für neuen Workspace (z. B. „Projekt X“, „Urlaub“, „Research“):');
  if (name && name.trim()) {
    await putWorkspace({ id: makeId('ws'), name: name.trim(), tabCount: 0, createdAt: Date.now() });
    toast(`📁 Workspace „${name.trim()}“ erstellt`);
    refreshAll();
  }
});

document.getElementById('searchInput').addEventListener('input', () => renderMain());

document.getElementById('importFile').addEventListener('change', async (e) => {
  const f = e.target.files?.[0];
  if (!f) return;
  try {
    const parsed = JSON.parse(await f.text());
    const res = await importFullBackup(parsed);
    toast(`⬆️ ${res.tabs} Tabs & ${res.workspaces} Workspaces importiert!`);
    refreshAll();
  } catch (err) {
    toast('Import-Fehler: ' + err.message);
  }
});

document.addEventListener('keydown', (e) => {
  if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'k') {
    e.preventDefault();
    document.getElementById('searchInput').focus();
  }
});

if (params.get('q')) {
  document.getElementById('searchInput').value = params.get('q');
}

refreshAll();
