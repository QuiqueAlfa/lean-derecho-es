#!/usr/bin/env python3
"""Descargador de legislacion consolidada estatal desde la API del BOE.

Usa solo la biblioteca estandar de Python. La unidad de descarga es una norma
completa en una sola peticion XML (metadatos + analisis + texto). El XML
validado se guarda comprimido de forma atomica en ``{out}/boe/{BOE-ID}.xml.gz``
y se resume en ``{out}/manifest.json``.
"""

from __future__ import annotations

import argparse
import datetime as dt
import email.utils
import gzip
import hashlib
import http.client
import io
import json
import os
import random
import re
import socket
import sys
import threading
import time
import xml.etree.ElementTree as ET
import zlib
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from typing import Any, Callable
from urllib.parse import urljoin, urlsplit

API_BASE = "https://www.boe.es/datosabiertos/api/legislacion-consolidada"
API_HOST = "www.boe.es"
NORM_PATH = "/datosabiertos/api/legislacion-consolidada/id/"
CATALOG_PATH = "/datosabiertos/api/legislacion-consolidada"
CATALOG_PAGE_LIMIT = 5000
USER_AGENT = "lean-derecho-espanol/0.1"

DEFAULT_WORKERS = 5
MAX_ATTEMPTS = 5
MAX_REDIRECTS = 5
REDIRECT_CODES = {301, 302, 303, 307, 308}
BOE_ID_RE = re.compile(r"^BOE-[A-Z]-\d{4}-\d+$")

REQUIRED_NODES = (
    ("metadatos", "data/metadatos"),
    ("texto", "data/texto"),
)

METADATA_FIELDS = (
    "titulo",
    "rango",
    "ambito",
    "fecha_actualizacion",
    "estatus_anulacion",
    "estatus_derogacion",
    "vigencia_agotada",
    "estado_consolidacion",
)

_TLS = threading.local()


class ValidationError(Exception):
    """El XML no parsea o no contiene los nodos obligatorios."""


class RetryableHTTPError(Exception):
    """Respuesta HTTP transitoria (429, 5xx) que admite reintento."""

    def __init__(self, message: str, retry_after: str | None = None) -> None:
        super().__init__(message)
        self.retry_after = retry_after


class PermanentHTTPError(Exception):
    """Respuesta HTTP definitiva que no debe reintentarse."""


class FetchError(Exception):
    """Fallo definitivo tras agotar los reintentos."""

    def __init__(self, message: str, attempts: int) -> None:
        super().__init__(message)
        self.attempts = attempts


@dataclass
class ParsedNorm:
    xml_bytes: bytes
    metadata: dict[str, str]
    has_analisis: bool


@dataclass
class EnsureResult:
    boe_id: str
    path: str
    norm: ParsedNorm
    reused: bool


def utc_now_iso() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_retry_after(value: str | None, now: dt.datetime | None = None) -> float | None:
    """Convierte ``Retry-After`` (segundos o fecha HTTP) en segundos de espera."""
    if value is None:
        return None
    value = value.strip()
    if not value:
        return None
    try:
        seconds = float(value)
    except ValueError:
        pass
    else:
        return max(0.0, seconds)
    try:
        when = email.utils.parsedate_to_datetime(value)
    except (TypeError, ValueError):
        return None
    if when is None:
        return None
    if when.tzinfo is None:
        when = when.replace(tzinfo=dt.timezone.utc)
    reference = now or dt.datetime.now(dt.timezone.utc)
    return max(0.0, (when - reference).total_seconds())


def backoff_delay(attempt: int, base: float = 1.0, cap: float = 30.0) -> float:
    """Backoff exponencial con jitter para el intento 1..N."""
    exponential = min(cap, base * (2 ** (attempt - 1)))
    return exponential + random.uniform(0.0, 0.5)


def _get_conn(scheme: str, host: str, port: int | None, timeout: float) -> http.client.HTTPConnection:
    key = (scheme, host, port)
    conn = getattr(_TLS, "conn", None)
    if conn is not None and getattr(_TLS, "key", None) == key:
        return conn
    _drop_conn()
    if scheme == "https":
        conn = http.client.HTTPSConnection(host, port, timeout=timeout)
    else:
        conn = http.client.HTTPConnection(host, port, timeout=timeout)
    _TLS.conn = conn
    _TLS.key = key
    return conn


def _drop_conn() -> None:
    conn = getattr(_TLS, "conn", None)
    if conn is not None:
        try:
            conn.close()
        except Exception:
            pass
    _TLS.conn = None
    _TLS.key = None


