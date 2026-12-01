/* AEGIS sitesi: ortak betik. Tema, üst menü, alt bilgi, beliriş animasyonu ve sayaç. */
(function () {
  'use strict';

  // Tek yerden değiştirilebilen dış bağlantı.
  var GITHUB_URL = 'https://github.com/FM2-Devs/AEGIS-Swarm';
  var GELISTIRENLER = ['mikaildeger', 'miracbozacioglu', 'omerfarukguner'];

  // Menü öğeleri: [dosya, etiket]. Bağlantılar göreli yollardır.
  var SAYFALAR = [
    ['index.html', 'Genel bakış'],
    ['mimari.html', 'Mimari'],
    ['dunyalar.html', 'Dünyalar'],
    ['deneyler.html', 'Deneyler'],
    ['sonuclar.html', 'Sonuçlar'],
    ['onizleme.html', 'Önizleme'],
    ['yeniden-uret.html', 'Yeniden üret']
  ];

  var kok = document.documentElement;
  // ?animasyonsuz sorgusu, ekran görüntüsü almak için animasyonları kapatır.
  var azHareket = window.matchMedia('(prefers-reduced-motion: reduce)').matches || /[?&]animasyonsuz/.test(location.search);

  /* ---------- Tema: sayfa çizilmeden uygulanır ---------- */
  function kayitliTema() {
    try { return localStorage.getItem('aegis-tema'); } catch (e) { return null; }
  }
  function sistemTemasi() {
    return window.matchMedia('(prefers-color-scheme: dark)').matches ? 'koyu' : 'acik';
  }
  function temaUygula(t) {
    kok.setAttribute('data-tema', t);
    var m = document.querySelector('meta[name="theme-color"]');
    if (m) { m.setAttribute('content', t === 'koyu' ? '#000000' : '#ffffff'); }
  }
  temaUygula(kayitliTema() || sistemTemasi());
  kok.classList.add('js');

  // Kullanıcı seçim yapmadıysa sistem temasındaki değişiklik izlenir.
  if (window.matchMedia) {
    var mq = window.matchMedia('(prefers-color-scheme: dark)');
    var izle = function () { if (!kayitliTema()) { temaUygula(sistemTemasi()); temaDugmeGuncelle(); } };
    if (mq.addEventListener) { mq.addEventListener('change', izle); }
  }

  var AY = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M20 14.5A8 8 0 0 1 9.5 4a8 8 0 1 0 10.5 10.5z"/></svg>';
  var GUNES = '<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/></svg>';

  function temaDugmeGuncelle() {
    var d = document.getElementById('tema-dugme');
    if (!d) { return; }
    var koyu = kok.getAttribute('data-tema') === 'koyu';
    d.innerHTML = koyu ? GUNES : AY;
    d.setAttribute('aria-label', koyu ? 'Açık temaya geç' : 'Koyu temaya geç');
    d.setAttribute('title', koyu ? 'Açık tema' : 'Koyu tema');
  }

  /* ---------- Üst menü ve alt bilgi ---------- */
  function dosyaAdi() {
    var p = location.pathname.split('/').pop();
    return p === '' ? 'index.html' : p;
  }

  function menuKur() {
    var yer = document.getElementById('ust-yer');
    if (!yer) { return; }
    var aktif = dosyaAdi();
    var li = SAYFALAR.map(function (s) {
      var cur = s[0] === aktif ? ' aria-current="page"' : '';
      return '<li><a href="' + s[0] + '"' + cur + '>' + s[1] + '</a></li>';
    }).join('');
    li += '<li><a href="' + GITHUB_URL + '" rel="noopener" aria-label="AEGIS GitHub deposu (yeni bağlantı)">GitHub</a></li>';
    var logoSvg = '<svg viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round"><path d="M12 2.5 20 5.5v6c0 5-3.3 8.6-8 10-4.7-1.4-8-5-8-10v-6z"/></svg>';
    yer.outerHTML =
      '<header class="ust-menu"><div class="ic">' +
      '<a class="logo" href="index.html" aria-label="AEGIS, ana sayfaya git">' + logoSvg + 'AEGIS</a>' +
      '<nav aria-label="Ana menü"><ul class="menu-liste" id="menu-liste">' + li + '</ul></nav>' +
      '<div class="menu-sag">' +
      '<button type="button" class="dugme-ikon" id="tema-dugme"></button>' +
      '<button type="button" class="dugme-ikon hamburger" id="hamburger" aria-expanded="false" aria-controls="menu-liste" aria-label="Menüyü aç">' +
      '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 7h16M4 12h16M4 17h16"/></svg></button>' +
      '</div></div></header>';

    var hb = document.getElementById('hamburger');
    var liste = document.getElementById('menu-liste');
    function kapat() {
      liste.classList.remove('acik');
      hb.setAttribute('aria-expanded', 'false');
      hb.setAttribute('aria-label', 'Menüyü aç');
    }
    hb.addEventListener('click', function () {
      var acik = liste.classList.toggle('acik');
      hb.setAttribute('aria-expanded', acik ? 'true' : 'false');
      hb.setAttribute('aria-label', acik ? 'Menüyü kapat' : 'Menüyü aç');
    });
    document.addEventListener('keydown', function (e) {
      if (e.key === 'Escape' && liste.classList.contains('acik')) { kapat(); hb.focus(); }
    });
    liste.addEventListener('click', function (e) { if (e.target.tagName === 'A') { kapat(); } });

    var td = document.getElementById('tema-dugme');
    td.addEventListener('click', function () {
      var yeni = kok.getAttribute('data-tema') === 'koyu' ? 'acik' : 'koyu';
      temaUygula(yeni);
      try { localStorage.setItem('aegis-tema', yeni); } catch (e) { /* depolama kapalı olabilir */ }
      temaDugmeGuncelle();
    });
    temaDugmeGuncelle();
  }

  function altBilgiKur() {
    var yer = document.getElementById('alt-yer');
    if (!yer) { return; }
    var li = SAYFALAR.map(function (s) { return '<li><a href="' + s[0] + '">' + s[1] + '</a></li>'; }).join('');
    yer.outerHTML =
      '<footer class="alt-bilgi"><div class="kap ic">' +
      '<div><p><strong>AEGIS</strong></p>' +
      '<p>Bu bir simülasyon deneyidir. Gerçek uçuş ya da gömülü donanım doğrulaması yoktur.</p>' +
      '<p>Lisans: GNU AGPL-3.0. Kaynak kod: <a href="' + GITHUB_URL + '" rel="noopener">GitHub</a>.</p>' +
      '<p>Geliştirenler: ' + GELISTIRENLER.map(function (g) { return '<a href="https://github.com/' + g + '" rel="noopener">' + g + '</a>'; }).join(', ') + '.</p></div>' +
      '<nav aria-label="Alt bilgi menüsü"><ul>' + li + '</ul></nav></div></footer>';
  }

  /* ---------- Beliriş animasyonu ---------- */
  function belirKur() {
    var ogeler = document.querySelectorAll('.belir');
    if (!ogeler.length) { return; }
    if (azHareket || !('IntersectionObserver' in window)) {
      ogeler.forEach(function (o) { o.classList.add('goruldu'); });
      return;
    }
    var g = new IntersectionObserver(function (kayitlar) {
      kayitlar.forEach(function (k) {
        if (k.isIntersecting) { k.target.classList.add('goruldu'); g.unobserve(k.target); }
      });
    }, { threshold: 0.12, rootMargin: '0px 0px -6% 0px' });
    ogeler.forEach(function (o) {
      // İlk ekranda zaten görünenler gecikmeden belirir.
      if (o.getBoundingClientRect().top < window.innerHeight) { o.classList.add('goruldu'); } else { g.observe(o); }
    });
  }

  /* ---------- Sayaç ----------
     Kullanım: <span data-sayac="98.48" data-ondalik="2" data-onek="%" data-sonek=" s">98,48</span>
     Ağ içerik her zaman son değeri taşır; animasyon yalnız görünüşü etkiler. */
  function sayiYaz(deger, ondalik) {
    return deger.toLocaleString('tr-TR', { minimumFractionDigits: ondalik, maximumFractionDigits: ondalik });
  }
  function sayacKur() {
    var ogeler = document.querySelectorAll('[data-sayac]');
    if (!ogeler.length) { return; }
    function yaz(o, d) {
      var ond = parseInt(o.getAttribute('data-ondalik') || '0', 10);
      o.textContent = (o.getAttribute('data-onek') || '') + sayiYaz(d, ond) + (o.getAttribute('data-sonek') || '');
    }
    function calistir(o) {
      var hedef = parseFloat(o.getAttribute('data-sayac'));
      var sure = parseInt(o.getAttribute('data-sure') || '1400', 10);
      var t0 = null;
      function adim(t) {
        if (t0 === null) { t0 = t; }
        var oran = Math.min((t - t0) / sure, 1);
        var e = 1 - Math.pow(1 - oran, 3);
        yaz(o, hedef * e);
        if (oran < 1) { requestAnimationFrame(adim); } else { yaz(o, hedef); }
      }
      requestAnimationFrame(adim);
    }
    if (azHareket || !('IntersectionObserver' in window)) { return; } // metin zaten son değerdir
    var g = new IntersectionObserver(function (kayitlar) {
      kayitlar.forEach(function (k) {
        if (k.isIntersecting) { calistir(k.target); g.unobserve(k.target); }
      });
    }, { threshold: 0.5 });
    ogeler.forEach(function (o) { yaz(o, 0); g.observe(o); });
  }

  function basla() {
    menuKur();
    altBilgiKur();
    belirKur();
    sayacKur();
  }
  if (document.readyState === 'loading') { document.addEventListener('DOMContentLoaded', basla); } else { basla(); }
})();
