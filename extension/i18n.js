/**
 * Ghost-Tab OS Extension — DE/EN Internationalization Helper
 * Auto-detects browser UI language (`de` or `en`), allows instant manual toggle,
 * and persists selection cleanly to both localStorage and chrome.storage.local.
 */

export const DICT = {
  de: {
    searchPlaceholder: 'Suche über Live-Tabs, Ghost-Tabs, Notizen & Seitentext (⌘K)...',
    freezeInactive: '❄️ Inaktive einfrieren',
    cards: '🃏 Karten',
    list: '☰ Liste',
    themeTitle: 'Hell / Dunkel',
    langTitle: 'Sprache wechseln (Deutsch / English)',
    closeSidePanelTitle: 'Side-Panel schließen (Esc)',
    spGhost: '👻 Ghost',
    spLive: '⚡ Live',
    spAnalytics: '📊 Top',
    spSpaces: '📦 Spaces',
    spRecovery: '🛡 Recovery',
    sbViews: 'Ansichten',
    navGhost: 'Ghost-Tabs',
    navLive: 'Live-Tabs',
    navWorkspaces: 'Workspaces',
    navAnalytics: 'Top-Domains',
    domTitle: '📊 Top-Domains nach Aufrufen',
    domSub: 'Gruppiert nach Basis-Domain (eTLD+1) aus lokalem Verlauf',
    domFilterPh: 'Basis-Domain filtern (z. B. google.de, x.com)…',
    domSortDesc: '↓ Meiste Aufrufe',
    domSortAsc: '↑ Wenigste Aufrufe',
    domEmpty: 'Keine Aufrufe für diesen Zeitraum / Filter gefunden.',
    domPermTitle: 'Lokalen Browser-Verlauf einmalig freigeben',
    domPermDesc: 'Für Top-Domains im Standalone-Modus benötigt die Extension optionalen Lesezugriff auf chrome.history. Die Auswertung läuft 100 % lokal im Browser — nichts wird gesendet.',
    domPermBtn: '🔓 Verlauf lokal freigeben',
    domSrcComp: 'Quelle: Companion (Voll-Verlauf)',
    domSrcHist: 'Quelle: Browser-Verlauf',
    navSnapshots: 'Crash-Recovery',
    navSettings: 'Einstellungen',
    sbWorkspacesDrop: 'Workspaces (Drag & Drop)',
    sbTopics: 'Themen',
    standalone: '⚪ Standalone',
    obsidianSync: '📝 Obsidian-Digest syncen',
    snapshotAll: '📸 Snapshot alle Fenster',
    discardInactive: '💤 Inaktive schlafen legen',
    dedupTabs: '🧹 Doppelte Tabs schließen',
    mergeWindows: '🪟 Alle Fenster zusammenfassen',
    newWsBtn: '＋ Neuer Workspace',
    autoFreezeOn: '🤖 Auto-Freeze: AN ({min}m)',
    autoFreezeOff: '🤖 Auto-Freeze: AUS',
    toastAutoFreezeOn: '🤖 Auto-Freeze aktiviert ({min} Min)',
    toastAutoFreezeOff: '⏸ Auto-Freeze pausiert',
    liveTabsPill: '{n} Tabs ({d} 💤)',
    openTabsPill: '{n} offene Tabs',
    movedToWs: 'Verschoben nach „{name}“',
    companionTitle: '🟢 Companion v{v} ({bm} BM)',
    justMin: 'vor {m} Min',
    justHr: 'vor {h} Std',
    bucketToday: 'Heute',
    bucketYesterday: 'Gestern',
    bucketWeek: 'Diese Woche',
    bucketOlder: 'Älter',
    bucketSaved: 'Gespeichert',
    btnAddTab: '+ Tab',
    btnAddTabTitle: 'Im Hintergrund öffnen & aus Seitenleiste entfernen',
    btnJumpTitle: 'Öffnen, sofort wechseln & aus Seitenleiste entfernen',
    btnGroupTitle: 'Ganze Tab-Gruppe ({n} Tabs) als Browser-Konstellation ansehen & öffnen',
    btnNoteTitle: 'Notiz bearbeiten',
    notePrompt: 'Notiz zu diesem Tab:',
    btnPinTitle: 'Anpinnen',
    btnDeleteTitle: 'Löschen',
    toastThawedBg: '🧲 Geöffnet & aus Leiste entfernt: {name}',
    toastThawedFg: '🔥 Geöffnet & aus Leiste entfernt!',
    toastNoMoreGroup: 'Keine weiteren Tabs in dieser Gruppe',
    btnOpenThisTab: '+ Diesen Tab öffnen',
    btnOpenAllWin: '🪟 Alle {n} als Fenster öffnen',
    confirmOpenAllWin: 'Alle {n} Tabs gemeinsam in einem neuen Fenster öffnen?',
    toastConRestored: '🪟 Ganze Konstellation ({n} Tabs) wiederhergestellt!',
    toastAllActivated: '✅ Alle sichtbaren Tabs wurden bereits aktiviert',
    btnBgOn: '🧲 Hintergrund: AN',
    btnBgOff: '↗ Fokus-Sprung',
    btnBgTitle: 'Wenn AN, öffnen sich Tabs im Hintergrund und du bleibst in der Übersicht',
    btnNext: '⏭ Nächster ({n})',
    btnResetMarksTitle: 'Aktiviert-Markierungen zurücksetzen',
    searchTitle: '🔍 Suche: „{q}“',
    searchSubComp: '{n} lokale Ghost-Tabs + Companion-SQLite-Vault ({bm} Bookmarks)',
    searchSubLocal: '{n} Treffer in deinem lokalen IndexedDB-Vault',
    searchCompDivider: '🟢 Companion Vault (Bookmarks & Archiv) · {n} in {ms} ms',
    ghostTitle: '👻 Ghost-Tabs',
    ghostSubComp: 'Lokale + Companion-Ghost-Tabs · Klick sammelt im Hintergrund, ⏭ öffnet der Reihe nach',
    ghostSubLocal: 'Eingefrorene Seiten mit echten WebP-Vorschaubildern · 0 MB Browser-RAM',
    topicLabel: 'Thema #{tag}',
    clearFilter: '✕ Filter aufheben',
    liveTitle: '⚡ Live-Tabs',
    liveSub: '{n} offene Tabs · Klick fokussiert, ❄️ friert mit Screenshot ein',
    windowHead: 'Fenster {i} ({n} Tabs)',
    freezeWinBtn: '❄️ Fenster einfrieren',
    toastWinFrozen: '❄️ Fenster {i} eingefroren!',
    toastTabFrozen: '❄️ Tab eingefroren!',
    wsTitle: '📦 Workspaces & Context-Swap',
    wsSub: 'Wechsle ganze Arbeitsfenster mit 1 Klick — inaktive Projekte verbrauchen 0 MB RAM',
    wsEmpty: 'Noch keine Workspaces. Friere ein Fenster ein oder klicke links auf „＋ Neuer Workspace“.',
    btnContextSwap: '🔄 Context-Swap',
    btnNewWindow: '🔥 Neues Fenster',
    btnCardsShort: '👁 Karten',
    toastCtxSwap: '🔄 {n} Tabs inkl. Tab-Gruppen geöffnet!',
    toastOpened: '🔥 {n} Tabs geöffnet!',
    snapTitle: '🛡 Auto Crash-Recovery',
    snapSub: 'Automatische Sicherheits-Snapshots aller Fenster alle 10 Minuten',
    snapEmpty: 'Der erste automatische Snapshot wird in wenigen Minuten angelegt.',
    snapMeta: '{w} Fenster · {t} Tabs',
    snapRestoreBtn: '♻️ Alle Fenster wiederherstellen',
    toastSnapRestored: '♻️ {n} Tabs wiederhergestellt!',
    setTitle: '⚙️ Einstellungen & Backup',
    setSub: '2-Stufen-RAM-Schutz · 100 % lokal gespeichert',
    setStage1Label: '<strong>Stufe 1: Auto Soft-Sleep</strong> (natives chrome.tabs.discard — 0 MB RAM, Tab bleibt sichtbar)',
    setStage1Min: 'Stufe 1 nach Minuten',
    setStage2Label: '<strong>Stufe 2: Auto Ghost-Freeze</strong> (Screenshot speichern + Tab in IndexedDB verschieben)',
    setStage2Min: 'Stufe 2 nach Minuten',
    setShotsLabel: 'Echte Seiten-Vorschaubilder (WebP, ~15 KB/Tab) aufnehmen',
    setPinLabel: 'Angepinnte Tabs schützen',
    setAudLabel: 'Tabs mit Audio/Video schützen',
    setWlLabel: 'Whitelist-Domains (eine pro Zeile)',
    setSave: '💾 Speichern',
    setExpJson: '⬇️ JSON-Backup exportieren',
    setExpMd: '📝 Als Obsidian Markdown exportieren',
    setExpHtml: '🌐 Netscape Bookmarks (.html) exportieren',
    setImpJson: '⬆️ JSON-Backup importieren',
    spFolders: '🔖 Ordner',
    navFolders: 'Vault-Ordner',
    foldersTitle: '🔖 Vault-Ordner (Drag & Drop)',
    foldersSub: 'Ziehe beliebige Web-Links direkt auf einen Ordner oder speichere den aktiven Tab mit 1 Klick',
    foldersSearchPh: 'Ordner oder Unterordner filtern (z. B. Forschung/Biologie)...',
    foldersDropHint: '💡 Ziehe einen Link von der Webseite (z. B. Reddit-Post) oder Adressleiste direkt auf einen beliebigen Ordner unten — er landet inkl. Titel & Vorschau im Vault!',
    foldersRecent: 'Zuletzt genutzt:',
    foldersSaveCur: '＋ Aktiven Tab',
    foldersOpenVault: 'Im Vault öffnen ↗',
    foldersSavedToast: '✅ Gespeichert in „{folder}“',
    foldersSetupDrop: '📥 Magic Drop-Ordner in Lesezeichenleiste anlegen',
    foldersDropCreated: '📥 {n} Drop-Ordner unter „📥 GTO-Drop“ bereit ({total} gesamt, 0 KB RAM)!',
    foldersOffline: 'Companion (127.0.0.1:4884) nicht erreichbar — gespeicherte Links werden lokal im Vault gesichert.',
    foldersEmpty: 'Keine passenden Vault-Ordner gefunden. Gib oben einen Namen ein oder erstelle per Drop-Ziel einen neuen.',
    popupQuickFolderPh: 'Aktiven Tab in Vault-Ordner speichern…',
    popupSaveTabBtn: 'In Ordner speichern',
    popupSavedTo: '✅ Tab in „{folder}“ gespeichert!',
    toastSaved: '💾 Einstellungen gespeichert!',
    emptyGhosts: 'Noch keine Ghost-Tabs hier. Klicke oben auf „❄️ Inaktive einfrieren“ oder drücke ⌥⇧F auf einem beliebigen Tab!',
    confirmFreezeInactive: 'Alle inaktiven Fenster jetzt einfrieren & schließen?',
    toastFreezeInactive: '❄️ {s} Tabs aus {w} Fenstern eingefroren!',
    toastObsSyncing: '📝 Schreibe Obsidian-Digest...',
    toastObsDone: '✅ {n} Tabs nach Obsidian exportiert!',
    toastObsErr: 'Fehler: {err}',
    btnBackfillThumbs: '🖼️ Vorschaubilder laden',
    toastBackfillStart: '🖼️ Lade fehlende Website-Vorschaubilder nach…',
    toastBackfillDone: '🖼️ {n} neue Vorschaubilder geladen ({checked} geprüft)!',
    toastCompDown: 'Companion nicht erreichbar',
    toastSnapAll: '📸 {s} Tabs aus {w} Fenstern gesichert!',
    toastDiscard: '💤 {n} Tabs schlafen gelegt!',
    toastDedup: '🧹 {n} doppelte Tabs geschlossen!',
    toastMergeWin: '🪟 {t} Tabs aus {w} Fenstern zusammengefasst!',
    toastMergeNone: '✅ Alle Tabs sind bereits in einem Fenster',
    promptNewWs: 'Name für neuen Workspace (z. B. „Projekt X“, „Urlaub“, „Research“):',
    toastNewWs: '📁 Workspace „{name}“ erstellt',
    toastImported: '⬆️ {t} Tabs & {w} Workspaces importiert!',
    toastImportErr: 'Import-Fehler: {err}',
    popupOmniboxHint: 'gt + Tab in Adressleiste',
    popupOpenTabs: 'Offene Tabs',
    popupOpenTabsSleeping: 'Offen ({d} schlafen)',
    popupGhostSub: 'Ghost-Tabs (0 MB RAM)',
    popupSearchPh: 'Schnellsuche über Ghost-Tabs...',
    popupNoHits: 'Keine Ghost-Tabs gefunden.',
    popupBtnBoard: '🧭 Visual Board öffnen',
    popupBtnSidePanel: '◫ Side Panel öffnen',
    popupSidePanelHint: 'Neben Seite',
    popupBtnFreezeCur: '❄️ Aktuellen Tab einfrieren',
    popupBtnFreezeInact: '🧊 Inaktive Fenster einfrieren',
    popupBtnDiscard: '💤 Inaktive Tabs schlafen legen',
    popupBtnDedup: '🧹 Doppelte Tabs schließen',
    popupHintAllWin: 'Alle Fenster',
    popupBtnMergeWin: '🪟 Alle Fenster zusammenfassen',
    popupHintOneWin: '1 Fenster',
    popupNoSidePanel: 'Side Panel nicht unterstützt',
    popupTabFrozen: '❄️ Tab mit Screenshot eingefroren!',
    popupSpecialTab: 'Spezial-Tab kann nicht eingefroren werden',
    popupDiscardMsg: '💤 {n} Tabs in 0-MB-Schlaf versetzt!'
  },
  en: {
    searchPlaceholder: 'Search live tabs, ghost tabs, notes & page text (⌘K)...',
    freezeInactive: '❄️ Freeze inactive',
    cards: '🃏 Cards',
    list: '☰ List',
    themeTitle: 'Light / Dark',
    langTitle: 'Switch language (Deutsch / English)',
    closeSidePanelTitle: 'Close side panel (Esc)',
    spGhost: '👻 Ghost',
    spLive: '⚡ Live',
    spAnalytics: '📊 Top',
    spSpaces: '📦 Spaces',
    spRecovery: '🛡 Recovery',
    sbViews: 'Views',
    navGhost: 'Ghost Tabs',
    navLive: 'Live Tabs',
    navWorkspaces: 'Workspaces',
    navAnalytics: 'Top Domains',
    domTitle: '📊 Top Domains by Visits',
    domSub: 'Grouped by registrable base domain (eTLD+1) locally',
    domFilterPh: 'Filter base domain (e.g. google.de, x.com)…',
    domSortDesc: '↓ Most visits',
    domSortAsc: '↑ Fewest visits',
    domEmpty: 'No visits found for this time range / filter.',
    domPermTitle: 'Grant optional local browser history access',
    domPermDesc: 'In Standalone mode, Top Domains needs optional read access to browser history. Everything stays 100% local on your device.',
    domPermBtn: '🔓 Allow local history access',
    domSrcComp: 'Source: Companion (full history)',
    domSrcHist: 'Source: Browser history',
    navSnapshots: 'Crash Recovery',
    navSettings: 'Settings',
    sbWorkspacesDrop: 'Workspaces (Drag & Drop)',
    sbTopics: 'Topics',
    standalone: '⚪ Standalone',
    obsidianSync: '📝 Sync Obsidian Digest',
    snapshotAll: '📸 Snapshot all windows',
    discardInactive: '💤 Sleep inactive tabs',
    dedupTabs: '🧹 Close duplicate tabs',
    mergeWindows: '🪟 Merge all windows',
    newWsBtn: '＋ New Workspace',
    autoFreezeOn: '🤖 Auto-Freeze: ON ({min}m)',
    autoFreezeOff: '🤖 Auto-Freeze: OFF',
    toastAutoFreezeOn: '🤖 Auto-Freeze enabled ({min} min)',
    toastAutoFreezeOff: '⏸ Auto-Freeze paused',
    liveTabsPill: '{n} tabs ({d} 💤)',
    openTabsPill: '{n} open tabs',
    movedToWs: 'Moved to "{name}"',
    companionTitle: '🟢 Companion v{v} ({bm} BM)',
    justMin: '{m}m ago',
    justHr: '{h}h ago',
    bucketToday: 'Today',
    bucketYesterday: 'Yesterday',
    bucketWeek: 'This Week',
    bucketOlder: 'Older',
    bucketSaved: 'Saved',
    btnAddTab: '+ Tab',
    btnAddTabTitle: 'Open in background & remove from sidebar',
    btnJumpTitle: 'Open, switch immediately & remove from sidebar',
    btnGroupTitle: 'Preview & restore full tab group ({n} tabs) as browser constellation',
    btnNoteTitle: 'Edit note',
    notePrompt: 'Note for this tab:',
    btnPinTitle: 'Pin',
    btnDeleteTitle: 'Delete',
    toastThawedBg: '🧲 Opened & removed from list: {name}',
    toastThawedFg: '🔥 Opened & removed from list!',
    toastNoMoreGroup: 'No other tabs in this group',
    btnOpenThisTab: '+ Open this tab',
    btnOpenAllWin: '🪟 Open all {n} in window',
    confirmOpenAllWin: 'Open all {n} tabs together in a new window?',
    toastConRestored: '🪟 Restored whole constellation ({n} tabs)!',
    toastAllActivated: '✅ All visible tabs are already activated',
    btnBgOn: '🧲 Background: ON',
    btnBgOff: '↗ Jump to tab',
    btnBgTitle: 'When ON, clicked tabs open in background so you stay in the overview',
    btnNext: '⏭ Next ({n})',
    btnResetMarksTitle: 'Reset activated markers',
    searchTitle: '🔍 Search: "{q}"',
    searchSubComp: '{n} local ghost tabs + Companion SQLite vault ({bm} bookmarks)',
    searchSubLocal: '{n} matches in your local IndexedDB vault',
    searchCompDivider: '🟢 Companion Vault (Bookmarks & Archive) · {n} in {ms} ms',
    ghostTitle: '👻 Ghost Tabs',
    ghostSubComp: 'Local + Companion Ghost Tabs · click collects in background, ⏭ steps through',
    ghostSubLocal: 'Frozen pages with real WebP previews · 0 MB browser RAM',
    topicLabel: 'Topic #{tag}',
    clearFilter: '✕ Clear filter',
    liveTitle: '⚡ Live Tabs',
    liveSub: '{n} open tabs · click to focus, ❄️ freezes with screenshot',
    windowHead: 'Window {i} ({n} tabs)',
    freezeWinBtn: '❄️ Freeze window',
    toastWinFrozen: '❄️ Window {i} frozen!',
    toastTabFrozen: '❄️ Tab frozen!',
    wsTitle: '📦 Workspaces & Context-Swap',
    wsSub: 'Switch entire browser windows in 1 click — inactive projects use 0 MB RAM',
    wsEmpty: 'No workspaces yet. Freeze a window or click "+ New Workspace" on the left.',
    btnContextSwap: '🔄 Context-Swap',
    btnNewWindow: '🔥 New Window',
    btnCardsShort: '👁 Cards',
    toastCtxSwap: '🔄 Opened {n} tabs incl. tab groups!',
    toastOpened: '🔥 Opened {n} tabs!',
    snapTitle: '🛡 Auto Crash Recovery',
    snapSub: 'Automatic safety snapshots of all windows every 10 minutes',
    snapEmpty: 'Your first automatic snapshot will be created in a few minutes.',
    snapMeta: '{w} windows · {t} tabs',
    snapRestoreBtn: '♻️ Restore all windows',
    toastSnapRestored: '♻️ Restored {n} tabs!',
    setTitle: '⚙️ Settings & Backup',
    setSub: '2-Stage RAM Guard · 100% stored locally',
    setStage1Label: '<strong>Stage 1: Auto Soft-Sleep</strong> (native chrome.tabs.discard — 0 MB RAM, tab stays visible)',
    setStage1Min: 'Stage 1 after (minutes)',
    setStage2Label: '<strong>Stage 2: Auto Ghost-Freeze</strong> (save screenshot + move tab to IndexedDB)',
    setStage2Min: 'Stage 2 after (minutes)',
    setShotsLabel: 'Capture real webpage previews (WebP, ~15 KB/tab)',
    setPinLabel: 'Protect pinned tabs',
    setAudLabel: 'Protect audible / video tabs',
    setWlLabel: 'Whitelist domains (one per line)',
    setSave: '💾 Save',
    setExpJson: '⬇️ Export JSON backup',
    setExpMd: '📝 Export as Obsidian Markdown',
    setExpHtml: '🌐 Export Netscape Bookmarks (.html)',
    setImpJson: '⬆️ Import JSON backup',
    spFolders: '🔖 Folders',
    navFolders: 'Vault Folders',
    foldersTitle: '🔖 Vault Folders (Drag & Drop)',
    foldersSub: 'Drag any webpage link onto a folder or save the active tab with 1 click',
    foldersSearchPh: 'Filter folders or subfolders (e.g. Research/Biology)...',
    foldersDropHint: '💡 Drag any link from the page or address bar directly onto any folder below — it is archived cleanly with title & preview.',
    foldersRecent: 'Recent:',
    foldersSaveCur: '＋ Active tab',
    foldersOpenVault: 'Open in Vault ↗',
    foldersSavedToast: '✅ Saved to “{folder}”',
    foldersSetupDrop: '📥 Setup Magic Drop Folders in Bookmarks Bar',
    foldersDropCreated: '📥 {n} Drop folders ready under “📥 GTO-Drop” ({total} total, 0 KB RAM)!',
    foldersOffline: 'Companion (127.0.0.1:4884) unreachable — links will be saved locally.',
    foldersEmpty: 'No matching Vault folders found yet.',
    popupQuickFolderPh: 'Save active tab to Vault folder…',
    popupSaveTabBtn: 'Save to folder',
    popupSavedTo: '✅ Tab saved to “{folder}”!',
    toastSaved: '💾 Settings saved!',
    emptyGhosts: 'No ghost tabs here yet. Click "❄️ Freeze inactive" above or press ⌥⇧F on any tab!',
    confirmFreezeInactive: 'Freeze & close all inactive windows now?',
    toastFreezeInactive: '❄️ Froze {s} tabs from {w} windows!',
    toastObsSyncing: '📝 Writing Obsidian digest...',
    toastObsDone: '✅ Exported {n} tabs to Obsidian!',
    toastObsErr: 'Error: {err}',
    btnBackfillThumbs: '🖼️ Fetch thumbnails',
    toastBackfillStart: '🖼️ Fetching missing website thumbnails…',
    toastBackfillDone: '🖼️ Added {n} new thumbnails ({checked} checked)!',
    toastCompDown: 'Companion unreachable',
    toastSnapAll: '📸 Saved {s} tabs from {w} windows!',
    toastDiscard: '💤 Put {n} tabs to sleep!',
    toastDedup: '🧹 Closed {n} duplicate tabs!',
    toastMergeWin: '🪟 Merged {t} tabs from {w} windows!',
    toastMergeNone: '✅ All tabs are already in one window',
    promptNewWs: 'Name for new workspace (e.g. "Project X", "Travel", "Research"):',
    toastNewWs: '📁 Workspace "{name}" created',
    toastImported: '⬆️ Imported {t} tabs & {w} workspaces!',
    toastImportErr: 'Import error: {err}',
    popupOmniboxHint: 'gt + Tab in address bar',
    popupOpenTabs: 'Open Tabs',
    popupOpenTabsSleeping: 'Open ({d} asleep)',
    popupGhostSub: 'Ghost Tabs (0 MB RAM)',
    popupSearchPh: 'Quick search Ghost Tabs...',
    popupNoHits: 'No Ghost Tabs found.',
    popupBtnBoard: '🧭 Open Visual Board',
    popupBtnSidePanel: '◫ Open Side Panel',
    popupSidePanelHint: 'Beside page',
    popupBtnFreezeCur: '❄️ Freeze current tab',
    popupBtnFreezeInact: '🧊 Freeze inactive windows',
    popupBtnDiscard: '💤 Sleep inactive tabs',
    popupBtnDedup: '🧹 Close duplicate tabs',
    popupHintAllWin: 'All windows',
    popupBtnMergeWin: '🪟 Merge all windows',
    popupHintOneWin: '1 window',
    popupNoSidePanel: 'Side Panel not supported',
    popupTabFrozen: '❄️ Tab frozen with screenshot!',
    popupSpecialTab: 'Special tab cannot be frozen',
    popupDiscardMsg: '💤 Put {n} tabs into 0-MB sleep!'
  }
};

