#!/usr/bin/env python3
"""Exportacion determinista de resultados agregados del corpus BOE.

Lee los artefactos intermedios (``manifest.json``, ``catalog-state.json``,
``parsed_corpus.json`` y ``gen_summary.json``) y escribe en ``results/``:

- ``counts.json``: recuentos autocontenidos con el invariante contable.
- CSVs de citas colgantes, citas hacia normas inactivas, designaciones
  duplicadas, relaciones de Capa A inactivas y citas no resueltas.
- ``metadata.json``: procedencia, versiones, hashes de entrada y hashes de
  cada artefacto generado.

La salida es determinista: orden estable, UTF-8 sin BOM, saltos ``\\n`` y
compresion gzip sin marca de tiempo. Si el invariante contable no cuadra al
100 por 100, el script termina con codigo distinto de cero y no escribe
resultados parciales.

Solo biblioteca estandar de Python.
"""

from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import codec  # noqa: E402
from generate_lean import (  # noqa: E402
    LAYER_A_CATEGORIES,
    LAYER_B_CATEGORIES,
    OBLIGATION_KINDS,
)

DEFAULT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BOE_URL_TEMPLATE = "https://www.boe.es/buscar/act.php?id={boe_id}"
BUILD_JOBS_PATTERN = re.compile(r"\((\d+) jobs\)")
GZIP_THRESHOLD_CSV = "unresolved-refs.csv"

KIND_LABELS = {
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
}

SUFFIX_LABELS = {
    0: "",
    1: "bis",
    2: "ter",
    3: "quater",
    4: "quinque",
    5: "sexies",
    6: "septies",
    7: "octies",
    8: "nonies",
    9: "decies",
    10: "undecies",
    11: "duodecies",
    12: "terdecies",
    13: "quaterdecies",
    14: "quindecies",
    15: "sexdecies",
    16: "septdecies",
    17: "octodecies",
    18: "novodecies",
    19: "vicies",
    20: "unvicies",
    21: "duovicies",
    22: "tervicies",
    23: "quatervicies",
    24: "quinvicies",
    25: "sexvicies",
    26: "septvicies",
    27: "octovicies",
    28: "nonvicies",
    29: "novovicies",
    30: "tricies",
    31: "untricies",
    32: "duotricies",
}

LAYER_A_GROUPS = {
    "valid_law_target": ("resolved", "layer_a_valid_law_target"),
    "external_not_in_corpus": ("resolved", "layer_a_external_not_in_corpus"),
    "inactive_law": ("structural_observations", "layer_a_inactive_law"),
    "outgoing_from_inactive_law": ("structural_observations", "layer_a_outgoing_from_inactive_law"),
    "unresolved_missing_target": ("unresolved", "layer_a_unresolved_missing_target"),
}

