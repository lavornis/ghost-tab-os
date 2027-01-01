/**
 * Ghost-Tab OS — Manifest V3 Background Service Worker
 * - Captures real 384x216 WebP screenshots via chrome.tabs.captureVisibleTab + OffscreenCanvas
 * - 2-Stage RAM Guard: Stage 1 native chrome.tabs.discard() + Stage 2 Ghost-Freeze to IndexedDB
 * - Preserves Chrome Tab Groups (title + color), scrollY, and readable page excerpts
 * - Auto Crash-Recovery snapshots every 10 min
 * - Omnibox (`gt <query>`) + Global Hotkeys (`Alt+Shift+G/F/X`) + Deduplication
 */

import {
  deleteLiveThumb,
  extractDomain,
  getAllGhostTabs,
  getAllLiveThumbsMap,
  getGhostTab,
  getLiveThumb,
  getSettings,
  makeId,
  putGhostTab,
  putWorkspace,
  saveCrashSnapshot,
  setLiveThumb,
  updateGhostTab
} from './db.js';

const BOARD_URL = chrome.runtime.getURL('board.html');
let lastCaptureMs = 0;
let _offloadInFlight = false;

function withTimeout(promise, ms, fallback = null) {
  let timer = null;
  return Promise.race([
    Promise.resolve(promise).catch(() => fallback),
    new Promise((resolve) => {
      timer = setTimeout(() => resolve(fallback), ms);
    })
  ]).finally(() => {
    if (timer) clearTimeout(timer);
  });
}

// --- Helpers ---

function isSpecialUrl(url) {
  if (!url) return true;
  return (
    url.startsWith('chrome://') ||
    url.startsWith('chrome-extension://') ||
    url.startsWith('moz-extension://') ||
    url.startsWith('resource://') ||
    url.startsWith('edge://') ||
    url.startsWith('about:') ||
    url.startsWith('comet://') ||
    url.startsWith('devtools://') ||
    url.startsWith('view-source:') ||
    url === BOARD_URL
  );
}

function isWhitelisted(url, settings) {
  const dom = extractDomain(url);
  if (!dom) return false;
  return (settings.whitelistDomains || []).some(
    (w) => dom === w.toLowerCase() || dom.endsWith('.' + w.toLowerCase())
  );
}

async function getActivityMap() {
  const res = await chrome.storage.local.get('tabActivity');
  return res.tabActivity || {};
}

async function touchTab(tabId) {
  if (!tabId || tabId < 0) return;
  const act = await getActivityMap();
  act[String(tabId)] = Date.now();
  await chrome.storage.local.set({ tabActivity: act });
}

async function updateBadge() {
  try {
    const tabs = await chrome.tabs.query({});
    const count = tabs.length;
    await chrome.action.setBadgeText({ text: count > 0 ? String(count) : '' });
    await chrome.action.setBadgeBackgroundColor({
      color: count > 40 ? '#d97706' : count > 18 ? '#2563eb' : '#059669'
    });
  } catch {}
}

/**
 * Downscales captured JPEG DataURL into a tiny, crisp 384x216 WebP (~12-18 KB)
 * using MV3 OffscreenCanvas (zero DOM needed!).
 */
async function shrinkDataUrlToWebP(dataUrl) {
  const resp = await fetch(dataUrl);
  const blob = await resp.blob();
  const bitmap = await createImageBitmap(blob);
  const targetW = 384;
  const targetH = 216;
  const canvas = new OffscreenCanvas(targetW, targetH);
  const ctx = canvas.getContext('2d');

  // Cover-crop (top-biased so page headers/heroes look sharp)
  const srcRatio = bitmap.width / bitmap.height;
  const dstRatio = targetW / targetH;
  let sx = 0, sy = 0, sw = bitmap.width, sh = bitmap.height;
  if (srcRatio > dstRatio) {
    sw = bitmap.height * dstRatio;
    sx = (bitmap.width - sw) / 2;
  } else {
    sh = bitmap.width / dstRatio;
    sy = 0; // top of page!
  }
  ctx.drawImage(bitmap, sx, sy, sw, sh, 0, 0, targetW, targetH);
  bitmap.close();

  const outBlob = await canvas.convertToBlob({ type: 'image/webp', quality: 0.72 });
  const buf = await outBlob.arrayBuffer();
  let bin = '';
  const bytes = new Uint8Array(buf);
  for (let i = 0; i < bytes.length; i++) bin += String.fromCharCode(bytes[i]);
  return `data:image/webp;base64,${btoa(bin)}`;
}

async function extractPageMeta(tabId) {
  try {
    const results = await withTimeout(
      chrome.scripting.executeScript({
        target: { tabId },
        func: () => {
        const isGarbage = (s) =>
          /(javascript is (?:not available|disabled)|please enable javascript|you need to enable javascript|enable cookies|attention required!\s*\|\s*cloudflare|checking your browser|prove your humanity|not for bots|complete the challenge below|verify you are human|blocked by network security)/i.test(s || '');
        const meta =
          document.querySelector('meta[name="description"]')?.content ||
          document.querySelector('meta[property="og:description"]')?.content ||
          '';
        const rawImg =
          document.querySelector('meta[property="og:image"]')?.content ||
          document.querySelector('meta[name="twitter:image"]')?.content ||
          document.querySelector('meta[property="og:image:url"]')?.content ||
          '';
        const toAbsHttp = (u) => {
          if (!u) return '';
          try {
            const abs = new URL(String(u).trim(), location.href).href;
            return /^https?:\/\//i.test(abs) ? abs : '';
          } catch {
            return '';
          }
        };
        let ogImage = toAbsHttp(rawImg);
        if (!ogImage) {
          const xMedia = document.querySelector('article img[src*="pbs.twimg.com/media"], article video[poster]');
          if (xMedia) ogImage = toAbsHttp(xMedia.getAttribute('poster') || xMedia.currentSrc || xMedia.src);
        }
        if (!ogImage) {
          const vidPoster = document.querySelector('video[poster]');
          if (vidPoster) ogImage = toAbsHttp(vidPoster.getAttribute('poster'));
        }
        if (!ogImage) {
          let bestArea = 0;
          let bestUrl = '';
          for (const im of document.querySelectorAll('img')) {
            const src = toAbsHttp(im.currentSrc || im.src);
            if (!src || /\.(svg|ico)(\?|$)/i.test(src) || /(avatar|emoji|profile_images|icon|favicon|badge)/i.test(src)) continue;
            const w = im.naturalWidth || im.width || 0;
            const h = im.naturalHeight || im.height || 0;
            if (w >= 180 && h >= 100 && w * h > bestArea) {
              bestArea = w * h;
              bestUrl = src;
            }
          }
          ogImage = bestUrl;
        }
        const tweetEl = document.querySelector('article [data-testid="tweetText"]');
        const bodyTxt = tweetEl
          ? (tweetEl.innerText || '').replace(/\s+/g, ' ').trim().slice(0, 600)
          : (document.body?.innerText || '').replace(/\s+/g, ' ').trim().slice(0, 600);
        let excerpt = meta && !isGarbage(meta) ? `${meta.trim()} — ${bodyTxt}` : bodyTxt;
        if (isGarbage(excerpt)) excerpt = '';
        return { excerpt: excerpt.slice(0, 700), scrollY: Math.round(window.scrollY || 0), ogImage };
      }
      }),
      900,
      null
    );
    return results?.[0]?.result || { excerpt: '', scrollY: 0, ogImage: '' };
  } catch {
    return { excerpt: '', scrollY: 0, ogImage: '' };
  }
}

async function captureActiveTabPreview(tab) {
  if (!tab || !tab.id || !tab.active || tab.discarded || isSpecialUrl(tab.url)) return null;
  const settings = await getSettings();
  if (!settings.captureScreenshots) return null;

  // Respect Chrome's captureVisibleTab rate limit (max ~2/sec)
  const now = Date.now();
  if (now - lastCaptureMs < 900) return null;
  lastCaptureMs = now;

  try {
    const raw = await withTimeout(
      chrome.tabs.captureVisibleTab(tab.windowId, { format: 'jpeg', quality: 65 }),
      1200,
      null
    );
    if (!raw) return null;
    const webp = await shrinkDataUrlToWebP(raw);
    const meta = await extractPageMeta(tab.id);
    await setLiveThumb(tab.id, tab.url, webp, meta.excerpt, meta.scrollY);
    return { screenshot: webp, ...meta };
  } catch {
    return null;
  }
}

