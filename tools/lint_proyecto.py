#!/usr/bin/env python3
"""Linter legislativo de propuestas de modificacion con verificacion en Lean 4.

Analiza una propuesta estructurada en JSON (``modify``, ``repeal``, ``add``,
``renumber``) contra el corpus compilado del BOE (``src-data/parsed_corpus.json``
y ``src-data/gen_summary.json``):

1. Valida cada accion frente a las normas y preceptos del corpus.
2. Calcula el impacto inverso de supresiones (``repeal``) y renumeraciones
   (``renumber``) sobre referencias vigentes del ordenamiento.
3. Extrae y clasifica las citas introducidas en el ``text`` propuesto usando el
   mismo extractor de Capa B de ``tools/parse_boe.py``.
4. Emite y verifica un modulo Lean 4 autocontenido importando unicamente
   ``EsLaw`` y los shards ``Gen.Index.Shard_XXXX`` implicados, con
   ``decide +kernel``, comprobacion anti-atajos y ``#print axioms`` limpio.

Solo biblioteca estandar de Python.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
from typing import Any

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import codec  # noqa: E402
import export_results  # noqa: E402
import generate_lean  # noqa: E402
import parse_boe  # noqa: E402
import verify_build  # noqa: E402

CANONICAL_ACTIONS = ("modify", "repeal", "add", "renumber")
ACTION_ALIASES = {
    "modify": "modify",
    "modificar": "modify",
    "repeal": "repeal",
    "derogar": "repeal",
    "suprimir": "repeal",
    "add": "add",
    "anadir": "add",
    "añadir": "add",
    "agregar": "add",
    "renumber": "renumber",
    "renumerar": "renumber",
}
ACTION_LABELS_ES = {
    "modify": "modificación",
    "repeal": "derogación/supresión",
    "add": "adición",
    "renumber": "renumeración",
}
STATUS_LABELS_ES = {
    "active": "vigente",
    "repealed": "derogada",
    "annulled": "anulada",
    "expired": "vigencia agotada",
}
TEXT_CITATION_CATEGORIES = (
    "valid",
    "dangling",
    "inactive_block",
    "inactive_law",
    "inactive_law_block",
    "unresolved_external",
    "unresolved_ambiguous",
)
TEXT_CITATION_ERROR_CATEGORIES = {
    "dangling",
    "inactive_block",
    "inactive_law",
    "inactive_law_block",
}
TEXT_CITATION_WARNING_CATEGORIES = {
    "unresolved_external",
    "unresolved_ambiguous",
}
POST_SCAN_BATCH = 10
POST_SCAN_BATCH_LARGE = 4
LEAN_TIMEOUT_SECONDS = 600

_DESIG_DISP_ABBREV_RE = re.compile(
    r"^disp\.?\s+(adicional|transitoria|derogatoria|final)\b",
    re.IGNORECASE,
)
_DESIG_SHORT_DISP_RE = re.compile(r"^(da|dt|dd|df)\.?\s*(.*)$", re.IGNORECASE)
_SHORT_DISP_MAP = {
    "da": "disposición adicional",
    "dt": "disposición transitoria",
    "dd": "disposición derogatoria",
    "df": "disposición final",
}


class ProposalError(ValueError):
    """Error de formato o validacion en la propuesta JSON de entrada."""


def boe_block_url(boe_id: str, block_id: str = "") -> str:
    """Construye el enlace al BOE de una norma o de un bloque concreto."""
    base = export_results.boe_url(boe_id)
    if not base:
        return ""
    if block_id:
        return f"{base}#{block_id}"
    return base


def parse_desig_input(raw: Any, *, field_name: str = "desig") -> int:
    """Convierte una designacion (``int`` ``DesigCode`` o cadena legible) a ``DesigCode``."""
    if isinstance(raw, bool):
        raise ProposalError(
            f"El campo '{field_name}' no puede ser booleano; indique un entero DesigCode o una designación textual."
        )
    if isinstance(raw, int):
        if raw < 0 or raw >= (1 << 48):
            raise ProposalError(f"El campo '{field_name}' ({raw}) está fuera del rango DesigCode de 48 bits.")
        kind = codec.desig_kind(raw)
        num = codec.desig_num(raw)
        suffix = codec.desig_suffix(raw)
        sub = codec.desig_sub(raw)
        letter = codec.desig_letter(raw)
        if kind not in codec.KIND_NAME or not codec.valid_desig_fields(
            kind, num, suffix, sub=sub, letter=letter
        ):
            raise ProposalError(f"El campo '{field_name}' ({raw}) no codifica una designación estructural válida.")
        return raw
    if isinstance(raw, str):
        cleaned = re.sub(r"\s+", " ", raw.strip())
        if not cleaned:
            raise ProposalError(f"El campo '{field_name}' no puede estar vacío.")
        cleaned = cleaned.rstrip(".:;")
        short_match = _DESIG_SHORT_DISP_RE.match(cleaned)
        if short_match:
            prefix = _SHORT_DISP_MAP[short_match.group(1).lower()]
            rest = short_match.group(2).strip()
            cleaned = f"{prefix} {rest}".strip()
        else:
            cleaned = _DESIG_DISP_ABBREV_RE.sub(r"disposición \1", cleaned)
        parsed = codec.designation_from_title(cleaned)
        if parsed is None:
            raise ProposalError(
                f"No se pudo interpretar '{raw}' en '{field_name}'. "
                "Use un entero DesigCode o una designación como 'Artículo 14', "
                "'Artículo 14 bis' o 'Disposición adicional primera'."
            )
        kind, num, suffix, letter, sub = parsed
        if not codec.valid_desig_fields(kind, num, suffix, sub=sub, letter=letter):
            raise ProposalError(f"La designación '{raw}' en '{field_name}' excede los límites de DesigCode.")
        return codec.encode_desig(kind, num, suffix, sub=sub, letter=letter)
    raise ProposalError(
        f"El campo '{field_name}' debe ser una cadena o un entero DesigCode, no {type(raw).__name__}."
    )


def validate_proposal(raw: Any) -> dict[str, Any]:
    """Valida y normaliza una propuesta JSON de modificacion legislativa."""
    if not isinstance(raw, dict):
        raise ProposalError("La propuesta JSON debe ser un objeto con 'title' y 'actions'.")

    title = raw.get("title")
    if not isinstance(title, str) or not title.strip():
        raise ProposalError("Falta el campo obligatorio 'title' (cadena de texto no vacía).")
    title = title.strip()

    description = raw.get("description", "")
    if description is None:
        description = ""
    elif not isinstance(description, str):
        raise ProposalError("El campo opcional 'description' debe ser una cadena de texto.")
    else:
        description = description.strip()

    raw_actions = raw.get("actions")
    if not isinstance(raw_actions, list) or not raw_actions:
        raise ProposalError("El campo obligatorio 'actions' debe ser una lista no vacía de acciones.")

    normalized_actions: list[dict[str, Any]] = []
    for index, item in enumerate(raw_actions):
        pos = index + 1
        if not isinstance(item, dict):
            raise ProposalError(f"La acción #{pos} debe ser un objeto JSON.")

        raw_action = item.get("action")
        if not isinstance(raw_action, str) or not raw_action.strip():
            raise ProposalError(
                f"Acción #{pos}: falta el campo obligatorio 'action' ({', '.join(CANONICAL_ACTIONS)})."
            )
        action_key = codec.strip_accents(raw_action.strip(), preserve_enie=True).lower()
        canonical = ACTION_ALIASES.get(action_key)
        if canonical is None:
            raise ProposalError(
                f"Acción #{pos}: tipo de acción no válido {raw_action!r}. "
                f"Valores admitidos: {', '.join(CANONICAL_ACTIONS)}."
            )

        target_boe_id = item.get("target_boe_id")
        if not isinstance(target_boe_id, str) or not target_boe_id.strip():
            raise ProposalError(f"Acción #{pos}: falta el campo obligatorio 'target_boe_id'.")
        target_boe_id = target_boe_id.strip()

        raw_desig = item.get("desig")
        desig: int | None = None
        desig_input: Any = None
        if raw_desig is None or (isinstance(raw_desig, str) and not raw_desig.strip()):
            if canonical != "repeal":
                raise ProposalError(
                    f"Acción #{pos} ({canonical}): el campo 'desig' es obligatorio."
                )
        else:
            desig = parse_desig_input(raw_desig, field_name=f"actions[{index}].desig")
            desig_input = raw_desig

        raw_new_desig = item.get("new_desig")
        new_desig: int | None = None
        new_desig_input: Any = None
        if canonical == "renumber":
            if raw_new_desig is None or (isinstance(raw_new_desig, str) and not raw_new_desig.strip()):
                raise ProposalError(
                    f"Acción #{pos} (renumber): el campo 'new_desig' es obligatorio."
                )
            new_desig = parse_desig_input(raw_new_desig, field_name=f"actions[{index}].new_desig")
            new_desig_input = raw_new_desig
        elif raw_new_desig is not None and not (isinstance(raw_new_desig, str) and not raw_new_desig.strip()):
            raise ProposalError(
                f"Acción #{pos} ({canonical}): 'new_desig' solo se admite en acciones 'renumber'."
            )

        raw_text = item.get("text")
        if raw_text is None:
            text = ""
        elif isinstance(raw_text, str):
            text = raw_text
        else:
            raise ProposalError(f"Acción #{pos}: el campo opcional 'text' debe ser una cadena de texto.")

        normalized_actions.append(
            {
                "index": index,
                "action": canonical,
                "target_boe_id": target_boe_id,
                "desig": desig,
                "desig_input": desig_input,
                "new_desig": new_desig,
                "new_desig_input": new_desig_input,
                "text": text,
            }
        )

    return {
        "title": title,
        "description": description,
        "actions": normalized_actions,
    }


class CorpusIndex:
    """Indice en memoria construido desde ``parsed_corpus.json`` y ``gen_summary.json``."""

    def __init__(self, corpus: dict[str, Any], summary: dict[str, Any] | None = None) -> None:
        self.corpus = corpus
        self.summary = summary
        self.fecha_corte = str(corpus.get("fecha_corte") or "")

        laws = corpus.get("laws", [])
        self.laws_by_id: dict[int, dict[str, Any]] = {law["law_id"]: law for law in laws}
        self.laws_by_boe: dict[str, dict[str, Any]] = {law["boe_id"]: law for law in laws}
        self.corpus_by_boe: dict[str, int] = {law["boe_id"]: law["law_id"] for law in laws}

        self.blocks_by_law: dict[int, dict[int, list[dict[str, Any]]]] = {}
        self.statute_map: dict[tuple[str, int, int], int | None] = {}
        self.statute_dates: dict[int, tuple[int, int]] = {}
        self.statute_titles: dict[int, str] = {}
        self.article_ranges: dict[int, tuple[int, int]] = {}
        self.variant_articles: dict[int, set[tuple[int, int]]] = {}
        self.ranged_article_spans: dict[int, list[tuple[int, int]]] = {}

        for law in laws:
            law_id = law["law_id"]
            titulo = law.get("titulo") or ""
            self.statute_titles[law_id] = codec.strip_accents(titulo).lower()
            law_date = parse_boe._parse_law_date(law.get("fecha_disposicion", ""), titulo)
            if law_date is not None:
                self.statute_dates[law_id] = law_date
            key = parse_boe._statute_key(titulo)
            if key is not None:
                if key in self.statute_map:
                    self.statute_map[key] = None
                else:
                    self.statute_map[key] = law_id

            positions: dict[int, list[dict[str, Any]]] = {}
            article_numbers: list[int] = []
            variants: set[tuple[int, int]] = set()
            for index, block in enumerate(law.get("blocks", [])):
                desig = block["desig"]
                positions.setdefault(desig, []).append(
                    {
                        "index": index,
                        "chunk": index // generate_lean.CHUNK_SIZE,
                        "block": index % generate_lean.CHUNK_SIZE,
                        "active": bool(block["active"]),
                        "id": block.get("id") or "",
                        "titulo": block.get("titulo") or "",
                    }
                )
                kind = block.get("kind")
                if kind is None:
                    kind = codec.desig_kind(desig)
                if kind == 1:
                    fields = block.get("desig_fields") or codec.desig_to_dict(desig)
                    article_numbers.append(fields["num"])
                    if fields["letter"] > 0 or fields["sub"] > 0:
                        variants.add((fields["num"], fields["suffix"]))
            self.blocks_by_law[law_id] = positions
            if article_numbers:
                self.article_ranges[law_id] = (min(article_numbers), max(article_numbers))
            self.variant_articles[law_id] = variants

            spans: list[tuple[int, int]] = []
            for skipped in law.get("skipped_blocks", []):
                match = parse_boe.BLOCK_ARTICLE_RANGE_RE.match((skipped.get("titulo") or "").strip())
                if match:
                    start = int(match.group(1))
                    end = int(match.group(2))
                    if 0 < start < end <= 65535:
                        spans.append((start, end))
            if spans:
                self.ranged_article_spans[law_id] = spans

        self.law_to_shard: dict[int, str] = {}
        if summary:
            for shard in summary.get("index_shards", []):
                module = shard["module"]
                for law_id in shard.get("laws", []):
                    self.law_to_shard[law_id] = module

        self._neighbors_cache: dict[int, dict[int, tuple[int | None, int | None]]] = {}

    def article_neighbors_for(self, law_id: int) -> dict[int, tuple[int | None, int | None]]:
        if law_id not in self._neighbors_cache:
            law = self.laws_by_id[law_id]
            blocks = law.get("blocks", [])
            if blocks and "kind" in blocks[0]:
                self._neighbors_cache[law_id] = parse_boe._article_neighbors(blocks)
            else:
                normalized_blocks = [
                    {
                        "kind": codec.desig_kind(block["desig"]),
                        "active": bool(block["active"]),
                        "desig": block["desig"],
                    }
                    for block in blocks
                ]
                self._neighbors_cache[law_id] = parse_boe._article_neighbors(normalized_blocks)
        return self._neighbors_cache[law_id]

    def law_block_count(self, law_id: int) -> int:
        law = self.laws_by_id[law_id]
        return int(law.get("block_count", len(law.get("blocks", []))))


class _LawState:
    """Estado mutable acumulado de una norma durante la validacion secuencial.

    Mantiene la particion por chunks en correspondencia exacta 1 a 1 con las
    transformaciones Lean (``applyRepealLaw``, ``applyRepealPrecept``,
    ``applyRenumberPrecept`` y ``applyAddPrecept``) para que las coordenadas
    ``(chunk_idx, block_idx)`` coincidan con ``post_law_<law_id>``.
    """

    def __init__(self, law: dict[str, Any]) -> None:
        self.law_id: int = law["law_id"]
        self.boe_id: str = law["boe_id"]
        self.original_status: str = str(law.get("status") or "")
        self.status: str = self.original_status
        self.repealed_by_action: int | None = None

        blocks = law.get("blocks", [])
        self.chunks: list[list[dict[str, Any]]] = []
        for start in range(0, len(blocks), generate_lean.CHUNK_SIZE):
            chunk: list[dict[str, Any]] = []
            for offset, block in enumerate(blocks[start:start + generate_lean.CHUNK_SIZE]):
                chunk.append(
                    {
                        "desig": block["desig"],
                        "active": bool(block["active"]),
                        "id": str(block.get("id") or ""),
                        "original_index": start + offset,
                    }
                )
            self.chunks.append(chunk)
        if not self.chunks:
            self.chunks = [[]]

        self.transforms: list[dict[str, Any]] = []
        self.active_source_action: dict[int, tuple[int, str]] = {}
        self.removed_by_action: dict[int, tuple[int, str, int | None]] = {}
        self.repealed_original_block_ids: set[str] = set()
        self.repealed_original_desigs: set[int] = set()

    def positions(self, desig: int) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        active: list[dict[str, Any]] = []
        inactive: list[dict[str, Any]] = []
        for chunk_idx, chunk in enumerate(self.chunks):
            for block_idx, block in enumerate(chunk):
                if block["desig"] == desig:
                    pos = {
                        "chunk": chunk_idx,
                        "block": block_idx,
                        "active": block["active"],
                        "id": block["id"],
                        "original_index": block["original_index"],
                    }
                    if block["active"]:
                        active.append(pos)
                    else:
                        inactive.append(pos)
        return active, inactive

    def first_block_position(self, desig: int) -> tuple[int, int] | None:
        for chunk_idx, chunk in enumerate(self.chunks):
            for block_idx, block in enumerate(chunk):
                if block["desig"] == desig:
                    return chunk_idx, block_idx
        return None

    def block_count(self) -> int:
        return sum(len(chunk) for chunk in self.chunks)

    def build_blocks_index(
        self,
    ) -> tuple[dict[int, list[dict[str, Any]]], tuple[int, int] | None, set[tuple[int, int]]]:
        positions_map: dict[int, list[dict[str, Any]]] = {}
        article_numbers: list[int] = []
        variants: set[tuple[int, int]] = set()
        flat_index = 0
        for chunk_idx, chunk in enumerate(self.chunks):
            for block_idx, block in enumerate(chunk):
                desig = block["desig"]
                positions_map.setdefault(desig, []).append(
                    {
                        "index": flat_index,
                        "chunk": chunk_idx,
                        "block": block_idx,
                        "active": block["active"],
                        "id": block["id"],
                        "titulo": "",
                    }
                )
                flat_index += 1
                if codec.desig_kind(desig) == 1:
                    fields = codec.desig_to_dict(desig)
                    article_numbers.append(fields["num"])
                    if fields["letter"] > 0 or fields["sub"] > 0:
                        variants.add((fields["num"], fields["suffix"]))
        article_range = (min(article_numbers), max(article_numbers)) if article_numbers else None
        return positions_map, article_range, variants

    def apply_repeal_law(self, action_index: int) -> None:
        self.status = "repealed"
        self.repealed_by_action = action_index
        self.transforms.append(
            {
                "action_index": action_index,
                "kind": "repeal_law",
                "law_id": self.law_id,
                "desig": None,
                "new_desig": None,
            }
        )

    def apply_repeal_precept(self, action_index: int, desig: int) -> None:
        for chunk in self.chunks:
            for block in chunk:
                if block["desig"] == desig and block["active"]:
                    block["active"] = False
                    if block["id"]:
                        self.repealed_original_block_ids.add(block["id"])
                    if block["original_index"] is not None:
                        self.repealed_original_desigs.add(desig)
        self.active_source_action.pop(desig, None)
        self.removed_by_action[desig] = (action_index, "repeal", None)
        self.transforms.append(
            {
                "action_index": action_index,
                "kind": "repeal_precept",
                "law_id": self.law_id,
                "desig": desig,
                "new_desig": None,
            }
        )

    def apply_renumber_precept(self, action_index: int, old_desig: int, new_desig: int) -> None:
        for chunk in self.chunks:
            for block in chunk:
                if block["desig"] == old_desig and block["active"]:
                    block["desig"] = new_desig
        self.active_source_action.pop(old_desig, None)
        self.removed_by_action[old_desig] = (action_index, "renumber", new_desig)
        self.removed_by_action.pop(new_desig, None)
        self.active_source_action[new_desig] = (action_index, "renumber")
        self.transforms.append(
            {
                "action_index": action_index,
                "kind": "renumber_precept",
                "law_id": self.law_id,
                "desig": old_desig,
                "new_desig": new_desig,
            }
        )

    def apply_add_precept(self, action_index: int, desig: int) -> None:
        self.chunks.append(
            [
                {
                    "desig": desig,
                    "active": True,
                    "id": "",
                    "original_index": None,
                }
            ]
        )
        self.removed_by_action.pop(desig, None)
        self.active_source_action[desig] = (action_index, "add")
        self.transforms.append(
            {
                "action_index": action_index,
                "kind": "add_precept",
                "law_id": self.law_id,
                "desig": desig,
                "new_desig": None,
            }
        )


def _empty_reverse_impact() -> dict[str, Any]:
    return {
        "total_affected_refs": 0,
        "external_laws_count": 0,
        "external_refs_count": 0,
        "self_refs_count": 0,
        "layer_a_total_affected": 0,
        "layer_a_external_laws_count": 0,
        "layer_a_external_refs_count": 0,
        "layer_a_self_refs_count": 0,
        "refs": [],
        "layer_a_refs": [],
    }


def _block_titulo_desig(titulo: str) -> int | None:
    cleaned = re.sub(r"\s+", " ", (titulo or "").strip())
    if not cleaned:
        return None
    parsed = codec.designation_from_title(cleaned)
    if parsed is None:
        return None
    kind, num, suffix, letter, sub = parsed
    if not codec.valid_desig_fields(kind, num, suffix, sub=sub, letter=letter):
        return None
    return codec.encode_desig(kind, num, suffix, sub=sub, letter=letter)


def _collect_reverse_impacts(
    index: CorpusIndex,
    precept_action_map: dict[tuple[int, int], list[int]],
    law_action_map: dict[int, list[int]],
    repealed_laws: set[int],
    repealed_blocks_by_law: dict[int, set[str]],
    repealed_desigs_by_law: dict[int, set[int]],
) -> tuple[
    dict[int, list[dict[str, Any]]],
    dict[int, list[dict[str, Any]]],
    list[dict[str, Any]],
    list[dict[str, Any]],
]:
    """Calcula impacto inverso deduplicado excluyendo citas salientes de bloques/normas derogados.

    Cada cita entrante unica del corpus se contabiliza una sola vez, atribuida a
    la accion mas especifica (precepto frente a norma completa; menor indice en
    caso de empate) y registrando en ``affected_by_actions`` todas las acciones
    que la rompen.
    """
    all_action_indices: set[int] = set()
    for acts in precept_action_map.values():
        all_action_indices.update(acts)
    for acts in law_action_map.values():
        all_action_indices.update(acts)

    by_action_b: dict[int, list[dict[str, Any]]] = {idx: [] for idx in all_action_indices}
    by_action_a: dict[int, list[dict[str, Any]]] = {idx: [] for idx in all_action_indices}
    all_b_refs: list[dict[str, Any]] = []
    all_a_refs: list[dict[str, Any]] = []

    if precept_action_map or law_action_map:
        needed_laws = set(law_action_map.keys()) | {law_id for law_id, _ in precept_action_map}
        laws_by_id = index.laws_by_id
        for entry in index.corpus.get("layer_b", {}).get("entries", []):
            if entry.get("category") != "valid":
                continue
            target_law = entry.get("target_law")
            if target_law not in needed_laws:
                continue
            source_law = entry.get("source_law")
            source = laws_by_id.get(source_law)
            if not source or source.get("status") != "active":
                continue
            if source_law in repealed_laws:
                continue
            source_block_id = str(entry.get("block_id") or "")
            if source_law in repealed_blocks_by_law or source_law in repealed_desigs_by_law:
                if source_block_id:
                    if source_block_id in repealed_blocks_by_law.get(source_law, set()):
                        continue
                else:
                    src_desig = _block_titulo_desig(str(entry.get("block_titulo") or ""))
                    if src_desig is not None and src_desig in repealed_desigs_by_law.get(source_law, set()):
                        continue
            desig = int(entry.get("desig") or 0)
            precept_acts = precept_action_map.get((target_law, desig), [])
            law_acts = law_action_map.get(target_law, [])
            if not precept_acts and not law_acts:
                continue
            affected_by = sorted(set(precept_acts) | set(law_acts))
            primary_action = precept_acts[0] if precept_acts else law_acts[0]
            source_boe_id = source.get("boe_id", "")
            target = laws_by_id.get(target_law)
            target_boe_id = target.get("boe_id", "") if target else ""
            ref = {
                "source_boe_id": source_boe_id,
                "source_titulo": source.get("titulo", ""),
                "source_block_id": source_block_id,
                "source_block_titulo": str(entry.get("block_titulo") or ""),
                "target_boe_id": target_boe_id,
                "target_desig": desig,
                "target_desig_label": export_results.desig_label(desig),
                "citation_text": str(entry.get("text") or ""),
                "boe_url": boe_block_url(source_boe_id, source_block_id),
                "is_self_reference": bool(source_law == target_law),
                "primary_action_index": primary_action,
                "affected_by_actions": affected_by,
            }
            by_action_b[primary_action].append(ref)
            all_b_refs.append(ref)

    if law_action_map:
        laws_by_id = index.laws_by_id
        for entry in index.corpus.get("layer_a", {}).get("entries", []):
            if entry.get("category") != "valid_law_target":
                continue
            target_law = entry.get("target_law")
            law_acts = law_action_map.get(target_law)
            if not law_acts:
                continue
            source_law = entry.get("source_law")
            source = laws_by_id.get(source_law)
            if not source or source.get("status") != "active":
                continue
            if source_law in repealed_laws:
                continue
            affected_by = sorted(set(law_acts))
            primary_action = law_acts[0]
            source_boe_id = source.get("boe_id", "")
            target = laws_by_id.get(target_law)
            target_boe_id = target.get("boe_id", "") if target else ""
            rel = {
                "source_boe_id": source_boe_id,
                "source_titulo": source.get("titulo", ""),
                "target_boe_id": target_boe_id,
                "direction": str(entry.get("direction") or ""),
                "relation_code": str(entry.get("relation_code") or ""),
                "relation": str(entry.get("relation") or ""),
                "citation_text": str(entry.get("text") or ""),
                "boe_url": export_results.boe_url(source_boe_id),
                "is_self_reference": bool(source_law == target_law),
                "primary_action_index": primary_action,
                "affected_by_actions": affected_by,
            }
            by_action_a[primary_action].append(rel)
            all_a_refs.append(rel)

    return by_action_b, by_action_a, all_b_refs, all_a_refs


def _summarize_reverse_impact(
    layer_b_refs: list[dict[str, Any]],
    layer_a_refs: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    sorted_b = sorted(
        layer_b_refs,
        key=lambda item: (
            item["is_self_reference"],
            item["source_boe_id"],
            item["source_block_id"],
            item["source_block_titulo"],
            item.get("target_desig", 0),
            item["citation_text"],
        ),
    )
    external_b = [item for item in sorted_b if not item["is_self_reference"]]
    self_b = [item for item in sorted_b if item["is_self_reference"]]
    external_laws = {item["source_boe_id"] for item in external_b}

    sorted_a = sorted(
        layer_a_refs or [],
        key=lambda item: (
            item["is_self_reference"],
            item["source_boe_id"],
            item["direction"],
            item["relation_code"],
            item["citation_text"],
        ),
    )
    external_a = [item for item in sorted_a if not item["is_self_reference"]]
    self_a = [item for item in sorted_a if item["is_self_reference"]]
    external_a_laws = {item["source_boe_id"] for item in external_a}

    return {
        "total_affected_refs": len(sorted_b),
        "external_laws_count": len(external_laws),
        "external_refs_count": len(external_b),
        "self_refs_count": len(self_b),
        "layer_a_total_affected": len(sorted_a),
        "layer_a_external_laws_count": len(external_a_laws),
        "layer_a_external_refs_count": len(external_a),
        "layer_a_self_refs_count": len(self_a),
        "refs": sorted_b,
        "layer_a_refs": sorted_a,
    }


def _build_post_classification_context(
    index: CorpusIndex,
    modified_states: dict[int, _LawState],
) -> dict[str, Any]:
    """Construye los mapas post-reforma para clasificar citas nuevas sin mutar ``index``."""
    synthetic_source_id = -1
    synthetic_source = {
        "law_id": synthetic_source_id,
        "boe_id": "",
        "titulo": "",
        "status": "active",
        "blocks": [],
    }
    base_laws = dict(index.laws_by_id)
    base_laws[synthetic_source_id] = synthetic_source

    post_laws = dict(index.laws_by_id)
    post_laws[synthetic_source_id] = synthetic_source
    post_blocks_by_law = dict(index.blocks_by_law)
    post_article_ranges = dict(index.article_ranges)
    post_variant_articles = dict(index.variant_articles)

    for law_id, state in modified_states.items():
        law_override = dict(index.laws_by_id[law_id])
        law_override["status"] = state.status
        post_laws[law_id] = law_override
        blocks_map, art_range, variants = state.build_blocks_index()
        post_blocks_by_law[law_id] = blocks_map
        if art_range is not None:
            post_article_ranges[law_id] = art_range
        else:
            post_article_ranges.pop(law_id, None)
        post_variant_articles[law_id] = variants

    return {
        "synthetic_source_id": synthetic_source_id,
        "base_laws": base_laws,
        "post_laws": post_laws,
        "post_blocks_by_law": post_blocks_by_law,
        "post_article_ranges": post_article_ranges,
        "post_variant_articles": post_variant_articles,
        "modified_states": modified_states,
    }


def _analyze_proposed_text(
    index: CorpusIndex,
    action: dict[str, Any],
    target_law: dict[str, Any] | None,
    post_ctx: dict[str, Any],
) -> list[dict[str, Any]]:
    """Extrae y clasifica las citas del ``text`` propuesto sobre el estado post-reforma."""
    text = action.get("text") or ""
    if not text.strip():
        return []

    synthetic_source_id: int = post_ctx["synthetic_source_id"]
    base_laws: dict[int, dict[str, Any]] = post_ctx["base_laws"]
    post_laws: dict[int, dict[str, Any]] = post_ctx["post_laws"]
    post_blocks_by_law: dict[int, dict[int, list[dict[str, Any]]]] = post_ctx["post_blocks_by_law"]
    post_article_ranges: dict[int, tuple[int, int]] = post_ctx["post_article_ranges"]
    post_variant_articles: dict[int, set[tuple[int, int]]] = post_ctx["post_variant_articles"]
    modified_states: dict[int, _LawState] = post_ctx["modified_states"]

    if target_law is not None:
        source_law_id = target_law["law_id"]
        source_title = target_law.get("titulo") or ""
        own_desigs = (
            set(index.blocks_by_law.get(source_law_id, {}).keys())
            | set(post_blocks_by_law.get(source_law_id, {}).keys())
        )
        own_desig = action["new_desig"] if action["action"] == "renumber" else action["desig"]
        prev_desig: int | None = None
        next_desig: int | None = None
        if action["desig"] is not None:
            positions = index.blocks_by_law.get(source_law_id, {}).get(action["desig"], [])
            active_pos = [pos for pos in positions if pos["active"]]
            if active_pos:
                neighbors = index.article_neighbors_for(source_law_id)
                prev_desig, next_desig = neighbors.get(active_pos[0]["index"], (None, None))
    else:
        source_law_id = synthetic_source_id
        source_title = ""
        own_desigs = set()
        own_desig = action["new_desig"] if action["action"] == "renumber" else action["desig"]
        prev_desig = None
        next_desig = None

    raw_citations = parse_boe.extract_citations(
        text,
        source_law_id,
        index.corpus_by_boe,
        index.statute_map,
        own_desig,
        prev_article_desig=prev_desig,
        next_article_desig=next_desig,
        source_title=source_title,
        statute_dates=index.statute_dates,
        statute_titles=index.statute_titles,
        own_desigs=own_desigs,
    )

    results: list[dict[str, Any]] = []
    for citation in raw_citations:
        if citation.get("target_law") == synthetic_source_id:
            # Referencia interna sobre una norma ausente del corpus: no verificable en corpus.
            citation["target_law"] = None
            citation["resolution"] = "ambiguous"
            citation.pop("_prior_non_internal", None)

        # 1. Clasificacion sobre el corpus base (referencia informativa), siempre con origen activo.
        base_cit = dict(citation)
        base_cit["source_law"] = synthetic_source_id
        if base_cit.get("target_law") is not None:
            parse_boe._align_citation_to_target_blocks(
                base_cit, index.blocks_by_law, index.article_ranges
            )
        corpus_category = parse_boe._classify_layer_b(
            base_cit,
            base_laws,
            index.blocks_by_law,
            index.article_ranges,
            index.variant_articles,
            index.ranged_article_spans,
        )

        # 2. Clasificacion autoritativa sobre el estado post-reforma acumulado.
        post_cit = dict(citation)
        post_cit["source_law"] = synthetic_source_id
        if post_cit.get("target_law") is not None:
            parse_boe._align_citation_to_target_blocks(
                post_cit, post_blocks_by_law, post_article_ranges
            )
        category = parse_boe._classify_layer_b(
            post_cit,
            post_laws,
            post_blocks_by_law,
            post_article_ranges,
            post_variant_articles,
            index.ranged_article_spans,
        )
        post_cit.pop("raw_dotted", None)
        post_cit.pop("_prior_non_internal", None)

        target_law_id = post_cit.get("target_law")
        desig = int(post_cit.get("desig") or 0)
        state = modified_states.get(target_law_id) if target_law_id is not None else None

        # Si la cita apuntaba a un precepto eliminado/renumerado por esta misma propuesta
        # pero fuera del rango actualizado o de tipo no-articulo con resolucion implicita,
        # clasificar con precision sobre el estado post-reforma en lugar de dejarla ambigua.
        if (
            state is not None
            and category == "unresolved_ambiguous"
            and post_cit.get("resolution") in {"resolved", "internal"}
            and desig in state.removed_by_action
        ):
            if state.status != "active":
                category = (
                    "inactive_law_block"
                    if state.first_block_position(desig) is not None
                    else "inactive_law"
                )
            else:
                active_p, inactive_p = state.positions(desig)
                if inactive_p and not active_p:
                    category = "inactive_block"
                elif not active_p:
                    category = "dangling"

        resolved_via_proposal = False
        affected_by_proposal = False
        invalidated_by_action_index: int | None = None
        invalidated_by_action_reason = ""

        if state is not None:
            if category == "valid" and desig in state.active_source_action:
                resolved_via_proposal = True
            elif category in {"inactive_law", "inactive_law_block"} and state.repealed_by_action is not None:
                affected_by_proposal = True
                invalidated_by_action_index = state.repealed_by_action
                invalidated_by_action_reason = (
                    f"derogación total de la norma (acción #{state.repealed_by_action + 1})"
                )
            elif category in {"inactive_block", "dangling"} and desig in state.removed_by_action:
                act_idx, act_kind, rem_new_desig = state.removed_by_action[desig]
                affected_by_proposal = True
                invalidated_by_action_index = act_idx
                if act_kind == "repeal":
                    invalidated_by_action_reason = (
                        f"derogación del precepto (acción #{act_idx + 1})"
                    )
                else:
                    new_lbl = export_results.desig_label(rem_new_desig) if rem_new_desig else ""
                    invalidated_by_action_reason = (
                        f"renumeración del precepto a {new_lbl} (acción #{act_idx + 1})"
                    )

        resolved_target = index.laws_by_id.get(target_law_id) if target_law_id is not None else None
        target_boe_id = resolved_target["boe_id"] if resolved_target else ""
        target_titulo = resolved_target.get("titulo", "") if resolved_target else ""

        if category in TEXT_CITATION_ERROR_CATEGORIES:
            severity = "error"
        elif category in TEXT_CITATION_WARNING_CATEGORIES:
            severity = "warning"
        else:
            severity = "ok"

        results.append(
            {
                "text": str(post_cit.get("text") or ""),
                "category": category,
                "corpus_category": corpus_category,
                "severity": severity,
                "resolution": str(post_cit.get("resolution") or ""),
                "resolved_via_proposal": resolved_via_proposal,
                "affected_by_proposal_removal": affected_by_proposal,
                "invalidated_by_action_index": invalidated_by_action_index,
                "invalidated_by_action_reason": invalidated_by_action_reason,
                "target_law_id": target_law_id,
                "target_boe_id": target_boe_id,
                "target_titulo": target_titulo,
                "target_boe_url": export_results.boe_url(target_boe_id),
                "desig": desig,
                "desig_label": export_results.desig_label(desig) if desig else "",
            }
        )

    return results


def _active_and_inactive_positions(
    index: CorpusIndex, law_id: int, desig: int
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    entries = index.blocks_by_law.get(law_id, {}).get(desig, [])
    active = [entry for entry in entries if entry["active"]]
    inactive = [entry for entry in entries if not entry["active"]]
    return active, inactive


def _format_prior_removal_note(
    state: _LawState, desig: int
) -> str:
    info = state.removed_by_action.get(desig)
    if info is None:
        return ""
    act_idx, act_kind, new_desig = info
    if act_kind == "repeal":
        return f" (derogado previamente en la acción #{act_idx + 1} de esta propuesta)"
    new_lbl = export_results.desig_label(new_desig) if new_desig is not None else ""
    return f" (renumerado previamente a {new_lbl} en la acción #{act_idx + 1} de esta propuesta)"


def _format_prior_occupation_note(
    state: _LawState, desig: int
) -> str:
    info = state.active_source_action.get(desig)
    if info is None:
        return ""
    act_idx, act_kind = info
    verb = "añadido" if act_kind == "add" else "ocupado mediante renumeración"
    return f" ({verb} previamente en la acción #{act_idx + 1} de esta propuesta)"


def analyze_proposal(proposal: dict[str, Any], index: CorpusIndex) -> dict[str, Any]:
    """Ejecuta el analisis estructural secuencial completo en memoria (sin invocar a Lean)."""
    normalized = validate_proposal(proposal)
    actions = normalized["actions"]

    law_states: dict[int, _LawState] = {}
    precept_action_map: dict[tuple[int, int], list[int]] = {}
    law_action_map: dict[int, list[int]] = {}
    impact_action_indices: set[int] = set()
    post_reform_specs: list[dict[str, Any]] = []
    action_records: list[dict[str, Any]] = []

    # Primera pasada secuencial: validar cada accion contra el estado acumulado.
    # Solo las acciones sin errores mutan el estado acumulado (invariante de no contaminacion).
    for action in actions:
        act_idx = action["index"]
        kind = action["action"]
        boe_id = action["target_boe_id"]
        desig = action["desig"]
        new_desig = action["new_desig"]
        target_law = index.laws_by_boe.get(boe_id)
        issues: list[dict[str, str]] = []

        if kind == "renumber" and desig is not None and new_desig is not None and desig == new_desig:
            issues.append(
                {
                    "severity": "error",
                    "code": "renumber_same_desig",
                    "message": (
                        f"La nueva designación ({export_results.desig_label(new_desig)}) coincide "
                        "con la designación original."
                    ),
                }
            )

        state: _LawState | None = None
        if target_law is None:
            issues.append(
                {
                    "severity": "error",
                    "code": "target_law_missing",
                    "message": f"La norma destino {boe_id} no existe en el corpus estatal compilado.",
                }
            )
        else:
            law_id = target_law["law_id"]
            if law_id not in law_states:
                law_states[law_id] = _LawState(target_law)
            state = law_states[law_id]

            if state.status != "active":
                if state.repealed_by_action is not None:
                    issues.append(
                        {
                            "severity": "error",
                            "code": "target_law_inactive",
                            "message": (
                                f"La norma destino {boe_id} fue derogada totalmente en la acción "
                                f"#{state.repealed_by_action + 1} de esta propuesta."
                            ),
                        }
                    )
                else:
                    status_es = STATUS_LABELS_ES.get(state.status, state.status)
                    issues.append(
                        {
                            "severity": "error",
                            "code": "target_law_inactive",
                            "message": (
                                f"La norma destino {boe_id} no está vigente (estado actual: {status_es})."
                            ),
                        }
                    )
            else:
                if kind == "modify":
                    assert desig is not None
                    active, inactive = state.positions(desig)
                    if not active and not inactive:
                        note = _format_prior_removal_note(state, desig)
                        issues.append(
                            {
                                "severity": "error",
                                "code": "target_precept_missing",
                                "message": (
                                    f"El precepto {export_results.desig_label(desig)} no existe en {boe_id}{note}."
                                ),
                            }
                        )
                    elif not active:
                        note = _format_prior_removal_note(state, desig)
                        issues.append(
                            {
                                "severity": "error",
                                "code": "target_precept_inactive",
                                "message": (
                                    f"El precepto {export_results.desig_label(desig)} en {boe_id} "
                                    f"ya está derogado o sin contenido{note}."
                                ),
                            }
                        )

                elif kind == "repeal":
                    if desig is not None:
                        active, inactive = state.positions(desig)
                        if not active and not inactive:
                            note = _format_prior_removal_note(state, desig)
                            issues.append(
                                {
                                    "severity": "error",
                                    "code": "target_precept_missing",
                                    "message": (
                                        f"El precepto {export_results.desig_label(desig)} no existe en {boe_id}{note}."
                                    ),
                                }
                            )
                        elif not active:
                            note = _format_prior_removal_note(state, desig)
                            issues.append(
                                {
                                    "severity": "error",
                                    "code": "target_precept_inactive",
                                    "message": (
                                        f"El precepto {export_results.desig_label(desig)} en {boe_id} "
                                        f"ya estaba derogado o suprimido{note}."
                                    ),
                                }
                            )

                elif kind == "add":
                    assert desig is not None
                    active, inactive = state.positions(desig)
                    if active:
                        note = _format_prior_occupation_note(state, desig)
                        issues.append(
                            {
                                "severity": "error",
                                "code": "target_precept_already_exists",
                                "message": (
                                    f"El precepto {export_results.desig_label(desig)} ya existe activo en "
                                    f"{boe_id}{note}; añadirlo produciría una duplicación."
                                ),
                            }
                        )
                    elif inactive:
                        issues.append(
                            {
                                "severity": "warning",
                                "code": "target_precept_previously_inactive",
                                "message": (
                                    f"La designación {export_results.desig_label(desig)} existió previamente "
                                    f"en {boe_id} y figura derogada/inactiva (reutilización de numeración)."
                                ),
                            }
                        )

                elif kind == "renumber":
                    assert desig is not None and new_desig is not None
                    active_old, inactive_old = state.positions(desig)
                    if not active_old and not inactive_old:
                        note = _format_prior_removal_note(state, desig)
                        issues.append(
                            {
                                "severity": "error",
                                "code": "target_precept_missing",
                                "message": (
                                    f"El precepto origen {export_results.desig_label(desig)} no existe en {boe_id}{note}."
                                ),
                            }
                        )
                    elif not active_old:
                        note = _format_prior_removal_note(state, desig)
                        issues.append(
                            {
                                "severity": "error",
                                "code": "target_precept_inactive",
                                "message": (
                                    f"El precepto origen {export_results.desig_label(desig)} en {boe_id} "
                                    f"ya está derogado o sin contenido{note}."
                                ),
                            }
                        )

                    if desig != new_desig:
                        active_new, inactive_new = state.positions(new_desig)
                        if active_new:
                            note = _format_prior_occupation_note(state, new_desig)
                            issues.append(
                                {
                                    "severity": "error",
                                    "code": "new_desig_collision",
                                    "message": (
                                        f"La nueva designación {export_results.desig_label(new_desig)} "
                                        f"ya existe activa en {boe_id}{note} (colisión de numeración)."
                                    ),
                                }
                            )
                        elif inactive_new:
                            issues.append(
                                {
                                    "severity": "warning",
                                    "code": "new_desig_previously_inactive",
                                    "message": (
                                        f"La nueva designación {export_results.desig_label(new_desig)} "
                                        f"existió previamente derogada/inactiva en {boe_id}."
                                    ),
                                }
                            )

        action_valid = not any(issue["severity"] == "error" for issue in issues)
        if action_valid and state is not None:
            law_id = state.law_id
            if kind == "repeal":
                if desig is None:
                    law_action_map.setdefault(law_id, []).append(act_idx)
                    impact_action_indices.add(act_idx)
                    state.apply_repeal_law(act_idx)
                    post_reform_specs.append(dict(state.transforms[-1]))
                else:
                    if desig not in state.active_source_action:
                        precept_action_map.setdefault((law_id, desig), []).append(act_idx)
                    impact_action_indices.add(act_idx)
                    state.apply_repeal_precept(act_idx, desig)
                    post_reform_specs.append(dict(state.transforms[-1]))
            elif kind == "renumber":
                assert desig is not None and new_desig is not None
                if desig not in state.active_source_action:
                    precept_action_map.setdefault((law_id, desig), []).append(act_idx)
                impact_action_indices.add(act_idx)
                state.apply_renumber_precept(act_idx, desig, new_desig)
                post_reform_specs.append(dict(state.transforms[-1]))
            elif kind == "add":
                assert desig is not None
                state.apply_add_precept(act_idx, desig)
                post_reform_specs.append(dict(state.transforms[-1]))

        action_records.append(
            {
                "action": action,
                "target_law": target_law,
                "issues": issues,
                "valid": action_valid,
            }
        )

    modified_states = {
        law_id: st for law_id, st in law_states.items() if st.transforms
    }
    repealed_laws = {
        law_id for law_id, st in modified_states.items() if st.status != "active"
    }
    repealed_blocks_by_law = {
        law_id: st.repealed_original_block_ids
        for law_id, st in modified_states.items()
        if st.repealed_original_block_ids
    }
    repealed_desigs_by_law = {
        law_id: st.repealed_original_desigs
        for law_id, st in modified_states.items()
        if st.repealed_original_desigs
    }

    by_action_b, by_action_a, all_b_refs, all_a_refs = _collect_reverse_impacts(
        index,
        precept_action_map,
        law_action_map,
        repealed_laws,
        repealed_blocks_by_law,
        repealed_desigs_by_law,
    )
    proposal_reverse_impact = _summarize_reverse_impact(all_b_refs, all_a_refs)
    post_ctx = _build_post_classification_context(index, modified_states)

    action_reports: list[dict[str, Any]] = []
    for record in action_records:
        action = record["action"]
        act_idx = action["index"]
        kind = action["action"]
        boe_id = action["target_boe_id"]
        desig = action["desig"]
        new_desig = action["new_desig"]
        target_law = record["target_law"]
        issues = record["issues"]

        reverse_impact: dict[str, Any] | None = None
        if act_idx in impact_action_indices:
            reverse_impact = _summarize_reverse_impact(
                by_action_b.get(act_idx, []),
                by_action_a.get(act_idx, []) if desig is None else [],
            )

        text_citations = _analyze_proposed_text(
            index,
            action,
            target_law,
            post_ctx,
        )

        action_reports.append(
            {
                "index": act_idx,
                "action": kind,
                "target_boe_id": boe_id,
                "target_law_id": target_law["law_id"] if target_law is not None else None,
                "target_titulo": target_law.get("titulo", "") if target_law is not None else "",
                "target_status": target_law.get("status", "missing") if target_law is not None else "missing",
                "target_boe_url": export_results.boe_url(boe_id) if target_law is not None else "",
                "scope": "law" if desig is None else "precept",
                "desig": desig,
                "desig_input": action["desig_input"],
                "desig_label": export_results.desig_label(desig) if desig is not None else "",
                "new_desig": new_desig,
                "new_desig_input": action["new_desig_input"],
                "new_desig_label": export_results.desig_label(new_desig) if new_desig is not None else "",
                "has_text": bool((action.get("text") or "").strip()),
                "issues": issues,
                "reverse_impact": reverse_impact,
                "text_citations": text_citations,
            }
        )

    # Resumen agregado (con impacto inverso deduplicado a nivel de propuesta)
    actions_with_errors = 0
    actions_with_warnings = 0
    actions_with_reverse_impact = 0
    action_errors_total = 0
    action_warnings_total = 0
    text_by_cat = {cat: 0 for cat in TEXT_CITATION_CATEGORIES}
    text_errors_total = 0
    text_warnings_total = 0

    for report in action_reports:
        err_count = sum(1 for item in report["issues"] if item["severity"] == "error")
        warn_count = sum(1 for item in report["issues"] if item["severity"] == "warning")
        action_errors_total += err_count
        action_warnings_total += warn_count
        if err_count > 0:
            actions_with_errors += 1
        if warn_count > 0:
            actions_with_warnings += 1

        impact = report["reverse_impact"]
        if impact is not None and (
            impact["total_affected_refs"] > 0 or impact["layer_a_total_affected"] > 0
        ):
            actions_with_reverse_impact += 1

        for citation in report["text_citations"]:
            cat = citation["category"]
            text_by_cat[cat] = text_by_cat.get(cat, 0) + 1
            if citation["severity"] == "error":
                text_errors_total += 1
            elif citation["severity"] == "warning":
                text_warnings_total += 1

    reverse_refs_total = proposal_reverse_impact["total_affected_refs"]
    reverse_ext_refs_total = proposal_reverse_impact["external_refs_count"]
    reverse_self_refs_total = proposal_reverse_impact["self_refs_count"]
    reverse_ext_laws_total = proposal_reverse_impact["external_laws_count"]
    reverse_layer_a_total = proposal_reverse_impact["layer_a_total_affected"]

    has_defects = (
        action_errors_total > 0
        or reverse_refs_total > 0
        or reverse_layer_a_total > 0
        or text_errors_total > 0
    )

    return {
        "title": normalized["title"],
        "description": normalized["description"],
        "fecha_corte": index.fecha_corte,
        "exit_code": 1 if has_defects else 0,
        "status": "issues_detected" if has_defects else "ok",
        "summary": {
            "actions_total": len(action_reports),
            "actions_with_errors": actions_with_errors,
            "actions_with_warnings": actions_with_warnings,
            "actions_with_reverse_impact": actions_with_reverse_impact,
            "action_errors_total": action_errors_total,
            "action_warnings_total": action_warnings_total,
            "reverse_impact_refs_total": reverse_refs_total,
            "reverse_impact_external_refs_total": reverse_ext_refs_total,
            "reverse_impact_self_refs_total": reverse_self_refs_total,
            "reverse_impact_external_laws_total": reverse_ext_laws_total,
            "reverse_impact_layer_a_total": reverse_layer_a_total,
            "text_citations_total": sum(text_by_cat.values()),
            "text_citations_by_category": text_by_cat,
            "text_citation_errors_total": text_errors_total,
            "text_citation_warnings_total": text_warnings_total,
        },
        "reverse_impact": proposal_reverse_impact,
        "actions": action_reports,
        "_post_reform_specs": post_reform_specs,
        "_modified_law_states": modified_states,
    }


def collect_lean_obligations(
    analysis: dict[str, Any], index: CorpusIndex
) -> dict[str, Any]:
    """Recopila las obligaciones Lean base y post-reforma deduplicadas del analisis."""
    base_obligations: dict[str, dict[tuple[int, ...], dict[str, Any]]] = {
        "valid": {},
        "inactive_law": {},
        "inactive_law_block": {},
        "inactive_block": {},
        "dangling": {},
    }
    post_obligations: dict[str, dict[tuple[int, ...], dict[str, Any]]] = {
        "post_inactive_law": {},
        "post_inactive_law_block": {},
        "post_inactive_block": {},
        "post_dangling": {},
        "post_valid": {},
    }
    modified_states: dict[int, _LawState] = analysis.get("_modified_law_states", {})
    involved_laws: set[int] = set()

    def register_base_state(law_id: int, desig: int | None) -> None:
        law = index.laws_by_id[law_id]
        involved_laws.add(law_id)
        blocks_count = index.law_block_count(law_id)
        if law.get("status") != "active":
            base_obligations["inactive_law"][(law_id,)] = {
                "target_law": law_id,
                "target_blocks": blocks_count,
            }
            if desig is not None:
                entries = index.blocks_by_law.get(law_id, {}).get(desig, [])
                if entries:
                    base_obligations["inactive_law_block"][(law_id, desig)] = {
                        "target_law": law_id,
                        "desig": desig,
                        "chunk": entries[0]["chunk"],
                        "block": entries[0]["block"],
                        "target_blocks": blocks_count,
                    }
            return

        if desig is None:
            for block_idx, block in enumerate(law.get("blocks", [])):
                if block.get("active"):
                    base_obligations["valid"][(law_id, block["desig"])] = {
                        "target_law": law_id,
                        "desig": block["desig"],
                        "chunk": block_idx // generate_lean.CHUNK_SIZE,
                        "block": block_idx % generate_lean.CHUNK_SIZE,
                        "target_blocks": blocks_count,
                    }
                    break
            return

        active, inactive = _active_and_inactive_positions(index, law_id, desig)
        if active:
            base_obligations["valid"][(law_id, desig)] = {
                "target_law": law_id,
                "desig": desig,
                "chunk": active[0]["chunk"],
                "block": active[0]["block"],
                "target_blocks": blocks_count,
            }
        elif inactive:
            base_obligations["inactive_block"][(law_id, desig)] = {
                "target_law": law_id,
                "desig": desig,
                "chunk": inactive[0]["chunk"],
                "block": inactive[0]["block"],
                "target_blocks": blocks_count,
            }
        else:
            base_obligations["dangling"][(law_id, desig)] = {
                "target_law": law_id,
                "desig": desig,
                "target_blocks": blocks_count,
            }

    def register_post_state(law_id: int, desig: int | None) -> None:
        state = modified_states[law_id]
        involved_laws.add(law_id)
        part_name = f"post_law_{law_id}"
        target_blocks = state.block_count()
        if state.status != "active":
            post_obligations["post_inactive_law"][(law_id,)] = {
                "law_id": law_id,
                "part_name": part_name,
                "target_blocks": target_blocks,
            }
            if desig is not None:
                pos = state.first_block_position(desig)
                if pos is not None:
                    post_obligations["post_inactive_law_block"][(law_id, desig)] = {
                        "law_id": law_id,
                        "part_name": part_name,
                        "desig": desig,
                        "chunk": pos[0],
                        "block": pos[1],
                        "target_blocks": target_blocks,
                    }
            return

        if desig is None:
            return

        active, inactive = state.positions(desig)
        if active:
            post_obligations["post_valid"][(law_id, desig)] = {
                "law_id": law_id,
                "part_name": part_name,
                "desig": desig,
                "chunk": active[0]["chunk"],
                "block": active[0]["block"],
                "target_blocks": target_blocks,
            }
        elif inactive:
            post_obligations["post_inactive_block"][(law_id, desig)] = {
                "law_id": law_id,
                "part_name": part_name,
                "desig": desig,
                "chunk": inactive[0]["chunk"],
                "block": inactive[0]["block"],
                "target_blocks": target_blocks,
            }
        else:
            post_obligations["post_dangling"][(law_id, desig)] = {
                "law_id": law_id,
                "part_name": part_name,
                "desig": desig,
                "target_blocks": target_blocks,
            }

    for action in analysis["actions"]:
        law_id = action["target_law_id"]
        if law_id is not None:
            register_base_state(law_id, action["desig"])
            if (
                action["action"] == "renumber"
                and action["new_desig"] is not None
                and action["new_desig"] != action["desig"]
            ):
                register_base_state(law_id, action["new_desig"])
            if law_id in modified_states:
                register_post_state(law_id, action["desig"])
                if (
                    action["action"] == "renumber"
                    and action["new_desig"] is not None
                    and action["new_desig"] != action["desig"]
                ):
                    register_post_state(law_id, action["new_desig"])

        for citation in action["text_citations"]:
            target_id = citation["target_law_id"]
            if target_id is None:
                continue
            cat = citation["category"]
            if cat not in {"valid", "inactive_law", "inactive_law_block", "inactive_block", "dangling"}:
                continue
            desig = citation["desig"]
            if target_id in modified_states:
                register_post_state(target_id, desig if cat != "inactive_law" else None)
            else:
                register_base_state(target_id, desig if cat != "inactive_law" else None)

    post_chains: dict[int, list[dict[str, Any]]] = {}
    for law_id in sorted(modified_states):
        state = modified_states[law_id]
        involved_laws.add(law_id)
        post_chains[law_id] = list(state.transforms)
        for tf in state.transforms:
            if tf["kind"] == "repeal_law":
                register_post_state(law_id, None)
            elif tf["kind"] == "repeal_precept":
                register_post_state(law_id, tf["desig"])
            elif tf["kind"] == "renumber_precept":
                register_post_state(law_id, tf["desig"])
                register_post_state(law_id, tf["new_desig"])
            elif tf["kind"] == "add_precept":
                register_post_state(law_id, tf["desig"])

    for kind in base_obligations:
        base_obligations[kind] = {
            key: base_obligations[kind][key] for key in sorted(base_obligations[kind])
        }
    for kind in post_obligations:
        post_obligations[kind] = {
            key: post_obligations[kind][key] for key in sorted(post_obligations[kind])
        }

    return {
        "base": base_obligations,
        "post_chains": post_chains,
        "post_obligations": post_obligations,
        "involved_laws": sorted(involved_laws),
    }


def _batch_entries(entries: list[dict[str, Any]], kind: str) -> list[list[dict[str, Any]]]:
    if kind in {"post_inactive_block", "post_dangling"}:
        batches: list[list[dict[str, Any]]] = []
        current: list[dict[str, Any]] = []
        for entry in entries:
            limit = (
                POST_SCAN_BATCH_LARGE
                if entry["target_blocks"] > generate_lean.LARGE_LAW_BLOCKS
                else POST_SCAN_BATCH
            )
            if current:
                current_limit = (
                    POST_SCAN_BATCH_LARGE
                    if any(
                        item["target_blocks"] > generate_lean.LARGE_LAW_BLOCKS
                        for item in current
                    )
                    else POST_SCAN_BATCH
                )
                if len(current) >= current_limit or len(current) >= limit:
                    batches.append(current)
                    current = []
            current.append(entry)
        if current:
            batches.append(current)
        return batches
    return generate_lean._batches(entries, kind)


def build_lean_module(
    obligations_bundle: dict[str, Any], index: CorpusIndex
) -> tuple[str, list[dict[str, Any]], list[str], dict[str, int]]:
    """Genera el codigo Lean 4 autocontenido con teoremas y ``#print axioms``."""
    involved_laws: list[int] = obligations_bundle["involved_laws"]
    missing_shards = [law_id for law_id in involved_laws if law_id not in index.law_to_shard]
    if missing_shards:
        raise RuntimeError(
            f"Faltan shards de índice en gen_summary.json para las normas: {missing_shards[:10]}"
        )

    shards_imported = sorted({index.law_to_shard[law_id] for law_id in involved_laws})
    base = obligations_bundle["base"]
    post_chains: dict[int, list[dict[str, Any]]] = obligations_bundle["post_chains"]
    post_obs: dict[str, dict[tuple[int, ...], dict[str, Any]]] = obligations_bundle["post_obligations"]

    lines: list[str] = ["import EsLaw"]
    for shard in shards_imported:
        lines.append(f"import {shard}")
    lines.extend(
        [
            "",
            "/-!",
            "# LintProyecto",
            "",
            "Modulo efimero generado por tools/lint_proyecto.py para verificar",
            "en el kernel de Lean 4 las obligaciones base y post-reforma.",
            "-/",
            "",
            "namespace LintProyecto",
            "",
            "open EsLaw",
            "",
        ]
    )

    all_transforms = [tf for tfs in post_chains.values() for tf in tfs]
    has_post_repeal_law = any(tf["kind"] == "repeal_law" for tf in all_transforms)
    has_post_repeal_precept = any(tf["kind"] == "repeal_precept" for tf in all_transforms)
    has_post_renumber = any(tf["kind"] == "renumber_precept" for tf in all_transforms)
    has_post_add = any(tf["kind"] == "add_precept" for tf in all_transforms)

    if has_post_repeal_law:
        lines.extend(
            [
                "private def applyRepealLaw (p : LawPartition) : LawPartition :=",
                "  { lawId := p.lawId, status := .repealed, chunks := p.chunks }",
                "",
            ]
        )

    if has_post_repeal_precept:
        lines.extend(
            [
                "private def repealChunk (activeEntry inactiveEntry : BlockEntry) :",
                "    List BlockEntry → List BlockEntry",
                "  | [] => []",
                "  | b :: bs =>",
                "    match Nat.beq b activeEntry with",
                "    | true => inactiveEntry :: repealChunk activeEntry inactiveEntry bs",
                "    | false => b :: repealChunk activeEntry inactiveEntry bs",
                "",
                "private def repealChunks (activeEntry inactiveEntry : BlockEntry) :",
                "    List (List BlockEntry) → List (List BlockEntry)",
                "  | [] => []",
                "  | c :: cs =>",
                "    repealChunk activeEntry inactiveEntry c :: repealChunks activeEntry inactiveEntry cs",
                "",
                "private def applyRepealPrecept (p : LawPartition) (desig : DesigCode) : LawPartition :=",
                "  { lawId := p.lawId, status := p.status,",
                "    chunks := repealChunks (desig * 2) (desig * 2 + 1) p.chunks }",
                "",
            ]
        )

    if has_post_renumber:
        lines.extend(
            [
                "private def renumberChunk (oldActive newActive : BlockEntry) :",
                "    List BlockEntry → List BlockEntry",
                "  | [] => []",
                "  | b :: bs =>",
                "    match Nat.beq b oldActive with",
                "    | true => newActive :: renumberChunk oldActive newActive bs",
                "    | false => b :: renumberChunk oldActive newActive bs",
                "",
                "private def renumberChunks (oldActive newActive : BlockEntry) :",
                "    List (List BlockEntry) → List (List BlockEntry)",
                "  | [] => []",
                "  | c :: cs =>",
                "    renumberChunk oldActive newActive c :: renumberChunks oldActive newActive cs",
                "",
                "private def applyRenumberPrecept (p : LawPartition) (oldDesig newDesig : DesigCode) :",
                "    LawPartition :=",
                "  { lawId := p.lawId, status := p.status,",
                "    chunks := renumberChunks (oldDesig * 2) (newDesig * 2) p.chunks }",
                "",
            ]
        )

    if has_post_add:
        lines.extend(
            [
                "private def appendChunk (entry : BlockEntry) :",
                "    List (List BlockEntry) → List (List BlockEntry)",
                "  | [] => [[entry]]",
                "  | c :: cs => c :: appendChunk entry cs",
                "",
                "private def applyAddPrecept (p : LawPartition) (desig : DesigCode) : LawPartition :=",
                "  { lawId := p.lawId, status := p.status,",
                "    chunks := appendChunk (desig * 2) p.chunks }",
                "",
            ]
        )

    # Construir particiones post-reforma encadenadas por norma modificada
    for law_id in sorted(post_chains):
        transforms = post_chains[law_id]
        if not transforms:
            continue
        for step_idx, tf in enumerate(transforms):
            prev_expr = (
                f"Gen.Index.law_{law_id}"
                if step_idx == 0
                else f"post_law_{law_id}_step{step_idx - 1}"
            )
            step_name = f"post_law_{law_id}_step{step_idx}"
            if tf["kind"] == "repeal_law":
                rhs = f"applyRepealLaw {prev_expr}"
            elif tf["kind"] == "repeal_precept":
                rhs = f"applyRepealPrecept {prev_expr} {tf['desig']}"
            elif tf["kind"] == "renumber_precept":
                rhs = f"applyRenumberPrecept {prev_expr} {tf['desig']} {tf['new_desig']}"
            elif tf["kind"] == "add_precept":
                rhs = f"applyAddPrecept {prev_expr} {tf['desig']}"
            else:
                raise ValueError(f"Transformación post-reforma desconocida: {tf['kind']!r}")
            lines.extend(
                [
                    f"private noncomputable def {step_name} : LawPartition :=",
                    f"  {rhs}",
                    "",
                ]
            )
        lines.extend(
            [
                f"private noncomputable def post_law_{law_id} : LawPartition :=",
                f"  post_law_{law_id}_step{len(transforms) - 1}",
                "",
            ]
        )

    post_inactive_law = list(post_obs["post_inactive_law"].values())
    post_inactive_law_block = list(post_obs["post_inactive_law_block"].values())
    post_inactive_block = list(post_obs["post_inactive_block"].values())
    post_dangling = list(post_obs["post_dangling"].values())
    post_valid = list(post_obs["post_valid"].values())

    theorems: list[dict[str, Any]] = []

    def emit_base_batches(kind: str, entries: list[dict[str, Any]]) -> None:
        if not entries:
            return
        for batch_index, batch in enumerate(_batch_entries(entries, kind)):
            batch_def = f"batch_{kind}_{batch_index}"
            thm_name = f"thm_{kind}_{batch_index}"
            if kind == "valid":
                lines.append(f"private noncomputable def {batch_def} : List ValidWitness :=")
                lines.append("  [")
                lines.extend(generate_lean._witness_line(entry) + "," for entry in batch)
                lines.append("  ]")
                lines.append("")
                lines.append(f"theorem {thm_name} : ∀ w ∈ {batch_def}, ValidRef w.target w.desig :=")
                lines.append(f"  checkValidBatch_sound {batch_def} (by decide +kernel)")
                lines.append("")
            elif kind == "inactive_law":
                lines.append(f"private noncomputable def {batch_def} : List LawPartition :=")
                lines.append("  [")
                lines.extend(f"    Gen.Index.law_{entry['target_law']}," for entry in batch)
                lines.append("  ]")
                lines.append("")
                lines.append(f"theorem {thm_name} : ∀ p ∈ {batch_def}, InactiveLawRef p :=")
                lines.append(f"  checkInactiveLawBatch_sound {batch_def} (by decide +kernel)")
                lines.append("")
            elif kind == "inactive_law_block":
                lines.append(f"private noncomputable def {batch_def} : List InactiveLawBlockWitness :=")
                lines.append("  [")
                lines.extend(generate_lean._witness_line(entry) + "," for entry in batch)
                lines.append("  ]")
                lines.append("")
                lines.append(
                    f"theorem {thm_name} : ∀ w ∈ {batch_def}, InactiveLawBlockRef w.target w.desig :="
                )
                lines.append(f"  checkInactiveLawBlockBatch_sound {batch_def} (by decide +kernel)")
                lines.append("")
            elif kind == "inactive_block":
                lines.append(f"private noncomputable def {batch_def} : List InactiveBlockWitness :=")
                lines.append("  [")
                lines.extend(generate_lean._witness_line(entry) + "," for entry in batch)
                lines.append("  ]")
                lines.append("")
                lines.append(
                    f"theorem {thm_name} : ∀ w ∈ {batch_def}, InactiveBlockRef w.target w.desig :="
                )
                lines.append(f"  checkInactiveBlockBatch_sound {batch_def} (by decide +kernel)")
                lines.append("")
            elif kind == "dangling":
                lines.append(f"private noncomputable def {batch_def} : List DanglingObligation :=")
                lines.append("  [")
                lines.extend(generate_lean._dangling_line(entry) + "," for entry in batch)
                lines.append("  ]")
                lines.append("")
                lines.append(f"theorem {thm_name} : ∀ o ∈ {batch_def}, DanglingRef o.target o.desig :=")
                lines.append(f"  checkDanglingBatch_sound {batch_def} (by decide +kernel)")
                lines.append("")
            theorems.append(
                {
                    "name": f"LintProyecto.{thm_name}",
                    "kind": kind,
                    "count": len(batch),
                }
            )

    for kind in ("valid", "inactive_law", "inactive_law_block", "inactive_block", "dangling"):
        emit_base_batches(kind, list(base[kind].values()))

    # Emision de lotes post-reforma
    if post_inactive_law:
        for batch_index, batch in enumerate(_batch_entries(post_inactive_law, "inactive_law")):
            batch_def = f"batch_post_inactive_law_{batch_index}"
            thm_name = f"thm_post_inactive_law_{batch_index}"
            lines.append(f"private noncomputable def {batch_def} : List LawPartition :=")
            lines.append("  [")
            lines.extend(f"    {entry['part_name']}," for entry in batch)
            lines.append("  ]")
            lines.append("")
            lines.append(f"theorem {thm_name} : ∀ p ∈ {batch_def}, InactiveLawRef p :=")
            lines.append(f"  checkInactiveLawBatch_sound {batch_def} (by decide +kernel)")
            lines.append("")
            theorems.append(
                {
                    "name": f"LintProyecto.{thm_name}",
                    "kind": "post_inactive_law",
                    "count": len(batch),
                }
            )

    if post_inactive_law_block:
        for batch_index, batch in enumerate(
            _batch_entries(post_inactive_law_block, "inactive_law_block")
        ):
            batch_def = f"batch_post_inactive_law_block_{batch_index}"
            thm_name = f"thm_post_inactive_law_block_{batch_index}"
            lines.append(f"private noncomputable def {batch_def} : List InactiveLawBlockWitness :=")
            lines.append("  [")
            lines.extend(
                f"    {{ target := {entry['part_name']}, desig := {entry['desig']}, "
                f"chunkIdx := {entry['chunk']}, blockIdx := {entry['block']} }},"
                for entry in batch
            )
            lines.append("  ]")
            lines.append("")
            lines.append(
                f"theorem {thm_name} : ∀ w ∈ {batch_def}, InactiveLawBlockRef w.target w.desig :="
            )
            lines.append(f"  checkInactiveLawBlockBatch_sound {batch_def} (by decide +kernel)")
            lines.append("")
            theorems.append(
                {
                    "name": f"LintProyecto.{thm_name}",
                    "kind": "post_inactive_law_block",
                    "count": len(batch),
                }
            )

    if post_inactive_block:
        for batch_index, batch in enumerate(_batch_entries(post_inactive_block, "post_inactive_block")):
            batch_def = f"batch_post_inactive_block_{batch_index}"
            thm_name = f"thm_post_inactive_block_{batch_index}"
            lines.append(f"private noncomputable def {batch_def} : List InactiveBlockWitness :=")
            lines.append("  [")
            lines.extend(
                f"    {{ target := {entry['part_name']}, desig := {entry['desig']}, "
                f"chunkIdx := {entry['chunk']}, blockIdx := {entry['block']} }},"
                for entry in batch
            )
            lines.append("  ]")
            lines.append("")
            lines.append(
                f"theorem {thm_name} : ∀ w ∈ {batch_def}, InactiveBlockRef w.target w.desig :="
            )
            lines.append(f"  checkInactiveBlockBatch_sound {batch_def} (by decide +kernel)")
            lines.append("")
            theorems.append(
                {
                    "name": f"LintProyecto.{thm_name}",
                    "kind": "post_inactive_block",
                    "count": len(batch),
                }
            )

    if post_dangling:
        for batch_index, batch in enumerate(_batch_entries(post_dangling, "post_dangling")):
            batch_def = f"batch_post_dangling_{batch_index}"
            thm_name = f"thm_post_dangling_{batch_index}"
            lines.append(f"private noncomputable def {batch_def} : List DanglingObligation :=")
            lines.append("  [")
            lines.extend(
                f"    {{ target := {entry['part_name']}, desig := {entry['desig']} }},"
                for entry in batch
            )
            lines.append("  ]")
            lines.append("")
            lines.append(
                f"theorem {thm_name} : ∀ o ∈ {batch_def}, DanglingRef o.target o.desig :="
            )
            lines.append(f"  checkDanglingBatch_sound {batch_def} (by decide +kernel)")
            lines.append("")
            theorems.append(
                {
                    "name": f"LintProyecto.{thm_name}",
                    "kind": "post_dangling",
                    "count": len(batch),
                }
            )

    if post_valid:
        for batch_index, batch in enumerate(_batch_entries(post_valid, "valid")):
            batch_def = f"batch_post_valid_{batch_index}"
            thm_name = f"thm_post_valid_{batch_index}"
            lines.append(f"private noncomputable def {batch_def} : List ValidWitness :=")
            lines.append("  [")
            lines.extend(
                f"    {{ target := {entry['part_name']}, desig := {entry['desig']}, "
                f"chunkIdx := {entry['chunk']}, blockIdx := {entry['block']} }},"
                for entry in batch
            )
            lines.append("  ]")
            lines.append("")
            lines.append(f"theorem {thm_name} : ∀ w ∈ {batch_def}, ValidRef w.target w.desig :=")
            lines.append(f"  checkValidBatch_sound {batch_def} (by decide +kernel)")
            lines.append("")
            theorems.append(
                {
                    "name": f"LintProyecto.{thm_name}",
                    "kind": "post_valid",
                    "count": len(batch),
                }
            )

    lines.append("end LintProyecto")
    lines.append("")
    for theorem in theorems:
        lines.append(f"#print axioms {theorem['name']}")
    lines.append("")

    obligations_by_kind = {
        "valid": len(base["valid"]),
        "inactive_law": len(base["inactive_law"]),
        "inactive_law_block": len(base["inactive_law_block"]),
        "inactive_block": len(base["inactive_block"]),
        "dangling": len(base["dangling"]),
        "post_inactive_law": len(post_inactive_law),
        "post_inactive_law_block": len(post_inactive_law_block),
        "post_inactive_block": len(post_inactive_block),
        "post_dangling": len(post_dangling),
        "post_valid": len(post_valid),
    }

    return "\n".join(lines), theorems, shards_imported, obligations_by_kind