export function detectDefaultLang() {
  const uiLang = (globalThis.chrome?.i18n?.getUILanguage?.() || globalThis.navigator?.language || 'en').toLowerCase();
  return uiLang.startsWith('de') ? 'de' : 'en';
}

export function getLang(explicitLang = '') {
  if (explicitLang === 'de' || explicitLang === 'en') return explicitLang;
  try {
    const saved = globalThis.localStorage?.getItem('gt_lang');
    if (saved === 'de' || saved === 'en') return saved;
  } catch {}
  return detectDefaultLang();
}

export function setLang(lang) {
  const next = lang === 'en' ? 'en' : 'de';
  try {
    globalThis.localStorage?.setItem('gt_lang', next);
  } catch {}
  return next;
}

export function t(key, vars = {}, langOverride = '') {
  const lang = getLang(langOverride);
  let str = DICT[lang]?.[key] ?? DICT.en[key] ?? DICT.de[key] ?? key;
  if (vars && typeof vars === 'object') {
    for (const [k, v] of Object.entries(vars)) {
      str = str.replaceAll(`{${k}}`, String(v ?? ''));
    }
  }
  return str;
}

export function applyI18nDOM(root = document, langOverride = '') {
  const lang = getLang(langOverride);
  if (root === document && document.documentElement) {
    document.documentElement.lang = lang;
  }
  root.querySelectorAll('[data-i18n]').forEach((el) => {
    const key = el.getAttribute('data-i18n');
    if (key) el.textContent = t(key, {}, lang);
  });
  root.querySelectorAll('[data-i18n-placeholder]').forEach((el) => {
    const key = el.getAttribute('data-i18n-placeholder');
    if (key) el.setAttribute('placeholder', t(key, {}, lang));
  });
  root.querySelectorAll('[data-i18n-title]').forEach((el) => {
    const key = el.getAttribute('data-i18n-title');
    if (key) el.setAttribute('title', t(key, {}, lang));
  });
  const btn = root.getElementById ? root.getElementById('btnLang') : root.querySelector('#btnLang');
  if (btn) btn.textContent = lang.toUpperCase();
  return lang;
}

export function fmtTimeLocalized(ms, langOverride = '') {
  if (!ms) return '';
  const lang = getLang(langOverride);
  const diff = (Date.now() - ms) / 1000;
  if (diff < 3600) return t('justMin', { m: Math.max(1, Math.round(diff / 60)) }, lang);
  if (diff < 86400) return t('justHr', { h: Math.round(diff / 3600) }, lang);
  return new Date(ms).toLocaleDateString(lang === 'de' ? 'de-DE' : 'en-US', {
    day: '2-digit',
    month: '2-digit',
    year: '2-digit'
  });
}

export function timeBucketLocalized(ms, langOverride = '') {
  const lang = getLang(langOverride);
  if (!ms) return t('bucketSaved', {}, lang);
  const today = new Date();
  today.setHours(0, 0, 0, 0);
  const d = new Date(ms);
  d.setHours(0, 0, 0, 0);
  const days = Math.round((today - d) / 86400000);
  if (days <= 0) return t('bucketToday', {}, lang);
  if (days === 1) return t('bucketYesterday', {}, lang);
  if (days <= 7) return t('bucketWeek', {}, lang);
  return t('bucketOlder', {}, lang);
}