LAYER_B_GROUPS = {
    "valid": ("resolved", "layer_b_valid"),
    "inactive_law": ("structural_observations", "layer_b_inactive_law"),
    "inactive_law_block": ("structural_observations", "layer_b_inactive_law_block"),
    "inactive_block": ("structural_observations", "layer_b_inactive_block"),
    "outgoing_from_inactive_law": (
        "structural_observations",
        "layer_b_outgoing_from_inactive_law",
    ),
    "dangling": ("proved_findings", "layer_b_dangling"),
    "unresolved_external": ("unresolved", "layer_b_unresolved_external"),
    "unresolved_ambiguous": ("unresolved", "layer_b_unresolved_ambiguous"),
}


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: str) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def json_bytes(payload: dict) -> bytes:
    return (json.dumps(payload, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode(
        "utf-8"
    )


def boe_url(boe_id: str) -> str:
    return BOE_URL_TEMPLATE.format(boe_id=boe_id) if boe_id else ""


def compact_date(value: str) -> str:
    return re.sub(r"\D", "", value or "")[:8]


def iso_fecha_corte(catalog: dict, manifest: dict, parsed: dict, summary: dict) -> str:
    """Devuelve ``fecha_corte`` en formato ISO consistente a partir de los artefactos."""
    for source in (catalog, manifest, parsed, summary):
        raw = str(source.get("fecha_corte") or "").strip()
        if re.match(r"^\d{4}-\d{2}-\d{2}", raw):
            return raw
    for source in (catalog, manifest, parsed, summary):
        compact = compact_date(str(source.get("fecha_corte") or ""))
        if len(compact) == 8:
            return f"{compact[:4]}-{compact[4:6]}-{compact[6:8]}"
    return ""


def catalog_state_ids(catalog: dict) -> list[str]:
    """Identificadores estatales listados en ``catalog-state.json``."""
    ids: list[str] = []
    for item in catalog.get("items") or []:
        if not isinstance(item, dict):
            continue
        ambito = item.get("ambito")
        if isinstance(ambito, dict) and str(ambito.get("codigo", "")).strip() != "1":
            continue
        boe_id = str(item.get("identificador") or "").strip()
        if boe_id:
            ids.append(boe_id)
    return ids


def check_download_complete(manifest: dict, catalog: dict) -> list[str]:
    """Exige una descarga completa y coherente antes de publicar artefactos."""
    errors: list[str] = []
    total_errors = manifest.get("total_errors", 0)
    if not isinstance(total_errors, int) or isinstance(total_errors, bool) or total_errors != 0:
        errors.append(f"manifest: total_errors={total_errors!r}; se exige el entero 0")

    laws = manifest.get("laws")
    laws = laws if isinstance(laws, list) else []
    for key in ("total_ok", "total_requested"):
        value = manifest.get(key)
        if not isinstance(value, int) or isinstance(value, bool) or value != len(laws):
            errors.append(
                f"manifest: {key}={value!r} no coincide con las {len(laws)} normas descargadas"
            )

    law_ids = {str(law.get("boe_id") or "") for law in laws if isinstance(law, dict)}
    missing = sorted(set(catalog_state_ids(catalog)) - law_ids)
    if missing:
        errors.append(
            f"catalog_state: {len(missing)} normas estatales sin descargar "
            f"(por ejemplo {missing[:5]})"
        )
    catalog_total = catalog.get("total")
    if (
        isinstance(catalog_total, int)
        and not isinstance(catalog_total, bool)
        and catalog_total != len(law_ids)
    ):
        errors.append(
            f"catalog_state: total={catalog_total} pero el manifiesto tiene {len(law_ids)} normas"
        )
    return errors


def _resolve_tool(name: str) -> str | None:
    found = shutil.which(name)
    if found:
        return found
    elan_home = os.environ.get("ELAN_HOME", "").strip()
    if elan_home:
        for candidate in (name, f"{name}.exe"):
            path = os.path.join(elan_home, "bin", candidate)
            if os.path.isfile(path):
                return path
    return None


def _command_first_line(cmd: list[str], cwd: str) -> str | None:
    executable = _resolve_tool(cmd[0])
    if not executable:
        return None
    try:
        proc = subprocess.run(
            [executable, *cmd[1:]],
            cwd=cwd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=5,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if proc.returncode != 0:
        return None
    for line in proc.stdout.splitlines():
        stripped = line.strip()
        if stripped:
            return stripped
    return None


def detect_toolchain(root: str, bench_environment: dict) -> dict[str, str | None]:
    """Obtiene versiones de Lean y Lake del entorno, con ``bench-scale.json`` como respaldo."""
    toolchain_path = os.path.join(root, "lean-toolchain")
    lean_toolchain = None
    if os.path.isfile(toolchain_path):
        with open(toolchain_path, "r", encoding="utf-8") as handle:
            lean_toolchain = handle.read().strip() or None

    lean_version = _command_first_line(["lean", "--version"], cwd=root)
    if not lean_version and lean_toolchain:
        lean_version = lean_toolchain.split(":")[-1] or None
    if not lean_version:
        lean_version = bench_environment.get("lean_toolchain", "").split(":")[-1] or None

    lake_version = _command_first_line(["lake", "--version"], cwd=root)
    if not lake_version:
        lake_version = bench_environment.get("lake_version") or None

    return {
        "lean_toolchain": lean_toolchain,
        "lean_version": lean_version,
        "lake_version": lake_version,
    }


def desig_label(desig: int) -> str:
    kind = codec.desig_kind(desig)
    num = codec.desig_num(desig)
    suffix = codec.desig_suffix(desig)
    sub = codec.desig_sub(desig)
    letter = codec.desig_letter(desig)
    base = KIND_LABELS.get(kind, "otro")
    if kind == 12:
        return base
    text = base if num == 0 else f"{base} {num}"
    suffix_label = SUFFIX_LABELS.get(suffix)
    if suffix_label is None:
        suffix_label = f"sufijo{suffix}"
    if suffix_label:
        text += f" {suffix_label}"
    if sub:
        text += f".{sub}"
    if letter:
        if letter == 27:
            letter_text = "ñ"
        elif 1 <= letter <= 26:
            letter_text = chr(96 + letter)
        else:
            letter_text = f"n{letter}"
        text += f" {letter_text}"
    return text


def source_block_id(entry: dict) -> str:
    """Identificador XML del bloque de origen de la cita."""
    return str(entry.get("block_id") or "")


def csv_bytes(header: list[str], rows: list[list[str]]) -> bytes:
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer, lineterminator="\n", quoting=csv.QUOTE_MINIMAL)
    writer.writerow(header)
    for row in rows:
        writer.writerow(row)
    return buffer.getvalue().encode("utf-8")


def gzip_bytes(data: bytes) -> bytes:
    buffer = io.BytesIO()
    with gzip.GzipFile(fileobj=buffer, mode="wb", mtime=0) as handle:
        handle.write(data)
    return buffer.getvalue()


def write_bytes(path: str, data: bytes) -> None:
    directory = os.path.dirname(path)
    if directory:
        os.makedirs(directory, exist_ok=True)
    tmp_path = f"{path}.tmp"
    with open(tmp_path, "wb") as handle:
        handle.write(data)
    os.replace(tmp_path, path)


def layer_breakdown(layer: dict, categories: tuple[str, ...], label: str, errors: list[str]) -> dict[str, int]:
    entries = layer.get("entries", [])
    computed = {name: 0 for name in categories}
    for entry in entries:
        category = entry.get("category")
        if category not in computed:
            errors.append(f"{label}: categoria desconocida {category!r}")
            continue
        computed[category] += 1
    total = layer.get("total_extracted", 0)
    if len(entries) != total:
        errors.append(
            f"{label}: total_extracted={total} no coincide con {len(entries)} entradas"
        )
    if sum(computed.values()) != total:
        errors.append(
            f"{label}: la suma por categorias ({sum(computed.values())}) no cuadra "
            f"con total_extracted ({total})"
        )
    declared = layer.get("categories", {})
    for name in categories:
        if declared.get(name, 0) != computed[name]:
            errors.append(
                f"{label}: categoria {name} declarada {declared.get(name, 0)} "
                f"pero contada {computed[name]}"
            )
    return computed


def group_counts(detail: dict[str, int], mapping: dict[str, tuple[str, str]], errors: list[str]) -> dict:
    groups: dict[str, dict[str, int]] = {
        "resolved": {},
        "structural_observations": {},
        "proved_findings": {},
        "unresolved": {},
    }
    assigned: set[str] = set()
    for category, (group, key) in mapping.items():
        if category in assigned:
            errors.append(f"categoria {category} asignada a mas de un grupo")
            continue
        assigned.add(category)
        if key in groups[group]:
            errors.append(f"clave de grupo duplicada {key}")
        groups[group][key] = detail.get(category, 0)
    missing = set(detail) - assigned
    if missing:
        errors.append(f"categorias sin grupo: {sorted(missing)}")
    return groups


def collect_eslaw_theorems(root: str) -> int:
    try:
        import verify_build  # noqa: PLC0415
    except ImportError:
        return 0
    return len(verify_build.collect_eslaw_theorems(root))


def law_lookup(laws: list[dict]) -> dict[int, dict]:
    return {law["law_id"]: law for law in laws}


def law_ref(law: dict | None) -> tuple[str, str]:
    if not law:
        return "", ""
    return law.get("boe_id", ""), law.get("titulo", "")


def citation_row(entry: dict, laws_by_id: dict[int, dict], include_category: bool) -> list[str]:
    source_law = laws_by_id.get(entry.get("source_law"))
    source_boe_id, source_titulo = law_ref(source_law)
    target_law = laws_by_id.get(entry.get("target_law"))
    target_boe_id, target_titulo = law_ref(target_law)
    desig = int(entry.get("desig") or 0)
    row = [
        source_boe_id,
        source_titulo,
        source_block_id(entry),
        entry.get("block_titulo", ""),
        target_boe_id,
        target_titulo,
        str(desig),
        desig_label(desig),
        entry.get("text", ""),
        boe_url(source_boe_id),
        boe_url(target_boe_id),
    ]
    if include_category:
        row.insert(0, entry.get("category", ""))
    return row


def sort_key(entry: dict, laws_by_id: dict[int, dict]) -> tuple:
    source = laws_by_id.get(entry.get("source_law"), {})
    target = laws_by_id.get(entry.get("target_law"), {})
    return (
        source.get("boe_id", ""),
        int(entry.get("source_law") or 0),
        entry.get("block_id") or "",
        entry.get("block_titulo", ""),
        target.get("boe_id", ""),
        int(entry.get("target_law") or -1),
        int(entry.get("desig") or 0),
        entry.get("text", ""),
    )


def build_counts(manifest: dict, catalog: dict, parsed: dict, summary: dict, theorems_eslaw: int, errors: list[str]) -> dict:
    laws = parsed.get("laws", [])
    laws_by_id = law_lookup(laws)
    manifest_laws = manifest.get("laws", [])
    summary_counts = summary.get("counts", {})

    date_sources = {
        "manifest": compact_date(str(manifest.get("fecha_corte") or "")),
        "parsed_corpus": compact_date(str(parsed.get("fecha_corte") or "")),
        "gen_summary": compact_date(str(summary.get("fecha_corte") or "")),
    }
    catalog_date = compact_date(str(catalog.get("fecha_corte") or ""))
    if catalog_date:
        date_sources["catalog_state"] = catalog_date
    if any(len(value) != 8 for value in date_sources.values()):
        errors.append(f"fecha_corte invalida o ausente en artefactos: {date_sources}")
    elif len(set(date_sources.values())) > 1:
        errors.append(f"fecha_corte inconsistente entre artefactos: {date_sources}")

    status_counts = {"vigentes": 0, "derogadas": 0, "anuladas": 0, "vigencia_agotada": 0}
    for law in manifest_laws:
        if law.get("estatus_anulacion") == "S":
            status_counts["anuladas"] += 1
        elif law.get("estatus_derogacion") == "S":
            status_counts["derogadas"] += 1
        elif law.get("vigencia_agotada") == "S":
            status_counts["vigencia_agotada"] += 1
        else:
            status_counts["vigentes"] += 1

    parsed_status_map = {
        "active": "vigentes",
        "repealed": "derogadas",
        "annulled": "anuladas",
        "expired": "vigencia_agotada",
    }
    parsed_status_counts = {"vigentes": 0, "derogadas": 0, "anuladas": 0, "vigencia_agotada": 0}
    for law in laws:
        raw_status = law.get("status")
        mapped = parsed_status_map.get(raw_status)
        if mapped is None:
            errors.append(f"norma {law.get('boe_id', '')}: estado desconocido {raw_status!r}")
            continue
        parsed_status_counts[mapped] += 1

    laws_total = len(laws)
    laws_active = parsed_status_counts["vigentes"]
    blocks_total = sum(len(law.get("blocks", [])) for law in laws)
    blocks_active = sum(
        1 for law in laws for block in law.get("blocks", []) if block.get("active")
    )
    duplicates_unique = sum(len(law.get("duplicates", [])) for law in laws)
    duplicates_appearances = sum(
        duplicate.get("count", 0) for law in laws for duplicate in law.get("duplicates", [])
    )
    headings_unique = sum(len(law.get("heading_duplicates", [])) for law in laws)
    headings_appearances = sum(
        duplicate.get("count", 0) for law in laws for duplicate in law.get("heading_duplicates", [])
    )

    if laws_total != len(manifest_laws):
        errors.append(
            f"normas: parsed_corpus tiene {laws_total} pero el manifiesto {len(manifest_laws)}"
        )
    for status_name in ("vigentes", "derogadas", "anuladas", "vigencia_agotada"):
        if status_counts[status_name] != parsed_status_counts[status_name]:
            errors.append(
                f"estado {status_name}: manifiesto {status_counts[status_name]} frente "
                f"parsed_corpus {parsed_status_counts[status_name]}"
            )
    if sum(status_counts.values()) != laws_total:
        errors.append("estados del manifiesto no suman el total de normas")

    for key, value in (
        ("laws_total", laws_total),
        ("laws_active", laws_active),
        ("laws_inactive", laws_total - laws_active),
        ("blocks_total", blocks_total),
        ("blocks_active", blocks_active),
        ("blocks_inactive", blocks_total - blocks_active),
        ("duplicates_unique", duplicates_unique),
        ("duplicates_appearances", duplicates_appearances),
        ("heading_duplicates_unique", headings_unique),
        ("heading_duplicates_appearances", headings_appearances),
    ):
        if summary_counts.get(key) != value:
            errors.append(
                f"resumen: {key}={summary_counts.get(key)} pero parsed_corpus={value}"
            )

    layer_a = layer_breakdown(parsed["layer_a"], LAYER_A_CATEGORIES, "Capa A", errors)
    layer_b = layer_breakdown(parsed["layer_b"], LAYER_B_CATEGORIES, "Capa B", errors)
    if summary_counts.get("layer_a_total") != parsed["layer_a"].get("total_extracted"):
        errors.append("resumen: layer_a_total no coincide con parsed_corpus")
    if summary_counts.get("layer_b_total") != parsed["layer_b"].get("total_extracted"):
        errors.append("resumen: layer_b_total no coincide con parsed_corpus")
    for name in LAYER_A_CATEGORIES:
        if summary_counts.get("layer_a_categories", {}).get(name, 0) != layer_a[name]:
            errors.append(f"resumen: categoria Capa A {name} no coincide con parsed_corpus")
    for name in LAYER_B_CATEGORIES:
        if summary_counts.get("layer_b_categories", {}).get(name, 0) != layer_b[name]:
            errors.append(f"resumen: categoria Capa B {name} no coincide con parsed_corpus")

    obligation_counts = {
        kind: len(summary.get("obligations", {}).get(kind, [])) for kind in OBLIGATION_KINDS
    }
    theorem_counts = {kind: 0 for kind in OBLIGATION_KINDS}
    for theorem in summary.get("theorems", []):
        kind = theorem.get("kind")
        if kind not in theorem_counts:
            errors.append(f"teorema con tipo desconocido: {kind!r}")
            continue
        theorem_counts[kind] += theorem.get("count", 0)
    for kind in OBLIGATION_KINDS:
        if theorem_counts[kind] != obligation_counts[kind]:
            errors.append(
                f"obligaciones {kind}: teoremas suman {theorem_counts[kind]} pero "
                f"el resumen declara {obligation_counts[kind]}"
            )

    groups_a = group_counts(layer_a, LAYER_A_GROUPS, errors)
    groups_b = group_counts(layer_b, LAYER_B_GROUPS, errors)
    merged_groups = {
        group: {**groups_a[group], **groups_b[group]}
        for group in ("resolved", "structural_observations", "proved_findings", "unresolved")
    }
    merged_groups["proved_findings"]["precept_duplicates"] = {
        "unique": duplicates_unique,
        "appearances": duplicates_appearances,
    }
    merged_groups["structural_observations"]["heading_duplicates"] = {
        "unique": headings_unique,
        "appearances": headings_appearances,
    }

    return {
        "fecha_corte": iso_fecha_corte(catalog, manifest, parsed, summary),
        "laws": {
            "total": laws_total,
            "active": laws_active,
            "inactive": laws_total - laws_active,
            "by_status": status_counts,
        },
        "blocks": {
            "total": blocks_total,
            "active": blocks_active,
            "inactive": blocks_total - blocks_active,
        },
        "duplicates": {
            "precepts_unique": duplicates_unique,
            "precepts_appearances": duplicates_appearances,
            "headings_unique": headings_unique,
            "headings_appearances": headings_appearances,
        },
        "layer_a": {
            "total_extracted": parsed["layer_a"].get("total_extracted", 0),
            "categories": layer_a,
        },
        "layer_b": {
            "total_extracted": parsed["layer_b"].get("total_extracted", 0),
            "categories": layer_b,
        },
        "lean_obligations": {
            "by_kind": obligation_counts,
            "total": sum(obligation_counts.values()),
            "theorems_gen": len(summary.get("theorems", [])),
            "theorems_eslaw": theorems_eslaw,
            "shards_index": len(summary.get("index_shards", [])),
            "shards_proofs": len(summary.get("proof_shards", [])),
        },
        "resolved": merged_groups["resolved"],
        "structural_observations": merged_groups["structural_observations"],
        "proved_findings": merged_groups["proved_findings"],
        "unresolved": merged_groups["unresolved"],
    }


def build_csvs(parsed: dict) -> dict[str, tuple[list[str], list[list[str]]]]:
    laws = parsed.get("laws", [])
    laws_by_id = law_lookup(laws)
    layer_b = parsed.get("layer_b", {}).get("entries", [])
    layer_a = parsed.get("layer_a", {}).get("entries", [])

    citation_header = [
        "source_boe_id",
        "source_titulo",
        "source_block_id",
        "source_block_titulo",
        "target_boe_id",
        "target_titulo",
        "target_desig",
        "target_desig_label",
        "quote",
        "boe_url",
        "target_boe_url",
    ]
    category_header = ["category", *citation_header]

    dangling = [
        entry for entry in layer_b if entry.get("category") == "dangling"
    ]
    dangling.sort(key=lambda entry: sort_key(entry, laws_by_id))
    dangling_rows = [citation_row(entry, laws_by_id, False) for entry in dangling]

    inactive = [
        entry
        for entry in layer_b
        if entry.get("category") in {"inactive_law", "inactive_law_block", "inactive_block"}
    ]
    inactive.sort(key=lambda entry: (entry.get("category", ""), *sort_key(entry, laws_by_id)))
    inactive_rows = [citation_row(entry, laws_by_id, True) for entry in inactive]

    unresolved = [
        entry
        for entry in layer_b
        if entry.get("category") in {"unresolved_external", "unresolved_ambiguous"}
    ]
    unresolved.sort(key=lambda entry: (entry.get("category", ""), *sort_key(entry, laws_by_id)))
    unresolved_rows = []
    for entry in unresolved:
        row = citation_row(entry, laws_by_id, True)
        row.append(entry.get("resolution", ""))
        unresolved_rows.append(row)

    duplicate_header = [
        "boe_id",
        "titulo",
        "desig",
        "desig_label",
        "count",
        "block_ids",
        "xml_block_ids",
        "boe_url",
    ]
    duplicate_rows: list[list[str]] = []
    for law in sorted(laws, key=lambda item: (item.get("boe_id", ""), item.get("law_id", 0))):
        law_blocks = law.get("blocks", [])
        for duplicate in law.get("duplicates", []):
            positions = duplicate.get("positions", [])
            block_ids = ";".join(
                f"c{position.get('chunk', 0)}:b{position.get('block', 0)}"
                for position in positions
            )
            xml_block_ids = ";".join(
                str(law_blocks[position["index"]].get("id") or "")
                if isinstance(position.get("index"), int) and 0 <= position["index"] < len(law_blocks)
                else ""
                for position in positions
            )
            desig = int(duplicate.get("desig") or 0)
            duplicate_rows.append(
                [
                    law.get("boe_id", ""),
                    law.get("titulo", ""),
                    str(desig),
                    desig_label(desig),
                    str(duplicate.get("count", 0)),
                    block_ids,
                    xml_block_ids,
                    boe_url(law.get("boe_id", "")),
                ]
            )
    duplicate_rows.sort(key=lambda row: (row[0], int(row[2]), row[5]))

    capa_a_header = [
        "source_boe_id",
        "source_titulo",
        "target_boe_id",
        "target_titulo",
        "relation_code",
        "relation_text",
        "quote",
        "boe_url",
        "target_boe_url",
    ]
    capa_a_inactive = [entry for entry in layer_a if entry.get("category") == "inactive_law"]
    capa_a_inactive.sort(
        key=lambda entry: (
            law_ref(laws_by_id.get(entry.get("source_law")))[0],
            int(entry.get("source_law") or 0),
            law_ref(laws_by_id.get(entry.get("target_law")))[0],
            entry.get("target_boe_id", ""),
            entry.get("relation_code", ""),
            entry.get("text", ""),
        )
    )
    capa_a_rows = []
    for entry in capa_a_inactive:
        source_boe_id, source_titulo = law_ref(laws_by_id.get(entry.get("source_law")))
        target_law = laws_by_id.get(entry.get("target_law"))
        target_boe_id = entry.get("target_boe_id") or law_ref(target_law)[0]
        target_titulo = law_ref(target_law)[1]
        capa_a_rows.append(
            [
                source_boe_id,
                source_titulo,
                target_boe_id,
                target_titulo,
                entry.get("relation_code", ""),
                entry.get("relation", ""),
                entry.get("text", ""),
                boe_url(source_boe_id),
                boe_url(target_boe_id),
            ]
        )

    return {
        "dangling-refs.csv": (citation_header, dangling_rows),
        "inactive-refs.csv": (category_header, inactive_rows),
        "duplicate-designations.csv": (duplicate_header, duplicate_rows),
        "capa-a-inactive.csv": (capa_a_header, capa_a_rows),
        "unresolved-refs.csv": ([*category_header, "reason"], unresolved_rows),
    }


def build_artifact(path: str, format_name: str, data: bytes, rows: int | None) -> dict:
    return {
        "path": path.replace(os.sep, "/"),
        "format": format_name,
        "rows": rows,
        "size_bytes": len(data),
        "sha256": sha256_bytes(data),
    }


def run_export(args: argparse.Namespace) -> int:
    errors: list[str] = []
    with open(args.manifest, "r", encoding="utf-8") as handle:
        manifest = json.load(handle)
    with open(args.catalog, "r", encoding="utf-8") as handle:
        catalog = json.load(handle)
    with open(args.summary, "r", encoding="utf-8") as handle:
        summary = json.load(handle)
    with open(args.parsed, "r", encoding="utf-8") as handle:
        parsed = json.load(handle)

    download_errors = check_download_complete(manifest, catalog)
    if download_errors:
        for error in download_errors:
            print(f"ERROR: {error}", file=sys.stderr)
        print(
            f"EXPORTACION ABORTADA: {len(download_errors)} errores de descarga incompleta",
            file=sys.stderr,
        )
        return 1

    verify_data: dict = {}
    if args.verify_json:
        with open(args.verify_json, "r", encoding="utf-8") as handle:
            verify_data = json.load(handle)
    theorems_eslaw = verify_data.get("theorems_eslaw")
    if theorems_eslaw is None:
        theorems_eslaw = collect_eslaw_theorems(args.root)

    counts = build_counts(manifest, catalog, parsed, summary, int(theorems_eslaw), errors)
    csvs = build_csvs(parsed)

    if errors:
        for error in errors:
            print(f"ERROR: {error}", file=sys.stderr)
        print(
            f"EXPORTACION ABORTADA: {len(errors)} errores del invariante contable",
            file=sys.stderr,
        )
        return 1

    out_dir = os.path.abspath(args.out_dir)
    os.makedirs(out_dir, exist_ok=True)
    max_plain_bytes = int(float(args.max_plain_csv_mb) * 1024 * 1024)

    artifacts: list[dict] = []
    counts_data = json_bytes(counts)
    counts_path = os.path.join(out_dir, "counts.json")
    write_bytes(counts_path, counts_data)
    artifacts.append(build_artifact(os.path.relpath(counts_path, args.root), "json", counts_data, None))

    for name, (header, rows) in csvs.items():
        data = csv_bytes(header, rows)
        plain_path = os.path.join(out_dir, name)
        gz_path = plain_path + ".gz"
        if name == GZIP_THRESHOLD_CSV and len(data) > max_plain_bytes:
            compressed = gzip_bytes(data)
            write_bytes(gz_path, compressed)
            if os.path.exists(plain_path):
                os.remove(plain_path)
            artifacts.append(
                build_artifact(os.path.relpath(gz_path, args.root), "csv.gz", compressed, len(rows))
            )
        else:
            write_bytes(plain_path, data)
            if os.path.exists(gz_path):
                os.remove(gz_path)
            artifacts.append(
                build_artifact(os.path.relpath(plain_path, args.root), "csv", data, len(rows))
            )

    build_log_artifact = None
    build_log_jobs = None
    if os.path.isfile(args.build_log):
        with open(args.build_log, "rb") as handle:
            log_data = handle.read()
        matches = BUILD_JOBS_PATTERN.findall(log_data.decode("utf-8", errors="replace"))
        build_log_jobs = int(matches[-1]) if matches else None
        build_log_artifact = build_artifact(
            os.path.relpath(os.path.abspath(args.build_log), args.root), "txt", log_data, None
        )
        artifacts.append(build_log_artifact)

    bench_artifact = None
    if args.bench and os.path.isfile(args.bench):
        with open(args.bench, "rb") as handle:
            bench_data = handle.read()
        bench_artifact = build_artifact(
            os.path.relpath(os.path.abspath(args.bench), args.root), "json", bench_data, None
        )
        artifacts.append(bench_artifact)

    audit_summary = os.path.join(out_dir, "audit-summary.json")
    if os.path.isfile(audit_summary):
        with open(audit_summary, "rb") as handle:
            audit_data = handle.read()
        artifacts.append(
            build_artifact(
                os.path.relpath(os.path.abspath(audit_summary), args.root), "json", audit_data, None
            )
        )

    bench_environment: dict = {}
    if args.bench and os.path.isfile(args.bench):
        try:
            with open(args.bench, "r", encoding="utf-8") as handle:
                bench_environment = json.load(handle).get("environment", {})
        except (OSError, ValueError, AttributeError):
            bench_environment = {}

    toolchain = detect_toolchain(args.root, bench_environment)

    inputs = {
        "catalog_state": args.catalog,
        "manifest": args.manifest,
        "parsed_corpus": args.parsed,
        "gen_summary": args.summary,
    }
    inputs_sha256 = {}
    for key, path in inputs.items():
        if os.path.isfile(path):
            inputs_sha256[key] = sha256_file(path)
        else:
            inputs_sha256[key] = None

    pagination = catalog.get("pagination", {})
    metadata = {
        "fecha_corte": counts["fecha_corte"],
        "toolchain": toolchain,
        "catalog": {
            "pages_fetched": pagination.get("pages_fetched"),
            "page_limit": pagination.get("page_limit"),
            "total_catalog_records": pagination.get("total_catalog_records"),
            "state_laws_total": catalog.get("total"),
            "duplicates_skipped": pagination.get("duplicates_skipped"),
        },
        "manifest": {
            "mode": manifest.get("mode"),
            "source_api": manifest.get("source_api"),
            "total_requested": manifest.get("total_requested"),
            "total_ok": manifest.get("total_ok"),
            "total_errors": manifest.get("total_errors"),
            "missing_analisis_count": manifest.get("missing_analisis_count"),
        },
        "build_log": {
            "path": build_log_artifact["path"] if build_log_artifact else None,
            "jobs": build_log_jobs,
            "size_bytes": build_log_artifact["size_bytes"] if build_log_artifact else None,
            "sha256": build_log_artifact["sha256"] if build_log_artifact else None,
        },
        "inputs_sha256": inputs_sha256,
        "artifacts": sorted(artifacts, key=lambda item: item["path"]),
    }

    metadata_data = json_bytes(metadata)
    metadata_path = os.path.join(out_dir, "metadata.json")
    write_bytes(metadata_path, metadata_data)

    print(f"counts.json: {len(counts_data)} bytes", flush=True)
    for artifact in sorted(artifacts, key=lambda item: item["path"]):
        rows = f", {artifact['rows']} filas" if artifact["rows"] is not None else ""
        print(
            f"{artifact['path']}: {artifact['size_bytes']} bytes{rows} "
            f"sha256={artifact['sha256'][:12]}...",
            flush=True,
        )
    print(f"metadata.json: {len(metadata_data)} bytes", flush=True)
    print("EXPORTACION OK", flush=True)
    return 0


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Exporta resultados agregados del corpus BOE")
    parser.add_argument("--manifest", default=os.path.join("src-data", "manifest.json"))
    parser.add_argument("--catalog", default=os.path.join("src-data", "catalog-state.json"))
    parser.add_argument("--parsed", default=os.path.join("src-data", "parsed_corpus.json"))
    parser.add_argument("--summary", default=os.path.join("src-data", "gen_summary.json"))
    parser.add_argument("--build-log", default=os.path.join("results", "build-log.txt"))
    parser.add_argument("--bench", default=os.path.join("results", "bench-scale.json"))
    parser.add_argument("--out-dir", default="results")
    parser.add_argument("--max-plain-csv-mb", type=float, default=20.0)
    parser.add_argument("--verify-json", default=None)
    parser.add_argument("--root", default=DEFAULT_ROOT)
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    return run_export(parse_args(argv))


if __name__ == "__main__":
    sys.exit(main())
