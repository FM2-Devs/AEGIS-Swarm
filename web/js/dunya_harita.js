/* Sahne haritası: zemin olarak Gazebo'dan alınmış tepeden görüntü ya da sahne.json'dan çizilen vektör çizim;
   hedefler, şeritler ve rotalar her iki zeminde sahne ve rota verisinden SVG olarak çizilir. Çerçeve ya da dış kitaplık kullanılmaz. */
(function () {
  'use strict';
  var NS = 'http://www.w3.org/2000/svg';
  var kap = document.getElementById('harita');
  if (!kap) { return; }

  function el(ad, ozellik, ust) {
    var e = document.createElementNS(NS, ad);
    for (var k in ozellik) { if (Object.prototype.hasOwnProperty.call(ozellik, k)) { e.setAttribute(k, ozellik[k]); } }
    if (ust) { ust.appendChild(e); }
    return e;
  }
  function say(n) { return String(Math.round(n * 100) / 100).replace('.', ','); }

  // Koordinat dönüşümü: sahnede x doğu, y kuzey. SVG'de y aşağı artar, bu yüzden y ters çevrilir.
  function Y(y) { return -y; }

  // Merkezi (x, y), taban boyutu (w, d) ve yönelimi olan dikdörtgen. Yönelim saat yönünün tersine, derece.
  function dikdortgen(ust, sinif, x, y, w, d, yonelim) {
    var r = el('rect', { 'class': sinif, x: -w / 2, y: -d / 2, width: w, height: d,
      transform: 'translate(' + x + ' ' + Y(y) + ') rotate(' + (-(yonelim || 0)) + ')' }, ust);
    return r;
  }

  function hata(mesaj) {
    kap.innerHTML = '';
    var p = document.createElement('p');
    p.className = 'harita-hata not-kutu';
    p.textContent = mesaj;
    kap.appendChild(p);
  }

  function getir(url) {
    return fetch(url).then(function (r) {
      if (!r.ok) { throw new Error(url + ' okunamadı (' + r.status + ')'); }
      return r.json();
    });
  }

  function ciz(sahne, rota, ust, ustGorsel) {
    var arka = sahne.arka_plan || {};
    var alan = sahne.alan;
    var kapsam = arka.kapsam_m || 180;
    var kenar = 22; // eksen etiketleri için pay
    var gen = kapsam * 2 + kenar * 2;

    // ust: görüntünün eşleme bilgisi; ustGorsel: görüntünün adresi. Görüntü yüklenememişse ust null gelir ve çizim açılır.
    var mod = ust ? 'gazebo' : 'cizim';
    kap.innerHTML = '';
    var yer = document.createElement('div');
    yer.className = 'harita-yer';
    var kutu = document.createElement('div');
    kutu.className = 'harita-kutu';
    var yan = document.createElement('div');
    yer.appendChild(kutu); yer.appendChild(yan);
    kap.appendChild(yer);

    var svg = el('svg', { viewBox: (-kapsam - kenar) + ' ' + (-kapsam - kenar) + ' ' + gen + ' ' + gen, role: 'group',
      'aria-labelledby': 'harita-baslik harita-acik' }, kutu);
    var bas = el('title', { id: 'harita-baslik' }, svg);
    bas.textContent = sahne.sahne_kimligi + ' sahne haritası';
    var acik = el('desc', { id: 'harita-acik' }, svg);

    var gGorsel = el('g', { id: 'k-gazebo', 'aria-hidden': 'true' }, svg);
    var gZemin = el('g', { id: 'k-zemin' }, svg);
    var gMoloz = el('g', { id: 'k-moloz' }, svg);
    var gYol = el('g', { id: 'k-yol' }, svg);
    var gYapi = el('g', { id: 'k-yapi' }, svg);
    var gSerit = el('g', { id: 'k-serit' }, svg);
    var gRota = el('g', { id: 'k-rota' }, svg);
    var gHedef = el('g', { id: 'k-hedef' }, svg);
    var gEtiket = el('g', { id: 'k-etiket', 'aria-hidden': 'true' }, svg);

    // Gazebo zemini: görüntü, eşleme dikdörtgenine oturur (sahnede x doğu, y kuzey; SVG'de y ters)
    if (ust) {
      el('image', { href: ustGorsel, x: ust.x_min, y: Y(ust.y_max), width: ust.x_max - ust.x_min,
        height: ust.y_max - ust.y_min, preserveAspectRatio: 'none' }, gGorsel);
    }

    // Zemin ve alan sınırı
    el('rect', { 'class': 'h-zemin', x: -kapsam, y: -kapsam, width: kapsam * 2, height: kapsam * 2 }, gZemin);
    (arka.zemin_lekeleri || []).forEach(function (l) {
      dikdortgen(gMoloz, 'h-leke', l.x, l.y, l.boyut_m[0], l.boyut_m[1], l.yonelim_derece);
    });
    (arka.moloz || []).forEach(function (m) {
      dikdortgen(gMoloz, m.tur === 'leke' ? 'h-leke' : 'h-parca', m.x, m.y,
        m.boyut_m[0], m.boyut_m[1], (m.rpy_derece || [0, 0, 0])[2]);
    });

    // Yollar: eksen 'x' ise yol sabit x değerindedir ve y boyunca uzanır, 'y' ise tersi.
    (arka.yollar || []).forEach(function (r) {
      var u = r.bit_m - r.bas_m;
      if (r.eksen === 'x') {
        el('rect', { 'class': 'h-yol', x: r.konum_m - r.genislik_m / 2, y: Y(r.bit_m), width: r.genislik_m, height: u }, gYol);
      } else {
        el('rect', { 'class': 'h-yol', x: r.bas_m, y: Y(r.konum_m + r.genislik_m / 2), width: u, height: r.genislik_m }, gYol);
      }
    });

    // Yapılar
    (arka.binalar || []).forEach(function (b) {
      var r = dikdortgen(gYapi, 'h-bina', b.x, b.y, b.taban_m[0] * (b.olcek || 1), b.taban_m[1] * (b.olcek || 1), b.yonelim_derece);
      el('title', {}, r).textContent = 'Bina ' + b.kimlik + ', yükseklik ' + say(b.yukseklik_m) + ' m';
    });
    (arka.araclar || []).forEach(function (a) { dikdortgen(gYapi, 'h-arac', a.x, a.y, a.taban_m[0], a.taban_m[1], a.yonelim_derece); });
    (arka.bariyerler || []).forEach(function (a) { dikdortgen(gYapi, 'h-bariyer', a.x, a.y, a.taban_m[0], a.taban_m[1], a.yonelim_derece); });

    // Alan sınırı
    var hw = alan.genislik_m / 2, hh = alan.yukseklik_m / 2;
    var cx = alan.merkez_m[0], cy = alan.merkez_m[1];
    el('rect', { 'class': 'h-alan', x: cx - hw, y: Y(cy + hh), width: alan.genislik_m, height: alan.yukseklik_m }, gSerit);

    // Şeritler: bolge_rota.json varsa oradan, yoksa alanı eşit üçe bölerek.
    var seritler = [];
    if (rota && rota.bolgeler) {
      seritler = rota.bolgeler.map(function (b) {
        return { ad: b.bolge_kimligi, arac: b.arac_kimligi, x0: b.x_min, x1: b.x_max, y0: b.y_min, y1: b.y_max };
      });
    } else {
      for (var i = 0; i < 3; i++) {
        var w = alan.genislik_m / 3;
        seritler.push({ ad: 'B' + (i + 1), arac: i + 1, x0: cx - hw + i * w, x1: cx - hw + (i + 1) * w, y0: cy - hh, y1: cy + hh });
      }
    }
    seritler.forEach(function (s, i) {
      var g = el('g', {}, gSerit);
      el('rect', { 'class': 'h-halo', 'stroke-width': 2.2, x: s.x0, y: Y(s.y1), width: s.x1 - s.x0, height: s.y1 - s.y0 }, g);
      el('rect', { 'class': 'h-serit-' + (i % 3 + 1), x: s.x0, y: Y(s.y1), width: s.x1 - s.x0, height: s.y1 - s.y0 }, g);
      el('rect', { 'class': 'h-serit-cizgi', x: s.x0, y: Y(s.y1), width: s.x1 - s.x0, height: s.y1 - s.y0 }, g);
      var t = el('text', { 'class': 'h-etiket', x: (s.x0 + s.x1) / 2, y: Y(s.y1) + 11, 'text-anchor': 'middle' }, gEtiket);
      t.textContent = 'Şerit ' + (i + 1) + ' (İHA ' + s.arac + ')';
      var kb = t.getBBox();   // görüntü üstünde okunaklı olsun diye yarı saydam zemin (yalnız Gazebo zemininde görünür)
      var kz = el('rect', { 'class': 'h-etiket-zemin', rx: 1.5, x: kb.x - 2.5, y: kb.y - 1.2, width: kb.width + 5, height: kb.height + 2.4 });
      gEtiket.insertBefore(kz, t);
    });

    // Rotalar
    if (rota && rota.rotalar) {
      rota.rotalar.forEach(function (r) {
        var d = r.noktalar.map(function (p, i) { return (i ? 'L' : 'M') + p[0] + ' ' + Y(p[1]); }).join(' ');
        el('path', { 'class': 'h-halo', 'stroke-width': 2.2, d: d }, gRota);
        el('path', { 'class': 'h-rota', d: d }, gRota);
      });
    }

    // Hedefler: insan dolu daire, enkaz içi boş eşkenar dörtgen. Renge değil biçime dayanır.
    var sayilar = { insan: 0, enkaz: 0 };
    var ipucu = document.createElement('p');
    ipucu.className = 'ipucu';
    ipucu.setAttribute('aria-live', 'polite');
    ipucu.textContent = 'Bir hedefin üzerine gelin ya da klavyeyle odaklanın.';

    function goster(h) {
      ipucu.textContent = h.kimlik + ': ' + (h.sinif === 'insan' ? 'insan' : 'enkaz') + ', konum x ' + say(h.x) +
        ' m, y ' + say(h.y) + ' m, yönelim ' + say(h.yonelim_derece) + '°, görünüm ' + h.gorunum_varyanti + '.';
    }
    (sahne.hedefler || []).forEach(function (h) {
      sayilar[h.sinif] = (sayilar[h.sinif] || 0) + 1;
      var g = el('g', { 'class': 'hedef', tabindex: '0', role: 'img',
        'aria-label': h.kimlik + ', ' + h.sinif + ', x ' + say(h.x) + ' y ' + say(h.y),
        transform: 'translate(' + h.x + ' ' + Y(h.y) + ')' }, gHedef);
      if (h.sinif === 'insan') {
        el('circle', { 'class': 'h-halo h-halo-hedef', r: 3.6 }, g);
        el('circle', { 'class': 'h-insan', r: 3.6 }, g);
      } else {
        el('path', { 'class': 'h-halo h-halo-hedef', d: 'M0 -5.6 L5.6 0 L0 5.6 L-5.6 0 Z' }, g);
        el('path', { 'class': 'h-enkaz', d: 'M0 -5.6 L5.6 0 L0 5.6 L-5.6 0 Z' }, g);
      }
      var t = el('title', {}, g);
      t.textContent = h.kimlik + ' (' + h.sinif + ')';
      g.addEventListener('mouseenter', function () { goster(h); });
      g.addEventListener('focus', function () { goster(h); });
    });

    // Eksen etiketleri
    [-150, -100, -50, 0, 50, 100, 150].forEach(function (v) {
      var tx = el('text', { 'class': 'h-eksen', x: v, y: kapsam + 8, 'text-anchor': 'middle' }, gEtiket);
      tx.textContent = v;
      var ty = el('text', { 'class': 'h-eksen', x: -kapsam - 2, y: Y(v) + 2, 'text-anchor': 'end' }, gEtiket);
      ty.textContent = v;
    });
    var ek = el('text', { 'class': 'h-eksen', x: kapsam, y: kapsam + 17, 'text-anchor': 'end' }, gEtiket);
    ek.textContent = 'x (m, doğu)';
    var ey = el('text', { 'class': 'h-eksen', x: -kapsam, y: -kapsam - 6, 'text-anchor': 'start' }, gEtiket);
    ey.textContent = 'y (m, kuzey)';

    var acikCizim = 'Yukarıdan görünüm, vektör çizim. ' + (arka.yollar || []).length + ' yol, ' + (arka.binalar || []).length +
      ' bina, ' + sayilar.insan + ' insan ve ' + sayilar.enkaz + ' enkaz hedefi, üç şerit.';
    var acikGazebo = 'Gazebo simülasyonundan alınan tepeden görüntü; üstünde ' + sayilar.insan + ' insan ve ' + sayilar.enkaz +
      ' enkaz hedefi, üç şerit ve rotalar işaretlenmiştir. Gerçek fotoğraf değildir.';

    // Zemin seçimi (radyo düğmeleri)
    var zSecim = document.createElement('fieldset');
    zSecim.className = 'katman-secim';
    var zLg = document.createElement('legend');
    zLg.className = 'soluk kucuk';
    zLg.textContent = 'Zemin';
    zSecim.appendChild(zLg);
    var radyolar = {};
    [['gazebo', 'Gazebo görüntüsü'], ['cizim', 'Çizim']].forEach(function (z) {
      var l = document.createElement('label');
      var r = document.createElement('input');
      r.type = 'radio'; r.name = 'harita-zemin'; r.value = z[0]; r.checked = (z[0] === mod);
      if (z[0] === 'gazebo' && !ust) { r.disabled = true; }
      r.addEventListener('change', function () { if (r.checked) { mod = z[0]; uygula(); } });
      radyolar[z[0]] = r;
      l.appendChild(r);
      l.appendChild(document.createTextNode(z[1]));
      zSecim.appendChild(l);
    });
    kutu.appendChild(zSecim);

    // Katman seçimi
    var katmanlar = [];
    var secim = document.createElement('fieldset');
    secim.className = 'katman-secim';
    var lg = document.createElement('legend');
    lg.className = 'soluk kucuk';
    lg.textContent = 'Katmanlar';
    secim.appendChild(lg);
    // Üçüncü öğe: yalnız çizim zemininde anlamlı mı (Gazebo görüntüsünde yapılar, moloz ve yollar görüntünün içindedir)
    [['k-serit', 'Şeritler', false], ['k-rota', 'Rotalar', false], ['k-yapi', 'Yapılar', true], ['k-moloz', 'Moloz ve zemin', true], ['k-yol', 'Yollar', true]]
      .forEach(function (k) {
        var l = document.createElement('label');
        var c = document.createElement('input');
        c.type = 'checkbox'; c.checked = true;
        c.addEventListener('change', uygula);
        katmanlar.push({ id: k[0], kutu: c, etiket: l, yalnizCizim: k[2] });
        l.appendChild(c);
        l.appendChild(document.createTextNode(k[1]));
        secim.appendChild(l);
      });
    kutu.appendChild(secim);

    // Gösterge ve açıklama
    var h3 = document.createElement('h3');
    h3.textContent = 'Gösterge';
    yan.appendChild(h3);
    var ul = document.createElement('ul');
    ul.className = 'gosterge';
    function satir(svgIc, metin, yalnizCizim) {
      var li = document.createElement('li');
      if (yalnizCizim) { li.setAttribute('data-yalniz-cizim', ''); }
      li.innerHTML = '<svg viewBox="0 0 28 20" aria-hidden="true">' + svgIc + '</svg><span></span>';
      li.querySelector('span').textContent = metin;
      ul.appendChild(li);
    }
    satir('<circle cx="14" cy="10" r="5" class="h-halo h-halo-hedef"/><circle cx="14" cy="10" r="5" class="h-insan" style="stroke-width:1"/>', 'İnsan hedefi (' + sayilar.insan + ')');
    satir('<path d="M14 3 L21 10 L14 17 L7 10 Z" class="h-halo h-halo-hedef"/><path d="M14 3 L21 10 L14 17 L7 10 Z" class="h-enkaz"/>', 'Enkaz hedefi (' + sayilar.enkaz + ')');
    satir('<rect x="4" y="5" width="20" height="10" class="h-bina"/>', 'Bina (' + (arka.binalar || []).length + ')', true);
    satir('<rect x="1" y="6" width="26" height="8" class="h-yol"/>', 'Yol (' + (arka.yollar || []).length + ')', true);
    satir('<rect x="5" y="7" width="8" height="6" class="h-parca"/><rect x="15" y="8" width="8" height="4" class="h-leke"/>', 'Moloz parçası ve leke', true);
    satir('<rect x="2" y="3" width="24" height="14" class="h-serit-3"/><rect x="2" y="3" width="24" height="14" class="h-serit-cizgi"/>', 'Şerit (üç İHA, üç ayrı ton)');
    satir('<path d="M2 14 L26 14" class="h-rota" style="stroke-width:1.4"/>', 'Planlı tarama rotası');
    yan.appendChild(ul);
    yan.appendChild(ipucu);

    // Görüntünün ne olduğunu söyleyen not (görüntü bir fotoğraf değildir)
    var zNot = document.createElement('p');
    zNot.className = 'soluk kucuk harita-not';
    kutu.appendChild(zNot);

    var ac = document.createElement('p');
    ac.className = 'soluk kucuk';
    ac.style.marginTop = '1rem';
    ac.textContent = 'Alan ' + alan.genislik_m + ' m × ' + alan.yukseklik_m + ' m. Sahne tohumu ' + sahne.tohum +
      '. Güneş azimutu ' + say(sahne.isik.gunes_azimut_derece) + '°, yüksekliği ' + say(sahne.isik.gunes_yukseklik_derece) +
      '°. Harita yukarıdan görünümdür, kuzey yukarıdadır.';
    yan.appendChild(ac);

    // Seçilen zemine göre katmanları, göstergeyi ve açıklamaları günceller
    function uygula() {
      var g = mod === 'gazebo';
      yer.classList.toggle('harita-gazebo', g);
      gGorsel.style.display = g ? '' : 'none';
      gZemin.querySelector('.h-zemin').style.display = g ? 'none' : '';
      katmanlar.forEach(function (k) {
        k.etiket.hidden = g && k.yalnizCizim;
        svg.querySelector('#' + k.id).style.display = (g && k.yalnizCizim) || !k.kutu.checked ? 'none' : '';
      });
      Array.prototype.forEach.call(yan.querySelectorAll('[data-yalniz-cizim]'), function (li) { li.hidden = g; });
      Array.prototype.forEach.call(yan.querySelectorAll('li'), function (li) {
        if (/^Şerit \(/.test(li.textContent.trim())) { var sp = li.lastElementChild && li.lastElementChild.tagName !== 'svg' ? li.lastElementChild : null; var mt = g ? 'Şerit (üç İHA, kesikli çerçeve)' : 'Şerit (üç İHA, üç ayrı ton)'; if (sp) { sp.textContent = mt; } else { li.lastChild.textContent = mt; } }
      });
      acik.textContent = g ? acikGazebo : acikCizim;
      zNot.textContent = g ? 'Zemin: Gazebo simülasyonundan alınan tepeden görüntü, gerçek fotoğraf değildir.' :
        'Zemin: sahne.json dosyasındaki yol, yapı ve moloz kayıtlarından çizilen vektör çizim.';
    }
    uygula();
  }

  var sahneUrl = kap.getAttribute('data-sahne');
  var rotaUrl = kap.getAttribute('data-rota');
  var yukleniyor = document.createElement('p');
  yukleniyor.className = 'soluk';
  yukleniyor.textContent = 'Harita yükleniyor.';
  kap.appendChild(yukleniyor);

  var ustUrl = kap.getAttribute('data-ust');
  var ustGorsel = kap.getAttribute('data-ust-gorsel');

  // Görüntü eşleme bilgisi ve görüntünün kendisi yüklenemezse çizim zemini açılır
  function ustYukle() {
    if (!ustUrl || !ustGorsel) { return Promise.resolve(null); }
    return getir(ustUrl).then(function (m) {
      return new Promise(function (coz) {
        var im = new Image();
        im.onload = function () { coz(m); };
        im.onerror = function () { coz(null); };
        im.src = ustGorsel;
      });
    }).catch(function () { return null; });
  }

  getir(sahneUrl).then(function (sahne) {
    return Promise.all([rotaUrl ? getir(rotaUrl).catch(function () { return null; }) : Promise.resolve(null), ustYukle()])
      .then(function (d) { ciz(sahne, d[0], d[1], ustGorsel); });
  }).catch(function (e) {
    hata('Harita yüklenemedi. Sayfayı bir web sunucusu üzerinden açın (dosya olarak açıldığında tarayıcı JSON okumayı engelleyebilir). ' + e.message);
  });
})();
