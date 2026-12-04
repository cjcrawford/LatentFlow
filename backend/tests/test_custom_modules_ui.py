"""UI extensions: UIExtensionSpec validation, URL normalisation, [tool.latentflow.ui], id
ownership, rollback with the module, and the payload / record keys they add."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from custom_modules_helpers import make_app, modroot, write_module  # noqa: F401  (modroot is a fixture)
from latentflow.core import custom_modules as cm
from latentflow.core.custom_modules import ui

UI_HEADER = (
    "from fastapi import APIRouter\n"
    "from latentflow.core.custom_modules import UIExtensionSpec, register_module_router, register_ui_extension\n"
)


def router_module(prefix: str, extra: str = "") -> str:
    return (
        UI_HEADER
        + f"router = APIRouter(prefix={prefix!r})\n"
        + "@router.get('/ping')\n"
        + "def _h():\n    return {'module': True}\n"
        + "register_module_router(router)\n"
        + extra
    )


def test_custom_module_router_ui_extension_and_web_assets(modroot) -> None:
    root, load = modroot
    write_module(
        root,
        "sample_ui_plugin",
        pyproject=(
            '[project]\nname = "sample-ui-plugin"\nversion = "0.2.0"\ndescription = "Test UI plugin"\n\n'
            '[[tool.latentflow.ui]]\nid = "sample_settings"\ntitle = "Sample Settings"\nslot = "settings"\npanel = "panel.html"\n'
        ),
        files={
            "web/index.js": "export function setup(api) { api.registerTopBarAction({ id: 'sample_btn', label: 'Sample' }); }\n",
            "web/panel.html": "<div>Sample Panel</div>\n",
            "assets/sample_test_node.svg": "<svg></svg>\n",
        },
        init=(
            UI_HEADER
            + "router = APIRouter(prefix='/api/custom-modules/sample-ui')\n\n"
            + "@router.get('/hello')\n"
            + "def say_hello():\n"
            + "    return {'hello': 'world'}\n\n"
            + "register_module_router(router)\n"
            + "register_ui_extension(UIExtensionSpec(id='sample_btn', title='Sample Action', icon='sparkles', accent='#38bdf8'))\n"
        ),
    )
    loaded = list(load().values())
    assert len(loaded) == 1
    rec = loaded[0]
    assert rec["status"] == "loaded"
    assert rec["web_entry"] == "/api/custom-modules/web/sample_ui_plugin/index.js"
    assert rec["asset_types"] == ["sample_test_node"]
    assert {e["id"] for e in rec["ui_extensions"]} == {"sample_settings", "sample_btn"}
    settings_ext = next(e for e in rec["ui_extensions"] if e["id"] == "sample_settings")
    assert settings_ext["panel_url"] == "/api/custom-modules/web/sample_ui_plugin/panel.html"

    # Real core endpoints + real mount logic (the same functions main.py calls)
    test_app = make_app()
    cm.mount_custom_module_routers(test_app)
    client = TestClient(test_app)
    assert client.get("/api/custom-modules/sample-ui/hello").json() == {"hello": "world"}
    payload = client.get("/api/custom-modules").json()
    assert payload["asset_types"] == ["sample_test_node"]
    assert {e["id"] for e in payload["ui_extensions"]} == {"sample_settings", "sample_btn"}
    assert "ui_extensions" in cm.PAYLOAD_KEYS and "ui_extensions" in cm.RECORD_KEYS


def test_bad_pyproject_ui_values_do_not_crash(modroot) -> None:
    root, load = modroot
    write_module(root, "ui_scalar", pyproject='[tool.latentflow]\nui = 5\n')
    write_module(
        root,
        "ui_bad_fields",
        pyproject='[[tool.latentflow.ui]]\nid = "bad_fields"\ntitle = "Bad"\nnode_types = 5\nmax_width = 7\n',
    )
    write_module(root, "ui_tool_string", pyproject='[tool]\nlatentflow = "nope"\n')
    write_module(root, "zz_ok", init=router_module("/api/custom-modules/zz"))
    mods = load()
    assert mods["ui_scalar"]["status"] == "loaded"
    assert mods["ui_scalar"]["warnings"]
    assert mods["ui_bad_fields"]["status"] == "loaded"
    ext = mods["ui_bad_fields"]["ui_extensions"][0]
    assert ext["node_types"] == [] and ext["max_width"] == cm.DEFAULT_MAX_WIDTH
    assert mods["ui_tool_string"]["status"] == "loaded"
    assert mods["zz_ok"]["status"] == "loaded"


def test_include_router_failure_drops_ui_extensions(modroot) -> None:
    root, load = modroot
    write_module(root, "boom_mount", init=router_module("/api/custom-modules/boom",
                 extra="register_ui_extension(UIExtensionSpec(id='boom_btn', title='Boom'))\n"))
    load()
    app = make_app()
    real_include = app.include_router

    def include(router, *a, **kw):
        if any(str(getattr(r, "path", "")).startswith("/api/custom-modules/boom") for r in router.routes):
            raise RuntimeError("include exploded")
        return real_include(router, *a, **kw)

    app.include_router = include  # type: ignore[method-assign]
    records = {r["folder"]: r for r in cm.mount_custom_module_routers(app)}
    assert records["boom_mount"]["status"] == "error"
    assert records["boom_mount"]["ui_extensions"] == []
    assert all(e["module_folder"] != "boom_mount" for e in cm.get_custom_module_ui_extensions())


def test_router_policy_failure_drops_ui_extensions(modroot) -> None:
    root, load = modroot
    write_module(root, "outside", init=router_module("/evil", extra="register_ui_extension(UIExtensionSpec(id='outside_btn', title='X'))\n"))
    mods = load()
    assert mods["outside"]["status"] == "error"
    assert mods["outside"]["ui_extensions"] == []
    assert cm.get_custom_module_ui_extensions() == []


def test_failed_module_rolls_back_ui_extensions(modroot) -> None:
    root, load = modroot
    write_module(
        root,
        "half_loaded",
        init=UI_HEADER + "register_ui_extension(UIExtensionSpec(id='half_btn', title='Half'))\nraise RuntimeError('late failure')\n",
        pyproject='[[tool.latentflow.ui]]\nid = "half_decl"\ntitle = "Declared"\n',
    )
    rec = load()["half_loaded"]
    assert rec["status"] == "error" and rec["ui_extensions"] == []
    assert cm.get_custom_module_ui_extensions() == []


def test_cross_module_ui_hijack_is_rejected(modroot) -> None:
    root, load = modroot
    write_module(root, "aa_owner", init=UI_HEADER + "register_ui_extension(UIExtensionSpec(id='shared_id', title='Owner'))\n"
                 "register_ui_extension(UIExtensionSpec(id='shared_id', title='Owner v2'))\n")
    write_module(root, "bb_thief", init=UI_HEADER + "register_ui_extension(UIExtensionSpec(id='shared_id', title='Thief', module_folder='aa_owner'))\n"
                 "register_ui_extension(UIExtensionSpec(id='thief_own', title='Mine', module_folder='aa_owner'))\n")
    mods = load()
    exts = {e["id"]: e for e in cm.get_custom_module_ui_extensions()}
    assert exts["shared_id"]["title"] == "Owner v2"
    assert exts["shared_id"]["module_folder"] == "aa_owner"
    assert exts["thief_own"]["module_folder"] == "bb_thief"
    warnings = " ".join(mods["bb_thief"]["warnings"])
    assert "already owned" in warnings and "ignoring module_folder" in warnings
    assert [e["id"] for e in mods["aa_owner"]["ui_extensions"]] == ["shared_id"]


def test_ui_extensions_list_survives_reload(modroot) -> None:
    root, load = modroot
    write_module(root, "reloader", init=UI_HEADER + "register_ui_extension(UIExtensionSpec(id='reloader_btn', title='R'))\n")
    load()
    for _ in range(3):
        load()
    assert [e["id"] for e in cm.get_custom_module_ui_extensions()] == ["reloader_btn"]
    (root / "reloader" / "__init__.py").write_text("raise RuntimeError('now broken')\n")
    load()
    assert cm.get_custom_module_ui_extensions() == []


# ----------------------------------------------------------------------------- spec validation


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("panel.html", "/api/custom-modules/web/mymod/panel.html"),
        ("./panel.html", "/api/custom-modules/web/mymod/panel.html"),
        ("./sub/p.html?x=1", "/api/custom-modules/web/mymod/sub/p.html?x=1"),
        ("/api/custom-modules/web/mymod/p.html", "/api/custom-modules/web/mymod/p.html"),
        ("..panel.html", "/api/custom-modules/web/mymod/..panel.html"),
    ],
)
def test_url_normalisation_ok(raw: str, expected: str) -> None:
    assert ui._normalize_module_url(raw, "mymod", allow_external=False) == (expected, None)


@pytest.mark.parametrize(
    "raw",
    [
        "javascript:alert(1)",
        "JaVaScRiPt:alert(1)",
        "data:text/html,<script>alert(1)</script>",
        "vbscript:x",
        "http://evil.example/p.html",
        "https://evil.example/p.html",
        "//evil.example/p.html",
        "/api/custom-modules/web/othermod/p.html",
        "/api/train/start",
        "../pyproject.toml",
        "./../x.html",
        "a/../../x.html",
        "a/%2e%2e/x.html",
        "a\\b.html",
        "a//b.html",
    ],
)
def test_url_normalisation_rejects(raw: str) -> None:
    url, err = ui._normalize_module_url(raw, "mymod", allow_external=False)
    assert url == "" and err


def test_external_panels_require_operator_flag(modroot, monkeypatch) -> None:
    spec = cm.UIExtensionSpec(id="ext", title="Ext", panel_url="https://example.com/p")
    clean, notes = ui._sanitize_ui_spec(spec, "m")
    assert clean is None and notes
    monkeypatch.setenv("LATENTFLOW_ALLOW_EXTERNAL_PANELS", "true")
    clean, _ = ui._sanitize_ui_spec(spec, "m")
    assert clean is not None and clean.panel_url == "https://example.com/p"
    script = cm.UIExtensionSpec(id="ext", title="Ext", script_url="https://example.com/x.js")
    assert ui._sanitize_ui_spec(script, "m")[0] is None


def test_field_validation() -> None:
    clean, notes = ui._sanitize_ui_spec(
        cm.UIExtensionSpec(id="ok", title="T" * 500, accent="red;background:url(x)", max_width="calc(100% - 1px)",
                           icon="<img>", node_types=["a", 3, "b"]),
        "m",
    )
    assert clean is not None
    assert clean.accent == cm.DEFAULT_ACCENT and clean.max_width == cm.DEFAULT_MAX_WIDTH and clean.icon == cm.DEFAULT_ICON
    assert len(clean.title) <= 80 and clean.node_types == ["a", "b"] and len(notes) == 3
    assert ui._sanitize_ui_spec(cm.UIExtensionSpec(id="ok", title="T", accent="#abc", max_width="860px"), "m")[0].accent == "#abc"
    assert ui._sanitize_ui_spec(cm.UIExtensionSpec(id="ok", title="T", slot="sidebar"), "m")[0] is None
    assert ui._sanitize_ui_spec(cm.UIExtensionSpec(id="x" * 65, title="T"), "m")[0] is None
    assert ui._sanitize_ui_spec(cm.UIExtensionSpec(id="bad id", title="T"), "m")[0] is None
    assert ui._sanitize_ui_spec(cm.UIExtensionSpec(id="ok", title=""), "m")[0] is None


def test_pyproject_panel_paths_are_validated(modroot) -> None:
    root, load = modroot
    write_module(
        root,
        "paneled",
        pyproject=(
            '[[tool.latentflow.ui]]\nid = "good"\ntitle = "Good"\npanel = "./panel.html"\n'
            '[[tool.latentflow.ui]]\nid = "evil"\ntitle = "Evil"\npanel = "javascript:alert(1)"\n'
            '[[tool.latentflow.ui]]\nid = "escape"\ntitle = "Escape"\npanel = "../../x.html"\n'
        ),
        files={"web/panel.html": "<p>hi</p>"},
    )
    mods = load()
    exts = {e["id"]: e for e in mods["paneled"]["ui_extensions"]}
    assert set(exts) == {"good"}
    assert exts["good"]["panel_url"] == "/api/custom-modules/web/paneled/panel.html"
    assert len([w for w in mods["paneled"]["warnings"] if "rejected" in w]) == 2


def test_operator_settings_read_external_panels(monkeypatch) -> None:
    monkeypatch.delenv("LATENTFLOW_ALLOW_EXTERNAL_PANELS", raising=False)
    assert cm.operator_settings().allow_external_panels is False
    monkeypatch.setenv("LATENTFLOW_ALLOW_EXTERNAL_PANELS", "true")
    assert cm.operator_settings().allow_external_panels is True
