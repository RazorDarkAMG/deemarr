// Lively Home interactions
(function(){
  // simple parallax on hero
  var hero = document.querySelector('[data-parallax]');
  if(hero){
    document.addEventListener('scroll', function(){
      var y = window.scrollY || 0;
      hero.style.transform = 'translateY(' + Math.min(20, y*0.06) + 'px)';
    }, {passive:true});
  }
  // Autoplay horizontal scrollers on wheel
  document.querySelectorAll('.scroll-x').forEach(function(row){
    row.addEventListener('wheel', function(e){
      if(Math.abs(e.deltaY) > Math.abs(e.deltaX)){ row.scrollLeft += e.deltaY; e.preventDefault(); }
    }, {passive:false});
  });

  // Strictly hide any card wrapping onto a 2nd+ row in dashboard single-row grids
  function clampSingleRowGrids() {
    document.querySelectorAll('.single-row-grid').forEach(function(grid) {
      var items = Array.prototype.slice.call(grid.children);
      if (!items.length) return;
      items.forEach(function(el) { el.classList.remove('row-overflow-hidden'); });
      var firstTop = items[0].offsetTop;
      for (var i = 1; i < items.length; i++) {
        if (items[i].offsetTop > firstTop + 4) {
          items[i].classList.add('row-overflow-hidden');
        }
      }
    });
  }

  clampSingleRowGrids();
  document.addEventListener('DOMContentLoaded', clampSingleRowGrids);
  window.addEventListener('load', clampSingleRowGrids);
  var resizeTimer = null;
  window.addEventListener('resize', function() {
    if (resizeTimer) clearTimeout(resizeTimer);
    resizeTimer = setTimeout(clampSingleRowGrids, 80);
  });
})();