def _request_once(
    scheme: str,
    host: str,
    port: int | None,
    path: str,
    accept: str,
    gzip_encoding: bool,
    timeout: float,
) -> tuple[int, dict[str, str], bytes]:
    conn = _get_conn(scheme, host, port, timeout)
    headers = {"Accept": accept, "User-Agent": USER_AGENT}
    if gzip_encoding:
        headers["Accept-Encoding"] = "gzip"
    try:
        conn.request("GET", path, headers=headers)
        response = conn.getresponse()
        body = response.read()
    except Exception:
        _drop_conn()
        raise
    response_headers = {name.lower(): value for name, value in response.getheaders()}
    if response_headers.get("connection", "").lower() == "close":
        _drop_conn()
    return response.status, response_headers, body


def _resolve_redirect(current: tuple[str, str, int | None, str], location: str) -> tuple[str, str, int | None, str]:
    scheme, host, port, path = current
    origin = f"{scheme}://{host}" if port is None else f"{scheme}://{host}:{port}"
    target = urljoin(f"{origin}{path}", location)
    parts = urlsplit(target)
    new_scheme = parts.scheme or scheme
    new_host = parts.hostname or host
    new_port = parts.port
    new_path = parts.path or "/"
    if parts.query:
        new_path += "?" + parts.query
    return new_scheme, new_host, new_port, new_path


def fetch_bytes(path: str, accept: str, gzip_encoding: bool = True, timeout: float = 60.0) -> tuple[bytes, dict[str, str]]:
    """GET con keep-alive por hilo y seguimiento de redirecciones."""
    scheme, host, port = "https", API_HOST, None
    current = (scheme, host, port, path)
    for _ in range(MAX_REDIRECTS + 1):
        scheme, host, port, current_path = current
        status, headers, body = _request_once(
            scheme, host, port, current_path, accept, gzip_encoding, timeout
        )
        if status in REDIRECT_CODES:
            location = headers.get("location")
            if not location:
                raise PermanentHTTPError(f"Redireccion {status} sin cabecera Location")
            current = _resolve_redirect(current, location)
            continue
        if status == 429 or 500 <= status <= 599:
            raise RetryableHTTPError(f"HTTP {status}", headers.get("retry-after"))
        if status != 200:
            raise PermanentHTTPError(f"HTTP {status} para {path}")
        return body, headers
    raise PermanentHTTPError(f"Demasiadas redirecciones para {path}")


def decompress_body(body: bytes, headers: dict[str, str]) -> bytes:
    if "gzip" in headers.get("content-encoding", "").lower() or body[:2] == b"\x1f\x8b":
        return gzip.decompress(body)
    return body


def fetch_with_retries(
    path: str,
    accept: str,
    gzip_encoding: bool = True,
    timeout: float = 60.0,
    max_attempts: int = MAX_ATTEMPTS,
) -> tuple[bytes, dict[str, str]]:
    last_error: Exception | None = None
    for attempt in range(1, max_attempts + 1):
        try:
            return fetch_bytes(path, accept, gzip_encoding, timeout)
        except RetryableHTTPError as exc:
            last_error = exc
            wait = parse_retry_after(exc.retry_after)
            if wait is None:
                wait = backoff_delay(attempt)
        except PermanentHTTPError:
            raise
        except (socket.timeout, TimeoutError, ConnectionError, http.client.HTTPException, OSError) as exc:
            last_error = exc
            wait = backoff_delay(attempt)
        if attempt < max_attempts:
            time.sleep(wait)
    message = f"Fallo tras {max_attempts} intentos: {last_error}"
    raise FetchError(message, max_attempts) from last_error


def _element_text(parent: ET.Element, name: str) -> str:
    element = parent.find(name)
    if element is None:
        return ""
    return (element.text or "").strip()


def parse_norm_xml(xml_bytes: bytes, expected_id: str | None = None) -> ParsedNorm:
    """Valida la estructura minima y extrae metadatos del XML del BOE.

    Con ``expected_id``, exige que ``<metadatos><identificador>`` coincida con el
    BOE-ID solicitado para no aceptar el XML de otra norma.
    """
    try:
        root = ET.fromstring(xml_bytes)
    except ET.ParseError as exc:
        raise ValidationError(f"XML malformado: {exc}") from exc
    missing = [name for name, path in REQUIRED_NODES if root.find(path) is None]
    if missing:
        raise ValidationError("Faltan nodos obligatorios: " + ", ".join(missing))
    metadata_element = root.find("data/metadatos")
    assert metadata_element is not None
    metadata = {name: _element_text(metadata_element, name) for name in METADATA_FIELDS}
    if expected_id is not None:
        found = _element_text(metadata_element, "identificador")
        if not found:
            raise ValidationError(f"Falta <identificador> en el XML de {expected_id}")
        if found != expected_id:
            raise ValidationError(f"El XML pertenece a {found}, no a {expected_id}")
    has_analisis = root.find("data/analisis") is not None
    return ParsedNorm(xml_bytes=xml_bytes, metadata=metadata, has_analisis=has_analisis)


