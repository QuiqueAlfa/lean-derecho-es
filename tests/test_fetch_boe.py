import datetime as dt
import glob
import json
import os
import sys
import tempfile
import unittest
import urllib.parse
from unittest import mock

TOOLS_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tools")
sys.path.insert(0, TOOLS_DIR)

import fetch_boe  # noqa: E402

BOE_ID = "BOE-A-2015-10565"


def fixture_xml(
    *,
    analisis=True,
    texto=True,
    anulacion="N",
    derogacion="N",
    agotada="N",
    identificador=BOE_ID,
):
    analisis_xml = (
        "<analisis><referencias><anteriores/><posteriores/></referencias></analisis>"
        if analisis
        else ""
    )
    texto_xml = (
        '<texto><bloque id="a1" tipo="precepto" titulo="Artículo 1">'
        '<version id_norma="BOE-A-2015-10565" fecha_publicacion="20151002" '
        'fecha_vigencia="20161002"><p>Texto.</p></version></bloque></texto>'
        if texto
        else ""
    )
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<response>
  <status><code>200</code><text>ok</text></status>
  <data>
    <metadatos>
      <fecha_actualizacion>20261119T090452Z</fecha_actualizacion>
      <identificador>{identificador}</identificador>
      <ambito codigo="1">Estatal</ambito>
      <rango codigo="1300">Ley</rango>
      <titulo>Ley 39/2015, de 1 de octubre, del Procedimiento Administrativo Común.</titulo>
      <estatus_anulacion>{anulacion}</estatus_anulacion>
      <estatus_derogacion>{derogacion}</estatus_derogacion>
      <vigencia_agotada>{agotada}</vigencia_agotada>
      <estado_consolidacion codigo="3">Finalizado</estado_consolidacion>
    </metadatos>
    {analisis_xml}
    {texto_xml}
  </data>
