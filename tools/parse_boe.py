#!/usr/bin/env python3
"""Parser inicial del XML consolidado del BOE y extractor basico de citas.

Produce ``src-data/parsed_corpus.json`` con:

- Estado y particion estructural de cada norma del piloto.
- Capa A: relaciones oficiales de ``data/analisis/referencias``.
- Capa B: citas extraidas del texto normativo vigente, excluyendo por
  estructura XML los subarboles ``<blockquote>`` y los parrafos de nota
  editorial (``class`` que empieza por ``nota``, ``textoCompleto``).
- Duplicados de designacion entre bloques activos.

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
    designation_from_title,
    encode_desig,
    desig_to_dict,
    normalize_suffix,
    pack_block,
    parse_ordinal,
    strip_accents,
)

NOTE_CLASSES = {"nota_pie", "nota_pie_2", "nota_inicial", "textoCompleto"}
EXCLUDED_TIPOS = {"firma", "nota_inicial"}
STRUCTURAL_TIPOS = {"precepto", "encabezado", "cabecera", "preambulo", "parte_dispositiva"}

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

ARTICLE_RE = re.compile(r"\b(?:art[íi]culos?|arts?|art)\.?\s+", re.IGNORECASE)
NUMBER_TOKEN_RE = re.compile(
    r"(\d{1,3}(?:\.\d{3})+|\d+)"
    r"(?:\s*(bis|ter|quáter|quater|cuarter|quinque|quinquies|sexies|septies|octies|nonies"
    r"|decies|undecies|duodecies|terdecies|quaterdecies|quindecies|quinquiesdecies|sexdecies"
    r"|sexiesdecies|septdecies|septiesdecies|octodecies|octiesdecies|novodecies|noniesdecies"
    r"|vicies|unvicies|duovicies|tervicies|quatervicies|quinvicies|sexvicies|sexvivies"
    r"|septvicies|octovicies|nonvicies|novovicies|tricies|untricies|duotricies)"
    r"(?![a-záéíóúüñ])"
    r"(?:\s+([a-zñ])(?![a-záéíóúüñ])(?=\s*(?:[.,;:)\]»]|$)))?)?",
    re.IGNORECASE,
)
LIST_SEPARATOR_RE = re.compile(r"^\s*(?:,|y|e|o|–|—|-|\ba\b|\bal\b)\s+", re.IGNORECASE)
DISPOSITION_RE = re.compile(
    r"\bdisposici[oó]n\s+(adicional|transitoria|derogatoria|final)\b",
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
    r"\b(ley|c[oó]digo|estatuto|constituci[oó]n|real\s+decreto|directiva"
    r"|reglamento|tratado|convenio|concierto|orden)\b",
    re.IGNORECASE,
)
PRESENT_LAW_RE = re.compile(
    r"\b(?:de\s+)?(?:la\s+)?(?:presente|esta)\s+(?:ley|norma|texto)\b", re.IGNORECASE
)
EU_MENTION_RE = re.compile(
    r"\b(uni[oó]n europea|derecho\s+de\s+la\s+uni[oó]n|directiva|reglamento\s*\(ue\)"
    r"|tratado\s+de|convenio\s+de)\b",
    re.IGNORECASE,
)


def normalize_text(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def compact_date(value: str) -> str:
    return re.sub(r"\D", "", value or "")[:8]


def _element_is_note(element: ET.Element) -> bool:
    classes = (element.get("class") or "").split()
    return any(cls in NOTE_CLASSES or cls.startswith("nota") for cls in classes)


def _collect_text(element: ET.Element, parts: list[str]) -> None:
    if element.tag == "blockquote" or _element_is_note(element):
        return
    if element.text:
        parts.append(element.text)
    for child in element:
        _collect_text(child, parts)
        if child.tail:
            parts.append(child.tail)


def version_text(version: ET.Element) -> str:
    """Texto de la version sin notas editoriales ni citas entrecomilladas."""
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
            return encode_desig(kind, number), kind, 0, 0, 0, True
    return None


def _sentence_window(text: str, start: int, limit: int = 70) -> str:
    window = text[start:start + limit]
    cut = len(window)
    for separator in (";", ". ", "\n"):
        position = window.find(separator)
        if 0 <= position < cut:
            cut = position
    return window[:cut]


def _parse_number_list(tail: str) -> tuple[list[tuple[int, int, int]], int]:
    numbers: list[tuple[int, int, int]] = []
    remaining = tail
    while True:
        match = NUMBER_TOKEN_RE.match(remaining)
        if not match:
            break
        raw = match.group(1)
        number = int(raw.replace(".", ""))
        suffix = normalize_suffix(match.group(2)) if match.group(2) else 0
        letter = 0
        if match.group(3):
            normalized_letter = strip_accents(match.group(3)).lower()
            letter = 27 if normalized_letter == "ñ" else ord(normalized_letter) - 96
        numbers.append((number, suffix or 0, letter))
        remaining = remaining[match.end():]
        separator = LIST_SEPARATOR_RE.match(remaining)
        if not separator:
            break
        remaining = remaining[separator.end():]
    return numbers, len(tail) - len(remaining)


def _statute_key(title: str) -> tuple[str, int, int] | None:
    normalized = strip_accents(title or "").lower()
    match = STATUTE_RE.match(normalized)
    if not match:
        return None
    kind = STATUTE_KIND.get(re.sub(r"\s+", " ", match.group(1)))
    if kind is None:
        return None
    return kind, int(match.group(2)), int(match.group(3))


def _resolve_mention(
    window: str, corpus_by_boe: dict[str, int], statute_map: dict[tuple[str, int, int], int]
) -> tuple[str, int | None]:
    """Resuelve una mencion legal en la ventana.

    Devuelve ``(estado, target_law)`` con estado en
    ``internal | resolved | external | ambiguous``.
    """
    normalized = strip_accents(window).lower()
    statute = STATUTE_RE.search(normalized)
    if statute:
        kind = STATUTE_KIND.get(re.sub(r"\s+", " ", statute.group(1)))
        if kind is not None:
            key = (kind, int(statute.group(2)), int(statute.group(3)))
            if key in statute_map:
                return "resolved", statute_map[key]
            return "external", None
    for pattern, ids in CANONICAL_PATTERNS:
        if pattern.search(normalized):
            present = [corpus_by_boe[boe_id] for boe_id in ids if boe_id in corpus_by_boe]
            if len(present) == 1:
                return "resolved", present[0]
            if len(present) > 1:
                return "ambiguous", None
            return "external", None
    if EU_MENTION_RE.search(normalized):
        return "external", None
    if PRESENT_LAW_RE.search(normalized):
        return "internal", None
    if LEGAL_MENTION_RE.search(normalized):
        return "external", None
    return "internal", None


def _quoted_ranges(text: str) -> list[tuple[int, int]]:
    ranges: list[tuple[int, int]] = []
    depth = 0
    start = 0
    for position, character in enumerate(text):
        if character == "«":
            if depth == 0:
                start = position
            depth += 1
        elif character == "»" and depth > 0:
            depth -= 1
            if depth == 0:
                ranges.append((start, position))
    if depth > 0:
        ranges.append((start, len(text)))
    return ranges


def _is_quoted(ranges: list[tuple[int, int]], position: int) -> bool:
    for start, end in ranges:
        if start <= position <= end:
            return True
        if position < start:
            return False
    return False


def extract_citations(
    text: str,
    source_law: int,
    corpus_by_boe: dict[str, int],
    statute_map: dict[tuple[str, int, int], int],
    own_desig: int | None = None,
) -> list[dict]:
    """Extrae citas basicas de articulo y disposicion de un texto normativo."""
    citations: list[dict] = []
    quoted_ranges = _quoted_ranges(text)

    for match in ARTICLE_RE.finditer(text):
        tail = text[match.end():match.end() + 140]
        pairs, consumed = _parse_number_list(tail)
        if not pairs:
            continue
        if (
            own_desig is not None
            and match.start() <= 3
            and len(pairs) == 1
            and encode_desig("article", pairs[0][0], pairs[0][1], letter=pairs[0][2]) == own_desig
        ):
            continue
        window = _sentence_window(text, match.end() + consumed)
        state, target = _resolve_mention(window, corpus_by_boe, statute_map)
        if _is_quoted(quoted_ranges, match.start()):
            state, target = "quoted", None
        elif state == "internal":
            target = source_law
        for number, suffix, letter in pairs:
            citations.append(
                {
                    "source_law": source_law,
                    "kind": "article",
                    "num": number,
                    "suffix": suffix,
                    "letter": letter,
                    "sub": 0,
                    "desig": encode_desig("article", number, suffix, letter=letter),
                    "target_law": target,
                    "resolution": state,
                    "text": normalize_text(match.group(0) + " " + tail[: consumed + 20]),
                }
            )

    for match in DISPOSITION_RE.finditer(text):
        kind_name = DISP_KIND_NAME[match.group(1).lower()]
        tail = text[match.end():match.end() + 60]
        suffix_split = tail.split()
        suffix = 0
        if suffix_split and normalize_suffix(suffix_split[-1]) is not None:
            suffix = normalize_suffix(suffix_split[-1]) or 0
            tail = " ".join(suffix_split[:-1])
        tail = re.split(r"[;.,]|\bde\b|\by\b|\bo\b|\ba\b", tail, maxsplit=1)[0]
        number = parse_ordinal(tail)
        if number is None:
            continue
        window = _sentence_window(text, match.end())
        state, target = _resolve_mention(window, corpus_by_boe, statute_map)
        if _is_quoted(quoted_ranges, match.start()):
            state, target = "quoted", None
        elif state == "internal":
            target = source_law
        citations.append(
            {
                "source_law": source_law,
                "kind": kind_name,
                "num": number,
                "suffix": suffix,
                "letter": 0,
                "sub": 0,
                "desig": encode_desig(kind_name, number, suffix),
                "target_law": target,
                "resolution": state,
                "text": normalize_text(match.group(0) + tail[:30]),
            }
        )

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

    duplicates = []
    if status == "active":
        positions: dict[int, list[dict]] = {}
        for index, block in enumerate(blocks):
            if block["active"]:
                positions.setdefault(block["desig"], []).append(
                    {"index": index, "chunk": index // 64, "block": index % 64}
                )
        for desig in sorted(positions):
            entries = positions[desig]
            if len(entries) > 1:
                duplicates.append(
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
        "skipped_blocks": skipped,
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


def _classify_layer_b(
    citation: dict,
    laws: dict[int, dict],
    blocks_by_law: dict[int, dict],
    article_ranges: dict[int, tuple[int, int]],
    variant_articles: dict[int, set[tuple[int, int]]],
) -> str:
    source = laws[citation["source_law"]]
    if source["status"] != "active":
        return "outgoing_from_inactive_law"
    state = citation["resolution"]
    if state == "ambiguous" or state == "quoted":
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
                return "unresolved_ambiguous"
        return "dangling"
    if any(position["active"] for position in positions):
        return "valid"
    return "inactive_block"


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
        laws.append(law)

    corpus_by_boe = {law["boe_id"]: law["law_id"] for law in laws}
    laws_by_id = {law["law_id"]: law for law in laws}
    statute_map: dict[tuple[str, int, int], int] = {}
    for law in laws:
        key = _statute_key(law["titulo"])
        if key is not None and key not in statute_map:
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
        root = ET.fromstring(
            gzip.decompress(open(os.path.join(out_dir, "boe", f"{law['boe_id']}.xml.gz"), "rb").read())
        )
        referencias = root.find("data/analisis/referencias")
        if referencias is None:
            continue
        for direction, item_tag in (("anteriores", "anterior"), ("posteriores", "posterior")):
            group = referencias.find(direction)
            if group is None:
                continue
            for item in group.findall(item_tag):
                target_boe = (item.findtext("id_norma") or "").strip()
                relation = item.find("relacion")
                code = relation.get("codigo") if relation is not None else ""
                label = (relation.text or "").strip() if relation is not None else ""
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
                        "direction": direction,
                        "target_boe_id": target_boe,
                        "target_law": target_law,
                        "relation_code": code or "",
                        "relation": label,
                        "text": normalize_text(item.findtext("texto") or "")[:240],
                        "category": category,
                    }
                )

    layer_b_entries: list[dict] = []
    for law in laws:
        for block in law["blocks"]:
            if block["tipo"] != "precepto":
                continue
            for citation in extract_citations(
                block["text"], law["law_id"], corpus_by_boe, statute_map, block["desig"]
            ):
                citation["category"] = _classify_layer_b(
                    citation, laws_by_id, blocks_by_law, article_ranges, variant_articles
                )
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
    parser = argparse.ArgumentParser(description="Parsea el XML del BOE y extrae citas iniciales")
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
    print(
        f"Normas: {corpus['law_count']} ({active} vigentes, "
        f"{corpus['law_count'] - active} inactivas)",
        flush=True,
    )
    print(f"Bloques: {blocks} ({active_blocks} activos, {blocks - active_blocks} inactivos)", flush=True)
    print(f"Duplicados (normas activas): {duplicates}", flush=True)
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
