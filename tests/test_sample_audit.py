import gzip
import os
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))

import codec  # noqa: E402
import sample_audit  # noqa: E402


def _write_law(boe_dir: str, boe_id: str, titulo: str, blocks: list[dict]) -> None:
    root = ET.Element("response")
    data = ET.SubElement(root, "data")
    metadata = ET.SubElement(data, "metadatos")
    ET.SubElement(metadata, "identificador").text = boe_id
    ET.SubElement(metadata, "titulo").text = titulo
    ET.SubElement(metadata, "estatus_derogacion").text = "N"
    ET.SubElement(metadata, "estatus_anulacion").text = "N"
    ET.SubElement(metadata, "vigencia_agotada").text = "N"
    ET.SubElement(metadata, "rango", {"codigo": "1300"}).text = "Ley"
    texto = ET.SubElement(data, "texto")
    for block in blocks:
        attributes = {"id": block["id"], "tipo": block["tipo"]}
        if block.get("titulo"):
            attributes["titulo"] = block["titulo"]
        elemento = ET.SubElement(texto, "bloque", attributes)
        version = ET.SubElement(
            elemento,
            "version",
            {
                "id_norma": boe_id,
                "fecha_publicacion": "20200101",
                "fecha_vigencia": block.get("vigencia", "20200101"),
            },
        )
        for text, kind in block.get("paragraphs", []):
            paragraph = ET.SubElement(version, "p", {"class": kind})
            paragraph.text = text
    with gzip.open(os.path.join(boe_dir, f"{boe_id}.xml.gz"), "wb") as handle:
        handle.write(ET.tostring(root, encoding="utf-8"))


def _sample_rows(count: int) -> list[dict]:
    rows = []
    for index in range(count):
        law = f"BOE-A-2020-{10000 + index}"
        rows.append(
            {
                "source_boe_id": law,
                "source_titulo": "Ley de prueba",
                "source_block_id": "a1",
                "source_block_titulo": "Artículo 1",
                "target_boe_id": law,
                "target_titulo": "Ley de prueba",
                "target_desig": str(codec.encode_desig("article", 5)),
                "target_desig_label": "artículo 5",
                "quote": "artículo 5.",
                "boe_url": "",
                "target_boe_url": "",
            }
        )
    return rows


