"""Shared state of the custom-module loader and its internal extension points.

Every other file of the package reads and writes the per-module records and warnings kept
here, so none of them has to import another one just to report a problem on a module.

The extension points let an optional feature (module routers, UI extensions) take part in
loading a module without the loader importing it: the feature registers a load step, a
rollback / reset pair for what it stores, and the record or payload keys it owns. They are
internal to this package; modules use the public registration functions instead.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

logger = logging.getLogger("latentflow.custom_modules")

STATUS_LOADED = "loaded"
STATUS_MISSING_DEPENDENCY = "missing_dependency"
STATUS_ERROR = "error"
STATUS_DISABLED = "disabled"
STATUS_INCOMPATIBLE = "incompatible"

# One record per discovered module folder, in discovery order (body of GET /api/custom-modules).
_LOADED_MODULES: list[dict[str, Any]] = []
_MODULE_WARNINGS: dict[str, list[str]] = {}
# Folder -> sys.modules key it was imported under.
_MODULE_KEYS: dict[str, str] = {}
# Folder whose __init__.py is running, so registration calls know which module they belong to.
_ACTIVE_LOADING_FOLDER: str = ""


def _warn(folder: str, message: str) -> None:
    bucket = _MODULE_WARNINGS.setdefault(folder or "custom", [])
    if message not in bucket:
        bucket.append(message)
    logger.warning("[custom_modules] %s: %s", folder or "custom", message)


def _record_for(folder: str) -> dict[str, Any] | None:
    for rec in _LOADED_MODULES:
        if rec.get("folder") == folder:
            return rec
    return None


def _loaded_folders_in_order() -> list[str]:
    return [r["folder"] for r in _LOADED_MODULES if r.get("status") == STATUS_LOADED]


# --------------------------------------------------------------------------- extension points


@dataclass
class _LoadContext:
    """What a load step gets to see of the module being loaded."""

    entry: Path
    folder: str
    meta: dict[str, Any]
    record: dict[str, Any]
    module: Any = None  # the imported package; set before "after_import" steps run


# "before_import": before the module's Python runs (pyproject-driven registration).
# "after_import": right after __init__.py was imported (only for modules that have one).
# "validate": after the Python part, for every module; raise to mark the module "error".
_LOAD_PHASES = ("before_import", "after_import", "validate")
_LOAD_STEPS: dict[str, list[Callable[[_LoadContext], None]]] = {phase: [] for phase in _LOAD_PHASES}
_ROLLBACK_HOOKS: list[Callable[[str], None]] = []
_RESET_HOOKS: list[Callable[[], None]] = []
# Record key -> factory of its initial value; record refresh hooks get (record, loaded).
_RECORD_KEY_DEFAULTS: dict[str, Callable[[], Any]] = {}
_RECORD_REFRESH_HOOKS: list[Callable[[dict[str, Any], bool], None]] = []
# Payload key -> builder of its value in GET /api/custom-modules.
_PAYLOAD_BUILDERS: dict[str, Callable[[], Any]] = {}


def _register_load_step(phase: str, step: Callable[[_LoadContext], None]) -> None:
    if phase not in _LOAD_STEPS:
        raise ValueError(f"unknown load phase {phase!r}")
    if step not in _LOAD_STEPS[phase]:
        _LOAD_STEPS[phase].append(step)


def _register_store(*, rollback: Callable[[str], None], reset: Callable[[], None]) -> None:
    """``rollback(folder)`` forgets what one module registered; ``reset()`` forgets everything."""
    if rollback not in _ROLLBACK_HOOKS:
        _ROLLBACK_HOOKS.append(rollback)
    if reset not in _RESET_HOOKS:
        _RESET_HOOKS.append(reset)


def _register_record_key(
    key: str,
    default: Callable[[], Any],
    refresh: Callable[[dict[str, Any], bool], None] | None = None,
) -> None:
    _RECORD_KEY_DEFAULTS[key] = default
    if refresh is not None and refresh not in _RECORD_REFRESH_HOOKS:
        _RECORD_REFRESH_HOOKS.append(refresh)


def _register_payload_key(key: str, build: Callable[[], Any]) -> None:
    _PAYLOAD_BUILDERS[key] = build


def _run_load_steps(phase: str, ctx: _LoadContext) -> None:
    for step in _LOAD_STEPS[phase]:
        step(ctx)
