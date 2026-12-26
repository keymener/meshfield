/* MeshField site — click a screenshot to view it fullscreen (lightbox).
   No dependency, works offline. Close with click anywhere or Escape. */
(function () {
  'use strict';

  function onReady(fn) {
    if (document.readyState !== 'loading') { fn(); }
    else { document.addEventListener('DOMContentLoaded', fn); }
  }

  onReady(function () {
    var overlay = null;

    function onKey(e) {
      if (e.key === 'Escape') { close(); }
    }

    function close() {
      if (!overlay) { return; }
      overlay.remove();
      overlay = null;
      document.removeEventListener('keydown', onKey);
      document.body.style.overflow = '';
    }

    function open(img) {
      close();
      overlay = document.createElement('div');
      overlay.className = 'lightbox';
      overlay.setAttribute('role', 'dialog');
      overlay.setAttribute('aria-label', img.alt || 'Screenshot');

      var full = document.createElement('img');
      full.src = img.currentSrc || img.src;
      full.alt = img.alt || '';
      overlay.appendChild(full);

      var figure = img.closest('figure');
      var cap = figure ? figure.querySelector('figcaption') : null;
      if (cap) {
        var caption = document.createElement('div');
        caption.className = 'lightbox-caption';
        caption.textContent = cap.textContent;
        overlay.appendChild(caption);
      }

      var hint = document.createElement('div');
      hint.className = 'lightbox-hint';
      var lang = (document.documentElement.lang || 'fr').toLowerCase();
      hint.textContent = lang.indexOf('fr') === 0
        ? 'Clic ou Échap pour fermer'
        : 'Click or press Escape to close';
      overlay.appendChild(hint);

      overlay.addEventListener('click', close);
      document.addEventListener('keydown', onKey);
      document.body.appendChild(overlay);
      document.body.style.overflow = 'hidden';
    }

    document.querySelectorAll('main figure img').forEach(function (img) {
      img.classList.add('zoomable');
      img.addEventListener('click', function () { open(img); });
    });
  });
})();
