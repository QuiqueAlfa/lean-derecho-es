#!/usr/bin/env python3
"""Generador determinista de ``Gen/`` a partir de ``parsed_corpus.json``.

Estructura generada:

- ``Gen/Index/Shard_XXXX.lean``: particiones completas de un grupo de normas
  (chunks de 64 ``BlockEntry``), sin importar otros shards.
- ``Gen/Proofs/Shard_YYYY.lean``: lotes de obligaciones agrupados por shard de
  indice destino; cada archivo importa ``EsLaw`` y un unico
  ``Gen.Index.Shard_XXXX``.
- ``Gen.lean``: paraguas que importa todos los shards.

Solo biblioteca estandar de Python. La emision es pura: mismas entradas,
mismas salidas.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

CHUNK_SIZE = 64
DEFAULT_INDEX_MAX_LAWS = 10
DEFAULT_INDEX_MAX_BLOCKS = 4000

VALID_BATCH = 200
SIMPLE_BATCH = 200
SCAN_BATCH = 40
SCAN_BATCH_LARGE = 25
LARGE_LAW_BLOCKS = 500

OBLIGATION_KINDS = (
    "valid",
    "inactive_law",
    "inactive_law_block",
    "inactive_block",
    "dangling",
    "duplicate",
)

LAYER_A_CATEGORIES = (
    "valid_law_target",
    "inactive_law",
    "external_not_in_corpus",
    "outgoing_from_inactive_law",
    "unresolved_missing_target",
)
LAYER_B_CATEGORIES = (
    "valid",
    "inactive_law",
    "inactive_law_block",
    "inactive_block",
    "dangling",
    "unresolved_external",
    "unresolved_ambiguous",
    "outgoing_from_inactive_law",
)


def _positions(law: dict) -> dict[int, list[dict]]:
    positions: dict[int, list[dict]] = {}
    for index, block in enumerate(law["blocks"]):
        positions.setdefault(block["desig"], []).append(
            {
                "index": index,
                "chunk": index // CHUNK_SIZE,
                "block": index % CHUNK_SIZE,
                "active": block["active"],
            }
        )
    return positions


def unique_obligations(corpus: dict) -> dict[str, dict[tuple, dict]]:
    """Obligaciones unicas deducidas de ``parsed_corpus.json``.

    Devuelve, por tipo, un diccionario ``clave -> testigo`` donde la clave es
    el destino unico y el testigo contiene las posiciones necesarias para
    emitir el lote Lean.
    """
    laws = {law["law_id"]: law for law in corpus["laws"]}
    blocks_by_law = {law_id: _positions(law) for law_id, law in laws.items()}
    law_blocks = {law_id: law["block_count"] for law_id, law in laws.items()}

    result: dict[str, dict[tuple, dict]] = {kind: {} for kind in OBLIGATION_KINDS}

    def add_valid(law_id: int, desig: int) -> None:
        entries = blocks_by_law.get(law_id, {}).get(desig, [])
        active = [entry for entry in entries if entry["active"]]
        if not active:
            raise ValueError(f"cita valida sin bloque activo: law={law_id} desig={desig}")
        entry = active[0]
        result["valid"][(law_id, desig)] = {
            "target_law": law_id,
            "desig": desig,
            "chunk": entry["chunk"],
            "block": entry["block"],
            "target_blocks": law_blocks[law_id],
        }

    def add_block_witness(kind: str, law_id: int, desig: int, want_active: bool | None) -> None:
        entries = blocks_by_law.get(law_id, {}).get(desig, [])
        if want_active is None:
            candidates = entries
        else:
            candidates = [entry for entry in entries if entry["active"] == want_active]
        if not candidates:
            raise ValueError(
                f"obligacion {kind} sin testigo: law={law_id} desig={desig} active={want_active}"
            )
        entry = candidates[0]
        result[kind][(law_id, desig)] = {
            "target_law": law_id,
            "desig": desig,
            "chunk": entry["chunk"],
            "block": entry["block"],
            "target_blocks": law_blocks[law_id],
        }

    for citation in corpus["layer_b"]["entries"]:
        category = citation["category"]
        target = citation["target_law"]
        if category == "valid":
            add_valid(target, citation["desig"])
        elif category == "inactive_law_block":
            add_block_witness("inactive_law_block", target, citation["desig"], None)
        elif category == "inactive_block":
            add_block_witness("inactive_block", target, citation["desig"], False)
        elif category == "dangling":
            result["dangling"][(target, citation["desig"])] = {
                "target_law": target,
                "desig": citation["desig"],
                "target_blocks": law_blocks[target],
            }
        elif category == "inactive_law":
            result["inactive_law"][(target,)] = {
                "target_law": target,
                "target_blocks": law_blocks[target],
            }
        elif category == "outgoing_from_inactive_law":
            continue
        elif category in {
            "unresolved_external",
            "unresolved_ambiguous",
        }:
            continue
        else:
            raise ValueError(f"categoria Capa B desconocida: {category}")

    for entry in corpus["layer_a"]["entries"]:
        if entry["category"] == "inactive_law":
            target = entry["target_law"]
            if target is None:
                raise ValueError("relacion Capa A inactiva sin target_law")
            result["inactive_law"][(target,)] = {
                "target_law": target,
                "target_blocks": law_blocks[target],
            }

    for law in corpus["laws"]:
        for duplicate in law["duplicates"]:
            entries = [entry for entry in duplicate["positions"] if entry.get("index") is not None]
            if len(entries) < 2:
                raise ValueError(
                    f"duplicado sin dos testigos: law={law['law_id']} desig={duplicate['desig']}"
                )
            result["duplicate"][(law["law_id"], duplicate["desig"])] = {
                "target_law": law["law_id"],
                "desig": duplicate["desig"],
                "chunk1": entries[0]["chunk"],
                "idx1": entries[0]["block"],
                "chunk2": entries[1]["chunk"],
                "idx2": entries[1]["block"],
                "target_blocks": law["block_count"],
            }

    for kind in OBLIGATION_KINDS:
        result[kind] = {key: result[kind][key] for key in sorted(result[kind])}
    return result


def _shard_laws(laws: list[dict], max_laws: int, max_blocks: int) -> list[list[dict]]:
    shards: list[list[dict]] = []
    current: list[dict] = []
    current_blocks = 0
    for law in laws:
        blocks = law["block_count"]
        if current and (
            len(current) >= max_laws
            or (max_blocks > 0 and current_blocks + blocks > max_blocks)
        ):
            shards.append(current)
            current = []
            current_blocks = 0
        current.append(law)
        current_blocks += blocks
    if current:
        shards.append(current)
    return shards


def _status_literal(status: str) -> str:
    return {
        "active": ".active",
        "repealed": ".repealed",
        "annulled": ".annulled",
        "expired": ".expired",
    }[status]


def _write_text(path: str, text: str) -> None:
    directory = os.path.dirname(path)
    if directory:
        os.makedirs(directory, exist_ok=True)
    tmp_path = f"{path}.tmp"
    with open(tmp_path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)
    os.replace(tmp_path, path)


def _index_shard_source(shard_id: int, laws: list[dict]) -> str:
    lines = [
        "import EsLaw",
        "",
        "/-!",
        f"# Gen.Index.Shard_{shard_id:04d}",
        "",
        "Particiones estructurales completas de un grupo determinista de normas.",
        "Los chunks contienen 64 `BlockEntry` empaquetados (designacion y estado).",
        "-/",
        "",
        "open EsLaw",
        "",
        "namespace Gen.Index",
        "",
    ]
    for law in laws:
        law_id = law["law_id"]
        chunks: list[list[int]] = []
        for start in range(0, len(law["blocks"]), CHUNK_SIZE):
            chunks.append([block["entry"] for block in law["blocks"][start:start + CHUNK_SIZE]])
        if not chunks:
            chunks = [[]]
        for chunk_index, chunk in enumerate(chunks):
            body = ", ".join(str(entry) for entry in chunk)
            lines.append(
                f"noncomputable def law_{law_id}_c{chunk_index} : List BlockEntry :=\n  [{body}]"
            )
            lines.append("")
        chunk_names = ", ".join(f"law_{law_id}_c{index}" for index in range(len(chunks)))
        lines.extend(
            [
                f"noncomputable def law_{law_id} : LawPartition :=",
                f"  {{ lawId := {law_id}, status := {_status_literal(law['status'])},",
                f"    chunks := [{chunk_names}] }}",
                "",
            ]
        )
    lines.extend(["end Gen.Index", ""])
    return "\n".join(lines)


def _witness_line(entry: dict) -> str:
    return (
        "    { target := Gen.Index.law_"
        f"{entry['target_law']}, desig := {entry['desig']}, "
        f"chunkIdx := {entry['chunk']}, blockIdx := {entry['block']} }}"
    )


def _duplicate_line(entry: dict) -> str:
    return (
        "    { target := Gen.Index.law_"
        f"{entry['target_law']}, desig := {entry['desig']}, "
        f"chunk1 := {entry['chunk1']}, idx1 := {entry['idx1']}, "
        f"chunk2 := {entry['chunk2']}, idx2 := {entry['idx2']} }}"
    )


def _dangling_line(entry: dict) -> str:
    return f"    {{ target := Gen.Index.law_{entry['target_law']}, desig := {entry['desig']} }}"


def _batches(entries: list[dict], kind: str) -> list[list[dict]]:
    if kind == "valid" or kind == "inactive_law_block" or kind == "duplicate":
        limit = VALID_BATCH
        return [entries[index:index + limit] for index in range(0, len(entries), limit)]
    if kind in {"dangling", "inactive_block"}:
        batches: list[list[dict]] = []
        current: list[dict] = []
        for entry in entries:
            limit = SCAN_BATCH_LARGE if entry["target_blocks"] > LARGE_LAW_BLOCKS else SCAN_BATCH
            if current:
                current_limit = (
                    SCAN_BATCH_LARGE
                    if any(item["target_blocks"] > LARGE_LAW_BLOCKS for item in current)
                    else SCAN_BATCH
                )
                if len(current) >= current_limit or len(current) >= limit:
                    batches.append(current)
                    current = []
            current.append(entry)
        if current:
            batches.append(current)
        return batches
    return [entries[index:index + SIMPLE_BATCH] for index in range(0, len(entries), SIMPLE_BATCH)]


def _proof_shard_source(
    shard_id: int,
    index_shard_id: int,
    obligations: dict[str, dict[tuple, dict]],
) -> tuple[str, list[dict]]:
    lines = [
        "import EsLaw",
        f"import Gen.Index.Shard_{index_shard_id:04d}",
        "",
        "/-!",
        f"# Gen.Proofs.Shard_{shard_id:04d}",
        "",
        "Lotes de obligaciones estructurales verificadas por el kernel.",
        "-/",
        "",
        f"namespace Gen.Proofs.Shard_{shard_id:04d}",
        "",
        "open EsLaw",
        "",
    ]
    theorems: list[dict] = []
    for kind in OBLIGATION_KINDS:
        entries = list(obligations[kind].values())
        if not entries:
            continue
        for batch_index, batch in enumerate(_batches(entries, kind)):
            batch_def = f"batch_{kind}_{batch_index}"
            theorem = f"thm_{kind}_{batch_index}"
            if kind == "valid":
                lines.append(f"private noncomputable def {batch_def} : List ValidWitness :=")
                lines.append("  [")
                lines.extend(_witness_line(entry) + "," for entry in batch)
                lines.append("  ]")
                lines.append("")
                lines.append(f"theorem {theorem} : ∀ w ∈ {batch_def}, ValidRef w.target w.desig :=")
                lines.append(f"  checkValidBatch_sound {batch_def} (by decide +kernel)")
                lines.append("")
            elif kind == "inactive_law":
                lines.append(f"private noncomputable def {batch_def} : List LawPartition :=")
                lines.append("  [")
                lines.extend(f"    Gen.Index.law_{entry['target_law']}," for entry in batch)
                lines.append("  ]")
                lines.append("")
                lines.append(f"theorem {theorem} : ∀ p ∈ {batch_def}, InactiveLawRef p :=")
                lines.append(f"  checkInactiveLawBatch_sound {batch_def} (by decide +kernel)")
                lines.append("")
            elif kind == "inactive_law_block":
                lines.append(f"private noncomputable def {batch_def} : List InactiveLawBlockWitness :=")
                lines.append("  [")
                lines.extend(_witness_line(entry) + "," for entry in batch)
                lines.append("  ]")
                lines.append("")
                lines.append(
                    f"theorem {theorem} : ∀ w ∈ {batch_def}, InactiveLawBlockRef w.target w.desig :="
                )
                lines.append(f"  checkInactiveLawBlockBatch_sound {batch_def} (by decide +kernel)")
                lines.append("")
            elif kind == "inactive_block":
                lines.append(f"private noncomputable def {batch_def} : List InactiveBlockWitness :=")
                lines.append("  [")
                lines.extend(_witness_line(entry) + "," for entry in batch)
                lines.append("  ]")
                lines.append("")
                lines.append(
                    f"theorem {theorem} : ∀ w ∈ {batch_def}, InactiveBlockRef w.target w.desig :="
                )
                lines.append(f"  checkInactiveBlockBatch_sound {batch_def} (by decide +kernel)")
                lines.append("")
            elif kind == "dangling":
                lines.append(f"private noncomputable def {batch_def} : List DanglingObligation :=")
                lines.append("  [")
                lines.extend(_dangling_line(entry) + "," for entry in batch)
                lines.append("  ]")
                lines.append("")
                lines.append(f"theorem {theorem} : ∀ o ∈ {batch_def}, DanglingRef o.target o.desig :=")
                lines.append(f"  checkDanglingBatch_sound {batch_def} (by decide +kernel)")
                lines.append("")
            elif kind == "duplicate":
                lines.append(f"private noncomputable def {batch_def} : List DuplicateWitness :=")
                lines.append("  [")
                lines.extend(_duplicate_line(entry) + "," for entry in batch)
                lines.append("  ]")
                lines.append("")
                lines.append(
                    f"theorem {theorem} : ∀ w ∈ {batch_def}, "
                    "DuplicateDesig w.target w.desig :="
                )
                lines.append(f"  checkDuplicateBatch_sound {batch_def} (by decide +kernel)")
                lines.append("")
            theorems.append(
                {
                    "name": f"Gen.Proofs.Shard_{shard_id:04d}.{theorem}",
                    "kind": kind,
                    "count": len(batch),
                }
            )
    lines.extend([f"end Gen.Proofs.Shard_{shard_id:04d}", ""])
    return "\n".join(lines), theorems


def _clean_shards(directory: str) -> None:
    if not os.path.isdir(directory):
        return
    for name in os.listdir(directory):
        if name.startswith("Shard_") and name.endswith(".lean"):
            os.remove(os.path.join(directory, name))


def generate_from_corpus(
    corpus: dict,
    out_dir: str,
    *,
    index_max_laws: int = DEFAULT_INDEX_MAX_LAWS,
    index_max_blocks: int = DEFAULT_INDEX_MAX_BLOCKS,
    root: str | None = None,
    summary_path: str | None = None,
) -> dict:
    """Genera ``Gen/`` y el resumen contable; devuelve el resumen."""
    out_dir = os.path.abspath(out_dir)
    root = os.path.abspath(root or os.path.dirname(out_dir))
    gen_dir = os.path.join(root, "Gen")
    index_dir = os.path.join(gen_dir, "Index")
    proofs_dir = os.path.join(gen_dir, "Proofs")
    _clean_shards(index_dir)
    _clean_shards(proofs_dir)

    laws = sorted(corpus["laws"], key=lambda law: law["law_id"])
    shards = _shard_laws(laws, index_max_laws, index_max_blocks)
    law_to_index_shard: dict[int, int] = {}
    for shard_id, shard_laws in enumerate(shards):
        for law in shard_laws:
            law_to_index_shard[law["law_id"]] = shard_id
        _write_text(
            os.path.join(index_dir, f"Shard_{shard_id:04d}.lean"),
            _index_shard_source(shard_id, shard_laws),
        )

    obligations = unique_obligations(corpus)

    obligations_by_index: dict[int, dict[str, dict[tuple, dict]]] = {}
    for kind in OBLIGATION_KINDS:
        for key, entry in obligations[kind].items():
            shard_id = law_to_index_shard[entry["target_law"]]
            shard_obligations = obligations_by_index.setdefault(
                shard_id, {name: {} for name in OBLIGATION_KINDS}
            )
            shard_obligations[kind][key] = entry

    proof_shards: list[dict] = []
    theorems: list[dict] = []
    for shard_id in range(len(shards)):
        shard_obligations = obligations_by_index.get(
            shard_id, {name: {} for name in OBLIGATION_KINDS}
        )
        source, shard_theorems = _proof_shard_source(shard_id, shard_id, shard_obligations)
        _write_text(os.path.join(proofs_dir, f"Shard_{shard_id:04d}.lean"), source)
        proof_shards.append(
            {
                "module": f"Gen.Proofs.Shard_{shard_id:04d}",
                "index_shard": f"Gen.Index.Shard_{shard_id:04d}",
                "theorems": [theorem["name"] for theorem in shard_theorems],
            }
        )
        theorems.extend(shard_theorems)

    umbrella_lines: list[str] = []
    for shard_id in range(len(shards)):
        umbrella_lines.append(f"import Gen.Index.Shard_{shard_id:04d}")
    for shard_id in range(len(shards)):
        umbrella_lines.append(f"import Gen.Proofs.Shard_{shard_id:04d}")
    _write_text(os.path.join(root, "Gen.lean"), "\n".join(umbrella_lines) + "\n")

    layer_a = {name: 0 for name in LAYER_A_CATEGORIES}
    layer_a.update(corpus["layer_a"]["categories"])
    layer_b = {name: 0 for name in LAYER_B_CATEGORIES}
    layer_b.update(corpus["layer_b"]["categories"])

    duplicates_unique = sum(len(law["duplicates"]) for law in laws)
    duplicates_appearances = sum(
        duplicate["count"] for law in laws for duplicate in law["duplicates"]
    )
    heading_duplicates_unique = sum(len(law.get("heading_duplicates", [])) for law in laws)
    heading_duplicates_appearances = sum(
        duplicate["count"]
        for law in laws
        for duplicate in law.get("heading_duplicates", [])
    )

    summary = {
        "fecha_corte": corpus.get("fecha_corte", ""),
        "index_shards": [
            {
                "module": f"Gen.Index.Shard_{shard_id:04d}",
                "laws": [law["law_id"] for law in shard_laws],
                "blocks": sum(law["block_count"] for law in shard_laws),
            }
            for shard_id, shard_laws in enumerate(shards)
        ],
        "proof_shards": proof_shards,
        "counts": {
            "laws_total": len(laws),
            "laws_active": sum(1 for law in laws if law["status"] == "active"),
            "laws_inactive": sum(1 for law in laws if law["status"] != "active"),
            "blocks_total": sum(law["block_count"] for law in laws),
            "blocks_active": sum(law["active_block_count"] for law in laws),
            "blocks_inactive": sum(
                law["block_count"] - law["active_block_count"] for law in laws
            ),
            "duplicates_unique": duplicates_unique,
            "duplicates_appearances": duplicates_appearances,
            "heading_duplicates_unique": heading_duplicates_unique,
            "heading_duplicates_appearances": heading_duplicates_appearances,
            "layer_a_total": corpus["layer_a"]["total_extracted"],
            "layer_a_categories": layer_a,
            "layer_b_total": corpus["layer_b"]["total_extracted"],
            "layer_b_categories": layer_b,
        },
        "obligations": {
            kind: [list(key) for key in obligations[kind]] for kind in OBLIGATION_KINDS
        },
        "theorems": theorems,
        "theorem_map": {theorem["name"]: theorem["count"] for theorem in theorems},
        "shard_counts": {"index": len(shards), "proofs": len(proof_shards)},
    }

    path = summary_path or os.path.join(out_dir, "gen_summary.json")
    _write_text(path, json.dumps(summary, ensure_ascii=False, indent=2) + "\n")
    return summary


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Genera Gen/ desde parsed_corpus.json")
    parser.add_argument("--parsed", default=os.path.join("src-data", "parsed_corpus.json"))
    parser.add_argument("--out-dir", default="src-data")
    parser.add_argument("--root", default=None)
    parser.add_argument("--summary", default=None)
    parser.add_argument("--index-max-laws", type=int, default=DEFAULT_INDEX_MAX_LAWS)
    parser.add_argument("--index-max-blocks", type=int, default=DEFAULT_INDEX_MAX_BLOCKS)
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    with open(args.parsed, "r", encoding="utf-8") as handle:
        corpus = json.load(handle)
    started = time.perf_counter()
    summary = generate_from_corpus(
        corpus,
        args.out_dir,
        index_max_laws=args.index_max_laws,
        index_max_blocks=args.index_max_blocks,
        root=args.root,
        summary_path=args.summary,
    )
    elapsed = time.perf_counter() - started
    counts = summary["counts"]
    print(
        f"Normas: {counts['laws_total']} ({counts['laws_active']} vigentes, "
        f"{counts['laws_inactive']} inactivas)",
        flush=True,
    )
    print(
        f"Bloques: {counts['blocks_total']} ({counts['blocks_active']} activos, "
        f"{counts['blocks_inactive']} inactivos)",
        flush=True,
    )
    for kind in OBLIGATION_KINDS:
        print(f"Obligaciones {kind}: {len(summary['obligations'][kind])}", flush=True)
    print(
        f"Shards: {len(summary['index_shards'])} de indice, "
        f"{len(summary['proof_shards'])} de pruebas, {len(summary['theorems'])} teoremas",
        flush=True,
    )
    print(f"Generacion: {elapsed:.3f} s", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
