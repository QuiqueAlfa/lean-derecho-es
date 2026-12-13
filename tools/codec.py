#!/usr/bin/env python3
"""Codificacion compacta de designaciones estructurales del BOE.

Las formulas replican exactamente ``EsLaw/Basic.lean``:

- ``DesigCode`` ocupa 48 bits: kind (4), num (16), suffix (8), sub (12),
  letter (8), de LSB a MSB.
- ``BlockEntry`` ocupa 49 bits: ``desig * 2`` para un bloque activo y
  ``desig * 2 + 1`` para uno inactivo.

Solo biblioteca estandar de Python.
"""

from __future__ import annotations

import re
import unicodedata

UNIT_KIND = {
    "other": 0,
    "article": 1,
    "addDisp": 2,
    "transDisp": 3,
    "repDisp": 4,
    "finalDisp": 5,
    "annex": 6,
    "rule": 7,
    "title": 8,
    "chapter": 9,
    "section": 10,
    "book": 11,
    "preamble": 12,
}

KIND_NAME = {value: name for name, value in UNIT_KIND.items()}

DESIG_NUM_SCALE = 16
DESIG_SUFFIX_SCALE = 1048576
DESIG_SUB_SCALE = 268435456
DESIG_LETTER_SCALE = 1099511627776

MAX_NUM = 65535
MAX_SUFFIX = 255
MAX_SUB = 4095
MAX_LETTER = 255


def valid_desig_fields(
    kind: int | str, num: int, suffix: int = 0, sub: int = 0, letter: int = 0
) -> bool:
    """Comprueba que todos los campos caben en ``DesigCode`` (48 bits)."""
    if isinstance(kind, str):
        if kind not in UNIT_KIND:
            return False
        kind = UNIT_KIND[kind]
    return (
        0 <= kind < 16
        and 0 <= num <= MAX_NUM
        and 0 <= suffix <= MAX_SUFFIX
        and 0 <= sub <= MAX_SUB
        and 0 <= letter <= MAX_LETTER
    )


def encode_desig(kind: int | str, num: int, suffix: int = 0, sub: int = 0, letter: int = 0) -> int:
    """Codifica una designacion estructural en 48 bits (identico a Lean)."""
    if isinstance(kind, str):
        kind = UNIT_KIND[kind]
    if not 0 <= kind < 16:
        raise ValueError(f"kind fuera de rango: {kind}")
    if not 0 <= num <= MAX_NUM:
        raise ValueError(f"num fuera de rango: {num}")
    if not 0 <= suffix <= MAX_SUFFIX:
        raise ValueError(f"suffix fuera de rango: {suffix}")
    if not 0 <= sub <= MAX_SUB:
        raise ValueError(f"sub fuera de rango: {sub}")
    if not 0 <= letter <= MAX_LETTER:
        raise ValueError(f"letter fuera de rango: {letter}")
    return (
        kind
        + num * DESIG_NUM_SCALE
        + suffix * DESIG_SUFFIX_SCALE
        + sub * DESIG_SUB_SCALE
        + letter * DESIG_LETTER_SCALE
    )


def desig_kind(desig: int) -> int:
    return desig % 16


