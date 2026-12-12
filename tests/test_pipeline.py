import copy
import gzip
import json
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))

import codec  # noqa: E402
import generate_lean  # noqa: E402
import parse_boe  # noqa: E402
import verify_build  # noqa: E402


def _xml(blocks: str, titulo: str = "Ley de prueba") -> bytes:
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<response><data>
  <metadatos>
    <titulo>{titulo}</titulo>
    <estatus_anulacion>N</estatus_anulacion>
    <estatus_derogacion>N</estatus_derogacion>
    <vigencia_agotada>N</vigencia_agotada>
  </metadatos>
  <texto>{blocks}</texto>
</data></response>""".encode("utf-8")


def _tiny_corpus() -> dict:
    blocks = [
        {"desig": 17, "active": True, "entry": 34},
        {"desig": 17, "active": True, "entry": 34},
        {"desig": 33, "active": True, "entry": 66},
    ]
    inactive_blocks = [
        {"desig": 17, "active": True, "entry": 34},
    ]
    return {
        "fecha_corte": "20261231",
        "law_count": 2,
        "laws": [
            {
                "law_id": 0,
                "boe_id": "BOE-A-2020-00001",
                "status": "active",
                "blocks": blocks,
                "block_count": 3,
                "active_block_count": 3,
                "duplicates": [
                    {
                        "law_id": 0,
                        "desig": 17,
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
                "status": "repealed",
                "blocks": inactive_blocks,
                "block_count": 1,
                "active_block_count": 1,
                "duplicates": [],
            },
        ],
        "layer_a": {
            "total_extracted": 2,
            "categories": {"inactive_law": 1, "valid_law_target": 1},
            "entries": [
                {"category": "inactive_law", "target_law": 1},
                {"category": "valid_law_target", "target_law": 0},
            ],
        },
        "layer_b": {
            "total_extracted": 4,
            "categories": {
                "valid": 1,
                "dangling": 1,
                "inactive_law_block": 1,
                "outgoing_from_inactive_law": 1,
            },
            "entries": [
                {"category": "valid", "source_law": 0, "target_law": 0, "desig": 17},
                {"category": "dangling", "source_law": 0, "target_law": 0, "desig": 33},
                {"category": "inactive_law_block", "source_law": 0, "target_law": 1, "desig": 17},
                {"category": "outgoing_from_inactive_law", "source_law": 1, "target_law": 0, "desig": 17},
            ],
        },
    }


class CodecParityTest(unittest.TestCase):
    def test_encode_desig_and_pack_block_match_lean_layout(self):
        self.assertEqual(codec.encode_desig("article", 0), 1)
        self.assertEqual(codec.encode_desig("article", 14), 225)
        self.assertEqual(codec.encode_desig("article", 14, 1), 1048801)
        self.assertEqual(codec.encode_desig("addDisp", 3, 2, 1, 4), 4398317043762)
        for kind in codec.UNIT_KIND.values():
            desig = codec.encode_desig(kind, 65535, 255, 4095, 255)
            self.assertEqual(codec.desig_kind(desig), kind)
            self.assertEqual(codec.desig_num(desig), 65535)
            self.assertEqual(codec.desig_suffix(desig), 255)
            self.assertEqual(codec.desig_sub(desig), 4095)
            self.assertEqual(codec.desig_letter(desig), 255)
            self.assertEqual(codec.pack_block(desig, True), desig * 2)
            self.assertEqual(codec.pack_block(desig, False), desig * 2 + 1)
            self.assertEqual(codec.block_desig(desig * 2 + 1), desig)
            self.assertFalse(codec.block_is_active(desig * 2 + 1))
        self.assertEqual(
            codec.designation_from_title("Disposición adicional quincuagésima cuarta"),
            (2, 54, 0, 0, 0),
        )
        self.assertEqual(codec.designation_from_title("Artículo 14 bis"), (1, 14, 1, 0, 0))
        self.assertEqual(codec.designation_from_title("Artículo diecinueve"), (1, 19, 0, 0, 0))
        self.assertEqual(codec.designation_from_title("Artículo 588 ter a"), (1, 588, 2, 1, 0))
        self.assertEqual(codec.designation_from_title("Artículo 504 bis 2"), (1, 504, 1, 0, 2))
        self.assertEqual(codec.designation_from_title("Artículo 846 bis a)"), (1, 846, 1, 1, 0))
        self.assertIsNone(codec.designation_from_title("Artículos 907 a 909"))


class CitationExtractionTest(unittest.TestCase):
    def test_blockquote_and_editorial_notes_are_excluded_structurally(self):
        block = """
        <bloque id="a1" tipo="precepto" titulo="Artículo 1">
          <version id_norma="BOE-A-2020-00001" fecha_publicacion="20200101"
                   fecha_vigencia="20200102">
            <p class="articulo">Artículo 1.</p>
            <p class="parrafo">Se remite al artículo 2.</p>
            <blockquote><p>«Artículo 7 del Código Civil»</p></blockquote>
            <p class="nota_pie">Nota editorial: artículo 8.</p>
          </version>
        </bloque>"""
        law = parse_boe.parse_law(0, "BOE-A-2020-00001", _xml(block), "20261231")
        text = law["blocks"][0]["text"]
        citations = parse_boe.extract_citations(
            text, 0, {}, {}, own_desig=codec.encode_desig("article", 1)
        )
        self.assertEqual({citation["num"] for citation in citations}, {2})
        self.assertNotIn("Código Civil", text)
        self.assertNotIn("Nota editorial", text)

        sublettered = parse_boe.extract_citations("artículo 588 ter a. El agente.", 0, {}, {})
        self.assertEqual(
            [(item["num"], item["suffix"], item["letter"]) for item in sublettered],
            [(588, 2, 1)],
        )


class VersionSelectionTest(unittest.TestCase):
    def test_latest_applicable_version_and_caducidad(self):
        block = """
        <bloque id="a1" tipo="precepto" titulo="Artículo 1">
          <version id_norma="A" fecha_publicacion="20100101" fecha_vigencia="20100201">
            <p>texto antiguo</p>
          </version>
          <version id_norma="B" fecha_publicacion="20250101" fecha_vigencia="20990101">
            <p>texto futuro</p>
          </version>
          <version id_norma="C" fecha_publicacion="20240101" fecha_vigencia="20240201">
            <p>texto vigente</p>
          </version>
        </bloque>
        <bloque id="a2" tipo="precepto" titulo="Artículo 2" fecha_caducidad="20250601">
          <version id_norma="D" fecha_publicacion="20240101" fecha_vigencia="20240201">
            <p>texto caducado</p>
          </version>
        </bloque>"""
        law = parse_boe.parse_law(0, "BOE-A-2020-00001", _xml(block), "20261231")
        self.assertEqual(len(law["blocks"]), 2)
        first, second = law["blocks"]
        self.assertEqual(first["version_id_norma"], "C")
        self.assertIn("texto vigente", first["text"])
        self.assertTrue(first["active"])
        self.assertFalse(second["active"])


class DuplicateLawIdTest(unittest.TestCase):
    def test_duplicates_carry_definitive_law_id(self):
        duplicated = """
        <bloque id="a5" tipo="precepto" titulo="Artículo 5">
          <version id_norma="BOE-A-2020-00002" fecha_publicacion="20200101" fecha_vigencia="20200102">
            <p class="articulo">Artículo 5.</p>
          </version>
        </bloque>
        <bloque id="a5bis" tipo="precepto" titulo="Artículo 5">
          <version id_norma="BOE-A-2020-00002" fecha_publicacion="20200101" fecha_vigencia="20200102">
            <p class="articulo">Artículo 5.</p>
          </version>
        </bloque>"""
        single = """
        <bloque id="a1" tipo="precepto" titulo="Artículo 1">
          <version id_norma="BOE-A-2020-00001" fecha_publicacion="20200101" fecha_vigencia="20200102">
            <p class="articulo">Artículo 1.</p>
          </version>
        </bloque>"""
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = os.path.join(tmp, "src-data")
            boe_dir = os.path.join(out_dir, "boe")
            os.makedirs(boe_dir)
            manifest = {
                "fecha_corte": "20261231",
                "laws": [
                    {"boe_id": "BOE-A-2020-00001", "titulo": "Ley primera de prueba"},
                    {"boe_id": "BOE-A-2020-00002", "titulo": "Ley segunda de prueba"},
                ],
            }
            with open(
                os.path.join(out_dir, "manifest.json"), "w", encoding="utf-8", newline="\n"
            ) as handle:
                json.dump(manifest, handle, ensure_ascii=False)
            for boe_id, blocks, titulo in (
                ("BOE-A-2020-00001", single, "Ley primera de prueba"),
                ("BOE-A-2020-00002", duplicated, "Ley segunda de prueba"),
            ):
                with gzip.open(os.path.join(boe_dir, f"{boe_id}.xml.gz"), "wb") as handle:
                    handle.write(_xml(blocks, titulo))

            corpus = parse_boe.build_corpus(out_dir)

        for law in corpus["laws"]:
            for duplicate in law["duplicates"]:
                self.assertEqual(duplicate["law_id"], law["law_id"])
        second = next(law for law in corpus["laws"] if law["law_id"] == 1)
        self.assertEqual({duplicate["law_id"] for duplicate in second["duplicates"]}, {1})


class ObligationDeduplicationTest(unittest.TestCase):
    def test_inactive_sources_are_excluded_and_targets_are_deduplicated(self):
        corpus = _tiny_corpus()
        obligations = generate_lean.unique_obligations(corpus)
        self.assertEqual(list(obligations["valid"]), [(0, 17)])
        self.assertEqual(list(obligations["dangling"]), [(0, 33)])
        self.assertEqual(list(obligations["inactive_law"]), [(1,)])
        self.assertEqual(list(obligations["inactive_law_block"]), [(1, 17)])
        self.assertEqual(list(obligations["duplicate"]), [(0, 17)])
        self.assertEqual(obligations["duplicate"][(0, 17)]["chunk1"], 0)
        self.assertEqual(obligations["duplicate"][(0, 17)]["idx2"], 1)


class AccountingInvariantTest(unittest.TestCase):
    def test_accounting_passes_and_detects_tampering(self):
        corpus = _tiny_corpus()
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = os.path.join(tmp, "src-data")
            summary = generate_lean.generate_from_corpus(corpus, out_dir, root=tmp)
            proofs_dir = os.path.join(tmp, "Gen", "Proofs")

            errors, report = verify_build.validate_accounting(corpus, summary, proofs_dir)
            self.assertEqual(errors, [])
            self.assertEqual(report["emitted_obligations"]["valid"], 1)

            broken_totals = copy.deepcopy(corpus)
            broken_totals["layer_b"]["total_extracted"] += 1
            errors, _ = verify_build.validate_accounting(broken_totals, summary, proofs_dir)
            self.assertTrue(errors)

            broken_summary = copy.deepcopy(summary)
            broken_summary["obligations"]["valid"] = []
            errors, _ = verify_build.validate_accounting(corpus, broken_summary, proofs_dir)
            self.assertTrue(any("obligaciones valid" in error for error in errors))

            proof_path = os.path.join(proofs_dir, "Shard_0000.lean")
            with open(proof_path, "r", encoding="utf-8") as handle:
                proof_source = handle.read()
            omitted = proof_source.replace(
                "    { target := Gen.Index.law_0, desig := 17, chunkIdx := 0, blockIdx := 0 },\n",
                "",
            )
            self.assertNotEqual(omitted, proof_source)
            with open(proof_path, "w", encoding="utf-8", newline="\n") as handle:
                handle.write(omitted)
            errors, _ = verify_build.validate_accounting(corpus, summary, proofs_dir)
            self.assertTrue(any("valid" in error for error in errors))


if __name__ == "__main__":
    unittest.main()
