import csv
import contextlib
import gzip
import hashlib
import io
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))

import codec  # noqa: E402
import export_results  # noqa: E402
import generate_lean  # noqa: E402


def _block(desig: int, active: bool = True, block_id: str = "") -> dict:
    return {
        "id": block_id,
        "desig": desig,
        "active": active,
        "entry": codec.pack_block(desig, active),
    }


def _synthetic_corpus() -> dict:
    art1 = codec.encode_desig("article", 1)
    art2 = codec.encode_desig("article", 2)
    art4 = codec.encode_desig("article", 4)
    art65 = codec.encode_desig("article", 65)

    def citation(category, source_law, target_law, desig, resolution, num, block_id, block_titulo):
        return {
            "source_law": source_law,
            "kind": "article",
            "num": num,
            "suffix": 0,
            "letter": 0,
            "sub": 0,
            "desig": desig,
            "target_law": target_law,
            "resolution": resolution,
            "explicit_target": target_law is not None,
            "text": f"cita de prueba {category}",
            "block_id": block_id,
            "block_titulo": block_titulo,
            "category": category,
        }

    return {
        "fecha_corte": "20260101",
        "law_count": 4,
        "laws": [
            {
                "law_id": 0,
                "boe_id": "BOE-A-2020-00001",
                "titulo": "Ley activa de prueba",
                "status": "active",
                "blocks": [
                    _block(art1, True, "a1"),
                    _block(art1, True, "a1_dup"),
                    _block(art4, False, "a4"),
                ],
                "block_count": 3,
                "active_block_count": 2,
                "duplicates": [
                    {
                        "law_id": 0,
                        "desig": art1,
                        "count": 2,
                        "positions": [
                            {"index": 0, "chunk": 0, "block": 0},
                            {"index": 1, "chunk": 0, "block": 1},
                        ],
                    }
                ],
                "heading_duplicates": [
                    {
                        "law_id": 0,
                        "desig": art1,
                        "count": 2,
                        "positions": [
                            {"index": 0, "chunk": 0, "block": 0},
                            {"index": 1, "chunk": 0, "block": 1},
                        ],
                    }
                ],
            },
            {
                "law_id": 1,
                "boe_id": "BOE-A-2020-00002",
                "titulo": "Ley derogada de prueba",
                "status": "repealed",
                "blocks": [_block(art2)],
                "block_count": 1,
                "active_block_count": 1,
                "duplicates": [],
                "heading_duplicates": [],
            },
            {
                "law_id": 2,
                "boe_id": "BOE-A-2020-00003",
                "titulo": "Ley con vigencia agotada",
                "status": "expired",
                "blocks": [_block(art1)],
                "block_count": 1,
                "active_block_count": 1,
                "duplicates": [],
                "heading_duplicates": [],
            },
            {
                "law_id": 3,
                "boe_id": "BOE-A-2020-00004",
                "titulo": "Ley anulada",
                "status": "annulled",
                "blocks": [_block(art1)],
                "block_count": 1,
                "active_block_count": 1,
                "duplicates": [],
                "heading_duplicates": [],
            },
        ],
        "layer_a": {
            "total_extracted": 5,
            "categories": {
                "valid_law_target": 1,
                "inactive_law": 1,
                "external_not_in_corpus": 1,
                "outgoing_from_inactive_law": 1,
                "unresolved_missing_target": 1,
            },
            "entries": [
                {
                    "source_law": 0,
                    "direction": "posteriores",
                    "target_boe_id": "BOE-A-2020-00001",
                    "target_law": 0,
                    "relation_code": "330",
                    "relation": "CITA",
                    "text": "relacion valida",
                    "category": "valid_law_target",
                },
                {
                    "source_law": 0,
                    "direction": "posteriores",
                    "target_boe_id": "BOE-A-2020-00002",
                    "target_law": 1,
                    "relation_code": "270",
                    "relation": "SE MODIFICA",
                    "text": "relacion inactiva",
                    "category": "inactive_law",
                },
                {
                    "source_law": 0,
                    "direction": "anteriores",
                    "target_boe_id": "BOE-A-1999-99999",
                    "target_law": None,
                    "relation_code": "330",
                    "relation": "CITA",
                    "text": "norma externa",
                    "category": "external_not_in_corpus",
                },
                {
                    "source_law": 1,
                    "direction": "anteriores",
                    "target_boe_id": "",
                    "target_law": 0,
                    "relation_code": "330",
                    "relation": "CITA",
                    "text": "saliente de inactiva",
                    "category": "outgoing_from_inactive_law",
                },
                {
                    "source_law": 2,
                    "direction": "anteriores",
                    "target_boe_id": "",
                    "target_law": None,
                    "relation_code": "330",
                    "relation": "CITA",
                    "text": "destino ausente",
                    "category": "unresolved_missing_target",
                },
            ],
        },
        "layer_b": {
            "total_extracted": 8,
            "categories": {
                "valid": 1,
                "inactive_law": 1,
                "inactive_law_block": 1,
                "inactive_block": 1,
                "dangling": 1,
                "unresolved_external": 1,
                "unresolved_ambiguous": 1,
                "outgoing_from_inactive_law": 1,
            },
            "entries": [
                citation("valid", 0, 0, art1, "resolved", 1, "a1", "Articulo 1"),
                citation("inactive_law", 0, 1, art2, "resolved", 2, "a2", "Articulo 2"),
                citation("inactive_law_block", 1, 1, art2, "resolved", 2, "a2bis", "Articulo 2"),
                citation("inactive_block", 1, 0, art4, "internal", 4, "a4", "Articulo 4"),
                citation("dangling", 1, 0, art65, "internal", 65, "a81", "Art 81"),
                citation("unresolved_external", 2, None, art1, "external", 1, "a1ext", "Articulo 1"),
                citation("unresolved_ambiguous", 2, None, art1, "ambiguous", 1, "a1amb", "Articulo 1"),
                citation("outgoing_from_inactive_law", 1, 0, art1, "external", 1, "a1out", "Articulo 1"),
            ],
        },
    }


