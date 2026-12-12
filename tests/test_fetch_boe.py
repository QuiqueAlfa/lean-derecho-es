import datetime as dt
import glob
import os
import sys
import tempfile
import unittest

TOOLS_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tools")
sys.path.insert(0, TOOLS_DIR)

import fetch_boe  # noqa: E402

BOE_ID = "BOE-A-2015-10565"


def fixture_xml(*, analisis=True, texto=True, derogacion="N", agotada="N"):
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
      <identificador>BOE-A-2015-10565</identificador>
      <ambito codigo="1">Estatal</ambito>
      <rango codigo="1300">Ley</rango>
      <titulo>Ley 39/2015, de 1 de octubre, del Procedimiento Administrativo Común.</titulo>
      <estatus_derogacion>{derogacion}</estatus_derogacion>
      <vigencia_agotada>{agotada}</vigencia_agotada>
      <estado_consolidacion codigo="3">Finalizado</estado_consolidacion>
    </metadatos>
    {analisis_xml}
    {texto_xml}
  </data>
</response>
""".encode("utf-8")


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


class MetadataTest(unittest.TestCase):
    def test_metadata_and_analisis_presence(self):
        norm = fetch_boe.parse_norm_xml(fixture_xml())

        self.assertEqual(norm.metadata["fecha_actualizacion"], "20261119T090452Z")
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


if __name__ == "__main__":
    unittest.main()
