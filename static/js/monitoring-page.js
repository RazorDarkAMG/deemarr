(function() {
  const _cfgEl = document.getElementById('monitoring-config');
  const _cfg = _cfgEl ? JSON.parse(_cfgEl.textContent || '{}') : {};
  const unifiedArtists = Array.isArray(_cfg.unifiedArtists) ? _cfg.unifiedArtists : [];
  const metadataGenresMap = (_cfg.metadataGenresMap && typeof _cfg.metadataGenresMap === 'object') ? _cfg.metadataGenresMap : {};
  if (Array.isArray(_cfg.libraryGenres)) {
    window.__LIBRARY_GENRES__ = _cfg.libraryGenres.slice();
  }
  let cronState = _cfg.cronStatus || {};
  let deemonStatus = _cfg.deemonStatus || null;
  let statusFilter = 'all';
  let sortBy = 'name_asc';
  let searchTerm = '';
  let cronPollTimer = null;

  function tr(key, fallback, vars) {
    let text = (window.I18N && window.I18N[key]) || fallback || key;
    if (vars) {
      for (const [k, v] of Object.entries(vars)) {
        text = text.replace(`{${k}}`, String(v));
      }
    }
    return text;
  }

  function showToast(msg, kind, opts) {
    const toastOpts = typeof opts === 'number' ? { duration: opts } : (opts || {});
    if (window.toast) {
      if (kind === 'error' && typeof window.toast.error === 'function') return window.toast.error(msg, toastOpts);
      if (kind === 'warning' && typeof window.toast.warning === 'function') return window.toast.warning(msg, toastOpts);
      if (kind === 'success' && typeof window.toast.success === 'function') return window.toast.success(msg, toastOpts);
      if (typeof window.toast.info === 'function') return window.toast.info(msg, toastOpts);
    }
    if (typeof window.notify === 'function') window.notify(msg, kind === 'error' ? 12000 : 3000);
  }

  function escHtml(s) {
    return String(s || '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  }

  function getInitial(name) {
    const clean = String(name || '').trim();
    return clean ? clean.charAt(0).toUpperCase() : '?';
  }

  function formatDateTime(isoStr) {
    if (!isoStr) return '';
    try {
      const d = new Date(isoStr);
      if (Number.isNaN(d.getTime())) return isoStr;
      return d.toLocaleString(document.documentElement.lang || undefined, {
        dateStyle: 'short',
        timeStyle: 'short'
      });
    } catch (e) {
      return isoStr;
    }
  }

  // --- Stats & Filter Counts ---
  function updateCounters() {
    const total = unifiedArtists.length;
    const monitored = unifiedArtists.filter(a => a.is_monitored).length;
    const unmonitored = total - monitored;

    const artistCountEl = document.getElementById('artist-count');
    if (artistCountEl) artistCountEl.textContent = String(monitored);

    const cAll = document.getElementById('countAll');
    const cMon = document.getElementById('countMonitored');
    const cUnmon = document.getElementById('countUnmonitored');
    if (cAll) cAll.textContent = `(${total})`;
    if (cMon) cMon.textContent = `(${monitored})`;
    if (cUnmon) cUnmon.textContent = `(${unmonitored})`;
  }

  // --- Unified Artists Rendering ---
  function renderUnifiedArtists() {
    updateCounters();
    const list = document.getElementById('unified-artists-list');
    if (!list) return;

    const q = searchTerm.trim().toLowerCase();
    let items = unifiedArtists.filter(a => {
      if (statusFilter === 'monitored' && !a.is_monitored) return false;
      if (statusFilter === 'unmonitored' && a.is_monitored) return false;
      if (!q) return true;
      return (
        (a.name || '').toLowerCase().includes(q) ||
        String(a.deezer_id || '').toLowerCase().includes(q)
      );
    });

    items.sort((a, b) => {
      if (sortBy === 'name_desc') {
        return (b.name || '').localeCompare(a.name || '');
      }
      if (sortBy === 'albums_desc') {
        const diff = (b.albums_count || 0) - (a.albums_count || 0);
        return diff !== 0 ? diff : (a.name || '').localeCompare(b.name || '');
      }
      if (sortBy === 'status') {
        if (a.is_monitored !== b.is_monitored) return a.is_monitored ? -1 : 1;
        return (a.name || '').localeCompare(b.name || '');
      }
      return (a.name || '').localeCompare(b.name || '');
    });

    if (items.length === 0) {
      list.innerHTML = `
        <div class="empty-state">
          <div class="empty-title">${escHtml(tr('monitoring.no_artists_found', 'No Artists Found'))}</div>
          <div>${escHtml(tr('monitoring.try_different_search', 'Try a different search term'))}</div>
        </div>
      `;
      return;
    }

    list.innerHTML = items.map(a => {
      const hasId = Boolean(a.deezer_id);
      const artistUrl = hasId ? `/artist/${encodeURIComponent(a.deezer_id)}` : '';
      const initial = escHtml(getInitial(a.name));
      const thumbImg = hasId
        ? `<img class="artist-thumb-img" src="/api/artist-image/${encodeURIComponent(a.deezer_id)}" alt="${escHtml(a.name)}" loading="lazy" onerror="this.remove()">`
        : '';
      const thumbHtml = hasId
        ? `<a class="artist-thumb-wrap" href="${artistUrl}" title="${escHtml(a.name)}"><span class="artist-thumb-fallback">${initial}</span>${thumbImg}</a>`
        : `<div class="artist-thumb-wrap" aria-hidden="true"><span class="artist-thumb-fallback">${initial}</span></div>`;

      const nameHtml = hasId
        ? `<a class="library-artist-name library-artist-link" href="${artistUrl}" title="${escHtml(a.name)}">${escHtml(a.name)}</a>`
        : `<div class="library-artist-name" title="${escHtml(a.name)}">${escHtml(a.name)}</div>`;

      const subText = a.in_library
        ? tr('monitoring.albums_count', '{count} albums', { count: a.albums_count || 0 })
        : tr('monitoring.not_in_library', 'Monitored only');

      const resolvedGenre = (
        a.custom_genre ||
        (a.deezer_id ? metadataGenresMap[String(a.deezer_id)] : '') ||
        metadataGenresMap[a.norm_name] ||
        ''
      ).trim();
      const genreBadgeHtml = resolvedGenre
        ? `<span class="library-genre-badge" title="${escHtml(tr('metadata.local_metadata', 'Local Metadata'))}">${escHtml(resolvedGenre)}</span>`
        : '';

      const idHtml = hasId
        ? `<a class="library-artist-id-link" href="${artistUrl}">ID : ${escHtml(a.deezer_id)}</a>${a.manual_override ? `<span class="library-id-verified" title="${escHtml(tr('monitoring.manual_verified', 'Verified'))}">✓</span>` : ''}`
        : `<span>${escHtml(tr('monitoring.id_unresolved', 'ID unresolved'))}</span>`;

      const typesLabel = typeof window.formatReleaseTypesLabel === 'function'
        ? window.formatReleaseTypesLabel(a.release_types)
        : 'Albums · EPs · Singles';
      const editTypesBtnHtml = a.is_monitored
        ? `<button type="button"
                   class="lib-types-btn lib-meta-btn"
                   data-types-norm="${escHtml(a.norm_name)}"
                   title="${escHtml(tr('follow_modal.edit_types_tooltip', 'Release types: {types}', { types: typesLabel }))}"
                   aria-label="${escHtml(tr('follow_modal.edit_types', 'Edit release types'))}">⚙</button>`
        : '';

      return `
        <div class="library-artist-row">
          <div class="library-artist-top">
            ${thumbHtml}
            <div class="library-artist-meta">
              ${nameHtml}
              <div class="library-artist-sub">
                <span class="library-artist-albums">${escHtml(subText)}</span>
                ${genreBadgeHtml}
              </div>
              <div class="library-artist-id-row">${idHtml}</div>
            </div>
          </div>
          <div class="library-artist-actions">
            <div class="library-artist-actions-left">
              <button type="button"
                      class="lib-meta-btn"
                      data-meta-norm="${escHtml(a.norm_name)}"
                      title="${escHtml(tr('metadata.local_metadata', 'Local Metadata'))}"
                      aria-label="${escHtml(tr('metadata.local_metadata', 'Local Metadata'))}">🏷️</button>
              <button type="button"
                      class="lib-fix-btn"
                      data-fix-norm="${escHtml(a.norm_name)}"
                      title="${escHtml(tr('monitoring.fix_id', 'Fix ID'))}"
                      aria-label="${escHtml(tr('monitoring.fix_id', 'Fix ID'))}">✎</button>
              ${editTypesBtnHtml}
            </div>
            <button type="button"
                    class="lib-toggle-btn ${a.is_monitored ? 'monitoring' : ''}"
                    data-norm="${escHtml(a.norm_name)}"
                    title="${escHtml(a.is_monitored ? tr('artist.unmonitor', 'Unmonitor') : tr('artist.monitor', 'Monitor'))}">
              ${escHtml(a.is_monitored ? tr('artist.monitored', 'Monitored') : tr('artist.monitor', 'Monitor'))}
            </button>
          </div>
        </div>
      `;
    }).join('');

    list.querySelectorAll('.lib-meta-btn').forEach(btn => {
      const norm = btn.getAttribute('data-meta-norm');
      const item = unifiedArtists.find(x => x.norm_name === norm);
      if (item) {
        btn.addEventListener('click', () => {
          if (typeof window.openMetadataRulesModal === 'function') {
            window.openMetadataRulesModal({
              artistKey: item.deezer_id || item.name,
              artistName: item.name,
              onSaved: (rule) => {
                const newGenre = (rule && rule.custom_genre) ? String(rule.custom_genre).trim() : '';
                item.custom_genre = newGenre;
                if (item.deezer_id) metadataGenresMap[String(item.deezer_id)] = newGenre;
                if (item.norm_name) metadataGenresMap[item.norm_name] = newGenre;
                renderUnifiedArtists();
              }
            });
          }
        });
      }
    });

    list.querySelectorAll('.lib-fix-btn').forEach(btn => {
      const norm = btn.getAttribute('data-fix-norm');
      const item = unifiedArtists.find(x => x.norm_name === norm);
      if (item) {
        btn.addEventListener('click', () => openOverrideModal(item));
      }
    });

    list.querySelectorAll('.lib-types-btn').forEach(btn => {
      const norm = btn.getAttribute('data-types-norm');
      const item = unifiedArtists.find(x => x.norm_name === norm);
      if (item) {
        btn.addEventListener('click', () => openFollowModalForItem(item, 'update'));
      }
    });

    list.querySelectorAll('.lib-toggle-btn').forEach(btn => {
      const norm = btn.getAttribute('data-norm');
      const item = unifiedArtists.find(x => x.norm_name === norm);
      if (!item) return;

      btn.addEventListener('mouseenter', () => {
        if (!btn.disabled && item.is_monitored) btn.textContent = tr('artist.unmonitor', 'Unmonitor');
      });
      btn.addEventListener('mouseleave', () => {
        if (!btn.disabled && item.is_monitored) btn.textContent = tr('artist.monitored', 'Monitored');
      });
      btn.addEventListener('click', () => {
        if (!item.is_monitored && typeof window.openFollowArtistModal === 'function') {
          openFollowModalForItem(item, 'add');
        } else {
          toggleArtist(item, btn);
        }
      });
    });
  }

  function openFollowModalForItem(item, action) {
    if (typeof window.openFollowArtistModal !== 'function') return;
    const isUpdate = action === 'update';
    window.openFollowArtistModal({
      artistName: item.name,
      deezerId: item.deezer_id || '',
      isMonitored: Boolean(item.is_monitored),
      releaseTypes: isUpdate && Array.isArray(item.release_types) && item.release_types.length
        ? item.release_types
        : ['album', 'ep', 'single'],
      onConfirm: async (selectedTypes) => {
        const res = await fetch('/api/monitor/by-name', {
          method: 'POST',
          credentials: 'same-origin',
          headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrftoken() },
          body: JSON.stringify({
            name: item.name,
            deezer_id: item.deezer_id || '',
            action: isUpdate ? 'update' : 'add',
            release_types: selectedTypes
          })
        });
        const data = await res.json().catch(() => ({}));
        if (res.ok && data.ok) {
          if (data.deezer_id) item.deezer_id = String(data.deezer_id);
          item.is_monitored = true;
          item.monitored = true;
          item.release_types = Array.isArray(data.release_types) && data.release_types.length
            ? data.release_types
            : selectedTypes;
          showToast(
            isUpdate
              ? tr('follow_modal.updated', 'Release types updated for {name}', { name: item.name })
              : tr('artist.now_monitoring', 'Now monitoring {name} for new releases', { name: item.name }),
            'success'
          );
          renderUnifiedArtists();
          return true;
        }
        throw new Error((data && data.error) || tr('monitoring.error_occurred', 'An error occurred'));
      }
    });
  }

  async function toggleArtist(item, btn) {
    if (btn.disabled) return;
    const wasMonitored = item.is_monitored;
    const action = wasMonitored ? 'remove' : 'add';
    btn.disabled = true;
    btn.textContent = tr('artist.updating', 'Updating...');

    try {
      const res = await fetch('/api/monitor/by-name', {
        method: 'POST',
        credentials: 'same-origin',
        headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrftoken() },
        body: JSON.stringify({ name: item.name, deezer_id: item.deezer_id || '', action })
      });
      const data = await res.json().catch(() => ({}));
      if (res.ok && data.ok) {
        if (data.deezer_id) item.deezer_id = String(data.deezer_id);
        item.is_monitored = (action === 'add');
        item.monitored = item.is_monitored;
        showToast(
          item.is_monitored
            ? tr('artist.now_monitoring', 'Now monitoring {name} for new releases', { name: item.name })
            : tr('artist.stopped_monitoring', 'Stopped monitoring {name}', { name: item.name }),
          item.is_monitored ? 'success' : 'info'
        );
        renderUnifiedArtists();
      } else {
        btn.textContent = wasMonitored ? tr('artist.monitored', 'Monitored') : tr('artist.monitor', 'Monitor');
        showToast((data && data.error) || tr('monitoring.error_occurred', 'An error occurred'), 'error');
      }
    } catch (e) {
      btn.textContent = wasMonitored ? tr('artist.monitored', 'Monitored') : tr('artist.monitor', 'Monitor');
      showToast(e.message || tr('monitoring.error_occurred', 'An error occurred'), 'error');
    } finally {
      btn.disabled = false;
    }
  }

  // --- Manual Deezer Artist ID Override Modal ---
  let currentOverrideItem = null;
  const overrideOverlay = document.getElementById('overrideModalOverlay');
  const overrideTitle = document.getElementById('overrideModalTitle');
  const overrideClose = document.getElementById('overrideModalClose');
  const overrideDirectInput = document.getElementById('overrideDirectIdInput');
  const overrideSaveDirectBtn = document.getElementById('overrideSaveDirectBtn');
  const overrideSearchInput = document.getElementById('overrideSearchInput');
  const overrideSearchBtn = document.getElementById('overrideSearchBtn');
  const overrideResults = document.getElementById('overrideResults');

  function closeOverrideModal() {
    currentOverrideItem = null;
    if (overrideOverlay) {
      overrideOverlay.classList.remove('active');
      overrideOverlay.setAttribute('aria-hidden', 'true');
    }
  }

  function openOverrideModal(item) {
    currentOverrideItem = item;
    if (overrideTitle) overrideTitle.textContent = `${_cfg.overrideModalTitle || 'Fix Deezer Artist ID'} — ${item.name}`;
    if (overrideDirectInput) overrideDirectInput.value = item.deezer_id || '';
    if (overrideSearchInput) overrideSearchInput.value = item.name || '';
    if (overrideOverlay) {
      overrideOverlay.classList.add('active');
      overrideOverlay.setAttribute('aria-hidden', 'false');
    }
    searchDeezerForOverride(item.name || '');
  }

  async function searchDeezerForOverride(query) {
    if (!overrideResults) return;
    const q = (query || '').trim();
    if (!q) {
      overrideResults.innerHTML = '';
      return;
    }
    overrideResults.innerHTML = `<div class="override-result-meta" style="padding:12px;text-align:center;">${escHtml(tr('monitoring.override_searching', 'Searching Deezer…'))}</div>`;
    try {
      const res = await fetch(`/api/deezer/search-artist?q=${encodeURIComponent(q)}`, { credentials: 'same-origin' });
      const data = await res.json().catch(() => ({}));
      const items = (data && data.results) || [];
      if (!items.length) {
        overrideResults.innerHTML = `<div class="override-result-meta" style="padding:12px;text-align:center;">${escHtml(tr('monitoring.override_no_results', 'No matching artists found on Deezer'))}</div>`;
        return;
      }
      overrideResults.innerHTML = items.map(a => `
        <div class="override-result-item">
          <a class="override-result-cover-link"
             href="/artist/${encodeURIComponent(a.id)}"
             target="_blank"
             rel="noopener noreferrer"
             title="Ouvrir la fiche artiste dans un nouvel onglet">
            <img src="${escHtml(a.picture_small || '')}" alt="${escHtml(a.name)}" onerror="this.style.visibility='hidden'">
          </a>
          <div class="override-result-info">
            <div class="override-result-name">${escHtml(a.name)}</div>
            <div class="override-result-meta">
              ID : ${escHtml(a.id)} · ${escHtml(tr('monitoring.albums_count', '{count} albums', { count: a.nb_album || 0 }))} · ${escHtml(tr('monitoring.override_fans', '{count} fans', { count: (a.nb_fan || 0).toLocaleString() }))}
            </div>
          </div>
          <button type="button" class="btn btn-primary" data-pick-id="${escHtml(a.id)}">
            ${escHtml(tr('monitoring.override_select', 'Select'))}
          </button>
        </div>
      `).join('');
      overrideResults.querySelectorAll('[data-pick-id]').forEach(btn => {
        btn.addEventListener('click', () => applyArtistOverride(btn.getAttribute('data-pick-id')));
      });
    } catch (e) {
      overrideResults.innerHTML = `<div class="override-result-meta" style="padding:12px;text-align:center;color:#fca5a5;">${escHtml(e.message || tr('monitoring.error_occurred', 'An error occurred'))}</div>`;
    }
  }

  async function applyArtistOverride(newId) {
    if (!currentOverrideItem) return;
    const cleanId = String(newId || '').trim();
    if (!/^\d+$/.test(cleanId)) {
      showToast('Invalid numeric Deezer ID', 'error');
      return;
    }
    try {
      const res = await fetch('/api/library/artist-override', {
        method: 'POST',
        credentials: 'same-origin',
        headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrftoken() },
        body: JSON.stringify({ name: currentOverrideItem.name, deezer_id: parseInt(cleanId, 10) })
      });
      const data = await res.json().catch(() => ({}));
      if (res.ok && data.ok) {
        currentOverrideItem.deezer_id = String(data.deezer_id);
        currentOverrideItem.manual_override = true;
        renderUnifiedArtists();
        closeOverrideModal();
        showToast(tr('monitoring.override_saved', 'Deezer ID updated to {id}', { id: data.deezer_id }), 'success');
      } else {
        showToast((data && data.error) || tr('monitoring.error_occurred', 'An error occurred'), 'error');
      }
    } catch (e) {
      showToast(e.message || tr('monitoring.error_occurred', 'An error occurred'), 'error');
    }
  }

  if (overrideClose) overrideClose.addEventListener('click', closeOverrideModal);
  if (overrideOverlay) {
    overrideOverlay.addEventListener('click', (e) => {
      if (e.target === overrideOverlay) closeOverrideModal();
    });
  }
  document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape' && overrideOverlay && overrideOverlay.classList.contains('active')) {
      closeOverrideModal();
    }
  });
  if (overrideSaveDirectBtn) {
    overrideSaveDirectBtn.addEventListener('click', () => applyArtistOverride(overrideDirectInput.value));
  }
  if (overrideSearchBtn) {
    overrideSearchBtn.addEventListener('click', () => searchDeezerForOverride(overrideSearchInput.value));
  }
  if (overrideSearchInput) {
    overrideSearchInput.addEventListener('keydown', (e) => {
      if (e.key === 'Enter') {
        e.preventDefault();
        searchDeezerForOverride(overrideSearchInput.value);
      }
    });
  }

  // --- Monitor All Unmonitored Artists ---
  const monitorAllBtn = document.getElementById('monitorAllLibraryBtn');
  const monitorAllBar = document.getElementById('monitorAllConfirmBar');
  const monitorAllText = document.getElementById('monitorAllConfirmText');
  const monitorAllYes = document.getElementById('monitorAllConfirmYes');
  const monitorAllNo = document.getElementById('monitorAllConfirmNo');

  if (monitorAllBtn && monitorAllBar) {
    monitorAllBtn.addEventListener('click', () => {
      const unmonitored = unifiedArtists.filter(a => !a.is_monitored);
      if (unmonitored.length === 0) {
        showToast(tr('artist.already_monitoring', 'Already monitoring {name}', { name: 'all' }), 'info');
        return;
      }
      monitorAllText.textContent = (_cfg.monitorAllConfirm || 'Add all __COUNT__ unmonitored artists?').replace('__COUNT__', String(unmonitored.length));
      monitorAllBar.classList.add('visible');
    });

    monitorAllNo.addEventListener('click', () => monitorAllBar.classList.remove('visible'));

    monitorAllYes.addEventListener('click', async () => {
      monitorAllBar.classList.remove('visible');
      const targets = unifiedArtists.filter(a => !a.is_monitored);
      if (!targets.length) return;
      monitorAllBtn.disabled = true;
      let added = 0;
      let failed = 0;

      for (let i = 0; i < targets.length; i++) {
        const item = targets[i];
        monitorAllBtn.textContent = tr('monitoring.monitoring_all_progress', 'Monitoring {done} / {total}…', { done: i + 1, total: targets.length });
        try {
          const res = await fetch('/api/monitor/by-name', {
            method: 'POST',
            credentials: 'same-origin',
            headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrftoken() },
            body: JSON.stringify({ name: item.name, deezer_id: item.deezer_id || '', action: 'add' })
          });
          const data = await res.json().catch(() => ({}));
          if (res.ok && data.ok) {
            if (data.deezer_id) item.deezer_id = String(data.deezer_id);
            item.is_monitored = true;
            item.monitored = true;
            added++;
          } else {
            failed++;
          }
        } catch (e) {
          failed++;
        }
      }

      renderUnifiedArtists();
      monitorAllBtn.disabled = false;
      monitorAllBtn.textContent = (_cfg.monitorAllLabel || 'Monitor all');
      showToast(tr('monitoring.monitor_all_done', 'Added {added} artists to monitoring ({failed} failed)', { added, failed }), failed === 0 ? 'success' : 'info');
    });
  }

  // --- Cron Scheduler UI ---
  const cronPresetSelect = document.getElementById('cronPresetSelect');
  const cronCustomInput = document.getElementById('cronCustomInput');
  const cronSaveBtn = document.getElementById('cronSaveBtn');
  const cronRunNowBtn = document.getElementById('cronRunNowBtn');
  const footerCheckNowBtn = document.getElementById('refreshCacheBtn');
  const cronStatusBadge = document.getElementById('cronStatusBadge');
  const cronNextRun = document.getElementById('cronNextRun');
  const cronErrorBanner = document.getElementById('cronErrorBanner');
  const cronErrorText = document.getElementById('cronErrorText');
  const cronErrorTime = document.getElementById('cronErrorTime');
  const cronErrorLink = document.getElementById('cronErrorLink');
  const cronErrorDismissBtn = document.getElementById('cronErrorDismissBtn');
  let cronWasRunning = Boolean(cronState && cronState.running);

  if (cronErrorDismissBtn) {
    cronErrorDismissBtn.addEventListener('click', async () => {
      if (cronErrorBanner) cronErrorBanner.style.display = 'none';
      if (!deemonStatus) {
        deemonStatus = { dismissed: true };
      } else {
        deemonStatus.dismissed = true;
      }
      try {
        await fetch('/api/monitoring/status/dismiss', {
          method: 'POST',
          credentials: 'same-origin',
          headers: { 'X-CSRFToken': csrftoken() }
        });
      } catch (e) {}
    });
  }

  function renderCronUI(state, latestDeemonStatus) {
    cronState = state || cronState;
    if (latestDeemonStatus) {
      deemonStatus = latestDeemonStatus;
    }
    if (!cronState) return;
    const isRunning = Boolean(cronState.running);
    if (cronStatusBadge) {
      cronStatusBadge.classList.toggle('active', Boolean(cronState.enabled));
      cronStatusBadge.classList.toggle('inactive', !cronState.enabled);
      cronStatusBadge.textContent = cronState.enabled
        ? tr('monitoring.cron_active', 'Active')
        : tr('monitoring.cron_inactive', 'Inactive');
    }
    if (cronNextRun) {
      if (cronState.enabled && cronState.next_run) {
        cronNextRun.style.display = '';
        cronNextRun.textContent = tr('monitoring.cron_next_run', 'Next run: {time}', {
          time: formatDateTime(cronState.next_run)
        });
      } else {
        cronNextRun.style.display = 'none';
        cronNextRun.textContent = '';
      }
    }
    if (cronErrorBanner && cronErrorText) {
      const dismissed = Boolean(deemonStatus && deemonStatus.dismissed);
      const statusActive = deemonStatus
        && (deemonStatus.status === 'error' || deemonStatus.status === 'warning')
        && !dismissed;
      const cronFallback = !dismissed && cronState.last_status === 'error' && Boolean(cronState.last_error);
      const showAlert = !isRunning && (statusActive || cronFallback);

      if (showAlert) {
        const isWarning = Boolean(statusActive && deemonStatus.status === 'warning');
        const msg = (statusActive && deemonStatus.message) || cronState.last_error || '';
        const errType = (statusActive && deemonStatus.error_type) || cronState.last_error_type || '';
        const ts = (statusActive && deemonStatus.timestamp) || '';

        cronErrorBanner.classList.toggle('cron-error-banner--warning', isWarning);
        cronErrorBanner.style.display = 'flex';
        cronErrorText.textContent = msg;
        if (cronErrorTime) {
          if (ts) {
            cronErrorTime.textContent = formatDateTime(ts);
            cronErrorTime.style.display = '';
          } else {
            cronErrorTime.textContent = '';
            cronErrorTime.style.display = 'none';
          }
        }
        if (cronErrorLink) {
          cronErrorLink.style.display = errType === 'arl' ? '' : 'none';
        }
      } else {
        cronErrorBanner.style.display = 'none';
        cronErrorBanner.classList.remove('cron-error-banner--warning');
        cronErrorText.textContent = '';
        if (cronErrorTime) {
          cronErrorTime.textContent = '';
          cronErrorTime.style.display = 'none';
        }
      }
    }
    if (cronRunNowBtn) {
      cronRunNowBtn.disabled = isRunning;
      cronRunNowBtn.textContent = isRunning
        ? tr('monitoring.cron_running', 'Running…')
        : tr('monitoring.cron_run_now', 'Run now');
    }
    if (footerCheckNowBtn) {
      footerCheckNowBtn.disabled = isRunning;
      footerCheckNowBtn.classList.toggle('loading', isRunning);
      footerCheckNowBtn.textContent = isRunning
        ? tr('monitoring.cron_running', 'Running…')
        : tr('footer.check_now', 'Check now');
    }
    if (cronWasRunning && !isRunning) {
      const st = latestDeemonStatus || deemonStatus;
      const effectiveStatus = (st && st.status) || cronState.last_status;
      const effectiveErr = (st && st.message) || cronState.last_error || '';
      const effectiveType = (st && st.error_type) || cronState.last_error_type;
      if (effectiveStatus === 'error' || cronState.last_status === 'error') {
        const msg = effectiveType === 'arl'
          ? tr('monitoring.cron_arl_error', 'Deezer ARL error: {error}', { error: effectiveErr })
          : tr('monitoring.cron_failed', 'Deemon check failed: {error}', { error: effectiveErr });
        showToast(msg, 'error', { sticky: true });
      } else if (effectiveStatus === 'warning') {
        showToast(effectiveErr || tr('monitoring.alert_warning_title', 'Deemon warning'), 'warning', { duration: 8000 });
      } else if (effectiveStatus === 'ok') {
        showToast(tr('monitoring.cron_completed', 'Deemon check completed'), 'success');
      }
    }
    cronWasRunning = isRunning;

    if (isRunning) {
      startCronPolling();
    } else if (cronPollTimer) {
      clearInterval(cronPollTimer);
      cronPollTimer = null;
    }
  }

  function startCronPolling() {
    if (cronPollTimer) return;
    cronPollTimer = setInterval(async () => {
      try {
        const res = await fetch('/api/monitoring/status', { credentials: 'same-origin' });
        const data = await res.json().catch(() => ({}));
        if (res.ok && data.ok && data.cron) {
          renderCronUI(data.cron, data.status || null);
        }
      } catch (e) {}
    }, 3000);
  }

  if (cronPresetSelect && cronCustomInput) {
    cronPresetSelect.addEventListener('change', () => {
      cronCustomInput.style.display = cronPresetSelect.value === 'custom' ? 'block' : 'none';
    });
  }

  if (cronSaveBtn && cronPresetSelect) {
    cronSaveBtn.addEventListener('click', async () => {
      const preset = cronPresetSelect.value;
      const expression = cronCustomInput ? cronCustomInput.value.trim() : '';
      cronSaveBtn.disabled = true;
      try {
        const res = await fetch('/api/monitoring/cron', {
          method: 'POST',
          credentials: 'same-origin',
          headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrftoken() },
          body: JSON.stringify({ preset, expression })
        });
        const data = await res.json().catch(() => ({}));
        if (res.ok && data.ok && data.cron) {
          renderCronUI(data.cron);
          showToast(tr('monitoring.cron_saved', 'Schedule saved'), 'success');
        } else {
          showToast((data && data.error) || tr('monitoring.cron_invalid', 'Invalid cron expression'), 'error');
        }
      } catch (e) {
        showToast(e.message || tr('monitoring.error_occurred', 'An error occurred'), 'error');
      } finally {
        cronSaveBtn.disabled = false;
      }
    });
  }

  async function triggerDeemonCheckNow() {
    if (cronRunNowBtn) {
      cronRunNowBtn.disabled = true;
      cronRunNowBtn.textContent = tr('monitoring.cron_running', 'Running…');
    }
    if (footerCheckNowBtn) {
      footerCheckNowBtn.disabled = true;
      footerCheckNowBtn.classList.add('loading');
      footerCheckNowBtn.textContent = tr('monitoring.cron_running', 'Running…');
    }
    try {
      const res = await fetch('/api/monitoring/run-now', {
        method: 'POST',
        credentials: 'same-origin',
        headers: { 'X-CSRFToken': csrftoken() }
      });
      const data = await res.json().catch(() => ({}));
      if (res.ok && data.ok) {
        cronWasRunning = true;
        renderCronUI(data.cron || { ...cronState, running: true });
        showToast(tr('monitoring.cron_started', 'Manual check started'), 'success');
      } else if (res.status === 409) {
        cronWasRunning = true;
        renderCronUI(data.cron || { ...cronState, running: true });
        showToast(tr('monitoring.cron_already_running', 'A check is already running'), 'info');
      } else {
        const errMsg = (data && data.error) || tr('monitoring.error_occurred', 'An error occurred');
        const errType = (data && data.error_type) || 'error';
        cronWasRunning = false;
        renderCronUI({
          ...(data.cron || cronState),
          running: false,
          last_status: 'error',
          last_error: errMsg,
          last_error_type: errType
        }, (data && data.status) || {
          status: 'error',
          error_type: errType,
          message: errMsg,
          log_excerpt: errMsg,
          dismissed: false
        });
        showToast(errMsg, 'error', { sticky: true });
      }
    } catch (e) {
      cronWasRunning = false;
      renderCronUI({ ...cronState, running: false });
      showToast(e.message || tr('monitoring.error_occurred', 'An error occurred'), 'error', { sticky: true });
    }
  }

  window.triggerDeemonCheckNow = triggerDeemonCheckNow;

  if (cronRunNowBtn) {
    cronRunNowBtn.addEventListener('click', triggerDeemonCheckNow);
  }
  if (footerCheckNowBtn) {
    footerCheckNowBtn.dataset.deemonWired = '1';
    footerCheckNowBtn.addEventListener('click', triggerDeemonCheckNow);
  }

  // --- Fast Incremental Library Refresh & Full Scan ---
  const libRefreshBtn = document.getElementById('libraryRefreshBtn');
  const libFullScanBtn = document.getElementById('libraryFullScanBtn');
  const libRefreshSummary = document.getElementById('libraryRefreshSummary');
  let libPollTimer = null;

  function setRefreshBusy(busy, pct) {
    if (libRefreshBtn) {
      libRefreshBtn.disabled = busy;
      libRefreshBtn.textContent = busy
        ? `↻ ${tr('library.refreshing', 'Refreshing…')}${typeof pct === 'number' ? ' ' + pct + '%' : ''}`
        : `↻ ${tr('library.refresh_btn', 'Refresh library')}`;
    }
    if (libFullScanBtn) libFullScanBtn.disabled = busy;
  }

  function applyLiveLibraryStats(st) {
    if (!st) return;
    const c = st.counts || {};
    const artEl = document.getElementById('library-artist-count');
    const albEl = document.getElementById('library-albums-count');
    const trkEl = document.getElementById('library-tracks-count');
    const dskEl = document.getElementById('library-disk-size');
    if (artEl && c.artists !== undefined) artEl.textContent = String(c.artists);
    if (albEl && c.albums !== undefined) albEl.textContent = String(c.albums);
    if (trkEl && c.tracks !== undefined) trkEl.textContent = String(c.tracks);
    if (dskEl && st.disk_formatted) dskEl.textContent = st.disk_formatted;
  }

  function formatDiffSummary(diff) {
    if (!diff) return '';
    const secs = ((diff.duration_ms || 0) / 1000).toFixed(1);
    const added = diff.albums_added || 0;
    const modified = diff.albums_modified || 0;
    const removed = diff.albums_removed || 0;
    const fChanges = (diff.files_added || 0) + (diff.files_modified || 0) + (diff.files_removed || 0);
    if (added === 0 && modified === 0 && removed === 0 && fChanges === 0) {
      return tr('library.refresh_no_changes', 'Library up to date (0 changes in {seconds}s)', { seconds: secs });
    }
    return tr('library.refresh_summary', '+{added} added, {modified} modified, {removed} removed in {seconds}s', {
      added,
      modified,
      removed,
      seconds: secs
    });
  }

  function pollLibraryRefresh() {
    if (libPollTimer) clearInterval(libPollTimer);
    libPollTimer = setInterval(async () => {
      try {
        const res = await fetch('/api/library/status', { credentials: 'same-origin' });
        const data = await res.json().catch(() => ({}));
        if (!res.ok || !data.ok || !data.status) return;
        const st = data.status;
        if (st.running) {
          setRefreshBusy(true, st.percent);
          if (libRefreshSummary) {
            libRefreshSummary.classList.remove('done');
            libRefreshSummary.textContent = `${tr('library.refreshing', 'Refreshing…')} (${st.scanned_files || 0}/${st.total_files || 0})`;
          }
          return;
        }
        clearInterval(libPollTimer);
        libPollTimer = null;
        setRefreshBusy(false);
        applyLiveLibraryStats(st);
        const msg = formatDiffSummary(st.last_diff);
        if (libRefreshSummary && msg) {
          libRefreshSummary.classList.add('done');
          libRefreshSummary.textContent = msg;
        }
        if (msg) showToast(msg, 'success');
      } catch (e) {}
    }, 900);
  }

  async function triggerLibraryScan(endpoint, bodyObj) {
    setRefreshBusy(true);
    if (libRefreshSummary) {
      libRefreshSummary.classList.remove('done');
      libRefreshSummary.textContent = tr('library.refreshing', 'Refreshing…');
    }
    try {
      const res = await fetch(endpoint, {
        method: 'POST',
        credentials: 'same-origin',
        headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrftoken() },
        body: JSON.stringify(bodyObj || {})
      });
      const data = await res.json().catch(() => ({}));
      if (res.ok && data.ok) {
        pollLibraryRefresh();
      } else if (res.status === 409) {
        showToast(tr('settings.scan_already_running', 'A library scan is already running'), 'info');
        pollLibraryRefresh();
      } else {
        setRefreshBusy(false);
        showToast((data && data.error) || tr('settings.scan_failed', 'Library scan failed'), 'error');
      }
    } catch (e) {
      setRefreshBusy(false);
      showToast(e.message || tr('settings.scan_failed', 'Library scan failed'), 'error');
    }
  }

  if (libRefreshBtn) {
    libRefreshBtn.addEventListener('click', () => triggerLibraryScan('/api/library/refresh', { mode: 'incremental' }));
  }
  if (libFullScanBtn) {
    libFullScanBtn.addEventListener('click', () => triggerLibraryScan('/api/library/scan', { mode: 'full' }));
  }

  // --- Wire Filter, Search & Sort ---
  document.querySelectorAll('.filter-pill-btn').forEach(btn => {
    btn.addEventListener('click', () => {
      statusFilter = btn.getAttribute('data-filter') || 'all';
      document.querySelectorAll('.filter-pill-btn').forEach(b => b.classList.remove('active'));
      btn.classList.add('active');
      renderUnifiedArtists();
    });
  });

  const unifiedSearchInput = document.getElementById('unified-search-input');
  if (unifiedSearchInput) {
    unifiedSearchInput.addEventListener('input', (e) => {
      searchTerm = e.target.value;
      renderUnifiedArtists();
    });
  }

  const unifiedSortSelect = document.getElementById('unified-sort-select');
  if (unifiedSortSelect) {
    unifiedSortSelect.addEventListener('change', (e) => {
      sortBy = e.target.value;
      renderUnifiedArtists();
    });
  }

  // --- Followed Playlists Modal ---
  const playlistsKpiBtn = document.getElementById('playlistsKpiBtn');
  const playlistsModalOverlay = document.getElementById('playlistsModalOverlay');
  const playlistsModalClose = document.getElementById('playlistsModalClose');
  const playlistsModalList = document.getElementById('playlistsModalList');
  const playlistCountEl = document.getElementById('playlist-count');
  let followedPlaylists = [];

  function closePlaylistsModal() {
    if (!playlistsModalOverlay) return;
    playlistsModalOverlay.classList.remove('open');
    playlistsModalOverlay.setAttribute('aria-hidden', 'true');
  }

  function renderPlaylistsModalList() {
    if (!playlistsModalList) return;
    if (!followedPlaylists.length) {
      playlistsModalList.innerHTML = `<div class="playlists-modal-empty">${escHtml(tr('monitoring.playlists_empty', 'No followed playlists yet.'))}</div>`;
      return;
    }
    const openLabel = tr('monitoring.playlist_open_deezer', 'Deezer');
    const unfollowLabel = tr('monitoring.playlist_unfollow', 'Unfollow');
    playlistsModalList.innerHTML = followedPlaylists.map(pl => {
      const pid = String(pl.id || '').trim();
      const pname = String(pl.name || `Playlist #${pid}`).trim();
      const purl = String(pl.url || `https://www.deezer.com/playlist/${encodeURIComponent(pid)}`);
      return `
        <div class="playlist-row-item" data-playlist-id="${escHtml(pid)}">
          <div class="playlist-row-info">
            <div class="playlist-row-name" title="${escHtml(pname)}">${escHtml(pname)}</div>
            <div class="playlist-row-id">ID: ${escHtml(pid)}</div>
          </div>
          <div class="playlist-row-actions">
            <a class="playlist-deezer-link" href="${escHtml(purl)}" target="_blank" rel="noopener">
              ${escHtml(openLabel)} ↗
            </a>
            <button type="button" class="playlist-unfollow-btn" data-unfollow-playlist="${escHtml(pid)}">
              ${escHtml(unfollowLabel)}
            </button>
          </div>
        </div>
      `;
    }).join('');
  }

  async function openPlaylistsModal() {
    if (!playlistsModalOverlay || !playlistsModalList) return;
    playlistsModalOverlay.classList.add('open');
    playlistsModalOverlay.setAttribute('aria-hidden', 'false');
    playlistsModalList.innerHTML = `<div class="playlists-modal-empty">${escHtml(tr('monitoring.playlists_loading', 'Loading playlists…'))}</div>`;
    try {
      const res = await fetch('/api/monitoring/playlists', { credentials: 'same-origin' });
      const data = await res.json().catch(() => ({}));
      if (!res.ok || !data.ok) {
        throw new Error((data && data.error) || tr('monitoring.error_occurred', 'An error occurred'));
      }
      followedPlaylists = Array.isArray(data.playlists) ? data.playlists : [];
      if (playlistCountEl) playlistCountEl.textContent = String(followedPlaylists.length);
      renderPlaylistsModalList();
    } catch (err) {
      playlistsModalList.innerHTML = `<div class="playlists-modal-empty">${escHtml(err.message || tr('monitoring.error_occurred', 'An error occurred'))}</div>`;
    }
  }

  if (playlistsKpiBtn) {
    playlistsKpiBtn.addEventListener('click', openPlaylistsModal);
  }
  if (playlistsModalClose) {
    playlistsModalClose.addEventListener('click', closePlaylistsModal);
  }
  if (playlistsModalOverlay) {
    playlistsModalOverlay.addEventListener('click', (e) => {
      if (e.target === playlistsModalOverlay) closePlaylistsModal();
    });
  }
  document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape' && playlistsModalOverlay && playlistsModalOverlay.classList.contains('open')) {
      closePlaylistsModal();
    }
  });
  if (playlistsModalList) {
    playlistsModalList.addEventListener('click', async (e) => {
      const btn = e.target.closest('[data-unfollow-playlist]');
      if (!btn || btn.disabled) return;
      const pid = btn.getAttribute('data-unfollow-playlist');
      if (!pid) return;
      btn.disabled = true;
      try {
        const res = await fetch('/api/monitor', {
          method: 'POST',
          credentials: 'same-origin',
          headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrftoken() },
          body: JSON.stringify({ kind: 'playlist', target: pid, action: 'remove' })
        });
        const data = await res.json().catch(() => ({}));
        if (!res.ok || !data.ok) {
          throw new Error((data && data.error) || tr('monitoring.error_occurred', 'An error occurred'));
        }
        followedPlaylists = followedPlaylists.filter(p => String(p.id) !== String(pid));
        if (playlistCountEl) playlistCountEl.textContent = String(followedPlaylists.length);
        renderPlaylistsModalList();
        showToast(tr('monitoring.playlist_unfollowed', 'Playlist unfollowed'), 'success');
      } catch (err) {
        btn.disabled = false;
        showToast(err.message || tr('monitoring.error_occurred', 'An error occurred'), 'error');
      }
    });
  }

  document.addEventListener('DOMContentLoaded', () => {
    renderCronUI(cronState, deemonStatus);
    renderUnifiedArtists();
  });
})();
