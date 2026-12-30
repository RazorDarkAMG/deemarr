(function() {
  const POLL_INTERVAL_MS = 3000;
  const PAGE_SIZE = 25;
  let pollTimer = null;
  let historyItems = [];
  let currentPage = 1;

  const initialEl = document.getElementById('downloads-initial-data');
  let initialData = { active_job: { active: false, status: 'idle' }, recent_downloads: [] };
  if (initialEl) {
    try {
      initialData = JSON.parse(initialEl.textContent || '{}');
    } catch (e) {}
  }

  const badgeEl = document.getElementById('activeJobBadge');
  const emptyEl = document.getElementById('activeJobEmpty');
  const detailsEl = document.getElementById('activeJobDetails');
  const itemEl = document.getElementById('activeJobItem');
  const subEl = document.getElementById('activeJobSub');
  const progressWrapEl = document.getElementById('activeJobProgressWrap');
  const progressFillEl = document.getElementById('activeJobProgressFill');
  const progressPctEl = document.getElementById('activeJobProgressPct');
  const errorEl = document.getElementById('activeJobError');

  const historyCountEl = document.getElementById('downloadsHistoryCount');
  const historyEmptyEl = document.getElementById('downloadsHistoryEmpty');
  const tableWrapEl = document.getElementById('downloadsTableWrap');
  const historyBodyEl = document.getElementById('downloadsHistoryBody');
  const paginationEl = document.getElementById('downloadsPagination');
  const prevPageBtn = document.getElementById('downloadsPrevPageBtn');
  const nextPageBtn = document.getElementById('downloadsNextPageBtn');
  const pageInfoEl = document.getElementById('downloadsPageInfo');

  const refreshBtn = document.getElementById('downloadsRefreshBtn');
  const checkNowBtn = document.getElementById('downloadsCheckNowBtn');
  const clearHistoryBtn = document.getElementById('downloadsClearHistoryBtn');

  function tr(key, fallback, vars) {
    let text = (window.I18N && window.I18N[key]) || fallback || key;
    if (vars) {
      for (const [k, v] of Object.entries(vars)) {
        text = text.replace(`{${k}}`, String(v));
      }
    }
    return text;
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

  function formatDateTime(isoStr) {
    if (!isoStr) return '—';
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

  function syncNavIndicators(isActive) {
    const navDot = document.getElementById('navDownloadsDot');
    const topDot = document.getElementById('topbarDownloadsDot');
    if (navDot) navDot.hidden = !isActive;
    if (topDot) topDot.hidden = !isActive;
  }

  function renderActiveJob(job) {
    const state = job || { active: false, status: 'idle' };
    const status = state.status || 'idle';
    const isActive = Boolean(state.active) || status === 'scanning' || status === 'downloading';

    syncNavIndicators(isActive);

    if (badgeEl) {
      badgeEl.className = 'activity-badge activity-badge--' + status;
      const labels = {
        idle: tr('downloads.status_idle', 'Idle'),
        scanning: tr('downloads.status_scanning', 'Scanning…'),
        downloading: tr('downloads.status_downloading', 'Downloading…'),
        error: tr('downloads.status_error', 'Error')
      };
      badgeEl.textContent = labels[status] || status;
    }

    if (checkNowBtn) {
      checkNowBtn.disabled = isActive;
      checkNowBtn.textContent = isActive
        ? tr('monitoring.cron_running', 'Running…')
        : tr('footer.check_now', 'Check now');
    }

    const showDetails = isActive || (status === 'error' && Boolean(state.error));
    if (emptyEl) {
      emptyEl.hidden = showDetails;
      if (!showDetails) {
        if (state.last_completed_at) {
          const tsStr = formatDateTime(state.last_completed_at);
          const dlCount = Number(state.last_downloaded_count || 0);
          emptyEl.textContent = dlCount > 0
            ? tr('downloads.last_check_downloaded', 'Last check: {time} — {count} release(s) downloaded', { time: tsStr, count: dlCount })
            : tr('downloads.last_check_none', 'Last check: {time} — no new releases found', { time: tsStr });
        } else {
          emptyEl.textContent = tr('downloads.idle_message', 'No Deemon task is currently running.');
        }
      }
    }
    if (detailsEl) {
      detailsEl.hidden = !showDetails;
      detailsEl.style.display = showDetails ? '' : 'none';
    }

    if (!showDetails) {
      if (progressWrapEl) {
        progressWrapEl.hidden = true;
        progressWrapEl.style.display = 'none';
      }
      if (progressFillEl) {
        progressFillEl.classList.remove('indeterminate');
        progressFillEl.style.width = '0%';
      }
      if (progressPctEl) progressPctEl.textContent = '';
      return;
    }

    if (itemEl) {
      if (state.artist && state.title) {
        itemEl.textContent = `${state.artist} — ${state.title}`;
      } else if (state.item) {
        itemEl.textContent = state.item;
      } else if (state.action) {
        itemEl.textContent = state.action;
      } else {
        itemEl.textContent = tr('downloads.status_scanning', 'Scanning…');
      }
    }

    const totalReleases = Number(state.total_releases || 0);
    const completedReleases = Number(state.completed_releases || 0);
    const totalTracks = state.total_tracks != null ? Number(state.total_tracks) : 0;
    const downloadedCount = Number(state.downloaded_count || 0);
    const hasBatch = totalReleases > 0;
    const effectiveProgress = hasBatch
      ? Math.max(0, Math.min(100, Math.round((completedReleases / totalReleases) * 100)))
      : (typeof state.progress === 'number' && state.progress >= 0 && state.progress <= 100
          ? Math.round(state.progress)
          : null);

    if (subEl) {
      const parts = [];
      if (state.action) parts.push(state.action);
      if (hasBatch) {
        parts.push(
          tr('downloads.releases_progress', '{done} / {total} releases', {
            done: completedReleases,
            total: totalReleases
          })
        );
      }
      if (totalTracks > 0 && downloadedCount <= totalTracks && (downloadedCount > 0 || hasBatch)) {
        parts.push(
          tr('downloads.tracks_progress', '{count} / {total} tracks downloaded', {
            count: downloadedCount,
            total: totalTracks
          })
        );
      } else if (downloadedCount > 0) {
        parts.push(
          tr('downloads.tracks_downloaded', '{count} track(s) downloaded', {
            count: downloadedCount
          })
        );
      }
      if (state.updated_at) {
        parts.push(formatDateTime(state.updated_at));
      }
      subEl.textContent = parts.join(' · ');
    }

    if (progressWrapEl && progressFillEl && progressPctEl) {
      if (isActive) {
        progressWrapEl.hidden = false;
        progressWrapEl.style.display = '';
        if (effectiveProgress !== null) {
          progressFillEl.classList.remove('indeterminate');
          progressFillEl.style.width = `${effectiveProgress}%`;
          progressPctEl.textContent = `${effectiveProgress}%`;
        } else {
          progressFillEl.style.width = '';
          progressFillEl.classList.add('indeterminate');
          progressPctEl.textContent = '';
        }
      } else {
        progressWrapEl.hidden = true;
        progressWrapEl.style.display = 'none';
      }
    }

    if (errorEl) {
      if (state.error) {
        errorEl.hidden = false;
        errorEl.textContent = state.error;
      } else {
        errorEl.hidden = true;
        errorEl.textContent = '';
      }
    }
  }

  function renderHistory(items) {
    historyItems = Array.isArray(items) ? items : [];
    const totalCount = historyItems.length;
    if (historyCountEl) historyCountEl.textContent = String(totalCount);
    if (clearHistoryBtn) clearHistoryBtn.disabled = totalCount === 0;

    if (totalCount === 0) {
      currentPage = 1;
      if (historyEmptyEl) historyEmptyEl.hidden = false;
      if (tableWrapEl) tableWrapEl.hidden = true;
      if (paginationEl) paginationEl.hidden = true;
      if (historyBodyEl) historyBodyEl.innerHTML = '';
      return;
    }

    const totalPages = Math.max(1, Math.ceil(totalCount / PAGE_SIZE));
    if (currentPage > totalPages) currentPage = totalPages;
    if (currentPage < 1) currentPage = 1;

    const startIdx = (currentPage - 1) * PAGE_SIZE;
    const pageItems = historyItems.slice(startIdx, startIdx + PAGE_SIZE);

    if (historyEmptyEl) historyEmptyEl.hidden = true;
    if (tableWrapEl) tableWrapEl.hidden = false;

    if (paginationEl) {
      paginationEl.hidden = totalPages <= 1;
      if (pageInfoEl) {
        pageInfoEl.textContent = tr('downloads.page_of', 'Page {page} / {total}', {
          page: currentPage,
          total: totalPages
        });
      }
      if (prevPageBtn) prevPageBtn.disabled = currentPage <= 1;
      if (nextPageBtn) nextPageBtn.disabled = currentPage >= totalPages;
    }

    if (historyBodyEl) {
      historyBodyEl.innerHTML = pageItems.map(entry => {
        const st = entry.status || 'ok';
        const isOk = st === 'ok';
        const isInfo = st === 'info';
        const badgeClass = isOk
          ? 'dl-status-badge--ok'
          : (isInfo ? 'dl-status-badge--info' : 'dl-status-badge--error');
        const badgeText = isOk
          ? tr('downloads.badge_ok', 'Success')
          : (isInfo ? tr('downloads.badge_info', 'No changes') : tr('downloads.badge_error', 'Failed'));
        const errHtml = (!isOk && !isInfo && entry.error)
          ? `<div class="dl-error-detail">${escHtml(entry.error)}</div>`
          : '';
        const coverHtml = entry.cover_url
          ? `<img class="dl-release-cover" src="${escHtml(entry.cover_url)}" alt="" loading="lazy" />`
          : '';
        const artistName = String(entry.artist || '').trim();
        const artistId = String(entry.artist_id || '').trim();
        let artistHtml = escHtml(artistName || '—');
        if (artistName && artistName.toLowerCase() !== 'deemon' && artistId) {
          artistHtml = `<a class="dl-artist-link" href="/artist/${encodeURIComponent(artistId)}">${escHtml(artistName)}</a>`;
        }
        return `
          <tr>
            <td class="dl-date-cell">${escHtml(formatDateTime(entry.timestamp || entry.date))}</td>
            <td class="dl-artist-cell">${artistHtml}</td>
            <td class="dl-release-cell">
              <div class="dl-release-row">
                ${coverHtml}
                <div class="dl-release-text">
                  <div>${escHtml(entry.title || '—')}</div>
                  ${errHtml}
                </div>
              </div>
            </td>
            <td><span class="dl-status-badge ${badgeClass}">${escHtml(badgeText)}</span></td>
          </tr>
        `;
      }).join('');
    }
  }

  function stopPolling() {
    if (pollTimer) {
      clearInterval(pollTimer);
      pollTimer = null;
    }
  }

  function startPolling() {
    if (pollTimer) return;
    pollTimer = setInterval(() => {
      fetchDownloadsStatus(false);
    }, POLL_INTERVAL_MS);
  }

  function applyStatus(data) {
    const job = (data && data.active_job) || { active: false, status: 'idle' };
    const recent = (data && data.recent_downloads) || [];
    renderActiveJob(job);
    renderHistory(recent);

    const isActive = Boolean(job.active) || job.status === 'scanning' || job.status === 'downloading';
    if (isActive) {
      startPolling();
    } else {
      stopPolling();
    }
  }

  async function fetchDownloadsStatus(showSpinner) {
    if (showSpinner && refreshBtn) refreshBtn.disabled = true;
    try {
      const res = await fetch('/api/downloads/status', { credentials: 'same-origin' });
      const data = await res.json().catch(() => null);
      if (res.ok && data) {
        applyStatus(data);
      }
    } catch (e) {
    } finally {
      if (showSpinner && refreshBtn) refreshBtn.disabled = false;
    }
  }

  if (prevPageBtn) {
    prevPageBtn.addEventListener('click', () => {
      if (currentPage > 1) {
        currentPage -= 1;
        renderHistory(historyItems);
      }
    });
  }

  if (nextPageBtn) {
    nextPageBtn.addEventListener('click', () => {
      const totalPages = Math.max(1, Math.ceil(historyItems.length / PAGE_SIZE));
      if (currentPage < totalPages) {
        currentPage += 1;
        renderHistory(historyItems);
      }
    });
  }

  if (refreshBtn) {
    refreshBtn.addEventListener('click', () => fetchDownloadsStatus(true));
  }

  if (clearHistoryBtn) {
    clearHistoryBtn.addEventListener('click', async () => {
      clearHistoryBtn.disabled = true;
      try {
        const res = await fetch('/api/downloads/history/clear', {
          method: 'POST',
          credentials: 'same-origin',
          headers: { 'X-CSRFToken': typeof csrftoken === 'function' ? csrftoken() : '' }
        });
        const data = await res.json().catch(() => ({}));
        if (res.ok && (data.status === 'ok' || data.ok)) {
          renderHistory([]);
          if (window.toast) toast.success(tr('downloads.history_cleared', 'History cleared'));
        } else {
          if (window.toast) toast.error((data && data.error) || tr('monitoring.error_occurred', 'An error occurred'));
          fetchDownloadsStatus(false);
        }
      } catch (e) {
        if (window.toast) toast.error((e && e.message) || tr('monitoring.error_occurred', 'An error occurred'));
        fetchDownloadsStatus(false);
      }
    });
  }

  if (checkNowBtn) {
    checkNowBtn.addEventListener('click', async () => {
      checkNowBtn.disabled = true;
      checkNowBtn.textContent = tr('monitoring.cron_running', 'Running…');
      try {
        const res = await fetch('/api/monitoring/run-now', {
          method: 'POST',
          credentials: 'same-origin',
          headers: { 'X-CSRFToken': typeof csrftoken === 'function' ? csrftoken() : '' }
        });
        const data = await res.json().catch(() => ({}));
        if (res.ok && data.ok) {
          if (window.toast) toast.success(tr('monitoring.cron_started', 'Manual check started'));
          startPolling();
          fetchDownloadsStatus(false);
        } else if (res.status === 409) {
          if (window.toast) toast.info(tr('monitoring.cron_already_running', 'A check is already running'));
          startPolling();
          fetchDownloadsStatus(false);
        } else {
          const errMsg = (data && data.error) || tr('monitoring.error_occurred', 'An error occurred');
          if (window.toast) toast.error(errMsg, { sticky: true });
          fetchDownloadsStatus(false);
        }
      } catch (e) {
        if (window.toast) toast.error(e.message || tr('monitoring.error_occurred', 'An error occurred'), { sticky: true });
        fetchDownloadsStatus(false);
      }
    });
  }

  document.addEventListener('DOMContentLoaded', () => {
    applyStatus(initialData);
    fetchDownloadsStatus(false);
  });
})();
