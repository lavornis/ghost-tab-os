import {
  applyI18nDOM,
  fmtTimeLocalized,
  getLang,
  setLang,
  t,
  timeBucketLocalized
} from './i18n.js';
import {
  deleteCrashSnapshot,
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
  saveCrashSnapshot,
  saveSettings,
  updateCrashSnapshot,
  updateGhostTab
} from './db.js';

const params = new URLSearchParams(window.location.search);
if (params.get('mode') === 'sidepanel' || window.innerWidth < 680) {
  document.body.classList.add('sidepanel');
} else if (chrome.tabs?.getCurrent) {
  chrome.tabs.getCurrent().then((tab) => {
    if (!tab) document.body.classList.add('sidepanel');
  }).catch(() => {});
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
let selectMode = params.get('select') === '1';
const selectedIds = new Set();
let lastSelectedId = '';
let popAfterBatchRestore = true;
let sbSelectedSessionId = '';
const sbSelectedLinkKeys = new Set();
let sbLastLinkKey = '';
let sbFilterQ = '';
let sbCurrentSession = null;
let sbViewMode = localStorage.getItem('gt_sb_view') === 'cards' ? 'cards' : 'list';
let sbRangeFilter = '';
let sbShowAddUrls = false;
let sbAddUrlsDraft = '';
let sbAddNameDraft = '';
let domStatsRange = '24h';
let domStatsSort = 'desc';
let domStatsQuery = '';
let domExpandedDomain = '';
let domFilterTimer = null;

const TWO_LEVEL_SUFFIXES = new Set([
  'co.uk', 'org.uk', 'ac.uk', 'gov.uk', 'me.uk', 'net.uk',
  'com.au', 'net.au', 'org.au', 'edu.au', 'gov.au',
  'co.jp', 'ne.jp', 'or.jp', 'ac.jp', 'go.jp',
  'com.br', 'org.br', 'net.br', 'gov.br',
  'co.nz', 'org.nz', 'net.nz',
  'com.cn', 'net.cn', 'org.cn',
  'co.in', 'org.in', 'net.in',
  'com.tr', 'org.tr', 'gen.tr',
  'com.mx', 'org.mx', 'com.tw', 'org.tw',
  'co.kr', 'or.kr', 'com.sg', 'com.hk', 'co.za', 'com.ar',
  'co.il', 'com.ua', 'com.pl', 'co.at', 'or.at', 'gv.at', 'ac.at'
]);

function extractBaseDomain(rawUrl) {
  if (!rawUrl) return { base: '', host: '' };
  const low = rawUrl.trim().toLowerCase();
  if (
    !low.startsWith('http://') && !low.startsWith('https://')
  ) return { base: '', host: '' };
  try {
    const u = new URL(rawUrl.trim());
    let host = (u.hostname || '').toLowerCase().replace(/\.$/, '');
    if (!host) return { base: '', host: '' };
    if ((host === '127.0.0.1' || host === 'localhost') && u.port === '4884') return { base: '', host: '' };
    if (host.startsWith('www.') && host.length > 4) host = host.slice(4);
    if (host === 'localhost' || /^\d{1,3}(\.\d{1,3}){3}$/.test(host)) return { base: host, host };
    const parts = host.split('.').filter(Boolean);
    if (parts.length <= 2) return { base: host, host };
    const lastTwo = `${parts[parts.length - 2]}.${parts[parts.length - 1]}`;
    const base = (TWO_LEVEL_SUFFIXES.has(lastTwo) && parts.length >= 3)
      ? `${parts[parts.length - 3]}.${lastTwo}`
      : lastTwo;
    return { base, host };
  } catch {
    return { base: '', host: '' };
  }
}

function domRangeBounds(rangeKey) {
  const now = Date.now();
  if (rangeKey === '1h') return now - 3600 * 1000;
  if (rangeKey === 'day') {
    const d = new Date();
    d.setHours(0, 0, 0, 0);
    return d.getTime();
  }
  if (rangeKey === 'week') return now - 7 * 86400 * 1000;
  if (rangeKey === 'month') return now - 30 * 86400 * 1000;
  if (rangeKey === 'quarter') return now - 90 * 86400 * 1000;
  if (rangeKey === 'year') return now - 365 * 86400 * 1000;
  return now - 24 * 3600 * 1000;
}

async function computeExtensionDomainStats(rangeKey, sort, query) {
  const startMs = domRangeBounds(rangeKey);
  const nowMs = Date.now();
  const histItems = await chrome.history.search({ text: '', startTime: startMs, endTime: nowMs, maxResults: 1500 });
  const agg = new Map();
  let totalVisits = 0;
  const BATCH = 25;

  for (let i = 0; i < histItems.length; i += BATCH) {
    const chunk = histItems.slice(i, i + BATCH);
    const visitsLists = await Promise.all(
      chunk.map((it) => chrome.history.getVisits({ url: it.url }).catch(() => []))
    );
    chunk.forEach((it, idx) => {
      const { base, host } = extractBaseDomain(it.url);
      if (!base) return;
      const inWin = (visitsLists[idx] || []).filter((v) => (v.visitTime || 0) >= startMs && (v.visitTime || 0) <= nowMs);
      const cnt = inWin.length || ((it.lastVisitTime || 0) >= startMs ? Math.max(1, it.visitCount || 1) : 0);
      if (!cnt) return;
      const maxTs = inWin.reduce((m, v) => Math.max(m, v.visitTime || 0), it.lastVisitTime || 0);
      totalVisits += cnt;
      let rec = agg.get(base);
      if (!rec) {
        rec = { domain: base, visits: 0, urls: new Set(), hosts: new Set(), last_visit: 0 };
        agg.set(base, rec);
      }
      rec.visits += cnt;
      rec.urls.add(it.url);
      rec.hosts.add(host);
      const lvSec = Math.floor(maxTs / 1000);
      if (lvSec > rec.last_visit) rec.last_visit = lvSec;
    });
  }

  const qLow = (query || '').trim().toLowerCase();
  const items = [];
  for (const rec of agg.values()) {
    const hosts = [...rec.hosts].sort((a, b) => (a === rec.domain ? -1 : b === rec.domain ? 1 : a.length - b.length));
    if (qLow && !rec.domain.includes(qLow) && !hosts.some((h) => h.includes(qLow))) continue;
    items.push({
      domain: rec.domain,
      visits: rec.visits,
      unique_urls: rec.urls.size,
      subdomains: rec.hosts.size,
      sample_hosts: hosts.slice(0, 4),
      share_pct: totalVisits > 0 ? Math.round((rec.visits / totalVisits) * 1000) / 10 : 0,
      last_visit: rec.last_visit
    });
  }
  items.sort((a, b) => sort === 'asc' ? (a.visits - b.visits || a.domain.localeCompare(b.domain)) : (b.visits - a.visits || b.last_visit - a.last_visit));
  return { ok: true, total_visits: totalVisits, total_domains: items.length, items: items.slice(0, 200) };
}

async function computeExtensionDomainUrls(domain, rangeKey) {
  const startMs = domRangeBounds(rangeKey);
  const nowMs = Date.now();
  const histItems = await chrome.history.search({ text: domain, startTime: startMs, endTime: nowMs, maxResults: 300 });
  const rows = [];
  for (const it of histItems) {
    const { base } = extractBaseDomain(it.url);
    if (base !== domain) continue;
    const vs = await chrome.history.getVisits({ url: it.url }).catch(() => []);
    const cnt = vs.filter((v) => (v.visitTime || 0) >= startMs && (v.visitTime || 0) <= nowMs).length;
    if (!cnt) continue;
    rows.push({ url: it.url, title: it.title || it.url, visits: cnt, last_visit: Math.floor((it.lastVisitTime || 0) / 1000) });
  }
  rows.sort((a, b) => b.visits - a.visits || b.last_visit - a.last_visit);
  return rows.slice(0, 25);
}

const EXT_DOM_RANGES = [
  ['1h', '1h', '1h'],
  ['24h', '24h', '24h'],
  ['day', 'Heute', 'Today'],
  ['week', 'Woche', 'Week'],
  ['month', 'Monat', 'Month'],
  ['quarter', 'Quartal', 'Quarter'],
  ['year', 'Jahr', 'Year'],
];

async function renderAnalyticsView(container, lang, rowsOnly = false) {
  document.getElementById('stageTitle').textContent = t('domTitle', {}, lang);
  document.getElementById('stageSub').textContent = t('domSub', {}, lang);

  const useComp = !!(companionStatus && settings?.companionUrl);
  if (!useComp) {
    const hasPerm = await chrome.permissions?.contains?.({ permissions: ['history'] }).catch(() => !!chrome.history);
    if (!hasPerm || !chrome.history) {
      container.innerHTML = '';
      const box = document.createElement('div');
      box.className = 'dom-perm-box';
      const h = document.createElement('strong');
      h.textContent = t('domPermTitle', {}, lang);
      const p = document.createElement('div');
      p.style.cssText = 'font-size:12.5px;color:var(--muted);line-height:1.45';
      p.textContent = t('domPermDesc', {}, lang);
      const btn = document.createElement('button');
      btn.className = 'primary';
      btn.textContent = t('domPermBtn', {}, lang);
      btn.addEventListener('click', async () => {
        const granted = await chrome.permissions.request({ permissions: ['history'] }).catch(() => false);
        if (granted) renderAnalyticsView(container, lang, false);
      });
      box.append(h, p, btn);
      container.appendChild(box);
      return;
    }
  }

  let listEl = document.getElementById('extDomList');
  let sumEl = document.getElementById('extDomSummary');
  if (!rowsOnly || !listEl) {
    container.innerHTML = '';
    const tb = document.createElement('div');
    tb.className = 'dom-toolbar';
    const pills = document.createElement('div');
    pills.className = 'dom-pills';
    for (const [k, de, en] of EXT_DOM_RANGES) {
      const b = document.createElement('button');
      b.className = 'dom-pill' + (domStatsRange === k ? ' active' : '');
      b.textContent = lang === 'de' ? de : en;
      b.addEventListener('click', () => {
        domStatsRange = k;
        domExpandedDomain = '';
        renderAnalyticsView(container, lang, false);
      });
      pills.appendChild(b);
    }
    const ctrls = document.createElement('div');
    ctrls.className = 'dom-controls';
    const inp = document.createElement('input');
    inp.className = 'dom-filter';
    inp.type = 'search';
    inp.placeholder = t('domFilterPh', {}, lang);
    inp.value = domStatsQuery;
    inp.addEventListener('input', () => {
      domStatsQuery = inp.value;
      if (domFilterTimer) clearTimeout(domFilterTimer);
      domFilterTimer = setTimeout(() => renderAnalyticsView(container, lang, true), 140);
    });
    const sortBtn = document.createElement('button');
    sortBtn.className = 'sm';
    sortBtn.textContent = domStatsSort === 'asc' ? t('domSortAsc', {}, lang) : t('domSortDesc', {}, lang);
    sortBtn.addEventListener('click', () => {
      domStatsSort = domStatsSort === 'desc' ? 'asc' : 'desc';
      renderAnalyticsView(container, lang, false);
    });
    ctrls.append(inp, sortBtn);
    tb.append(pills, ctrls);

    sumEl = document.createElement('div');
    sumEl.className = 'dom-summary';
    sumEl.id = 'extDomSummary';
    listEl = document.createElement('div');
    listEl.className = 'dom-list';
    listEl.id = 'extDomList';
    listEl.innerHTML = '<div class="empty">Lade…</div>';
    container.append(tb, sumEl, listEl);
  }

  let data;
  if (useComp) {
    const base = settings.companionUrl.replace(/\/$/, '');
    const qs = new URLSearchParams({ range: domStatsRange, sort: domStatsSort, q: domStatsQuery, limit: '200' });
    const r = await fetch(`${base}/api/domain-stats?${qs.toString()}`);
    data = await r.json();
  } else {
    data = await computeExtensionDomainStats(domStatsRange, domStatsSort, domStatsQuery);
  }

  if (!document.getElementById('extDomList')) return;
  const items = data.items || [];
  const srcLabel = useComp ? t('domSrcComp', {}, lang) : t('domSrcHist', {}, lang);
  sumEl.textContent = `${(data.total_visits || 0).toLocaleString(lang === 'de' ? 'de-DE' : 'en-US')} ${lang === 'de' ? 'Aufrufe' : 'visits'} · ${(data.total_domains || 0).toLocaleString(lang === 'de' ? 'de-DE' : 'en-US')} ${lang === 'de' ? 'Basis-Domains' : 'base domains'} · ${srcLabel}`;

  listEl.innerHTML = '';
  if (!items.length) {
    const emp = document.createElement('div');
    emp.className = 'empty';
    emp.textContent = t('domEmpty', {}, lang);
    listEl.appendChild(emp);
    return;
  }

  const maxV = Math.max(...items.map((x) => x.visits), 1);
  items.forEach((it, idx) => {
    const wrap = document.createElement('div');
    wrap.className = 'dom-item';

    const row = document.createElement('div');
    row.className = 'dom-row';
    const rank = document.createElement('span');
    rank.className = 'dom-rank';
    rank.textContent = `#${idx + 1}`;
    const fav = document.createElement('img');
    fav.className = 'dom-fav';
    fav.src = useComp ? `${settings.companionUrl.replace(/\/$/, '')}/api/favicon?domain=${encodeURIComponent(it.domain)}` : `https://www.google.com/s2/favicons?sz=32&domain=${encodeURIComponent(it.domain)}`;
    fav.addEventListener('error', () => { fav.style.display = 'none'; });

    const main = document.createElement('div');
    main.className = 'dom-main';
    const dName = document.createElement('div');
    dName.className = 'dom-name';
    dName.textContent = it.domain;
    const dMeta = document.createElement('div');
    dMeta.className = 'dom-submeta';
    dMeta.textContent = `${it.unique_urls} ${lang === 'de' ? 'Seiten' : 'pages'} · ${(it.sample_hosts || []).join(', ')}`;
    main.append(dName, dMeta);

    const barWrap = document.createElement('div');
    barWrap.className = 'dom-bar-wrap';
    const bar = document.createElement('div');
    bar.className = 'dom-bar';
    bar.style.width = `${Math.max(2, Math.round((it.visits / maxV) * 100))}%`;
    barWrap.appendChild(bar);

    const metrics = document.createElement('div');
    metrics.className = 'dom-metrics';
    const cnt = document.createElement('span');
    cnt.className = 'dom-cnt';
    cnt.textContent = `${it.visits.toLocaleString(lang === 'de' ? 'de-DE' : 'en-US')}×`;
    const share = document.createElement('span');
    share.className = 'dom-share';
    share.textContent = `${it.share_pct}%`;
    metrics.append(cnt, share);

    row.append(rank, fav, main, barWrap, metrics);
    row.addEventListener('click', () => {
      domExpandedDomain = domExpandedDomain === it.domain ? '' : it.domain;
      renderAnalyticsView(container, lang, true);
    });
    wrap.appendChild(row);

    if (domExpandedDomain === it.domain) {
      const drill = document.createElement('div');
      drill.className = 'dom-drill';
      drill.textContent = lang === 'de' ? 'Lade Detail-URLs…' : 'Loading URLs…';
      wrap.appendChild(drill);
      (async () => {
        let urows = [];
        if (useComp) {
          const base = settings.companionUrl.replace(/\/$/, '');
          const ur = await fetch(`${base}/api/domain-stats/urls?${new URLSearchParams({ domain: it.domain, range: domStatsRange, limit: '25' }).toString()}`);
          urows = (await ur.json()).items || [];
        } else {
          urows = await computeExtensionDomainUrls(it.domain, domStatsRange);
        }
        drill.innerHTML = '';
        if (!urows.length) {
          drill.textContent = t('domEmpty', {}, lang);
          return;
        }
        for (const u of urows) {
          const dr = document.createElement('div');
          dr.className = 'dom-drill-row';
          dr.title = u.url;
          const dt = document.createElement('div');
          dt.className = 'dom-drill-title';
          dt.textContent = u.title || u.url;
          const dc = document.createElement('span');
          dc.className = 'dom-cnt';
          dc.textContent = `${u.visits}×`;
          dr.append(dt, dc);
          dr.addEventListener('click', () => chrome.tabs.create({ url: u.url }));
          drill.appendChild(dr);
        }
      })();
    }

    listEl.appendChild(wrap);
  });
}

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
      const gr = await fetch(`${base}/api/search?kind=ghost_tab&limit=400`);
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
  const byUrl = new Map(companionGhosts.map((c) => [c.url, c]));
  const enriched = ghosts.map((g) => {
    const cmp = byUrl.get(g.url);
    if (!cmp) return g;
    return {
      ...g,
      screenshot: g.screenshot || cmp.screenshot || '',
      excerpt: g.excerpt || cmp.excerpt || '',
      favIconUrl: g.favIconUrl || cmp.favIconUrl || '',
      groupCount: Math.max(Number(g.groupCount || 1), Number(cmp.groupCount || 1))
    };
  });
  const seen = new Set(enriched.map((g) => g.url));
  return [...enriched, ...companionGhosts.filter((c) => !seen.has(c.url))].sort(
    (a, b) => (b.frozenAt || 0) - (a.frozenAt || 0)
  );
}