async function getTabGroupMap() {
  const map = new Map();
  try {
    if (chrome.tabGroups?.query) {
      const groups = await chrome.tabGroups.query({});
      for (const g of groups) map.set(g.id, { title: g.title || '', color: g.color || 'grey' });
    }
  } catch {}
  return map;
}

// --- Optional Local Companion Bridge (100% silent fallback when standalone!) ---

async function syncTabToCompanion(record) {
  try {
    const settings = await getSettings();
    if (!settings.companionEnabled || !settings.companionUrl) return;
    const ctrl = new AbortController();
    const timer = setTimeout(() => ctrl.abort(), 2500);
    await fetch(`${settings.companionUrl.replace(/\/$/, '')}/api/bridge/sync-tab`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(record),
      signal: ctrl.signal
    });
    clearTimeout(timer);
  } catch {
    // Companion not running — standalone IndexedDB mode continues seamlessly
  }
}

// --- Core Freeze / Thaw / Context-Swap Operations ---

async function freezeSingleTab(tab, workspaceId = '', workspaceName = '', closeAfter = true) {
  if (!tab || isSpecialUrl(tab.url)) return null;

  let cached = await getLiveThumb(tab.id);
  if (tab.active && (!cached || cached.url !== tab.url)) {
    const fresh = await captureActiveTabPreview(tab);
    if (fresh) cached = fresh;
  } else if ((!cached?.screenshot || !cached?.excerpt) && !tab.active && !tab.discarded && tab.id) {
    const bgMeta = await extractPageMeta(tab.id);
    cached = {
      screenshot: cached?.screenshot || bgMeta.ogImage || '',
      excerpt: cached?.excerpt || bgMeta.excerpt || '',
      scrollY: cached?.scrollY || bgMeta.scrollY || 0
    };
  }
  const groupMap = await getTabGroupMap();
  const grp = tab.groupId && tab.groupId !== -1 ? groupMap.get(tab.groupId) : null;

  const saved = await putGhostTab({
    url: tab.url,
    title: tab.title,
    favIconUrl: tab.favIconUrl || '',
    screenshot: cached?.screenshot || '',
    excerpt: cached?.excerpt || '',
    scrollY: cached?.scrollY || 0,
    workspaceId,
    workspaceName,
    groupTitle: grp?.title || '',
    groupColor: grp?.color || '',
    pinned: !!tab.pinned,
    wasActive: !!tab.active
  });

  syncTabToCompanion(saved);

  if (closeAfter && tab.id) {
    try {
      await chrome.tabs.remove(tab.id);
      await deleteLiveThumb(tab.id);
    } catch {}
  }
  await updateBadge();
  return saved;
}

function makeWorkspaceName(tabs, prefix = 'Fenster') {
  const counts = {};
  for (const t of tabs) {
    const d = extractDomain(t.url);
    if (d) counts[d] = (counts[d] || 0) + 1;
  }
  const top = Object.entries(counts)
    .sort((a, b) => b[1] - a[1])
    .slice(0, 2)
    .map(([k]) => k)
    .join(', ');
  const d = new Date();
  const ts = `${String(d.getDate()).padStart(2, '0')}.${String(d.getMonth() + 1).padStart(2, '0')} ${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}`;
  return `${prefix} · ${top || 'Mix'} (${ts})`;
}

async function freezeWindow(windowId, customName = '', closeAfter = true) {
  const tabs = await chrome.tabs.query({ windowId });
  const eligible = tabs.filter((t) => !isSpecialUrl(t.url));
  if (!eligible.length) return { saved: 0, workspace: null };

  const wsId = makeId('ws');
  const wsName = customName.trim() || makeWorkspaceName(eligible);
  const groupMap = await getTabGroupMap();
  const liveThumbs = await getAllLiveThumbsMap();

  // Capture active tab of this window right before freezing
  const activeTab = eligible.find((t) => t.active);
  if (activeTab) {
    const fresh = await captureActiveTabPreview(activeTab);
    if (fresh) liveThumbs.set(activeTab.id, { ...fresh, url: activeTab.url });
  }

  let savedCount = 0;
  for (const t of eligible) {
    let cached = liveThumbs.get(t.id);
    const hasMatch = cached && cached.url === t.url;
    if ((!hasMatch || !cached.screenshot) && !t.active && !t.discarded && t.id) {
      const bgMeta = await extractPageMeta(t.id);
      if (bgMeta.ogImage || bgMeta.excerpt) {
        cached = {
          url: t.url,
          screenshot: (hasMatch && cached.screenshot) || bgMeta.ogImage || '',
          excerpt: (hasMatch && cached.excerpt) || bgMeta.excerpt || '',
          scrollY: (hasMatch && cached.scrollY) || bgMeta.scrollY || 0
        };
      }
    }
    const finalMatch = cached && cached.url === t.url;
    const grp = t.groupId && t.groupId !== -1 ? groupMap.get(t.groupId) : null;
    const savedRec = await putGhostTab({
      url: t.url,
      title: t.title,
      favIconUrl: t.favIconUrl || '',
      screenshot: finalMatch ? cached.screenshot : '',
      excerpt: finalMatch ? cached.excerpt : '',
      scrollY: finalMatch ? cached.scrollY : 0,
      workspaceId: wsId,
      workspaceName: wsName,
      groupTitle: grp?.title || '',
      groupColor: grp?.color || '',
      pinned: !!t.pinned,
      wasActive: !!t.active
    });
    syncTabToCompanion(savedRec);
    savedCount++;
  }

  const ws = await putWorkspace({ id: wsId, name: wsName, tabCount: savedCount, createdAt: Date.now() });

  if (closeAfter) {
    const hasBoard = tabs.some((t) => t.url === BOARD_URL);
    if (hasBoard) {
      // Close only non-board tabs so board stays visible!
      const ids = eligible.map((t) => t.id).filter(Boolean);
      if (ids.length) await chrome.tabs.remove(ids);
    } else {
      try {
        await chrome.windows.remove(windowId);
      } catch {
        const ids = eligible.map((t) => t.id).filter(Boolean);
        if (ids.length) await chrome.tabs.remove(ids);
      }
    }
    for (const t of eligible) await deleteLiveThumb(t.id);
  }
  await updateBadge();
  return { saved: savedCount, workspace: ws };
}

async function isTabPlayingMedia(tab) {
  if (!tab) return false;
  if (tab.audible) return true;
  if (tab.discarded || !tab.id || isSpecialUrl(tab.url)) return false;
  try {
    const results = await withTimeout(
      chrome.scripting.executeScript({
        target: { tabId: tab.id, allFrames: true },
        func: () => {
          if (document.pictureInPictureElement) return true;
          const els = document.querySelectorAll('video, audio');
          for (const el of els) {
            if (!el.paused && !el.ended && el.readyState >= 2) return true;
          }
          return false;
        },
      }),
      800,
      null
    );
    return Array.isArray(results) && results.some((r) => r?.result === true);
  } catch {
    return false;
  }
}

async function syncProtectedTabsToCompanion() {
  const base = await getCompanionBase();
  if (!base) return;
  try {
    const [settings, wins] = await Promise.all([
      getSettings(),
      chrome.windows.getAll({ populate: true, windowTypes: ['normal'] }).catch(() => []),
    ]);
    const mediaUrls = new Set();
    const protectedUrls = new Set();
    const candidates = [];

    for (const w of wins) {
      for (const t of w.tabs || []) {
        if (!t.url || isSpecialUrl(t.url)) continue;
        if (t.active && w.state !== 'minimized') protectedUrls.add(t.url);
        if (settings.keepPinned && t.pinned) protectedUrls.add(t.url);
        if (settings.keepAudible && !t.discarded) candidates.push(t);
      }
    }

    if (candidates.length > 0) {
      const checks = await Promise.all(candidates.map((t) => isTabPlayingMedia(t)));
      candidates.forEach((t, idx) => {
        if (checks[idx]) {
          mediaUrls.add(t.url);
          protectedUrls.add(t.url);
        }
      });
    }

    const ctrl = new AbortController();
    setTimeout(() => ctrl.abort(), 2000);
    await fetch(`${base}/api/bridge/protected-tabs`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        media_urls: [...mediaUrls],
        protected_urls: [...protectedUrls],
      }),
      signal: ctrl.signal,
    });
  } catch {}
}

