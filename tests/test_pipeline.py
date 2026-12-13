import copy
import gzip
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))

import codec  # noqa: E402
import generate_lean  # noqa: E402
import parse_boe  # noqa: E402
import verify_build  # noqa: E402


def _xml(blocks: str, titulo: str = "Ley de prueba", referencias: str = "") -> bytes:
    analisis = f"<analisis><referencias>{referencias}</referencias></analisis>" if referencias else ""
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<response><data>
  <metadatos>
    <titulo>{titulo}</titulo>
    <estatus_anulacion>N</estatus_anulacion>
    <estatus_derogacion>N</estatus_derogacion>
    <vigencia_agotada>N</vigencia_agotada>
  </metadatos>
  {analisis}
  <texto>{blocks}</texto>
</data></response>""".encode("utf-8")


def _build_temp_corpus(laws_spec: list[tuple[str, str, str, str]]) -> dict:
    """Crea un corpus temporal desde tuplas ``(boe_id, titulo, blocks_xml, refs_xml)``."""
    with tempfile.TemporaryDirectory() as tmp:
        out_dir = os.path.join(tmp, "src-data")
        boe_dir = os.path.join(out_dir, "boe")
        os.makedirs(boe_dir)
        manifest = {
            "fecha_corte": "20261231",
            "laws": [{"boe_id": boe_id, "titulo": titulo} for boe_id, titulo, _, _ in laws_spec],
        }
        with open(
            os.path.join(out_dir, "manifest.json"), "w", encoding="utf-8", newline="\n"
        ) as handle:
            json.dump(manifest, handle, ensure_ascii=False)
        for boe_id, titulo, blocks_xml, refs_xml in laws_spec:
            with gzip.open(os.path.join(boe_dir, f"{boe_id}.xml.gz"), "wb") as handle:
                handle.write(_xml(blocks_xml, titulo, refs_xml))
        return parse_boe.build_corpus(out_dir)


def _article_block(num_label: str, body: str, block_id: str | None = None) -> str:
    bid = block_id or f"a_{num_label.replace(' ', '_')}"
    return f"""
    <bloque id="{bid}" tipo="precepto" titulo="Artículo {num_label}">
      <version id_norma="BOE-TEST" fecha_publicacion="20200101" fecha_vigencia="20200102">
        <p class="articulo">Artículo {num_label}.</p>
        <p class="parrafo">{body}</p>
      </version>
    </bloque>"""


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
                {"category": "dangling", "source_law": 0, "target_law": 0, "desig": 49},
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
        self.assertEqual(codec.designation_from_title("Artículo 588 ter ñ"), (1, 588, 2, 27, 0))
        self.assertEqual(codec.designation_from_title("Artículo 504 bis 2"), (1, 504, 1, 0, 2))
        self.assertEqual(codec.designation_from_title("Artículo 846 bis a)"), (1, 846, 1, 1, 0))
        self.assertEqual(codec.designation_from_title("Artículo 153.bis"), (1, 153, 1, 0, 0))
        self.assertEqual(codec.designation_from_title("Artículo único"), (1, 0, 0, 0, 0))
        self.assertEqual(
            codec.designation_from_title("Disposición adicional 1.ª bis"), (2, 1, 1, 0, 0)
        )
        self.assertIsNone(codec.designation_from_title("Artículos 907 a 909"))

    def test_enie_preservation_and_bounds_validation(self):
        self.assertEqual(codec.letter_index("ñ"), 27)
        self.assertEqual(codec.letter_index("Ñ"), 27)
        self.assertEqual(codec.strip_accents("Constitución Española"), "Constitucion Espanola")
        self.assertEqual(
            codec.strip_accents("Constitución Española", preserve_enie=True),
            "Constitucion Española",
        )
        self.assertTrue(codec.valid_desig_fields("article", 65535, 32, 4095, 27))
        self.assertFalse(codec.valid_desig_fields("article", 65536))
        self.assertFalse(codec.valid_desig_fields("article", 1, sub=4096))
        self.assertFalse(codec.valid_desig_fields("article", 1, suffix=256))
        self.assertFalse(codec.valid_desig_fields("article", 1, letter=256))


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

    def test_spanish_morphology_apartados_dispositions_and_oversized_numbers(self):
        text = (
            "Conforme al apartado 2 del artículo 14, el artículo 15.2, "
            "el artículo 16, apartado 3, la letra b) del apartado 2 del artículo 17, "
            "el artículo 18.1.a), el artículo 504 bis 2, el artículo 588 ter ñ, "
            "el artículo único, el artículo diecinueve, "
            "la disposición adicional 1.ª bis, la disposición final quincuagésima cuarta quáter "
            "y el artículo 999999 no deben fallar."
        )
        citations = parse_boe.extract_citations(text, 0, {}, {})
        by_key = {(c["kind"], c["num"], c["suffix"]): c for c in citations}

        self.assertEqual(by_key[("article", 14, 0)]["cited_sub"], 2)
        self.assertEqual(by_key[("article", 14, 0)]["sub"], 0)
        self.assertEqual(by_key[("article", 15, 0)]["cited_sub"], 2)
        self.assertEqual(by_key[("article", 15, 0)]["sub"], 0)
        self.assertEqual(by_key[("article", 16, 0)]["cited_sub"], 3)
        self.assertEqual(by_key[("article", 17, 0)]["cited_sub"], 2)
        self.assertEqual(by_key[("article", 17, 0)]["cited_letter"], 2)
        self.assertEqual(by_key[("article", 18, 0)]["cited_sub"], 1)
        self.assertEqual(by_key[("article", 18, 0)]["cited_letter"], 1)
        self.assertEqual(by_key[("article", 504, 1)]["sub"], 2)
        self.assertEqual(by_key[("article", 588, 2)]["letter"], 27)
        self.assertIn(("article", 0, 0), by_key)
        self.assertIn(("article", 19, 0), by_key)
        self.assertIn(("addDisp", 1, 1), by_key)
        self.assertIn(("finalDisp", 54, 3), by_key)
        self.assertNotIn(("article", 999999, 0), by_key)

        # Un bloque con numero > 65535 se descarta sin ValueError.
        giant_xml = _xml(_article_block("70000", "Contenido."))
        giant_law = parse_boe.parse_law(0, "BOE-A-2020-99999", giant_xml, "20261231")
        self.assertEqual(giant_law["blocks"], [])
        self.assertEqual(len(giant_law["skipped_blocks"]), 1)

    def test_ranges_and_relative_article_references(self):
        expanded = parse_boe.extract_citations("Véanse los artículos 10 a 15 de esta ley.", 0, {}, {})
        self.assertEqual([c["num"] for c in expanded], [10, 11, 12, 13, 14, 15])

        bounded = parse_boe.extract_citations("Los artículos 1 al 200 de esta ley.", 0, {}, {})
        self.assertEqual([c["num"] for c in bounded], [1, 200])

        not_range = parse_boe.extract_citations("Conforme al artículo 10 a 15 días de plazo.", 0, {}, {})
        self.assertEqual([c["num"] for c in not_range], [10])

        blocks = (
            _article_block("1", "Ver el artículo anterior y el artículo siguiente.")
            + _article_block("2", "Ver el artículo anterior y el artículo siguiente.")
            + _article_block("3", "Ver el artículo anterior y «el artículo siguiente».")
        )
        corpus = _build_temp_corpus([("BOE-A-2020-00010", "Ley 1/2020", blocks, "")])
        by_block = {}
        for entry in corpus["layer_b"]["entries"]:
            by_block.setdefault(entry["block_titulo"], []).append((entry["num"], entry["category"]))
        self.assertEqual(by_block["Artículo 1"], [(0, "unresolved_ambiguous"), (2, "valid")])
        self.assertEqual(by_block["Artículo 2"], [(1, "valid"), (3, "valid")])
        self.assertEqual(by_block["Artículo 3"], [(0, "unresolved_ambiguous"), (2, "valid")])

        titulo_to_id = {block["titulo"]: block["id"] for block in corpus["laws"][0]["blocks"]}
        self.assertEqual(
            {entry["block_id"] for entry in corpus["layer_b"]["entries"]},
            {"a_1", "a_2", "a_3"},
        )
        for entry in corpus["layer_b"]["entries"]:
            self.assertEqual(entry["block_id"], titulo_to_id[entry["block_titulo"]])

    def test_long_window_captures_statute_past_dotted_apartado(self):
        corpus_by_boe = {"BOE-A-2015-11724": 1}
        text = "previsto en el artículo 47 bis. 1. a) del texto refundido de la Ley General de la Seguridad Social."
        citations = parse_boe.extract_citations(text, 0, corpus_by_boe, {})
        self.assertEqual(len(citations), 1)
        c = citations[0]
        self.assertEqual((c["num"], c["suffix"], c["cited_sub"], c["cited_letter"]), (47, 1, 1, 1))
        self.assertEqual((c["resolution"], c["target_law"]), ("resolved", 1))

    def test_compound_spanish_word_articles_as_heading_and_citation(self):
        # Encabezado propio con cardinal compuesto no genera autocita fantasma.
        heading_31 = parse_boe.extract_citations(
            "Artículo treinta y uno. Contenido sin citas.",
            0,
            {},
            {},
            own_desig=codec.encode_desig("article", 31),
        )
        self.assertEqual(heading_31, [])

        heading_243_bis = parse_boe.extract_citations(
            "Artículo doscientos cuarenta y tres bis. Remite al artículo treinta y uno "
            "y al artículo doscientos cuarenta y tres bis, así como al artículo diez y en el artículo veinte.",
            0,
            {},
            {},
            own_desig=codec.encode_desig("article", 243, 1),
        )
        self.assertEqual(
            [(c["num"], c["suffix"]) for c in heading_243_bis],
            [(10, 0), (20, 0), (31, 0), (243, 1)],
        )

    def test_dotted_list_items_after_sentence_period_are_not_consumed(self):
        statute_map = {("ley", 39, 2015): 1}
        text_a = "Lo previsto en el apartado 1 del artículo 143. b) Autorizar un Estatuto."
        cits_a = parse_boe.extract_citations(text_a, 0, {}, statute_map)
        self.assertEqual(len(cits_a), 1)
        self.assertEqual(
            (cits_a[0]["num"], cits_a[0]["cited_sub"], cits_a[0]["cited_letter"]),
            (143, 1, 0),
        )

        text_b = "a) Conforme al artículo 55. b) Lo previsto en la Ley 39/2015."
        cits_b = parse_boe.extract_citations(text_b, 0, {}, statute_map)
        self.assertEqual(len(cits_b), 1)
        self.assertEqual(
            (cits_b[0]["num"], cits_b[0]["cited_letter"], cits_b[0]["resolution"], cits_b[0]["target_law"]),
            (55, 0, "internal", 0),
        )

        text_c = "previstos en el artículo 98.2. i) Cualesquiera otros que les reconozcan la Constitución y las leyes."
        cits_c = parse_boe.extract_citations(text_c, 0, {"BOE-A-1978-31229": 2}, statute_map)
        self.assertEqual(len(cits_c), 1)
        self.assertEqual(
            (
                cits_c[0]["num"],
                cits_c[0]["cited_sub"],
                cits_c[0]["cited_letter"],
                cits_c[0]["resolution"],
                cits_c[0]["target_law"],
            ),
            (98, 2, 0, "internal", 0),
        )

    def test_period_after_full_word_articulo_does_not_start_citation(self):
        self.assertEqual(
            parse_boe.extract_citations("Según este artículo. 2. Para la instrucción del expediente.", 0, {}, {}),
            [],
        )
        abbreviated = parse_boe.extract_citations("Véanse el art. 2 y los arts. 2 y 3.", 0, {}, {})
        self.assertEqual([c["num"] for c in abbreviated], [2, 2, 3])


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
        </bloque>
        <bloque id="a3" tipo="precepto" titulo="Artículo 3">
          <version id_norma="E" fecha_publicacion="20240101" fecha_vigencia="20240201">
            <p>(Derogado)</p>
          </version>
        </bloque>"""
        refs = """
        <anteriores>
          <anterior><id_norma>BOE-A-1978-31229</id_norma><relacion codigo="330">CITA</relacion><texto>CE</texto></anterior>
        </anteriores>"""
        law = parse_boe.parse_law(0, "BOE-A-2020-00001", _xml(block, referencias=refs), "20261231")
        self.assertEqual(len(law["blocks"]), 3)
        first, second, third = law["blocks"]
        self.assertEqual(first["version_id_norma"], "C")
        self.assertIn("texto vigente", first["text"])
        self.assertTrue(first["active"])
        self.assertFalse(second["active"])
        self.assertFalse(third["active"])
        self.assertEqual(len(law["_layer_a_raw"]), 1)
        self.assertEqual(law["_layer_a_raw"][0]["target_boe_id"], "BOE-A-1978-31229")

    def test_future_only_block_excluded_while_undated_version_kept(self):
        blocks = """
        <bloque id="a1" tipo="precepto" titulo="Artículo 1">
          <version id_norma="X" fecha_publicacion="20200101" fecha_vigencia="20200102">
            <p>Artículo 1. Conforme al artículo 2.</p>
          </version>
        </bloque>
        <bloque id="a2" tipo="precepto" titulo="Artículo 2">
          <version id_norma="X" fecha_publicacion="20200101">
            <p>Artículo 2. Sin fecha de vigencia explícita.</p>
          </version>
        </bloque>
        <bloque id="a3" tipo="precepto" titulo="Artículo 3">
          <version id_norma="Y" fecha_publicacion="20261201" fecha_vigencia="20270101">
            <p>Artículo 3. Remite al artículo 99 de esta ley.</p>
          </version>
        </bloque>"""
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = os.path.join(tmp, "src-data")
            boe_dir = os.path.join(out_dir, "boe")
            os.makedirs(boe_dir)
            manifest = {
                "fecha_corte": "2026-12-12",
                "laws": [{"boe_id": "BOE-A-2020-00077", "titulo": "Ley 77/2020"}],
            }
            with open(
                os.path.join(out_dir, "manifest.json"), "w", encoding="utf-8", newline="\n"
            ) as handle:
                json.dump(manifest, handle, ensure_ascii=False)
            with gzip.open(os.path.join(boe_dir, "BOE-A-2020-00077.xml.gz"), "wb") as handle:
                handle.write(_xml(blocks, "Ley 77/2020"))
            corpus = parse_boe.build_corpus(out_dir)

        law = corpus["laws"][0]
        self.assertEqual([b["id"] for b in law["blocks"]], ["a1", "a2"])
        self.assertTrue(all(b["active"] for b in law["blocks"]))
        self.assertEqual(law["future_blocks_excluded"], 1)
        self.assertEqual(corpus["stats"]["future_blocks_excluded"], 1)
        self.assertFalse(any(e["block_id"] == "a3" for e in corpus["layer_b"]["entries"]))
        self.assertEqual(len(corpus["layer_b"]["entries"]), 1)
        self.assertEqual(corpus["layer_b"]["entries"][0]["category"], "valid")

    def test_inline_spans_and_parenthetical_repeal_blocks(self):
        blocks = (
            """
            <bloque id="a1" tipo="precepto" titulo="Artículo 1">
              <version id_norma="X" fecha_publicacion="20220101" fecha_vigencia="20220102">
                <p class="articulo">Artículo 1.</p>
                <p class="parrafo">Conforme a los artículos 1 y 2 del Real De<span class="no_partir">creto-ley</span> 18/2021 y al artículo 2 (derogado) de esta ley.</p>
              </version>
            </bloque>
            <bloque id="a2" tipo="precepto" titulo="Artículo 2">
              <version id_norma="X" fecha_publicacion="20220101" fecha_vigencia="20220102">
                <p class="articulo">Artículo 2.º</p>
                <p class="parrafo"><strong>(Derogado)</strong></p>
                <blockquote><p class="nota_pie">Se deroga por el artículo 99 de esta ley.</p></blockquote>
              </version>
            </bloque>
            <bloque id="a2b" tipo="precepto" titulo="Artículo segundo">
              <version id_norma="X" fecha_publicacion="20220101" fecha_vigencia="20220102">
                <p class="articulo">Artículo segundo.</p>
                <p class="parrafo">Vigente.</p>
              </version>
            </bloque>
            <bloque id="a3" tipo="precepto" titulo="Artículo 3" fecha_caducidad="20250101">
              <version id_norma="X" fecha_publicacion="20220101" fecha_vigencia="20220102">
                <p class="articulo">Artículo 3.</p>
                <p class="parrafo">Remite al artículo 88 de esta ley.</p>
              </version>
            </bloque>
            <bloque id="df3" tipo="precepto" titulo="Disposición final tercera">
              <version id_norma="X" fecha_publicacion="20220101" fecha_vigencia="20220102">
                <p class="articulo">Disposición final tercera. (Derogada)</p>
              </version>
            </bloque>"""
        )
        rdl_blocks = _article_block("1", "Uno.") + _article_block("2", "Dos.")
        ley_blocks = _article_block("1", "Uno.")
        corpus = _build_temp_corpus(
            [
                ("BOE-A-2021-15768", "Real Decreto-ley 18/2021, de 28 de septiembre", rdl_blocks, ""),
                ("BOE-A-2021-21006", "Ley 18/2021, de 20 de diciembre", ley_blocks, ""),
                ("BOE-A-2022-2849", "Ley 1/2022, de prueba", blocks, ""),
            ]
        )
        src = next(law for law in corpus["laws"] if law["boe_id"] == "BOE-A-2022-2849")
        by_id = {b["id"]: b for b in src["blocks"]}
        self.assertTrue(by_id["a1"]["active"])
        self.assertFalse(by_id["a2"]["active"])
        self.assertTrue(by_id["a2b"]["active"])
        self.assertFalse(by_id["a3"]["active"])
        self.assertFalse(by_id["df3"]["active"])
        self.assertEqual(src["duplicates"], [])
        self.assertNotIn("a3", {e["block_id"] for e in corpus["layer_b"]["entries"]})
        rdl_id = next(law["law_id"] for law in corpus["laws"] if law["boe_id"] == "BOE-A-2021-15768")
        a1_entries = [e for e in corpus["layer_b"]["entries"] if e["block_id"] == "a1"]
        self.assertIn((rdl_id, 2, "valid"), {(e["target_law"], e["num"], e["category"]) for e in a1_entries})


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

    def test_heading_duplicates_are_separated_from_precepto_duplicates(self):
        blocks = (
            """
            <bloque id="t1" tipo="encabezado" titulo="TÍTULO I">
              <version id_norma="X" fecha_publicacion="20200101" fecha_vigencia="20200102"><p>TÍTULO I</p></version>
            </bloque>
            <bloque id="c1a" tipo="encabezado" titulo="CAPÍTULO I">
              <version id_norma="X" fecha_publicacion="20200101" fecha_vigencia="20200102"><p>CAPÍTULO I</p></version>
            </bloque>
            """
            + _article_block("1", "Texto uno.", "a1")
            + """
            <bloque id="t2" tipo="encabezado" titulo="TÍTULO II">
              <version id_norma="X" fecha_publicacion="20200101" fecha_vigencia="20200102"><p>TÍTULO II</p></version>
            </bloque>
            <bloque id="c1b" tipo="encabezado" titulo="CAPÍTULO I">
              <version id_norma="X" fecha_publicacion="20200101" fecha_vigencia="20200102"><p>CAPÍTULO I</p></version>
            </bloque>
            """
            + _article_block("1", "Texto uno duplicado.", "a1_dup")
        )
        corpus = _build_temp_corpus([("BOE-A-2020-00050", "Ley 50/2020", blocks, "")])
        law = corpus["laws"][0]
        self.assertEqual(len(law["duplicates"]), 1)
        self.assertEqual(law["duplicates"][0]["desig"], codec.encode_desig("article", 1))
        self.assertEqual(len(law["heading_duplicates"]), 1)
        self.assertEqual(law["heading_duplicates"][0]["desig"], codec.encode_desig("chapter", 1))

        obligations = generate_lean.unique_obligations(corpus)
        self.assertEqual(list(obligations["duplicate"]), [(0, codec.encode_desig("article", 1))])