def _make_dataset(tmp: str) -> dict:
    src_dir = os.path.join(tmp, "src-data")
    os.makedirs(src_dir)
    corpus = _synthetic_corpus()
    summary = generate_lean.generate_from_corpus(
        corpus,
        src_dir,
        root=tmp,
        summary_path=os.path.join(src_dir, "gen_summary.json"),
    )
    with open(os.path.join(src_dir, "parsed_corpus.json"), "w", encoding="utf-8", newline="\n") as handle:
        json.dump(corpus, handle, ensure_ascii=False)

    manifest = {
        "fecha_corte": "2026-01-01T00:00:00Z",
        "mode": "all-state",
        "source_api": "https://www.boe.es/datosabiertos/api/legislacion-consolidada",
        "total_requested": 4,
        "total_ok": 4,
        "total_errors": 0,
        "missing_analisis_count": 0,
        "laws": [
            {
                "boe_id": law["boe_id"],
                "titulo": law["titulo"],
                "estatus_anulacion": "N",
                "estatus_derogacion": "N",
                "vigencia_agotada": "N",
            }
            for law in corpus["laws"]
        ],
    }
    manifest["laws"][1].update({"estatus_derogacion": "S", "vigencia_agotada": "S"})
    manifest["laws"][2].update({"vigencia_agotada": "S"})
    manifest["laws"][3].update({"estatus_anulacion": "S", "vigencia_agotada": "S"})
    with open(os.path.join(src_dir, "manifest.json"), "w", encoding="utf-8", newline="\n") as handle:
        json.dump(manifest, handle, ensure_ascii=False)

    catalog = {
        "fecha_corte": "2026-01-01T00:00:00Z",
        "source_api": manifest["source_api"],
        "pagination": {
            "page_limit": 2,
            "pages_fetched": 2,
            "total_catalog_records": 4,
            "duplicates_skipped": 0,
        },
        "total": len(manifest["laws"]),
        "items": [
            {"identificador": law["boe_id"], "ambito": {"codigo": "1", "texto": "Estatal"}}
            for law in manifest["laws"]
        ],
    }
    with open(os.path.join(src_dir, "catalog-state.json"), "w", encoding="utf-8", newline="\n") as handle:
        json.dump(catalog, handle, ensure_ascii=False)

    build_log = os.path.join(tmp, "build-log.txt")
    with open(build_log, "w", encoding="utf-8", newline="\n") as handle:
        handle.write("Build completed successfully (12 jobs).\n")

    bench = os.path.join(tmp, "bench-scale.json")
    with open(bench, "w", encoding="utf-8", newline="\n") as handle:
        json.dump(
            {
                "environment": {
                    "lean_toolchain": "leanprover/lean4:v4.36.0",
                    "lake_version": "Lake version 5.0.0",
                }
            },
            handle,
        )

    verify = os.path.join(tmp, "verify.json")
    with open(verify, "w", encoding="utf-8", newline="\n") as handle:
        json.dump({"theorems_eslaw": 2}, handle)

    return {
        "root": tmp,
        "manifest": os.path.join(src_dir, "manifest.json"),
        "catalog": os.path.join(src_dir, "catalog-state.json"),
        "parsed": os.path.join(src_dir, "parsed_corpus.json"),
        "summary": os.path.join(src_dir, "gen_summary.json"),
        "build_log": build_log,
        "bench": bench,
        "verify": verify,
    }


