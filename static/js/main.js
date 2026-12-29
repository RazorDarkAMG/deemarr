/* ====================================================
   === ENHANCED MAIN.JS - Download Queue & Search ===
   ==================================================== */

/* === UTILITIES === */
function csrftoken(){ 
  try{ 
    return (document.querySelector('meta[name="csrf-token"]')||{}).content || ''; 
  }catch(e){ 
    return ''; 
  } 
}

function getNotifyMode(){ 
  try{ 
    return localStorage.getItem('notifyMode') || 'simple'; 
  }catch(e){ 
    return 'simple'; 
  } 
}

/* === CONSOLE PANEL === */
function ensureConsole(){
  let panel = document.getElementById('cliConsole');
  if (panel) return panel;
  panel = document.createElement('div');
  panel.id = 'cliConsole';
  panel.style.cssText = `
    position: fixed;
    right: 12px;
    bottom: 12px;
    width: 520px;
    max-height: 50vh;
    background: #0f0f0f;
    border: 1px solid #242424;
    border-radius: 10px;
    box-shadow: 0 6px 30px rgba(0,0,0,.5);
    color: #ddd;
    z-index: 9999;
  `;
  panel.innerHTML = `
    <div style="display:flex;align-items:center;justify-content:space-between;padding:10px 12px;border-bottom:1px solid #222;">
      <strong>CLI Output</strong>
      <button id="cliClose" style="background:#222;border:0;color:#aaa;padding:4px 8px;border-radius:6px;cursor:pointer">Close</button>
    </div>
    <pre id="cliBody" style="margin:0;padding:12px;white-space:pre-wrap;max-height:36vh;overflow:auto"></pre>
  `;
  document.body.appendChild(panel);
  panel.querySelector('#cliClose').addEventListener('click', ()=> panel.remove());
  return panel;
}

function showAdvanced(stdout, stderr){
  const p = ensureConsole();
  const pre = p.querySelector('#cliBody');
  pre.textContent = (stdout||'') + (stderr? ('\n--- STDERR ---\n' + stderr): '');
}

/* === TOAST UTILITIES === */
function toastInfo(msg, ms){
  if (window.toast && typeof toast.info === 'function'){
    toast.info(String(msg||''), { duration: Math.max(800, ms||4000) });
  } else if (typeof window.notify === 'function'){
    window.notify(String(msg||''), ms);
  } else {
    console.log('[notify]', msg);
  }
}

function toastError(msg, ms){
  if (window.toast && typeof toast.error === 'function'){
    toast.error(String(msg||''), { duration: Math.max(1200, ms||4200) });
  } else {
    toastInfo(msg, ms);
  }
}

function toastSuccess(msg, ms){
  if (window.toast && typeof toast.success === 'function'){
    toast.success(String(msg||''), { duration: Math.max(1000, ms||3800) });
  } else {
    toastInfo(msg, ms);
  }
}

/* =======================================
   === DOWNLOAD QUEUE MANAGEMENT ===
   ======================================= */
