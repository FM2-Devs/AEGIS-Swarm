/* Sonuçlar sayfası: veriyi okur, büyük sayı kartlarını, SVG grafikleri ve tabloları çizer.
   Çerçeve ya da dış kitaplık kullanılmaz. Sayılar kaynak JSON dosyalarından olduğu gibi okunur. */
(function () {
  'use strict';
  var NS = 'http://www.w3.org/2000/svg';
  var azHareket = window.matchMedia('(prefers-reduced-motion: reduce)').matches || /[?&]animasyonsuz/.test(location.search);
  var sayac = 0;

  /* ---------- Yardımcılar ---------- */
  function el(ad, ozellik, ust, metin) {
    var e = document.createElementNS(NS, ad);
    if (ozellik) { for (var k in ozellik) { if (Object.prototype.hasOwnProperty.call(ozellik, k)) { e.setAttribute(k, ozellik[k]); } } }
    if (metin !== undefined && metin !== null) { e.textContent = metin; }
    if (ust) { ust.appendChild(e); }
    return e;
  }
  function h(ad, sinif, ust, metin) {
    var e = document.createElement(ad);
    if (sinif) { e.className = sinif; }
    if (metin !== undefined && metin !== null) { e.textContent = metin; }
    if (ust) { ust.appendChild(e); }
    return e;
  }
  function binlik(m) { var b = m.split('.'); b[0] = b[0].replace(/\B(?=(\d{3})+(?!\d))/g, '\u0001'); return b.join('\u0002'); }
  function fmt(n, ond) {
    if (n === null || n === undefined || isNaN(n)) { return '–'; }
    return binlik(n.toFixed(ond)).replace(/\u0002/g, ',').replace(/\u0001/g, '.').replace(/^-/, '−');
  }
  function f2(n) { return fmt(n, 2); }
  function sahneNo(id) { return parseInt(String(id).replace(/\D/g, ''), 10); }
  function log10(x) { return Math.log(x) / Math.LN10; }
  function bul(liste, kosul) { for (var i = 0; i < liste.length; i++) { if (kosul(liste[i])) { return liste[i]; } } return null; }
  // Kaynak tablodaki gösterim metinlerinde dört ve daha çok basamaklı tam kısımlara binlik ayırıcı ekler (1088,28 -> 1.088,28).
  function gosterimBinlik(v) {
    if (Array.isArray(v)) { v.forEach(gosterimBinlik); }
    else if (v && typeof v === 'object') {
      Object.keys(v).forEach(function (k) {
        if (k === 'gosterim' && typeof v[k] === 'string') {
          v[k] = v[k].replace(/(\d{4,})(?=,\d|\s|$)/g, function (m) { return m.replace(/\B(?=(\d{3})+(?!\d))/g, '.'); });
        } else { gosterimBinlik(v[k]); }
      });
    }
    return v;
  }
  function getir(url) {
    return fetch(url).then(function (r) {
      if (!r.ok) { throw new Error(url + ' okunamadı (' + r.status + ')'); }
      return r.json().then(gosterimBinlik);
    });
  }

  // Görününce giriş animasyonunu başlatır.
  function animKur(node) {
    node.classList.add('g-anim');
    if (azHareket || !('IntersectionObserver' in window)) { node.classList.add('goruldu'); return; }
    var g = new IntersectionObserver(function (k) {
      if (k[0].isIntersecting) { requestAnimationFrame(function () { node.classList.add('goruldu'); }); g.disconnect(); }
    }, { threshold: 0.2 });
    g.observe(node);
  }

  // Tek bir kutuya bağlı ipucu.
  function ipucuYap(kutu) {
    var tip = h('div', 'g-ipucu', kutu);
    tip.setAttribute('aria-hidden', 'true');
    function goster(dugum, olay) {
      var d = dugum._ip;
      if (!d) { return; }
      tip.textContent = '';
      h('b', null, tip, d.baslik);
      d.satirlar.forEach(function (s) {
        var r = h('div', 'satir', tip);
        h('span', null, r, s[0]); h('span', null, r, s[1]);
      });
      tip.classList.add('acik');
      var kr = kutu.getBoundingClientRect();
      var x, y;
      if (olay && olay.clientX !== undefined) { x = olay.clientX - kr.left; y = olay.clientY - kr.top - 14; }
      else { var r2 = dugum.getBoundingClientRect(); x = r2.left + r2.width / 2 - kr.left; y = r2.top + Math.min(r2.height, 90) / 2 - kr.top; }
      var w = tip.offsetWidth, th = tip.offsetHeight;
      x = Math.max(w / 2 + 4, Math.min(kr.width - w / 2 - 4, x));
      if (y - th < 4) { y = th + 24 + Math.max(0, y); }
      tip.style.left = x + 'px'; tip.style.top = y + 'px';
    }
    function gizle() { tip.classList.remove('acik'); }
    return { goster: goster, gizle: gizle };
  }
  function ipucuBagla(dugum, ipucu, veri) {
    dugum._ip = veri;
    dugum.addEventListener('pointerenter', function (e) { ipucu.goster(dugum, e); });
    dugum.addEventListener('pointermove', function (e) { ipucu.goster(dugum, e); });
    dugum.addEventListener('pointerleave', ipucu.gizle);
    dugum.addEventListener('focus', function () { ipucu.goster(dugum, null); });
    dugum.addEventListener('blur', ipucu.gizle);
  }
  // Oklarla gezinen tek sekme duraklı grup listesi.
  function gezinti(svg, gruplar, ipucu) {
    gruplar.forEach(function (g, i) { g.setAttribute('tabindex', i === 0 ? '0' : '-1'); });
    svg.addEventListener('keydown', function (e) {
      var i = gruplar.indexOf(document.activeElement);
      if (i < 0) { return; }
      var y = i;
      if (e.key === 'ArrowRight' || e.key === 'ArrowDown') { y = Math.min(gruplar.length - 1, i + 1); }
      else if (e.key === 'ArrowLeft' || e.key === 'ArrowUp') { y = Math.max(0, i - 1); }
      else if (e.key === 'Home') { y = 0; }
      else if (e.key === 'End') { y = gruplar.length - 1; }
      else if (e.key === 'Escape') { ipucu.gizle(); return; }
      else { return; }
      e.preventDefault();
      gruplar[i].setAttribute('tabindex', '-1');
      gruplar[y].setAttribute('tabindex', '0');
      gruplar[y].focus();
    });
  }

  function desenTanimla(svg) {
    var id = 'desen-' + (++sayac);
    var d = el('defs', null, svg);
    var p = el('pattern', { id: id, 'class': 'g-desen', patternUnits: 'userSpaceOnUse', width: 6, height: 6, patternTransform: 'rotate(45)' }, d);
    el('rect', { width: 6, height: 6 }, p);
    el('line', { x1: 0, y1: 0, x2: 0, y2: 6 }, p);
    return 'url(#' + id + ')';
  }

  function guzelAdim(maks, adet) {
    var ham = maks / adet, us = Math.pow(10, Math.floor(log10(ham))), oran = ham / us;
    var c = oran <= 1 ? 1 : oran <= 2 ? 2 : oran <= 5 ? 5 : 10;
    return c * us;
  }

  // "Tabloyu göster" düğmesi ve tablo.
  function tabloEkle(kutu, aciklama, tablolar) {
    var id = 'tablo-' + (++sayac);
    var d = h('button', 'tablo-ac', kutu, 'Tabloyu göster');
    d.type = 'button'; d.setAttribute('aria-expanded', 'false'); d.setAttribute('aria-controls', id);
    var yer = h('div', 'g-tablo-yer', kutu); yer.id = id; yer.hidden = true;
    tablolar.forEach(function (t) { tabloYap(yer, t); });
    d.addEventListener('click', function () {
      var a = yer.hidden;
      yer.hidden = !a;
      d.setAttribute('aria-expanded', a ? 'true' : 'false');
      d.textContent = a ? 'Tabloyu gizle' : 'Tabloyu göster';
    });
    return yer;
  }
  function tabloYap(ust, t) {
    var sar = h('div', 'tablo-sar', ust);
    sar.setAttribute('tabindex', '0'); sar.setAttribute('role', 'region'); sar.setAttribute('aria-label', t.baslik);
    var tb = h('table', null, sar);
    h('caption', null, tb, t.baslik);
    var th = h('thead', null, tb), tr = h('tr', null, th);
    t.kolonlar.forEach(function (k) {
      var c = h('th', k.sayi ? 'sayi' : null, tr, k.ad); c.setAttribute('scope', 'col');
    });
    var g = h('tbody', null, tb);
    t.satirlar.forEach(function (s) {
      var r = h('tr', null, g);
      s.forEach(function (v, i) {
        var c = h(i === 0 ? 'th' : 'td', t.kolonlar[i].sayi ? 'sayi' : null, r, v);
        if (i === 0) { c.setAttribute('scope', 'row'); }
      });
    });
    return sar;
  }

  /* ---------- Gruplu çubuk grafik (bileşen) ----------
     o: { id, baslik, aciklama, kategori:[{kisa, etiket, a, b, ipucu:{baslik, satirlar}, gaA, gaB}],
          min, max, log, ticks, ond, yBaslik, xBaslik, sonEtiket, degerEtiket, modEtiket, W, H, mb, ml } */
  function grupluCubuk(o, ipucu) {
    var W = o.W || 1040, H = o.H || 340, ml = o.ml || 58, mr = o.sonEtiket ? 80 : 14, mt = o.mt || 20, mb = o.mb || 48;
    var pw = W - ml - mr, ph = H - mt - mb, y0 = mt + ph;
    var svg = el('svg', { viewBox: '0 0 ' + W + ' ' + H, 'class': 'g-svg', role: 'group', 'aria-labelledby': o.id + '-b ' + o.id + '-a' });
    el('title', { id: o.id + '-b' }, svg, o.baslik);
    el('desc', { id: o.id + '-a' }, svg, o.aciklama);
    var desen = desenTanimla(svg);
    var lo = o.min, hi = o.max;
    function Y(v) {
      if (o.log) { v = Math.max(v, lo); return mt + ph * (1 - (log10(v) - log10(lo)) / (log10(hi) - log10(lo))); }
      return mt + ph * (1 - (v - lo) / (hi - lo));
    }
    // ızgara ve y ekseni
    o.ticks.forEach(function (t) {
      var y = Y(t);
      el('line', { x1: ml, x2: W - mr, y1: y, y2: y, 'class': 'g-izgara' }, svg);
      el('text', { x: ml - 8, y: y + 4, 'text-anchor': 'end', 'class': 'g-soluk' }, svg, fmt(t, t < 1 && t > 0 ? (t < 0.1 ? 2 : 1) : 0).replace(/^0$/, '0'));
    });
    el('line', { x1: ml, x2: W - mr, y1: y0, y2: y0, 'class': 'g-eksen' }, svg);
    el('line', { x1: ml, x2: ml, y1: mt, y2: y0, 'class': 'g-eksen' }, svg);
    el('text', { transform: 'translate(15 ' + (mt + ph / 2) + ') rotate(-90)', 'text-anchor': 'middle', 'class': 'g-eksen-baslik' }, svg, o.yBaslik);
    if (o.xBaslik) { el('text', { x: ml + pw / 2, y: H - 6, 'text-anchor': 'middle', 'class': 'g-eksen-baslik' }, svg, o.xBaslik); }

    var n = o.kategori.length, gw = pw / n, pad = Math.min(gw * 0.14, 14), gap = 2;
    var bw = (gw - 2 * pad - gap) / 2;
    var gruplar = [], son = null;
    o.kategori.forEach(function (k, i) {
      var gx = ml + i * gw;
      var g = el('g', { 'class': 'g-grup', role: 'img', 'aria-label': k.ipucu.baslik + ': ' + k.ipucu.satirlar.map(function (s) { return s[0] + ' ' + s[1]; }).join(', ') }, svg);
      el('rect', { 'class': 'g-vurus', x: gx, y: mt, width: gw, height: ph }, g);
      var ya = Y(k.a), yb = Y(k.b);
      var ra = el('rect', { 'class': 'g-cubuk g-ucta', x: gx + pad, y: ya, width: bw, height: Math.max(y0 - ya, 1.5) }, g);
      var rb = el('rect', { 'class': 'g-cubuk g-merkezi', x: gx + pad + bw + gap, y: yb, width: bw, height: Math.max(y0 - yb, 1.5), fill: desen }, g);
      ra.style.transitionDelay = rb.style.transitionDelay = (i * 18) + 'ms';
      var ust = g;
      if (k.gaA) { gaCiz(k.gaA, gx + pad + bw / 2); }
      if (k.gaB) { gaCiz(k.gaB, gx + pad + bw * 1.5 + gap); }
      function gaCiz(ga, x) {
        var gg = el('g', { 'class': 'g-solma' }, ust);
        el('line', { x1: x, x2: x, y1: Y(ga[0]), y2: Y(ga[1]), 'class': 'g-ga' }, gg);
        el('line', { x1: x - 4, x2: x + 4, y1: Y(ga[0]), y2: Y(ga[0]), 'class': 'g-ga' }, gg);
        el('line', { x1: x - 4, x2: x + 4, y1: Y(ga[1]), y2: Y(ga[1]), 'class': 'g-ga' }, gg);
      }
      if (o.degerEtiket) {
        var ta = el('text', { x: gx + pad + bw / 2, y: Math.min(ya, k.gaA ? Y(k.gaA[1]) : ya) - 6, 'text-anchor': 'middle', 'class': 'g-solma' }, g);
        var tb = el('text', { x: gx + pad + bw * 1.5 + gap, y: Math.min(yb, k.gaB ? Y(k.gaB[1]) : yb) - 6, 'text-anchor': 'middle', 'class': 'g-solma' }, g);
        if (o.modEtiket) {
          el('tspan', { x: gx + pad + bw / 2, dy: '-13', 'class': 'g-kucuk g-soluk' }, ta, 'Uçta');
          el('tspan', { x: gx + pad + bw / 2, dy: '13', 'class': 'g-etiket-kalin' }, ta, o.degerYaz(k.a));
          el('tspan', { x: gx + pad + bw * 1.5 + gap, dy: '-13', 'class': 'g-kucuk g-soluk' }, tb, 'Merkezi');
          el('tspan', { x: gx + pad + bw * 1.5 + gap, dy: '13', 'class': 'g-etiket-kalin' }, tb, o.degerYaz(k.b));
        } else {
          ta.textContent = o.degerYaz(k.a); tb.textContent = o.degerYaz(k.b);
          ta.setAttribute('class', 'g-solma g-kucuk'); tb.setAttribute('class', 'g-solma g-kucuk');
        }
      }
      el('text', { x: gx + gw / 2, y: y0 + 16, 'text-anchor': 'middle', 'class': 'g-soluk' + (n > 12 ? ' g-kucuk' : '') }, svg, k.kisa);
      ipucuBagla(g, ipucu, k.ipucu);
      gruplar.push(g);
      if (i === n - 1) { son = { ya: ya, yb: yb, x: gx + gw }; }
    });
    // Doğrudan etiketler: son grubun çubuk uçlarında.
    if (o.sonEtiket && son) {
      var ey1 = son.ya + 4, ey2 = son.yb + 4;
      if (Math.abs(ey1 - ey2) < 14) { if (ey1 <= ey2) { ey2 = ey1 + 14; } else { ey1 = ey2 + 14; } }
      var e1 = el('text', { x: son.x + 6, y: ey1, 'class': 'g-etiket-kalin g-solma' }, svg, 'Uçta');
      var e2 = el('text', { x: son.x + 6, y: ey2, 'class': 'g-etiket-kalin g-solma' }, svg, 'Merkezi');
      e1.style.fontSize = e2.style.fontSize = '12px';
    }
    gezinti(svg, gruplar, ipucu);
    return svg;
  }

  function gostergeYap(ust, baska) {
    var l = h('ul', 'g-gosterge', ust);
    l.setAttribute('aria-label', 'Gösterge');
    var a = h('li', null, l); h('span', 'mod-isaret ucta', a); a.appendChild(document.createTextNode('Uçta (dolu dolgu)'));
    var b = h('li', null, l); h('span', 'mod-isaret merkezi', b); b.appendChild(document.createTextNode('Merkezi (taralı dolgu, kesikli çizgi)'));
    if (baska) { baska.forEach(function (t) { h('li', null, l, t); }); }
    return l;
  }

  /* ---------- Büyük sayı kartları ---------- */
  var AD = { D: 'D, toplam ağ veri yükü', B: 'B, ortalama ağ trafik hızı', T: 'T, toplam görev süresi',
    L_ortanca: 'L, uçtan uca tepki süresi (ortanca)', L_p95: 'L, uçtan uca tepki süresi (95. yüzdelik)', R: 'R, hedef tespit oranı' };
  var FARK_AD = { yuzde_iyilesme: 'Sahne başına iyileşme [%95 GA]', saniye_fark_merkezi_eksi_ucta: 'Fark, merkezi eksi uçta [%95 GA]', puan_fark: 'Fark, uçta eksi merkezi [%95 GA]' };

  function sayiAyir(g) {
    var m = /^(%?)(-?[\d.]+(?:,\d+)?)(.*)$/.exec(g);
    if (!m) { return { onek: '', sayi: g, sonek: '', hedef: NaN, ond: 0 }; }
    var s = m[2].replace(/\./g, '').replace(',', '.');
    var ond = (m[2].split(',')[1] || '').length;
    return { onek: m[1], sayi: m[2], sonek: m[3].replace(/^\s+/, ''), hedef: parseFloat(s), ond: ond };
  }
  function sayacCalistir(o, hedef, ond, onek) {
    var sure = 1400, t0 = null;
    function adim(t) {
      if (t0 === null) { t0 = t; }
      var oran = Math.min((t - t0) / sure, 1), e = 1 - Math.pow(1 - oran, 3);
      o.textContent = onek + fmt(hedef * e, ond);
      if (oran < 1) { requestAnimationFrame(adim); } else { o.textContent = onek + fmt(hedef, ond); }
    }
    requestAnimationFrame(adim);
  }
  function kartlariYap(yer, ozet) {
    yer.textContent = '';
    var izgara = h('div', 'izgara uc', yer);
    var sayaclar = [];
    ozet.olcutler.forEach(function (o, i) {
      var kart = h('div', 'kart rakam-kart belir' + (i % 3 ? ' gecikme-' + (i % 3) : ''), izgara);
      h('span', 'rakam-ad', kart, AD[o.kod] || o.olcut_metni);
      var cift = h('div', 'cift-rakam', kart);
      [['ucta', 'Uçta'], ['merkezi', 'Merkezi']].forEach(function (m) {
        var kol = h('div', null, cift);
        var et = h('span', 'mod-ad', kol); h('span', 'mod-isaret ' + m[0], et); et.appendChild(document.createTextNode(m[1]));
        var s = sayiAyir(o[m[0]].gosterim);
        var r = h('span', 'rakam', kol);
        var sp = h('span', null, r, s.onek + s.sayi);
        if (s.sonek) { h('small', null, r, s.sonek); }
        if (!isNaN(s.hedef)) { sayaclar.push({ el: sp, hedef: s.hedef, ond: s.ond, onek: s.onek }); }
      });
      var fark = h('p', 'rakam-fark', kart);
      h('span', null, fark, (FARK_AD[o.fark_turu] || 'Fark') + ': ');
      h('strong', null, fark, o.fark.gosterim);
      fark.appendChild(document.createElement('br'));
      h('span', null, fark, 'Karar: ' + o.karar_metni + '.');
    });
    // Sayaç: görününce 0'dan son değere; metin başlangıçta son değerdir.
    if (azHareket || !('IntersectionObserver' in window)) { return; }
    var g = new IntersectionObserver(function (k) {
      k.forEach(function (x) {
        if (x.isIntersecting) { var s = x.target._sayac; sayacCalistir(s.el, s.hedef, s.ond, s.onek); g.unobserve(x.target); }
      });
    }, { threshold: 0.5 });
    sayaclar.forEach(function (s) { s.el.parentNode._sayac = s; s.el.textContent = s.onek + fmt(0, s.ond); g.observe(s.el.parentNode); });
  }

  /* ---------- Genişliğe uyan çizim ----------
     Kaplar, çizimi kendi genişliğine göre yapar; genişlik değişince yeniden çizer. */
  function duyarli(kap, ciz) {
    var son = 0, ilk = true, zamanlayici = null;
    function yap() {
      var w = Math.round(kap.clientWidth);
      if (!w || Math.abs(w - son) < 2) { return; }
      son = w;
      kap.textContent = '';
      var svg = ciz(w);
      kap.appendChild(svg);
      if (ilk) { animKur(svg); ilk = false; } else { svg.classList.add('g-anim', 'goruldu'); }
    }
    function ertele() { clearTimeout(zamanlayici); zamanlayici = setTimeout(yap, 120); }
    yap();
    if ('ResizeObserver' in window) { new ResizeObserver(ertele).observe(kap); } else { window.addEventListener('resize', ertele); }
    return yap;
  }

  /* ---------- Uçta modun avantajı ---------- */
  function avantajBolumu(yer, ozet) {
    yer.textContent = '';
    var kutu = h('div', 'g-kutu', yer);
    h('h3', 'g-baslik', kutu, 'Sahne düzeyinde yüzde iyileşme');
    h('p', 'g-acik', kutu, 'Çubuk, uçta modun merkezi moda göre sağladığı iyileşmedir. Eksen 0 ile %100 arasındadır. Değerin altındaki satır iki modun sahne ortalamasıdır.');
    var ipucu = ipucuYap(kutu);
    var ol = {};
    ozet.olcutler.forEach(function (o) { ol[o.kod] = o; });
    var satirlar = [
      { kod: 'D', ad: 'D, ağ veri yükü' },
      { kod: 'B', ad: 'B, ağ trafik hızı' },
      { kod: 'T', ad: 'T, görev süresi' }
    ];
    var kap = h('div', 'g-kaydir', kutu);
    duyarli(kap, function (W) {
      var dar = W < 560, ml = dar ? 10 : 230, mr = dar ? 92 : 118, mt = 8, bh = dar ? 26 : 34;
      var rh = dar ? 88 : 70, pw = W - ml - mr, ust = dar ? 44 : 0;
      var H = mt + satirlar.length * rh + 44;
      var svg = el('svg', { viewBox: '0 0 ' + W + ' ' + H, 'class': 'g-svg', role: 'group', 'aria-labelledby': 'av-b av-a' });
      el('title', { id: 'av-b' }, svg, 'Uçta modun yüzde iyileşmesi: D, B ve T');
      el('desc', { id: 'av-a' }, svg, satirlar.map(function (s) { return s.ad + ': ' + ol[s.kod].fark.gosterim.split(' ')[0]; }).join('; ') + '. Eksen 0\'dan %100\'e kadardır.');
      function X(v) { return ml + pw * v / 100; }
      var alt = mt + satirlar.length * rh;
      [0, 20, 40, 60, 80, 100].forEach(function (t) {
        el('line', { x1: X(t), x2: X(t), y1: mt, y2: alt, 'class': 'g-izgara' }, svg);
        el('text', { x: X(t), y: alt + 17, 'text-anchor': 'middle', 'class': 'g-soluk g-kucuk' }, svg, t + (t === 100 ? ' %' : ''));
      });
      el('line', { x1: ml, x2: ml + pw, y1: alt, y2: alt, 'class': 'g-eksen' }, svg);
      el('text', { x: ml + pw / 2, y: alt + 36, 'text-anchor': 'middle', 'class': 'g-eksen-baslik' }, svg, 'Uçta modun iyileşmesi (%)');
      var grplar = [];
      satirlar.forEach(function (s, i) {
        var o = ol[s.kod], top = mt + i * rh, by = top + ust + (rh - ust - bh) / 2;
        var yuz = '%' + f2(o.fark.deger);
        var g = el('g', { 'class': 'g-grup', role: 'img', 'aria-label': s.ad + ': ' + yuz + ' iyileşme. Uçta ' + o.ucta.gosterim + ', merkezi ' + o.merkezi.gosterim + '.' }, svg);
        el('rect', { 'class': 'g-vurus', x: 0, y: top, width: W, height: rh }, g);
        var ly = dar ? top + 16 : by + bh / 2 - 3;
        el('text', { x: dar ? ml : 0, y: ly, 'class': 'g-etiket-kalin g-solma', style: 'font-size:14px' }, g, s.ad);
        el('text', { x: dar ? ml : 0, y: ly + 17, 'class': 'g-soluk g-kucuk g-solma' }, g, 'Uçta ' + o.ucta.gosterim + ', merkezi ' + o.merkezi.gosterim);
        el('rect', { x: ml, y: by, width: pw, height: bh, rx: 4, 'class': 'g-iz' }, g);
        var r = el('rect', { 'class': 'g-cubuk yatay g-ucta', x: ml, y: by, width: Math.max(X(o.fark.deger) - ml, 1.5), height: bh, rx: 4 }, g);
        r.style.transitionDelay = (i * 120) + 'ms';
        el('text', { x: ml + pw + 10, y: by + bh / 2 + (dar ? 7 : 8), 'class': 'g-solma g-buyuk-deger', style: dar ? 'font-size:21px' : '' }, g, yuz);
        ipucuBagla(g, ipucu, { baslik: s.ad, satirlar: [['İyileşme', yuz], ['%95 GA', '[' + f2(o.fark.ga_alt) + '; ' + f2(o.fark.ga_ust) + ']'], ['Uçta', o.ucta.gosterim], ['Merkezi', o.merkezi.gosterim]] });
        grplar.push(g);
      });
      gezinti(svg, grplar, ipucu);
      return svg;
    });

    // L ve R için yüzde verilmez; fark kendi biriminde yazılır.
    var lo = ol.L_ortanca, lp = ol.L_p95, rr = ol.R;
    var ek = h('div', 'avantaj-ek', kutu);
    var a = h('div', null, ek);
    h('h4', null, a, 'L, uçtan uca tepki süresi');
    h('p', 'avantaj-deger', a, f2(lo.fark.deger) + ' s');
    h('p', 'avantaj-yazi', a, 'ortanca farkı (merkezi eksi uçta). Uçta ' + lo.ucta.gosterim + ', merkezi ' + lo.merkezi.gosterim + '. 95. yüzdelikte fark ' + f2(lp.fark.deger) + ' s (uçta ' + lp.ucta.gosterim + ', merkezi ' + lp.merkezi.gosterim + '). Bu ölçüt için yüzde hesaplanmaz.');
    var b = h('div', null, ek);
    h('h4', null, b, 'R, hedef tespit oranı');
    h('p', 'avantaj-deger', b, f2(rr.fark.deger) + ' puan');
    h('p', 'avantaj-yazi', b, 'fark. İki modda da ' + rr.ucta.gosterim + '. Uçta mod tespitte geride değil. Bu bir avantaj iddiası değil, yalnız karşılaştırmadır.');
    tabloEkle(kutu, '', [{ baslik: 'Yüzde iyileşme ve sahne ortalamaları (ana karşılaştırma tablosu)', kolonlar: [{ ad: 'Ölçüt' }, { ad: 'İyileşme', sayi: true }, { ad: 'Uçta', sayi: true }, { ad: 'Merkezi', sayi: true }],
      satirlar: satirlar.map(function (s) { var o = ol[s.kod]; return [s.ad, '%' + f2(o.fark.deger), o.ucta.gosterim, o.merkezi.gosterim]; }) }]);
  }

  /* ---------- Sahneler arası değişkenlik: aralık tablosu ---------- */
  // Ortalama sütunu ana karşılaştırma tablosundan (ozet.json), en küçük ve en büyük değer sahne tablosundan (sahne.json) gelir.
  var OLCUTLER = [
    { ozet: 'D', ad: 'D (MB)', anahtar: 'd_mb' },
    { ozet: 'B', ad: 'B (Mbit/s)', anahtar: 'b_mbit_s' },
    { ozet: 'T', ad: 'T (s)', anahtar: 't_s' },
    { ozet: 'L_ortanca', ad: 'L ortanca (s)', anahtar: 'l_ortanca_s' },
    { ozet: 'L_p95', ad: 'L 95. yüzdelik (s)', anahtar: 'l_p95_s' },
    { ozet: 'R', ad: 'R (%)', anahtar: 'r_yuzde' }
  ];

  function sahneBolumu(yer, sahne, ozet) {
    yer.textContent = '';
    var ol = {};
    ozet.olcutler.forEach(function (o) { ol[o.kod] = o; });
    var kutu = h('div', 'g-kutu', yer);
    h('h3', 'g-baslik', kutu, 'Ölçütlerin sahneler arasındaki aralığı');
    h('p', 'g-acik', kutu, '30 test sahnesinin her biri için uçta ve merkezi modda ölçüm alındı. Tabloda her ölçüt için sahneler arasındaki en küçük, ortalama ve en büyük değer verilir. Bu simülasyonda sahneler arasındaki fark çok küçüktür; bu aralıklar gerçek ortamdaki değişkenliği temsil etmez. Tek tek sahne değerleri ');
    var acik = kutu.lastChild;
    var ba = h('a', null, acik, '60 koşu'); ba.href = '#kosular';
    acik.appendChild(document.createTextNode(' tablosundadır.'));
    var sar = h('div', 'tablo-sar sahne-aralik', kutu);
    sar.setAttribute('tabindex', '0'); sar.setAttribute('role', 'region'); sar.setAttribute('aria-label', 'Sahneler arasındaki en küçük, ortalama ve en büyük değerler');
    var tb = h('table', null, sar);
    var cg = h('colgroup', null, tb);
    h('col', 'sutun-ad', cg);
    for (var ci = 0; ci < 6; ci++) { h('col', 'sutun-sayi', cg); }
    h('caption', null, tb, 'Sahneler arasındaki en küçük, ortalama ve en büyük değer (30 sahne)');
    var th = h('thead', null, tb);
    var r1 = h('tr', null, th), r2 = h('tr', null, th);
    var c0 = h('th', null, r1, 'Ölçüt'); c0.setAttribute('scope', 'col'); c0.rowSpan = 2;
    [['Uçta', 'ucta'], ['Merkezi', 'merkezi']].forEach(function (m) {
      var c = h('th', 'grup', r1); c.colSpan = 3; c.setAttribute('scope', 'colgroup');
      h('span', 'mod-isaret ' + m[1], c); c.appendChild(document.createTextNode(m[0] + (m[1] === 'ucta' ? ' (dolu)' : ' (taralı)')));
    });
    [0, 1].forEach(function () {
      ['En küçük', 'Ortalama', 'En büyük'].forEach(function (t, i) { var c = h('th', 'sayi' + (i === 0 ? ' grup-bas' : ''), r2, t); c.setAttribute('scope', 'col'); });
    });
    r1.lastChild.classList.add('grup-bas'); r1.children[1].classList.add('grup-bas');
    var g = h('tbody', null, tb);
    OLCUTLER.forEach(function (o) {
      var r = h('tr', null, g), th1 = h('th', null, r, o.ad); th1.setAttribute('scope', 'row');
      ['ucta', 'merkezi'].forEach(function (mod) {
        var v = sahne.sahneler.map(function (s) { return s[mod][o.anahtar]; });
        var mn = Math.min.apply(null, v), mx = Math.max.apply(null, v);
        h('td', 'sayi grup-bas', r, f2(mn));
        h('td', 'sayi', r, sayiAyir(ol[o.ozet][mod].gosterim).sayi);
        h('td', 'sayi', r, f2(mx));
      });
    });
    h('p', 'g-not', kutu, 'Ortalama, ana karşılaştırma tablosundaki sahne ortalamasıdır; en küçük ve en büyük değer, sahne tablosundaki iki ondalık basamağa yuvarlanmış değerlerden alınmıştır. Bu yüzden ortalama bazı satırlarda daha fazla ondalıkla görünür.');
    h('p', 'g-not', kutu, 'İki mod arasındaki fark bu aralıklardan çok daha büyüktür, bkz. Uçta modun avantajı bölümü.');
  }

  /* ---------- (b) Güven aralıkları ---------- */
  function gaBolumu(yer, ozet, ist) {
    yer.textContent = '';
    var kutu = h('div', 'g-kutu', yer);
    h('h3', 'g-baslik', kutu, 'Bootstrap (yeniden örnekleme) %95 güven aralıkları');
    h('p', 'g-acik', kutu, 'Daire sahne düzeyindeki fark tahminini, çizgi %95 güven aralığını gösterir. Karar, aralığın 0\'a göre konumuna bakılarak verilir. Her grup kendi ekseninde çizilir.');
    var ipucu = ipucuYap(kutu);
    var ol = {};
    ozet.olcutler.forEach(function (o) { ol[o.kod] = o; });
    var gruplar = [
      { baslik: 'Yüzde iyileşme, (merkezi − uçta) / merkezi', min: 0, max: 100, ticks: [0, 20, 40, 60, 80, 100], satir: ['D', 'B', 'T'], birim: '%' },
      { baslik: 'Saniye farkı, merkezi eksi uçta', min: 0, max: 160, ticks: [0, 40, 80, 120, 160], satir: ['L_ortanca', 'L_p95'], birim: 's' },
      { baslik: 'Puan farkı, uçta eksi merkezi', min: -10, max: 2, ticks: [-10, -8, -6, -4, -2, 0, 2], satir: ['R'], birim: 'puan' }
    ];
    var kap = h('div', 'g-kaydir', kutu);
    duyarli(kap, function (W) {
      var dar = W < 640, ml = dar ? 12 : 250, mr = dar ? 12 : 250, pw = W - ml - mr, rh = dar ? 58 : 38, y = 14;
      var svgH = 0; gruplar.forEach(function (g) { svgH += 22 + g.satir.length * rh + 46; });
      var svg = el('svg', { viewBox: '0 0 ' + W + ' ' + (svgH + 10), 'class': 'g-svg', role: 'group', 'aria-labelledby': 'ga-b ga-a' });
      el('title', { id: 'ga-b' }, svg, 'Fark tahminleri ve bootstrap güven aralıkları');
      el('desc', { id: 'ga-a' }, svg, 'D, B, T için yüzde iyileşme; L ortanca ve L 95. yüzdelik için saniye farkı; R için puan farkı. Her satırda tahmin ve %95 güven aralığı gösterilir. Aralıklar çok dardır.');
      var odaklar = [];
      gruplar.forEach(function (g) {
        function X(v) { return ml + pw * (v - g.min) / (g.max - g.min); }
        el('text', { x: 0, y: y + 12, 'class': 'g-etiket-kalin' }, svg, g.baslik + (dar && g.min < 0 ? ' (noktalı çizgi: eşik −6,67)' : ''));
        y += 22;
        var top = y, alt = y + g.satir.length * rh;
        g.ticks.forEach(function (t) {
          el('line', { x1: X(t), x2: X(t), y1: top, y2: alt, 'class': 'g-izgara' }, svg);
          el('text', { x: X(t), y: alt + 16, 'text-anchor': 'middle', 'class': 'g-soluk g-kucuk' }, svg, fmt(t, 0));
        });
        el('line', { x1: ml, x2: ml + pw, y1: alt, y2: alt, 'class': 'g-eksen' }, svg);
        el('text', { x: ml + pw, y: alt + 31, 'text-anchor': 'end', 'class': 'g-eksen-baslik g-kucuk' }, svg, g.birim === '%' ? '% iyileşme' : g.birim === 's' ? 'saniye' : 'yüzde puanı');
        if (g.min < 0) { el('line', { x1: X(0), x2: X(0), y1: top, y2: alt, 'class': 'g-eksen' }, svg); }
        g.satir.forEach(function (kod, i) {
          var o = ol[kod], cy = dar ? top + i * rh + 38 : top + i * rh + rh / 2;
          var grp = el('g', { 'class': 'g-grup', role: 'img', 'aria-label': (AD[kod] || kod) + ': ' + o.fark.gosterim + '. ' + o.karar_metni }, svg);
          el('rect', { 'class': 'g-vurus', x: 0, y: top + i * rh, width: W, height: rh }, grp);
          if (dar) {
            el('text', { x: 0, y: top + i * rh + 14, 'class': 'g-solma g-kucuk' }, grp, AD[kod] || kod);
            el('text', { x: W, y: top + i * rh + 14, 'text-anchor': 'end', 'class': 'g-solma g-kucuk g-etiket-kalin' }, grp, f2(o.fark.deger) + ' ' + (g.birim === '%' ? '%' : g.birim));
          } else {
            el('text', { x: 0, y: cy + 4, 'class': 'g-solma' }, grp, AD[kod] || kod);
            el('text', { x: ml + pw + 14, y: cy + 4, 'class': 'g-solma' }, grp, o.fark.gosterim);
          }
          var xa = X(o.fark.ga_alt), xu = X(o.fark.ga_ust), xm = X(o.fark.deger);
          var mnW = 6, ax = Math.min(xa, xm - mnW / 2), bx = Math.max(xu, xm + mnW / 2);
          var gg = el('g', { 'class': 'g-solma' }, grp);
          el('line', { x1: ax, x2: bx, y1: cy, y2: cy, 'class': 'g-ga' }, gg);
          el('line', { x1: ax, x2: ax, y1: cy - 8, y2: cy + 8, 'class': 'g-ga' }, gg);
          el('line', { x1: bx, x2: bx, y1: cy - 8, y2: cy + 8, 'class': 'g-ga' }, gg);
          el('circle', { cx: xm, cy: cy, r: 5.5, 'class': 'g-nokta' }, gg);
          var satirlar = [['Tahmin', f2(o.fark.deger) + ' ' + g.birim], ['%95 GA', '[' + f2(o.fark.ga_alt) + '; ' + f2(o.fark.ga_ust) + ']']];
          if (o.fark.esik !== undefined) { satirlar.push(['Eşik', f2(o.fark.esik) + ' puan']); }
          satirlar.push(['Karar', o.karar_metni]);
          ipucuBagla(grp, ipucu, { baslik: AD[kod] || kod, satirlar: satirlar });
          odaklar.push(grp);
          if (o.fark.esik !== undefined) {
            var xe = X(o.fark.esik);
            el('line', { x1: xe, x2: xe, y1: top - 2, y2: alt, 'class': 'g-esik' }, svg);
            if (!dar) { el('text', { x: xe, y: top - 6, 'text-anchor': 'middle', 'class': 'g-kucuk g-soluk' }, svg, 'eşik ' + f2(o.fark.esik)); }
          }
        });
        y = alt + 46;
      });
      gezinti(svg, odaklar, ipucu);
      return svg;
    });
    h('p', 'g-not', kutu, 'Aralıklar çok dar olduğundan çizimde nokta gibi görünür. Bunun nedeni, sahneler arası değişkenliğin bu simülasyonda çok küçük olmasıdır. Bu aralıklar gerçek ortamdaki değişkenliği temsil etmez. Noktalı çizgi, R için −6,67 puanlık eşiktir.');

    var k1 = [{ ad: 'Ölçüt' }, { ad: 'Tahmin', sayi: true }, { ad: 'GA alt', sayi: true }, { ad: 'GA üst', sayi: true }, { ad: 'Birim' }, { ad: 'Karar' }];
    var s1 = ozet.olcutler.map(function (o) {
      return [AD[o.kod] || o.olcut_metni, f2(o.fark.deger), f2(o.fark.ga_alt), f2(o.fark.ga_ust), o.fark.birim === 'puan' ? 'puan' : o.fark.birim, o.karar_metni];
    });
    var anah = [['d_ucta', 'D uçta (MB)'], ['d_merkezi', 'D merkezi (MB)'], ['b_ucta', 'B uçta (Mbit/s)'], ['b_merkezi', 'B merkezi (Mbit/s)'], ['t_ucta', 'T uçta (s)'], ['t_merkezi', 'T merkezi (s)'],
      ['l_ortanca_ucta', 'L ortanca uçta (s)'], ['l_ortanca_merkezi', 'L ortanca merkezi (s)'], ['l_p95_ucta', 'L p95 uçta (s)'], ['l_p95_merkezi', 'L p95 merkezi (s)']];
    var k2 = [{ ad: 'Değer (sahne ortalaması)' }, { ad: 'Ortalama', sayi: true }, { ad: 'GA alt', sayi: true }, { ad: 'GA üst', sayi: true }];
    var s2 = [];
    anah.forEach(function (a) {
      var b = bul(ist.tablolar.bootstrap_ga, function (r) { return r.olcut === a[0]; });
      if (b) { s2.push([a[1], f2(b.ortalama), f2(b.ga_alt), f2(b.ga_ust)]); }
    });
    tabloEkle(kutu, '', [
      { baslik: 'Fark tahmini ve %95 güven aralığı (ana karşılaştırma tablosu)', kolonlar: k1, satirlar: s1 },
      { baslik: 'Mod başına sahne ortalaması ve %95 güven aralığı (bootstrap tablosu)', kolonlar: k2, satirlar: s2 }
    ]);
  }

  /* ---------- (c) R: insan ve enkaz ---------- */
  function rBolumu(yer, ist) {
    yer.textContent = '';
    var kutu = h('div', 'g-kutu', yer);
    h('h3', 'g-baslik', kutu, 'R, insan ve enkaz ayrımı');
    h('p', 'g-acik', kutu, 'Hedef tespit oranı görev düzeyinde ve sınıf başına verilir. Çubuklar sahne ortalamasıdır, çizgiler %95 bootstrap güven aralığıdır. Üç grupta da iki mod aynıdır.');
    gostergeYap(kutu, ['Çizgi: %95 GA']);
    var ipucu = ipucuYap(kutu);
    function gb(a) { return bul(ist.tablolar.bootstrap_ga, function (r) { return r.olcut === a; }); }
    var kat = [['Bütün hedefler', 'r'], ['İnsan', 'insan_r'], ['Enkaz', 'enkaz_r']].map(function (c) {
      var u = gb(c[1] + '_ucta'), m = gb(c[1] + '_merkezi');
      return { kisa: c[0], a: u.ortalama, b: m.ortalama, gaA: [u.ga_alt, u.ga_ust], gaB: [m.ga_alt, m.ga_ust],
        ipucu: { baslik: 'R, ' + c[0].toLowerCase(), satirlar: [['Uçta', f2(u.ortalama) + ' % [' + f2(u.ga_alt) + '; ' + f2(u.ga_ust) + ']'], ['Merkezi', f2(m.ortalama) + ' % [' + f2(m.ga_alt) + '; ' + f2(m.ga_ust) + ']']] } };
    });
    var kap = h('div', 'g-kaydir', kutu);
    duyarli(kap, function (W) {
      var dar = W < 460, ml = dar ? 92 : 104, mr = dar ? 50 : 70, mt = 8, bh = 13, gh = 46, pw = W - ml - mr;
      var H = mt + kat.length * gh + 44;
      var svg = el('svg', { viewBox: '0 0 ' + W + ' ' + H, 'class': 'g-svg', role: 'group', 'aria-labelledby': 'r-b r-a' });
      el('title', { id: 'r-b' }, svg, 'R, insan ve enkaz ayrımı');
      el('desc', { id: 'r-a' }, svg, 'Bütün hedefler, insan ve enkaz için uçta ve merkezi hedef tespit oranı çubukları ve güven aralıkları. Eksen 0\'dan %100\'e kadardır.');
      var desen = desenTanimla(svg);
      function X(v) { return ml + pw * v / 100; }
      var alt = mt + kat.length * gh;
      [0, 20, 40, 60, 80, 100].forEach(function (t) {
        el('line', { x1: X(t), x2: X(t), y1: mt, y2: alt, 'class': 'g-izgara' }, svg);
        el('text', { x: X(t), y: alt + 17, 'text-anchor': 'middle', 'class': 'g-soluk g-kucuk' }, svg, String(t));
      });
      el('line', { x1: ml, x2: ml, y1: mt, y2: alt, 'class': 'g-eksen' }, svg);
      el('line', { x1: ml, x2: ml + pw, y1: alt, y2: alt, 'class': 'g-eksen' }, svg);
      el('text', { x: ml + pw / 2, y: alt + 36, 'text-anchor': 'middle', 'class': 'g-eksen-baslik' }, svg, 'R (%)');
      var gr = [];
      kat.forEach(function (k, i) {
        var top = mt + i * gh + 6;
        var g = el('g', { 'class': 'g-grup', role: 'img', 'aria-label': k.ipucu.baslik + ': ' + k.ipucu.satirlar.map(function (s) { return s[0] + ' ' + s[1]; }).join(', ') }, svg);
        el('rect', { 'class': 'g-vurus', x: 0, y: mt + i * gh, width: W, height: gh }, g);
        el('text', { x: ml - 10, y: top + bh + 4, 'text-anchor': 'end', 'class': 'g-etiket-kalin' }, g, k.kisa);
        [['a', 'g-ucta', null, k.gaA], ['b', 'g-merkezi', desen, k.gaB]].forEach(function (c, j) {
          var by = top + j * (bh + 3), v = k[c[0]];
          var r = el('rect', { 'class': 'g-cubuk yatay ' + c[1], x: ml, y: by, width: Math.max(X(v) - ml, 1.5), height: bh }, g);
          if (c[2]) { r.setAttribute('fill', c[2]); }
          var ga = el('g', { 'class': 'g-solma' }, g), cy = by + bh / 2;
          el('line', { x1: X(c[3][0]), x2: X(c[3][1]), y1: cy, y2: cy, 'class': 'g-ga' }, ga);
          el('line', { x1: X(c[3][0]), x2: X(c[3][0]), y1: cy - 4, y2: cy + 4, 'class': 'g-ga' }, ga);
          el('text', { x: ml + pw + 8, y: cy + 4, 'class': 'g-solma g-kucuk g-etiket-kalin' }, g, f2(v));
        });
        ipucuBagla(g, ipucu, k.ipucu);
        gr.push(g);
      });
      gezinti(svg, gr, ipucu);
      return svg;
    });
    h('p', 'g-not', kutu, 'İki mod 30 sahnenin hepsinde aynı hedefleri buldu. 900 hedeften yalnız biri iki modda da kaçırıldı. "Geride değil" sonucu, uçta modun yeterli olduğu anlamına gelmez.');
    var k = [{ ad: 'Grup' }, { ad: 'Uçta (%)', sayi: true }, { ad: 'Uçta GA', sayi: true }, { ad: 'Merkezi (%)', sayi: true }, { ad: 'Merkezi GA', sayi: true }];
    var s = kat.map(function (c) { return [c.kisa, f2(c.a), '[' + f2(c.gaA[0]) + '; ' + f2(c.gaA[1]) + ']', f2(c.b), '[' + f2(c.gaB[0]) + '; ' + f2(c.gaB[1]) + ']']; });
    tabloEkle(kutu, '', [{ baslik: 'R, sınıf başına (sahne ortalaması ve %95 GA)', kolonlar: k, satirlar: s }]);
  }

  /* ---------- (d) B ve 25 Mbit/s sınırı ---------- */
  function bBolumu(yer, ozet) {
    yer.textContent = '';
    var kutu = h('div', 'g-kutu', yer);
    h('h3', 'g-baslik', kutu, 'B, ağ trafik hızı ve 25 Mbit/s sınırı');
    h('p', 'g-acik', kutu, 'Ortak ağ 25 Mbit/s ile sınırlandı. Merkezi modda hat doygundur, B sınıra eşittir. Uçta mod hat kapasitesinin yaklaşık %3\'ünü kullanır.');
    gostergeYap(kutu, ['Dikey çizgi: 25 Mbit/s kapasite sınırı']);
    var ipucu = ipucuYap(kutu);
    var b = bul(ozet.olcutler, function (o) { return o.kod === 'B'; });
    var kap = h('div', 'g-kaydir', kutu);
    duyarli(kap, function (W) {
      var dar = W < 460, ml = dar ? 64 : 90, mr = dar ? 8 : 24, mt = 44, mb = 44, bh = 34, H = 232, pw = W - ml - mr, max = 30;
      function X(v) { return ml + pw * v / max; }
      var svg = el('svg', { viewBox: '0 0 ' + W + ' ' + H, 'class': 'g-svg', role: 'group', 'aria-labelledby': 'b-b b-a' });
      el('title', { id: 'b-b' }, svg, 'Ağ trafik hızı B ve 25 Mbit/s sınırı');
      el('desc', { id: 'b-a' }, svg, 'Uçta modun B değeri ' + b.ucta.gosterim + ', merkezi modun B değeri ' + b.merkezi.gosterim + '. Kapasite sınırı 25 Mbit/s.');
      var desen = desenTanimla(svg);
      [0, 5, 10, 15, 20, 25, 30].forEach(function (t) {
        el('line', { x1: X(t), x2: X(t), y1: mt, y2: H - mb, 'class': 'g-izgara' }, svg);
        el('text', { x: X(t), y: H - mb + 16, 'text-anchor': 'middle', 'class': 'g-soluk' }, svg, String(t));
      });
      el('text', { x: ml + pw / 2, y: H - 6, 'text-anchor': 'middle', 'class': 'g-eksen-baslik' }, svg, 'B (Mbit/s)');
      el('line', { x1: ml, x2: ml, y1: mt, y2: H - mb, 'class': 'g-eksen' }, svg);
      var cizim = [['Uçta', b.ucta, 'g-ucta', null], ['Merkezi', b.merkezi, 'g-merkezi', desen]];
      var gr = [];
      cizim.forEach(function (c, i) {
        var y = mt + 22 + i * 62;
        var g = el('g', { 'class': 'g-grup', role: 'img', 'aria-label': 'B, ' + c[0] + ': ' + c[1].gosterim }, svg);
        el('rect', { 'class': 'g-vurus', x: 0, y: y - 16, width: W, height: bh + 28 }, g);
        el('text', { x: ml - 10, y: y + bh / 2 + 4, 'text-anchor': 'end', 'class': 'g-etiket-kalin' }, g, c[0]);
        var r = el('rect', { 'class': 'g-cubuk yatay ' + c[2], x: ml, y: y, width: Math.max(X(c[1].deger) - ml, 1.5), height: bh }, g);
        if (c[3]) { r.setAttribute('fill', c[3]); }
        r.style.transitionDelay = (i * 150) + 'ms';
        // Değer çubuğun üstünde, çubuğun bittiği yerde sağa dayalı ya da başlangıçta durur; taşma olmaz.
        var sigar = X(c[1].deger) + 10 + 100 <= W;
        var lt = el('text', { x: sigar ? X(c[1].deger) + 10 : X(c[1].deger) - 10, y: sigar ? y + bh / 2 + 5 : y - 6, 'text-anchor': sigar ? 'start' : 'end', 'class': 'g-solma g-etiket-kalin', style: 'font-size:14px' }, g, c[1].gosterim);
        void lt;
        ipucuBagla(g, ipucu, { baslik: 'B, ' + c[0].toLowerCase() + ' mod', satirlar: [['Değer', c[1].gosterim], ['Kapasite sınırı', '25 Mbit/s']] });
        gr.push(g);
      });
      el('line', { x1: X(25), x2: X(25), y1: mt - 12, y2: H - mb, 'class': 'g-sinir' }, svg);
      el('text', { x: X(25), y: mt - 18, 'text-anchor': 'middle', 'class': 'g-etiket-kalin' }, svg, '25 Mbit/s sınırı');
      gezinti(svg, gr, ipucu);
      return svg;
    });
    h('p', 'g-not', kutu, 'Bu azalma, sıkıştırılmamış ham görüntü gönderen merkezi mimariye göredir. Sıkıştırılmış görüntü gönderen bir mimari için geçerli sayılamaz.');
    tabloEkle(kutu, '', [{ baslik: 'B, sahne ortalaması (ana karşılaştırma tablosu)', kolonlar: [{ ad: 'Mod' }, { ad: 'B', sayi: true }, { ad: 'Kapasite sınırı', sayi: true }],
      satirlar: [['Uçta', b.ucta.gosterim, '25 Mbit/s'], ['Merkezi', b.merkezi.gosterim, '25 Mbit/s']] }]);
  }

  /* ---------- Koşu tablosu ---------- */
  var KOLON = [
    { k: 'sahne_kimligi', ad: 'Sahne', tur: 's' },
    { k: 'mod', ad: 'Mod', tur: 's' },
    { k: 't_s', ad: 'T (s)', tur: 'n', ond: 2 },
    { k: 'd_mb', ad: 'D (MB)', tur: 'n', ond: 2 },
    { k: 'b_mbit_s', ad: 'B (Mbit/s)', tur: 'n', ond: 2 },
    { k: 'l_ortanca_s', ad: 'L ortanca (s)', tur: 'n', ond: 2 },
    { k: 'l_p95_s', ad: 'L p95 (s)', tur: 'n', ond: 2 },
    { k: 'r_yuzde', ad: 'R (%)', tur: 'n', ond: 2 },
    { k: 'tp', ad: 'TP', tur: 'n', ond: 0 },
    { k: 'fp', ad: 'FP', tur: 'n', ond: 0 },
    { k: 'fn', ad: 'FN', tur: 'n', ond: 0 },
    { k: 'precision', ad: 'Precision', tur: 'n', ond: 2 }
  ];
  function duzle(s) {
    return String(s).toLocaleLowerCase('tr').replace(/ç/g, 'c').replace(/ş/g, 's').replace(/ğ/g, 'g').replace(/ı/g, 'i').replace(/ö/g, 'o').replace(/ü/g, 'u');
  }
  function kosuBolumu(yer, kosu) {
    yer.textContent = '';
    var satirlar = kosu.kosular.map(function (r, i) { var c = {}; for (var k in r) { c[k] = r[k]; } c._sira = i; c.mod_ad = r.mod === 'ucta' ? 'Uçta' : 'Merkezi'; c._ara = duzle([r.sahne_kimligi, c.mod_ad, r.kosu_kimligi].join(' ')); return c; });
    var ust = h('div', 'kosu-ust', yer);
    var ara = h('input', 'kosu-ara', ust); ara.type = 'search'; ara.placeholder = 'Ara: sahne, mod ya da koşu kimliği';
    ara.setAttribute('aria-label', 'Koşu tablosunda ara');
    var say = h('p', 'kosu-sayi', ust); say.setAttribute('role', 'status'); say.setAttribute('aria-live', 'polite');
    var sar = h('div', 'kosu-tablo-sar', yer); sar.setAttribute('tabindex', '0'); sar.setAttribute('role', 'region'); sar.setAttribute('aria-label', 'Koşu tablosu, kaydırılabilir');
    var tb = h('table', null, sar);
    h('caption', null, tb, '30 sahne × 2 mod = 60 koşu. Başlıklara tıklayarak sıralayın.');
    var th = h('thead', null, tb), tr = h('tr', null, th), govde = h('tbody', null, tb);
    var sirK = null, sirY = 1, ths = [];
    KOLON.forEach(function (c) {
      var t = h('th', c.tur === 'n' ? 'sayi' : null, tr); t.setAttribute('scope', 'col'); t.setAttribute('aria-sort', 'none');
      var d = h('button', 'siralama', t); d.type = 'button';
      h('span', null, d, c.ad); h('span', 'ok', d, '↕').setAttribute('aria-hidden', 'true');
      d.addEventListener('click', function () {
        if (sirK === c.k) { sirY = -sirY; } else { sirK = c.k; sirY = 1; }
        ths.forEach(function (x) { x.t.setAttribute('aria-sort', 'none'); x.o.textContent = '↕'; });
        t.setAttribute('aria-sort', sirY === 1 ? 'ascending' : 'descending');
        d.lastChild.textContent = sirY === 1 ? '↑' : '↓';
        ciz();
      });
      ths.push({ t: t, o: d.lastChild });
    });
    function ciz() {
      var q = duzle(ara.value).replace(/^\s+|\s+$/g, '');
      var l = satirlar.filter(function (r) { return !q || r._ara.indexOf(q) >= 0; });
      if (sirK) {
        var anah = sirK === 'mod' ? 'mod_ad' : sirK;
        l.sort(function (a, b) {
          var x = a[anah], y = b[anah], s;
          if (x === null || x === undefined) { s = 1; } else if (y === null || y === undefined) { s = -1; }
          else if (typeof x === 'number') { s = (x - y) * sirY; } else { s = String(x).localeCompare(String(y), 'tr') * sirY; }
          return s || (a._sira - b._sira);
        });
      } else { l.sort(function (a, b) { return a._sira - b._sira; }); }
      govde.textContent = '';
      l.forEach(function (r) {
        var t = h('tr', 'kosu-satir', govde);
        t.title = 'Koşu: ' + r.kosu_kimligi; t.setAttribute('tabindex', '0'); t.setAttribute('aria-expanded', 'false');
        var ayrinti = null;
        function ac() {
          if (ayrinti) { ayrinti.parentNode.removeChild(ayrinti); ayrinti = null; t.setAttribute('aria-expanded', 'false'); return; }
          ayrinti = document.createElement('tr'); ayrinti.className = 'kosu-ayrinti';
          var td = h('td', null, ayrinti, 'Koşu kimliği: ' + r.kosu_kimligi); td.colSpan = KOLON.length;
          t.parentNode.insertBefore(ayrinti, t.nextSibling); t.setAttribute('aria-expanded', 'true');
        }
        t.addEventListener('click', ac);
        t.addEventListener('keydown', function (e) { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); ac(); } });
        KOLON.forEach(function (c) {
          var v = r[c.k], td;
          if (c.k === 'mod') { td = h('td', null, t); h('span', 'mod-isaret ' + r.mod, td); td.appendChild(document.createTextNode(r.mod_ad)); return; }
          td = h('td', c.tur === 'n' ? 'sayi' : null, t, c.tur === 'n' ? fmt(v, c.ond) : String(v));
        });
      });
      say.textContent = l.length === 0 ? 'Eşleşen koşu yok.' : (l.length === satirlar.length ? satirlar.length + ' koşunun hepsi gösteriliyor.' : satirlar.length + ' koşudan ' + l.length + ' koşu gösteriliyor.');
    }
    ara.addEventListener('input', ciz);
    ciz();
    h('p', 'g-not', yer, 'TP, FP ve FN görev düzeyindedir (N = 30 hedef). Precision (kesinlik) = TP / (TP + FP). L, koşudaki karelerin ortancası ve 95. yüzdeliğidir. Koşu kimliği, satıra tıklayınca ya da satır odaklıyken Enter ile açılır.');
  }

  /* ---------- Ek ölçüler ---------- */
  function satirBul(liste, mod, olcut) { return bul(liste, function (r) { return r.mod === mod && r.olcut === olcut; }); }
  function cift(liste, olcut, alan, ond) {
    var u = satirBul(liste, 'ucta', olcut), m = satirBul(liste, 'merkezi', olcut);
    return [fmt(u[alan], ond), fmt(m[alan], ond)];
  }
  function kartTablo(ust, baslik, aciklama, kolonlar, satirlar) {
    var kart = h('div', 'kart ek-kart', ust);
    h('h3', null, kart, baslik);
    if (aciklama) { h('p', 'soluk kucuk', kart, aciklama); }
    var sar = tabloYap(kart, { baslik: baslik, kolonlar: kolonlar, satirlar: satirlar });
    sar.removeAttribute('tabindex'); sar.removeAttribute('role');
    return kart;
  }
  function ekBolumu(yer, ek, kosu) {
    yer.textContent = '';
    var T = ek.tablolar, ko = T.kosu_ozet, ro = T.rota_ozet;
    var izg = h('div', 'ek-izgara', yer);
    var kol = [{ ad: 'Ölçü' }, { ad: 'Uçta', sayi: true }, { ad: 'Merkezi', sayi: true }];
    function r(ad, c) { return [ad, c[0], c[1]]; }
    function aralik(liste, olcut, ond) {
      var u = satirBul(liste, 'ucta', olcut), m = satirBul(liste, 'merkezi', olcut);
      return [fmt(u.en_kucuk, ond) + '–' + fmt(u.en_buyuk, ond), fmt(m.en_kucuk, ond) + '–' + fmt(m.en_buyuk, ond)];
    }
    var kare = kosu.kosular, islemHata = 0, gec = 0;
    kare.forEach(function (x) { islemHata += x.islem_hatasi; gec += x.gec_geldi; });
    var k1 = kartTablo(izg, 'Kare akışı', 'Görev karelerinin hepsi sonuç üretti. 60 koşunun hepsinde gerçek zaman faktörü (RTF) 1,00. İşlem hatası ve geç gelen kare sayısı: ' + islemHata + ' ve ' + gec + '.', kol, [
      r('Gerçek zaman faktörü, ortalama', cift(ko, 'rtf', 'ortalama', 2)),
      r('Beklenen kare, koşu başına ort.', cift(ko, 'beklenen_kare', 'ortalama', 1)),
      r('Beklenen kare, en küçük–en büyük', aralik(ko, 'beklenen_kare', 0)),
      r('Sonuç oranı, ortalama', cift(ko, 'sonuc_orani', 'ortalama', 2)),
      r('Kare alınamadı oranı, ortalama', cift(ko, 'kare_alinamadi_orani', 'ortalama', 2))
    ]);
    var k2 = kartTablo(izg, 'Konum hatası', 'Doğru eşleşen raporların hedef merkezine yatay uzaklığı. Eşleşme eşiği 5 m olduğundan değerler en çok 5 m olabilir. Merkezi moddaki en büyük değer tek bir koşuya aittir (S-TEST-0006).', kol, [
      r('Koşu ortalamalarının ortalaması (m)', cift(ko, 'konum_hatasi_ort_m', 'ortalama', 2)),
      r('Koşu ortancalarının ortalaması (m)', cift(ko, 'konum_hatasi_ortanca_m', 'ortalama', 2)),
      r('Koşu içi en büyük, 30 koşunun en büyüğü (m)', cift(ko, 'konum_hatasi_en_buyuk_m', 'en_buyuk', 2))
    ]);
    var k3 = kartTablo(izg, 'Rota sapması', 'Her görev karesinde aracın planlı rota çizgisine yatay uzaklığı ve 30 m irtifadan sapması. Konum, PX4\'ün kendi poz tahminidir. İki modun rota izlemesi birbirine yakın.', kol, [
      r('Yatay sapma, ortanca (m)', cift(ro, 'yatay_ortanca_m', 'ortalama', 2)),
      r('Yatay sapma, p95 (m)', cift(ro, 'yatay_p95_m', 'ortalama', 2)),
      r('Yatay sapma, en büyük (m)', cift(ro, 'yatay_en_buyuk_m', 'en_buyuk', 2)),
      r('İrtifa sapması, en büyük (m)', cift(ro, 'irtifa_en_buyuk_m', 'en_buyuk', 2))
    ]);
    // Yanlış pozitif yapısı
    var fp = T.fp_sinif, fu = bul(fp, function (x) { return x.mod === 'ucta'; }), fm = bul(fp, function (x) { return x.mod === 'merkezi'; });
    function fc(a) { return [String(fu[a]), String(fm[a])]; }
    var k4 = kartTablo(izg, 'Yanlış pozitiflerin yapısı', 'Yanlış pozitiflerin çoğu, gerçek bir hedefin fazladan raporudur. Sayılar 60 koşunun toplamıdır.', kol, [
      r('Toplam yanlış pozitif', fc('fp_toplam')),
      r('Aynı sınıftan bir hedefin 5 m içinde', fc('ayni_hedefe_fazla_aday')),
      r('Yalnız öteki sınıftan bir hedefin 5 m içinde', fc('diger_sinif_hedefe_yakin')),
      r('Her hedefe 5 m\'den uzak, en yakın aynı sınıf hedef 5–10 m', fc('uzak_5_10')),
      r('Her hedefe 5 m\'den uzak, 10–15 m', fc('uzak_10_15')),
      r('Her hedefe 5 m\'den uzak, 15 m\'den fazla', fc('uzak_15_ustu')),
      r('Konumsuz rapor', fc('konumsuz')),
      ['Fazladan rapor payı', '%' + fmt(fu.fazla_aday_orani * 100, 0), '%' + fmt(fm.fazla_aday_orani * 100, 0)]
    ]);

    // Hedef başına rapor sayısı
    var kutu = h('div', 'g-kutu g-kutu-tam', yer);
    h('h3', 'g-baslik', kutu, 'Hedef başına rapor sayısı');
    h('p', 'g-acik', kutu, 'Her hedefin 5 m içindeki aynı sınıftan rapor sayısının dağılımı (450 hedef × mod × sınıf). Büyük enkaz hedefleri (çökmüş yapı, yaklaşık 8–9 m) birden çok ayrı tespit üretir. İnsan hedeflerinin çoğunda tek rapor vardır.');
    gostergeYap(kutu);
    var ipucu = ipucuYap(kutu);
    var cizg = h('div', 'izgara iki', kutu);
    cizg.style.gridTemplateColumns = 'repeat(auto-fit, minmax(min(100%, 420px), 1fr))';
    var tablolar = [];
    [['insan', 'İnsan hedefleri'], ['enkaz', 'Enkaz hedefleri']].forEach(function (s) {
      var u = bul(T.aday, function (x) { return x.mod === 'ucta' && x.sinif === s[0]; }), m = bul(T.aday, function (x) { return x.mod === 'merkezi' && x.sinif === s[0]; });
      var kat = [];
      for (var i = 0; i <= 7; i++) {
        kat.push({ kisa: String(i), a: u['aday_' + i], b: m['aday_' + i],
          ipucu: { baslik: s[1] + ', ' + i + ' rapor', satirlar: [['Uçta', u['aday_' + i] + ' hedef'], ['Merkezi', m['aday_' + i] + ' hedef']] } });
      }
      var kap = h('div', null, cizg);
      h('h4', null, kap, s[1]).style.margin = '0 0 0.2rem';
      var kk = h('div', 'g-kaydir', kap);
      (function (sinif, ad, kategori) {
        duyarli(kk, function (W) {
          return grupluCubuk({ id: 'g-aday-' + sinif, baslik: ad + ', hedef başına rapor sayısı', aciklama: ad + ' için 0 ile 7 arasında rapor alan hedef sayıları, uçta ve merkezi.',
            kategori: kategori, min: 0, max: 450, ticks: [0, 150, 300, 450], yBaslik: 'Hedef sayısı', xBaslik: 'Hedef başına rapor sayısı', W: W, H: W < 460 ? 260 : 300, ml: 52, degerEtiket: W >= 460, degerYaz: function (v) { return String(v); } }, ipucu);
        });
      })(s[0], s[1], kat);
      tablolar.push({ baslik: s[1] + ', hedef başına rapor sayısı', kolonlar: [{ ad: 'Rapor sayısı' }, { ad: 'Uçta (hedef)', sayi: true }, { ad: 'Merkezi (hedef)', sayi: true }],
        satirlar: kat.map(function (c) { return [c.kisa, String(c.a), String(c.b)]; }) });
    });
    tabloEkle(kutu, '', tablolar);

    // Dürüst açıklama kutusu
    var u = h('div', 'uyari-kutu', yer);
    h('h3', null, u, 'Precision düşüktür, çünkü fazladan rapor sayılır');
    h('p', null, u, 'Precision iki modda da düşüktür (yaklaşık 0,38). Görev başına yanlış pozitif sayısı yüksektir: uçta 48,6, merkezi 50,2. Bunun büyük bölümü, aynı hedefin fazladan raporlarıdır. Yanlış pozitiflerin %82\'si (uçta) ve %81\'i (merkezi), aynı sınıftan bir hedefin 5 m içindeki fazladan raporlardır. Büyük enkaz hedefleri birden çok ayrı tespit üretir ve 2,5 m birleştirme aralığı bunları tek raporda toplamaz. 5 m\'lik eşleşme ise yalnız birini doğru sayar. Sınıf karışıklığı görülmedi.');
    h('p', null, u, 'Birleştirme aralığı ve eşleşme eşiği deneyden önce sabitlendi, sonuçlara bakılarak değiştirilmedi. Sınıflamada yalnız hedef merkezleri kullanıldı ve arka plan nesneleri hesaba katılmadı. Bu yüzden fazladan rapor payı bir alt sınırdır.');
    var fn = T.fn, f0 = bul(fn, function (x) { return x.mod === 'ucta'; }), f1 = bul(fn, function (x) { return x.mod === 'merkezi'; });
    if (f0 && f1) {
      h('p', null, u, '60 koşuda yalnız bir hedef kaçırıldı: ' + f0.sahne_kimligi + ' sahnesinde ' + f0.hedef_kimligi + ' (' + f0.sinif + '), iki modda da. Hedefe en yakın insan raporu uçta ' + f2(f0.en_yakin_ayni_sinif_rapor_m) + ' m, merkezi modda ' + f2(f1.en_yakin_ayni_sinif_rapor_m) + ' m uzaktadır. Bu bir konum hatası değil, hedefin hiç tespit edilmemesidir. Hedef, bir şeridin kamera izinin kenar bölgesindedir. Neden tespit edilmediği incelenmedi.');
    }
    h('p', 'kucuk soluk', u, 'RTF, kare akışı, rota izleme ve konum hatası iki modda birbirine yakındır. Ek ölçüler, karar tablosundaki farkların bu ölçülerdeki bir bozulmadan kaynaklandığına işaret etmiyor.').style.marginTop = '0.6rem';
  }

  /* ---------- Başlat ---------- */
  function hataGoster(yerler, e) {
    var dosya = location.protocol === 'file:';
    yerler.forEach(function (y, i) {
      if (!y) { return; }
      y.textContent = '';
      var k = h('div', 'veri-hata', y);
      if (dosya) {
        h('p', null, k, 'Veriler okunamadı: bu sayfa dosya olarak (file://) açıldı.').style.fontWeight = '600';
        h('p', null, k, 'Tarayıcılar, dosya olarak açılan sayfaların JSON dosyalarını okumasını engeller. Sayfayı bir yerel sunucuyla açın. Depo kökünde: python3 -m http.server -d web. Sonra tarayıcıda http://localhost:8000/sonuclar.html adresine gidin.');
      } else {
        h('p', null, k, 'Veriler okunamadı.').style.fontWeight = '600';
        h('p', null, k, 'Veri dosyaları yüklenemedi (' + (e && e.message ? e.message : 'bilinmeyen hata') + '). Sayfayı yenileyin ya da bir sunucu üzerinden açın.');
      }
    });
  }
  function basla() {
    var y = {
      kart: document.getElementById('kartlar'), avantaj: document.getElementById('g-avantaj'), sahne: document.getElementById('g-sahne'), ga: document.getElementById('g-ga'),
      r: document.getElementById('g-r'), b: document.getElementById('g-b'), kosu: document.getElementById('kosu-yer'), ek: document.getElementById('ek-yer')
    };
    var hepsi = [y.kart, y.avantaj, y.sahne, y.ga, y.r, y.b, y.kosu, y.ek];
    if (location.protocol === 'file:') { hataGoster(hepsi, null); return; }
    Promise.all(['ozet', 'sahne', 'istatistik', 'kosu', 'ek_olcumler'].map(function (a) { return getir('veri/' + a + '.json'); })).then(function (v) {
      var ozet = v[0], sahne = v[1], ist = v[2], kosu = v[3], ek = v[4];
      kartlariYap(y.kart, ozet);
      avantajBolumu(y.avantaj, ozet);
      sahneBolumu(y.sahne, sahne, ozet);
      gaBolumu(y.ga, ozet, ist);
      rBolumu(y.r, ist);
      bBolumu(y.b, ozet);
      kosuBolumu(y.kosu, kosu);
      ekBolumu(y.ek, ek, kosu);
      // Yeni eklenen .belir ögeleri için gözlemci ortak.js yüklenmeden çalıştığından hemen görünür yapılır.
      Array.prototype.forEach.call(document.querySelectorAll('#kartlar .belir'), function (o, i) { setTimeout(function () { o.classList.add('goruldu'); }, azHareket ? 0 : 80 * i); });
      document.documentElement.setAttribute('data-hazir', '1');
    }).catch(function (e) { hataGoster(hepsi, e); document.documentElement.setAttribute('data-hata', '1'); });
  }
  if (document.readyState === 'loading') { document.addEventListener('DOMContentLoaded', basla); } else { basla(); }
})();