def _args(dataset: dict, out_dir: str, max_plain: float = 20.0) -> list[str]:
    return [
        "--manifest", dataset["manifest"],
        "--catalog", dataset["catalog"],
        "--parsed", dataset["parsed"],
        "--summary", dataset["summary"],
        "--build-log", dataset["build_log"],
        "--bench", dataset["bench"],
        "--verify-json", dataset["verify"],
        "--root", dataset["root"],
        "--out-dir", out_dir,
        "--max-plain-csv-mb", str(max_plain),
    ]


def _read_bytes(path: str) -> bytes:
    with open(path, "rb") as handle:
        return handle.read()


def _run_quiet(args: list[str]) -> int:
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        return export_results.main(args)


class ExportResultsTest(unittest.TestCase):
    def test_full_export_is_deterministic_and_consistent(self):
        with tempfile.TemporaryDirectory() as tmp:
            dataset = _make_dataset(tmp)
            out_dir = os.path.join(tmp, "results")
            os.makedirs(out_dir)
            with open(
                os.path.join(out_dir, "audit-summary.json"), "w", encoding="utf-8", newline="\n"
            ) as handle:
                handle.write('{"split": "dev"}\n')
            self.assertEqual(_run_quiet(_args(dataset, out_dir)), 0)

            with open(os.path.join(out_dir, "counts.json"), encoding="utf-8") as handle:
                counts = json.load(handle)
            self.assertEqual(counts["fecha_corte"], "2026-01-01T00:00:00Z")
            self.assertEqual(counts["laws"]["total"], 4)
            self.assertEqual(counts["laws"]["by_status"], {
                "vigentes": 1, "derogadas": 1, "anuladas": 1, "vigencia_agotada": 1,
            })
            self.assertEqual(counts["layer_a"]["categories"]["inactive_law"], 1)
            self.assertEqual(counts["layer_b"]["categories"]["dangling"], 1)
            self.assertEqual(counts["lean_obligations"]["total"], 6)

            expected_rows = {
                "dangling-refs.csv": 1,
                "inactive-refs.csv": 3,
                "duplicate-designations.csv": 1,
                "capa-a-inactive.csv": 1,
                "unresolved-refs.csv": 2,
            }
            for name, rows in expected_rows.items():
                with open(os.path.join(out_dir, name), encoding="utf-8", newline="") as handle:
                    reader = csv.reader(handle)
                    header = next(reader)
                    data = list(reader)
                self.assertEqual(len(data), rows, name)
                self.assertTrue(header, name)

            with open(os.path.join(out_dir, "dangling-refs.csv"), encoding="utf-8", newline="") as handle:
                row = next(csv.DictReader(handle))
            self.assertEqual(row["source_boe_id"], "BOE-A-2020-00002")
            self.assertEqual(row["source_block_id"], "a81")
            self.assertEqual(row["source_block_titulo"], "Art 81")
            self.assertEqual(row["target_desig"], str(codec.encode_desig("article", 65)))
            self.assertNotEqual(row["source_block_id"], row["target_desig"])
            self.assertEqual(row["target_boe_id"], "BOE-A-2020-00001")
            self.assertEqual(
                row["boe_url"], "https://www.boe.es/buscar/act.php?id=BOE-A-2020-00002"
            )
            self.assertEqual(
                row["target_boe_url"], "https://www.boe.es/buscar/act.php?id=BOE-A-2020-00001"
            )

            with open(os.path.join(out_dir, "inactive-refs.csv"), encoding="utf-8", newline="") as handle:
                inactive_rows = list(csv.DictReader(handle))
            self.assertEqual(
                {(item["category"], item["source_block_id"]) for item in inactive_rows},
                {
                    ("inactive_law", "a2"),
                    ("inactive_law_block", "a2bis"),
                    ("inactive_block", "a4"),
                },
            )
            for item in inactive_rows:
                self.assertTrue(item["source_block_id"])
                self.assertNotEqual(item["source_block_id"], item["target_desig"])

            with open(os.path.join(out_dir, "unresolved-refs.csv"), encoding="utf-8", newline="") as handle:
                unresolved_rows = list(csv.DictReader(handle))
            self.assertEqual(
                {(item["category"], item["source_block_id"]) for item in unresolved_rows},
                {
                    ("unresolved_external", "a1ext"),
                    ("unresolved_ambiguous", "a1amb"),
                },
            )
            for item in unresolved_rows:
                self.assertTrue(item["source_block_id"])
                self.assertNotEqual(item["source_block_id"], item["target_desig"])

            with open(os.path.join(out_dir, "duplicate-designations.csv"), encoding="utf-8", newline="") as handle:
                dup_row = next(csv.DictReader(handle))
            self.assertEqual(dup_row["block_ids"], "c0:b0;c0:b1")
            self.assertEqual(dup_row["xml_block_ids"], "a1;a1_dup")

            before = {
                name: _read_bytes(os.path.join(out_dir, name))
                for name in os.listdir(out_dir)
                if os.path.isfile(os.path.join(out_dir, name))
            }
            self.assertEqual(_run_quiet(_args(dataset, out_dir)), 0)
            after = {
                name: _read_bytes(os.path.join(out_dir, name))
                for name in os.listdir(out_dir)
                if os.path.isfile(os.path.join(out_dir, name))
            }
            self.assertEqual(before, after)

            with open(os.path.join(out_dir, "metadata.json"), encoding="utf-8") as handle:
                metadata = json.load(handle)
            by_path = {item["path"]: item for item in metadata["artifacts"]}
            for artifact in metadata["artifacts"]:
                path = os.path.join(dataset["root"], *artifact["path"].split("/"))
                self.assertEqual(hashlib.sha256(_read_bytes(path)).hexdigest(), artifact["sha256"])
            self.assertEqual(metadata["fecha_corte"], counts["fecha_corte"])
            self.assertEqual(by_path["results/counts.json"]["format"], "json")
            self.assertEqual(by_path["results/dangling-refs.csv"]["rows"], 1)
            audit = by_path["results/audit-summary.json"]
            self.assertEqual((audit["format"], audit["rows"]), ("json", None))
            self.assertEqual(metadata["build_log"]["jobs"], 12)

    def test_unresolved_csv_is_gzipped_only_above_threshold(self):
        with tempfile.TemporaryDirectory() as tmp:
            dataset = _make_dataset(tmp)
            out_dir = os.path.join(tmp, "results")
            # Umbral de 1 KB: las citas no resueltas lo superan, el resto no.
            self.assertEqual(_run_quiet(_args(dataset, out_dir, max_plain=0.0002)), 0)

            gz_path = os.path.join(out_dir, "unresolved-refs.csv.gz")
            self.assertTrue(os.path.isfile(gz_path))
            self.assertFalse(os.path.exists(os.path.join(out_dir, "unresolved-refs.csv")))
            self.assertTrue(os.path.isfile(os.path.join(out_dir, "dangling-refs.csv")))

            first = _read_bytes(gz_path)
            with open(gz_path, "rb") as handle:
                raw = handle.read()
            text = gzip.decompress(raw).decode("utf-8")
            rows = list(csv.reader(io.StringIO(text)))
            self.assertEqual(len(rows) - 1, 2)

            with open(os.path.join(out_dir, "metadata.json"), encoding="utf-8") as handle:
                metadata = json.load(handle)
            artifact = next(
                item for item in metadata["artifacts"]
                if item["path"].endswith("unresolved-refs.csv.gz")
            )
            self.assertEqual(artifact["format"], "csv.gz")
            self.assertEqual(artifact["rows"], 2)
            self.assertEqual(hashlib.sha256(first).hexdigest(), artifact["sha256"])

            self.assertEqual(_run_quiet(_args(dataset, out_dir, max_plain=0.0002)), 0)
            self.assertEqual(_read_bytes(gz_path), first)

    def test_broken_accounting_writes_no_artifacts(self):
        with tempfile.TemporaryDirectory() as tmp:
            dataset = _make_dataset(tmp)
            with open(dataset["parsed"], encoding="utf-8") as handle:
                parsed = json.load(handle)
            parsed["layer_b"]["total_extracted"] += 1
            with open(dataset["parsed"], "w", encoding="utf-8", newline="\n") as handle:
                json.dump(parsed, handle, ensure_ascii=False)

            out_dir = os.path.join(tmp, "results")
            self.assertNotEqual(_run_quiet(_args(dataset, out_dir)), 0)
            self.assertFalse(os.path.exists(os.path.join(out_dir, "counts.json")))
            self.assertFalse(os.path.exists(os.path.join(out_dir, "metadata.json")))
            leftovers = (
                [name for name in os.listdir(out_dir) if name.endswith((".csv", ".gz", ".json"))]
                if os.path.isdir(out_dir)
                else []
            )
            self.assertEqual(leftovers, [])

    def test_incomplete_download_writes_no_artifacts(self):
        with tempfile.TemporaryDirectory() as tmp:
            dataset = _make_dataset(tmp)
            with open(dataset["manifest"], encoding="utf-8") as handle:
                manifest = json.load(handle)
            manifest["total_errors"] = 1
            with open(dataset["manifest"], "w", encoding="utf-8", newline="\n") as handle:
                json.dump(manifest, handle, ensure_ascii=False)

            out_dir = os.path.join(tmp, "results")
            self.assertNotEqual(_run_quiet(_args(dataset, out_dir)), 0)
            self.assertFalse(os.path.exists(out_dir))

    def test_catalog_law_absent_from_manifest_writes_no_artifacts(self):
        with tempfile.TemporaryDirectory() as tmp:
            dataset = _make_dataset(tmp)
            with open(dataset["catalog"], encoding="utf-8") as handle:
                catalog = json.load(handle)
            catalog["items"].append(
                {"identificador": "BOE-A-2020-00099", "ambito": {"codigo": "1"}}
            )
            catalog["total"] = len(catalog["items"])
            with open(dataset["catalog"], "w", encoding="utf-8", newline="\n") as handle:
                json.dump(catalog, handle, ensure_ascii=False)

            out_dir = os.path.join(tmp, "results")
            self.assertNotEqual(_run_quiet(_args(dataset, out_dir)), 0)
            self.assertFalse(os.path.exists(out_dir))

    def test_desig_label_enie_toolchain_detection_and_strict_validation(self):
        desig_enie = codec.encode_desig("article", 588, 2, letter=27)
        self.assertEqual(export_results.desig_label(desig_enie), "artículo 588 ter ñ")

        with tempfile.TemporaryDirectory() as tmp:
            with open(os.path.join(tmp, "lean-toolchain"), "w", encoding="utf-8", newline="\n") as handle:
                handle.write("leanprover/lean4:v4.36.0\n")
            with mock.patch.object(
                export_results,
                "_command_first_line",
                side_effect=["Lean (version 4.36.0)", "Lake version 5.0.0"],
            ):
                tc = export_results.detect_toolchain(tmp, {})
            self.assertEqual(tc["lean_toolchain"], "leanprover/lean4:v4.36.0")
            self.assertEqual(tc["lean_version"], "Lean (version 4.36.0)")
            self.assertEqual(tc["lake_version"], "Lake version 5.0.0")

            with mock.patch.object(export_results, "_command_first_line", return_value=None):
                fallback = export_results.detect_toolchain(
                    tmp, {"lean_toolchain": "leanprover/lean4:v4.9.0", "lake_version": "Lake fallback"}
                )
            self.assertEqual(fallback["lean_version"], "v4.36.0")
            self.assertEqual(fallback["lake_version"], "Lake fallback")

        # Discrepancia de fecha_corte entre parsed_corpus y manifest debe abortar sin escribir salida.
        with tempfile.TemporaryDirectory() as tmp:
            dataset = _make_dataset(tmp)
            with open(dataset["parsed"], encoding="utf-8") as handle:
                parsed = json.load(handle)
            parsed["fecha_corte"] = "20260102"
            with open(dataset["parsed"], "w", encoding="utf-8", newline="\n") as handle:
                json.dump(parsed, handle, ensure_ascii=False)
            out_dir = os.path.join(tmp, "results")
            self.assertNotEqual(_run_quiet(_args(dataset, out_dir)), 0)
            self.assertFalse(os.path.exists(os.path.join(out_dir, "counts.json")))

        # Discrepancia en subestados inactivos (repealed vs expired con igual total activo) debe abortar.
        with tempfile.TemporaryDirectory() as tmp:
            dataset = _make_dataset(tmp)
            with open(dataset["parsed"], encoding="utf-8") as handle:
                parsed = json.load(handle)
            parsed["laws"][1]["status"] = "expired"
            with open(dataset["parsed"], "w", encoding="utf-8", newline="\n") as handle:
                json.dump(parsed, handle, ensure_ascii=False)
            out_dir = os.path.join(tmp, "results")
            self.assertNotEqual(_run_quiet(_args(dataset, out_dir)), 0)
            self.assertFalse(os.path.exists(os.path.join(out_dir, "counts.json")))


if __name__ == "__main__":
    unittest.main()
