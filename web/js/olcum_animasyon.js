/* Önizleme sayfası: D, B, T, L, R ölçütlerinin nasıl ölçüldüğünü adım adım anlatan SVG animasyonu.
   Sayılar veri/kosu.json içindeki S-TEST-0001 sahnesinin uçta ve merkezi koşularından okunur.
   Çizim temsilidir. Çerçeve ya da dış kitaplık kullanılmaz. */
(function () {
  'use strict';
  var NS = 'http://www.w3.org/2000/svg';
  /* ---------- Video bileşeni ---------- */
  function videoKur() {
    var v = document.getElementById('onizleme-video');
    var yok = document.getElementById('video-yok');
    var dugmeler = document.querySelectorAll('[data-video]');
    if (!v || !yok) { return; }
    var etiket = { ucta: 'Uçta', merkezi: 'Merkezi' };
    var yokMetin = document.getElementById('video-yok-mod');
    function goster(mod) {
      Array.prototype.forEach.call(dugmeler, function (d) {
        var a = d.getAttribute('data-video') === mod;
        d.setAttribute('aria-pressed', a ? 'true' : 'false');
      });
      yok.hidden = true; v.hidden = false;
      if (yokMetin) { yokMetin.textContent = etiket[mod] + ' mod kaydı'; }
      v.setAttribute('aria-label', etiket[mod] + ' mod gösterim kaydı');
      v.pause();
      v.src = 'veri/video/' + mod + '.mp4';
      v.load();
    }
    function yokGoster() { v.hidden = true; yok.hidden = false; }
    v.addEventListener('error', yokGoster);
    Array.prototype.forEach.call(dugmeler, function (d) {
      d.addEventListener('click', function () { goster(d.getAttribute('data-video')); });
    });
    goster('ucta');
  }
  videoKur();

  var kok = document.getElementById('olcum-animasyon');
  if (!kok) { return; }
  var azHareket = window.matchMedia('(prefers-reduced-motion: reduce)').matches || /[?&]animasyonsuz/.test(location.search);
  var SAHNE = 'S-TEST-0001';

  function el(ad, ozl, ust, metin) {
    var e = document.createElementNS(NS, ad);
    if (ozl) { for (var k in ozl) { if (Object.prototype.hasOwnProperty.call(ozl, k)) { e.setAttribute(k, ozl[k]); } } }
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
  function fmt(n, o) { return binlik(n.toFixed(o)).replace(/\u0002/g, ',').replace(/\u0001/g, '.').replace(/^-/, '−'); }
  function kisit(x, a, b) { return Math.max(a, Math.min(b, x)); }
  function alt(p, a, b) { return kisit((p - a) / (b - a), 0, 1); }
  function yumusat(x) { return 1 - Math.pow(1 - x, 3); }
  function log10(x) { return Math.log(x) / Math.LN10; }
  function getir(u) { return fetch(u).then(function (r) { if (!r.ok) { throw new Error(u + ' okunamadı (' + r.status + ')'); } return r.json(); }); }

  function hata(e) {
    kok.textContent = '';
    var k = h('div', 'veri-hata', kok);
    if (location.protocol === 'file:') {
      h('p', null, k, 'Veriler okunamadı: bu sayfa dosya olarak (file://) açıldı.').style.fontWeight = '600';
      h('p', null, k, 'Tarayıcılar, dosya olarak açılan sayfaların JSON dosyalarını okumasını engeller. Sayfayı bir yerel sunucuyla açın. Depo kökünde: python3 -m http.server -d web. Sonra tarayıcıda http://localhost:8000/onizleme.html adresine gidin.');
    } else {
      h('p', null, k, 'Veriler okunamadı.').style.fontWeight = '600';
      h('p', null, k, 'Örnek koşu verisi yüklenemedi (' + (e && e.message ? e.message : 'bilinmeyen hata') + ').');
    }
  }

  if (location.protocol === 'file:') { hata(null); return; }
  Promise.all([getir('veri/kosu.json'), getir('veri/sahne.json')]).then(function (v) { kur(v[0], v[1]); }).catch(hata);

  function kur(kosuV, sahneV) {
    var U = null, M = null, SF = null;
    kosuV.kosular.forEach(function (r) { if (r.sahne_kimligi === SAHNE) { if (r.mod === 'ucta') { U = r; } else { M = r; } } });
    sahneV.sahneler.forEach(function (s) { if (s.sahne_kimligi === SAHNE) { SF = s; } });
    if (!U || !M || !SF) { hata(new Error(SAHNE + ' koşuları bulunamadı')); return; }

    var STEPS = [
      { id: 'pencere', chip: 'Pencere', ad: 'Ölçüm penceresi, t0 ve t1', sure: 3200, sahne: 'p' },
      { id: 'T', chip: 'T', ad: 'T, görev süresi', sure: 5600, sahne: 'p' },
      { id: 'D', chip: 'D', ad: 'D, ağ veri yükü', sure: 6400, sahne: 'p' },
      { id: 'B', chip: 'B', ad: 'B, ortalama ağ trafik hızı', sure: 4800, sahne: 'p' },
      { id: 'L', chip: 'L', ad: 'L, uçtan uca tepki süresi', sure: 5600, sahne: 'l' },
      { id: 'R', chip: 'R', ad: 'R, hedef tespit oranı', sure: 9500, sahne: 'r' }
    ];
    var BEKLE = 700; // adım sonunda kısa bekleme

    function aciklama(i) {
      switch (STEPS[i].id) {
        case 'pencere': return ['Her koşu, yer istasyonunun iki yayım anı arasında ölçülür. t0, tarama başlatma iletisinin yayımlandığı andır. t1, bütün bitiş koşulları sağlanıp COMPLETE iletisinin yayımlandığı andır. Anlar monotonik saatle kaydedilir. Aşağıdaki iki satır aynı sahnenin uçta ve merkezi koşusudur. İkisi de t0\'dan başlar.'];
        case 'T': return ['T = t1 − t0. T cetveli t0\'dan t1\'e kadar uzar. Bu örnekte uçta mod ' + fmt(U.t_s, 2) + ' s, merkezi mod ' + fmt(M.t_s, 2) + ' s sürdü.'];
        case 'D': return ['D, aynı aralıkta ortak ağdan geçen bayttır. Sınırlayıcının bayt sayacı t0\'dan hemen önce ve t1\'den hemen önce okunur, fark alınır. Çizimde iki okuma arasındaki artış temsili olarak doğrusal gösterilir. Bu örnekte D uçta ' + fmt(U.d_mb, 2) + ' MB, merkezi modda ' + fmt(M.d_mb, 2) + ' MB.'];
        case 'B': return ['B = 8 × D / T. D megabayt, T saniye olduğundan sonuç Mbit/s olur. Uçta: 8 × ' + fmt(U.d_mb, 2) + ' / ' + fmt(U.t_s, 2) + ' = ' + fmt(U.b_mbit_s, 2) + ' Mbit/s. Merkezi: 8 × ' + fmt(M.d_mb, 2) + ' / ' + fmt(M.t_s, 2) + ' = ' + fmt(M.b_mbit_s, 2) + ' Mbit/s.'];
        case 'L': return ['L, bir karenin Gazebo\'da üretildiği an ile sonucun yer istasyonunda kullanılabilir olduğu an arasındaki süredir. Kullanılabilir an, uçta modda kare sonucunun yer istasyonuna ulaştığı, merkezi modda yer istasyonundaki çıkarım sonucunun kabul edildiği andır. L, koşudaki kareler için ayrı ayrı ölçülür ve koşu başına ortanca alınır. Çizilen değer bu koşunun L ortancasıdır, tek bir karenin süresi değildir. Eksen logaritmiktir.'];
        default: return ['R = 100 × TP / N. Nihai hedef raporu, gerçek hedef listesiyle eşleştirilir. Bir rapor ile bir hedef yalnız sınıfları aynıysa ve yatay uzaklıkları en çok 5 m ise eşleşebilir. Atama bire birdir. Eşleşen hedef TP, eşleşmeyen rapor FP, eşleşmeyen hedef FN sayılır. Dört küçük çizim şematiktir. Sayaçlar bu sahnenin gerçek koşularındandır.'];
      }
    }

    /* ---------- DOM ---------- */
    kok.textContent = '';
    var kutu = h('div', 'an-kutu', kok);
    var ust = h('div', 'an-ust', kutu);
    var chipler = h('div', 'sekmeler', ust); chipler.setAttribute('role', 'group'); chipler.setAttribute('aria-label', 'Hangi ölçüt gösterilsin');
    var chipD = [];
    var ipuc = h('span', 'kosu-sayi', ust, 'Örnek: ' + SAHNE + ' sahnesi, uçta ve merkezi koşu');
    function chipYap(ad, deger, aciklamaMetni) {
      var d = h('button', 'sekme', chipler, ad); d.type = 'button'; d.setAttribute('aria-pressed', 'false');
      d.setAttribute('data-deger', String(deger));
      if (aciklamaMetni) { d.setAttribute('title', aciklamaMetni); }
      d.addEventListener('click', function () { modSec(deger); });
      chipD.push(d); return d;
    }
    chipYap('Tümü', 'tum', 'Bütün adımları sırayla oynat');
    STEPS.forEach(function (s, i) { chipYap(s.chip, i, 'Yalnız ' + s.chip + ' adımını oynat'); });

    var sar = h('div', 'an-kap', kutu); sar.setAttribute('tabindex', '0'); sar.setAttribute('role', 'group');
    sar.setAttribute('aria-label', 'Ölçüm animasyonu. Sol ve sağ ok tuşları adımı değiştirir, boşluk tuşu oynatır ya da duraklatır.');
    var svg = el('svg', { viewBox: '0 0 960 380', 'class': 'an-svg', role: 'img', 'aria-labelledby': 'an-b an-a' }, sar);
    el('title', { id: 'an-b' }, svg, 'D, B, T, L ve R ölçütlerinin nasıl ölçüldüğünü gösteren animasyon');
    el('desc', { id: 'an-a' }, svg, SAHNE + ' sahnesinin uçta ve merkezi koşularından alınan gerçek değerlerle, ölçüm penceresi, görev süresi, ağ veri yükü, ağ trafik hızı, tepki süresi ve hedef tespit oranı adım adım gösterilir. Aynı bilgi sayfadaki tabloda da verilir.');

    var oyn = h('div', 'an-oynatici', kutu);
    var bGeri = h('button', 'an-dugme', oyn, 'Geri'); bGeri.type = 'button';
    var bOyn = h('button', 'an-dugme ana', oyn, 'Oynat'); bOyn.type = 'button';
    var bIleri = h('button', 'an-dugme', oyn, 'İleri'); bIleri.type = 'button';
    var bBasa = h('button', 'an-dugme', oyn, 'Başa al'); bBasa.type = 'button';
    var ilerleme = h('div', 'an-ilerleme', oyn); ilerleme.setAttribute('aria-hidden', 'true');
    var ilerlemeIc = h('span', null, ilerleme);
    var sayi = h('span', 'kosu-sayi', oyn); sayi.style.minWidth = '4.5rem';

    var ac = h('div', 'an-aciklama', kutu); ac.setAttribute('aria-live', 'polite'); ac.setAttribute('aria-atomic', 'true');
    var acB = h('h3', null, ac), acM = h('p', null, ac);
    h('p', 'an-ipucu-yazi', kutu, 'Çizim temsilidir. Süre, bayt ve oran sayıları ' + SAHNE + ' sahnesinin gerçek koşularından alınmıştır ve yalnız bir örnektir. Mod ayrımı için uçta satırı dolu, merkezi satırı taralı ve kesikli çerçevelidir.');

    /* ---------- SVG ---------- */
    var defs = el('defs', null, svg);
    var pat = el('pattern', { id: 'an-desen', patternUnits: 'userSpaceOnUse', width: 6, height: 6, patternTransform: 'rotate(45)' }, defs);
    el('rect', { width: 6, height: 6, style: 'fill:var(--zemin)' }, pat);
    el('line', { x1: 0, y1: 0, x2: 0, y2: 6, 'class': 'desen-cizgi' }, pat);
    var DESEN = 'url(#an-desen)';

    function tr(ust2, x, y, sinif, metin, ek) {
      var o = { x: x, y: y }; if (sinif) { o['class'] = sinif; } if (ek) { for (var k in ek) { o[k] = ek[k]; } }
      return el('text', o, ust2, metin);
    }
    function mIsaret(ust2, x, y, mod) {
      var r = el('rect', { x: x, y: y, width: 13, height: 13, rx: 3, 'class': mod === 'ucta' ? 'cetvel-ucta' : 'cetvel-merkezi' }, ust2);
      if (mod === 'merkezi') { r.setAttribute('fill', DESEN); }
      return r;
    }

    var gP = el('g', null, svg), gL = el('g', null, svg), gR = el('g', null, svg);

    /* --- Pencere sahnesi: T, D, B --- */
    var L0 = 132, R0 = 924, TM = M.t_s;
    function XT(t) { return L0 + (R0 - L0) * t / TM; }
    var seritY = [56, 190], seritH = 128;
    var yer = {};
    var t0g = el('g', null, gP);
    el('line', { x1: XT(0), x2: XT(0), y1: 44, y2: 334, 'class': 'isaret' }, t0g);
    tr(t0g, XT(0) + 8, 40, 'kalin', 't0: tarama başlatma iletisi yayımlandı');
    [0, 50, 100, 150, 200, 250, 300].forEach(function (t) {
      el('line', { x1: XT(t), x2: XT(t), y1: 334, y2: 339, 'class': 'eksen' }, gP);
      tr(gP, XT(t), 353, 'ort soluk kucuk', String(t));
    });
    el('line', { x1: L0, x2: R0, y1: 334, y2: 334, 'class': 'eksen' }, gP);
    tr(gP, (L0 + R0) / 2, 372, 'ort soluk kucuk', 't0\'dan geçen süre (s)');
    var saatYazi = tr(gP, R0, 372, 'son kucuk kalin', '');
    var imlec = el('line', { y1: 56, y2: 334, 'class': 'imlec' }, gP);
    [['ucta', U, 'Uçta'], ['merkezi', M, 'Merkezi']].forEach(function (m, i) {
      var y = seritY[i], g = el('g', null, gP), ver = m[1];
      el('rect', { x: 8, y: y, width: 944, height: seritH, rx: 12, 'class': 'serit' }, g);
      g.insertBefore(g.lastChild, g.firstChild);
      mIsaret(g, 18, y + 12, m[0]);
      tr(g, 36, y + 24, 'kalin', m[2]);
      tr(g, 18, y + 46, 'soluk kucuk', 'T cetveli');
      var cetvel = el('rect', { x: XT(0), y: y + 30, width: 0, height: 16, rx: 2, 'class': m[0] === 'ucta' ? 'cetvel-ucta' : 'cetvel-merkezi' }, g);
      if (m[0] === 'merkezi') { cetvel.setAttribute('fill', DESEN); }
      var tBayrak = el('g', null, g);
      var tBayrakCizgi = el('line', { y1: y + 26, y2: y + 52, 'class': 'isaret' }, tBayrak);
      var tBayrakYazi = tr(tBayrak, 0, y + 64, 'kucuk kalin', 't1: COMPLETE yayımlandı');
      var tYazi = tr(g, 0, y + 22, 'orta kalin', '');
      tr(g, 18, y + 84, 'soluk kucuk', 'D, ağ bayt sayacı');
      var dYazi = tr(g, L0 + 10, y + 86, 'buyuk', '');
      tr(g, 18, y + 114, 'soluk kucuk', 'B');
      var bKutu = el('rect', { x: L0 + 8, y: y + 98, width: 560, height: 24, rx: 8, 'class': 'formul-kutu' }, g);
      var bYazi = tr(g, L0 + 18, y + 115, 'orta', '');
      yer[m[0]] = { g: g, cetvel: cetvel, tBayrak: tBayrak, tBayrakCizgi: tBayrakCizgi, tBayrakYazi: tBayrakYazi, tYazi: tYazi, dYazi: dYazi, bYazi: bYazi, bKutu: bKutu, ver: ver };
    });
    // Z sırası: imleç ve t0 çizgisi şeritlerin üstünde kalsın
    gP.appendChild(imlec); gP.appendChild(t0g); gP.appendChild(saatYazi);

    /* --- L sahnesi --- */
    var LL0 = 150, LR0 = 900, LMIN = 0.01, LMAX = 100;
    function XL(l) { return LL0 + (LR0 - LL0) * (log10(Math.max(l, LMIN)) - log10(LMIN)) / (log10(LMAX) - log10(LMIN)); }
    tr(gL, 18, 32, 'kalin', 'Tek bir kare: Gazebo\'da üretildi, yer istasyonunda kullanılabilir oldu');
    [0.01, 0.1, 1, 10, 100].forEach(function (t) {
      el('line', { x1: XL(t), x2: XL(t), y1: 60, y2: 288, 'class': 'izgara' }, gL);
      el('line', { x1: XL(t), x2: XL(t), y1: 288, y2: 293, 'class': 'eksen' }, gL);
      tr(gL, XL(t), 308, 'ort soluk kucuk', fmt(t, t < 1 ? (t < 0.1 ? 2 : 1) : 0));
    });
    el('line', { x1: LL0, x2: LR0, y1: 288, y2: 288, 'class': 'eksen' }, gL);
    tr(gL, (LL0 + LR0) / 2, 332, 'ort soluk kucuk', 'Üretimden geçen süre (s), logaritmik eksen');
    var lerg = {};
    [['ucta', U, 'Uçta', 100], ['merkezi', M, 'Merkezi', 190]].forEach(function (m) {
      var y = m[3], g = el('g', null, gL);
      mIsaret(g, 18, y - 18, m[0]);
      tr(g, 36, y - 7, 'kalin', m[2]);
      el('line', { x1: LL0, x2: LR0, y1: y, y2: y, 'class': 'eksen' }, g).setAttribute('opacity', '0.5');
      var iz = el('line', { x1: LL0, x2: LL0, y1: y, y2: y, 'class': m[0] === 'ucta' ? 'cetvel-ucta' : 'cetvel-merkezi' }, g);
      iz.setAttribute('stroke-width', '5'); iz.setAttribute('stroke-dasharray', m[0] === 'ucta' ? 'none' : '7 4');
      var bas = el('circle', { cx: LL0, cy: y, r: 6, 'class': 'nokta-ucta' }, g);
      tr(g, LL0, y + 26, 'kucuk soluk', 'Gazebo\'da üretildi', { 'text-anchor': 'start' });
      var son = el('circle', { cx: LL0, cy: y, r: 8, 'class': m[0] === 'ucta' ? 'nokta-ucta' : 'nokta-merkezi' }, g);
      var sonYazi = tr(g, 0, y - 16, 'kucuk kalin', 'Yer istasyonunda kullanılabilir', { 'text-anchor': m[0] === 'ucta' ? 'start' : 'end' });
      var geciYazi = tr(g, LL0, y + 48, 'kucuk soluk', '', { 'text-anchor': 'start' });
      var lYazi = tr(g, 0, y + 28, 'buyuk', '', { 'text-anchor': m[0] === 'ucta' ? 'start' : 'end' });
      lerg[m[0]] = { iz: iz, son: son, sonYazi: sonYazi, lYazi: lYazi, geciYazi: geciYazi, ver: m[1] };
      geciYazi.setAttribute('display', 'none');
    });
    var lKar = tr(gL, LL0, 270, 'orta', '', { 'text-anchor': 'start' });

    /* --- R sahnesi --- */
    var VAKA = [
      { ad: '1. Eşleşir', satir: ['Sınıf aynı', 'Uzaklık 5 m içinde'], sonuc: 'Sonuç: TP', hedef: 'insan', rapor: [{ sinif: 'insan', dx: 3, dy: -1.5, eslesti: true }] },
      { ad: '2. Çok uzak', satir: ['Sınıf aynı', 'Uzaklık 5 m\'den fazla'], sonuc: 'Sonuç: FP ve FN', hedef: 'insan', rapor: [{ sinif: 'insan', dx: 8, dy: 0, eslesti: false }] },
      { ad: '3. Yanlış sınıf', satir: ['Sınıf farklı', 'Uzaklık 5 m içinde'], sonuc: 'Sonuç: FP ve FN', hedef: 'insan', rapor: [{ sinif: 'enkaz', dx: 2, dy: 1.5, eslesti: false }] },
      { ad: '4. Fazladan rapor', satir: ['İki rapor, bir hedef', 'Bire bir atama'], sonuc: 'Sonuç: TP ve FP', hedef: 'enkaz', rapor: [{ sinif: 'enkaz', dx: 2, dy: -1, eslesti: true }, { sinif: 'enkaz', dx: -3, dy: 2.5, eslesti: false }] }
    ];
    var PW = 292, PH = 150, vakaG = [];
    tr(gR, 12, 18, 'soluk kucuk', 'Eşleşme kuralı, şematik çizim (konumlar gerçek değildir)');
    function sekil(ust2, sinif, cx, cy, tur) {
      var s = tur === 'hedef' ? 'hedef-sekil' : 'rapor-sekil';
      return sinif === 'insan' ? el('circle', { cx: cx, cy: cy, r: 6, 'class': s }, ust2) : el('rect', { x: cx - 6, y: cy - 6, width: 12, height: 12, 'class': s }, ust2);
    }
    VAKA.forEach(function (v, i) {
      var px = 8 + (i % 2) * (PW + 14), py = 30 + Math.floor(i / 2) * (PH + 12);
      var g = el('g', null, gR);
      el('rect', { x: px, y: py, width: PW, height: PH, rx: 14, 'class': 'cerceve' }, g);
      tr(g, px + 14, py + 22, 'kalin', v.ad);
      var cx = px + 78, cy = py + 88, ppm = 8; // 8 piksel = 1 m
      el('circle', { cx: cx, cy: cy, r: 5 * ppm, 'class': 'cerceve-kesik' }, g);
      tr(g, cx, cy + 5 * ppm + 14, 'ort soluk kucuk', 'yarıçap 5 m');
      sekil(g, v.hedef, cx, cy, 'hedef');
      tr(g, cx, cy - 5 * ppm - 6, 'ort kucuk', 'hedef: ' + v.hedef);
      v.rapor.forEach(function (r) {
        var rx = cx + r.dx * ppm, ry = cy + r.dy * ppm;
        var s = sekil(g, r.sinif, rx, ry, 'rapor');
        if (!r.eslesti) {
          s.setAttribute('class', 'rapor-sekil eslesmedi');
          el('path', { d: 'M' + (rx - 4) + ' ' + (ry - 4) + 'L' + (rx + 4) + ' ' + (ry + 4) + 'M' + (rx + 4) + ' ' + (ry - 4) + 'L' + (rx - 4) + ' ' + (ry + 4), 'class': 'isaret' }, g);
        }
      });
      v.satir.forEach(function (t, k) { tr(g, px + 168, py + 66 + k * 20, 'kucuk', t); });
      tr(g, px + 168, py + 66 + v.satir.length * 20 + 8, 'kalin', v.sonuc).setAttribute('font-size', '12');
            vakaG.push(g);
    });
    var rSag = el('g', null, gR), rBlok = {};
    [['ucta', U, 'Uçta', 30], ['merkezi', M, 'Merkezi', 200]].forEach(function (m) {
      var y = m[3], ver = m[1], g = el('g', null, rSag);
      mIsaret(g, 640, y + 2, m[0]); tr(g, 660, y + 14, 'kalin', m[2]);
      var sat = tr(g, 640, y + 46, 'orta', '');
      var tpf = tr(g, 640, y + 74, 'orta', '');
      var fr = tr(g, 640, y + 100, 'buyuk', '');
      var f2 = tr(g, 640, y + 126, 'orta', '');
      rBlok[m[0]] = { g: g, n: sat, tp: tpf, r: fr, fp: f2, ver: ver };
    });

    /* ---------- Çizim ---------- */
    function pencereCiz(adim, p) {
      var ft = adim < 1 ? 0 : adim === 1 ? p : 1;
      var fd = adim < 2 ? 0 : adim === 2 ? p : 1;
      var fb = adim < 3 ? 0 : adim === 3 ? p : 1;
      var saatT = (adim === 1 || adim === 2) ? p * TM : TM;
      if (adim === 0) { saatT = 0; }
      // t0 çizgisi ve etiketi: pencere adımında belirir
      var t0a = adim === 0 ? yumusat(alt(p, 0, 0.5)) : 1;
      t0g.setAttribute('opacity', String(t0a));
      t0g.setAttribute('transform', 'translate(' + ((1 - t0a) * -30) + ' 0)');
      // imleç
      var imlecVar = adim === 1 || adim === 2;
      imlec.setAttribute('opacity', imlecVar ? '1' : '0');
      imlec.setAttribute('x1', XT(saatT)); imlec.setAttribute('x2', XT(saatT));
      saatYazi.textContent = imlecVar ? 'saat: t0 + ' + fmt(saatT, 1) + ' s' : '';
      ['ucta', 'merkezi'].forEach(function (m) {
        var o = yer[m], ver = o.ver, T = ver.t_s;
        var tc = Math.min(saatT, T), bitti = (ft >= 1) || (adim === 1 && saatT >= T) || (adim === 2 && saatT >= T);
        // T cetveli
        var cw = adim === 0 ? 0 : (adim === 1 ? XT(tc) - XT(0) : XT(T) - XT(0));
        o.cetvel.setAttribute('width', Math.max(cw, 0));
        o.cetvel.setAttribute('opacity', cw > 0 ? '1' : '0');
        var tBitis = adim === 0 ? false : (adim === 1 ? saatT >= T : true);
        o.tBayrak.setAttribute('opacity', tBitis ? '1' : '0');
        o.tBayrakCizgi.setAttribute('x1', XT(T)); o.tBayrakCizgi.setAttribute('x2', XT(T));
        o.tBayrakYazi.setAttribute('x', XT(T) + (m === 'ucta' ? 6 : -6));
        o.tBayrakYazi.setAttribute('text-anchor', m === 'ucta' ? 'start' : 'end');
        // T yazısı
        var tgoster = adim === 1 ? tc : T;
        o.tYazi.textContent = (adim >= 1) ? 'T = ' + fmt(tgoster, 2) + ' s' : '';
        o.tYazi.setAttribute('x', XT(adim === 1 ? tc : T));
        o.tYazi.setAttribute('text-anchor', 'end');
        o.tYazi.setAttribute('opacity', adim >= 1 ? '1' : '0');
        // D sayacı
        var dDeger = adim === 2 ? ver.d_mb * Math.min(1, saatT / T) : ver.d_mb;
        o.dYazi.textContent = fd > 0 || adim > 2 ? 'D = ' + fmt(dDeger, 2) + ' MB' : '';
        o.dYazi.setAttribute('opacity', (fd > 0 || adim > 2) ? '1' : '0');
        // B formülü
        var bDeger = 8 * ver.d_mb / ver.t_s;
        var metin = '', bg = 0;
        if (adim >= 3) {
          var a1 = alt(fb, 0, 0.3), a2 = alt(fb, 0.3, 0.9);
          if (adim > 3) { a1 = 1; a2 = 1; }
          bg = 1;
          if (a1 < 1 || a2 <= 0) { metin = 'B = 8 × D / T'; }
          else { metin = 'B = 8 × ' + fmt(ver.d_mb, 2) + ' / ' + fmt(ver.t_s, 2) + ' = ' + fmt(bDeger * yumusat(a2), 2) + ' Mbit/s'; }
        }
        o.bYazi.textContent = metin;
        o.bYazi.setAttribute('opacity', bg ? '1' : '0');
        o.bKutu.setAttribute('opacity', bg ? '1' : '0');
        o.bKutu.setAttribute('width', 560);
      });
    }
    function lCiz(p) {
      var pp = yumusat(alt(p, 0.08, 0.8));
      ['ucta', 'merkezi'].forEach(function (m) {
        var o = lerg[m], L = o.ver.l_ortanca_s;
        var logHedef = log10(L), logBas = log10(LMIN);
        var x = XL(Math.pow(10, logBas + (logHedef - logBas) * pp));
        var xs = x;
        o.iz.setAttribute('x2', xs);
        o.son.setAttribute('cx', xs);
        o.sonYazi.setAttribute('x', m === 'ucta' ? xs + 4 : xs);
        o.sonYazi.setAttribute('opacity', pp >= 1 ? '1' : '0');
        var gecen = Math.pow(10, logBas + (logHedef - logBas) * pp);
        o.geciYazi.textContent = pp >= 1 ? '' : 'geçen süre: ' + fmt(gecen, gecen < 1 ? 3 : 2) + ' s';
        o.geciYazi.removeAttribute('display');
        o.geciYazi.setAttribute('opacity', (pp > 0 && pp < 1) ? '1' : '0');
        o.lYazi.textContent = 'L ortanca = ' + fmt(L, 2) + ' s';
        o.lYazi.setAttribute('x', m === 'ucta' ? Math.max(xs + 4, LL0 + 140) : xs);
        o.lYazi.setAttribute('opacity', pp >= 1 ? String(yumusat(alt(p, 0.8, 0.95))) : '0');
      });
      var fark = SF.iyilesme.l_ortanca_fark_s;
      var a = yumusat(alt(p, 0.9, 1));
      lKar.textContent = 'Bu koşularda merkezi eksi uçta: ' + fmt(fark, 2) + ' s';
      lKar.setAttribute('opacity', String(a));
    }
    function rCiz(p) {
      VAKA.forEach(function (v, i) {
        var a = yumusat(alt(p, i * 0.1, i * 0.1 + 0.12));
        vakaG[i].setAttribute('opacity', String(a));
        vakaG[i].setAttribute('transform', 'translate(0 ' + ((1 - a) * 10) + ')');
      });
      var sa = alt(p, 0.5, 0.62);
      rSag.setAttribute('opacity', String(yumusat(sa)));
      var s = yumusat(alt(p, 0.62, 0.92));
      ['ucta', 'merkezi'].forEach(function (m) {
        var o = rBlok[m], v = o.ver;
        var tp = Math.round(v.tp * s), fp = Math.round(v.fp * s), fn = Math.round(v.fn * s);
        o.n.textContent = 'N = ' + v.n + ' hedef';
        o.tp.textContent = 'TP = ' + tp + '    FN = ' + fn;
        o.fp.textContent = 'FP = ' + fp;
        var r = s >= 1 ? 100 * v.tp / v.n : 100 * tp / v.n;
        o.r.textContent = 'R = ' + fmt(r, 2) + ' %';
        o.r.setAttribute('opacity', s > 0 ? '1' : '0');
      });
    }
    // R'nin altına formül satırı
    tr(gR, 640, 350, 'soluk kucuk', 'R = 100 × TP / N');
    tr(gR, 12, 366, 'soluk kucuk', 'Daire insan, kare enkaz. İçi boş işaret gerçek hedef, dolu işaret eşleşen rapor, çarpılı işaret eşleşmeyen rapordur.');

    function ciz(adim, p) {
      var sah = STEPS[adim].sahne;
      gP.setAttribute('display', sah === 'p' ? 'inline' : 'none');
      gL.setAttribute('display', sah === 'l' ? 'inline' : 'none');
      gR.setAttribute('display', sah === 'r' ? 'inline' : 'none');
      if (sah === 'p') { pencereCiz(adim, p); } else if (sah === 'l') { lCiz(p); } else { rCiz(p); }
    }

    /* ---------- Oynatıcı ---------- */
    var tekAdimZamani = null, mod = 'tum', adim = 0, gecen = 0, oynuyor = false, son = null, raf = 0, baslatildi = false;

    function butonlar() {
      bOyn.textContent = oynuyor ? 'Duraklat' : (bitti() ? 'Yeniden oynat' : 'Oynat');
      bOyn.setAttribute('aria-label', oynuyor ? 'Animasyonu duraklat' : 'Animasyonu oynat');
      var tek = mod !== 'tum';
      bGeri.disabled = tek || adim === 0; bIleri.disabled = tek || adim === STEPS.length - 1;
      chipD.forEach(function (d) { d.setAttribute('aria-pressed', String(d.getAttribute('data-deger')) === String(mod) ? 'true' : 'false'); });
    }
    function bitti() { return gecen >= STEPS[adim].sure && (mod !== 'tum' || adim === STEPS.length - 1); }
    function baslikYaz() {
      acB.textContent = (mod === 'tum' ? 'Adım ' + (adim + 1) + '/' + STEPS.length + ': ' : '') + STEPS[adim].ad;
      acM.textContent = aciklama(adim).join(' ');
      sayi.textContent = mod === 'tum' ? (adim + 1) + ' / ' + STEPS.length : STEPS[adim].chip;
    }
    function goster() {
      var s = STEPS[adim], p = kisit(gecen / s.sure, 0, 1);
      ciz(adim, azHareket && !oynuyor ? 1 : p);
      var toplam = mod === 'tum' ? (adim + p) / STEPS.length : p;
      ilerlemeIc.style.width = (toplam * 100) + '%';
    }
    function dongu(t) {
      if (!oynuyor) { return; }
      if (son === null) { son = t; }
      gecen += t - son; son = t;
      var s = STEPS[adim];
      if (gecen >= s.sure + BEKLE) {
        if (mod === 'tum' && adim < STEPS.length - 1) { adim++; gecen = 0; baslikYaz(); }
        else { gecen = s.sure; oynuyor = false; goster(); butonlar(); return; }
        butonlar();
      }
      goster();
      raf = requestAnimationFrame(dongu);
    }
    function oynat() {
      if (bitti() || (mod === 'tum' && adim === STEPS.length - 1 && gecen >= STEPS[adim].sure)) {
        if (mod === 'tum') { adim = 0; baslikYaz(); }
        gecen = 0;
      } else if (gecen >= STEPS[adim].sure && mod !== 'tum') { gecen = 0; }
      else if (gecen >= STEPS[adim].sure && mod === 'tum' && adim < STEPS.length - 1) { adim++; gecen = 0; baslikYaz(); }
      oynuyor = true; son = null; butonlar();
      if (azHareket) { azAdim(); } else { cancelAnimationFrame(raf); raf = requestAnimationFrame(dongu); }
    }
    // Azaltılmış hareket: adımlar tek tek, son durumlarıyla gösterilir.
    function azAdim() {
      gecen = STEPS[adim].sure; goster();
      clearTimeout(tekAdimZamani);
      tekAdimZamani = setTimeout(function () {
        if (!oynuyor) { return; }
        if (mod === 'tum' && adim < STEPS.length - 1) { adim++; gecen = STEPS[adim].sure; baslikYaz(); butonlar(); azAdim(); }
        else { oynuyor = false; butonlar(); }
      }, 4200);
    }
    function duraklat() { oynuyor = false; cancelAnimationFrame(raf); clearTimeout(tekAdimZamani); butonlar(); goster(); }
    function adimaGit(i) {
      duraklat();
      adim = kisit(i, 0, STEPS.length - 1); gecen = STEPS[adim].sure;
      baslikYaz(); goster(); butonlar();
    }
    function modSec(deger) {
      duraklat();
      mod = deger;
      if (deger === 'tum') { adim = 0; gecen = 0; }
      else { adim = deger; gecen = 0; }
      baslikYaz(); goster(); butonlar();
      if (!azHareket) { oynat(); } else { gecen = STEPS[adim].sure; goster(); butonlar(); }
    }
    bOyn.addEventListener('click', function () { if (oynuyor) { duraklat(); } else { oynat(); } });
    bGeri.addEventListener('click', function () { adimaGit(adim - 1); });
    bIleri.addEventListener('click', function () { adimaGit(adim + 1); });
    bBasa.addEventListener('click', function () {
      duraklat();
      if (mod === 'tum') { adim = 0; }
      gecen = 0; baslikYaz(); goster(); butonlar();
    });
    sar.addEventListener('keydown', function (e) {
      if (e.target !== sar) { return; }
      if (e.key === 'ArrowRight' && !bIleri.disabled) { e.preventDefault(); adimaGit(adim + 1); }
      else if (e.key === 'ArrowLeft' && !bGeri.disabled) { e.preventDefault(); adimaGit(adim - 1); }
      else if (e.key === ' ' || e.key === 'Enter') { e.preventDefault(); if (oynuyor) { duraklat(); } else { oynat(); } }
    });

    // İlk durum: pencere adımı hazır, görününce otomatik oynar (azaltılmış harekette oynamaz).
    baslikYaz(); gecen = 0; goster(); butonlar();
    if (!azHareket && 'IntersectionObserver' in window) {
      var gz = new IntersectionObserver(function (k) {
        if (k[0].isIntersecting && !baslatildi) { baslatildi = true; gz.disconnect(); oynat(); }
      }, { threshold: 0.45 });
      gz.observe(sar);
    } else if (azHareket) { gecen = STEPS[0].sure; goster(); }

    // Erişilebilir tablo
    var det = h('details', 'g-tablo-yer', kutu); det.hidden = false; det.style.marginTop = '0.9rem';
    var sm = h('summary', null, det, 'Örnek koşunun sayılarını tablo olarak göster'); sm.style.cursor = 'pointer';
    var tsar = h('div', 'tablo-sar', det); tsar.style.marginTop = '0.7rem'; tsar.style.maxHeight = 'none';
    var tb = h('table', null, tsar);
    h('caption', null, tb, SAHNE + ' sahnesinin uçta ve merkezi koşuları (veri/kosu.json)');
    var th = h('thead', null, tb), thr = h('tr', null, th);
    ['Ölçüt', 'Uçta', 'Merkezi'].forEach(function (a, i) { var c = h('th', i ? 'sayi' : null, thr, a); c.setAttribute('scope', 'col'); });
    var gv = h('tbody', null, tb);
    [['T, toplam görev süresi (s)', 't_s', 2], ['D, toplam ağ veri yükü (MB)', 'd_mb', 2], ['B, ortalama ağ trafik hızı (Mbit/s)', 'b_mbit_s', 2], ['L, tepki süresi, ortanca (s)', 'l_ortanca_s', 2],
      ['N, hedef sayısı', 'n', 0], ['TP', 'tp', 0], ['FP', 'fp', 0], ['FN', 'fn', 0], ['R, hedef tespit oranı (%)', 'r_yuzde', 2]].forEach(function (s) {
      var r = h('tr', null, gv);
      var c0 = h('th', null, r, s[0]); c0.setAttribute('scope', 'row'); c0.style.background = 'transparent';
      h('td', 'sayi', r, fmt(U[s[1]], s[2])); h('td', 'sayi', r, fmt(M[s[1]], s[2]));
    });
    kok.setAttribute('data-hazir', '1');
  }
})();
