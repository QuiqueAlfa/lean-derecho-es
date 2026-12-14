/* Buscador de normas y artículos del BOE · variante B3 · campo en barra y panel a todo el ancho · script clásico
 * window.BuscadorBOE.montar({ contenedor, panel, norma, articulo, seleccionar[, atajosInternos] })
 *
 * Variante B3 (sobre B2: catálogo, rangos y tramos sin escribir). El componente se
 * reparte en dos contenedores de la página:
 *   · contenedor (#buscador): SOLO el campo de búsqueda (y, si se piden, atajos
 *     compactos a su lado). Plegado no ocupa más altura que el campo.
 *   · panel (#panelBusqueda): div externo vacío a todo el ancho bajo la barra. Aquí
 *     van TODAS las opciones: barra de paso con migas y salida, normas habituales,
 *     catálogo por rango, tramos de artículos, avisos y resultados. El script le
 *     pone hidden cuando está plegado y se lo quita al abrir; nunca toca su
 *     posición ni su anchura (eso es de la página).
 *   Sin panel (pruebas, páginas antiguas) todo se monta dentro del contenedor, como B2.
 *
 * Nada cambia en la página hasta confirmar un artículo vigente e inequívoco.
 *
 * API pública (window.BuscadorBOE):
 *   montar({ contenedor, panel, norma, articulo, seleccionar[, atajosInternos] })
 *   actualizar(norma, articulo)   enfocar()   cerrar()
 *   explorarNormas()     abre el catálogo de normas en el panel
 *   explorarArticulos()  abre los artículos de la norma en consulta (si no hay,
 *                        abre el catálogo de normas)
 * Los dos últimos están pensados para los botones exteriores «Cambiar norma» y
 * «Cambiar artículo»: el foco entra en el panel y vuelve al botón de origen con
 * «Volver al resultado» o Esc. El panel no repite esos botones: dentro solo hay una
 * miga «Normas» para retroceder un nivel. montar({ atajosInternos }): true añade
 * «Cambiar norma» y «Otro artículo de…» junto al campo; false (lo previsto con
 * panel) no muestra ningún atajo; por defecto, solo «Explorar» sin consulta.
 *
 * Evento: el contenedor (#buscador) emite CustomEvent 'buscador:estado' (bubbles)
 * cada vez que cambia el despliegue, con detail = { abierto: boolean, vista }:
 * vista es 'plegado' | 'normas' | 'articulos' | 'busqueda'. */