function updateCompanionUI() {
  const pill = document.getElementById('companionPill');
  const obsBtn = document.getElementById('btnObsidianSync');
  const bfBtn = document.getElementById('btnBackfillThumbs');
  if (!pill) return;
  const lang = getLang(settings?.lang);
  if (companionStatus) {
    const bm = (companionStatus.bookmarks || 0).toLocaleString(lang === 'de' ? 'de-DE' : 'en-US');
    pill.textContent = t('companionTitle', { v: companionStatus.version, bm }, lang);
    pill.className = 'pill';
    if (obsBtn) obsBtn.style.display = companionStatus.obsidian_vault ? 'inline-flex' : 'none';
    if (bfBtn) bfBtn.style.display = 'inline-flex';
  } else {
    pill.textContent = t('standalone', {}, lang);
    pill.className = 'pill warn';
    if (obsBtn) obsBtn.style.display = 'none';
    if (bfBtn) bfBtn.style.display = 'none';
  }
}

function toast(msg) {
  const el = document.getElementById('toast');
  el.textContent = msg;
  el.classList.add('show');
  setTimeout(() => el.classList.remove('show'), 3000);
}

function fmtTime(ms) {
  return fmtTimeLocalized(ms, settings?.lang);
}

function timeBucket(ms) {
  return timeBucketLocalized(ms, settings?.lang);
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
  if (settings.lang) setLang(settings.lang);
  applyI18nDOM(document, getLang(settings.lang));
  applyThemeAndView();
  renderSidebar();
  renderMain();
  probeCompanion();
}

function updateAutoFreezeBtn() {
  const sLang = getLang(settings?.lang);
  const sleepBtn = document.getElementById('btnAutoSleep');
  if (sleepBtn && settings) {
    const sOn = !!settings.softDiscardEnabled;
    const sMin = Number(settings.softDiscardMinutes) || 15;
    sleepBtn.textContent = sOn ? t('autoSleepOn', { min: sMin }, sLang) : t('autoSleepOff', {}, sLang);
    sleepBtn.classList.toggle('is-on', sOn);
  }
  const btn = document.getElementById('btnAutoFreeze');
  if (!btn || !settings) return;
  const on = !!settings.autoFreezeEnabled;
  const min = Number(settings.autoFreezeMinutes) || 45;
  btn.textContent = on ? t('autoFreezeOn', { min }, sLang) : t('autoFreezeOff', {}, sLang);
  btn.classList.toggle('is-on', on);
}

function renderSidebar() {
  const lang = getLang(settings?.lang);
  const pill = document.getElementById('livePill');
  const disc = liveTabs.filter((tb) => tb.discarded).length;
  pill.textContent = disc ? t('liveTabsPill', { n: liveTabs.length, d: disc }, lang) : t('openTabsPill', { n: liveTabs.length }, lang);
  pill.className = 'pill' + (liveTabs.length > 35 ? ' warn' : '');

  document.getElementById('cnt-ghost').textContent = getMergedGhosts().length;
  document.getElementById('cnt-live').textContent = liveTabs.length;
  document.getElementById('cnt-ws').textContent = workspaces.length;
  document.getElementById('cnt-snaps').textContent = snapshots.length;

  document.querySelectorAll('.sb-item[data-tab]').forEach((el) => {
    el.classList.toggle('active', el.dataset.tab === currentTab && !filter.tag && !filter.workspaceId);
  });
  updateAutoFreezeBtn();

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
        toast(t('movedToWs', { name: ws.name }, settings?.lang));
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

const GENERIC_WS_NAMES = new Set(['', 'Geparkt', 'Schnell-Freeze', 'Companion Vault', 'Companion Bookmark']);

function constellationKeyFor(item) {
  if (item?.workspaceId) return `ws:${item.workspaceId}`;
  if (item?.groupKey) return `grp:${item.groupKey}`;
  const wn = String(item?.workspaceName || '').trim();
  if (wn && !GENERIC_WS_NAMES.has(wn) && wn !== item?.domain) return `wname:${wn}`;
  return 'single';
}

function getConstellationPeers(item) {
  const all = getMergedGhosts();
  if (!item._companion && item.workspaceId) {
    return all.filter((g) => !g._companion && g.workspaceId === item.workspaceId);
  }
  if (item.groupKey) {
    return all.filter((g) => g.groupKey === item.groupKey);
  }
  if (item.workspaceName && !GENERIC_WS_NAMES.has(item.workspaceName)) {
    return all.filter((g) => g.workspaceName === item.workspaceName);
  }
  return [item];
}

function buildWindowSpecsFromItems(items) {
  const groups = new Map();
  for (const it of items || []) {
    const key = constellationKeyFor(it);
    if (!groups.has(key)) groups.set(key, []);
    groups.get(key).push(it);
  }
  const windows = [];
  let totalTabs = 0;
  for (const grp of groups.values()) {
    const activeIdx = grp.findIndex((it) => it.wasActive);
    windows.push({
      tabs: grp.map((it) => ({
        url: it.url,
        title: it.title || it.url,
        pinned: !!it.pinned,
        groupTitle: it.groupTitle || '',
        groupColor: it.groupColor || '',
        wasActive: !!it.wasActive
      })),
      activeIndex: activeIdx >= 0 ? activeIdx : 0
    });
    totalTabs += grp.length;
  }
  return { windows, totalTabs, windowCount: windows.length };
}

function toggleItemSelection(item, shiftKey = false) {
  if (shiftKey && lastSelectedId && currentVisibleGhosts.length) {
    const a = currentVisibleGhosts.findIndex((x) => x.id === lastSelectedId);
    const b = currentVisibleGhosts.findIndex((x) => x.id === item.id);
    if (a >= 0 && b >= 0) {
      const [lo, hi] = a <= b ? [a, b] : [b, a];
      const turnOn = !selectedIds.has(item.id);
      for (let i = lo; i <= hi; i++) {
        if (turnOn) selectedIds.add(currentVisibleGhosts[i].id);
        else selectedIds.delete(currentVisibleGhosts[i].id);
      }
      lastSelectedId = item.id;
      renderMain();
      return;
    }
  }
  if (selectedIds.has(item.id)) selectedIds.delete(item.id);
  else selectedIds.add(item.id);
  lastSelectedId = item.id;
  renderMain();
}

function toggleConstellationSelection(item) {
  const lang = getLang(settings?.lang);
  const peers = getConstellationPeers(item);
  if (!peers.length) return;
  const allSelected = peers.every((p) => selectedIds.has(p.id));
  for (const p of peers) {
    if (allSelected) selectedIds.delete(p.id);
    else selectedIds.add(p.id);
  }
  toast(t(allSelected ? 'toastGrpUnselected' : 'toastGrpSelected', { n: peers.length }, lang));
  renderMain();
}

async function restoreSelectedItems(items, { sleepInactive = true, popFromGhost = true } = {}) {
  const lang = getLang(settings?.lang);
  if (!items.length) return;
  const { windows, totalTabs, windowCount } = buildWindowSpecsFromItems(items);
  if (!sleepInactive && totalTabs > 20 && !confirm(t('confirmBatchFull', { n: totalTabs, w: windowCount }, lang))) return;
  if (sleepInactive && totalTabs > 80 && !confirm(t('confirmBatchSleep', { n: totalTabs, w: windowCount }, lang))) return;

  const res = await chrome.runtime.sendMessage({
    type: 'RESTORE_WINDOW_BATCH',
    windows,
    sleepInactive: !!sleepInactive,
    focusLast: true
  });
  if (!res?.ok) {
    toast(`❌ ${res?.error || 'Restore failed'}`);
    return;
  }

  if (popFromGhost) {
    const openedSet = new Set(Array.isArray(res.openedUrls) ? res.openedUrls : []);
    const base = (settings?.companionUrl || 'http://127.0.0.1:4884').replace(/\/$/, '');
    for (const tb of items) {
      if (openedSet.size > 0 && !openedSet.has(tb.url)) continue;
      const isCmp = tb._companion || String(tb.id || '').startsWith('cmp_');
      if (isCmp) {
        const numId = tb.numericId || Number(String(tb.id).replace(/^cmp_/, ''));
        if (companionStatus && numId && !tb._isBookmark) {
          fetch(`${base}/api/item-action`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ id: numId, action: 'thawed' })
          }).catch(() => {});
          companionGhosts = companionGhosts.filter((c) => c.id !== tb.id);
        }
      } else {
        await updateGhostTab(tb.id, { status: 'thawed', lastOpenedAt: Date.now() });
        ghosts = ghosts.filter((g) => g.id !== tb.id);
        const localRef = allLocalGhosts.find((g) => g.id === tb.id);
        if (localRef) localRef.status = 'thawed';
      }
    }
  }

  selectedIds.clear();
  lastSelectedId = '';
  toast(
    sleepInactive
      ? t('toastBatchRestoredSleep', { t: res.openedTabs || 0, w: res.openedWindows || 1, s: res.sleptTabs || 0 }, lang)
      : t('toastBatchRestoredFull', { t: res.openedTabs || 0, w: res.openedWindows || 1 }, lang)
  );
  renderSidebar();
  renderMain();
}

function renderBatchBar(container, visibleList, lang) {
  const allById = new Map(getMergedGhosts().map((g) => [g.id, g]));
  for (const it of visibleList || []) {
    if (!allById.has(it.id)) allById.set(it.id, it);
  }
  const picked = [];
  for (const id of selectedIds) {
    const it = allById.get(id);
    if (it) picked.push(it);
    else selectedIds.delete(id);
  }
  const { totalTabs, windowCount } = buildWindowSpecsFromItems(picked);

  const bar = document.createElement('div');
  bar.className = 'batch-bar';

  const left = document.createElement('div');
  left.className = 'batch-left';
  const meta = document.createElement('span');
  meta.className = 'batch-meta';
  meta.textContent = picked.length
    ? t('batchCount', { t: totalTabs, w: windowCount }, lang)
    : t('batchEmpty', {}, lang);

  const bVis = document.createElement('button');
  bVis.className = 'sm';
  bVis.textContent = t('btnSelectVisible', {}, lang);
  bVis.addEventListener('click', () => {
    for (const it of visibleList || []) selectedIds.add(it.id);
    renderMain();
  });

  const bClr = document.createElement('button');
  bClr.className = 'sm';
  bClr.textContent = t('btnClearSelect', {}, lang);
  bClr.disabled = picked.length === 0;
  bClr.addEventListener('click', () => {
    selectedIds.clear();
    lastSelectedId = '';
    renderMain();
  });

  const lblPop = document.createElement('label');
  lblPop.className = 'batch-chk';
  const chkPop = document.createElement('input');
  chkPop.type = 'checkbox';
  chkPop.checked = popAfterBatchRestore;
  chkPop.addEventListener('change', () => { popAfterBatchRestore = chkPop.checked; });
  const popTxt = document.createElement('span');
  popTxt.textContent = t('batchPopLabel', {}, lang);
  lblPop.append(chkPop, popTxt);

  left.append(meta, bVis, bClr, lblPop);

  const acts = document.createElement('div');
  acts.className = 'batch-acts';

  const bSleep = document.createElement('button');
  bSleep.className = 'sm primary';
  bSleep.textContent = t('btnRestoreSleep', {}, lang);
  bSleep.disabled = picked.length === 0;
  bSleep.addEventListener('click', () => restoreSelectedItems(picked, { sleepInactive: true, popFromGhost: popAfterBatchRestore }));

  const bFull = document.createElement('button');
  bFull.className = 'sm';
  bFull.textContent = t('btnRestoreFull', {}, lang);
  bFull.disabled = picked.length === 0;
  bFull.addEventListener('click', () => restoreSelectedItems(picked, { sleepInactive: false, popFromGhost: popAfterBatchRestore }));

  const bClose = document.createElement('button');
  bClose.className = 'sm';
  bClose.textContent = '✕';
  bClose.title = t('btnSelectModeExit', {}, lang);
  bClose.addEventListener('click', () => {
    selectMode = false;
    selectedIds.clear();
    lastSelectedId = '';
    renderMain();
  });

  acts.append(bSleep, bFull, bClose);
  bar.append(left, acts);
  container.appendChild(bar);
}