const DownloadQueue = {
  queue: [],
  active: [],
  history: [],
  maxConcurrent: 3,
  
  add(item) {
    const id = `dl-${Date.now()}-${Math.random().toString(36).substr(2, 9)}`;
    const download = {
      id,
      url: item.url,
      title: item.title || 'Unknown',
      type: item.type || 'album',
      artist_id: item.artist_id || item.artistId || '',
      artist_name: item.artist_name || item.artistName || '',
      status: 'queued',
      progress: 0,
      startTime: null,
      endTime: null,
      error: null
    };
    
    this.queue.push(download);
    this.updateUI();
    this.processQueue();
    
    return id;
  },
  
  async processQueue() {
    while (this.active.length < this.maxConcurrent && this.queue.length > 0) {
      const download = this.queue.shift();
      this.active.push(download);
      download.status = 'downloading';
      download.startTime = Date.now();
      this.updateUI();
      
      try {
        await this.executeDownload(download);
        download.status = 'completed';
        download.endTime = Date.now();
        download.progress = 100;
        const okTpl = (window.I18N && window.I18N['downloads.toast_downloaded']) || 'Downloaded: {item}';
        toastSuccess(okTpl.replace('{item}', download.title));
      } catch (error) {
        download.status = 'error';
        download.error = error.message;
        download.endTime = Date.now();
        const errTpl = (window.I18N && window.I18N['downloads.toast_failed']) || 'Failed: {item}';
        toastError(errTpl.replace('{item}', download.title));
      }
      
      // Move to history
      this.active = this.active.filter(d => d.id !== download.id);
      this.history.unshift(download);
      
      // Keep only last 50 in history
      if (this.history.length > 50) {
        this.history = this.history.slice(0, 50);
      }
      
      this.updateUI();
      this.saveToStorage();
    }
  },
  
  async executeDownload(download) {
    const payload = { url: download.url };
    if (download.artist_id) payload.artist_id = String(download.artist_id);
    if (download.artist_name) payload.artist_name = String(download.artist_name);
    const response = await fetch('/api/download', {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'X-CSRFToken': csrftoken()
      },
      body: JSON.stringify(payload)
    });
    
    if (!response.ok) {
      throw new Error(`HTTP ${response.status}`);
    }
    
    const result = await response.json();
    if (!result.ok) {
      throw new Error(result.error || result.stderr || 'Download failed');
    }
    
    return result;
  },
  
  updateUI() {
    const queuePanel = document.getElementById('downloadQueuePanel');
    if (!queuePanel) return;
    
    const queueList = queuePanel.querySelector('.queue-list');
    const activeList = queuePanel.querySelector('.active-list');
    const historyList = queuePanel.querySelector('.history-list');
    
    if (queueList) {
      queueList.innerHTML = this.queue.length === 0 
        ? '<div class="empty-state">No items in queue</div>'
        : this.queue.map(d => this.renderQueueItem(d)).join('');
    }
    
    if (activeList) {
      activeList.innerHTML = this.active.length === 0
        ? '<div class="empty-state">No active downloads</div>'
        : this.active.map(d => this.renderActiveItem(d)).join('');
    }
    
    if (historyList) {
      historyList.innerHTML = this.history.length === 0
        ? '<div class="empty-state">No download history</div>'
        : this.history.slice(0, 10).map(d => this.renderHistoryItem(d)).join('');
    }
    
    // Update badge count
    const badge = document.getElementById('downloadQueueBadge');
    if (badge) {
      const total = this.queue.length + this.active.length;
      badge.textContent = total;
      badge.style.display = total > 0 ? 'block' : 'none';
    }
  },
  
  renderQueueItem(download) {
    return `
      <div class="queue-item" data-id="${download.id}">
        <div class="queue-item-info">
          <div class="queue-item-title">${this.escapeHtml(download.title)}</div>
          <div class="queue-item-meta">${download.type} • Queued</div>
        </div>
        <button class="queue-item-remove" onclick="DownloadQueue.remove('${download.id}')">×</button>
      </div>
    `;
  },
  
  renderActiveItem(download) {
    const elapsed = download.startTime ? Math.floor((Date.now() - download.startTime) / 1000) : 0;
    return `
      <div class="queue-item active">
        <div class="queue-item-info">
          <div class="queue-item-title">${this.escapeHtml(download.title)}</div>
          <div class="queue-item-meta">${download.type} • ${elapsed}s</div>
        </div>
        <div class="loading-spinner"></div>
      </div>
    `;
  },
  
  renderHistoryItem(download) {
    const duration = download.endTime && download.startTime 
      ? Math.floor((download.endTime - download.startTime) / 1000) 
      : 0;
    const statusClass = download.status === 'completed' ? 'success' : 'error';
    const statusText = download.status === 'completed' ? 'Completed' : 'Failed';
    
    return `
      <div class="queue-item history ${statusClass}">
        <div class="queue-item-info">
          <div class="queue-item-title">${this.escapeHtml(download.title)}</div>
          <div class="queue-item-meta">${download.type} • ${statusText} (${duration}s)</div>
        </div>
      </div>
    `;
  },
  
  remove(id) {
    this.queue = this.queue.filter(d => d.id !== id);
    this.updateUI();
    this.saveToStorage();
  },
  
  clear() {
    this.queue = [];
    this.updateUI();
    this.saveToStorage();
  },
  
  clearHistory() {
    this.history = [];
    this.updateUI();
    this.saveToStorage();
  },
  
  saveToStorage() {
    try {
      localStorage.setItem('downloadHistory', JSON.stringify(this.history.slice(0, 20)));
    } catch (e) {
      console.warn('Failed to save download history:', e);
    }
  },
  
  loadFromStorage() {
    try {
      const saved = localStorage.getItem('downloadHistory');
      if (saved) {
        this.history = JSON.parse(saved);
        this.updateUI();
      }
    } catch (e) {
      console.warn('Failed to load download history:', e);
    }
  },
  
  escapeHtml(text) {
    const div = document.createElement('div');
    div.textContent = text;
    return div.innerHTML;
  }
};

