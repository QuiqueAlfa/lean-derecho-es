/* Alternativa B3 · Derecho español en Lean
 * Parte de B2 (portada editorial estable con el libro, Datos, Proyecto y vista del
 * Explorador en el mismo HTML) y reorganiza el Explorador en cuatro franjas de ancho completo:
 *  1. Filtros: barra horizontal con «Cambiar norma», «Cambiar artículo» y la búsqueda directa
 *     (#buscador, solo el campo), la línea de resumen de la consulta y, debajo y a todo el
 *     ancho, el único panel desplegable del buscador (#panelBusqueda).
 *  2. Dos gráficas a la vez (por tipo de norma, en citas; por frecuencia, en normas) que
 *     filtran la misma lista con un único filtro activo.
 *  3. Lista de citas a todo el ancho, con filtro de texto propio y 10 normas por página.
 *  4. Pie común a las dos vistas y acceso fijo al método en el borde inferior del explorador.
 * Contrato con el buscador (buscador-b3.js): BuscadorBOE.montar({ contenedor, panel,
 * atajosInternos: false, norma, articulo, seleccionar }), explorarNormas(), explorarArticulos(),
 * actualizar(), enfocar(), cerrar() y el evento 'buscador:estado' desde #buscador. */
(function () {
  'use strict';

  const $ = id => document.getElementById(id);
  const ink = '#19383b', teal = '#116355', red = '#a23f32', ochre = '#a06821', blue = '#345e76', paper = '#f7f3e8';
  const colors = [teal, ochre, blue, red];
  const site = 'https://www.boe.es/buscar/act.php?id=';
  const reduce = matchMedia('(prefers-reduced-motion: reduce)');
  const inicio = {
    norma: 'BOE-A-2015-10565',
    articulo: 'a14',
    obj: {
      norma: { id: 'BOE-A-2015-10565', corto: 'Ley 39/2015', rango: 'Ley' },
      articulo: { id: 'a14', numero: '14', titulo: 'Derecho y obligación de relacionarse electrónicamente con las Administraciones Públicas' }
    }
  };
  const freqLabels = ['1 cita', '2 citas', '3 o 4 citas', '5 o más citas'];

  const clamp = x => Math.min(1, Math.max(0, x));
  const smooth = x => clamp(x) ** 2 * (3 - 2 * clamp(x));
  const mix = (a, b, t) => a + (b - a) * t;
  const { sin, cos, PI } = Math;
  const fmt = n => String(n).replace(/\B(?=(\d{3})+(?!\d))/g, '.');
  const pct = (a, b) => (b ? +(100 * a / b).toFixed(1) : 0).toLocaleString('es-ES');
  const pctLabel = (a, b) => (a > 0 && b > 0 && (100 * a / b) < 0.05) ? '< 0,1 %' : pct(a, b) + ' %';
  const elPct = (a, b) => { const l = pctLabel(a, b); return l[0] === '<' ? 'menos del 0,1 %' : 'el ' + l; };
  const count = (n, one, many) => fmt(n) + ' ' + (n === 1 ? one : many);
  const norm = s => String(s || '').normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase();
  const normShort = n => n ? (n.corto || n.titulo || n.id || '') : '';
  const isDisp = a => !!a && (/^disposici/i.test(a.numero || '') || /^disposicion/.test(a.clase || ''));
  const lower1 = s => s ? s.charAt(0).toLowerCase() + s.slice(1) : '';
  const cap1 = s => s ? s.charAt(0).toUpperCase() + s.slice(1) : '';
  const artShort = a => !a ? '' : !a.numero ? (a.designacion || a.titulo || 'Precepto') : isDisp(a) || /^art/i.test(a.numero) ? a.numero : 'Art. ' + a.numero;
  const artName = a => !a ? '' : !a.numero ? (a.designacion || a.titulo || 'este precepto') : isDisp(a) || /^art/i.test(a.numero) ? lower1(a.numero) : 'artículo ' + a.numero;
  const artThe = a => !a || !a.numero ? 'este precepto' : (isDisp(a) ? 'la ' : 'el ') + artName(a);
  const artOf = a => !a || !a.numero ? 'de este precepto' : (isDisp(a) ? 'de la ' : 'del ') + artName(a);
  const boeUrl = (u, n, b) => typeof u === 'string' && /^https:\/\/www\.boe\.es\//.test(u)
    ? u
    : site + encodeURIComponent(n) + (b ? '#' + encodeURIComponent(b) : '');
  const ownWord = n => /^ley\b/i.test((n && (n.rango || n.corto || n.titulo)) || '') ? 'ley' : 'norma';
  const same = (t, u) => !!t && !!u && t.norma === u.norma && t.articulo === u.articulo;
  /* Artículo determinado ante el nombre corto de la norma: «la Ley 39/2015», «el Real
   * Decreto 203/2021». Si la primera palabra no es un rango conocido, va sin artículo. */
  const FEM = /^(ley|orden|resoluci[oó]n|constituci[oó]n|circular|instrucci[oó]n|decisi[oó]n|declaraci[oó]n|carta|correcci[oó]n)\b/i;
  const MASC = /^(real|decreto|acuerdo|instrumento|reglamento|convenio|canje|tratado|c[oó]digo|estatuto|texto|protocolo|memorando|auto)\b/i;
  const laNorma = n => { const s = normShort(n); return (FEM.test(s) ? 'la ' : MASC.test(s) ? 'el ' : '') + s; };
  const deNorma = n => { const s = laNorma(n); return /^el /.test(s) ? 'del ' + s.slice(3) : 'de ' + s; };
  const pron = a => isDisp(a) ? 'la' : 'lo';
  const propioBloque = a => isDisp(a) ? 'la propia disposición' : 'el propio artículo';
  const excluidas = (pb, a) => pb ? ' No se cuenta' + (pb === 1 ? ' 1 cita hecha' : 'n ' + fmt(pb) + ' citas hechas') + ' desde ' + propioBloque(a) + '.' : '';
  /* Extracto fiel: el índice guarda ventanas cortas que empiezan en la mención y a menudo
   * acaban en mitad de palabra («…de la Constitu»). Si el texto no termina en punto final
   * o cierre se marca el recorte sin tocar las letras ni la puntuación de la fuente. Una
   * última palabra larga queda con «…» pegado («Constitu…», puede estar incompleta). Una
   * de hasta tres letras («d», «de») se retira y «…» va separado. Nunca se completa texto. */
  function extracto(t) {
    let s = String(t || '').replace(/\s+/g, ' ').trim();
    if (!s) return null;
    let fin = '';
    if (!/[.;:,)»"”\]!?]$/.test(s)) {
      const corte = s.lastIndexOf(' ');
      if (corte > 0 && s.length - corte - 1 <= 3) {
        s = s.slice(0, corte).trimEnd();
        fin = 'omitido';
      } else fin = 'cortado';
    } else if (/[,;:]$/.test(s)) {
      fin = 'omitido';
    }
    return { texto: s, fin };
  }

  function el(tag, cls, text) {
    const e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text != null) e.textContent = text;
    return e;
  }

  const RANGOS = [
    ['real decreto legislativo', 'real decreto legislativo', 'reales decretos legislativos', 'RD legislativos'],
    ['real decreto-ley', 'real decreto-ley', 'reales decretos-leyes', 'R. decretos-leyes'],
    ['real decreto ley', 'real decreto-ley', 'reales decretos-leyes', 'R. decretos-leyes'],
    ['real decreto', 'real decreto', 'reales decretos', 'Reales decretos'],
    ['decreto legislativo', 'decreto legislativo', 'decretos legislativos', 'D. legislativos'],
    ['decreto-ley', 'decreto-ley', 'decretos-leyes', 'Decretos-leyes'],
    ['decreto ley', 'decreto-ley', 'decretos-leyes', 'Decretos-leyes'],
    ['decreto', 'decreto', 'decretos', 'Decretos'],
    ['ley organica', 'ley orgánica', 'leyes orgánicas', 'Leyes orgánicas'],
    ['ley', 'ley', 'leyes', 'Leyes'],
    ['orden', 'orden', 'órdenes', 'Órdenes'],
    ['resolucion', 'resolución', 'resoluciones', 'Resoluciones'],
    ['instruccion', 'instrucción', 'instrucciones', 'Instrucciones'],
    ['circular', 'circular', 'circulares', 'Circulares'],
    ['acuerdo internacional', 'acuerdo internacional', 'acuerdos internacionales', 'Acuerdos int.'],
    ['acuerdo', 'acuerdo', 'acuerdos', 'Acuerdos'],
    ['reglamento', 'reglamento', 'reglamentos', 'Reglamentos'],
    ['constitucion', 'constitución', 'constitución', 'Constitución'],
    ['instrumento', 'instrumento', 'instrumentos', 'Instrumentos'],
    ['tratado', 'tratado', 'tratados', 'Tratados'],
    ['convenio', 'convenio', 'convenios', 'Convenios']
  ];

  function rangoDe(n) {
    const key = k => RANGOS.find(([r]) => k === r || k.startsWith(r + ' ') || k.startsWith(r + ','));
    const r = norm(n && n.rango).replace(/\s+/g, ' ').trim();
    const hit = (r && key(r)) || key(norm(n && n.titulo).replace(/\s+/g, ' ').trim());
    if (hit) {
      const [k, one, many, short] = hit;
      return {
        key: k === 'real decreto ley' ? 'real decreto-ley' : k === 'decreto ley' ? 'decreto-ley' : k,
        one, many, label: cap1(many), short
      };
    }
    if (r) {
      const t = String(n.rango).trim();
      return { key: r, one: t.toLowerCase(), many: t.toLowerCase(), label: t, short: t };
    }
    return { key: '?', other: true };
  }

  /* ================================================================== *
   * 1. ILUSTRACIÓN EDITORIAL ESTABLE DE PORTADA (Art. 14 · Ley 39/2015)
   *    Nunca cambia con las consultas del explorador.
   * ================================================================== */
  function initHeroBook() {
    const canvas = $('heroCanvas');
    const nodes = $('heroNodes');
    const caption = $('heroCaption');
    if (!canvas || !nodes || !caption) return;
    const c = canvas.getContext('2d');
    const positions = [[84, 186], [236, 99], [406, 99], [556, 186]];
    const heroGroups = [
      { k: 0, label: 'Reales decretos', n: 192, count: 110, msg: '110 reales decretos reúnen el 67,4 % de las citas.', aria: '192 citas de 110 reales decretos, el 67,4 % del total' },
      { k: 1, label: 'Órdenes', n: 85, count: 55, msg: '55 órdenes reúnen el 29,8 % de las citas.', aria: '85 citas de 55 órdenes, el 29,8 % del total' },
      { k: 2, label: 'Otras normas', n: 6, count: 5, msg: '5 normas de otros rangos reúnen el 2,1 % de las citas.', aria: '6 citas de 5 normas de otros rangos, el 2,1 % del total' },
      { k: 3, label: 'Propia ley', n: 2, count: 1, msg: '2 citas proceden de la propia Ley 39/2015.', aria: '2 citas de la propia Ley 39/2015, el 0,7 % del total' }
    ];
    const defaultCaption = '110 reales decretos reúnen el 67,4 % de las citas.';
    let hover = -1, progress = 1, anim = 0, hitAreas = [];

    const cubic = (x, a, b, y, t) => x * (1 - t) ** 3 + 3 * a * t * (1 - t) ** 2 + 3 * b * t * t * (1 - t) + y * t ** 3;
    function stroke(color, w) { c.strokeStyle = color; c.lineWidth = w; c.lineCap = 'round'; c.lineJoin = 'round'; c.stroke(); }
    function dot(x, y, r, col) { if (r <= 0) return; c.beginPath(); c.arc(x, y, r, 0, PI * 2); c.fillStyle = col; c.fill(); }
    function path(pts, col, width, fill) {
      c.beginPath(); c.moveTo(...pts[0]);
      for (const p of pts.slice(1)) {
        if (p.length === 6) c.bezierCurveTo(...p);
        else if (p.length === 4) c.quadraticCurveTo(...p);
        else c.lineTo(...p);
      }
      if (fill) { c.fillStyle = fill; c.fill(); }
      if (width) stroke(col, width);
    }

    function drawBook() {
      c.save(); c.translate(320, 352);
      path([[-184, 46], [-58, 36, 64, 37, 186, 46], [9, 73], [-184, 46]], null, 0, '#1c322e18');
      for (const s of [-1, 1]) {
        c.save(); c.scale(s, 1);
        const sheet = (d, col, fill, w) => path(
          [[0, -7 + d], [43, -40 + d, 108, -30 + d, 146 + d, -33 + d], [174 + d, 39 + d * .73], [96, 36 + d * .75, 58, 27 + d, 0, 59 + d * .65], [0, -7 + d]],
          col, w, fill
        );
        sheet(13, ink, teal, 2.4);
        sheet(10, ink, '#e5c688', 1.8);
        for (let i = 4; i >= 0; i--) sheet(i * 1.95, ink, i ? '#f1e7cf' : paper, i === 0 ? 2.45 : 1.04);
        path([[0, -6], [5, -7, 11, -11, 19, -14], [17, 28, 12, 43, 0, 59]], null, 0, '#1a62512a');
        for (let j = 0; j < 9; j++) {
          const yy = 5 + j * 5.4, len = [.44, .94, .85, .58, .98, .93, .97, .72, .83][j];
          if (s > 0 && j <= 3) continue;
          c.beginPath();
          for (let i = 0; i < 60; i++) {
            const u = i / 59 * len, x = 17 + (121 + j * 1.79) * u, y = yy - 22 * (1 - (1 - u) ** 3) + sin(9 * u + 3 * s + j) * .58;
            if (i === 0) c.moveTo(x, y); else c.lineTo(x, y);
          }
          stroke(s < 0 && j === 0 ? ink : teal, j === 0 ? 2.8 : 1.15);
        }
        if (s > 0) {
          c.save(); c.translate(77, -1); c.rotate(-.128);
          c.fillStyle = ink; c.font = 'italic 22px Georgia, serif'; c.textAlign = 'center';
          c.fillText('Art. 14', 0, 7, 118);
          c.restore();
          path([[108, -31], [125, -32], [143, 18], [131, 12], [125, 20], [108, -31]], red, 1.3, red);
        }
        c.restore();
      }
      path([[-12, 60], [-4, 70, 6, 70, 12, 60]], ink, 2.3);
      path([[0, -5], [0, 60]], ink, 1.8);
      c.restore();
    }

    function paint(time = 0) {
      c.setTransform(canvas.width / 640, 0, 0, canvas.height / 454, 0, 0);
      c.clearRect(0, 0, 640, 454);
      hitAreas = [];
      heroGroups.forEach((g, k) => {
        const n = g.n;
        const [x, y] = positions[k], sign = k < 2 ? -1 : 1, outer = k === 0 || k === 3, col = colors[k];
        const chosen = k === hover, dim = hover !== -1 && !chosen;
        const amp = outer ? 1 : .66, span = Math.min(97, 17 + 5 * Math.sqrt(n)), end = [217, 276, 361, 425][k];
        c.save(); c.globalAlpha = dim ? .2 : 1;
        for (let i = 0; i < n; i++) {
          const j = n === 1 ? 0 : i / (n - 1) - .5, delta = sin(i * 79 + k * 6), m = Math.sqrt(n);
          const p = smooth((progress - .2 * k / 4 - .17 * (delta + 1) / 2) / .66);
          if (!p) continue;
          const sx = x + j * span, sy = y + 13 * j * j + 2.7 * sin(i * 7.3);
          const ex = end + j * Math.min(54, span * .72), ey = (outer ? 328 : 340);
          const a = sx + sign * (outer ? 17 : 8) + j * span * .4, ay = sy + (outer ? 90 : 154) + 18 * delta;
          const b = ex + sign * (outer ? 30 : 6) + j * (47 + amp * m * 2) + 7 * cos(i * 4), by = ey - (outer ? 62 : 103) + delta * 9;
          const px = t => cubic(sx, a, b, ex, t), py = t => cubic(sy, ay, by, ey, t);
          if (i === 0 || i === n - 1 || i % Math.max(1, Math.floor(n / 5)) === 0) {
            for (let s = 0; s <= 14; s++) { const v = p * s / 14; hitAreas.push([k, px(v), py(v)]); }
          }
          c.save(); c.globalAlpha *= n > 30 ? .35 + (i % 7 === 0 ? .34 : .035) : .89;
          if (p > .998) path([[sx, sy], [a, ay, b, by, ex, ey]], col, n > 30 ? .78 : n > 8 ? 1.2 : 1.85);
          else {
            const v = 1 - p;
            path([[sx, sy], [mix(sx, a, p), mix(sy, ay, p), v * v * sx + 2 * v * p * a + p * p * b, v * v * sy + 2 * v * p * ay + p * p * by, px(p), py(p)]], col, n > 30 ? .8 : 1.7);
          }
          c.restore();
          if (n < 11 || i % Math.max(1, Math.floor(n / 18)) === 0) dot(sx, sy, 1.9, col);
          if (n < 6 || i % Math.ceil(n / 5) === 0) {
            const u = (time * .00024 + i * .618 + k * .23 + .3) % 1;
            dot(px(p * u), py(p * u), chosen ? 3.5 : 2.55, col);
          }
        }
        if (chosen) path([[x - 25, y - 9], [x - 8, y - 13, x + 16, y - 10, x + 26, y - 11]], col, 2);
        c.restore();
      });
      drawBook();
    }

    function run(rebuild = false) {
      cancelAnimationFrame(anim);
      const start = performance.now(), animated = !reduce.matches;
      function frame(now) {
        const u = (now - start) / 650;
        progress = rebuild && animated ? clamp((now - start) / 660) : 1;
        paint(now);
        if (animated && (u < 2.4 || hover >= 0)) anim = requestAnimationFrame(frame);
      }
      frame(start);
    }

    function setHover(k) {
      hover = k;
      caption.textContent = k >= 0 ? heroGroups[k].msg : defaultCaption;
      nodes.querySelectorAll('.heroBranch').forEach(b => b.classList.toggle('dim', k >= 0 && +b.dataset.k !== k));
      if (progress >= 1) run(); else paint(performance.now());
    }

    nodes.replaceChildren();
    heroGroups.forEach(g => {
      const b = el('button', 'heroBranch');
      b.type = 'button';
      b.style.setProperty('--hue', colors[g.k]);
      b.style.left = positions[g.k][0] / 6.4 + '%';
      b.style.bottom = (100 - (positions[g.k][1] - 14) / 4.54) + '%';
      b.dataset.k = g.k;
      b.append(el('strong', null, fmt(g.n)), el('span', null, g.label));
      b.setAttribute('aria-label', g.aria);
      b.onpointerenter = e => { if (e.pointerType !== 'touch') setHover(g.k); };
      b.onpointerleave = () => setHover(-1);
      b.onfocus = () => setHover(g.k);
      b.onblur = () => setHover(-1);
      b.onclick = () => setHover(hover === g.k ? -1 : g.k);
      nodes.append(b);
    });

    canvas.onpointermove = e => {
      if (e.pointerType === 'touch') return;
      const b = canvas.getBoundingClientRect();
      const x = (e.clientX - b.left) * 640 / b.width, y = (e.clientY - b.top) * 454 / b.height;
      let res = -1, dist = Math.max(16, 12 * 640 / b.width) ** 2;
      for (const [k, ax, ay] of hitAreas) {
        const d = (x - ax) ** 2 + (y - ay) ** 2;
        if (d < dist) { dist = d; res = k; }
      }
      if (res !== hover) setHover(res);
    };
    canvas.onpointerleave = () => { if (hover >= 0) setHover(-1); };

    caption.textContent = defaultCaption;
    run(true);
  }

  /* ================================================================== *
   * 1b. RADIOGRAFÍA DE LAS 296.854 REFERENCIAS (PORTADA)
   * ================================================================== */
  function initCorpusInsights() {
    const wrap = $('distBarsWrap'), barL = $('distBarLeft'), barR = $('distBarRight');
    const legend = $('distLegend'), read = $('distRead');
    if (!wrap || !barL || !barR || !legend || !read) return;

    const LEFT = [
      { id: 'valid', label: 'A preceptos vigentes', n: 157960, txt: '157.960', color: '#116253',
        lead: '157.960 citas a preceptos vigentes',
        rest: ' (92,2 % de las resueltas · 53,2 % del total): conectan un precepto vigente con otro precepto vigente y son las que consulta el Explorador.' },
      { id: 'inact', label: 'A normas o preceptos no vigentes', n: 12857, txt: '12.857', color: '#a06821',
        lead: '12.857 citas a normas o preceptos no vigentes',
        rest: ' (7,5 % de las resueltas · 4,3 % del total): en 2.099 de las 6.865 normas vigentes (30,6 %), hacia normas derogadas, anuladas o con vigencia agotada, o preceptos derogados. Pulsa para explorarlas.',
        cat: 'inactivas' },
      { id: 'dang', label: 'Sin precepto localizado (candidatos)', n: 506, txt: '506', color: '#a23f32',
        lead: '506 citas sin precepto localizado (candidatos)',
        rest: ' (0,3 % de las resueltas · 0,17 % del total): la designación citada no aparece en los preceptos reconocidos de la norma destino. Mezcla falsos positivos y erratas reales del BOE. Pulsa para revisarlas.',
        cat: 'dangling' }
    ];
    const RIGHT = [
      { id: 'outin', label: 'Desde normas no vigentes', n: 48743, txt: '48.743', color: '#c4c7b4',
        lead: '48.743 citas emitidas desde normas no vigentes',
        rest: ' (16,4 % del total): proceden de las 2.013 normas derogadas, anuladas o con vigencia agotada y se contabilizan aparte para no inflar avisos.' },
      { id: 'amb', label: 'Ambiguas (abstención)', n: 45151, txt: '45.151', color: '#9eb6ac',
        lead: '45.151 citas ambiguas sin resolución automática',
        rest: ' (15,2 % del total): expresiones como «el artículo anterior» o citas en texto entrecomillado donde el extractor se abstiene para evitar atribuciones erróneas.' },
      { id: 'ext', label: 'Fuera del corpus estatal (UE / CC. AA.)', n: 31637, txt: '31.637', color: '#b7c7be',
        lead: '31.637 citas fuera del corpus estatal consolidado',
        rest: ' (10,7 % del total): apuntan a Derecho de la Unión Europea, normativa autonómica o textos históricos no consolidados en el BOE.' }
    ];
    const ALL = [...LEFT, ...RIGHT];

    function setHover(id) {
      wrap.classList.toggle('hovering', !!id);
      wrap.querySelectorAll('.distSeg').forEach(s => s.classList.toggle('hot', s.dataset.id === id));
      legend.querySelectorAll('button').forEach(b => b.classList.toggle('hot', b.dataset.id === id));
      const d = ALL.find(x => x.id === id) || LEFT[0];
      const sp = el('span');
      sp.append(el('strong', null, d.lead), d.rest);
      read.replaceChildren(sp);
    }

    function addGroup(items, target, total) {
      for (const d of items) {
        const seg = el('button', 'distSeg');
        seg.type = 'button';
        seg.dataset.id = d.id;
        seg.style.flex = String(Math.max(d.n / total, 0.025));
        seg.style.background = d.color;
        seg.setAttribute('aria-label', d.label + ': ' + d.txt);
        seg.onmouseenter = seg.onfocus = () => setHover(d.id);
        seg.onmouseleave = seg.onblur = () => setHover(null);
        seg.onclick = () => { if (d.cat) entrarHallazgos({ cat: d.cat, push: true }); else setHover(d.id); };
        target.append(seg);

        const leg = el('button');
        leg.type = 'button';
        leg.dataset.id = d.id;
        const sw = el('span', 'distSwatch');
        sw.style.background = d.color;
        leg.append(sw, d.label + ' ', el('b', null, d.txt));
        leg.onmouseenter = leg.onfocus = () => setHover(d.id);
        leg.onmouseleave = leg.onblur = () => setHover(null);
        leg.onclick = seg.onclick;
        legend.append(leg);
      }
    }
    addGroup(LEFT, barL, 171323);
    addGroup(RIGHT, barR, 125531);
  }

  /* ================================================================== *
   * 2. ESTADO GLOBAL: VISTA EDITORIAL <-> VISTA EXPLORADOR + HISTORIAL
   * ================================================================== */
  let currentVista = 'editorial';
  let currentModo = 'citas'; // 'citas' | 'hallazgos'
  let savedEditorialScroll = 0;
  let lastSearch = location.search;
  let filtro = null, page = 0, pageSize = 10;
  const hover = { type: -1, freq: -1 };
  let gTipo = [], gFreq = [], sources = [];
  let view = null, pend = null, failed = null, ticket = 0, busyTimer = 0;
  let montado = false, corteTxt = '';
  let drawDataFn = null;

  // Estado del modo Hallazgos
  const H_CATS = ['inactivas', 'duplicados', 'dangling'];
  let hCat = 'inactivas', hFiltro = null, hPage = 0, hPageSize = 10;
  let hGroupsA = [], hGroupsB = [], hItems = [], hTicket = 0;
  const hCache = new Map();

  const shown = () => view && { norma: view.norma.id, articulo: view.articulo.id };
  const campo = () => document.getElementById('buscarNorma') || $('buscador');

  function urlForState(vista, consulta, hash, modo = 'citas', cat = 'inactivas') {
    const u = new URL(location.href);
    const p = u.searchParams;
    p.delete('vista');
    p.delete('norma');
    p.delete('articulo');
    p.delete('tipo');
    if (vista === 'explorador') {
      if (modo === 'hallazgos') {
        p.set('vista', 'hallazgos');
        if (H_CATS.includes(cat)) p.set('tipo', cat);
      } else if (consulta && !same(consulta, inicio)) {
        p.set('norma', consulta.norma);
        p.set('articulo', consulta.articulo);
      } else {
        p.set('vista', 'explorador');
      }
      u.hash = '';
    } else {
      u.hash = hash || '';
    }
    u.search = p.toString();
    return u.href;
  }

  function stateFromUrl() {
    const p = new URLSearchParams(location.search);
    if (p.get('vista') === 'hallazgos') {
      const t = (p.get('tipo') || 'inactivas').trim();
      return { vista: 'explorador', modo: 'hallazgos', cat: H_CATS.includes(t) ? t : 'inactivas', consulta: null };
    }
    if (p.has('norma') || p.has('articulo')) {
      return {
        vista: 'explorador',
        modo: 'citas',
        cat: 'inactivas',
        consulta: { norma: (p.get('norma') || '').trim(), articulo: (p.get('articulo') || '').trim() }
      };
    }
    if (p.get('vista') === 'explorador' || location.hash === '#explorador') {
      return { vista: 'explorador', modo: 'citas', cat: 'inactivas', consulta: inicio };
    }
    return { vista: 'editorial', modo: 'citas', cat: 'inactivas', consulta: null };
  }

  function pushUrl(vista, consulta, hash, modo = currentModo, cat = hCat) {
    const nextHref = urlForState(vista, consulta, hash, modo, cat);
    if (nextHref !== location.href) {
      try {
        history.pushState({ vista, modo, cat, consulta: consulta || null }, '', nextHref);
      } catch (e) { /* file:// fallback */ }
    }
    lastSearch = location.search;
  }

  function updateBackButtonLabel() {
    const btn = $('volverEditorial');
    if (!btn) return;
    btn.textContent = savedEditorialScroll > 420 ? '← Volver donde estabas' : '← Portada';
  }

  function applyExplorerMode(modo) {
    currentModo = modo === 'hallazgos' ? 'hallazgos' : 'citas';
    const isH = currentModo === 'hallazgos';
    $('resultado').hidden = isH;
    $('hallazgosPanel').hidden = !isH;
    $('modoCitas').setAttribute('aria-pressed', String(!isH));
    $('modoHallazgos').setAttribute('aria-pressed', String(isH));
    $('expTitle').textContent = isH ? 'Explorador · Hallazgos del BOE' : 'Explorador de citas';
    const mc = $('metodoCitas'), mh = $('metodoHallazgos');
    if (mc) mc.hidden = isH;
    if (mh) mh.hidden = !isH;
    const btn = $('metodoBtn');
    if (btn) {
      const svg = btn.querySelector('svg');
      btn.replaceChildren(svg, isH ? 'Cómo leer estos hallazgos' : 'Cómo se cuentan las citas');
    }
    const nota = document.querySelector('#metodoDock .metodoNota');
    if (nota) nota.textContent = isH ? 'Auditoría de 480 casos · BOE a 12 dic 2026' : 'Citas explícitas · BOE a 12 dic 2026';
    if (isH) {
      llamar('cerrar');
      buscando(false);
    }
    cerrarMetodo();
  }

  function entrarExplorador({ consulta = null, enfocarBuscador = false, push = true } = {}) {
    if (currentVista === 'editorial') {
      savedEditorialScroll = window.scrollY;
    }
    currentVista = 'explorador';
    $('vista-editorial').hidden = true;
    $('vista-explorador').hidden = false;
    applyExplorerMode('citas');
    updateBackButtonLabel();
    animateArcs();
    updateNavCurrent();
    window.scrollTo({ top: 0, behavior: 'instant' });

    const objetivo = consulta || shown() || pend || inicio;
    const debeCargar = !view || (consulta && !same(consulta, shown()));
    if (debeCargar) {
      load(objetivo, { push, where: 'search', anchor: null });
    } else if (push) {
      pushUrl('explorador', shown(), '', 'citas');
    }

    if (enfocarBuscador) {
      llamar('enfocar');
    } else {
      llamar('cerrar');
      $('expTitle').focus({ preventScroll: true });
    }
  }

  function entrarHallazgos({ cat = hCat, push = true } = {}) {
    if (currentVista === 'editorial') {
      savedEditorialScroll = window.scrollY;
    }
    currentVista = 'explorador';
    $('vista-editorial').hidden = true;
    $('vista-explorador').hidden = false;
    applyExplorerMode('hallazgos');
    updateBackButtonLabel();
    animateArcs();
    updateNavCurrent();
    window.scrollTo({ top: 0, behavior: 'instant' });
    loadHallazgos(H_CATS.includes(cat) ? cat : 'inactivas', { push });
    $('expTitle').focus({ preventScroll: true });
  }

  function salirExplorador({ destino = null, restaurarScroll = true, push = true } = {}) {
    llamar('cerrar');
    cerrarMetodo();
    currentVista = 'editorial';
    $('vista-explorador').hidden = true;
    $('vista-editorial').hidden = false;

    if (typeof drawDataFn === 'function') {
      requestAnimationFrame(() => drawDataFn());
    }

    if (destino && $(destino)) {
      if (push) pushUrl('editorial', null, '#' + destino);
      $(destino).scrollIntoView({ behavior: reduce.matches ? 'instant' : 'smooth', block: 'start' });
    } else {
      if (push) pushUrl('editorial', null, '');
      if (restaurarScroll) {
        window.scrollTo({ top: savedEditorialScroll, behavior: 'instant' });
      } else {
        window.scrollTo({ top: 0, behavior: reduce.matches ? 'instant' : 'smooth' });
      }
    }
    animateArcs();
    schedulePosition();
  }

  /* ================================================================== *
   * 3. EXPLORADOR AUTÓNOMO Y GRÁFICA EDITORIAL DE CONSULTA
   * ================================================================== */
  function say(text) {
    const a = $('announce');
    if (!a) return;
    a.textContent = '';
    setTimeout(() => { a.textContent = text; }, 60);
  }

  function flashResult() {
    const s = $('resultado');
    if (!s) return;
    s.classList.remove('fresh');
    void s.offsetWidth;
    s.classList.add('fresh');
  }

  function setBusy(on) {
    const exp = $('vista-explorador');
    exp.classList.toggle('busy', on);
    if (on) exp.setAttribute('aria-busy', 'true');
    else exp.removeAttribute('aria-busy');
  }

  function describe(t) {
    const o = t && t.obj;
    return o ? artThe(o.articulo) + ' ' + deNorma(o.norma) : 'esta consulta';
  }

  function errorInfo(err, t) {
    const legible = ['NORMA_NO_ENCONTRADA', 'ARTICULO_NO_ENCONTRADO', 'NORMA_NO_VIGENTE', 'ARTICULO_NO_VIGENTE', 'DESIGNACION_AMBIGUA', 'ARGUMENTO_INVALIDO'];
    const codigo = err && err.name === 'IndiceError' && !err.reintentable && legible.includes(err.codigo) ? err.codigo : '';
    const det = (err && err.detalle) || null;
    const n = (det && det.norma) || (t && t.obj && t.obj.norma) || null;
    const a = (det && det.articulo) || (t && t.obj && t.obj.articulo) || null;
    const boeHref = n && n.id ? boeUrl((a && a.url) || n.url, n.id, a && a.id) : '';
    const soloVigentes = ' El explorador solo cuenta citas a artículos y disposiciones vigentes.';
    let text = '';
    if (codigo === 'DESIGNACION_AMBIGUA') {
      text = n && a
        ? cap1(laNorma(n)) + (isDisp(a)
          ? ' tiene varias disposiciones vigentes con el nombre «' + a.numero + '»'
          : ' tiene varios artículos vigentes con el número ' + (a.numero || '«' + artName(a) + '»')) +
          '. Las citas no indican a cuál se refieren, así que no se muestra recuento.'
        : 'Esta norma tiene varios preceptos vigentes con el mismo número. Las citas no indican a cuál se refieren, así que no se muestra recuento.';
    } else if (codigo === 'ARTICULO_NO_VIGENTE') {
      text = n && a ? cap1(artThe(a)) + ' ' + deNorma(n) + ' no está vigente' + corteTxt + '.' + soloVigentes : '';
    } else if (codigo === 'NORMA_NO_VIGENTE') {
      const est = n && n.estado ? String(n.estado).replace(/_/g, ' ') : '';
      text = n ? cap1(laNorma(n)) + ' no está vigente' + (est && est !== 'vigente' ? ' (' + est + ')' : '') + corteTxt + '.' + soloVigentes : '';
    } else if (codigo === 'ARTICULO_NO_ENCONTRADO') {
      const ref = (det && det.idBloque) || (t && t.articulo) || '';
      text = 'La referencia «' + ref + '» no corresponde a ningún artículo ni disposición ' + (n ? deNorma(n) : 'de la norma ' + ((det && det.idNorma) || t.norma)) + '.';
    } else if (codigo === 'NORMA_NO_ENCONTRADA') {
      text = 'No hay ninguna norma estatal consolidada con el identificador ' + ((det && det.idNorma) || t.norma) + '.';
    } else if (codigo === 'ARGUMENTO_INVALIDO') {
      text = 'El enlace no indica una norma y un artículo válidos.';
    }
    return { codigo, known: !!codigo, text: text || 'No se ha podido cargar ' + describe(t) + '.', boeHref };
  }

  function note(kind, t, msg, retryable = true, extra = null) {
    const box = $('loadSearch');
    const inline = $('resLoading');
    box.replaceChildren();
    box.hidden = true;
    box.classList.remove('alert');
    if (inline) { inline.replaceChildren(); inline.hidden = true; }
    lineaVisible();
    if (!kind) return;
    if (kind === 'loading') {
      if (inline) {
        inline.replaceChildren(el('span', 'spin'), 'Cargando ' + describe(t) + '…');
        inline.hidden = false;
      }
      lineaVisible();
      return;
    }
    box.hidden = false;
    box.classList.add('alert');
    const act = (label, go, cls = 'retry') => {
      const b = el('button', cls, label);
      b.type = 'button';
      b.onclick = go;
      return b;
    };
    box.replaceChildren(el('span', null, msg + ' '));
    const items = [];
    if (retryable || (!view && same(t, inicio))) {
      items.push(act('Reintentar', () => load(t, { push: t.push, where: 'search' })));
    } else {
      if (!view && !same(t, inicio)) {
        items.push(act('Ver ' + artThe(inicio.obj.articulo) + ' ' + deNorma(inicio.obj.norma), () => load(inicio, { push: true, where: 'search' }), 'retry'));
      }
      items.push(act('Buscar otro artículo', () => llamar('enfocar'), items.length ? 'retryAlt' : 'retry'));
      if (extra && extra.boeHref) {
        const a = el('a', 'retryAlt', 'Ver en el BOE ↗');
        a.href = extra.boeHref; a.target = '_blank'; a.rel = 'noopener';
        items.push(a);
      }
    }
    items.forEach((node, i) => { if (i) box.append(' · '); box.append(node); });
  }

  /* Las dos agrupaciones se calculan a la vez: cada norma que cita tiene su grupo por tipo
   * (kt, sobre citas) y su grupo por frecuencia (kf, sobre normas). Un único filtro activo
   * ({dim, k}) recorta la lista; elegir en una gráfica sustituye lo elegido en la otra. */
  const blank = () => [0, 1, 2, 3].map(k => ({ k, label: '', short: '', n: 0, count: 0, msg: '' }));
  const DIMS = {
    type: { rows: 'rowsTipo', insight: 'insightTipo', chart: 'chartTipo', nombre: 'tipo de norma' },
    freq: { rows: 'rowsFreq', insight: 'insightFreq', chart: 'chartFreq', nombre: 'frecuencia' }
  };
  const gruposDe = dim => dim === 'type' ? gTipo : gFreq;
  const grupoDe = (s, dim) => dim === 'type' ? s.kt : s.kf;
  const groupName = (dim, g) => dim === 'freq' ? 'Normas con ' + g.label : g.label;
  const esFiltro = (dim, k) => !!filtro && filtro.dim === dim && filtro.k === k;
  const valorFiltro = f => f ? f.dim + ':' + f.k : '';
  const freqHues = ['#41786f', '#166459', '#084a45', '#062e30'];

  function computeGroups() {
    gTipo = blank();
    gFreq = blank();
    sources = [];
    if (view) {
      const self = view.norma.id, bySource = new Map();
      for (const z of view.citas) {
        if (!bySource.has(z.norma.id)) bySource.set(z.norma.id, { id: z.norma.id, norma: z.norma, rows: [] });
        bySource.get(z.norma.id).rows.push({ block: z.bloque || '', title: z.titulo || '', fragment: z.texto || '', url: z.url || '' });
      }
      sources = [...bySource.values()].sort((a, b) => b.rows.length - a.rows.length || normShort(a.norma).localeCompare(normShort(b.norma), 'es'));

      // Por tipo de norma (citas)
      const tally = new Map();
      for (const s of sources) {
        if (s.id === self) continue;
        const r = rangoDe(s.norma); s.r = r.key;
        if (!tally.has(r.key)) tally.set(r.key, { ...r, n: 0 });
        tally.get(r.key).n += s.rows.length;
      }
      const cats = [...tally.values()].sort((a, b) => (a.other ? 1 : 0) - (b.other ? 1 : 0) || b.n - a.n || a.label.localeCompare(b.label, 'es'));
      const slot = new Map(), keep = cats.length <= 3 ? cats : cats.filter(x => !x.other).slice(0, 2);
      keep.forEach((x, k) => {
        slot.set(x.key, k);
        Object.assign(gTipo[k], x.other ? { label: 'Otras normas', short: 'Otras normas', other: true } : { label: x.label, short: x.short, one: x.one, many: x.many });
      });
      if (cats.length > 3) Object.assign(gTipo[2], { label: 'Otras normas', short: 'Otras normas', other: true });
      const o = 'Propia ' + ownWord(view.norma);
      Object.assign(gTipo[3], { label: o, short: o, self: true });

      // Por frecuencia (normas)
      freqLabels.forEach((l, k) => Object.assign(gFreq[k], { label: l, short: l }));

      for (const s of sources) {
        s.kt = s.id === self ? 3 : slot.has(s.r) ? slot.get(s.r) : 2;
        const r = s.rows.length;
        s.kf = r === 1 ? 0 : r === 2 ? 1 : r <= 4 ? 2 : 3;
        for (const [g, k] of [[gTipo, s.kt], [gFreq, s.kf]]) {
          g[k].n += s.rows.length;
          g[k].count++;
        }
      }

      // Una frase por grupo con el dato que la línea no muestra: el porcentaje
      const all = view.total, N = sources.length;
      const veces = ['una sola vez', 'dos veces', 'tres o cuatro veces', 'cinco o más veces'];
      gTipo.forEach(g => {
        if (g.self) {
          g.msg = (g.n === 1 ? '1 cita procede' : fmt(g.n) + ' citas proceden') + ' de la propia ' + ownWord(view.norma) + ', ' + elPct(g.n, all) + ' del total.';
        } else {
          g.msg = fmt(g.count) + ' ' + (g.other ? (g.count === 1 ? 'norma de otro rango' : 'normas de otros rangos') : (g.count === 1 ? g.one : g.many)) +
            (g.count === 1 ? ' reúne ' : ' reúnen ') + elPct(g.n, all) + ' de las citas.';
        }
      });
      gFreq.forEach(g => {
        g.msg = (N === 1 ? '1 norma cita ' : fmt(g.count) + ' de las ' + fmt(N) + ' normas ' + (g.count === 1 ? 'cita ' : 'citan ')) +
          artThe(view.articulo) + ' ' + veces[g.k] + (N === 1 ? '.' : ' (' + pctLabel(g.count, N) + ').');
      });
    }

    // Selector de la lista: las mismas opciones que las dos gráficas, con su unidad
    const sc = $('scope');
    sc.replaceChildren(new Option('Todas las citas', ''));
    if (view) {
      for (const dim of ['type', 'freq']) {
        const og = document.createElement('optgroup');
        og.label = dim === 'type' ? 'Por tipo de norma (citas)' : 'Por frecuencia (normas)';
        gruposDe(dim).forEach(g => {
          if (!g.n) return;
          og.append(new Option(dim === 'type'
            ? g.label + ' · ' + count(g.n, 'cita', 'citas')
            : 'Normas con ' + g.label + ' · ' + fmt(g.count), dim + ':' + g.k));
        });
        if (og.children.length) sc.append(og);
      }
    }
    sc.value = valorFiltro(filtro);
  }

  function defaultInsight(dim) {
    const n = view.total;
    if (dim === 'freq') {
      const h = gFreq[3], g = gFreq[0];
      return h.count
        ? (h.count === 1 ? '1 norma concentra ' : fmt(h.count) + ' normas concentran ') + count(h.n, 'cita', 'citas') + ' de las ' + fmt(n) + '.'
        : g.count
          ? (sources.length === 1 ? '1 norma cita ' + artThe(view.articulo) + ' una sola vez.' : fmt(g.count) + ' de las ' + count(sources.length, 'norma', 'normas') + (g.count === 1 ? ' cita ' : ' citan ') + artThe(view.articulo) + ' una sola vez.')
          : 'Ninguna norma supera las 4 citas ' + artOf(view.articulo) + '.';
    }
    const ext = gTipo.slice(0, 3).filter(g => g.n).sort((a, b) => b.n - a.n);
    const top = ext.find(g => !g.other) || ext[0];
    return top ? top.msg
      : (n === 1 ? 'La única cita procede' : 'Todas las citas proceden') + ' de la propia ' + ownWord(view.norma) + '.';
  }

  /* Resalte de ambas gráficas. Señalar (ratón o foco) muestra el dato del grupo en el pie
   * de su gráfica; el filtro activo queda marcado (aria-pressed) y la otra gráfica, sin
   * marca, no se atenúa: sigue disponible para sustituirlo. */
  function syncCharts() {
    for (const dim of ['type', 'freq']) {
      const groups = gruposDe(dim);
      const fk = filtro && filtro.dim === dim ? filtro.k : -1;
      const active = hover[dim] >= 0 ? hover[dim] : fk;
      $(DIMS[dim].rows).querySelectorAll('.inkRow').forEach(btn => {
        const k = +btn.dataset.k;
        btn.setAttribute('aria-pressed', String(k === fk));
        btn.classList.toggle('dim', active >= 0 && k !== active);
        btn.classList.toggle('hot', k === active);
        btn.setAttribute('aria-label', btn.dataset.label + '. ' + (k === fk ? 'Filtro activo: pulsa para quitarlo' : 'Filtrar la lista por este grupo'));
      });
      const fig = $(DIMS[dim].chart);
      fig.classList.toggle('filtrando', fk >= 0);
      const box = $(DIMS[dim].insight);
      if (!view || !view.total) box.textContent = '';
      else box.textContent = active >= 0 && groups[active] && groups[active].n ? groups[active].msg : defaultInsight(dim);
    }
    $('chartHint').textContent = filtro
      ? 'Pulsa otra vez el grupo marcado o «Quitar filtro» para ver todas las citas.'
      : 'Pulsa un grupo de cualquiera de las dos gráficas para filtrar la lista.';
  }

  /* Trazos de tinta: el lomo (borde izquierdo) es el precepto citado; de él sale una línea
   * por grupo cuya longitud es la parte del total (escala lineal 0–100 %, común a todas).
   * Tipo: citas, color por rango. Frecuencia: verde más oscuro a mayor número de citas por norma. */
  function renderInk(dim) {
    const box = $(DIMS[dim].rows);
    box.replaceChildren();
    const byType = dim === 'type';
    const groups = gruposDe(dim);
    const denom = byType ? view.total : sources.length;
    groups.filter(g => g.n > 0).forEach((g, i) => {
      const val = byType ? g.n : g.count;
      const unit = byType ? (val === 1 ? 'cita' : 'citas') : (val === 1 ? 'norma' : 'normas');
      // Dato complementario, solo si no se deduce de la etiqueta ni repite la cifra principal
      const meta = g.self ? ''
        : byType ? 'de ' + count(g.count, 'norma', 'normas')
        : g.k >= 2 ? count(g.n, 'cita', 'citas') + ' en total' : '';

      const row = el('button', 'inkRow');
      row.type = 'button';
      row.dataset.k = g.k;
      row.dataset.dim = dim;
      row.dataset.label = groupName(dim, g) + ': ' + fmt(val) + ' ' + unit + ', ' + pctLabel(val, denom) +
        (byType ? ' de las citas' : ' de las normas') + (meta ? ' (' + meta + ')' : '');
      row.style.setProperty('--hue', byType ? colors[g.k] : freqHues[g.k]);
      row.style.setProperty('--share', (val / denom).toFixed(4));
      row.style.setProperty('--i', i);

      const top = el('span', 'inkTop');
      const name = el('span', 'inkName', byType ? g.label : 'Con ' + g.short);
      if (meta) name.append(el('small', null, meta));
      const value = el('span', 'inkVal');
      value.append(el('strong', null, fmt(val)), ' ', el('small', null, unit));
      top.append(name, value);

      const track = el('span', 'inkTrack');
      const stroke = el('span', 'inkStroke');
      stroke.append(el('i', 'inkTerm'));
      track.append(stroke);
      row.append(top, track);

      row.onpointerenter = e => { if (e.pointerType !== 'touch') { hover[dim] = g.k; syncCharts(); } };
      row.onpointerleave = () => { if (hover[dim] === g.k) { hover[dim] = -1; syncCharts(); } };
      row.onfocus = () => { hover[dim] = g.k; syncCharts(); };
      row.onblur = () => { if (hover[dim] === g.k) { hover[dim] = -1; syncCharts(); } };
      row.onclick = () => { hover[dim] = -1; chooseFilter(esFiltro(dim, g.k) ? null : { dim, k: g.k }); };
      row.onkeydown = e => moverEnGraficas(e, row);
      box.append(row);
    });
  }

  /* Teclado: ↑ ↓ recorren los grupos de una gráfica, ← → saltan a la otra, Inicio y Fin,
   * Esc quita el filtro. Intro y espacio eligen (botones nativos). */
  function moverEnGraficas(e, row) {
    const dim = row.dataset.dim;
    const mine = [...$(DIMS[dim].rows).querySelectorAll('.inkRow')];
    const i = mine.indexOf(row);
    let dest = null;
    if (e.key === 'ArrowDown') dest = mine[Math.min(mine.length - 1, i + 1)];
    else if (e.key === 'ArrowUp') dest = mine[Math.max(0, i - 1)];
    else if (e.key === 'Home') dest = mine[0];
    else if (e.key === 'End') dest = mine[mine.length - 1];
    else if (e.key === 'ArrowLeft' || e.key === 'ArrowRight') {
      const other = [...$(DIMS[dim === 'type' ? 'freq' : 'type'].rows).querySelectorAll('.inkRow')];
      dest = other[Math.min(other.length - 1, i)] || null;
    } else if (e.key === 'Escape' && filtro) {
      e.preventDefault();
      chooseFilter(null);
      return;
    } else return;
    e.preventDefault();
    if (dest) dest.focus();
  }

  function renderQueryChart() {
    const pair = $('chartPair');
    const emptyBox = $('chartEmpty');
    const all = view ? view.total : 0;

    if (!view || !all) {
      pair.hidden = true;
      $('chartHint').hidden = true;
      emptyBox.hidden = false;
      $('rowsTipo').replaceChildren();
      $('rowsFreq').replaceChildren();
      const failCode = failed && failed.codigo;
      const title = $('chartEmptyTitle');
      const text = $('chartEmptyText');
      // El aviso de la franja de filtros ya explica el motivo y ofrece la salida; aquí basta el estado
      text.textContent = '';
      if (view) {
        title.textContent = 'Sin citas explícitas detectadas';
        text.textContent = 'Puede haber referencias implícitas, o explícitas que el programa no detectó o no pudo resolver.' +
          excluidas(Number(view.articulo.nPropioBloque) || 0, view.articulo);
      } else if (failCode === 'DESIGNACION_AMBIGUA') {
        title.textContent = 'Sin recuento por designación ambigua';
      } else if (failCode === 'NORMA_NO_VIGENTE' || failCode === 'ARTICULO_NO_VIGENTE') {
        title.textContent = 'Sin recuento por no estar vigente';
      } else if (failed) {
        title.textContent = 'Consulta no disponible';
      } else {
        title.textContent = 'Cargando…';
      }
      text.hidden = !text.textContent;
      return;
    }

    pair.hidden = false;
    $('chartHint').hidden = false;
    emptyBox.hidden = true;

    const N = sources.length;
    $('unitTipo').textContent = 'de las ' + count(all, 'cita', 'citas');
    $('unitFreq').textContent = 'de las ' + count(N, 'norma', 'normas') + ' que ' + pron(view.articulo) + ' citan' + (view.internas ? ', incluida la propia ' + ownWord(view.norma) : '');
    $('freqSub').textContent = 'Normas según cuántas veces citan ' + artThe(view.articulo);
    renderInk('type');
    renderInk('freq');
    syncCharts();
  }

  function chooseFilter(f) {
    filtro = f && gruposDe(f.dim)[f.k] && gruposDe(f.dim)[f.k].n ? f : null;
    page = 0;
    $('scope').value = valorFiltro(filtro);
    syncCharts();
    showList();
  }

  /* Franja de filtros: dos controles de la misma altura que el campo de búsqueda y una
   * línea de resumen (epígrafe, cifras, BOE). Sin consulta, un único «Explorar normas». */
  function renderResultHeader() {
    const v = view;
    const o = v || (pend && pend.obj);
    const hay = !!(o && o.norma && o.articulo);

    const short = hay ? normShort(o.norma) : '';
    const full = v && v.norma.titulo || '';
    const trunc = short.endsWith('…') && full && full.startsWith(short.slice(0, -1));
    const normLabel = trunc ? full : short;
    const artLbl = hay ? artShort(o.articulo) : '';

    $('cambiarNorma').hidden = !hay;
    $('cambiarArticulo').hidden = !hay;
    $('explorarNormas').hidden = hay;
    $('resNorm').textContent = normLabel;
    $('resArt').textContent = artLbl;
    $('cambiarArticulo').classList.toggle('long', !!(hay && (isDisp(o.articulo) || artLbl.length > 14)));
    $('cambiarNorma').title = hay && full ? full : '';
    $('cambiarArticulo').title = hay && o.articulo.titulo ? artLbl + ' · ' + o.articulo.titulo : '';
    $('resHeadingText').textContent = hay ? normShort(o.norma) + ', ' + artName(o.articulo) + (full && full !== normLabel ? ' (' + full + ')' : '') : 'ninguna';

    const ep = v && v.articulo.titulo ? v.articulo.titulo : '';
    $('resTopic').textContent = ep;
    $('resTopic').title = ep;
    $('resTopic').hidden = !ep;
    $('resLinea').classList.toggle('sinTema', !ep);

    const boe = $('resBoe');
    boe.hidden = !v;
    if (v) {
      boe.href = boeUrl(v.articulo.url, v.norma.id, v.articulo.id);
      boe.setAttribute('aria-label', 'Abrir ' + artThe(v.articulo) + ' ' + deNorma(v.norma) + ' en el BOE');
    }

    // Una sola línea de cifras, sin ceros de relleno
    const nums = $('resNums');
    nums.replaceChildren();
    if (v) {
      // Total, luego de dónde proceden: «285 citas · 283 en 170 normas externas · 2 en la propia ley»
      const part = (...xs) => { const s = el('span', 'num'); xs.forEach(x => s.append(typeof x === 'number' ? el('b', null, fmt(x)) : x)); return s; };
      const citas = n => n === 1 ? ' cita' : ' citas';
      const ext = n => n === 1 ? ' norma externa' : ' normas externas';
      const propia = ' en la propia ' + ownWord(v.norma);
      const parts = [];
      if (!v.total) parts.push(el('span', 'num', 'Sin citas detectadas'));
      else if (v.externas && v.internas) {
        parts.push(part(v.total, citas(v.total)), part(v.externas, ' en ', v.normasExternas, ext(v.normasExternas)), part(v.internas, propia));
      } else if (v.externas) {
        parts.push(part(v.total, citas(v.total) + ' en ', v.normasExternas, ext(v.normasExternas)));
      } else {
        parts.push(part(v.total, v.total === 1 ? ' cita,' + propia : ' citas, todas' + propia));
      }
      // El separador va al final de cada cifra: si la línea se parte, no empieza por «·»
      parts.forEach((x, i) => { if (i < parts.length - 1) x.append(el('span', 'sep', ' · ')); nums.append(x, ' '); });
    }
    nums.hidden = !v;

    $('query').disabled = $('scope').disabled = $('pageSize').disabled = !v || !v.total;
    // Sin citas no hay lista que filtrar: el gráfico y el aviso explican el caso
    document.querySelector('.tools').hidden = !v || !v.total;
    lineaVisible();
  }

  /* La línea de resumen solo ocupa sitio si hay consulta o un «Cargando…» que mostrar */
  function lineaVisible() {
    const inline = $('resLoading');
    $('resLinea').hidden = !view && (!inline || inline.hidden);
  }

  function showList() {
    const h = $('sTitle'), a = view && view.articulo;
    if (!a) {
      h.textContent = '¿Quién cita este artículo?';
    } else {
      const short = a.numero && !isDisp(a) && a.numero.length < 14;
      const ital = el('i', short ? '' : 'long', a.numero ? artName(a) + '?' : '«' + (a.titulo || 'este precepto') + '»?');
      h.replaceChildren(a.numero ? '¿Quién cita ' + (isDisp(a) ? 'la ' : 'el ') : '¿Quién cita ', ital);
    }

    const fs = $('filterState');
    if (!view) {
      $('list').replaceChildren();
      $('pager').hidden = true;
      fs.hidden = true;
      // Sin consulta, el aviso de la franja de filtros explica el motivo y ofrece cómo seguir
      $('subset').textContent = '';
      return;
    }

    const raw = $('query').value.trim();
    const q = norm(raw), start = page * pageSize, self = view.norma.id;
    const meta = s => norm(s.id + ' ' + (s.norma.corto || '') + ' ' + (s.norma.titulo || '') + ' ' + (s.norma.alias || []).join(' '));
    const filtered = sources
      .filter(s => !filtro || grupoDe(s, filtro.dim) === filtro.k)
      .map(s => !q || meta(s).includes(q) ? s : { ...s, rows: s.rows.filter(z => norm(z.title + ' ' + z.fragment).includes(q)) })
      .filter(s => s.rows.length);

    const size = filtered.length;
    const qty = filtered.reduce((n, s) => n + s.rows.length, 0);
    const own = ownWord(view.norma);
    const pb = Number(view.articulo.nPropioBloque) || 0;

    // Filtro de las gráficas: qué se ha elegido, en qué gráfica y cómo quitarlo
    if (filtro) {
      const g = gruposDe(filtro.dim)[filtro.k];
      $('filterKind').textContent = filtro.dim === 'type' ? 'Filtro por tipo de norma:' : 'Filtro por frecuencia:';
      $('filterDesc').replaceChildren(el('b', null, '«' + groupName(filtro.dim, g) + '»'),
        filtro.dim === 'type'
          ? ' · ' + count(g.n, 'cita', 'citas') + (g.self ? '' : ' de ' + count(g.count, 'norma', 'normas'))
          : ' · ' + count(g.count, 'norma', 'normas') + ' que ' + (g.count === 1 ? pron(view.articulo) + ' cita ' : pron(view.articulo) + ' citan ') + ['una sola vez', 'dos veces', 'tres o cuatro veces', 'cinco o más veces'][g.k] + ' (' + count(g.n, 'cita', 'citas') + ')');
    }
    fs.hidden = !filtro;

    // Resumen de la lista. Sin filtro no se repiten las cifras de la consulta.
    $('subset').textContent = filtro || q
      ? 'Se muestran ' + count(qty, 'cita', 'citas') + ' de ' + count(size, 'norma', 'normas') + (q ? ' con «' + raw + '»' : '') +
        (filtered.some(s => s.id === self) ? ', incluida la propia ' + own + '.' : '.')
      : view.total ? 'Ordenadas por número de citas.' + excluidas(pb, view.articulo) : '';

    $('list').replaceChildren();
    $('pager').hidden = size <= pageSize;
    if (start >= size && page > 0) {
      page = Math.max(0, Math.ceil(size / pageSize) - 1);
      return showList();
    }
    $('back').disabled = page === 0;
    $('next').disabled = start + pageSize >= size;
    $('position').textContent = fmt(start + 1) + '–' + fmt(Math.min(start + pageSize, size)) + ' de ' + count(size, 'norma', 'normas');

    if (!size) {
      // Sin citas, el gráfico ya lo explica. Con filtro, se nombra lo que no coincide.
      $('subset').textContent = q
        ? 'Ninguna cita coincide con «' + raw + '»' + (filtro ? ' en el grupo elegido.' : '.')
        : '';
      if (q) $('list').append(el('p', 'listEmpty', 'Prueba con otra palabra o borra el texto del filtro de la lista.'));
      return;
    }

    const sameTxt = (x, y) => norm(x).replace(/[\s.,;:]+$/, '') === norm(y).replace(/[\s.,;:]+$/, '');
    for (const s of filtered.slice(start, start + pageSize)) {
      const box = el('details'), head = el('summary');
      const code = normShort(s.norma), title = s.norma.titulo || '';
      const trunc = code.endsWith('…') && title && title.startsWith(code.slice(0, -1));
      const headText = trunc ? title : code;
      const label = el('span', 'normTitle', headText + (s.id === self ? ' · Propia ' + own : ''));
      const rest = !title || sameTxt(title, headText) ? '' : title.startsWith(headText) ? title.slice(headText.length).replace(/^[\s,.:;-]+/, '') : title;
      const sub = [s.norma.vigente === false ? 'No vigente' : '', rest].filter(Boolean).join(' · ');
      if (sub) label.append(el('small', null, sub));
      head.append(label, el('span', 'tag', count(s.rows.length, 'cita', 'citas')));
      box.append(head);

      const hits = new Map();
      for (const z of s.rows) {
        const id = z.block + '\u0000' + z.title + '\u0000' + z.fragment;
        if (!hits.has(id)) hits.set(id, { ...z, times: 0 });
        hits.get(id).times++;
      }
      for (const z of hits.values()) {
        const aEl = el('a', 'quote');
        const x = extracto(z.fragment);
        if (x) {
          const q = el('span', 'quoteText');
          q.append('«', x.texto);
          if (x.fin === 'omitido') q.append(' ');
          if (x.fin) q.append(el('span', 'omit', '…'));
          q.append('»');
          aEl.append(q);
        }
        aEl.append(el('small', null, (z.title || 'Ver norma') + (z.times > 1 ? ' · ' + z.times + ' veces' : '') + ' · BOE ↗'));
        aEl.href = boeUrl(z.url, s.id, z.block);
        aEl.target = '_blank';
        aEl.rel = 'noopener';
        box.append(aEl);
      }
      $('list').append(box);
    }
  }

  function quiet(fn) {
    const live = [$('subset'), $('position')];
    live.forEach(x => x.setAttribute('aria-live', 'off'));
    fn();
    setTimeout(() => live.forEach(x => x.setAttribute('aria-live', 'polite')), 350);
  }

  function apply(r) {
    const citas = r.citas.filter(z => z && z.norma && z.norma.id);
    const internas = citas.filter(z => z.norma.id === r.norma.id).length;
    view = {
      norma: r.norma,
      articulo: r.articulo,
      citas,
      total: citas.length,
      internas,
      externas: citas.length - internas,
      normasExternas: new Set(citas.filter(z => z.norma.id !== r.norma.id).map(z => z.norma.id)).size
    };
    filtro = null;
    hover.type = hover.freq = -1;
    page = 0;
    $('query').value = '';
    computeGroups();
    renderResultHeader();
    renderQueryChart();
    showList();
  }

  async function load(t, { push = false, fromHistory = false } = {}) {
    const my = ++ticket;
    t = { ...t, push };
    pend = t;
    clearTimeout(busyTimer);
    busyTimer = setTimeout(() => {
      if (my === ticket) {
        setBusy(true);
        note('loading', t);
        if (!view) { computeGroups(); renderResultHeader(); renderQueryChart(); showList(); }
      }
    }, 200);

    let r;
    try {
      const api = window.IndiceBOE;
      if (!api || typeof api.consulta !== 'function') throw new Error('Índice no disponible');
      r = await api.consulta(t.norma, t.articulo);
      if (!r || !r.norma || !r.articulo || !Array.isArray(r.citas)) throw new Error('Respuesta incompleta');
      if (r.articulo.ambiguo) {
        throw Object.assign(new Error('Designación ambigua'), {
          name: 'IndiceError', codigo: 'DESIGNACION_AMBIGUA', reintentable: false,
          detalle: { norma: r.norma, articulo: r.articulo }
        });
      }
    } catch (err) {
      if (my !== ticket) return;
      clearTimeout(busyTimer);
      pend = null;
      const info = errorInfo(err, t);
      failed = { ...t, codigo: info.codigo };
      if (fromHistory && info.known) view = null;
      const msg = info.text + (view ? ' Se mantiene la consulta anterior.' : '');
      setBusy(false);
      note('error', t, msg, !info.known, info);
      if (!view) { computeGroups(); renderResultHeader(); renderQueryChart(); showList(); }
      if (fromHistory && info.known) sincronizar();
      say(msg);
      console.warn('Explorador:', err);
      return;
    }

    if (my !== ticket) return;
    clearTimeout(busyTimer);
    pend = null;
    failed = null;
    quiet(() => {
      apply(r);
      setBusy(false);
      note(null);
    });
    sincronizar();
    if (currentVista === 'explorador') {
      flashResult();
      if (push) pushUrl('explorador', shown());
    }
    say(cap1(artName(view.articulo)) + ' ' + deNorma(view.norma) + '. ' + (view.total ? count(view.total, 'cita detectada', 'citas detectadas') : 'Sin citas detectadas') + '.');
  }

  /* «Cambiar norma» / «Cambiar artículo» / «Explorar normas»: una primera pulsación
   * despliega el selector correspondiente en #panelBusqueda; una segunda pulsación sobre
   * el mismo control lo repliega sin tocar la consulta, los gráficos, la URL ni los
   * filtros; pulsar otro control cambia directamente de selector. */
  let disparador = null;

  function cerrarCatalogo(boton) {
    disparador = null;
    if (!llamar('cerrar', { descartar: true, foco: boton })) llamar('cerrar');
    marcarAbierto(false);
    buscando(false);
    if (boton && !boton.hidden && document.activeElement !== boton) {
      try { boton.focus({ preventScroll: true }); } catch (e) { boton.focus(); }
    }
  }

  function abrirCatalogo(fn, boton) {
    if (panelAbierto() && disparador === boton) {
      cerrarCatalogo(boton);
      return;
    }
    disparador = boton;
    const nativo = llamar(fn, boton);
    if (!nativo && !llamar('enfocar')) { disparador = null; return; }
    marcarAbierto(true);
    buscando(true);
    // El componente ya se desplaza hasta sí mismo; con el respaldo (enfocar) lo hace la página,
    // y solo si el buscador ha quedado fuera de la vista
    if (!nativo) requestAnimationFrame(() => {
      const caja = $('buscador');
      const r = caja.getBoundingClientRect();
      if (r.top < barHeight + 4 || r.top > innerHeight - 140) {
        window.scrollBy({ top: r.top - barHeight - 16, behavior: reduce.matches ? 'instant' : 'smooth' });
      }
    });
  }

  function panelAbierto() {
    const input = document.getElementById('buscarNorma');
    return !!input && input.getAttribute('aria-expanded') === 'true';
  }

  function marcarAbierto(abierto) {
    for (const id of ['cambiarNorma', 'cambiarArticulo', 'explorarNormas']) {
      const b = $(id);
      b.setAttribute('aria-expanded', String(!!abierto && b === disparador));
    }
    $('resultado').classList.toggle('eligiendo', !!abierto && !!disparador);
    if (!abierto && disparador) {
      const vuelta = disparador;
      disparador = null;
      // Si el foco se ha perdido al replegarse el panel, vuelve al control que lo abrió
      setTimeout(() => {
        const f = document.activeElement;
        if ((!f || f === document.body) && !vuelta.hidden) vuelta.focus({ preventScroll: true });
      }, 0);
    }
  }

  function enlazarSeleccion() {
    const controles = [
      [$('cambiarNorma'), 'explorarNormas'],
      [$('cambiarArticulo'), 'explorarArticulos'],
      [$('explorarNormas'), 'explorarNormas']
    ];
    for (const [btn, fn] of controles) {
      btn.onclick = e => abrirCatalogo(fn, e.currentTarget);
      btn.addEventListener('keydown', e => {
        if (e.key === 'Escape' && panelAbierto()) {
          e.preventDefault();
          e.stopPropagation();
          cerrarCatalogo(e.currentTarget);
        }
      });
    }
    const caja = $('buscador');
    caja.addEventListener('buscador:estado', e => {
      const abierto = !!(e.detail && e.detail.abierto);
      if (abierto && e.detail.vista === 'normas' && disparador === $('cambiarArticulo') && !$('cambiarNorma').hidden) {
        disparador = $('cambiarNorma');
      }
      marcarAbierto(abierto);
      buscando(abierto);
    });
    // Respaldo si el componente no emite el evento: el combobox refleja si hay panel
    new MutationObserver(() => {
      const abierto = panelAbierto();
      buscando(abierto);
      if (!abierto && disparador) marcarAbierto(false);
    }).observe(caja, { subtree: true, attributes: true, attributeFilter: ['aria-expanded'] });
  }

  /* Con el buscador desplegado, la franja del método se retira a todos los anchos (CSS)
   * para no tapar las últimas filas ni los controles del panel; vuelve al plegarlo. */
  function buscando(abierto) {
    $('vista-explorador').classList.toggle('buscando', abierto);
    if (abierto) cerrarMetodo();
  }

  /* Integración con BuscadorBOE (buscador-b3.js) */
  function elegido(norma, articulo) {
    if (!norma || !articulo || !norma.id || !articulo.id) return;
    const t = { norma: norma.id, articulo: articulo.id, obj: { norma, articulo } };
    if (same(t, shown())) {
      if (pend || failed) {
        ticket++; clearTimeout(busyTimer); pend = failed = null;
        setBusy(false); note(null);
      }
      flashResult();
      return;
    }
    load(t, { push: true });
  }

  function sinBuscador() {
    montado = false;
    $('buscador').replaceChildren(el('p', 'loadNote alert', 'No se ha podido cargar el buscador. Recarga la página para intentarlo de nuevo.'));
  }

  function montarBuscador() {
    const B = window.BuscadorBOE;
    if (!B || typeof B.montar !== 'function') { sinBuscador(); return; }
    try {
      B.montar({
        contenedor: $('buscador'),
        panel: $('panelBusqueda'),
        atajosInternos: false,
        norma: null,
        articulo: null,
        seleccionar: elegido
      });
      montado = true;
      igualarAltura();
    } catch (err) {
      console.warn('Buscador:', err);
      sinBuscador();
    }
  }

  /* Las tres casillas de la barra miden lo mismo: «Cambiar norma» y «Cambiar artículo»
   * toman el alto real del campo que pinta el buscador (sin tocar sus estilos). */
  function igualarAltura() {
    const bar = document.querySelector('.filtroBar');
    const caja = $('buscador');
    if (!bar || !caja || typeof ResizeObserver !== 'function') return;
    const medir = () => {
      const campo = caja.querySelector('input');
      const h = campo ? Math.round(campo.getBoundingClientRect().height) : 0;
      if (h >= 36 && h <= 72) bar.style.setProperty('--fAlto', h + 'px');
    };
    new ResizeObserver(medir).observe(caja);
    medir();
  }

  function llamar(fn, ...args) {
    const B = montado && window.BuscadorBOE;
    if (!B || typeof B[fn] !== 'function') return false;
    try { B[fn](...args); return true; } catch (err) { console.warn('Buscador:', err); return false; }
  }

  function sincronizar() {
    llamar('actualizar', view ? view.norma : null, view ? view.articulo : null);
  }

  /* «Cómo se cuentan las citas»: franja fina fija al borde inferior del explorador
   * (sticky; en su sitio natural queda justo encima del pie). El texto se despliega
   * hacia arriba sobre la página, sin mover nada; Esc o un clic fuera lo pliegan. */
  let abrirMetodo = () => {};
  function cerrarMetodo(devolverFoco = false) {
    abrirMetodo(false);
    if (devolverFoco) $('metodoBtn').focus({ preventScroll: true });
  }
  function initMetodo() {
    const btn = $('metodoBtn'), panel = $('metodoPanel'), dock = $('metodoDock');
    abrirMetodo = open => {
      btn.setAttribute('aria-expanded', String(open));
      panel.hidden = !open;
      dock.classList.toggle('abierto', open);
      if (open) panel.scrollTop = 0;
    };
    btn.onclick = () => abrirMetodo(panel.hidden);
    dock.addEventListener('keydown', e => {
      if (e.key === 'Escape' && !panel.hidden) {
        e.preventDefault();
        e.stopPropagation();
        cerrarMetodo(true);
      }
    });
    document.addEventListener('click', e => {
      if (!panel.hidden && !dock.contains(e.target)) abrirMetodo(false);
    });
    dock.addEventListener('focusout', e => {
      if (!panel.hidden && e.relatedTarget && !dock.contains(e.relatedTarget)) abrirMetodo(false);
    });
  }

  /* ================================================================== *
   * 3b. MODO HALLAZGOS DEL BOE (inactivas, duplicados, sin destino)
   * ================================================================== */
  const H_META = {
    inactivas: {
      linea: '<strong>¿Qué es esto?</strong> Citas dentro de normas estatales consolidadas vigentes que señalan una norma no vigente —derogada, anulada o con vigencia agotada— (<b>9.367</b>) o un precepto derogado dentro de una norma que sigue vigente (<b>3.490</b>). Aparecen en <b>2.099</b> de las 6.865 normas vigentes (<b>30,6 %</b>) e incluyen remisiones vivas, mandatos modificativos y disposiciones transitorias.',
      titleA: 'Por tipo de destino', subA: 'Normas no vigentes frente a preceptos derogados en normas vigentes', unitA: 'de las 12.857 citas',
      titleB: 'Normas no vigentes más citadas', subB: 'Qué normas derogadas, anuladas o agotadas reciben más citas', unitB: 'de las 12.857 citas',
      listTitle: 'Citas a normas o preceptos no vigentes',
      metodoTitle: 'Citas a normas o preceptos no vigentes (12.857)',
      metodoBody: 'En la auditoría manual sobre muestra reservada (60 casos), la fiabilidad ponderada es del 97,8 % (37/37 en normas no vigentes con precepto, 12/13 en preceptos derogados de normas vigentes y 0 errores de estado de vigencia). El 61,9 % son remisiones vivas, el 27,9 % mandatos modificativos y el 8,0 % cláusulas derogatorias o transitorias: citar una norma no vigente puede ser intencionado.'
    },
    duplicados: {
      linea: '<strong>¿Qué es esto?</strong> Dos o más preceptos activos (artículos o disposiciones) con idéntica designación dentro del mismo documento consolidado del BOE (<b>854</b> casos en <b>166</b> de las 6.865 normas vigentes, un <b>2,4 %</b>). En auditoría, el <b>93,3 %</b> son documentos compuestos (p. ej., real decreto aprobatorio y reglamento) y el <b>3,3 %</b> erratas reales de numeración.',
      titleA: 'Por clase de precepto', subA: 'Artículos frente a disposiciones con designación duplicada', unitA: 'de las 854 designaciones',
      titleB: 'Normas con más duplicidades', subB: 'Documentos consolidados del BOE con más designaciones duplicadas', unitB: 'de las 854 designaciones',
      listTitle: 'Designaciones de precepto duplicadas en una misma norma',
      metodoTitle: 'Designaciones de precepto duplicadas (854)',
      metodoBody: 'Fidelidad estructural medida en muestra reservada: 58/60 (96,7 %, IC 95 % [88,6 %, 99,1 %]), con 0 falsos positivos por bloques derogados. El 93,3 % corresponde a documentos compuestos del BOE (norma aprobatoria y reglamento o anexos) y el 3,3 % a erratas reales de rotulación en el mismo cuerpo normativo.'
    },
    dangling: {
      linea: '<strong>¿Qué es esto?</strong> Citas detectadas en normas vigentes cuya designación no figura entre los preceptos reconocidos de la norma vigente destino (<b>506</b> casos en <b>192</b> normas, el <b>0,17 %</b> de las 296.854). <b>No son 506 errores:</b> en la muestra reservada, <b>6 de 60 (10,0 %)</b> fueron erratas reales publicadas en el BOE y la mayoría falsos positivos del extractor.',
      titleA: 'Por alcance de la cita', subA: 'Citas hacia otra norma frente a autorreferencias', unitA: 'de los 506 candidatos',
      titleB: 'Revisión manual en auditoría', subB: 'Pulsa el primer trazo para ir directo a las erratas confirmadas', unitB: 'de los 506 candidatos',
      listTitle: 'Citas sin precepto localizado (candidatos a revisar)',
      metodoTitle: 'Citas sin precepto localizado (506 candidatos)',
      metodoBody: 'Al ser un fenómeno rarísimo (0,17 % de las 296.854 referencias), incluso una tasa de error pequeña del extractor genera la mayoría de candidatos (49/60 FP en muestra reservada; 6/60 = 10,0 % erratas reales, IC 95 % [4,7 %, 20,1 %]; 5/60 = 8,3 % singularidades XML). Úsese siempre como lista priorizada a revisar.'
    }
  };
  const H_TONES = ['#116253', '#247864', '#4f9482', '#7daea0'];

  function hComputeGroups(cat, items) {
    if (cat === 'inactivas') {
      const leyDer = [], artDer = [], verif = [];
      const byTgt = new Map();
      for (const it of items) {
        if (it.categoria === 'inactive_block') artDer.push(it);
        else {
          leyDer.push(it);
          const cur = byTgt.get(it.destino.id) || { norma: it.destino, items: [], srcs: new Set() };
          cur.items.push(it);
          cur.srcs.add(it.origen.id);
          byTgt.set(it.destino.id, cur);
        }
        if (it.verificado) verif.push(it);
      }
      const gA = [
        { key: 'a:ley', label: 'Normas no vigentes (derogadas, anuladas o agotadas)', sub: fmt(byTgt.size) + ' normas destino', items: leyDer, hue: H_TONES[0] },
        { key: 'a:art', label: 'Preceptos derogados en normas vigentes', sub: fmt(new Set(artDer.map(x => x.origen.id)).size) + ' normas citantes', items: artDer, hue: H_TONES[1] },
        { key: 'a:vp', label: 'Ejemplos auditados a mano', sub: 'Verificados contra el XML del BOE', items: verif, hue: '#a06821' }
      ];
      const top = [...byTgt.values()].sort((a, b) => b.items.length - a.items.length);
      const top3 = top.slice(0, 3);
      const topIds = new Set(top3.map(x => x.norma.id));
      const resto = leyDer.filter(x => !topIds.has(x.destino.id));
      const gB = [
        ...top3.map((t, i) => ({
          key: 'b:' + t.norma.id,
          label: normShort(t.norma),
          sub: count(t.srcs.size, 'norma vigente', 'normas vigentes'),
          items: t.items,
          hue: H_TONES[i]
        })),
        { key: 'b:otras', label: 'Otras ' + fmt(Math.max(0, top.length - 3)) + ' normas no vigentes', sub: 'Resto de normas inactivas citadas', items: resto, hue: H_TONES[3] }
      ];
      return [gA, gB];
    }
    if (cat === 'duplicados') {
      const arts = items.filter(x => !x.esDisposicion);
      const disps = items.filter(x => x.esDisposicion);
      const verif = items.filter(x => x.verificado);
      const byLaw = new Map();
      for (const it of items) {
        const cur = byLaw.get(it.norma.id) || { norma: it.norma, items: [] };
        cur.items.push(it);
        byLaw.set(it.norma.id, cur);
      }
      const top = [...byLaw.values()].sort((a, b) => b.items.length - a.items.length);
      const top3 = top.slice(0, 3);
      const topIds = new Set(top3.map(x => x.norma.id));
      const resto = items.filter(x => !topIds.has(x.norma.id));
      return [
        [
          { key: 'a:art', label: 'Artículos con designación duplicada', sub: 'Sobre todo norma aprobatoria + reglamento o anexos', items: arts, hue: H_TONES[0] },
          { key: 'a:disp', label: 'Disposiciones con designación duplicada', sub: 'Adicionales, transitorias y finales', items: disps, hue: H_TONES[1] },
          { key: 'a:vp', label: 'Erratas de numeración confirmadas', sub: 'Verificadas a mano en el BOE', items: verif, hue: '#a23f32' }
        ],
        [
          ...top3.map((t, i) => ({
            key: 'b:' + t.norma.id,
            label: normShort(t.norma),
            sub: t.norma.id,
            items: t.items,
            hue: H_TONES[i]
          })),
          { key: 'b:otras', label: 'Otras ' + fmt(Math.max(0, top.length - 3)) + ' normas vigentes', sub: 'Resto de normas con duplicidades', items: resto, hue: H_TONES[3] }
        ]
      ];
    }
    // dangling
    const cruz = items.filter(x => !x.propia);
    const prop = items.filter(x => x.propia);
    const verif = items.filter(x => x.verificado);
    const resto = items.filter(x => !x.verificado);
    return [
      [
        { key: 'a:cruz', label: 'Cita hacia otra norma', sub: fmt(new Set(cruz.map(x => x.origen.id)).size) + ' normas origen', items: cruz, hue: H_TONES[0] },
        { key: 'a:prop', label: 'Autorreferencia (misma norma)', sub: fmt(new Set(prop.map(x => x.origen.id)).size) + ' normas origen', items: prop, hue: H_TONES[1] }
      ],
      [
        { key: 'b:vp', label: 'Erratas confirmadas en auditoría', sub: 'Comprobadas contra el XML oficial del BOE', items: verif, hue: '#a23f32' },
        { key: 'b:cand', label: 'Resto de candidatos por revisar', sub: 'Incluye falsos positivos del extractor', items: resto, hue: H_TONES[2] }
      ]
    ];
  }

  function hRenderCharts() {
    const meta = H_META[hCat];
    const total = hItems.length || 1;
    $('hTitleA').textContent = meta.titleA;
    $('hSubA').textContent = meta.subA;
    $('hUnitA').textContent = meta.unitA;
    $('hTitleB').textContent = meta.titleB;
    $('hSubB').textContent = meta.subB;
    $('hUnitB').textContent = meta.unitB;
    $('hChartA').classList.toggle('filtrando', !!hFiltro && hFiltro.startsWith('a:'));
    $('hChartB').classList.toggle('filtrando', !!hFiltro && hFiltro.startsWith('b:'));

    function paint(containerId, insightId, groups) {
      const box = $(containerId);
      box.replaceChildren();
      const sel = groups.find(g => g.key === hFiltro);
      const lead = sel || groups[0];
      $(insightId).textContent = lead
        ? fmt(lead.items.length) + ' casos (' + pctLabel(lead.items.length, total) + ') en «' + lead.label + '».'
        : '';
      groups.forEach((g, i) => {
        const active = hFiltro === g.key;
        const dim = !!hFiltro && !active;
        const btn = el('button', 'inkRow' + (dim ? ' dim' : ''));
        btn.type = 'button';
        btn.style.setProperty('--hue', g.hue);
        btn.style.setProperty('--share', String(Math.max(g.items.length / total, 0.015)));
        btn.style.setProperty('--i', String(i));
        btn.setAttribute('aria-pressed', String(active));
        const top = el('span', 'inkTop');
        const nm = el('span', 'inkName', g.label);
        if (g.sub) nm.append(el('small', null, g.sub));
        const val = el('span', 'inkVal');
        val.append(el('strong', null, fmt(g.items.length)), ' ', el('small', null, pctLabel(g.items.length, total)));
        top.append(nm, val);
        const track = el('span', 'inkTrack');
        const stroke = el('span', 'inkStroke');
        stroke.append(el('span', 'inkTerm'));
        track.append(stroke);
        btn.append(top, track);
        btn.onclick = () => {
          hFiltro = hFiltro === g.key ? null : g.key;
          hPage = 0;
          hRenderAll();
        };
        box.append(btn);
      });
    }
    paint('hRowsA', 'hInsightA', hGroupsA);
    paint('hRowsB', 'hInsightB', hGroupsB);

    const scope = $('hScope');
    scope.replaceChildren(new Option('Todos (' + fmt(hItems.length) + ')', ''));
    const addOptGroup = (lbl, groups) => {
      const og = document.createElement('optgroup');
      og.label = lbl;
      for (const g of groups) og.append(new Option(g.label + ' (' + fmt(g.items.length) + ')', g.key));
      scope.append(og);
    };
    addOptGroup(meta.titleA, hGroupsA);
    addOptGroup(meta.titleB, hGroupsB);
    scope.value = hFiltro || '';
  }

  function hMatchText(it, q) {
    if (!q) return true;
    const hay = hCat === 'duplicados'
      ? [it.norma.corto, it.norma.titulo, it.norma.id, it.designacion, it.nota, it.bloques.join(' ')].join(' ')
      : [it.origen.corto, it.origen.titulo, it.origen.id, it.tituloBloque, it.destino.corto, it.destino.titulo, it.destino.id, it.designacion, it.texto, it.nota].join(' ');
    return norm(hay).includes(q);
  }

  function hRenderList() {
    const meta = H_META[hCat];
    $('hListTitle').textContent = meta.listTitle;
    const allGroups = [...hGroupsA, ...hGroupsB];
    const activeGroup = hFiltro ? allGroups.find(g => g.key === hFiltro) : null;
    const base = activeGroup ? activeGroup.items : hItems;
    const q = norm(($('hQuery').value || '').trim());
    const filtered = q ? base.filter(it => hMatchText(it, q)) : base;

    const fs = $('hFilterState');
    if (activeGroup) {
      $('hFilterKind').textContent = 'Filtro activo:';
      $('hFilterDesc').replaceChildren(el('b', null, activeGroup.label), ' (' + fmt(activeGroup.items.length) + ')');
      fs.hidden = false;
    } else {
      fs.hidden = true;
    }

    const total = filtered.length;
    const pages = Math.max(1, Math.ceil(total / hPageSize));
    if (hPage >= pages) hPage = pages - 1;
    const start = hPage * hPageSize;
    const slice = filtered.slice(start, start + hPageSize);

    $('hSubset').textContent = total === hItems.length
      ? count(total, 'caso registrado', 'casos registrados')
      : fmt(total) + ' de ' + fmt(hItems.length) + ' casos';

    const listEl = $('hList');
    listEl.replaceChildren();
    if (!slice.length) {
      listEl.append(el('p', 'listEmpty', 'Ningún caso coincide con el filtro actual.'));
    } else {
      slice.forEach((it, idx) => {
        const det = document.createElement('details');
        if (idx === 0 && hPage === 0 && (it.verificado || q)) det.open = true;
        const sum = document.createElement('summary');
        const title = el('span', 'normTitle');
        const tag = el('span', 'tag');
        const qBox = el('div', 'quote');

        if (hCat === 'duplicados') {
          title.append(normShort(it.norma) + ' · ' + cap1(it.designacion));
          title.append(el('small', null, it.norma.id + ' · ' + it.veces + ' bloques activos: ' + it.bloques.join(', ')));
          if (it.verificado) tag.append(el('span', 'hVpTag', 'Errata confirmada'));
          tag.append(it.veces + ' bloques');
          qBox.append(it.norma.titulo);
          if (it.nota) qBox.append(el('span', 'hNote', it.nota));
          else qBox.append(el('span', 'hNote', 'La misma designación aparece en ' + it.veces + ' bloques activos de este documento consolidado del BOE.'));
          const links = el('span', 'hRowLinks');
          it.bloques.slice(0, 6).forEach((b, k) => {
            const a = el('a', null, 'Bloque ' + (k + 1) + ' (' + b + ') en el BOE ↗');
            a.href = boeUrl(null, it.norma.id, b);
            a.target = '_blank'; a.rel = 'noopener';
            links.append(a);
          });
          qBox.append(links);
        } else {
          const destLabel = normShort(it.destino) + ' (' + it.designacion + ')';
          title.append(normShort(it.origen) + ' · ' + (it.tituloBloque || it.bloque) + ' → ' + destLabel);
          const subTxt = hCat === 'inactivas'
            ? (it.categoria === 'inactive_block'
              ? 'Precepto derogado dentro de una norma vigente · ' + it.origen.id + ' → ' + it.destino.id
              : 'Norma destino ' + it.destino.estado.replace(/_/g, ' ') + ' · ' + it.origen.id + ' → ' + it.destino.id)
            : (it.propia
              ? 'Autorreferencia a precepto no localizado · ' + it.origen.id
              : 'Cita cruzada a precepto no localizado · ' + it.origen.id + ' → ' + it.destino.id);
          title.append(el('small', null, subTxt));
          if (it.verificado) tag.append(el('span', 'hVpTag', hCat === 'dangling' ? 'Errata confirmada' : 'Auditado'));
          const estDest = it.destino.estado === 'anulada' ? 'Norma anulada'
            : it.destino.estado === 'vigencia_agotada' ? 'Vigencia agotada' : 'Norma derogada';
          tag.append(hCat === 'inactivas'
            ? (it.categoria === 'inactive_block' ? 'Precepto derogado' : estDest)
            : (it.propia ? 'Misma norma' : 'Otra norma'));

          const ex = extracto(it.texto);
          if (ex) {
            qBox.append('«' + ex.texto);
            if (ex.fin === 'cortado') qBox.append(el('span', 'omit', '…'));
            else if (ex.fin === 'omitido') qBox.append(el('span', 'omit', ' …'));
            qBox.append('»');
          }
          if (it.nota) qBox.append(el('span', 'hNote', it.nota));
          const links = el('span', 'hRowLinks');
          const aSrc = el('a', null, 'Abrir origen en el BOE ↗');
          aSrc.href = it.urlOrigen; aSrc.target = '_blank'; aSrc.rel = 'noopener';
          links.append(aSrc);
          if (it.destino.id !== it.origen.id) {
            const aTgt = el('a', null, 'Ver norma destino en el BOE ↗');
            aTgt.href = it.urlDestino; aTgt.target = '_blank'; aTgt.rel = 'noopener';
            links.append(aTgt);
          }
          qBox.append(links);
        }

        sum.append(title, tag);
        det.append(sum, qBox);
        listEl.append(det);
      });
    }

    $('hPager').hidden = pages <= 1;
    $('hBack').disabled = hPage <= 0;
    $('hNext').disabled = hPage >= pages - 1;
    $('hPosition').textContent = total
      ? 'Página ' + (hPage + 1) + ' de ' + pages + ' · ' + fmt(start + 1) + '–' + fmt(Math.min(start + hPageSize, total)) + ' de ' + fmt(total)
      : '';
  }

  function hRenderAll() {
    hRenderCharts();
    hRenderList();
  }

  async function loadHallazgos(cat, { push = false } = {}) {
    hCat = H_CATS.includes(cat) ? cat : 'inactivas';
    hFiltro = null;
    hPage = 0;
    $('hQuery').value = '';
    document.querySelectorAll('.hCatTab').forEach(b =>
      b.setAttribute('aria-pressed', String(b.dataset.hcat === hCat))
    );
    const meta = H_META[hCat];
    $('hLinea').innerHTML = meta.linea;
    if ($('metodoHallazgosTitle')) $('metodoHallazgosTitle').textContent = meta.metodoTitle;
    if ($('metodoHallazgosBody')) $('metodoHallazgosBody').textContent = meta.metodoBody;
    if (push) pushUrl('explorador', null, '', 'hallazgos', hCat);

    const loadNote = $('hLoadNote');
    const body = $('hBody');
    const my = ++hTicket;

    if (hCache.has(hCat)) {
      loadNote.hidden = true;
      loadNote.classList.remove('alert');
      body.hidden = false;
      hItems = hCache.get(hCat);
      [hGroupsA, hGroupsB] = hComputeGroups(hCat, hItems);
      hRenderAll();
      return;
    }

    loadNote.classList.remove('alert');
    loadNote.replaceChildren(el('span', 'spin'), 'Cargando datos verificados de ' + meta.listTitle.toLowerCase() + '…');
    loadNote.hidden = false;
    body.hidden = true;
    try {
      const api = window.IndiceBOE;
      if (!api || typeof api.hallazgos !== 'function') throw new Error('Índice de hallazgos no disponible');
      const res = await api.hallazgos(hCat);
      if (my !== hTicket) return;
      hCache.set(hCat, res.items);
      hItems = res.items;
      [hGroupsA, hGroupsB] = hComputeGroups(hCat, hItems);
      loadNote.hidden = true;
      body.hidden = false;
      hRenderAll();
    } catch (err) {
      if (my !== hTicket) return;
      loadNote.classList.add('alert');
      const retry = el('button', 'retry', 'Reintentar');
      retry.type = 'button';
      retry.onclick = () => loadHallazgos(hCat, { push: false });
      loadNote.replaceChildren(el('span', null, 'No se han podido cargar los hallazgos. '), retry);
      loadNote.hidden = false;
      body.hidden = true;
      console.warn('Hallazgos:', err);
    }
  }

  /* ================================================================== *
   * 4. VÍDEO DE FONDO DE PORTADA + REPRODUCTOR MODAL
   * ================================================================== */
  const film = $('film'), player = $('player');
  const hero = $('portada'), arcs = $('arcs'), layer = arcs ? arcs.parentElement : null, hintFilm = $('filmHint');
  const fine = matchMedia('(min-width: 681px) and (hover: hover) and (pointer: fine)');
  let opener = null, inHero = false;

  function animateArcs() {
    if (!arcs || !layer) return;
    const enabled = !reduce.matches && !navigator.connection?.saveData && !arcs.error;
    if (!enabled) layer.classList.remove('playing');
    if (!enabled || document.hidden || !inHero || currentVista !== 'editorial' || player.open) {
      arcs.pause();
      return;
    }
    if (!arcs.paused) return;
    if (!arcs.hasAttribute('src')) arcs.src = film.dataset.src;
    arcs.play().catch(err => { if (err.name !== 'AbortError') layer.classList.remove('playing'); });
  }

  function initVideo() {
    if (!arcs || !player || !film) return;
    arcs.onplaying = () => layer.classList.add('playing');
    arcs.onerror = animateArcs;
    arcs.muted = true;
    new IntersectionObserver(entries => { inHero = entries[0].isIntersecting; animateArcs(); }).observe(hero);
    reduce.addEventListener('change', animateArcs);
    navigator.connection?.addEventListener?.('change', animateArcs);
    document.addEventListener('visibilitychange', animateArcs);
    player.addEventListener('close', animateArcs);

    const hideHint = () => { hero.classList.remove('overFilm'); hintFilm.hidden = true; };
    const freeSpace = e => fine.matches && (e.pointerType === 'mouse' || (!e.pointerType && e.detail > 0)) &&
      e.target.matches('#portada, .portadaCopy, .portadaActions') && !player.open;

    hero.addEventListener('pointermove', e => {
      if (!freeSpace(e)) { hideHint(); return; }
      const box = hero.getBoundingClientRect();
      hintFilm.hidden = false; hero.classList.add('overFilm');
      hintFilm.style.left = Math.min(e.clientX - box.left + 15, box.width - hintFilm.offsetWidth - 2) + 'px';
      hintFilm.style.top = Math.max(2, Math.min(e.clientY - box.top + 16, box.height - hintFilm.offsetHeight - 2)) + 'px';
    });
    hero.addEventListener('pointerleave', hideHint);
    hero.addEventListener('pointerdown', e => { if (!freeSpace(e)) hideHint(); });
    hero.addEventListener('click', e => {
      if (freeSpace(e) && !hintFilm.hidden && !window.getSelection()?.toString()) {
        hideHint(); $('watch').click();
      }
    });

    function sizeFilm() {
      const available = window.innerHeight - (window.innerHeight <= 580 ? 60 : 95);
      player.style.setProperty('--film-width', Math.max(260, Math.floor(available * 16 / 9)) + 'px');
    }
    window.addEventListener('resize', () => { if (player.open) sizeFilm(); });

    function errorFilm() {
      if (!player.open) return;
      film.hidden = true; $('videoError').hidden = false;
    }
    function showFilm(e) {
      opener = e.currentTarget;
      if (!player.showModal) { window.location.assign(film.dataset.src); return; }
      sizeFilm(); llamar('cerrar'); player.showModal(); hideHint(); animateArcs();
      player.scrollTop = 0;
      $('videoError').hidden = true; film.hidden = false;
      if (!film.hasAttribute('src') || film.error) film.src = film.dataset.src;
      if (film.ended) film.currentTime = 0;
      film.play().catch(err => {
        if (err.name !== 'AbortError' && err.name !== 'NotAllowedError') errorFilm();
      });
    }

    film.addEventListener('error', errorFilm);
    $('openIntro').onclick = $('watch').onclick = $('play').onclick = showFilm;
    $('closeFilm').onclick = () => player.close();
    player.addEventListener('click', e => {
      if (e.target !== player) return;
      const b = player.getBoundingClientRect();
      if (e.clientX < b.left || e.clientX > b.right || e.clientY < b.top || e.clientY > b.bottom) player.close();
    });
    player.addEventListener('close', () => {
      film.pause();
      $('transcript').open = false;
      opener?.focus({ preventScroll: true });
    });
  }

  /* ================================================================== *
   * 5. NAVEGACIÓN DE CABECERA Y SCROLL SPY
   * ================================================================== */
  const masthead = document.querySelector('#ed header');
  const navInicio = $('navInicio');
  const navExplorador = $('navExplorador');
  const navDatos = $('navDatos');
  const navProyecto = $('navProyecto');
  const editorialLinks = [navInicio, navDatos, navProyecto];
  const editorialDests = [$('portada'), $('datos'), $('proyecto')];
  const reader = document.scrollingElement;
  let framePending = false, barHeight = 0;

  function updateNavCurrent() {
    [navInicio, navExplorador, navDatos, navProyecto].forEach(l => l && l.removeAttribute('aria-current'));
    if (currentVista === 'explorador') {
      navExplorador.setAttribute('aria-current', 'page');
      return;
    }
    const height = window.innerHeight;
    const line = barHeight + Math.min(160, (height - barHeight) * .25);
    let active = 0;
    for (let i = 1; i < editorialDests.length; i++) {
      if (editorialDests[i] && editorialDests[i].getBoundingClientRect().top <= line) active = i;
    }
    if (reader.scrollTop > 0 && reader.scrollTop + height >= reader.scrollHeight - 2) active = editorialLinks.length - 1;
    editorialLinks[active]?.setAttribute('aria-current', 'location');
  }

  function schedulePosition() {
    if (framePending) return;
    framePending = true;
    requestAnimationFrame(() => { framePending = false; updateNavCurrent(); });
  }

  function measureHeader() {
    barHeight = getComputedStyle(masthead).position === 'sticky' ? Math.ceil(masthead.getBoundingClientRect().height) : 0;
    document.documentElement.style.setProperty('--bar-height', barHeight + 'px');
    schedulePosition();
  }

  /* ================================================================== *
   * 6. ARRANQUE
   * ================================================================== */
  function iniciar() {
    const corte = String((window.IndiceBOE && window.IndiceBOE.corte) || '').match(/^(\d{4})-(\d{2})-(\d{2})/);
    const meses = ['ene', 'feb', 'mar', 'abr', 'may', 'jun', 'jul', 'ago', 'sept', 'oct', 'nov', 'dic'];
    corteTxt = corte && meses[corte[2] - 1] ? ' a ' + (+corte[3]) + ' ' + meses[corte[2] - 1] + ' ' + corte[1] : '';

    initHeroBook();
    initCorpusInsights();
    initVideo();
    montarBuscador();

    // Controles del explorador (Citas vigentes)
    $('query').oninput = () => { page = 0; showList(); };
    $('scope').onchange = e => {
      const [dim, k] = e.target.value.split(':');
      chooseFilter(dim ? { dim, k: +k } : null);
    };
    $('pageSize').onchange = e => { pageSize = +e.target.value || 10; page = 0; showList(); };
    $('clearGroup').onclick = () => {
      chooseFilter(null);
      $('sTitle').focus({ preventScroll: true });
    };
    const subirALista = () => {
      const top = $('sources').getBoundingClientRect().top;
      if (top < barHeight) $('sources').scrollIntoView({ behavior: reduce.matches ? 'instant' : 'smooth', block: 'start' });
    };
    $('back').onclick = () => { page = Math.max(0, page - 1); showList(); subirALista(); };
    $('next').onclick = () => { page++; showList(); subirALista(); };

    // Controles del modo Hallazgos dentro del Explorador
    $('modoCitas').onclick = () => {
      if (currentModo !== 'citas') entrarExplorador({ push: true });
    };
    $('modoHallazgos').onclick = () => {
      if (currentModo !== 'hallazgos') entrarHallazgos({ cat: hCat, push: true });
    };
    document.querySelectorAll('.hCatTab').forEach(b => {
      b.onclick = () => loadHallazgos(b.dataset.hcat, { push: true });
    });
    $('hQuery').oninput = () => { hPage = 0; hRenderList(); };
    $('hScope').onchange = e => { hFiltro = e.target.value || null; hPage = 0; hRenderAll(); };
    $('hPageSize').onchange = e => { hPageSize = +e.target.value || 10; hPage = 0; hRenderList(); };
    $('hClearGroup').onclick = () => { hFiltro = null; hPage = 0; hRenderAll(); $('hListTitle').focus({ preventScroll: true }); };
    const subirAHLista = () => {
      const top = $('hSources').getBoundingClientRect().top;
      if (top < barHeight) $('hSources').scrollIntoView({ behavior: reduce.matches ? 'instant' : 'smooth', block: 'start' });
    };
    $('hBack').onclick = () => { hPage = Math.max(0, hPage - 1); hRenderList(); subirAHLista(); };
    $('hNext').onclick = () => { hPage++; hRenderList(); subirAHLista(); };
    document.querySelectorAll('[data-abrir-hallazgos]').forEach(link => {
      link.addEventListener('click', e => {
        if (e.metaKey || e.ctrlKey || e.shiftKey || e.altKey || e.button !== 0) return;
        e.preventDefault();
        entrarHallazgos({ cat: link.getAttribute('data-abrir-hallazgos'), push: true });
      });
    });

    initMetodo();

    enlazarSeleccion();

    // Entradas y salidas entre portada editorial y vista dedicada del explorador
    $('abrirExplorador').addEventListener('click', e => {
      e.preventDefault();
      entrarExplorador({ enfocarBuscador: false, push: true });
    });
    $('volverEditorial').addEventListener('click', () => {
      salirExplorador({ restaurarScroll: true, push: true });
    });
    document.querySelectorAll('[data-abrir-explorador]').forEach(btn => {
      btn.addEventListener('click', e => {
        e.preventDefault();
        entrarExplorador({ enfocarBuscador: btn.hasAttribute('data-enfocar'), push: true });
      });
    });

    // Enlaces de cabecera y pie
    $('logoLink').addEventListener('click', e => {
      if (e.metaKey || e.ctrlKey || e.shiftKey || e.altKey || e.button !== 0) return;
      e.preventDefault();
      if (currentVista === 'explorador') salirExplorador({ restaurarScroll: false, push: true });
      else window.scrollTo({ top: 0, behavior: reduce.matches ? 'instant' : 'smooth' });
    });
    navInicio.addEventListener('click', e => {
      if (e.metaKey || e.ctrlKey || e.shiftKey || e.altKey || e.button !== 0) return;
      e.preventDefault();
      if (currentVista === 'explorador') salirExplorador({ restaurarScroll: false, push: true });
      else window.scrollTo({ top: 0, behavior: reduce.matches ? 'instant' : 'smooth' });
    });
    navExplorador.addEventListener('click', e => {
      if (e.metaKey || e.ctrlKey || e.shiftKey || e.altKey || e.button !== 0) return;
      e.preventDefault();
      if (currentVista !== 'explorador') entrarExplorador({ enfocarBuscador: false, push: true });
      else window.scrollTo({ top: 0, behavior: reduce.matches ? 'instant' : 'smooth' });
    });
    for (const [link, dest] of [[navDatos, 'datos'], [navProyecto, 'proyecto']]) {
      link.addEventListener('click', e => {
        if (e.metaKey || e.ctrlKey || e.shiftKey || e.altKey || e.button !== 0) return;
        e.preventDefault();
        if (currentVista === 'explorador') salirExplorador({ destino: dest, push: true });
        else $(dest).scrollIntoView({ behavior: reduce.matches ? 'instant' : 'smooth', block: 'start' });
      });
    }
    // Atrás y adelante del navegador
    addEventListener('popstate', () => {
      const st = stateFromUrl();
      lastSearch = location.search;
      if (st.vista === 'explorador') {
        if (currentVista !== 'explorador') {
          currentVista = 'explorador';
          $('vista-editorial').hidden = true;
          $('vista-explorador').hidden = false;
          updateBackButtonLabel();
          animateArcs();
          updateNavCurrent();
          window.scrollTo({ top: 0, behavior: 'instant' });
        }
        if (st.modo === 'hallazgos') {
          applyExplorerMode('hallazgos');
          loadHallazgos(st.cat, { push: false });
          return;
        }
        applyExplorerMode('citas');
        const target = st.consulta || inicio;
        if (same(target, shown())) {
          if (pend || failed) {
            ticket++; clearTimeout(busyTimer); pend = failed = null;
            setBusy(false); note(null);
          }
          return;
        }
        load(target, { push: false, fromHistory: true });
      } else {
        if (currentVista === 'explorador') {
          salirExplorador({ restaurarScroll: true, push: false });
        }
      }
    });

    // Inicialización de gráficas de Datos
    if (typeof window.__initDatosB === 'function') {
      drawDataFn = window.__initDatosB();
    }

    // Estado inicial según URL
    const initial = stateFromUrl();
    if (initial.vista === 'explorador') {
      currentVista = 'explorador';
      $('vista-editorial').hidden = true;
      $('vista-explorador').hidden = false;
      updateBackButtonLabel();
      computeGroups(); renderResultHeader(); renderQueryChart(); showList();
      if (initial.modo === 'hallazgos') {
        applyExplorerMode('hallazgos');
        loadHallazgos(initial.cat, { push: false });
      } else {
        applyExplorerMode('citas');
        load(initial.consulta || inicio, { push: false });
      }
    } else {
      currentVista = 'editorial';
      $('vista-editorial').hidden = false;
      $('vista-explorador').hidden = true;
      if (typeof drawDataFn === 'function') drawDataFn();
      // Precarga discreta del ejemplo en el explorador para que la entrada sea instantánea
      computeGroups(); renderResultHeader(); renderQueryChart(); showList();
      load(inicio, { push: false });
    }

    measureHeader();
    new ResizeObserver(measureHeader).observe(masthead);
    new ResizeObserver(schedulePosition).observe($('ed'));
    window.addEventListener('scroll', schedulePosition, { passive: true });
    window.addEventListener('resize', measureHeader);
  }

  window.__startAlternativaB = iniciar;
})();