def gzip_bytes(xml_bytes: bytes) -> bytes:
    buffer = io.BytesIO()
    with gzip.GzipFile(fileobj=buffer, mode="wb", mtime=0) as handle:
        handle.write(xml_bytes)
    return buffer.getvalue()


def write_cache_atomic(final_path: str, xml_bytes: bytes) -> None:
    directory = os.path.dirname(final_path)
    os.makedirs(directory, exist_ok=True)
    tmp_path = f"{final_path}.tmp.{threading.get_ident()}"
    try:
        with open(tmp_path, "wb") as handle:
            handle.write(gzip_bytes(xml_bytes))
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_path, final_path)
    finally:
        if os.path.exists(tmp_path):
            try:
                os.remove(tmp_path)
            except OSError:
                pass


def read_cached_norm(path: str, expected_id: str | None = None) -> ParsedNorm | None:
    try:
        with open(path, "rb") as handle:
            compressed = handle.read()
        return parse_norm_xml(gzip.decompress(compressed), expected_id)
    except (OSError, EOFError, gzip.BadGzipFile, zlib.error, ValidationError):
        return None


def cache_path(out_dir: str, boe_id: str) -> str:
    return os.path.join(os.path.abspath(out_dir), "boe", f"{boe_id}.xml.gz")


def fetch_norm_xml(boe_id: str) -> bytes:
    if not BOE_ID_RE.fullmatch(boe_id):
        raise ValidationError(f"Identificador BOE invalido: {boe_id!r}")
    body, headers = fetch_with_retries(NORM_PATH + boe_id, "application/xml")
    return decompress_body(body, headers)


def ensure_norm(
    boe_id: str,
    out_dir: str,
    force: bool = False,
    fetch_fn: Callable[[str], bytes] | None = None,
) -> EnsureResult:
    """Reutiliza la cache valida o descarga, valida y guarda de forma atomica."""
    final_path = cache_path(out_dir, boe_id)
    if not force:
        cached = read_cached_norm(final_path, boe_id)
        if cached is not None:
            return EnsureResult(boe_id=boe_id, path=final_path, norm=cached, reused=True)
    xml_bytes = (fetch_fn or fetch_norm_xml)(boe_id)
    norm = parse_norm_xml(xml_bytes, boe_id)
    write_cache_atomic(final_path, xml_bytes)
    return EnsureResult(boe_id=boe_id, path=final_path, norm=norm, reused=False)


def write_text_atomic(path: str, text: str) -> None:
    directory = os.path.dirname(path)
    if directory:
        os.makedirs(directory, exist_ok=True)
    tmp_path = f"{path}.tmp.{os.getpid()}"
    try:
        with open(tmp_path, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_path, path)
    finally:
        if os.path.exists(tmp_path):
            try:
                os.remove(tmp_path)
            except OSError:
                pass


def write_json_atomic(path: str, payload: Any) -> None:
    text = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
    write_text_atomic(path, text)


def load_pilot_ids(path: str) -> list[str]:
    with open(path, "r", encoding="utf-8") as handle:
        payload = json.load(handle)
    if isinstance(payload, dict):
        payload = payload.get("laws", [])
    if not isinstance(payload, list):
        raise ValidationError("pilot_laws.json debe contener una lista de normas")
    ids: list[str] = []
    for item in payload:
        if isinstance(item, str):
            boe_id = item
        elif isinstance(item, dict):
            boe_id = item.get("boe_id")
        else:
            raise ValidationError(f"Entrada de piloto invalida: {item!r}")
        if not isinstance(boe_id, str) or not BOE_ID_RE.fullmatch(boe_id):
            raise ValidationError(f"Identificador BOE invalido en el piloto: {boe_id!r}")
        ids.append(boe_id)
    if len(set(ids)) != len(ids):
        raise ValidationError("El piloto contiene identificadores duplicados")
    return ids


