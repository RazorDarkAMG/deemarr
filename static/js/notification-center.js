(function() {
  const STORAGE_KEY = 'deemarr_notifications_v1';
  const MAX_ITEMS = 50;

  function tr(key, fallback) {
    return (window.I18N && window.I18N[key]) || fallback || key;
  }

  function escHtml(s) {
    return String(s || '').replace(/[&<>"']/g, c => ({
      '&': '&amp;',
      '<': '&lt;',
      '>': '&gt;',
      '"': '&quot;',
      "'": '&#39;'
    }[c]));
  }

  function formatTime(ts) {
    if (!ts) return '';
    try {
      const d = new Date(ts);
      if (Number.isNaN(d.getTime())) return '';
      return d.toLocaleString(document.documentElement.lang || undefined, {
        dateStyle: 'short',
        timeStyle: 'short'
      });
    } catch (e) {
      return '';
    }
  }

  function loadItems() {
    try {
      const raw = localStorage.getItem(STORAGE_KEY);
      if (!raw) return [];
      const parsed = JSON.parse(raw);
      return Array.isArray(parsed) ? parsed : [];
    } catch (e) {
      return [];
    }
  }

  function saveItems(items) {
    try {
      localStorage.setItem(STORAGE_KEY, JSON.stringify(items.slice(0, MAX_ITEMS)));
    } catch (e) {}
  }

  let items = loadItems();
  let isOpen = false;

  const bellBtn = document.getElementById('notifBellBtn');
  const badgeEl = document.getElementById('notifBellBadge');
  const dropdownEl = document.getElementById('notifDropdown');
  const listEl = document.getElementById('notifList');
  const markReadBtn = document.getElementById('notifMarkReadBtn');
  const clearBtn = document.getElementById('notifClearBtn');

  function updateActionButtons() {
    const unread = items.reduce((acc, it) => acc + (it && !it.read ? 1 : 0), 0);
    if (markReadBtn) markReadBtn.disabled = unread === 0;
    if (clearBtn) clearBtn.disabled = items.length === 0;
  }

  function updateBadge() {
    if (badgeEl) {
      const unread = items.reduce((acc, it) => acc + (it && !it.read ? 1 : 0), 0);
      if (unread > 0) {
        badgeEl.hidden = false;
        badgeEl.textContent = unread > 99 ? '99+' : String(unread);
      } else {
        badgeEl.hidden = true;
        badgeEl.textContent = '0';
      }
    }
    updateActionButtons();
  }

  function renderList() {
    updateActionButtons();
    if (!listEl) return;
    if (!items.length) {
      listEl.innerHTML = `<div class="notif-empty">${escHtml(tr('notifications_ui.empty', 'No recent notifications.'))}</div>`;
      return;
    }
    listEl.innerHTML = items.map(it => {
      const level = ['success', 'info', 'warning', 'error'].includes(it.type) ? it.type : 'info';
      const unreadClass = it.read ? '' : ' is-unread';
      const titleHtml = it.title ? `<div class="notif-item-title">${escHtml(it.title)}</div>` : '';
      return `
        <div class="notif-item notif-item--${level}${unreadClass}" data-notif-id="${escHtml(it.id)}">
          <span class="notif-level-dot notif-level-dot--${level}" aria-hidden="true"></span>
          <div class="notif-item-body">
            ${titleHtml}
            <div class="notif-item-msg">${escHtml(it.message)}</div>
            <div class="notif-item-time">${escHtml(formatTime(it.timestamp))}</div>
          </div>
        </div>
      `;
    }).join('');
  }

  function setOpen(open) {
    isOpen = Boolean(open);
    if (dropdownEl) dropdownEl.hidden = !isOpen;
    if (bellBtn) bellBtn.setAttribute('aria-expanded', isOpen ? 'true' : 'false');
    if (isOpen) renderList();
  }

  function addNotification(detail) {
    const msg = String((detail && detail.message) || '').trim();
    if (!msg) return;
    const type = String((detail && detail.type) || 'info').toLowerCase();
    const title = String((detail && detail.title) || '').trim();
    const nowTs = Date.now();

    // Avoid duplicate entry if identical toast fired within 1.5s
    if (items.length > 0) {
      const top = items[0];
      if (top.message === msg && top.type === type && (nowTs - (top.timestamp || 0)) < 1500) {
        return;
      }
    }

    const entry = {
      id: (detail && detail.id) || ('n-' + nowTs + '-' + Math.random().toString(36).slice(2, 6)),
      type: ['success', 'info', 'warning', 'error'].includes(type) ? type : 'info',
      title,
      message: msg,
      timestamp: nowTs,
      read: false
    };

    items.unshift(entry);
    if (items.length > MAX_ITEMS) items = items.slice(0, MAX_ITEMS);
    saveItems(items);
    updateBadge();
    if (isOpen) renderList();
  }

  function markAllRead() {
    let changed = false;
    items.forEach(it => {
      if (it && !it.read) {
        it.read = true;
        changed = true;
      }
    });
    if (changed) {
      saveItems(items);
      updateBadge();
      if (isOpen) renderList();
    }
  }

  function clearAll() {
    items = [];
    saveItems(items);
    updateBadge();
    if (isOpen) renderList();
  }

  // Listen to every toast displayed across the UI
  document.addEventListener('toast:shown', (e) => {
    addNotification(e && e.detail ? e.detail : null);
  });

  // Sync across browser tabs
  window.addEventListener('storage', (e) => {
    if (e.key === STORAGE_KEY) {
      items = loadItems();
      updateBadge();
      if (isOpen) renderList();
    }
  });

  if (bellBtn) {
    bellBtn.addEventListener('click', (e) => {
      e.stopPropagation();
      setOpen(!isOpen);
    });
  }

  if (dropdownEl) {
    dropdownEl.addEventListener('click', (e) => {
      e.stopPropagation();
      const row = e.target.closest('.notif-item[data-notif-id]');
      if (row) {
        const nid = row.getAttribute('data-notif-id');
        const found = items.find(it => it && it.id === nid);
        if (found && !found.read) {
          found.read = true;
          saveItems(items);
          updateBadge();
          renderList();
        }
      }
    });
  }

  if (markReadBtn) {
    markReadBtn.addEventListener('click', (e) => {
      e.stopPropagation();
      markAllRead();
    });
  }

  if (clearBtn) {
    clearBtn.addEventListener('click', (e) => {
      e.stopPropagation();
      clearAll();
    });
  }

  document.addEventListener('click', () => {
    if (isOpen) setOpen(false);
  });

  document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape' && isOpen) setOpen(false);
  });

  document.addEventListener('DOMContentLoaded', () => {
    updateBadge();
  });

  updateBadge();
})();
