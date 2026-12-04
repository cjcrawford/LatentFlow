"""A module's data files and the core /api/custom-modules* endpoints: templates and locales
validation, asset / web serving headers, path checks and symlinks, the listing payload."""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from custom_modules_helpers import make_app, modroot, write_module  # noqa: F401  (modroot is a fixture)
from latentflow.core import custom_modules as cm


def test_web_files_assets_and_listing_are_served(modroot) -> None:
    root, load = modroot
    write_module(
        root,
        "sample_plugin",
        pyproject='[project]\nname = "sample-plugin"\nversion = "0.2.0"\ndescription = "Test plugin"\n',
        init="",
        files={
            "web/index.js": "export function setup(api) {}\n",
            "web/panel.html": "<div>Sample Panel</div>\n",
            "assets/sample_test_node.svg": "<svg></svg>\n",
        },
    )
    rec = load()["sample_plugin"]
    assert rec["status"] == "loaded"
    assert rec["name"] == "sample-plugin" and rec["version"] == "0.2.0"
    assert rec["web_entry"] == "/api/custom-modules/web/sample_plugin/index.js"
    assert rec["asset_types"] == ["sample_test_node"]

    client = TestClient(make_app())
    js_res = client.get("/api/custom-modules/web/sample_plugin/index.js")
    assert js_res.status_code == 200
    assert "export function setup" in js_res.text
    assert "javascript" in js_res.headers["content-type"]

    html_res = client.get("/api/custom-modules/web/sample_plugin/panel.html")
    assert html_res.status_code == 200
    assert "Sample Panel" in html_res.text
    assert html_res.headers["content-security-policy"] == cm.WEB_HTML_CSP

    asset_res = client.get("/api/custom-modules/asset/sample_test_node")
    assert asset_res.status_code == 200
    assert asset_res.headers["x-content-type-options"] == "nosniff"

    payload = client.get("/api/custom-modules").json()
    assert payload["asset_types"] == ["sample_test_node"]
    assert [m["folder"] for m in payload["modules"]] == ["sample_plugin"]

    # Reject path traversal outside the module's web/ directory
    assert cm.resolve_custom_module_web_file("sample_plugin", "../pyproject.toml") is None
    assert client.get("/api/custom-modules/web/sample_plugin/../pyproject.toml").status_code == 404


def test_payload_has_api_version(modroot) -> None:
    root, load = modroot
    load()
    body = TestClient(make_app()).get("/api/custom-modules").json()
    assert body["api_version"] == cm.PLUGIN_API_VERSION == "1.0"
    assert set(cm.PAYLOAD_KEYS) <= set(body)


# ----------------------------------------------------------------------------- data files


def test_malformed_templates_are_skipped(modroot) -> None:
    from latentflow.core.availability import annotate_template

    root, load = modroot
    write_module(
        root,
        "tpls",
        files={
            "templates/a_missing_keys.json": '{"nodes": [{"foo": 1}]}',
            "templates/b_nodes_scalar.json": '{"nodes": 5}',
            "templates/c_bad_params.json": '{"nodes": [{"id": "n", "type": "t", "params": []}]}',
            "templates/d_list.json": "[1, 2]",
            "templates/e_good.json": (
                '{"id": "good", "name": "Good", "nodes": [{"id": "n1", "type": "dataset_loader", "params": {}}], "edges": []}'
            ),
        },
    )
    rec = load()["tpls"]
    assert rec["status"] == "loaded"
    templates = cm.get_custom_module_templates()
    assert [t["id"] for t in templates] == ["good"]
    assert rec["templates_loaded"] == 1
    assert len([w for w in rec["warnings"] if "template" in w and "ignored" in w]) == 4
    for tpl in templates:
        annotate_template(tpl)  # what GET /api/templates does; must not raise


def test_locales_keep_only_string_values(modroot) -> None:
    import latentflow.nodes  # noqa: F401  (registers core node types such as dataset_loader)

    root, load = modroot
    write_module(
        root,
        "locs",
        files={
            "locales/en.json": (
                '{"nodes": {"dataset_loader": {"title": "Hijacked"}, "locs_node": {"title": 5, "desc": "ok"},'
                ' "other_node": "flat string", "mapper_node": {"title": "T", "description": "D"}},'
                ' "ports": {"Media": {"a": 1}, "Locs Out": "Saida"}, "params": {"P": ["x"], "Q": "R"}}'
            ),
            "locales/de.json": '{"nodes": {"dataset_loader": {"title": "Datensatz"}}}',
        },
    )
    rec = load()["locs"]
    assert rec["status"] == "loaded"
    locales = cm.get_custom_module_locales()
    assert locales["en"]["nodes"] == {"locs_node": {"desc": "ok"}, "mapper_node": {"title": "T", "description": "D"}}
    assert locales["en"]["ports"] == {"Locs Out": "Saida"}
    assert locales["en"]["params"] == {"Q": "R"}
    assert locales["de"]["nodes"] == {"dataset_loader": {"title": "Datensatz"}}
    assert any("cannot relabel core nodes" in w for w in rec["warnings"])
    assert any("malformed" in w for w in rec["warnings"])


