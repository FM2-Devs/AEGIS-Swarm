/* Dünyalar sayfası: simülasyon karelerini büyüten ışık kutusu. Kitaplık kullanılmaz. */
(function () {
  'use strict';
  var oge = Array.prototype.slice.call(document.querySelectorAll('.galeri-ac'));
  if (!oge.length || typeof HTMLDialogElement === 'undefined') { return; }
  var kutu = document.createElement('dialog');
  kutu.className = 'galeri-kutu';
  kutu.setAttribute('aria-label', 'Büyütülmüş görüntü');
  kutu.innerHTML = '<div class="galeri-ic"><img alt=""><div class="galeri-alt" aria-live="polite"><strong></strong><span></span></div></div>' +
    '<button type="button" class="galeri-dugme galeri-kapat" aria-label="Kapat">✕</button>' +
    '<button type="button" class="galeri-dugme galeri-onceki" aria-label="Önceki görüntü">‹</button>' +
    '<button type="button" class="galeri-dugme galeri-sonraki" aria-label="Sonraki görüntü">›</button>';
  document.body.appendChild(kutu);
  var img = kutu.querySelector('img'), baslik = kutu.querySelector('strong'), aciklama = kutu.querySelector('.galeri-alt span');
  var kapat = kutu.querySelector('.galeri-kapat'), onceki = kutu.querySelector('.galeri-onceki'), sonraki = kutu.querySelector('.galeri-sonraki');
  var sira = 0, tetikleyen = null;

  function goster(i) {
    sira = (i + oge.length) % oge.length;
    var o = oge[sira], k = o.querySelector('img'), fc = o.parentNode.querySelector('figcaption');
    img.src = k.getAttribute('src'); img.alt = k.getAttribute('alt');
    baslik.textContent = fc.querySelector('strong').textContent;
    aciklama.textContent = fc.lastChild.textContent + ' (Gazebo simülasyonundan alınmıştır.)';
  }
  function ac(i) {
    tetikleyen = oge[i];
    goster(i);
    document.documentElement.style.overflow = 'hidden';
    kutu.showModal();
    kapat.focus();
  }
  function kapa() { if (kutu.open) { kutu.close(); } }
  kutu.addEventListener('close', function () {
    document.documentElement.style.overflow = '';
    if (tetikleyen) { tetikleyen.focus(); }
  });
  oge.forEach(function (o, i) { o.addEventListener('click', function () { ac(i); }); });
  kapat.addEventListener('click', kapa);
  onceki.addEventListener('click', function () { goster(sira - 1); });
  sonraki.addEventListener('click', function () { goster(sira + 1); });
  // Boş alana ve çerçeve dışına tıklayınca kapanır.
  kutu.addEventListener('click', function (e) { if (e.target === kutu || e.target.classList.contains('galeri-ic')) { kapa(); } });
  kutu.addEventListener('keydown', function (e) {
    if (e.key === 'ArrowLeft') { e.preventDefault(); goster(sira - 1); }
    else if (e.key === 'ArrowRight') { e.preventDefault(); goster(sira + 1); }
    else if (e.key === 'Tab') {
      // Odak yalnız ışık kutusundaki üç düğme arasında döner.
      var d = [kapat, onceki, sonraki], j = d.indexOf(document.activeElement);
      e.preventDefault();
      d[(j + (e.shiftKey ? d.length - 1 : 1)) % d.length].focus();
    }
  });
})();