</response>
""".encode("utf-8")


def catalog_item(boe_id, ambito="1"):
    return {"identificador": boe_id, "ambito": {"codigo": ambito, "texto": "Estatal"}}


def catalog_payload(items):
    body = {"status": {"code": "200", "text": "ok"}, "data": items}
    return json.dumps(body).encode("utf-8")


class FakeCatalog:
    """Sirve paginas del catalogo con el mismo contrato que ``fetch_with_retries``."""

    def __init__(self, records):
        self.records = records
        self.requests = []

    def __call__(self, path, accept, gzip_encoding=True, timeout=60.0, max_attempts=None):
        query = urllib.parse.parse_qs(urllib.parse.urlsplit(path).query)
        offset = int(query["offset"][0])
        limit = int(query["limit"][0])
        self.requests.append((offset, limit))
        page = self.records[offset:offset + limit]
        if not page:
            return b'{"status": {"code": "200", "text": "ok"}, "data": ""}', {}
        return catalog_payload(page), {}


class CacheAtomicityTest(unittest.TestCase):
    def test_valid_norm_is_written_atomically(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = fetch_boe.ensure_norm(BOE_ID, tmp, fetch_fn=lambda _: fixture_xml())

            self.assertFalse(result.reused)
            self.assertTrue(os.path.isfile(result.path))
            self.assertEqual(glob.glob(os.path.join(tmp, "**", "*.tmp*"), recursive=True), [])
            self.assertIsNotNone(fetch_boe.read_cached_norm(result.path))

    def test_malformed_xml_leaves_no_cache_or_tmp(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(fetch_boe.ValidationError):
                fetch_boe.ensure_norm(BOE_ID, tmp, fetch_fn=lambda _: b"<response><data>")

            self.assertFalse(os.path.exists(fetch_boe.cache_path(tmp, BOE_ID)))
            self.assertEqual(glob.glob(os.path.join(tmp, "**", "*.tmp*"), recursive=True), [])

    def test_missing_required_nodes_are_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(fetch_boe.ValidationError):
                fetch_boe.ensure_norm(BOE_ID, tmp, fetch_fn=lambda _: fixture_xml(texto=False))

            self.assertFalse(os.path.exists(fetch_boe.cache_path(tmp, BOE_ID)))
            self.assertEqual(glob.glob(os.path.join(tmp, "**", "*.tmp*"), recursive=True), [])

    def test_download_of_another_norm_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(fetch_boe.ValidationError):
                fetch_boe.ensure_norm(
                    BOE_ID, tmp, fetch_fn=lambda _: fixture_xml(identificador="BOE-A-2015-10566")
                )

            self.assertFalse(os.path.exists(fetch_boe.cache_path(tmp, BOE_ID)))
            self.assertEqual(glob.glob(os.path.join(tmp, "**", "*.tmp*"), recursive=True), [])

    def test_cached_norm_of_another_norm_is_refetched(self):
        with tempfile.TemporaryDirectory() as tmp:
            fetch_boe.write_cache_atomic(
                fetch_boe.cache_path(tmp, BOE_ID),
                fixture_xml(identificador="BOE-A-2015-10566"),
            )

            result = fetch_boe.ensure_norm(BOE_ID, tmp, fetch_fn=lambda _: fixture_xml())

            self.assertFalse(result.reused)
            cached = fetch_boe.read_cached_norm(result.path, BOE_ID)
            self.assertIsNotNone(cached)


class MetadataTest(unittest.TestCase):
    def test_metadata_and_analisis_presence(self):
        norm = fetch_boe.parse_norm_xml(fixture_xml())

        self.assertEqual(norm.metadata["fecha_actualizacion"], "20261119T090452Z")
        self.assertEqual(norm.metadata["estatus_anulacion"], "N")
        self.assertEqual(norm.metadata["estatus_derogacion"], "N")
        self.assertEqual(norm.metadata["vigencia_agotada"], "N")
        self.assertEqual(norm.metadata["rango"], "Ley")
        self.assertEqual(norm.metadata["ambito"], "Estatal")
        self.assertEqual(norm.metadata["estado_consolidacion"], "Finalizado")
        self.assertTrue(norm.has_analisis)

        without_analisis = fetch_boe.parse_norm_xml(fixture_xml(analisis=False))
        self.assertFalse(without_analisis.has_analisis)

        derogada = fetch_boe.parse_norm_xml(fixture_xml(derogacion="S", agotada="S"))
        self.assertEqual(derogada.metadata["estatus_derogacion"], "S")
        self.assertEqual(derogada.metadata["vigencia_agotada"], "S")

        anulada = fetch_boe.parse_norm_xml(fixture_xml(anulacion="S"))
        self.assertEqual(anulada.metadata["estatus_anulacion"], "S")

    def test_manifest_carries_annulment_status(self):
        with tempfile.TemporaryDirectory() as tmp:
            results = [
                fetch_boe.ensure_norm(BOE_ID, tmp, fetch_fn=lambda _: fixture_xml(anulacion="S")),
            ]
            manifest = fetch_boe.build_manifest("2026-12-12T00:00:00Z", "ids", 1, results)

            self.assertEqual(manifest["laws"][0]["estatus_anulacion"], "S")
            self.assertEqual(
                fetch_boe.status_counts(manifest["laws"]),
                {"vigentes": 0, "derogadas": 0, "anuladas": 1, "vigencia_agotada": 0},
            )

    def test_status_counts_apply_parser_precedence(self):
        laws = [
            {"estatus_anulacion": "S", "estatus_derogacion": "S", "vigencia_agotada": "S"},
            {"estatus_anulacion": "N", "estatus_derogacion": "S", "vigencia_agotada": "S"},
            {"estatus_anulacion": "N", "estatus_derogacion": "N", "vigencia_agotada": "S"},
            {"estatus_anulacion": "N", "estatus_derogacion": "N", "vigencia_agotada": "N"},
        ]

        self.assertEqual(
            fetch_boe.status_counts(laws),
            {"vigentes": 1, "derogadas": 1, "anuladas": 1, "vigencia_agotada": 1},
        )


class RetryAndCacheReuseTest(unittest.TestCase):
    def test_parse_retry_after_seconds_and_http_date(self):
        now = dt.datetime(2015, 10, 21, 7, 27, 0, tzinfo=dt.timezone.utc)

        self.assertEqual(fetch_boe.parse_retry_after("120", now), 120.0)
        self.assertAlmostEqual(
            fetch_boe.parse_retry_after("Wed, 21 Oct 2015 07:28:00 GMT", now), 60.0
        )
        self.assertEqual(fetch_boe.parse_retry_after("Wed, 21 Oct 2015 07:26:00 GMT", now), 0.0)
        self.assertIsNone(fetch_boe.parse_retry_after("not-a-date", now))
        self.assertIsNone(fetch_boe.parse_retry_after(None, now))

    def test_existing_cache_is_reused_without_refetching(self):
        with tempfile.TemporaryDirectory() as tmp:
            first = fetch_boe.ensure_norm(BOE_ID, tmp, fetch_fn=lambda _: fixture_xml())
            mtime = os.path.getmtime(first.path)

            def must_not_fetch(_boe_id):
                raise AssertionError("la cache valida no debe volver a descargarse")

            second = fetch_boe.ensure_norm(BOE_ID, tmp, fetch_fn=must_not_fetch)

            self.assertTrue(second.reused)
            self.assertEqual(second.path, first.path)
            self.assertEqual(os.path.getmtime(first.path), mtime)


class CatalogPaginationTest(unittest.TestCase):
    def test_walk_filters_state_dedupes_and_stops_on_partial_page(self):
        records = [
            catalog_item("BOE-A-2021-0001"),
            catalog_item("BOE-A-2021-0002", ambito="2"),
            catalog_item("BOE-A-2021-0003"),
            catalog_item("BOE-A-2021-0001"),
            catalog_item("BOE-A-2021-0004"),
            catalog_item("BOE-A-2021-0005"),
            catalog_item("BOE-A-2021-0006"),
        ]
        fake = FakeCatalog(records)
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.object(fetch_boe, "fetch_with_retries", fake):
                ids = fetch_boe.load_state_catalog(tmp, "2026-12-12T00:00:00Z", page_limit=3)
            with open(os.path.join(tmp, "catalog-state.json"), encoding="utf-8") as handle:
                payload = json.load(handle)

        self.assertEqual(fake.requests, [(0, 3), (3, 3), (6, 3)])
        self.assertEqual(
            ids,
            [
                "BOE-A-2021-0001",
                "BOE-A-2021-0003",
                "BOE-A-2021-0004",
                "BOE-A-2021-0005",
                "BOE-A-2021-0006",
            ],
        )
        self.assertEqual(
            payload["pagination"],
            {
                "page_limit": 3,
                "pages_fetched": 3,
                "total_catalog_records": 7,
                "duplicates_skipped": 1,
            },
        )
        self.assertEqual(payload["total"], 5)

    def test_empty_data_marker_ends_the_walk(self):
        fake = FakeCatalog([catalog_item(f"BOE-A-2021-000{index}") for index in range(1, 4)])
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.object(fetch_boe, "fetch_with_retries", fake):
                ids = fetch_boe.load_state_catalog(tmp, "2026-12-12T00:00:00Z", page_limit=3)

        self.assertEqual(fake.requests, [(0, 3), (3, 3)])
        self.assertEqual(len(ids), 3)

    def test_repeated_page_is_rejected(self):
        page = [
            catalog_item("BOE-A-2021-0001"),
            catalog_item("BOE-A-2021-0002"),
            catalog_item("BOE-A-2021-0003"),
        ]

        def ignoring_offset(path, accept, gzip_encoding=True, timeout=60.0, max_attempts=None):
            return catalog_payload(page), {}

        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.object(fetch_boe, "fetch_with_retries", ignoring_offset):
                with self.assertRaises(fetch_boe.ValidationError):
                    fetch_boe.load_state_catalog(tmp, "2026-12-12T00:00:00Z", page_limit=3)


class RedirectResolutionTest(unittest.TestCase):
    def test_non_standard_port_survives_relative_redirect(self):
        current = ("http", "example.com", 8080, "/datosabiertos/api/legislacion-consolidada")

        self.assertEqual(
            fetch_boe._resolve_redirect(current, "/datosabiertos/otra"),
            ("http", "example.com", 8080, "/datosabiertos/otra"),
        )
        self.assertEqual(
            fetch_boe._resolve_redirect(current, "https://www.boe.es/x?y=1"),
            ("https", "www.boe.es", None, "/x?y=1"),
        )


if __name__ == "__main__":
    unittest.main()