def test_first_module_wins_assets_and_locale_keys(modroot) -> None:
    root, load = modroot
    write_module(root, "aa_first", files={"assets/shared_node.svg": "<svg/>", "locales/pt.json": '{"ports": {"X": "Primeiro"}}'})
    write_module(root, "bb_second", files={"assets/shared_node.svg": "<svg/>", "locales/pt.json": '{"ports": {"X": "Segundo"}}'})
    mods = load()
    assert mods["aa_first"]["asset_types"] == ["shared_node"]
    assert mods["bb_second"]["asset_types"] == []
    assert cm.get_custom_module_asset("shared_node").is_relative_to(root / "aa_first")
    assert cm.get_custom_module_locales()["pt"]["ports"] == {"X": "Primeiro"}
    assert any("already provided" in w for w in mods["bb_second"]["warnings"])


# ----------------------------------------------------------------------------- serving


def test_static_headers(modroot) -> None:
    root, load = modroot
    write_module(
        root,
        "static_mod",
        init="",
        files={
            "assets/static_node.svg": "<svg xmlns='http://www.w3.org/2000/svg'><script>alert(1)</script></svg>",
            "web/index.js": "export function setup() {}\n",
            "web/panel.html": "<p>x</p>",
            "web/icon.svg": "<svg/>",
        },
    )
    load()
    client = TestClient(make_app())
    asset = client.get("/api/custom-modules/asset/static_node")
    assert asset.status_code == 200
    assert asset.headers["x-content-type-options"] == "nosniff"
    assert asset.headers["content-security-policy"] == cm.ASSET_CSP
    assert asset.headers["content-type"].startswith("image/svg+xml")
    js = client.get("/api/custom-modules/web/static_mod/index.js")
    assert js.headers["x-content-type-options"] == "nosniff"
    assert "javascript" in js.headers["content-type"]
    assert "content-security-policy" not in js.headers
    html = client.get("/api/custom-modules/web/static_mod/panel.html")
    assert html.headers["content-security-policy"] == cm.WEB_HTML_CSP
    assert "allow-same-origin" not in html.headers["content-security-policy"]
    svg = client.get("/api/custom-modules/web/static_mod/icon.svg")
    assert svg.headers["content-security-policy"] == cm.ASSET_CSP


def _symlink(link: Path, target: Path) -> None:
    try:
        link.parent.mkdir(parents=True, exist_ok=True)
        os.symlink(target, link)
    except (OSError, NotImplementedError):
        pytest.skip("symlinks not supported")


def test_symlinks_leaving_the_module_are_ignored(modroot, tmp_path) -> None:
    root, load = modroot
    secret_dir = tmp_path / "outside"
    secret_dir.mkdir()
    (secret_dir / "secret.svg").write_text("<svg>secret</svg>")
    (secret_dir / "secret.json").write_text('{"nodes": [], "name": "leak"}')
    (secret_dir / "pt.json").write_text('{"nodes": {"leak": "vazou"}}')
    (secret_dir / "secret.js").write_text("leak")
    mod = write_module(root, "linky", init="", files={"web/index.js": "export function setup() {}\n"})
    _symlink(mod / "assets" / "leak_node.svg", secret_dir / "secret.svg")
    _symlink(mod / "templates" / "leak.json", secret_dir / "secret.json")
    _symlink(mod / "locales" / "pt.json", secret_dir / "pt.json")
    _symlink(mod / "web" / "leak.js", secret_dir / "secret.js")
    mod2 = write_module(root, "linky_dir", init="")
    _symlink(mod2 / "assets", secret_dir)
    load()
    assert cm.get_custom_module_asset("leak_node") is None
    assert cm.get_custom_module_asset("secret") is None
    assert cm.get_custom_module_templates() == []
    assert cm.get_custom_module_locales() == {}
    assert cm.resolve_custom_module_web_file("linky", "leak.js") is None
    assert cm.resolve_custom_module_web_file("linky", "index.js") is not None
