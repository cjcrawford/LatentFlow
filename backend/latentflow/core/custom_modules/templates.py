"""Workflow templates shipped in a module's ``templates/*.json``.

Each template is type-checked before it is listed, because ``GET /api/templates`` annotates
every template and one malformed file must never break that endpoint. Templates are staged
per module, so a module that fails later in loading leaves none behind.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .assets import _safe_files, _safe_subdir
from .state import _warn

_CUSTOM_TEMPLATES: list[dict[str, Any]] = []
_MODULE_TEMPLATES: dict[str, list[dict[str, Any]]] = {}


def _template_problem(tpl: Any) -> str | None:
    """Why a module template cannot be listed, or ``None``."""
    if not isinstance(tpl, dict):
        return "not a JSON object"
    nodes = tpl.get("nodes")
    if not isinstance(nodes, list):
        return "'nodes' must be a list"
    for i, node in enumerate(nodes):
        if not isinstance(node, dict):
            return f"nodes[{i}] is not an object"
        if not isinstance(node.get("id"), str) or not node["id"]:
            return f"nodes[{i}] needs a string 'id'"
        if not isinstance(node.get("type"), str) or not node["type"]:
            return f"nodes[{i}] needs a string 'type'"
        if "params" in node and not isinstance(node["params"], dict):
            return f"nodes[{i}].params must be an object"
    edges = tpl.get("edges")
    if edges is not None and not (isinstance(edges, list) and all(isinstance(e, dict) for e in edges)):
        return "'edges' must be a list of objects"
    for key in ("id", "name", "description", "badge"):
        if key in tpl and not isinstance(tpl[key], str):
            return f"'{key}' must be a string"
    return None


def _stage_templates(mod_dir: Path, folder: str, mod_name: str) -> int:
    tpl_dir = _safe_subdir(mod_dir, "templates")
    if tpl_dir is None:
        return 0
    staged: list[dict[str, Any]] = []
    for tf in _safe_files(tpl_dir, "*.json"):
        try:
            tpl = json.loads(tf.read_text(encoding="utf-8"))
            problem = _template_problem(tpl)
            if problem:
                _warn(folder, f"template {tf.name} ignored: {problem}")
                continue
            tpl.setdefault("badge", f"Plugin · {mod_name}")
            tpl["_source_module"] = mod_name
            staged.append(tpl)
        except Exception as exc:
            _warn(folder, f"failed loading template {tf.name}: {exc}")
    _MODULE_TEMPLATES[folder] = staged
    return len(staged)


def _rebuild(order: list[str]) -> None:
    _CUSTOM_TEMPLATES[:] = [t for f in order for t in _MODULE_TEMPLATES.get(f, [])]


def _drop(folder: str) -> None:
    _MODULE_TEMPLATES.pop(folder, None)


def _clear() -> None:
    _CUSTOM_TEMPLATES.clear()
    _MODULE_TEMPLATES.clear()


def get_custom_module_templates() -> list[dict[str, Any]]:
    return list(_CUSTOM_TEMPLATES)
