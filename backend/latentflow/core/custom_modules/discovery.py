"""Finding and loading custom modules.

Discovery walks the module roots, reads each folder's metadata (``pyproject.toml``,
``requirements.txt`` as text), applies the operator kill switches and the version checks, then
loads the module: its Python package, its templates, locales, assets and web directory.

Every per-module step is isolated: a failure only marks that module ``error`` (or
``missing_dependency`` / ``incompatible`` / ``disabled``) and rolls back whatever it had
registered, so a broken module never stops the others or the Studio. Optional features take part
in loading through the load steps, stores and record keys registered in ``state``.
"""

from __future__ import annotations

import importlib.util
import re
import sys
import tomllib
from pathlib import Path
from typing import Any

from . import assets, install, state, templates
from .policy import operator_settings
from .state import (
    STATUS_DISABLED,
    STATUS_ERROR,
    STATUS_INCOMPATIBLE,
    STATUS_LOADED,
    STATUS_MISSING_DEPENDENCY,
    _LoadContext,
    _warn,
    logger,
)
from .versioning import check_compatibility

_FOLDER_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]*$")
_FOLDER_MAX_LEN = 100
_DEPS_MAX = 200
_DEP_MAX_LEN = 500

# Keys every module record has; features add theirs with state._register_record_key. Keys may be
# added; removing one is a breaking change (see tests/test_custom_modules_contract.py).
BASE_RECORD_KEYS = (
    "folder", "name", "version", "description", "path", "has_requirements", "has_pyproject",
    "status", "error", "templates_loaded", "locales_loaded", "assets_loaded", "asset_types",
    "web_entry", "warnings", "api_version", "requires_latentflow",
    "declared_dependencies", "install", "has_python_entry", "disabled_reason",
)

_INITIALIZED = False


def _record_keys() -> tuple[str, ...]:
    return BASE_RECORD_KEYS + tuple(k for k in state._RECORD_KEY_DEFAULTS if k not in BASE_RECORD_KEYS)


def get_custom_module_roots() -> list[Path]:
    """Returns the two supported ComfyUI-style custom_modules roots:
    1) <repo_root>/custom_modules  (local git clones)
    2) <repo_root>/workspace/custom_modules  (persistent volume in Docker / RunPod / Vast.ai)
    """
    repo_root = Path(__file__).resolve().parents[4]
    roots = [
        repo_root / "custom_modules",
        repo_root / "workspace" / "custom_modules",
    ]
    return [r for r in roots if r.exists() and r.is_dir()]


def module_key_for(folder: str) -> str:
    """``sys.modules`` key a module folder is imported under."""
    return "latentflow_custom_" + re.sub(r"[^A-Za-z0-9_]", "_", folder)


def _purge_sys_modules(key: str) -> None:
    for name in [n for n in sys.modules if n == key or n.startswith(key + ".")]:
        sys.modules.pop(name, None)


# --------------------------------------------------------------------------- metadata


def _str_list(value: Any, limit: int = _DEPS_MAX, max_len: int = _DEP_MAX_LEN) -> list[str]:
    if isinstance(value, (str, bytes)) or not isinstance(value, (list, tuple)):
        return []
    return [str(v)[:max_len] for v in value[:limit] if isinstance(v, (str, int, float))]


def _read_pyproject_meta(mod_dir: Path) -> dict[str, Any]:
    pp = mod_dir / "pyproject.toml"
    if not pp.is_file():
        return {}
    try:
        data = tomllib.loads(pp.read_text(encoding="utf-8"))
        proj = data.get("project") if isinstance(data.get("project"), dict) else {}
        tool = data.get("tool") if isinstance(data.get("tool"), dict) else {}
        lf_tool = tool.get("latentflow") if isinstance(tool.get("latentflow"), dict) else {}
        api_version = lf_tool.get("api_version")
        requires = lf_tool.get("requires_latentflow")
        return {
            "name": str(proj.get("name") or mod_dir.name),
            "version": str(proj.get("version") or "0.1.0"),
            "description": str(proj.get("description") or ""),
            "dependencies": _str_list(proj.get("dependencies")),
            "api_version": None if api_version is None else str(api_version),
            "requires_latentflow": None if requires is None else str(requires),
            # The whole [tool.latentflow] table, for features that read their own keys from it.
            "tool": lf_tool,
        }
    except Exception as exc:
        logger.warning("[custom_modules] Could not parse %s: %s", pp, exc)
        return {"_parse_error": f"Could not parse pyproject.toml: {exc}"}


def _read_requirements_lines(mod_dir: Path) -> list[str]:
    """requirements.txt lines read as text only (never executed), for operator audit."""
    req = mod_dir / "requirements.txt"
    try:
        if not req.is_file():
            return []
        lines = []
        for raw in req.read_text(encoding="utf-8", errors="replace").splitlines():
            line = raw.strip()
            if line and not line.startswith("#"):
                lines.append(line[:_DEP_MAX_LEN])
            if len(lines) >= _DEPS_MAX:
                break
        return lines
    except OSError:
        return []