def check_source_shortcuts(source: str) -> list[str]:
    """Verifica ausencia de atajos prohibidos en codigo Lean generado."""
    code = verify_build.strip_lean_comments(source)
    errors: list[str] = []
    for match in verify_build.SHORTCUT_PATTERN.finditer(code):
        line = code.count("\n", 0, match.start()) + 1
        errors.append(f"atajo prohibido en línea {line}: {match.group(0)!r}")
    return errors


def parse_axioms_output(
    output: str, theorem_names: list[str]
) -> tuple[list[str], list[str]]:
    """Valida la salida de ``#print axioms`` contra los axiomas permitidos."""
    errors: list[str] = []
    observed_axioms: set[str] = set()
    for marker in verify_build.FORBIDDEN_AXIOM_MARKERS:
        if marker in output:
            errors.append(f"axioma prohibido detectado en la salida: {marker}")

    lines = output.splitlines()
    for name in theorem_names:
        matching = [line for line in lines if f"'{name}'" in line]
        if not matching:
            errors.append(f"sin salida de #print axioms para {name}")
            continue
        for line in matching:
            if "does not depend on any axioms" in line:
                continue
            match = re.search(r"depends on axioms:\s*\[(.*?)\]", line)
            if not match:
                errors.append(f"salida de #print axioms no reconocida para {name}: {line.strip()}")
                continue
            axioms = {item.strip() for item in match.group(1).split(",") if item.strip()}
            observed_axioms.update(axioms)
            unexpected = axioms - verify_build.ALLOWED_AXIOMS
            if unexpected:
                errors.append(f"{name} depende de axiomas no permitidos: {sorted(unexpected)}")

    return errors, sorted(observed_axioms)