function buildCardElement(item) {
  const shot = item.screenshot || ytThumb(item.url);
  const [c1, c2] = pastelFor(item.domain);
  const isSel = selectedIds.has(item.id);

  if (settings.viewMode === 'list') {
    const row = document.createElement('div');
    row.className = 'l-row' + (openedIds.has(item.id) ? ' is-opened' : '') + (selectMode ? ' select-mode' : '') + (isSel ? ' is-selected' : '');
    row.draggable = !selectMode;
    row.addEventListener('dragstart', (e) => e.dataTransfer.setData('text/plain', item.id));

    if (selectMode) {
      const chk = document.createElement('span');
      chk.className = 'sel-chk';
      chk.textContent = '✓';
      row.appendChild(chk);
    }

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
    row.addEventListener('click', (e) => {
      if (selectMode) toggleItemSelection(item, e.shiftKey);
      else thawItemObj(item, bgOpenMode);
    });
    return row;
  }

  const card = document.createElement('div');
  card.className = 'v-card' + (openedIds.has(item.id) ? ' is-opened' : '') + (selectMode ? ' select-mode' : '') + (isSel ? ' is-selected' : '');
  card.draggable = !selectMode;
  card.addEventListener('dragstart', (e) => e.dataTransfer.setData('text/plain', item.id));

  const thumb = document.createElement('div');
  thumb.className = 'v-thumb';
  if (selectMode) {
    const chk = document.createElement('span');
    chk.className = 'sel-chk';
    chk.textContent = '✓';
    thumb.appendChild(chk);
  }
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
  card.addEventListener('click', (e) => {
    if (selectMode) toggleItemSelection(item, e.shiftKey);
    else thawItemObj(item, bgOpenMode);
  });
  return card;
}

function buildCardActions(item) {
  const lang = getLang(settings?.lang);
  const acts = document.createElement('div');
  acts.className = 'v-acts';
  acts.addEventListener('click', (e) => e.stopPropagation());

  const bBg = document.createElement('button');
  bBg.className = 'sm primary';
  bBg.textContent = t('btnAddTab', {}, lang);
  bBg.title = t('btnAddTabTitle', {}, lang);
  bBg.addEventListener('click', () => thawItemObj(item, true));

  const bFg = document.createElement('button');
  bFg.className = 'sm';
  bFg.textContent = '↗';
  bFg.title = t('btnJumpTitle', {}, lang);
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
    bGrp.title = selectMode
      ? t('btnGroupSelectTitle', { n: grpCount }, lang)
      : t('btnGroupTitle', { n: grpCount }, lang);
    bGrp.addEventListener('click', () => {
      if (selectMode) toggleConstellationSelection(item);
      else openExtConstellation(item);
    });
    acts.append(bGrp);
  }

  acts.append(bBg, bFg);

  if (!item._companion) {
    const bNote = document.createElement('button');
    bNote.className = 'sm';
    bNote.textContent = '📝';
    bNote.title = t('btnNoteTitle', {}, lang);
    bNote.addEventListener('click', async () => {
      const val = prompt(t('notePrompt', {}, lang), item.notes || '');
      if (val !== null) {
        await updateGhostTab(item.id, { notes: val.trim() });
        refreshAll();
      }
    });

    const bPin = document.createElement('button');
    bPin.className = 'sm';
    bPin.textContent = '📌';
    bPin.title = t('btnPinTitle', {}, lang);
    bPin.addEventListener('click', async () => {
      await updateGhostTab(item.id, { pinned: !item.pinned });
      refreshAll();
    });

    const bDel = document.createElement('button');
    bDel.className = 'sm danger';
    bDel.textContent = '✕';
    bDel.title = t('btnDeleteTitle', {}, lang);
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
  const lang = getLang(settings?.lang);
  toast(background ? t('toastThawedBg', { name: (item.title || item.domain).slice(0, 38) }, lang) : t('toastThawedFg', {}, lang));
  renderSidebar();
  renderMain();
}

async function openExtConstellation(item) {
  const lang = getLang(settings?.lang);
  let label = item.workspaceName || item.domain || 'Tab Constellation';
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
    toast(t('toastNoMoreGroup', {}, lang));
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
    bOne.textContent = t('btnOpenThisTab', {}, lang);
    bOne.onclick = async () => {
      await thawItemObj(cur, bgOpenMode);
      cur.status = 'thawed';
      renderOv();
    };
    const restoreConstellation = async (sleepInactive) => {
      if (!sleepInactive && tabs.length > 15 && !confirm(t('confirmOpenAllWin', { n: tabs.length }, lang))) return;
      const r = await chrome.runtime.sendMessage({
        type: 'OPEN_URLS_WINDOW',
        tabs: tabs.map((tb) => ({
          url: tb.url,
          title: tb.title || tb.url,
          pinned: !!tb.pinned,
          groupTitle: tb.groupTitle || '',
          groupColor: tb.groupColor || ''
        })),
        activeIndex: activeIdx,
        newWindow: true,
        sleepInactive: !!sleepInactive,
        background: false
      });
      for (const tb of tabs) {
        if (tb._companion && companionStatus && tb.numericId) {
          fetch(`${base}/api/item-action`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ id: tb.numericId, action: 'thawed' })
          }).catch(() => {});
          companionGhosts = companionGhosts.filter((c) => c.id !== tb.id);
        } else if (!tb._companion) {
          await updateGhostTab(tb.id, { status: 'thawed', lastOpenedAt: Date.now() });
          ghosts = ghosts.filter((g) => g.id !== tb.id);
        }
      }
      ov.classList.remove('show');
      toast(
        sleepInactive
          ? t('toastConRestoredSleep', { t: r?.opened || tabs.length, s: r?.slept ?? Math.max(0, tabs.length - 1) }, lang)
          : t('toastConRestored', { n: r?.opened || tabs.length }, lang)
      );
      renderSidebar();
      renderMain();
    };
    const bAllSleep = document.createElement('button');
    bAllSleep.className = 'sm primary';
    bAllSleep.textContent = t('btnConOpenSleep', { n: tabs.length }, lang);
    bAllSleep.onclick = () => restoreConstellation(true);
    const bAllFull = document.createElement('button');
    bAllFull.className = 'sm';
    bAllFull.textContent = t('btnConOpenFull', { n: tabs.length }, lang);
    bAllFull.onclick = () => restoreConstellation(false);
    foot.append(bOne, bAllSleep, bAllFull);

    box.append(head, strip, stage, foot);
    ov.appendChild(box);
  };

  renderOv();
  ov.classList.add('show');
}

async function activateNextGhost() {
  const lang = getLang(settings?.lang);
  const next = currentVisibleGhosts.find((it) => !openedIds.has(it.id));
  if (!next) {
    toast(t('toastAllActivated', {}, lang));
    return;
  }
  await thawItemObj(next, bgOpenMode);
}

function appendQueueControls(stageActions, list) {
  const lang = getLang(settings?.lang);
  currentVisibleGhosts = list;
  const remaining = list.filter((it) => !openedIds.has(it.id)).length;

  const bMode = document.createElement('button');
  bMode.className = 'sm' + (bgOpenMode ? ' primary' : '');
  bMode.textContent = bgOpenMode ? t('btnBgOn', {}, lang) : t('btnBgOff', {}, lang);
  bMode.title = t('btnBgTitle', {}, lang);
  bMode.addEventListener('click', () => {
    bgOpenMode = !bgOpenMode;
    localStorage.setItem('gt_ext_bg_open', bgOpenMode ? '1' : '0');
    renderMain();
  });

  const bNext = document.createElement('button');
  bNext.className = 'sm primary';
  bNext.textContent = t('btnNext', { n: remaining }, lang);
  bNext.disabled = remaining === 0;
  bNext.addEventListener('click', activateNextGhost);

  const bSelect = document.createElement('button');
  bSelect.id = 'btnSelectMode';
  bSelect.className = 'sm' + (selectMode ? ' primary' : '');
  bSelect.textContent = selectMode ? t('btnSelectModeExit', {}, lang) : t('btnSelectMode', {}, lang);
  bSelect.addEventListener('click', () => {
    selectMode = !selectMode;
    if (!selectMode) {
      selectedIds.clear();
      lastSelectedId = '';
    }
    renderMain();
  });

  const bAllOpen = document.createElement('button');
  bAllOpen.className = 'sm';
  bAllOpen.textContent = t('btnOpenAllSelect', {}, lang);
  bAllOpen.disabled = list.length === 0;
  bAllOpen.addEventListener('click', () => {
    selectMode = true;
    for (const it of list) selectedIds.add(it.id);
    renderMain();
  });

  stageActions.append(bSelect, bAllOpen, bMode, bNext);

  if (openedIds.size > 0) {
    const bRst = document.createElement('button');
    bRst.className = 'sm';
    bRst.textContent = `↺ ${openedIds.size} ✓`;
    bRst.title = t('btnResetMarksTitle', {}, lang);
    bRst.addEventListener('click', () => { openedIds.clear(); renderMain(); });
    stageActions.appendChild(bRst);
  }
}

