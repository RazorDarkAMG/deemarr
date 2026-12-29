document.addEventListener('DOMContentLoaded', function() {
  const modal = document.getElementById('metadataRulesModal');
  if (!modal) return;

  const openBtn = document.getElementById('openMetadataRulesBtn');
  const closeBtn = document.getElementById('closeMetadataRulesBtn');
  const modalTitle = document.getElementById('metaModalTitle');
  const genreInput = document.getElementById('metaCustomGenre');
  const genreCombobox = document.getElementById('metaGenreCombobox');
  const genreToggleBtn = document.getElementById('metaGenreDropdownToggle');
  const genreDropdown = document.getElementById('metaGenreDropdown');
  const forceCheckbox = document.getElementById('metaForceAlbumArtist');
  const albumArtistInput = document.getElementById('metaCustomAlbumArtist');
  const statusBox = document.getElementById('metaRulesStatus');
  const saveBtn = document.getElementById('saveMetaRuleBtn');
  const applyBtn = document.getElementById('applyMetaRuleBtn');

  const baseTitle = modal.getAttribute('data-base-title') || 'Local Metadata';
  let currentArtistKey = openBtn ? (openBtn.getAttribute('data-artist-key') || '').trim() : '';
  let currentArtistName = openBtn ? (openBtn.getAttribute('data-artist-name') || '').trim() : '';
  let currentOnSaved = null;
  let availableGenres = Array.isArray(window.__LIBRARY_GENRES__) ? window.__LIBRARY_GENRES__.slice() : [];
  let activeOptionIdx = -1;

  function t(key, fallback, vars) {
    let text = (window.I18N && window.I18N[key]) || fallback;
    if (vars && typeof vars === 'object') {
      Object.keys(vars).forEach(k => {
        text = text.replace(new RegExp(`\\{${k}\\}`, 'g'), String(vars[k]));
      });
    }
    return text;
  }

  function getCsrfToken() {
    const meta = document.querySelector('meta[name="csrf-token"]');
    return meta ? meta.content : '';
  }

  function showStatus(ok, message) {
    if (!statusBox) return;
    statusBox.hidden = false;
    statusBox.classList.remove('is-success', 'is-error');
    statusBox.classList.add(ok ? 'is-success' : 'is-error');
    statusBox.textContent = message;
  }

  function clearStatus() {
    if (!statusBox) return;
    statusBox.hidden = true;
    statusBox.textContent = '';
  }

  function syncAlbumArtistInput() {
    if (albumArtistInput && forceCheckbox) {
      albumArtistInput.disabled = !forceCheckbox.checked;
    }
  }

  function collectPayload() {
    return {
      artist_name: currentArtistName,
      custom_genre: (genreInput?.value || '').trim(),
      force_album_artist: Boolean(forceCheckbox?.checked),
      custom_album_artist: (albumArtistInput?.value || currentArtistName).trim()
    };
  }

  function mergeGenres(list) {
    const byLower = new Map();
    const add = (g) => {
      const clean = String(g || '').trim();
      if (!clean) return;
      const low = clean.toLowerCase();
      if (!byLower.has(low)) byLower.set(low, clean);
    };
    if (Array.isArray(list)) list.forEach(add);
    availableGenres.forEach(add);
    availableGenres = Array.from(byLower.values()).sort((a, b) => a.localeCompare(b, undefined, { sensitivity: 'base' }));
    window.__LIBRARY_GENRES__ = availableGenres.slice();
  }

  function closeGenreDropdown() {
    if (!genreDropdown) return;
    genreDropdown.hidden = true;
    activeOptionIdx = -1;
    if (genreInput) genreInput.setAttribute('aria-expanded', 'false');
  }

  function renderGenreDropdown(filterText) {
    if (!genreDropdown) return;
    const currentVal = (genreInput?.value || '').trim().toLowerCase();
    const q = (filterText || '').trim().toLowerCase();
    const items = q
      ? availableGenres.filter(g => g.toLowerCase().includes(q))
      : availableGenres;

    genreDropdown.innerHTML = '';
    activeOptionIdx = -1;

    if (!items.length) {
      const empty = document.createElement('div');
      empty.className = 'meta-combobox-empty';
      empty.textContent = availableGenres.length
        ? 'Aucun genre correspondant — tapez librement un nouveau genre'
        : 'Aucun genre indexé — tapez librement un nouveau genre';
      genreDropdown.appendChild(empty);
    } else {
      items.forEach(g => {
        const opt = document.createElement('button');
        opt.type = 'button';
        opt.className = 'meta-combobox-option';
        opt.setAttribute('role', 'option');
        const isSelected = g.toLowerCase() === currentVal && currentVal !== '';
        if (isSelected) {
          opt.classList.add('is-selected');
          opt.setAttribute('aria-selected', 'true');
        }
        const label = document.createElement('span');
        label.textContent = g;
        opt.appendChild(label);
        if (isSelected) {
          const check = document.createElement('span');
          check.textContent = '✓';
          opt.appendChild(check);
        }
        opt.addEventListener('mousedown', (ev) => {
          ev.preventDefault();
          if (genreInput) {
            genreInput.value = g;
            genreInput.focus();
          }
          closeGenreDropdown();
        });
        genreDropdown.appendChild(opt);
      });
    }

    genreDropdown.hidden = false;
    if (genreInput) genreInput.setAttribute('aria-expanded', 'true');
  }

  function highlightOption(delta) {
    if (!genreDropdown || genreDropdown.hidden) return;
    const opts = Array.from(genreDropdown.querySelectorAll('.meta-combobox-option'));
    if (!opts.length) return;
    activeOptionIdx = (activeOptionIdx + delta + opts.length) % opts.length;
    opts.forEach((el, idx) => el.classList.toggle('is-active', idx === activeOptionIdx));
    opts[activeOptionIdx].scrollIntoView({ block: 'nearest' });
  }

  async function loadRulesAndGenres() {
    clearStatus();
    if (!currentArtistKey) return;
    try {
      const url = `/api/artists/${encodeURIComponent(currentArtistKey)}/metadata-rules?artist_name=${encodeURIComponent(currentArtistName)}`;
      const res = await fetch(url, { credentials: 'same-origin' });
      const data = await res.json().catch(() => ({}));
      if (res.ok && data.ok) {
        const rule = data.rule || {};
        if (genreInput) genreInput.value = rule.custom_genre || '';
        if (forceCheckbox) forceCheckbox.checked = Boolean(rule.force_album_artist);
        if (albumArtistInput) {
          albumArtistInput.value = rule.custom_album_artist || currentArtistName;
          albumArtistInput.placeholder = currentArtistName;
        }
        syncAlbumArtistInput();

        if (Array.isArray(data.genres)) {
          mergeGenres(data.genres);
          if (genreDropdown && !genreDropdown.hidden) {
            renderGenreDropdown('');
          }
        }
      }
    } catch (_) {
      syncAlbumArtistInput();
    }
  }

  function openModal(opts) {
    if (opts && typeof opts === 'object') {
      currentArtistKey = String(opts.artistKey || opts.artistName || '').trim();
      currentArtistName = String(opts.artistName || opts.artistKey || '').trim();
      currentOnSaved = typeof opts.onSaved === 'function' ? opts.onSaved : null;
    }
    if (Array.isArray(window.__LIBRARY_GENRES__)) {
      mergeGenres(window.__LIBRARY_GENRES__);
    }
    if (modalTitle) {
      modalTitle.textContent = currentArtistName ? `${baseTitle} — ${currentArtistName}` : baseTitle;
    }
    if (genreInput) genreInput.value = '';
    closeGenreDropdown();
    if (albumArtistInput) {
      albumArtistInput.value = currentArtistName;
      albumArtistInput.placeholder = currentArtistName;
    }
    modal.hidden = false;
    loadRulesAndGenres();
  }

  function closeModal() {
    closeGenreDropdown();
    modal.hidden = true;
  }

  window.openMetadataRulesModal = openModal;

  if (genreToggleBtn) {
    genreToggleBtn.addEventListener('click', function(e) {
      e.preventDefault();
      e.stopPropagation();
      if (genreDropdown && !genreDropdown.hidden) {
        closeGenreDropdown();
      } else {
        // Always show ALL available genres when clicking the dropdown arrow
        renderGenreDropdown('');
        if (genreInput) genreInput.focus();
      }
    });
  }

  if (genreInput) {
    genreInput.addEventListener('input', function() {
      renderGenreDropdown(genreInput.value);
    });
    genreInput.addEventListener('keydown', function(e) {
      if (e.key === 'ArrowDown') {
        e.preventDefault();
        if (genreDropdown && genreDropdown.hidden) {
          renderGenreDropdown('');
        } else {
          highlightOption(1);
        }
      } else if (e.key === 'ArrowUp') {
        e.preventDefault();
        if (genreDropdown && !genreDropdown.hidden) highlightOption(-1);
      } else if (e.key === 'Enter' && genreDropdown && !genreDropdown.hidden && activeOptionIdx >= 0) {
        e.preventDefault();
        const opts = genreDropdown.querySelectorAll('.meta-combobox-option');
        if (opts[activeOptionIdx]) opts[activeOptionIdx].dispatchEvent(new MouseEvent('mousedown'));
      }
    });
  }

  document.addEventListener('click', function(e) {
    if (genreCombobox && genreDropdown && !genreDropdown.hidden && !genreCombobox.contains(e.target)) {
      closeGenreDropdown();
    }
  });

  if (openBtn) {
    openBtn.addEventListener('click', function() {
      openModal({
        artistKey: (openBtn.getAttribute('data-artist-key') || '').trim(),
        artistName: (openBtn.getAttribute('data-artist-name') || '').trim()
      });
    });
  }
  if (closeBtn) closeBtn.addEventListener('click', closeModal);
  modal.addEventListener('click', function(e) {
    if (e.target === modal) closeModal();
  });
  document.addEventListener('keydown', function(e) {
    if (e.key === 'Escape' && !modal.hidden) {
      if (genreDropdown && !genreDropdown.hidden) {
        closeGenreDropdown();
      } else {
        closeModal();
      }
    }
  });

  if (forceCheckbox) {
    forceCheckbox.addEventListener('change', syncAlbumArtistInput);
  }

  function notifySaved(rule) {
    if (rule && rule.custom_genre) {
      mergeGenres([rule.custom_genre]);
    }
    if (typeof currentOnSaved === 'function') {
      try {
        currentOnSaved(rule);
      } catch (_) {}
    }
    window.dispatchEvent(new CustomEvent('metadata:saved', {
      detail: { artistKey: currentArtistKey, artistName: currentArtistName, rule }
    }));
  }

  if (saveBtn) {
    saveBtn.addEventListener('click', async function() {
      if (!currentArtistKey) return;
      const origText = saveBtn.textContent;
      saveBtn.disabled = true;
      try {
        const res = await fetch(`/api/artists/${encodeURIComponent(currentArtistKey)}/metadata-rules`, {
          method: 'POST',
          credentials: 'same-origin',
          headers: {
            'Content-Type': 'application/json',
            'X-CSRFToken': getCsrfToken()
          },
          body: JSON.stringify(collectPayload())
        });
        const data = await res.json().catch(() => ({}));
        if (res.ok && data.ok) {
          const msg = t('metadata.saved', 'Metadata rule saved!');
          showStatus(true, msg);
          notifySaved(data.rule || collectPayload());
          if (window.toast && typeof window.toast.success === 'function') window.toast.success(msg);
        } else {
          const msg = data.error || t('metadata.save_error', 'Failed to save metadata rule');
          showStatus(false, msg);
        }
      } catch (err) {
        showStatus(false, t('metadata.save_error', 'Failed to save metadata rule') + ': ' + err.message);
      } finally {
        saveBtn.disabled = false;
        saveBtn.classList.remove('loading');
        saveBtn.textContent = origText;
      }
    });
  }

  if (applyBtn) {
    applyBtn.addEventListener('click', async function() {
      if (!currentArtistKey) return;
      const origText = applyBtn.textContent;
      applyBtn.disabled = true;
      applyBtn.textContent = t('metadata.applying', 'Applying…');
      try {
        const payload = collectPayload();
        const res = await fetch(`/api/artists/${encodeURIComponent(currentArtistKey)}/apply-metadata-rules`, {
          method: 'POST',
          credentials: 'same-origin',
          headers: {
            'Content-Type': 'application/json',
            'X-CSRFToken': getCsrfToken()
          },
          body: JSON.stringify(payload)
        });
        const data = await res.json().catch(() => ({}));
        if (res.ok && data.ok) {
          const modified = Number(data.modified || 0);
          const scanned = Number(data.scanned || 0);
          const msg = modified > 0
            ? t('metadata.applied_count', '{modified} / {scanned} tracks updated', { modified, scanned })
            : t('metadata.applied_none', 'No tracks needed updating ({scanned} scanned)', { scanned });
          showStatus(true, msg);
          notifySaved(payload);
          if (window.toast && typeof window.toast.success === 'function') window.toast.success(msg);
        } else {
          const msg = data.error || t('metadata.apply_error', 'Failed to apply metadata rules');
          showStatus(false, msg);
        }
      } catch (err) {
        showStatus(false, t('metadata.apply_error', 'Failed to apply metadata rules') + ': ' + err.message);
      } finally {
        applyBtn.disabled = false;
        applyBtn.classList.remove('loading');
        applyBtn.textContent = origText || t('metadata.apply_btn', 'Apply to local files');
      }
    });
  }
});
