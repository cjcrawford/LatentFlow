"""Operator settings and policy for custom modules.

Operator settings: every environment variable the custom-module loader reads is read here, by
``operator_settings()``. The values are read again on every call, so a change applies to the
next (re)load. They are all off or empty by default.

Route policy: which routes a module router may declare (``check_router_policy``), which path
patterns would capture another module's routes, and whether a module may replace a core
route. Refusing is the default: a router that collides with a core ``(method, path)`` is
mounted only when the operator lists the module folder in
``LATENTFLOW_MODULE_CORE_ROUTE_OVERRIDES``. These are pure checks; ``routes.py`` applies them.
"""

from __future__ import annotations

import os
from dataclasses import dataclass

import logging
from typing import Any

from latentflow.core.auth import PUBLIC_API_PATHS  # single source of truth for auth-exempt paths

from .assets import ASSET_URL_PREFIX, WEB_URL_PREFIX

logger = logging.getLogger("latentflow.custom_modules")


# --------------------------------------------------------------------------- operator settings


def _env_flag(name: str) -> bool:
    return os.environ.get(name, "").strip().lower() in {"1", "true", "yes", "on"}


def _env_set(name: str) -> frozenset[str]:
    return frozenset(x.strip() for x in os.environ.get(name, "").split(",") if x.strip())


@dataclass(frozen=True)
class OperatorSettings:
    disable_all: bool = False  # LATENTFLOW_DISABLE_CUSTOM_MODULES
    disabled_modules: frozenset[str] = frozenset()  # LATENTFLOW_DISABLED_MODULES (folders)
    allowlist: frozenset[str] = frozenset()  # LATENTFLOW_MODULE_ALLOWLIST (empty: no allowlist)
    auto_install: bool = False  # LATENTFLOW_AUTO_INSTALL_MODULES
    require_hashes: bool = False  # LATENTFLOW_MODULE_REQUIRE_HASHES
    allow_pip_options: bool = False  # LATENTFLOW_MODULE_ALLOW_PIP_OPTIONS
    core_route_overrides: frozenset[str] = frozenset()  # LATENTFLOW_MODULE_CORE_ROUTE_OVERRIDES (folders)
    allow_external_panels: bool = False  # LATENTFLOW_ALLOW_EXTERNAL_PANELS


def operator_settings() -> OperatorSettings:
    return OperatorSettings(
        disable_all=_env_flag("LATENTFLOW_DISABLE_CUSTOM_MODULES"),
        disabled_modules=_env_set("LATENTFLOW_DISABLED_MODULES"),
        allowlist=_env_set("LATENTFLOW_MODULE_ALLOWLIST"),
        auto_install=_env_flag("LATENTFLOW_AUTO_INSTALL_MODULES"),
        require_hashes=_env_flag("LATENTFLOW_MODULE_REQUIRE_HASHES"),
        allow_pip_options=_env_flag("LATENTFLOW_MODULE_ALLOW_PIP_OPTIONS"),
        core_route_overrides=_env_set("LATENTFLOW_MODULE_CORE_ROUTE_OVERRIDES"),
        allow_external_panels=_env_flag("LATENTFLOW_ALLOW_EXTERNAL_PANELS"),
    )


# --------------------------------------------------------------------------- route policy

MODULE_API_PREFIX = "/api/custom-modules/"
RESERVED_EXACT_PATHS = frozenset(
    {
        "/api/custom-modules",
        "/api/custom-modules/",
        "/api/custom-modules/locales",
        "/api/custom-modules/asset",
        "/api/custom-modules/web",
    }
)
RESERVED_PREFIXES = (ASSET_URL_PREFIX, WEB_URL_PREFIX)


class ModulePolicyError(Exception):
    """A module router violated the route policy."""


def core_override_allowed(folder: str) -> bool:
    """True when the operator lets ``folder`` replace the core routes its router collides with."""
    return folder in operator_settings().core_route_overrides


def _flat_routes(routes: Any) -> list[Any]:
    """Every effective route in ``routes``, with included routers expanded.

    Older FastAPI copied routes into the parent on ``include_router``; newer FastAPI appends one
    lazy ``_IncludedRouter`` entry that has no ``path`` / ``methods`` of its own. Its public
    ``fastapi.routing.iter_route_contexts`` yields one context per effective route (prefix
    applied), with ``path``, ``methods`` and ``path_regex``. Without it the list is already flat."""
    items = list(routes or [])
    try:
        from fastapi.routing import iter_route_contexts
    except ImportError:
        return items
    try:
        return list(iter_route_contexts(items))
    except Exception as exc:  # pragma: no cover - defensive; entries without a path fail policy
        logger.warning("[custom_modules] Could not expand included routers: %s", exc)
        return items


def _original_route(route: Any) -> Any:
    return getattr(route, "original_route", None) or route


def _route_path(route: Any) -> str | None:
    path = getattr(route, "path", None)
    return path if isinstance(path, str) else None


def _route_regex(route: Any) -> Any:
    regex = getattr(route, "path_regex", None)
    if regex is not None:
        return regex
    path = _route_path(route)
    if not path:
        return None
    try:
        from starlette.routing import compile_path

        return compile_path(path)[0]
    except Exception:  # pragma: no cover - defensive
        return None


