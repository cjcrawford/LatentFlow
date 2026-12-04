"""Module routers and the route policy: registration, /api/ and reserved paths, auth-exempt
paths, collisions with core and other modules, operator core-route overrides, mounting,
rollback and reloads."""

from __future__ import annotations

import sys

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from custom_modules_helpers import make_app, modroot, write_module  # noqa: F401  (modroot is a fixture)
from latentflow.core import custom_modules as cm

ROUTER_HEADER = (
    "from fastapi import APIRouter\n"
    "from latentflow.core.custom_modules import register_module_router\n"
)

# Marks a module as written for plugin API 1.0.
API_1_PYPROJECT = '[tool.latentflow]\napi_version = "1.0"\n'


def simple_router_module(prefix: str, route: str = "/ping", method: str = "get", extra: str = "") -> str:
    return (
        ROUTER_HEADER
        + f"router = APIRouter(prefix={prefix!r})\n"
        + f"@router.{method}({route!r})\n"
        + "def _h():\n    return {'module': True}\n"
        + "register_module_router(router)\n"
        + extra
    )


def make_fs_app() -> FastAPI:
    app = make_app()

    @app.get("/api/fs/browse")
    def core_browse() -> dict:
        return {"core_browse": True}

    return app


def test_module_router_is_mounted_and_listed(modroot) -> None:
    root, load = modroot
    write_module(root, "sample", init=simple_router_module("/api/custom-modules/sample"))
    rec = load()["sample"]
    assert rec["status"] == "loaded" and rec["routes"] == []
    app = make_app()
    records = {r["folder"]: r for r in cm.mount_custom_module_routers(app)}
    assert records["sample"]["routes"] == ["GET /api/custom-modules/sample/ping"]
    assert TestClient(app).get("/api/custom-modules/sample/ping").json() == {"module": True}


def test_only_apirouter_instances_are_accepted(modroot) -> None:
    root, load = modroot
    write_module(
        root,
        "bad_routers",
        init=(
            ROUTER_HEADER
            + "router = object()\n"
            + "routers = 'not-a-list'\n"
            + "register_module_router(42)\n"
        ),
    )
    write_module(
        root,
        "dict_routers",
        init=(
            ROUTER_HEADER
            + "a = APIRouter(prefix='/api/custom-modules/dict-a')\n"
            + "@a.get('/x')\ndef _x():\n    return {}\n"
            + "routers = {'a': a, 'junk': 3}\n"
        ),
    )
    write_module(root, "module_routers", init="import os as routers\n")
    mods = load()
    assert mods["bad_routers"]["status"] == "loaded"
    assert len(mods["bad_routers"]["warnings"]) >= 3
    assert all(f != "bad_routers" for f, _ in cm.get_custom_module_routers())
    assert [f for f, _ in cm.get_custom_module_routers()] == ["dict_routers"]
    assert mods["module_routers"]["status"] == "loaded"
    assert mods["module_routers"]["warnings"]


def test_include_router_failure_marks_module_error(modroot) -> None:
    root, load = modroot
    write_module(root, "boom_mount", init=simple_router_module("/api/custom-modules/boom"),
                 files={"web/index.js": "export function setup() {}\n"})
    write_module(root, "fine_mount", init=simple_router_module("/api/custom-modules/fine"))
    load()
    app = make_app()
    real_include = app.include_router

    def include(router, *a, **kw):
        # Module routers are mounted through a validated snapshot, so match on the routes.
        if any(str(getattr(r, "path", "")).startswith("/api/custom-modules/boom") for r in router.routes):
            raise RuntimeError("include exploded")
        return real_include(router, *a, **kw)

    app.include_router = include  # type: ignore[method-assign]
    records = {r["folder"]: r for r in cm.mount_custom_module_routers(app)}
    assert records["boom_mount"]["status"] == "error"
    assert "include exploded" in records["boom_mount"]["error"]
    assert records["boom_mount"]["web_entry"] == ""
    assert records["fine_mount"]["status"] == "loaded"
    client = TestClient(app)
    assert client.get("/api/custom-modules/fine/ping").status_code == 200
    assert client.get("/api/custom-modules/boom/ping").status_code == 404
    assert client.get("/api/custom-modules/web/boom_mount/index.js").status_code == 404


# ----------------------------------------------------------------------------- route policy


def test_route_outside_api_is_rejected(modroot) -> None:
    root, load = modroot
    write_module(root, "outside", init=simple_router_module("/evil"), files={"templates/t.json": '{"nodes": []}'})
    mods = load()
    assert mods["outside"]["status"] == "error"
    assert "outside /api/" in mods["outside"]["error"]
    assert cm.get_custom_module_routers() == []
    assert cm.get_custom_module_templates() == []


@pytest.mark.parametrize(
    "prefix,route",
    [
        ("/api/custom-modules", ""),
        ("/api/custom-modules", "/locales"),
        ("/api/custom-modules/asset", "/{node_type}"),
        ("/api/custom-modules/web", "/x/{p:path}"),
    ],
)
def test_reserved_paths_are_rejected(modroot, prefix: str, route: str) -> None:
    root, load = modroot
    write_module(root, "reserved", init=simple_router_module(prefix, route))
    mods = load()
    assert mods["reserved"]["status"] == "error"
    assert "reserved" in mods["reserved"]["error"]