/* =====================================
   === INSTANT SEARCH ===
   ===================================== */
const InstantSearch = {
  searchInput: null,
  suggestionsPanel: null,
  recentSearches: [],
  searchTimeout: null,
  currentQuery: '',
  
  init() {
    this.searchInput = document.querySelector('.searchbar input[name="q"]');
    if (!this.searchInput) return;
    
    this.loadRecentSearches();
    this.createSuggestionsPanel();
    this.bindEvents();
  },
  
  createSuggestionsPanel() {
    const wrapper = this.searchInput.parentElement;
    wrapper.style.position = 'relative';
    
    this.suggestionsPanel = document.createElement('div');
    this.suggestionsPanel.className = 'search-suggestions';
    this.suggestionsPanel.style.display = 'none';
    wrapper.appendChild(this.suggestionsPanel);
  },
  
  bindEvents() {
    this.searchInput.addEventListener('input', (e) => {
      clearTimeout(this.searchTimeout);
      const query = e.target.value.trim();
      
      if (query.length === 0) {
        this.hideSuggestions();
        return;
      }
      
      if (query.length < 2) return;
      
      this.searchTimeout = setTimeout(() => {
        this.performSearch(query);
      }, 300);
    });
    
    this.searchInput.addEventListener('focus', () => {
      if (this.searchInput.value.trim().length === 0 && this.recentSearches.length > 0) {
        this.showRecentSearches();
      }
    });
    
    document.addEventListener('click', (e) => {
      if (!this.searchInput.contains(e.target) && !this.suggestionsPanel.contains(e.target)) {
        this.hideSuggestions();
      }
    });
    
    this.searchInput.addEventListener('keydown', (e) => {
      if (e.key === 'Escape') {
        this.hideSuggestions();
      }
    });
  },
  
  async performSearch(query) {
    this.currentQuery = query;
    
    try {
      const response = await fetch(`/search?q=${encodeURIComponent(query)}`);
      const html = await response.text();
      
      const parser = new DOMParser();
      const doc = parser.parseFromString(html, 'text/html');
      
      const artists = Array.from(doc.querySelectorAll('[data-type="artist"]')).slice(0, 3);
      const albums = Array.from(doc.querySelectorAll('[data-type="album"]')).slice(0, 3);
      const playlists = Array.from(doc.querySelectorAll('[data-type="playlist"]')).slice(0, 3);
      
      this.showSuggestions(artists, albums, playlists);
    } catch (error) {
      console.error('Search failed:', error);
    }
  },
  
  showSuggestions(artists, albums, playlists) {
    let html = '';
    
    if (artists.length > 0) {
      html += '<div class="search-suggestion-section">';
      html += '<div class="search-suggestion-header">Artists</div>';
      artists.forEach(item => {
        const name = item.dataset.name || 'Unknown';
        const id = item.dataset.id;
        const image = item.querySelector('img')?.src || '';
        html += this.renderSuggestion('artist', name, id, image);
      });
      html += '</div>';
    }
    
    if (albums.length > 0) {
      html += '<div class="search-suggestion-section">';
      html += '<div class="search-suggestion-header">Albums</div>';
      albums.forEach(item => {
        const name = item.dataset.name || 'Unknown';
        const id = item.dataset.id;
        const image = item.querySelector('img')?.src || '';
        html += this.renderSuggestion('album', name, id, image);
      });
      html += '</div>';
    }
    
    if (artists.length === 0 && albums.length === 0 && playlists.length === 0) {
      html = '<div class="empty-state">No results found</div>';
    }
    
    this.suggestionsPanel.innerHTML = html;
    this.suggestionsPanel.style.display = 'block';
  },
  
  renderSuggestion(type, name, id, image) {
    const url = type === 'artist' ? `/artist/${id}` : `/album/${id}`;
    return `
      <a href="${url}" class="search-suggestion-item" data-type="${type}">
        ${image ? `<img src="${image}" class="search-suggestion-thumb" alt="${name}">` : ''}
        <div class="search-suggestion-info">
          <div class="search-suggestion-title">${this.escapeHtml(name)}</div>
          <div class="search-suggestion-meta">${type}</div>
        </div>
      </a>
    `;
  },
  
  showRecentSearches() {
    if (this.recentSearches.length === 0) return;
    
    let html = `
      <div class="search-recent-header">
        Recent Searches
        <button class="search-clear-btn" onclick="InstantSearch.clearRecent()">Clear</button>
      </div>
    `;
    
    this.recentSearches.forEach(query => {
      html += `
        <a href="/search?q=${encodeURIComponent(query)}" class="search-suggestion-item">
          <div class="search-suggestion-info">
            <div class="search-suggestion-title">${this.escapeHtml(query)}</div>
          </div>
        </a>
      `;
    });
    
    this.suggestionsPanel.innerHTML = html;
    this.suggestionsPanel.style.display = 'block';
  },
  
  hideSuggestions() {
    this.suggestionsPanel.style.display = 'none';
  },
  
  addToRecent(query) {
    this.recentSearches = this.recentSearches.filter(q => q !== query);
    this.recentSearches.unshift(query);
    this.recentSearches = this.recentSearches.slice(0, 5);
    this.saveRecentSearches();
  },
  
  clearRecent() {
    this.recentSearches = [];
    this.saveRecentSearches();
    this.hideSuggestions();
  },
  
  saveRecentSearches() {
    try {
      localStorage.setItem('recentSearches', JSON.stringify(this.recentSearches));
    } catch (e) {
      console.warn('Failed to save recent searches:', e);
    }
  },
  
  loadRecentSearches() {
    try {
      const saved = localStorage.getItem('recentSearches');
      if (saved) {
        this.recentSearches = JSON.parse(saved);
      }
    } catch (e) {
      console.warn('Failed to load recent searches:', e);
    }
  },
  
  escapeHtml(text) {
    const div = document.createElement('div');
    div.textContent = text;
    return div.innerHTML;
  }
};