def _route_methods(route: Any) -> list[str]:
    from starlette.routing import Mount, WebSocketRoute

    original = _original_route(route)
    if isinstance(original, WebSocketRoute):
        return ["WEBSOCKET"]
    if isinstance(original, Mount):
        return ["MOUNT"]
    methods = getattr(route, "methods", None) or getattr(original, "methods", None) or ()
    return sorted(str(m).upper() for m in methods) or ["ANY"]


def route_keys(route: Any) -> list[tuple[str, str]]:
    path = _route_path(route) or ""
    return [(m, path) for m in _route_methods(route)]


def _methods_overlap(a: list[str], b: list[str]) -> bool:
    sa, sb = set(a), set(b)
    if "WEBSOCKET" in sa or "WEBSOCKET" in sb:
        return "WEBSOCKET" in sa and "WEBSOCKET" in sb
    return bool(sa & sb) or bool({"ANY", "MOUNT"} & (sa | sb))


def _is_reserved_path(path: str) -> bool:
    return path in RESERVED_EXACT_PATHS or path.startswith(RESERVED_PREFIXES)


def _matches_public_path(route: Any, path: str) -> str | None:
    """The auth-exempt path this route would answer, if any (exact or via a path pattern)."""
    if path in PUBLIC_API_PATHS:
        return path
    regex = _route_regex(route)
    if regex is None:
        return None
    for public in sorted(PUBLIC_API_PATHS):
        if regex.match(public):
            return public
    return None


def check_router_policy(router: Any) -> tuple[list[str], list[str]]:
    """Validate a module router. Returns ``(errors, warnings)``.

    Errors (router rejected, module marked ``error``): not an APIRouter, a route outside
    ``/api/`` (the auth middleware only guards ``/api/*``), a reserved core path, or a route that
    would answer one of the auth-exempt ``PUBLIC_API_PATHS`` (with any method), since the
    middleware skips authentication for those paths whatever the method.
    Warnings: routes outside ``/api/custom-modules/`` (allowed for compatibility) and
    websocket routes (the HTTP auth middleware does not cover them)."""
    from fastapi import APIRouter

    if not isinstance(router, APIRouter):
        return [f"{type(router).__name__} is not a fastapi.APIRouter"], []
    errors: list[str] = []
    notes: list[str] = []
    for route in _flat_routes(router.routes):
        path = _route_path(route)
        if path is None or not path.startswith("/api/"):
            errors.append(f"route {path!r} is outside /api/ (only /api/* is covered by authentication)")
            continue
        if _is_reserved_path(path):
            errors.append(f"route {path!r} uses a path reserved for LatentFlow core")
            continue
        public = _matches_public_path(route, path)
        if public:
            errors.append(f"route {path!r} would answer {public!r}, which is exempt from authentication")
            continue
        if not path.startswith(MODULE_API_PREFIX):
            notes.append(f"route {path!r} is outside /api/custom-modules/ (allowed for compatibility; prefer /api/custom-modules/<name>/)")
        if "WEBSOCKET" in _route_methods(route):
            notes.append(f"websocket route {path!r} is not covered by the HTTP auth middleware; the module must authenticate it")
    return errors, notes


def _find_route_captures(candidates: list[tuple[int, str, list[Any]]]) -> dict[int, list[str]]:
    """Routers whose path pattern would capture a route of a *different* module mounted later.

    ``candidates`` holds ``(index, folder, flat_routes)`` in mount order. Earlier routes win in
    routing, so a pattern such as ``/api/custom-modules/{name}/state`` or ``/api/{rest:path}``
    from an earlier module would silently answer a later module's literal route."""
    out: dict[int, list[str]] = {}
    for pos, (idx, folder, routes) in enumerate(candidates):
        for route in routes:
            path = _route_path(route) or ""
            regex = _route_regex(route)
            if regex is None or ("{" not in path and "MOUNT" not in _route_methods(route)):
                continue  # a literal route only matches its own path (exact collisions are handled separately)
            methods = _route_methods(route)
            for _later_idx, other, other_routes in candidates[pos + 1:]:
                if other == folder:
                    continue
                for victim in other_routes:
                    vpath = _route_path(victim) or ""
                    if not vpath or vpath == path or not _methods_overlap(methods, _route_methods(victim)):
                        continue
                    if regex.match(vpath):
                        out.setdefault(idx, []).append(f"{path} would capture {vpath} of module {other!r}")
    return out


def _shadow_warnings(new_routes: list[Any], core_routes: list[Any]) -> list[str]:
    """Module routes a core route pattern (e.g. ``/api/runs/{run_id}``) matches first."""
    out: list[str] = []
    for r in new_routes:
        path = _route_path(r) or ""
        if not path:
            continue
        mod_methods = _route_methods(r)
        for c in core_routes:
            regex = _route_regex(c)
            if regex is None or _route_path(c) == path:
                continue
            if _methods_overlap(mod_methods, _route_methods(c)) and regex.match(path):
                out.append(f"route {path!r} may be unreachable: core route {_route_path(c)!r} matches it first")
                break
    return out
