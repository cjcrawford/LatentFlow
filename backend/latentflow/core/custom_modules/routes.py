"""HTTP side of custom modules.

The core ``/api/custom-modules*`` endpoints: module listing, locales, node artwork and web files.

Module routers: a module registers ``fastapi.APIRouter`` instances (``register_module_router``,
or a module-level ``router`` / ``routers`` attribute). The route policy in ``policy.py`` is
checked when the module finishes loading and again when routers are mounted. Module routes are
appended after core routes, so core wins routing; ``(method, path)`` collisions with another
module and path patterns that would capture another module's routes are refused, and so is a
router that collides with a core route unless the operator lists the folder in
``LATENTFLOW_MODULE_CORE_ROUTE_OVERRIDES``. (Module Python runs with full privileges, so this
is a contract for well-behaved modules, not a sandbox.)
"""

from __future__ import annotations

from typing import Any

from . import discovery, state
from .assets import (
    custom_module_media_type,
    custom_module_static_headers,
    get_custom_module_asset,
    get_custom_module_locales,
    resolve_custom_module_web_file,
)
from .state import STATUS_LOADED
from .versioning import PLUGIN_API_VERSION
from .policy import (
    ModulePolicyError,
    _find_route_captures,
    _flat_routes,
    _route_path,
    _shadow_warnings,
    check_router_policy,
    core_override_allowed,
    route_keys,
)
from .state import STATUS_ERROR, _LoadContext, _record_for, _warn, logger

# Keys of the GET /api/custom-modules payload; features add theirs with
# state._register_payload_key. Keys may be added, never removed.
BASE_PAYLOAD_KEYS = ("modules", "asset_types", "api_version")


def _payload_keys() -> tuple[str, ...]:
    return BASE_PAYLOAD_KEYS + tuple(k for k in state._PAYLOAD_BUILDERS if k not in BASE_PAYLOAD_KEYS)


def get_custom_modules_payload() -> dict[str, Any]:
    """Body of ``GET /api/custom-modules`` (keys listed in PAYLOAD_KEYS, additive only)."""
    mods = discovery.get_loaded_custom_modules()
    asset_types = [t for m in mods if m.get("status") == STATUS_LOADED for t in (m.get("asset_types") or [])]
    payload: dict[str, Any] = {
        "modules": mods,
        "asset_types": asset_types,
        "api_version": PLUGIN_API_VERSION,
    }
    payload.update({key: build() for key, build in state._PAYLOAD_BUILDERS.items()})
    return payload


def create_custom_modules_router() -> Any:
    """Core ``/api/custom-modules*`` endpoints (listing, locales, assets, web files).

    ``main.py`` includes this router; tests mount the same router so they exercise the real
    handlers."""
    from fastapi import APIRouter, HTTPException
    from fastapi.responses import FileResponse

    core = APIRouter(tags=["custom-modules"])

    @core.get("/api/custom-modules")
    def list_custom_modules() -> dict:
        return get_custom_modules_payload()

    @core.get("/api/custom-modules/locales")
    def list_custom_module_locales() -> dict:
        return get_custom_module_locales()

    @core.get("/api/custom-modules/asset/{node_type}")
    def get_custom_module_node_asset(node_type: str):
        asset = get_custom_module_asset(node_type)
        if not asset or not asset.is_file():
            raise HTTPException(status_code=404, detail="Custom node asset not found.")
        return FileResponse(
            str(asset),
            media_type=custom_module_media_type(asset),
            headers=custom_module_static_headers(asset, "asset"),
        )

    @core.get("/api/custom-modules/web/{module_folder}/{file_path:path}")
    def get_custom_module_web_asset(module_folder: str, file_path: str):
        target = resolve_custom_module_web_file(module_folder, file_path)
        if not target:
            raise HTTPException(status_code=404, detail="Custom module web asset not found.")
        return FileResponse(
            str(target),
            media_type=custom_module_media_type(target),
            headers=custom_module_static_headers(target, "web"),
        )

    return core


# --------------------------------------------------------------------------- module routers

_MODULE_ROUTERS: list[tuple[str, Any]] = []


def register_module_router(router: Any) -> Any:
    """Register a FastAPI ``APIRouter`` from inside a custom module's ``__init__.py``.

    Only ``fastapi.APIRouter`` instances are accepted; anything else is ignored with a warning
    on the module record. Route policy (``/api/`` prefix, reserved paths, collisions) is
    enforced when the module finishes loading and again when routers are mounted."""
    folder = state._ACTIVE_LOADING_FOLDER or "custom"
    from fastapi import APIRouter

    if not isinstance(router, APIRouter):
        _warn(folder, f"register_module_router ignored a {type(router).__name__} (only fastapi.APIRouter is accepted)")
        return router
    if not any(existing is router for _, existing in _MODULE_ROUTERS):
        _MODULE_ROUTERS.append((folder, router))
    return router


