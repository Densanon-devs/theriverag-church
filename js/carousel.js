// Home page photo carousels (Jordan, 2027-01-02). Turns every
// `.gallery-strip.gallery-layout-carousel` (gallery_strip with
// `layout: carousel`) into a one-photo-at-a-time slider: arrows, dots,
// swipe (native scroll-snap), keyboard, auto-advance every 6s (paused on
// hover/focus/touch, off-screen, or with reduced motion). The strip and its
// items stay as the engine wrote them, so the editor and lightbox still work.
(function () {
  var strips = document.querySelectorAll('.gallery-strip.gallery-layout-carousel');
  var reduce = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;

  Array.prototype.forEach.call(strips, function (track) {
    var slides = Array.prototype.slice.call(track.querySelectorAll(':scope > .gallery-item'));
    if (!slides.length) return;

    slides.forEach(function (s, i) {
      var img = s.querySelector('img');
      if (img) {
        s.style.setProperty('--rc-bg', 'url("' + (img.currentSrc || img.src).replace(/"/g, '%22') + '")');
        if (i > 0) img.loading = 'lazy';
      }
      s.setAttribute('role', 'group');
      s.setAttribute('aria-roledescription', 'slide');
      s.setAttribute('aria-label', (i + 1) + ' of ' + slides.length);
    });

    var wrap = document.createElement('div');
    wrap.className = 'rc-carousel';
    wrap.setAttribute('role', 'region');
    wrap.setAttribute('aria-roledescription', 'carousel');
    wrap.setAttribute('aria-label', 'Photos');
    // The wave edge masks the whole carousel, controls included.
    ['wave-bottom', 'wave-top'].forEach(function (c) {
      if (track.classList.contains(c)) { track.classList.remove(c); wrap.classList.add(c); }
    });
    track.parentNode.insertBefore(wrap, track);
    wrap.appendChild(track);
    track.classList.add('rc-track');
    track.setAttribute('tabindex', '0');

    if (slides.length < 2) return;

    function btn(cls, label, text) {
      var b = document.createElement('button');
      b.type = 'button';
      b.className = 'rc-carousel__btn ' + cls;
      b.setAttribute('aria-label', label);
      b.textContent = text;
      wrap.appendChild(b);
      return b;
    }
    var prev = btn('rc-carousel__btn--prev', 'Previous photo', '\u2039');
    var next = btn('rc-carousel__btn--next', 'Next photo', '\u203A');

    var dotsBox = document.createElement('div');
    dotsBox.className = 'rc-carousel__dots';
    var dots = slides.map(function (_, i) {
      var d = document.createElement('button');
      d.type = 'button';
      d.className = 'rc-carousel__dot';
      d.setAttribute('aria-label', 'Show photo ' + (i + 1));
      d.addEventListener('click', function () { go(i); restart(); });
      dotsBox.appendChild(d);
      return d;
    });
    wrap.appendChild(dotsBox);

    function current() {
      return Math.max(0, Math.min(slides.length - 1, Math.round(track.scrollLeft / (track.clientWidth || 1))));
    }
    function go(i) {
      var n = (i + slides.length) % slides.length;
      track.scrollTo({ left: n * track.clientWidth, behavior: reduce ? 'auto' : 'smooth' });
    }
    function mark() {
      var c = current();
      dots.forEach(function (d, i) { d.setAttribute('aria-current', i === c ? 'true' : 'false'); });
    }
    var raf;
    track.addEventListener('scroll', function () {
      cancelAnimationFrame(raf);
      raf = requestAnimationFrame(mark);
    }, { passive: true });
    mark();

    prev.addEventListener('click', function () { go(current() - 1); restart(); });
    next.addEventListener('click', function () { go(current() + 1); restart(); });
    track.addEventListener('keydown', function (e) {
      if (e.key === 'ArrowLeft') { e.preventDefault(); go(current() - 1); restart(); }
      if (e.key === 'ArrowRight') { e.preventDefault(); go(current() + 1); restart(); }
    });
    window.addEventListener('resize', function () { track.scrollLeft = current() * track.clientWidth; });

    // Auto-advance
    var timer = null, paused = false, visible = false;
    function stop() { clearInterval(timer); timer = null; }
    function start() {
      stop();
      if (reduce || paused || !visible || document.hidden) return;
      timer = setInterval(function () { go(current() + 1); }, 6000);
    }
    function restart() { start(); }
    wrap.addEventListener('mouseenter', function () { paused = true; stop(); });
    wrap.addEventListener('mouseleave', function () { paused = false; start(); });
    wrap.addEventListener('focusin', function () { paused = true; stop(); });
    wrap.addEventListener('focusout', function () { paused = false; start(); });
    wrap.addEventListener('touchstart', function () { paused = true; stop(); }, { passive: true });
    document.addEventListener('visibilitychange', start);
    if ('IntersectionObserver' in window) {
      new IntersectionObserver(function (entries) {
        visible = entries[0].isIntersecting;
        start();
      }, { threshold: 0.4 }).observe(wrap);
    } else {
      visible = true;
      start();
    }
  });
})();
