/**
 * Shared Per-Artist Follow & Release Types Modal controller
 * Used by both /library (monitoring-page.js) and /artist/<id> (monitoring.js).
 */
(function () {
  const DEFAULT_TYPES = ['album', 'ep', 'single'];
  let activeOptions = null;
  let isSubmitting = false;

  function tr(key, fallback, vars) {
    let text = (window.I18N && window.I18N[key]) || fallback || key;
    if (vars) {
      for (const [k, v] of Object.entries(vars)) {
        text = text.replace(`{${k}}`, String(v));
      }
    }
    return text;
  }

  function getEls() {
    return {
      modal: document.getElementById('followArtistModal'),
      title: document.getElementById('followModalTitle'),
      closeBtn: document.getElementById('closeFollowArtistModalBtn'),
      cancelBtn: document.getElementById('cancelFollowArtistBtn'),
      saveBtn: document.getElementById('saveFollowArtistBtn'),
      status: document.getElementById('followModalStatus'),
      cbAlbum: document.getElementById('followTypeAlbum'),
      cbEp: document.getElementById('followTypeEp'),
      cbSingle: document.getElementById('followTypeSingle'),
    };
  }

  function setStatus(msg, isError) {
    const { status } = getEls();
    if (!status) return;
    if (!msg) {
      status.hidden = true;
      status.textContent = '';
      status.classList.remove('error', 'success');
      return;
    }
    status.hidden = false;
    status.textContent = msg;
    status.classList.toggle('error', Boolean(isError));
    status.classList.toggle('success', !isError);
  }

  function getSelectedReleaseTypes() {
    const { cbAlbum, cbEp, cbSingle } = getEls();
    const selected = [];
    if (cbAlbum && cbAlbum.checked) selected.push('album');
    if (cbEp && cbEp.checked) selected.push('ep');
    if (cbSingle && cbSingle.checked) selected.push('single');
    return selected;
  }

  function closeModal() {
    const { modal, saveBtn } = getEls();
    if (modal) modal.hidden = true;
    if (saveBtn) {
      saveBtn.disabled = false;
      saveBtn.textContent = tr('follow_modal.save_btn', 'Save follow');
    }
    setStatus('', false);
    isSubmitting = false;
    activeOptions = null;
  }

  window.formatReleaseTypesLabel = function (types) {
    const list = Array.isArray(types) && types.length ? types : DEFAULT_TYPES;
    const labels = [];
    if (list.includes('album')) labels.push(tr('follow_modal.albums', 'Albums'));
    if (list.includes('ep')) labels.push(tr('follow_modal.eps', 'EPs'));
    if (list.includes('single')) labels.push(tr('follow_modal.singles', 'Singles'));
    return labels.join(' · ');
  };

  window.openFollowArtistModal = function (opts) {
    const els = getEls();
    if (!els.modal) return false;

    activeOptions = opts || {};
    const artistName = String(activeOptions.artistName || '').trim() || 'Artist';
    const initialTypes = Array.isArray(activeOptions.releaseTypes) && activeOptions.releaseTypes.length
      ? activeOptions.releaseTypes
      : DEFAULT_TYPES;

    if (els.title) {
      els.title.textContent = tr('follow_modal.title', 'Follow {name}', { name: artistName });
    }
    if (els.cbAlbum) els.cbAlbum.checked = initialTypes.includes('album');
    if (els.cbEp) els.cbEp.checked = initialTypes.includes('ep');
    if (els.cbSingle) els.cbSingle.checked = initialTypes.includes('single');

    if (els.saveBtn) {
      els.saveBtn.disabled = false;
      els.saveBtn.textContent = tr('follow_modal.save_btn', 'Save follow');
    }
    setStatus('', false);
    isSubmitting = false;
    els.modal.hidden = false;
    return true;
  };

  window.closeFollowArtistModal = closeModal;

  function init() {
    const els = getEls();
    if (!els.modal) return;

    if (els.closeBtn) els.closeBtn.addEventListener('click', closeModal);
    if (els.cancelBtn) els.cancelBtn.addEventListener('click', closeModal);
    els.modal.addEventListener('click', (e) => {
      if (e.target === els.modal && !isSubmitting) closeModal();
    });
    document.addEventListener('keydown', (e) => {
      if (e.key === 'Escape' && !els.modal.hidden && !isSubmitting) {
        closeModal();
      }
    });

    if (els.saveBtn) {
      els.saveBtn.addEventListener('click', async () => {
        if (isSubmitting || !activeOptions) return;
        const selected = getSelectedReleaseTypes();
        if (!selected.length) {
          setStatus(tr('follow_modal.select_at_least_one', 'Please select at least one release type.'), true);
          return;
        }
        setStatus('', false);
        isSubmitting = true;
        els.saveBtn.disabled = true;
        els.saveBtn.textContent = tr('artist.updating', 'Updating...');

        try {
          if (typeof activeOptions.onConfirm === 'function') {
            const ok = await activeOptions.onConfirm(selected);
            if (ok !== false) {
              closeModal();
              return;
            }
          } else {
            closeModal();
            return;
          }
        } catch (err) {
          setStatus((err && err.message) || tr('monitoring.error_occurred', 'An error occurred'), true);
        } finally {
          isSubmitting = false;
          if (!els.modal.hidden && els.saveBtn) {
            els.saveBtn.disabled = false;
            els.saveBtn.textContent = tr('follow_modal.save_btn', 'Save follow');
          }
        }
      });
    }
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init);
  } else {
    init();
  }
})();
