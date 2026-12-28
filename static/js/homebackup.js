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
})();