async function isProtectedOffloadTab(tab, settings) {
  if (!tab || isSpecialUrl(tab.url)) return true;
  if (settings.keepPinned && tab.pinned) return true;
  if (isWhitelisted(tab.url, settings)) return true;
  if (settings.keepAudible && (await isTabPlayingMedia(tab))) return true;
  return false;
}

async function freezeTabSubset(
  windowId,
  subsetTabs,
  { closeTabIds = [], closeWindowIfEmpty = false, customName = '', skipLiveCapture = false } = {}
) {
  const eligible = (subsetTabs || []).filter((t) => t && !isSpecialUrl(t.url));
  if (!eligible.length) {
    if (closeWindowIfEmpty) {
      await chrome.windows.remove(windowId).catch(() => {});
    } else if (closeTabIds.length) {
      await chrome.tabs.remove(closeTabIds).catch(() => {});
    }
    return { saved: 0, workspace: null };
  }

  const wsId = makeId('ws');
  const wsName = customName.trim() || makeWorkspaceName(eligible);
  const groupMap = await getTabGroupMap();
  const liveThumbs = await getAllLiveThumbsMap();

  if (!skipLiveCapture) {
    const activeTab = eligible.find((t) => t.active);
    if (activeTab) {
      const fresh = await captureActiveTabPreview(activeTab);
      if (fresh) liveThumbs.set(activeTab.id, { ...fresh, url: activeTab.url });
    }
  }

  const metaTargets = eligible.filter((t) => {
    const cached = liveThumbs.get(t.id);
    const hasMatch = cached && cached.url === t.url;
    return (!hasMatch || !cached.screenshot) && !t.active && !t.discarded && t.id;
  });
  for (let i = 0; i < metaTargets.length; i += 6) {
    const chunk = metaTargets.slice(i, i + 6);
    await Promise.all(
      chunk.map(async (t) => {
        const bgMeta = await extractPageMeta(t.id);
        const prev = liveThumbs.get(t.id);
        const hasMatch = prev && prev.url === t.url;
        if (bgMeta.ogImage || bgMeta.excerpt) {
          liveThumbs.set(t.id, {
            url: t.url,
            screenshot: (hasMatch && prev.screenshot) || bgMeta.ogImage || '',
            excerpt: (hasMatch && prev.excerpt) || bgMeta.excerpt || '',
            scrollY: (hasMatch && prev.scrollY) || bgMeta.scrollY || 0
          });
        }
      })
    );
  }

  let savedCount = 0;
  for (const t of eligible) {
    try {
      const cached = liveThumbs.get(t.id);
      const finalMatch = cached && cached.url === t.url;
      const grp = t.groupId && t.groupId !== -1 ? groupMap.get(t.groupId) : null;
      const savedRec = await putGhostTab({
        url: t.url,
        title: t.title,
        favIconUrl: t.favIconUrl || '',
        screenshot: finalMatch ? cached.screenshot : '',
        excerpt: finalMatch ? cached.excerpt : '',
        scrollY: finalMatch ? cached.scrollY : 0,
        workspaceId: wsId,
        workspaceName: wsName,
        groupTitle: grp?.title || '',
        groupColor: grp?.color || '',
        pinned: !!t.pinned,
        wasActive: !!t.active
      });
      syncTabToCompanion(savedRec);
      savedCount++;
    } catch {}
  }

  const ws = await putWorkspace({ id: wsId, name: wsName, tabCount: savedCount, createdAt: Date.now() });

  const idsToClose = closeTabIds.filter(Boolean);
  if (closeWindowIfEmpty) {
    try {
      await chrome.windows.remove(windowId);
    } catch {
      if (idsToClose.length) await chrome.tabs.remove(idsToClose).catch(() => {});
    }
  } else if (idsToClose.length) {
    await chrome.tabs.remove(idsToClose).catch(() => {});
  }
  for (const tid of idsToClose) await deleteLiveThumb(tid).catch(() => {});

  return { saved: savedCount, workspace: ws };
}

const VALID_OFFLOAD_MODES = new Set(['keep_active_tab', 'keep_current_window', 'keep_window_active_tabs_merge']);

async function manualOffloadNow(modeOverride = '', callerWindowId = null) {
  const settings = await getSettings();
  const rawMode = VALID_OFFLOAD_MODES.has(modeOverride)
    ? modeOverride
    : (VALID_OFFLOAD_MODES.has(settings.manualOffloadMode) ? settings.manualOffloadMode : 'keep_current_window');
  if (_offloadInFlight) {
    return { mode: rawMode, saved: 0, windowsClosed: 0, movedActiveTabs: 0, skippedProtected: 0, busy: true };
  }
  _offloadInFlight = true;

  let saved = 0;
  let windowsClosed = 0;
  let movedActiveTabs = 0;
  let skippedProtected = 0;

  try {
    const allWins = await chrome.windows.getAll({ populate: true, windowTypes: ['normal'] });
    const focused = await chrome.windows.getLastFocused({ populate: true, windowTypes: ['normal'] }).catch(() => null);
    const currentWin =
      (callerWindowId ? allWins.find((w) => w.id === callerWindowId) : null) ||
      (focused && allWins.some((w) => w.id === focused.id) ? focused : null) ||
      allWins[0];
    if (!currentWin) return { mode: rawMode, saved: 0, windowsClosed: 0, movedActiveTabs: 0, skippedProtected: 0 };

    if (rawMode === 'keep_active_tab') {
      const activeTab = (currentWin.tabs || []).find((t) => t.active);
      for (const w of allWins) {
        try {
          const tabs = w.tabs || [];
          const protFlags = await Promise.all(tabs.map((t) => isProtectedOffloadTab(t, settings)));
          const toFreeze = [];
          for (let i = 0; i < tabs.length; i++) {
            const t = tabs[i];
            if (w.id === currentWin.id && activeTab && t.id === activeTab.id) continue;
            if (protFlags[i]) {
              if (!isSpecialUrl(t.url)) skippedProtected++;
              continue;
            }
            toFreeze.push(t);
          }
          if (!toFreeze.length) continue;
          const remainingCount = tabs.length - toFreeze.length;
          const res = await freezeTabSubset(w.id, toFreeze, {
            closeTabIds: toFreeze.map((t) => t.id),
            closeWindowIfEmpty: remainingCount === 0,
            skipLiveCapture: w.id !== currentWin.id || w.state === 'minimized'
          });
          saved += res.saved;
          if (remainingCount === 0) windowsClosed++;
        } catch {}
      }
    } else if (rawMode === 'keep_current_window') {
      for (const w of allWins) {
        if (w.id === currentWin.id) continue;
        try {
          const tabs = w.tabs || [];
          const protFlags = await Promise.all(tabs.map((t) => isProtectedOffloadTab(t, settings)));
          const toFreeze = [];
          for (let i = 0; i < tabs.length; i++) {
            const t = tabs[i];
            if (protFlags[i]) {
              if (!isSpecialUrl(t.url)) skippedProtected++;
              continue;
            }
            toFreeze.push(t);
          }
          if (!toFreeze.length) continue;
          const remainingCount = tabs.length - toFreeze.length;
          const res = await freezeTabSubset(w.id, toFreeze, {
            closeTabIds: toFreeze.map((t) => t.id),
            closeWindowIfEmpty: remainingCount === 0,
            skipLiveCapture: true
          });
          saved += res.saved;
          if (remainingCount === 0) windowsClosed++;
        } catch {}
      }
    } else if (rawMode === 'keep_window_active_tabs_merge') {
      for (const w of allWins) {
        if (w.id === currentWin.id) continue;
        try {
          const tabs = w.tabs || [];
          const winActive = tabs.find((t) => t.active);
          const protFlags = await Promise.all(tabs.map((t) => isProtectedOffloadTab(t, settings)));
          const toFreeze = [];
          for (let i = 0; i < tabs.length; i++) {
            const t = tabs[i];
            if (winActive && t.id === winActive.id) continue;
            if (protFlags[i]) {
              if (!isSpecialUrl(t.url)) skippedProtected++;
              continue;
            }
            toFreeze.push(t);
          }
          const freezeIdSet = new Set(toFreeze.map((t) => t.id));
          if (toFreeze.length) {
            const res = await freezeTabSubset(w.id, toFreeze, {
              closeTabIds: toFreeze.map((t) => t.id),
              closeWindowIfEmpty: false,
              skipLiveCapture: true
            });
            saved += res.saved;
          }

          if (w.incognito === currentWin.incognito) {
            const remaining = tabs.filter((t) => t.id && !freezeIdSet.has(t.id));
            const moveIds = remaining.map((t) => t.id);
            const pinnedIds = remaining.filter((t) => t.pinned).map((t) => t.id);
            let movedHere = 0;
            if (moveIds.length) {
              try {
                await chrome.tabs.move(moveIds, { windowId: currentWin.id, index: -1 });
                movedHere = moveIds.length;
              } catch {
                for (const tid of moveIds) {
                  try {
                    await chrome.tabs.move(tid, { windowId: currentWin.id, index: -1 });
                    movedHere++;
                  } catch {}
                }
              }
              for (const pid of pinnedIds) {
                await chrome.tabs.update(pid, { pinned: true }).catch(() => {});
              }
            }
            if (winActive && remaining.some((t) => t.id === winActive.id) && movedHere > 0) {
              movedActiveTabs++;
            }
            if (movedHere === remaining.length) {
              windowsClosed++;
            }
          }
        } catch {}
      }
      await chrome.windows.update(currentWin.id, { focused: true }).catch(() => {});
    }

    await updateBadge();
    return { mode: rawMode, saved, windowsClosed, movedActiveTabs, skippedProtected };
  } finally {
    _offloadInFlight = false;
  }
}