/* Gráficas de la sección Datos (conservadas íntegras del original) */
window.__initDatosB = function () {
const rows=[[1882,1,221,["BOE-A-1882-6036","Real Decreto de 14 de septiembre de 1882 por el que se aprueba la Ley ","artículo 124",4,"as124"]],[1882,2,62,["BOE-A-1882-6036","Real Decreto de 14 de septiembre de 1882 por el que se aprueba la Ley ","artículo 801",7,"as801"]],[1882,3,23,["BOE-A-1882-6036","Real Decreto de 14 de septiembre de 1882 por el que se aprueba la Ley ","artículo 800",6,"as800"]],[1882,4,7,["BOE-A-1882-6036","Real Decreto de 14 de septiembre de 1882 por el que se aprueba la Ley ","artículo 282 bis",6,"a282bis"]],[1882,5,3,["BOE-A-1882-6036","Real Decreto de 14 de septiembre de 1882 por el que se aprueba la Ley ","artículo 109",5,"a109"]],[1882,8,3,["BOE-A-1882-6036","Real Decreto de 14 de septiembre de 1882 por el que se aprueba la Ley ","artículo 579",12,"a579"]],[1885,1,25,["BOE-A-1885-6627","Real Decreto de 22 de agosto de 1885 por el que se publica el Código d","artículo 221",2,"art221"]],[1885,2,11,["BOE-A-1885-6627","Real Decreto de 22 de agosto de 1885 por el que se publica el Código d","artículo 5",4,"art5"]],[1885,3,8,["BOE-A-1885-6627","Real Decreto de 22 de agosto de 1885 por el que se publica el Código d","artículo 28",6,"art28"]],[1885,4,5,["BOE-A-1885-6627","Real Decreto de 22 de agosto de 1885 por el que se publica el Código d","artículo 48",6,"art48"]],[1885,5,2,["BOE-A-1885-6627","Real Decreto de 22 de agosto de 1885 por el que se publica el Código d","artículo 18",6,"art18"]],[1885,6,1,["BOE-A-1885-6627","Real Decreto de 22 de agosto de 1885 por el que se publica el Código d","artículo 21",6,"art21"]],[1885,7,1,["BOE-A-1885-6627","Real Decreto de 22 de agosto de 1885 por el que se publica el Código d","artículo 43",7,"art43"]],[1885,9,1,["BOE-A-1885-6627","Real Decreto de 22 de agosto de 1885 por el que se publica el Código d","artículo 49",17,"art49"]],[1885,101,1,["BOE-A-1885-6627","Real Decreto de 22 de agosto de 1885 por el que se publica el Código d","artículo 42",222,"art42"]],[1889,1,268,["BOE-A-1889-4763","Real Decreto de 24 de julio de 1889 por el que se publica el Código Ci","artículo 194",5,"art194"]],[1889,2,67,["BOE-A-1889-4763","Real Decreto de 24 de julio de 1889 por el que se publica el Código Ci","artículo 107",4,"art107"]],[1889,3,21,["BOE-A-1889-4763","Real Decreto de 24 de julio de 1889 por el que se publica el Código Ci","artículo 193",6,"art193"]],[1889,4,9,["BOE-A-1889-4763","Real Decreto de 24 de julio de 1889 por el que se publica el Código Ci","artículo 1057",6,"art1057"]],[1889,5,7,["BOE-A-1889-4763","Real Decreto de 24 de julio de 1889 por el que se publica el Código Ci","artículo 39",6,"art39"]],[1889,6,8,["BOE-A-1889-4763","Real Decreto de 24 de julio de 1889 por el que se publica el Código Ci","artículo 172",11,"art172"]],[1889,7,3,["BOE-A-1889-4763","Real Decreto de 24 de julio de 1889 por el que se publica el Código Ci","artículo 9",10,"art9"]],[1889,8,1,["BOE-A-1889-4763","Real Decreto de 24 de julio de 1889 por el que se publica el Código Ci","artículo 396",19,"art396"]],[1889,10,2,["BOE-A-1889-4763","Real Decreto de 24 de julio de 1889 por el que se publica el Código Ci","artículo 1227",13,"art1227"]],[1889,11,1,["BOE-A-1889-4763","Real Decreto de 24 de julio de 1889 por el que se publica el Código Ci","artículo 158",14,"art158"]],[1889,16,1,["BOE-A-1889-4763","Real Decreto de 24 de julio de 1889 por el que se publica el Código Ci","artículo 2",16,"art2"]],[1960,1,26,["BOE-A-1960-10905","Ley 48/1960","artículo 18",3,"adieciocho"]],[1960,2,4,["BOE-A-1960-10905","Ley 48/1960","artículo 59",2,"acincuentaynueve"]],[1960,3,6,["BOE-A-1960-10906","Ley 49/1960","artículo 9",4,"anoveno"]],[1960,4,1,["BOE-A-1960-10905","Ley 48/1960","artículo 11",4,"aonce"]],[1960,6,1,["BOE-A-1960-10905","Ley 48/1960","artículo 151",6,"acientocincuentayuno"]],[1960,8,2,["BOE-A-1960-10906","Ley 49/1960","artículo 5",16,"aquinto"]],[1960,9,1,["BOE-A-1960-10906","Ley 49/1960","artículo 17",11,"adiecisiete"]],[1962,1,4,["BOE-A-1962-13415","Ley 37/1962","artículo 1",1,"aprimero"]],[1964,1,17,["BOE-A-1964-7544","Ley 25/1964","artículo 45",3,"acuarentaycinco"]],[1964,2,3,["BOE-A-1964-7544","Ley 25/1964","artículo 57",3,"acincuentaysiete"]],[1964,4,1,["BOE-A-1964-7544","Ley 25/1964","artículo 28",6,"aveintiocho"]],[1964,5,1,["BOE-A-1964-7544","Ley 25/1964","artículo 38 bis",10,"atreintayochobis"]],[1964,7,1,["BOE-A-1964-7544","Ley 25/1964","artículo 2",8,"asegundo"]],[1967,1,2,["BOE-A-1967-5592","Ley 17/1967","artículo 2",1,"asegundo"]],[1970,1,10,["BOE-A-1970-369","Ley 1/1970","artículo 18",2,"ar-18"]],[1970,4,2,["BOE-A-1970-738","Ley 10/1970","artículo 1",4,"aprimero"]],[1971,1,1,["BOE-A-1971-778","Ley 21/1971","artículo 2",1,"as"]],[1972,1,9,["BOE-A-1972-693","Ley 8/1972","artículo 12",2,"adoce"]],[1972,2,4,["BOE-A-1972-693","Ley 8/1972","artículo 25",5,"aveinticinco"]],[1972,3,1,["BOE-A-1972-693","Ley 8/1972","artículo 2",3,"asegundo"]],[1972,4,1,["BOE-A-1972-693","Ley 8/1972","artículo 8",5,"aoctavo"]],[1972,19,1,["BOE-A-1972-1094","Ley 30/1972","artículo 28",20,"aveintiocho"]],[1973,1,2,["BOE-A-1973-1018","Ley 22/1973","artículo 3",3,"atercero"]],[1973,3,1,["BOE-A-1973-1018","Ley 22/1973","artículo 76",3,"asetentayseis"]],[1974,1,1,["BOE-A-1974-289","Ley 2/1974","artículo 8",1,"a8"]],[1974,2,2,["BOE-A-1974-289","Ley 2/1974","artículo 14",2,"a14"]],[1974,3,1,["BOE-A-1974-289","Ley 2/1974","artículo 4",3,"a4"]],[1974,5,1,["BOE-A-1974-289","Ley 2/1974","artículo 15",6,"a15"]],[1974,6,2,["BOE-A-1974-289","Ley 2/1974","artículo 1",6,"a1"]],[1974,7,1,["BOE-A-1974-289","Ley 2/1974","artículo 2",12,"a2"]],[1974,10,3,["BOE-A-1974-289","Ley 2/1974","artículo 13",30,"a13"]],[1974,13,1,["BOE-A-1974-289","Ley 2/1974","artículo 3",19,"a3"]],[1974,14,1,["BOE-A-1974-289","Ley 2/1974","artículo 11",20,"a11"]],[1974,20,1,["BOE-A-1974-289","Ley 2/1974","artículo 5",41,"a5"]],[1974,21,1,["BOE-A-1974-289","Ley 2/1974","artículo 6",23,"a6"]],[1975,1,19,["BOE-A-1975-5295","Ley 11/1975","artículo 8",2,"aoctavo"]],[1975,2,3,["BOE-A-1975-9248","Ley 17/1975","artículo 5",3,"aquinto"]],[1975,3,1,["BOE-A-1975-9248","Ley 17/1975","artículo 4",4,"acuao"]],[1975,4,1,["BOE-A-1975-9248","Ley 17/1975","artículo 11",7,"aundecimo"]],[1976,1,7,["BOE-A-1976-24912","Real Decreto 2783/1976","artículo 1",1,"aprimero"]],[1976,2,2,["BOE-A-1976-10593","Ley 19/1976","artículo 2",2,"asegundo"]],[1976,3,1,["BOE-A-1976-19786","Real Decreto 2362/1976","artículo 16",3,"a16"]],[1977,1,19,["BOE-A-1977-24937","Ley 46/1977","artículo 11 bis",2,"aoncebis"]],[1977,2,2,["BOE-A-1977-7546","Real Decreto 444/1977","artículo 6",3,"a6"]],[1977,3,2,["BOE-A-1977-23050","Real Decreto 2398/1977","artículo 1",3,"aprimero"]],[1977,33,1,["BOE-A-1977-5883","Real Decreto-ley 16/1977","artículo 3",34,"atercero"]],[1978,1,39,["BOE-A-1978-31229","Constitución Española.","artículo 90",8,"a90"]],[1978,2,20,["BOE-A-1978-31229","Constitución Española.","artículo 151",6,"a151"]],[1978,3,13,["BOE-A-1978-31229","Constitución Española.","artículo 116",6,"a116"]],[1978,4,18,["BOE-A-1978-31229","Constitución Española.","artículo 94",12,"a94"]],[1978,5,12,["BOE-A-1978-31229","Constitución Española.","artículo 65",12,"a65"]],[1978,6,10,["BOE-A-1978-31229","Constitución Española.","artículo 161",10,"a161"]],[1978,7,6,["BOE-A-1978-31229","Constitución Española.","artículo 132",12,"a132"]],[1978,8,4,["BOE-A-1978-31229","Constitución Española.","artículo 10",8,"a10"]],[1978,9,4,["BOE-A-1978-31229","Constitución Española.","artículo 22",12,"a22"]],[1978,10,3,["BOE-A-1978-31229","Constitución Española.","artículo 139",11,"a139"]],[1978,11,1,["BOE-A-1978-31229","Constitución Española.","artículo 29",12,"a29"]],[1978,12,2,["BOE-A-1978-31229","Constitución Española.","artículo 140",13,"a140"]],[1978,13,2,["BOE-A-1978-31229","Constitución Española.","artículo 87",18,"a87"]],[1978,14,1,["BOE-A-1978-31229","Constitución Española.","artículo 158",20,"a158"]],[1978,15,5,["BOE-A-1978-31229","Constitución Española.","artículo 157",54,"a157"]],[1978,17,1,["BOE-A-1978-31229","Constitución Española.","artículo 131",25,"a131"]],[1978,19,1,["BOE-A-1978-31229","Constitución Española.","artículo 20",22,"a20"]],[1978,26,3,["BOE-A-1978-31229","Constitución Española.","artículo 18",40,"a18"]],[1978,39,1,["BOE-A-1978-31229","Constitución Española.","artículo 150",48,"a150"]],[1978,44,1,["BOE-A-1978-31229","Constitución Española.","artículo 72",45,"a72"]],[1978,150,1,["BOE-A-1978-31229","Constitución Española.","artículo 27",159,"a27"]],[1978,2423,1,["BOE-A-1978-31229","Constitución Española.","artículo 149",3880,"a149"]],[1979,1,56,["BOE-A-1979-1217","Real Decreto 3148/1978","artículo 16",2,"adieciseis"]],[1979,2,4,["BOE-A-1979-870","Ley 87/1978","artículo 11",2,"a11"]],[1979,3,2,["BOE-A-1979-23768","Ley 16/1979","artículo 5",4,"a5"]],[1979,7,1,["BOE-A-1979-23768","Ley 16/1979","artículo 6",7,"a6"]],[1979,15,1,["BOE-A-1979-23317","Ley 5/1979","artículo 4",17,"ac"]],[1980,1,54,["BOE-A-1980-8648","Ley Orgánica 3/1980","artículo 23",3,"aveintitres"]],[1980,2,19,["BOE-A-1980-22501","Ley 50/1980","artículo 20",5,"aveinte"]],[1980,3,9,["BOE-A-1980-21166","Ley Orgánica 8/1980","artículo 24",5,"avigesimocuarto"]],[1980,4,4,["BOE-A-1980-22501","Ley 50/1980","artículo 22",7,"aveintidos"]],[1980,5,1,["BOE-A-1980-22501","Ley 50/1980","artículo 10",7,"adiez"]],[1980,6,3,["BOE-A-1980-21166","Ley Orgánica 8/1980","artículo 14",9,"adecimocuarto"]],[1980,7,2,["BOE-A-1980-21166","Ley Orgánica 8/1980","artículo 6",9,"asexto"]],[1980,8,1,["BOE-A-1980-8650","Ley 15/1980","artículo 2",24,"a2"]],[1980,10,2,["BOE-A-1980-8648","Ley Orgánica 3/1980","artículo 22",17,"aveintidos"]],[1980,12,1,["BOE-A-1980-14756","Ley 35/1980","artículo 17",12,"ad-4"]],[1980,17,1,["BOE-A-1980-21166","Ley Orgánica 8/1980","artículo 20",17,"avigesimo"]],[1980,18,1,["BOE-A-1980-21166","Ley Orgánica 8/1980","artículo 19",18,"adecimonoveno"]],[1981,1,13,["BOE-A-1981-14095","Real Decreto 1201/1981","artículo 108",2,"a108"]],[1981,2,1,["BOE-A-1981-25101","Ley 38/1981","artículo 2",2,"as"]],[1982,1,67,["BOE-A-1982-11584","Ley Orgánica 2/1982","artículo 4",4,"acuarto"]],[1982,2,13,["BOE-A-1982-15230","Ley 23/1982","artículo 9",3,"anoveno"]],[1982,3,5,["BOE-A-1982-837","Ley 50/1981","artículo 36",8,"atreintayseis"]],[1982,4,3,["BOE-A-1982-9070","Real Decreto 726/1982","artículo 6",5,"a6"]],[1982,5,2,["BOE-A-1982-837","Ley 50/1981","artículo 14",9,"acatorce"]],[1983,1,86,["BOE-A-1983-19653","Ley 9/1983","artículo 2",2,"a2"]],[1983,2,12,["BOE-A-1983-31093","Ley 19/1983","artículo 2",3,"asegundo"]],[1983,3,6,["BOE-A-1983-28126","Ley 16/1983","artículo 3",4,"atercero"]],[1984,1,45,["BOE-A-1984-4850","Real Decreto 383/1984","artículo 43",2,"a43"]],[1984,2,9,["BOE-A-1984-17387","Ley 30/1984","artículo 33",4,"atreintaytres"]],[1984,3,8,["BOE-A-1984-28337","Ley 50/1984","artículo 24",4,"aveinticuatro"]],[1984,5,1,["BOE-A-1984-17387","Ley 30/1984","artículo 18",6,"adieciocho"]],[1984,6,1,["BOE-A-1984-17387","Ley 30/1984","artículo 22",9,"aveintidos"]],[1984,8,1,["BOE-A-1984-28337","Ley 50/1984","artículo 16",8,"adieciseis"]],[1984,11,1,["BOE-A-1984-17004","Ley 27/1984","artículo 9",11,"anoveno"]],[1984,13,1,["BOE-A-1984-17387","Ley 30/1984","artículo 15",17,"aquince"]],[1984,16,1,["BOE-A-1984-17387","Ley 30/1984","artículo 21",19,"aveintiuno"]],[1984,17,1,["BOE-A-1984-17387","Ley 30/1984","artículo 1",18,"auno"]],[1984,21,2,["BOE-A-1984-17387","Ley 30/1984","artículo 30",28,"atreinta"]],[1984,24,1,["BOE-A-1984-17387","Ley 30/1984","artículo 20",29,"aveinte"]],[1984,29,1,["BOE-A-1984-17387","Ley 30/1984","artículo 23",43,"aveintitres"]],[1984,33,1,["BOE-A-1984-17387","Ley 30/1984","artículo 29",60,"aveintinueve"]],[1984,36,1,["BOE-A-1984-28337","Ley 50/1984","artículo 13",41,"atrece"]],[1984,37,1,["BOE-A-1984-14938","Ley 24/1984","artículo 1",38,"ap"]],[1984,41,1,["BOE-A-1984-17387","Ley 30/1984","artículo 25",70,"aveinticinco"]],[1985,1,371,["BOE-A-1985-12666","Ley Orgánica 6/1985","artículo 160",16,"acientosesenta"]],[1985,2,150,["BOE-A-1985-12666","Ley Orgánica 6/1985","artículo 439 quinque",9,"ac-8"]],[1985,3,83,["BOE-A-1985-5392","Ley 7/1985","artículo 92",7,"a92"]],[1985,4,38,["BOE-A-1985-151","Ley 53/1984","artículo 1",8,"aprimero"]],[1985,5,14,["BOE-A-1985-12666","Ley Orgánica 6/1985","artículo 230",9,"adoscientostreinta"]],[1985,6,23,["BOE-A-1985-12666","Ley Orgánica 6/1985","artículo 152",21,"acientocincuentaydos"]],[1985,7,4,["BOE-A-1985-12534","Ley 16/1985","artículo 57",14,"acincuentaysiete"]],[1985,8,3,["BOE-A-1985-5392","Ley 7/1985","artículo 36",13,"a36"]],[1985,9,2,["BOE-A-1985-12666","Ley Orgánica 6/1985","artículo 61",20,"asesentayuno"]],[1985,10,1,["BOE-A-1985-5392","Ley 7/1985","artículo 25",12,"a25"]],[1985,13,1,["BOE-A-1985-12666","Ley Orgánica 6/1985","artículo 101",13,"acientouno"]],[1985,14,1,["BOE-A-1985-5392","Ley 7/1985","artículo 3",16,"a3"]],[1985,15,1,["BOE-A-1985-16660","Ley Orgánica 11/1985","artículo 7",24,"aseptimo"]],[1985,16,1,["BOE-A-1985-5392","Ley 7/1985","artículo 84",19,"a84"]],[1985,18,1,["BOE-A-1985-16660","Ley Orgánica 11/1985","artículo 6",26,"asexto"]],[1986,1,195,["BOE-A-1986-10638","Real Decreto 849/1986","artículo 184",13,"a184"]],[1986,2,53,["BOE-A-1986-10638","Real Decreto 849/1986","artículo 259 ter",13,"a259ter"]],[1986,3,13,["BOE-A-1986-10638","Real Decreto 849/1986","artículo 251",9,"a251"]],[1986,4,8,["BOE-A-1986-10499","Ley 14/1986","artículo 105",9,"acientocinco"]],[1986,5,5,["BOE-A-1986-10499","Ley 14/1986","artículo 8",5,"aocho"]],[1986,6,3,["BOE-A-1986-10499","Ley 14/1986","artículo 31",8,"atreintayuno"]],[1986,7,2,["BOE-A-1986-10499","Ley 14/1986","artículo 36",7,"atreintayseis"]],[1986,8,2,["BOE-A-1986-10499","Ley 14/1986","artículo 102",10,"acientodos"]],[1986,9,1,["BOE-A-1986-10499","Ley 14/1986","artículo 38",11,"atreintayocho"]],[1986,11,1,["BOE-A-1986-10499","Ley 14/1986","artículo 10",11,"adiez"]],[1986,13,1,["BOE-A-1986-9865","Real Decreto Legislativo 781/1986","artículo 153",13,"art153"]],[1986,14,1,["BOE-A-1986-10499","Ley 14/1986","artículo 26",14,"aveintiseis"]],[1986,20,1,["BOE-A-1986-10499","Ley 14/1986","artículo 35",99,"atreintaycinco"]],[1986,23,1,["BOE-A-1986-9865","Real Decreto Legislativo 781/1986","artículo 126",23,"art126"]],[1986,41,1,["BOE-A-1986-10499","Ley 14/1986","artículo 40",52,"acuarenta"]],[1987,1,132,["BOE-A-1987-9217","Real Decreto 505/1987","artículo 12",9,"a12"]],[1987,2,58,["BOE-A-1987-17803","Ley 16/1987","artículo 142",21,"a142"]],[1987,3,23,["BOE-A-1987-17803","Ley 16/1987","artículo 53",8,"a53"]],[1987,4,12,["BOE-A-1987-17803","Ley 16/1987","artículo 43",19,"a43"]],[1987,5,2,["BOE-A-1987-17803","Ley 16/1987","artículo 1",6,"a1"]],[1987,6,5,["BOE-A-1987-17803","Ley 16/1987","artículo 140",75,"a140"]],[1987,7,3,["BOE-A-1987-17803","Ley 16/1987","artículo 141",60,"a141"]],[1987,8,3,["BOE-A-1987-12636","Real Decreto Legislativo 670/1987","artículo 41",10,"a41"]],[1987,9,3,["BOE-A-1987-28141","Ley 29/1987","artículo 22",13,"a22"]],[1987,13,1,["BOE-A-1987-12636","Real Decreto Legislativo 670/1987","artículo 23",13,"a23"]],[1987,18,1,["BOE-A-1987-28141","Ley 29/1987","artículo 20",20,"a20"]],[1987,22,1,["BOE-A-1987-12636","Real Decreto Legislativo 670/1987","artículo 3",29,"a3"]],[1987,24,1,["BOE-A-1987-12636","Real Decreto Legislativo 670/1987","artículo 30",38,"a30"]],[1987,33,1,["BOE-A-1987-12636","Real Decreto Legislativo 670/1987","artículo 27",44,"a27"]],[1987,36,1,["BOE-A-1987-28404","Ley 33/1987","artículo 33",53,"a3-5"]],[1988,1,135,["BOE-A-1988-18762","Ley 22/1988","artículo 44",10,"a44"]],[1988,2,29,["BOE-A-1988-18762","Ley 22/1988","artículo 25",11,"a25"]],[1988,3,9,["BOE-A-1988-29622","Ley 38/1988","artículo 20",8,"a20"]],[1988,4,3,["BOE-A-1988-29563","Ley 37/1988","artículo 104",4,"a1-16"]],[1988,5,2,["BOE-A-1988-18762","Ley 22/1988","artículo 84",9,"a84"]],[1988,6,2,["BOE-A-1988-29563","Ley 37/1988","artículo 37",7,"a3-9"]],[1988,7,2,["BOE-A-1988-8678","Ley 7/1988","artículo 93",7,"a93"]],[1988,16,1,["BOE-A-1988-29563","Ley 37/1988","artículo 22",16,"a2-4"]],[1988,20,1,["BOE-A-1988-29563","Ley 37/1988","artículo 42",64,"a4-4"]],[1989,1,80,["BOE-A-1989-12296","Ley 13/1989","artículo 9",4,"anoveno"]],[1989,2,14,["BOE-A-1989-12296","Ley 13/1989","artículo 4",6,"acuao"]],[1989,3,9,["BOE-A-1989-10767","Ley 12/1989","artículo 7",4,"a7"]],[1989,4,5,["BOE-A-1989-8508","Ley 8/1989","artículo 19",7,"a19"]],[1989,5,2,["BOE-A-1989-12296","Ley 13/1989","artículo 7",6,"aseptimo"]],[1989,6,2,["BOE-A-1989-8508","Ley 8/1989","artículo 7",12,"a7"]],[1989,8,1,["BOE-A-1989-19704","Real Decreto 1027/1989","artículo 4",9,"a4"]],[1989,9,1,["BOE-A-1989-28112","Real Decreto 1427/1989","artículo 2",9,"art2"]],[1989,23,1,["BOE-A-1989-8508","Ley 8/1989","artículo 9",41,"a9"]],[1990,1,83,["BOE-A-1990-31180","Ley 31/1990","artículo 99",5,"a99"]],[1990,2,14,["BOE-A-1990-2613","Real Decreto 110/1990","artículo 3",4,"a3"]],[1990,3,5,["BOE-A-1990-9664","Real Decreto 500/1990","artículo 18",5,"art18"]],[1990,5,1,["BOE-A-1990-15347","Ley 4/1990","artículo 82",9,"a82"]],[1990,6,1,["BOE-A-1990-30735","Ley 20/1990","artículo 13",6,"art13"]],[1990,7,5,["BOE-A-1990-24442","Real Decreto 1211/1990","artículo 123",10,"a123"]],[1990,15,1,["BOE-A-1990-31180","Ley 31/1990","artículo 33",15,"a33"]],[1990,22,1,["BOE-A-1990-15347","Ley 4/1990","artículo 37",93,"a37"]],[1990,43,1,["BOE-A-1990-31180","Ley 31/1990","artículo 103",49,"a103"]],[1991,1,86,["BOE-A-1991-15528","Ley 21/1991","artículo 7",6,"aseptimo"]],[1991,2,30,["BOE-A-1991-15528","Ley 21/1991","artículo 2",4,"asegundo"]],[1991,3,17,["BOE-A-1991-30763","Real Decreto 1816/1991","artículo 2",7,"art2"]],[1991,4,7,["BOE-A-1991-14463","Ley 20/1991","artículo 63",8,"a63"]],[1991,5,3,["BOE-A-1991-14463","Ley 20/1991","artículo 94",10,"a94"]],[1991,6,1,["BOE-A-1991-14463","Ley 20/1991","artículo 17",10,"a17"]],[1991,7,4,["BOE-A-1991-14463","Ley 20/1991","artículo 27",11,"a27"]],[1991,8,1,["BOE-A-1991-14463","Ley 20/1991","artículo 22",16,"a22"]],[1991,10,1,["BOE-A-1991-14463","Ley 20/1991","artículo 10",13,"a10"]],[1991,13,1,["BOE-A-1991-14392","Ley 19/1991","artículo 4",21,"a4"]],[1991,15,1,["BOE-A-1991-14392","Ley 19/1991","artículo 37",15,"a37"]],[1992,1,150,["BOE-A-1992-25817","Ley Orgánica 7/1992","artículo 1",5,"a1"]],[1992,2,48,["BOE-A-1992-28740","Ley 37/1992","artículo 94",4,"a94"]],[1992,3,38,["BOE-A-1992-28925","Real Decreto 1624/1992","artículo 63",8,"a63"]],[1992,4,14,["BOE-A-1992-28740","Ley 37/1992","artículo 170",6,"a170"]],[1992,5,12,["BOE-A-1992-28925","Real Decreto 1624/1992","artículo 30",15,"a30"]],[1992,6,9,["BOE-A-1992-17363","Ley 21/1992","artículo 3",7,"a3"]],[1992,7,11,["BOE-A-1992-28740","Ley 37/1992","artículo 119 bis",11,"a119bis"]],[1992,8,3,["BOE-A-1992-17363","Ley 21/1992","artículo 12",11,"a12"]],[1992,9,7,["BOE-A-1992-28741","Ley 38/1992","artículo 52 ter",15,"a52ter"]],[1992,10,2,["BOE-A-1992-28741","Ley 38/1992","artículo 66",14,"a66"]],[1992,11,4,["BOE-A-1992-28740","Ley 37/1992","artículo 80",22,"a80"]],[1992,12,4,["BOE-A-1992-28740","Ley 37/1992","artículo 70",19,"a70"]],[1992,13,1,["BOE-A-1992-28741","Ley 38/1992","artículo 52 bis",43,"a52bis"]],[1992,15,1,["BOE-A-1992-28740","Ley 37/1992","artículo 84",17,"a84"]],[1992,16,1,["BOE-A-1992-17363","Ley 21/1992","artículo 16",16,"a16"]],[1992,26,1,["BOE-A-1992-28741","Ley 38/1992","artículo 50",54,"a50"]],[1992,28,1,["BOE-A-1992-28740","Ley 37/1992","artículo 121",34,"a121"]],[1992,29,1,["BOE-A-1992-28740","Ley 37/1992","artículo 20",48,"a20"]],[1992,35,1,["BOE-A-1992-28740","Ley 37/1992","artículo 91",51,"a91"]],[1993,1,40,["BOE-A-1993-20613","Real Decreto 1027/1993","artículo 3",2,"a3"]],[1993,2,13,["BOE-A-1993-25359","Real Decreto Legislativo 1/1993","artículo 33",4,"a33"]],[1993,3,7,["BOE-A-1993-17031","Real Decreto 853/1993","artículo 3",4,"a3"]],[1993,4,4,["BOE-A-1993-25359","Real Decreto Legislativo 1/1993","artículo 31",5,"a31"]],[1993,13,1,["BOE-A-1993-13435","Real Decreto 677/1993","artículo 15",13,"a15"]],[1993,24,1,["BOE-A-1993-13435","Real Decreto 677/1993","artículo 4",24,"a4"]],[1993,27,1,["BOE-A-1993-25359","Real Decreto Legislativo 1/1993","artículo 43",27,"a43"]],[1993,31,1,["BOE-A-1993-25359","Real Decreto Legislativo 1/1993","artículo 45",37,"a45"]],[1994,1,109,["BOE-A-1994-15794","Ley 19/1994","artículo 47",2,"a47"]],[1994,2,38,["BOE-A-1994-28967","Ley 41/1994","artículo 90",4,"a90"]],[1994,3,29,["BOE-A-1994-15794","Ley 19/1994","artículo 31",10,"a31"]],[1994,4,9,["BOE-A-1994-12553","Ley 13/1994","artículo 13",7,"a13"]],[1994,5,8,["BOE-A-1994-12554","Ley 14/1994","artículo 2",10,"a2"]],[1994,6,9,["BOE-A-1994-15794","Ley 19/1994","artículo 25",25,"a25"]],[1994,8,2,["BOE-A-1994-26003","Ley 29/1994","artículo 9",10,"a9"]],[1994,10,1,["BOE-A-1994-15794","Ley 19/1994","artículo 8",11,"a8"]],[1994,23,1,["BOE-A-1994-15794","Ley 19/1994","artículo 27",71,"a27"]],[1994,28,1,["BOE-A-1994-12553","Ley 13/1994","artículo 4",28,"a4"]],[1995,1,376,["BOE-A-1995-25444","Ley Orgánica 10/1995","artículo 463",3,"a463"]],[1995,2,160,["BOE-A-1995-25444","Ley Orgánica 10/1995","artículo 571",7,"a571"]],[1995,3,95,["BOE-A-1995-24292","Ley 31/1995","artículo 31",9,"a31"]],[1995,4,34,["BOE-A-1995-24292","Ley 31/1995","artículo 9",15,"a9"]],[1995,5,17,["BOE-A-1995-18266","Real Decreto 1165/1995","artículo 26",10,"a26"]],[1995,6,8,["BOE-A-1995-25444","Ley Orgánica 10/1995","artículo 89",11,"a89"]],[1995,7,6,["BOE-A-1995-25444","Ley Orgánica 10/1995","artículo 318 bis",11,"a318bis"]],[1995,8,3,["BOE-A-1995-24292","Ley 31/1995","artículo 24",9,"a24"]],[1995,9,1,["BOE-A-1995-25444","Ley Orgánica 10/1995","artículo 173",14,"a173"]],[1995,10,2,["BOE-A-1995-16257","Ley 19/1995","artículo 2",19,"a2"]],[1995,11,2,["BOE-A-1995-24292","Ley 31/1995","artículo 23",25,"a23"]],[1995,12,1,["BOE-A-1995-24292","Ley 31/1995","artículo 18",18,"a18"]],[1995,13,2,["BOE-A-1995-24292","Ley 31/1995","artículo 16",19,"a16"]],[1995,24,1,["BOE-A-1995-24292","Ley 31/1995","artículo 26",31,"a26"]],[1996,1,186,["BOE-A-1996-750","Ley 1/1996","artículo 10",4,"a10"]],[1996,2,61,["BOE-A-1996-29117","Ley 13/1996","artículo 178",10,"a178"]],[1996,3,24,["BOE-A-1996-750","Ley 1/1996","artículo 20",6,"a20"]],[1996,4,9,["BOE-A-1996-1072","Ley 7/1996","artículo 17",9,"a17"]],[1996,5,2,["BOE-A-1996-29117","Ley 13/1996","artículo 94",13,"a94"]],[1996,6,2,["BOE-A-1996-750","Ley 1/1996","artículo 6",10,"a6"]],[1996,7,3,["BOE-A-1996-29117","Ley 13/1996","artículo 97",31,"a97"]],[1996,11,2,["BOE-A-1996-1579","Real Decreto 2064/1995","artículo 33",11,"a33"]],[1996,13,1,["BOE-A-1996-13002","Real Decreto-ley 7/1996","artículo 20",15,"a20"]],[1996,21,1,["BOE-A-1996-13002","Real Decreto-ley 7/1996","artículo 5",38,"a5"]],[1996,31,1,["BOE-A-1996-1579","Real Decreto 2064/1995","artículo 32",31,"a32"]],[1997,1,138,["BOE-A-1997-28053","Ley 66/1997","artículo 116",6,"a116"]],[1997,2,54,["BOE-A-1997-28053","Ley 66/1997","artículo 56",4,"a56"]],[1997,3,18,["BOE-A-1997-25336","Ley 50/1997","artículo 6",12,"a6"]],[1997,4,15,["BOE-A-1997-27817","Real Decreto 2019/1997","artículo 7",10,"a7"]],[1997,5,9,["BOE-A-1997-25340","Ley 54/1997","artículo 12",13,"a12"]],[1997,6,3,["BOE-A-1997-27817","Real Decreto 2019/1997","artículo 9",10,"a9"]],[1997,7,3,["BOE-A-1997-27817","Real Decreto 2019/1997","artículo 4",12,"a4"]],[1997,8,1,["BOE-A-1997-25340","Ley 54/1997","artículo 16",10,"a16"]],[1997,9,2,["BOE-A-1997-25340","Ley 54/1997","artículo 30",22,"a30"]],[1997,11,1,["BOE-A-1997-25340","Ley 54/1997","artículo 9",13,"a9"]],[1997,15,1,["BOE-A-1997-1853","Real Decreto 39/1997","artículo 37",25,"a37"]],[1997,17,1,["BOE-A-1997-1853","Real Decreto 39/1997","artículo 5",18,"a5"]],[1997,19,1,["BOE-A-1997-25336","Ley 50/1997","artículo 24",22,"a24"]],[1997,35,1,["BOE-A-1997-25336","Ley 50/1997","artículo 26",46,"a26"]],[1998,1,213,["BOE-A-1998-29658","Real Decreto 2668/1998","artículo 9",4,"a9"]],[1998,2,60,["BOE-A-1998-10407","Ley 13/1998","artículo 1",9,"a1"]],[1998,3,29,["BOE-A-1998-30155","Ley 50/1998","artículo 61",8,"a61"]],[1998,4,18,["BOE-A-1998-23284","Ley 34/1998","artículo 50",11,"a50"]],[1998,5,12,["BOE-A-1998-23284","Ley 34/1998","artículo 91",7,"a91"]],[1998,6,11,["BOE-A-1998-10407","Ley 13/1998","artículo 5",12,"a5"]],[1998,7,6,["BOE-A-1998-23284","Ley 34/1998","artículo 63",11,"a63"]],[1998,8,5,["BOE-A-1998-10407","Ley 13/1998","artículo 4",19,"a4"]],[1998,9,3,["BOE-A-1998-30155","Ley 50/1998","artículo 71",13,"a71"]],[1998,10,4,["BOE-A-1998-23284","Ley 34/1998","artículo 43",17,"a43"]],[1998,12,2,["BOE-A-1998-23284","Ley 34/1998","artículo 109",14,"a109"]],[1998,13,4,["BOE-A-1998-23284","Ley 34/1998","artículo 42",18,"a42"]],[1998,14,1,["BOE-A-1998-23284","Ley 34/1998","artículo 59",16,"a59"]],[1998,18,1,["BOE-A-1998-16718","Ley 29/1998","artículo 44",19,"a44"]],[1998,27,1,["BOE-A-1998-16718","Ley 29/1998","artículo 46",39,"a46"]],[1999,1,167,["BOE-A-1999-24419","Ley 50/1999","artículo 3",3,"a3"]],[1999,2,32,["BOE-A-1999-24786","Ley 55/1999","artículo 80",5,"a80"]],[1999,3,17,["BOE-A-1999-23750","Ley Orgánica 15/1999","artículo 18",7,"a18"]],[1999,4,3,["BOE-A-1999-22895","Ley 45/1999","artículo 3",6,"a3"]],[1999,5,4,["BOE-A-1999-21567","Ley 38/1999","artículo 3",7,"a3"]],[1999,6,4,["BOE-A-1999-21567","Ley 38/1999","artículo 2",8,"a2"]],[1999,7,1,["BOE-A-1999-15681","Ley 27/1999","artículo 93",8,"a93"]],[1999,9,1,["BOE-A-1999-23750","Ley Orgánica 15/1999","artículo 12",12,"a12"]],[1999,10,1,["BOE-A-1999-23750","Ley Orgánica 15/1999","artículo 7",11,"a7"]],[1999,11,1,["BOE-A-1999-23750","Ley Orgánica 15/1999","artículo 5",19,"a5"]],[1999,14,1,["BOE-A-1999-23750","Ley Orgánica 15/1999","artículo 11",14,"a11"]],[1999,19,1,["BOE-A-1999-23750","Ley Orgánica 15/1999","artículo 20",19,"a20"]],[2000,1,473,["BOE-A-2000-544","Ley Orgánica 4/2000","artículo 31",9,"a31"]],[2000,2,208,["BOE-A-2000-544","Ley Orgánica 4/2000","artículo 53",17,"a53"]],[2000,3,106,["BOE-A-2000-544","Ley Orgánica 4/2000","artículo 57",10,"a57"]],[2000,4,53,["BOE-A-2000-323","Ley 1/2000","artículo 182",8,"a182"]],[2000,5,14,["BOE-A-2000-323","Ley 1/2000","artículo 276",8,"a276"]],[2000,6,15,["BOE-A-2000-11836","Real Decreto-ley 6/2000","artículo 34",18,"a34"]],[2000,7,7,["BOE-A-2000-24019","Real Decreto 1955/2000","artículo 66 bis",13,"a66bis"]],[2000,8,10,["BOE-A-2000-323","Ley 1/2000","artículo 695",16,"a695"]],[2000,9,4,["BOE-A-2000-24357","Ley 14/2000","artículo 11",13,"a11"]],[2000,10,1,["BOE-A-2000-15060","Real Decreto Legislativo 5/2000","artículo 17",13,"a17"]],[2000,11,1,["BOE-A-2000-323","Ley 1/2000","artículo 440",14,"a440"]],[2000,12,1,["BOE-A-2000-15060","Real Decreto Legislativo 5/2000","artículo 40",14,"a40"]],[2000,13,1,["BOE-A-2000-15060","Real Decreto Legislativo 5/2000","artículo 16",16,"a16"]],[2000,14,2,["BOE-A-2000-15060","Real Decreto Legislativo 5/2000","artículo 23",19,"a23"]],[2000,15,1,["BOE-A-2000-15060","Real Decreto Legislativo 5/2000","artículo 46",15,"a46"]],[2000,17,1,["BOE-A-2000-323","Ley 1/2000","artículo 517",27,"a517"]],[2000,21,2,["BOE-A-2000-12139","Real Decreto Legislativo 3/2000","artículo 23",22,"a23"]],[2000,22,1,["BOE-A-2000-11121","Real Decreto Legislativo 1/2000","artículo 30",23,"a30"]],[2001,1,171,["BOE-A-2001-23093","Ley 17/2001","artículo 50",5,"a50"]],[2001,2,67,["BOE-A-2001-14276","Real Decreto Legislativo 1/2001","artículo 54",24,"a54"]],[2001,3,39,["BOE-A-2001-14276","Real Decreto Legislativo 1/2001","artículo 59",38,"a59"]],[2001,4,15,["BOE-A-2001-14276","Real Decreto Legislativo 1/2001","artículo 25",20,"a25"]],[2001,5,9,["BOE-A-2001-14276","Real Decreto Legislativo 1/2001","artículo 42",17,"a42"]],[2001,6,3,["BOE-A-2001-14276","Real Decreto Legislativo 1/2001","artículo 100",14,"a100"]],[2001,7,4,["BOE-A-2001-14276","Real Decreto Legislativo 1/2001","artículo 60",31,"a60"]],[2001,8,3,["BOE-A-2001-14276","Real Decreto Legislativo 1/2001","artículo 55",21,"a55"]],[2001,9,1,["BOE-A-2001-14276","Real Decreto Legislativo 1/2001","artículo 113",18,"a113"]],[2001,10,1,["BOE-A-2001-14276","Real Decreto Legislativo 1/2001","artículo 56",27,"a56"]],[2001,11,1,["BOE-A-2001-14276","Real Decreto Legislativo 1/2001","artículo 111 bis",24,"a111bis"]],[2001,12,1,["BOE-A-2001-24965","Ley 24/2001","artículo 22",13,"a22"]],[2001,13,2,["BOE-A-2001-14276","Real Decreto Legislativo 1/2001","artículo 114",31,"a114"]],[2001,14,2,["BOE-A-2001-14276","Real Decreto Legislativo 1/2001","artículo 36",26,"a36"]],[2001,18,1,["BOE-A-2001-24963","Ley 22/2001","artículo 6",18,"a6"]],[2001,19,1,["BOE-A-2001-24963","Ley 22/2001","artículo 2",21,"a2"]],[2002,1,187,["BOE-A-2002-22544","Real Decreto 1135/2002","artículo 3",6,"a3"]],[2002,2,75,["BOE-A-2002-22188","Ley 41/2002","artículo 11",4,"a11"]],[2002,3,24,["BOE-A-2002-8628","Ley 11/2002","artículo 6",6,"a6"]],[2002,4,13,["BOE-A-2002-8628","Ley 11/2002","artículo 5",10,"a5"]],[2002,5,9,["BOE-A-2002-13758","Ley 34/2002","artículo 10",11,"a10"]],[2002,6,3,["BOE-A-2002-24252","Real Decreto Legislativo 1/2002","artículo 8",10,"a8"]],[2002,7,8,["BOE-A-2002-25039","Ley 49/2002","artículo 24",12,"a24"]],[2002,8,2,["BOE-A-2002-25039","Ley 49/2002","artículo 19",11,"a19"]],[2002,9,2,["BOE-A-2002-25412","Ley 53/2002","artículo 11",20,"a11"]],[2002,10,1,["BOE-A-2002-10337","Real Decreto 462/2002","artículo 26",10,"a26"]],[2002,11,3,["BOE-A-2002-22807","Ley 44/2002","artículo 30",16,"a30"]],[2002,13,1,["BOE-A-2002-25412","Ley 53/2002","artículo 75",13,"a75"]],[2002,14,1,["BOE-A-2002-25039","Ley 49/2002","artículo 2",18,"a2"]],[2002,19,1,["BOE-A-2002-25411","Ley 52/2002","artículo 65",34,"a65"]],[2002,27,1,["BOE-A-2002-25039","Ley 49/2002","artículo 22",33,"a22"]],[2002,38,1,["BOE-A-2002-25039","Ley 49/2002","artículo 27",457,"a27"]],[2003,1,457,["BOE-A-2003-13615","Ley 20/2003","artículo 22",7,"a22"]],[2003,2,212,["BOE-A-2003-20331","Ley 35/2003","artículo 45",9,"a45"]],[2003,3,102,["BOE-A-2003-13616","Ley 21/2003","artículo 73",13,"a73"]],[2003,4,54,["BOE-A-2003-20331","Ley 35/2003","artículo 43",14,"a43"]],[2003,5,44,["BOE-A-2003-13471","Ley 19/2003","artículo 7 bis",27,"a7-2"]],[2003,6,19,["BOE-A-2003-23186","Ley 58/2003","artículo 167",19,"a167"]],[2003,7,19,["BOE-A-2003-23186","Ley 58/2003","artículo 150",26,"a150"]],[2003,8,11,["BOE-A-2003-21614","Ley 47/2003","artículo 3",16,"a3"]],[2003,9,10,["BOE-A-2003-13616","Ley 21/2003","artículo 78",17,"a78"]],[2003,10,7,["BOE-A-2003-23186","Ley 58/2003","artículo 125",13,"a125"]],[2003,11,6,["BOE-A-2003-23186","Ley 58/2003","artículo 33",15,"a33"]],[2003,12,4,["BOE-A-2003-21614","Ley 47/2003","artículo 136",16,"a136"]],[2003,13,7,["BOE-A-2003-23186","Ley 58/2003","artículo 93",20,"a93"]],[2003,14,3,["BOE-A-2003-23186","Ley 58/2003","artículo 94",24,"a94"]],[2003,15,2,["BOE-A-2003-20977","Ley 38/2003","artículo 19",19,"a19"]],[2003,16,4,["BOE-A-2003-23186","Ley 58/2003","artículo 188",35,"a188"]],[2003,17,5,["BOE-A-2003-23186","Ley 58/2003","artículo 62",61,"a62"]],[2003,18,4,["BOE-A-2003-23186","Ley 58/2003","artículo 92",25,"a92"]],[2003,19,1,["BOE-A-2003-20977","Ley 38/2003","artículo 38",19,"a38"]],[2003,20,1,["BOE-A-2003-23186","Ley 58/2003","artículo 58",20,"a58"]],[2003,21,1,["BOE-A-2003-20977","Ley 38/2003","artículo 11",37,"a11"]],[2003,22,1,["BOE-A-2003-20977","Ley 38/2003","artículo 36",22,"a36"]],[2003,23,2,["BOE-A-2003-21614","Ley 47/2003","artículo 53",48,"a53"]],[2003,25,1,["BOE-A-2003-20977","Ley 38/2003","artículo 10",43,"a10"]],[2003,26,1,["BOE-A-2003-21614","Ley 47/2003","artículo 59",102,"a59"]],[2003,27,1,["BOE-A-2003-20977","Ley 38/2003","artículo 17",33,"a17"]],[2003,29,2,["BOE-A-2003-23186","Ley 58/2003","artículo 35",64,"a35"]],[2003,30,4,["BOE-A-2003-20977","Ley 38/2003","artículo 29",63,"a29"]],[2003,31,1,["BOE-A-2003-23186","Ley 58/2003","artículo 95",40,"a95"]],[2003,32,1,["BOE-A-2003-20977","Ley 38/2003","artículo 30",37,"a30"]],[2003,34,1,["BOE-A-2003-21614","Ley 47/2003","artículo 54",56,"a54"]],[2003,38,1,["BOE-A-2003-8510","Ley 8/2003","artículo 3",48,"a3"]],[2003,39,1,["BOE-A-2003-21614","Ley 47/2003","artículo 52",77,"a52"]],[2003,40,2,["BOE-A-2003-20977","Ley 38/2003","artículo 24",80,"a24"]],[2003,42,1,["BOE-A-2003-23186","Ley 58/2003","artículo 26",62,"a26"]],[2003,44,2,["BOE-A-2003-20977","Ley 38/2003","artículo 31",83,"a31"]],[2003,46,1,["BOE-A-2003-20977","Ley 38/2003","artículo 23",88,"a23"]],[2003,54,1,["BOE-A-2003-20977","Ley 38/2003","artículo 14",75,"a14"]],[2003,55,1,["BOE-A-2003-20977","Ley 38/2003","artículo 18",71,"a18"]],[2003,57,1,["BOE-A-2003-20977","Ley 38/2003","artículo 20",75,"a20"]],[2003,58,1,["BOE-A-2003-20977","Ley 38/2003","artículo 25",95,"a25"]],[2003,75,1,["BOE-A-2003-21614","Ley 47/2003","artículo 86",109,"a86"]],[2003,77,1,["BOE-A-2003-20977","Ley 38/2003","artículo 37",131,"a37"]],[2003,111,1,["BOE-A-2003-20977","Ley 38/2003","artículo 22",198,"a22"]],[2003,127,1,["BOE-A-2003-20977","Ley 38/2003","artículo 13",273,"a13"]],[2004,1,301,["BOE-A-2004-11836","Real Decreto 1415/2004","artículo 84",5,"a84"]],[2004,2,65,["BOE-A-2004-18910","Real Decreto Legislativo 7/2004","artículo 14",7,"a14"]],[2004,3,23,["BOE-A-2004-3453","Real Decreto 304/2004","artículo 48",6,"a48"]],[2004,4,13,["BOE-A-2004-18908","Real Decreto Legislativo 6/2004","artículo 40",7,"a40"]],[2004,5,8,["BOE-A-2004-4163","Real Decreto Legislativo 1/2004","artículo 14",8,"a14"]],[2004,6,6,["BOE-A-2004-4214","Real Decreto Legislativo 2/2004","artículo 126",10,"a126"]],[2004,7,7,["BOE-A-2004-21830","Ley 3/2004","artículo 4",10,"a4"]],[2004,8,1,["BOE-A-2004-21421","Ley 1/2004","artículo 5",17,"a5"]],[2004,10,1,["BOE-A-2004-4163","Real Decreto Legislativo 1/2004","artículo 32",13,"a32"]],[2004,11,1,["BOE-A-2004-6426","Real Decreto 479/2004","artículo 3",14,"a3"]],[2004,13,1,["BOE-A-2004-4527","Real Decreto Legislativo 5/2004","artículo 14",17,"a14"]],[2004,14,1,["BOE-A-2004-4214","Real Decreto Legislativo 2/2004","artículo 53",23,"a53"]],[2004,16,2,["BOE-A-2004-4214","Real Decreto Legislativo 2/2004","artículo 87",16,"a87"]],[2004,17,2,["BOE-A-2004-4214","Real Decreto Legislativo 2/2004","artículo 149",17,"a149"]],[2004,18,7,["BOE-A-2004-4214","Real Decreto Legislativo 2/2004","artículo 125",53,"a125"]],[2004,19,6,["BOE-A-2004-4214","Real Decreto Legislativo 2/2004","artículo 123",57,"a123"]],[2004,20,9,["BOE-A-2004-4214","Real Decreto Legislativo 2/2004","artículo 139",59,"a139"]],[2004,21,3,["BOE-A-2004-4214","Real Decreto Legislativo 2/2004","artículo 117",68,"a117"]],[2004,22,2,["BOE-A-2004-4214","Real Decreto Legislativo 2/2004","artículo 121",112,"a121"]],[2004,25,1,["BOE-A-2004-4214","Real Decreto Legislativo 2/2004","artículo 135",99,"a135"]],[2004,27,1,["BOE-A-2004-4214","Real Decreto Legislativo 2/2004","artículo 111",91,"a111"]],[2004,38,1,["BOE-A-2004-4214","Real Decreto Legislativo 2/2004","artículo 9",66,"a9"]],[2005,1,145,["BOE-A-2005-21261","Ley 28/2005","artículo 19",5,"a19"]],[2005,2,29,["BOE-A-2005-3941","Ley 1/2005","artículo 4",5,"a4"]],[2005,3,17,["BOE-A-2005-14803","Real Decreto 939/2005","artículo 9",6,"a9"]],[2005,4,6,["BOE-A-2005-3941","Ley 1/2005","artículo 2",9,"a2"]],[2005,5,3,["BOE-A-2005-18265","Real Decreto 1314/2005","artículo 13",12,"a13"]],[2005,6,2,["BOE-A-2005-3941","Ley 1/2005","artículo 19",16,"a19"]],[2005,8,1,["BOE-A-2005-14836","Real Decreto 951/2005","artículo 15",8,"a15"]],[2005,10,1,["BOE-A-2005-14803","Real Decreto 939/2005","artículo 38",10,"a38"]],[2005,11,1,["BOE-A-2005-14803","Real Decreto 939/2005","artículo 44",11,"a44"]],[2005,16,1,["BOE-A-2005-4618","Ley 3/2005","artículo 2",32,"a2"]],[2006,1,286,["BOE-A-2006-5515","Real Decreto 314/2006","artículo 2",4,"a2"]],[2006,2,95,["BOE-A-2006-18205","Ley 32/2006","artículo 4",9,"a4"]],[2006,3,46,["BOE-A-2006-21990","Ley 39/2006","artículo 26",7,"a26"]],[2006,4,27,["BOE-A-2006-7899","Ley Orgánica 2/2006","artículo 48",7,"a48"]],[2006,5,17,["BOE-A-2006-21990","Ley 39/2006","artículo 2",6,"a2"]],[2006,6,16,["BOE-A-2006-7319","Ley 8/2006","artículo 19",23,"a19"]],[2006,7,13,["BOE-A-2006-21990","Ley 39/2006","artículo 18",13,"a18"]],[2006,8,4,["BOE-A-2006-13371","Real Decreto 887/2006","artículo 68",13,"a68"]],[2006,9,7,["BOE-A-2006-18375","Real Decreto 1207/2006","artículo 2",16,"a2"]],[2006,10,4,["BOE-A-2006-7899","Ley Orgánica 2/2006","artículo 100",33,"a100"]],[2006,11,6,["BOE-A-2006-7899","Ley Orgánica 2/2006","artículo 95",16,"a95"]],[2006,12,4,["BOE-A-2006-20764","Ley 35/2006","artículo 68",15,"a68"]],[2006,13,2,["BOE-A-2006-20764","Ley 35/2006","artículo 51",25,"a51"]],[2006,14,1,["BOE-A-2006-20764","Ley 35/2006","artículo 81",16,"a81"]],[2006,15,2,["BOE-A-2006-20764","Ley 35/2006","artículo 25",29,"a25"]],[2006,16,4,["BOE-A-2006-7899","Ley Orgánica 2/2006","artículo 117",47,"a117"]],[2006,17,2,["BOE-A-2006-7899","Ley Orgánica 2/2006","artículo 116",24,"a116"]],[2006,22,2,["BOE-A-2006-7899","Ley Orgánica 2/2006","artículo 44",28,"a44"]],[2006,26,1,["BOE-A-2006-13371","Real Decreto 887/2006","artículo 22",35,"a22"]],[2006,39,1,["BOE-A-2006-7899","Ley Orgánica 2/2006","artículo 6",51,"a6"]],[2007,1,586,["BOE-A-2007-13182","Real Decreto 907/2007","artículo 19",20,"a19"]],[2007,2,155,["BOE-A-2007-12946","Ley 15/2007","artículo 50",9,"a50"]],[2007,3,56,["BOE-A-2007-2296","Real Decreto 125/2007","artículo 3",12,"a3"]],[2007,4,42,["BOE-A-2007-12946","Ley 15/2007","artículo 65",12,"a65"]],[2007,5,20,["BOE-A-2007-21490","Ley 42/2007","artículo 43",15,"a43"]],[2007,6,11,["BOE-A-2007-13409","Ley 20/2007","artículo 38 ter",12,"a3-5"]],[2007,7,4,["BOE-A-2007-19880","Ley 39/2007","artículo 110",13,"a110"]],[2007,8,4,["BOE-A-2007-21490","Ley 42/2007","artículo 6",15,"a6"]],[2007,9,3,["BOE-A-2007-22439","Ley 55/2007","artículo 4",17,"a4"]],[2007,10,5,["BOE-A-2007-21490","Ley 42/2007","artículo 46",24,"a46"]],[2007,12,2,["BOE-A-2007-19326","Real Decreto 1363/2007","artículo 15",12,"a15"]],[2007,13,1,["BOE-A-2007-5584","Ley 2/2007","artículo 8",14,"a8"]],[2007,15,6,["BOE-A-2007-13908","Real Decreto 899/2007","artículo 7",45,"a7"]],[2007,22,1,["BOE-A-2007-19326","Real Decreto 1363/2007","artículo 16",22,"a16"]],[2007,23,1,["BOE-A-2007-19326","Real Decreto 1363/2007","artículo 31",24,"a31"]],[2007,25,1,["BOE-A-2007-6115","Ley Orgánica 3/2007","artículo 77",27,"a77"]],[2007,43,1,["BOE-A-2007-6115","Ley Orgánica 3/2007","artículo 54",52,"a54"]],[2008,1,142,["BOE-A-2008-3868","Real Decreto 221/2008","artículo 5",6,"a5"]],[2008,2,17,["BOE-A-2008-15595","Real Decreto 1578/2008","artículo 4",5,"a4"]],[2008,3,9,["BOE-A-2008-5159","Real Decreto 222/2008","artículo 9",4,"a9"]],[2008,5,1,["BOE-A-2008-9291","Real Decreto 823/2008","artículo 2",7,"a2"]],[2008,10,1,["BOE-A-2008-16485","Real Decreto-ley 7/2008","artículo 1",12,"a1"]],[2008,11,4,["BOE-A-2008-821","Real Decreto 1721/2007","artículo 26",14,"a26"]],[2008,12,3,["BOE-A-2008-2595","Real Decreto 184/2008","artículo 4",16,"a4"]],[2008,13,2,["BOE-A-2008-821","Real Decreto 1721/2007","artículo 9",24,"a9"]],[2008,16,1,["BOE-A-2008-20744","Ley 2/2008","artículo 120",18,"a120"]],[2009,1,184,["BOE-A-2009-20765","Ley 26/2009","artículo 10",6,"a10"]],[2009,2,46,["BOE-A-2009-20765","Ley 26/2009","artículo 22",17,"a22"]],[2009,3,9,["BOE-A-2009-17242","Ley 12/2009","artículo 18",4,"a18"]],[2009,4,10,["BOE-A-2009-7581","Real Decreto-ley 6/2009","artículo 4",17,"a4"]],[2009,5,6,["BOE-A-2009-18004","Ley 15/2009","artículo 38",9,"a38"]],[2009,6,1,["BOE-A-2009-20375","Ley 22/2009","artículo 19",11,"a19"]],[2009,7,1,["BOE-A-2009-20765","Ley 26/2009","artículo 32",15,"a32"]],[2009,8,1,["BOE-A-2009-13988","Ley 8/2009","artículo 4",9,"a4"]],[2009,11,1,["BOE-A-2009-20375","Ley 22/2009","artículo 23",14,"a23"]],[2009,12,1,["BOE-A-2009-20765","Ley 26/2009","artículo 24",29,"a24"]],[2009,14,2,["BOE-A-2009-20375","Ley 22/2009","artículo 11",47,"a11"]],[2009,15,1,["BOE-A-2009-18731","Ley 17/2009","artículo 23",15,"a23"]],[2009,16,2,["BOE-A-2009-20375","Ley 22/2009","artículo 20",97,"a20"]],[2009,18,1,["BOE-A-2009-18731","Ley 17/2009","artículo 17",18,"a17"]],[2009,24,1,["BOE-A-2009-18731","Ley 17/2009","artículo 22",24,"a22"]],[2010,1,376,["BOE-A-2010-20139","Ley 43/2010","artículo 3",8,"a3"]],[2010,2,72,["BOE-A-2010-6737","Ley 10/2010","artículo 17",9,"a17"]],[2010,3,35,["BOE-A-2010-10544","Real Decreto Legislativo 1/2010","artículo 529 quaterdecies",8,"a529quaterdecies"]],[2010,4,17,["BOE-A-2010-6737","Ley 10/2010","artículo 34",20,"a34"]],[2010,5,2,["BOE-A-2010-6737","Ley 10/2010","artículo 33",7,"a33"]],[2010,6,9,["BOE-A-2010-10544","Real Decreto Legislativo 1/2010","artículo 262",9,"a262"]],[2010,7,2,["BOE-A-2010-6737","Ley 10/2010","artículo 4",21,"a4"]],[2010,9,1,["BOE-A-2010-19703","Ley 39/2010","artículo 49",13,"a49"]],[2010,10,1,["BOE-A-2010-16131","Ley 36/2010","artículo 2",10,"a2"]],[2010,11,2,["BOE-A-2010-19703","Ley 39/2010","artículo 132",16,"a132"]],[2010,13,2,["BOE-A-2010-6737","Ley 10/2010","artículo 2",33,"a2"]],[2010,14,2,["BOE-A-2010-10544","Real Decreto Legislativo 1/2010","artículo 363",17,"a363"]],[2011,1,437,["BOE-A-2011-5834","Real Decreto 346/2011","artículo 9",5,"a9"]],[2011,2,120,["BOE-A-2011-12909","Ley 21/2011","artículo 4",11,"a4"]],[2011,3,37,["BOE-A-2011-12909","Ley 21/2011","artículo 8",9,"a8"]],[2011,4,18,["BOE-A-2011-15623","Ley 33/2011","artículo 57",11,"a57"]],[2011,5,7,["BOE-A-2011-16173","Real Decreto-ley 16/2011","artículo 6",11,"a6"]],[2011,6,4,["BOE-A-2011-9617","Ley 14/2011","artículo 23 bis",9,"a2-2"]],[2011,7,6,["BOE-A-2011-15039","Ley 29/2011","artículo 5",13,"a5"]],[2011,8,2,["BOE-A-2011-5708","Ley 5/2011","artículo 5",10,"a5"]],[2011,9,1,["BOE-A-2011-14809","Real Decreto-ley 13/2011","artículo",10,"aunico"]],[2011,10,3,["BOE-A-2011-15936","Ley 36/2011","artículo 71",16,"a71"]],[2011,11,1,["BOE-A-2011-16467","Real Decreto Legislativo 2/2011","artículo 166",12,"a166"]],[2011,13,1,["BOE-A-2011-16467","Real Decreto Legislativo 2/2011","artículo 245",13,"a245"]],[2011,14,1,["BOE-A-2011-9280","Ley 13/2011","artículo 1",14,"a1"]],[2011,15,1,["BOE-A-2011-9280","Ley 13/2011","artículo 14",17,"a14"]],[2011,17,2,["BOE-A-2011-9280","Ley 13/2011","artículo 7",35,"a7"]],[2011,19,1,["BOE-A-2011-9280","Ley 13/2011","artículo 49",23,"a49"]],[2012,1,171,["BOE-A-2012-1674","Real Decreto-ley 2/2012","artículo 1",6,"a1"]],[2012,2,43,["BOE-A-2012-14165","Real Decreto 1528/2012","artículo 20",8,"a20"]],[2012,3,13,["BOE-A-2012-9364","Real Decreto-ley 20/2012","artículo 2",9,"a2"]],[2012,4,14,["BOE-A-2012-1674","Real Decreto-ley 2/2012","artículo 5",13,"a5"]],[2012,5,6,["BOE-A-2012-14301","Ley 10/2012","artículo 8",8,"a8"]],[2012,6,4,["BOE-A-2012-15649","Ley 15/2012","artículo 8",17,"a8"]],[2012,7,4,["BOE-A-2012-5730","Ley Orgánica 2/2012","artículo 15",9,"a15"]],[2012,8,1,["BOE-A-2012-5730","Ley Orgánica 2/2012","artículo 19",8,"a19"]],[2012,9,2,["BOE-A-2012-15651","Ley 17/2012","artículo 54",18,"a54"]],[2012,10,3,["BOE-A-2012-8745","Ley 2/2012","artículo 52",20,"a52"]],[2012,11,1,["BOE-A-2012-5730","Ley Orgánica 2/2012","artículo 18",22,"a18"]],[2012,13,1,["BOE-A-2012-5730","Ley Orgánica 2/2012","artículo 12",15,"a12"]],[2012,18,1,["BOE-A-2012-5730","Ley Orgánica 2/2012","artículo 17",32,"a17"]],[2012,19,1,["BOE-A-2012-5730","Ley Orgánica 2/2012","artículo 2",26,"a2"]],[2012,22,1,["BOE-A-2012-5730","Ley Orgánica 2/2012","artículo 20",33,"a20"]],[2013,1,216,["BOE-A-2013-5940","Ley 3/2013","artículo 6",5,"a6"]],[2013,2,79,["BOE-A-2013-13616","Ley 22/2013","artículo 21",12,"a21"]],[2013,3,46,["BOE-A-2013-5940","Ley 3/2013","artículo 10",11,"a10"]],[2013,4,24,["BOE-A-2013-12913","Ley 21/2013","artículo 26",18,"a26"]],[2013,5,10,["BOE-A-2013-13645","Ley 24/2013","artículo 34",8,"a34"]],[2013,6,7,["BOE-A-2013-13645","Ley 24/2013","artículo 9",23,"a9"]],[2013,7,1,["BOE-A-2013-13645","Ley 24/2013","artículo 40",10,"a40"]],[2013,8,2,["BOE-A-2013-13645","Ley 24/2013","artículo 65",12,"a65"]],[2013,9,3,["BOE-A-2013-13645","Ley 24/2013","artículo 52",36,"a52"]],[2013,10,4,["BOE-A-2013-13645","Ley 24/2013","artículo 33",48,"a33"]],[2013,11,3,["BOE-A-2013-13645","Ley 24/2013","artículo 46",20,"a46"]],[2013,14,2,["BOE-A-2013-5940","Ley 3/2013","artículo 7",33,"a7"]],[2013,16,1,["BOE-A-2013-13645","Ley 24/2013","artículo 53",45,"a53"]],[2013,17,1,["BOE-A-2013-5940","Ley 3/2013","artículo 12",34,"a12"]],[2013,22,2,["BOE-A-2013-13645","Ley 24/2013","artículo 6",37,"a6"]],[2013,43,1,["BOE-A-2013-13645","Ley 24/2013","artículo 14",102,"a14"]],[2014,1,412,["BOE-A-2014-3520","Ley 4/2014","artículo 10",15,"a10"]],[2014,2,121,["BOE-A-2014-6726","Ley 10/2014","artículo 69",22,"a69"]],[2014,3,47,["BOE-A-2014-6726","Ley 10/2014","artículo 46",18,"a46"]],[2014,4,27,["BOE-A-2014-6726","Ley 10/2014","artículo 68",21,"a68"]],[2014,5,12,["BOE-A-2014-6123","Real Decreto 413/2014","artículo 46",21,"a46"]],[2014,6,8,["BOE-A-2014-6123","Real Decreto 413/2014","artículo 3",18,"a3"]],[2014,7,4,["BOE-A-2014-6123","Real Decreto 413/2014","artículo 22",20,"a22"]],[2014,8,6,["BOE-A-2014-12328","Ley 27/2014","artículo 18",18,"a18"]],[2014,9,1,["BOE-A-2014-6123","Real Decreto 413/2014","artículo 21",12,"a21"]],[2014,10,1,["BOE-A-2014-6726","Ley 10/2014","artículo 2",10,"a2"]],[2014,12,1,["BOE-A-2014-10517","Ley 18/2014","artículo 59",25,"a59"]],[2014,15,2,["BOE-A-2014-12328","Ley 27/2014","artículo 36",31,"a36"]],[2014,23,1,["BOE-A-2014-6123","Real Decreto 413/2014","artículo 2",37,"a2"]],[2015,1,875,["BOE-A-2015-6789","Ley 11/2015","artículo 38",22,"a38"]],[2015,2,225,["BOE-A-2015-8147","Ley 22/2015","artículo 9",18,"a9"]],[2015,3,121,["BOE-A-2015-6789","Ley 11/2015","artículo 44",26,"a44"]],[2015,4,61,["BOE-A-2015-13208","Real Decreto 1085/2015","artículo 2",15,"a2"]],[2015,5,37,["BOE-A-2015-8147","Ley 22/2015","artículo 3",17,"a3"]],[2015,6,26,["BOE-A-2015-11724","Real Decreto Legislativo 8/2015","artículo 88",13,"a88"]],[2015,7,12,["BOE-A-2015-10566","Ley 40/2015","artículo 106",16,"a106"]],[2015,8,13,["BOE-A-2015-10440","Ley 38/2015","artículo 98",27,"a98"]],[2015,9,6,["BOE-A-2015-6789","Ley 11/2015","artículo 53",21,"a53"]],[2015,10,10,["BOE-A-2015-10440","Ley 38/2015","artículo 97",41,"a97"]],[2015,11,7,["BOE-A-2015-9734","Ley 30/2015","artículo 9",23,"a9"]],[2015,12,8,["BOE-A-2015-5288","Ley 6/2015","artículo 17",23,"a17"]],[2015,13,2,["BOE-A-2015-10566","Ley 40/2015","artículo 29",13,"a29"]],[2015,14,4,["BOE-A-2015-9734","Ley 30/2015","artículo 6",50,"a6"]],[2015,15,5,["BOE-A-2015-11346","Ley 47/2015","artículo 10",26,"a10"]],[2015,16,4,["BOE-A-2015-10566","Ley 40/2015","artículo 108 sexies",49,"a1-6"]],[2015,17,4,["BOE-A-2015-10565","Ley 39/2015","artículo 112",23,"a112"]],[2015,18,3,["BOE-A-2015-11719","Real Decreto Legislativo 5/2015","artículo 76",22,"a76"]],[2015,19,2,["BOE-A-2015-10566","Ley 40/2015","artículo 49",23,"a49"]],[2015,20,3,["BOE-A-2015-10566","Ley 40/2015","artículo 66",42,"a66"]],[2015,21,1,["BOE-A-2015-10565","Ley 39/2015","artículo 82",34,"a82"]],[2015,23,3,["BOE-A-2015-10565","Ley 39/2015","artículo 41",36,"a41"]],[2015,24,3,["BOE-A-2015-10565","Ley 39/2015","artículo 40",40,"a40"]],[2015,25,3,["BOE-A-2015-10565","Ley 39/2015","artículo 80",40,"a80"]],[2015,26,1,["BOE-A-2015-10565","Ley 39/2015","artículo 9",40,"a9"]],[2015,27,1,["BOE-A-2015-10566","Ley 40/2015","artículo 2",33,"a2"]],[2015,29,1,["BOE-A-2015-10566","Ley 40/2015","artículo 84",32,"a84"]],[2015,30,1,["BOE-A-2015-10565","Ley 39/2015","artículo 10",46,"a10"]],[2015,33,3,["BOE-A-2015-10565","Ley 39/2015","artículo 114",46,"a114"]],[2015,35,1,["BOE-A-2015-10565","Ley 39/2015","artículo 28",43,"a28"]],[2015,36,1,["BOE-A-2015-10566","Ley 40/2015","artículo 15",45,"a15"]],[2015,37,1,["BOE-A-2015-10566","Ley 40/2015","artículo 98",44,"a98"]],[2015,38,1,["BOE-A-2015-10566","Ley 40/2015","artículo 18",46,"a18"]],[2015,41,1,["BOE-A-2015-10565","Ley 39/2015","artículo 66",45,"a66"]],[2015,46,2,["BOE-A-2015-10565","Ley 39/2015","artículo 22",87,"a22"]],[2015,47,1,["BOE-A-2015-10565","Ley 39/2015","artículo 69",72,"a69"]],[2015,55,1,["BOE-A-2015-10566","Ley 40/2015","artículo 85",86,"a85"]],[2015,56,1,["BOE-A-2015-10565","Ley 39/2015","artículo 124",82,"a124"]],[2015,58,1,["BOE-A-2015-10565","Ley 39/2015","artículo 45",91,"a45"]],[2015,66,1,["BOE-A-2015-10565","Ley 39/2015","artículo 24",92,"a24"]],[2015,68,1,["BOE-A-2015-10566","Ley 40/2015","artículo 17",93,"a17"]],[2015,69,1,["BOE-A-2015-10566","Ley 40/2015","artículo 19",99,"a19"]],[2015,71,1,["BOE-A-2015-10565","Ley 39/2015","artículo 21",97,"a21"]],[2015,74,1,["BOE-A-2015-10566","Ley 40/2015","artículo 22",81,"a22"]],[2015,79,1,["BOE-A-2015-10565","Ley 39/2015","artículo 123",121,"a123"]],[2015,97,1,["BOE-A-2015-10565","Ley 39/2015","artículo 122",205,"a122"]],[2015,102,1,["BOE-A-2015-10565","Ley 39/2015","artículo 68",137,"a68"]],[2015,109,1,["BOE-A-2015-10565","Ley 39/2015","artículo 121",227,"a121"]],[2015,120,1,["BOE-A-2015-10565","Ley 39/2015","artículo 16",197,"a16"]],[2015,170,1,["BOE-A-2015-10565","Ley 39/2015","artículo 14",283,"a14"]],[2016,1,50,["BOE-A-2016-3","Real Decreto 1113/2015","artículo 7",9,"a7"]],[2016,2,7,["BOE-A-2016-6569","Real Decreto 277/2016","artículo 16",6,"ar-16"]],[2016,3,1,["BOE-A-2016-7337","Real Decreto 310/2016","artículo 5",3,"a5"]],[2016,5,1,["BOE-A-2016-12601","Real Decreto Legislativo 1/2016","artículo 3",5,"ar-3"]],[2017,1,222,["BOE-A-2017-12902","Ley 9/2017","artículo 23",8,"a2-5"]],[2017,2,67,["BOE-A-2017-12902","Ley 9/2017","artículo 89",8,"a8-11"]],[2017,3,30,["BOE-A-2017-6015","Real Decreto 532/2017","artículo 3",8,"ar-3"]],[2017,4,6,["BOE-A-2017-12902","Ley 9/2017","artículo 26",6,"a2-8"]],[2017,5,11,["BOE-A-2017-12902","Ley 9/2017","artículo 332",17,"a3-44"]],[2017,6,4,["BOE-A-2017-12902","Ley 9/2017","artículo 11",9,"a1-3"]],[2017,7,4,["BOE-A-2017-12902","Ley 9/2017","artículo 4",20,"a4"]],[2017,8,4,["BOE-A-2017-12902","Ley 9/2017","artículo 229",16,"a2-41"]],[2017,9,1,["BOE-A-2017-11505","Real Decreto 897/2017","artículo 6",10,"a6"]],[2017,10,1,["BOE-A-2017-11505","Real Decreto 897/2017","artículo 3",20,"a3"]],[2017,13,1,["BOE-A-2017-12902","Ley 9/2017","artículo 32",32,"a3-4"]],[2017,14,1,["BOE-A-2017-12902","Ley 9/2017","artículo 323",22,"a3-35"]],[2017,16,2,["BOE-A-2017-12902","Ley 9/2017","artículo 120",29,"a1-32"]],[2017,22,1,["BOE-A-2017-12902","Ley 9/2017","artículo 3",40,"a3"]],[2018,1,169,["BOE-A-2018-16036","Real Decreto-ley 19/2018","artículo 19",5,"ar-19"]],[2018,2,47,["BOE-A-2018-16036","Real Decreto-ley 19/2018","artículo 21",10,"ar-21"]],[2018,3,20,["BOE-A-2018-14747","Real Decreto-ley 16/2018","artículo",17,"au"]],[2018,4,8,["BOE-A-2018-16036","Real Decreto-ley 19/2018","artículo 1",15,"ar"]],[2018,5,3,["BOE-A-2018-16673","Ley Orgánica 3/2018","artículo 11",9,"a1-3"]],[2018,6,1,["BOE-A-2018-9268","Ley 6/2018","artículo 46",9,"ar-46"]],[2018,7,1,["BOE-A-2018-16673","Ley Orgánica 3/2018","artículo 8",11,"a8"]],[2019,1,103,["BOE-A-2019-964","Real Decreto 18/2019","artículo 7",6,"a7"]],[2019,2,17,["BOE-A-2019-7429","Real Decreto 347/2019","artículo 16",5,"ar-16"]],[2019,3,8,["BOE-A-2019-3814","Ley 5/2019","artículo 14",7,"ar-14"]],[2019,4,2,["BOE-A-2019-2859","Real Decreto 45/2019","artículo 9",6,"a9"]],[2019,5,2,["BOE-A-2019-3814","Ley 5/2019","artículo 4",6,"ar-4"]],[2020,1,440,["BOE-A-2020-13591","Real Decreto 960/2020","artículo 20",5,"a2-2"]],[2020,2,80,["BOE-A-2020-13591","Real Decreto 960/2020","artículo 8",6,"a8"]],[2020,3,29,["BOE-A-2020-4832","Real Decreto-ley 17/2020","artículo 2",12,"a2"]],[2020,4,14,["BOE-A-2020-13490","Real Decreto-ley 32/2020","artículo 2",12,"a2"]],[2020,5,7,["BOE-A-2020-11416","Real Decreto-ley 30/2020","artículo 2",27,"a2"]],[2020,6,6,["BOE-A-2020-4208","Real Decreto-ley 11/2020","artículo 9",12,"a9"]],[2020,7,2,["BOE-A-2020-17278","Real Decreto 1183/2020","artículo 20",16,"a2-2"]],[2020,8,2,["BOE-A-2020-7311","Real Decreto-ley 25/2020","artículo 1",10,"a1"]],[2020,9,3,["BOE-A-2020-3824","Real Decreto-ley 8/2020","artículo 23",41,"a2-5"]],[2020,10,1,["BOE-A-2020-6621","Real Decreto-ley 23/2020","artículo 1",26,"a1"]],[2020,11,1,["BOE-A-2020-3824","Real Decreto-ley 8/2020","artículo 22",54,"a2-4"]],[2020,12,2,["BOE-A-2020-4208","Real Decreto-ley 11/2020","artículo 1",34,"a1"]],[2021,1,199,["BOE-A-2021-1130","Real Decreto-ley 2/2021","artículo 2",5,"a2"]],[2021,2,47,["BOE-A-2021-8447","Ley 7/2021","artículo 19",13,"a1-11"]],[2021,3,7,["BOE-A-2021-8447","Ley 7/2021","artículo 14",11,"a1-6"]],[2021,4,6,["BOE-A-2021-8447","Ley 7/2021","artículo 30",8,"a3-2"]],[2021,5,4,["BOE-A-2021-21653","Ley 22/2021","artículo 47",22,"a4-9"]],[2021,7,4,["BOE-A-2021-16231","Real Decreto-ley 20/2021","artículo 10",21,"a1-2"]],[2021,20,1,["BOE-A-2021-5032","Real Decreto 203/2021","artículo 42",30,"a4-4"]],[2022,1,406,["BOE-A-2022-22127","Ley 30/2022","artículo 9",13,"a9"]],[2022,2,80,["BOE-A-2022-7843","Real Decreto-ley 10/2022","artículo 8",11,"a8"]],[2022,3,25,["BOE-A-2022-5809","Ley 7/2022","artículo 6",14,"a6"]],[2022,4,11,["BOE-A-2022-23048","Real Decreto 1048/2022","artículo 3",16,"a3"]],[2022,5,6,["BOE-A-2022-10557","Real Decreto-ley 11/2022","artículo 27",16,"a2-9"]],[2022,6,2,["BOE-A-2022-22128","Ley 31/2022","artículo 46",30,"a4-8"]],[2022,7,3,["BOE-A-2022-5809","Ley 7/2022","artículo 33",21,"a3-5"]],[2022,9,1,["BOE-A-2022-14630","Ley Orgánica 10/2022","artículo 37",10,"a3-9"]],[2023,1,338,["BOE-A-2023-12203","Ley 12/2023","artículo 18",13,"a1-10"]],[2023,2,69,["BOE-A-2023-7053","Ley 6/2023","artículo 164",14,"a1-76"]],[2023,3,16,["BOE-A-2023-5365","Ley 3/2023","artículo 3",17,"a3"]],[2023,4,6,["BOE-A-2023-7053","Ley 6/2023","artículo 125",13,"a1-37"]],[2023,7,2,["BOE-A-2023-12203","Ley 12/2023","artículo 3",10,"a3"]],[2023,23,1,["BOE-A-2023-24842","Real Decreto 1009/2023","artículo 23",58,"a2-5"]],[2023,24,8,["BOE-A-2023-16889","Real Decreto 659/2023","artículo 12",48,"a1-4"]],[2024,1,129,["BOE-A-2024-11613","Ley 1/2024","artículo 8",8,"a8"]],[2024,2,24,["BOE-A-2024-22935","Real Decreto 1125/2024","artículo 9",10,"a9"]],[2024,3,4,["BOE-A-2024-22928","Real Decreto-ley 6/2024","artículo 3",12,"a3"]],[2024,5,1,["BOE-A-2024-11613","Ley 1/2024","artículo 6",8,"a6"]],[2025,1,20,["BOE-A-2025-17189","Real Decreto 715/2025","artículo 9",9,"a9"]],[2025,2,3,["BOE-A-2025-24545","Ley 9/2025","artículo 51",3,"a5-3"]],[2025,3,1,["BOE-A-2025-24545","Ley 9/2025","artículo 26",5,"a2-8"]],[2025,6,3,["BOE-A-2025-8160","Real Decreto 346/2025","artículo 3",6,"a3"]],[2025,7,2,["BOE-A-2025-8160","Real Decreto 346/2025","artículo 5",7,"a5"]],[2026,1,44,["BOE-A-2026-6544","Real Decreto-ley 7/2026","artículo 50",7,"a5-2"]],[2026,2,8,["BOE-A-2026-6544","Real Decreto-ley 7/2026","artículo 51",10,"a5-3"]]],nums=[14,16,21,24,45,68,121,122,123,124],mx=[[170,47,31,24,38,54,46,46,26,23],[47,120,23,24,9,24,36,35,16,12],[31,23,71,16,8,17,15,11,12,14],[24,24,16,66,7,15,20,19,14,8],[38,9,8,7,58,36,15,14,16,11],[54,24,17,15,36,102,19,16,18,12],[46,36,15,20,15,19,109,87,7,6],[46,35,11,19,14,16,87,97,7,5],[26,16,12,14,16,18,7,7,79,49],[23,12,14,8,11,12,6,5,49,56]],same=[[170,3,0,0,0,0,0,0,0,0],[3,120,0,0,0,0,0,0,0,0],[0,0,71,4,0,2,0,0,0,0],[0,0,4,66,0,0,0,0,0,0],[0,0,0,0,58,1,0,0,0,0],[0,0,2,0,1,102,0,0,0,0],[0,0,0,0,0,0,109,86,0,0],[0,0,0,0,0,0,86,97,0,0],[0,0,0,0,0,0,0,0,79,49],[0,0,0,0,0,0,0,0,49,56]];
const $=id=>document.getElementById(id),fmt=n=>String(n).replace(/\B(?=(\d{3})+(?!\d))/g,'.'),fill='#165e55',brick='#a03e2d',ink='#172e35';
const periods=['Hasta 1989','1990–94','1995–99','2000–04','2005–09','2010–14','2015–19','2020–24','2025–26'];
function historyChart(labor){
 const groups=labor?[[0,1,0],[1,2,0],[16,3,1],[25,3,1],[25,2,1],[49,5,2],[12,21,0],[2,53,0],[0,21,0]]:[[21,5,1],[23,2,0],[74,13,5],[99,17,8],[125,24,7],[189,34,7],[66,126,9],[1,275,0],[0,86,0]];
 const totals=[0,1,2].map(k=>groups.reduce((s,v)=>s+v[k],0)),cap=labor?80:400;
 $('admin').setAttribute('aria-pressed',!labor);$('labor').setAttribute('aria-pressed',labor);
 $('intro').querySelectorAll('span').forEach((el,k)=>el.setAttribute('aria-hidden',k!==Number(labor)));
 const name=(a,b)=>'<span class="variants"><span aria-hidden="'+labor+'">'+a+'</span><span aria-hidden="'+(!labor)+'">'+b+'</span></span>';
 let h='<b>'+name('Ley 30/1992','Estatuto de 1995')+'<em>'+totals[0]+'</em></b><span></span><b>'+name('Ley 39/2015','Estatuto de 2015')+'<em>'+totals[1]+'</em></b>';
 const bar=(n,side)=>'<span class="side '+side+'"><i style="--width:'+n/cap*100+'%"></i>'+n+'</span>';
 const summary=k=>{
  const [a,b,both]=groups[k],u=a+b-both;
  return u+(u===1?' norma distinta':' normas distintas')+' · Solo el texto anterior ('+(a-both)+') · Solo el de 2015 ('+(b-both)+') · Ambos ('+both+')'
 };
 groups.forEach(([a,b],k)=>h+='<button type="button" class="period" aria-pressed="false" aria-label="'+periods[k]+'. '+summary(k)+'">'+bar(a,'left')+'<span class="center">'+periods[k]+'</span>'+bar(b,'right')+'</button>');
 const ticks=[0,1,2,3,4].map(n=>'<span>'+n*cap/4+'</span>');
 $('mirror').innerHTML=h+'<div class="tick">'+ticks.slice().reverse().join('')+'</div><div></div><div class="tick">'+ticks.join('')+'</div>';
 const buttons=[...$('mirror').querySelectorAll('button')];
 let fixed=-1;
 function read(k){
  buttons.forEach((b,j)=>{b.classList.toggle('inspected',j===k);b.setAttribute('aria-pressed',j===fixed)});
  $('periodTitle').textContent=k<0?'Por periodo':periods[k];
  $('periodText').textContent=k<0?'Elige una fila para ver cuántas normas citan ambos textos y cuántas citan solo uno.':summary(k);
 }
 buttons.forEach((b,k)=>{
  b.onpointerenter=e=>{if(e.pointerType==='mouse')read(k)};
  b.onfocus=()=>{if(b.matches(':focus-visible'))read(k)};
  b.onblur=()=>read(fixed);
  b.onclick=()=>{fixed=fixed===k?-1:k;read(fixed)};
  b.onkeydown=e=>{
   if(e.key==='Escape'){fixed=-1;read(-1)}
   if(e.key==='ArrowDown'||e.key==='ArrowUp'){
    e.preventDefault();buttons[(k+(e.key==='ArrowDown'?1:-1)+buttons.length)%buttons.length].focus()
   }
  };
 });
 $('mirror').onpointerleave=()=>read(fixed);
 $('mirror').onpointerover=e=>{if(e.pointerType==='mouse'&&!e.target.closest('.period'))read(fixed)};
 read(-1);
 $('timeNote').textContent=totals[2];
}
$('admin').onclick=()=>historyChart(false);$('labor').onclick=()=>historyChart(true);historyChart(false);
let from=1978,visible=[],selected=rows.find(p=>p[1]===2423),w,h,prevW=0;
const size=n=>2.45+Math.log2(n)*.85;
 const lawName=(boe,name)=>({'BOE-A-1885-6627':'Código de Comercio','BOE-A-1882-6036':'Ley de Enjuiciamiento Criminal','BOE-A-1889-4763':'Código Civil','BOE-A-1978-31229':'Constitución'})[boe]||name.replace(/\.$/,'').slice(0,55)+(name.length>55?'…':'');
function pick(d){
 selected=d;const [y,n,m,[boe,name,label,cites,anchor]]=d;
 const law=lawName(boe,name);
 $('focusName').textContent=law+' · '+label.replace('artículo','art.');
 // El año es el de publicación en el BOE de la norma citada, no el de la cita
 $('measure').textContent='BOE de '+y+' · '+fmt(cites)+(cites==1?' cita':' citas')+' de '+fmt(n)+(n===1?' norma externa':' normas externas')+(m>1?' · El más citado de los '+fmt(m)+' artículos de este punto':'');
 $('open').href='https://www.boe.es/buscar/act.php?id='+boe+'#'+encodeURIComponent(anchor);
 const ring=$('ring');ring.setAttribute('cx',d.x);ring.setAttribute('cy',d.y);ring.setAttribute('r',size(m)+3);
}
function graph(){
 let plot=$('plot');w=plot.clientWidth;h=plot.clientHeight;if(!w||!h)return;prevW=w;
 const narrow=w<550,L=narrow?44:53,R=w-17,B=h-51,U=7;
 const X=y=>L+(R-L)*(y-from)/(2026-from),Y=n=>B-(B-U)*Math.log(n)/Math.log(4400);
 visible=rows.filter(p=>p[0]>=from);
 $('lead').innerHTML='De los <strong>'+fmt(visible.reduce((a,p)=>a+p[2],0))+' artículos</strong> del gráfico, <strong>'+fmt(visible.reduce((a,p)=>a+(p[1]===1?p[2]:0),0))+'</strong> reciben citas de una sola norma externa. Al artículo 149 de la Constitución lo citan <strong>2.423</strong> normas externas. Pulsa un punto para ver un ejemplo.';
 let svg='<svg aria-hidden="true" viewBox="0 0 '+w+' '+h+'" style="font:'+(w>960?14:12)+'px Segoe UI,Arial,sans-serif">';
 function line(x,y,z,b,col='#d7d9ca'){svg+='<path stroke="'+col+'" fill="none" d="M'+x+' '+y+' L'+z+' '+b+'"/>'}
 function txt(x,y,s,a='middle',c='#52625e',b=400){svg+='<text x="'+x+'" y="'+y+'" text-anchor="'+a+'" fill="'+c+'" font-weight="'+b+'">'+s+'</text>'}
 for(const n of [1,3,10,30,100,300,1000,3000]){let y=Y(n);line(L-4,y,R+4,y);txt(L-9,y+4,fmt(n),'end')}
 const years=from===1978?(narrow?[1978,1990,2000,2010,2026]:[1978,1985,1990,1995,2000,2005,2010,2015,2020,2026]):(narrow?[1882,1920,1960,2000,2026]:[1882,1900,1920,1940,1960,1980,2000,2026]);
 for(const y of years){line(X(y),B+4,X(y),B+10,'#879b94');txt(X(y),B+25,y)}
 txt((L+R)/2,B+46,'Año de publicación de la norma citada','middle',ink);
 for(const d of visible){
  const [year,num,m]=d;d.x=X(year);d.y=Y(num);
  svg+='<circle class="cloudMark" cx="'+d.x+'" cy="'+d.y+'" r="'+size(m)+'" fill="'+(fill)+'" fill-opacity="'+(num>90?.91:.55)+'" stroke="#f6f2e7" stroke-width=".45"/>';
 }
 function tag(yr,n,caption,dx,dy){
  let x=X(yr),y=Y(n),tx=x+dx,ty=y+dy;
  line(x+Math.sign(dx)*4,y,tx,ty-4,fill);txt(tx+Math.sign(dx)*4,ty,caption,dx<0?'end':'start',ink,600)
 }
 tag(1978,2423,narrow?'Art. 149 CE': 'Art. 149 · Constitución',from===1978?16:-19,6);
 tag(2015,170,'Art. 14 · Ley 39/2015',-12,-19);
 if(!narrow&&from===1978)tag(1978,150,'Art. 27 · Constitución',18,-12);
 if(from!==1978)tag(1885,101,narrow?'Art. 42':'Art. 42 · Código de Comercio',15,-11);
 svg+='<circle id="ring" stroke="'+brick+'" stroke-width="1.7" fill="none"/><g id="pointGuide" visibility="hidden"><path id="guides" fill="none" stroke="#984332" stroke-width="1" stroke-dasharray="3 4"/><circle id="hotDot" fill="#aa422d" stroke="#fff9ee" stroke-width="1.5"/></g></svg>';
 plot.innerHTML=svg+'<div class="pointTip" id="pointTip" hidden aria-hidden="true"></div>';preview(null);
 $('sizes').innerHTML=[1,10,100,500].map(n=>'<span class="key"><i style="width:'+size(n)*2+'px;height:'+size(n)*2+'px"></i>'+n+'</span>').join('');
 pick(selected[0]<from?rows.find(p=>p[1]===2423):selected)
}
let previewPoint=null;
function preview(d){
 const plot=$('plot'),guide=$('pointGuide'),tip=$('pointTip');
 if(!tip)return;
 previewPoint=d;plot.classList.toggle('reading',!!d);tip.hidden=!d;
 guide.setAttribute('visibility',d?'visible':'hidden');
 if(!d)return;
 const [year,num,count,[boe,name,label,cites]]=d;
 const law=lawName(boe,name);
 const title=document.createElement('b'),stats=document.createElement('span'),example=document.createElement('span');
 title.textContent='BOE de '+year+' · '+fmt(num)+(num===1?' norma externa':' normas externas');
 stats.textContent=(count>1?fmt(count)+' artículos en este punto. Ejemplo · ':'')+law+' · '+label.replace('artículo','art.');
 example.textContent=fmt(cites)+(cites===1?' cita externa':' citas externas')+' a este artículo';
 tip.replaceChildren(title,stats,example);
 const left=d.x+18+tip.offsetWidth<w?d.x+18:d.x-tip.offsetWidth-18;
 tip.style.left=Math.max(2,Math.min(w-tip.offsetWidth-2,left))+'px';
 const fitsSide=left>=0;
 const ty=fitsSide?d.y-tip.offsetHeight/2:(d.y>h/2?d.y-tip.offsetHeight-18:d.y+18);
 tip.style.top=Math.max(2,Math.min(ty,h-tip.offsetHeight-2))+'px';
 $('guides').setAttribute('d','M'+(w<550?44:53)+' '+d.y+'H'+d.x+'V'+(h-51));
 const mark=$('hotDot');mark.setAttribute('cx',d.x);mark.setAttribute('cy',d.y);mark.setAttribute('r',size(count)+1.5);
}
function inspect(e){
 const b=$('plot').getBoundingClientRect();let best=Infinity,item;
 for(const d of visible){let gap=Math.hypot(e.clientX-b.left-d.x,e.clientY-b.top-d.y);if(gap<best){best=gap;item=d}}
 const near=best<(e.pointerType==='touch'?24:Math.max(11,size(item[2])+3))?item:null;
 $('plot').style.cursor=near?'pointer':'default';
 if(e.type==='click'){if(near)pick(near);preview(null);return}
 if(near!==previewPoint)preview(near)
}
$('plot').onpointermove=e=>{if(e.pointerType==='mouse')inspect(e)};
$('plot').onpointerleave=$('plot').onblur=()=>preview(null);
$('plot').onclick=inspect;
$('plot').onfocus=()=>{if($('plot').matches(':focus-visible'))preview(selected)};
$('plot').onkeydown=e=>{
 if(e.key==='Escape'){preview(null);return}
 if(!e.key.startsWith('Arrow'))return;
 e.preventDefault();step(/Down|Left/.test(e.key)?-1:1);preview(selected)
};

function step(offset){pick(visible[(visible.indexOf(selected)+offset+visible.length)%visible.length])}
$('prev').onclick=()=>step(-1);$('plotNext').onclick=()=>step(1);
for(const [id,y] of [['recent',1978],['all',1882]])$(id).onclick=()=>{from=y;$('recent').setAttribute('aria-pressed',from===1978);$('all').setAttribute('aria-pressed',from===1882);graph()};
new ResizeObserver(()=>{if($('plot').clientWidth&&$('plot').clientWidth!==prevW)graph()}).observe($('plot'));
let current=[0,1];
function compare(a,b,looking=false){
 $('matrix').classList.toggle('looking',looking);
 document.querySelector('.pairData').setAttribute('aria-live',looking?'off':'polite');
 const row=a,col=b;if(a>b)[a,b]=[b,a];if(!looking)current=[a,b];const x=nums[a],y=nums[b],both=mx[a][b],A=mx[a][a],B=mx[b][b],total=A+B-both;
 $('pairTitle').textContent='Artículos '+x+' y '+y;
 $('sentence').textContent=both+' de las '+B+' normas que citan el '+y+' también citan el '+x+'.';
 const slices=[A-both,both,B-both],labels=['Solo el '+x,'Ambos artículos','Solo el '+y];
 $('breakdown').innerHTML=slices.map((n,i)=>'<li><span>'+labels[i]+'</span><b>'+n+'</b></li>').join('');
 document.querySelectorAll('.strip span').forEach((el,k)=>el.style.flex=slices[k]);
 $('union').textContent=total;
 const together=same[a][b];
 $('sameText').textContent=together===0?'En las '+both+' normas, las citas se detectaron en fragmentos separados.':together===both?'Las '+both+' normas citan ambos artículos en un mismo fragmento.':'De esas '+both+' normas, '+together+' los citan en un mismo fragmento.';
 if(!looking)$('alt').textContent=a===0&&b===1?'Comparar el 121 y el 122 →':'Comparar el 14 y el 16 →';
 for(const el of $('matrix').children){
  if(el.tagName==='BUTTON'){
   const i=+el.dataset.a,j=+el.dataset.b;
   el.classList.toggle('axisLit',looking&&(i===row||j===col));
   el.classList.toggle('preview',looking&&i===row&&j===col);
   if(!looking)el.setAttribute('aria-pressed',(i===a&&j===b)||(i===b&&j===a));
  }
  else el.classList.toggle('hot',[x,y].includes(+el.textContent))
 }
}
for(let a=-1;a<nums.length;a++)for(let b=-1;b<nums.length;b++){
 const label=a<0||b<0;
 const el=document.createElement(label||a===b?'span':'button');
 if(label)el.textContent=nums[Math.max(a,b)]||'Art.';
 else if(a===b)el.textContent='·';
 else{
  const v=mx[a][b],p=Math.sqrt(v/87);
  el.textContent=v;el.dataset.a=a;el.dataset.b=b;
  el.style.setProperty('--fill','rgb('+[235-214*p,239-145*p,227-146*p].map(Math.round).join(',')+')');
  el.style.setProperty('--label',p>.68?'white':ink);
  el.setAttribute('aria-label','Artículos '+nums[a]+' y '+nums[b]+', '+v+' normas en común');
  el.onclick=()=>compare(a,b);el.tabIndex=a<b?0:-1;
  el.onpointerenter=e=>{if(e.pointerType==='mouse')compare(a,b,true)};
  el.onfocus=()=>{if(el.matches(':focus-visible'))compare(a,b,true)};
  el.onkeydown=e=>{
   if(e.key==='Escape'){restorePair();return}
   if(!e.key.startsWith('Arrow'))return;
   e.preventDefault();
   const di=e.key==='ArrowDown'?1:e.key==='ArrowUp'?-1:0,dj=e.key==='ArrowRight'?1:e.key==='ArrowLeft'?-1:0;
   let i=a+di,j=b+dj;
   if(i===j){i+=di;j+=dj}
   $('matrix').querySelector('[data-a="'+i+'"][data-b="'+j+'"]')?.focus()
  }
 }
 $('matrix').append(el)
}
function restorePair(){compare(...current)}
$('matrix').onpointerleave=restorePair;
$('matrix').onfocusout=e=>{if(!$('matrix').contains(e.relatedTarget))restorePair()};

$('alt').onclick=()=>current[0]===0&&current[1]===1?compare(6,7):compare(0,1);compare(0,1);
return graph;
};

window.__startAlternativaB();
