#!/usr/bin/env python3
"""Banco de escala sintetico para el pipeline Lean de ``Gen/``.

Genera dos corpus sinteticos deterministas (2.000 y 9.000 normas) con una
distribucion de tamanos de cola pesada, reutiliza ``generate_lean`` para emitir
``Gen/`` y compila en frio con ``lake build``. Durante la compilacion se
muestrea cada 0,25 s la memoria de todos los procesos ``lean.exe`` y
``lake.exe`` mediante las APIs de Windows (``CreateToolhelp32Snapshot`` y
``GetProcessMemoryInfo``), sin subprocesos auxiliares, y se registra el pico
agregado de memoria de trabajo y de memoria privada.

Los resultados estructurados se guardan en ``results/bench-scale.json``. Al
terminar, ``Gen/``, ``Gen.lean`` y ``.lake/build`` se eliminan para no dejar
restos sinteticos; el piloto real se regenera y verifica aparte.

Solo biblioteca estandar de Python.
"""

from __future__ import annotations

import argparse
import ctypes
import ctypes.wintypes as wt
import json
import os
import platform
import random
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import traceback

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import codec  # noqa: E402
import generate_lean  # noqa: E402
import verify_build  # noqa: E402

SEED = 20260101
FECHA_CORTE = "20261212"
RESULTS_PATH = os.path.join("results", "bench-scale.json")

SCENARIOS = {
    "2k": {
        "laws": 2000,
        "valid": 32000,
        "inactive_law_block": 220,
        "inactive_block": 180,
        "dangling": 180,
    },
    "9k": {
        "laws": 9000,
        "valid": 150000,
        "inactive_law_block": 950,
        "inactive_block": 850,
        "dangling": 650,
    },
}

TH32CS_SNAPPROCESS = 0x00000002
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
PROCESS_VM_READ = 0x0010
INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value

_kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
_psapi = ctypes.WinDLL("psapi", use_last_error=True)


class PROCESSENTRY32W(ctypes.Structure):
    _fields_ = [
        ("dwSize", wt.DWORD),
        ("cntUsage", wt.DWORD),
        ("th32ProcessID", wt.DWORD),
        ("th32DefaultHeapID", ctypes.c_size_t),
        ("th32ModuleID", wt.DWORD),
        ("cntThreads", wt.DWORD),
        ("th32ParentProcessID", wt.DWORD),
        ("pcPriClassBase", ctypes.c_long),
        ("dwFlags", wt.DWORD),
        ("szExeFile", wt.WCHAR * 260),
    ]


class PROCESS_MEMORY_COUNTERS_EX(ctypes.Structure):
    _fields_ = [
        ("cb", wt.DWORD),
        ("PageFaultCount", wt.DWORD),
        ("PeakWorkingSetSize", ctypes.c_size_t),
        ("WorkingSetSize", ctypes.c_size_t),
        ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
        ("QuotaPagedPoolUsage", ctypes.c_size_t),
        ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
        ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
        ("PagefileUsage", ctypes.c_size_t),
        ("PeakPagefileUsage", ctypes.c_size_t),
        ("PrivateUsage", ctypes.c_size_t),
    ]


_kernel32.CreateToolhelp32Snapshot.argtypes = [wt.DWORD, wt.DWORD]
_kernel32.CreateToolhelp32Snapshot.restype = wt.HANDLE
_kernel32.Process32FirstW.argtypes = [wt.HANDLE, ctypes.POINTER(PROCESSENTRY32W)]
_kernel32.Process32FirstW.restype = wt.BOOL
_kernel32.Process32NextW.argtypes = [wt.HANDLE, ctypes.POINTER(PROCESSENTRY32W)]
_kernel32.Process32NextW.restype = wt.BOOL
_kernel32.OpenProcess.argtypes = [wt.DWORD, wt.BOOL, wt.DWORD]
_kernel32.OpenProcess.restype = wt.HANDLE
_kernel32.CloseHandle.argtypes = [wt.HANDLE]
_kernel32.CloseHandle.restype = wt.BOOL
_psapi.GetProcessMemoryInfo.argtypes = [
    wt.HANDLE,
    ctypes.POINTER(PROCESS_MEMORY_COUNTERS_EX),
    wt.DWORD,
]
_psapi.GetProcessMemoryInfo.restype = wt.BOOL