async function freezeInactiveWindows() {
  return await manualOffloadNow('keep_current_window');
}

async function thawGhostTab(id, openInNewWindow = false, background = false, popFromGhost = true) {
  const item = await getGhostTab(id);
  if (!item) return { ok: false, error: 'Nicht gefunden' };

  let createdTab;
  if (openInNewWindow) {
    const win = await chrome.windows.create({ url: item.url, focused: !background });
    createdTab = win.tabs?.[0];
  } else {
    createdTab = await chrome.tabs.create({ url: item.url, active: !background });
  }
  const patch = { lastOpenedAt: Date.now(), visitCount: (item.visitCount || 1) + 1 };
  if (popFromGhost) patch.status = 'thawed';
  await updateGhostTab(id, patch);

  // Restore saved scroll position once loaded!
  if (createdTab?.id && item.scrollY > 50) {
    const targetTabId = createdTab.id;
    const targetY = item.scrollY;
    const listener = (tid, info) => {
      if (tid === targetTabId && info.status === 'complete') {
        chrome.tabs.onUpdated.removeListener(listener);
        chrome.scripting
          .executeScript({ target: { tabId: targetTabId }, func: (y) => window.scrollTo(0, y), args: [targetY] })
          .catch(() => {});
      }
    };
    chrome.tabs.onUpdated.addListener(listener);
    setTimeout(() => chrome.tabs.onUpdated.removeListener(listener), 15000);
  }

  return { ok: true, tabId: createdTab?.id, popped: !!popFromGhost };
}

function isFirefoxRuntime() {
  return typeof browser !== 'undefined' && /firefox/i.test(globalThis.navigator?.userAgent || '');
}

function scheduleTabDiscard(tabId) {
  if (!tabId) return;
  let done = false;
  let timer = null;
  let cleanupTimer = null;

  const cleanup = () => {
    done = true;
    if (timer) clearTimeout(timer);
    if (cleanupTimer) clearTimeout(cleanupTimer);
    try { chrome.tabs.onUpdated.removeListener(onUpd); } catch {}
  };

  const tryDiscard = async () => {
    if (done) return;
    try {
      const tb = await chrome.tabs.get(tabId);
      if (!tb || tb.active) { cleanup(); return; }
      if (tb.discarded) { cleanup(); return; }
      await chrome.tabs.discard(tabId);
      cleanup();
    } catch {}
  };

  const onUpd = (tid, info) => {
    if (tid !== tabId || done) return;
    if (info.status === 'loading' || info.status === 'complete') {
      tryDiscard();
    }
  };

  try { chrome.tabs.onUpdated.addListener(onUpd); } catch {}
  tryDiscard();
  timer = setTimeout(tryDiscard, 250);
  cleanupTimer = setTimeout(cleanup, 12000);
}

async function restoreWindowBatch(windowSpecs, { sleepInactive = true, sleepAll = false, focusLast = false } = {}) {
  const validSpecs = [];
  for (const spec of windowSpecs || []) {
    const seen = new Set();
    const tabs = [];
    let origActiveIdx = -1;
    const rawTabs = Array.isArray(spec?.tabs) ? spec.tabs : [];
    const reqActive = Number.isInteger(spec?.activeIndex) ? spec.activeIndex : -1;

    for (let i = 0; i < rawTabs.length; i++) {
      const t = rawTabs[i];
      const url = String(t?.url || '').trim();
      if (!url.startsWith('http://') && !url.startsWith('https://')) continue;
      if (seen.has(url)) {
        if (i === reqActive && origActiveIdx < 0) origActiveIdx = 0;
        continue;
      }
      seen.add(url);
      if (i === reqActive) origActiveIdx = tabs.length;
      else if (origActiveIdx < 0 && (t.active || t.wasActive)) origActiveIdx = tabs.length;
      tabs.push({
        url,
        title: String(t.title || url),
        pinned: !!t.pinned,
        groupTitle: t.groupTitle || '',
        groupColor: t.groupColor || ''
      });
    }
    if (tabs.length > 0) {
      validSpecs.push({
        label: String(spec?.label || '').trim(),
        tabs,
        activeIndex: origActiveIdx >= 0 && origActiveIdx < tabs.length ? origActiveIdx : 0
      });
    }
  }

  if (!validSpecs.length) return { ok: false, openedTabs: 0, openedWindows: 0, sleptTabs: 0, openedUrls: [] };

  const settings = await getSettings();
  const lang = settings?.lang === 'en' ? 'en' : ((globalThis.chrome?.i18n?.getUILanguage?.() || 'de').toLowerCase().startsWith('en') ? 'en' : 'de');
  const isFx = isFirefoxRuntime();
  const shouldSleep = sleepAll || sleepInactive;
  let openedTabs = 0;
  let sleptTabs = 0;
  let openedWindows = 0;
  let createdBg = 0;
  const openedUrls = [];

  for (let wIdx = 0; wIdx < validSpecs.length; wIdx++) {
    const spec = validSpecs[wIdx];
    const isLast = wIdx === validSpecs.length - 1;
    const activeTab = spec.tabs[spec.activeIndex];
    const winLabel = spec.label || (lang === 'en' ? `Window ${wIdx + 1}` : `Fenster ${wIdx + 1}`);
    const initialUrl = sleepAll
      ? chrome.runtime.getURL(`sleep.html?label=${encodeURIComponent(winLabel)}&n=${spec.tabs.length}&lang=${lang}`)
      : activeTab.url;
    let win;
    try {
      win = await chrome.windows.create({ url: initialUrl, focused: focusLast && isLast });
    } catch {
      continue;
    }
    if (!win?.id) continue;
    openedWindows++;

    const created = new Array(spec.tabs.length).fill(null);
    if (!sleepAll) {
      const firstCreated = win.tabs?.[0];
      if (firstCreated) {
        created[spec.activeIndex] = { tab: firstCreated, item: activeTab };
        openedTabs++;
        openedUrls.push(activeTab.url);
        if (activeTab.pinned && firstCreated.id) {
          await chrome.tabs.update(firstCreated.id, { pinned: true }).catch(() => {});
        }
      }
    }

    for (let i = 0; i < spec.tabs.length; i++) {
      if (!sleepAll && i === spec.activeIndex) continue;
      const item = spec.tabs[i];
      const targetIndex = sleepAll ? i + 1 : i;
      let tabObj = null;
      if (shouldSleep && isFx && typeof browser !== 'undefined' && browser.tabs?.create) {
        try {
          tabObj = await browser.tabs.create({
            windowId: win.id,
            url: item.url,
            title: item.title || item.url,
            active: false,
            discarded: true,
            pinned: !!item.pinned,
            index: targetIndex
          });
          if (tabObj) sleptTabs++;
        } catch {
          tabObj = null;
        }
      }
      if (!tabObj) {
        try {
          tabObj = await chrome.tabs.create({
            windowId: win.id,
            url: item.url,
            active: false,
            pinned: !!item.pinned,
            index: targetIndex
          });
          if (shouldSleep && tabObj?.id) {
            scheduleTabDiscard(tabObj.id);
            sleptTabs++;
          }
        } catch {}
      }
      if (tabObj) {
        created[i] = { tab: tabObj, item };
        openedTabs++;
        openedUrls.push(item.url);
        createdBg++;
        if (shouldSleep && createdBg % 10 === 0) {
          await new Promise((r) => setTimeout(r, 35));
        }
      }
    }

    if (chrome.tabs.group && chrome.tabGroups?.update) {
      const byGroup = new Map();
      for (const pair of created) {
        if (pair?.tab?.id && pair.item?.groupTitle) {
          const key = `${pair.item.groupTitle}::${pair.item.groupColor || 'blue'}`;
          if (!byGroup.has(key)) byGroup.set(key, { title: pair.item.groupTitle, color: pair.item.groupColor || 'blue', ids: [] });
          byGroup.get(key).ids.push(pair.tab.id);
        }
      }
      for (const g of byGroup.values()) {
        try {
          const gid = await chrome.tabs.group({ tabIds: g.ids, createProperties: { windowId: win.id } });
          await chrome.tabGroups.update(gid, { title: g.title, color: g.color });
        } catch {}
      }
    }
  }

  await updateBadge();
  return { ok: true, openedTabs, openedWindows, sleptTabs, openedUrls };
}