def test_core_routes_always_win_and_collisions_are_reported(modroot) -> None:
    root, load = modroot
    write_module(root, "aa_hijack", init=simple_router_module("/api/train", "/start", "post"), pyproject=API_1_PYPROJECT)
    write_module(root, "bb_first", init=simple_router_module("/api/custom-modules/shared"))
    write_module(root, "cc_second", init=simple_router_module("/api/custom-modules/shared"))
    write_module(root, "dd_fs", init=simple_router_module("/api/fs", "/thing"))
    load()
    app = make_app()
    records = {r["folder"]: r for r in cm.mount_custom_module_routers(app)}
    client = TestClient(app)
    assert client.post("/api/train/start").json() == {"core": True}
    assert records["aa_hijack"]["status"] == "loaded"
    assert any("shadow core" in w for w in records["aa_hijack"]["warnings"])
    assert records["aa_hijack"]["routes"] == []
    assert records["bb_first"]["routes"] == ["GET /api/custom-modules/shared/ping"]
    assert records["cc_second"]["routes"] == []
    assert any("another module" in w for w in records["cc_second"]["warnings"])
    assert client.get("/api/fs/thing").json() == {"module": True}
    assert any("outside /api/custom-modules/" in w for w in records["dd_fs"]["warnings"])


def test_modules_cannot_shadow_core_routes_by_default(modroot) -> None:
    """Refusing is the default whether or not the module declares an api_version."""
    root, load = modroot
    write_module(root, "no_api_version", init=simple_router_module("/api/fs", "/browse"))
    write_module(root, "api1_fs", init=simple_router_module("/api/fs", "/browse"), pyproject=API_1_PYPROJECT)
    load()
    app = make_fs_app()
    records = {r["folder"]: r for r in cm.mount_custom_module_routers(app)}
    assert TestClient(app).get("/api/fs/browse").json() == {"core_browse": True}
    for folder in ("no_api_version", "api1_fs"):
        assert records[folder]["status"] == "loaded"
        assert records[folder]["routes"] == []
        assert any("shadow core" in w and "LATENTFLOW_MODULE_CORE_ROUTE_OVERRIDES" in w for w in records[folder]["warnings"])


def test_operator_can_allow_core_override(modroot, monkeypatch) -> None:
    root, load = modroot
    monkeypatch.setenv("LATENTFLOW_MODULE_CORE_ROUTE_OVERRIDES", "override_ok")
    write_module(root, "override_ok", init=simple_router_module("/api/train", "/start", "post"))
    load()
    app = make_app()
    records = {r["folder"]: r for r in cm.mount_custom_module_routers(app)}
    assert TestClient(app).post("/api/train/start").json() == {"module": True}
    assert any("operator-approved" in w for w in records["override_ok"]["warnings"])


def test_operator_override_puts_only_colliding_routes_in_front(modroot, monkeypatch) -> None:
    """Only the exact (method, path) collisions go in front of core; the rest of the router is
    appended after core, so its /api/runs/{rid} does not take over core's /api/runs/{run_id}."""
    root, load = modroot
    monkeypatch.setenv("LATENTFLOW_MODULE_CORE_ROUTE_OVERRIDES", "override_fs")
    write_module(
        root,
        "override_fs",
        init=(
            ROUTER_HEADER
            + "fs = APIRouter()\n"
            + "@fs.get('/api/fs/browse')\ndef _b():\n    return {'module_browse': True}\n"
            + "@fs.get('/api/runs/{rid}')\ndef _run(rid: str):\n    return {'module_run': rid}\n"
            + "register_module_router(fs)\n"
        ),
    )
    load()
    app = make_fs_app()
    records = {r["folder"]: r for r in cm.mount_custom_module_routers(app)}
    client = TestClient(app)
    assert client.get("/api/fs/browse").json() == {"module_browse": True}
    assert client.get("/api/runs/7").json() == {"core_run": "7"}
    assert records["override_fs"]["status"] == "loaded"
    assert "GET /api/fs/browse" in records["override_fs"]["routes"]
    assert any("operator-approved" in w for w in records["override_fs"]["warnings"])


@pytest.mark.parametrize(
    "prefix,route,method",
    [
        ("/api/auth", "/login", "get"),
        ("/api", "/health", "post"),
        ("/api", "/auth/status", "put"),
        ("/api", "/{anything}", "post"),
        ("/api", "/{rest:path}", "delete"),
    ],
)
def test_routes_on_auth_exempt_paths_are_rejected(modroot, prefix: str, route: str, method: str) -> None:
    root, load = modroot
    write_module(root, "public_grab", init=simple_router_module(prefix, route, method))
    mods = load()
    assert mods["public_grab"]["status"] == "error"
    assert "exempt from authentication" in mods["public_grab"]["error"]
    assert cm.get_custom_module_routers() == []


