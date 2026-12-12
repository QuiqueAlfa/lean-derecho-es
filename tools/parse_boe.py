#!/usr/bin/env python3
"""Parser del XML consolidado del BOE y extractor de citas en dos capas.

Produce ``src-data/parsed_corpus.json`` con:

- Estado y particion estructural de cada norma.
- Capa A: relaciones oficiales de ``data/analisis/referencias``, extraidas en
  la misma pasada XML que los bloques estructurales.
- Capa B: citas extraidas del texto normativo vigente, excluyendo por
  estructura XML ``<blockquote>`` y notas editoriales, y separando contextos
  entrecomillados, disposiciones modificativas, anaforas y homonimos.
- Duplicados de designacion entre bloques activos, separando preceptos
  (``duplicates``, verificados por Lean) de cabeceras jerarquicas
  (``heading_duplicates``).

Solo biblioteca estandar de Python. Determinista: normas ordenadas por
``boe_id`` y ``law_id`` denso 0..N-1.
"""

from __future__ import annotations

import argparse
import gzip
import json
import os
import re
import sys
import xml.etree.ElementTree as ET

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from codec import (  # noqa: E402
    MAX_SUB,
    SUFFIX_WORDS,
    designation_from_title,
    desig_to_dict,
    encode_desig,
    letter_index,
    normalize_suffix,
    pack_block,
    parse_cardinal,
    parse_ordinal,
    strip_accents,
    valid_desig_fields,
)

NOTE_CLASSES = {"nota_pie", "nota_pie_2", "nota_inicial", "textoCompleto"}
EXCLUDED_TIPOS = {"firma", "nota_inicial"}
STRUCTURAL_TIPOS = {"precepto", "encabezado", "cabecera", "preambulo", "parte_dispositiva"}

# Cabeceras jerarquicas que se repiten legitimamente bajo distintos Titulos/Libros.
HEADING_KINDS = {8, 9, 10, 11, 12}

MAX_RANGE_EXPANSION = 50

DISP_HEADING_RE = re.compile(
    r"^disposiciones\s+(adicionales|transitorias|derogatorias|finales)$"
)
DISP_HEADING_KIND = {
    "adicionales": "addDisp",
    "transitorias": "transDisp",
    "derogatorias": "repDisp",
    "finales": "finalDisp",
}
LONE_ORDINAL_RE = re.compile(r"^[a-záéíóúüñ\s]+$")

_SUFFIX_ALT = "|".join(
    re.escape(word) for word in sorted(SUFFIX_WORDS, key=len, reverse=True)
)

ARTICLE_RE = re.compile(r"\b(art[íi]culos?|arts?\.?)\s+", re.IGNORECASE)
RELATIVE_ARTICLE_RE = re.compile(r"^(anterior|siguiente)\b", re.IGNORECASE)

NUMBER_TOKEN_RE = re.compile(
    r"(?P<dotted>\d{1,3}(?:\.\d{3})+)(?!\d)"
    r"|(?P<plain>\d+)",
    re.IGNORECASE,
)
SUFFIX_AFTER_NUM_RE = re.compile(
    rf"^(?:\s+|\.)(?P<suffix>{_SUFFIX_ALT})(?![a-záéíóúüñ])",
    re.IGNORECASE,
)
# Subletra o subnumero estructural tras sufijo (p. ej. "588 ter a", "846 bis a)", "504 bis 2").
BLOCK_SUB_AFTER_SUFFIX_RE = re.compile(
    r"^\s+(?:(?P<letter>[a-zñ])(?![a-záéíóúüñ])(?=\s*(?:[.,;:)\]»”]|$))"
    r"|(?P<sub>\d{1,3})(?![\da-záéíóúüñ]))",
)
# Apartado con punto tras articulo o sufijo (p. ej. "14.2", "14.1.a)", "47 bis. 1. a)").
DOT_SUB_RE = re.compile(r"^\.(?P<sp>\s*)(?P<sub>\d{1,2})(?!\d)")
DOT_SUB_LETTER_RE = re.compile(
    r"^(?:\.(?P<letter1>[a-zñ])(?:\)|(?![a-záéíóúüñ]))"
    r"|(?:\.\s+|\s+)(?P<letter2>[a-zñ])\))"
)
DOT_LETTER_ONLY_RE = re.compile(
    r"^\.(?:(?P<letter1>[a-zñ])(?:\)|(?![a-záéíóúüñ]))|\s+(?P<letter2>[a-zñ])\))"
)
# Contexto de continuacion tras punto+espacio (sensible a mayusculas para no cruzar a un nuevo item de lista).
DOT_CONT_AFTER_RE = re.compile(r"^\s*(?:de\b|del\b|en\b|,|;|y\b|e\b|o\b|u\b|$)")
# Apartado o letra tras coma (p. ej. "artículo 14, apartado 2, letra b)").
COMMA_SUB_RE = re.compile(
    r"^\s*,?\s*(?:apartado|apdo\.?|n[uú]mero|n[uú]m\.?)\s+(?P<sub>\d{1,3})"
    r"(?:\s*(?:,?\s*letra\s+|\.)(?P<letter>[a-zñ])\)?)?",
    re.IGNORECASE,
)
COMMA_LETTER_RE = re.compile(
    r"^\s*,?\s*letra\s+(?P<letter>[a-zñ])\)?(?![a-záéíóúüñ])",
    re.IGNORECASE,
)

# Prefijos de apartado/letra antes del articulo ("letra b) del apartado 2 del artículo 14").
PREFIX_LETTER_SUB_RE = re.compile(
    r"\bletra\s+(?P<letter>[a-zñ])\)?\s*"
    r"(?:(?:,?\s*del|\s+de\s+el)?\s*(?:apartado|apdo\.?|n[uú]mero|n[uú]m\.?)\s+(?P<sub>\d{1,3})\s*)?"
    r",?\s*(?:del|de\s+el|de\s+los|de\s+las)\s*$",
    re.IGNORECASE,
)
PREFIX_SUB_LETTER_RE = re.compile(
    r"\b(?:apartado|apdo\.?|n[uú]mero|n[uú]m\.?)\s+(?P<sub>\d{1,3})"
    r"(?:\s*(?:,?\s*letra\s+|\.)(?P<letter>[a-zñ])\)?)?"
    r"\s*,?\s*(?:del|de\s+el|de\s+los|de\s+las)\s*$",
    re.IGNORECASE,
)

LIST_SEPARATOR_RE = re.compile(
    r"^\s*(?P<sep>,|y|e|o|–|—|-|\ba\b|\bal\b|\bhasta(?:\s+el)?\b)\s+",
    re.IGNORECASE,
)
RANGE_SEPARATORS = {"a", "al", "hasta", "hasta el", "-", "–", "—"}

# Unidades o fechas que impiden interpretar "10 a 15 días" o "10 a 1 de enero" como rango.
NON_RANGE_FOLLOW_RE = re.compile(
    r"^\s*(?:d[ií]as?|mes(?:es)?|a[ñn]os?|horas?|minutos?|segundos?|semanas?"
    r"|euros?|pesetas?|%|por\s+ciento|metros?|kil[oó]metros?|gramos?|kilogramos?|litros?"
    r"|personas?|trabajadores?|miembros?|veces|puntos?|grados?"
    r"|de\s+(?:enero|febrero|marzo|abril|mayo|junio|julio|agosto|septiembre"
    r"|setiembre|octubre|noviembre|diciembre))\b",
    re.IGNORECASE,
)

WORD_ARTICLE_STOP_RE = re.compile(
    r"^(?:de|del|en|por|para|con|que|se|y|e|o|u|a|al|el|la|los|las|un|una|su|sus"
    r"|este|esta|estos|estas|dicho|dicha|citado|citada|anterior|siguiente|modific\w*)$",
    re.IGNORECASE,
)

DISPOSITION_RE = re.compile(
    r"\bdisposici[oó]n\s+(adicional|transitoria|derogatoria|final)\b",
    re.IGNORECASE,
)
DISP_TAIL_CUT_RE = re.compile(
    r"[;,]"
    r"|(?<!\d)\.(?!\s*[ªº])"
    r"|\.(?=\s+(?![ªº])|$)"
    r"|\b(?:de|del|en|por|para|con|que|se|y|e|o|u|a|al|el|la|los|las)\b",
    re.IGNORECASE,
)
DISP_KIND_NAME = {
    "adicional": "addDisp",
    "transitoria": "transDisp",
    "derogatoria": "repDisp",
    "final": "finalDisp",
}

STATUTE_RE = re.compile(
    r"\b(ley\s+org[áa]nica|ley|real\s+decreto\s+legislativo|real\s+decreto-ley"
    r"|real\s+decreto\s+ley|real\s+decreto)\s+(\d{1,4})\s*/\s*(\d{4})",
    re.IGNORECASE,
)
STATUTE_KIND = {
    "ley organica": "ley organica",
    "ley": "ley",
    "real decreto legislativo": "real decreto legislativo",
    "real decreto-ley": "real decreto-ley",
    "real decreto ley": "real decreto-ley",
    "real decreto": "real decreto",
}