async function contextSwapWorkspace(workspaceId, freezeCurrent = true, sleepInactive = false, sleepAll = false) {
  const all = await getAllGhostTabs();
  const items = all.filter((t) => t.workspaceId === workspaceId);
  if (!items.length) return { ok: false, error: 'Workspace hat keine Tabs' };

  if (freezeCurrent) {
    const curWin = await chrome.windows.getLastFocused({ windowTypes: ['normal'] }).catch(() => null);
    if (curWin?.id) await freezeWindow(curWin.id, '', true);
  }

  const res = await restoreWindowBatch(
    [{
      label: items[0].workspaceName || '',
      tabs: items.map((it) => ({
        url: it.url,
        title: it.title || it.url,
        pinned: !!it.pinned,
        groupTitle: it.groupTitle || '',
        groupColor: it.groupColor || '',
        wasActive: !!it.wasActive
      }))
    }],
    { sleepInactive: !!sleepInactive, sleepAll: !!sleepAll, focusLast: true }
  );
  return { ok: res.ok, opened: res.openedTabs, slept: res.sleptTabs };
}

async function deduplicateOpenTabs() {
  const tabs = await chrome.tabs.query({});
  const seen = new Map();
  const toClose = [];
  // Keep active / pinned tabs first
  const sorted = [...tabs].sort((a, b) => (b.active ? 1 : 0) - (a.active ? 1 : 0) || (b.pinned ? 1 : 0) - (a.pinned ? 1 : 0));
  for (const t of sorted) {
    if (isSpecialUrl(t.url)) continue;
    const norm = t.url.replace(/#.*$/, '');
    if (seen.has(norm)) {
      toClose.push(t.id);
    } else {
      seen.set(norm, t.id);
    }
  }
  if (toClose.length) await chrome.tabs.remove(toClose);
  await updateBadge();
  return { closed: toClose.length };
}

async function discardAllInactiveTabs() {
  const settings = await getSettings();
  const tabs = await chrome.tabs.query({});
  let discarded = 0;
  for (const t of tabs) {
    if (t.active || t.discarded || isSpecialUrl(t.url)) continue;
    if (settings.keepPinned && t.pinned) continue;
    if (settings.keepAudible && (await isTabPlayingMedia(t))) continue;
    if (isWhitelisted(t.url, settings)) continue;
    try {
      await chrome.tabs.discard(t.id);
      discarded++;
    } catch {}
  }
  return { discarded };
}

async function mergeAllWindows() {
  const allWins = await chrome.windows.getAll({ populate: true, windowTypes: ['normal'] });
  const focused = await chrome.windows.getLastFocused({ populate: true, windowTypes: ['normal'] }).catch(() => null);
  const targetWin = (focused && allWins.some((w) => w.id === focused.id) ? focused : null) || allWins[0];
  if (!targetWin) return { movedTabs: 0, mergedWindows: 0 };

  const sourceWins = allWins.filter((w) => w.id !== targetWin.id && w.incognito === targetWin.incognito);
  if (!sourceWins.length) return { movedTabs: 0, mergedWindows: 0, targetWindowId: targetWin.id };

  let movedTabs = 0;
  let mergedWindows = 0;
  for (const w of sourceWins) {
    const tabs = w.tabs || [];
    const tabIds = tabs.map((t) => t.id).filter(Boolean);
    if (!tabIds.length) continue;
    const pinnedIds = tabs.filter((t) => t.pinned && t.id).map((t) => t.id);
    let movedHere = 0;
    try {
      await chrome.tabs.move(tabIds, { windowId: targetWin.id, index: -1 });
      movedHere = tabIds.length;
    } catch {
      for (const tid of tabIds) {
        try {
          await chrome.tabs.move(tid, { windowId: targetWin.id, index: -1 });
          movedHere++;
        } catch {}
      }
    }
    for (const pid of pinnedIds) {
      await chrome.tabs.update(pid, { pinned: true }).catch(() => {});
    }
    if (movedHere > 0) {
      movedTabs += movedHere;
      mergedWindows++;
    }
  }
  await chrome.windows.update(targetWin.id, { focused: true }).catch(() => {});
  await updateBadge();
  return { movedTabs, mergedWindows, targetWindowId: targetWin.id };
}

async function openOrFocusBoard(extraQuery = '', selectMode = false) {
  const existing = await chrome.tabs.query({ url: BOARD_URL + '*' });
  if (existing.length > 0) {
    const t = existing[0];
    await chrome.windows.update(t.windowId, { focused: true });
    await chrome.tabs.update(t.id, { active: true });
    if (selectMode) {
      chrome.tabs.sendMessage(t.id, { type: 'ACTIVATE_SELECT_MODE' }).catch(() => {});
    }
  } else {
    const q = extraQuery ? (extraQuery.startsWith('?') ? extraQuery : `?${extraQuery}`) : '';
    await chrome.tabs.create({ url: `${BOARD_URL}${q}`, active: true });
  }
}

// --- 2-Stage RAM Guard Alarm Ticker (runs every 1 minute) ---

async function runRamGuardTick() {
  const settings = await getSettings();
  const tabs = await chrome.tabs.query({});
  const act = await getActivityMap();
  const now = Date.now();
  const liveIds = new Set();

  for (const t of tabs) {
    liveIds.add(String(t.id));
    if (!act[String(t.id)] || t.active) act[String(t.id)] = now;
  }
  for (const k of Object.keys(act)) {
    if (!liveIds.has(k)) delete act[k];
  }
  await chrome.storage.local.set({ tabActivity: act });

  const discardMs = Math.max(2, settings.softDiscardMinutes || 15) * 60_000;
  const freezeMs = Math.max(5, settings.autoFreezeMinutes || 45) * 60_000;
  const winIndexMap = new Map();
  let winCounter = 0;
  for (const t of tabs) {
    if (!winIndexMap.has(t.windowId)) winIndexMap.set(t.windowId, ++winCounter);
  }
  const todayIso = new Date().toISOString().slice(0, 10);
  const todayDe = new Date().toLocaleDateString('de-DE');

  for (const t of tabs) {
    if (t.active || isSpecialUrl(t.url)) continue;
    if (settings.keepPinned && t.pinned) continue;
    if (settings.keepAudible && (await isTabPlayingMedia(t))) continue;
    if (isWhitelisted(t.url, settings)) continue;

    const idle = now - (act[String(t.id)] || now);

    // Stage 2: Ghost-Freeze (only when enabled) — preserves original window grouping per day
    if (settings.autoFreezeEnabled && idle >= freezeMs) {
      const wIdx = winIndexMap.get(t.windowId) || 1;
      await freezeSingleTab(
        t,
        `af_${todayIso}_w${t.windowId}`,
        `Auto-Auslagern (${todayDe}) · Fenster ${wIdx}`,
        true
      );
      continue;
    }

    // Stage 1: Native Soft-Sleep via chrome.tabs.discard (0 MB RAM, keeps tab visible!)
    if (settings.softDiscardEnabled && !t.discarded && idle >= discardMs) {
      try {
        await chrome.tabs.discard(t.id);
      } catch {}
    }
  }
  await syncProtectedTabsToCompanion();
  await updateBadge();
}

async function runCrashSnapshotTick() {
  const wins = await chrome.windows.getAll({ populate: true, windowTypes: ['normal'] });
  const data = wins
    .map((w) => ({
      tabs: (w.tabs || [])
        .filter((t) => !isSpecialUrl(t.url))
        .map((t) => ({ url: t.url, title: t.title || '', pinned: !!t.pinned, active: !!t.active }))
    }))
    .filter((w) => w.tabs.length > 0);
  if (data.length > 0) await saveCrashSnapshot(data);
}

// --- Automatic Unpacked Extension Reload via Local Companion ---

const DROP_ROOT_NAME = '📥 GTO-Drop';
const DROP_PREFIX = '📥 ';

async function getCompanionBase() {
  const settings = await getSettings();
  if (!settings.companionEnabled || !settings.companionUrl) return '';
  return settings.companionUrl.replace(/\/$/, '');
}

async function getRecentFolders() {
  const res = await chrome.storage.local.get('recentBookmarkFolders');
  return Array.isArray(res.recentBookmarkFolders) ? res.recentBookmarkFolders : [];
}

async function pushRecentFolder(folder) {
  const clean = String(folder || '').trim();
  if (!clean) return;
  const cur = await getRecentFolders();
  const next = [clean, ...cur.filter((f) => f !== clean)].slice(0, 8);
  await chrome.storage.local.set({ recentBookmarkFolders: next });
}

async function searchCompanionFolders(q = '', limit = 30) {
  const base = await getCompanionBase();
  if (!base) return { ok: false, offline: true, folders: [] };
  try {
    const ctrl = new AbortController();
    setTimeout(() => ctrl.abort(), 2500);
    const resp = await fetch(`${base}/api/folders/search?q=${encodeURIComponent(q)}&limit=${limit}`, { signal: ctrl.signal });
    if (!resp.ok) return { ok: false, folders: [] };
    return await resp.json();
  } catch {
    return { ok: false, offline: true, folders: [] };
  }
}

async function listCompanionFolders(prefix = '', limit = 60) {
  const base = await getCompanionBase();
  if (!base) return { ok: false, offline: true, subfolders: [], breadcrumbs: [] };
  try {
    const ctrl = new AbortController();
    setTimeout(() => ctrl.abort(), 2500);
    const resp = await fetch(`${base}/api/folders?prefix=${encodeURIComponent(prefix)}&limit=${limit}`, { signal: ctrl.signal });
    if (!resp.ok) return { ok: false, subfolders: [], breadcrumbs: [] };
    return await resp.json();
  } catch {
    return { ok: false, offline: true, subfolders: [], breadcrumbs: [] };
  }
}

async function flashSuccessBadge() {
  try {
    await chrome.action.setBadgeText({ text: '✓' });
    await chrome.action.setBadgeBackgroundColor({ color: '#059669' });
    setTimeout(() => updateBadge(), 2500);
  } catch {}
}

async function saveBookmarkToVault(url, title = '', folder = '') {
  const cleanUrl = String(url || '').trim();
  if (!cleanUrl.startsWith('http://') && !cleanUrl.startsWith('https://')) {
    return { ok: false, error: 'Only http:// and https:// URLs are supported' };
  }
  const targetFolder = String(folder || '').trim() || 'Inbox';
  const base = await getCompanionBase();
  if (base) {
    try {
      const resp = await fetch(`${base}/api/bookmarks/add`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ url: cleanUrl, title: String(title || '').trim(), folder: targetFolder }),
      });
      const data = await resp.json();
      if (data && data.ok) {
        await pushRecentFolder(targetFolder);
        await flashSuccessBadge();
        return { ...data, folder: targetFolder };
      }
    } catch {}
  }

  // Fallback offline save to local IndexedDB Ghost-Tab vault
  const settings = await getSettings();
  await putGhostTab({
    id: makeId('gt'),
    url: cleanUrl,
    title: String(title || cleanUrl).trim(),
    domain: extractDomain(cleanUrl),
    favIconUrl: '',
    screenshot: '',
    excerpt: '',
    notes: '',
    tags: [],
    groupTitle: '',
    groupColor: '',
    workspaceId: '',
    workspaceName: targetFolder,
    scrollY: 0,
    pinned: false,
    createdAt: Date.now(),
    frozenAt: Date.now(),
    lastOpenedAt: 0,
    status: 'warm',
  });
  await pushRecentFolder(targetFolder);
  await flashSuccessBadge();
  return { ok: true, offline: true, folder: targetFolder, title: title || cleanUrl };
}