def parse_catalog(body: bytes) -> list[dict[str, Any]]:
    """Registros de una pagina del catalogo.

    El BOE devuelve ``"data": ""`` (cadena vacia, no lista) cuando ``offset``
    supera el final del catalogo.
    """
    payload = json.loads(body.decode("utf-8"))
    items = payload.get("data")
    if items == "" or items is None:
        return []
    if not isinstance(items, list):
        raise ValidationError("El catalogo del BOE no contiene una lista 'data'")
    return [item for item in items if isinstance(item, dict)]


def load_state_catalog(
    out_dir: str,
    fecha_corte: str,
    page_limit: int = CATALOG_PAGE_LIMIT,
) -> list[str]:
    """Recorre el catalogo paginado y guarda el subconjunto estatal."""
    items: dict[str, dict[str, Any]] = {}
    seen_ids: set[str] = set()
    duplicates_skipped = 0
    total_catalog_records = 0
    pages_fetched = 0
    offset = 0
    previous_ids: tuple[str, ...] = ()
    while True:
        path = f"{CATALOG_PATH}?offset={offset}&limit={page_limit}"
        body, headers = fetch_with_retries(path, "application/json", timeout=120.0)
        page = parse_catalog(decompress_body(body, headers))
        if not page:
            break
        pages_fetched += 1
        total_catalog_records += len(page)
        page_ids = tuple(str(item.get("identificador", "")) for item in page)
        if page_ids == previous_ids:
            raise ValidationError(
                f"El catalogo del BOE repite la misma pagina en offset={offset}; "
                "no se puede paginar de forma fiable"
            )
        previous_ids = page_ids
        for item in page:
            boe_id = str(item.get("identificador", ""))
            if boe_id in seen_ids:
                duplicates_skipped += 1
                continue
            seen_ids.add(boe_id)
            ambito = item.get("ambito")
            if isinstance(ambito, dict) and ambito.get("codigo") == "1":
                items[boe_id] = item
        if len(page) < page_limit:
            break
        offset += page_limit
    ordered = [items[boe_id] for boe_id in sorted(items)]
    payload = {
        "fecha_corte": fecha_corte,
        "source_api": API_BASE,
        "pagination": {
            "page_limit": page_limit,
            "pages_fetched": pages_fetched,
            "total_catalog_records": total_catalog_records,
            "duplicates_skipped": duplicates_skipped,
        },
        "total": len(ordered),
        "items": ordered,
    }
    write_json_atomic(os.path.join(out_dir, "catalog-state.json"), payload)
    return [str(item["identificador"]) for item in ordered]


def build_manifest(
    fecha_corte: str,
    mode: str,
    requested: int,
    results: list[EnsureResult],
) -> dict[str, Any]:
    laws = []
    for result in sorted(results, key=lambda item: item.boe_id):
        metadata = result.norm.metadata
        laws.append(
            {
                "boe_id": result.boe_id,
                "file": f"boe/{result.boe_id}.xml.gz",
                "xml_sha256": hashlib.sha256(result.norm.xml_bytes).hexdigest(),
                "gz_size_bytes": os.path.getsize(result.path),
                "xml_size_bytes": len(result.norm.xml_bytes),
                "titulo": metadata["titulo"],
                "rango": metadata["rango"],
                "ambito": metadata["ambito"],
                "fecha_actualizacion": metadata["fecha_actualizacion"],
                "estatus_anulacion": metadata["estatus_anulacion"],
                "estatus_derogacion": metadata["estatus_derogacion"],
                "vigencia_agotada": metadata["vigencia_agotada"],
                "estado_consolidacion": metadata["estado_consolidacion"],
                "has_analisis": result.norm.has_analisis,
            }
        )
    return {
        "fecha_corte": fecha_corte,
        "mode": mode,
        "source_api": API_BASE,
        "total_requested": requested,
        "total_ok": len(results),
        "total_errors": requested - len(results),
        "missing_analisis_count": sum(1 for law in laws if not law["has_analisis"]),
        "laws": laws,
    }


def status_counts(laws: list[dict[str, Any]]) -> dict[str, int]:
    """Reparte las normas en un unico estado con la precedencia del parser."""
    counts = {"vigentes": 0, "derogadas": 0, "anuladas": 0, "vigencia_agotada": 0}
    for law in laws:
        if law["estatus_anulacion"] == "S":
            counts["anuladas"] += 1
        elif law["estatus_derogacion"] == "S":
            counts["derogadas"] += 1
        elif law["vigencia_agotada"] == "S":
            counts["vigencia_agotada"] += 1
        else:
            counts["vigentes"] += 1
    return counts


