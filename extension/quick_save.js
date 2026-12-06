(() => {
  if (window.__GTO_QUICK_SAVE_READY__) return;
  window.__GTO_QUICK_SAVE_READY__ = true;

  const STRINGS = {
    de: {
      heading: 'In Ghost-Tab Vault speichern',
      titlePh: 'Seitentitel (optional)',
      searchPh: 'Ordner oder Unterordner suchen (z. B. Forschung/Biologie)...',
      recent: 'Zuletzt:',
      createNew: '＋ Neuen Ordner erstellen:',
      noMatch: 'Tippe einen Ordnernamen ein oder wähle einen Vorschlag.',
      hint: '↑↓ wählen · ↵ speichern · Esc schließen',
      saved: '✅ Gespeichert in „{folder}“',
      saving: '⏳ Speichere…',
      errPrefix: '❌ Fehler:',
      offlineNote: 'Companion offline — als lokaler Ghost-Tab gesichert',
    },
    en: {
      heading: 'Save to Ghost-Tab Vault',
      titlePh: 'Link title (optional)',
      searchPh: 'Search folder or subfolder (e.g. Research/Biology)...',
      recent: 'Recent:',
      createNew: '＋ Create & save in new folder:',
      noMatch: 'Type any folder name or pick a suggestion.',
      hint: '↑↓ select · ↵ save · Esc close',
      saved: '✅ Saved to “{folder}”',
      saving: '⏳ Saving…',
      errPrefix: '❌ Error:',
      offlineNote: 'Companion offline — saved locally as Ghost-Tab',
    },
  };

  let activeHost = null;

  function closeModal() {
    if (activeHost) {
      activeHost.remove();
      activeHost = null;
    }
  }

  function showModal(payload) {
    closeModal();
    const lang = payload.lang === 'en' ? 'en' : 'de';
    const S = STRINGS[lang];
    const targetUrl = String(payload.url || window.location.href || '');
    const initTitle = String(payload.title || '').trim();

    const host = document.createElement('div');
    host.id = 'gto-quicksave-host';
    host.style.cssText = 'position:fixed;inset:0;z-index:2147483647;';
    const root = host.attachShadow({ mode: 'open' });

    const dark = window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)').matches;
    const bg = dark ? '#171e2c' : '#ffffff';
    const bgSoft = dark ? '#1d2638' : '#f8fafc';
    const border = dark ? '#2a364d' : '#cbd5e1';
    const text = dark ? '#eef2f8' : '#0f172a';
    const muted = dark ? '#8b9bb4' : '#64748b';
    const accent = dark ? '#60a5fa' : '#2563eb';
    const accentSoft = dark ? 'rgba(96,165,250,0.16)' : '#eff6ff';

    root.innerHTML = `
      <style>
        * { box-sizing: border-box; font-family: -apple-system, BlinkMacSystemFont, "SF Pro Text", "Inter", system-ui, sans-serif; }
        .backdrop {
          position: fixed; inset: 0; background: rgba(15, 23, 42, 0.44);
          backdrop-filter: blur(4px); display: flex; justify-content: center; align-items: flex-start;
          padding-top: min(11vh, 88px); padding-left: 16px; padding-right: 16px;
        }
        .panel {
          width: min(520px, 100%); background: ${bg}; color: ${text};
          border: 1px solid ${border}; border-radius: 15px;
          box-shadow: 0 24px 60px rgba(15, 23, 42, 0.35);
          overflow: hidden;
        }
        .head {
          display: flex; align-items: center; justify-content: space-between; gap: 10px;
          padding: 12px 15px; background: ${bgSoft}; border-bottom: 1px solid ${border};
        }
        .brand { display: flex; align-items: center; gap: 8px; font-weight: 700; font-size: 14px; }
        .brand img { width: 22px; height: 22px; border-radius: 6px; display: block; }
        .close {
          background: transparent; border: none; color: ${muted}; cursor: pointer;
          font-size: 16px; padding: 2px 6px; border-radius: 6px; line-height: 1;
        }
        .close:hover { background: ${accentSoft}; color: ${text}; }
        .meta { padding: 11px 15px 6px; display: flex; flex-direction: column; gap: 6px; }
        .url {
          font-family: ui-monospace, Menlo, monospace; font-size: 11px; color: ${muted};
          white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
        }
        input {
          width: 100%; background: ${bgSoft}; color: ${text}; border: 1px solid ${border};
          border-radius: 9px; padding: 8px 11px; font-size: 13px; outline: none;
        }
        input:focus { border-color: ${accent}; box-shadow: 0 0 0 3px ${accentSoft}; background: ${bg}; }
        .recent {
          padding: 4px 15px 6px; display: flex; align-items: center; gap: 6px; flex-wrap: wrap;
        }
        .recent-lbl { font-size: 11px; color: ${muted}; font-weight: 600; }
        .chip {
          background: ${accentSoft}; color: ${accent}; border: 1px solid transparent;
          border-radius: 999px; padding: 3px 9px; font-size: 11.5px; font-weight: 600;
          cursor: pointer; max-width: 180px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
        }
        .chip:hover { border-color: ${accent}; }
        .list {
          max-height: 260px; overflow-y: auto; padding: 6px 10px 10px;
          display: flex; flex-direction: column; gap: 4px;
        }
        .item {
          display: flex; align-items: center; justify-content: space-between; gap: 10px;
          padding: 8px 10px; border-radius: 9px; cursor: pointer; font-size: 13px;
          border: 1px solid transparent;
        }
        .item:hover, .item.sel { background: ${accentSoft}; border-color: ${accent}; }
        .item-path {
          white-space: nowrap; overflow: hidden; text-overflow: ellipsis; font-weight: 500;
        }
        .item-cnt {
          font-family: ui-monospace, monospace; font-size: 11px; color: ${muted}; flex-shrink: 0;
        }
        .foot {
          display: flex; align-items: center; justify-content: space-between; gap: 8px;
          padding: 8px 15px; background: ${bgSoft}; border-top: 1px solid ${border};
          font-size: 11.5px; color: ${muted};
        }
        .status { font-weight: 700; color: #059669; }
      </style>
      <div class="backdrop" id="backdrop">
        <div class="panel" id="panel">
          <div class="head">
            <div class="brand">
              <img src="${chrome.runtime.getURL('icons/icon48.png')}" alt="" />
              <span>${S.heading}</span>
            </div>
            <button class="close" id="btnClose" title="Esc">✕</button>
          </div>
          <div class="meta">
            <div class="url" id="urlDisp"></div>
            <input id="titleInp" type="text" placeholder="${S.titlePh}" />
            <input id="folderInp" type="text" placeholder="${S.searchPh}" />
          </div>
          <div class="recent" id="recentWrap" style="display:none"></div>
          <div class="list" id="list"></div>
          <div class="foot">
            <span>${S.hint}</span>
            <span class="status" id="status"></span>
          </div>
        </div>
      </div>
    `;

    (document.documentElement || document.body).appendChild(host);
    activeHost = host;

    const backdrop = root.getElementById('backdrop');
    const urlDisp = root.getElementById('urlDisp');
    const titleInp = root.getElementById('titleInp');
    const folderInp = root.getElementById('folderInp');
    const recentWrap = root.getElementById('recentWrap');
    const listEl = root.getElementById('list');
    const statusEl = root.getElementById('status');

    urlDisp.textContent = targetUrl;
    titleInp.value = initTitle;

    let options = [];
    let selIdx = 0;
    let searchTimer = null;

    function renderOptions() {
      listEl.innerHTML = '';
      if (!options.length) {
        const emp = document.createElement('div');
        emp.style.cssText = `padding:12px 10px;font-size:12px;color:${muted};text-align:center`;
        emp.textContent = S.noMatch;
        listEl.appendChild(emp);
        return;
      }
      if (selIdx >= options.length) selIdx = options.length - 1;
      if (selIdx < 0) selIdx = 0;

      options.forEach((opt, idx) => {
        const row = document.createElement('div');
        row.className = 'item' + (idx === selIdx ? ' sel' : '');
        const left = document.createElement('span');
        left.className = 'item-path';
        left.textContent = opt.isNew ? `${S.createNew} ${opt.path}` : `📁 ${opt.path}`;
        const right = document.createElement('span');
        right.className = 'item-cnt';
        right.textContent = opt.isNew ? '' : String(opt.count ?? '');
        row.appendChild(left);
        row.appendChild(right);
        row.addEventListener('mouseenter', () => {
          selIdx = idx;
          Array.from(listEl.children).forEach((c, i) => c.classList.toggle('sel', i === idx));
        });
        row.addEventListener('click', () => commitSave(opt.path));
        listEl.appendChild(row);
      });

      const activeRow = listEl.children[selIdx];
      if (activeRow) activeRow.scrollIntoView({ block: 'nearest' });
    }

    async function loadFolders(q) {
      const resp = await chrome.runtime.sendMessage({ type: 'SEARCH_FOLDERS', q, limit: 30 }).catch(() => null);
      const found = Array.isArray(resp?.folders) ? resp.folders : [];
      const qTrim = String(q || '').trim().replace(/^\/+|\/+$/g, '');
      const next = found.map((f) => ({ path: f.path, count: f.count, isNew: false }));
      if (qTrim && !next.some((f) => f.path.toLowerCase() === qTrim.toLowerCase())) {
        next.push({ path: qTrim, count: 0, isNew: true });
      }
      options = next;
      selIdx = 0;
      renderOptions();
    }

    async function loadRecent() {
      const resp = await chrome.runtime.sendMessage({ type: 'GET_RECENT_FOLDERS' }).catch(() => null);
      const recents = Array.isArray(resp?.folders) ? resp.folders : [];
      if (!recents.length) return;
      recentWrap.style.display = 'flex';
      const lbl = document.createElement('span');
      lbl.className = 'recent-lbl';
      lbl.textContent = S.recent;
      recentWrap.appendChild(lbl);
      recents.slice(0, 5).forEach((fp) => {
        const chip = document.createElement('button');
        chip.className = 'chip';
        chip.type = 'button';
        chip.textContent = `📁 ${fp.split('/').pop()}`;
        chip.title = fp;
        chip.addEventListener('click', () => commitSave(fp));
        recentWrap.appendChild(chip);
      });
    }

    async function commitSave(folderPath) {
      const cleanFolder = String(folderPath || '').trim() || 'Inbox';
      statusEl.textContent = S.saving;
      const res = await chrome.runtime.sendMessage({
        type: 'SAVE_BOOKMARK_TO_FOLDER',
        url: targetUrl,
        title: titleInp.value.trim(),
        folder: cleanFolder,
      }).catch((e) => ({ ok: false, error: String(e) }));

      if (res && res.ok) {
        statusEl.textContent = res.offline
          ? S.offlineNote
          : S.saved.replace('{folder}', res.folder || cleanFolder);
        setTimeout(closeModal, 750);
      } else {
        statusEl.style.color = '#dc2626';
        statusEl.textContent = `${S.errPrefix} ${res?.error || 'failed'}`;
      }
    }

    root.getElementById('btnClose').addEventListener('click', closeModal);
    backdrop.addEventListener('click', (e) => {
      if (e.target === backdrop) closeModal();
    });

    folderInp.addEventListener('input', () => {
      clearTimeout(searchTimer);
      searchTimer = setTimeout(() => loadFolders(folderInp.value), 70);
    });

    root.addEventListener('keydown', (e) => {
      if (e.key === 'Escape') {
        e.preventDefault();
        e.stopPropagation();
        closeModal();
      } else if (e.key === 'ArrowDown') {
        e.preventDefault();
        if (options.length) {
          selIdx = (selIdx + 1) % options.length;
          renderOptions();
        }
      } else if (e.key === 'ArrowUp') {
        e.preventDefault();
        if (options.length) {
          selIdx = (selIdx - 1 + options.length) % options.length;
          renderOptions();
        }
      } else if (e.key === 'Enter') {
        e.preventDefault();
        e.stopPropagation();
        const chosen = options[selIdx]?.path || folderInp.value.trim();
        if (chosen) commitSave(chosen);
      }
    });

    loadRecent();
    loadFolders('');
    setTimeout(() => folderInp.focus(), 30);
  }

  chrome.runtime.onMessage.addListener((msg, _sender, sendResponse) => {
    if (msg && msg.type === 'SHOW_QUICK_SAVE') {
      showModal(msg);
      sendResponse({ ok: true });
      return true;
    }
    return false;
  });
})();
