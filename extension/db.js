/**
 * Ghost-Tab OS Extension — Local-First IndexedDB Storage Layer
 * Stores thousands of Ghost-Tabs with real WebP screenshots, excerpts, notes,
 * Chrome Tab Group metadata, Workspaces (Context-Swap), and Auto Crash-Recovery snapshots.
 * Zero cloud dependency, zero account required.
 */

const DB_NAME = 'ghost_tab_os_v1';
const DB_VERSION = 1;

export const DEFAULT_SETTINGS = {
  lang: '',                  // '' = auto-detect ('de' | 'en')
  theme: 'light',            // 'light' | 'dark'
  viewMode: 'cards',         // 'cards' | 'list'
  softDiscardEnabled: true,  // Stage 1: chrome.tabs.discard() (0 MB RAM, stays in strip)
  softDiscardMinutes: 15,
  autoFreezeEnabled: false,  // Stage 2: capture screenshot + close tab into IndexedDB
  autoFreezeMinutes: 45,
  manualOffloadMode: 'keep_current_window', // 'keep_active_tab' | 'keep_current_window' | 'keep_window_active_tabs_merge'
  crashSnapshotMinutes: 10,
  maxSnapshots: 50,
  captureScreenshots: true,
  keepPinned: true,
  keepAudible: true,
  companionEnabled: true,
  companionUrl: 'http://127.0.0.1:4884',
  githubRepo: 'lavornis/ghost-tab-os',
  whitelistDomains: [
    'mail.google.com',
    'calendar.google.com',
    'web.whatsapp.com',
    'web.telegram.org',
    'app.slack.com',
    'discord.com',
    'localhost',
    '127.0.0.1'
  ]
};

let _dbPromise = null;

export function openDB() {
  if (_dbPromise) return _dbPromise;
  _dbPromise = new Promise((resolve, reject) => {
    const req = indexedDB.open(DB_NAME, DB_VERSION);
    req.onupgradeneeded = (e) => {
      const db = e.target.result;
      if (!db.objectStoreNames.contains('tabs')) {
        const st = db.createObjectStore('tabs', { keyPath: 'id' });
        st.createIndex('url', 'url', { unique: false });
        st.createIndex('domain', 'domain', { unique: false });
        st.createIndex('workspaceId', 'workspaceId', { unique: false });
        st.createIndex('frozenAt', 'frozenAt', { unique: false });
      }
      if (!db.objectStoreNames.contains('workspaces')) {
        const ws = db.createObjectStore('workspaces', { keyPath: 'id' });
        ws.createIndex('createdAt', 'createdAt', { unique: false });
      }
      if (!db.objectStoreNames.contains('snapshots')) {
        const sn = db.createObjectStore('snapshots', { keyPath: 'id' });
        sn.createIndex('createdAt', 'createdAt', { unique: false });
      }
      if (!db.objectStoreNames.contains('liveThumbs')) {
        // Temporary screenshot cache keyed by tabId so even background tabs have crisp shots when frozen!
        db.createObjectStore('liveThumbs', { keyPath: 'tabId' });
      }
    };
    req.onsuccess = () => resolve(req.result);
    req.onerror = () => reject(req.error);
  });
  return _dbPromise;
}

function txDone(tx) {
  return new Promise((resolve, reject) => {
    tx.oncomplete = () => resolve();
    tx.onerror = () => reject(tx.error);
    tx.onabort = () => reject(tx.error);
  });
}

function reqPromise(req) {
  return new Promise((resolve, reject) => {
    req.onsuccess = () => resolve(req.result);
    req.onerror = () => reject(req.error);
  });
}

export async function getSettings() {
  const res = await chrome.storage.local.get('settings');
  return { ...DEFAULT_SETTINGS, ...(res.settings || {}) };
}

export async function saveSettings(patch) {
  const cur = await getSettings();
  const next = { ...cur, ...patch };
  await chrome.storage.local.set({ settings: next });
  return next;
}

export function extractDomain(url) {
  try {
    let h = new URL(url).hostname.toLowerCase();
    if (h.startsWith('www.')) h = h.slice(4);
    return h;
  } catch {
    return '';
  }
}

export function autoTagFor(url, domain) {
  const s = `${domain} ${(url || '').slice(0, 180)}`.toLowerCase();
  const tags = [];
  if (/(github\.com|gitlab\.com|stackoverflow\.com|docs\.|developer\.|npmjs|pypi)/.test(s)) tags.push('dev');
  if (/(youtube\.com|youtu\.be|vimeo\.com|twitch\.tv)/.test(s)) tags.push('video');
  if (/(openai\.com|anthropic\.com|claude\.ai|perplexity\.ai|huggingface\.co|gemini\.google|grok\.com|arxiv\.org)/.test(s)) tags.push('ai');
  if (/(reddit\.com|x\.com|twitter\.com|news\.ycombinator|substack|medium\.com)/.test(s)) tags.push('social');
  if (/(welt\.de|spiegel\.de|faz\.net|zeit\.de|heise\.de|golem\.de|reuters|bloomberg)/.test(s)) tags.push('news');
  if (/(amazon\.|ebay\.|idealo\.|geizhals\.|mydealz\.)/.test(s)) tags.push('shopping');
  return tags;
}