def write_errors(path: str, errors: list[dict[str, Any]]) -> None:
    if not errors:
        if os.path.exists(path):
            os.remove(path)
        return
    lines = "".join(json.dumps(error, ensure_ascii=False) + "\n" for error in errors)
    write_text_atomic(path, lines)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Descarga legislacion consolidada estatal del BOE")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--pilot", action="store_true", help="descarga las 25 normas de tools/pilot_laws.json")
    group.add_argument("--ids", nargs="+", metavar="BOE-ID", help="lista explicita de identificadores")
    group.add_argument("--all-state", action="store_true", help="descarga todo el catalogo estatal")
    parser.add_argument("--out-dir", default="src-data", help="directorio de salida (por defecto src-data)")
    parser.add_argument("--workers", type=int, default=DEFAULT_WORKERS, choices=range(1, 7),
                        help="workers concurrentes (1..6, por defecto 5)")
    parser.add_argument("--force", action="store_true", help="ignora la cache existente")
    parser.add_argument("--fecha-corte", default=None, help="timestamp ISO-8601 UTC fijo")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    out_dir = os.path.abspath(args.out_dir)
    os.makedirs(os.path.join(out_dir, "boe"), exist_ok=True)
    fecha_corte = args.fecha_corte or utc_now_iso()

    if args.pilot:
        pilot_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "pilot_laws.json")
        ids = load_pilot_ids(pilot_path)
        mode = "pilot"
    elif args.ids:
        ids = list(args.ids)
        for boe_id in ids:
            if not BOE_ID_RE.fullmatch(boe_id):
                raise SystemExit(f"Identificador BOE invalido: {boe_id!r}")
        if len(set(ids)) != len(ids):
            raise SystemExit("La lista --ids contiene identificadores duplicados")
        mode = "ids"
    else:
        ids = load_state_catalog(out_dir, fecha_corte)
        mode = "all-state"

    total = len(ids)
    print(f"Modo {mode}: {total} normas, {args.workers} workers, salida {out_dir}", flush=True)
    verbose = total <= 50
    progress_every = 250

    results: list[EnsureResult] = []
    errors: list[dict[str, Any]] = []
    lock = threading.Lock()
    completed = 0

    with ThreadPoolExecutor(max_workers=args.workers) as executor:
        futures = {
            executor.submit(ensure_norm, boe_id, out_dir, args.force): boe_id
            for boe_id in ids
        }
        for future in as_completed(futures):
            boe_id = futures[future]
            with lock:
                completed += 1
                position = completed
            try:
                result = future.result()
            except Exception as exc:  # cualquier fallo definitivo se registra
                kind = "validation" if isinstance(exc, ValidationError) else "fetch"
                error = {
                    "timestamp": utc_now_iso(),
                    "boe_id": boe_id,
                    "kind": kind,
                    "error": f"{type(exc).__name__}: {exc}",
                }
                attempts = getattr(exc, "attempts", None)
                if attempts is not None:
                    error["attempts"] = attempts
                with lock:
                    errors.append(error)
                print(f"[{position:>4}/{total}] ERROR {boe_id}: {exc}", flush=True)
            else:
                with lock:
                    results.append(result)
                if verbose:
                    label = "cache" if result.reused else "ok"
                    print(
                        f"[{position:>4}/{total}] {label:<5} {boe_id} "
                        f"{len(result.norm.xml_bytes)} B XML",
                        flush=True,
                    )
                elif position % progress_every == 0 or position == total:
                    with lock:
                        ok_count = len(results)
                        error_count = len(errors)
                    print(
                        f"[{position:>5}/{total}] {ok_count} ok / {error_count} errores",
                        flush=True,
                    )

    manifest = build_manifest(fecha_corte, mode, total, results)
    write_json_atomic(os.path.join(out_dir, "manifest.json"), manifest)
    write_errors(os.path.join(out_dir, "errors.jsonl"), errors)

    counts = status_counts(manifest["laws"])
    print(
        f"Resumen: {manifest['total_ok']}/{total} ok, {manifest['total_errors']} errores, "
        f"{manifest['missing_analisis_count']} sin <analisis>, "
        f"{counts['vigentes']} vigentes / {counts['derogadas']} derogadas / "
        f"{counts['anuladas']} anuladas / {counts['vigencia_agotada']} con vigencia agotada",
        flush=True,
    )
    print(f"Manifiesto: {os.path.join(out_dir, 'manifest.json')}", flush=True)
    return 0 if not errors else 1


if __name__ == "__main__":
    sys.exit(main())