def _disabled_reason(folder: str) -> str | None:
    """Operator kill switches (see policy.operator_settings)."""
    settings = operator_settings()
    if settings.disable_all:
        return "All custom modules are disabled (LATENTFLOW_DISABLE_CUSTOM_MODULES=true)."
    if folder in settings.disabled_modules:
        return "Disabled by operator (LATENTFLOW_DISABLED_MODULES)."
    if settings.allowlist and folder not in settings.allowlist:
        return "Not in LATENTFLOW_MODULE_ALLOWLIST."
    return None


# --------------------------------------------------------------------------- records


def _new_record(entry: Path, meta: dict[str, Any], mod_name: str) -> dict[str, Any]:
    record = {
        "folder": entry.name,
        "name": mod_name,
        "version": str(meta.get("version") or "0.1.0"),
        "description": str(meta.get("description") or ""),
        "path": str(entry),
        "has_requirements": (entry / "requirements.txt").exists(),
        "has_pyproject": (entry / "pyproject.toml").exists(),
        "status": STATUS_LOADED,
        "error": None,
        "templates_loaded": 0,
        "locales_loaded": 0,
        "assets_loaded": 0,
        "asset_types": [],
        "web_entry": "",
        # --- additive keys (plugin API 1.0) ---
        "warnings": [],
        "api_version": meta.get("api_version"),
        "requires_latentflow": meta.get("requires_latentflow"),
        "declared_dependencies": {
            "pyproject": list(meta.get("dependencies") or []),
            "requirements_txt": _read_requirements_lines(entry),
        },
        "install": None,
        "has_python_entry": (entry / "__init__.py").is_file(),
        "disabled_reason": None,
    }
    record.update({key: default() for key, default in state._RECORD_KEY_DEFAULTS.items()})
    return record


def _refresh_record(rec: dict[str, Any]) -> None:
    folder = rec["folder"]
    loaded = rec.get("status") == STATUS_LOADED
    for refresh in state._RECORD_REFRESH_HOOKS:
        refresh(rec, loaded)
    rec["asset_types"] = assets._owned_asset_types(folder) if loaded else []
    rec["assets_loaded"] = len(rec["asset_types"])
    if not loaded:
        rec["templates_loaded"] = 0
        rec["locales_loaded"] = 0
        rec["web_entry"] = ""
    rec["warnings"] = list(state._MODULE_WARNINGS.get(folder, []))


def _rebuild_aggregates() -> None:
    """Rebuild templates / locales / assets from per-module staging, first module wins."""
    order = state._loaded_folders_in_order()
    templates._rebuild(order)
    assets._rebuild(order)


def _rollback_folder(folder: str) -> None:
    """Remove everything ``folder`` registered (feature stores, web dir, assets, templates,
    locales, sys.modules entries). Nodes / executors a module registered are left alone."""
    for rollback in state._ROLLBACK_HOOKS:
        rollback(folder)
    assets._drop(folder)
    templates._drop(folder)
    key = state._MODULE_KEYS.get(folder)
    if key:
        _purge_sys_modules(key)
    _rebuild_aggregates()


def _reset_state() -> None:
    """Forget every module (tests use this to leave an empty registry behind)."""
    global _INITIALIZED
    for key in state._MODULE_KEYS.values():
        _purge_sys_modules(key)
    state._LOADED_MODULES.clear()
    for reset in state._RESET_HOOKS:
        reset()
    assets._clear()
    templates._clear()
    state._MODULE_KEYS.clear()
    state._MODULE_WARNINGS.clear()
    _INITIALIZED = False


# --------------------------------------------------------------------------- loading