def get_custom_module_routers() -> list[tuple[str, Any]]:
    return list(_MODULE_ROUTERS)


def _collect_routers_step(ctx: _LoadContext) -> None:
    """Load step: register the module's ``router`` / ``routers`` attributes."""
    from fastapi import APIRouter

    module, folder = ctx.module, ctx.folder
    mod_router = getattr(module, "router", None)
    if mod_router is not None:
        if isinstance(mod_router, APIRouter):
            register_module_router(mod_router)
        else:
            _warn(folder, f"module attribute 'router' is a {type(mod_router).__name__}, not an APIRouter; ignored")
    extra = getattr(module, "routers", None)
    if extra is None:
        return
    if isinstance(extra, dict):
        candidates = list(extra.values())
    elif isinstance(extra, (list, tuple, set, frozenset)):
        candidates = list(extra)
    elif isinstance(extra, APIRouter):
        candidates = [extra]
    else:
        _warn(folder, f"module attribute 'routers' is a {type(extra).__name__}; expected a list of APIRouter; ignored")
        return
    for r in candidates:
        if isinstance(r, APIRouter):
            register_module_router(r)
        else:
            _warn(folder, f"module attribute 'routers' contains a {type(r).__name__}; ignored")


def _validate_routers_step(ctx: _LoadContext) -> None:
    """Load step: policy check for every router the folder registered; raises ModulePolicyError."""
    folder = ctx.folder
    errors: list[str] = []
    for owner, router in list(_MODULE_ROUTERS):
        if owner != folder:
            continue
        errs, notes = check_router_policy(router)
        errors.extend(errs)
        for note in notes:
            _warn(folder, note)
    if errors:
        raise ModulePolicyError("Router rejected: " + "; ".join(errors))


def _drop_routers(folder: str) -> None:
    _MODULE_ROUTERS[:] = [(f, r) for f, r in _MODULE_ROUTERS if f != folder]


def _clear_routers() -> None:
    _MODULE_ROUTERS.clear()


def _snapshot_router(source: Any, entries: list[Any], *, carry_lifecycle: bool) -> Any:
    """A fresh APIRouter holding ``entries`` (already validated). Mounting the snapshot instead
    of the module's own router means routes the module adds to its router after mounting are
    not served unchecked (newer FastAPI resolves included routers lazily). Sub-routers the module
    included into its router are kept as they are."""
    from fastapi import APIRouter

    snap = APIRouter()
    snap.routes.extend(entries)
    for attr in ("form_limits", "max_body_size", "default_response_class"):
        if hasattr(source, attr) and hasattr(snap, attr):
            try:
                setattr(snap, attr, getattr(source, attr))
            except Exception:  # pragma: no cover - defensive
                pass
    if carry_lifecycle:
        for attr in ("on_startup", "on_shutdown"):
            handlers = getattr(source, attr, None)
            if isinstance(handlers, list):
                setattr(snap, attr, list(handlers))
        if hasattr(source, "lifespan_context"):
            snap.lifespan_context = source.lifespan_context
    _mark_routes_changed(snap)
    return snap


def _mark_routes_changed(router: Any) -> None:
    mark = getattr(router, "_mark_routes_changed", None)
    if callable(mark):
        mark()