export function makeId(prefix = 't') {
  return `${prefix}_${Date.now().toString(36)}_${Math.random().toString(36).slice(2, 8)}`;
}

// --- Ghost Tabs CRUD ---

export async function putGhostTab(tabObj) {
  const db = await openDB();
  const tx = db.transaction('tabs', 'readwrite');
  const store = tx.objectStore('tabs');

  // Deduplicate by URL (update existing ghost tab instead of creating duplicates)
  const existing = await reqPromise(store.index('url').get(tabObj.url));
  const now = Date.now();
  const domain = extractDomain(tabObj.url);
  const record = existing
    ? {
        ...existing,
        title: tabObj.title || existing.title,
        domain,
        favIconUrl: tabObj.favIconUrl || existing.favIconUrl || '',
        screenshot: tabObj.screenshot || existing.screenshot || '',
        excerpt: (tabObj.excerpt && tabObj.excerpt.length > (existing.excerpt || '').length) ? tabObj.excerpt : (existing.excerpt || ''),
        scrollY: tabObj.scrollY ?? existing.scrollY ?? 0,
        workspaceId: tabObj.workspaceId || existing.workspaceId || '',
        workspaceName: tabObj.workspaceName || existing.workspaceName || '',
        groupTitle: tabObj.groupTitle ?? existing.groupTitle ?? '',
        groupColor: tabObj.groupColor ?? existing.groupColor ?? '',
        wasActive: tabObj.wasActive ?? existing.wasActive ?? false,
        tags: Array.from(new Set([...(existing.tags || []), ...(tabObj.tags || autoTagFor(tabObj.url, domain))])),
        frozenAt: now,
        visitCount: (existing.visitCount || 1) + 1
      }
    : {
        id: makeId('gt'),
        url: tabObj.url,
        title: tabObj.title || domain || tabObj.url.slice(0, 80),
        domain,
        favIconUrl: tabObj.favIconUrl || '',
        screenshot: tabObj.screenshot || '',
        excerpt: tabObj.excerpt || '',
        notes: tabObj.notes || '',
        scrollY: tabObj.scrollY || 0,
        workspaceId: tabObj.workspaceId || '',
        workspaceName: tabObj.workspaceName || '',
        groupTitle: tabObj.groupTitle || '',
        groupColor: tabObj.groupColor || '',
        wasActive: !!tabObj.wasActive,
        tags: tabObj.tags || autoTagFor(tabObj.url, domain),
        pinned: !!tabObj.pinned,
        createdAt: now,
        frozenAt: now,
        lastOpenedAt: 0,
        visitCount: 1
      };

  store.put(record);
  await txDone(tx);
  return record;
}

export async function getAllGhostTabs() {
  const db = await openDB();
  const tx = db.transaction('tabs', 'readonly');
  const all = await reqPromise(tx.objectStore('tabs').getAll());
  return all.sort((a, b) => (b.pinned ? 1 : 0) - (a.pinned ? 1 : 0) || (b.frozenAt || 0) - (a.frozenAt || 0));
}

export async function getGhostTab(id) {
  const db = await openDB();
  const tx = db.transaction('tabs', 'readonly');
  return await reqPromise(tx.objectStore('tabs').get(id));
}

export async function updateGhostTab(id, patch) {
  const db = await openDB();
  const tx = db.transaction('tabs', 'readwrite');
  const store = tx.objectStore('tabs');
  const cur = await reqPromise(store.get(id));
  if (!cur) return null;
  const next = { ...cur, ...patch };
  store.put(next);
  await txDone(tx);
  return next;
}

export async function deleteGhostTab(id) {
  const db = await openDB();
  const tx = db.transaction('tabs', 'readwrite');
  tx.objectStore('tabs').delete(id);
  await txDone(tx);
}

// --- Workspaces (Saved Windows / Collections for 1-click Context-Swap) ---

export async function putWorkspace(ws) {
  const db = await openDB();
  const tx = db.transaction('workspaces', 'readwrite');
  tx.objectStore('workspaces').put(ws);
  await txDone(tx);
  return ws;
}

export async function getAllWorkspaces() {
  const db = await openDB();
  const tx = db.transaction('workspaces', 'readonly');
  const all = await reqPromise(tx.objectStore('workspaces').getAll());
  return all.sort((a, b) => (b.createdAt || 0) - (a.createdAt || 0));
}

export async function deleteWorkspace(id) {
  const db = await openDB();
  const tx = db.transaction(['workspaces', 'tabs'], 'readwrite');
  tx.objectStore('workspaces').delete(id);
  const tabs = await reqPromise(tx.objectStore('tabs').index('workspaceId').getAll(id));
  for (const t of tabs) {
    tx.objectStore('tabs').put({ ...t, workspaceId: '', workspaceName: '' });
  }
  await txDone(tx);
}

// --- Live Screenshot Cache (keyed by tabId) ---