def verify_with_lean(
    analysis: dict[str, Any],
    index: CorpusIndex,
    *,
    root: str,
    keep_lean: str | None = None,
) -> dict[str, Any]:
    """Genera y ejecuta la verificacion en el kernel de Lean 4."""
    obligations_bundle = collect_lean_obligations(analysis, index)
    try:
        source, theorems, shards_imported, obligations_by_kind = build_lean_module(
            obligations_bundle, index
        )
    except RuntimeError as exc:
        return {
            "enabled": True,
            "status": "failed",
            "ok": False,
            "shards_imported": [],
            "shards_imported_count": 0,
            "obligations_by_kind": {},
            "obligations_verified": 0,
            "theorems_verified": 0,
            "theorems": [],
            "elapsed_seconds": 0.0,
            "shortcuts_ok": True,
            "shortcut_errors": [],
            "axioms_ok": False,
            "axioms_used": [],
            "axiom_errors": [],
            "keep_lean_path": os.path.abspath(keep_lean) if keep_lean else None,
            "errors": [str(exc)],
        }

    obligations_total = sum(obligations_by_kind.values())
    keep_path = os.path.abspath(keep_lean) if keep_lean else None

    if not theorems:
        if keep_path:
            try:
                directory = os.path.dirname(keep_path)
                if directory:
                    os.makedirs(directory, exist_ok=True)
                with open(keep_path, "w", encoding="utf-8", newline="\n") as handle:
                    handle.write(source)
            except OSError as exc:
                return {
                    "enabled": True,
                    "status": "failed",
                    "ok": False,
                    "shards_imported": shards_imported,
                    "shards_imported_count": len(shards_imported),
                    "obligations_by_kind": obligations_by_kind,
                    "obligations_verified": 0,
                    "theorems_verified": 0,
                    "theorems": [],
                    "elapsed_seconds": 0.0,
                    "shortcuts_ok": True,
                    "shortcut_errors": [],
                    "axioms_ok": True,
                    "axioms_used": [],
                    "axiom_errors": [],
                    "keep_lean_path": keep_path,
                    "errors": [f"No se pudo escribir el archivo Lean en {keep_path}: {exc}"],
                }
        return {
            "enabled": True,
            "status": "skipped_no_obligations",
            "ok": True,
            "shards_imported": shards_imported,
            "shards_imported_count": len(shards_imported),
            "obligations_by_kind": obligations_by_kind,
            "obligations_verified": 0,
            "theorems_verified": 0,
            "theorems": [],
            "elapsed_seconds": 0.0,
            "shortcuts_ok": True,
            "shortcut_errors": [],
            "axioms_ok": True,
            "axioms_used": [],
            "axiom_errors": [],
            "keep_lean_path": keep_path,
            "errors": [],
        }

    shortcut_errors = check_source_shortcuts(source)
    if shortcut_errors:
        return {
            "enabled": True,
            "status": "failed",
            "ok": False,
            "shards_imported": shards_imported,
            "shards_imported_count": len(shards_imported),
            "obligations_by_kind": obligations_by_kind,
            "obligations_verified": 0,
            "theorems_verified": 0,
            "theorems": theorems,
            "elapsed_seconds": 0.0,
            "shortcuts_ok": False,
            "shortcut_errors": shortcut_errors,
            "axioms_ok": False,
            "axioms_used": [],
            "axiom_errors": [],
            "keep_lean_path": keep_path,
            "errors": ["Se detectaron atajos prohibidos en el módulo Lean generado."],
        }

    if keep_path:
        try:
            directory = os.path.dirname(keep_path)
            if directory:
                os.makedirs(directory, exist_ok=True)
            with open(keep_path, "w", encoding="utf-8", newline="\n") as handle:
                handle.write(source)
        except OSError as exc:
            return {
                "enabled": True,
                "status": "failed",
                "ok": False,
                "shards_imported": shards_imported,
                "shards_imported_count": len(shards_imported),
                "obligations_by_kind": obligations_by_kind,
                "obligations_verified": 0,
                "theorems_verified": 0,
                "theorems": theorems,
                "elapsed_seconds": 0.0,
                "shortcuts_ok": True,
                "shortcut_errors": [],
                "axioms_ok": False,
                "axioms_used": [],
                "axiom_errors": [],
                "keep_lean_path": keep_path,
                "errors": [f"No se pudo escribir el archivo Lean en {keep_path}: {exc}"],
            }

    lake_exe = verify_build.lake_executable()
    cmd = [lake_exe, "env", "lean", keep_path] if keep_path else [lake_exe, "env", "lean", "--stdin"]
    started = time.perf_counter()
    try:
        proc = subprocess.run(
            cmd,
            cwd=root,
            env=verify_build.lean_environment(),
            input=None if keep_path else source,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=LEAN_TIMEOUT_SECONDS,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        elapsed = time.perf_counter() - started
        return {
            "enabled": True,
            "status": "failed",
            "ok": False,
            "shards_imported": shards_imported,
            "shards_imported_count": len(shards_imported),
            "obligations_by_kind": obligations_by_kind,
            "obligations_verified": 0,
            "theorems_verified": 0,
            "theorems": theorems,
            "elapsed_seconds": round(elapsed, 3),
            "shortcuts_ok": True,
            "shortcut_errors": [],
            "axioms_ok": False,
            "axioms_used": [],
            "axiom_errors": [],
            "keep_lean_path": keep_path,
            "errors": [f"No se pudo ejecutar Lean ({' '.join(cmd)}): {exc}"],
        }
    elapsed = time.perf_counter() - started
    output = (proc.stdout or "") + (proc.stderr or "")

    errors: list[str] = []
    if proc.returncode != 0:
        errors.append(f"Lean devolvió el código de salida {proc.returncode}.")
        snippet = "\n".join(output.splitlines()[:25]).strip()
        if snippet:
            errors.append(snippet)

    theorem_names = [item["name"] for item in theorems]
    axiom_errors, axioms_used = parse_axioms_output(output, theorem_names)
    errors.extend(axiom_errors)

    ok = proc.returncode == 0 and not axiom_errors
    return {
        "enabled": True,
        "status": "ok" if ok else "failed",
        "ok": ok,
        "shards_imported": shards_imported,
        "shards_imported_count": len(shards_imported),
        "obligations_by_kind": obligations_by_kind,
        "obligations_verified": obligations_total if ok else 0,
        "theorems_verified": len(theorems) if ok else 0,
        "theorems": theorems,
        "elapsed_seconds": round(elapsed, 3),
        "shortcuts_ok": True,
        "shortcut_errors": [],
        "axioms_ok": not axiom_errors,
        "axioms_used": axioms_used,
        "axiom_errors": axiom_errors,
        "keep_lean_path": keep_path,
        "errors": errors,
    }


def _skipped_lean_result() -> dict[str, Any]:
    return {
        "enabled": False,
        "status": "skipped",
        "ok": True,
        "shards_imported": [],
        "shards_imported_count": 0,
        "obligations_by_kind": {},
        "obligations_verified": 0,
        "theorems_verified": 0,
        "theorems": [],
        "elapsed_seconds": 0.0,
        "shortcuts_ok": True,
        "shortcut_errors": [],
        "axioms_ok": True,
        "axioms_used": [],
        "axiom_errors": [],
        "keep_lean_path": None,
        "errors": [],
    }


def format_text_report(report: dict[str, Any], *, max_impact: int = 20) -> str:
    """Formatea el informe en castellano para salida estandar del CLI."""
    lines: list[str] = []
    lines.append("=" * 72)
    lines.append(f"LINTER LEGISLATIVO: {report['title']}")
    if report.get("description"):
        lines.append(f"Descripción: {report['description']}")
    if report.get("fecha_corte"):
        lines.append(f"Fecha de corte del corpus: {report['fecha_corte']}")
    lines.append("=" * 72)

    actions = report["actions"]
    total_actions = len(actions)
    for action in actions:
        idx = action["index"] + 1
        verb_es = ACTION_LABELS_ES.get(action["action"], action["action"])
        lines.append("")
        lines.append(f"Acción {idx}/{total_actions}: {verb_es} ({action['action']})")
        status_es = STATUS_LABELS_ES.get(action["target_status"], action["target_status"])
        if action["target_titulo"]:
            lines.append(
                f"  Norma destino: {action['target_boe_id']} — {action['target_titulo']} ({status_es})"
            )
            lines.append(f"  Enlace BOE:    {action['target_boe_url']}")
        else:
            lines.append(f"  Norma destino: {action['target_boe_id']} (no encontrada en el corpus)")

        if action["scope"] == "law":
            lines.append("  Ámbito:        norma completa")
        else:
            lines.append(
                f"  Precepto:      {action['desig_label']} (DesigCode={action['desig']})"
            )
        if action["action"] == "renumber" and action["new_desig"] is not None:
            lines.append(
                f"  Nueva desig.:  {action['new_desig_label']} (DesigCode={action['new_desig']})"
            )

        if action["issues"]:
            lines.append("  Diagnóstico de la acción:")
            for issue in action["issues"]:
                tag = "ERROR" if issue["severity"] == "error" else "AVISO"
                lines.append(f"    [{tag}] ({issue['code']}) {issue['message']}")
        else:
            lines.append("  Diagnóstico de la acción: [OK] destino válido en el corpus.")

        impact = action.get("reverse_impact")
        if impact is not None:
            total_refs = impact["total_affected_refs"]
            ext_refs = impact["external_refs_count"]
            ext_laws = impact["external_laws_count"]
            self_refs = impact["self_refs_count"]
            la_total = impact["layer_a_total_affected"]
            if total_refs == 0 and la_total == 0:
                lines.append(
                    "  Impacto inverso: [OK] 0 referencias vigentes afectadas en el corpus."
                )
            else:
                lines.append(
                    f"  Impacto inverso: [ALERTA] {total_refs} citas vigentes de Capa B quedarían rotas "
                    f"({ext_refs} externas en {ext_laws} normas + {self_refs} autorreferencias)."
                )
                if action["scope"] == "law":
                    lines.append(
                        f"                   Relaciones vigentes de Capa A hacia esta norma: {la_total} "
                        f"({impact['layer_a_external_refs_count']} externas en "
                        f"{impact['layer_a_external_laws_count']} normas + "
                        f"{impact['layer_a_self_refs_count']} propias)."
                    )
                shown = impact["refs"][:max_impact] if max_impact > 0 else []
                for ref in shown:
                    origin_tag = "propia" if ref["is_self_reference"] else "externa"
                    block_info = ref["source_block_titulo"] or ref["source_block_id"] or "bloque"
                    extra_target = (
                        f" -> {ref['target_desig_label']}"
                        if action["scope"] == "law" and ref.get("target_desig_label")
                        else ""
                    )
                    other_actions = [
                        f"#{act + 1}"
                        for act in ref.get("affected_by_actions", [])
                        if act != action["index"]
                    ]
                    shared_note = (
                        f" [también afectada por acción {', '.join(other_actions)}]"
                        if other_actions
                        else ""
                    )
                    lines.append(
                        f"    - [{origin_tag}] {ref['source_boe_id']} ({block_info}){extra_target}: "
                        f"«{ref['citation_text']}»{shared_note}"
                    )
                    lines.append(f"      {ref['boe_url']}")
                remaining = total_refs - len(shown)
                if remaining > 0:
                    lines.append(
                        f"    ... y {remaining} referencias de Capa B más "
                        "(use --max-impact N o --json para ver todas)."
                    )
                if action["scope"] == "law" and la_total > 0:
                    shown_a = impact["layer_a_refs"][:max_impact] if max_impact > 0 else []
                    for rel in shown_a:
                        origin_tag = "propia" if rel["is_self_reference"] else "externa"
                        rel_label = rel["relation"] or rel["relation_code"] or "relación"
                        lines.append(
                            f"    - [Capa A / {origin_tag}] {rel['source_boe_id']} ({rel_label}): "
                            f"«{rel['citation_text']}»"
                        )
                        lines.append(f"      {rel['boe_url']}")
                    remaining_a = la_total - len(shown_a)
                    if remaining_a > 0:
                        lines.append(f"    ... y {remaining_a} relaciones de Capa A más.")

        if action["has_text"]:
            cits = action["text_citations"]
            lines.append(f"  Citas en texto propuesto: {len(cits)} extraídas.")
            for cit in cits:
                if cit["severity"] == "error":
                    tag = "ERROR"
                elif cit["severity"] == "warning":
                    tag = "AVISO"
                else:
                    tag = "OK"
                target_desc = (
                    f"{cit['target_boe_id']} — {cit['desig_label']}"
                    if cit["target_boe_id"] and cit["desig_label"]
                    else (cit["target_boe_id"] or "sin destino estatal único")
                )
                extra = ""
                if cit["resolved_via_proposal"]:
                    extra = " [resuelta mediante precepto añadido o renumerado en esta propuesta]"
                elif cit["affected_by_proposal_removal"]:
                    reason = cit.get("invalidated_by_action_reason") or "suprimido o renumerado en esta propuesta"
                    extra = f" [invalidada por esta propuesta: {reason}]"
                lines.append(
                    f"    [{tag}] ({cit['category']}) «{cit['text']}» -> {target_desc}{extra}"
                )
                if cit["target_boe_url"]:
                    lines.append(f"      {cit['target_boe_url']}")

    lean = report["lean_verification"]
    lines.append("")
    lines.append("-" * 72)
    if lean["status"] == "skipped":
        lines.append("Verificación kernel Lean 4: OMITIDA (--skip-lean)")
    elif lean["status"] == "skipped_no_obligations":
        lines.append("Verificación kernel Lean 4: OMITIDA (sin obligaciones sobre el corpus)")
    else:
        status_str = "OK" if lean["ok"] else "FALLO"
        lines.append(f"Verificación kernel Lean 4: {status_str} ({lean['elapsed_seconds']:.2f} s)")
        lines.append(
            f"  Shards de índice importados: {lean['shards_imported_count']}"
            + (
                f" ({', '.join(lean['shards_imported'][:6])}"
                + (f", ... +{lean['shards_imported_count'] - 6}" if lean["shards_imported_count"] > 6 else "")
                + ")"
                if lean["shards_imported"]
                else ""
            )
        )
        lines.append(
            f"  Obligaciones verificadas:    {lean['obligations_verified']} "
            f"en {lean['theorems_verified']} teoremas"
        )
        by_kind = lean.get("obligations_by_kind", {})
        non_zero = [f"{k}={v}" for k, v in by_kind.items() if v > 0]
        if non_zero:
            lines.append(f"  Desglose obligaciones:       {', '.join(non_zero)}")
        lines.append(
            f"  Anti-atajos:                 {'OK' if lean['shortcuts_ok'] else 'FALLO'}"
        )
        axioms_list = ", ".join(lean["axioms_used"]) if lean["axioms_used"] else "ninguno"
        lines.append(
            f"  #print axioms:               {'OK' if lean['axioms_ok'] else 'FALLO'} ({axioms_list})"
        )
        if lean.get("keep_lean_path"):
            lines.append(f"  Módulo Lean guardado en:     {lean['keep_lean_path']}")
        for err in lean.get("errors", []):
            lines.append(f"  ERROR LEAN: {err}")

    summary = report["summary"]
    lines.append("-" * 72)
    if report["exit_code"] == 0:
        lines.append(
            "RESULTADO: OK — sin defectos estructurales ni impacto inverso roto "
            f"({summary['actions_total']} acciones, {summary['text_citations_total']} citas en texto)."
        )
    elif report["exit_code"] == 1:
        lines.append(
            "RESULTADO: DEFECTOS O IMPACTO DETECTADOS — "
            f"{summary['action_errors_total']} errores de acción, "
            f"{summary['reverse_impact_refs_total']} referencias Capa B rotas "
            f"(+{summary['reverse_impact_layer_a_total']} relaciones Capa A), "
            f"{summary['text_citation_errors_total']} citas nuevas rotas/inactivas."
        )
    else:
        lines.append("RESULTADO: FALLO TÉCNICO — la verificación no pudo completarse.")
    lines.append("=" * 72)
    return "\n".join(lines)


def lint_proposal(
    proposal: dict[str, Any],
    index: CorpusIndex,
    *,
    root: str,
    skip_lean: bool = False,
    keep_lean: str | None = None,
) -> dict[str, Any]:
    """Ejecuta el flujo completo (analisis + verificacion Lean opcional) y devuelve el informe."""
    analysis = analyze_proposal(proposal, index)
    if skip_lean:
        lean_result = _skipped_lean_result()
    else:
        lean_result = verify_with_lean(analysis, index, root=root, keep_lean=keep_lean)

    report = {key: value for key, value in analysis.items() if not key.startswith("_")}
    report["lean_verification"] = lean_result
    if not lean_result["ok"]:
        report["exit_code"] = 2
        report["status"] = "error"
    return report


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Analiza una propuesta legislativa JSON frente al corpus del BOE y verifica "
            "las obligaciones estructurales en el kernel de Lean 4."
        )
    )
    parser.add_argument(
        "proposal_pos",
        nargs="?",
        default=None,
        help="Ruta al archivo JSON de la propuesta legislativa.",
    )
    parser.add_argument(
        "--proposal",
        default=None,
        help="Ruta al archivo JSON de la propuesta legislativa (alternativa al argumento posicional).",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        dest="as_json",
        help="Emite el informe estructurado en JSON por salida estándar.",
    )
    parser.add_argument(
        "--parsed",
        default=os.path.join("src-data", "parsed_corpus.json"),
        help="Ruta a parsed_corpus.json (por defecto: src-data/parsed_corpus.json).",
    )
    parser.add_argument(
        "--summary",
        default=os.path.join("src-data", "gen_summary.json"),
        help="Ruta a gen_summary.json (por defecto: src-data/gen_summary.json).",
    )
    parser.add_argument(
        "--root",
        default=None,
        help="Directorio raíz del proyecto Lean (por defecto: directorio actual).",
    )
    parser.add_argument(
        "--skip-lean",
        action="store_true",
        help="Ejecuta el análisis estructural sin invocar al kernel de Lean 4.",
    )
    parser.add_argument(
        "--keep-lean",
        default=None,
        help="Guarda el módulo Lean generado en la ruta indicada y lo verifica desde disco.",
    )
    parser.add_argument(
        "--max-impact",
        type=int,
        default=20,
        help="Número máximo de referencias afectadas mostradas por acción en la salida CLI (por defecto: 20).",
    )
    return parser.parse_args(argv)


