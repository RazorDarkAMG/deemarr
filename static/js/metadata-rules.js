document.addEventListener('DOMContentLoaded', function() {
  const openBtn = document.getElementById('openMetadataRulesBtn');
  const modal = document.getElementById('metadataRulesModal');
  if (!openBtn || !modal) return;

  const closeBtn = document.getElementById('closeMetadataRulesBtn');
  const genreInput = document.getElementById('metaCustomGenre');
  const genresDatalist = document.getElementById('localGenresDatalist');
  const forceCheckbox = document.getElementById('metaForceAlbumArtist');
  const albumArtistInput = document.getElementById('metaCustomAlbumArtist');
  const statusBox = document.getElementById('metaRulesStatus');
  const saveBtn = document.getElementById('saveMetaRuleBtn');
  const applyBtn = document.getElementById('applyMetaRuleBtn');

  const artistKey = (openBtn.getAttribute('data-artist-key') || '').trim();
  const artistName = (openBtn.getAttribute('data-artist-name') || '').trim();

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
      artist_name: artistName,
      custom_genre: (genreInput?.value || '').trim(),
      force_album_artist: Boolean(forceCheckbox?.checked),
      custom_album_artist: (albumArtistInput?.value || artistName).trim()
    };
  }

  async function loadRulesAndGenres() {
    clearStatus();
    try {
      const url = `/api/artists/${encodeURIComponent(artistKey)}/metadata-rules?artist_name=${encodeURIComponent(artistName)}`;
      const res = await fetch(url, { credentials: 'same-origin' });
      const data = await res.json().catch(() => ({}));
      if (res.ok && data.ok) {
        const rule = data.rule || {};
        if (genreInput) genreInput.value = rule.custom_genre || '';
        if (forceCheckbox) forceCheckbox.checked = Boolean(rule.force_album_artist);
        if (albumArtistInput) albumArtistInput.value = rule.custom_album_artist || artistName;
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

  function openModal() {
    modal.hidden = false;
    loadRulesAndGenres();
  }

  function closeModal() {
    modal.hidden = true;
  }

  openBtn.addEventListener('click', openModal);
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

  if (saveBtn) {
    saveBtn.addEventListener('click', async function() {
      const origText = saveBtn.textContent;
      saveBtn.disabled = true;
      try {
        const res = await fetch(`/api/artists/${encodeURIComponent(artistKey)}/metadata-rules`, {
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
      const origText = applyBtn.textContent;
      applyBtn.disabled = true;
      applyBtn.textContent = t('metadata.applying', 'Applying…');
      try {
        const res = await fetch(`/api/artists/${encodeURIComponent(artistKey)}/apply-metadata-rules`, {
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
          const modified = Number(data.modified || 0);
          const scanned = Number(data.scanned || 0);
          const msg = modified > 0
            ? t('metadata.applied_count', '{modified} / {scanned} tracks updated', { modified, scanned })
            : t('metadata.applied_none', 'No tracks needed updating ({scanned} scanned)', { scanned });
          showStatus(true, msg);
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
