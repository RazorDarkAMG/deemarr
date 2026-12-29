document.addEventListener('DOMContentLoaded', function() {
  const modal = document.getElementById('metadataRulesModal');
  if (!modal) return;

  const openBtn = document.getElementById('openMetadataRulesBtn');
  const closeBtn = document.getElementById('closeMetadataRulesBtn');
  const modalTitle = document.getElementById('metaModalTitle');
  const genreInput = document.getElementById('metaCustomGenre');
  const genresDatalist = document.getElementById('localGenresDatalist');
  const forceCheckbox = document.getElementById('metaForceAlbumArtist');
  const albumArtistInput = document.getElementById('metaCustomAlbumArtist');
  const statusBox = document.getElementById('metaRulesStatus');
  const saveBtn = document.getElementById('saveMetaRuleBtn');
  const applyBtn = document.getElementById('applyMetaRuleBtn');

  const baseTitle = modal.getAttribute('data-base-title') || 'Local Metadata';
  let currentArtistKey = openBtn ? (openBtn.getAttribute('data-artist-key') || '').trim() : '';
  let currentArtistName = openBtn ? (openBtn.getAttribute('data-artist-name') || '').trim() : '';
  let currentOnSaved = null;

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

        if (genresDatalist && Array.isArray(data.genres)) {
          genresDatalist.innerHTML = '';
          data.genres.forEach(g => {
            const opt = document.createElement('option');
            opt.value = g;
            genresDatalist.appendChild(opt);
          });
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
    if (modalTitle) {
      modalTitle.textContent = currentArtistName ? `${baseTitle} — ${currentArtistName}` : baseTitle;
    }
    if (genreInput) genreInput.value = '';
    if (albumArtistInput) {
      albumArtistInput.value = currentArtistName;
      albumArtistInput.placeholder = currentArtistName;
    }
    modal.hidden = false;
    loadRulesAndGenres();
  }

  function closeModal() {
    modal.hidden = true;
  }

  window.openMetadataRulesModal = openModal;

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
    if (e.key === 'Escape' && !modal.hidden) closeModal();
  });

  if (forceCheckbox) {
    forceCheckbox.addEventListener('change', syncAlbumArtistInput);
  }

  function notifySaved(rule) {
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