(function (global) {
  'use strict';

  /* Páginas cortas: las opciones viven en el flujo de la página, no en una ventana */
  var PAGE_SIZE_NORMAS = 10;
  var PAGE_SIZE_ARTICULOS = 20;
  /* Catálogo por rango: se muestran de 20 en 20 y «Mostrar más» añade otras 20 */
  var LOTE_CATALOGO = 20;
  /* Artículos por tramos: de 20 en 20; en normas muy largas, un nivel previo de
   * 100 o 200 artículos. Las normas cortas se listan enteras, sin saltos. */
  var TRAMO_ARTICULOS = 20;
  var MAX_SIN_TRAMOS = 30;
  /* Cada norma sin caché obliga a descargar y verificar un lote de fichas (~450 KB).
   * Se espera a que el usuario deje de teclear y solo se consultan normas con una
   * coincidencia inequívoca; si la norma es dudosa, se pide elegirla. */
  var DIRECT_DEBOUNCE_MS = 220;
  var MAX_DIRECT_CANDIDATES = 2;
  var MARGEN_CONFIANZA = 160;
  var MAX_DIRECT_RESULTS = 8;
  var MAX_OTRAS_NORMAS = 3;
  var TEXTO_AMBIGUO =
    'Este número se repite en otro precepto vigente de la misma norma y las citas no dicen a cuál se refieren: no hay recuento inequívoco.';

  var MESES_CORTO = [
    'ene', 'feb', 'mar', 'abr', 'may', 'jun',
    'jul', 'ago', 'sep', 'oct', 'nov', 'dic'
  ];

  var MESES_REGEX = /^(?:enero|febrero|marzo|abril|mayo|junio|julio|agosto|septiembre|setiembre|octubre|noviembre|diciembre)\b/;

  var STOPWORDS = Object.create(null);
  [
    'de', 'del', 'la', 'las', 'el', 'los', 'por', 'para', 'en', 'a', 'al',
    'y', 'o', 'e', 'se', 'que', 'con', 'sobre', 'su', 'sus', 'un', 'una',
    'unos', 'unas'
  ].forEach(function (w) { STOPWORDS[w] = true; });

  var RANGO_PRIORIDAD = {
    constitucion: 100,
    ley_organica: 92,
    ley: 86,
    real_decreto_legislativo: 78,
    real_decreto_ley: 74,
    real_decreto: 66,
    decreto_ley: 60,
    decreto: 54,
    reglamento: 50,
    orden: 44,
    resolucion: 36,
    acuerdo_internacional: 30,
    circular: 26,
    instruccion: 22,
    acuerdo: 18,
    otro: 10
  };

  /* Siglas y denominaciones usuales como refuerzo si el índice no las trae ya */
  var ALIAS_CANONICOS = {
    'BOE-A-1978-31229': ['CE', 'Constitución', 'Constitución Española', 'Carta Magna'],
    'BOE-A-2015-10565': ['LPAC', 'LPACAP', 'Ley 39/2015', 'Procedimiento Administrativo Común'],
    'BOE-A-2015-10566': ['LRJSP', 'Ley 40/2015', 'Régimen Jurídico del Sector Público'],
    'BOE-A-1889-4763': ['CC', 'Código Civil'],
    'BOE-A-1995-25444': ['CP', 'Código Penal', 'LO 10/1995'],
    'BOE-A-2015-11430': ['ET', 'TRLET', 'Estatuto de los Trabajadores'],
    'BOE-A-2017-12902': ['LCSP', 'Ley de Contratos', 'Ley 9/2017'],
    'BOE-A-2000-323': ['LEC', 'Ley de Enjuiciamiento Civil', 'Ley 1/2000'],
    'BOE-A-1882-6036': ['LECrim', 'Ley de Enjuiciamiento Criminal'],
    'BOE-A-2003-23186': ['LGT', 'Ley General Tributaria', 'Ley 58/2003'],
    'BOE-A-2018-16673': ['LOPDGDD', 'LOPD', 'LO 3/2018', 'Protección de Datos'],
    'BOE-A-2010-10544': ['LSC', 'TRLSC', 'Ley de Sociedades de Capital'],
    'BOE-A-2015-11724': ['LGSS', 'TRLGSS', 'Ley General de la Seguridad Social'],
    'BOE-A-1998-16718': ['LJCA', 'Ley 29/1998', 'Jurisdicción Contencioso-administrativa'],
    'BOE-A-1985-12666': ['LOPJ', 'LO 6/1985', 'Poder Judicial'],
    'BOE-A-2015-11719': ['TREBEP', 'EBEP', 'Estatuto Básico del Empleado Público'],
    'BOE-A-2011-15936': ['LRJS', 'Ley 36/2011', 'Jurisdicción Social'],
    'BOE-A-1995-24292': ['LPRL', 'Ley 31/1995', 'Prevención de Riesgos Laborales'],
    'BOE-A-2006-20764': ['LIRPF', 'IRPF', 'Ley 35/2006'],
    'BOE-A-1992-28740': ['LIVA', 'IVA', 'Ley 37/1992'],
    'BOE-A-1994-26003': ['LAU', 'Ley 29/1994', 'Arrendamientos Urbanos'],
    'BOE-A-1960-10906': ['LPH', 'Propiedad Horizontal'],
    'BOE-A-1979-23709': ['LOTC', 'LO 2/1979', 'Tribunal Constitucional'],
    'BOE-A-1985-5392': ['LBRL', 'Ley 7/1985', 'Bases del Régimen Local'],
    'BOE-A-1996-8930': ['LPI', 'TRLPI', 'Propiedad Intelectual'],
    'BOE-A-2020-4859': ['LC', 'TRLC', 'Ley Concursal']
  };

  var NORMAS_DESTACADAS = [
    'BOE-A-1978-31229',
    'BOE-A-2015-10565',
    'BOE-A-2015-10566',
    'BOE-A-1889-4763',
    'BOE-A-1995-25444',
    'BOE-A-2015-11430',
    'BOE-A-2017-12902',
    'BOE-A-2000-323',
    'BOE-A-2003-23186',
    'BOE-A-2018-16673',
    'BOE-A-2010-10544',
    'BOE-A-2015-11724',
    'BOE-A-1998-16718',
    'BOE-A-1985-12666',
    'BOE-A-2015-11719',
    'BOE-A-1882-6036'
  ];

  var DESTACADA_ORDEN = Object.create(null);
  NORMAS_DESTACADAS.forEach(function (id, idx) {
    DESTACADA_ORDEN[id] = NORMAS_DESTACADAS.length - idx;
  });

  /* Denominación usual para mostrar normas cuyo nombre corto oficial no es reconocible
   * (p. ej. «Real Decreto de 24 de julio de 1889» es el Código Civil). */
  var NOMBRE_USUAL = {
    'BOE-A-1889-4763': 'Código Civil',
    'BOE-A-1995-25444': 'Código Penal',
    'BOE-A-2015-11430': 'Estatuto de los Trabajadores',
    'BOE-A-2000-323': 'Ley de Enjuiciamiento Civil',
    'BOE-A-1882-6036': 'Ley de Enjuiciamiento Criminal',
    'BOE-A-2010-10544': 'Ley de Sociedades de Capital',
    'BOE-A-2015-11724': 'Ley General de la Seguridad Social',
    'BOE-A-2015-11719': 'Estatuto Básico del Empleado Público',
    'BOE-A-2020-4859': 'Ley Concursal',
    'BOE-A-1996-8930': 'Ley de Propiedad Intelectual'
  };

  /* Normas habituales del catálogo: selección editorial explícita (no por cifras),
   * con el nombre por el que se las conoce y una nota breve que las distingue. Si
   * alguna faltara o no estuviera vigente en el corte, simplemente no se muestra. */
  var NORMAS_HABITUALES = [
    { id: 'BOE-A-1978-31229', nombre: 'Constitución Española', nota: 'CE · 1978' },
    { id: 'BOE-A-1889-4763', nombre: 'Código Civil', nota: 'CC · 1889' },
    { id: 'BOE-A-1995-25444', nombre: 'Código Penal', nota: 'LO 10/1995' },
    { id: 'BOE-A-2015-11430', nombre: 'Estatuto de los Trabajadores', nota: 'RDLeg. 2/2015' },
    { id: 'BOE-A-2015-10565', nombre: 'Ley 39/2015', nota: 'Procedimiento administrativo común' },
    { id: 'BOE-A-2015-10566', nombre: 'Ley 40/2015', nota: 'Régimen jurídico del sector público' },
    { id: 'BOE-A-2000-323', nombre: 'Ley de Enjuiciamiento Civil', nota: 'LEC · Ley 1/2000' },
    { id: 'BOE-A-1882-6036', nombre: 'Ley de Enjuiciamiento Criminal', nota: 'LECrim · 1882' }
  ];

  /* Categorías del catálogo completo, en orden de jerarquía normativa */
  var CATEGORIAS_RANGO = [
    { clave: 'constitucion', nombre: 'Constitución' },
    { clave: 'ley_organica', nombre: 'Leyes orgánicas' },
    { clave: 'ley', nombre: 'Leyes' },
    { clave: 'real_decreto_legislativo', nombre: 'Reales decretos legislativos' },
    { clave: 'real_decreto_ley', nombre: 'Reales decretos-leyes' },
    { clave: 'decreto_ley', nombre: 'Decretos-leyes' },
    { clave: 'real_decreto', nombre: 'Reales decretos' },
    { clave: 'decreto', nombre: 'Decretos' },
    { clave: 'reglamento', nombre: 'Reglamentos' },
    { clave: 'orden', nombre: 'Órdenes' },
    { clave: 'resolucion', nombre: 'Resoluciones' },
    { clave: 'circular', nombre: 'Circulares' },
    { clave: 'instruccion', nombre: 'Instrucciones' },
    { clave: 'acuerdo_internacional', nombre: 'Acuerdos internacionales' },
    { clave: 'acuerdo', nombre: 'Acuerdos' },
    { clave: 'otro', nombre: 'Otras normas' }
  ];

  /* Disposiciones agrupadas por clase en la navegación de artículos */
  var CLASES_DISPOSICION = [
    { clave: 'disposicion_adicional', nombre: 'Adicionales', uno: 'Adicional', largo: 'Disposiciones adicionales', largoUno: 'Disposición adicional' },
    { clave: 'disposicion_transitoria', nombre: 'Transitorias', uno: 'Transitoria', largo: 'Disposiciones transitorias', largoUno: 'Disposición transitoria' },
    { clave: 'disposicion_derogatoria', nombre: 'Derogatorias', uno: 'Derogatoria', largo: 'Disposiciones derogatorias', largoUno: 'Disposición derogatoria' },
    { clave: 'disposicion_final', nombre: 'Finales', uno: 'Final', largo: 'Disposiciones finales', largoUno: 'Disposición final' }
  ];

  /* Ejemplos de reposo comprobados contra el corte de datos: todos existen y están
   * vigentes. Cada uno enseña una forma distinta de escribir la consulta. Se omiten
   * los de la norma que ya está en consulta para no repetir lo seleccionado. */
  var EJEMPLOS_ARTICULO = [
    { consulta: 'art. 14 Ley 39/2015', norma: 'BOE-A-2015-10565', nota: 'artículo y número de ley' },
    { consulta: 'art. 1902 Código Civil', norma: 'BOE-A-1889-4763', nota: 'artículo y nombre usual' },
    { consulta: '149 CE', norma: 'BOE-A-1978-31229', nota: 'número y sigla, sin «art.»' },
    { consulta: 'art. 48 ET', norma: 'BOE-A-2015-11430', nota: 'artículo y sigla' }
  ];
  var EJEMPLOS_NORMA = [
    { consulta: 'Ley 40/2015', norma: 'BOE-A-2015-10566', nota: 'solo la norma; luego el artículo' },
    { consulta: 'Código Penal', norma: 'BOE-A-1995-25444', nota: 'solo la norma; luego el artículo' }
  ];

  var LATIN_SUFIJO = '(?:bis|ter|quater|quinquies|sexies|septies|octies|nonies|decies|undecies|duodecies|terdecies|quaterdecies|quindecies)';
  var ART_SPEC_SRC = '(?:unico|\\d+(?:\\s*[-]?\\s*' + LATIN_SUFIJO + '(?:\\s+\\d+)?)?(?:\\.\\d+)*(?:\\.[a-z]\\)?)?)';

  var RE_EXPLICIT_LEAD = new RegExp(
    '^(?:art(?:iculo)?s?\\.?|a\\.)\\s*(?:n\\.?[ºo°]|num\\.?)?\\s*(' + ART_SPEC_SRC + ')(?![/\\d])(?:\\s+(?:de\\s+la|del|de|en\\s+la|en\\s+el|en)\\s+|\\s*[,:\\-]\\s*|\\s+)(.+)$'
  );
  var RE_EXPLICIT_TRAIL = new RegExp(
    '^(.+?)(?:\\s*[,:\\-]\\s*|\\s+)(?:art(?:iculo)?s?\\.?)\\s*(?:n\\.?[ºo°]|num\\.?)?\\s*(' + ART_SPEC_SRC + ')(?![/\\d])$'
  );
  var RE_IMPLICIT_LEAD = new RegExp(
    '^(\\d+(?:\\s*[-]?\\s*' + LATIN_SUFIJO + ')?(?:\\.\\d+)*)(?![/\\d-])(?:\\s+(?:de\\s+la|del|de)\\s+|\\s+)(.+)$'
  );
  var RE_IMPLICIT_TRAIL = new RegExp(
    '^(.+?)(?:\\s*,\\s*|\\s+)(\\d+(?:\\s*[-]?\\s*' + LATIN_SUFIJO + ')?(?:\\.\\d+)*)$'
  );
  var RE_LATIN_GLUED = new RegExp('^(\\d+)\\s*[-]?\\s*(' + LATIN_SUFIJO + ')(?:\\s+(\\d+))?$');
  var RE_SOLO_RANGO = /^(?:ley|ley\s+organica|lo|l\s+o|real\s+decreto|real\s+decreto\s+ley|real\s+decreto\s+legislativo|rd|rdl|rdleg|decreto|decreto\s+ley|orden|resolucion|circular|instruccion|acuerdo|reglamento)$/;

  /* ------------------------------------------------------------------ *
   * Normalización y análisis de consultas
   * ------------------------------------------------------------------ */

  function quitarTildes(texto) {
    if (texto == null) return '';
    return String(texto)
      .normalize('NFD')
      .replace(/[\u0300-\u036f]/g, '');
  }

  function normalizarTexto(texto) {
    return quitarTildes(texto)
      .toLowerCase()
      .replace(/[\u00a0\u2007\u202f\u00ad]/g, ' ')
      .replace(/[«»""''`´]/g, ' ')
      .replace(/[–—−]/g, '-')
      .replace(/\s+/g, ' ')
      .trim();
  }

  function normalizarPalabras(texto) {
    return normalizarTexto(texto)
      .replace(/[^a-z0-9]+/g, ' ')
      .replace(/\s+/g, ' ')
      .trim();
  }

  function tokenizar(texto) {
    var p = normalizarPalabras(texto);
    return p ? p.split(' ') : [];
  }

  function formatearCorte(corte) {
    if (!corte || typeof corte !== 'string') return '';
    var m = /^(\d{4})-(\d{2})-(\d{2})/.exec(corte.trim());
    if (!m) return '';
    var anio = m[1];
    var mesIdx = parseInt(m[2], 10) - 1;
    var dia = parseInt(m[3], 10);
    if (mesIdx < 0 || mesIdx > 11 || !dia) return '';
    return dia + ' ' + MESES_CORTO[mesIdx] + ' ' + anio;
  }

  function clasificarRango(rango, corto, titulo) {
    var fuentes = [rango, corto, titulo];
    for (var i = 0; i < fuentes.length; i++) {
      var s = normalizarTexto(fuentes[i]);
      if (!s) continue;
      if (i > 0) s = s.slice(0, 60);
      if (/\bconstitucion\b/.test(s) && (i === 0 || /^constitucion\b/.test(s))) return 'constitucion';
      if (/\breal\s+decreto\s+legislativo\b/.test(s)) return 'real_decreto_legislativo';
      if (/\breal\s+decreto[\s-]+ley\b/.test(s)) return 'real_decreto_ley';
      if (/\breal\s+decreto\b/.test(s)) return 'real_decreto';
      if (/\bley\s+organica\b/.test(s)) return 'ley_organica';
      if (/\bdecreto[\s-]+ley\b/.test(s)) return 'decreto_ley';
      if (/\bdecreto\b/.test(s) && (i === 0 || /^decreto\b/.test(s))) return 'decreto';
      if (/\bacuerdo\s+internacional\b/.test(s)) return 'acuerdo_internacional';
      if (/\b(?:real\s+)?orden\b/.test(s) && (i === 0 || /^(?:real\s+)?orden\b/.test(s))) return 'orden';
      if (/\bresolucion\b/.test(s) && (i === 0 || /^resolucion\b/.test(s))) return 'resolucion';
      if (/\bcircular\b/.test(s) && (i === 0 || /^circular\b/.test(s))) return 'circular';
      if (/\binstruccion\b/.test(s) && (i === 0 || /^instruccion\b/.test(s))) return 'instruccion';
      if (/\bacuerdo\b/.test(s) && (i === 0 || /^acuerdo\b/.test(s))) return 'acuerdo';
      if (/\breglamento\b/.test(s) && (i === 0 || /^reglamento\b/.test(s))) return 'reglamento';
      if (/\bley\b/.test(s) && (i === 0 || /^ley\b/.test(s))) return 'ley';
    }
    return 'otro';
  }

  function normalizarNumAnio(numStr, anioStr) {
    var n = String(parseInt(numStr, 10));
    return n + '/' + anioStr;
  }

  function extraerNumAniosPropios(norma) {
    var encontrados = [];
    var vistos = Object.create(null);
    function add(val) {
      if (val && !vistos[val]) {
        vistos[val] = true;
        encontrados.push(val);
      }
    }

    var fuentes = [];
    if (norma.corto) fuentes.push(normalizarTexto(norma.corto));
    if (norma.titulo) {
      var t = normalizarTexto(norma.titulo);
      var corte = t.search(/,|(?:\bpor\s+el\s+que\b|\bpor\s+la\s+que\b|\bque\s+modifica\b|\bsobre\b|\bde\s+desarrollo\b)/);
      fuentes.push(corte > 0 ? t.slice(0, corte) : t.slice(0, 72));
    }

    for (var i = 0; i < fuentes.length; i++) {
      var s = fuentes[i];
      if (!s) continue;
      // Ordenes ministeriales tipo AAA/839/2015
      var mo = /\b([a-z]{2,5})\/(\d{1,5})\/((?:18|19|20)\d{2})\b/.exec(s);
      if (mo) {
        var nOrd = String(parseInt(mo[2], 10));
        add(mo[1] + '/' + nOrd + '/' + mo[3]);
        add(nOrd + '/' + mo[3]);
      }
      // Estándar N/YYYY (ej. 39/2015, 1/2000)
      var m = /(?:^|[^0-9/])(\d{1,5})\s*\/\s*((?:18|19|20)\d{2})(?![0-9/])/.exec(s);
      if (m) {
        add(normalizarNumAnio(m[1], m[2]));
      }
    }
    return encontrados;
  }

  function extraerAnioPropio(norma, numAnios) {
    if (numAnios.length) {
      var parts = numAnios[0].split('/');
      return parts[parts.length - 1];
    }
    var mId = /boe-a-((?:18|19|20)\d{2})-/i.exec(norma.id || '');
    if (mId) return mId[1];
    var t = normalizarTexto(norma.titulo || '');
    var mFecha = /\bde\s+((?:18|19|20)\d{2})\b/.exec(t.slice(0, 90));
    if (mFecha) return mFecha[1];
    return '';
  }

  function normalizarNumeroArticulo(raw) {
    var s = normalizarTexto(raw)
      .replace(/^(?:art(?:iculo)?s?\.?|a\.)\s*/i, '')
      .replace(/^(?:n\.?[ºo°]|num\.?)\s*/i, '')
      .replace(/[ºª°]/g, '')
      .replace(/\.$/, '')
      .trim();

    if (!s) return { canonical: '', base: '', suffix: '', raw: '' };
    if (s === 'unico' || s === 'unica') {
      return { canonical: 'unico', base: 'unico', suffix: '', raw: s };
    }

    // Separar posibles apartados tipo "14.2", "14.2.a)" o "149.1.18" -> base "14" / "149"
    var mSub = /^(\d+)\.(\d+(?:\.[a-z0-9]+)*)\)?$/.exec(s);
    if (mSub) {
      var baseSub = String(parseInt(mSub[1], 10));
      return {
        canonical: baseSub + '.' + mSub[2],
        base: baseSub,
        suffix: '',
        subpart: mSub[2],
        raw: s
      };
    }

    var mLat = RE_LATIN_GLUED.exec(s);
    if (mLat) {
      var baseNum = String(parseInt(mLat[1], 10));
      var suf = mLat[2] + (mLat[3] ? ' ' + parseInt(mLat[3], 10) : '');
      return {
        canonical: baseNum + ' ' + suf,
        base: baseNum,
        suffix: suf,
        subpart: '',
        raw: s
      };
    }

    if (/^\d+$/.test(s)) {
      var num = String(parseInt(s, 10));
      return { canonical: num, base: num, suffix: '', subpart: '', raw: s };
    }

    // Ej. "14 bis.2"
    var mLatSub = new RegExp('^(\\d+)\\s*[-]?\\s*(' + LATIN_SUFIJO + ')\\.(\\d+.*)$').exec(s);
    if (mLatSub) {
      var bNum = String(parseInt(mLatSub[1], 10));
      return {
        canonical: bNum + ' ' + mLatSub[2],
        base: bNum,
        suffix: mLatSub[2],
        subpart: mLatSub[3],
        raw: s
      };
    }

    return { canonical: s, base: s, suffix: '', subpart: '', raw: s };
  }

  function analizarConsulta(raw) {
    var limpia = normalizarTexto(raw);
    if (!limpia) {
      return {
        raw: String(raw || ''),
        limpia: '',
        esVacia: true,
        articulo: null,
        normaTexto: ''
      };
    }

    var m = RE_EXPLICIT_LEAD.exec(limpia);
    if (m) {
      var artInfo1 = normalizarNumeroArticulo(m[1]);
      var norm1 = m[2].trim();
      if (artInfo1.canonical && norm1) {
        return {
          raw: String(raw || ''),
          limpia: limpia,
          esVacia: false,
          articulo: {
            raw: m[1].trim(),
            canonical: artInfo1.canonical,
            base: artInfo1.base,
            suffix: artInfo1.suffix,
            subpart: artInfo1.subpart || '',
            explicit: true
          },
          normaTexto: norm1
        };
      }
    }

    m = RE_EXPLICIT_TRAIL.exec(limpia);
    if (m) {
      var norm2 = m[1].replace(/\b(?:de\s+la|del|de)$/, '').trim();
      var artInfo2 = normalizarNumeroArticulo(m[2]);
      if (artInfo2.canonical && norm2) {
        return {
          raw: String(raw || ''),
          limpia: limpia,
          esVacia: false,
          articulo: {
            raw: m[2].trim(),
            canonical: artInfo2.canonical,
            base: artInfo2.base,
            suffix: artInfo2.suffix,
            subpart: artInfo2.subpart || '',
            explicit: true
          },
          normaTexto: norm2
        };
      }
    }

    m = RE_IMPLICIT_LEAD.exec(limpia);
    if (m) {
      var norm3 = m[2].trim();
      if (/[a-z]/.test(norm3) && !MESES_REGEX.test(norm3)) {
        var artInfo3 = normalizarNumeroArticulo(m[1]);
        if (artInfo3.canonical) {
          return {
            raw: String(raw || ''),
            limpia: limpia,
            esVacia: false,
            articulo: {
              raw: m[1].trim(),
              canonical: artInfo3.canonical,
              base: artInfo3.base,
              suffix: artInfo3.suffix,
              subpart: artInfo3.subpart || '',
              explicit: false
            },
            normaTexto: norm3
          };
        }
      }
    }

    m = RE_IMPLICIT_TRAIL.exec(limpia);
    if (m) {
      var norm4 = m[1].trim();
      var norm4Palabras = normalizarPalabras(norm4);
      var terminaConector = /\b(?:de|del|la|el|numero|num|n|ano)$/.test(norm4Palabras);
      if (
        /[a-z]/.test(norm4) &&
        !terminaConector &&
        !RE_SOLO_RANGO.test(norm4Palabras)
      ) {
        var artInfo4 = normalizarNumeroArticulo(m[2]);
        if (artInfo4.canonical) {
          return {
            raw: String(raw || ''),
            limpia: limpia,
            esVacia: false,
            articulo: {
              raw: m[2].trim(),
              canonical: artInfo4.canonical,
              base: artInfo4.base,
              suffix: artInfo4.suffix,
              subpart: artInfo4.subpart || '',
              explicit: false
            },
            normaTexto: norm4
          };
        }
      }
    }

    return {
      raw: String(raw || ''),
      limpia: limpia,
      esVacia: false,
      articulo: null,
      normaTexto: limpia
    };
  }

  function detectarRangoEnConsulta(textoNorm) {
    var reglas = [
      { key: 'real_decreto_legislativo', re: /(?:^|\b)(?:real\s+decreto\s+legislativo|r\.?\s*d\.?\s*leg\.?|rdleg|rdlgs)\b/ },
      { key: 'real_decreto_ley', re: /(?:^|\b)(?:real\s+decreto[\s-]+ley|r\.?\s*d\.?[\s-]?l\.?|rdl|rd-ley)\b/ },
      { key: 'real_decreto', re: /\breal\s+decreto\b|^(?:r\.?\s*d\.?|rd)(?=\s|\d|$)/ },
      { key: 'decreto_ley', re: /\bdecreto[\s-]+ley\b/ },
      { key: 'decreto', re: /\bdecreto\b/ },
      { key: 'ley_organica', re: /\bley\s+organica\b|^(?:l\.?\s*o\.?|lo)(?=\s|\d|$)/ },
      { key: 'ley', re: /\bley\b/ },
      { key: 'constitucion', re: /\bconstitucion\b/ },
      { key: 'orden', re: /\b(?:real\s+orden|orden)\b|^o\.?\s*m\.?(?=\s|\d|$)/ },
      { key: 'resolucion', re: /\bresolucion\b/ },
      { key: 'circular', re: /\bcircular\b/ },
      { key: 'instruccion', re: /\binstruccion\b/ }
    ];

    for (var i = 0; i < reglas.length; i++) {
      var r = reglas[i];
      if (r.re.test(textoNorm)) {
        var resto = textoNorm.replace(r.re, ' ').replace(/\s+/g, ' ').trim();
        return { rangoKey: r.key, resto: resto };
      }
    }
    return { rangoKey: '', resto: textoNorm };
  }

  /* Evalúa compatibilidad de rango entre el solicitado por el usuario y la norma.
   * Devuelve { compatible, bonus } */
  function evaluarRango(solicitado, normaRango, conNumAnio) {
    if (!solicitado) return { compatible: true, bonus: 0 };
    if (solicitado === normaRango) return { compatible: true, bonus: conNumAnio ? 260 : 110 };

    if (solicitado === 'ley') {
      if (normaRango === 'ley_organica') return { compatible: true, bonus: conNumAnio ? 35 : 65 };
      if (!conNumAnio && normaRango === 'real_decreto_legislativo') {
        // Permite "Ley de Sociedades de Capital", "Ley Concursal", etc. (Textos Refundidos)
        return { compatible: true, bonus: 15 };
      }
      if (conNumAnio) return { compatible: false, bonus: -400 };
      return { compatible: true, bonus: -90 };
    }

    if (solicitado === 'ley_organica') {
      if (normaRango === 'ley') return { compatible: true, bonus: conNumAnio ? 25 : 20 };
      if (conNumAnio) return { compatible: false, bonus: -400 };
      return { compatible: true, bonus: -110 };
    }

    if (solicitado === 'real_decreto') {
      if (normaRango === 'real_decreto_ley' || normaRango === 'real_decreto_legislativo') {
        return { compatible: true, bonus: conNumAnio ? 30 : 25 };
      }
      if (normaRango === 'decreto') return { compatible: true, bonus: 15 };
      if (conNumAnio) return { compatible: false, bonus: -400 };
      return { compatible: true, bonus: -100 };
    }

    if (solicitado === 'real_decreto_ley') {
      if (normaRango === 'decreto_ley') return { compatible: true, bonus: 80 };
      if (normaRango === 'real_decreto') return { compatible: true, bonus: conNumAnio ? 15 : 10 };
      if (conNumAnio) return { compatible: false, bonus: -400 };
      return { compatible: true, bonus: -110 };
    }

    if (solicitado === 'real_decreto_legislativo') {
      if (normaRango === 'real_decreto') return { compatible: true, bonus: conNumAnio ? 15 : 10 };
      if (conNumAnio) return { compatible: false, bonus: -400 };
      return { compatible: true, bonus: -110 };
    }

    if (solicitado === 'decreto') {
      if (normaRango === 'real_decreto' || normaRango === 'decreto_ley') {
        return { compatible: true, bonus: 25 };
      }
      if (conNumAnio) return { compatible: false, bonus: -400 };
      return { compatible: true, bonus: -90 };
    }

    if (solicitado === 'constitucion') {
      return { compatible: true, bonus: -80 };
    }

    if (conNumAnio) return { compatible: false, bonus: -400 };
    return { compatible: true, bonus: -80 };
  }

  /* ------------------------------------------------------------------ *
   * Indexación y búsqueda de normas
   * ------------------------------------------------------------------ */

  function indexarNormas(lista) {
    if (!Array.isArray(lista)) return [];
    var indice = new Array(lista.length);

    for (var i = 0; i < lista.length; i++) {
      var n = lista[i] || {};
      var id = typeof n.id === 'string' ? n.id.trim() : '';
      var idNorm = normalizarTexto(id);
      var corto = typeof n.corto === 'string' && n.corto.trim() ? n.corto.trim() : (n.titulo || id);
      var titulo = typeof n.titulo === 'string' ? n.titulo.trim() : '';
      var rango = typeof n.rango === 'string' ? n.rango.trim() : '';
      var rangoKey = clasificarRango(rango, corto, titulo);
      var numAnios = extraerNumAniosPropios(n);
      var anio = extraerAnioPropio(n, numAnios);

      var aliasSet = Object.create(null);
      var aliasesNorm = [];
      var aliasesPalabras = [];
      var fuenteAlias = Array.isArray(n.alias) ? n.alias.slice() : [];
      if (ALIAS_CANONICOS[id]) {
        for (var c = 0; c < ALIAS_CANONICOS[id].length; c++) {
          fuenteAlias.push(ALIAS_CANONICOS[id][c]);
        }
      }
      for (var a = 0; a < fuenteAlias.length; a++) {
        var an = normalizarTexto(fuenteAlias[a]);
        if (an && !aliasSet[an]) {
          aliasSet[an] = true;
          aliasesNorm.push(an);
          var ap = normalizarPalabras(an);
          if (ap) aliasesPalabras.push(ap);
        }
      }

      var cortoNorm = normalizarTexto(corto);
      var cortoPal = normalizarPalabras(corto);
      var tituloNorm = normalizarTexto(titulo);
      var tituloPal = normalizarPalabras(titulo);
      var rangoPal = normalizarPalabras(rango);

      var palabrasUnicas = Object.create(null);
      var todasPalabras = []
        .concat(tokenizar(cortoPal))
        .concat(tokenizar(tituloPal))
        .concat(tokenizar(rangoPal));
      for (var apIdx = 0; apIdx < aliasesPalabras.length; apIdx++) {
        todasPalabras = todasPalabras.concat(tokenizar(aliasesPalabras[apIdx]));
      }
      for (var w = 0; w < todasPalabras.length; w++) {
        palabrasUnicas[todasPalabras[w]] = true;
      }

      var blob = (' ' + cortoPal + ' ' + aliasesPalabras.join(' ') + ' ' + tituloPal + ' ' + idNorm + ' ');

      indice[i] = {
        raw: n,
        id: id,
        idNorm: idNorm,
        idCompact: idNorm.replace(/^boe-a-/, ''),
        vigente: n.vigente === true,
        rango: rango,
        rangoKey: rangoKey,
        rangoPrioridad: RANGO_PRIORIDAD[rangoKey] || 10,
        destacada: DESTACADA_ORDEN[id] || 0,
        corto: corto,
        cortoNorm: cortoNorm,
        cortoPal: cortoPal,
        titulo: titulo,
        tituloNorm: tituloNorm,
        tituloPal: tituloPal,
        aliasesNorm: aliasesNorm,
        aliasesPalabras: aliasesPalabras,
        numAnios: numAnios,
        anio: anio,
        palabrasSet: palabrasUnicas,
        blob: blob,
        ordenOriginal: i
      };
    }
    return indice;
  }

  function ordenarReposo(indice) {
    return indice
      .filter(function (entry) { return entry.vigente; })
      .sort(function (a, b) {
        if (b.destacada !== a.destacada) return b.destacada - a.destacada;
        if (b.rangoPrioridad !== a.rangoPrioridad) return b.rangoPrioridad - a.rangoPrioridad;
        if (b.anio !== a.anio) return (b.anio || '').localeCompare(a.anio || '');
        return a.corto.localeCompare(b.corto, 'es');
      });
  }

  function buscarNormas(indice, consultaTexto) {
    return buscarNormasDetalle(indice, consultaTexto).map(function (r) { return r.entry; });
  }

  /* Igual que buscarNormas, pero conserva la puntuación y si la coincidencia es
   * inequívoca (identificador BOE, nombre corto o alias exactos, número/año propio). */
  function buscarNormasDetalle(indice, consultaTexto) {
    var qNorm = normalizarTexto(consultaTexto);
    if (!qNorm) {
      return ordenarReposo(indice).map(function (e) { return { entry: e, score: 0, exacta: false }; });
    }

    var qPal = normalizarPalabras(qNorm);
    var mBoe = /\b(boe-a-\d{4}-\d+)\b/.exec(qNorm);
    var mBoeParcial = /^boe-a-(\d{0,4})(?:-(\d*))?$/.exec(qNorm);
    var mCompactBoe = /^((?:18|19|20)\d{2})-(\d{2,6})$/.exec(qNorm);

    // Extraer N/YYYY o XXX/N/YYYY en la consulta (también admite 39-2015 o 39 / 2015)
    var qNumAnio = '';
    var qOrdenCode = '';
    var mOrdQ = /\b([a-z]{2,5})\s*\/\s*(\d{1,5})\s*\/\s*((?:18|19|20)\d{2})\b/.exec(qNorm);
    if (mOrdQ) {
      qOrdenCode = mOrdQ[1] + '/' + parseInt(mOrdQ[2], 10) + '/' + mOrdQ[3];
      qNumAnio = parseInt(mOrdQ[2], 10) + '/' + mOrdQ[3];
    } else {
      var mNY = /(?:^|[^0-9/])(\d{1,5})\s*[\/\-]\s*((?:18|19|20)\d{2})(?![0-9/])/.exec(qNorm);
      if (mNY && !mBoe && !mCompactBoe) {
        qNumAnio = normalizarNumAnio(mNY[1], mNY[2]);
      }
    }

    var rangoDet = detectarRangoEnConsulta(qNorm);
    var rangoSolicitado = rangoDet.rangoKey;
    var restoTexto = rangoDet.resto;
    if (qNumAnio) {
      restoTexto = restoTexto
        .replace(/\b[a-z]{2,5}\s*\/\s*\d{1,5}\s*\/\s*(?:18|19|20)\d{2}\b/, ' ')
        .replace(/(?:^|[^0-9/])\d{1,5}\s*[\/\-]\s*(?:18|19|20)\d{2}(?![0-9/])/, ' ')
        .trim();
    }

    var tokensTodos = tokenizar(restoTexto);
    var tokensUtiles = tokensTodos.filter(function (t) { return !STOPWORDS[t]; });
    var tokens = tokensUtiles.length ? tokensUtiles : tokensTodos;
    var consultaSoloAnio = /^\d{4}$/.test(qNorm) ? qNorm : '';
    var resultados = [];

    for (var i = 0; i < indice.length; i++) {
      var e = indice[i];
      var score = 0;
      var matchFuerte = false;
      var exacta = false;

      // 1. Coincidencia directa por BOE-A-...
      if (mBoe) {
        if (e.idNorm === mBoe[1]) {
          score += 1200;
          matchFuerte = true;
          exacta = true;
        } else if (e.idNorm.indexOf(mBoe[1]) === 0) {
          score += 750;
          matchFuerte = true;
        } else {
          continue;
        }
      } else if (mBoeParcial) {
        if (e.idNorm.indexOf(qNorm) === 0) {
          score += 800;
          matchFuerte = true;
        } else {
          continue;
        }
      } else if (mCompactBoe) {
        if (e.idCompact === qNorm) {
          score += 1100;
          matchFuerte = true;
          exacta = true;
        } else if (e.idCompact.indexOf(qNorm) === 0) {
          score += 650;
          matchFuerte = true;
        } else {
          continue;
        }
      }

      // 2. Coincidencia exacta por alias o nombre corto
      if (!matchFuerte) {
        if (e.cortoNorm === qNorm || (qPal && e.cortoPal === qPal)) {
          score += 950;
          matchFuerte = true;
          exacta = true;
        } else {
          for (var a = 0; a < e.aliasesNorm.length; a++) {
            if (e.aliasesNorm[a] === qNorm || (qPal && e.aliasesPalabras[a] === qPal)) {
              score += 920;
              matchFuerte = true;
              exacta = true;
              break;
            }
          }
        }
      }

      // 3. Coincidencia por número/año propio (ej. 39/2015, sin confundir con 339/2015)
      var numAnioExacto = false;
      if (qNumAnio) {
        for (var na = 0; na < e.numAnios.length; na++) {
          if (qOrdenCode && e.numAnios[na] === qOrdenCode) {
            numAnioExacto = true;
            score += 700;
            break;
          }
          if (e.numAnios[na] === qNumAnio) {
            numAnioExacto = true;
            score += 620;
            break;
          }
        }
        if (!numAnioExacto) {
          // Comprueba mención aislada en título solo si no hay conflicto de rango
          var reNY = new RegExp('(?:^|[^0-9/])' + qNumAnio.replace('/', '\\/') + '(?![0-9/])');
          if (reNY.test(e.tituloNorm)) {
            score += 60;
          } else if (!matchFuerte) {
            continue;
          }
        }
      }

      // 4. Evaluación de rango explícito
      if (rangoSolicitado) {
        var evRango = evaluarRango(rangoSolicitado, e.rangoKey, Boolean(qNumAnio));
        if (!evRango.compatible && !matchFuerte) {
          continue;
        }
        // Si la consulta trae rango + N/YYYY y esta norma solo menciona el N/YYYY en el cuerpo del título
        // con otro rango, evitar confundir un RD que cita a la Ley 39/2015 con la Ley 39/2015.
        if (qNumAnio && !numAnioExacto && !evRango.compatible) {
          continue;
        }
        score += evRango.bonus;
      }
      // «Ley 39/2015» o «39/2015» a secas (sin más palabras) identifican la norma
      if (numAnioExacto && tokens.length === 0) exacta = true;

      // 5. Consulta solo de año (ej. "2015", "1978")
      if (consultaSoloAnio) {
        if (e.anio === consultaSoloAnio) {
          score += 360;
          matchFuerte = true;
        } else if (e.palabrasSet[consultaSoloAnio]) {
          score += 90;
        } else {
          continue;
        }
      }

      // 6. Tokens restantes (palabras, siglas, números)
      if (!consultaSoloAnio && tokens.length) {
        var coincidenTodos = true;
        var tokenScore = 0;
        for (var t = 0; t < tokens.length; t++) {
          var tok = tokens[t];
          if (e.palabrasSet[tok]) {
            // Palabra entera exacta
            tokenScore += tok.length <= 2 ? 120 : 95;
            if ((' ' + e.cortoPal + ' ').indexOf(' ' + tok + ' ') !== -1) {
              tokenScore += 45;
            }
          } else if (tok.length >= 3) {
            // Prefijo de palabra en blob
            var idxPref = e.blob.indexOf(' ' + tok);
            if (idxPref !== -1) {
              tokenScore += 55;
            } else if (tok.length >= 4 && e.blob.indexOf(tok) !== -1) {
              tokenScore += 22;
            } else {
              coincidenTodos = false;
              break;
            }
          } else {
            // Tokens cortos (1-2 caracteres, p.ej. "ce", "cc", "et"): solo coincidencia exacta de palabra/alias
            coincidenTodos = false;
            break;
          }
        }
        if (!coincidenTodos && !matchFuerte) {
          continue;
        }
        if (coincidenTodos) {
          score += tokenScore;
        }
      }

      // Si solo se escribió el rango (ej. "Real Decreto", "Constitución")
      if (!qNumAnio && !tokens.length && !mBoe && !mBoeParcial && !mCompactBoe && !consultaSoloAnio) {
        if (rangoSolicitado) {
          if (e.rangoKey === rangoSolicitado) {
            score += 420;
          } else if (e.palabrasSet[qPal]) {
            score += 180;
          } else if (!matchFuerte) {
            continue;
          }
        } else if (!matchFuerte) {
          continue;
        }
      }

      // 7. Bonus por coincidencia de frase en corto / alias / título
      if (qPal && qPal.length >= 3) {
        if (e.cortoPal.indexOf(qPal) === 0) {
          score += 240;
        } else if ((' ' + e.cortoPal + ' ').indexOf(' ' + qPal + ' ') !== -1) {
          score += 160;
        } else if (e.tituloPal.indexOf(qPal) === 0) {
          score += 140;
        } else if ((' ' + e.tituloPal + ' ').indexOf(' ' + qPal + ' ') !== -1) {
          score += 95;
        }
        for (var al = 0; al < e.aliasesPalabras.length; al++) {
          if (e.aliasesPalabras[al].indexOf(qPal) === 0 && e.aliasesPalabras[al] !== qPal) {
            score += 170;
            break;
          }
        }
      }

      if (score <= 0) continue;

      // 8. Prioridad editorial: vigentes primero, jerarquía normativa y normas destacadas
      score += e.rangoPrioridad * 0.6;
      if (e.destacada) score += 28 + e.destacada * 1.5;
      if (!e.vigente) {
        // Las normas no vigentes siguen visibles si coinciden (evita falsos ceros),
        // pero siempre detrás de coincidencias vigentes relevantes.
        score -= 420;
      }

      resultados.push({ entry: e, score: score, exacta: exacta });
    }

    resultados.sort(function (a, b) {
      if (b.score !== a.score) return b.score - a.score;
      if (a.entry.vigente !== b.entry.vigente) return a.entry.vigente ? -1 : 1;
      if (b.entry.destacada !== a.entry.destacada) return b.entry.destacada - a.entry.destacada;
      if (b.entry.rangoPrioridad !== a.entry.rangoPrioridad) return b.entry.rangoPrioridad - a.entry.rangoPrioridad;
      return a.entry.corto.localeCompare(b.entry.corto, 'es');
    });

    return resultados;
  }

  /* Normas a las que merece la pena pedir artículos sin preguntar: solo coincidencias
   * inequívocas o claramente destacadas. Evita descargar lotes por consultas dudosas. */
  function elegirCandidatosDirectos(detalleVigentes) {
    var v = detalleVigentes;
    if (!v.length) return [];
    var top = v[0];
    if (top.exacta) {
      var out = [top.entry];
      for (var i = 1; i < v.length && out.length < MAX_DIRECT_CANDIDATES; i++) {
        if (v[i].exacta) out.push(v[i].entry);
      }
      return out;
    }
    if (v.length === 1 || top.score - v[1].score >= MARGEN_CONFIANZA) return [top.entry];
    return [];
  }

  function nombreNorma(entry) {
    if (!entry) return '';
    return NOMBRE_USUAL[entry.id] || entry.corto || entry.titulo || entry.id || '';
  }

  /* Línea secundaria: el título oficial, salvo que solo repita el nombre. Cuando el
   * nombre corto viene recortado («…»), se muestra el título completo como principal. */
  function presentacionNorma(entry) {
    var nombre = nombreNorma(entry);
    var titulo = (entry && entry.titulo) || '';
    var limpio = function (t) { return normalizarPalabras(t); };
    if (!titulo || limpio(titulo) === limpio(nombre)) {
      return { principal: nombre, secundaria: '', recortado: false };
    }
    if (!NOMBRE_USUAL[entry.id] && /[…]$|\.\.\.$/.test(entry.corto || '')) {
      return { principal: titulo, secundaria: '', recortado: true };
    }
    return { principal: nombre, secundaria: titulo, recortado: false };
  }

  /* ------------------------------------------------------------------ *
   * Indexación y búsqueda de artículos
   * ------------------------------------------------------------------ */

  function limpiarRubricaArticulo(numero, titulo) {
    var t = typeof titulo === 'string' ? titulo.trim() : '';
    if (!t) return '';
    var numEsc = String(numero || '').trim().replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
    if (numEsc) {
      var rePref = new RegExp(
        '^art[ií]culo\\s+' + numEsc.replace(/\s+/g, '\\s+') + '(?:\\s*[ºª°])?\\s*[.:\\-—–]?\\s*',
        'i'
      );
      t = t.replace(rePref, '').trim();
    } else {
      t = t.replace(/^art[ií]culo\s+[^.:—–\-]+[.:—–\-]?\s*/i, '').trim();
    }
    // Restos sin contenido (p. ej. «º» en artículos antiguos) no son una rúbrica
    if (!/[a-z0-9]{2}/.test(normalizarPalabras(t).replace(/\s+/g, ''))) return '';
    return t;
  }

  /* «Art. 14», «Artículo único» o la designación completa de una disposición */
  function etiquetaArticulo(artEntry) {
    var numero = String((artEntry && artEntry.numero) || '').trim();
    var clase = (artEntry && artEntry.clase) || '';
    if (/^[uú]nic[oa]$/i.test(numero)) return 'Artículo único';
    if (/^\d/.test(numero) && (!clase || clase.indexOf('articulo') === 0)) return 'Art. ' + numero;
    if (!clase && !/^(?:disposici|anexo|pre[aá]mbulo)/i.test(numero)) return 'Art. ' + numero;
    // Artículos designados en letra («primero», «segundo»): nunca un rótulo suelto
    if (clase.indexOf('articulo') === 0 && !/^(?:disposici|anexo|pre[aá]mbulo)/i.test(numero)) return 'Artículo ' + numero;
    return numero.charAt(0).toUpperCase() + numero.slice(1);
  }

  function extraerNumeroFallback(art) {
    if (art && typeof art.numero === 'string' && art.numero.trim()) {
      return art.numero.trim();
    }
    if (art && typeof art.titulo === 'string') {
      var m = /^art[ií]culo\s+([^.:—–\n]+)/i.exec(art.titulo.trim());
      if (m) return m[1].trim();
    }
    return art && art.id ? String(art.id) : '';
  }

  function canonicoDesignacion(designacion, canonical) {
    if (typeof designacion !== 'string' || !/^art[ií]culo\s+\S/i.test(designacion)) return '';
    var c = normalizarNumeroArticulo(designacion).canonical;
    return c && c !== canonical ? c : '';
  }

  function indexarArticulos(lista) {
    if (!Array.isArray(lista)) return [];
    var out = new Array(lista.length);
    for (var i = 0; i < lista.length; i++) {
      var a = lista[i] || {};
      var numero = extraerNumeroFallback(a);
      var numInfo = normalizarNumeroArticulo(numero);
      var titulo = typeof a.titulo === 'string' ? a.titulo.trim() : '';
      var rubrica = limpiarRubricaArticulo(numero, titulo);
      var tituloPal = normalizarPalabras(rubrica);
      // Las disposiciones se buscan también por su designación («adicional», «final»…)
      if (!/^\d/.test(numero)) tituloPal = (normalizarPalabras(numero) + ' ' + tituloPal).trim();
      var idNorm = normalizarTexto(a.id || '');
      out[i] = {
        raw: a,
        id: typeof a.id === 'string' ? a.id : '',
        idNorm: idNorm,
        numero: numero,
        canonical: numInfo.canonical,
        base: numInfo.base,
        suffix: numInfo.suffix,
        titulo: titulo,
        rubrica: rubrica,
        tituloPal: tituloPal,
        clase: typeof a.clase === 'string' ? a.clase : '',
        vigente: a.vigente === true,
        // Designación repetida en varios bloques vigentes: las citas no distinguen
        // a cuál apuntan, así que se enseña pero nunca se puede elegir.
        ambiguo: a.ambiguo === true,
        // Forma canónica del índice («Artículo segundo» → «artículo 2»): permite
        // encontrar por número los artículos designados en letra
        canonDesig: canonicoDesignacion(a.designacion, numInfo.canonical),
        ordenOriginal: i
      };
    }
    return out;
  }

  function buscarArticulosDirectos(articulosIdx, artQuery) {
    if (!artQuery || !artQuery.canonical) return [];
    var exactos = [];
    var variantes = [];

    for (var i = 0; i < articulosIdx.length; i++) {
      var a = articulosIdx[i];
      if (a.canonical === artQuery.canonical) {
        exactos.push({ item: a, score: 1000 + (a.vigente ? 200 : 0) });
      } else if (a.canonDesig && a.canonDesig === artQuery.canonical) {
        exactos.push({ item: a, score: 990 + (a.vigente ? 200 : 0) });
      } else if (artQuery.subpart && a.canonical === artQuery.base) {
        // Ej.: consulta "art. 14.2" coincide con el artículo "14"
        exactos.push({ item: a, score: 920 + (a.vigente ? 200 : 0) });
      } else if (!artQuery.suffix && a.base === artQuery.base && a.suffix) {
        // Ej.: consulta "art. 26" incluye "26 bis", "26 ter" justo detrás
        variantes.push({ item: a, score: 650 + (a.vigente ? 200 : 0) });
      }
    }

    var todos = exactos.concat(variantes);
    todos.sort(function (x, y) {
      if (y.score !== x.score) return y.score - x.score;
      return x.item.ordenOriginal - y.item.ordenOriginal;
    });
    return todos.map(function (r) { return r.item; });
  }

  function filtrarArticulosEnNorma(articulosIdx, consulta) {
    var qNorm = normalizarTexto(consulta);
    if (!qNorm) return articulosIdx;

    var numQ = normalizarNumeroArticulo(qNorm);
    var qPal = normalizarPalabras(qNorm);
    var tokens = tokenizar(qPal).filter(function (t) {
      return t !== 'art' && t !== 'articulo' && t !== 'articulos' && !STOPWORDS[t];
    });
    var esNumerico = /^(?:art(?:iculo)?s?\.?\s*)?(?:unico|\d+(?:\s*[-]?\s*[a-z]+)?(?:\.\d+)*)$/.test(qNorm);

    var resultados = [];
    for (var i = 0; i < articulosIdx.length; i++) {
      var a = articulosIdx[i];
      var score = 0;

      if (numQ.canonical && a.canonical === numQ.canonical) {
        score += 1000;
      } else if (numQ.canonical && a.canonDesig === numQ.canonical) {
        score += 990;
      } else if (numQ.subpart && a.canonical === numQ.base) {
        score += 920;
      } else if (numQ.base && !numQ.suffix && a.base === numQ.base && a.suffix) {
        score += 780;
      } else if (a.idNorm === qNorm) {
        score += 860;
      } else if (numQ.canonical && a.canonical.indexOf(numQ.canonical) === 0) {
        score += 520;
      } else if (esNumerico && numQ.base && a.base.indexOf(numQ.base) === 0) {
        score += 400;
      }

      if (tokens.length && a.tituloPal) {
        var todosOk = true;
        var tScore = 0;
        var blob = ' ' + a.tituloPal + ' ';
        for (var t = 0; t < tokens.length; t++) {
          var tok = tokens[t];
          if (blob.indexOf(' ' + tok + ' ') !== -1) {
            tScore += 90;
          } else if (tok.length >= 2 && blob.indexOf(' ' + tok) !== -1) {
            tScore += 55;
          } else if (tok.length >= 4 && blob.indexOf(tok) !== -1) {
            tScore += 25;
          } else {
            todosOk = false;
            break;
          }
        }
        if (todosOk) {
          score += tScore;
          if (qPal.length >= 3 && blob.indexOf(' ' + qPal + ' ') !== -1) {
            score += 120;
          }
        }
      }

      if (score <= 0) continue;
      if (!a.vigente) score -= 180;
      resultados.push({ item: a, score: score });
    }

    resultados.sort(function (x, y) {
      if (y.score !== x.score) return y.score - x.score;
      return x.item.ordenOriginal - y.item.ordenOriginal;
    });
    return resultados.map(function (r) { return r.item; });
  }

  /* ------------------------------------------------------------------ *
   * B2 · Catálogo por rango y artículos por tramos (funciones puras)
   * ------------------------------------------------------------------ */

  function claveOrdenBoe(entry) {
    var m = /^boe-a-(\d{4})-(\d+)$/.exec(entry.idNorm || '');
    return m ? [parseInt(m[1], 10), parseInt(m[2], 10)] : [parseInt(entry.anio, 10) || 0, 0];
  }

  /* Normas vigentes agrupadas por rango; dentro de cada rango, las más recientes
   * primero (año y número de publicación en el BOE). Orden estable y explicable. */
  function agruparCategorias(entradas) {
    var mapa = Object.create(null);
    for (var i = 0; i < entradas.length; i++) {
      var e = entradas[i];
      if (!e || !e.vigente) continue;
      var k = RANGO_PRIORIDAD[e.rangoKey] ? e.rangoKey : 'otro';
      (mapa[k] || (mapa[k] = [])).push(e);
    }
    Object.keys(mapa).forEach(function (k) {
      mapa[k].sort(function (a, b) {
        var ka = claveOrdenBoe(a);
        var kb = claveOrdenBoe(b);
        if (kb[0] !== ka[0]) return kb[0] - ka[0];
        if (kb[1] !== ka[1]) return kb[1] - ka[1];
        return a.corto.localeCompare(b.corto, 'es');
      });
    });
    return mapa;
  }

  function listaCategorias(mapa) {
    var out = [];
    for (var i = 0; i < CATEGORIAS_RANGO.length; i++) {
      var c = CATEGORIAS_RANGO[i];
      if (mapa[c.clave] && mapa[c.clave].length) {
        out.push({ clave: c.clave, nombre: c.nombre, cuenta: mapa[c.clave].length });
      }
    }
    return out;
  }

  /* Número de artículo para agrupar por tramos (0 si no es un artículo numerado) */
  function baseNumerica(a) {
    var clase = a.clase || '';
    if (clase && clase.indexOf('articulo') !== 0) return 0;
    if (/^\d+$/.test(a.base || '')) return parseInt(a.base, 10);
    var m = /^(\d+)/.exec(a.canonDesig || '');
    return m ? parseInt(m[1], 10) : 0;
  }

  function rotuloIntervalo(min, max) {
    return min === max ? String(min) : min + '–' + max;
  }

  /* Estructura de navegación de los artículos de una norma:
   *   grupos: primer nivel de saltos (bloques de 100/200, o de 20 en normas medias,
   *           más «Disposiciones» y «Otros»); cada grupo tiene sus hojas.
   *   hojas:  lo que se lista de una vez (20 artículos o una clase de disposición),
   *           en orden de lectura; sirven también para «anterior / siguiente».
   * Normas de MAX_SIN_TRAMOS o menos preceptos: conTramos = false (lista entera). */
  function construirTramos(articulosIdx) {
    var res = { conTramos: false, grupos: [], hojas: [], hojaDe: Object.create(null), maxBase: 0 };
    if (!Array.isArray(articulosIdx) || articulosIdx.length <= MAX_SIN_TRAMOS) return res;

    var veintenas = Object.create(null);
    var clavesV = [];
    var porClase = Object.create(null);
    var otros = [];
    var maxBase = 0;

    for (var i = 0; i < articulosIdx.length; i++) {
      var a = articulosIdx[i];
      var b = baseNumerica(a);
      if (b > 0) {
        var k = Math.floor((b - 1) / TRAMO_ARTICULOS);
        if (!veintenas[k]) {
          veintenas[k] = { k: k, min: b, max: b, items: [] };
          clavesV.push(k);
        }
        var v = veintenas[k];
        if (b < v.min) v.min = b;
        if (b > v.max) v.max = b;
        v.items.push(a);
        if (b > maxBase) maxBase = b;
      } else if (porClaseConocida(a.clase)) {
        (porClase[a.clase] || (porClase[a.clase] = [])).push(a);
      } else {
        otros.push(a);
      }
    }
    clavesV.sort(function (x, y) { return x - y; });
    res.maxBase = maxBase;

    function hojaVeintena(v) {
      var et = rotuloIntervalo(v.min, v.max);
      return {
        clave: 'v' + v.k,
        etiqueta: et,
        titulo: (v.min === v.max ? 'Artículo ' : 'Artículos ') + et,
        items: v.items
      };
    }

    if (maxBase > 200) {
      var bloque = maxBase > 1200 ? 200 : 100;
      var porBloque = Object.create(null);
      var clavesB = [];
      clavesV.forEach(function (k) {
        var v = veintenas[k];
        var j = Math.floor((v.min - 1) / bloque);
        if (!porBloque[j]) {
          porBloque[j] = { clave: 'b' + j, min: v.min, max: v.max, hojas: [] };
          clavesB.push(j);
        }
        var g = porBloque[j];
        if (v.max > g.max) g.max = v.max;
        g.hojas.push(hojaVeintena(v));
      });
      clavesB.forEach(function (j) {
        var g = porBloque[j];
        var et = rotuloIntervalo(g.min, g.max);
        res.grupos.push({ clave: g.clave, etiqueta: et, titulo: 'Artículos ' + et, hojas: g.hojas });
      });
    } else {
      clavesV.forEach(function (k) {
        var h = hojaVeintena(veintenas[k]);
        res.grupos.push({ clave: 'g' + h.clave, etiqueta: h.etiqueta, titulo: h.titulo, hojas: [h] });
      });
    }

    var hojasDisp = [];
    CLASES_DISPOSICION.forEach(function (c) {
      var items = porClase[c.clave];
      if (items && items.length) {
        hojasDisp.push({
          clave: 'd-' + c.clave.replace('disposicion_', ''),
          etiqueta: items.length === 1 ? c.uno : c.nombre,
          titulo: items.length === 1 ? c.largoUno : c.largo,
          items: items
        });
      }
    });
    if (hojasDisp.length) {
      var nDisp = hojasDisp.reduce(function (s, h) { return s + h.items.length; }, 0);
      res.grupos.push({
        clave: 'd',
        etiqueta: 'Disposiciones',
        titulo: 'Disposiciones',
        cuenta: nDisp,
        hojas: hojasDisp
      });
    }
    if (otros.length) {
      res.grupos.push({
        clave: 'o',
        etiqueta: 'Otros',
        titulo: 'Otros preceptos',
        cuenta: otros.length,
        hojas: [{ clave: 'o', etiqueta: 'Otros', titulo: 'Otros preceptos', items: otros }]
      });
    }

    res.grupos.forEach(function (g) {
      g.hojas.forEach(function (h) {
        h.grupo = g.clave;
        res.hojas.push(h);
        for (var n = 0; n < h.items.length; n++) res.hojaDe[h.items[n].id] = h.clave;
      });
    });
    res.conTramos = res.hojas.length > 1;
    return res;
  }

  function porClaseConocida(clase) {
    for (var i = 0; i < CLASES_DISPOSICION.length; i++) {
      if (CLASES_DISPOSICION[i].clave === clase) return true;
    }
    return false;
  }

  /* ------------------------------------------------------------------ *
   * Creación segura de DOM (sin innerHTML con datos)
   * ------------------------------------------------------------------ */

  function el(tag, className, text) {
    var node = document.createElement(tag);
    if (className) node.className = className;
    if (text != null) node.textContent = text;
    return node;
  }

  function svgEl(tag, attrs) {
    var node = document.createElementNS('http://www.w3.org/2000/svg', tag);
    for (var k in attrs) {
      if (Object.prototype.hasOwnProperty.call(attrs, k)) {
        node.setAttribute(k, attrs[k]);
      }
    }
    return node;
  }

  function iconoLupa() {
    var s = svgEl('svg', {
      viewBox: '0 0 20 20',
      width: '18',
      height: '18',
      fill: 'none',
      stroke: 'currentColor',
      'stroke-width': '1.7',
      'aria-hidden': 'true',
      class: 'bboe-search-icon'
    });
    s.appendChild(svgEl('circle', { cx: '8.5', cy: '8.5', r: '5.8' }));
    s.appendChild(svgEl('path', { d: 'm13 13 4.8 4.8', 'stroke-linecap': 'round' }));
    return s;
  }

  function iconoCerrar(size) {
    var sz = String(size || 20);
    var s = svgEl('svg', {
      viewBox: '0 0 22 22',
      width: sz,
      height: sz,
      fill: 'none',
      stroke: 'currentColor',
      'stroke-width': '1.7',
      'aria-hidden': 'true'
    });
    s.appendChild(svgEl('path', { d: 'M5 5l12 12M5 17 17 5', 'stroke-linecap': 'round' }));
    return s;
  }

  /* Punto de millar también con cuatro cifras («6.865»), como en el resto de la página
   * (toLocaleString('es-ES') deja «6865» y la portada dice «6.865»). */
  function formatNumeroEs(n) {
    var x = Number(n);
    if (!isFinite(x)) return String(n);
    var s = String(Math.round(Math.abs(x)));
    return (x < 0 ? '-' : '') + s.replace(/\B(?=(\d{3})+(?!\d))/g, '.');
  }


  function iconoChevron() {
    var s = svgEl('svg', {
      viewBox: '0 0 16 16',
      width: '16',
      height: '16',
      fill: 'none',
      stroke: 'currentColor',
      'stroke-width': '1.8',
      'aria-hidden': 'true',
      class: 'bboe-chevron'
    });
    s.appendChild(svgEl('path', { d: 'm6 3.5 4.5 4.5L6 12.5', 'stroke-linecap': 'round', 'stroke-linejoin': 'round' }));
    return s;
  }

  function iconoFlechaAtras() {
    var s = svgEl('svg', {
      viewBox: '0 0 16 16',
      width: '15',
      height: '15',
      fill: 'none',
      stroke: 'currentColor',
      'stroke-width': '1.7',
      'aria-hidden': 'true',
      focusable: 'false',
      class: 'bboe-arrow'
    });
    s.appendChild(svgEl('path', { d: 'M13 8H3.5M7.5 3.5 3 8l4.5 4.5', 'stroke-linecap': 'round', 'stroke-linejoin': 'round' }));
    return s;
  }

  /* Botón con icono decorativo y un único texto literal: el nombre accesible y el
   * texto visible coinciden siempre («Cambiar norma», nunca «Cambiarnorma»). */
  function botonConIcono(className, texto, icono, iconoDetras) {
    var b = el('button', className);
    b.type = 'button';
    var t = el('span', 'bboe-btn-text', texto);
    if (icono && !iconoDetras) b.appendChild(icono);
    b.appendChild(t);
    if (icono && iconoDetras) b.appendChild(icono);
    return b;
  }

  /* Ejemplos de reposo sin repetir la norma en consulta. El marcador del campo
   * combina un artículo y una norma («Ej.: 149 CE o Ley 39/2015»); la lista ofrece
   * otros tres (dos artículos y una norma), sin repetir los del marcador. */
  var MARCADOR_ARTICULO = ['149 CE', 'art. 48 ET', 'art. 1902 Código Civil'];
  var MARCADOR_NORMA = [
    { consulta: 'Ley 39/2015', norma: 'BOE-A-2015-10565' },
    { consulta: 'Ley 40/2015', norma: 'BOE-A-2015-10566' }
  ];

  function buscarEjemplo(consulta) {
    var todos = EJEMPLOS_ARTICULO.concat(EJEMPLOS_NORMA);
    for (var i = 0; i < todos.length; i++) if (todos[i].consulta === consulta) return todos[i];
    return { consulta: consulta, norma: '' };
  }

  function ejemplosReposo(idActual) {
    var marcadorArt = null;
    for (var a = 0; a < MARCADOR_ARTICULO.length && !marcadorArt; a++) {
      var ea = buscarEjemplo(MARCADOR_ARTICULO[a]);
      if (ea.norma !== idActual) marcadorArt = ea;
    }
    var marcadorNorma = null;
    for (var n = 0; n < MARCADOR_NORMA.length && !marcadorNorma; n++) {
      if (MARCADOR_NORMA[n].norma !== idActual) marcadorNorma = MARCADOR_NORMA[n];
    }
    var usados = [marcadorArt.consulta, marcadorNorma.consulta];
    var normasUsadas = [marcadorArt.norma, marcadorNorma.norma];

    function elegir(lista, cuantos) {
      var libres = lista.filter(function (e) {
        return e.norma !== idActual && usados.indexOf(e.consulta) === -1;
      });
      var preferidos = libres.filter(function (e) { return normasUsadas.indexOf(e.norma) === -1; });
      var resto = libres.filter(function (e) { return normasUsadas.indexOf(e.norma) !== -1; });
      return preferidos.concat(resto).slice(0, cuantos);
    }

    return {
      placeholder: 'Ej.: ' + marcadorArt.consulta + ' o ' + marcadorNorma.consulta,
      lista: elegir(EJEMPLOS_ARTICULO, 2).concat(elegir(EJEMPLOS_NORMA, 1))
    };
  }

  /* ------------------------------------------------------------------ *
   * Estado del componente y gestión de caché / concurrencia
   * ------------------------------------------------------------------ */

  var state = {
    montado: false,
    abierto: false, // opciones desplegadas en el flujo de la página
    actualNorma: null,
    actualArticulo: null,
    seleccionar: null,

    indiceRef: null,
    normasEstado: 'idle', // 'idle' | 'loading' | 'ready' | 'error'
    normasError: '',
    normasIndice: [],
    normasPorId: Object.create(null),
    normasReposo: [],
    normasPromise: null,

    articulosCache: Object.create(null), // idNorma -> Array<ArtIdx>
    articulosPending: Object.create(null), // idNorma -> Promise

    paso: 'global', // 'global' | 'articulos'
    explorando: false, // catálogo paginado, solo bajo demanda
    normaFijada: null, // entry de normasIndice
    articulosEstado: 'idle', // 'idle' | 'loading' | 'ready' | 'error'
    articulosError: '',
    saltarAActual: false,
    previo: null, // { query, pagina } para volver desde el paso 2

    query: '',
    pagina: 0,
    directState: null,
    debounceTimer: null,

    searchSeq: 0,
    normSeq: 0,
    normasLoadSeq: 0,

    actionItems: [], // opciones habilitadas para navegación con flechas desde el campo
    activeIndex: -1,
    activoPreferido: -1,

    // B2 · navegación sin escribir
    atajosInternos: 'auto', // 'auto' | 'todos' | 'ninguno' (ver montar)
    catalogo: { rango: '', mostrados: LOTE_CATALOGO, enfocarDesde: -1 },
    categorias: null, // { clave -> entries ordenadas } calculado una vez por índice
    navCache: Object.create(null), // idNorma -> estructura de tramos
    navHoja: '', // tramo de artículos a la vista (clave)
    navGrupo: '', // tramo de primer nivel desplegado (clave)
    origen: null, // botón exterior que abrió la navegación (para devolverle el foco)
    enfocarActual: false, // al llegar los artículos, llevar el foco al artículo en consulta
    estadoEmitido: '',

    silencio: false, // renderizado de sincronización: no anuncia nada
    noAbrirEnFoco: false, // foco programático que no debe desplegar opciones
    ignorarClicDoc: false, // clic exterior que acaba de abrir con enfocar()
    ignorarClicTimer: null,
    clicDentro: false,
    ultimoPuntero: '' // 'mouse' | 'touch' | 'pen' | ''
  };

  var ui = null;

  function sincronizarFuenteDatos() {
    var actual = global.IndiceBOE || null;
    if (actual !== state.indiceRef) {
      state.indiceRef = actual;
      state.normasEstado = 'idle';
      state.normasError = '';
      state.normasIndice = [];
      state.normasPorId = Object.create(null);
      state.normasReposo = [];
      state.normasPromise = null;
      state.articulosCache = Object.create(null);
      state.articulosPending = Object.create(null);
      state.categorias = null;
      state.navCache = Object.create(null);
    }
    return actual;
  }

  function cargarNormas(forzar) {
    var fuente = sincronizarFuenteDatos();
    if (!fuente || typeof fuente.normas !== 'function') {
      state.normasEstado = 'error';
      state.normasError = 'El índice de normas no está disponible en este momento.';
      return Promise.reject(new Error(state.normasError));
    }
    if (!forzar && state.normasEstado === 'ready') {
      return Promise.resolve(state.normasIndice);
    }
    if (!forzar && state.normasPromise) {
      return state.normasPromise;
    }

    state.normasEstado = 'loading';
    state.normasError = '';
    var seq = ++state.normasLoadSeq;
    var fuenteAlIniciar = fuente;

    var p;
    try {
      p = Promise.resolve(fuente.normas());
    } catch (err) {
      p = Promise.reject(err);
    }

    state.normasPromise = p.then(
      function (lista) {
        if (fuenteAlIniciar !== state.indiceRef || seq !== state.normasLoadSeq) {
          return state.normasIndice;
        }
        if (!Array.isArray(lista)) {
          throw new Error('Formato de normas no válido.');
        }
        var idx = indexarNormas(lista);
        var mapa = Object.create(null);
        for (var i = 0; i < idx.length; i++) {
          if (idx[i].id) mapa[idx[i].id] = idx[i];
        }
        state.normasIndice = idx;
        state.normasPorId = mapa;
        state.normasReposo = ordenarReposo(idx);
        state.categorias = null;
        state.normasEstado = 'ready';
        state.normasPromise = null;
        return idx;
      },
      function (err) {
        if (fuenteAlIniciar === state.indiceRef && seq === state.normasLoadSeq) {
          state.normasEstado = 'error';
          state.normasError = 'No se ha podido cargar el catálogo de normas.';
          state.normasPromise = null;
        }
        throw err;
      }
    );

    return state.normasPromise;
  }

  /* Pide el catálogo la primera vez que hace falta (foco, puntero encima o atajo) y
   * lo reintenta al volver a desplegar si falló. Nunca al montar: la portada no paga
   * la descarga del catálogo si nadie busca. */
  function asegurarCatalogo() {
    sincronizarFuenteDatos();
    if (state.normasEstado === 'ready' || state.normasPromise) return;
    cargarNormas(false).then(
      function () {
        if (!state.montado) return;
        if (state.paso === 'articulos') return;
        if (state.query.trim() && state.paso === 'global') {
          ejecutarBusquedaGlobal(true);
        } else if (state.abierto) {
          renderizar();
        } else {
          state.silencio = true;
          try { renderizar(); } finally { state.silencio = false; }
        }
      },
      function () {
        if (state.montado && state.paso !== 'articulos' && state.abierto) renderizar();
      }
    );
  }

  function cargarArticulos(idNorma, forzar) {
    var fuente = sincronizarFuenteDatos();
    if (!fuente || typeof fuente.articulos !== 'function') {
      return Promise.reject(new Error('No se pueden consultar los artículos ahora.'));
    }
    if (!forzar && state.articulosCache[idNorma]) {
      return Promise.resolve(state.articulosCache[idNorma]);
    }
    if (!forzar && state.articulosPending[idNorma]) {
      return state.articulosPending[idNorma];
    }

    var fuenteAlIniciar = fuente;
    var p;
    try {
      p = Promise.resolve(fuente.articulos(idNorma));
    } catch (err) {
      p = Promise.reject(err);
    }

    var wrapped = p.then(
      function (lista) {
        if (fuenteAlIniciar === state.indiceRef) {
          delete state.articulosPending[idNorma];
          if (!Array.isArray(lista)) {
            throw new Error('Formato de artículos no válido.');
          }
          var idx = indexarArticulos(lista);
          state.articulosCache[idNorma] = idx;
          return idx;
        }
        return indexarArticulos(Array.isArray(lista) ? lista : []);
      },
      function (err) {
        if (fuenteAlIniciar === state.indiceRef) {
          delete state.articulosPending[idNorma];
        }
        throw err;
      }
    );

    state.articulosPending[idNorma] = wrapped;
    return wrapped;
  }

  /* ------------------------------------------------------------------ *
   * Construcción del componente dentro del contenedor de la página
   * ------------------------------------------------------------------ */

  function construir(contenedor, host) {
    var doc = contenedor.ownerDocument || document;
    ['bboeRaiz', 'bboePanel'].forEach(function (id) {
      var previo = doc.getElementById(id);
      if (previo && previo.parentNode) previo.parentNode.removeChild(previo);
    });

    var root = el('div', 'bboe bboe3');
    root.id = 'bboeRaiz';
    // Destino del foco tras elegir con el dedo: no abre el teclado virtual
    root.setAttribute('tabindex', '-1');
    root.setAttribute('data-vista', 'plegado');

    // Campo siempre visible (lo único que vive en la barra de la página)
    var field = el('div', 'bboe-field');
    var input = el('input', 'bboe-input');
    input.id = 'buscarNorma';
    input.type = 'search';
    input.autocomplete = 'off';
    input.setAttribute('autocorrect', 'off');
    input.setAttribute('autocapitalize', 'off');
    input.setAttribute('enterkeyhint', 'search');
    input.spellcheck = false;
    input.setAttribute('role', 'combobox');
    input.setAttribute('aria-label', 'Buscar una norma o un artículo');
    input.setAttribute('aria-autocomplete', 'list');
    input.setAttribute('aria-expanded', 'false');
    input.setAttribute('aria-controls', 'bboePanel');
    input.setAttribute('aria-describedby', 'bboeDesc');

    var clearBtn = el('button', 'bboe-clear');
    clearBtn.type = 'button';
    clearBtn.setAttribute('aria-label', 'Borrar el texto');
    clearBtn.title = 'Borrar el texto';
    clearBtn.hidden = true;
    clearBtn.appendChild(iconoCerrar(16));

    field.appendChild(iconoLupa());
    field.appendChild(input);
    field.appendChild(clearBtn);

    var desc = el(
      'p',
      'bboe-sr-only',
      'Escribe el artículo y su norma, por ejemplo «149 CE», o solo la norma para elegir después el artículo. También puedes elegir sin escribir: al desplegar aparecen las normas habituales y todas las normas por rango.'
    );
    desc.id = 'bboeDesc';

    // Atajos compactos junto al campo (solo plegado y si la página los pide)
    var quick = el('div', 'bboe-quick');
    quick.hidden = true;

    // Panel de opciones: en el contenedor externo a todo el ancho o, sin él, debajo del campo
    var panel = el('div', 'bboe-panel bboe3');
    panel.id = 'bboePanel';
    panel.hidden = true;
    panel.setAttribute('data-vista', 'plegado');
    // Barra del panel: miga y título del paso, aviso breve y salida explícita
    var bar = el('div', 'bboe-bar');
    var lead = el('div', 'bboe-bar-lead');
    var crumb = el('div', 'bboe-crumb');
    var step = el('p', 'bboe-step');
    step.id = 'bboeStep';
    step.hidden = true;
    var meta = el('p', 'bboe-bar-meta');
    meta.hidden = true;
    lead.appendChild(crumb);
    lead.appendChild(step);
    lead.appendChild(meta);
    var acciones = el('div', 'bboe-bar-actions');
    var keep = el('p', 'bboe-keep');
    keep.hidden = true;
    var salir = botonConIcono('bboe-exit', 'Volver al resultado', iconoCerrar(15), true);
    salir.id = 'bboeSalir';
    acciones.appendChild(keep);
    acciones.appendChild(salir);
    bar.appendChild(lead);
    bar.appendChild(acciones);
    // Saltos por tramos de artículos: fuera de la lista con scroll, siempre a la vista
    var nav = el('div', 'bboe-nav');
    nav.hidden = true;
    var body = el('div', 'bboe-body');
    body.id = 'bboeBody';
    body.setAttribute('role', 'region');
    body.setAttribute('aria-label', 'Resultados de la búsqueda');

    var foot = el('div', 'bboe-foot');
    var pager = el('div', 'bboe-pager');
    pager.hidden = true;
    var prevBtn = el('button', 'bboe-pager-btn', '← Anterior');
    prevBtn.type = 'button';
    var posSpan = el('span', 'bboe-pager-pos');
    var nextBtn = el('button', 'bboe-pager-btn', 'Siguiente →');
    nextBtn.type = 'button';
    pager.appendChild(prevBtn);
    pager.appendChild(posSpan);
    pager.appendChild(nextBtn);

    // Ayuda visual de teclas: se rehace en cada cambio para no prometer lo imposible
    var hint = el('span', 'bboe-hint');
    hint.setAttribute('aria-hidden', 'true');
    foot.appendChild(hint);
    foot.appendChild(pager);

    panel.appendChild(bar);
    panel.appendChild(nav);
    panel.appendChild(body);
    panel.appendChild(foot);

    // Región anunciadora accesible
    var live = el('div', 'bboe-sr-only');
    live.setAttribute('role', 'status');
    live.setAttribute('aria-live', 'polite');
    live.setAttribute('aria-atomic', 'true');

    root.appendChild(field);
    root.appendChild(quick);
    root.appendChild(desc);
    root.appendChild(live);

    var externo = Boolean(host && host !== contenedor && typeof host.appendChild === 'function');
    if (externo) {
      host.classList.add('bboe-host');
      host.appendChild(panel);
      host.hidden = true;
      root.classList.add('is-split');
      panel.classList.add('is-split');
    } else {
      root.appendChild(panel);
      host = null;
    }
    contenedor.appendChild(root);

    ui = {
      doc: doc,
      contenedor: contenedor,
      host: host,
      externo: externo,
      root: root,
      field: field,
      input: input,
      clearBtn: clearBtn,
      quick: quick,
      panel: panel,
      bar: bar,
      crumb: crumb,
      step: step,
      meta: meta,
      keep: keep,
      salir: salir,
      contextName: null,
      nav: nav,
      body: body,
      foot: foot,
      pager: pager,
      prevBtn: prevBtn,
      posSpan: posSpan,
      nextBtn: nextBtn,
      hint: hint,
      live: live
    };

    vincularEventos(ui);
    return ui;
  }

  function anunciar(texto) {
    if (!ui || !ui.live || state.silencio) return;
    ui.live.textContent = texto || '';
  }

  /* Foco sin desplazar la página. abrir=false: el foco programático no despliega. */
  function darFoco(nodo, abrir) {
    if (!nodo || typeof nodo.focus !== 'function') return;
    var antes = state.noAbrirEnFoco;
    if (abrir === false) state.noAbrirEnFoco = true;
    try {
      nodo.focus({ preventScroll: true });
    } catch (e) {
      try { nodo.focus(); } catch (e2) { /* noop */ }
    }
    state.noAbrirEnFoco = antes;
    actualizarAyudaTeclado();
  }

  function contiene(contenedor, nodo) {
    var cur = nodo;
    while (cur) {
      if (cur === contenedor) return true;
      cur = cur.parentNode;
    }
    return false;
  }

  /* El componente ocupa dos contenedores (campo y panel externo): «dentro» es
   * cualquiera de los dos, para clics, foco y teclado. */
  function dentro(nodo) {
    if (!ui || !nodo) return false;
    return contiene(ui.root, nodo) || contiene(ui.panel, nodo);
  }

  function focoActual() {
    return ui ? ui.doc.activeElement : null;
  }

  /* Botones y destinos tabulables visibles dentro de un nodo, en orden del documento */
  function tabulables(nodo) {
    if (!nodo) return [];
    var cand = nodo.querySelectorAll('button, input, a[href], [tabindex="0"]');
    var res = [];
    for (var i = 0; i < cand.length; i++) {
      var c = cand[i];
      if (c.disabled || c.closest('[hidden]')) continue;
      if (typeof c.getClientRects === 'function' && !c.getClientRects().length) continue;
      res.push(c);
    }
    return res;
  }

  /* Botones recorribles con flechas: el atajo de reposo y los del cuerpo */
  function navegables() {
    if (!ui || !state.abierto) return [];
    var lista = [];
    if (!ui.quick.hidden) {
      Array.prototype.forEach.call(ui.quick.querySelectorAll('button'), function (b) {
        if (habilitado(b)) lista.push(b);
      });
    }
    if (!ui.nav.hidden) {
      Array.prototype.forEach.call(ui.nav.querySelectorAll('button'), function (b) {
        if (habilitado(b)) lista.push(b);
      });
    }
    Array.prototype.forEach.call(ui.body.querySelectorAll('button'), function (b) {
      if (habilitado(b)) lista.push(b);
    });
    return lista;
  }

  /* Solo desplaza la lista interna (escritorio). La página únicamente se mueve
   * cuando el teclado lleva la opción activa fuera de la ventana; nunca por el
   * ratón ni por enfocar el campo. */
  function asegurarVisible(nodo, modo) {
    if (!nodo || typeof nodo.getBoundingClientRect !== 'function') return;
    var cont = ui.body;
    var nr = nodo.getBoundingClientRect();
    if (contiene(cont, nodo) && cont.scrollHeight > cont.clientHeight + 1) {
      var cr = cont.getBoundingClientRect();
      if (modo === 'centro') {
        cont.scrollTop += (nr.top + nr.height / 2) - (cr.top + cr.height / 2);
      } else if (nr.top < cr.top) {
        cont.scrollTop -= cr.top - nr.top + 6;
      } else if (nr.bottom > cr.bottom) {
        cont.scrollTop += nr.bottom - cr.bottom + 6;
      }
      nr = nodo.getBoundingClientRect();
    }
    if (modo !== 'teclado') return;
    var alto = global.innerHeight || 0;
    if (alto && (nr.top < 0 || nr.bottom > alto) && typeof nodo.scrollIntoView === 'function') {
      try {
        nodo.scrollIntoView({ block: 'nearest' });
      } catch (e) {
        /* entorno sin opciones de scrollIntoView */
      }
    }
  }

  /* ------------------------------------------------------------------ *
   * Navegación por teclado y estado activo
   * ------------------------------------------------------------------ */

  function actualizarElementoActivo(nuevoIndice, modoScroll) {
    var items = state.actionItems;
    for (var i = 0; i < items.length; i++) {
      items[i].classList.remove('is-active');
      items[i].setAttribute('aria-selected', 'false');
    }
    if (!items.length || nuevoIndice < 0) {
      state.activeIndex = -1;
      ui.input.removeAttribute('aria-activedescendant');
      actualizarAyudaTeclado();
      return;
    }
    var idx = ((nuevoIndice % items.length) + items.length) % items.length;
    state.activeIndex = idx;
    var activo = items[idx];
    activo.classList.add('is-active');
    activo.setAttribute('aria-selected', 'true');
    if (activo.id) {
      ui.input.setAttribute('aria-activedescendant', activo.id);
    }
    actualizarAyudaTeclado();
    if (modoScroll) asegurarVisible(activo, modoScroll);
  }

  /* Esc deshace por capas: borra lo escrito, sale de una categoría del catálogo y,
   * por último, repliega las opciones (el foco vuelve al botón exterior que las
   * abrió, si lo hubo). Nunca borra y repliega a la vez, y nunca sale de la norma
   * elegida: eso es «Cambiar norma». */
  function manejarEscape() {
    if (state.query) {
      ui.input.value = '';
      alCambiarConsulta('', true);
      darFoco(ui.input, false);
      return true;
    }
    if (state.abierto && state.paso === 'global' && state.catalogo.rango) {
      volverACategorias();
      return true;
    }
    if (state.abierto) {
      replegar();
      return true;
    }
    return false;
  }

  function habilitado(b) {
    return Boolean(b) && !b.disabled && b.getAttribute('aria-disabled') !== 'true';
  }

  /* Qué hace Intro sobre un botón: elegir artículo, abrir norma o activar otra acción */
  function verboIntro(b) {
    if (!habilitado(b) || b.tagName !== 'BUTTON') return '';
    if (b.classList.contains('bboe-option-art')) return 'elegir';
    if (b.classList.contains('bboe-option-norma') || b.classList.contains('bboe-fav')) return 'abrir';
    if (b.classList.contains('bboe-chip')) return 'ver';
    return 'activar';
  }

  /* La ayuda del pie refleja lo que de verdad hacen las teclas según dónde está
   * el foco: sin opciones elegibles no se ofrece «Intro»; sin nada que recorrer,
   * tampoco las flechas. Esc deshace por capas (ver manejarEscape). */
  function actualizarAyudaTeclado() {
    if (!ui || !ui.hint) return;
    var foco = focoActual();
    var mover = false;
    var intro = '';

    if (foco && foco !== ui.input && foco !== ui.root && dentro(foco)) {
      if (foco.tagName === 'BUTTON') {
        // Foco en un botón: Intro lo activa; las flechas solo recorren las opciones
        intro = verboIntro(foco);
        mover = navegables().indexOf(foco) !== -1;
      } else {
        // Foco en un título (tras abrir desde fuera): la flecha baja entra en la lista
        mover = navegables().length > 0;
      }
    } else if (state.actionItems.length) {
      // Desde el campo, Intro actúa sobre la opción activa (o la primera)
      mover = true;
      intro = verboIntro(state.actionItems[state.activeIndex >= 0 ? state.activeIndex : 0]);
    } else {
      // Sin opciones elegibles Intro no hace nada; la flecha baja entra en las acciones
      mover = navegables().length > 0;
    }

    var esc = 'ocultar';
    if (state.query) esc = 'borrar';
    else if (state.paso === 'global' && state.catalogo.rango) esc = 'volver';

    var partes = [];
    if (mover) partes.push(['↑↓', 'mover']);
    if (intro) partes.push(['Intro', intro]);
    partes.push(['Esc', esc]);

    var nodos = [];
    for (var i = 0; i < partes.length; i++) {
      if (i) nodos.push(ui.doc.createTextNode(' · '));
      nodos.push(el('span', 'bboe-kbd', partes[i][0]));
      nodos.push(ui.doc.createTextNode(' ' + partes[i][1]));
    }
    ui.hint.replaceChildren.apply(ui.hint, nodos);
  }

  /* El reposo desplegado (campo vacío con ejemplos) es lo único que se repliega
   * solo al salir con el ratón o el tabulador. Lo que el usuario ha escrito o
   * elegido (consulta, catálogo, norma fijada) sigue a la vista hasta que él lo
   * borre, lo confirme o pulse Esc: así un clic en el gráfico no pierde nada. */
  function esReposoLigero() {
    return state.abierto && state.paso === 'global' && !state.explorando && !state.query.trim();
  }

  function vincularEventos(dom) {
    var zonas = dom.externo ? [dom.root, dom.panel] : [dom.root];

    function alTeclear(e) {
      // Teclado: el foco tras navegar vuelve al campo (no al título táctil)
      if (e.key !== 'Shift' && e.key !== 'Tab') state.ultimoPuntero = '';
      if (e.key === 'Escape') {
        if (manejarEscape()) {
          e.preventDefault();
          if (typeof e.stopPropagation === 'function') e.stopPropagation();
        }
        return;
      }
      if (e.key === 'Tab' && dom.externo && state.abierto && puenteTab(e)) return;
      if ((e.key === 'ArrowDown' || e.key === 'ArrowUp') && e.target !== dom.input) {
        var lista = navegables();
        var pos = lista.indexOf(e.target);
        if (pos === -1 && e.key === 'ArrowDown' && e.target.getAttribute &&
            e.target.getAttribute('data-bboe-titulo') === 'true' && lista.length) {
          // Desde el título de la vista, la flecha baja entra en sus opciones
          e.preventDefault();
          var primero = lista[0];
          for (var q = 0; q < lista.length; q++) {
            if (e.target.compareDocumentPosition(lista[q]) & 4) { primero = lista[q]; break; }
          }
          darFoco(primero);
          asegurarVisible(primero, 'teclado');
          return;
        }
        if (pos === -1) return;
        e.preventDefault();
        if (e.key === 'ArrowDown') {
          if (pos < lista.length - 1) {
            darFoco(lista[pos + 1]);
            asegurarVisible(lista[pos + 1], 'teclado');
          }
        } else if (pos > 0) {
          darFoco(lista[pos - 1]);
          asegurarVisible(lista[pos - 1], 'teclado');
        } else {
          darFoco(dom.input, false);
        }
      }
    }

    /* Con el panel en otro lugar del documento, el tabulador salta entre el campo y
     * el panel como si fueran contiguos: del último control del campo al primero del
     * panel y, con Mayús, del primero del panel de vuelta al campo. */
    function puenteTab(e) {
      var campo = tabulables(dom.root);
      var enPanel = tabulables(dom.panel);
      if (!campo.length || !enPanel.length) return false;
      if (!e.shiftKey && e.target === campo[campo.length - 1]) {
        e.preventDefault();
        darFoco(enPanel[0]);
        return true;
      }
      if (e.shiftKey && (e.target === enPanel[0] || (e.target.getAttribute &&
          e.target.getAttribute('data-bboe-titulo') === 'true' && contiene(dom.panel, e.target) &&
          (e.target.compareDocumentPosition(enPanel[0]) & 4)))) {
        e.preventDefault();
        darFoco(campo[campo.length - 1], false);
        return true;
      }
      return false;
    }

    zonas.forEach(function (zona) {
      zona.addEventListener('keydown', alTeclear);

      // Tabulador, ratón o cambios de vista: la ayuda sigue al foco real
      zona.addEventListener('focusin', function () {
        asegurarCatalogo();
        actualizarAyudaTeclado();
      });

      zona.addEventListener('focusout', function (e) {
        var destino = e.relatedTarget;
        if (destino && !dentro(destino) && esReposoLigero()) {
          replegar(true);
        }
      });

      // El destino de un clic puede desaparecer al re-renderizar; se marca aquí, en
      // su camino real, para que el oyente del documento no lo tome por un clic fuera.
      zona.addEventListener('click', function () {
        state.clicDentro = true;
      });

      zona.addEventListener('pointerdown', function (e) {
        state.ultimoPuntero = e.pointerType || 'mouse';
      });
    });

    // Con ratón, el catálogo empieza a llegar antes de enfocar el campo
    dom.root.addEventListener('pointerenter', asegurarCatalogo);

    if (dom.doc && typeof dom.doc.addEventListener === 'function') {
      dom.doc.addEventListener('click', function (e) {
        var adentro = state.clicDentro;
        var ignorar = state.ignorarClicDoc;
        state.clicDentro = false;
        state.ignorarClicDoc = false;
        if (state.ignorarClicTimer) {
          clearTimeout(state.ignorarClicTimer);
          state.ignorarClicTimer = null;
        }
        if (!ui || ui.root !== dom.root || !dom.root.isConnected) return;
        if (ignorar || adentro || dentro(e.target)) return;
        if (esReposoLigero()) replegar(true);
      });
    }

    dom.input.addEventListener('focus', function () {
      if (!state.noAbrirEnFoco && !state.abierto) abrirPanel();
    });

    dom.input.addEventListener('click', function () {
      if (!state.abierto) abrirPanel();
    });

    dom.input.addEventListener('input', function () {
      if (!state.abierto) {
        state.abierto = true;
        asegurarCatalogo();
      }
      alCambiarConsulta(dom.input.value, false);
    });

    dom.input.addEventListener('keydown', function (e) {
      if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
        if (!state.abierto) {
          e.preventDefault();
          abrirPanel();
          return;
        }
        if (!state.actionItems.length) {
          // En reposo no hay lista de opciones: la flecha baja entra en los atajos
          var lista = navegables();
          if (e.key === 'ArrowDown' && lista.length) {
            e.preventDefault();
            darFoco(lista[0]);
            asegurarVisible(lista[0], 'teclado');
          }
          return;
        }
        e.preventDefault();
        if (e.key === 'ArrowDown') {
          actualizarElementoActivo(state.activeIndex < 0 ? 0 : state.activeIndex + 1, 'teclado');
        } else {
          actualizarElementoActivo(
            state.activeIndex <= 0 ? state.actionItems.length - 1 : state.activeIndex - 1,
            'teclado'
          );
        }
      } else if (e.key === 'Enter') {
        e.preventDefault();
        if (!state.abierto) {
          abrirPanel();
          if (!state.query.trim()) return;
        }
        if (state.debounceTimer) {
          clearTimeout(state.debounceTimer);
          state.debounceTimer = null;
          if (state.paso === 'global' && state.query.trim()) {
            ejecutarBusquedaGlobal(true);
            return;
          }
        }
        if (state.actionItems.length) {
          var targetIdx = state.activeIndex >= 0 ? state.activeIndex : 0;
          var btn = state.actionItems[targetIdx];
          if (habilitado(btn)) {
            btn.click();
          }
        }
      }
    });

    dom.clearBtn.addEventListener('click', function () {
      dom.input.value = '';
      state.abierto = true;
      alCambiarConsulta('', true);
      darFoco(dom.input, false);
    });

    dom.prevBtn.addEventListener('click', function () {
      if (dom.pager.getAttribute('data-modo') === 'tramos') {
        moverHoja(-1);
        if (dom.prevBtn.disabled) darFoco(dom.nextBtn);
        return;
      }
      if (state.pagina > 0) {
        state.pagina--;
        cambiarPagina();
        if (dom.prevBtn.disabled) darFoco(dom.nextBtn);
      }
    });

    dom.nextBtn.addEventListener('click', function () {
      if (dom.pager.getAttribute('data-modo') === 'tramos') {
        moverHoja(1);
        if (dom.nextBtn.disabled) darFoco(dom.prevBtn);
        return;
      }
      state.pagina++;
      cambiarPagina();
      if (dom.nextBtn.disabled) darFoco(dom.prevBtn);
    });

    dom.salir.addEventListener('click', function () {
      volverAlResultado();
    });
  }

  /* Tras paginar se vuelve al principio de la lista; si su comienzo quedó por
   * encima de la ventana (móvil, sin lista interna) se sube hasta él. */
  function cambiarPagina() {
    renderizar();
    ui.body.scrollTop = 0;
    if (typeof ui.panel.getBoundingClientRect === 'function' && typeof global.scrollBy === 'function') {
      var bar = 0;
      if (typeof global.getComputedStyle === 'function' && ui.doc && ui.doc.documentElement) {
        bar = parseFloat(global.getComputedStyle(ui.doc.documentElement).getPropertyValue('--bar-height')) || 0;
      }
      var r = ui.panel.getBoundingClientRect();
      if (r.top < bar) global.scrollBy(0, r.top - bar - 12);
    }
  }

  /* ------------------------------------------------------------------ *
   * Despliegue, repliegue y confirmación
   * ------------------------------------------------------------------ */

  function abrirPanel() {
    if (!ui) return;
    state.abierto = true;
    asegurarCatalogo();
    renderizar();
  }

  /* Repliega sin perder nada: la consulta, la página y la norma fijada siguen ahí
   * y vuelven al desplegar. porSalida: el foco ya se fue a otra parte. */
  function replegar(porSalida) {
    if (!ui || !state.abierto) return;
    var foco = focoActual();
    var focoDentro = foco && foco !== ui.input && dentro(foco);
    state.abierto = false;
    limpiarDebounce();
    renderizar();
    if (!porSalida && (focoDentro || foco === ui.input)) devolverFoco();
  }

  /* Tras cerrar la navegación, el foco vuelve al botón exterior que la abrió
   * («Cambiar norma», «Cambiar artículo») o, si no lo hubo, al campo. */
  function devolverFoco() {
    var o = state.origen;
    state.origen = null;
    if (o && o.isConnected && !dentro(o) && typeof o.focus === 'function' &&
        !o.disabled && o.offsetParent !== null) {
      try { o.focus({ preventScroll: true }); } catch (e) { o.focus(); }
      actualizarAyudaTeclado();
      return;
    }
    darFoco(ui.input, false);
  }

  /* «Volver al resultado» (o «Cerrar» sin resultado): descarta la navegación en
   * curso sin tocar la consulta de la página y repliega. Distinto de borrar el
   * texto (×) y de «Cambiar norma» (sigue eligiendo). */
  function volverAlResultado(focoDestino) {
    if (!ui) return;
    var origen = focoDestino && focoDestino.nodeType === 1 && !dentro(focoDestino) ? focoDestino : state.origen;
    reiniciarBusqueda();
    state.origen = origen;
    state.abierto = false;
    renderizar();
    devolverFoco();
    var a = state.actualArticulo;
    var n = state.actualNorma;
    if (n && a) {
      var etq = etiquetaArticulo(indexarArticulos([a])[0]);
      anunciar('Sin cambios: sigue la consulta ' + (/^disposici/i.test(etq) ? 'de la ' : 'del ') + etq.toLowerCase() + ' · ' + nombreNorma(entradaDe(n)) + '.');
    }
  }

  function entradaDe(normaObj) {
    if (!normaObj) return null;
    return state.normasPorId[normaObj.id] || indexarNormas([normaObj])[0];
  }

  function hayResultado() {
    return Boolean(state.actualNorma && state.actualArticulo && state.actualNorma.vigente === true);
  }

  function reiniciarBusqueda() {
    state.paso = 'global';
    state.explorando = false;
    state.catalogo = { rango: '', mostrados: LOTE_CATALOGO, enfocarDesde: -1 };
    state.navHoja = '';
    state.navGrupo = '';
    state.enfocarActual = false;
    state.normaFijada = null;
    state.articulosEstado = 'idle';
    state.articulosError = '';
    state.saltarAActual = false;
    state.previo = null;
    state.query = '';
    state.pagina = 0;
    state.directState = null;
    state.searchSeq++;
    state.normSeq++;
    limpiarDebounce();
    if (ui) ui.input.value = '';
  }

  /* Solo un artículo vigente e inequívoco llega a la página. Se repliega la lista,
   * el campo queda vacío y listo para la siguiente consulta, y el foco no reabre
   * las opciones: con teclado o ratón vuelve al campo; con el dedo, al componente
   * (sin teclado virtual tapando el resultado). */
  function confirmarSeleccion(normaObj, articuloObj, evento) {
    if (!normaObj || !articuloObj) return;
    if (normaObj.vigente !== true || articuloObj.vigente !== true) return;
    if (articuloObj.ambiguo === true) return;

    var porPuntero = Boolean(evento && evento.detail > 0);
    var alCampo = !porPuntero || state.ultimoPuntero === 'mouse' || !state.ultimoPuntero;

    reiniciarBusqueda();
    state.origen = null;
    state.actualNorma = normaObj;
    state.actualArticulo = articuloObj;
    state.abierto = false;
    renderizar();
    darFoco(alCampo ? ui.input : ui.root, false);

    var entry = state.normasPorId[normaObj.id] || indexarNormas([normaObj])[0];
    anunciar('Elegido: ' + etiquetaArticulo(indexarArticulos([articuloObj])[0]) + ' · ' + nombreNorma(entry) + '.');

    if (typeof state.seleccionar === 'function') {
      state.seleccionar(normaObj, articuloObj);
    }
  }

  function limpiarDebounce() {
    if (state.debounceTimer) {
      clearTimeout(state.debounceTimer);
      state.debounceTimer = null;
    }
  }

  function prepararCampo() {
    if (state.paso === 'articulos' && state.normaFijada) {
      ui.input.placeholder = 'Número o palabra';
      ui.input.setAttribute('aria-label', 'Buscar artículo de ' + nombreNorma(state.normaFijada));
      return;
    }
    ui.input.placeholder = state.explorando
      ? 'Nombre, número o sigla'
      : ejemplosReposo(state.actualNorma && state.actualNorma.id).placeholder;
    ui.input.setAttribute('aria-label', 'Buscar una norma o un artículo');
  }

  function entrarEnNorma(entry, filtroInicial) {
    if (!entry || !entry.vigente) return;
    var filtro = typeof filtroInicial === 'string' ? filtroInicial : '';
    if (state.paso === 'global') {
      state.previo = { query: state.query, pagina: state.pagina, catalogo: !state.query.trim() };
    }
    state.paso = 'articulos';
    state.abierto = true;
    state.normaFijada = entry;
    state.query = filtro;
    state.pagina = 0;
    state.directState = null;
    state.navHoja = '';
    state.navGrupo = '';
    state.enfocarActual = false;
    state.saltarAActual = Boolean(
      !filtro && state.actualNorma && state.actualArticulo && state.actualNorma.id === entry.id
    );
    limpiarDebounce();
    state.searchSeq++;
    var seq = ++state.normSeq;

    ui.input.value = filtro;
    ui.body.scrollTop = 0;

    if (state.articulosCache[entry.id]) {
      state.articulosEstado = 'ready';
      state.articulosError = '';
      renderizar();
      enfocarTrasNavegar();
      return;
    }

    state.articulosEstado = 'loading';
    state.articulosError = '';
    renderizar();
    enfocarTrasNavegar();

    cargarArticulos(entry.id, false).then(
      function () {
        if (!state.montado || seq !== state.normSeq || state.paso !== 'articulos') return;
        state.articulosEstado = 'ready';
        state.articulosError = '';
        renderizar();
        if (state.enfocarActual) {
          state.enfocarActual = false;
          var f = focoActual();
          if (f && (f === ui.contextName || f === ui.root)) {
            var cur = enfocarArticuloActual();
            if (cur && !esListaConScroll()) llevarAVista(cur);
          }
        }
      },
      function () {
        if (!state.montado || seq !== state.normSeq || state.paso !== 'articulos') return;
        state.articulosEstado = 'error';
        state.articulosError = 'No se han podido cargar los artículos de esta norma.';
        renderizar();
      }
    );
  }

  /* consultaInicial: texto para buscar; null recupera lo de antes de entrar en la
   * norma («Cambiar norma»): la consulta escrita, o el catálogo tal como estaba
   * (categoría y normas mostradas), con el foco en la norma de la que se sale. */
  function volverANormas(consultaInicial) {
    var previo = state.previo;
    var saliente = state.normaFijada;
    state.paso = 'global';
    state.abierto = true;
    state.normaFijada = null;
    state.articulosEstado = 'idle';
    state.articulosError = '';
    state.saltarAActual = false;
    state.pagina = 0;
    state.directState = null;
    state.previo = null;
    state.navHoja = '';
    state.navGrupo = '';
    state.normSeq++;
    state.searchSeq++;
    limpiarDebounce();

    var q = typeof consultaInicial === 'string' ? consultaInicial : (previo ? previo.query : '');
    if (consultaInicial == null && previo) state.pagina = previo.pagina || 0;
    state.query = q;
    ui.input.value = q;
    ui.body.scrollTop = 0;
    asegurarCatalogo();

    if (q.trim()) {
      ejecutarBusquedaGlobal(true);
      darFoco(ui.input, false);
      return;
    }
    // Sin consulta escrita, «Cambiar norma» siempre lleva al catálogo
    state.explorando = true;
    renderizar();
    var vuelta = saliente ? botonDeNorma(saliente.id) : null;
    if (vuelta) {
      darFoco(vuelta);
      asegurarVisible(vuelta, 'teclado');
    } else {
      enfocarTrasNavegar(true);
    }
  }

  function botonDeNorma(id) {
    var bs = ui.body.querySelectorAll('button[data-norma]');
    for (var i = 0; i < bs.length; i++) {
      if (bs[i].getAttribute('data-norma') === id && habilitado(bs[i])) return bs[i];
    }
    return null;
  }

  /* Título de la vista a la vista (destino del foco al navegar con el dedo o al
   * abrir desde un botón exterior: no despliega el teclado virtual). */
  function tituloVista() {
    if (!ui) return null;
    var ts = ui.panel.querySelectorAll('[data-bboe-titulo="true"]');
    for (var i = 0; i < ts.length; i++) if (!ts[i].closest('[hidden]')) return ts[i];
    return null;
  }

  /* Con teclado o ratón el foco vuelve al campo (se puede escribir enseguida);
   * con el dedo, o al abrir desde fuera, al título de la vista. */
  function enfocarTrasNavegar(alTitulo) {
    var tactil = state.ultimoPuntero === 'touch' || state.ultimoPuntero === 'pen';
    if (alTitulo || tactil) {
      var t = tituloVista();
      if (t) {
        darFoco(t, false);
        return;
      }
    }
    darFoco(ui.input, false);
  }

  /* Catálogo de normas: vista general (habituales y categorías) */
  function abrirCatalogo() {
    state.paso = 'global';
    state.explorando = true;
    state.abierto = true;
    state.catalogo = { rango: '', mostrados: LOTE_CATALOGO, enfocarDesde: -1 };
    ui.body.scrollTop = 0;
    asegurarCatalogo();
    renderizar();
  }

  function abrirCategoria(clave) {
    state.explorando = true;
    state.catalogo = { rango: clave, mostrados: LOTE_CATALOGO, enfocarDesde: -1 };
    ui.body.scrollTop = 0;
    renderizar();
    enfocarTrasNavegar(true);
    subirHasta(ui.panel);
  }

  function volverACategorias() {
    var clave = state.catalogo.rango;
    state.catalogo = { rango: '', mostrados: LOTE_CATALOGO, enfocarDesde: -1 };
    ui.body.scrollTop = 0;
    renderizar();
    var chip = ui.doc.getElementById('bboeCat_' + clave);
    if (chip && contiene(ui.body, chip)) {
      darFoco(chip);
      asegurarVisible(chip, 'teclado');
    } else {
      enfocarTrasNavegar(true);
    }
  }

  /* «Mostrar más»: añade otro lote y lleva el foco a la primera norma nueva */
  function mostrarMasCatalogo() {
    var desde = state.catalogo.mostrados;
    state.catalogo.mostrados += LOTE_CATALOGO;
    renderizar();
    var nueva = ui.doc.getElementById('bboeOptCat_' + desde);
    if (nueva && contiene(ui.body, nueva)) {
      darFoco(nueva);
      asegurarVisible(nueva, 'teclado');
    }
  }

  function alturaBarra() {
    if (typeof global.getComputedStyle !== 'function' || !ui.doc || !ui.doc.documentElement) return 0;
    return parseFloat(global.getComputedStyle(ui.doc.documentElement).getPropertyValue('--bar-height')) || 0;
  }

  /* Si el comienzo del nodo quedó por encima de la ventana (móvil, sin lista
   * interna), la página sube hasta él. Nunca baja ni se mueve si ya se ve. */
  function subirHasta(nodo) {
    if (!nodo || typeof nodo.getBoundingClientRect !== 'function' || typeof global.scrollBy !== 'function') return;
    var bar = alturaBarra();
    var r = nodo.getBoundingClientRect();
    if (r.top < bar) global.scrollBy(0, r.top - bar - 12);
  }

  /* Abierto desde un botón exterior: lo primero que se ve es el contexto del panel
   * (norma, tramos y «Volver al resultado»), nunca solo la lista. Si el comienzo del
   * panel queda fuera o en la mitad inferior, la página sube lo justo: con el botón
   * que lo abrió arriba, bajo la barra fija, cuando así cabe; si no, con el panel
   * arriba. objetivo (p. ej. el artículo en consulta, móvil): solo se acerca si cabe
   * en la misma pantalla que el comienzo del panel; nunca se centra a costa de él. */
  function llevarAVista(objetivo) {
    if (!ui || typeof ui.root.getBoundingClientRect !== 'function' || typeof global.scrollTo !== 'function') return;
    var bar = alturaBarra();
    var alto = global.innerHeight || 0;
    var margen = 12;
    var y = global.pageYOffset || 0;
    var ref = ui.root.getBoundingClientRect();
    if (ui.panel && !ui.panel.hidden && typeof ui.panel.getBoundingClientRect === 'function') {
      var rp = ui.panel.getBoundingClientRect();
      if (rp.height > 0) ref = rp;
    }
    var limite = alto ? alto * 0.5 : Infinity;
    var desp = 0;
    if (ref.top < bar + 4 || ref.top > limite) {
      desp = ref.top - bar - margen;
      var o = state.origen;
      if (o && o.isConnected && typeof o.getBoundingClientRect === 'function' && !contiene(ui.panel, o)) {
        var ro = o.getBoundingClientRect();
        var d = ro.top - bar - margen;
        if (ro.height > 0 && ref.top - d >= bar + margen && ref.top - d <= limite) desp = d;
      }
    }
    if (objetivo && alto && typeof objetivo.getBoundingClientRect === 'function') {
      var t = objetivo.getBoundingClientRect();
      var abajo = t.bottom - desp - (alto - margen);
      // Acercar el objetivo solo mientras el comienzo del panel siga a la vista
      if (abajo > 0 && ref.top - desp - abajo >= bar + margen) desp += abajo;
    }
    var destino = Math.abs(desp) < 2 ? null : y + desp;
    if (destino == null) return;
    destino = Math.max(0, destino);
    if (Math.abs(destino - y) < 2) return;
    var reducir = false;
    try {
      reducir = typeof global.matchMedia === 'function' && global.matchMedia('(prefers-reduced-motion: reduce)').matches;
    } catch (e) { /* noop */ }
    try {
      global.scrollTo({ top: destino, behavior: reducir ? 'instant' : 'smooth' });
    } catch (e2) {
      global.scrollTo(0, destino);
    }
  }

  /* Artículos por tramos */
  function tramosDe(norma) {
    if (!norma) return null;
    if (state.navCache[norma.id]) return state.navCache[norma.id];
    var arts = state.articulosCache[norma.id];
    if (!arts) return null;
    var nav = construirTramos(arts);
    state.navCache[norma.id] = nav;
    return nav;
  }

  function buscarHoja(nav, clave) {
    for (var i = 0; i < nav.hojas.length; i++) if (nav.hojas[i].clave === clave) return i;
    return -1;
  }

  /* revelar: tras elegir el tramo final, su lista entra en la ventana (en móvil
   * los saltos quedan encima; en escritorio la lista tiene su propio scroll). */
  function irAHoja(clave, revelar) {
    var nav = tramosDe(state.normaFijada);
    if (!nav) return;
    var i = buscarHoja(nav, clave);
    if (i === -1) return;
    state.navHoja = clave;
    state.navGrupo = nav.hojas[i].grupo;
    ui.body.scrollTop = 0;
    renderizar();
    if (revelar) revelarLista();
  }

  function revelarLista() {
    var sec = ui.body.querySelector('.bboe-section');
    if (!sec || typeof sec.getBoundingClientRect !== 'function' || typeof global.scrollBy !== 'function') return;
    var alto = global.innerHeight || 0;
    var r = sec.getBoundingClientRect();
    // Visible si al menos asoman la cabecera y dos artículos
    if (alto && r.top + 140 > alto) {
      var bar = alturaBarra();
      var reducir = false;
      try {
        reducir = typeof global.matchMedia === 'function' && global.matchMedia('(prefers-reduced-motion: reduce)').matches;
      } catch (e) { /* noop */ }
      var delta = Math.min(r.top - bar - 12, r.top + 140 - alto + Math.round(alto * 0.35));
      try {
        global.scrollBy({ top: delta, behavior: reducir ? 'instant' : 'smooth' });
      } catch (e2) {
        global.scrollBy(0, delta);
      }
    }
  }

  function irAGrupo(claveGrupo) {
    var nav = tramosDe(state.normaFijada);
    if (!nav) return;
    for (var g = 0; g < nav.grupos.length; g++) {
      if (nav.grupos[g].clave === claveGrupo) {
        // Mismo grupo: se conserva el tramo elegido dentro de él
        if (state.navGrupo === claveGrupo && buscarHoja(nav, state.navHoja) !== -1) return;
        irAHoja(nav.grupos[g].hojas[0].clave, nav.grupos[g].hojas.length === 1);
        return;
      }
    }
  }

  function moverHoja(delta) {
    var nav = tramosDe(state.normaFijada);
    if (!nav) return;
    var i = buscarHoja(nav, state.navHoja);
    var j = i + delta;
    if (i === -1 || j < 0 || j >= nav.hojas.length) return;
    irAHoja(nav.hojas[j].clave);
    var lista = ui.body.querySelector('.bboe-section');
    subirHasta(lista || ui.panel);
  }

  function alCambiarConsulta(valor, inmediato) {
    state.query = valor;
    state.pagina = 0;
    ui.body.scrollTop = 0;
    limpiarDebounce();

    if (state.paso === 'articulos') {
      renderizar();
      return;
    }

    if (!valor.trim()) {
      state.searchSeq++;
      state.directState = null;
      renderizar();
      return;
    }

    ejecutarBusquedaGlobal(Boolean(inmediato));
  }

  function ejecutarBusquedaGlobal(inmediato) {
    var seq = ++state.searchSeq;
    if (state.normasEstado !== 'ready') {
      renderizar();
      return;
    }

    var parsed = analizarConsulta(state.query);
    if (!parsed.articulo) {
      state.directState = null;
      renderizar();
      return;
    }

    var detalle = buscarNormasDetalle(state.normasIndice, parsed.normaTexto);
    var normasMatch = detalle.map(function (d) { return d.entry; });
    var vigentes = detalle.filter(function (d) { return d.entry.vigente; });
    var base = {
      loading: false,
      error: false,
      elegirNorma: false,
      exacta: false,
      parsed: parsed,
      normasMatch: normasMatch,
      candidatos: [],
      matches: []
    };

    if (!vigentes.length) {
      // Puede haber normas inactivas coincidentes (p.ej. art. 10 Ley 30/1992)
      state.directState = base;
      renderizar();
      return;
    }

    var candidatos = elegirCandidatosDirectos(vigentes);
    if (!candidatos.length) {
      // Norma dudosa: se pide elegirla en vez de descargar varios lotes a ciegas
      base.elegirNorma = true;
      state.directState = base;
      renderizar();
      return;
    }
    base.candidatos = candidatos;
    base.exacta = vigentes[0].exacta;

    var todosEnCache = candidatos.every(function (c) { return Boolean(state.articulosCache[c.id]); });

    function resolverDirectos() {
      if (!state.montado || seq !== state.searchSeq || state.paso !== 'global') return;
      var promesas = candidatos.map(function (c) {
        return cargarArticulos(c.id, false).then(
          function (arts) { return { ok: true, norma: c, arts: arts }; },
          function () { return { ok: false, norma: c, arts: [] }; }
        );
      });

      Promise.all(promesas).then(function (respuestas) {
        if (!state.montado || seq !== state.searchSeq || state.paso !== 'global') return;
        var directos = [];
        var algunExito = false;
        for (var i = 0; i < respuestas.length; i++) {
          var r = respuestas[i];
          if (!r.ok) continue;
          algunExito = true;
          var hallados = buscarArticulosDirectos(r.arts, parsed.articulo);
          for (var j = 0; j < hallados.length; j++) {
            directos.push({ norma: r.norma, articulo: hallados[j] });
          }
        }
        // Priorizar exactos vigentes primero
        directos.sort(function (a, b) {
          var qc = parsed.articulo.canonical;
          var aExact = a.articulo.canonical === qc || a.articulo.canonDesig === qc ? 1 : 0;
          var bExact = b.articulo.canonical === qc || b.articulo.canonDesig === qc ? 1 : 0;
          if (bExact !== aExact) return bExact - aExact;
          if (a.articulo.vigente !== b.articulo.vigente) return a.articulo.vigente ? -1 : 1;
          if (a.articulo.ambiguo !== b.articulo.ambiguo) return a.articulo.ambiguo ? 1 : -1;
          return 0;
        });

        var fin = Object.assign({}, base);
        fin.error = !algunExito;
        fin.matches = directos.slice(0, MAX_DIRECT_RESULTS);
        state.directState = fin;
        renderizar();
      });
    }

    var inicial = Object.assign({}, base);
    inicial.loading = !todosEnCache;
    state.directState = inicial;

    if (todosEnCache || inmediato) {
      if (!todosEnCache) renderizar();
      resolverDirectos();
    } else {
      renderizar();
      state.debounceTimer = setTimeout(function () {
        state.debounceTimer = null;
        resolverDirectos();
      }, DIRECT_DEBOUNCE_MS);
    }
  }

  /* ------------------------------------------------------------------ *
   * Renderizado
   * ------------------------------------------------------------------ */

  function etiquetaSeccion(texto, cuenta) {
    var lbl = el('div', 'bboe-section-label');
    lbl.appendChild(el('h3', 'bboe-section-name', texto));
    if (cuenta) lbl.appendChild(el('span', 'bboe-section-count', cuenta));
    return lbl;
  }

  function textoSalida() {
    return hayResultado() ? 'Volver al resultado' : 'Cerrar';
  }

  /* Miga para retroceder un nivel dentro del panel («Normas»). No repite los
   * botones exteriores «Cambiar norma» / «Cambiar artículo» de la página. */
  function migaAtras(id, accion) {
    var b = el('button', 'bboe-crumb-back');
    b.type = 'button';
    b.id = id;
    b.title = 'Volver a la lista de normas';
    b.appendChild(iconoFlechaAtras());
    b.appendChild(el('span', 'bboe-sr-only', 'Volver a la lista de '));
    b.appendChild(el('span', 'bboe-btn-text', 'Normas'));
    b.addEventListener('click', accion);
    return b;
  }

  function separadorMiga() {
    var s = el('span', 'bboe-crumb-sep', '›');
    s.setAttribute('aria-hidden', 'true');
    return s;
  }

  /* Barra del panel, una sola línea en escritorio: dónde se está (miga o paso), un
   * dato breve, el aviso de que nada cambia hasta elegir y la salida explícita. */
  function renderBarra(vista) {
    ui.crumb.replaceChildren();
    ui.contextName = null;
    var paso = '';
    var meta = '';
    var crumb = false;

    if (vista === 'articulos' && state.normaFijada) {
      var n = state.normaFijada;
      var pres = presentacionNorma(n);
      var nombre = pres.recortado ? pres.principal : nombreNorma(n);
      ui.crumb.appendChild(migaAtras('bboeCambiarNorma', function () { volverANormas(null); }));
      ui.crumb.appendChild(separadorMiga());
      var nombreEl = el('p', 'bboe-crumb-title', nombre);
      nombreEl.id = 'bboeContextName';
      nombreEl.title = n.titulo || nombre;
      nombreEl.setAttribute('tabindex', '-1');
      nombreEl.setAttribute('data-bboe-titulo', 'true');
      nombreEl.setAttribute('aria-describedby', 'bboeCrumbSub');
      ui.crumb.appendChild(nombreEl);
      ui.contextName = nombreEl;
      var sub = '';
      if (!pres.recortado && n.titulo && normalizarPalabras(n.titulo) !== normalizarPalabras(nombre)) sub = n.titulo;
      var subEl = el('span', 'bboe-crumb-sub', sub ? sub : 'Paso 2 de 2 · elige un artículo');
      subEl.id = 'bboeCrumbSub';
      if (sub) subEl.title = sub;
      ui.crumb.appendChild(subEl);
      crumb = true;
    } else if (vista === 'normas' && state.catalogo.rango) {
      var clave = state.catalogo.rango;
      var total = (categoriasCatalogo()[clave] || []).length;
      ui.crumb.appendChild(migaAtras('bboeVolverCats', volverACategorias));
      ui.crumb.appendChild(separadorMiga());
      var h = el('h3', 'bboe-crumb-title', nombreCategoria(clave));
      h.id = 'bboeCatTitulo';
      h.setAttribute('tabindex', '-1');
      h.setAttribute('data-bboe-titulo', 'true');
      ui.crumb.appendChild(h);
      meta = formatNumeroEs(total) + (total === 1 ? ' vigente' : ' vigentes') +
        (total > 1 ? ' · de la más reciente a la más antigua' : '');
      crumb = true;
    } else if (vista === 'normas' || vista === 'busqueda') {
      paso = textoPaso(vista);
      if (vista === 'normas' && state.normasEstado === 'ready' && state.normasReposo.length) {
        meta = 'sin escribir: habituales o por rango';
      }
    }

    ui.crumb.hidden = !crumb;
    ui.step.textContent = paso;
    ui.step.hidden = !paso;
    // En el catálogo general el paso es el destino del foco al abrir desde fuera
    if (vista === 'normas' && !state.catalogo.rango && paso) {
      ui.step.setAttribute('tabindex', '-1');
      ui.step.setAttribute('data-bboe-titulo', 'true');
    } else {
      ui.step.removeAttribute('tabindex');
      ui.step.removeAttribute('data-bboe-titulo');
    }
    ui.meta.textContent = meta;
    ui.meta.hidden = !meta;

    var aviso = hayResultado() ? 'La consulta no cambia hasta que elijas un artículo.' : '';
    ui.keep.textContent = aviso;
    ui.keep.hidden = !aviso;
    ui.salir.querySelector('.bboe-btn-text').textContent = textoSalida();
  }

  /* Accesos junto al campo cuando las opciones están plegadas. Sin norma en
   * consulta (o tras un error): «Explorar normas», compacto. Con norma en consulta
   * la página pone «Cambiar norma» y «Cambiar artículo» en su barra, así que aquí
   * no se repiten, salvo con montar({ atajosInternos: true }). */
  function renderAtajo() {
    ui.quick.replaceChildren();
    var plegado = !state.abierto && state.paso === 'global' && !state.query.trim();
    if (!plegado || state.atajosInternos === 'ninguno') {
      ui.quick.hidden = true;
      return;
    }
    var conResultado = hayResultado();

    if (!conResultado) {
      var explorar = el('button', 'bboe-explore');
      explorar.type = 'button';
      explorar.id = 'bboeExplorar';
      var txt = el('span', 'bboe-explore-text');
      txt.appendChild(el('span', 'bboe-explore-label', 'Explorar normas'));
      explorar.title = state.normasEstado === 'ready'
        ? 'Habituales y ' + formatNumeroEs(state.normasReposo.length) + ' vigentes por rango'
        : 'Habituales y todas por rango';
      explorar.appendChild(txt);
      explorar.appendChild(iconoChevron());
      explorar.addEventListener('click', function () {
        abrirCatalogo();
        enfocarTrasNavegar(true);
      });
      ui.quick.appendChild(explorar);
      ui.quick.hidden = false;
      return;
    }

    if (state.atajosInternos !== 'todos') {
      ui.quick.hidden = true;
      return;
    }

    var entry = entradaDe(state.actualNorma);
    var fila = el('div', 'bboe-quick-row');
    var cambiar = botonConIcono('bboe-current-btn bboe-quick-norma', 'Cambiar norma', iconoChevron(), true);
    cambiar.addEventListener('click', function () {
      abrirCatalogo();
      enfocarTrasNavegar(true);
    });
    var atajo = el('button', 'bboe-current-btn');
    atajo.type = 'button';
    atajo.appendChild(el('span', 'bboe-current-label', 'Otro artículo de'));
    atajo.appendChild(ui.doc.createTextNode(' '));
    atajo.appendChild(el('span', 'bboe-current-name', nombreNorma(entry)));
    atajo.appendChild(ui.doc.createTextNode(' '));
    atajo.appendChild(iconoChevron());
    var a = state.actualArticulo;
    atajo.title = 'En consulta: ' + (a && a.numero ? etiquetaArticulo(a) + ' · ' : '') + nombreNorma(entry);
    atajo.addEventListener('click', function () {
      if (entry && entry.vigente) {
        asegurarCatalogo();
        entrarEnNorma(entry);
      }
    });
    fila.appendChild(cambiar);
    fila.appendChild(atajo);
    ui.quick.appendChild(fila);
    ui.quick.hidden = false;
  }

  /* En qué paso está la búsqueda: consulta directa, o norma y después artículo */
  function textoPaso(vista) {
    if (vista === 'normas') return 'Paso 1 de 2 · Elige la norma';
    if (vista !== 'busqueda' || state.normasEstado !== 'ready') return 'Buscando';
    var ds = state.directState;
    if (ds && ds.elegirNorma) return 'Paso 1 de 2 · ¿De qué norma es?';
    if (ds && (ds.loading || ds.error || ds.matches.length || (ds.parsed.articulo.explicit && ds.candidatos.length))) {
      return 'Consulta directa · artículo y norma';
    }
    return 'Paso 1 de 2 · Elige la norma';
  }

  function renderEstadoCarga(mensaje, destino) {
    var box = el('div', 'bboe-state bboe-state-loading');
    box.setAttribute('aria-busy', 'true');
    var row = el('div', 'bboe-loading-row');
    row.appendChild(el('span', 'bboe-spinner'));
    row.appendChild(el('span', '', mensaje));
    box.appendChild(row);
    (destino || ui.body).appendChild(box);
    anunciar(mensaje);
  }

  function renderEstadoError(titulo, texto, alReintentar, accionExtra) {
    var box = el('div', 'bboe-state bboe-state-error');
    box.setAttribute('role', 'alert');
    box.appendChild(el('p', 'bboe-state-title', titulo));
    box.appendChild(el('p', 'bboe-state-text', texto));
    var actions = el('div', 'bboe-state-actions');

    var btnRetry = el('button', 'bboe-btn-primary', 'Reintentar');
    btnRetry.type = 'button';
    btnRetry.addEventListener('click', alReintentar);
    actions.appendChild(btnRetry);

    if (accionExtra) {
      actions.appendChild(accionExtra);
    }
    box.appendChild(actions);
    ui.body.appendChild(box);
  }

  function renderErrorCatalogo() {
    renderEstadoError(
      'No se ha podido cargar el catálogo',
      state.normasError || 'Inténtalo de nuevo en unos segundos.',
      function () {
        cargarNormas(true).then(
          function () {
            if (!state.montado) return;
            if (state.query.trim()) ejecutarBusquedaGlobal(true);
            else renderizar();
          },
          function () {
            if (state.montado) renderizar();
          }
        );
        renderizar();
        darFoco(ui.input, false);
      }
    );
    anunciar('No se ha podido cargar el catálogo de normas.');
  }

  function crearOpcionNorma(entry, idDom, opciones) {
    var opts = opciones || {};
    var li = el('li', 'bboe-item');
    var btn = el('button', 'bboe-option bboe-option-norma');
    btn.type = 'button';
    btn.id = idDom;
    btn.setAttribute('data-norma', entry.id);
    btn.setAttribute('role', 'option');
    btn.setAttribute('aria-selected', 'false');

    var esActual = state.actualNorma && state.actualNorma.id === entry.id;
    if (esActual) btn.classList.add('is-current');

    var pres = presentacionNorma(entry);
    var main = el('div', 'bboe-option-main');
    var head = el('div', 'bboe-option-head');
    head.appendChild(el('span', 'bboe-option-title' + (pres.recortado ? ' is-long' : ''), pres.principal));
    if (esActual) {
      head.appendChild(el('span', 'bboe-badge bboe-badge-current', 'En consulta'));
    }
    if (!entry.vigente) {
      head.appendChild(el('span', 'bboe-badge bboe-badge-inactive', 'No vigente'));
    }
    main.appendChild(head);

    if (pres.secundaria) {
      main.appendChild(el('p', 'bboe-option-sub', pres.secundaria));
    }

    var metaPartes = [];
    if (entry.rango && normalizarPalabras(pres.principal).indexOf(normalizarPalabras(entry.rango)) !== 0) {
      metaPartes.push(entry.rango);
    }
    if (entry.id) metaPartes.push(entry.id);
    if (!entry.vigente) metaPartes.push('no se puede consultar');
    if (metaPartes.length) {
      main.appendChild(el('p', 'bboe-option-meta', metaPartes.join(' · ')));
    }

    btn.appendChild(main);
    var cue = el('span', 'bboe-option-cue');
    if (entry.vigente) {
      if (opts.cue) cue.appendChild(el('span', 'bboe-cue-text', opts.cue));
      cue.appendChild(iconoChevron());
      btn.appendChild(cue);
    }

    if (!entry.vigente) {
      btn.disabled = true;
      btn.setAttribute('aria-disabled', 'true');
    } else {
      btn.addEventListener('click', function () {
        entrarEnNorma(entry, opts.filtro);
      });
      state.actionItems.push(btn);
    }

    li.appendChild(btn);
    return li;
  }

  /* compacto: celda corta de rejilla (normas sin rúbricas largas). Las
   * explicaciones largas van una sola vez bajo la rejilla (ver listaArticulos). */
  function crearOpcionArticulo(normaEntry, artEntry, idDom, esDirecta, compacto) {
    var li = el('li', 'bboe-item');
    var btn = el('button', 'bboe-option bboe-option-art' + (esDirecta ? ' is-direct' : ''));
    btn.type = 'button';
    btn.id = idDom;
    btn.setAttribute('role', 'option');
    btn.setAttribute('aria-selected', 'false');

    var esActual =
      state.actualNorma &&
      state.actualArticulo &&
      state.actualNorma.id === normaEntry.id &&
      state.actualArticulo.id === artEntry.id;

    if (esActual) {
      btn.classList.add('is-current');
      btn.setAttribute('aria-current', 'true');
    }

    var main = el('div', 'bboe-option-main');
    var head = el('div', 'bboe-option-head');
    head.appendChild(el('span', 'bboe-art-num', etiquetaArticulo(artEntry)));
    if (esDirecta) {
      head.appendChild(el('span', 'bboe-option-title bboe-art-norma', nombreNorma(normaEntry)));
    }
    if (esActual) {
      head.appendChild(el('span', 'bboe-badge bboe-badge-current', 'En consulta'));
    }
    var inactivo = !artEntry.vigente || !normaEntry.vigente;
    var ambiguo = !inactivo && artEntry.ambiguo === true;
    if (inactivo) {
      head.appendChild(el('span', 'bboe-badge bboe-badge-inactive', 'No vigente'));
    } else if (ambiguo) {
      head.appendChild(el('span', 'bboe-badge bboe-badge-ambiguous', 'Número repetido'));
    }
    main.appendChild(head);

    if (artEntry.rubrica) {
      main.appendChild(el('p', 'bboe-option-sub', artEntry.rubrica));
    }

    if (compacto) {
      if (inactivo) btn.title = 'Sin vigencia en este corte: no se puede consultar';
      else if (ambiguo) {
        btn.title = TEXTO_AMBIGUO;
        btn.setAttribute('aria-describedby', 'bboeNotaAmbiguo');
      }
    } else if (inactivo) {
      main.appendChild(el('p', 'bboe-option-meta', 'Sin vigencia en este corte: no se puede consultar'));
    } else if (ambiguo) {
      // No es un cero ni un precepto derogado: el recuento existe pero no se puede atribuir
      main.appendChild(el('p', 'bboe-option-meta bboe-option-meta-ambiguous', TEXTO_AMBIGUO));
    }

    var selectable = !inactivo && !ambiguo;
    btn.appendChild(main);
    if (selectable) {
      btn.appendChild(el('span', 'bboe-option-cue', 'Elegir'));
    }

    if (!selectable) {
      btn.disabled = true;
      btn.setAttribute('aria-disabled', 'true');
    } else {
      btn.addEventListener('click', function (e) {
        confirmarSeleccion(normaEntry.raw, artEntry.raw, e);
      });
      state.actionItems.push(btn);
    }

    li.appendChild(btn);
    return li;
  }

  /* Rejilla de artículos: celdas cortas en varias columnas alineadas cuando no hay
   * rúbricas largas (CE, Código Civil); filas legibles a dos o tres columnas si las hay. */
  function esListaCorta(items) {
    for (var i = 0; i < items.length; i++) {
      if (items[i].rubrica && items[i].rubrica.length > 32) return false;
    }
    return true;
  }

  function listaArticulos(norma, items, prefijoId, etiquetaAria, desde, hasta) {
    var corta = esListaCorta(items.slice(desde, hasta));
    var ul = el('ul', 'bboe-list bboe-list-arts' + (corta ? ' is-short' : ''));
    ul.setAttribute('role', 'listbox');
    ul.setAttribute('aria-label', etiquetaAria);
    var hayAmbiguo = false;
    for (var i = desde; i < hasta; i++) {
      var a = items[i];
      if (a.vigente && norma.vigente && a.ambiguo === true) hayAmbiguo = true;
      ul.appendChild(crearOpcionArticulo(norma, a, prefijoId + i, false, corta));
    }
    var frag = ui.doc.createDocumentFragment();
    frag.appendChild(ul);
    if (corta && hayAmbiguo) {
      var nota = el('p', 'bboe-section-note bboe-note-ambiguous');
      nota.id = 'bboeNotaAmbiguo';
      nota.appendChild(el('strong', '', 'Número repetido: '));
      nota.appendChild(ui.doc.createTextNode(TEXTO_AMBIGUO));
      frag.appendChild(nota);
    }
    return frag;
  }

  function crearListaNormas(lista, prefijoId, etiquetaAria, opciones) {
    var rango = actualizarPaginacion(lista.length, PAGE_SIZE_NORMAS);
    var ul = el('ul', 'bboe-list bboe-list-normas');
    ul.setAttribute('role', 'listbox');
    ul.setAttribute('aria-label', etiquetaAria);
    for (var i = rango.inicio; i < rango.fin; i++) {
      ul.appendChild(crearOpcionNorma(lista[i], prefijoId + i, opciones));
    }
    return ul;
  }

  function actualizarPaginacion(total, pageSize) {
    if (total <= pageSize) {
      ui.pager.hidden = true;
      return { inicio: 0, fin: total };
    }

    var totalPaginas = Math.ceil(total / pageSize);
    if (state.pagina >= totalPaginas) state.pagina = totalPaginas - 1;
    if (state.pagina < 0) state.pagina = 0;

    var inicio = state.pagina * pageSize;
    var fin = Math.min(total, inicio + pageSize);

    ui.pager.setAttribute('data-modo', 'paginas');
    ui.prevBtn.removeAttribute('aria-label');
    ui.nextBtn.removeAttribute('aria-label');
    ui.prevBtn.textContent = '← Anterior';
    ui.nextBtn.textContent = 'Siguiente →';
    ui.prevBtn.disabled = state.pagina === 0;
    ui.nextBtn.disabled = state.pagina >= totalPaginas - 1;
    ui.posSpan.textContent =
      formatNumeroEs(inicio + 1) + '–' + formatNumeroEs(fin) + ' de ' + formatNumeroEs(total);
    ui.pager.hidden = false;

    return { inicio: inicio, fin: fin };
  }

  function categoriasCatalogo() {
    if (!state.categorias) state.categorias = agruparCategorias(state.normasReposo);
    return state.categorias;
  }

  function nombreCategoria(clave) {
    for (var i = 0; i < CATEGORIAS_RANGO.length; i++) {
      if (CATEGORIAS_RANGO[i].clave === clave) return CATEGORIAS_RANGO[i].nombre;
    }
    return 'Normas';
  }

  function crearChip(id, texto, cuenta, actual) {
    var b = el('button', 'bboe-chip' + (actual ? ' is-on' : ''));
    b.type = 'button';
    b.id = id;
    b.appendChild(el('span', 'bboe-chip-text', texto));
    if (cuenta != null) b.appendChild(el('span', 'bboe-chip-count', formatNumeroEs(cuenta)));
    if (actual) b.setAttribute('aria-current', 'true');
    return b;
  }

  /* Catálogo desplegado (campo vacío): normas habituales y todas por rango, en
   * filas rotuladas que aprovechan el ancho del panel; o la lista de una categoría.
   * Es a la vez el reposo y el destino de explorarNormas(). */
  function renderVistaCatalogo() {
    if (state.normasEstado === 'loading' || state.normasEstado === 'idle') {
      renderEstadoCarga('Cargando catálogo de normas…');
      return;
    }
    if (state.normasEstado === 'error') {
      renderErrorCatalogo();
      return;
    }
    var vigentes = state.normasReposo;
    if (!vigentes.length) {
      var box = el('div', 'bboe-state');
      var inactivas = state.normasIndice.length;
      box.appendChild(el('p', 'bboe-state-title', 'No hay normas vigentes disponibles'));
      box.appendChild(
        el(
          'p',
          'bboe-state-text',
          inactivas > 0
            ? 'El índice cargado contiene ' + formatNumeroEs(inactivas) + ' normas no vigentes.'
            : 'El catálogo de normas está vacío.'
        )
      );
      ui.body.appendChild(box);
      return;
    }
    if (state.catalogo.rango) {
      renderCategoria(state.catalogo.rango);
      return;
    }

    // Normas habituales: un clic lleva a sus artículos
    var habituales = [];
    for (var h = 0; h < NORMAS_HABITUALES.length; h++) {
      var e = state.normasPorId[NORMAS_HABITUALES[h].id];
      if (e && e.vigente) habituales.push({ entry: e, def: NORMAS_HABITUALES[h] });
    }
    if (habituales.length) {
      var secH = el('div', 'bboe-section bboe-row');
      secH.appendChild(etiquetaSeccion('Habituales'));
      var ulH = el('ul', 'bboe-favs');
      ulH.setAttribute('aria-label', 'Normas habituales');
      habituales.forEach(function (x, i) {
        var li = el('li', 'bboe-item');
        var b = el('button', 'bboe-fav');
        b.type = 'button';
        b.id = 'bboeFav_' + i;
        b.setAttribute('data-norma', x.entry.id);
        var esActual = state.actualNorma && state.actualNorma.id === x.entry.id;
        if (esActual) {
          b.classList.add('is-current');
          b.setAttribute('aria-current', 'true');
        }
        var cab = el('span', 'bboe-fav-head');
        cab.appendChild(el('span', 'bboe-fav-name', x.def.nombre));
        b.appendChild(cab);
        var nota = el('span', 'bboe-fav-note', x.def.nota);
        if (esActual) {
          nota.appendChild(ui.doc.createTextNode(' · '));
          nota.appendChild(el('span', 'bboe-fav-current', 'en consulta'));
        }
        b.appendChild(nota);
        b.title = x.entry.titulo || x.def.nombre;
        b.addEventListener('click', function () {
          entrarEnNorma(x.entry);
        });
        li.appendChild(b);
        ulH.appendChild(li);
      });
      secH.appendChild(ulH);
      ui.body.appendChild(secH);
    }

    // Todas las normas vigentes, por rango
    var cats = listaCategorias(categoriasCatalogo());
    var secC = el('div', 'bboe-section bboe-row');
    secC.appendChild(etiquetaSeccion('Por rango', formatNumeroEs(vigentes.length) + ' vigentes'));
    var grupo = el('div', 'bboe-chips bboe-cats');
    grupo.setAttribute('role', 'group');
    grupo.setAttribute('aria-label', 'Normas vigentes por rango');
    cats.forEach(function (c) {
      var chip = crearChip('bboeCat_' + c.clave, c.nombre, c.cuenta, false);
      chip.setAttribute('aria-label', c.nombre + ', ' + formatNumeroEs(c.cuenta) + (c.cuenta === 1 ? ' norma' : ' normas'));
      chip.addEventListener('click', function () {
        abrirCategoria(c.clave);
      });
      grupo.appendChild(chip);
    });
    secC.appendChild(grupo);
    ui.body.appendChild(secC);
    anunciar('Catálogo de normas: ' + habituales.length + ' habituales y ' + formatNumeroEs(vigentes.length) + ' vigentes por rango.');
  }

  /* Una categoría: de la más reciente a la más antigua, 20 cada vez. La miga
   * «Normas › categoría» está en la barra del panel. */
  function renderCategoria(clave) {
    var lista = categoriasCatalogo()[clave] || [];
    var nombre = nombreCategoria(clave);
    var total = lista.length;
    var mostrados = Math.min(total, Math.max(LOTE_CATALOGO, state.catalogo.mostrados));

    var sec = el('div', 'bboe-section');
    var ul = el('ul', 'bboe-list bboe-list-normas');
    ul.setAttribute('role', 'listbox');
    ul.setAttribute('aria-label', nombre);
    for (var i = 0; i < mostrados; i++) {
      var li = crearOpcionNorma(lista[i], 'bboeOptCat_' + i);
      ul.appendChild(li);
    }
    sec.appendChild(ul);

    var quedan = total - mostrados;
    if (quedan > 0) {
      var mas = el('button', 'bboe-more');
      mas.type = 'button';
      mas.id = 'bboeMas';
      var lote = Math.min(LOTE_CATALOGO, quedan);
      mas.appendChild(el('span', 'bboe-more-label', 'Mostrar ' + lote + ' más'));
      mas.appendChild(el('span', 'bboe-more-meta', formatNumeroEs(mostrados) + ' de ' + formatNumeroEs(total)));
      mas.addEventListener('click', mostrarMasCatalogo);
      sec.appendChild(mas);
    }
    ui.body.appendChild(sec);
    anunciar(nombre + ': ' + formatNumeroEs(mostrados) + ' de ' + formatNumeroEs(total) + ' normas vigentes.');
  }

  function renderVistaGlobalBusqueda() {
    var ds = state.directState;
    var query = state.query.trim();

    if (ds && ds.elegirNorma) {
      var etq = etiquetaArticulo({ numero: ds.parsed.articulo.raw });
      var resumenEleg = resumenCoincidencias(ds.normasMatch);
      var secEleg = el('div', 'bboe-section');
      secEleg.appendChild(etiquetaSeccion('Normas para el ' + etq.toLowerCase(), resumenEleg));
      secEleg.appendChild(crearListaNormas(ds.normasMatch, 'bboeOptNormSec_', 'Normas posibles', {
        filtro: ds.parsed.articulo.raw,
        cue: etq
      }));
      ui.body.appendChild(secEleg);
      anunciar('Elige la norma del ' + etq.toLowerCase() + '. ' + resumenEleg + '.');
      return;
    }

    if (ds) {
      var secDir = el('div', 'bboe-section');
      var etqDir = etiquetaArticulo({ numero: ds.parsed.articulo.raw });

      if (ds.loading) {
        var nombres = ds.candidatos.map(nombreNorma).join(' y ');
        renderEstadoCarga('Buscando ' + etqDir.toLowerCase() + ' · ' + nombres + '…', secDir);
        ui.body.appendChild(secDir);
        return;
      }

      if (ds.error) {
        var boxErr = el('div', 'bboe-state bboe-state-error');
        boxErr.setAttribute('role', 'alert');
        boxErr.appendChild(el('p', 'bboe-state-title', 'No se pudieron consultar los artículos'));
        boxErr.appendChild(el('p', 'bboe-state-text', 'Comprueba la conexión e inténtalo de nuevo.'));
        var actsErr = el('div', 'bboe-state-actions');
        var btnReint = el('button', 'bboe-btn-primary', 'Reintentar');
        btnReint.type = 'button';
        btnReint.addEventListener('click', function () {
          ejecutarBusquedaGlobal(true);
          darFoco(ui.input, false);
        });
        actsErr.appendChild(btnReint);
        boxErr.appendChild(actsErr);
        secDir.appendChild(boxErr);
        ui.body.appendChild(secDir);
        return;
      }

      if (ds.matches.length) {
        secDir.appendChild(
          etiquetaSeccion(ds.matches.length === 1 ? 'Artículo encontrado' : 'Artículos encontrados')
        );
        var ulDir = el('ul', 'bboe-list bboe-list-direct');
        ulDir.setAttribute('role', 'listbox');
        ulDir.setAttribute('aria-label', 'Artículos encontrados');
        for (var d = 0; d < ds.matches.length; d++) {
          ulDir.appendChild(
            crearOpcionArticulo(ds.matches[d].norma, ds.matches[d].articulo, 'bboeOptDir_' + d, true)
          );
        }
        secDir.appendChild(ulDir);

        var primeraNorma = ds.matches[0].norma;
        var unaNorma = ds.matches.every(function (m) { return m.norma.id === primeraNorma.id; });
        var btnVerTodos = el(
          'button',
          'bboe-link-btn',
          unaNorma ? 'Otro artículo de esta norma' : 'Otros artículos · ' + nombreNorma(primeraNorma)
        );
        btnVerTodos.type = 'button';
        btnVerTodos.appendChild(iconoChevron());
        btnVerTodos.addEventListener('click', function () {
          entrarEnNorma(primeraNorma);
        });
        var inline = el('div', 'bboe-inline-actions');
        inline.appendChild(btnVerTodos);
        secDir.appendChild(inline);
        ui.body.appendChild(secDir);

        // Si la norma no era inequívoca, se ofrecen unas pocas alternativas (sin paginar)
        if (!ds.exacta) {
          var idsDirectos = Object.create(null);
          ds.matches.forEach(function (m) { idsDirectos[m.norma.id] = true; });
          var otras = ds.normasMatch.filter(function (x) { return x.vigente && !idsDirectos[x.id]; })
            .slice(0, MAX_OTRAS_NORMAS);
          if (otras.length) {
            var secOtras = el('div', 'bboe-section');
            secOtras.appendChild(etiquetaSeccion('¿Otra norma?'));
            var ulO = el('ul', 'bboe-list bboe-list-normas');
            ulO.setAttribute('role', 'listbox');
            ulO.setAttribute('aria-label', 'Otras normas');
            otras.forEach(function (o, k) {
              ulO.appendChild(crearOpcionNorma(o, 'bboeOptOtra_' + k, { filtro: ds.parsed.articulo.raw, cue: etqDir }));
            });
            secOtras.appendChild(ulO);
            ui.body.appendChild(secOtras);
          }
        }
        var unicoAmbiguo =
          ds.matches.length === 1 && ds.matches[0].articulo.vigente && ds.matches[0].articulo.ambiguo;
        anunciar(
          ds.matches.length === 1
            ? 'Encontrado el ' + etiquetaArticulo(ds.matches[0].articulo).toLowerCase() + ' de ' + nombreNorma(primeraNorma) +
              (unicoAmbiguo ? '. ' + TEXTO_AMBIGUO : '')
            : ds.matches.length + ' artículos encontrados'
        );
        return;
      }

      if (ds.parsed.articulo.explicit && ds.candidatos.length) {
        // Se pidió «art. X» en una norma reconocida, pero X no está en el índice
        var topNorm = ds.candidatos[0];
        var boxMiss = el('div', 'bboe-state');
        boxMiss.appendChild(el('p', 'bboe-state-title', 'No encontramos el ' + etqDir.toLowerCase()));
        var txtMiss = el('p', 'bboe-state-text');
        txtMiss.appendChild(ui.doc.createTextNode('No figura en '));
        txtMiss.appendChild(el('strong', '', nombreNorma(topNorm)));
        txtMiss.appendChild(
          ui.doc.createTextNode(' en este corte del BOE. Revisa el número o elige en la lista de sus artículos.')
        );
        boxMiss.appendChild(txtMiss);
        var actsMiss = el('div', 'bboe-state-actions');
        var btnAbrir = el('button', 'bboe-btn-primary', 'Ver sus artículos');
        btnAbrir.type = 'button';
        btnAbrir.addEventListener('click', function () {
          entrarEnNorma(topNorm);
        });
        actsMiss.appendChild(btnAbrir);
        boxMiss.appendChild(actsMiss);
        ui.body.appendChild(boxMiss);
        anunciar('No se encontró el ' + etqDir.toLowerCase() + ' en ' + nombreNorma(topNorm));
        return;
      }

      // Número sin «art.» que no resultó ser un artículo («1978 Constitución»): búsqueda de normas
      var porTexto = buscarNormas(state.normasIndice, query);
      if (porTexto.length < ds.normasMatch.length) porTexto = ds.normasMatch;
      if (!porTexto.length) {
        renderVacioGlobal(query);
        return;
      }
      renderListaNormasBusqueda(porTexto);
      return;
    }

    // Búsqueda solo de normas
    var normas = buscarNormas(state.normasIndice, query);
    if (!normas.length) {
      renderVacioGlobal(query);
      return;
    }
    renderListaNormasBusqueda(normas);
  }

  function resumenCoincidencias(normas) {
    var vigentesCount = 0;
    for (var v = 0; v < normas.length; v++) {
      if (normas[v].vigente) vigentesCount++;
    }
    var inactivasCount = normas.length - vigentesCount;
    var resumen = formatNumeroEs(normas.length) + (normas.length === 1 ? ' coincidencia' : ' coincidencias');
    if (inactivasCount > 0 && vigentesCount === 0) {
      resumen += ' · no vigentes';
    } else if (inactivasCount > 0) {
      resumen += ' · ' + formatNumeroEs(inactivasCount) + ' no vigente' + (inactivasCount === 1 ? '' : 's');
    }
    return resumen;
  }

  function renderListaNormasBusqueda(normas) {
    var resumen = resumenCoincidencias(normas);

    var sec = el('div', 'bboe-section');
    sec.appendChild(etiquetaSeccion('Normas', resumen));
    sec.appendChild(crearListaNormas(normas, 'bboeOptNorm_', 'Normas coincidentes'));
    ui.body.appendChild(sec);
    anunciar(resumen);
  }

  function renderVacioGlobal(query) {
    var box = el('div', 'bboe-state');
    box.appendChild(el('p', 'bboe-state-title', 'Sin resultados para «' + query + '»'));
    box.appendChild(
      el(
        'p',
        'bboe-state-text',
        'Prueba con el número y año (Ley 39/2015), una sigla (CE, LEC, ET), el nombre usual (Código Civil) o un identificador BOE-A.'
      )
    );
    var actions = el('div', 'bboe-state-actions');
    var btnLimpiar = el('button', 'bboe-btn-secondary', 'Borrar el texto');
    btnLimpiar.type = 'button';
    btnLimpiar.addEventListener('click', function () {
      ui.input.value = '';
      alCambiarConsulta('', true);
      darFoco(ui.input, false);
    });
    actions.appendChild(btnLimpiar);
    box.appendChild(actions);
    ui.body.appendChild(box);
    anunciar('Sin resultados para ' + query);
  }

  function textoCuentaArticulos(lista) {
    var vigCount = 0;
    var ambCount = 0;
    for (var c = 0; c < lista.length; c++) {
      if (lista[c].vigente) vigCount++;
      if (lista[c].vigente && lista[c].ambiguo) ambCount++;
    }
    var inacCount = lista.length - vigCount;
    var textoCuenta;
    if (vigCount === 0 && inacCount > 0) {
      textoCuenta =
        formatNumeroEs(inacCount) + (inacCount === 1 ? ' artículo no vigente' : ' artículos no vigentes');
    } else {
      textoCuenta =
        formatNumeroEs(vigCount) +
        (vigCount === 1 ? ' vigente' : ' vigentes') +
        (inacCount > 0 ? ' · ' + formatNumeroEs(inacCount) + ' no vigente' + (inacCount === 1 ? '' : 's') : '');
    }
    if (ambCount > 0) {
      textoCuenta += ' · ' + formatNumeroEs(ambCount) + ' con número repetido';
    }
    return textoCuenta;
  }

  /* Normas largas: saltos por tramos (primer nivel y, si hace falta, segundo) y
   * la lista del tramo elegido. «Anterior / Siguiente» recorren los tramos. */
  function renderArticulosPorTramos(norma, nav, nombre) {
    var idx = buscarHoja(nav, state.navHoja);
    var preferido = -1;
    if (state.saltarAActual) {
      state.saltarAActual = false;
      var claveActual = state.actualArticulo && nav.hojaDe[state.actualArticulo.id];
      var iActual = claveActual ? buscarHoja(nav, claveActual) : -1;
      if (iActual !== -1) {
        idx = iActual;
        var its = nav.hojas[iActual].items;
        for (var s = 0; s < its.length; s++) {
          if (its[s].id === state.actualArticulo.id) preferido = s;
        }
      }
    }
    if (idx === -1) idx = 0;
    var hoja = nav.hojas[idx];
    state.navHoja = hoja.clave;
    state.navGrupo = hoja.grupo;
    var grupoActual = null;
    for (var g = 0; g < nav.grupos.length; g++) {
      if (nav.grupos[g].clave === hoja.grupo) grupoActual = nav.grupos[g];
    }

    var saltos = el('div', 'bboe-jump');
    saltos.setAttribute('role', 'group');
    saltos.setAttribute('aria-label', 'Ir a un tramo de ' + nombre);
    var fila1 = el('div', 'bboe-chips');
    nav.grupos.forEach(function (gr) {
      var actual = gr.clave === hoja.grupo;
      var chip = crearChip('bboeTramo_' + gr.clave, gr.etiqueta, gr.cuenta != null ? gr.cuenta : null, actual);
      if (gr.cuenta != null) chip.classList.add('is-wide');
      chip.setAttribute('aria-label', gr.titulo + (gr.cuenta != null ? ', ' + formatNumeroEs(gr.cuenta) : ''));
      chip.addEventListener('click', function () {
        irAGrupo(gr.clave);
      });
      fila1.appendChild(chip);
    });
    saltos.appendChild(fila1);
    if (grupoActual && grupoActual.hojas.length > 1) {
      var fila2 = el('div', 'bboe-chips is-sub');
      fila2.setAttribute('aria-label', grupoActual.titulo);
      grupoActual.hojas.forEach(function (h) {
        var actualH = h.clave === hoja.clave;
        var chipH = crearChip('bboeHoja_' + h.clave, h.etiqueta, grupoActual.clave === 'd' ? h.items.length : null, actualH);
        if (grupoActual.clave === 'd') chipH.classList.add('is-wide');
        chipH.setAttribute('aria-label', h.titulo);
        chipH.addEventListener('click', function () {
          irAHoja(h.clave, true);
        });
        fila2.appendChild(chipH);
      });
      saltos.appendChild(fila2);
    }
    ui.nav.appendChild(saltos);
    ui.nav.hidden = false;

    var textoCuenta = textoCuentaArticulos(hoja.items);
    var sec = el('div', 'bboe-section');
    sec.appendChild(etiquetaSeccion(hoja.titulo, textoCuenta));
    sec.appendChild(listaArticulos(norma, hoja.items, 'bboeOptArt_' + hoja.clave + '_', hoja.titulo + ' de ' + nombre, 0, hoja.items.length));
    ui.body.appendChild(sec);

    // Pie: tramo anterior y siguiente, con su rótulo como nombre accesible
    var ant = idx > 0 ? nav.hojas[idx - 1] : null;
    var sig = idx < nav.hojas.length - 1 ? nav.hojas[idx + 1] : null;
    ui.pager.setAttribute('data-modo', 'tramos');
    ui.prevBtn.disabled = !ant;
    ui.nextBtn.disabled = !sig;
    ui.prevBtn.textContent = '← ' + (ant ? ant.etiqueta : 'Anterior');
    ui.nextBtn.textContent = (sig ? sig.etiqueta : 'Siguiente') + ' →';
    ui.prevBtn.setAttribute('aria-label', ant ? 'Tramo anterior: ' + ant.titulo : 'Sin tramo anterior');
    ui.nextBtn.setAttribute('aria-label', sig ? 'Tramo siguiente: ' + sig.titulo : 'Sin tramo siguiente');
    ui.posSpan.textContent = '';
    ui.posSpan.hidden = true;
    ui.pager.hidden = false;

    if (preferido >= 0) state.activoPreferido = preferido;
    anunciar(hoja.titulo + ' de ' + nombre + ': ' + textoCuenta + '.');
  }

  function renderVistaArticulos() {
    var norma = state.normaFijada;
    if (!norma) return;
    var nombre = nombreNorma(norma);

    if (state.articulosEstado === 'loading') {
      renderEstadoCarga('Cargando artículos…');
      return;
    }

    if (state.articulosEstado === 'error') {
      renderEstadoError(
        'No se han podido cargar los artículos',
        state.articulosError || 'Comprueba la conexión e inténtalo de nuevo.',
        function () {
          state.articulosEstado = 'loading';
          state.articulosError = '';
          var seq = ++state.normSeq;
          renderizar();
          darFoco(ui.input, false);
          cargarArticulos(norma.id, true).then(
            function () {
              if (!state.montado || seq !== state.normSeq || state.paso !== 'articulos') return;
              state.articulosEstado = 'ready';
              renderizar();
            },
            function () {
              if (!state.montado || seq !== state.normSeq || state.paso !== 'articulos') return;
              state.articulosEstado = 'error';
              renderizar();
            }
          );
        }
      );
      anunciar('No se han podido cargar los artículos de ' + nombre);
      return;
    }

    var todos = state.articulosCache[norma.id] || [];
    var query = state.query.trim();
    var filtrados = query ? filtrarArticulosEnNorma(todos, query) : todos;

    if (!todos.length) {
      var boxSin = el('div', 'bboe-state');
      boxSin.appendChild(el('p', 'bboe-state-title', 'Esta norma no tiene artículos indexados'));
      boxSin.appendChild(
        el('p', 'bboe-state-text', 'Usa «Cambiar norma» para consultar otro texto del BOE.')
      );
      ui.body.appendChild(boxSin);
      anunciar('Esta norma no tiene artículos indexados');
      return;
    }

    // Sin filtro escrito, las normas largas se recorren por tramos
    if (!query) {
      var nav = tramosDe(norma);
      if (nav && nav.conTramos) {
        renderArticulosPorTramos(norma, nav, nombre);
        return;
      }
    }

    if (!filtrados.length) {
      var boxVacio = el('div', 'bboe-state');
      boxVacio.appendChild(
        el('p', 'bboe-state-title', 'Ningún artículo coincide con «' + query + '»')
      );
      boxVacio.appendChild(
        el(
          'p',
          'bboe-state-text',
          'Prueba con otro número, una palabra de la rúbrica o busca en todas las normas.'
        )
      );
      var actsVacio = el('div', 'bboe-state-actions');
      var btnGlobal = el('button', 'bboe-btn-primary', 'Buscar «' + query + '» en todas las normas');
      btnGlobal.type = 'button';
      btnGlobal.addEventListener('click', function () {
        volverANormas(query);
      });
      var btnLimpiar = el('button', 'bboe-btn-secondary', 'Ver todos sus artículos');
      btnLimpiar.type = 'button';
      btnLimpiar.addEventListener('click', function () {
        ui.input.value = '';
        alCambiarConsulta('', true);
        darFoco(ui.input, false);
      });
      actsVacio.appendChild(btnGlobal);
      actsVacio.appendChild(btnLimpiar);
      boxVacio.appendChild(actsVacio);
      ui.body.appendChild(boxVacio);
      anunciar('Sin coincidencias en ' + nombre);
      return;
    }

    // Al entrar desde el atajo, se abre la página del artículo en consulta
    if (state.saltarAActual) {
      state.saltarAActual = false;
      for (var s = 0; s < filtrados.length; s++) {
        if (filtrados[s].id === state.actualArticulo.id) {
          state.pagina = Math.floor(s / PAGE_SIZE_ARTICULOS);
          state.activoPreferido = s - state.pagina * PAGE_SIZE_ARTICULOS;
          break;
        }
      }
    }

    var rango = actualizarPaginacion(filtrados.length, PAGE_SIZE_ARTICULOS);
    var textoCuenta = textoCuentaArticulos(filtrados);

    var sec = el('div', 'bboe-section');
    sec.appendChild(etiquetaSeccion(query ? 'Coincidencias' : 'Artículos y disposiciones', textoCuenta));

    sec.appendChild(listaArticulos(norma, filtrados, 'bboeOptArt_', 'Artículos de ' + nombre, rango.inicio, rango.fin));
    ui.body.appendChild(sec);
    anunciar(textoCuenta + (ui.pager.hidden ? '' : ', ' + ui.posSpan.textContent));
  }

  function renderizar() {
    if (!ui || !state.montado) return;
    var focoPrevio = focoActual();
    // Todo lo que se rehace vive en el panel o en los atajos junto al campo
    var focoEnCuerpo = focoPrevio && focoPrevio !== ui.input && focoPrevio !== ui.root &&
      (contiene(ui.panel, focoPrevio) || contiene(ui.quick, focoPrevio));
    var idFoco = focoEnCuerpo ? focoPrevio.id : '';
    var activoPrevio = state.activeIndex >= 0 && state.actionItems[state.activeIndex]
      ? state.actionItems[state.activeIndex].id
      : '';

    state.actionItems = [];
    state.activeIndex = -1;
    var preferido = state.activoPreferido;
    state.activoPreferido = -1;
    ui.input.removeAttribute('aria-activedescendant');
    ui.pager.hidden = true;
    ui.pager.removeAttribute('data-modo');
    ui.posSpan.hidden = false;
    ui.nav.replaceChildren();
    ui.nav.hidden = true;
    ui.clearBtn.hidden = !state.query;

    prepararCampo();
    renderAtajo();
    ui.body.replaceChildren();
    ui.panel.hidden = !state.abierto;
    if (ui.host) ui.host.hidden = !state.abierto;
    ui.input.setAttribute('aria-expanded', state.abierto ? 'true' : 'false');

    var vista;
    if (!state.abierto) {
      vista = 'plegado';
    } else if (state.paso === 'articulos') {
      vista = 'articulos';
      renderVistaArticulos();
      preferido = state.activoPreferido;
    } else if (!state.query.trim()) {
      vista = 'normas';
      renderVistaCatalogo();
    } else if (state.normasEstado === 'loading' || state.normasEstado === 'idle') {
      vista = 'busqueda';
      renderEstadoCarga('Cargando catálogo de normas…');
    } else if (state.normasEstado === 'error') {
      vista = 'busqueda';
      renderErrorCatalogo();
    } else {
      vista = 'busqueda';
      renderVistaGlobalBusqueda();
    }
    [ui.root, ui.panel].forEach(function (n) {
      n.setAttribute('data-vista', vista);
      n.setAttribute('data-paso', state.paso);
    });
    if (state.abierto) renderBarra(vista);
    // Pie: sin paginador ni teclado útil (pantallas táctiles), no ocupa sitio
    ui.foot.setAttribute('data-pager', ui.pager.hidden ? 'no' : 'si');

    if (state.actionItems.length && (state.query.trim() || state.paso === 'articulos')) {
      var restaurar = -1;
      if (activoPrevio && state.silencio) {
        for (var k = 0; k < state.actionItems.length; k++) {
          if (state.actionItems[k].id === activoPrevio) restaurar = k;
        }
      }
      if (restaurar >= 0) actualizarElementoActivo(restaurar, false);
      else actualizarElementoActivo(preferido >= 0 ? preferido : 0, preferido >= 0 ? 'centro' : false);
    }
    // Si el foco estaba en un elemento que ya no existe (o se ocultó), se recupera
    // el mismo por su id; si no, el campo (o, con el dedo, el título de la vista)
    if (focoEnCuerpo && (!focoPrevio.isConnected || focoPrevio.closest('[hidden]'))) {
      var mismo = idFoco ? ui.doc.getElementById(idFoco) : null;
      if (mismo && dentro(mismo) && !mismo.closest('[hidden]')) darFoco(mismo, false);
      else if (state.abierto) enfocarTrasNavegar(false);
      else if (!state.origen) darFoco(ui.input, false);
    }
    actualizarAyudaTeclado();
    emitirEstado(vista);
  }

  /* CustomEvent 'buscador:estado' en el contenedor cuando cambia el despliegue */
  function emitirEstado(vista) {
    var clave = (state.abierto ? '1' : '0') + vista;
    if (clave === state.estadoEmitido) return;
    state.estadoEmitido = clave;
    var cont = ui.contenedor;
    if (!cont || typeof cont.dispatchEvent !== 'function') return;
    var detalle = { abierto: Boolean(state.abierto), vista: vista };
    var ev = null;
    try {
      ev = new global.CustomEvent('buscador:estado', { bubbles: true, detail: detalle });
    } catch (e) {
      try {
        ev = ui.doc.createEvent('CustomEvent');
        ev.initCustomEvent('buscador:estado', true, false, detalle);
      } catch (e2) {
        ev = null;
      }
    }
    if (ev) cont.dispatchEvent(ev);
  }

  /* ------------------------------------------------------------------ *
   * API pública
   *   window.BuscadorBOE.montar({ contenedor, panel, norma, articulo, seleccionar })
   *   window.BuscadorBOE.actualizar(norma, articulo)
   *   window.BuscadorBOE.enfocar()
   *   window.BuscadorBOE.cerrar()
   *   window.BuscadorBOE.explorarNormas()
   *   window.BuscadorBOE.explorarArticulos()
   * ------------------------------------------------------------------ */

  function montar(opciones) {
    var opts = opciones && typeof opciones === 'object' ? opciones : {};
    var contenedor = opts.contenedor;
    if (typeof contenedor === 'string') contenedor = document.getElementById(contenedor);
    if (!contenedor || typeof contenedor.appendChild !== 'function') {
      throw new Error('BuscadorBOE.montar: falta el contenedor del buscador.');
    }
    // Panel externo a todo el ancho (#panelBusqueda). Sin él, opciones bajo el campo.
    var panel = opts.panel;
    if (typeof panel === 'string') panel = document.getElementById(panel);
    if (!panel || typeof panel.appendChild !== 'function' || panel === contenedor || contiene(contenedor, panel)) panel = null;

    state.montado = false;
    state.abierto = false;
    state.actualNorma = opts.norma || null;
    state.actualArticulo = opts.articulo || null;
    state.seleccionar = typeof opts.seleccionar === 'function' ? opts.seleccionar : null;
    // 'auto' (por defecto): «Explorar normas» bajo el campo solo sin consulta;
    // true: también «Cambiar norma» y «Otro artículo de…»; false: ningún atajo
    state.atajosInternos = opts.atajosInternos === true ? 'todos' : opts.atajosInternos === false ? 'ninguno' : 'auto';
    state.origen = null;
    state.estadoEmitido = '';
    reiniciarBusqueda();

    construir(contenedor, panel);
    state.montado = true;
    sincronizarFuenteDatos();
    renderizar();
    return global.BuscadorBOE;
  }

  /* Sincroniza la norma y el artículo en consulta (fin de carga, historial) sin
   * tocar el foco, lo escrito, el paso ni la página de resultados. */
  function actualizar(norma, articulo) {
    state.actualNorma = norma || null;
    state.actualArticulo = articulo || null;
    if (!ui || !state.montado) return;
    state.silencio = true;
    try {
      renderizar();
    } finally {
      state.silencio = false;
    }
  }

  /* Activa el campo y despliega las opciones sin desplazar la página. Si viene de
   * un clic en un enlace exterior («Buscar otro artículo»), ese mismo clic al
   * subir al documento no debe replegar lo que se acaba de desplegar; el aviso se
   * limpia en una macrotarea porque entre oyentes del mismo evento corren microtareas. */
  function enfocarApi() {
    if (!ui || !state.montado) return;
    state.abierto = true;
    state.ignorarClicDoc = true;
    if (state.ignorarClicTimer) clearTimeout(state.ignorarClicTimer);
    state.ignorarClicTimer = setTimeout(function () {
      state.ignorarClicTimer = null;
      state.ignorarClicDoc = false;
    }, 0);
    asegurarCatalogo();
    renderizar();
    darFoco(ui.input, false);
  }

  /* Repliega sin desmontar ni borrar nada; el foco solo se mueve si estaba en
   * una opción que desaparece. Con { descartar: true, foco }, cancela la navegación
   * en curso (como «Volver al resultado») y devuelve el foco al control indicado. */
  function cerrarApi(opciones) {
    if (!ui || !state.montado || !state.abierto) return;
    var opts = opciones && typeof opciones === 'object' ? opciones : null;
    if (opts && opts.descartar) {
      volverAlResultado(opts.foco);
      return;
    }
    var foco = focoActual();
    var enPanel = foco && contiene(ui.panel, foco);
    state.abierto = false;
    limpiarDebounce();
    renderizar();
    if (enPanel) darFoco(ui.input, false);
  }

  /* El clic exterior que llama a la API sube después al documento: no debe
   * replegar lo que se acaba de abrir. Se recuerda el botón de origen para
   * devolverle el foco al salir. */
  function prepararAperturaExterior(origen) {
    state.abierto = true;
    state.ignorarClicDoc = true;
    if (state.ignorarClicTimer) clearTimeout(state.ignorarClicTimer);
    state.ignorarClicTimer = setTimeout(function () {
      state.ignorarClicTimer = null;
      state.ignorarClicDoc = false;
    }, 0);
    var activo = origen && origen.nodeType === 1 && !dentro(origen) ? origen : focoActual();
    if (activo && activo !== ui.doc.body && !dentro(activo)) state.origen = activo;
  }

  /* «Cambiar norma» exterior: el catálogo dentro del componente, sin escribir.
   * Si ya estaba a la vista (vista general o una categoría), solo lo acerca. */
  function explorarNormasApi(origenExterior) {
    if (!ui || !state.montado) return;
    var yaEnCatalogo = state.abierto && state.paso === 'global' && !state.query.trim() && state.explorando;
    prepararAperturaExterior(origenExterior);
    if (yaEnCatalogo) {
      renderizar();
    } else {
      var origen = state.origen;
      reiniciarBusqueda();
      state.origen = origen;
      abrirCatalogo();
    }
    llevarAVista();
    enfocarTrasNavegar(true);
  }

  /* «Cambiar artículo» exterior: los artículos de la norma en consulta, con el
   * tramo del artículo actual a la vista y marcado. Sin norma, el catálogo. */
  function explorarArticulosApi(origenExterior) {
    if (!ui || !state.montado) return;
    var n = state.actualNorma;
    if (!n || n.vigente !== true) {
      explorarNormasApi(origenExterior);
      return;
    }
    prepararAperturaExterior(origenExterior);
    var origen = state.origen;
    reiniciarBusqueda();
    state.origen = origen;
    asegurarCatalogo();
    entrarEnNorma(entradaDe(n));
    state.enfocarActual = state.articulosEstado === 'loading';
    state.previo = { query: '', pagina: 0, catalogo: true };
    var cur = enfocarArticuloActual();
    llevarAVista(cur && !esListaConScroll() ? cur : null);
  }

  /* Con los artículos ya en caché, el foco va al artículo en consulta (si no,
   * al nombre de la norma; al llegar la lista, se marca el actual igualmente). */
  function enfocarArticuloActual() {
    var cur = ui.body.querySelector('.bboe-option-art.is-current');
    if (cur && habilitado(cur)) {
      darFoco(cur, false);
      asegurarVisible(cur, 'centro');
      return cur;
    }
    enfocarTrasNavegar(true);
    return null;
  }

  /* Escritorio: la lista tiene altura máxima y scroll propio (no hace falta mover la página) */
  function esListaConScroll() {
    return ui.body.scrollHeight > ui.body.clientHeight + 1;
  }

  global.BuscadorBOE = {
    montar: montar,
    actualizar: actualizar,
    enfocar: enfocarApi,
    cerrar: cerrarApi,
    explorarNormas: explorarNormasApi,
    explorarArticulos: explorarArticulosApi,
    _motor: {
      quitarTildes: quitarTildes,
      normalizarTexto: normalizarTexto,
      normalizarNumeroArticulo: normalizarNumeroArticulo,
      clasificarRango: clasificarRango,
      analizarConsulta: analizarConsulta,
      indexarNormas: indexarNormas,
      buscarNormas: buscarNormas,
      buscarNormasDetalle: buscarNormasDetalle,
      elegirCandidatosDirectos: elegirCandidatosDirectos,
      nombreNorma: nombreNorma,
      presentacionNorma: presentacionNorma,
      etiquetaArticulo: etiquetaArticulo,
      ejemplosReposo: ejemplosReposo,
      indexarArticulos: indexarArticulos,
      buscarArticulosDirectos: buscarArticulosDirectos,
      filtrarArticulosEnNorma: filtrarArticulosEnNorma,
      limpiarRubricaArticulo: limpiarRubricaArticulo,
      formatearCorte: formatearCorte,
      agruparCategorias: agruparCategorias,
      listaCategorias: listaCategorias,
      construirTramos: construirTramos,
      NORMAS_HABITUALES: NORMAS_HABITUALES
    }
  };
})(typeof window !== 'undefined' ? window : globalThis);
