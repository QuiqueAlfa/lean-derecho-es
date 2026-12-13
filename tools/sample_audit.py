#!/usr/bin/env python3
"""Muestreo estratificado determinista para auditar los resultados del corpus BOE.

Lee las cuatro categorias diagnosticas de ``results/``, reparte las normas entre
los splits ``dev`` y ``holdout`` de forma estrictamente disjunta y escribe una
muestra enriquecida con contexto extraido del XML oficial del BOE.

Particion de splits
-------------------
Cada norma pertenece a un unico split segun el ultimo byte de
``sha256(f"{SPLIT_SALT}:{law_key}")``: ``0`` para ``dev`` y ``1`` para
``holdout``. ``law_key`` es ``source_boe_id`` en las categorias de citas y
``boe_id`` en duplicados de designacion. Al depender solo del identificador de
la norma, la particion no cambia aunque se regeneren los CSVs de ``results/``.

Solo biblioteca estandar de Python. La salida es determinista: UTF-8 sin BOM,
saltos ``\\n`` y claves JSON ordenadas.
"""

from __future__ import annotations

import argparse
import collections
import csv
import gzip
import hashlib
import json
import os
import sys
import xml.etree.ElementTree as ET

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import codec  # noqa: E402
from parse_boe import (  # noqa: E402
    EXCLUDED_TIPOS,
    HEADING_KINDS,
    STRUCTURAL_TIPOS,
    _context_heading,
    block_inactive,
    compact_date,
    designation_for_block,
    select_version,
    version_text,
)

SPLIT_SALT = "lean-derecho-espanol/auditoria-precision/v1"
DEFAULT_SEED = 20260401
DEFAULT_PER_CATEGORY = 60
PER_LAW_CAP = 3
INACTIVE_LAW_MIN_QUOTA = 10

CATEGORIES = {
    "dangling": {
        "file": "dangling-refs.csv",
        "law_field": "source_boe_id",
    },
    "inactive": {
        "file": "inactive-refs.csv",
        "law_field": "source_boe_id",
    },
    "duplicate": {
        "file": "duplicate-designations.csv",
        "law_field": "boe_id",
    },
    "unresolved": {
        "file": "unresolved-refs.csv.gz",
        "law_field": "source_boe_id",
    },
}

NOTE_CLASSES = {"nota_pie", "nota_pie_2", "nota_inicial", "textoCompleto"}
NOTE_TAGS = {"nota_pie", "nota_pie_2", "bloque_nota", "pie_juridico"}


def split_for_law(law_key: str) -> str:
    """Split determinista de una norma a partir de ``SPLIT_SALT`` y su clave."""
    digest = hashlib.sha256(f"{SPLIT_SALT}:{law_key}".encode("utf-8")).digest()
    return "dev" if digest[-1] % 2 == 0 else "holdout"


def desig_kind_name(desig: int) -> str:
    kind = codec.desig_kind(desig)
    if kind == 1:
        return "articulo"
    if 2 <= kind <= 5:
        return "disposicion"
    return "otro"


def desig_label(desig: int) -> str:
    """Etiqueta legible de una designacion, en la linea de ``results/``."""
    kind = codec.desig_kind(desig)
    num = codec.desig_num(desig)
    base = {
        0: "otro",
        1: "artículo",
        2: "disposición adicional",
        3: "disposición transitoria",
        4: "disposición derogatoria",
        5: "disposición final",
        6: "anexo",
        7: "regla",
        8: "título",
        9: "capítulo",
        10: "sección",
        11: "libro",
        12: "preámbulo",
    }.get(kind, "otro")
    if kind == 12:
        return base
    text = base if num == 0 else f"{base} {num}"
    suffix = codec.desig_suffix(desig)
    if suffix:
        text += f" {_suffix_label(suffix)}"
    sub = codec.desig_sub(desig)
    if sub:
        text += f".{sub}"
    letter = codec.desig_letter(desig)
    if letter:
        if letter == 27:
            text += " ñ"
        elif 1 <= letter <= 26:
            text += f" {chr(96 + letter)}"
        else:
            text += f" n{letter}"
    return text