class SampleAuditTest(unittest.TestCase):
    def test_dev_and_holdout_are_law_disjoint(self):
        rows = _sample_rows(40)
        dev = sample_audit.sample_category("dangling", rows, "dev", 10, 7)
        holdout = sample_audit.sample_category("dangling", rows, "holdout", 10, 7)
        dev_laws = {row["source_boe_id"] for row in dev}
        holdout_laws = {row["source_boe_id"] for row in holdout}

        self.assertTrue(dev_laws)
        self.assertTrue(holdout_laws)
        self.assertFalse(dev_laws & holdout_laws)
        for law in dev_laws:
            self.assertEqual(sample_audit.split_for_law(law), "dev")
        for law in holdout_laws:
            self.assertEqual(sample_audit.split_for_law(law), "holdout")

    def test_sampling_is_deterministic_for_same_seed(self):
        rows = _sample_rows(40)
        first = sample_audit.sample_category("dangling", rows, "dev", 12, 20260401)
        second = sample_audit.sample_category("dangling", rows, "dev", 12, 20260401)
        other = sample_audit.sample_category("dangling", rows, "dev", 12, 20260402)

        self.assertEqual(first, second)
        self.assertEqual(
            [row["source_boe_id"] for row in first],
            [row["source_boe_id"] for row in second],
        )
        self.assertNotEqual(
            [row["source_boe_id"] for row in first],
            [row["source_boe_id"] for row in other],
        )

    def test_xml_context_extracts_source_block_and_matching_blocks(self):
        with tempfile.TemporaryDirectory() as tmp:
            _write_law(
                tmp,
                "BOE-A-2020-00001",
                "Ley de prueba",
                [
                    {"id": "preambulo", "tipo": "preambulo", "paragraphs": [("Preámbulo.", "parrafo")]},
                    {
                        "id": "a1",
                        "tipo": "precepto",
                        "titulo": "Artículo 1",
                        "paragraphs": [
                            ("Artículo 1.", "articulo"),
                            (
                                "El plazo será el del artículo 2 de la Ley de prueba, "
                                "conforme a lo «dispuesto en el artículo 2».",
                                "parrafo",
                            ),
                        ],
                    },
                ],
            )
            _write_law(
                tmp,
                "BOE-A-2020-00002",
                "Ley de destino",
                [
                    {"id": "b1", "tipo": "precepto", "titulo": "Artículo 1"},
                    {"id": "b2", "tipo": "precepto", "titulo": "Artículo 2"},
                    {"id": "b4", "tipo": "precepto", "titulo": "Artículo 4"},
                ],
            )
            row = {
                "source_boe_id": "BOE-A-2020-00001",
                "source_titulo": "Ley de prueba",
                "source_block_id": "a1",
                "source_block_titulo": "Artículo 1",
                "target_boe_id": "BOE-A-2020-00002",
                "target_titulo": "Ley de destino",
                "target_desig": str(codec.encode_desig("article", 2)),
                "target_desig_label": "artículo 2",
                "quote": "dispuesto en el artículo 2",
                "boe_url": "",
                "target_boe_url": "",
            }

            context = sample_audit.citation_xml_context(
                row, sample_audit.LawCache(tmp, "20260101")
            )

            block = context["source_block"]
            self.assertEqual(block["block_id"], "a1")
            self.assertEqual(block["version_vigencia"], "20200101")
            self.assertTrue(block["quote_found_in_block"])
            self.assertTrue(block["quote_in_angle_quotes"])
            self.assertIn(row["quote"], block["text_excerpt"])

            target = context["target_law"]
            self.assertEqual(target["boe_id"], "BOE-A-2020-00002")
            self.assertEqual([item["block_id"] for item in target["matching_blocks"]], ["b2"])
            self.assertTrue(
                any(item["block_id"] == "b1" for item in target["nearby_blocks"])
            )

    def test_unresolved_rows_are_read_from_plain_csv_or_gzip(self):
        expected = [{"category": "unresolved_external", "source_boe_id": "BOE-A-2020-00001"}]
        with tempfile.TemporaryDirectory() as tmp:
            plain = os.path.join(tmp, "unresolved-refs.csv")
            with open(plain, "w", encoding="utf-8", newline="\n") as handle:
                handle.write("category,source_boe_id\n")
                handle.write("unresolved_external,BOE-A-2020-00001\n")
            self.assertEqual(sample_audit.read_category_rows(tmp, "unresolved"), expected)

            os.remove(plain)
            with gzip.open(plain + ".gz", "wt", encoding="utf-8", newline="\n") as handle:
                handle.write("category,source_boe_id\n")
                handle.write("unresolved_external,BOE-A-2020-00001\n")
            self.assertEqual(sample_audit.read_category_rows(tmp, "unresolved"), expected)

    def test_build_context_applies_parser_filters_and_version_cutoff(self):
        with tempfile.TemporaryDirectory() as tmp:
            _write_law(
                tmp,
                "BOE-A-2020-00003",
                "Ley de contexto",
                [
                    {"id": "no", "tipo": "precepto", "titulo": "Artículo 9"},
                    {"id": "firma", "tipo": "firma"},
                    {"id": "tabla", "tipo": "tabla"},
                    {
                        "id": "futuro",
                        "tipo": "precepto",
                        "titulo": "Artículo 8",
                        "vigencia": "20990101",
                    },
                    {
                        "id": "dt",
                        "tipo": "precepto",
                        "titulo": "Disposición transitoria",
                        "paragraphs": [
                            ("Disposición transitoria primera. Vigencia anterior.", "parrafo")
                        ],
                    },
                ],
            )
            context = sample_audit.LawCache(tmp, "20260101").get("BOE-A-2020-00003")

        self.assertEqual([entry["block_id"] for entry in context["entries"]], ["dt"])
        # El ordinal solo se infiere si _build_context pasa el texto a designation_for_block.
        self.assertEqual(context["entries"][0]["desig"], codec.encode_desig("transDisp", 1))


if __name__ == "__main__":
    unittest.main()