class AntiFalsePositiveGoldenTest(unittest.TestCase):
    def test_quotes_and_modifying_context_never_become_dangling_on_modifier(self):
        target_blocks = _article_block("6 bis", "Registro de actividades.")
        modifier_blocks = (
            _article_block(
                "1",
                "Entre comillas: «artículo 99» y “artículo 88”.",
            )
            + """
            <bloque id="df1" tipo="precepto" titulo="Disposición final primera">
              <version id_norma="M" fecha_publicacion="20200101" fecha_vigencia="20200102">
                <p>Disposición final primera. Modificación de la Ley 19/2013. Se añade un nuevo artículo 6 bis, con la siguiente redacción: «Artículo 6 bis. Texto nuevo.»</p>
              </version>
            </bloque>
            <bloque id="df2" tipo="precepto" titulo="Disposición final segunda">
              <version id_norma="M" fecha_publicacion="20200101" fecha_vigencia="20200102">
                <p>Disposición final segunda. Modificación de normativa previa. Uno. Se suprime el artículo 77 bis y el artículo 88 bis queda redactado como sigue: «...»</p>
              </version>
            </bloque>"""
        )
        corpus = _build_temp_corpus(
            [
                ("BOE-A-2013-12887", "Ley 19/2013, de transparencia", target_blocks, ""),
                ("BOE-A-2018-16673", "Ley Orgánica 3/2018", modifier_blocks, ""),
            ]
        )
        categories = corpus["layer_b"]["categories"]
        self.assertEqual(categories.get("dangling", 0), 0)
        by_num = {(c["block_titulo"], c["num"], c["suffix"]): c["category"] for c in corpus["layer_b"]["entries"]}
        self.assertEqual(by_num[("Artículo 1", 99, 0)], "unresolved_ambiguous")
        self.assertEqual(by_num[("Artículo 1", 88, 0)], "unresolved_ambiguous")
        self.assertEqual(by_num[("Disposición final primera", 6, 1)], "valid")
        self.assertEqual(by_num[("Disposición final segunda", 77, 1)], "unresolved_ambiguous")
        self.assertEqual(by_num[("Disposición final segunda", 88, 1)], "unresolved_ambiguous")

    def test_dotted_thousands_homonyms_autonomic_anaphoras_and_out_of_range(self):
        cc_blocks = _article_block("1", "Uno.") + _article_block("1902", "Daño extracontractual.")
        short_blocks = (
            _article_block("1", "Uno.")
            + _article_block("14", "Catorce.")
            + _article_block("50", "Cincuenta.")
            + _article_block(
                "2",
                "Aplica el artículo 1.902 del Código Civil, el artículo 14.2 de esta ley, "
                "el artículo 1.200 de esta ley, el artículo 2015 de esta ley, "
                "el artículo 99 de la presente ley, el artículo 500, "
                "el artículo 1 de la citada ley, el artículo 1 de dicha norma, "
                "el artículo 1 de la misma, el artículo 1 del referido código, "
                "el artículo 1 de ese texto refundido, "
                "el artículo 1 de la Ley 5/2020, "
                "el artículo 3 de la Ley 39/2015, de la Comunidad Autónoma de Aragón, "
                "el artículo 4 de la Ley 39/2015 del Parlamento de Cataluña, "
                "el artículo 5 de la Ley Foral 10/2015, "
                "el artículo 999 de la Ley 39/2015.",
            )
        )
        l39_blocks = _article_block("1", "Objeto.") + _article_block("133", "Final.")
        hom1 = _article_block("1", "Homonima A.")
        hom2 = _article_block("1", "Homonima B.")

        corpus = _build_temp_corpus(
            [
                ("BOE-A-1889-4763", "Código Civil", cc_blocks, ""),
                ("BOE-A-2015-10565", "Ley 39/2015, del Procedimiento Administrativo Común", l39_blocks, ""),
                ("BOE-A-2020-00001", "Ley 5/2020, primera", hom1, ""),
                ("BOE-A-2020-00002", "Ley 5/2020, segunda", hom2, ""),
                ("BOE-A-2021-00001", "Ley 1/2021, corta", short_blocks, ""),
            ]
        )
        entries = [e for e in corpus["layer_b"]["entries"] if e["block_titulo"] == "Artículo 2"]

        def cat_for(substr: str) -> str:
            matches = [e["category"] for e in entries if substr in e["text"]]
            self.assertEqual(len(matches), 1, f"esperada 1 coincidencia para {substr!r}, obtenidas {matches}")
            return matches[0]

        self.assertEqual(cat_for("1.902 del Código"), "valid")
        self.assertEqual(cat_for("14.2 de esta"), "valid")
        self.assertEqual(cat_for("1.200 de esta"), "unresolved_ambiguous")
        self.assertEqual(cat_for("2015 de esta"), "unresolved_ambiguous")
        self.assertEqual(cat_for("99 de la presente"), "dangling")
        self.assertEqual(cat_for("999 de la Ley 39/2015"), "dangling")
        self.assertEqual(cat_for("500,"), "unresolved_ambiguous")
        self.assertEqual(cat_for("1 de la citada"), "unresolved_ambiguous")
        self.assertEqual(cat_for("1 de dicha"), "unresolved_ambiguous")
        self.assertEqual(cat_for("1 de la misma"), "unresolved_ambiguous")
        self.assertEqual(cat_for("1 del referido"), "unresolved_ambiguous")
        self.assertEqual(cat_for("1 de ese texto"), "unresolved_ambiguous")
        self.assertEqual(cat_for("Ley 5/2020"), "unresolved_ambiguous")
        self.assertEqual(cat_for("3 de la Ley 39/2015"), "unresolved_external")
        self.assertEqual(cat_for("4 de la Ley 39/2015"), "unresolved_external")
        self.assertEqual(cat_for("5 de la Ley Foral"), "unresolved_external")

    def test_anaphora_and_homonym_not_overwritten_while_canonical_approval_disambiguates(self):
        corpus_by_boe = {
            "BOE-A-1889-4763": 1,
            "BOE-A-1998-16718": 2,
            "BOE-A-1995-7730": 3,
            "BOE-A-2015-11430": 4,
        }
        statute_map = {
            ("ley", 29, 1998): 2,
            ("ley", 5, 2020): None,
            ("real decreto legislativo", 2, 2015): 4,
        }
        anaphora_cits = parse_boe.extract_citations(
            "Conforme al artículo 70 de la misma y en el artículo 44 de la Ley 29/1998.",
            0,
            corpus_by_boe,
            statute_map,
        )
        by_num = {c["num"]: (c["resolution"], c["target_law"]) for c in anaphora_cits}
        self.assertEqual(by_num[70], ("ambiguous", None))
        self.assertEqual(by_num[44], ("resolved", 2))

        homonym_cits = parse_boe.extract_citations(
            "Según el artículo 99 de la Ley 5/2020 y en el Código Civil.",
            0,
            corpus_by_boe,
            statute_map,
        )
        self.assertEqual(len(homonym_cits), 1)
        self.assertEqual((homonym_cits[0]["resolution"], homonym_cits[0]["target_law"]), ("ambiguous", None))

        approved_cits = parse_boe.extract_citations(
            "Previsto en el artículo 15 del Estatuto de los Trabajadores, "
            "aprobado por Real Decreto Legislativo 2/2015.",
            0,
            corpus_by_boe,
            statute_map,
        )
        self.assertEqual(len(approved_cits), 1)
        self.assertEqual((approved_cits[0]["resolution"], approved_cits[0]["target_law"]), ("resolved", 4))

    def test_ordinary_article_with_modificacion_del_contrato_is_not_modifying_block(self):
        l39_blocks = _article_block("1", "Objeto.") + _article_block("10", "Diez.")
        src_blocks = (
            _article_block(
                "205",
                "Modificación del contrato. Conforme a la Ley 39/2015, se aplicará el artículo 206.",
            )
            + _article_block("206", "Régimen de modificación contractual.")
            + """
            <bloque id="df2" tipo="precepto" titulo="Disposición final segunda">
              <version id_norma="S" fecha_publicacion="20200101" fecha_vigencia="20200102">
                <p>Disposición final segunda. Modificación de la Ley 39/2015. Se modifica el artículo 10, que queda redactado como sigue: «Artículo 10. Nuevo texto.»</p>
              </version>
            </bloque>"""
        )
        corpus = _build_temp_corpus(
            [
                ("BOE-A-2015-10565", "Ley 39/2015, del Procedimiento Administrativo Común", l39_blocks, ""),
                ("BOE-A-2017-12902", "Ley 9/2017, de Contratos del Sector Público", src_blocks, ""),
            ]
        )
        entries = {(e["block_titulo"], e["num"]): (e["target_law"], e["category"]) for e in corpus["layer_b"]["entries"]}
        self.assertEqual(entries[("Artículo 205", 206)], (1, "valid"))
        self.assertEqual(entries[("Disposición final segunda", 10)], (0, "valid"))

    def test_precision_audit_patterns_and_boundary_designations(self):
        rd_2329 = _article_block("42", "Reserva.")
        ley_87 = _article_block("1", "Objeto.")
        ley_38 = _article_block("1", "Subvenciones.")
        rd_1311 = _article_block("25", "Registro.")
        ley_28 = _article_block("1", "Fondo.")
        ley_3 = _article_block("1", "Rectificacion.")
        lo_3 = _article_block("58", "Igualdad.")
        ley_2 = _article_block("1", "Estatal.")
        rd_1080 = (
            """
            <bloque id="aunico" tipo="precepto" titulo="Artículo único">
              <version id_norma="U" fecha_publicacion="19910705" fecha_vigencia="19910706">
                <p>Artículo único. Listado.</p>
              </version>
            </bloque>"""
        )
        ley_20 = (
            """
            <bloque id="da10" tipo="precepto" titulo="Disposición adicional décima">
              <version id_norma="L20" fecha_publicacion="19910607" fecha_vigencia="19910608">
                <p>Disposición adicional décima. Canarias.</p>
              </version>
            </bloque>"""
        )
        src_blocks = (
            _article_block(
                "1",
                "Según el artículo 42 del Reglamento para la aplicación de la Ley 87/1978, aprobado por el Real Decreto 2329/1979; "
                "el artículo 78 del Reglamento de la Ley 38/2003; "
                "el artículo 67.1 del Reglamento (CE) n.º 1107/2009 y con el artículo 25 del Real Decreto 1311/2012; "
                "el artículo 25 de la Ley 28/2003, de 27 de noviembre; "
                "el artículo 58 de la Ley 3/2007, de 22 de marzo; "
                "el artículo 29 de la Ley 2/2006 de Suelo y Urbanismo del País Vasco; "
                "el artículo 24 del RPH; "
                "el artículo 1 del Real Decreto 1080/1991; "
                "la disposición adicional décima. dos de la Ley 20/1991, de 7 de junio, del Régimen Económico Fiscal de Canarias; "
                "el artículo 2 de este reglamento; "
                "el artículo 158 de este reglamento; "
                "la disposición final segunda del Decreto 188/2010; "
                "el artículo 34, 2, de la Ley 87/1978; "
                "los artículos 35.2 y 3 de la Ley 87/1978, modificados por esta ley.",
            )
            + _article_block("2", "Dos.")
            + """
            <bloque id="art158-159" tipo="precepto" titulo="Art 158-159">
              <version id_norma="S" fecha_publicacion="20200101" fecha_vigencia="20200102">
                <p>Arts. 158 y 159 (Derogados)</p>
              </version>
            </bloque>
            <bloque id="dt" tipo="precepto" titulo="Disposición transitoria">
              <version id_norma="S" fecha_publicacion="20200101" fecha_vigencia="20200102">
                <p>Disposición transitoria primera. Vigencia anterior.</p>
              </version>
            </bloque>
            <bloque id="mod1" tipo="precepto" titulo="Artículo 3">
              <version id_norma="S" fecha_publicacion="20200101" fecha_vigencia="20200102">
                <p>Artículo 3. Se modifica el artículo 109.1.a), que pasa a tener la siguiente redacción: «Actividades de la presente Ley».</p>
              </version>
            </bloque>"""
        )
        corpus = _build_temp_corpus(
            [
                ("BOE-A-1979-870", "Ley 87/1978, de 28 de diciembre", ley_87, ""),
                ("BOE-A-1979-22768", "Real Decreto 2329/1979, de 14 de septiembre", rd_2329, ""),
                ("BOE-A-1991-14391", "Ley 20/1991, de 7 de junio, del Régimen Económico Fiscal de Canarias", ley_20, ""),
                ("BOE-A-1991-18119", "Real Decreto 1080/1991, de 5 de julio", rd_1080, ""),
                ("BOE-A-2003-18089", "Ley 28/2003, de 29 de septiembre", ley_28, ""),
                ("BOE-A-2003-20977", "Ley 38/2003, de 17 de noviembre", ley_38, ""),
                ("BOE-A-2006-5283", "Ley 2/2006, de 29 de marzo", ley_2, ""),
                ("BOE-A-2007-5585", "Ley 3/2007, de 15 de marzo", ley_3, ""),
                ("BOE-A-2007-6115", "Ley Orgánica 3/2007, de 22 de marzo", lo_3, ""),
                ("BOE-A-2012-11605", "Real Decreto 1311/2012, de 14 de septiembre", rd_1311, ""),
                ("BOE-A-2025-99999", "Real Decreto 99/2025, por el que se aprueba el Reglamento de prueba", src_blocks, ""),
            ]
        )
        by_boe = {law["boe_id"]: law["law_id"] for law in corpus["laws"]}
        entries = [e for e in corpus["layer_b"]["entries"] if e["source_law"] == by_boe["BOE-A-2025-99999"]]

        def one(substr: str) -> dict:
            hits = [e for e in entries if substr in e["text"]]
            self.assertEqual(len(hits), 1, f"{substr!r} -> {hits}")
            return hits[0]

        self.assertEqual((one("42 del Reglamento")["category"], one("42 del Reglamento")["target_law"]), ("valid", by_boe["BOE-A-1979-22768"]))
        self.assertEqual(one("78 del Reglamento")["category"], "unresolved_external")
        self.assertEqual(one("67.1 del Reglamento")["category"], "unresolved_external")
        self.assertEqual((one("25 del Real Decreto")["category"], one("25 del Real Decreto")["target_law"]), ("valid", by_boe["BOE-A-2012-11605"]))
        self.assertEqual(one("25 de la Ley 28/2003")["category"], "unresolved_external")
        self.assertEqual((one("58 de la Ley 3/2007")["category"], one("58 de la Ley 3/2007")["target_law"]), ("valid", by_boe["BOE-A-2007-6115"]))
        self.assertEqual(one("29 de la Ley 2/2006")["category"], "unresolved_external")
        self.assertEqual(one("24 del RPH")["category"], "unresolved_ambiguous")
        self.assertEqual((one("1 del Real Decreto 10")["category"], one("1 del Real Decreto 10")["num"]), ("valid", 0))
        self.assertEqual((one("adicional décima")["category"], one("adicional décima")["target_law"]), ("valid", by_boe["BOE-A-1991-14391"]))
        self.assertEqual((one("2 de este reglamento")["category"], one("2 de este reglamento")["target_law"]), ("valid", by_boe["BOE-A-2025-99999"]))
        self.assertEqual(one("158 de este")["category"], "unresolved_ambiguous")
        self.assertEqual(one("Decreto 188/2010")["category"], "unresolved_external")
        self.assertEqual((one("34, 2,")["num"], one("34, 2,")["cited_sub"]), (34, 2))
        self.assertEqual([e["num"] for e in entries if "35.2 y 3" in e["text"]], [35])
        self.assertEqual(one("109.1.a)")["category"], "unresolved_ambiguous")
        self.assertFalse(any(e["block_id"] == "dt" for e in entries))