MONITORED_EXECUTABLES = {"lean.exe", "lake.exe"}


def _process_memory(pid: int) -> tuple[int, int, int] | None:
    handle = _kernel32.OpenProcess(
        PROCESS_QUERY_LIMITED_INFORMATION | PROCESS_VM_READ, False, pid
    )
    if not handle:
        return None
    try:
        counters = PROCESS_MEMORY_COUNTERS_EX()
        counters.cb = ctypes.sizeof(PROCESS_MEMORY_COUNTERS_EX)
        if not _psapi.GetProcessMemoryInfo(
            handle, ctypes.byref(counters), counters.cb
        ):
            return None
        return (
            int(counters.WorkingSetSize),
            int(counters.PagefileUsage),
            int(counters.PrivateUsage),
        )
    finally:
        _kernel32.CloseHandle(handle)


def _snapshot_processes() -> list[tuple[int, str]]:
    snapshot = _kernel32.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
    if not snapshot or snapshot in (INVALID_HANDLE_VALUE, -1):
        return []
    try:
        entry = PROCESSENTRY32W()
        entry.dwSize = ctypes.sizeof(PROCESSENTRY32W)
        processes: list[tuple[int, str]] = []
        present = _kernel32.Process32FirstW(snapshot, ctypes.byref(entry))
        while present:
            name = entry.szExeFile.lower()
            if name in MONITORED_EXECUTABLES:
                processes.append((int(entry.th32ProcessID), name))
            present = _kernel32.Process32NextW(snapshot, ctypes.byref(entry))
        return processes
    finally:
        _kernel32.CloseHandle(snapshot)


class ProcessMonitor(threading.Thread):
    """Muestrea el pico agregado de memoria de ``lake.exe`` y ``lean.exe``."""

    def __init__(self, interval: float = 0.25) -> None:
        super().__init__(daemon=True)
        self.interval = interval
        self.peak_working_set = 0
        self.peak_pagefile = 0
        self.peak_private = 0
        self.peak_lean_processes = 0
        self.samples = 0
        self._stop_event = threading.Event()

    def run(self) -> None:
        while not self._stop_event.is_set():
            self.sample()
            self._stop_event.wait(self.interval)

    def sample(self) -> None:
        processes = _snapshot_processes()
        working_set = 0
        pagefile = 0
        private = 0
        lean_count = 0
        for pid, name in processes:
            memory = _process_memory(pid)
            if memory is None:
                continue
            working_set += memory[0]
            pagefile += memory[1]
            private += memory[2]
            if name == "lean.exe":
                lean_count += 1
        self.samples += 1
        self.peak_working_set = max(self.peak_working_set, working_set)
        self.peak_pagefile = max(self.peak_pagefile, pagefile)
        self.peak_private = max(self.peak_private, private)
        self.peak_lean_processes = max(self.peak_lean_processes, lean_count)

    def stop(self) -> None:
        self._stop_event.set()
        self.join()


def _mib(value: int) -> float:
    return round(value / (1024 * 1024), 2)