/* =============================
   === CACHE REFRESH ===
   ============================= */
async function refreshCache() {
  const btn = document.getElementById('refreshCacheBtn');
  if (btn) {
    btn.classList.add('loading');
    btn.disabled = true;
  }
  
  try {
    const r = await fetch('/api/refresh_cache', {
      method: 'POST',
      headers: { 'X-CSRFToken': csrftoken() }
    });
    
    if (r.ok) { 
      toastSuccess('Cache refreshed');
      setTimeout(() => location.reload(), 800);
    } else {
      toastError('Failed to refresh cache');
    }
  } catch (error) {
    toastError('Network error');
  } finally {
    if (btn) {
      btn.classList.remove('loading');
      btn.disabled = false;
    }
  }
}

/* =============================
   === DOWNLOAD & MONITOR ===
   ============================= */
async function downloadUrl(url, options = {}) {
  const title = options.title || 'Item';
  const type = options.type || 'album';
  const artist_id = options.artist_id || options.artistId || '';
  const artist_name = options.artist_name || options.artistName || '';
  
  DownloadQueue.add({ url, title, type, artist_id, artist_name });
  
  // Legacy support for non-queue mode
  if (getNotifyMode() === 'advanced') {
    try {
      const payload = { url };
      if (artist_id) payload.artist_id = String(artist_id);
      if (artist_name) payload.artist_name = String(artist_name);
      const r = await fetch('/api/download', {
        method:'POST',
        headers:{'Content-Type':'application/json', 'X-CSRFToken': csrftoken()},
        body: JSON.stringify(payload)
      });
      const j = await r.json();
      showAdvanced(j.stdout, j.stderr);
    } catch (error) {
      console.error('Download error:', error);
    }
  }
}