def _suffix_label(suffix: int) -> str:
    labels = {
        1: "bis",
        2: "ter",
        3: "quater",
        4: "quinque",
        5: "sexies",
        6: "septies",
        7: "octies",
        8: "nonies",
        9: "decies",
    }
    return labels.get(suffix, f"sufijo{suffix}")


def dangling_stratum(row: dict) -> str:
    self_ref = row.get("source_boe_id") == row.get("target_boe_id")
    kind = desig_kind_name(int(row.get("target_desig") or 0))
    return f"self={int(self_ref)}|kind={kind}"


def inactive_stratum(row: dict) -> str:
    return row.get("category", "")


def duplicate_stratum(row: dict) -> str:
    kind = desig_kind_name(int(row.get("desig") or 0))
    count = int(row.get("count") or 0)
    bucket = "2" if count == 2 else "3+"
    return f"kind={kind}|count={bucket}"


def unresolved_stratum(row: dict) -> str:
    return row.get("category", "")


STRATUM_FUNCTIONS = {
    "dangling": dangling_stratum,
    "inactive": inactive_stratum,
    "duplicate": duplicate_stratum,
    "unresolved": unresolved_stratum,
}


def read_category_rows(results_dir: str, category: str) -> list[dict]:
    path = os.path.join(results_dir, CATEGORIES[category]["file"])
    if path.endswith(".gz") and not os.path.exists(path):
        # ``export_results`` solo comprime unresolved-refs por encima del umbral.
        path = path[: -len(".gz")]
    if path.endswith(".gz"):
        with gzip.open(path, "rt", encoding="utf-8", newline="") as handle:
            return list(csv.DictReader(handle))
    with open(path, "r", encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def law_key_for_row(category: str, row: dict) -> str:
    return row.get(CATEGORIES[category]["law_field"], "")


def row_identity(row: dict) -> str:
    return "|".join(f"{key}={row[key]}" for key in sorted(row))


def selection_key(seed: int, split: str, category: str, row: dict) -> tuple[str, str]:
    material = f"{seed}:{split}:{category}:{row_identity(row)}"
    return hashlib.sha256(material.encode("utf-8")).hexdigest(), row_identity(row)


def allocate_quotas(total: int, counts: collections.Counter) -> dict[str, int]:
    """Reparto proporcional con minimo uno por estrato no vacio."""
    names = [name for name in sorted(counts) if counts[name] > 0]
    if not names or total <= 0:
        return {}
    total = min(total, sum(counts[name] for name in names))
    if total <= len(names):
        chosen = sorted(names, key=lambda name: (-counts[name], name))[:total]
        return {name: 1 for name in chosen}

    quotas = {name: 1 for name in names}
    remaining = total - len(names)
    while remaining > 0:
        candidates = [name for name in names if quotas[name] < counts[name]]
        if not candidates:
            break
        name = max(
            candidates,
            key=lambda candidate: (counts[candidate] / quotas[candidate], -names.index(candidate)),
        )
        quotas[name] += 1
        remaining -= 1
    return quotas


def category_quotas(category: str, tagged: list[tuple[str, dict]], target: int) -> dict[str, int]:
    counts = collections.Counter(stratum for stratum, _ in tagged)
    if category == "inactive":
        quota_law = min(INACTIVE_LAW_MIN_QUOTA, counts.get("inactive_law", 0), target)
        rest = target - quota_law
        other = allocate_quotas(
            rest,
            collections.Counter(
                {
                    name: counts.get(name, 0)
                    for name in ("inactive_block", "inactive_law_block")
                }
            ),
        )
        quotas = {"inactive_law": quota_law, **other}
        return quotas
    if category == "unresolved":
        quotas = {
            "unresolved_ambiguous": min((target + 1) // 2, counts.get("unresolved_ambiguous", 0)),
            "unresolved_external": min(target // 2, counts.get("unresolved_external", 0)),
        }
        remaining = target - sum(quotas.values())
        while remaining > 0:
            candidates = [name for name in sorted(quotas) if quotas[name] < counts.get(name, 0)]
            if not candidates:
                break
            quotas[candidates[0]] += 1
            remaining -= 1
        return quotas
    return allocate_quotas(target, counts)


def select_cases(
    tagged: list[tuple[str, dict]],
    quotas: dict[str, int],
    seed: int,
    split: str,
    category: str,
) -> list[dict]:
    """Selecciona filas respetando cuotas, orden por hash y tope por norma."""
    ordered = sorted(
        (selection_key(seed, split, category, row), index, stratum, row)
        for index, (stratum, row) in enumerate(tagged)
    )
    target = min(sum(quotas.values()), len(tagged))
    chosen: set[int] = set()
    selected: list[tuple[str, str, int, dict]] = []
    per_stratum: collections.Counter = collections.Counter()
    law_counts: collections.Counter = collections.Counter()

    for stratum in sorted(quotas):
        quota = quotas[stratum]
        for key, index, row_stratum, row in ordered:
            if per_stratum[stratum] >= quota:
                break
            if row_stratum != stratum or index in chosen:
                continue
            law = law_key_for_row(category, row)
            if law_counts[law] >= PER_LAW_CAP:
                continue
            chosen.add(index)
            per_stratum[stratum] += 1
            law_counts[law] += 1
            selected.append((stratum, key, index, row))

    # Relleno con el mismo tope por norma antes de relajarlo si no hay variedad.
    for key, index, row_stratum, row in ordered:
        if len(selected) >= target:
            break
        if index in chosen:
            continue
        law = law_key_for_row(category, row)
        if law_counts[law] >= PER_LAW_CAP:
            continue
        chosen.add(index)
        per_stratum[row_stratum] += 1
        law_counts[law] += 1
        selected.append((row_stratum, key, index, row))

    for key, index, row_stratum, row in ordered:
        if len(selected) >= target:
            break
        if index in chosen:
            continue
        chosen.add(index)
        per_stratum[row_stratum] += 1
        selected.append((row_stratum, key, index, row))

    selected.sort(key=lambda item: (item[0], item[1]))
    return [row for _, _, _, row in selected]


def sample_category(
    category: str, rows: list[dict], split: str, per_category: int, seed: int
) -> list[dict]:
    split_rows = [
        row for row in rows if split_for_law(law_key_for_row(category, row)) == split
    ]
    stratum_function = STRATUM_FUNCTIONS[category]
    tagged = [(stratum_function(row), row) for row in split_rows]
    target = min(per_category, len(tagged))
    quotas = category_quotas(category, tagged, target)
    return select_cases(tagged, quotas, seed, split, category)


def version_has_notes(version: ET.Element | None) -> bool:
    if version is None:
        return False
    for element in version.iter():
        if element.tag in NOTE_TAGS:
            return True
        for cls in (element.get("class") or "").split():
            if cls in NOTE_CLASSES or cls.lower().startswith("nota"):
                return True
    return False


def quote_in_angle_quotes(text: str, quote: str) -> bool:
    position = text.find(quote) if quote else -1
    if position < 0:
        return False
    before = text[:position]
    if before.rfind("«") <= before.rfind("»"):
        return False
    return text.find("»", position + len(quote)) != -1


def text_excerpt(text: str, quote: str, limit: int = 1000) -> str:
    if not text:
        return ""
    position = text.find(quote) if quote else -1
    if position < 0:
        return text[:limit]
    start = max(0, position - (limit - len(quote)) // 2)
    start = min(start, max(0, len(text) - limit))
    return text[start:start + limit]


def law_metadata(root: ET.Element, boe_id: str) -> dict:
    metadata = root.find("data/metadatos")
    if metadata is None:
        return {
            "boe_id": boe_id,
            "titulo": "",
            "estatus_derogacion": "",
            "estatus_anulacion": "",
            "vigencia_agotada": "",
            "rango": "",
        }
    rango_element = metadata.find("rango")
    rango = (rango_element.text or "").strip() if rango_element is not None else ""
    return {
        "boe_id": (metadata.findtext("identificador") or boe_id).strip(),
        "titulo": (metadata.findtext("titulo") or "").strip(),
        "estatus_derogacion": (metadata.findtext("estatus_derogacion") or "").strip(),
        "estatus_anulacion": (metadata.findtext("estatus_anulacion") or "").strip(),
        "vigencia_agotada": (metadata.findtext("vigencia_agotada") or "").strip(),
        "rango": rango,
    }


class LawCache:
    """Cache de contexto XML compacto por norma para no releer el mismo fichero."""

    def __init__(self, boe_dir: str, fecha_corte: str) -> None:
        self.boe_dir = boe_dir
        self.fecha_corte = fecha_corte
        self._cache: dict[str, dict | None] = {}

    def get(self, boe_id: str) -> dict | None:
        if boe_id in self._cache:
            return self._cache[boe_id]
        path = os.path.join(self.boe_dir, f"{boe_id}.xml.gz")
        if not boe_id or not os.path.isfile(path):
            self._cache[boe_id] = None
            return None
        with gzip.open(path, "rb") as handle:
            root = ET.fromstring(handle.read())
        context = self._build_context(root, boe_id)
        self._cache[boe_id] = context
        return context

    def _build_context(self, root: ET.Element, boe_id: str) -> dict:
        texto = root.find("data/texto")
        raw_blocks = texto.findall("bloque") if texto is not None else []
        entries: list[dict] = []
        by_id: dict[str, dict] = {}
        pending_disp: str | None = None

        for index, bloque in enumerate(raw_blocks):
            tipo = (bloque.get("tipo") or "").lower()
            if bloque.get("id") == "no" or tipo in EXCLUDED_TIPOS:
                continue
            if tipo not in STRUCTURAL_TIPOS:
                continue
            titulo = bloque.get("titulo") or ""
            heading_kind = _context_heading(titulo)
            if heading_kind is not None:
                pending_disp = heading_kind
            chosen = select_version(bloque, self.fecha_corte)
            if chosen is None:
                continue
            text = version_text(chosen)
            entry = {
                "index": index,
                "block_id": bloque.get("id") or "",
                "tipo": tipo,
                "titulo": titulo,
                "desig": None,
                "active": not block_inactive(bloque, chosen, text, self.fecha_corte),
                "last_version_vigencia": chosen.get("fecha_vigencia")
                or chosen.get("fecha_publicacion")
                or "",
                "text": text,
                "has_editorial_notes": version_has_notes(chosen),
            }

            if heading_kind is None:
                designation = designation_for_block(bloque, pending_disp, text)
                if designation is not None:
                    desig, kind, _suffix, _letter, _sub, from_context = designation
                    entry["desig"] = desig
                    if not from_context and kind != 12:
                        pending_disp = None

            entries.append(entry)
            if entry["block_id"]:
                by_id.setdefault(entry["block_id"], entry)

        return {
            "metadata": law_metadata(root, boe_id),
            "entries": entries,
            "by_id": by_id,
        }


def law_summary(context: dict | None, boe_id: str, fallback_titulo: str = "") -> dict:
    if context is None:
        return {
            "boe_id": boe_id,
            "titulo": fallback_titulo,
            "estatus_derogacion": "",
            "estatus_anulacion": "",
            "vigencia_agotada": "",
            "rango": "",
        }
    return dict(context["metadata"])


def prev_heading_titulo(entries: list[dict], index: int) -> str:
    for position in range(index - 1, -1, -1):
        entry = entries[position]
        if entry["tipo"] in {"encabezado", "cabecera"}:
            return entry["titulo"]
        if entry["desig"] is not None and codec.desig_kind(entry["desig"]) in HEADING_KINDS:
            return entry["titulo"]
    return ""


def matching_blocks_for(context: dict, desig: int, snippet_size: int) -> list[dict]:
    return [
        {
            "block_id": entry["block_id"],
            "titulo": entry["titulo"],
            "active": entry["active"],
            "last_version_vigencia": entry["last_version_vigencia"],
            "snippet": entry["text"][:snippet_size],
        }
        for entry in context["entries"]
        if entry["desig"] == desig
    ]


def nearby_blocks_for(context: dict, desig: int, matching: list[dict]) -> list[dict]:
    target_kind = codec.desig_kind(desig)
    target_num = codec.desig_num(desig)
    match_ids = {item["block_id"] for item in matching}
    candidates = [
        entry
        for entry in context["entries"]
        if entry["desig"] is not None and entry["block_id"] not in match_ids
    ]
    same_kind = [
        entry for entry in candidates if codec.desig_kind(entry["desig"]) == target_kind
    ]
    pool = same_kind or candidates
    pool.sort(
        key=lambda entry: (
            abs(codec.desig_num(entry["desig"]) - target_num),
            entry["index"],
        )
    )
    return [
        {
            "block_id": entry["block_id"],
            "titulo": entry["titulo"],
            "active": entry["active"],
            "desig_label": desig_label(entry["desig"]),
        }
        for entry in pool[:8]
    ]


def citation_xml_context(
    row: dict, cache: LawCache
) -> dict:
    source_boe_id = row.get("source_boe_id", "")
    target_boe_id = row.get("target_boe_id", "")
    quote = row.get("quote", "")
    source_context = cache.get(source_boe_id)
    context: dict = {
        "source_law": law_summary(source_context, source_boe_id, row.get("source_titulo", "")),
        "source_block": None,
        "target_law": None,
    }

    if source_context is not None:
        block = source_context["by_id"].get(row.get("source_block_id", ""))
        if block is not None:
            text = block["text"]
            context["source_block"] = {
                "block_id": block["block_id"],
                "titulo": block["titulo"],
                "tipo": block["tipo"],
                "version_vigencia": block["last_version_vigencia"],
                "text_excerpt": text_excerpt(text, quote),
                "quote_found_in_block": bool(quote) and quote in text,
                "has_editorial_notes": block["has_editorial_notes"],
                "quote_in_angle_quotes": quote_in_angle_quotes(text, quote),
            }

    target_context = cache.get(target_boe_id)
    if target_context is not None:
        desig = int(row.get("target_desig") or 0)
        matching = matching_blocks_for(target_context, desig, 250)
        context["target_law"] = {
            **law_summary(target_context, target_boe_id, row.get("target_titulo", "")),
            "total_blocks": len(target_context["entries"]),
            "matching_blocks": matching,
            "nearby_blocks": nearby_blocks_for(target_context, desig, matching),
        }
    return context


def duplicate_xml_context(row: dict, cache: LawCache) -> dict:
    boe_id = row.get("boe_id", "")
    context = cache.get(boe_id)
    desig = int(row.get("desig") or 0)
    if context is None:
        return {
            "law": law_summary(None, boe_id, row.get("titulo", "")),
            "matching_blocks": [],
        }
    matching = []
    for entry in context["entries"]:
        if entry["desig"] != desig:
            continue
        matching.append(
            {
                "index": entry["index"],
                "block_id": entry["block_id"],
                "titulo": entry["titulo"],
                "tipo": entry["tipo"],
                "active": entry["active"],
                "last_version_vigencia": entry["last_version_vigencia"],
                "prev_heading_titulo": prev_heading_titulo(context["entries"], entry["index"]),
                "snippet": entry["text"][:350],
            }
        )
    return {
        "law": {
            **law_summary(context, boe_id, row.get("titulo", "")),
            "total_blocks": len(context["entries"]),
        },
        "matching_blocks": matching,
    }


def category_strata(rows: list[dict], category: str) -> dict[str, int]:
    function = STRATUM_FUNCTIONS[category]
    return dict(sorted(collections.Counter(function(row) for row in rows).items()))


def results_fecha_corte(results_dir: str) -> str:
    """Fecha de corte compacta publicada en ``results/`` cuando el manifiesto no la trae."""
    for name in ("metadata.json", "counts.json"):
        path = os.path.join(results_dir, name)
        if not os.path.isfile(path):
            continue
        with open(path, "r", encoding="utf-8") as handle:
            payload = json.load(handle)
        fecha = compact_date(str(payload.get("fecha_corte") or ""))
        if fecha:
            return fecha
    return ""


def build_audit(
    results_dir: str,
    boe_dir: str,
    manifest_path: str,
    split: str,
    seed: int,
    per_category: int,
    output_dir: str,
) -> dict:
    with open(manifest_path, "r", encoding="utf-8") as handle:
        manifest = json.load(handle)
    fecha_corte = compact_date(manifest.get("fecha_corte") or "") or results_fecha_corte(
        results_dir
    )
    cache = LawCache(boe_dir, fecha_corte)

    result_manifest = {
        "generated_by": "tools/sample_audit.py",
        "split_salt": SPLIT_SALT,
        "parameters": {
            "split": split,
            "seed": seed,
            "per_category": per_category,
            "output_dir": output_dir.replace(os.sep, "/"),
        },
        "categories": {},
        "totals": {"population_total": 0, "sample_total": 0},
    }

    os.makedirs(output_dir, exist_ok=True)
    for category in sorted(CATEGORIES):
        rows = read_category_rows(results_dir, category)
        split_totals = collections.Counter(
            split_for_law(law_key_for_row(category, row)) for row in rows
        )
        population_strata = {
            current_split: category_strata(
                [
                    row
                    for row in rows
                    if split_for_law(law_key_for_row(category, row)) == current_split
                ],
                category,
            )
            for current_split in ("dev", "holdout")
        }
        sampled = sample_category(category, rows, split, per_category, seed)
        cases = []
        for position, row in enumerate(sampled, start=1):
            case = {"case_id": f"{category}-{split}-{position:03d}", **row}
            case["xml_context"] = (
                duplicate_xml_context(row, cache)
                if category == "duplicate"
                else citation_xml_context(row, cache)
            )
            cases.append(case)

        payload = {
            "metadata": {
                "category": category,
                "source": f"results/{CATEGORIES[category]['file']}",
                "split": split,
                "seed": seed,
                "per_category": per_category,
                "split_salt": SPLIT_SALT,
                "population_total": len(rows),
                "split_total": split_totals.get(split, 0),
                "sample_size": len(cases),
                "strata": dict(
                    sorted(collections.Counter(STRATUM_FUNCTIONS[category](row) for row in sampled).items())
                ),
                "population_strata": population_strata,
            },
            "cases": cases,
        }
        write_json(os.path.join(output_dir, f"{category}.json"), payload)

        result_manifest["categories"][category] = {
            "source": payload["metadata"]["source"],
            "population_total": len(rows),
            "split_totals": {
                "dev": split_totals.get("dev", 0),
                "holdout": split_totals.get("holdout", 0),
            },
            "sample_size": len(cases),
            "strata": payload["metadata"]["strata"],
            "population_strata": population_strata,
        }
        result_manifest["totals"]["population_total"] += len(rows)
        result_manifest["totals"]["sample_total"] += len(cases)
        print(
            f"{category}: {len(cases)} casos de {split_totals.get(split, 0)} "
            f"en el split {split} (poblacion {len(rows)})",
            flush=True,
        )

    write_json(os.path.join(output_dir, "manifest.json"), result_manifest)
    print(f"Manifiesto: {os.path.join(output_dir, 'manifest.json')}", flush=True)
    return result_manifest


def write_json(path: str, payload: dict) -> None:
    directory = os.path.dirname(path)
    if directory:
        os.makedirs(directory, exist_ok=True)
    tmp_path = f"{path}.tmp"
    with open(tmp_path, "w", encoding="utf-8", newline="\n") as handle:
        json.dump(payload, handle, ensure_ascii=False, sort_keys=True, indent=2)
        handle.write("\n")
    os.replace(tmp_path, path)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Muestreo estratificado de auditoria")
    parser.add_argument("--split", choices=("dev", "holdout"), default="dev")
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED)
    parser.add_argument("--per-category", type=int, default=DEFAULT_PER_CATEGORY)
    parser.add_argument("--output-dir", default=None)
    parser.add_argument("--results-dir", default="results")
    parser.add_argument("--boe-dir", default=os.path.join("src-data", "boe"))
    parser.add_argument("--manifest", default=os.path.join("src-data", "manifest.json"))
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    output_dir = args.output_dir or os.path.join("src-data", "audit", args.split)
    build_audit(
        results_dir=args.results_dir,
        boe_dir=args.boe_dir,
        manifest_path=args.manifest,
        split=args.split,
        seed=args.seed,
        per_category=args.per_category,
        output_dir=output_dir,
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