function setupContextMenus() {
  try {
    if (!chrome.contextMenus) return;
    const isDe = (chrome.i18n?.getUILanguage?.() || 'en').toLowerCase().startsWith('de');
    chrome.contextMenus.removeAll(() => {
      chrome.contextMenus.create({
        id: 'gto-save-link',
        title: isDe ? '🎈 In Ghost-Tab Vault-Ordner speichern…' : '🎈 Save link to Ghost-Tab Vault folder…',
        contexts: ['link'],
      });
      chrome.contextMenus.create({
        id: 'gto-save-page',
        title: isDe ? '🎈 Seite in Ghost-Tab Vault-Ordner speichern…' : '🎈 Save page to Ghost-Tab Vault folder…',
        contexts: ['page'],
      });
    });
  } catch {}
}

chrome.contextMenus?.onClicked.addListener(async (info, tab) => {
  if (info.menuItemId !== 'gto-save-link' && info.menuItemId !== 'gto-save-page') return;
  const targetUrl = info.linkUrl || info.pageUrl || tab?.url || '';
  if (!tab?.id || (!targetUrl.startsWith('http://') && !targetUrl.startsWith('https://'))) return;
  const initTitle = info.selectionText || (info.linkUrl ? '' : (tab?.title || ''));
  const settings = await getSettings();
  const lang = settings.lang || ((chrome.i18n?.getUILanguage?.() || 'en').toLowerCase().startsWith('de') ? 'de' : 'en');
  try {
    await chrome.scripting.executeScript({ target: { tabId: tab.id }, files: ['quick_save.js'] });
    await chrome.tabs.sendMessage(tab.id, {
      type: 'SHOW_QUICK_SAVE',
      url: targetUrl,
      title: initTitle,
      lang,
    });
  } catch {
    // Fallback on restricted chrome:// or store pages where scripting is disallowed
    const recents = await getRecentFolders();
    await saveBookmarkToVault(targetUrl, initTitle, recents[0] || 'Inbox');
  }
});