def _import_module(entry: Path, mod_key: str) -> Any:
    init_py = entry / "__init__.py"
    _purge_sys_modules(mod_key)  # clean import on force_reload; no stale submodules
    spec = importlib.util.spec_from_file_location(
        mod_key,
        str(init_py),
        submodule_search_locations=[str(entry)],
    )
    if not spec or not spec.loader:
        raise ImportError(f"Cannot create an import spec for {init_py}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[mod_key] = module
    spec.loader.exec_module(module)
    return module


def _load_one(ctx: _LoadContext, mod_name: str) -> None:
    """All per-module work. Any exception propagates to the caller, which rolls back."""
    entry, folder, record = ctx.entry, ctx.folder, ctx.record
    state._run_load_steps("before_import", ctx)
    if (entry / "__init__.py").is_file():
        result = install._maybe_install_requirements(entry)
        record["install"] = result
        if result and result.get("error"):
            _warn(folder, f"dependency install failed: {result['error']}")
        ctx.module = _import_module(entry, state._MODULE_KEYS[folder])
        state._run_load_steps("after_import", ctx)
    state._run_load_steps("validate", ctx)
    record["templates_loaded"] = templates._stage_templates(entry, folder, mod_name)
    record["locales_loaded"] = assets._stage_locales(entry, folder)
    assets._stage_assets(entry, folder)
    record["web_entry"] = assets._collect_web_dir(entry, folder)


def discover_and_load_custom_modules(force_reload: bool = False) -> list[dict[str, Any]]:
    """Auto-discovers and loads all ComfyUI-style custom modules from custom_modules/ and workspace/custom_modules/.
    Folders starting with '_' or '.' are skipped (used for _example_module reference templates).

    Never raises because of a module: each module is isolated and a failure only sets its
    record's ``status`` (``error`` / ``missing_dependency`` / ``incompatible``) and rolls back
    whatever it had registered. ``force_reload=True`` starts from a clean registry state.
    """
    global _INITIALIZED
    if _INITIALIZED and not force_reload:
        return list(state._LOADED_MODULES)

    _reset_state()

    seen_names: set[str] = set()
    used_keys: dict[str, str] = {}
    try:
        roots = get_custom_module_roots()
    except Exception as exc:
        logger.warning("[custom_modules] Could not list module roots: %s", exc)
        roots = []
    for root in roots:
        try:
            entries = sorted(root.iterdir())
        except OSError as exc:
            logger.warning("[custom_modules] Could not list %s: %s", root, exc)
            continue
        for entry in entries:
            try:
                if not entry.is_dir() or entry.name.startswith(("_", ".")):
                    continue
            except OSError:
                continue
            if entry.name in seen_names:
                logger.info("[custom_modules] %s in %s shadowed by an earlier root; skipped", entry.name, root)
                continue
            seen_names.add(entry.name)
            _load_entry(entry, used_keys)
            state._ACTIVE_LOADING_FOLDER = ""

    _rebuild_aggregates()
    for rec in state._LOADED_MODULES:
        _refresh_record(rec)
    _INITIALIZED = True
    return list(state._LOADED_MODULES)


def _load_entry(entry: Path, used_keys: dict[str, str]) -> None:
    folder = entry.name
    try:
        meta = _read_pyproject_meta(entry)
        mod_name = str(meta.get("name") or folder)
        record = _new_record(entry, meta, mod_name)
    except Exception as exc:  # pragma: no cover - defensive, metadata reading is guarded
        record = {k: None for k in _record_keys()}
        record.update({key: default() for key, default in state._RECORD_KEY_DEFAULTS.items()})
        record.update({"folder": folder, "name": folder, "path": str(entry), "status": STATUS_ERROR,
                       "error": f"Could not read module metadata: {exc}", "warnings": [],
                       "asset_types": [], "web_entry": ""})
        state._LOADED_MODULES.append(record)
        return
    state._LOADED_MODULES.append(record)
    if meta.get("_parse_error"):
        _warn(folder, meta["_parse_error"])

    if len(folder) > _FOLDER_MAX_LEN or not _FOLDER_RE.match(folder):
        record["status"] = STATUS_ERROR
        record["error"] = f"Invalid module folder name {folder!r}: must match {_FOLDER_RE.pattern} (max {_FOLDER_MAX_LEN} chars)."
        return
    reason = _disabled_reason(folder)
    if reason:
        record["status"] = STATUS_DISABLED
        record["disabled_reason"] = reason
        return
    incompatible = check_compatibility(meta)
    if incompatible:
        record["status"] = STATUS_INCOMPATIBLE
        record["error"] = incompatible
        logger.warning("[custom_modules] %s: %s", folder, incompatible)
        return
    mod_key = module_key_for(folder)
    if mod_key in used_keys:
        record["status"] = STATUS_ERROR
        record["error"] = f"Module folder {folder!r} maps to the same import name as {used_keys[mod_key]!r}; rename one of them."
        return
    used_keys[mod_key] = folder
    state._MODULE_KEYS[folder] = mod_key

    state._ACTIVE_LOADING_FOLDER = folder
    try:
        _load_one(_LoadContext(entry=entry, folder=folder, meta=meta, record=record), mod_name)
    except ModuleNotFoundError as exc:
        has_reqs = record.get("has_requirements")
        record["status"] = STATUS_MISSING_DEPENDENCY
        hint = f" Run: pip install -r {entry / 'requirements.txt'}" if has_reqs else ""
        record["error"] = f"Missing dependency '{exc.name}'.{hint}"
        logger.warning("[custom_modules] %s: %s", folder, record["error"])
        _rollback_folder(folder)
    except (Exception, SystemExit) as exc:
        record["status"] = STATUS_ERROR
        record["error"] = str(exc) or type(exc).__name__
        logger.warning("[custom_modules] Failed loading '%s': %s", folder, record["error"])
        _rollback_folder(folder)
    finally:
        state._ACTIVE_LOADING_FOLDER = ""


def get_loaded_custom_modules() -> list[dict[str, Any]]:
    return list(state._LOADED_MODULES)
