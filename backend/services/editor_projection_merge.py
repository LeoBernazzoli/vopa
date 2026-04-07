"""Deterministic editor projection + overlay merge helpers."""

from __future__ import annotations

from copy import deepcopy
import hashlib
from typing import Any

from backend.models.material import MaterialModule
from backend.services.document_converter import (
    document_json_to_html,
    document_json_to_markdown,
)

DOCUMENT_OVERLAY_OPS = frozenset(
    {
        "replace_document",
        "replace_block",
        "update_block",
        "insert_after",
        "append_block",
        "remove_block",
    }
)
NOTES_OVERLAY_OPS = frozenset({"replace_notes_md", "append_notes_md"})
SPEAKER_NOTES_OVERLAY_OPS = frozenset({"replace_speaker_notes", "append_speaker_notes"})
SUPPORTED_OVERLAY_OPS = DOCUMENT_OVERLAY_OPS | NOTES_OVERLAY_OPS | SPEAKER_NOTES_OVERLAY_OPS


def stabilize_document_json_ids(document: dict[str, Any], *, namespace: str) -> dict[str, Any]:
    """Assign deterministic block ids to a base projection document."""
    normalized = deepcopy(document or {"version": 1, "blocks": []})
    blocks: list[dict[str, Any]] = []
    for index, block in enumerate(normalized.get("blocks", []) or []):
        block_copy = dict(block)
        block_copy["id"] = _stable_block_id(namespace, index, block_copy)
        blocks.append(block_copy)
    normalized["version"] = 1
    normalized["blocks"] = blocks
    return normalized


def apply_overlay_ops(
    base_document: dict[str, Any] | None,
    overlay_ops: list[dict[str, Any]] | None,
) -> dict[str, Any]:
    return apply_document_overlay_ops(base_document, overlay_ops)


def apply_document_overlay_ops(
    base_document: dict[str, Any] | None,
    overlay_ops: list[dict[str, Any]] | None,
) -> dict[str, Any]:
    """Apply presentation overlay ops over a base projection document."""
    working = deepcopy(base_document or {"version": 1, "blocks": []})
    working["version"] = 1
    working["blocks"] = list(working.get("blocks") or [])

    for raw_op in overlay_ops or []:
        op = dict(raw_op or {})
        op_name = str(op.get("op") or "").strip()
        if not op_name:
            raise ValueError("Overlay operation is missing 'op'")
        if op_name in NOTES_OVERLAY_OPS or op_name in SPEAKER_NOTES_OVERLAY_OPS:
            continue

        if op_name == "replace_document":
            working = _normalize_document(op.get("document_json"))
            continue

        if op_name == "replace_block":
            index = _find_block_index(working, op.get("block_id"))
            replacement = _normalize_block(op.get("block"))
            if not replacement.get("id"):
                replacement["id"] = str(op.get("block_id") or "")
            working["blocks"][index] = replacement
            continue

        if op_name == "update_block":
            index = _find_block_index(working, op.get("block_id"))
            patch = dict(op.get("patch") or {})
            current = dict(working["blocks"][index])
            current.update(patch)
            current["id"] = current.get("id") or str(op.get("block_id") or "")
            working["blocks"][index] = _normalize_block(current)
            continue

        if op_name == "insert_after":
            block = _normalize_block(op.get("block"))
            after_block_id = op.get("after_block_id")
            if after_block_id in (None, "", "start"):
                working["blocks"].insert(0, block)
            else:
                index = _find_block_index(working, after_block_id)
                working["blocks"].insert(index + 1, block)
            continue

        if op_name == "append_block":
            working["blocks"].append(_normalize_block(op.get("block")))
            continue

        if op_name == "remove_block":
            index = _find_block_index(working, op.get("block_id"))
            working["blocks"].pop(index)
            continue

        raise ValueError(f"Unsupported overlay operation: {op_name}")

    return _normalize_document(working)


def apply_notes_overlay_ops(
    base_notes_md: str | None,
    overlay_ops: list[dict[str, Any]] | None,
) -> str | None:
    return _apply_text_overlay_ops(
        base_text=base_notes_md,
        overlay_ops=overlay_ops,
        replace_op="replace_notes_md",
        append_op="append_notes_md",
        field_name="notes_md",
    )


def apply_speaker_notes_overlay_ops(
    base_speaker_notes_md: str | None,
    overlay_ops: list[dict[str, Any]] | None,
) -> str | None:
    return _apply_text_overlay_ops(
        base_text=base_speaker_notes_md,
        overlay_ops=overlay_ops,
        replace_op="replace_speaker_notes",
        append_op="append_speaker_notes",
        field_name="speaker_notes_md",
    )


def overlay_ops_require_projection_render(overlay_ops: list[dict[str, Any]] | None) -> bool:
    return any(
        str((op or {}).get("op") or "").strip() in DOCUMENT_OVERLAY_OPS
        for op in (overlay_ops or [])
    )