async function monitor(kind, target, action) {
  const r = await fetch('/api/monitor', {
    method:'POST',
    headers:{'Content-Type':'application/json', 'X-CSRFToken': csrftoken()},
    body: JSON.stringify({kind, target, action})
  });
  const j = await r.json();
  if (getNotifyMode()==='advanced') {
    showAdvanced(j.stdout, j.stderr);
  } else {
    if (j.ok) toastSuccess(action + ' ' + kind + ' ✔');
    else toastError('Error: ' + (j.stderr || j.error || 'Monitor failed'));
  }
}

/* ===============================
   === SKELETON LOADER MANAGER ===
   =============================== */
function markLoaded(root=document){
  root.querySelectorAll('.loading').forEach(el => el.classList.remove('loading'));
  root.querySelectorAll('.skeleton').forEach(el => {
    el.classList.add('loaded');
    setTimeout(() => el.remove(), 300);
  });
}

/* ===============================
   === EVENT HANDLERS ===
   =============================== */
document.addEventListener('submit', function(e){
  if (e.defaultPrevented) return;
  const form = e.target;
  if(!(form instanceof HTMLFormElement)) return;
  
  const submitBtn = form.querySelector('button[type="submit"]');
  if (submitBtn) {
    submitBtn.classList.add('loading');
    submitBtn.disabled = true;
  }
  
  toastInfo('Submitting…', 2000);
});

document.addEventListener('click', async function(e){
  const btn = e.target.closest('[data-action]');
  if(!btn) return;
  
  const action = btn.getAttribute('data-action');
  
  if(action === 'sync-now'){
    btn.classList.add('loading');
    toastInfo('Starting sync…');
    setTimeout(()=> {
      btn.classList.remove('loading');
      toastSuccess('Sync finished ✅');
    }, 2000);
  }
  
  if(action === 'save-settings'){
    btn.classList.add('loading');
    toastInfo('Saving settings…');
    setTimeout(()=> {
      btn.classList.remove('loading');
      toastSuccess('Settings saved ✅');
    }, 1200);
  }
});

/* ===============================
   === INITIALIZATION ===
   =============================== */
document.addEventListener('DOMContentLoaded', () => {
  // Setup skeleton loaders
  document.querySelectorAll('[data-skeleton-imgs]').forEach(grid => {
    const imgs = grid.querySelectorAll('img');
    if(imgs.length === 0){ 
      markLoaded(grid); 
      return; 
    }
    
    let remaining = imgs.length;
    imgs.forEach(img => {
      if(img.complete){ 
        if(--remaining===0) markLoaded(grid); 
      } else {
        img.addEventListener('load', ()=>{ 
          if(--remaining===0) markLoaded(grid); 
        });
        img.addEventListener('error', ()=>{ 
          if(--remaining===0) markLoaded(grid); 
        });
      }
    });
  });
  
  // Initialize download queue
  DownloadQueue.loadFromStorage();
  
  // Initialize instant search
  InstantSearch.init();
});

// Expose global functions
window.downloadUrl = downloadUrl;
window.monitor = monitor;
window.DownloadQueue = DownloadQueue;
window.InstantSearch = InstantSearch;
