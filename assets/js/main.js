// SwapnaLoka — mobile menu, reveal-on-scroll, footer year
(function () {
  var toggle = document.querySelector('.nav__toggle');
  var menu = document.getElementById('menu');
  if (toggle && menu) {
    toggle.addEventListener('click', function () {
      var open = menu.classList.toggle('open');
      toggle.setAttribute('aria-expanded', open ? 'true' : 'false');
    });
    menu.addEventListener('click', function (e) {
      if (e.target.tagName === 'A') { menu.classList.remove('open'); toggle.setAttribute('aria-expanded', 'false'); }
    });
  }

  // video mood filter
  var fbtns = document.querySelectorAll('.vfilter button');
  fbtns.forEach(function (b) {
    b.addEventListener('click', function () {
      var f = b.getAttribute('data-f');
      fbtns.forEach(function (x) { x.classList.toggle('on', x === b); });
      var scope = b.closest('section') || document;
      scope.querySelectorAll('[data-c]').forEach(function (v) {
        var c = v.getAttribute('data-c') || '';
        var hit = f === 'all' || c === f || c.split(' ').indexOf(f) >= 0;
        v.classList.toggle('hide', !hit);
      });
    });
  });

  var yr = document.getElementById('yr');
  if (yr) yr.textContent = new Date().getFullYear();

  if ('IntersectionObserver' in window) {
    var els = document.querySelectorAll('.section h2, .card, .focus__item, .cover, .article, .hobby, .timeline li, .newsletter, .explore a, .assoc__card, .spost');
    var io = new IntersectionObserver(function (entries) {
      entries.forEach(function (en) {
        if (en.isIntersecting) { en.target.classList.add('in'); io.unobserve(en.target); }
      });
    }, { rootMargin: '0px 0px -8% 0px' });
    els.forEach(function (el) { el.classList.add('reveal'); io.observe(el); });
    // safety net: never leave content hidden (print, crawlers, odd viewports)
    setTimeout(function () { els.forEach(function (el) { el.classList.add('in'); }); }, 2500);
  }
})();
