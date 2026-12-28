(function () {
  document.addEventListener('DOMContentLoaded', function () {
    const filterInput = document.getElementById('discoverGenreFilter');
    const grid = document.getElementById('discoverGenresGrid');
    if (!filterInput || !grid) return;

    const pills = Array.from(grid.querySelectorAll('.discover-genre-pill'));
    filterInput.addEventListener('input', function () {
      const q = (filterInput.value || '').trim().toLowerCase();
      pills.forEach(function (pill) {
        const name = pill.getAttribute('data-genre-name') || '';
        pill.style.display = (!q || name.includes(q)) ? '' : 'none';
      });
    });
  });
})();