class ObligationDeduplicationTest(unittest.TestCase):
    def test_inactive_sources_are_excluded_and_targets_are_deduplicated(self):
        corpus = _tiny_corpus()
        obligations = generate_lean.unique_obligations(corpus)
        self.assertEqual(list(obligations["valid"]), [(0, 17)])
        self.assertEqual(list(obligations["dangling"]), [(0, 49)])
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

    def test_validate_accounting_rejects_trivial_theorem_and_duplicate_tuple_overwrite(self):
        corpus = _tiny_corpus()
        corpus["layer_b"]["entries"].append(
            {"category": "valid", "source_law": 0, "target_law": 0, "desig": 33}
        )
        corpus["layer_b"]["categories"]["valid"] += 1
        corpus["layer_b"]["total_extracted"] += 1
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = os.path.join(tmp, "src-data")
            summary = generate_lean.generate_from_corpus(corpus, out_dir, root=tmp)
            proofs_dir = os.path.join(tmp, "Gen", "Proofs")
            proof_path = os.path.join(proofs_dir, "Shard_0000.lean")
            with open(proof_path, "r", encoding="utf-8") as handle:
                original = handle.read()

            errors, _ = verify_build.validate_accounting(corpus, summary, proofs_dir)
            self.assertEqual(errors, [])

            trivial = original.replace(
                "theorem thm_valid_0 : ∀ w ∈ batch_valid_0, ValidRef w.target w.desig :=\n"
                "  checkValidBatch_sound batch_valid_0 (by decide +kernel)",
                "theorem thm_valid_0 : True := True.intro",
            )
            self.assertNotEqual(trivial, original)
            with open(proof_path, "w", encoding="utf-8", newline="\n") as handle:
                handle.write(trivial)
            errors, _ = verify_build.validate_accounting(corpus, summary, proofs_dir)
            self.assertTrue(any("thm_valid_0" in error for error in errors))

            overwritten = original.replace(
                "    { target := Gen.Index.law_0, desig := 33, chunkIdx := 0, blockIdx := 2 },\n",
                "    { target := Gen.Index.law_0, desig := 17, chunkIdx := 0, blockIdx := 0 },\n",
            )
            self.assertNotEqual(overwritten, original)
            with open(proof_path, "w", encoding="utf-8", newline="\n") as handle:
                handle.write(overwritten)
            errors, _ = verify_build.validate_accounting(corpus, summary, proofs_dir)
            self.assertTrue(any("duplicadas" in error for error in errors))
            self.assertTrue(any("faltan" in error and "valid" in error for error in errors))