function extractDraggedLink(ev) {
  const dt = ev.dataTransfer;
  if (!dt) return { url: '', title: '' };
  const html = dt.getData('text/html') || '';
  if (html) {
    try {
      const doc = new DOMParser().parseFromString(html, 'text/html');
      const a = doc.querySelector('a[href]');
      if (a && a.href && /^https?:\/\//i.test(a.href)) {
        return { url: a.href, title: (a.textContent || '').trim() };
      }
    } catch {}
  }
  const uri = (dt.getData('text/uri-list') || '').split(/\r?\n/).find((l) => l && !l.startsWith('#') && /^https?:\/\//i.test(l.trim()));
  if (uri) return { url: uri.trim(), title: (dt.getData('text/plain') || '').trim() };
  const txt = (dt.getData('text/plain') || '').trim();
  const m = txt.match(/https?:\/\/[^\s"'<>]+/i);
  return { url: m ? m[0] : '', title: '' };
}

function attachFolderDropHandlers(el, folderPath, lang) {
  el.addEventListener('dragover', (e) => {
    e.preventDefault();
    el.classList.add('drag-over');
  });
  el.addEventListener('dragleave', () => {
    el.classList.remove('drag-over');
  });
  el.addEventListener('drop', async (e) => {
    e.preventDefault();
    el.classList.remove('drag-over');
    const { url, title } = extractDraggedLink(e);
    if (!url) return;
    const res = await chrome.runtime.sendMessage({
      type: 'SAVE_BOOKMARK_TO_FOLDER',
      url,
      title,
      folder: folderPath,
    });
    if (res && res.ok) {
      toast(t('foldersSavedToast', { folder: res.folder || folderPath }, lang));
    }
  });
}

let folderFilterQ = '';
let folderSearchTimer = null;

async function renderFoldersView(container, stageActions, lang) {
  document.getElementById('stageTitle').textContent = t('foldersTitle', {}, lang);
  document.getElementById('stageSub').textContent = t('foldersSub', {}, lang);

  const setupBtn = document.createElement('button');
  setupBtn.textContent = t('foldersSetupDrop', {}, lang);
  setupBtn.addEventListener('click', async () => {
    const r = await chrome.runtime.sendMessage({ type: 'SETUP_DROP_FOLDERS' });
    if (r?.ok) {
      toast(t('foldersDropCreated', { n: r.created || 0, total: r.totalSubfolders || 0 }, lang));
    } else {
      toast(`❌ ${r?.error || 'Error'}`);
    }
  });
  stageActions.appendChild(setupBtn);

  const toolbar = document.createElement('div');
  toolbar.className = 'folder-toolbar';

  const hint = document.createElement('div');
  hint.className = 'folder-drop-hint';
  hint.textContent = t('foldersDropHint', {}, lang);
  toolbar.appendChild(hint);

  const inp = document.createElement('input');
  inp.type = 'search';
  inp.className = 'folder-search-inp';
  inp.placeholder = t('foldersSearchPh', {}, lang);
  inp.value = folderFilterQ;
  toolbar.appendChild(inp);

  const chipRow = document.createElement('div');
  chipRow.className = 'folder-chip-row';
  toolbar.appendChild(chipRow);
  container.appendChild(toolbar);

  const listWrap = document.createElement('div');
  listWrap.className = 'folder-drop-list';
  container.appendChild(listWrap);

  const recResp = await chrome.runtime.sendMessage({ type: 'GET_RECENT_FOLDERS' }).catch(() => ({ folders: [] }));
  const recents = Array.isArray(recResp?.folders) ? recResp.folders : [];
  if (recents.length) {
    const lbl = document.createElement('span');
    lbl.style.cssText = 'font-size:11.5px;color:var(--muted);font-weight:600';
    lbl.textContent = t('foldersRecent', {}, lang);
    chipRow.appendChild(lbl);
    for (const fp of recents.slice(0, 6)) {
      const chip = document.createElement('button');
      chip.type = 'button';
      chip.className = 'folder-chip';
      chip.textContent = `📁 ${fp.split('/').pop()}`;
      chip.title = fp;
      chip.addEventListener('click', () => {
        folderFilterQ = fp.split('/').pop();
        inp.value = folderFilterQ;
        loadList(folderFilterQ);
      });
      attachFolderDropHandlers(chip, fp, lang);
      chipRow.appendChild(chip);
    }
  }

  async function loadList(q) {
    const resp = await chrome.runtime.sendMessage({ type: 'SEARCH_FOLDERS', q, limit: 45 }).catch(() => null);
    listWrap.innerHTML = '';
    if (resp?.offline) {
      const msg = document.createElement('div');
      msg.className = 'empty';
      msg.textContent = t('foldersOffline', {}, lang);
      listWrap.appendChild(msg);
      return;
    }
    const folders = Array.isArray(resp?.folders) ? resp.folders : [];
    if (!folders.length) {
      const msg = document.createElement('div');
      msg.className = 'empty';
      msg.textContent = t('foldersEmpty', {}, lang);
      listWrap.appendChild(msg);
      return;
    }
    for (const f of folders) {
      const card = document.createElement('div');
      card.className = 'folder-drop-card';
      attachFolderDropHandlers(card, f.path, lang);

      const head = document.createElement('div');
      head.className = 'folder-drop-head';
      const nameEl = document.createElement('span');
      nameEl.className = 'folder-drop-name';
      nameEl.textContent = `📁 ${f.name}`;
      nameEl.title = f.path;
      const cntEl = document.createElement('span');
      cntEl.className = 'folder-drop-cnt';
      cntEl.textContent = Number(f.count || 0).toLocaleString(lang === 'de' ? 'de-DE' : 'en-US');
      head.appendChild(nameEl);
      head.appendChild(cntEl);
      card.appendChild(head);

      if (f.parent) {
        const pathEl = document.createElement('div');
        pathEl.className = 'folder-drop-path';
        pathEl.textContent = f.path;
        card.appendChild(pathEl);
      }

      const acts = document.createElement('div');
      acts.className = 'folder-drop-acts';

      const saveCur = document.createElement('button');
      saveCur.className = 'sm primary';
      saveCur.textContent = t('foldersSaveCur', {}, lang);
      saveCur.addEventListener('click', async () => {
        const [tab] = await chrome.tabs.query({ active: true, lastFocusedWindow: true });
        if (!tab || !tab.url || (!tab.url.startsWith('http://') && !tab.url.startsWith('https://'))) {
          toast(t('popupSpecialTab', {}, lang));
          return;
        }
        const r = await chrome.runtime.sendMessage({
          type: 'SAVE_BOOKMARK_TO_FOLDER',
          url: tab.url,
          title: tab.title || '',
          folder: f.path,
        });
        if (r?.ok) toast(t('foldersSavedToast', { folder: r.folder || f.path }, lang));
      });
      acts.appendChild(saveCur);

      const base = (settings?.companionUrl || 'http://127.0.0.1:4884').replace(/\/$/, '');
      const openBtn = document.createElement('button');
      openBtn.className = 'sm';
      openBtn.textContent = '↗';
      openBtn.title = t('foldersOpenVault', {}, lang);
      openBtn.addEventListener('click', () => {
        chrome.runtime.sendMessage({
          type: 'OPEN_URL',
          url: `${base}/?tab=bookmarks&folder=${encodeURIComponent(f.path)}`,
          background: false,
        });
      });
      acts.appendChild(openBtn);

      card.appendChild(acts);
      listWrap.appendChild(card);
    }
  }

  inp.addEventListener('input', () => {
    folderFilterQ = inp.value;
    clearTimeout(folderSearchTimer);
    folderSearchTimer = setTimeout(() => loadList(folderFilterQ), 80);
  });

  await loadList(folderFilterQ);
}

function renderMain() {
  const lang = getLang(settings?.lang);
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
    document.getElementById('stageTitle').textContent = t('searchTitle', { q }, lang);
    const bmStr = (companionStatus?.bookmarks || 0).toLocaleString(lang === 'de' ? 'de-DE' : 'en-US');
    document.getElementById('stageSub').textContent = companionStatus
      ? t('searchSubComp', { n: hits.length, bm: bmStr }, lang)
      : t('searchSubLocal', { n: hits.length }, lang);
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
            div.textContent = t('searchCompDivider', { n: extra.length, ms: data.elapsed_ms }, lang);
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
    let sub = companionStatus ? t('ghostSubComp', {}, lang) : t('ghostSubLocal', {}, lang);
    if (filter.tag) {
      list = list.filter((g) => (g.tags || []).includes(filter.tag));
      sub = t('topicLabel', { tag: filter.tag }, lang);
    } else if (filter.workspaceId) {
      const ws = workspaces.find((w) => w.id === filter.workspaceId);
      list = list.filter((g) => g.workspaceId === filter.workspaceId);
      sub = `Workspace: ${ws?.name || ''}`;
    }
    document.getElementById('stageTitle').textContent = t('ghostTitle', {}, lang);
    document.getElementById('stageSub').textContent = sub;
    if (filter.tag || filter.workspaceId) {
      const rst = document.createElement('button');
      rst.textContent = t('clearFilter', {}, lang);
      rst.addEventListener('click', () => { filter = { tag: '', workspaceId: '' }; renderSidebar(); renderMain(); });
      stageActions.appendChild(rst);
    }
    appendQueueControls(stageActions, list);
    renderItemsContainer(container, list, true);
    return;
  }

  if (currentTab === 'live') {
    document.getElementById('stageTitle').textContent = t('liveTitle', {}, lang);
    document.getElementById('stageSub').textContent = t('liveSub', { n: liveTabs.length }, lang);
    const grid = document.createElement('div');
    grid.className = 'win-grid';
    const byWin = new Map();
    for (const tb of liveTabs) {
      if (!byWin.has(tb.windowId)) byWin.set(tb.windowId, []);
      byWin.get(tb.windowId).push(tb);
    }
    let idx = 0;
    for (const [wid, tabs] of byWin.entries()) {
      idx++;
      const card = document.createElement('div');
      card.className = 'win-card';
      const head = document.createElement('div');
      head.className = 'win-head';
      head.innerHTML = `<strong>${t('windowHead', { i: idx, n: tabs.length }, lang)}</strong>`;
      const bFw = document.createElement('button');
      bFw.className = 'sm freeze';
      bFw.textContent = t('freezeWinBtn', {}, lang);
      bFw.addEventListener('click', async () => {
        await chrome.runtime.sendMessage({ type: 'FREEZE_WINDOW', windowId: wid, closeAfter: true });
        toast(t('toastWinFrozen', { i: idx }, lang));
        refreshAll();
      });
      head.appendChild(bFw);
      card.appendChild(head);

      const lst = document.createElement('div');
      lst.className = 'win-list';
      for (const tb of tabs) {
        const row = document.createElement('div');
        row.className = 'mini-tab' + (tb.discarded ? ' discarded' : '');
        const cached = liveThumbs.get(tb.id);
        if (cached?.screenshot) {
          const im = document.createElement('img');
          im.src = cached.screenshot;
          im.style.width = '40px';
          im.style.height = '23px';
          im.style.objectFit = 'cover';
          row.appendChild(im);
        } else if (tb.favIconUrl) {
          const im = document.createElement('img');
          im.src = tb.favIconUrl;
          row.appendChild(im);
        }
        const mt = document.createElement('span');
        mt.className = 'mt';
        mt.textContent = (tb.discarded ? '💤 ' : '') + (tb.title || tb.url);
        const bf = document.createElement('button');
        bf.className = 'sm';
        bf.textContent = '❄️';
        bf.addEventListener('click', async (e) => {
          e.stopPropagation();
          await chrome.runtime.sendMessage({ type: 'FREEZE_TAB_ID', tabId: tb.id, closeAfter: true });
          toast(t('toastTabFrozen', {}, lang));
          refreshAll();
        });
        row.append(mt, bf);
        row.addEventListener('click', async () => {
          await chrome.windows.update(tb.windowId, { focused: true });
          await chrome.tabs.update(tb.id, { active: true });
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
    document.getElementById('stageTitle').textContent = t('wsTitle', {}, lang);
    document.getElementById('stageSub').textContent = t('wsSub', {}, lang);
    if (!workspaces.length) {
      container.innerHTML = `<div class="empty">${t('wsEmpty', {}, lang)}</div>`;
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
      bSwap.textContent = t('btnContextSwap', {}, lang);
      bSwap.addEventListener('click', async () => {
        const r = await chrome.runtime.sendMessage({ type: 'CONTEXT_SWAP', workspaceId: ws.id, freezeCurrent: true });
        toast(t('toastCtxSwap', { n: r.opened || 0 }, lang));
        refreshAll();
      });
      const bOpen = document.createElement('button');
      bOpen.className = 'sm';
      bOpen.textContent = t('btnNewWindow', {}, lang);
      bOpen.addEventListener('click', async () => {
        const r = await chrome.runtime.sendMessage({ type: 'CONTEXT_SWAP', workspaceId: ws.id, freezeCurrent: false });
        toast(t('toastOpened', { n: r.opened || 0 }, lang));
      });
      const bOpenSleep = document.createElement('button');
      bOpenSleep.className = 'sm';
      bOpenSleep.textContent = t('btnWsSleep', {}, lang);
      bOpenSleep.addEventListener('click', async () => {
        const r = await chrome.runtime.sendMessage({ type: 'CONTEXT_SWAP', workspaceId: ws.id, freezeCurrent: false, sleepInactive: true });
        toast(t('toastConRestoredSleep', { t: r.opened || 0, s: r.slept ?? Math.max(0, (r.opened || 1) - 1) }, lang));
      });
      const bView = document.createElement('button');
      bView.className = 'sm';
      bView.textContent = t('btnCardsShort', {}, lang);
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
      acts.append(bSwap, bOpenSleep, bOpen, bView, bDel);
      card.append(head, acts);
      grid.appendChild(card);
    }
    container.appendChild(grid);
    return;
  }

  if (currentTab === 'snapshots') {
    renderSessionsExplorer(container, stageActions, lang);
    return;
  }

  if (currentTab === 'folders') {
    renderFoldersView(container, stageActions, lang);
    return;
  }

  if (currentTab === 'analytics') {
    renderAnalyticsView(container, lang, false);
    return;
  }

  if (currentTab === 'settings') {
    document.getElementById('stageTitle').textContent = t('setTitle', {}, lang);
    document.getElementById('stageSub').textContent = t('setSub', {}, lang);
    const box = document.createElement('div');
    box.className = 'settings-box';
    box.innerHTML = `
      <label class="row-check"><input type="checkbox" id="sDiscard" ${settings.softDiscardEnabled ? 'checked' : ''} /> ${t('setStage1Label', {}, lang)}</label>
      <div><label>${t('setStage1Min', {}, lang)}</label><input type="number" id="sDiscardMin" min="2" max="720" value="${settings.softDiscardMinutes}" /></div>
      <label class="row-check"><input type="checkbox" id="sFreeze" ${settings.autoFreezeEnabled ? 'checked' : ''} /> ${t('setStage2Label', {}, lang)}</label>
      <div><label>${t('setStage2Min', {}, lang)}</label><input type="number" id="sFreezeMin" min="5" max="1440" value="${settings.autoFreezeMinutes}" /></div>
      <div><label>${t('setMaxSnapsLabel', {}, lang)}</label><input type="number" id="sMaxSnaps" min="10" max="500" value="${settings.maxSnapshots || 50}" /></div>
      <label class="row-check"><input type="checkbox" id="sShots" ${settings.captureScreenshots ? 'checked' : ''} /> ${t('setShotsLabel', {}, lang)}</label>
      <label class="row-check"><input type="checkbox" id="sPin" ${settings.keepPinned ? 'checked' : ''} /> ${t('setPinLabel', {}, lang)}</label>
      <label class="row-check"><input type="checkbox" id="sAud" ${settings.keepAudible ? 'checked' : ''} /> ${t('setAudLabel', {}, lang)}</label>
      <div><label>${t('setWlLabel', {}, lang)}</label><textarea id="sWl" rows="5">${(settings.whitelistDomains || []).join('\n')}</textarea></div>
      <div style="display:flex;gap:8px;flex-wrap:wrap">
        <button id="sSave" class="primary">${t('setSave', {}, lang)}</button>
        <button id="sSetupDrop">${t('foldersSetupDrop', {}, lang)}</button>
        <button id="sExpJson">${t('setExpJson', {}, lang)}</button>
        <button id="sExpMd">${t('setExpMd', {}, lang)}</button>
        <button id="sExpHtml">${t('setExpHtml', {}, lang)}</button>
        <button id="sImpJson">${t('setImpJson', {}, lang)}</button>
      </div>
    `;
    container.appendChild(box);

    box.querySelector('#sSetupDrop').addEventListener('click', async () => {
      const r = await chrome.runtime.sendMessage({ type: 'SETUP_DROP_FOLDERS' });
      if (r?.ok) toast(t('foldersDropCreated', { n: r.created || 0, total: r.totalSubfolders || 0 }, lang));
      else toast(`❌ ${r?.error || 'Error'}`);
    });

    box.querySelector('#sSave').addEventListener('click', async () => {
      await saveSettings({
        softDiscardEnabled: box.querySelector('#sDiscard').checked,
        softDiscardMinutes: Math.max(2, Number(box.querySelector('#sDiscardMin').value) || 15),
        autoFreezeEnabled: box.querySelector('#sFreeze').checked,
        autoFreezeMinutes: Math.max(5, Number(box.querySelector('#sFreezeMin').value) || 45),
        maxSnapshots: Math.min(500, Math.max(10, Number(box.querySelector('#sMaxSnaps').value) || 50)),
        captureScreenshots: box.querySelector('#sShots').checked,
        keepPinned: box.querySelector('#sPin').checked,
        keepAudible: box.querySelector('#sAud').checked,
        whitelistDomains: box.querySelector('#sWl').value.split('\n').map((s) => s.trim()).filter(Boolean)
      });
      toast(t('toastSaved', {}, lang));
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

    box.querySelector('#sExpHtml').addEventListener('click', () => {
      const escHtml = (s) => String(s || '').replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
      const nowSec = Math.floor(Date.now() / 1000);
      const groups = {};
      for (const it of ghosts) {
        const g = (it.group || it.folder || it.domain || 'Ghost-Tabs').trim();
        (groups[g] ||= []).push(it);
      }
      const lines = [
        '<!DOCTYPE NETSCAPE-Bookmark-file-1>',
        '<META HTTP-EQUIV="Content-Type" CONTENT="text/html; charset=UTF-8">',
        '<TITLE>Ghost-Tab OS Bookmarks</TITLE>',
        '<H1>Ghost-Tab OS Export</H1>',
        '<DL><p>',
      ];
      for (const [grp, items] of Object.entries(groups)) {
        lines.push(`    <DT><H3 ADD_DATE="${nowSec}">${escHtml(grp)}</H3>`);
        lines.push('    <DL><p>');
        for (const it of items) {
          const ts = Math.floor((it.frozenAt || it.createdAt || Date.now()) / 1000);
          lines.push(`        <DT><A HREF="${escHtml(it.url)}" ADD_DATE="${ts}">${escHtml(it.title || it.url)}</A>`);
        }
        lines.push('    </DL><p>');
      }
      lines.push('</DL><p>');
      downloadFile(`ghost-tabs-bookmarks-${new Date().toISOString().slice(0, 10)}.html`, lines.join('\n') + '\n', 'text/html');
    });

    box.querySelector('#sImpJson').addEventListener('click', () => document.getElementById('importFile').click());
  }
}

function sbRangeStartMs(key) {
  const now = Date.now();
  if (key === 'today') {
    const d = new Date();
    d.setHours(0, 0, 0, 0);
    return d.getTime();
  }
  if (key === '24h') return now - 24 * 3600 * 1000;
  if (key === 'week') return now - 7 * 86400 * 1000;
  return 0;
}

function buildSessionEntries(lang) {
  const entries = [];
  const locale = lang === 'de' ? 'de-DE' : 'en-US';
  const base = (settings?.companionUrl || 'http://127.0.0.1:4884').replace(/\/$/, '');
  const merged = getMergedGhosts();

  // Optional 0) Time-range multi-window restore view (Heute / 24h / 7 Tage)
  if (sbRangeFilter) {
    const startMs = sbRangeStartMs(sbRangeFilter);
    const inRange = merged.filter((it) => (it.frozenAt || 0) >= startMs);
    const byWin = new Map();
    for (const it of inRange) {
      const k = constellationKeyFor(it);
      if (!byWin.has(k)) byWin.set(k, []);
      byWin.get(k).push(it);
    }
    const rWins = [];
    let wCounter = 0;
    for (const [k, list] of byWin.entries()) {
      wCounter++;
      const lbl = k === 'single'
        ? t('sbSingleGhosts', {}, lang)
        : (list[0].workspaceName || t('sbFolderLabel', { i: wCounter }, lang));
      rWins.push({
        label: lbl,
        tabs: list.map((it) => ({
          url: it.url,
          title: it.title || it.url,
          domain: it.domain || extractDomain(it.url),
          favIconUrl: it.favIconUrl || '',
          screenshot: it.screenshot || '',
          pinned: !!it.pinned,
          active: !!it.wasActive,
          wasActive: !!it.wasActive,
          groupTitle: it.groupTitle || '',
          groupColor: it.groupColor || '',
          sourceItem: it
        }))
      });
    }
    const rLabelKey = sbRangeFilter === 'today' ? 'sbRangeLabelToday' : sbRangeFilter === '24h' ? 'sbRangeLabel24h' : 'sbRangeLabelWeek';
    entries.push({
      id: `range:${sbRangeFilter}`,
      kind: 'range',
      title: `⏮ ${t(rLabelKey, {}, lang)}`,
      sub: t('snapMeta', { w: rWins.length, t: inRange.length }, lang),
      createdAt: Date.now(),
      windows: rWins,
      totalTabs: inRange.length,
      rawRef: sbRangeFilter
    });
  }

  // 1) Live Browser session
  const liveByWin = new Map();
  for (const tb of liveTabs) {
    if (!tb.url || (!tb.url.startsWith('http://') && !tb.url.startsWith('https://'))) continue;
    if (!liveByWin.has(tb.windowId)) liveByWin.set(tb.windowId, []);
    liveByWin.get(tb.windowId).push(tb);
  }
  const liveWins = [];
  let wNum = 0;
  let liveCount = 0;
  for (const [wid, wTabs] of liveByWin.entries()) {
    wNum++;
    liveCount += wTabs.length;
    liveWins.push({
      label: t('sbFolderLabel', { i: wNum }, lang),
      windowId: wid,
      tabs: wTabs.map((tb) => ({
        url: tb.url,
        title: tb.title || tb.url,
        domain: extractDomain(tb.url),
        favIconUrl: tb.favIconUrl || '',
        pinned: !!tb.pinned,
        active: !!tb.active,
        wasActive: !!tb.active,
        liveTabId: tb.id
      }))
    });
  }
  entries.push({
    id: 'live',
    kind: 'live',
    title: t('sbThisBrowser', {}, lang),
    sub: `${liveWins.length} · ${t('sbLinksCount', { n: liveCount }, lang)}`,
    createdAt: Date.now(),
    windows: liveWins,
    totalTabs: liveCount,
    rawRef: null
  });

  // 2) Crash-Recovery & Manual Snapshots (pinned first)
  for (const s of snapshots) {
    const dtStr = new Date(s.createdAt).toLocaleString(locale, {
      day: '2-digit', month: '2-digit', year: 'numeric', hour: '2-digit', minute: '2-digit'
    });
    const wins = (s.windows || []).map((w, idx) => ({
      label: w.label || t('sbFolderLabel', { i: idx + 1 }, lang),
      tabs: (w.tabs || []).map((tb) => {
        const dom = extractDomain(tb.url);
        return {
          url: tb.url,
          title: tb.title || tb.url,
          domain: dom,
          favIconUrl: companionStatus && dom ? `${base}/api/favicon?domain=${encodeURIComponent(dom)}` : '',
          pinned: !!tb.pinned,
          active: !!tb.active,
          wasActive: !!tb.active
        };
      })
    }));
    const tCnt = wins.reduce((acc, w) => acc + w.tabs.length, 0);
    const displayName = s.name ? `${s.name}` : dtStr;
    entries.push({
      id: `snap:${s.id}`,
      kind: 'snapshot',
      pinned: !!s.pinned,
      title: `${s.pinned ? '📌 ' : (s.manual ? '💾 ' : '🛡 ')}${displayName}`,
      sub: `${s.name ? dtStr + ' · ' : ''}${t('snapMeta', { w: wins.length, t: tCnt }, lang)}`,
      createdAt: s.createdAt || 0,
      windows: wins,
      totalTabs: tCnt,
      rawRef: s
    });
  }

  // 3) Auto-Freeze Stage 2 grouped by day with preserved per-window folders + regular Ghost-Tab constellations
  const afDays = new Map();
  const byGrp = new Map();
  for (const it of merged) {
    const m = /^af_(\d{4}-\d{2}-\d{2})_w(.+)$/.exec(String(it.workspaceId || ''));
    if (m) {
      const ymd = m[1];
      if (!afDays.has(ymd)) afDays.set(ymd, new Map());
      const wMap = afDays.get(ymd);
      if (!wMap.has(it.workspaceId)) wMap.set(it.workspaceId, []);
      wMap.get(it.workspaceId).push(it);
      continue;
    }
    const k = constellationKeyFor(it);
    if (!byGrp.has(k)) byGrp.set(k, []);
    byGrp.get(k).push(it);
  }

  const grpEntries = [];
  for (const [ymd, wMap] of afDays.entries()) {
    const wins = [];
    let total = 0;
    let newest = 0;
    let wi = 0;
    for (const [, wItems] of wMap.entries()) {
      wi++;
      total += wItems.length;
      for (const x of wItems) newest = Math.max(newest, x.frozenAt || 0);
      wins.push({
        label: wItems[0]?.workspaceName || t('sbFolderLabel', { i: wi }, lang),
        tabs: wItems.map((it) => ({
          url: it.url,
          title: it.title || it.url,
          domain: it.domain || extractDomain(it.url),
          favIconUrl: it.favIconUrl || '',
          screenshot: it.screenshot || '',
          pinned: !!it.pinned,
          active: !!it.wasActive,
          wasActive: !!it.wasActive,
          groupTitle: it.groupTitle || '',
          groupColor: it.groupColor || '',
          sourceItem: it
        }))
      });
    }
    const [yy, mm, dd] = ymd.split('-');
    const prettyDate = lang === 'de' ? `${dd}.${mm}.${yy}` : ymd;
    grpEntries.push({
      id: `afday:${ymd}`,
      kind: 'ghost-group',
      title: `🤖 Auto-Freeze · ${prettyDate}`,
      sub: t('snapMeta', { w: wins.length, t: total }, lang),
      createdAt: newest,
      windows: wins,
      totalTabs: total,
      rawRef: `afday:${ymd}`
    });
  }

  for (const [key, list] of byGrp.entries()) {
    if (!list.length) continue;
    const newest = list.reduce((m, x) => Math.max(m, x.frozenAt || 0), 0);
    const label = key === 'single'
      ? t('sbSingleGhosts', {}, lang)
      : (list[0].workspaceName || list[0].domain || key);
    grpEntries.push({
      id: `grp:${key}`,
      kind: 'ghost-group',
      title: `👻 ${label}`,
      sub: `${t('sbLinksCount', { n: list.length }, lang)} · ${fmtTime(newest)}`,
      createdAt: newest,
      windows: [{
        label: label,
        tabs: list.map((it) => ({
          url: it.url,
          title: it.title || it.url,
          domain: it.domain || extractDomain(it.url),
          favIconUrl: it.favIconUrl || '',
          screenshot: it.screenshot || '',
          pinned: !!it.pinned,
          active: !!it.wasActive,
          wasActive: !!it.wasActive,
          groupTitle: it.groupTitle || '',
          groupColor: it.groupColor || '',
          sourceItem: it
        }))
      }],
      totalTabs: list.length,
      rawRef: key
    });
  }
  grpEntries.sort((a, b) => (b.createdAt || 0) - (a.createdAt || 0));
  entries.push(...grpEntries);
  return entries;
}

function sbCollectPickedWindows(session, useSelection) {
  const winSpecs = [];
  let total = 0;
  session.windows.forEach((w, wIdx) => {
    const tabs = [];
    let activeIndex = -1;
    w.tabs.forEach((tb, tIdx) => {
      const key = `${wIdx}:${tIdx}`;
      if (useSelection && !sbSelectedLinkKeys.has(key)) return;
      if (activeIndex < 0 && (tb.active || tb.wasActive)) activeIndex = tabs.length;
      tabs.push({
        url: tb.url,
        title: tb.title || tb.url,
        pinned: !!tb.pinned,
        groupTitle: tb.groupTitle || '',
        groupColor: tb.groupColor || '',
        wasActive: !!tb.wasActive,
        active: !!tb.active,
        sourceItem: tb.sourceItem,
        liveTabId: tb.liveTabId,
        wIdx,
        tIdx
      });
    });
    if (tabs.length) {
      winSpecs.push({ tabs, activeIndex: activeIndex >= 0 ? activeIndex : 0 });
      total += tabs.length;
    }
  });
  return { winSpecs, total };
}

async function sbReorderSnapshotSelection(direction) {
  const session = sbCurrentSession;
  if (!session || session.kind !== 'snapshot' || !session.rawRef || sbSelectedLinkKeys.size === 0) return;
  const snap = structuredClone(session.rawRef);
  const byWin = new Map();
  for (const key of sbSelectedLinkKeys) {
    const [wS, tS] = key.split(':');
    const wIdx = Number(wS);
    const tIdx = Number(tS);
    if (!byWin.has(wIdx)) byWin.set(wIdx, []);
    byWin.get(wIdx).push(tIdx);
  }
  let changed = false;
  const nextKeys = new Set();
  for (const [wIdx, idxs] of byWin.entries()) {
    const win = snap.windows?.[wIdx];
    if (!win?.tabs?.length) continue;
    const selSet = new Set(idxs);
    const tabs = win.tabs;
    if (direction < 0) {
      for (let i = 1; i < tabs.length; i++) {
        if (selSet.has(i) && !selSet.has(i - 1)) {
          [tabs[i - 1], tabs[i]] = [tabs[i], tabs[i - 1]];
          selSet.delete(i);
          selSet.add(i - 1);
          changed = true;
        }
      }
    } else {
      for (let i = tabs.length - 2; i >= 0; i--) {
        if (selSet.has(i) && !selSet.has(i + 1)) {
          [tabs[i + 1], tabs[i]] = [tabs[i], tabs[i + 1]];
          selSet.delete(i);
          selSet.add(i + 1);
          changed = true;
        }
      }
    }
    for (const ni of selSet) nextKeys.add(`${wIdx}:${ni}`);
  }
  if (!changed) return;
  await updateCrashSnapshot(snap);
  sbSelectedLinkKeys.clear();
  for (const k of nextKeys) sbSelectedLinkKeys.add(k);
  snapshots = await getCrashSnapshots();
  renderMain();
}

function renderSessionsExplorer(container, stageActions, lang) {
  document.getElementById('stageTitle').textContent = t('navSnapshots', {}, lang);
  document.getElementById('stageSub').textContent = t('snapSub', {}, lang);

  // Top bar: 1-click time-range restore pills (Heute / 24h / 7 Tage)
  for (const [rk, labelKey] of [['today', 'sbRangeToday'], ['24h', 'sbRange24h'], ['week', 'sbRangeWeek']]) {
    const rb = document.createElement('button');
    rb.className = 'sm sb-range-pill' + (sbRangeFilter === rk && sbSelectedSessionId === `range:${rk}` ? ' active' : '');
    rb.textContent = t(labelKey, {}, lang);
    rb.addEventListener('click', () => {
      if (sbRangeFilter === rk && sbSelectedSessionId === `range:${rk}`) {
        sbRangeFilter = '';
        sbSelectedSessionId = '';
      } else {
        sbRangeFilter = rk;
        sbSelectedSessionId = `range:${rk}`;
      }
      sbSelectedLinkKeys.clear();
      sbLastLinkKey = '';
      renderMain();
    });
    stageActions.appendChild(rb);
  }

  const bAddUrls = document.createElement('button');
  bAddUrls.className = 'sm' + (sbShowAddUrls ? ' primary' : '');
  bAddUrls.textContent = t('sbAddUrlsBtn', {}, lang);
  bAddUrls.title = t('sbAddUrlsTitle', {}, lang);
  bAddUrls.addEventListener('click', () => {
    sbShowAddUrls = !sbShowAddUrls;
    renderMain();
  });
  stageActions.appendChild(bAddUrls);

  const bSnapNow = document.createElement('button');
  bSnapNow.className = 'sm';
  bSnapNow.textContent = t('sbSaveSnapBtn', {}, lang);
  bSnapNow.addEventListener('click', async () => {
    const wins = await chrome.windows.getAll({ populate: true, windowTypes: ['normal'] });
    const data = wins
      .map((w) => ({
        tabs: (w.tabs || [])
          .filter((tb) => tb.url && (tb.url.startsWith('http://') || tb.url.startsWith('https://')))
          .map((tb) => ({ url: tb.url, title: tb.title || '', pinned: !!tb.pinned, active: !!tb.active }))
      }))
      .filter((w) => w.tabs.length > 0);
    if (data.length) {
      await saveCrashSnapshot(data, { manual: true });
      const savedCnt = data.reduce((a, w) => a + w.tabs.length, 0);
      toast(t('toastSnapAll', { s: savedCnt, w: data.length }, lang));
      snapshots = await getCrashSnapshots();
      const newest = snapshots.filter((x) => !x.pinned).sort((a, b) => b.createdAt - a.createdAt)[0] || snapshots[0];
      sbSelectedSessionId = `snap:${newest?.id || ''}`;
      sbSelectedLinkKeys.clear();
      renderSidebar();
      renderMain();
    }
  });
  stageActions.appendChild(bSnapNow);

  const entries = buildSessionEntries(lang);
  let active = entries.find((e) => e.id === sbSelectedSessionId);
  if (!active) {
    active = entries.find((e) => e.kind === 'snapshot') || entries.find((e) => e.kind === 'ghost-group') || entries[0];
    sbSelectedSessionId = active?.id || 'live';
    sbSelectedLinkKeys.clear();
    sbLastLinkKey = '';
  }
  sbCurrentSession = active || null;

  const explorer = document.createElement('div');
  explorer.className = 'sb-explorer';

  // Left Master Pane
  const master = document.createElement('div');
  master.className = 'sb-master';

  const secLive = document.createElement('div');
  secLive.className = 'sb-master-sec';
  secLive.textContent = t('sbLiveSection', {}, lang);
  master.appendChild(secLive);

  const addEntryBtn = (entry) => {
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.className = 'sb-sess-item' + (entry.id === active?.id ? ' active' : '');
    const ttl = document.createElement('div');
    ttl.className = 'sb-sess-title';
    ttl.textContent = entry.title;
    const sub = document.createElement('div');
    sub.className = 'sb-sess-sub';
    sub.textContent = entry.sub;
    btn.append(ttl, sub);
    btn.addEventListener('click', () => {
      sbSelectedSessionId = entry.id;
      sbSelectedLinkKeys.clear();
      sbLastLinkKey = '';
      sbFilterQ = '';
      renderMain();
    });
    master.appendChild(btn);
  };

  for (const e of entries.filter((x) => x.kind === 'live')) addEntryBtn(e);

  const savedEntries = entries.filter((x) => x.kind !== 'live');
  if (savedEntries.length) {
    const secSaved = document.createElement('div');
    secSaved.className = 'sb-master-sec';
    secSaved.textContent = t('sbSavedSection', {}, lang);
    master.appendChild(secSaved);
    for (const e of savedEntries) addEntryBtn(e);
  }

  // Right Detail Pane
  const detail = document.createElement('div');
  detail.className = 'sb-detail';
  if (!active) {
    detail.innerHTML = `<div class="empty">${t('snapEmpty', {}, lang)}</div>`;
    explorer.append(master, detail);
    container.appendChild(explorer);
    return;
  }

  // Drop stale selection keys
  for (const k of [...sbSelectedLinkKeys]) {
    const [wS, tS] = k.split(':');
    if (!active.windows[Number(wS)]?.tabs?.[Number(tS)]) sbSelectedLinkKeys.delete(k);
  }

  const hasSel = sbSelectedLinkKeys.size > 0;
  const head = document.createElement('div');
  head.className = 'sb-detail-head' + (hasSel ? ' has-sel' : '');

  const dhLeft = document.createElement('div');
  dhLeft.className = 'sb-dh-left';
  if (hasSel) {
    const ttl = document.createElement('span');
    ttl.className = 'sb-dh-title';
    ttl.textContent = t('sbSelectedCount', { n: sbSelectedLinkKeys.size }, lang);
    const clr = document.createElement('button');
    clr.className = 'sm';
    clr.textContent = '✕';
    clr.addEventListener('click', () => {
      sbSelectedLinkKeys.clear();
      sbLastLinkKey = '';
      renderMain();
    });
    dhLeft.append(ttl, clr);
  } else {
    const box = document.createElement('div');
    const ttl = document.createElement('div');
    ttl.className = 'sb-dh-title';
    ttl.textContent = active.title;
    const sub = document.createElement('div');
    sub.className = 'sb-dh-sub';
    sub.textContent = `${active.windows.length} · ${t('sbLinksCount', { n: active.totalTabs }, lang)}`;
    box.append(ttl, sub);
    dhLeft.appendChild(box);
  }

  const dhActs = document.createElement('div');
  dhActs.className = 'sb-dh-acts';

  const openSession = async ({ sleepInactive = true, sleepAll = false, useSelection = false } = {}) => {
    const { winSpecs, total } = sbCollectPickedWindows(active, useSelection);
    if (!total) return;
    if (!sleepInactive && !sleepAll && total > 20 && !confirm(t('confirmBatchFull', { n: total, w: winSpecs.length }, lang))) return;
    const r = await chrome.runtime.sendMessage({
      type: 'RESTORE_WINDOW_BATCH',
      windows: winSpecs.map((w, idx) => ({
        label: active.windows[w.tabs[0]?.wIdx ?? idx]?.label || active.title,
        tabs: w.tabs.map((tb) => ({
          url: tb.url,
          title: tb.title,
          pinned: tb.pinned,
          groupTitle: tb.groupTitle,
          groupColor: tb.groupColor,
          wasActive: tb.wasActive,
          active: tb.active
        })),
        activeIndex: w.activeIndex
      })),
      sleepInactive: !!sleepInactive,
      sleepAll: !!sleepAll,
      focusLast: true
    });
    toast(
      (sleepInactive || sleepAll)
        ? t('toastBatchRestoredSleep', { t: r?.openedTabs || total, w: r?.openedWindows || winSpecs.length, s: r?.sleptTabs || 0 }, lang)
        : t('toastBatchRestoredFull', { t: r?.openedTabs || total, w: r?.openedWindows || winSpecs.length }, lang)
    );
  };

  const dedupeSession = async () => {
    const seen = new Set();
    let removed = 0;
    if (active.kind === 'snapshot' && active.rawRef) {
      const snap = structuredClone(active.rawRef);
      snap.windows = (snap.windows || []).map((w) => ({
        ...w,
        tabs: (w.tabs || []).filter((tb) => {
          const norm = String(tb.url || '').replace(/#.*$/, '');
          if (seen.has(norm)) { removed++; return false; }
          seen.add(norm);
          return true;
        })
      })).filter((w) => w.tabs.length > 0);
      if (removed > 0) {
        await updateCrashSnapshot(snap);
        snapshots = await getCrashSnapshots();
      }
    } else if (active.kind === 'ghost-group' || active.kind === 'range') {
      for (const w of active.windows) {
        for (const tb of w.tabs) {
          const norm = String(tb.url || '').replace(/#.*$/, '');
          if (seen.has(norm)) {
            removed++;
            const it = tb.sourceItem;
            if (it && !it._companion) {
              await deleteGhostTab(it.id);
              ghosts = ghosts.filter((g) => g.id !== it.id);
            } else if (it && companionStatus && it.numericId) {
              const base = (settings?.companionUrl || 'http://127.0.0.1:4884').replace(/\/$/, '');
              fetch(`${base}/api/item-action`, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ id: it.numericId, action: 'trashed' })
              }).catch(() => {});
              companionGhosts = companionGhosts.filter((c) => c.id !== it.id);
            }
          } else {
            seen.add(norm);
          }
        }
      }
    }
    toast(removed > 0 ? t('sbDedupToast', { n: removed }, lang) : t('sbDedupNone', {}, lang));
    if (removed > 0) {
      sbSelectedLinkKeys.clear();
      renderSidebar();
      renderMain();
    }
  };

  const exportSession = (fmt, useSelection) => {
    const { winSpecs } = sbCollectPickedWindows(active, useSelection);
    if (!winSpecs.length) return;
    const slug = (active.title || 'session').replace(/[^\w-]+/g, '_').slice(0, 40) || 'session';
    if (fmt === 'json') {
      const payload = {
        name: active.title,
        exportedAt: new Date().toISOString(),
        windows: winSpecs.map((w, idx) => ({
          label: active.windows[w.tabs[0]?.wIdx ?? idx]?.label || `Window ${idx + 1}`,
          tabs: w.tabs.map((tb) => ({ url: tb.url, title: tb.title, pinned: !!tb.pinned }))
        }))
      };
      downloadFile(`${slug}.json`, JSON.stringify(payload, null, 2), 'application/json');
    } else {
      const lines = [`# ${active.title}`, ''];
      winSpecs.forEach((w, idx) => {
        const wLbl = active.windows[w.tabs[0]?.wIdx ?? idx]?.label || `Window ${idx + 1}`;
        lines.push(`## ${wLbl} (${w.tabs.length})`);
        for (const tb of w.tabs) {
          lines.push(`- [${String(tb.title || tb.url).replace(/[\[\]]/g, '')}](${tb.url})`);
        }
        lines.push('');
      });
      downloadFile(`${slug}.md`, lines.join('\n'), 'text/markdown');
    }
  };

  const copyLinks = async (useSelection) => {
    const { winSpecs } = sbCollectPickedWindows(active, useSelection);
    const urls = winSpecs.flatMap((w) => w.tabs.map((tb) => tb.url));
    if (!urls.length) return;
    try {
      await navigator.clipboard.writeText(urls.join('\n'));
      toast(t('sbCopiedToast', { n: urls.length }, lang));
    } catch {
      toast('❌ Clipboard blocked');
    }
  };

  const deleteLinks = async (useSelection) => {
    if (!useSelection && active.kind === 'snapshot' && active.rawRef) {
      if (!confirm(t('sbDeleteSnapConfirm', {}, lang))) return;
      await deleteCrashSnapshot(active.rawRef.id);
      snapshots = await getCrashSnapshots();
      sbSelectedSessionId = '';
      sbSelectedLinkKeys.clear();
      renderSidebar();
      renderMain();
      return;
    }
    const { winSpecs, total } = sbCollectPickedWindows(active, useSelection);
    if (!total) return;
    if (active.kind === 'snapshot' && active.rawRef) {
      const snap = structuredClone(active.rawRef);
      const delSet = new Set(sbSelectedLinkKeys);
      snap.windows = (snap.windows || []).map((w, wIdx) => ({
        ...w,
        tabs: (w.tabs || []).filter((_, tIdx) => !delSet.has(`${wIdx}:${tIdx}`))
      })).filter((w) => w.tabs.length > 0);
      if (!snap.windows.length) await deleteCrashSnapshot(snap.id);
      else await updateCrashSnapshot(snap);
      snapshots = await getCrashSnapshots();
    } else if (active.kind === 'ghost-group') {
      for (const w of winSpecs) {
        for (const tb of w.tabs) {
          const it = tb.sourceItem;
          if (!it) continue;
          if (!it._companion) {
            await deleteGhostTab(it.id);
            ghosts = ghosts.filter((g) => g.id !== it.id);
          } else if (companionStatus && it.numericId) {
            const base = (settings?.companionUrl || 'http://127.0.0.1:4884').replace(/\/$/, '');
            fetch(`${base}/api/item-action`, {
              method: 'POST',
              headers: { 'Content-Type': 'application/json' },
              body: JSON.stringify({ id: it.numericId, action: 'trashed' })
            }).catch(() => {});
            companionGhosts = companionGhosts.filter((c) => c.id !== it.id);
          }
        }
      }
    } else if (active.kind === 'live') {
      const ids = winSpecs.flatMap((w) => w.tabs.map((tb) => tb.liveTabId)).filter(Boolean);
      if (ids.length) await chrome.tabs.remove(ids);
      liveTabs = await chrome.tabs.query({});
    }
    sbSelectedLinkKeys.clear();
    sbLastLinkKey = '';
    toast(t('sbDeletedToast', { n: total }, lang));
    renderSidebar();
    renderMain();
  };

  // View toggle: Liste | Karten
  const vSeg = document.createElement('div');
  vSeg.className = 'seg sb-view-seg';
  const bvList = document.createElement('button');
  bvList.className = sbViewMode === 'list' ? 'active' : '';
  bvList.textContent = t('sbViewList', {}, lang);
  bvList.addEventListener('click', () => {
    sbViewMode = 'list';
    localStorage.setItem('gt_sb_view', 'list');
    renderMain();
  });
  const bvCards = document.createElement('button');
  bvCards.className = sbViewMode === 'cards' ? 'active' : '';
  bvCards.textContent = t('sbViewCards', {}, lang);
  bvCards.addEventListener('click', () => {
    sbViewMode = 'cards';
    localStorage.setItem('gt_sb_view', 'cards');
    renderMain();
  });
  vSeg.append(bvList, bvCards);
  dhActs.appendChild(vSeg);

  if (active.kind === 'live' && !hasSel) {
    const bSave = document.createElement('button');
    bSave.className = 'sm primary';
    bSave.textContent = t('sbSaveSnapBtn', {}, lang);
    bSave.addEventListener('click', () => bSnapNow.click());
    dhActs.appendChild(bSave);
  } else {
    const bSleep = document.createElement('button');
    bSleep.className = 'sm primary';
    bSleep.textContent = t('btnRestoreSleep', {}, lang);
    bSleep.addEventListener('click', () => openSession({ sleepInactive: true, sleepAll: false, useSelection: hasSel }));
    const bSleepAll = document.createElement('button');
    bSleepAll.className = 'sm';
    bSleepAll.textContent = t('sbSleepAllBtn', {}, lang);
    bSleepAll.title = t('sbSleepAllTitle', {}, lang);
    bSleepAll.addEventListener('click', () => openSession({ sleepInactive: true, sleepAll: true, useSelection: hasSel }));
    const bFull = document.createElement('button');
    bFull.className = 'sm';
    bFull.textContent = t('btnRestoreFull', {}, lang);
    bFull.addEventListener('click', () => openSession({ sleepInactive: false, sleepAll: false, useSelection: hasSel }));
    dhActs.append(bSleep, bSleepAll, bFull);
  }

  const bCopy = document.createElement('button');
  bCopy.className = 'sm';
  bCopy.textContent = t('sbCopyBtn', {}, lang);
  bCopy.addEventListener('click', () => copyLinks(hasSel));
  dhActs.appendChild(bCopy);

  if (active.kind !== 'live') {
    const bDedup = document.createElement('button');
    bDedup.className = 'sm';
    bDedup.textContent = t('sbDedupBtn', {}, lang);
    bDedup.addEventListener('click', dedupeSession);
    dhActs.appendChild(bDedup);
  }

  const bExpMd = document.createElement('button');
  bExpMd.className = 'sm';
  bExpMd.textContent = '⬇️ MD';
  bExpMd.addEventListener('click', () => exportSession('md', hasSel));
  const bExpJson = document.createElement('button');
  bExpJson.className = 'sm';
  bExpJson.textContent = '⬇️ JSON';
  bExpJson.addEventListener('click', () => exportSession('json', hasSel));
  dhActs.append(bExpMd, bExpJson);

  if (!hasSel && active.kind === 'snapshot' && active.rawRef) {
    const bRen = document.createElement('button');
    bRen.className = 'sm';
    bRen.textContent = '✏️';
    bRen.title = t('sbRenameTitle', {}, lang);
    bRen.addEventListener('click', async () => {
      const val = prompt(t('sbRenamePrompt', {}, lang), active.rawRef.name || '');
      if (val === null) return;
      await updateCrashSnapshot({ ...active.rawRef, name: val.trim() });
      snapshots = await getCrashSnapshots();
      renderMain();
    });
    const bPin = document.createElement('button');
    bPin.className = 'sm' + (active.rawRef.pinned ? ' primary' : '');
    bPin.textContent = '📌';
    bPin.title = t('sbPinTitle', {}, lang);
    bPin.addEventListener('click', async () => {
      await updateCrashSnapshot({ ...active.rawRef, pinned: !active.rawRef.pinned });
      snapshots = await getCrashSnapshots();
      renderMain();
    });
    dhActs.append(bRen, bPin);
  }

  if (hasSel || active.kind === 'snapshot') {
    const bDel = document.createElement('button');
    bDel.className = 'sm danger';
    bDel.textContent = hasSel ? t('sbDeleteBtn', {}, lang) : '🗑';
    bDel.addEventListener('click', () => deleteLinks(hasSel));
    dhActs.appendChild(bDel);
  }

  head.append(dhLeft, dhActs);
  detail.appendChild(head);

  // Optional inline "Add from text / URLs" drawer
  if (sbShowAddUrls) {
    const addBox = document.createElement('div');
    addBox.className = 'sb-add-box';
    const nameInp = document.createElement('input');
    nameInp.type = 'text';
    nameInp.className = 'sb-filter-inp';
    nameInp.placeholder = t('sbAddUrlsNamePh', {}, lang);
    nameInp.value = sbAddNameDraft;
    nameInp.addEventListener('input', () => { sbAddNameDraft = nameInp.value; });
    const ta = document.createElement('textarea');
    ta.rows = 4;
    ta.placeholder = t('sbAddUrlsPh', {}, lang);
    ta.value = sbAddUrlsDraft;
    ta.addEventListener('input', () => { sbAddUrlsDraft = ta.value; });
    const rowBtns = document.createElement('div');
    rowBtns.style.cssText = 'display:flex;gap:8px;justify-content:flex-end';
    const bCancel = document.createElement('button');
    bCancel.className = 'sm';
    bCancel.textContent = '✕';
    bCancel.addEventListener('click', () => { sbShowAddUrls = false; renderMain(); });
    const bSubmit = document.createElement('button');
    bSubmit.className = 'sm primary';
    bSubmit.textContent = t('sbAddUrlsSubmit', {}, lang);
    bSubmit.addEventListener('click', async () => {
      const rawMatches = sbAddUrlsDraft.match(/https?:\/\/[^\s"'<>)\]]+/gi) || [];
      const uniq = Array.from(new Set(rawMatches.map((u) => u.replace(/[.,;]+$/, ''))));
      if (!uniq.length) {
        toast(t('sbAddUrlsNone', {}, lang));
        return;
      }
      const newTabs = uniq.map((url) => ({ url, title: extractDomain(url) || url, pinned: false, active: false }));
      if (active.kind === 'snapshot' && active.rawRef && !sbAddNameDraft.trim()) {
        const snap = structuredClone(active.rawRef);
        snap.windows = [...(snap.windows || []), { label: `URLs (${newTabs.length})`, tabs: newTabs }];
        await updateCrashSnapshot(snap);
      } else {
        await saveCrashSnapshot([{ label: sbAddNameDraft.trim() || `URLs (${newTabs.length})`, tabs: newTabs }], {
          name: sbAddNameDraft.trim(),
          manual: true
        });
      }
      snapshots = await getCrashSnapshots();
      if (!(active.kind === 'snapshot' && !sbAddNameDraft.trim())) {
        const newest = snapshots.filter((x) => !x.pinned).sort((a, b) => b.createdAt - a.createdAt)[0] || snapshots[0];
        if (newest) sbSelectedSessionId = `snap:${newest.id}`;
      }
      sbAddUrlsDraft = '';
      sbAddNameDraft = '';
      sbShowAddUrls = false;
      toast(t('sbAddUrlsDone', { n: uniq.length }, lang));
      renderSidebar();
      renderMain();
    });
    rowBtns.append(bCancel, bSubmit);
    if (!(active.kind === 'snapshot' && active.rawRef)) addBox.appendChild(nameInp);
    addBox.append(ta, rowBtns);
    detail.appendChild(addBox);
  }

  // Filter input
  const fWrap = document.createElement('div');
  fWrap.className = 'sb-filter-wrap';
  const fInp = document.createElement('input');
  fInp.type = 'search';
  fInp.className = 'sb-filter-inp';
  fInp.placeholder = t('sbFilterPh', {}, lang);
  fInp.value = sbFilterQ;
  fInp.addEventListener('input', () => {
    sbFilterQ = fInp.value;
    const pos = fInp.selectionStart;
    renderMain();
    const nf = document.querySelector('.sb-filter-inp');
    if (nf) {
      nf.focus();
      try { nf.setSelectionRange(pos, pos); } catch {}
    }
  });
  fWrap.appendChild(fInp);
  if (active.kind === 'snapshot' && hasSel) {
    const hint = document.createElement('span');
    hint.className = 'sb-hint';
    hint.textContent = t('sbReorderHint', {}, lang);
    fWrap.appendChild(hint);
  }
  detail.appendChild(fWrap);

  // Folders & compact link rows
  const foldersWrap = document.createElement('div');
  foldersWrap.className = 'sb-folders';
  const qLow = sbFilterQ.trim().toLowerCase();
  const visibleFlatKeys = [];
  let renderedCount = 0;

  active.windows.forEach((w, wIdx) => {
    const matches = [];
    w.tabs.forEach((tb, tIdx) => {
      if (qLow && !`${tb.title} ${tb.url} ${tb.domain}`.toLowerCase().includes(qLow)) return;
      matches.push({ tb, tIdx, key: `${wIdx}:${tIdx}` });
    });
    if (!matches.length) return;
    renderedCount += matches.length;
    for (const m of matches) visibleFlatKeys.push(m.key);

    const fBox = document.createElement('div');
    const fHead = document.createElement('div');
    fHead.className = 'sb-folder-head';

    const selInWin = matches.filter((m) => sbSelectedLinkKeys.has(m.key)).length;
    const allInWin = selInWin === matches.length;
    const fLeft = document.createElement('div');
    fLeft.className = 'sb-folder-left';
    const fPill = document.createElement('button');
    fPill.type = 'button';
    fPill.className = 'sb-folder-pill' + (allInWin ? ' all-sel' : selInWin > 0 ? ' part-sel' : '');
    fPill.textContent = `${allInWin ? '☑' : '☐'} ${w.label}`;
    fPill.addEventListener('click', () => {
      for (const m of matches) {
        if (allInWin) sbSelectedLinkKeys.delete(m.key);
        else sbSelectedLinkKeys.add(m.key);
      }
      renderMain();
    });
    const fCnt = document.createElement('span');
    fCnt.className = 'sb-folder-cnt';
    fCnt.textContent = t('sbLinksCount', { n: matches.length }, lang);
    fLeft.append(fPill, fCnt);

    const fActs = document.createElement('div');
    fActs.className = 'sb-folder-acts';
    const bwSleep = document.createElement('button');
    bwSleep.className = 'sm';
    bwSleep.textContent = '⏸';
    bwSleep.title = t('sbOpenWinSleepTitle', {}, lang);
    bwSleep.addEventListener('click', async () => {
      const r = await chrome.runtime.sendMessage({
        type: 'RESTORE_WINDOW_BATCH',
        windows: [{ tabs: matches.map((m) => ({ url: m.tb.url, title: m.tb.title, pinned: m.tb.pinned, groupTitle: m.tb.groupTitle, groupColor: m.tb.groupColor, wasActive: m.tb.wasActive, active: m.tb.active })) }],
        sleepInactive: true,
        focusLast: true
      });
      toast(t('toastBatchRestoredSleep', { t: r?.openedTabs || matches.length, w: 1, s: r?.sleptTabs || 0 }, lang));
    });
    const bwSleepAll = document.createElement('button');
    bwSleepAll.className = 'sm';
    bwSleepAll.textContent = '☾';
    bwSleepAll.title = t('sbSleepAllTitle', {}, lang);
    bwSleepAll.addEventListener('click', async () => {
      const r = await chrome.runtime.sendMessage({
        type: 'RESTORE_WINDOW_BATCH',
        windows: [{ label: w.label, tabs: matches.map((m) => ({ url: m.tb.url, title: m.tb.title, pinned: m.tb.pinned, groupTitle: m.tb.groupTitle, groupColor: m.tb.groupColor, wasActive: m.tb.wasActive, active: m.tb.active })) }],
        sleepInactive: true,
        sleepAll: true,
        focusLast: true
      });
      toast(t('toastBatchRestoredSleep', { t: r?.openedTabs || matches.length, w: 1, s: r?.sleptTabs || 0 }, lang));
    });
    const bwFull = document.createElement('button');
    bwFull.className = 'sm';
    bwFull.textContent = '🔥';
    bwFull.title = t('sbOpenWinFullTitle', {}, lang);
    bwFull.addEventListener('click', async () => {
      const r = await chrome.runtime.sendMessage({
        type: 'RESTORE_WINDOW_BATCH',
        windows: [{ label: w.label, tabs: matches.map((m) => ({ url: m.tb.url, title: m.tb.title, pinned: m.tb.pinned, groupTitle: m.tb.groupTitle, groupColor: m.tb.groupColor, wasActive: m.tb.wasActive, active: m.tb.active })) }],
        sleepInactive: false,
        focusLast: true
      });
      toast(t('toastBatchRestoredFull', { t: r?.openedTabs || matches.length, w: 1 }, lang));
    });
    fActs.append(bwSleep, bwSleepAll, bwFull);
    fHead.append(fLeft, fActs);
    fBox.appendChild(fHead);

    const toggleRowSel = (key, shiftKey) => {
      if (shiftKey && sbLastLinkKey && visibleFlatKeys.length) {
        const a = visibleFlatKeys.indexOf(sbLastLinkKey);
        const b = visibleFlatKeys.indexOf(key);
        if (a >= 0 && b >= 0) {
          const [lo, hi] = a <= b ? [a, b] : [b, a];
          const turnOn = !sbSelectedLinkKeys.has(key);
          for (let i = lo; i <= hi; i++) {
            if (turnOn) sbSelectedLinkKeys.add(visibleFlatKeys[i]);
            else sbSelectedLinkKeys.delete(visibleFlatKeys[i]);
          }
          sbLastLinkKey = key;
          renderMain();
          return;
        }
      }
      if (sbSelectedLinkKeys.has(key)) sbSelectedLinkKeys.delete(key);
      else sbSelectedLinkKeys.add(key);
      sbLastLinkKey = key;
      renderMain();
    };

    if (sbViewMode === 'cards') {
      const thumbByUrl = new Map();
      for (const g of [...allLocalGhosts, ...companionGhosts]) {
        if (g.url && g.screenshot && !thumbByUrl.has(g.url)) thumbByUrl.set(g.url, g.screenshot);
      }
      const gridEl = document.createElement('div');
      gridEl.className = 'sb-cards-grid';
      for (const { tb, key } of matches) {
        const isSel = sbSelectedLinkKeys.has(key);
        const card = document.createElement('div');
        card.className = 'sb-vcard' + (isSel ? ' is-selected' : '');
        const shot = tb.screenshot || thumbByUrl.get(tb.url) || ytThumb(tb.url);
        const th = document.createElement('div');
        th.className = 'sb-vthumb';
        const chk = document.createElement('span');
        chk.className = 'sel-chk';
        chk.textContent = '✓';
        th.appendChild(chk);
        if (shot) {
          const im = document.createElement('img');
          im.src = shot;
          im.loading = 'lazy';
          th.appendChild(im);
        } else {
          const [c1, c2] = pastelFor(tb.domain || '');
          const fb = document.createElement('div');
          fb.className = 'sb-vfb';
          fb.style.setProperty('--fb1', c1);
          fb.style.setProperty('--fb2', c2);
          fb.textContent = tb.domain || '';
          th.appendChild(fb);
        }
        const meta = document.createElement('div');
        meta.className = 'sb-vmeta';
        const tEl = document.createElement('div');
        tEl.className = 'sb-vtitle';
        tEl.textContent = (tb.pinned ? '📌 ' : '') + (tb.title || tb.url);
        tEl.title = `${tb.title}\n${tb.url}`;
        const dEl = document.createElement('div');
        dEl.className = 'sb-vdom';
        dEl.textContent = tb.domain || '';
        meta.append(tEl, dEl);
        card.append(th, meta);
        card.addEventListener('click', (e) => toggleRowSel(key, e.shiftKey));
        card.addEventListener('dblclick', (e) => {
          e.stopPropagation();
          chrome.runtime.sendMessage({ type: 'OPEN_URL', url: tb.url, background: false });
        });
        gridEl.appendChild(card);
      }
      fBox.appendChild(gridEl);
    } else {
      const listEl = document.createElement('div');
      listEl.className = 'sb-link-list';
      for (const { tb, key } of matches) {
        const row = document.createElement('div');
        row.className = 'sb-link-row' + (sbSelectedLinkKeys.has(key) ? ' is-sel' : '');

        const chk = document.createElement('span');
        chk.className = 'sb-row-chk';
        chk.textContent = '✓';

        const fav = document.createElement('img');
        fav.className = 'sb-fav';
        if (tb.favIconUrl) {
          fav.src = tb.favIconUrl;
          fav.onerror = () => { fav.style.visibility = 'hidden'; };
        } else {
          fav.style.visibility = 'hidden';
        }

        const ttl = document.createElement('span');
        ttl.className = 'sb-link-title';
        ttl.textContent = (tb.pinned ? '📌 ' : '') + (tb.title || tb.url);
        ttl.title = `${tb.title}\n${tb.url}`;

        const dom = document.createElement('span');
        dom.className = 'sb-link-dom';
        dom.textContent = tb.domain || '';

        const bOpen = document.createElement('button');
        bOpen.className = 'sm sb-row-open';
        bOpen.textContent = '↗';
        bOpen.title = tb.url;
        bOpen.addEventListener('click', (e) => {
          e.stopPropagation();
          chrome.runtime.sendMessage({ type: 'OPEN_URL', url: tb.url, background: bgOpenMode });
        });

        row.append(chk, fav, ttl, dom, bOpen);
        row.addEventListener('click', (e) => toggleRowSel(key, e.shiftKey));
        row.addEventListener('dblclick', (e) => {
          e.stopPropagation();
          chrome.runtime.sendMessage({ type: 'OPEN_URL', url: tb.url, background: false });
        });
        listEl.appendChild(row);
      }
      fBox.appendChild(listEl);
    }
    foldersWrap.appendChild(fBox);
  });

  if (!renderedCount) {
    const empty = document.createElement('div');
    empty.className = 'empty';
    empty.textContent = t('sbEmptySession', {}, lang);
    foldersWrap.appendChild(empty);
  }
  detail.appendChild(foldersWrap);
  explorer.append(master, detail);
  container.appendChild(explorer);
}

function renderItemsContainer(container, items, groupByTime) {
  const lang = getLang(settings?.lang);
  if (selectMode || selectedIds.size > 0) {
    renderBatchBar(container, items, lang);
  }
  if (!items.length) {
    container.innerHTML = `<div class="empty">${t('emptyGhosts', {}, lang)}</div>`;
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
  const order = [
    t('bucketToday', {}, lang),
    t('bucketYesterday', {}, lang),
    t('bucketWeek', {}, lang),
    t('bucketOlder', {}, lang),
    t('bucketSaved', {}, lang)
  ];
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
    if (selectMode) {
      const grpItems = groups[b];
      const allSel = grpItems.every((x) => selectedIds.has(x.id));
      const gBtn = document.createElement('button');
      gBtn.className = 'sm div-grp-btn';
      gBtn.textContent = allSel ? t('btnGroupUnselect', {}, lang) : t('btnGroupSelect', {}, lang);
      gBtn.addEventListener('click', () => {
        for (const x of grpItems) {
          if (allSel) selectedIds.delete(x.id);
          else selectedIds.add(x.id);
        }
        renderMain();
      });
      div.appendChild(gBtn);
    }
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

document.getElementById('btnLang')?.addEventListener('click', async () => {
  const next = setLang(getLang(settings?.lang) === 'de' ? 'en' : 'de');
  settings = await saveSettings({ lang: next });
  applyI18nDOM(document, next);
  updateCompanionUI();
  renderSidebar();
  renderMain();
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
  const lang = getLang(settings?.lang);
  if (!confirm(t('confirmFreezeInactive', {}, lang))) return;
  const r = await chrome.runtime.sendMessage({ type: 'FREEZE_INACTIVE_WINDOWS' });
  toast(t('toastFreezeInactive', { s: r.saved || 0, w: r.windowsClosed || 0 }, lang));
  refreshAll();
});

document.getElementById('btnObsidianSync')?.addEventListener('click', async () => {
  if (!companionStatus) return;
  const lang = getLang(settings?.lang);
  toast(t('toastObsSyncing', {}, lang));
  try {
    const r = await fetch(`${settings.companionUrl.replace(/\/$/, '')}/api/bridge/obsidian-sync`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ days: 14 })
    });
    const d = await r.json();
    toast(d.ok ? t('toastObsDone', { n: d.tabs_exported }, lang) : t('toastObsErr', { err: d.error }, lang));
  } catch (e) {
    toast(t('toastCompDown', {}, lang));
  }
});

document.getElementById('btnBackfillThumbs')?.addEventListener('click', async () => {
  if (!companionStatus) return;
  const lang = getLang(settings?.lang);
  toast(t('toastBackfillStart', {}, lang));
  try {
    const base = settings.companionUrl.replace(/\/$/, '');
    const r = await fetch(`${base}/api/backfill-thumbs`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ limit: 120 })
    });
    const d = await r.json();
    toast(t('toastBackfillDone', { n: d.thumbs_added || 0, checked: d.checked || 0 }, lang));
    await probeCompanion();
  } catch {
    toast(t('toastCompDown', {}, lang));
  }
});

document.getElementById('btnSnapshotAll').addEventListener('click', async () => {
  const r = await chrome.runtime.sendMessage({ type: 'SNAPSHOT_ALL_WINDOWS' });
  toast(t('toastSnapAll', { s: r.saved || 0, w: r.windows || 0 }, settings?.lang));
  refreshAll();
});

document.getElementById('btnDiscard').addEventListener('click', async () => {
  const r = await chrome.runtime.sendMessage({ type: 'DISCARD_INACTIVE' });
  toast(t('toastDiscard', { n: r.discarded || 0 }, settings?.lang));
  refreshAll();
});

document.getElementById('btnDedup').addEventListener('click', async () => {
  const r = await chrome.runtime.sendMessage({ type: 'DEDUP_TABS' });
  toast(t('toastDedup', { n: r.closed || 0 }, settings?.lang));
  refreshAll();
});

document.getElementById('btnMergeWindows')?.addEventListener('click', async () => {
  const r = await chrome.runtime.sendMessage({ type: 'MERGE_ALL_WINDOWS' });
  const msg = r?.movedTabs
    ? t('toastMergeWin', { t: r.movedTabs, w: r.mergedWindows || 1 }, settings?.lang)
    : t('toastMergeNone', {}, settings?.lang);
  toast(msg);
  refreshAll();
});

document.getElementById('btnNewWs').addEventListener('click', async () => {
  const lang = getLang(settings?.lang);
  const name = prompt(t('promptNewWs', {}, lang));
  if (name && name.trim()) {
    await putWorkspace({ id: makeId('ws'), name: name.trim(), tabCount: 0, createdAt: Date.now() });
    toast(t('toastNewWs', { name: name.trim() }, lang));
    refreshAll();
  }
});

document.getElementById('btnAutoSleep')?.addEventListener('click', async () => {
  if (!settings) return;
  const lang = getLang(settings.lang);
  const prev = !!settings.softDiscardEnabled;
  const next = !prev;
  const min = Number(settings.softDiscardMinutes) || 15;
  settings.softDiscardEnabled = next;
  updateAutoFreezeBtn();
  const sDiscard = document.getElementById('sDiscard');
  if (sDiscard) sDiscard.checked = next;
  toast(next ? t('toastAutoSleepOn', { min }, lang) : t('toastAutoSleepOff', {}, lang));
  try {
    settings = await saveSettings({ softDiscardEnabled: next });
    updateAutoFreezeBtn();
  } catch {
    settings.softDiscardEnabled = prev;
    updateAutoFreezeBtn();
    if (sDiscard) sDiscard.checked = prev;
    toast('❌ Error saving setting');
  }
});

document.getElementById('btnAutoFreeze')?.addEventListener('click', async () => {
  if (!settings) return;
  const lang = getLang(settings.lang);
  const prev = !!settings.autoFreezeEnabled;
  const next = !prev;
  const min = Number(settings.autoFreezeMinutes) || 45;
  settings.autoFreezeEnabled = next;
  updateAutoFreezeBtn();
  const sFreeze = document.getElementById('sFreeze');
  if (sFreeze) sFreeze.checked = next;
  toast(next ? t('toastAutoFreezeOn', { min }, lang) : t('toastAutoFreezeOff', {}, lang));
  try {
    settings = await saveSettings({ autoFreezeEnabled: next });
    updateAutoFreezeBtn();
  } catch {
    settings.autoFreezeEnabled = prev;
    updateAutoFreezeBtn();
    if (sFreeze) sFreeze.checked = prev;
    toast('❌ Error saving setting');
  }
});

document.getElementById('searchInput').addEventListener('input', () => renderMain());

document.getElementById('importFile').addEventListener('change', async (e) => {
  const f = e.target.files?.[0];
  if (!f) return;
  try {
    const parsed = JSON.parse(await f.text());
    const res = await importFullBackup(parsed);
    toast(t('toastImported', { t: res.tabs, w: res.workspaces }, settings?.lang));
    refreshAll();
  } catch (err) {
    toast(t('toastImportErr', { err: err.message }, settings?.lang));
  }
});

async function closeSidePanel() {
  try {
    if (typeof browser !== 'undefined' && browser.sidebarAction?.close) {
      await browser.sidebarAction.close();
      return;
    }
  } catch {}
  window.close();
}

document.getElementById('btnCloseSidePanel')?.addEventListener('click', () => {
  closeSidePanel();
});

document.addEventListener('keydown', (e) => {
  if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'k') {
    e.preventDefault();
    document.getElementById('searchInput').focus();
    return;
  }
  if (e.altKey && (e.key === 'ArrowUp' || e.key === 'ArrowDown') && currentTab === 'snapshots' && sbSelectedLinkKeys.size > 0) {
    e.preventDefault();
    sbReorderSnapshotSelection(e.key === 'ArrowUp' ? -1 : 1);
    return;
  }
  if (e.key === 'Escape' && document.body.classList.contains('sidepanel')) {
    const ov = document.getElementById('extConOverlay');
    if (ov?.classList.contains('show')) {
      ov.classList.remove('show');
      return;
    }
    const active = document.activeElement;
    if (active && (active.tagName === 'INPUT' || active.tagName === 'TEXTAREA')) {
      active.blur();
      return;
    }
    closeSidePanel();
  }
});

chrome.storage?.onChanged?.addListener((changes, area) => {
  if (area !== 'local' || !changes.settings?.newValue) return;
  settings = { ...(settings || {}), ...changes.settings.newValue };
  updateAutoFreezeBtn();
  const sDiscard = document.getElementById('sDiscard');
  const sDiscardMin = document.getElementById('sDiscardMin');
  const sFreeze = document.getElementById('sFreeze');
  const sFreezeMin = document.getElementById('sFreezeMin');
  if (sDiscard) sDiscard.checked = !!settings.softDiscardEnabled;
  if (sDiscardMin) sDiscardMin.value = String(Number(settings.softDiscardMinutes) || 15);
  if (sFreeze) sFreeze.checked = !!settings.autoFreezeEnabled;
  if (sFreezeMin) sFreezeMin.value = String(Number(settings.autoFreezeMinutes) || 45);
});

chrome.runtime.onMessage?.addListener((msg) => {
  if (msg?.type === 'ACTIVATE_SELECT_MODE') {
    currentTab = 'ghost';
    filter = { tag: '', workspaceId: '' };
    selectMode = true;
    renderSidebar();
    renderMain();
  }
});

if (params.get('q')) {
  document.getElementById('searchInput').value = params.get('q');
}

refreshAll();
