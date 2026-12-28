
(function(){
  function qs(s, el=document){ return el.querySelector(s); }
  function on(el, ev, fn){ el && el.addEventListener(ev, fn); }

  const root = qs('#floating-player');
  const audio = qs('#fp-audio', root);
  const cover = qs('#fp-cover', root);
  const title = qs('#fp-title', root);
  const sub   = qs('#fp-sub', root);
  const btnPlay = qs('#fp-play', root);
  const btnClose = qs('#fp-close', root);

  function show(){ root.classList.remove('hidden'); }
  function hide(){ root.classList.add('hidden'); audio.pause(); }

  function playPreview({src, coverUrl, titleText, subText}){
    if(!src){ notify?.('No preview available for this track'); return; }
    cover.src = coverUrl || '';
    title.textContent = titleText || '—';
    sub.textContent = subText || '—';
    audio.src = src;
    audio.play().then(()=>{
      show();
      btnPlay.textContent = '⏸';
    }).catch(err=>{
      console.error('play error', err);
      notify?.('Playback failed');
    });
  }

  on(btnPlay, 'click', ()=>{
    if(audio.paused){ audio.play(); btnPlay.textContent = '⏸'; }
    else { audio.pause(); btnPlay.textContent = '▶'; }
  });
  on(btnClose, 'click', hide);
  on(audio, 'ended', ()=> btnPlay.textContent='▶');

  // Delegate clicks for track rows and album tiles
  document.addEventListener('click', (ev) => {
  // 1) If the click is on a regular link, let it navigate (artist link works).
  if (ev.target.closest('a')) return;

  // 2) Only trigger previews when the click is on the artwork image (.thumb)
  //    or on an explicit play target you might add later ([data-play="preview"]).
  const playEl = ev.target.closest('.thumb, [data-play="preview"]');
  if (!playEl) return;

  const row = playEl.closest('[data-preview]');
  if (row) {
    ev.preventDefault();
    const src = row.getAttribute('data-preview');
    const coverUrl = row.getAttribute('data-cover') || (row.querySelector('img')?.src);
    const titleText = row.getAttribute('data-title') || row.querySelector('.title,.track-title')?.textContent?.trim();
    const subText = row.getAttribute('data-sub') || row.querySelector('.sub,.track-sub')?.textContent?.trim();
    window.deemonPlayer?.playPreview({ src, coverUrl, titleText, subText });
  }
});


  // Expose for manual calls if needed
  window.deemonPlayer = { playPreview, hide };
})();