def resolve_module_projection(module: MaterialModule) -> dict[str, Any]:
    """Return base + overlay + resolved views for a module row."""
    base = _normalize_document(module.base_content_json or module.content_json)
    base_notes_md = module.base_notes_md if module.base_notes_md is not None else module.notes_md
    base_speaker_notes_md = (
        module.base_speaker_notes_md
        if module.base_speaker_notes_md is not None
        else module.speaker_notes_md
    )
    overlay_ops = list(module.overlay_ops_json or [])
    resolved = apply_document_overlay_ops(base, overlay_ops)
    resolved_notes_md = apply_notes_overlay_ops(base_notes_md, overlay_ops)
    resolved_speaker_notes_md = apply_speaker_notes_overlay_ops(base_speaker_notes_md, overlay_ops)
    return {
        "module_id": str(module.id),
        "material_id": str(module.material_id),
        "canonical_module_id": module.canonical_module_id,
        "title": module.title,
        "base_content_json": base,
        "base_notes_md": base_notes_md,
        "base_speaker_notes_md": base_speaker_notes_md,
        "overlay_ops_json": overlay_ops,
        "resolved_content_json": resolved,
        "resolved_content_html": document_json_to_html(resolved),
        "resolved_content_md": document_json_to_markdown(resolved),
        "resolved_notes_md": resolved_notes_md,
        "resolved_speaker_notes_md": resolved_speaker_notes_md,
        "projection_version": module.projection_version,
        "has_overlays": bool(overlay_ops),
        "is_manually_edited": bool(module.is_manually_edited),
    }


def resolve_section_projection(module: MaterialModule, locator: str) -> dict[str, Any]:
    """Resolve a single block/section from the module projection by locator."""
    projection = resolve_module_projection(module)
    block, index = _get_block_for_locator(projection["resolved_content_json"], locator)
    return {
        "module_id": projection["module_id"],
        "material_id": projection["material_id"],
        "canonical_module_id": projection["canonical_module_id"],
        "locator": locator,
        "block_index": index,
        "block": block,
    }


def _get_block_for_locator(document: dict[str, Any], locator: str) -> tuple[dict[str, Any], int]:
    blocks = list(document.get("blocks") or [])
    if locator.startswith("block:"):
        block_id = locator.split(":", 1)[1]
        for index, block in enumerate(blocks):
            if block.get("id") == block_id:
                return block, index
        raise ValueError(f"Block not found for locator '{locator}'")

    if locator.startswith("index:"):
        index = int(locator.split(":", 1)[1])
        if index < 0 or index >= len(blocks):
            raise ValueError(f"Block index {index} out of range")
        return blocks[index], index

    raise ValueError("Locator must use 'block:<id>' or 'index:<n>'")


def _normalize_document(document: Any) -> dict[str, Any]:
    doc = deepcopy(document or {"version": 1, "blocks": []})
    doc["version"] = 1
    doc["blocks"] = [_normalize_block(block) for block in (doc.get("blocks") or [])]
    return doc


def _normalize_block(block: Any) -> dict[str, Any]:
    if not isinstance(block, dict):
        raise ValueError("Overlay block payload must be an object")
    normalized = deepcopy(block)
    block_type = str(normalized.get("type") or "").strip()
    if not block_type:
        raise ValueError("Overlay block payload must include 'type'")
    normalized["type"] = block_type
    normalized.setdefault("id", hashlib.sha1(repr(normalized).encode("utf-8")).hexdigest()[:12])
    return normalized


def _apply_text_overlay_ops(
    *,
    base_text: str | None,
    overlay_ops: list[dict[str, Any]] | None,
    replace_op: str,
    append_op: str,
    field_name: str,
) -> str | None:
    working = _normalize_optional_text(base_text)
    for raw_op in overlay_ops or []:
        op = dict(raw_op or {})
        op_name = str(op.get("op") or "").strip()
        if not op_name:
            raise ValueError("Overlay operation is missing 'op'")
        if op_name not in SUPPORTED_OVERLAY_OPS:
            raise ValueError(f"Unsupported overlay operation: {op_name}")
        if op_name == replace_op:
            working = _normalize_optional_text(op.get(field_name))
            continue
        if op_name == append_op:
            working = _append_text(working, _normalize_optional_text(op.get(field_name)))
    return working


def _normalize_optional_text(value: Any) -> str | None:
    if value is None:
        return None
    return str(value)


def _append_text(base_text: str | None, addition: str | None) -> str | None:
    if addition in (None, ""):
        return base_text
    if base_text in (None, ""):
        return addition
    return f"{base_text.rstrip()}\n\n{addition.lstrip()}"


def _find_block_index(document: dict[str, Any], block_id: Any) -> int:
    target = str(block_id or "").strip()
    if not target:
        raise ValueError("Overlay operation is missing 'block_id'")
    for index, block in enumerate(document.get("blocks") or []):
        if block.get("id") == target:
            return index
    raise ValueError(f"Block '{target}' not found in module projection")


def _stable_block_id(namespace: str, index: int, block: dict[str, Any]) -> str:
    relevant = {
        "type": block.get("type"),
        "level": block.get("level"),
        "text": block.get("text"),
        "html": block.get("html"),
        "outer_tag": block.get("outer_tag"),
        "src": block.get("src"),
        "caption": block.get("caption"),
        "alt": block.get("alt"),
    }
    digest = hashlib.sha1(f"{namespace}:{index}:{relevant}".encode("utf-8")).hexdigest()
    return digest[:12]
