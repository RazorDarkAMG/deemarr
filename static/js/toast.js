/*! 
 * Enhanced Toast Notification System v2.0
 * Features: stackable, auto-dismiss, queue, a11y, sound, persistence, grouping, undo
 */
(function(){
  const SVG = {
    success: '<svg viewBox="0 0 24 24" width="20" height="20" aria-hidden="true"><path fill="currentColor" d="M9.5 16.2 5.8 12.5l1.4-1.4 2.3 2.3 5.3-5.3 1.4 1.4z"/></svg>',
    error:   '<svg viewBox="0 0 24 24" width="20" height="20" aria-hidden="true"><path fill="currentColor" d="M12 2a10 10 0 1 0 .001 20.001A10 10 0 0 0 12 2zm-1 5h2v7h-2V7zm0 9h2v2h-2v-2z"/></svg>',
    info:    '<svg viewBox="0 0 24 24" width="20" height="20" aria-hidden="true"><path fill="currentColor" d="M11 9h2V7h-2v2zm0 8h2v-6h-2v6zm1-14a10 10 0 1 0 .001 20.001A10 10 0 0 0 12 3z"/></svg>',
    warning: '<svg viewBox="0 0 24 24" width="20" height="20" aria-hidden="true"><path fill="currentColor" d="M1 21h22L12 2 1 21zm12-3h-2v2h2v-2zm0-6h-2v5h2v-5z"/></svg>',
    close:   '<svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true"><path fill="currentColor" d="M6.4 4.9 4.9 6.4 10.5 12l-5.6 5.6 1.5 1.5L12 13.5l5.6 5.6 1.5-1.5L13.5 12l5.6-5.6-1.5-1.5L12 10.5z"/></svg>',
    download: '<svg viewBox="0 0 24 24" width="20" height="20" aria-hidden="true"><path fill="currentColor" d="M19 9h-4V3H9v6H5l7 7 7-7zM5 18v2h14v-2H5z"/></svg>',
    upload: '<svg viewBox="0 0 24 24" width="20" height="20" aria-hidden="true"><path fill="currentColor" d="M9 16h6v-6h4l-7-7-7 7h4zm-4 2h14v2H5z"/></svg>',
    music: '<svg viewBox="0 0 24 24" width="20" height="20" aria-hidden="true"><path fill="currentColor" d="M12 3v9.28c-.47-.17-.97-.28-1.5-.28C8.01 12 6 14.01 6 16.5S8.01 21 10.5 21c2.31 0 4.2-1.75 4.45-4H15V6h4V3h-7z"/></svg>'
  };

  // Sound effects (optional)
  const SOUNDS = {
    success: () => playBeep([523.25, 659.25], [0.1, 0.15], 0.3),
    error: () => playBeep([329.63, 261.63], [0.1, 0.15], 0.4),
    info: () => playBeep([440], [0.08], 0.2),
    warning: () => playBeep([392, 349.23], [0.08, 0.12], 0.3)
  };

  function playBeep(frequencies, durations, volume = 0.3) {
    if (!window.AudioContext && !window.webkitAudioContext) return;
    try {
      const ctx = new (window.AudioContext || window.webkitAudioContext)();
      let time = ctx.currentTime;
      
      frequencies.forEach((freq, i) => {
        const osc = ctx.createOscillator();
        const gain = ctx.createGain();
        
        osc.connect(gain);
        gain.connect(ctx.destination);
        
        osc.frequency.value = freq;
        osc.type = 'sine';
        
        gain.gain.setValueAtTime(volume, time);
        gain.gain.exponentialRampToValueAtTime(0.01, time + durations[i]);
        
        osc.start(time);
        osc.stop(time + durations[i]);
        
        time += durations[i];
      });
    } catch (e) {
      // Silent fail for audio
    }
  }

  function createContainer(position){
    let el = document.querySelector('.toast-container');
    if (!el){
      el = document.createElement('div');
      el.className = 'toast-container';
      el.setAttribute('data-pos', position || 'top-right');
      el.setAttribute('role', 'region');
      el.setAttribute('aria-live', 'polite');
      el.setAttribute('aria-label', 'Notifications');
      document.body.appendChild(el);
    }else{
      if (position) el.setAttribute('data-pos', position);
    }
    return el;
  }

  function now(){ return performance && performance.now ? performance.now() : Date.now(); }

  function Toasts(opts){
    const options = Object.assign({
      position: 'top-right',
      max: 5,
      duration: 4000,
      pauseOnHover: true,
      duplicate: false,
      sound: false,              // Enable sound effects
      persist: false,            // Persist notifications in localStorage
      groupSimilar: false,       // Group similar notifications
      animation: 'slide',        // 'slide', 'fade', 'bounce'
      theme: 'dark',             // 'dark', 'light', 'auto'
      compact: false,            // Compact mode for mobile
      vibrate: false             // Vibration on mobile (requires permission)
    }, opts || {});

    const container = createContainer(options.position);
    const queue = [];
    const live = new Map(); // id -> toast data
    const groups = new Map(); // message hash -> group info
    let counter = 0;

    // Load persisted notifications
    if (options.persist) {
      try {
        const stored = localStorage.getItem('toast_history');
        if (stored) {
          const history = JSON.parse(stored);
          // Could display recent notifications on page load
        }
      } catch (e) {}
    }

    function _icon(type){
      return SVG[type] || SVG.info;
    }

    function _makeId(){ return 't' + (++counter) + '-' + Math.random().toString(36).slice(2,7); }

    function _hash(str) {
      let hash = 0;
      for (let i = 0; i < str.length; i++) {
        const char = str.charCodeAt(i);
        hash = ((hash << 5) - hash) + char;
        hash = hash & hash;
      }
      return hash.toString(36);
    }

    function _playSound(type) {
      if (options.sound && SOUNDS[type]) {
        SOUNDS[type]();
      }
    }

    function _vibrate(pattern = [100, 50, 100]) {
      if (options.vibrate && navigator.vibrate) {
        navigator.vibrate(pattern);
      }
    }

    function _persist(data) {
      if (!options.persist) return;
      try {
        const stored = localStorage.getItem('toast_history');
        const history = stored ? JSON.parse(stored) : [];
        history.unshift({
          ...data,
          timestamp: Date.now()
        });
        // Keep last 50
        localStorage.setItem('toast_history', JSON.stringify(history.slice(0, 50)));
      } catch (e) {}
    }

    function _dismiss(id, reason){
      const data = live.get(id);
      if (!data) return;
      live.delete(id);
      
      // Remove from group if grouped
      if (data.groupId) {
        const group = groups.get(data.groupId);
        if (group) {
          group.count--;
          if (group.count <= 0) {
            groups.delete(data.groupId);
          }
        }
      }
      
      const el = data.el;
      el.classList.remove('show');
      el.classList.add('dismissing');
      
      // Call onDismiss callback if provided
      if (data.onDismiss) {
        data.onDismiss(reason);
      }
      
      // allow transition
      setTimeout(()=>{
        el.remove();
        document.dispatchEvent(new CustomEvent('toast:dismissed', {
          detail: {id, reason: reason || 'dismiss', type: data.type}
        }));
        _drain();
      }, 300);
    }

    function _updateGroupCount(groupId, count) {
      const group = groups.get(groupId);
      if (group && group.el) {
        const badge = group.el.querySelector('.toast-badge');
        if (badge) {
          badge.textContent = count > 1 ? `×${count}` : '';
          badge.style.display = count > 1 ? 'flex' : 'none';
        }
      }
    }

    function _create({type, title, message, duration, sticky, actions, dismissible, id, onDismiss, undoable, onUndo}){
      id = id || _makeId();
      
      // Check for grouping
      let groupId = null;
      if (options.groupSimilar) {
        groupId = _hash(message + type);
        if (groups.has(groupId)) {
          const group = groups.get(groupId);
          group.count++;
          _updateGroupCount(groupId, group.count);
          
          // Flash the existing toast
          if (group.el) {
            group.el.classList.add('flash');
            setTimeout(() => group.el.classList.remove('flash'), 300);
          }
          return id;
        }
      }
      
      const el = document.createElement('div');
      el.className = 'toast toast--' + (type || 'info');
      if (options.compact) el.classList.add('toast--compact');
      if (options.animation) el.classList.add('toast--anim-' + options.animation);
      
      el.setAttribute('data-id', id);
      el.setAttribute('role', 'status');
      el.setAttribute('aria-live', type === 'error' ? 'assertive' : 'polite');
      
      el.innerHTML = `
        <div class="ico">${_icon(type)}</div>
        <div class="content">
          ${title ? `<div class="title"></div>` : ''}
          <div class="msg"></div>
          ${options.groupSimilar ? '<span class="toast-badge"></span>' : ''}
        </div>
        <div class="actions">
          ${undoable ? '<button class="undo-btn" aria-label="Undo">Undo</button>' : ''}
          ${dismissible !== false ? `<button class="close" aria-label="Dismiss">${SVG.close}</button>` : ''}
        </div>
        <div class="progress"></div>
      `;
      
      const msgEl = el.querySelector('.msg');
      const titleEl = el.querySelector('.title');
      if (title && titleEl) titleEl.textContent = String(title);
      msgEl.textContent = String(message || '');

      // Undo button
      const undoBtn = el.querySelector('.undo-btn');
      if (undoBtn) {
        undoBtn.addEventListener('click', () => {
          if (onUndo) onUndo();
          _dismiss(id, 'undo');
        });
      }

      // Custom actions
      if (actions && actions.length){
        const actWrap = el.querySelector('.actions');
        actions.forEach(a => {
          const b = document.createElement('button');
          b.className = 'btn toast-action-btn';
          b.textContent = a.label || 'Action';
          b.addEventListener('click', (ev)=>{
            if (typeof a.onClick === 'function') {
              a.onClick(ev, {id, dismiss: (r)=>_dismiss(id, r||'action')});
            }
          });
          actWrap.insertBefore(b, actWrap.firstChild);
        });
      }

      // close button
      const closeBtn = el.querySelector('.close');
      if (closeBtn){
        closeBtn.addEventListener('click', ()=> _dismiss(id, 'close'));
      }

      // Swipe to dismiss on mobile
      let touchStartX = 0;
      let touchStartY = 0;
      el.addEventListener('touchstart', (e) => {
        touchStartX = e.touches[0].clientX;
        touchStartY = e.touches[0].clientY;
      });
      
      el.addEventListener('touchmove', (e) => {
        const touchEndX = e.touches[0].clientX;
        const touchEndY = e.touches[0].clientY;
        const deltaX = touchEndX - touchStartX;
        const deltaY = touchEndY - touchStartY;
        
        // Only swipe horizontally
        if (Math.abs(deltaX) > Math.abs(deltaY) && Math.abs(deltaX) > 20) {
          el.style.transform = `translateX(${deltaX}px)`;
          el.style.opacity = 1 - Math.abs(deltaX) / 200;
        }
      });
      
      el.addEventListener('touchend', (e) => {
        const touchEndX = e.changedTouches[0].clientX;
        const deltaX = touchEndX - touchStartX;
        
        if (Math.abs(deltaX) > 100) {
          _dismiss(id, 'swipe');
        } else {
          el.style.transform = '';
          el.style.opacity = '';
        }
      });

      // hover pause
      let hovered = false;
      if (options.pauseOnHover){
        el.addEventListener('mouseenter', ()=> hovered = true);
        el.addEventListener('mouseleave', ()=> hovered = false);
      }

      // timer / progress (skip auto-dismiss when sticky or duration === 0)
      const isSticky = Boolean(sticky) || duration === 0 || duration === Infinity;
      const prog = el.querySelector('.progress');
      let rafId = 0;

      if (isSticky) {
        if (prog) prog.style.display = 'none';
      } else {
        const total = Math.max(800, duration || options.duration);
        const start = now();
        let last = start;

        function step(ts){
          if (hovered){ last = ts; rafId = requestAnimationFrame(step); return; }
          const elapsed = ts - start - (hovered ? (ts-last) : 0);
          const pct = Math.max(0, 1 - (elapsed/total));
          if (prog) prog.style.transform = `scaleX(${pct})`;
          if (elapsed >= total){ _dismiss(id, 'timeout'); return; }
          rafId = requestAnimationFrame(step);
        }
        rafId = requestAnimationFrame(step);
      }

      el.addEventListener('remove', ()=> { if (rafId) cancelAnimationFrame(rafId); });

      // insert + show
      container.appendChild(el);
      requestAnimationFrame(()=> el.classList.add('show'));

      // Escape key to dismiss latest
      const escHandler = (e) => {
        if (e.key === 'Escape' && live.size > 0){
          const lastId = Array.from(live.keys()).pop();
          _dismiss(lastId, 'esc');
        }
      };
      document.addEventListener('keydown', escHandler, { once: true });

      // Store group reference
      if (groupId) {
        groups.set(groupId, { count: 1, el, id });
      }

      live.set(id, { el, type, groupId, onDismiss });
      
      // Play sound and vibrate
      _playSound(type);
      if (type === 'error' || type === 'warning') {
        _vibrate();
      }
      
      // Persist
      _persist({ type, title, message, timestamp: Date.now() });
      
      document.dispatchEvent(new CustomEvent('toast:shown', {detail:{id, type, title, message}}));
      return id;
    }

    function _drain(){
      // fill slots from queue
      while (live.size < options.max && queue.length){
        const job = queue.shift();
        _create(job);
      }
    }

    function _enqueue(payload){
      // duplicate prevention
      if (options.duplicate === false){
        for (const d of live.values()){
          const m = d.el.querySelector('.msg');
          if (m && m.textContent === String(payload.message||'')) return null;
        }
        for (const q of queue){
          if (String(q.message||'') === String(payload.message||'')) return null;
        }
      }
      if (live.size >= options.max){
        queue.push(payload);
        return null;
      } else {
        return _create(payload);
      }
    }

    function show(type, message, opts){
      const o = Object.assign({}, opts || {}, { type, message });
      return _enqueue(o);
    }

    function success(msg, opts){ return show('success', msg, opts); }
    function error(msg, opts){ return show('error', msg, opts); }
    function info(msg, opts){ return show('info', msg, opts); }
    function warning(msg, opts){ return show('warning', msg, opts); }

    // Special notification types
    function download(msg, opts) {
      return show('success', msg, Object.assign({}, opts, {
        type: 'success',
        title: opts?.title || '⬇️ Download'
      }));
    }

    function upload(msg, opts) {
      return show('info', msg, Object.assign({}, opts, {
        type: 'info',
        title: opts?.title || '⬆️ Upload'
      }));
    }

    async function promise(p, texts, opts){
      const id = show('info', texts && texts.loading || 'Working…', Object.assign({dismissible:false}, opts));
      try{
        const val = await p;
        show('success', texts && texts.success || 'Done', opts);
        if (id) {
          const t = live.get(id);
          if (t) {
            t.el.classList.add('success-transition');
            setTimeout(() => {
              t.el.remove();
              live.delete(id);
            }, 400);
          }
        }
        return val;
      }catch(e){
        show('error', (texts && texts.error) ? String(texts.error) : (e && e.message) || 'Something failed', opts);
        if (id){
          const t = live.get(id);
          if (t) t.el.remove();
          live.delete(id);
        }
        throw e;
      }
    }

    function configure(newOpts){
      Object.assign(options, newOpts || {});
      createContainer(options.position);
    }

    function dismissAll() {
      for (const id of live.keys()) {
        _dismiss(id, 'dismissAll');
      }
      queue.length = 0;
    }

    function getHistory() {
      if (!options.persist) return [];
      try {
        const stored = localStorage.getItem('toast_history');
        return stored ? JSON.parse(stored) : [];
      } catch (e) {
        return [];
      }
    }

    function clearHistory() {
      try {
        localStorage.removeItem('toast_history');
      } catch (e) {}
    }

    // public api
    return {
      show, 
      success, 
      error, 
      info, 
      warning, 
      download,
      upload,
      promise, 
      configure,
      dismissAll,
      getHistory,
      clearHistory
    };
  }

  // expose singleton
  window.toast = Toasts();
  
  // Auto-detect theme
  if (window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)').matches) {
    window.toast.configure({ theme: 'dark' });
  }
})();