# Marcadores autonomicos o forales ligados a la mencion de una norma.
AUTONOMIC_PREFIX_RE = re.compile(
    r"\b(?:ley\s+foral|ley\s+autonomica|decreto\s+foral"
    r"|ley\s+del\s+(?:pais\s+vasco|parlamento\s+de\s+\w+|principado\s+de\s+asturias))\b",
    re.IGNORECASE,
)
_AUTONOMIC_ENTITIES = (
    r"comunidad(?:es)?\s+autonoma(?:s)?|comunidad\s+foral"
    r"|parlamento\s+(?:de\s+cataluna|vasco|de\s+galicia|de\s+andalucia|de\s+navarra"
    r"|de\s+canarias|de\s+cantabria|de\s+la\s+rioja|de\s+las\s+illes\s+balears"
    r"|de\s+las\s+islas\s+baleares)"
    r"|cortes\s+(?:de\s+aragon|de\s+castilla|valencianas)|corts\s+valencianes"
    r"|asamblea\s+(?:de\s+madrid|de\s+extremadura|regional\s+de\s+murcia)"
    r"|junta\s+general\s+del\s+principado|generalitat(?:\s+de\s+catalunya|\s+valenciana)?"
    r"|xunta\s+de\s+galicia|gobierno\s+vasco|pais\s+vasco|estatuto\s+de\s+autonomia"
    r"|andalucia|aragon|asturias|canarias|cantabria|castilla(?:-|\s+)la\s+mancha"
    r"|castilla\s+y\s+leon|cataluna|catalunya|extremadura|galicia|illes\s+balears"
    r"|islas\s+baleares|la\s+rioja|comunidad\s+de\s+madrid|region\s+de\s+murcia"
    r"|navarra|comunitat\s+valenciana|comunidad\s+valenciana"
)
AUTONOMIC_AFTER_STATUTE_RE = re.compile(
    r"^(?:\s*,\s*de\s+\d{1,2}\s+de\s+[a-z]+)?"
    r"\s*,?\s*(?:de\s+la|del|de\s+el|de\s+las|de)\s+"
    rf"(?:{_AUTONOMIC_ENTITIES})\b",
    re.IGNORECASE,
)

# Nombres canonicos que aparecen sin numero ni fecha. Se resuelven solo si
# apuntan a una unica norma del corpus; si hay homonimos se marca ambiguo.
CANONICAL_LAWS = {
    "constitucion espanola": ("BOE-A-1978-31229",),
    "la constitucion": ("BOE-A-1978-31229",),
    "codigo civil": ("BOE-A-1889-4763",),
    "codigo penal": ("BOE-A-1995-25444",),
    "ley de enjuiciamiento civil": ("BOE-A-2000-323",),
    "ley de enjuiciamiento criminal": ("BOE-A-1882-6036",),
    "ley general tributaria": ("BOE-A-2003-23186",),
    "ley organica del poder judicial": ("BOE-A-1985-12666",),
    "ley del poder judicial": ("BOE-A-1985-12666",),
    "ley reguladora de las bases del regimen local": ("BOE-A-1985-5392",),
    "ley de bases del regimen local": ("BOE-A-1985-5392",),
    "ley de contratos del sector publico": ("BOE-A-2017-12902",),
    "ley organica de proteccion de datos": ("BOE-A-2018-16673",),
    "ley de proteccion de datos": ("BOE-A-2018-16673",),
    "ley organica del regimen electoral general": ("BOE-A-1985-11672",),
    "ley del regimen electoral general": ("BOE-A-1985-11672",),
    "ley reguladora de la jurisdiccion social": ("BOE-A-2011-15936",),
    "ley reguladora de la jurisdiccion contencioso-administrativa": ("BOE-A-1998-16718",),
    "ley del gobierno": ("BOE-A-1997-25336",),
    "ley de transparencia": ("BOE-A-2013-12887",),
    "ley de sociedades de capital": ("BOE-A-2010-10544",),
    "ley del procedimiento administrativo comun de las administraciones publicas": (
        "BOE-A-2015-10565",
    ),
    "ley de regimen juridico del sector publico": ("BOE-A-2015-10566",),
    "estatuto de los trabajadores": ("BOE-A-1995-7730", "BOE-A-2015-11430"),
    "ley general de la seguridad social": ("BOE-A-1994-14960", "BOE-A-2015-11724"),
}
CANONICAL_PATTERNS = sorted(
    (
        (re.compile(r"\b" + re.escape(name) + r"\b"), ids)
        for name, ids in CANONICAL_LAWS.items()
    ),
    key=lambda item: len(item[0].pattern),
    reverse=True,
)
LEGAL_MENTION_RE = re.compile(
    r"\b(ley|codigo|estatuto|constitucion|real\s+decreto|directiva"
    r"|reglamento|tratado|convenio|concierto|orden)\b",
    re.IGNORECASE,
)
PRESENT_LAW_RE = re.compile(
    r"\b(?:de\s+|en\s+)?(?:la\s+|el\s+)?(?:presente|esta|este)\s+"
    r"(?:ley(?:\s+organica)?|norma|texto(?:\s+refundido)?|codigo|real\s+decreto)\b",
    re.IGNORECASE,
)
EU_MENTION_RE = re.compile(
    r"\b(union\s+europea|derecho\s+de\s+la\s+union|directiva|reglamento\s*\(ue\)"
    r"|reglamento\s*\(ce\)|tratado\s+de|convenio\s+de)\b",
    re.IGNORECASE,
)

# Anaforas post-cita ("de la citada ley", "de dicha norma", "de la misma", "del referido codigo").
_ANAPHORA_MOD = (
    r"citad[oa]|dich[oa]|mism[oa]|referid[oa]|mencionad[oa]|expresad[oa]"
    r"|indicad[oa]|aludid[oa]|susodich[oa]|antedich[oa]|precitad[oa]"
)
_ANAPHORA_NOUN = (
    r"ley(?:\s+organica)?|norma|texto(?:\s+refundido)?|codigo|reglamento|estatuto"
    r"|real\s+decreto(?:\s+legislativo|-ley|\s+ley)?|decreto(?:\s+legislativo|-ley)?"
    r"|orden|directiva|cuerpo\s+legal"
)
ANAPHORA_RE = re.compile(
    rf"\b(?:de\s+la|del|de\s+el|de)\s+(?:{_ANAPHORA_MOD})\s+(?:{_ANAPHORA_NOUN})\b"
    rf"|\b(?:de\s+(?:aquella|aquel|esa|ese))\s+(?:{_ANAPHORA_NOUN})\b"
    r"|\b(?:de\s+la\s+misma|del\s+mismo|de\s+la\s+citada|del\s+citado"
    r"|de\s+la\s+referida|del\s+referido|de\s+la\s+mencionada|del\s+mencionado)"
    r"(?=\s*(?:[.,;:)\]»”]|$|\b(?:y|e|o|en|para|por|con|que|se|cuando|si|salvo|mediante|a)\b))",
    re.IGNORECASE,
)
# Anafora inmediata anterior al articulo ("del referido artículo 60 bis").
PRE_ANAPHORA_RE = re.compile(
    rf"\b(?:{_ANAPHORA_MOD})\s+$",
    re.IGNORECASE,
)
# Posesivo inmediato anterior ("su artículo 510", remite a la norma citada antes en la oracion).
PRE_POSSESSIVE_RE = re.compile(r"\b(?:su|sus)\s+$", re.IGNORECASE)

# Indicadores de precepto o frase modificativa/derogatoria de otra norma.
MODIFYING_BLOCK_HEADER_RE = re.compile(
    r"(?:^|[.:\n—–-]\s*)modificacion\s+de(?:l\s+|\s+(?:la|las|los)\s+|\s+)"
    r"(?:ley(?:es)?|real\s+decreto(?:\s+legislativo|-ley|\s+ley)?|decreto(?:\s+legislativo|-ley|\s+ley)?"
    r"|codigo|texto\s+(?:refundido|articulado)|estatuto\b|reglamento|normativa|disposicion(?:es)?"
    r"|constitucion|orden\s+(?:ministerial|[a-z]{2,4}/\d))\b"
    r"|\bqueda\s+modificad[oa]\s+(?:como\s+sigue|en\s+los\s+(?:siguientes\s+)?terminos)"
    r"|\bse\s+modifica[n]?\s+(?:la|el)\s+(?:ley|real\s+decreto|codigo|texto\s+refundido|estatuto\b)"
    r"|\bdisposicion\s+derogatoria\b"
    r"|\bse\s+derogan?\s+las\s+siguientes\s+disposiciones\b",
    re.IGNORECASE,
)
MODIFYING_SENTENCE_RE = re.compile(
    r"\bcon\s+la\s+siguiente\s+redaccion\b"
    r"|\bqueda(?:n)?\s+redactad[oa]s?\b"
    r"|\bse\s+anade[n]?\s+(?:un\s+)?(?:nuev[oa]s?\s+)?(?:articulo|disposicion|apartado|parrafo|letra)\b"
    r"|\bse\s+introduce[n]?\s+(?:un\s+)?(?:nuev[oa]s?\s+)?(?:articulo|disposicion)\b"
    r"|\bse\s+suprime[n]?\s+(?:el\s+|los\s+|la\s+|las\s+)?(?:articulo|disposicion|apartado)\b"
    r"|\bse\s+da\s+nueva\s+redaccion\b"
    r"|\bpasa\s+a\s+tener\s+la\s+siguiente\s+redaccion\b"
    r"|\bse\s+modifica[n]?\s+(?:el\s+|los\s+|la\s+|las\s+)?(?:articulo|disposicion|apartado)s?\b"
    r"|\bse\s+deroga[n]?\b"
    r"|\bqueda(?:n)?\s+(?:sin\s+contenido|suprimid[oa]s?|derogad[oa]s?)\b",
    re.IGNORECASE,
)

# Abreviaturas juridicas cuyo punto no marca fin de oracion.
ABBREV_BEFORE_DOT = {
    "art",
    "arts",
    "num",
    "n",
    "ap",
    "apdo",
    "apart",
    "disp",
    "adic",
    "trans",
    "derog",
    "sec",
    "cap",
    "tit",
    "lib",
    "pag",
    "pags",
    "vid",
    "cfr",
    "ej",
    "etc",
    "ref",
    "rd",
    "rdl",
    "lo",
    "ss",
    "s",
}