class VerifyBuildTest(unittest.TestCase):
    def test_strip_lean_comments_prevents_token_merge_and_preserves_lines(self):
        single_line = "foo/- comentario -/sorry"
        self.assertEqual(verify_build.strip_lean_comments(single_line), "foo sorry")
        code = "def a := 1\nfoo/- comentario\n/- anidado -/\n-/sorry\n-- axiom\naxiom x : Prop\n"
        stripped = verify_build.strip_lean_comments(code)
        self.assertEqual(stripped.count("\n"), code.count("\n"))
        lines = stripped.splitlines()
        self.assertIn("sorry", lines[3])
        self.assertIn("axiom", lines[5])
        self.assertNotIn("axiom", lines[4])

    def test_collect_eslaw_theorems_finds_public_core_theorems_only(self):
        theorems = verify_build.collect_eslaw_theorems(ROOT)
        self.assertIn("EsLaw.UnitKind.toNat_lt", theorems)
        self.assertIn("EsLaw.encodeDesig_injective", theorems)
        self.assertIn("EsLaw.LawPartition.getBlock?_mem", theorems)
        self.assertIn("EsLaw.not_valid_and_dangling", theorems)
        self.assertIn("EsLaw.checkDuplicateBatch_sound", theorems)
        self.assertFalse(any("nat_beq_eq" in name for name in theorems))

    def test_check_shortcuts_catches_guillemets_skip_kernel_lakefile_and_string_comment(self):
        with tempfile.TemporaryDirectory() as tmp:
            eslaw_dir = os.path.join(tmp, "EsLaw")
            os.makedirs(eslaw_dir)
            with open(
                os.path.join(eslaw_dir, "Bad.lean"), "w", encoding="utf-8", newline="\n"
            ) as handle:
                handle.write(
                    'set_option «maxHeartbeats» 0\n'
                    'set_option debug.skipKernelTC true\n'
                    'set_option «debug».«skipKernelTC» true\n'
                    'def marker := "/-"\n'
                    'theorem hidden : True := by sorry\n'
                )
            with open(
                os.path.join(tmp, "lakefile.toml"), "w", encoding="utf-8", newline="\n"
            ) as handle:
                handle.write(
                    'name = "demo"\n'
                    '[leanOptions]\n'
                    '"weak.maxHeartbeats" = 0\n'
                    '"debug.skipKernelTC" = true\n'
                )
            errors = verify_build.check_shortcuts(tmp)
            joined = "\n".join(errors)
            self.assertIn("«maxHeartbeats»", joined)
            self.assertIn("debug.skipKernelTC", joined)
            self.assertIn("«debug».«skipKernelTC»", joined)
            self.assertIn("sorry", joined)
            self.assertIn("weak.maxHeartbeats", joined)
            self.assertIn("lakefile.toml", joined)

    def test_collect_eslaw_theorems_handles_modifiers_and_skips_private(self):
        with tempfile.TemporaryDirectory() as tmp:
            eslaw_dir = os.path.join(tmp, "EsLaw")
            os.makedirs(eslaw_dir)
            with open(
                os.path.join(eslaw_dir, "Mods.lean"), "w", encoding="utf-8", newline="\n"
            ) as handle:
                handle.write(
                    "namespace EsLaw\n"
                    "@[simp] theorem t_simp : True := trivial\n"
                    "protected theorem t_prot : True := trivial\n"
                    "@[simp, inline] protected noncomputable theorem t_multi : True := trivial\n"
                    "private theorem t_priv : True := trivial\n"
                    "@[simp] private theorem t_attr_priv : True := trivial\n"
                    "end EsLaw\n"
                )
            self.assertEqual(
                verify_build.collect_eslaw_theorems(tmp),
                ["EsLaw.t_simp", "EsLaw.t_prot", "EsLaw.t_multi"],
            )


class BenchScaleInvariantTest(unittest.TestCase):
    def test_theorems_checked_is_zero_when_build_fails(self):
        import bench_scale  # modulo de Windows: se importa al ejecutar la prueba

        names = ["Gen.thm_valid_0", "Gen.thm_dangling_0"]

        errors, seconds, checked = bench_scale.check_axioms(ROOT, names, build_exit=1)
        self.assertEqual(checked, 0)
        self.assertTrue(errors)
        self.assertEqual(seconds, 0.0)

        with mock.patch.object(bench_scale, "measure_axioms", return_value=([], 1.5)):
            errors, seconds, checked = bench_scale.check_axioms(ROOT, names, build_exit=0)
        self.assertEqual((errors, checked), ([], len(names)))


if __name__ == "__main__":
    unittest.main()
