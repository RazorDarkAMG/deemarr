/* =====================================================
   === ENHANCED DOWNLOAD.JS - Progress Tracking ===
   ===================================================== */

(function(){
  'use strict';
  
  // === DEBUG LOGGING ===
  console.log('[DOWNLOAD.JS] Script loaded and initializing...');
  console.log('[DOWNLOAD.JS] Document ready state:', document.readyState);
  
  // Prevent sticky focus / hover state on release cards after browser Back (bfcache)
  document.addEventListener('click', function(e) {
    const cardLink = e.target.closest('a.card[data-release-id]');
    if (cardLink && !e.target.closest('.card-quick-dl-btn')) {
      cardLink.blur();
    }
  }, true);

  window.addEventListener('pageshow', function() {
    if (document.activeElement && typeof document.activeElement.blur === 'function') {
      if (document.activeElement.matches('a.card, .card-quick-dl-btn')) {
        document.activeElement.blur();
      }
    }
    document.querySelectorAll('.card-quick-dl-btn.downloading').forEach(function(b) {
      b.classList.remove('downloading');
    });
  });

  /* === DOWNLOAD BUTTON HANDLER === */
  document.addEventListener('click', async function(e){
    const btn = e.target.closest('.dl-btn, .btn-download, .track-download-btn, [data-quick-download], [data-download], [data-download-url], [data-deezer-url]');
    if (!btn) return;
    if (
      btn.hasAttribute('data-monitor-button') ||
      btn.hasAttribute('data-edit-follow-types') ||
      btn.closest('#metadataRulesModal, #followArtistModal')
    ) {
      return;
    }

    const isQuickDl = btn.hasAttribute('data-quick-download') || btn.classList.contains('card-quick-dl-btn');
    if (isQuickDl || btn.closest('a')) {
      e.preventDefault();
      e.stopPropagation();
    }

    // Prevent double-clicks
    if (btn.classList.contains('downloading')) return;

    const url = btn.dataset.deezerUrl ||
                btn.getAttribute('data-deezer-url') ||
                btn.dataset.downloadUrl ||
                btn.getAttribute('data-download-url') ||
                btn.dataset.url;
    
    // Get metadata for better UI & target artist context
    const rawTitle = (btn.dataset.title || btn.getAttribute('aria-label') || 'Item').trim();
    const artistName = (btn.dataset.artist || btn.getAttribute('data-artist') || '').trim();
    const artistId = (btn.dataset.artistId || btn.getAttribute('data-artist-id') || '').trim();
    const title = (artistName && !rawTitle.toLowerCase().startsWith(artistName.toLowerCase()))
      ? `${artistName} — ${rawTitle}`
      : rawTitle;
    const type = btn.dataset.type || 'album';

    const tr = (key, fallback, itemVal) => {
      const tpl = (window.I18N && window.I18N[key]) || fallback;
      return tpl.replace('{item}', String(itemVal || ''));
    };
    
    console.log('[DOWNLOAD.JS] Extracted data', { url, title, type });
    
    if(!url){ 
      console.error('[DOWNLOAD.JS] ERROR - No URL found!');
      console.error('[DOWNLOAD.JS] Button element:', btn);
      console.error('[DOWNLOAD.JS] Button attributes:', Array.from(btn.attributes).map(a => ({ name: a.name, value: a.value })));
      if (window.toast && toast.error) {
        toast.error('No download URL found');
      } else if (window.notify) {
        notify('No URL to download');
      }
      return; 
    }
    
    console.log('Download initiated:', { url, title, type });
    
    // Check if DownloadQueue is available
    if (window.DownloadQueue) {
      window.DownloadQueue.add({
        url,
        title,
        type,
        artist_id: artistId,
        artist_name: artistName
      });
      if (isQuickDl && window.toast && typeof toast.success === 'function') {
        toast.success(tr('downloads.toast_added', 'Download added: {item}', title));
      }
      
      // Visual feedback on button
      const originalHTML = btn.innerHTML;
      
      btn.classList.add('downloading');
      btn.innerHTML = isQuickDl
        ? '✓'
        : '<span class="loading-spinner"></span> Queued';
      
      setTimeout(() => {
        btn.classList.remove('downloading');
        btn.innerHTML = originalHTML;
      }, 2000);
      
      return;
    }
    
    // Fallback to direct download
    directDownload(btn, url, title, { artist_id: artistId, artist_name: artistName });
    
  }, false);
  
  /* === DIRECT DOWNLOAD (Fallback) === */
  async function directDownload(btn, url, title, artistCtx = {}) {
    const originalText = btn.textContent;
    const originalHTML = btn.innerHTML;
    
    btn.classList.add('downloading');
    btn.disabled = true;
    btn.innerHTML = '<span class="loading-spinner"></span> Downloading';
    
    if (window.notify) {
      notify('Queued: ' + (title || url));
    }
    
    try {
      const payload = { url };
      if (artistCtx && artistCtx.artist_id) payload.artist_id = String(artistCtx.artist_id);
      if (artistCtx && artistCtx.artist_name) payload.artist_name = String(artistCtx.artist_name);
      const response = await fetch('/api/download', {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          'X-CSRFToken': getCSRFToken()
        },
        body: JSON.stringify(payload)
      });
      
      if (!response.ok) {
        throw new Error('HTTP ' + response.status);
      }
      
      const data = await response.json();
      
      if (data.ok) {
        // Success
        btn.classList.remove('downloading');
        btn.classList.add('download-success');
        btn.innerHTML = '✓ Downloaded';
        
        const dlTpl = (window.I18N && window.I18N['downloads.toast_downloaded']) || 'Downloaded: {item}';
        const dlMsg = dlTpl.replace('{item}', title);
        if (window.toast && toast.success) {
          toast.success(dlMsg);
        } else if (window.notify) {
          notify(dlMsg);
        }
        
        setTimeout(() => {
          btn.classList.remove('download-success');
          btn.innerHTML = originalHTML;
          btn.disabled = false;
        }, 3000);
      } else {
        throw new Error(data.error || data.stderr || 'Download failed');
      }
      
    } catch (err) {
      // Error
      btn.classList.remove('downloading');
      btn.classList.add('download-error');
      btn.innerHTML = '✗ Failed';
      
      if (window.toast && toast.error) {
        toast.error('Download failed: ' + err.message);
      } else if (window.notify) {
        notify('Download error: ' + err.message, 2600);
      }
      
      setTimeout(() => {
        btn.classList.remove('download-error');
        btn.innerHTML = originalHTML;
        btn.disabled = false;
      }, 3000);
    }
  }
  
  /* === PLAYLIST AS ALBUM DOWNLOAD === */
  document.addEventListener('click', async function(e){
    const btn = e.target.closest('[data-playlist-as-album]');
    if (!btn) return;
    
    e.preventDefault();
    e.stopPropagation();
    
    const playlistId = btn.dataset.playlistId;
    if (!playlistId) return;
    
    // Show modal or form for album metadata
    showPlaylistAsAlbumModal(playlistId);
  });
  
  function showPlaylistAsAlbumModal(playlistId) {
    // This would need a corresponding modal in the HTML
    // For now, just log that it was clicked
    console.log('Playlist as album clicked:', playlistId);
    
    if (window.notify) {
      notify('Playlist as album feature - please set album name and artist', 3000);
    }
  }
  
  /* === BATCH DOWNLOAD HANDLER === */
  window.batchDownload = async function(urls, titles = []) {
    if (!Array.isArray(urls) || urls.length === 0) {
      if (window.notify) notify('No URLs provided for batch download');
      return;
    }
    
    if (window.toast && toast.info) {
      toast.info(`Starting batch download of ${urls.length} items`);
    }
    
    for (let i = 0; i < urls.length; i++) {
      const url = urls[i];
      const title = titles[i] || `Item ${i + 1}`;
      
      if (window.DownloadQueue) {
        window.DownloadQueue.add({ 
          url, 
          title, 
          type: 'album' 
        });
      } else {
        // Fallback: sequential downloads with delay
        await new Promise(resolve => setTimeout(resolve, 1000));
        try {
          await fetch('/api/download', {
            method: 'POST',
            headers: {
              'Content-Type': 'application/json',
              'X-CSRFToken': getCSRFToken()
            },
            body: JSON.stringify({ url })
          });
        } catch (err) {
          console.error('Batch download error:', err);
        }
      }
    }
    
    if (window.toast && toast.success) {
      toast.success(`Queued ${urls.length} items for download`);
    }
  };
  
  /* === DOWNLOAD STATUS INDICATOR === */
  function createDownloadIndicator(parentElement, title) {
    const indicator = document.createElement('div');
    indicator.className = 'download-indicator';
    indicator.innerHTML = `
      <div class="download-indicator-header">
        <span class="download-indicator-title">${escapeHtml(title)}</span>
        <span class="download-indicator-status">Downloading...</span>
      </div>
      <div class="download-progress-bar">
        <div class="download-progress-fill" style="width: 0%"></div>
      </div>
    `;
    
    if (parentElement) {
      parentElement.appendChild(indicator);
    } else {
      document.body.appendChild(indicator);
    }
    
    return {
      element: indicator,
      setProgress(percent) {
        const fill = indicator.querySelector('.download-progress-fill');
        if (fill) fill.style.width = `${percent}%`;
      },
      setStatus(status) {
        const statusEl = indicator.querySelector('.download-indicator-status');
        if (statusEl) statusEl.textContent = status;
      },
      remove() {
        indicator.classList.add('fade-out');
        setTimeout(() => indicator.remove(), 300);
      }
    };
  }
  
  /* === UTILITIES === */
  function getCSRFToken() {
    try {
      const meta = document.querySelector('meta[name="csrf-token"]');
      if (meta && meta.content) return meta.content;
      
      const match = document.cookie.match(/csrf_token=([^;]+)/);
      return match ? decodeURIComponent(match[1]) : '';
    } catch (e) {
      return '';
    }
  }
  
  function escapeHtml(text) {
    const div = document.createElement('div');
    div.textContent = text;
    return div.innerHTML;
  }
  
  /* === DOWNLOAD QUEUE PANEL TOGGLE === */
  document.addEventListener('click', function(e){
    const btn = e.target.closest('[data-toggle-queue]');
    if (!btn) return;
    
    const panel = document.getElementById('downloadQueuePanel');
    if (!panel) return;
    
    panel.classList.toggle('active');
  });
  
  /* === EXPOSE API === */
  window.downloadAPI = {
    directDownload,
    createDownloadIndicator,
    batchDownload: window.batchDownload
  };
  
})();