def _emit_cli_error(message: str, *, as_json: bool) -> int:
    if as_json:
        payload = {"status": "error", "exit_code": 2, "error": message}
        print(json.dumps(payload, ensure_ascii=False, indent=2), flush=True)
    else:
        print(f"ERROR: {message}", file=sys.stderr, flush=True)
    return 2


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)

    if args.proposal_pos and args.proposal:
        return _emit_cli_error(
            "Indique la ruta de la propuesta una sola vez (argumento posicional o --proposal, no ambos).",
            as_json=args.as_json,
        )
    proposal_path = args.proposal or args.proposal_pos
    if not proposal_path:
        return _emit_cli_error(
            "Debe indicar el archivo JSON de propuesta (posicional o --proposal <ruta.json>).",
            as_json=args.as_json,
        )
    if args.max_impact < 0:
        return _emit_cli_error(
            "--max-impact debe ser un entero mayor o igual que 0.",
            as_json=args.as_json,
        )

    proposal_abs = os.path.abspath(proposal_path)
    if not os.path.isfile(proposal_abs):
        return _emit_cli_error(
            f"No existe el archivo de propuesta: {proposal_abs}",
            as_json=args.as_json,
        )

    try:
        with open(proposal_abs, "r", encoding="utf-8-sig") as handle:
            raw_proposal = json.load(handle)
        validate_proposal(raw_proposal)
    except (OSError, json.JSONDecodeError) as exc:
        return _emit_cli_error(
            f"No se pudo leer o parsear el JSON de propuesta ({proposal_abs}): {exc}",
            as_json=args.as_json,
        )
    except ProposalError as exc:
        return _emit_cli_error(str(exc), as_json=args.as_json)

    root = os.path.abspath(args.root or os.getcwd())
    parsed_abs = os.path.abspath(args.parsed)
    summary_abs = os.path.abspath(args.summary)

    if not os.path.isfile(parsed_abs):
        return _emit_cli_error(
            f"No existe el corpus parseado: {parsed_abs}",
            as_json=args.as_json,
        )
    if not args.skip_lean and not os.path.isfile(summary_abs):
        return _emit_cli_error(
            f"No existe el resumen de shards Lean: {summary_abs}",
            as_json=args.as_json,
        )

    try:
        with open(parsed_abs, "r", encoding="utf-8") as handle:
            corpus = json.load(handle)
        summary = None
        if os.path.isfile(summary_abs):
            with open(summary_abs, "r", encoding="utf-8") as handle:
                summary = json.load(handle)
    except (OSError, json.JSONDecodeError) as exc:
        return _emit_cli_error(
            f"Error al cargar los datos del corpus: {exc}",
            as_json=args.as_json,
        )

    index = CorpusIndex(corpus, summary)
    report = lint_proposal(
        raw_proposal,
        index,
        root=root,
        skip_lean=args.skip_lean,
        keep_lean=args.keep_lean,
    )

    if args.as_json:
        print(json.dumps(report, ensure_ascii=False, indent=2), flush=True)
    else:
        print(format_text_report(report, max_impact=args.max_impact), flush=True)

    return int(report["exit_code"])


if __name__ == "__main__":
    sys.exit(main())
