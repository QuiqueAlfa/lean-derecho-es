#!/usr/bin/env python3
"""Puerta de verificacion del pipeline piloto de Hito 1.

Comprueba, en este orden:

1. Ausencia de atajos (``sorry``, ``axiom``, ``native_decide``,
   ``maxHeartbeats 0``) en el codigo Lean, ignorando comentarios.
2. ``lake build EsLaw Gen`` con exito.
3. ``#print axioms`` limpio para todos los teoremas generados.
4. Invariante contable de Capa A, Capa B, duplicados y obligaciones
   emitidas, sin solapamientos ni caidas silenciosas.

Solo biblioteca estandar de Python.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from generate_lean import LAYER_A_CATEGORIES, LAYER_B_CATEGORIES, OBLIGATION_KINDS  # noqa: E402

ALLOWED_AXIOMS = {"propext", "Classical.choice", "Quot.sound"}
FORBIDDEN_AXIOM_MARKERS = ("sorryAx", "Lean.ofReduceBool", "Lean.trustCompiler")
SHORTCUT_PATTERN = re.compile(r"\b(?:sorry|axiom|native_decide)\b|maxHeartbeats\s+0")
THEOREM_PATTERN = re.compile(
    r"^\s*(?:noncomputable\s+)?theorem\s+([A-Za-z0-9_.'!?]+)"
)
NAMESPACE_PATTERN = re.compile(r"^\s*namespace\s+([A-Za-z0-9_.]+)")
END_NAMESPACE_PATTERN = re.compile(r"^\s*end\s+([A-Za-z0-9_.]+)")


def strip_lean_comments(text: str) -> str:
    """Elimina comentarios de linea y bloque (anidados), sustituyendo bloques por espacio
    y preservando los saltos de linea para mantener exactos los numeros de linea."""
    result: list[str] = []
    index = 0
    length = len(text)
    depth = 0
    while index < length:
        if depth == 0 and text.startswith("--", index):
            newline = text.find("\n", index)
            if newline == -1:
                break
            index = newline
            continue
        if text.startswith("/-", index):
            if depth == 0:
                result.append(" ")
            depth += 1
            index += 2
            continue
        if depth > 0 and text.startswith("-/", index):
            depth -= 1
            index += 2
            continue
        if depth == 0:
            result.append(text[index])
        elif text[index] == "\n":
            result.append("\n")
        index += 1
    return "".join(result)


def collect_eslaw_theorems(root: str) -> list[str]:
    """Recolecta los nombres cualificados de todos los teoremas publicos de ``EsLaw/*``."""
    eslaw_dir = os.path.join(root, "EsLaw")
    if not os.path.isdir(eslaw_dir):
        return []
    theorems: list[str] = []
    for current, _dirs, files in os.walk(eslaw_dir):
        for name in sorted(files):
            if not name.endswith(".lean"):
                continue
            path = os.path.join(current, name)
            with open(path, "r", encoding="utf-8") as handle:
                code = strip_lean_comments(handle.read())
            ns_stack: list[str] = []
            for line in code.splitlines():
                ns_match = NAMESPACE_PATTERN.match(line)
                if ns_match:
                    ns_stack.extend(ns_match.group(1).split("."))
                    continue
                end_match = END_NAMESPACE_PATTERN.match(line)
                if end_match:
                    parts = end_match.group(1).split(".")
                    if len(ns_stack) >= len(parts) and ns_stack[-len(parts):] == parts:
                        del ns_stack[-len(parts):]
                    continue
                thm_match = THEOREM_PATTERN.match(line)
                if thm_match:
                    thm_name = thm_match.group(1)
                    qualified = ".".join(ns_stack + [thm_name]) if ns_stack else thm_name
                    theorems.append(qualified)
    return theorems


def lean_files(root: str) -> list[str]:
    paths: list[str] = []
    for relative in ("EsLaw.lean", "Gen.lean"):
        path = os.path.join(root, relative)
        if os.path.isfile(path):
            paths.append(path)
    for directory in ("EsLaw", "Gen"):
        base = os.path.join(root, directory)
        for current, _dirs, files in os.walk(base):
            for name in sorted(files):
                if name.endswith(".lean"):
                    paths.append(os.path.join(current, name))
    return sorted(paths)


def check_shortcuts(root: str) -> list[str]:
    errors: list[str] = []
    for path in lean_files(root):
        with open(path, "r", encoding="utf-8") as handle:
            code = strip_lean_comments(handle.read())
        for match in SHORTCUT_PATTERN.finditer(code):
            line = code.count("\n", 0, match.start()) + 1
            errors.append(f"atajo prohibido en {path}:{line}: {match.group(0)!r}")
    return errors


def lean_environment() -> dict[str, str]:
    environment = dict(os.environ)
    elan_home = environment.get("ELAN_HOME") or r"H:\elan"
    environment["ELAN_HOME"] = elan_home
    elan_bin = os.path.join(elan_home, "bin")
    if os.path.isdir(elan_bin):
        environment["PATH"] = elan_bin + os.pathsep + environment.get("PATH", "")
    return environment


def lake_executable() -> str:
    executable = shutil.which("lake", path=lean_environment()["PATH"])
    if executable:
        return executable
    fallback = os.path.join(r"H:\elan", "bin", "lake.exe")
    return fallback


def run_build(root: str) -> tuple[bool, str, float]:
    started = time.perf_counter()
    result = subprocess.run(
        [lake_executable(), "build", "EsLaw", "Gen"],
        cwd=root,
        env=lean_environment(),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    elapsed = time.perf_counter() - started
    output = (result.stdout or "") + (result.stderr or "")
    return result.returncode == 0, output, elapsed


def print_axioms(
    root: str, names: list[str], chunk_size: int = 1000
) -> tuple[list[str], str]:
    """Ejecuta ``#print axioms`` en lotes acotados sobre todos los teoremas indicados."""
    if not names:
        return [], ""
    errors: list[str] = []
    outputs: list[str] = []
    step = max(1, chunk_size)
    for start in range(0, len(names), step):
        batch = names[start:start + step]
        source = "import EsLaw\nimport Gen\n\n" + "\n".join(
            f"#print axioms {name}" for name in batch
        ) + "\n"
        result = subprocess.run(
            [lake_executable(), "env", "lean", "--stdin"],
            cwd=root,
            env=lean_environment(),
            input=source,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=900,
        )
        output = (result.stdout or "") + (result.stderr or "")
        outputs.append(output)
        if result.returncode != 0:
            errors.append(f"lake env lean --stdin fallo con codigo {result.returncode}")
        for marker in FORBIDDEN_AXIOM_MARKERS:
            if marker in output:
                errors.append(f"axioma prohibido detectado en la salida: {marker}")
        lines = output.splitlines()
        for name in batch:
            matching = [line for line in lines if f"'{name}'" in line]
            if not matching:
                errors.append(f"sin salida de #print axioms para {name}")
                continue
            for line in matching:
                if "does not depend on any axioms" in line:
                    continue
                match = re.search(r"depends on axioms:\s*\[(.*?)\]", line)
                if not match:
                    errors.append(f"salida no reconocida para {name}: {line.strip()}")
                    continue
                axioms = {item.strip() for item in match.group(1).split(",") if item.strip()}
                unexpected = axioms - ALLOWED_AXIOMS
                if unexpected:
                    errors.append(f"{name} depende de axiomas no permitidos: {sorted(unexpected)}")
    return errors, "\n".join(outputs)


def _batch_counts(proofs_dir: str) -> tuple[dict[str, int], dict[str, int], list[str]]:
    """Cuenta elementos por lote y teoremas por tipo en los shards de pruebas."""
    batch_sizes: dict[str, int] = {}
    theorem_counts: dict[str, int] = {}
    errors: list[str] = []
    batch_pattern = re.compile(
        r"^\s*(?:private\s+)?(?:noncomputable\s+)?def\s+batch_(\w+)\s*:\s*List", re.MULTILINE
    )
    if not os.path.isdir(proofs_dir):
        return batch_sizes, theorem_counts, [f"no existe {proofs_dir}"]
    for name in sorted(os.listdir(proofs_dir)):
        if not name.endswith(".lean"):
            continue
        prefix = name[:-5]
        with open(os.path.join(proofs_dir, name), "r", encoding="utf-8") as handle:
            lines = handle.read().splitlines()
        index = 0
        while index < len(lines):
            match = batch_pattern.match(lines[index])
            if not match:
                index += 1
                continue
            batch_key = f"{prefix}::{match.group(1)}"
            index += 1
            while index < len(lines) and "[" not in lines[index]:
                index += 1
            index += 1
            count = 0
            while index < len(lines) and lines[index].strip() != "]":
                stripped = lines[index].strip()
                if stripped.startswith("{") or stripped.startswith("Gen.Index.law_"):
                    count += 1
                index += 1
            if batch_key in batch_sizes:
                errors.append(f"lote duplicado batch_{batch_key}")
            batch_sizes[batch_key] = count
            index += 1
        for match in re.finditer(
            r"^\s*theorem\s+thm_(\w+)\s*:", "\n".join(lines), re.MULTILINE
        ):
            theorem_key = f"{prefix}::thm_{match.group(1)}"
            if theorem_key in theorem_counts:
                errors.append(f"teorema duplicado thm_{theorem_key}")
            theorem_counts[theorem_key] = theorem_counts.get(theorem_key, 0) + 1
    for batch_key in batch_sizes:
        local = batch_key.split("::", 1)[1]
        theorem_local = f"{batch_key.split('::', 1)[0]}::thm_{local}"
        if theorem_local not in theorem_counts:
            errors.append(f"lote batch_{batch_key} sin teorema")
    for theorem_key in theorem_counts:
        local = theorem_key.split("::", 1)[1]
        batch_local = f"{theorem_key.split('::', 1)[0]}::{local[len('thm_'):]}"
        if batch_local not in batch_sizes:
            errors.append(f"teorema {theorem_key} sin lote")
    return batch_sizes, theorem_counts, errors


def validate_accounting(parsed: dict, summary: dict, proofs_dir: str) -> tuple[list[str], dict]:
    errors: list[str] = []

    layer_a = parsed["layer_a"]
    layer_b = parsed["layer_b"]

    for label, layer, categories in (
        ("Capa A", layer_a, LAYER_A_CATEGORIES),
        ("Capa B", layer_b, LAYER_B_CATEGORIES),
    ):
        entries = layer["entries"]
        if len(entries) != layer["total_extracted"]:
            errors.append(
                f"{label}: total_extracted={layer['total_extracted']} no coincide "
                f"con {len(entries)} entradas"
            )
        for entry in entries:
            if entry.get("category") not in categories:
                errors.append(f"{label}: categoria desconocida {entry.get('category')!r}")
        counts = {name: 0 for name in categories}
        for entry in entries:
            if entry.get("category") in counts:
                counts[entry["category"]] += 1
        if sum(counts.values()) != layer["total_extracted"]:
            errors.append(
                f"{label}: la suma por categorias ({sum(counts.values())}) no cuadra "
                f"con total_extracted ({layer['total_extracted']})"
            )
        declared = layer.get("categories", {})
        for name in categories:
            if declared.get(name, 0) != counts[name]:
                errors.append(
                    f"{label}: categoria {name} declarada {declared.get(name, 0)} "
                    f"pero contada {counts[name]}"
                )

    counts = summary["counts"]
    if counts["layer_a_total"] != layer_a["total_extracted"]:
        errors.append("resumen: layer_a_total no coincide con parsed_corpus")
    if counts["layer_b_total"] != layer_b["total_extracted"]:
        errors.append("resumen: layer_b_total no coincide con parsed_corpus")
    for name in LAYER_A_CATEGORIES:
        if counts["layer_a_categories"].get(name, 0) != layer_a["categories"].get(name, 0):
            errors.append(f"resumen: categoria Capa A {name} no coincide con parsed_corpus")
    for name in LAYER_B_CATEGORIES:
        if counts["layer_b_categories"].get(name, 0) != layer_b["categories"].get(name, 0):
            errors.append(f"resumen: categoria Capa B {name} no coincide con parsed_corpus")

    laws = parsed["laws"]
    blocks_total = sum(len(law["blocks"]) for law in laws)
    blocks_active = sum(1 for law in laws for block in law["blocks"] if block["active"])
    laws_active = sum(1 for law in laws if law["status"] == "active")
    if counts["laws_total"] != len(laws):
        errors.append("resumen: laws_total no coincide con parsed_corpus")
    if counts["laws_active"] != laws_active:
        errors.append("resumen: laws_active no coincide con parsed_corpus")
    if counts["blocks_total"] != blocks_total:
        errors.append("resumen: blocks_total no coincide con parsed_corpus")
    if counts["blocks_active"] != blocks_active:
        errors.append("resumen: blocks_active no coincide con parsed_corpus")

    duplicates = [duplicate for law in laws for duplicate in law["duplicates"]]
    if counts["duplicates_unique"] != len(duplicates):
        errors.append("resumen: duplicates_unique no coincide con parsed_corpus")
    if counts["duplicates_appearances"] != sum(item["count"] for item in duplicates):
        errors.append("resumen: duplicates_appearances no coincide con parsed_corpus")

    heading_duplicates = [
        duplicate for law in laws for duplicate in law.get("heading_duplicates", [])
    ]
    if counts.get("heading_duplicates_unique", 0) != len(heading_duplicates):
        errors.append("resumen: heading_duplicates_unique no coincide con parsed_corpus")
    if counts.get("heading_duplicates_appearances", 0) != sum(
        item["count"] for item in heading_duplicates
    ):
        errors.append("resumen: heading_duplicates_appearances no coincide con parsed_corpus")

    from generate_lean import unique_obligations

    expected = unique_obligations(parsed)
    expected_lists = {kind: sorted(list(key) for key in expected[kind]) for kind in OBLIGATION_KINDS}
    for kind in OBLIGATION_KINDS:
        declared = sorted(summary["obligations"].get(kind, []))
        if declared != expected_lists[kind]:
            errors.append(
                f"resumen: obligaciones {kind} no coinciden con parsed_corpus "
                f"({len(declared)} declaradas, {len(expected_lists[kind])} esperadas)"
            )

    batch_sizes, theorem_counts, proof_errors = _batch_counts(proofs_dir)
    errors.extend(proof_errors)

    emitted: dict[str, int] = {kind: 0 for kind in OBLIGATION_KINDS}
    for batch_key, size in batch_sizes.items():
        local = batch_key.split("::", 1)[1]
        kind = local.rsplit("_", 1)[0]
        if kind not in emitted:
            errors.append(f"lote batch_{batch_key} con tipo desconocido")
            continue
        emitted[kind] += size
    for kind in OBLIGATION_KINDS:
        if emitted[kind] != len(expected_lists[kind]):
            errors.append(
                f"Lean: lotes de {kind} suman {emitted[kind]} obligaciones pero "
                f"parsed_corpus exige {len(expected_lists[kind])}"
            )

    summary_theorem_counts: dict[str, int] = {kind: 0 for kind in OBLIGATION_KINDS}
    theorem_names = []
    for theorem in summary["theorems"]:
        theorem_names.append(theorem["name"])
        summary_theorem_counts[theorem["kind"]] += theorem["count"]
    if len(theorem_names) != len(set(theorem_names)):
        errors.append("resumen: nombres de teorema duplicados")
    for kind in OBLIGATION_KINDS:
        if summary_theorem_counts[kind] != len(expected_lists[kind]):
            errors.append(
                f"resumen: teoremas de {kind} suman {summary_theorem_counts[kind]} "
                f"obligaciones pero parsed_corpus exige {len(expected_lists[kind])}"
            )

    if len(summary["theorems"]) != len(theorem_counts):
        errors.append(
            f"Lean: {len(theorem_counts)} teoremas en archivos frente a "
            f"{len(summary['theorems'])} en el resumen"
        )
    declared_map = summary.get("theorem_map", {})
    if declared_map != {theorem["name"]: theorem["count"] for theorem in summary["theorems"]}:
        errors.append("resumen: theorem_map no coincide con la lista de teoremas")
    for theorem in summary["theorems"]:
        module = theorem["name"].rsplit(".", 1)[0]
        shard = module.rsplit(".", 1)[-1]
        local = theorem["name"].rsplit(".", 1)[-1]
        batch_key = f"{shard}::{local[len('thm_'):]}"
        if batch_key not in batch_sizes:
            errors.append(f"Lean: no existe el lote de {theorem['name']}")
        elif batch_sizes[batch_key] != theorem["count"]:
            errors.append(
                f"Lean: {theorem['name']} declara {theorem['count']} obligaciones "
                f"pero su lote tiene {batch_sizes[batch_key]}"
            )

    index_shards = summary["index_shards"]
    if len(index_shards) != len(summary["proof_shards"]):
        errors.append("resumen: numero de shards de indice y de pruebas no coincide")
    shard_counts = summary.get("shard_counts", {})
    if shard_counts.get("index") != len(index_shards) or shard_counts.get("proofs") != len(
        summary["proof_shards"]
    ):
        errors.append("resumen: shard_counts no coincide con los shards declarados")
    laws_by_id = {law["law_id"]: law for law in laws}
    shard_laws: list[int] = []
    for shard in index_shards:
        shard_laws.extend(shard["laws"])
        shard_blocks = sum(
            len(laws_by_id[law_id]["blocks"]) for law_id in shard["laws"] if law_id in laws_by_id
        )
        if shard["blocks"] != shard_blocks:
            errors.append(f"resumen: shard {shard['module']} declara bloques incorrectos")
    if sorted(shard_laws) != sorted(law["law_id"] for law in laws):
        errors.append("resumen: los shards de indice no cubren exactamente todas las normas")

    report = {
        "expected_obligations": {kind: len(expected_lists[kind]) for kind in OBLIGATION_KINDS},
        "emitted_obligations": emitted,
        "theorems": len(summary["theorems"]),
        "index_shards": len(index_shards),
        "proof_shards": len(summary["proof_shards"]),
        "blocks_total": blocks_total,
        "blocks_active": blocks_active,
    }
    return errors, report


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Verifica build, axiomas e invariante contable")
    parser.add_argument("--summary", default=os.path.join("src-data", "gen_summary.json"))
    parser.add_argument("--parsed", default=os.path.join("src-data", "parsed_corpus.json"))
    parser.add_argument("--root", default=None)
    parser.add_argument("--proofs-dir", default=None)
    parser.add_argument("--skip-build", action="store_true")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    root = os.path.abspath(args.root or os.getcwd())
    summary_path = os.path.abspath(args.summary)
    parsed_path = os.path.abspath(args.parsed)
    proofs_dir = args.proofs_dir or os.path.join(root, "Gen", "Proofs")

    for path in (summary_path, parsed_path):
        if not os.path.isfile(path):
            print(f"ERROR: no existe {path}", flush=True)
            return 2
    with open(summary_path, "r", encoding="utf-8") as handle:
        summary = json.load(handle)
    with open(parsed_path, "r", encoding="utf-8") as handle:
        parsed = json.load(handle)

    failures: list[str] = []

    shortcut_errors = check_shortcuts(root)
    failures.extend(shortcut_errors)
    print(
        f"[1/4] Anti-atajos: {'OK' if not shortcut_errors else f'{len(shortcut_errors)} fallos'}",
        flush=True,
    )

    build_seconds = 0.0
    if args.skip_build:
        print("[2/4] Build Lean: OMITIDO (--skip-build)", flush=True)
    else:
        build_ok, build_output, build_seconds = run_build(root)
        print(f"[2/4] Build Lean: {'OK' if build_ok else 'FALLO'} ({build_seconds:.2f} s)", flush=True)
        if not build_ok:
            failures.append("lake build EsLaw Gen fallo")
            print(build_output, flush=True)

    if args.skip_build:
        print("[3/4] #print axioms: OMITIDO (--skip-build)", flush=True)
    else:
        eslaw_names = collect_eslaw_theorems(root)
        gen_names = [theorem["name"] for theorem in summary["theorems"]]
        names = eslaw_names + gen_names
        axiom_errors, axiom_output = print_axioms(root, names)
        failures.extend(axiom_errors)
        print(
            f"[3/4] #print axioms: {'OK' if not axiom_errors else f'{len(axiom_errors)} fallos'} "
            f"({len(names)} teoremas: {len(eslaw_names)} EsLaw + {len(gen_names)} Gen)",
            flush=True,
        )
        if axiom_errors:
            print(axiom_output, flush=True)

    accounting_errors, report = validate_accounting(parsed, summary, proofs_dir)
    failures.extend(accounting_errors)
    print(
        f"[4/4] Invariante contable: {'OK' if not accounting_errors else f'{len(accounting_errors)} fallos'}",
        flush=True,
    )
    for kind in OBLIGATION_KINDS:
        print(
            f"      {kind}: {report['emitted_obligations'][kind]} emitidas / "
            f"{report['expected_obligations'][kind]} esperadas",
            flush=True,
        )
    print(
        f"      shards: {report['index_shards']} indice / {report['proof_shards']} pruebas; "
        f"teoremas: {report['theorems']}; bloques: {report['blocks_total']} "
        f"({report['blocks_active']} activos)",
        flush=True,
    )
    if accounting_errors:
        for error in accounting_errors:
            print(f"      ERROR: {error}", flush=True)

    if failures:
        print(f"VERIFICACION FALLIDA: {len(failures)} errores", flush=True)
        return 1
    print(f"VERIFICACION OK (build {build_seconds:.2f} s)", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