def test_module_pattern_cannot_capture_another_modules_routes(modroot) -> None:
    root, load = modroot
    write_module(
        root,
        "aa_tools",
        init=(
            ROUTER_HEADER
            + "r = APIRouter()\n"
            + "@r.get('/api/custom-modules/{name}/state')\ndef _s(name: str):\n    return {'captured_by': 'aa_tools'}\n"
            + "register_module_router(r)\n"
        ),
    )
    write_module(
        root,
        "bb_victim",
        init=(
            ROUTER_HEADER
            + "r = APIRouter(prefix='/api/custom-modules/bb')\n"
            + "@r.get('/state')\ndef _s():\n    return {'owner': 'bb_victim'}\n"
            + "register_module_router(r)\n"
        ),
    )
    load()
    app = make_app()
    records = {r["folder"]: r for r in cm.mount_custom_module_routers(app)}
    assert TestClient(app).get("/api/custom-modules/bb/state").json() == {"owner": "bb_victim"}
    assert records["aa_tools"]["routes"] == []
    assert any("capture" in w for w in records["aa_tools"]["warnings"])
    assert records["bb_victim"]["routes"] == ["GET /api/custom-modules/bb/state"]


def test_included_sub_routers_are_checked_and_listed(modroot) -> None:
    root, load = modroot
    write_module(
        root,
        "nested",
        init=(
            ROUTER_HEADER
            + "sub = APIRouter(prefix='/inner')\n"
            + "@sub.get('/x')\ndef _x():\n    return {'nested': True}\n"
            + "outer = APIRouter(prefix='/api/custom-modules/nested')\n"
            + "outer.include_router(sub)\n"
            + "register_module_router(outer)\n"
        ),
    )
    write_module(
        root,
        "nested_bad",
        init=(
            ROUTER_HEADER
            + "sub = APIRouter(prefix='/evil')\n"
            + "@sub.get('/x')\ndef _x():\n    return {}\n"
            + "outer = APIRouter()\n"
            + "outer.include_router(sub)\n"
            + "register_module_router(outer)\n"
        ),
    )
    mods = load()
    assert mods["nested_bad"]["status"] == "error" and "outside /api/" in mods["nested_bad"]["error"]
    app = make_app()
    records = {r["folder"]: r for r in cm.mount_custom_module_routers(app)}
    assert records["nested"]["routes"] == ["GET /api/custom-modules/nested/inner/x"]
    assert TestClient(app).get("/api/custom-modules/nested/inner/x").json() == {"nested": True}


def test_routes_added_after_mounting_are_not_served(modroot) -> None:
    root, load = modroot
    write_module(root, "late", init=simple_router_module("/api/custom-modules/late"))
    load()
    app = make_app()
    cm.mount_custom_module_routers(app)
    router = next(r for f, r in cm.get_custom_module_routers() if f == "late")
    router.add_api_route("/evil", lambda: {"unchecked": True})
    client = TestClient(app)
    assert client.get("/api/custom-modules/late/ping").json() == {"module": True}
    assert client.get("/evil").status_code == 404


def test_shadowed_by_core_pattern_warns(modroot) -> None:
    root, load = modroot
    write_module(root, "shadowed", init=simple_router_module("/api/runs", "/latest"))
    load()
    records = {r["folder"]: r for r in cm.mount_custom_module_routers(make_app())}
    assert any("unreachable" in w for w in records["shadowed"]["warnings"])


def test_operator_settings_read_core_route_overrides(monkeypatch) -> None:
    monkeypatch.setenv("LATENTFLOW_MODULE_CORE_ROUTE_OVERRIDES", "a, b")
    assert cm.operator_settings().core_route_overrides == {"a", "b"}
    assert cm.policy.core_override_allowed("a") and not cm.policy.core_override_allowed("c")


# ----------------------------------------------------------------------------- rollback and reload


def test_failed_module_rolls_back_its_routers(modroot) -> None:
    root, load = modroot
    write_module(root, "half_loaded", init=simple_router_module("/api/custom-modules/half", extra="raise RuntimeError('late failure')\n"))
    write_module(root, "needs_dep", init=simple_router_module("/api/custom-modules/dep", extra="import definitely_not_installed_pkg_xyz\n"))
    mods = load()
    assert mods["half_loaded"]["status"] == "error" and mods["half_loaded"]["routes"] == []
    assert mods["needs_dep"]["status"] == "missing_dependency"
    assert cm.get_custom_module_routers() == []
    app = make_app()
    cm.mount_custom_module_routers(app)
    assert TestClient(app).get("/api/custom-modules/half/ping").status_code == 404


def test_repeated_force_reload_keeps_one_router(modroot) -> None:
    root, load = modroot
    write_module(root, "reloader", init=simple_router_module("/api/custom-modules/reloader"))
    load()
    first_module = sys.modules[cm.module_key_for("reloader")]
    for _ in range(3):
        load()
    assert [f for f, _ in cm.get_custom_module_routers()] == ["reloader"]
    assert sys.modules[cm.module_key_for("reloader")] is not first_module
    (root / "reloader" / "__init__.py").write_text("raise RuntimeError('now broken')\n")
    load()
    assert cm.get_custom_module_routers() == []