def _law_sizes(rng: random.Random, law_count: int) -> tuple[list[int], set[int]]:
    large_count = max(1, law_count // 200)
    large_ids = set(rng.sample(range(law_count), large_count))
    sizes: list[int] = []
    for law_id in range(law_count):
        if law_id in large_ids:
            sizes.append(rng.randint(500, 1800))
        else:
            draw = rng.random()
            if draw < 0.70:
                sizes.append(rng.randint(15, 60))
            elif draw < 0.95:
                sizes.append(rng.randint(60, 100))
            else:
                sizes.append(rng.randint(100, 120))
    return sizes, large_ids


def build_corpus(spec: dict, seed: int = SEED) -> dict:
    """Construye un corpus sintetico contablemente consistente."""
    rng = random.Random(seed)
    law_count = spec["laws"]
    sizes, large_ids = _law_sizes(rng, law_count)

    inactive_law_count = round(law_count * 0.15)
    candidates = [law_id for law_id in range(law_count) if law_id not in large_ids]
    inactive_law_ids = set(rng.sample(candidates, inactive_law_count))
    statuses: dict[int, str] = {}
    for law_id in range(law_count):
        if law_id in inactive_law_ids:
            draw = rng.random()
            if draw < 0.70:
                statuses[law_id] = "repealed"
            elif draw < 0.85:
                statuses[law_id] = "annulled"
            else:
                statuses[law_id] = "expired"
        else:
            statuses[law_id] = "active"

    active_law_ids = [law_id for law_id in range(law_count) if statuses[law_id] == "active"]
    duplicate_count = min(round(law_count * 0.08), len(active_law_ids))
    duplicate_law_ids = set(rng.sample(active_law_ids, duplicate_count))

    desigs_by_law: dict[int, list[int]] = {}
    active_by_law: dict[int, list[bool]] = {}
    duplicates_by_law: dict[int, list[dict]] = {}
    for law_id in range(law_count):
        size = sizes[law_id]
        active = [True] * size
        inactive_blocks = round(size * 0.03)
        if inactive_blocks:
            for position in rng.sample(range(size), inactive_blocks):
                active[position] = False
        desigs_by_law[law_id] = [
            codec.encode_desig("article", number + 1) for number in range(size)
        ]
        active_by_law[law_id] = active
        duplicates_by_law[law_id] = []

    for law_id in sorted(duplicate_law_ids):
        desigs = desigs_by_law[law_id]
        active = active_by_law[law_id]
        positions = [index for index, flag in enumerate(active) if flag]
        if len(positions) < 2:
            continue
        first, second = sorted(rng.sample(positions, 2))
        desigs[second] = desigs[first]
        duplicates_by_law[law_id].append(
            {
                "law_id": law_id,
                "desig": desigs[first],
                "count": 2,
                "positions": [
                    {
                        "index": first,
                        "chunk": first // generate_lean.CHUNK_SIZE,
                        "block": first % generate_lean.CHUNK_SIZE,
                    },
                    {
                        "index": second,
                        "chunk": second // generate_lean.CHUNK_SIZE,
                        "block": second % generate_lean.CHUNK_SIZE,
                    },
                ],
            }
        )

    laws: list[dict] = []
    active_refs: list[tuple[int, int]] = []
    inactive_block_refs: list[tuple[int, int]] = []
    inactive_law_block_refs: list[tuple[int, int]] = []
    for law_id in range(law_count):
        desigs = desigs_by_law[law_id]
        active = active_by_law[law_id]
        blocks = [
            {
                "desig": desig,
                "active": flag,
                "entry": codec.pack_block(desig, flag),
            }
            for desig, flag in zip(desigs, active)
        ]
        laws.append(
            {
                "law_id": law_id,
                "boe_id": f"BOE-B-{law_id:05d}",
                "status": statuses[law_id],
                "blocks": blocks,
                "block_count": len(blocks),
                "active_block_count": sum(1 for flag in active if flag),
                "duplicates": duplicates_by_law[law_id],
            }
        )
        if statuses[law_id] == "active":
            for desig, flag in zip(desigs, active):
                if flag:
                    active_refs.append((law_id, desig))
                else:
                    inactive_block_refs.append((law_id, desig))
        else:
            for desig in desigs:
                inactive_law_block_refs.append((law_id, desig))

    entries: list[dict] = []

    def source_law() -> int:
        return rng.choice(active_law_ids)

    valid_keys: dict[tuple[int, int], None] = {}
    while len(valid_keys) < spec["valid"]:
        law_id, desig = rng.choice(active_refs)
        valid_keys.setdefault((law_id, desig), None)
    for law_id, desig in valid_keys:
        entries.append(
            {
                "category": "valid",
                "source_law": source_law(),
                "target_law": law_id,
                "desig": desig,
            }
        )

    for law_id in sorted(inactive_law_ids):
        entries.append(
            {
                "category": "inactive_law",
                "source_law": source_law(),
                "target_law": law_id,
            }
        )

    inactive_law_block_keys: dict[tuple[int, int], None] = {}
    while len(inactive_law_block_keys) < spec["inactive_law_block"]:
        law_id, desig = rng.choice(inactive_law_block_refs)
        inactive_law_block_keys.setdefault((law_id, desig), None)
    for law_id, desig in inactive_law_block_keys:
        entries.append(
            {
                "category": "inactive_law_block",
                "source_law": source_law(),
                "target_law": law_id,
                "desig": desig,
            }
        )

    inactive_block_keys: dict[tuple[int, int], None] = {}
    while len(inactive_block_keys) < spec["inactive_block"]:
        law_id, desig = rng.choice(inactive_block_refs)
        inactive_block_keys.setdefault((law_id, desig), None)
    for law_id, desig in inactive_block_keys:
        entries.append(
            {
                "category": "inactive_block",
                "source_law": source_law(),
                "target_law": law_id,
                "desig": desig,
            }
        )

    large_active_ids = sorted(law_id for law_id in large_ids if statuses[law_id] == "active")
    dangling_keys: dict[tuple[int, int], None] = {}
    dangling_index = 0
    while len(dangling_keys) < spec["dangling"]:
        if dangling_index % 3 == 0 and large_active_ids:
            target = rng.choice(large_active_ids)
        else:
            target = rng.choice(active_law_ids)
        desig = codec.encode_desig("article", sizes[target] + 1000 + dangling_index)
        dangling_keys.setdefault((target, desig), None)
        dangling_index += 1
    for law_id, desig in dangling_keys:
        entries.append(
            {
                "category": "dangling",
                "source_law": source_law(),
                "target_law": law_id,
                "desig": desig,
            }
        )

    layer_b_categories: dict[str, int] = {}
    for entry in entries:
        layer_b_categories[entry["category"]] = (
            layer_b_categories.get(entry["category"], 0) + 1
        )

    return {
        "fecha_corte": FECHA_CORTE,
        "law_count": law_count,
        "laws": laws,
        "layer_a": {
            "total_extracted": 0,
            "categories": {},
            "entries": [],
        },
        "layer_b": {
            "total_extracted": len(entries),
            "categories": layer_b_categories,
            "entries": entries,
        },
    }


def clean_generated(root: str) -> None:
    for relative in ("Gen", "Gen.lean"):
        path = os.path.join(root, relative)
        if os.path.isdir(path):
            shutil.rmtree(path)
        elif os.path.exists(path):
            os.remove(path)
    build_dir = os.path.join(root, ".lake", "build")
    if os.path.isdir(build_dir):
        shutil.rmtree(build_dir)
    if os.path.exists(os.path.join(root, ".lake", "build")):
        raise RuntimeError(f"no se pudo eliminar {build_dir}")


def directory_size(path: str) -> int:
    total = 0
    for current, _dirs, files in os.walk(path):
        for name in files:
            try:
                total += os.path.getsize(os.path.join(current, name))
            except OSError:
                pass
    return total


def generated_disk_bytes(root: str) -> int:
    total = directory_size(os.path.join(root, "Gen"))
    gen_lean = os.path.join(root, "Gen.lean")
    if os.path.isfile(gen_lean):
        total += os.path.getsize(gen_lean)
    return total


def run_cold_build(root: str) -> tuple[int, str, float, ProcessMonitor]:
    environment = verify_build.lean_environment()
    lake = verify_build.lake_executable()
    monitor = ProcessMonitor()
    monitor.start()
    started = time.perf_counter()
    process = subprocess.Popen(
        [lake, "build", "EsLaw", "Gen"],
        cwd=root,
        env=environment,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    output, _ = process.communicate()
    elapsed = time.perf_counter() - started
    monitor.stop()
    return process.returncode, output or "", elapsed, monitor


def measure_axioms(root: str, names: list[str], chunk_size: int = 1000) -> tuple[list[str], float]:
    errors: list[str] = []
    started = time.perf_counter()
    for start in range(0, len(names), chunk_size):
        chunk_errors, _output = verify_build.print_axioms(
            root, names[start:start + chunk_size]
        )
        errors.extend(chunk_errors)
    return errors, time.perf_counter() - started


def check_axioms(root: str, names: list[str], build_exit: int) -> tuple[list[str], float, int]:
    """Errores de axiomas, segundos y teoremas realmente comprobados.

    Si la compilacion fallo no se invoca ``#print axioms``, asi que el numero de
    teoremas comprobados es ``0`` y nunca el total generado.
    """
    if build_exit != 0:
        return [f"build fallo con codigo {build_exit}"], 0.0, 0
    errors, seconds = measure_axioms(root, names)
    return errors, seconds, len(names)


def run_scenario(
    name: str,
    spec: dict,
    root: str,
    work_dir: str,
    index_max_laws: int,
    index_max_blocks: int,
) -> dict:
    clean_generated(root)
    result: dict = {
        "scenario": name,
        "laws_target": spec["laws"],
        "valid_target": spec["valid"],
        "index_max_laws": index_max_laws,
        "index_max_blocks": index_max_blocks,
    }

    corpus = build_corpus(spec)
    summary_path = os.path.join(work_dir, f"gen_summary_{name}.json")
    out_dir = os.path.join(work_dir, "src-data")
    started = time.perf_counter()
    summary = generate_lean.generate_from_corpus(
        corpus,
        out_dir,
        index_max_laws=index_max_laws,
        index_max_blocks=index_max_blocks,
        root=root,
        summary_path=summary_path,
    )
    result["gen_seconds"] = round(time.perf_counter() - started, 3)
    result["gen_disk_mb"] = _mib(generated_disk_bytes(root))

    counts = summary["counts"]
    result.update(
        {
            "laws": counts["laws_total"],
            "laws_active": counts["laws_active"],
            "laws_inactive": counts["laws_inactive"],
            "blocks": counts["blocks_total"],
            "blocks_active": counts["blocks_active"],
            "blocks_inactive": counts["blocks_inactive"],
            "obligations": {
                kind: len(summary["obligations"][kind])
                for kind in generate_lean.OBLIGATION_KINDS
            },
            "index_shards": summary["shard_counts"]["index"],
            "proof_shards": summary["shard_counts"]["proofs"],
            "theorems": len(summary["theorems"]),
        }
    )

    shortcut_errors = verify_build.check_shortcuts(root)
    result["shortcuts_ok"] = not shortcut_errors
    result["shortcut_errors"] = shortcut_errors[:10]

    if shortcut_errors:
        result["build_exit"] = None
        result["build_ok"] = False
        result["build_output_tail"] = "atajos detectados; no se compila"
        result["axioms_ok"] = False
        result["axioms_seconds"] = 0.0
        result["theorems_checked"] = 0
        result["axiom_errors"] = []
        clean_generated(root)
        return result

    build_exit, build_output, build_seconds, monitor = run_cold_build(root)
    result.update(
        {
            "build_exit": build_exit,
            "build_ok": build_exit == 0,
            "cold_build_seconds": round(build_seconds, 3),
            "peak_working_set_mb": _mib(monitor.peak_working_set),
            "peak_private_mb": _mib(monitor.peak_private),
            "peak_pagefile_mb": _mib(monitor.peak_pagefile),
            "peak_lean_processes": monitor.peak_lean_processes,
            "monitor_samples": monitor.samples,
            "lake_build_disk_mb": _mib(directory_size(os.path.join(root, ".lake", "build"))),
        }
    )

    names = [theorem["name"] for theorem in summary["theorems"]]
    axiom_errors, axiom_seconds, theorems_checked = check_axioms(root, names, build_exit)
    result.update(
        {
            "axioms_seconds": round(axiom_seconds, 3),
            "theorems_checked": theorems_checked,
            "axioms_ok": not axiom_errors,
            "axiom_errors": axiom_errors[:10],
        }
    )
    if build_exit != 0:
        result["build_output_tail"] = build_output[-4000:]

    clean_generated(root)
    return result


def _environment() -> dict:
    lake = verify_build.lake_executable()
    try:
        version = subprocess.run(
            [lake, "--version"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=verify_build.lean_environment(),
        ).stdout.strip()
    except OSError:
        version = ""
    toolchain_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "lean-toolchain")
    toolchain = ""
    if os.path.isfile(toolchain_path):
        with open(toolchain_path, "r", encoding="utf-8") as handle:
            toolchain = handle.read().strip()
    return {
        "python": platform.python_version(),
        "lean_toolchain": toolchain,
        "lake_version": version,
        "cores": os.cpu_count(),
        "platform": platform.platform(),
    }


def _write_results(path: str, payload: dict) -> None:
    directory = os.path.dirname(path)
    if directory:
        os.makedirs(directory, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps(payload, ensure_ascii=False, indent=2) + "\n")


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Banco de escala sintetico 2k/9k")
    parser.add_argument("--scenarios", default="2k,9k")
    parser.add_argument("--index-max-laws", type=int, default=generate_lean.DEFAULT_INDEX_MAX_LAWS)
    parser.add_argument(
        "--index-max-blocks", type=int, default=generate_lean.DEFAULT_INDEX_MAX_BLOCKS
    )
    parser.add_argument("--results", default=RESULTS_PATH)
    parser.add_argument("--root", default=None)
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    root = os.path.abspath(args.root or os.getcwd())
    results_path = os.path.abspath(args.results)
    selected = [name.strip() for name in args.scenarios.split(",") if name.strip()]
    unknown = [name for name in selected if name not in SCENARIOS]
    if unknown:
        print(f"ERROR: escenarios desconocidos: {unknown}", flush=True)
        return 2

    payload: dict = {
        "seed": SEED,
        "fecha_corte": FECHA_CORTE,
        "environment": _environment(),
        "scenarios": {},
    }
    if os.path.isfile(results_path):
        with open(results_path, "r", encoding="utf-8") as handle:
            previous = json.load(handle)
        payload["scenarios"] = previous.get("scenarios", {})

    work_dir = tempfile.mkdtemp(prefix="eslaw-bench-")
    failures = 0
    try:
        for name in selected:
            print(f"=== Escenario {name} ===", flush=True)
            started = time.perf_counter()
            try:
                result = run_scenario(
                    name,
                    SCENARIOS[name],
                    root,
                    work_dir,
                    args.index_max_laws,
                    args.index_max_blocks,
                )
            except Exception:  # noqa: BLE001 - se registra y se continua
                failures += 1
                result = {
                    "scenario": name,
                    "error": traceback.format_exc(),
                    "build_ok": False,
                    "axioms_ok": False,
                }
                try:
                    clean_generated(root)
                except Exception:  # noqa: BLE001
                    pass
            result["wall_seconds"] = round(time.perf_counter() - started, 3)
            payload["scenarios"][name] = result
            _write_results(results_path, payload)
            print(
                f"Escenario {name}: build={result.get('build_exit')} "
                f"axioms_ok={result.get('axioms_ok')} "
                f"wall={result['wall_seconds']} s",
                flush=True,
            )
            if not result.get("build_ok") or not result.get("axioms_ok"):
                failures += 1
    finally:
        shutil.rmtree(work_dir, ignore_errors=True)

    print(f"Resultados: {results_path}", flush=True)
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