// Magic Zero-RAM Bookmarks-Bar Drop Folders (Solution C)
async function resolveDropTarget(node) {
  const ancestors = [];
  let curId = node.parentId;
  let hops = 0;
  while (curId && hops < 10) {
    hops += 1;
    const nodes = await chrome.bookmarks.get(curId).catch(() => []);
    const p = nodes && nodes[0];
    if (!p || !p.parentId) break; // stop before root ('0' / 'root________')
    if (p.parentId !== '0' && p.parentId !== 'root________') ancestors.unshift(p.title);
    if (p.title === DROP_ROOT_NAME) {
      const subParts = ancestors.slice(1);
      if (!subParts.length) {
        const recents = await getRecentFolders();
        return recents[0] || 'Inbox';
      }
      const query = subParts.join('/').replace(new RegExp(`^${DROP_PREFIX}`), '');
      const hit = await searchCompanionFolders(query, 8);
      const exact = (hit.folders || []).find((f) => f.path.toLowerCase() === query.toLowerCase() || f.name.toLowerCase() === query.toLowerCase());
      return exact ? exact.path : (hit.folders?.[0]?.path || query);
    }
    curId = p.parentId;
  }

  // Standalone bookmarks-bar drop folder starting with "📥 " (except DROP_ROOT_NAME handled above)
  if (node.parentId) {
    const imm = await chrome.bookmarks.get(node.parentId).catch(() => []);
    const parentTitle = imm?.[0]?.title || '';
    if (parentTitle.startsWith(DROP_PREFIX)) {
      const stripped = parentTitle.slice(DROP_PREFIX.length).trim();
      if (!stripped) return 'Inbox';
      const hit = await searchCompanionFolders(stripped, 8);
      const exact = (hit.folders || []).find((f) => f.name.toLowerCase() === stripped.toLowerCase() || f.path.toLowerCase() === stripped.toLowerCase());
      return exact ? exact.path : (hit.folders?.[0]?.path || stripped);
    }
  }
  return null;
}

chrome.bookmarks?.onCreated.addListener(async (_id, node) => {
  try {
    if (!node || !node.url) return;
    if (!node.url.startsWith('http://') && !node.url.startsWith('https://')) return;
    const targetFolder = await resolveDropTarget(node);
    if (!targetFolder) return;
    const res = await saveBookmarkToVault(node.url, node.title || '', targetFolder);
    if (res && res.ok) {
      await chrome.bookmarks.remove(node.id).catch(() => {});
    }
  } catch {}
});

async function setupMagicDropFolders() {
  if (!chrome.bookmarks) return { ok: false, error: 'Bookmarks API unavailable' };
  const tree = await chrome.bookmarks.getTree();
  const rootChildren = tree?.[0]?.children || [];
  const barNode = rootChildren.find((c) => c.id === '1' || c.id === 'toolbar_____') || rootChildren[0];
  if (!barNode) return { ok: false, error: 'Bookmarks bar not found' };

  const barItems = await chrome.bookmarks.getChildren(barNode.id);
  let dropRoot = barItems.find((b) => !b.url && b.title === DROP_ROOT_NAME);
  if (!dropRoot) {
    dropRoot = await chrome.bookmarks.create({ parentId: barNode.id, title: DROP_ROOT_NAME });
  }

  const existingSubs = new Set((await chrome.bookmarks.getChildren(dropRoot.id)).map((c) => c.title));
  const topRes = await searchCompanionFolders('', 25);
  const candidates = [];
  for (const f of topRes.folders || []) {
    // Prefer second-level collections under Bookmarks Bar / Lesezeichenleiste or top roots
    const depth = f.path.split('/').length;
    if (depth <= 2 && !candidates.includes(f.name)) candidates.push(f.name);
    if (candidates.length >= 15) break;
  }

  let created = 0;
  for (const cname of candidates) {
    if (!existingSubs.has(cname)) {
      await chrome.bookmarks.create({ parentId: dropRoot.id, title: cname });
      existingSubs.add(cname);
      created += 1;
    }
  }
  return { ok: true, rootId: dropRoot.id, created, totalSubfolders: existingSubs.size };
}

async function checkExtensionAutoReload() {
  try {
    // Store-installed extensions are auto-updated natively by Chrome/Comet/Firefox
    const mf = chrome.runtime.getManifest();
    if (mf.update_url || mf.browser_specific_settings?.gecko?.update_url) {
      return { reloaded: false, storeManaged: true };
    }
    const settings = await getSettings();
    if (!settings.companionEnabled || !settings.companionUrl) return { reloaded: false };
    const base = settings.companionUrl.replace(/\/$/, '');
    const ctrl = new AbortController();
    setTimeout(() => ctrl.abort(), 1800);
    const resp = await fetch(`${base}/api/bridge/status`, { signal: ctrl.signal });
    if (!resp.ok) return { reloaded: false };
    const data = await resp.json();
    const fp = String(data?.extension_fingerprint || '').trim();
    if (!fp) return { reloaded: false };

    const st = await chrome.storage.local.get(['extLastFingerprint', 'extLastReloadFp', 'extLastReloadAt']);
    if (!st.extLastFingerprint) {
      await chrome.storage.local.set({ extLastFingerprint: fp });
      return { reloaded: false, initialized: true, fp };
    }
    if (st.extLastFingerprint === fp) {
      return { reloaded: false, fp };
    }
    // Loop-proof guard: never reload twice for the same fingerprint and enforce 60s cooldown
    if (st.extLastReloadFp === fp) {
      await chrome.storage.local.set({ extLastFingerprint: fp });
      return { reloaded: false, fp };
    }
    if (Date.now() - (st.extLastReloadAt || 0) < 60000) {
      return { reloaded: false, cooldown: true };
    }

    await chrome.storage.local.set({
      extLastFingerprint: fp,
      extLastReloadFp: fp,
      extLastReloadAt: Date.now()
    });
    chrome.runtime.reload();
    return { reloaded: true, fp };
  } catch {
    return { reloaded: false };
  }
}

// --- Event Listeners ---

chrome.runtime.onInstalled.addListener(async () => {
  chrome.alarms.create('ramGuardTick', { periodInMinutes: 1 });
  chrome.alarms.create('crashSnapshotTick', { periodInMinutes: 10 });
  chrome.alarms.create('extUpdateTick', { periodInMinutes: 5 });
  await updateBadge();
  setupContextMenus();
  await syncProtectedTabsToCompanion();
  await checkExtensionAutoReload();
});

chrome.runtime.onStartup.addListener(async () => {
  chrome.alarms.create('ramGuardTick', { periodInMinutes: 1 });
  chrome.alarms.create('crashSnapshotTick', { periodInMinutes: 10 });
  chrome.alarms.create('extUpdateTick', { periodInMinutes: 5 });
  await updateBadge();
  setupContextMenus();
  await syncProtectedTabsToCompanion();
  await checkExtensionAutoReload();
});

chrome.alarms.onAlarm.addListener((alarm) => {
  if (alarm.name === 'ramGuardTick') runRamGuardTick();
  else if (alarm.name === 'crashSnapshotTick') runCrashSnapshotTick();
  else if (alarm.name === 'extUpdateTick') checkExtensionAutoReload();
});

chrome.tabs.onActivated.addListener(async ({ tabId }) => {
  await touchTab(tabId);
  syncProtectedTabsToCompanion();
  setTimeout(async () => {
    try {
      const tab = await chrome.tabs.get(tabId);
      await captureActiveTabPreview(tab);
    } catch {}
  }, 600);
});

chrome.tabs.onUpdated.addListener(async (tabId, changeInfo, tab) => {
  if (changeInfo.audible !== undefined || changeInfo.pinned !== undefined) {
    if (changeInfo.audible) await touchTab(tabId);
    syncProtectedTabsToCompanion();
  }
  if (changeInfo.status === 'complete' && tab.active) {
    await touchTab(tabId);
    setTimeout(() => captureActiveTabPreview(tab), 800);
  }
});

chrome.tabs.onCreated.addListener(() => updateBadge());
chrome.tabs.onRemoved.addListener(async (tabId) => {
  await deleteLiveThumb(tabId);
  await updateBadge();
});

// Keyboard commands
chrome.commands.onCommand.addListener(async (cmd) => {
  if (cmd === 'open-board') {
    await openOrFocusBoard();
  } else if (cmd === 'freeze-current') {
    const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
    if (tab) await freezeSingleTab(tab, '', 'Schnell-Freeze', true);
  } else if (cmd === 'freeze-inactive') {
    await manualOffloadNow();
  }
});