export async function setLiveThumb(tabId, url, dataUrl, excerpt = '', scrollY = 0) {
  const db = await openDB();
  const tx = db.transaction('liveThumbs', 'readwrite');
  tx.objectStore('liveThumbs').put({ tabId, url, screenshot: dataUrl, excerpt, scrollY, ts: Date.now() });
  await txDone(tx);
}

export async function getLiveThumb(tabId) {
  const db = await openDB();
  const tx = db.transaction('liveThumbs', 'readonly');
  return await reqPromise(tx.objectStore('liveThumbs').get(tabId));
}

export async function getAllLiveThumbsMap() {
  const db = await openDB();
  const tx = db.transaction('liveThumbs', 'readonly');
  const all = await reqPromise(tx.objectStore('liveThumbs').getAll());
  const map = new Map();
  for (const x of all) map.set(x.tabId, x);
  return map;
}

export async function deleteLiveThumb(tabId) {
  const db = await openDB();
  const tx = db.transaction('liveThumbs', 'readwrite');
  tx.objectStore('liveThumbs').delete(tabId);
  await txDone(tx);
}

// --- Crash-Recovery Auto-Snapshots (configurable rolling limit; pinned never auto-pruned) ---

export async function saveCrashSnapshot(windowsData, opts = {}) {
  const settings = await getSettings();
  const maxKeep = Math.min(500, Math.max(10, Number(opts.maxSnapshots || settings.maxSnapshots || 50)));
  const db = await openDB();
  const tx = db.transaction('snapshots', 'readwrite');
  const store = tx.objectStore('snapshots');
  const now = Date.now();
  const tabCount = windowsData.reduce((acc, w) => acc + (w.tabs || []).length, 0);
  store.put({
    id: makeId('snap'),
    createdAt: now,
    name: String(opts.name || '').trim(),
    pinned: !!opts.pinned,
    color: String(opts.color || '').trim(),
    manual: !!opts.manual,
    windowCount: windowsData.length,
    tabCount,
    windows: windowsData
  });
  const all = await reqPromise(store.getAll());
  const unpinned = all.filter((s) => !s.pinned).sort((a, b) => (b.createdAt || 0) - (a.createdAt || 0));
  for (const old of unpinned.slice(maxKeep)) store.delete(old.id);
  await txDone(tx);
}

export async function getCrashSnapshots() {
  const db = await openDB();
  const tx = db.transaction('snapshots', 'readonly');
  const all = await reqPromise(tx.objectStore('snapshots').getAll());
  return all.sort((a, b) => (b.pinned ? 1 : 0) - (a.pinned ? 1 : 0) || (b.createdAt || 0) - (a.createdAt || 0));
}

export async function updateCrashSnapshot(snap) {
  if (!snap?.id) return null;
  const windows = Array.isArray(snap.windows) ? snap.windows.filter((w) => (w.tabs || []).length > 0) : [];
  const next = {
    ...snap,
    name: String(snap.name || '').trim(),
    pinned: !!snap.pinned,
    color: String(snap.color || '').trim(),
    manual: !!snap.manual,
    windows,
    windowCount: windows.length,
    tabCount: windows.reduce((acc, w) => acc + (w.tabs || []).length, 0)
  };
  const db = await openDB();
  const tx = db.transaction('snapshots', 'readwrite');
  tx.objectStore('snapshots').put(next);
  await txDone(tx);
  return next;
}

export async function deleteCrashSnapshot(id) {
  const db = await openDB();
  const tx = db.transaction('snapshots', 'readwrite');
  tx.objectStore('snapshots').delete(id);
  await txDone(tx);
}

// --- Export / Import (JSON + Obsidian Markdown) ---

export async function exportFullBackup() {
  const [tabs, workspaces, settings] = await Promise.all([
    getAllGhostTabs(),
    getAllWorkspaces(),
    getSettings()
  ]);
  return { version: 1, exportedAt: new Date().toISOString(), tabs, workspaces, settings };
}

export async function importFullBackup(payload) {
  if (!payload || !Array.isArray(payload.tabs)) throw new Error('Ungültiges Backup-Format');
  const db = await openDB();
  const tx = db.transaction(['tabs', 'workspaces'], 'readwrite');
  const tStore = tx.objectStore('tabs');
  const wStore = tx.objectStore('workspaces');
  for (const w of (payload.workspaces || [])) wStore.put(w);
  for (const t of payload.tabs) tStore.put(t);
  await txDone(tx);
  return { tabs: payload.tabs.length, workspaces: (payload.workspaces || []).length };
}

export function exportAsMarkdown(tabs) {
  const lines = [`# Ghost-Tab OS Export (${new Date().toLocaleDateString('de-DE')})`, ''];
  const byWs = new Map();
  for (const t of tabs) {
    const k = t.workspaceName || t.domain || 'Allgemein';
    if (!byWs.has(k)) byWs.set(k, []);
    byWs.get(k).push(t);
  }
  for (const [group, list] of byWs.entries()) {
    lines.push(`## ${group} (${list.length})`);
    for (const t of list) {
      const note = t.notes ? ` — *${t.notes}*` : '';
      lines.push(`- [${(t.title || t.url).replace(/[\[\]]/g, '')}](${t.url})${note}`);
    }
    lines.push('');
  }
  return lines.join('\n');
}