# Verbos o conectores que cierran el sintagma nominal de la cita e inician otra clausula.
CLAUSE_BREAK_RE = re.compile(
    r"\b(?:establece[n]?|dispone[n]?|regula[n]?|determina[n]?|preve[n]?|senala[n]?"
    r"|indica[n]?|exige[n]?|permite[n]?|prohibe[n]?|impone[n]?|confiere[n]?|atribuye[n]?"
    r"|constituye[n]?|tiene[n]?|tienen|contiene[n]?|acordara[n]?|dicta[n]?"
    r"|sera[n]?|podra[n]?|debera[n]?|tendra[n]?|habra[n]?|resultara[n]?|correspondera[n]?"
    r"|al\s+amparo\s+de|de\s+conformidad\s+con|sin\s+perjuicio\s+de|con\s+arreglo\s+a"
    r"|excepto\s+en|salvo\s+en|salvo\s+lo|por\s+el\s+regulado|por\s+lo\s+regulado"
    r"|cuando\s+|siempre\s+que\s+|donde\s+|ante\s+(?:la|el|los|las)\b"
    r"|que\s+(?:tiene[n]?|establece[n]?|regula[n]?|dispone[n]?|se\s+)"
    r"|se\s+(?:dicta[n]?|aplicara[n]?|regira[n]?|entendera[n]?|incrementara[n]?|computara[n]?"
    r"|ajustara[n]?|tramitara[n]?|resolvera[n]?|efectuara[n]?|realizara[n]?|hara[n]?"
    r"|estara|procedera|considerara[n]?|tendran?|podra[n]?|debera[n]?))\b",
    re.IGNORECASE,
)