def desig_num(desig: int) -> int:
    return (desig // DESIG_NUM_SCALE) % 65536


def desig_suffix(desig: int) -> int:
    return (desig // DESIG_SUFFIX_SCALE) % 256


def desig_sub(desig: int) -> int:
    return (desig // DESIG_SUB_SCALE) % 4096


def desig_letter(desig: int) -> int:
    return (desig // DESIG_LETTER_SCALE) % 256


def pack_block(desig: int, active: bool = True) -> int:
    """Empaqueta una designacion y su estado en un ``BlockEntry`` (49 bits)."""
    if desig < 0:
        raise ValueError(f"desig negativa: {desig}")
    return desig * 2 if active else desig * 2 + 1


def block_desig(entry: int) -> int:
    return entry // 2


def block_is_active(entry: int) -> bool:
    return entry % 2 == 0


def desig_to_dict(desig: int) -> dict[str, int]:
    return {
        "kind": desig_kind(desig),
        "num": desig_num(desig),
        "suffix": desig_suffix(desig),
        "sub": desig_sub(desig),
        "letter": desig_letter(desig),
    }


def strip_accents(text: str, *, preserve_enie: bool = False) -> str:
    """Elimina signos diacriticos; con ``preserve_enie=True`` conserva ``ñ/Ñ``."""
    if preserve_enie:
        nfc = unicodedata.normalize("NFC", text)
        if "ñ" in nfc or "Ñ" in nfc:
            out: list[str] = []
            for ch in nfc:
                if ch in ("ñ", "Ñ"):
                    out.append(ch)
                else:
                    decomposed = unicodedata.normalize("NFKD", ch)
                    out.extend(c for c in decomposed if not unicodedata.combining(c))
            return "".join(out)
        text = nfc
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch))


SUFFIX_WORDS = {
    "bis": 1,
    "ter": 2,
    "quater": 3,
    "quáter": 3,
    "cuarter": 3,
    "quinque": 4,
    "quinquies": 4,
    "quincies": 4,
    "sexies": 5,
    "sexter": 5,
    "septies": 6,
    "octies": 7,
    "nonies": 8,
    "decies": 9,
    "undecies": 10,
    "duodecies": 11,
    "terdecies": 12,
    "quaterdecies": 13,
    "quindecies": 14,
    "quinquiesdecies": 14,
    "sexdecies": 15,
    "sexiesdecies": 15,
    "septdecies": 16,
    "septiesdecies": 16,
    "octodecies": 17,
    "octiesdecies": 17,
    "novodecies": 18,
    "noniesdecies": 18,
    "vicies": 19,
    "unvicies": 20,
    "duovicies": 21,
    "tervicies": 22,
    "quatervicies": 23,
    "quinvicies": 24,
    "sexvicies": 25,
    "sexvivies": 25,
    "septvicies": 26,
    "octovicies": 27,
    "nonvicies": 28,
    "novovicies": 29,
    "tricies": 30,
    "untricies": 31,
    "duotricies": 32,
}

_UNITS = {
    "unica": 0,
    "única": 0,
    "unico": 0,
    "único": 0,
    "primera": 1,
    "primero": 1,
    "segunda": 2,
    "segundo": 2,
    "tercera": 3,
    "tercero": 3,
    "cuarta": 4,
    "cuarto": 4,
    "quinta": 5,
    "quinto": 5,
    "sexta": 6,
    "sexto": 6,
    "septima": 7,
    "séptima": 7,
    "septimo": 7,
    "séptimo": 7,
    "octava": 8,
    "octavo": 8,
    "novena": 9,
    "noveno": 9,
}

_TENS_PREFIX = {
    "decimo": 10,
    "vigesimo": 20,
    "trigesimo": 30,
    "cuadragesimo": 40,
    "quincuagesimo": 50,
    "sexagesimo": 60,
    "septuagesimo": 70,
    "octogesimo": 80,
    "nonagesimo": 90,
    "centesimo": 100,
}

_TENS_STANDALONE = {
    "decima": 10,
    "décima": 10,
    "decimo": 10,
    "décimo": 10,
    "undecima": 11,
    "undécima": 11,
    "undecimo": 11,
    "undécimo": 11,
    "duodecima": 12,
    "duodécima": 12,
    "duodecimo": 12,
    "duodécimo": 12,
    "vigesima": 20,
    "vigésima": 20,
    "vigesimo": 20,
    "vigésimo": 20,
    "trigesima": 30,
    "trigésima": 30,
    "trigesimo": 30,
    "trigésimo": 30,
    "cuadragesima": 40,
    "cuadragésima": 40,
    "cuadragesimo": 40,
    "cuadragésimo": 40,
    "quincuagesima": 50,
    "quincuagésima": 50,
    "quincuagesimo": 50,
    "quincuagésimo": 50,
    "sexagesima": 60,
    "sexagésima": 60,
    "sexagesimo": 60,
    "sexagésimo": 60,
    "septuagesima": 70,
    "septuagésima": 70,
    "septuagesimo": 70,
    "septuagésimo": 70,
    "octogesima": 80,
    "octogésima": 80,
    "octogesimo": 80,
    "octogésimo": 80,
    "nonagesima": 90,
    "nonagésima": 90,
    "nonagesimo": 90,
    "nonagésimo": 90,
    "centesima": 100,
    "centésima": 100,
    "centesimo": 100,
    "centésimo": 100,
}

_ELIDED_UNITS = {
    "ctava": 8,
    "ctavo": 8,
}

_ROMAN_VALUES = {"i": 1, "v": 5, "x": 10, "l": 50, "c": 100}

_CARDINAL_TOKENS = {
    "cero": 0,
    "un": 1,
    "uno": 1,
    "una": 1,
    "dos": 2,
    "tres": 3,
    "cuatro": 4,
    "cinco": 5,
    "seis": 6,
    "siete": 7,
    "ocho": 8,
    "nueve": 9,
    "diez": 10,
    "once": 11,
    "doce": 12,
    "trece": 13,
    "catorce": 14,
    "quince": 15,
    "dieciseis": 16,
    "diecisiete": 17,
    "dieciocho": 18,
    "diecinueve": 19,
    "veinte": 20,
    "veintiuno": 21,
    "veintiun": 21,
    "veintiuna": 21,
    "veintidos": 22,
    "veintitres": 23,
    "veinticuatro": 24,
    "veinticinco": 25,
    "veintiseis": 26,
    "veintisiete": 27,
    "veintiocho": 28,
    "veintinueve": 29,
    "treinta": 30,
    "cuarenta": 40,
    "cincuenta": 50,
    "sesenta": 60,
    "setenta": 70,
    "ochenta": 80,
    "noventa": 90,
    "cien": 100,
    "ciento": 100,
    "doscientos": 200,
    "doscientas": 200,
    "trescientos": 300,
    "trescientas": 300,
    "cuatrocientos": 400,
    "cuatrocientas": 400,
    "quinientos": 500,
    "quinientas": 500,
    "seiscientos": 600,
    "seiscientas": 600,
    "setecientos": 700,
    "setecientas": 700,
    "ochocientos": 800,
    "ochocientas": 800,
    "novecientos": 900,
    "novecientas": 900,
}


def parse_cardinal(text: str) -> int | None:
    text = strip_accents(text).lower().strip()
    if not text:
        return None
    total = 0
    found = False
    for token in re.split(r"[\s-]+", text):
        if token == "y":
            continue
        value = _CARDINAL_TOKENS.get(token)
        if value is None:
            return None
        total += value
        found = True
    return total if found else None


def _normalize_word(word: str) -> str:
    word = strip_accents(word).lower().strip(".,;:()[]")
    return word


def normalize_suffix(word: str) -> int | None:
    """Devuelve el indice de sufijo (bis=1, ter=2, ...) o ``None``."""
    return SUFFIX_WORDS.get(_normalize_word(word))


def _ordinal_value(token: str) -> int | None:
    token = _normalize_word(token)
    if not token:
        return None
    if token in _UNITS:
        return _UNITS[token]
    if token in _TENS_STANDALONE:
        return _TENS_STANDALONE[token]
    for prefix, base in _TENS_PREFIX.items():
        if token.startswith(prefix) and len(token) > len(prefix):
            rest = token[len(prefix):]
            unit = _UNITS.get(rest)
            if unit is None:
                unit = _ELIDED_UNITS.get(rest)
            if unit is not None:
                return base + unit
    return None


def parse_ordinal(text: str) -> int | None:
    """Interpreta un ordinal en texto o cifra (``1.ª``, ``2º``, ``primera``); ``unica`` vale 0."""
    text = strip_accents(text).lower().strip()
    text = re.sub(r"\s*\[(?:duplicada|sic)\]\s*$", "", text)
    text = re.sub(r"\s*\((?:duplicada|sic)\)\s*$", "", text)
    text = text.strip(" .")
    if not text:
        return None
    if text.isdigit():
        return int(text)
    numeric = re.fullmatch(r"(\d+)\s*\.?\s*[ºªao]", text)
    if numeric:
        return int(numeric.group(1))
    total = 0
    found = False
    for token in re.split(r"[\s-]+", text):
        value = _ordinal_value(token)
        if value is None:
            return None
        total += value
        found = True
    return total if found else None


def parse_roman(text: str) -> int | None:
    text = strip_accents(text).lower().strip()
    if text in {"preliminar", "unico", "único", "unica", "única"}:
        return 0
    if not text or any(ch not in _ROMAN_VALUES for ch in text):
        return None
    total = 0
    previous = 0
    for ch in reversed(text):
        value = _ROMAN_VALUES[ch]
        if value < previous:
            total -= value
        else:
            total += value
            previous = value
    return total


def _split_suffix(text: str) -> tuple[str, int]:
    tokens = text.split()
    if tokens and normalize_suffix(tokens[-1]) is not None:
        return " ".join(tokens[:-1]), normalize_suffix(tokens[-1]) or 0
    return text, 0


def letter_index(token: str) -> int:
    """Devuelve el indice alfabetico (a=1..z=26, ñ=27) o 0 si no aplica."""
    token = strip_accents(token, preserve_enie=True).lower().strip(".,;:()[]")
    if token == "ñ":
        return 27
    if len(token) == 1 and "a" <= token <= "z":
        return ord(token) - 96
    return 0


def _letter_index(token: str) -> int:
    return letter_index(token)


def _split_article_tail(text: str) -> tuple[str, int, int, int]:
    """Separa ``N [sufijo] [letra|subnumero]`` en (resto, suffix, letter, sub)."""
    # Normalizar variantes con punto pegado al sufijo (p. ej. "153.bis")
    cleaned = re.sub(r"(\d)\.([a-zA-ZñÑáéíóúÁÉÍÓÚ])", r"\1 \2", text)
    tokens = cleaned.split()
    suffix = 0
    letter = 0
    sub = 0
    if len(tokens) >= 2 and normalize_suffix(tokens[-2]) is not None:
        last = strip_accents(tokens[-1], preserve_enie=True).lower().strip(".,;:()[]")
        if last.isdigit():
            sub = int(last)
            tokens.pop()
        elif re.fullmatch(r"[a-zñ]", last):
            letter = letter_index(last)
            tokens.pop()
    if tokens:
        value = normalize_suffix(tokens[-1])
        if value is not None:
            suffix = value
            tokens.pop()
    return " ".join(tokens), suffix, letter, sub


def _parse_numeric_tail(text: str) -> int | None:
    text = strip_accents(text).lower().strip()
    text = re.sub(r"\s*\[(?:duplicada|sic)\]\s*$", "", text)
    text = re.sub(r"\s*\((?:duplicada|sic)\)\s*$", "", text)
    text = text.strip(" .")
    match = re.fullmatch(r"(\d{1,3}(?:\.\d{3})+|\d+)", text)
    if match:
        return int(match.group(1).replace(".", ""))
    # "1.ª", "1.a", "1a", "2.º", "2º"
    match = re.fullmatch(r"(\d+)\s*\.?\s*[ºªao]?", text)
    if match:
        return int(match.group(1))
    return None


def designation_from_title(title: str) -> tuple[int, int, int, int, int] | None:
    """Convierte un titulo de bloque BOE en ``(kind, num, suffix, letter, sub)``.

    Devuelve ``None`` si el titulo no es una designacion estructural
    reconocible (rangos de articulos, cabeceras de agrupacion, etc.).
    """
    text = strip_accents(title or "", preserve_enie=True).lower().strip()
    text = re.sub(r"\s*\[(?:duplicada|sic)\]\s*$", "", text)
    text = re.sub(r"\s*\((?:duplicada|sic)\)\s*$", "", text)
    if not text:
        return None

    if text in {"preambulo", "[preambulo]"}:
        return UNIT_KIND["preamble"], 0, 0, 0, 0

    match = re.match(r"^art(?:iculo|ic?ulos|s)?\.?\s+(.+)$", text)
    if match:
        tail_text = re.sub(r"^art(?:iculo|ic?ulos|s)?\.?\s+", "", match.group(1).strip())
        tail, suffix, letter, sub = _split_article_tail(tail_text)
        number = _parse_numeric_tail(tail)
        if number is None:
            number = parse_cardinal(tail)
        if number is None:
            number = parse_ordinal(tail)
        if number is None:
            return None
        return UNIT_KIND["article"], number, suffix, letter, sub

    match = re.match(r"^disposicion\s+(adicional|transitoria|derogatoria|final)\b(.*)$", text)
    if match:
        kind_name = {
            "adicional": "addDisp",
            "transitoria": "transDisp",
            "derogatoria": "repDisp",
            "final": "finalDisp",
        }[match.group(1)]
        tail, suffix = _split_suffix(match.group(2).strip())
        if not tail:
            number = 0
        else:
            number = parse_ordinal(tail)
        if number is None:
            return None
        return UNIT_KIND[kind_name], number, suffix, 0, 0

    match = re.match(r"^(titulo|capitulo|seccion|subseccion|libro|anexo)\b\s*(.*)$", text)
    if match:
        kind_name = {
            "titulo": "title",
            "capitulo": "chapter",
            "seccion": "section",
            "subseccion": "section",
            "libro": "book",
            "anexo": "annex",
        }[match.group(1)]
        tail, suffix = _split_suffix(match.group(2).strip())
        if not tail:
            number = 0
        else:
            number = _parse_numeric_tail(tail)
            if number is None:
                number = parse_roman(tail)
            if number is None:
                number = parse_ordinal(tail)
        if number is None:
            return None
        return UNIT_KIND[kind_name], number, suffix, 0, 0

    match = re.match(r"^regla\s+(.+)$", text)
    if match:
        tail, suffix = _split_suffix(match.group(1).strip())
        number = parse_ordinal(tail)
        if number is None:
            number = _parse_numeric_tail(tail)
        if number is None:
            return None
        return UNIT_KIND["rule"], number, suffix, 0, 0

    match = re.match(r"^§\s*(\d+)$", text)
    if match:
        return UNIT_KIND["other"], int(match.group(1)), 0, 0, 0

    return None