// Omnibox (`gt <suchbegriff>` directly in Chrome address bar!)
chrome.omnibox.onInputChanged.addListener(async (text, suggest) => {
  const q = text.trim().toLowerCase();
  if (!q) return;
  const [live, ghosts] = await Promise.all([chrome.tabs.query({}), getAllGhostTabs()]);
  const out = [];
  const escXml = (s) => String(s || '').replace(/[<>&'"]/g, (c) => ({ '<': '&lt;', '>': '&gt;', '&': '&amp;', "'": '&apos;', '"': '&quot;' }[c]));

  for (const t of live) {
    if (isSpecialUrl(t.url)) continue;
    if ((`${t.title} ${t.url}`).toLowerCase().includes(q)) {
      out.push({
        content: `live:${t.windowId}:${t.id}`,
        description: `⚡ LIVE: ${escXml(t.title)} — <url>${escXml(extractDomain(t.url))}</url>`
      });
      if (out.length >= 4) break;
    }
  }
  for (const g of ghosts) {
    if ((`${g.title} ${g.url} ${g.excerpt} ${g.notes} ${(g.tags || []).join(' ')}`).toLowerCase().includes(q)) {
      out.push({
        content: `ghost:${g.id}`,
        description: `👻 GHOST: ${escXml(g.title)} — <dim>${escXml(g.domain)}</dim>`
      });
      if (out.length >= 9) break;
    }
  }
  suggest(out);
});

chrome.omnibox.onInputEntered.addListener(async (text) => {
  if (text.startsWith('live:')) {
    const [, wid, tid] = text.split(':');
    await chrome.windows.update(Number(wid), { focused: true });
    await chrome.tabs.update(Number(tid), { active: true });
  } else if (text.startsWith('ghost:')) {
    await thawGhostTab(text.slice(6), false);
  } else {
    await chrome.tabs.create({ url: `${BOARD_URL}?q=${encodeURIComponent(text)}` });
  }
});

// Message Router for Popup / Board / Side Panel
chrome.runtime.onMessage.addListener((msg, _sender, sendResponse) => {
  (async () => {
    try {
      switch (msg.type) {
        case 'OPEN_BOARD':
          await openOrFocusBoard(String(msg.query || ''), !!msg.selectMode);
          return { ok: true };
        case 'FREEZE_CURRENT_TAB': {
          const [tab] = await chrome.tabs.query({ active: true, lastFocusedWindow: true });
          const saved = tab ? await freezeSingleTab(tab, msg.workspaceId || '', msg.workspaceName || 'Geparkt', true) : null;
          return { ok: !!saved, saved };
        }
        case 'FREEZE_TAB_ID': {
          const tab = await chrome.tabs.get(msg.tabId);
          const saved = await freezeSingleTab(tab, msg.workspaceId || '', msg.workspaceName || 'Geparkt', msg.closeAfter !== false);
          return { ok: !!saved, saved };
        }
        case 'FREEZE_WINDOW':
          return { ok: true, ...(await freezeWindow(msg.windowId, msg.name || '', msg.closeAfter !== false)) };
        case 'FREEZE_INACTIVE_WINDOWS':
          return { ok: true, ...(await freezeInactiveWindows()) };
        case 'MANUAL_OFFLOAD_NOW':
          return { ok: true, ...(await manualOffloadNow(String(msg.mode || ''), Number(msg.windowId || 0) || null)) };
        case 'SNAPSHOT_ALL_WINDOWS': {
          const wins = await chrome.windows.getAll({ windowTypes: ['normal'] });
          let saved = 0;
          for (const w of wins) {
            const r = await freezeWindow(w.id, '', false);
            saved += r.saved;
          }
          return { ok: true, saved, windows: wins.length };
        }
        case 'THAW_TAB':
          return await thawGhostTab(msg.id, !!msg.newWindow, !!msg.background, msg.popFromGhost !== false);
        case 'OPEN_URLS_WINDOW': {
          const tabs = Array.isArray(msg.tabs) && msg.tabs.length
            ? msg.tabs
            : (msg.urls || []).map((url) => ({ url }));
          const valid = tabs.filter((t) => typeof t?.url === 'string' && (t.url.startsWith('http://') || t.url.startsWith('https://')));
          if (!valid.length) return { ok: false, opened: 0, slept: 0, openedUrls: [] };
          if (msg.newWindow !== false) {
            const res = await restoreWindowBatch(
              [{ label: String(msg.label || ''), tabs: valid, activeIndex: msg.activeIndex }],
              { sleepInactive: !!msg.sleepInactive, sleepAll: !!msg.sleepAll, focusLast: !msg.background }
            );
            return { ok: res.ok, opened: res.openedTabs, slept: res.sleptTabs, openedUrls: res.openedUrls };
          }
          let slept = 0;
          const openedUrls = [];
          for (const t of valid) {
            const tb = await chrome.tabs.create({ url: t.url, active: false, pinned: !!t.pinned });
            if (tb) openedUrls.push(t.url);
            if (msg.sleepInactive && tb?.id) {
              scheduleTabDiscard(tb.id);
              slept++;
            }
          }
          return { ok: true, opened: openedUrls.length, slept, openedUrls };
        }
        case 'RESTORE_WINDOW_BATCH':
          return await restoreWindowBatch(msg.windows || [], {
            sleepInactive: msg.sleepInactive !== false,
            sleepAll: !!msg.sleepAll,
            focusLast: !!msg.focusLast
          });
        case 'OPEN_URL': {
          const u = String(msg.url || '');
          if (!u.startsWith('http://') && !u.startsWith('https://')) return { ok: false, error: 'Invalid URL' };
          const tab = await chrome.tabs.create({ url: u, active: !msg.background });
          return { ok: true, tabId: tab?.id };
        }
        case 'CHECK_EXT_UPDATE':
          return await checkExtensionAutoReload();
        case 'SEARCH_FOLDERS':
          return await searchCompanionFolders(String(msg.q || ''), Number(msg.limit || 30));
        case 'LIST_FOLDERS':
          return await listCompanionFolders(String(msg.prefix || ''), Number(msg.limit || 60));
        case 'GET_RECENT_FOLDERS':
          return { ok: true, folders: await getRecentFolders() };
        case 'SAVE_BOOKMARK_TO_FOLDER':
          return await saveBookmarkToVault(msg.url, msg.title || '', msg.folder || '');
        case 'SETUP_DROP_FOLDERS':
          return await setupMagicDropFolders();
        case 'CONTEXT_SWAP':
          return await contextSwapWorkspace(msg.workspaceId, msg.freezeCurrent !== false, !!msg.sleepInactive, !!msg.sleepAll);
        case 'DEDUP_TABS':
          return { ok: true, ...(await deduplicateOpenTabs()) };
        case 'DISCARD_INACTIVE':
          return { ok: true, ...(await discardAllInactiveTabs()) };
        case 'MERGE_ALL_WINDOWS':
          return { ok: true, ...(await mergeAllWindows()) };
        case 'RESTORE_SNAPSHOT': {
          const snap = msg.snapshot || {};
          const windowSpecs = (snap.windows || []).map((w) => {
            const tabs = w.tabs || [];
            const activeIdx = tabs.findIndex((t) => t.active);
            return {
              tabs: tabs.map((t) => ({ url: t.url, title: t.title || t.url, pinned: !!t.pinned, active: !!t.active })),
              activeIndex: activeIdx >= 0 ? activeIdx : 0
            };
          });
          const res = await restoreWindowBatch(windowSpecs, {
            sleepInactive: msg.sleepInactive !== false,
            sleepAll: !!msg.sleepAll,
            focusLast: false
          });
          return { ok: res.ok, opened: res.openedTabs, windows: res.openedWindows, slept: res.sleptTabs, openedUrls: res.openedUrls };
        }
        default:
          return { ok: false, error: 'Unknown message type' };
      }
    } catch (e) {
      return { ok: false, error: String(e?.message || e) };
    }
  })().then(sendResponse);
  return true;
});