def mount_custom_module_routers(app: Any) -> list[dict[str, Any]]:
    """Mount every loaded module's routers on ``app``. Call AFTER all core routes exist.

    * Module routes are appended after core routes, so core wins routing.
    * A router with a ``(method, path)`` that collides with another module's route, or whose
      path pattern would capture a route of a module mounted after it, is rejected and a warning
      is recorded (the module stays loaded).
    * A router that collides with a core ``(method, path)`` is rejected, unless the operator
      lists the folder in LATENTFLOW_MODULE_CORE_ROUTE_OVERRIDES. Then only the colliding routes
      are placed in front of core routes, with a warning; the rest are appended as usual.
    * A router that fails policy or whose ``include_router`` raises marks the module ``error``
      and rolls back everything the module registered (including routes already mounted).

    Keys and route lists come from the module's own routers (flattened), never from the shape
    of ``app.router.routes``, which differs between FastAPI versions. Returns the module records."""
    core_flat = [r for r in _flat_routes(app.router.routes) if _route_path(r)]
    core_keys: set[tuple[str, str]] = {k for r in core_flat for k in route_keys(r)}
    claimed: dict[tuple[str, str], str] = {}
    mounted: dict[str, list[Any]] = {}

    for rec in state._LOADED_MODULES:
        rec["routes"] = []

    routers = list(_MODULE_ROUTERS)
    candidates: list[tuple[int, str, list[Any]]] = []
    for idx, (folder, router) in enumerate(routers):
        rec = _record_for(folder)
        if rec is not None and rec.get("status") == STATUS_LOADED:
            try:
                candidates.append((idx, folder, _flat_routes(router.routes)))
            except Exception:  # pragma: no cover - a broken router fails below with a proper error
                continue
    captures = _find_route_captures(candidates)

    for idx, (folder, router) in enumerate(routers):
        rec = _record_for(folder)
        if rec is None or rec.get("status") != STATUS_LOADED:
            if rec is None:
                logger.warning("[custom_modules] Router registered outside a module load (%s) not mounted.", folder)
            continue
        before = {id(r) for r in app.router.routes}
        try:
            errors, _notes = check_router_policy(router)
            if errors:
                raise ModulePolicyError("Router rejected: " + "; ".join(errors))
            entries = list(router.routes)
            flat = _flat_routes(entries)
            keys = [k for route in flat for k in route_keys(route)]
            if idx in captures:
                _warn(folder, "router rejected: its path pattern would capture another module's route: " + "; ".join(captures[idx]))
                continue
            module_hits = sorted({(k, claimed[k]) for k in keys if k in claimed and claimed[k] != folder})
            if module_hits:
                desc = ", ".join(f"{m} {p} (owned by {owner})" for (m, p), owner in module_hits)
                _warn(folder, f"router rejected: route collision with another module: {desc}")
                continue
            core_hits = sorted({k for k in keys if k in core_keys})
            override = bool(core_hits) and core_override_allowed(folder)
            if core_hits and not override:
                desc = ", ".join(f"{m} {p}" for m, p in core_hits)
                _warn(
                    folder,
                    f"router rejected: it would shadow core route(s) {desc} "
                    "(an operator can allow this with LATENTFLOW_MODULE_CORE_ROUTE_OVERRIDES)",
                )
                continue
            front: list[Any] = []
            if override:
                front = [e for e in entries if any(k in core_keys for r in _flat_routes([e]) for k in route_keys(r))]
            rest = [e for e in entries if not any(e is f for f in front)]
            added: list[Any] = []
            try:
                if front:
                    start = len(app.router.routes)
                    app.include_router(_snapshot_router(router, front, carry_lifecycle=False))
                    front_new = list(app.router.routes[start:])
                    del app.router.routes[start:]
                    app.router.routes[0:0] = front_new
                    added.extend(front_new)
                start = len(app.router.routes)
                app.include_router(_snapshot_router(router, rest, carry_lifecycle=True))
                added.extend(app.router.routes[start:])
            except BaseException:
                app.router.routes[:] = [r for r in app.router.routes if id(r) in before]
                raise
            finally:
                _mark_routes_changed(app.router)
            if override:
                desc = ", ".join(f"{m} {p}" for m, p in core_hits)
                _warn(folder, f"overrides core route(s) {desc} (operator-approved via LATENTFLOW_MODULE_CORE_ROUTE_OVERRIDES)")
            for note in _shadow_warnings([r for r in flat if not any(k in core_keys for k in route_keys(r))], core_flat):
                _warn(folder, note)
            mounted.setdefault(folder, []).extend(added)
            for k in keys:
                claimed.setdefault(k, folder)
            rec["routes"].extend(f"{m} {p}" for m, p in keys)
        except (Exception, SystemExit) as exc:
            removed = {id(r) for r in mounted.pop(folder, [])}
            if removed:
                app.router.routes[:] = [r for r in app.router.routes if id(r) not in removed]
                _mark_routes_changed(app.router)
            for k in [k for k, owner in claimed.items() if owner == folder]:
                claimed.pop(k, None)
            rec["status"] = STATUS_ERROR
            rec["error"] = f"Failed mounting routes: {exc}"
            rec["routes"] = []
            logger.warning("[custom_modules] %s: %s", folder, rec["error"])
            discovery._rollback_folder(folder)
            discovery._refresh_record(rec)
        finally:
            rec["warnings"] = list(state._MODULE_WARNINGS.get(folder, []))
    return list(state._LOADED_MODULES)