def normalize_text(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def compact_date(value: str) -> str:
    return re.sub(r"\D", "", value or "")[:8]


def _element_is_note(element: ET.Element) -> bool:
    classes = (element.get("class") or "").split()
    return any(cls in NOTE_CLASSES or cls.lower().startswith("nota") for cls in classes)


def _collect_text(element: ET.Element, parts: list[str]) -> None:
    if element.tag.lower().endswith("blockquote") or _element_is_note(element):
        return
    if element.text:
        parts.append(element.text)
    for child in element:
        _collect_text(child, parts)
        if child.tail:
            parts.append(child.tail)


def version_text(version: ET.Element) -> str:
    """Texto de la version sin notas editoriales ni bloques blockquote."""
    parts: list[str] = []
    _collect_text(version, parts)
    return normalize_text(" ".join(parts))


def select_version(bloque: ET.Element, fecha_corte: str) -> ET.Element | None:
    versions = bloque.findall("version")
    if not versions:
        return None
    eligible = [
        version
        for version in versions
        if not (version.get("fecha_vigencia") or "") or version.get("fecha_vigencia") <= fecha_corte
    ]
    pool = eligible or versions
    return max(
        pool,
        key=lambda version: (
            version.get("fecha_publicacion") or "",
            version.get("fecha_vigencia") or "",
            version.get("id_norma") or "",
        ),
    )


def block_inactive(bloque: ET.Element, chosen: ET.Element, text: str, fecha_corte: str) -> bool:
    expiry = compact_date(bloque.get("fecha_caducidad") or chosen.get("fecha_caducidad") or "")
    if expiry and expiry <= fecha_corte:
        return True
    body = strip_accents(text).lower().strip(" .:;-")
    if not body:
        return True
    return body in {"derogado", "suprimido", "anulado", "(derogado)", "(suprimido)", "(anulado)"}


def _context_heading(text: str) -> str | None:
    """Tipo de disposicion abierto por una cabecera plural ``DISPOSICIONES X``."""
    normalized = strip_accents(text).lower().strip()
    match = DISP_HEADING_RE.match(normalized)
    if match:
        return DISP_HEADING_KIND[match.group(1)]
    return None


def designation_for_block(
    bloque: ET.Element, pending_disp: str | None
) -> tuple[int, int, int, int, int, bool] | None:
    tipo = (bloque.get("tipo") or "").lower()
    title = (bloque.get("titulo") or "").strip()

    if tipo == "preambulo" and not title:
        return encode_desig("preamble", 0), 12, 0, 0, 0, False
    if tipo == "parte_dispositiva" and (bloque.get("id") or "").startswith("preambulo"):
        return encode_desig("preamble", 0), 12, 0, 0, 0, False

    designation = designation_from_title(title)
    if designation is not None:
        kind, num, suffix, letter, sub = designation
        if not valid_desig_fields(kind, num, suffix, sub=sub, letter=letter):
            return None
        return (
            encode_desig(kind, num, suffix, sub=sub, letter=letter),
            kind,
            suffix,
            letter,
            sub,
            False,
        )

    normalized = strip_accents(title).lower().strip()
    if pending_disp and LONE_ORDINAL_RE.fullmatch(normalized):
        number = parse_ordinal(normalized)
        if number is not None:
            kind = {
                "addDisp": 2,
                "transDisp": 3,
                "repDisp": 4,
                "finalDisp": 5,
            }[pending_disp]
            if not valid_desig_fields(kind, number):
                return None
            return encode_desig(kind, number), kind, 0, 0, 0, True
    return None


def _is_sentence_dot(window: str, pos: int) -> bool:
    """Decide si ``window[pos:pos+2] == '. '`` cierra oracion y no es abreviatura ni apartado."""
    before = window[:pos]
    after = window[pos + 2:]
    if not after:
        return True
    # Abreviatura juridica (art., num., apdo., etc.) o sufijo seguido de apartado (bis. 1. a)).
    prev_word_match = re.search(r"([a-záéíóúüñA-ZÁÉÍÓÚÜÑ]+)$", before)
    if prev_word_match:
        prev_word = strip_accents(prev_word_match.group(1)).lower()
        if prev_word in ABBREV_BEFORE_DOT:
            return False
        if prev_word in SUFFIX_WORDS and re.match(
            r"^(?:\d{1,2}\.(?:\s*[a-zñ]\))?|[a-zñ]\))\s*(?:de\b|del\b|en\b|,|;|y\b|e\b|o\b|u\b|$)",
            after,
        ):
            return False
    # Subapartado de letra minuscula ("1. a) del...") sin confundir con item de lista ("d) El nuevo...").
    if re.match(r"^[a-zñ]\)\s*(?:de\b|del\b|en\b|,|y\b|o\b|$)", after):
        return False
    if re.match(r"^\d{1,2}\.\s*[a-zñ]\)\s*(?:de\b|del\b|en\b|,|y\b|o\b|$)", after):
        return False
    return True


def _sentence_window(text: str, start: int, limit: int = 160) -> str:
    """Ventana hasta el fin de oracion/clausula sin cortar en ``art. 14.2`` ni ``1. a)``."""
    window = text[start:start + limit]
    cut = len(window)
    for separator in (";", "\n"):
        position = window.find(separator)
        if 0 <= position < cut:
            cut = position
    search_from = 0
    while search_from < cut:
        dot_pos = window.find(". ", search_from, cut)
        if dot_pos == -1:
            break
        if _is_sentence_dot(window, dot_pos):
            cut = dot_pos
            break
        search_from = dot_pos + 2
    return window[:cut]


def _sentence_bounds(text: str, position: int) -> tuple[int, int]:
    """Devuelve aproximadamente ``(inicio, fin)`` de la oracion que contiene ``position``."""
    left = max(text.rfind("\n", 0, position), text.rfind(";", 0, position))
    dot = position
    while True:
        dot = text.rfind(". ", 0, dot)
        if dot <= left or dot == -1:
            break
        snippet_start = max(0, dot - 20)
        if _is_sentence_dot(text[snippet_start:dot + 20], dot - snippet_start):
            left = dot + 1
            break
    start = left + 1 if left >= 0 else 0
    end = position + len(_sentence_window(text, position, limit=240))
    return start, end


def _parse_prefix_sub_letter(text: str, match_start: int) -> tuple[int, int]:
    """Extrae ``(cited_sub, cited_letter)`` de prefijos como ``letra b) del apartado 2 del``."""
    prefix = text[max(0, match_start - 90):match_start]
    sub = 0
    letter = 0
    match = PREFIX_LETTER_SUB_RE.search(prefix)
    if match:
        letter = letter_index(match.group("letter"))
        if match.group("sub"):
            val = int(match.group("sub"))
            if 0 < val <= MAX_SUB:
                sub = val
        return sub, letter
    match = PREFIX_SUB_LETTER_RE.search(prefix)
    if match:
        val = int(match.group("sub"))
        if 0 < val <= MAX_SUB:
            sub = val
        if match.group("letter"):
            letter = letter_index(match.group("letter"))
        return sub, letter
    return 0, 0


def _parse_single_article_token(remaining: str) -> tuple[dict, int] | None:
    """Parsea un articulo numerico con sufijo, subletra/subnumero y apartado opcionales."""
    match = NUMBER_TOKEN_RE.match(remaining)
    if not match:
        return None
    raw_dotted = match.group("dotted")
    if raw_dotted is not None:
        number = int(raw_dotted.replace(".", ""))
    else:
        number = int(match.group("plain"))
    pos = match.end()

    suffix = 0
    block_sub = 0
    block_letter = 0
    cited_sub = 0
    cited_letter = 0

    suf_match = SUFFIX_AFTER_NUM_RE.match(remaining[pos:])
    if suf_match:
        suffix = normalize_suffix(suf_match.group("suffix")) or 0
        pos += suf_match.end()
        bsub_match = BLOCK_SUB_AFTER_SUFFIX_RE.match(remaining[pos:])
        if bsub_match:
            if bsub_match.group("letter"):
                block_letter = letter_index(bsub_match.group("letter"))
                cited_letter = block_letter
                pos += bsub_match.end()
            elif bsub_match.group("sub"):
                val = int(bsub_match.group("sub"))
                if 0 < val <= MAX_SUB:
                    block_sub = val
                    cited_sub = val
                    pos += bsub_match.end()

    # Apartado con punto: "14.2", "14.1.a)", "47 bis. 1. a)" (solo si no hubo ya block_sub/letter).
    if block_sub == 0 and block_letter == 0:
        dot_sub = DOT_SUB_RE.match(remaining[pos:])
        if dot_sub:
            sub_end = dot_sub.end()
            full_end = sub_end
            accepted_letter: str | None = None
            dot_sub_let = DOT_SUB_LETTER_RE.match(remaining[pos + sub_end:])
            if dot_sub_let:
                letter_has_space = bool(dot_sub_let.group("letter2"))
                after_letter = remaining[pos + sub_end + dot_sub_let.end():]
                if not letter_has_space or DOT_CONT_AFTER_RE.match(after_letter):
                    accepted_letter = dot_sub_let.group("letter1") or dot_sub_let.group("letter2")
                    full_end = sub_end + dot_sub_let.end()

            # Con espacio tras el punto (". 1."), exigir sufijo previo o letra aceptada y continuacion de cita.
            has_space = bool(dot_sub.group("sp"))
            after_dot = remaining[pos + full_end:]
            if not has_space or (
                (suffix > 0 or accepted_letter is not None)
                and DOT_CONT_AFTER_RE.match(after_dot)
            ):
                val = int(dot_sub.group("sub"))
                if 0 < val <= MAX_SUB:
                    cited_sub = val
                    if accepted_letter:
                        cited_letter = letter_index(accepted_letter)
                    pos += full_end
        else:
            dot_let = DOT_LETTER_ONLY_RE.match(remaining[pos:])
            if dot_let:
                has_space = bool(dot_let.group("letter2"))
                after_dot = remaining[pos + dot_let.end():]
                if not has_space or DOT_CONT_AFTER_RE.match(after_dot):
                    raw_letter = dot_let.group("letter1") or dot_let.group("letter2")
                    if raw_letter:
                        cited_letter = letter_index(raw_letter)
                        pos += dot_let.end()

    return (
        {
            "num": number,
            "suffix": suffix,
            "block_sub": block_sub,
            "block_letter": block_letter,
            "cited_sub": cited_sub,
            "cited_letter": cited_letter,
            "raw_dotted": raw_dotted,
        },
        pos,
    )


def _parse_number_list(tail: str, is_plural: bool) -> tuple[list[dict], int]:
    """Parsea una lista o rango de articulos numericos tras ``artículo(s)``."""
    items: list[dict] = []
    pos = 0
    length = len(tail)
    while pos < length:
        parsed = _parse_single_article_token(tail[pos:])
        if parsed is None:
            break
        item, step = parsed
        pos += step
        items.append(item)

        # En singular con apartado ("artículo 14.2 y 3"), "y 3" suele ser otro apartado, no art. 3.
        if not is_plural and (item["cited_sub"] > 0 or item["cited_letter"] > 0):
            break

        sep_match = LIST_SEPARATOR_RE.match(tail[pos:])
        if not sep_match:
            break
        sep = re.sub(r"\s+", " ", sep_match.group("sep").lower().strip())
        next_pos = pos + sep_match.end()
        next_parsed = _parse_single_article_token(tail[next_pos:])
        if next_parsed is None:
            break
        next_item, next_step = next_parsed

        if sep in RANGE_SEPARATORS:
            after_next = tail[next_pos + next_step:]
            if NON_RANGE_FOLLOW_RE.match(after_next):
                break
            can_expand = (
                item["suffix"] == 0
                and item["block_sub"] == 0
                and item["block_letter"] == 0
                and item["cited_sub"] == 0
                and item["cited_letter"] == 0
                and next_item["suffix"] == 0
                and next_item["block_sub"] == 0
                and next_item["block_letter"] == 0
                and next_item["cited_sub"] == 0
                and next_item["cited_letter"] == 0
                and item["num"] < next_item["num"]
            )
            if not can_expand:
                # Si "a"/"al" no forma rango creciente (p. ej. "artículo 10 a 2 ..."), parar.
                if sep in {"a", "al", "hasta", "hasta el"} and item["num"] >= next_item["num"]:
                    break
                pos = next_pos
                continue
            span = next_item["num"] - item["num"]
            pos = next_pos + next_step
            if span <= MAX_RANGE_EXPANSION:
                for number in range(item["num"] + 1, next_item["num"] + 1):
                    items.append(
                        {
                            "num": number,
                            "suffix": 0,
                            "block_sub": 0,
                            "block_letter": 0,
                            "cited_sub": 0,
                            "cited_letter": 0,
                            "raw_dotted": None,
                        }
                    )
            else:
                # Rango demasiado grande: emitir solo extremos sin explotar.
                items.append(next_item)
            # Comprobar si continua otra enumeracion tras el rango (", y 20").
            more_sep = LIST_SEPARATOR_RE.match(tail[pos:])
            if not more_sep:
                break
            more_label = re.sub(r"\s+", " ", more_sep.group("sep").lower().strip())
            if more_label in RANGE_SEPARATORS:
                break
            pos += more_sep.end()
            continue

        pos = next_pos

    # Apartado/letra tras coma al final de un articulo simple ("artículo 14, apartado 2, letra b)").
    if len(items) == 1 and items[0]["cited_sub"] == 0 and items[0]["cited_letter"] == 0:
        comma_sub = COMMA_SUB_RE.match(tail[pos:])
        if comma_sub:
            val = int(comma_sub.group("sub"))
            if 0 < val <= MAX_SUB:
                items[0]["cited_sub"] = val
                if comma_sub.group("letter"):
                    items[0]["cited_letter"] = letter_index(comma_sub.group("letter"))
                pos += comma_sub.end()
        if items[0]["cited_letter"] == 0:
            comma_let = COMMA_LETTER_RE.match(tail[pos:])
            if comma_let:
                items[0]["cited_letter"] = letter_index(comma_let.group("letter"))
                pos += comma_let.end()

    return items, pos


def _parse_word_article(tail: str) -> tuple[dict, int] | None:
    """Parsea ``artículo único``, ``artículo primero``, ``artículo treinta y uno`` (+ sufijo)."""
    tokens = list(re.finditer(r"[a-záéíóúüñA-ZÁÉÍÓÚÜÑ]+", tail[:80]))
    if not tokens or tokens[0].start() > 0:
        return None
    # Recoger hasta 8 palabras candidatas antes de delimitadores o stopwords,
    # permitiendo "y" solo dentro de cardinales compuestos (p. ej. "doscientos cuarenta y tres bis").
    window_tokens = tokens[:8]
    cand_tokens: list[re.Match[str]] = []
    prev_end = 0
    for idx, tok in enumerate(window_tokens):
        gap = tail[prev_end:tok.start()]
        if cand_tokens and not re.fullmatch(r"[\s-]+", gap):
            break
        word = strip_accents(tok.group(0)).lower()
        if word == "y":
            if not cand_tokens or idx + 1 >= len(window_tokens):
                break
            next_tok = window_tokens[idx + 1]
            if not re.fullmatch(r"[\s-]+", tail[tok.end():next_tok.start()]):
                break
            prev_val = parse_cardinal(cand_tokens[-1].group(0))
            next_word = strip_accents(next_tok.group(0)).lower()
            next_val = (
                parse_cardinal(next_word)
                if not WORD_ARTICLE_STOP_RE.match(next_word)
                else None
            )
            valid_compound = (
                prev_val in {20, 30, 40, 50, 60, 70, 80, 90} and next_val in range(1, 10)
            ) or (prev_val == 10 and next_val in {6, 7, 8, 9})
            if not valid_compound:
                break
            cand_tokens.append(tok)
            prev_end = tok.end()
            continue
        if WORD_ARTICLE_STOP_RE.match(word):
            break
        cand_tokens.append(tok)
        prev_end = tok.end()
    if not cand_tokens:
        return None

    # Probar prefijos de mayor a menor longitud (con sufijo opcional al final).
    for count in range(len(cand_tokens), 0, -1):
        span_end = cand_tokens[count - 1].end()
        words = [tok.group(0) for tok in cand_tokens[:count]]
        suffix = 0
        if len(words) >= 2 and normalize_suffix(words[-1]) is not None:
            suffix = normalize_suffix(words[-1]) or 0
            words = words[:-1]
        if not words or strip_accents(words[-1]).lower() == "y":
            continue
        phrase = " ".join(words)
        if strip_accents(phrase).lower() in {"un", "una"}:
            continue
        number = parse_ordinal(phrase)
        if number is None:
            number = parse_cardinal(phrase)
        if number is not None:
            return (
                {
                    "num": number,
                    "suffix": suffix,
                    "block_sub": 0,
                    "block_letter": 0,
                    "cited_sub": 0,
                    "cited_letter": 0,
                    "raw_dotted": None,
                },
                span_end,
            )
    return None


def _statute_key(title: str) -> tuple[str, int, int] | None:
    normalized = strip_accents(title or "").lower()
    if AUTONOMIC_PREFIX_RE.search(normalized):
        return None
    match = STATUTE_RE.match(normalized)
    if not match:
        return None
    if AUTONOMIC_AFTER_STATUTE_RE.match(normalized[match.end():]):
        return None
    kind = STATUTE_KIND.get(re.sub(r"\s+", " ", match.group(1)))
    if kind is None:
        return None
    return kind, int(match.group(2)), int(match.group(3))


CANONICAL_APPROVAL_RE = re.compile(
    r"\s*,?\s*(?:(?:cuyo\s+)?texto\s+refundido\s+(?:fue\s+)?)?"
    r"aprobad[oa]\s+por\s+(?:el\s+|la\s+)?|\s*\(\s*",
    re.IGNORECASE,
)


def _resolve_mention(
    window: str,
    corpus_by_boe: dict[str, int],
    statute_map: dict[tuple[str, int, int], int | None],
) -> tuple[str, int | None, bool]:
    """Resuelve una mencion legal en ``window``.

    Devuelve ``(estado, target_law, explicit_target)`` con estado en
    ``internal | resolved | external | ambiguous``. ``explicit_target`` es
    ``True`` cuando la ventana nombra explicitamente la norma (propia o ajena).
    """
    normalized = strip_accents(window).lower()
    # Acotar al sintagma de la cita si aparece un verbo principal de nueva clausula.
    clause_cut = CLAUSE_BREAK_RE.search(normalized)
    scoped = normalized[:clause_cut.start()] if clause_cut else normalized

    # Recoger los calificadores especificos con su posicion para que gane el mas cercano.
    # Tupla: (start, tiebreak, state, target, explicit_target, end, source_kind, allowed_ids)
    candidates: list[tuple[int, int, str, int | None, bool, int, str, frozenset[int]]] = []
    empty_ids: frozenset[int] = frozenset()

    present_match = PRESENT_LAW_RE.search(scoped)
    if present_match:
        candidates.append(
            (present_match.start(), 0, "internal", None, True, present_match.end(), "present", empty_ids)
        )

    anaphora_match = ANAPHORA_RE.search(scoped)
    if anaphora_match:
        candidates.append(
            (anaphora_match.start(), 1, "ambiguous", None, False, anaphora_match.end(), "anaphora", empty_ids)
        )

    autonomic_prefix = AUTONOMIC_PREFIX_RE.search(scoped)
    if autonomic_prefix:
        candidates.append(
            (autonomic_prefix.start(), 1, "external", None, True, autonomic_prefix.end(), "autonomic", empty_ids)
        )

    statute = STATUTE_RE.search(scoped)
    if statute:
        before_statute = scoped[max(0, statute.start() - 35):statute.start()]
        after_statute = scoped[statute.end():]
        if AUTONOMIC_PREFIX_RE.search(before_statute) or AUTONOMIC_AFTER_STATUTE_RE.match(
            after_statute
        ):
            candidates.append(
                (statute.start(), 0, "external", None, True, statute.end(), "statute", empty_ids)
            )
        else:
            kind = STATUTE_KIND.get(re.sub(r"\s+", " ", statute.group(1)))
            if kind is not None:
                key = (kind, int(statute.group(2)), int(statute.group(3)))
                if key in statute_map:
                    target = statute_map[key]
                    if target is None:
                        candidates.append(
                            (statute.start(), 0, "ambiguous", None, False, statute.end(), "statute_homonym", empty_ids)
                        )
                    else:
                        candidates.append(
                            (statute.start(), 0, "resolved", target, True, statute.end(), "statute", empty_ids)
                        )
                else:
                    candidates.append(
                        (statute.start(), 0, "external", None, True, statute.end(), "statute", empty_ids)
                    )

    for pattern, ids in CANONICAL_PATTERNS:
        c_match = pattern.search(scoped)
        if c_match:
            present = [corpus_by_boe[boe_id] for boe_id in ids if boe_id in corpus_by_boe]
            # Preferir la coincidencia mas temprana y, a igual posicion, el nombre mas largo.
            tiebreak = 2000 - len(pattern.pattern)
            if len(present) == 1:
                candidates.append(
                    (c_match.start(), tiebreak, "resolved", present[0], True, c_match.end(), "canonical", frozenset(present))
                )
            elif len(present) > 1:
                candidates.append(
                    (c_match.start(), tiebreak, "ambiguous", None, False, c_match.end(), "canonical", frozenset(present))
                )
            else:
                candidates.append(
                    (c_match.start(), tiebreak, "external", None, True, c_match.end(), "canonical", empty_ids)
                )

    eu_match = EU_MENTION_RE.search(scoped)
    if eu_match:
        candidates.append(
            (eu_match.start(), 3000, "external", None, True, eu_match.end(), "eu", empty_ids)
        )

    if candidates:
        # Desempatar solo un nombre canonico ambiguo inmediatamente precisado por un STATUTE_RE
        # que apunta a una de sus normas (p. ej. "Estatuto de los Trabajadores, aprobado por RDL 2/2015").
        candidates.sort(key=lambda item: (item[0], item[1]))
        first = candidates[0]
        if first[2] == "ambiguous" and first[6] == "canonical":
            for alt in candidates[1:]:
                if alt[6] == "statute" and alt[2] == "resolved" and alt[3] in first[7]:
                    between = scoped[first[5]:alt[0]]
                    if CANONICAL_APPROVAL_RE.fullmatch(between):
                        return alt[2], alt[3], alt[4]
        return first[2], first[3], first[4]

    if LEGAL_MENTION_RE.search(scoped):
        return "external", None, False
    return "internal", None, False


def _quoted_ranges(text: str) -> list[tuple[int, int]]:
    """Rangos entrecomillados con comillas angulares ``«...»`` o tipograficas ``“...”``."""
    ranges: list[tuple[int, int]] = []
    for open_ch, close_ch in (("«", "»"), ("“", "”")):
        depth = 0
        start = 0
        for position, character in enumerate(text):
            if character == open_ch:
                if depth == 0:
                    start = position
                depth += 1
            elif character == close_ch and depth > 0:
                depth -= 1
                if depth == 0:
                    ranges.append((start, position))
        if depth > 0:
            ranges.append((start, len(text)))
    ranges.sort()
    return ranges


def _is_quoted(ranges: list[tuple[int, int]], position: int) -> bool:
    for start, end in ranges:
        if start <= position <= end:
            return True
        if position < start:
            return False
    return False


def _detect_modifying_block(
    text: str,
    source_law: int,
    corpus_by_boe: dict[str, int],
    statute_map: dict[tuple[str, int, int], int | None],
) -> tuple[bool, str, int | None]:
    """Detecta si un precepto es modificativo/derogatorio de otra norma y su destino."""
    lead = text[:400]
    normalized_lead = strip_accents(lead).lower()
    if not MODIFYING_BLOCK_HEADER_RE.search(normalized_lead):
        return False, "internal", None
    # Evaluar las menciones normativas del encabezamiento del bloque (sin cortar en verbos).
    header_end = lead.find(":")
    header = lead[:header_end] if 0 < header_end < 380 else lead[:280]
    # Para "Modificación de la Ley X/YYYY..." o "Se modifica la Ley X/YYYY...".
    norm_header = strip_accents(header).lower()
    statute = STATUTE_RE.search(norm_header)
    if statute:
        after = norm_header[statute.end():]
        before = norm_header[max(0, statute.start() - 35):statute.start()]
        if AUTONOMIC_PREFIX_RE.search(before) or AUTONOMIC_AFTER_STATUTE_RE.match(after):
            return True, "external", None
        kind = STATUTE_KIND.get(re.sub(r"\s+", " ", statute.group(1)))
        if kind is not None:
            key = (kind, int(statute.group(2)), int(statute.group(3)))
            if key in statute_map:
                target = statute_map[key]
                if target is None:
                    return True, "modifying_context", None
                if target != source_law:
                    return True, "resolved", target
            else:
                return True, "external", None
    for pattern, ids in CANONICAL_PATTERNS:
        if pattern.search(norm_header):
            present = [corpus_by_boe[boe_id] for boe_id in ids if boe_id in corpus_by_boe]
            if len(present) == 1 and present[0] != source_law:
                return True, "resolved", present[0]
            if len(present) > 1:
                return True, "modifying_context", None
            return True, "external", None
    return True, "modifying_context", None


def _resolve_preceding_statute(
    text: str,
    match_start: int,
    source_law: int,
    corpus_by_boe: dict[str, int],
    statute_map: dict[tuple[str, int, int], int | None],
) -> tuple[str, int | None] | None:
    """Busca la norma nombrada en la parte anterior de la misma oracion."""
    sent_start, _ = _sentence_bounds(text, match_start)
    before = text[sent_start:match_start]
    if not before.strip():
        return None
    norm_before = strip_accents(before).lower()
    # Tomar la ultima mencion normativa antes de la cita.
    matches: list[tuple[int, str, int | None]] = []
    for statute in STATUTE_RE.finditer(norm_before):
        after = norm_before[statute.end():]
        pre = norm_before[max(0, statute.start() - 35):statute.start()]
        if AUTONOMIC_PREFIX_RE.search(pre) or AUTONOMIC_AFTER_STATUTE_RE.match(after):
            matches.append((statute.start(), "external", None))
            continue
        kind = STATUTE_KIND.get(re.sub(r"\s+", " ", statute.group(1)))
        if kind is not None:
            key = (kind, int(statute.group(2)), int(statute.group(3)))
            if key in statute_map:
                target = statute_map[key]
                if target is not None and target != source_law:
                    matches.append((statute.start(), "resolved", target))
                else:
                    matches.append((statute.start(), "ambiguous", None))
            else:
                matches.append((statute.start(), "external", None))
    for pattern, ids in CANONICAL_PATTERNS:
        for c_match in pattern.finditer(norm_before):
            present = [corpus_by_boe[boe_id] for boe_id in ids if boe_id in corpus_by_boe]
            if len(present) == 1 and present[0] != source_law:
                matches.append((c_match.start(), "resolved", present[0]))
            elif len(present) > 1:
                matches.append((c_match.start(), "ambiguous", None))
            else:
                matches.append((c_match.start(), "external", None))
    if not matches:
        return None
    matches.sort(key=lambda item: item[0])
    _, state, target = matches[-1]
    return state, target


def _resolve_modifying_context(
    text: str,
    match_start: int,
    source_law: int,
    is_mod_block: bool,
    mod_state: str,
    mod_target: int | None,
    corpus_by_boe: dict[str, int],
    statute_map: dict[tuple[str, int, int], int | None],
) -> tuple[str, int | None] | None:
    """Reasigna o marca ambiguo un precepto en contexto modificativo/derogatorio."""
    sent_start, sent_end = _sentence_bounds(text, match_start)
    sentence = text[sent_start:sent_end]
    norm_sentence = strip_accents(sentence).lower()
    in_mod_sentence = bool(MODIFYING_SENTENCE_RE.search(norm_sentence))
    if not is_mod_block and not in_mod_sentence:
        return None

    preceding = _resolve_preceding_statute(
        text, match_start, source_law, corpus_by_boe, statute_map
    )
    if preceding is not None:
        p_state, p_target = preceding
        if p_state == "ambiguous":
            return "modifying_context", None
        return p_state, p_target

    if is_mod_block:
        return mod_state, mod_target
    return "modifying_context", None


def extract_citations(
    text: str,
    source_law: int,
    corpus_by_boe: dict[str, int],
    statute_map: dict[tuple[str, int, int], int | None],
    own_desig: int | None = None,
    *,
    prev_article_desig: int | None = None,
    next_article_desig: int | None = None,
) -> list[dict]:
    """Extrae citas de articulo y disposicion de un texto normativo vigente."""
    citations: list[dict] = []
    quoted_ranges = _quoted_ranges(text)
    is_mod_block, mod_state, mod_target = _detect_modifying_block(
        text, source_law, corpus_by_boe, statute_map
    )
    prior_non_internal: dict[tuple[str, int, int], tuple[str, int | None]] = {}

    for match in ARTICLE_RE.finditer(text):
        keyword = strip_accents(match.group(1)).rstrip(".").lower()
        is_plural = keyword.endswith("s")
        tail = text[match.end():match.end() + 220]
        prefix_sub, prefix_letter = _parse_prefix_sub_letter(text, match.start())
        pre_snippet = strip_accents(text[max(0, match.start() - 35):match.start()])
        pre_anaphora = bool(PRE_ANAPHORA_RE.search(pre_snippet))
        pre_possessive = bool(PRE_POSSESSIVE_RE.search(pre_snippet))

        # 1. Referencias relativas internas ("artículo anterior", "artículo siguiente").
        rel_match = RELATIVE_ARTICLE_RE.match(tail) if not is_plural else None
        if rel_match:
            direction = rel_match.group(1).lower()
            consumed = rel_match.end()
            window = _sentence_window(text, match.end() + consumed)
            state, target, explicit_target = _resolve_mention(window, corpus_by_boe, statute_map)
            if _is_quoted(quoted_ranges, match.start()):
                state, target, explicit_target = "quoted", None, False
            elif state == "internal" and not explicit_target:
                mod_override = _resolve_modifying_context(
                    text,
                    match.start(),
                    source_law,
                    is_mod_block,
                    mod_state,
                    mod_target,
                    corpus_by_boe,
                    statute_map,
                )
                if mod_override is not None:
                    state, target = mod_override
            if state == "internal":
                rel_desig = prev_article_desig if direction == "anterior" else next_article_desig
                if rel_desig is not None:
                    fields = desig_to_dict(rel_desig)
                    citations.append(
                        {
                            "source_law": source_law,
                            "kind": "article",
                            "num": fields["num"],
                            "suffix": fields["suffix"],
                            "letter": fields["letter"],
                            "sub": fields["sub"],
                            "cited_sub": prefix_sub,
                            "cited_letter": prefix_letter,
                            "desig": rel_desig,
                            "target_law": source_law,
                            "resolution": "relative_internal",
                            "explicit_target": True,
                            "text": normalize_text(match.group(0) + tail[: consumed + 15]),
                        }
                    )
                else:
                    citations.append(
                        {
                            "source_law": source_law,
                            "kind": "article",
                            "num": 0,
                            "suffix": 0,
                            "letter": 0,
                            "sub": 0,
                            "cited_sub": prefix_sub,
                            "cited_letter": prefix_letter,
                            "desig": 0,
                            "target_law": None,
                            "resolution": "ambiguous",
                            "explicit_target": False,
                            "text": normalize_text(match.group(0) + tail[: consumed + 15]),
                        }
                    )
            else:
                citations.append(
                    {
                        "source_law": source_law,
                        "kind": "article",
                        "num": 0,
                        "suffix": 0,
                        "letter": 0,
                        "sub": 0,
                        "cited_sub": prefix_sub,
                        "cited_letter": prefix_letter,
                        "desig": 0,
                        "target_law": None if state in {"quoted", "ambiguous", "modifying_context", "external"} else target,
                        "resolution": state if state in {"quoted", "external", "modifying_context"} else "ambiguous",
                        "explicit_target": False,
                        "text": normalize_text(match.group(0) + tail[: consumed + 15]),
                    }
                )
            continue

        # 2. Lista/rango numerico o articulo en palabras ("artículo único", "artículo primero").
        items, consumed = _parse_number_list(tail, is_plural=is_plural)
        if not items:
            word_parsed = _parse_word_article(tail)
            if word_parsed is None:
                continue
            item, consumed = word_parsed
            items = [item]

        if (
            own_desig is not None
            and match.start() <= 3
            and len(items) == 1
            and valid_desig_fields(
                "article",
                items[0]["num"],
                items[0]["suffix"],
                sub=items[0]["block_sub"],
                letter=items[0]["block_letter"],
            )
            and encode_desig(
                "article",
                items[0]["num"],
                items[0]["suffix"],
                sub=items[0]["block_sub"],
                letter=items[0]["block_letter"],
            )
            == own_desig
        ):
            continue

        window = _sentence_window(text, match.end() + consumed)
        state, target, explicit_target = _resolve_mention(window, corpus_by_boe, statute_map)
        if _is_quoted(quoted_ranges, match.start()):
            state, target, explicit_target = "quoted", None, False
        elif state == "internal" and not explicit_target:
            if pre_possessive:
                preceding = _resolve_preceding_statute(
                    text, match.start(), source_law, corpus_by_boe, statute_map
                )
                if preceding is not None:
                    state, target = preceding
                    explicit_target = state == "resolved"
                else:
                    state, target, explicit_target = "ambiguous", None, False
            else:
                mod_override = _resolve_modifying_context(
                    text,
                    match.start(),
                    source_law,
                    is_mod_block,
                    mod_state,
                    mod_target,
                    corpus_by_boe,
                    statute_map,
                )
                if mod_override is not None:
                    state, target = mod_override
                    explicit_target = state == "resolved"
                else:
                    target = source_law
        elif state == "internal":
            target = source_law

        for item in items:
            number = item["num"]
            suffix = item["suffix"]
            sub = item["block_sub"]
            letter = item["block_letter"]
            cited_sub = item["cited_sub"] or (prefix_sub if len(items) == 1 else 0)
            cited_letter = item["cited_letter"] or (prefix_letter if len(items) == 1 else 0)
            if not valid_desig_fields("article", number, suffix, sub=sub, letter=letter):
                continue

            item_state = state
            item_target = target
            item_explicit = explicit_target
            key = ("article", number, suffix)

            if item_state == "internal" and not item_explicit and key in prior_non_internal:
                if pre_anaphora:
                    item_state, item_target = prior_non_internal[key]
                    item_explicit = item_state == "resolved"
            elif item_state in {"external", "ambiguous"} or (
                item_state == "resolved" and item_target != source_law
            ):
                prior_non_internal[key] = (item_state, item_target)

            entry = {
                "source_law": source_law,
                "kind": "article",
                "num": number,
                "suffix": suffix,
                "letter": letter,
                "sub": sub,
                "cited_sub": cited_sub,
                "cited_letter": cited_letter,
                "desig": encode_desig("article", number, suffix, sub=sub, letter=letter),
                "target_law": item_target,
                "resolution": item_state,
                "explicit_target": item_explicit,
                "text": normalize_text(match.group(0) + tail[: consumed + 20]),
            }
            if item["raw_dotted"] is not None:
                entry["raw_dotted"] = item["raw_dotted"]
            if item_state == "internal" and not item_explicit and key in prior_non_internal:
                entry["_prior_non_internal"] = prior_non_internal[key]
            citations.append(entry)

    for match in DISPOSITION_RE.finditer(text):
        kind_name = DISP_KIND_NAME[match.group(1).lower()]
        raw_tail = text[match.end():match.end() + 80]
        prefix_sub, prefix_letter = _parse_prefix_sub_letter(text, match.start())
        pre_snippet = strip_accents(text[max(0, match.start() - 35):match.start()])
        pre_anaphora = bool(PRE_ANAPHORA_RE.search(pre_snippet))
        pre_possessive = bool(PRE_POSSESSIVE_RE.search(pre_snippet))

        # Cortar primero por delimitadores/preposiciones y separar despues el sufijo (bis/ter/quater).
        cut_match = DISP_TAIL_CUT_RE.search(raw_tail)
        segment = raw_tail[:cut_match.start()] if cut_match else raw_tail
        consumed = len(segment)
        segment_clean = segment.strip()
        suffix = 0
        if segment_clean:
            parts = segment_clean.split()
            if parts and normalize_suffix(parts[-1]) is not None:
                suffix = normalize_suffix(parts[-1]) or 0
                segment_clean = " ".join(parts[:-1])
        number = parse_ordinal(segment_clean)
        if number is None:
            continue
        if not valid_desig_fields(kind_name, number, suffix):
            continue

        desig = encode_desig(kind_name, number, suffix)
        if own_desig is not None and match.start() <= 3 and desig == own_desig:
            continue

        cited_sub = prefix_sub
        cited_letter = prefix_letter
        rest = raw_tail[consumed:]
        if cited_sub == 0 and cited_letter == 0:
            c_sub = COMMA_SUB_RE.match(rest)
            if c_sub:
                val = int(c_sub.group("sub"))
                if 0 < val <= MAX_SUB:
                    cited_sub = val
                    if c_sub.group("letter"):
                        cited_letter = letter_index(c_sub.group("letter"))
                    consumed += c_sub.end()
            if cited_letter == 0:
                c_let = COMMA_LETTER_RE.match(raw_tail[consumed:])
                if c_let:
                    cited_letter = letter_index(c_let.group("letter"))
                    consumed += c_let.end()

        window = _sentence_window(text, match.end() + consumed)
        state, target, explicit_target = _resolve_mention(window, corpus_by_boe, statute_map)
        if _is_quoted(quoted_ranges, match.start()):
            state, target, explicit_target = "quoted", None, False
        elif state == "internal" and not explicit_target:
            if pre_possessive:
                preceding = _resolve_preceding_statute(
                    text, match.start(), source_law, corpus_by_boe, statute_map
                )
                if preceding is not None:
                    state, target = preceding
                    explicit_target = state == "resolved"
                else:
                    state, target, explicit_target = "ambiguous", None, False
            else:
                mod_override = _resolve_modifying_context(
                    text,
                    match.start(),
                    source_law,
                    is_mod_block,
                    mod_state,
                    mod_target,
                    corpus_by_boe,
                    statute_map,
                )
                if mod_override is not None:
                    state, target = mod_override
                    explicit_target = state == "resolved"
                else:
                    target = source_law
        elif state == "internal":
            target = source_law

        key = (kind_name, number, suffix)
        if state == "internal" and not explicit_target and key in prior_non_internal and pre_anaphora:
            state, target = prior_non_internal[key]
            explicit_target = state == "resolved"
        elif state in {"external", "ambiguous"} or (state == "resolved" and target != source_law):
            prior_non_internal[key] = (state, target)

        entry = {
            "source_law": source_law,
            "kind": kind_name,
            "num": number,
            "suffix": suffix,
            "letter": 0,
            "sub": 0,
            "cited_sub": cited_sub,
            "cited_letter": cited_letter,
            "desig": desig,
            "target_law": target,
            "resolution": state,
            "explicit_target": explicit_target,
            "text": normalize_text(match.group(0) + raw_tail[: consumed + 20]),
        }
        if state == "internal" and not explicit_target and key in prior_non_internal:
            entry["_prior_non_internal"] = prior_non_internal[key]
        citations.append(entry)

    citations.sort(
        key=lambda item: (
            item["kind"],
            item["num"],
            item["suffix"],
            item["letter"],
            item["sub"],
            item["text"],
        )
    )
    return citations


def _extract_layer_a_raw(root: ET.Element) -> list[dict]:
    """Extrae las relaciones brutas de Capa A (``data/analisis/referencias``)."""
    referencias = root.find("data/analisis/referencias")
    if referencias is None:
        return []
    raw_entries: list[dict] = []
    for direction, item_tag in (("anteriores", "anterior"), ("posteriores", "posterior")):
        group = referencias.find(direction)
        if group is None:
            continue
        for item in group.findall(item_tag):
            target_boe = (item.findtext("id_norma") or "").strip()
            relation = item.find("relacion")
            code = relation.get("codigo") if relation is not None else ""
            label = (relation.text or "").strip() if relation is not None else ""
            raw_entries.append(
                {
                    "direction": direction,
                    "target_boe_id": target_boe,
                    "relation_code": code or "",
                    "relation": label,
                    "text": normalize_text(item.findtext("texto") or "")[:240],
                }
            )
    return raw_entries


def parse_law(
    law_id: int,
    boe_id: str,
    xml_bytes: bytes,
    fecha_corte: str,
    titulo: str = "",
) -> dict:
    root = ET.fromstring(xml_bytes)
    metadata = root.find("data/metadatos")
    if metadata is not None:
        titulo = (metadata.findtext("titulo") or titulo).strip()

    if metadata is not None and (metadata.findtext("estatus_anulacion") or "").strip().upper() == "S":
        status = "annulled"
    elif metadata is not None and (metadata.findtext("estatus_derogacion") or "").strip().upper() == "S":
        status = "repealed"
    elif metadata is not None and (metadata.findtext("vigencia_agotada") or "").strip().upper() == "S":
        status = "expired"
    else:
        status = "active"

    blocks: list[dict] = []
    skipped: list[dict] = []
    pending_disp: str | None = None
    texto = root.find("data/texto")
    raw_blocks = texto.findall("bloque") if texto is not None else []

    for bloque in raw_blocks:
        tipo = (bloque.get("tipo") or "").lower()
        if bloque.get("id") == "no" or tipo in EXCLUDED_TIPOS:
            continue
        if tipo not in STRUCTURAL_TIPOS:
            skipped.append({"tipo": tipo, "titulo": bloque.get("titulo") or ""})
            continue

        heading_kind = _context_heading(bloque.get("titulo") or "")
        if heading_kind is not None:
            pending_disp = heading_kind
            continue

        designation = designation_for_block(bloque, pending_disp)
        if designation is None:
            skipped.append({"tipo": tipo, "titulo": bloque.get("titulo") or ""})
            continue

        chosen = select_version(bloque, fecha_corte)
        if chosen is None:
            skipped.append({"tipo": tipo, "titulo": bloque.get("titulo") or ""})
            continue

        text = version_text(chosen)
        inactive = block_inactive(bloque, chosen, text, fecha_corte)
        desig, kind, suffix, letter, sub, from_context = designation

        if not from_context and kind != 12:
            pending_disp = None

        blocks.append(
            {
                "desig": desig,
                "desig_fields": desig_to_dict(desig),
                "kind": kind,
                "suffix": suffix,
                "letter": letter,
                "sub": sub,
                "active": not inactive,
                "entry": pack_block(desig, not inactive),
                "id": bloque.get("id") or "",
                "tipo": tipo,
                "titulo": bloque.get("titulo") or "",
                "version_id_norma": chosen.get("id_norma") or "",
                "version_fecha_publicacion": chosen.get("fecha_publicacion") or "",
                "version_fecha_vigencia": chosen.get("fecha_vigencia") or "",
                "text": text,
            }
        )

    duplicates: list[dict] = []
    heading_duplicates: list[dict] = []
    if status == "active":
        precepto_positions: dict[int, list[dict]] = {}
        heading_positions: dict[int, list[dict]] = {}
        for index, block in enumerate(blocks):
            if not block["active"]:
                continue
            pos = {"index": index, "chunk": index // 64, "block": index % 64}
            if block["tipo"] == "precepto" and block["kind"] not in HEADING_KINDS:
                precepto_positions.setdefault(block["desig"], []).append(pos)
            else:
                heading_positions.setdefault(block["desig"], []).append(pos)
        for desig in sorted(precepto_positions):
            entries = precepto_positions[desig]
            if len(entries) > 1:
                duplicates.append(
                    {
                        "law_id": law_id,
                        "desig": desig,
                        "count": len(entries),
                        "positions": entries,
                    }
                )
        for desig in sorted(heading_positions):
            entries = heading_positions[desig]
            if len(entries) > 1:
                heading_duplicates.append(
                    {
                        "law_id": law_id,
                        "desig": desig,
                        "count": len(entries),
                        "positions": entries,
                    }
                )

    return {
        "law_id": law_id,
        "boe_id": boe_id,
        "titulo": titulo,
        "status": status,
        "blocks": blocks,
        "duplicates": duplicates,
        "heading_duplicates": heading_duplicates,
        "skipped_blocks": skipped,
        "_layer_a_raw": _extract_layer_a_raw(root),
    }


def _analyze_files(out_dir: str, boe_ids: list[str]) -> tuple[dict[str, dict], str]:
    manifest_path = os.path.join(out_dir, "manifest.json")
    with open(manifest_path, "r", encoding="utf-8") as handle:
        manifest = json.load(handle)
    fecha_corte = compact_date(manifest.get("fecha_corte") or "")
    manifest_titles = {law["boe_id"]: law.get("titulo", "") for law in manifest.get("laws", [])}
    parsed: dict[str, dict] = {}
    for boe_id in boe_ids:
        path = os.path.join(out_dir, "boe", f"{boe_id}.xml.gz")
        with open(path, "rb") as handle:
            xml_bytes = gzip.decompress(handle.read())
        parsed[boe_id] = parse_law(
            0, boe_id, xml_bytes, fecha_corte, titulo=manifest_titles.get(boe_id, "")
        )
    return parsed, fecha_corte


def _align_citation_to_target_blocks(
    citation: dict,
    blocks_by_law: dict[int, dict[int, list[dict]]],
    article_ranges: dict[int, tuple[int, int]],
) -> None:
    """Ajusta ``desig`` al bloque real del destino sin inventar subestructura ni falsos dangling."""
    target_law = citation["target_law"]
    if target_law is None:
        return
    target_blocks = blocks_by_law.get(target_law, {})

    # Si un articulo interno implicito repite un articulo ya citado como ajeno en el mismo bloque
    # y esa designacion no existe en la norma propia, heredar el destino ajeno.
    prior = citation.pop("_prior_non_internal", None)
    if prior is not None and citation["desig"] not in target_blocks:
        citation["resolution"], citation["target_law"] = prior
        citation["explicit_target"] = citation["resolution"] == "resolved"
        target_law = citation["target_law"]
        if target_law is None:
            return
        target_blocks = blocks_by_law.get(target_law, {})

    if citation["kind"] != "article":
        return

    # Miles con punto (p. ej. "1.902" vs "1.200"): si el numero completo existe o cae en rango,
    # mantenerlo; si queda fuera de rango, dejarlo intacto para que se marque ambiguo (no dangling).
    raw_dotted = citation.get("raw_dotted")
    if raw_dotted is not None:
        bounds = article_ranges.get(target_law)
        if citation["desig"] in target_blocks or (
            bounds is not None and bounds[0] <= citation["num"] <= bounds[1]
        ):
            return

    # Si la cita tiene sub/letter estructural o apartado, resolver contra la designacion real
    # del bloque XML del destino (p. ej. "588 ter a" o "504 bis 2" existen como bloque propio,
    # mientras "47 bis. 1. a)" apunta al bloque "47 bis" con sub=0, letter=0).
    num = citation["num"]
    suffix = citation["suffix"]
    cited_sub = citation.get("cited_sub", 0)
    cited_letter = citation.get("cited_letter", 0)
    if citation["desig"] in target_blocks:
        return

    candidates: list[tuple[int, int]] = []
    if cited_sub > 0 and cited_letter > 0:
        candidates.append((cited_sub, cited_letter))
    if cited_sub > 0:
        candidates.append((cited_sub, 0))
    if cited_letter > 0:
        candidates.append((0, cited_letter))
    candidates.append((0, 0))

    for sub, letter in candidates:
        if not valid_desig_fields("article", num, suffix, sub=sub, letter=letter):
            continue
        cand_desig = encode_desig("article", num, suffix, sub=sub, letter=letter)
        if cand_desig in target_blocks:
            citation["sub"] = sub
            citation["letter"] = letter
            citation["desig"] = cand_desig
            return

    # Si tampoco existe bloque especifico con sub/letter, bajar al bloque base (sub=0, letter=0)
    # cuando el sub/letter era de apartado o variante no presente.
    if citation["sub"] != 0 or citation["letter"] != 0:
        if valid_desig_fields("article", num, suffix):
            base_desig = encode_desig("article", num, suffix)
            if base_desig in target_blocks:
                citation["sub"] = 0
                citation["letter"] = 0
                citation["desig"] = base_desig


def _classify_layer_b(
    citation: dict,
    laws: dict[int, dict],
    blocks_by_law: dict[int, dict],
    article_ranges: dict[int, tuple[int, int]],
    variant_articles: dict[int, set[tuple[int, int]]],
) -> str:
    """Clasifica una cita de Capa B en exactamente una categoria contable.

    Criterio para articulos fuera del rango ``[min, max]`` de la norma destino:
    - Si la cita tiene formato de miles con punto (p. ej. ``1.200`` en una ley de 50 articulos)
      o cae en el rango de anos ``1800..2100`` en una norma de menos de 1.500 articulos, se trata
      como probable falso positivo y se clasifica ``unresolved_ambiguous``.
    - Si la norma destino fue nombrada explicitamente (``explicit_target=True``, p. ej.
      ``artículo 99 de la presente ley`` o ``artículo 999 de la Ley 39/2015``) sin esos indicios
      de error, se clasifica como ``dangling`` real.
    - Si el destino era interno implicito (``explicit_target=False``) y cae fuera de rango, se
      clasifica como ``unresolved_ambiguous`` para evitar falsos ``dangling``.
    """
    source = laws[citation["source_law"]]
    if source["status"] != "active":
        return "outgoing_from_inactive_law"
    state = citation["resolution"]
    if state in {"ambiguous", "quoted", "modifying_context"}:
        return "unresolved_ambiguous"
    if state == "external":
        return "unresolved_external"
    target_law = citation["target_law"]
    if target_law is None:
        return "unresolved_ambiguous"
    target = laws[target_law]
    if target["status"] != "active":
        if citation["desig"] in blocks_by_law[target_law]:
            return "inactive_law_block"
        return "inactive_law"
    positions = blocks_by_law[target_law].get(citation["desig"])
    if not positions:
        if citation["kind"] == "article":
            key = (citation["num"], citation["suffix"])
            if key in variant_articles.get(target_law, set()):
                return "unresolved_ambiguous"
            bounds = article_ranges.get(target_law)
            if bounds is not None and not bounds[0] <= citation["num"] <= bounds[1]:
                num = citation["num"]
                if citation.get("raw_dotted") is not None:
                    return "unresolved_ambiguous"
                if 1800 <= num <= 2100 and bounds[1] < 1500:
                    return "unresolved_ambiguous"
                if citation.get("explicit_target"):
                    return "dangling"
                return "unresolved_ambiguous"
        return "dangling"
    if any(position["active"] for position in positions):
        return "valid"
    return "inactive_block"


def _article_neighbors(blocks: list[dict]) -> dict[int, tuple[int | None, int | None]]:
    """Mapa ``indice_bloque -> (desig_art_anterior, desig_art_siguiente)`` entre articulos activos."""
    article_indices = [
        index for index, block in enumerate(blocks) if block["kind"] == 1 and block["active"]
    ]
    neighbors: dict[int, tuple[int | None, int | None]] = {}
    for pos, block_idx in enumerate(article_indices):
        prev_desig = blocks[article_indices[pos - 1]]["desig"] if pos > 0 else None
        next_desig = (
            blocks[article_indices[pos + 1]]["desig"]
            if pos + 1 < len(article_indices)
            else None
        )
        neighbors[block_idx] = (prev_desig, next_desig)
    return neighbors


def build_corpus(out_dir: str, pilot_path: str | None = None) -> dict:
    if pilot_path:
        with open(pilot_path, "r", encoding="utf-8") as handle:
            pilot = json.load(handle)
        boe_ids = sorted(item["boe_id"] if isinstance(item, dict) else item for item in pilot)
    else:
        with open(os.path.join(out_dir, "manifest.json"), "r", encoding="utf-8") as handle:
            manifest = json.load(handle)
        boe_ids = sorted(law["boe_id"] for law in manifest.get("laws", []))

    parsed_by_boe, fecha_corte = _analyze_files(out_dir, boe_ids)
    laws: list[dict] = []
    for law_id, boe_id in enumerate(boe_ids):
        law = parsed_by_boe[boe_id]
        law["law_id"] = law_id
        for duplicate in law["duplicates"]:
            duplicate["law_id"] = law_id
        for duplicate in law["heading_duplicates"]:
            duplicate["law_id"] = law_id
        laws.append(law)

    corpus_by_boe = {law["boe_id"]: law["law_id"] for law in laws}
    laws_by_id = {law["law_id"]: law for law in laws}

    # Detectar colisiones homonimas (misma tupla kind/num/year -> None = ambiguo).
    statute_map: dict[tuple[str, int, int], int | None] = {}
    for law in laws:
        key = _statute_key(law["titulo"])
        if key is None:
            continue
        if key in statute_map:
            statute_map[key] = None
        else:
            statute_map[key] = law["law_id"]

    blocks_by_law: dict[int, dict[int, list[dict]]] = {}
    for law in laws:
        positions: dict[int, list[dict]] = {}
        for index, block in enumerate(law["blocks"]):
            positions.setdefault(block["desig"], []).append(
                {"index": index, "chunk": index // 64, "block": index % 64, "active": block["active"]}
            )
        blocks_by_law[law["law_id"]] = positions

    article_ranges: dict[int, tuple[int, int]] = {}
    variant_articles: dict[int, set[tuple[int, int]]] = {}
    for law in laws:
        numbers = [
            block["desig_fields"]["num"]
            for block in law["blocks"]
            if block["kind"] == 1
        ]
        if numbers:
            article_ranges[law["law_id"]] = (min(numbers), max(numbers))
        variants = {
            (block["desig_fields"]["num"], block["desig_fields"]["suffix"])
            for block in law["blocks"]
            if block["kind"] == 1
            and (block["desig_fields"]["letter"] > 0 or block["desig_fields"]["sub"] > 0)
        }
        variant_articles[law["law_id"]] = variants

    layer_a_entries: list[dict] = []
    for law in laws:
        for item in law.pop("_layer_a_raw", []):
            target_boe = item["target_boe_id"]
            target_law = corpus_by_boe.get(target_boe)
            if law["status"] != "active":
                category = "outgoing_from_inactive_law"
            elif not target_boe:
                category = "unresolved_missing_target"
            elif target_law is None:
                category = "external_not_in_corpus"
            elif laws_by_id[target_law]["status"] == "active":
                category = "valid_law_target"
            else:
                category = "inactive_law"
            layer_a_entries.append(
                {
                    "source_law": law["law_id"],
                    "direction": item["direction"],
                    "target_boe_id": target_boe,
                    "target_law": target_law,
                    "relation_code": item["relation_code"],
                    "relation": item["relation"],
                    "text": item["text"],
                    "category": category,
                }
            )

    layer_b_entries: list[dict] = []
    for law in laws:
        neighbors = _article_neighbors(law["blocks"])
        for index, block in enumerate(law["blocks"]):
            if block["tipo"] != "precepto":
                continue
            prev_desig, next_desig = neighbors.get(index, (None, None))
            for citation in extract_citations(
                block["text"],
                law["law_id"],
                corpus_by_boe,
                statute_map,
                block["desig"],
                prev_article_desig=prev_desig,
                next_article_desig=next_desig,
            ):
                _align_citation_to_target_blocks(citation, blocks_by_law, article_ranges)
                citation["category"] = _classify_layer_b(
                    citation, laws_by_id, blocks_by_law, article_ranges, variant_articles
                )
                citation.pop("raw_dotted", None)
                citation.pop("_prior_non_internal", None)
                citation["block_id"] = block["id"]
                citation["block_titulo"] = block["titulo"]
                layer_b_entries.append(citation)

    layer_a_categories: dict[str, int] = {}
    for entry in layer_a_entries:
        layer_a_categories[entry["category"]] = layer_a_categories.get(entry["category"], 0) + 1
    layer_b_categories: dict[str, int] = {}
    for entry in layer_b_entries:
        layer_b_categories[entry["category"]] = layer_b_categories.get(entry["category"], 0) + 1

    for law in laws:
        for block in law["blocks"]:
            block.pop("text", None)
        law["block_count"] = len(law["blocks"])
        law["active_block_count"] = sum(1 for block in law["blocks"] if block["active"])

    return {
        "fecha_corte": fecha_corte,
        "law_count": len(laws),
        "laws": laws,
        "layer_a": {
            "total_extracted": len(layer_a_entries),
            "categories": layer_a_categories,
            "entries": layer_a_entries,
        },
        "layer_b": {
            "total_extracted": len(layer_b_entries),
            "categories": layer_b_categories,
            "entries": layer_b_entries,
        },
    }


def write_json(path: str, payload: dict) -> None:
    directory = os.path.dirname(path)
    if directory:
        os.makedirs(directory, exist_ok=True)
    tmp_path = f"{path}.tmp"
    with open(tmp_path, "w", encoding="utf-8", newline="\n") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    os.replace(tmp_path, path)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Parsea el XML del BOE y extrae citas")
    parser.add_argument("--out-dir", default="src-data")
    parser.add_argument("--pilot", default=None, help="ruta a pilot_laws.json")
    parser.add_argument("--output", default=None, help="ruta de parsed_corpus.json")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    out_dir = os.path.abspath(args.out_dir)
    output = args.output or os.path.join(out_dir, "parsed_corpus.json")

    corpus = build_corpus(out_dir, args.pilot)
    write_json(output, corpus)

    active = sum(1 for law in corpus["laws"] if law["status"] == "active")
    blocks = sum(law["block_count"] for law in corpus["laws"])
    active_blocks = sum(law["active_block_count"] for law in corpus["laws"])
    duplicates = sum(len(law["duplicates"]) for law in corpus["laws"])
    heading_duplicates = sum(len(law["heading_duplicates"]) for law in corpus["laws"])
    print(
        f"Normas: {corpus['law_count']} ({active} vigentes, "
        f"{corpus['law_count'] - active} inactivas)",
        flush=True,
    )
    print(f"Bloques: {blocks} ({active_blocks} activos, {blocks - active_blocks} inactivos)", flush=True)
    print(
        f"Duplicados (normas activas): {duplicates} preceptos, "
        f"{heading_duplicates} cabeceras jerarquicas",
        flush=True,
    )
    print(
        f"Capa A: {corpus['layer_a']['total_extracted']} relaciones {corpus['layer_a']['categories']}",
        flush=True,
    )
    print(
        f"Capa B: {corpus['layer_b']['total_extracted']} citas {corpus['layer_b']['categories']}",
        flush=True,
    )
    print(f"Salida: {output}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
