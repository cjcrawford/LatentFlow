"""Discovery and loading of custom modules: per-module isolation and rollback, folder names,
operator kill switches, dependency audit and optional install, version gating, reloads."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from custom_modules_helpers import make_app, modroot, write_module  # noqa: F401  (modroot is a fixture)
from latentflow.core import custom_modules as cm
from latentflow.core.custom_modules import install, templates


def test_bad_pyproject_tool_table_does_not_crash(modroot) -> None:
    root, load = modroot
    write_module(root, "tool_string", pyproject='[tool]\nlatentflow = "nope"\n')
    write_module(root, "broken_toml", pyproject="[project\nname = 'x'\n")
    write_module(root, "zz_ok", init="")
    mods = load()
    assert mods["tool_string"]["status"] == "loaded"
    assert mods["broken_toml"]["status"] == "loaded"
    assert any("Could not parse pyproject.toml" in w for w in mods["broken_toml"]["warnings"])
    assert mods["zz_ok"]["status"] == "loaded"


def test_any_per_module_exception_only_errors_that_module(modroot, monkeypatch) -> None:
    root, load = modroot
    write_module(root, "aa_exit", init="import sys\nsys.exit(3)\n")
    write_module(root, "bb_tpl", files={"templates/t.json": '{"nodes": []}'})
    write_module(root, "cc_ok", init="", files={"templates/t.json": '{"nodes": []}'})

    real = templates._stage_templates

    def flaky(mod_dir: Path, folder: str, mod_name: str) -> int:
        if folder == "bb_tpl":
            raise RuntimeError("template collection exploded")
        return real(mod_dir, folder, mod_name)

    monkeypatch.setattr(templates, "_stage_templates", flaky)
    mods = load()
    assert mods["aa_exit"]["status"] == "error"
    assert mods["bb_tpl"]["status"] == "error"
    assert "exploded" in mods["bb_tpl"]["error"]
    assert mods["cc_ok"]["status"] == "loaded"
    assert len(cm.get_custom_module_templates()) == 1


def test_failed_module_rolls_back_everything(modroot) -> None:
    root, load = modroot
    write_module(
        root,
        "half_loaded",
        init="raise RuntimeError('late failure')\n",
        files={
            "web/index.js": "export function setup() {}\n",
            "assets/half_node.svg": "<svg/>",
            "templates/t.json": '{"nodes": []}',
            "locales/pt.json": '{"nodes": {"half_node": "Meio"}}',
        },
    )
    mods = load()
    rec = mods["half_loaded"]
    assert rec["status"] == "error" and "late failure" in rec["error"]
    assert rec["web_entry"] == "" and rec["asset_types"] == []
    assert cm.get_custom_module_asset("half_node") is None
    assert cm.get_custom_module_templates() == []
    assert cm.get_custom_module_locales() == {}
    assert cm.resolve_custom_module_web_file("half_loaded", "index.js") is None
    assert cm.module_key_for("half_loaded") not in sys.modules
    assert TestClient(make_app()).get("/api/custom-modules/web/half_loaded/index.js").status_code == 404


def test_missing_dependency_rolls_back(modroot) -> None:
    root, load = modroot
    write_module(
        root,
        "needs_dep",
        init="import definitely_not_installed_pkg_xyz\n",
        files={"templates/t.json": '{"nodes": []}'},
    )
    mods = load()
    assert mods["needs_dep"]["status"] == "missing_dependency"
    assert "definitely_not_installed_pkg_xyz" in mods["needs_dep"]["error"]
    assert cm.get_custom_module_templates() == []


def test_folder_names_and_import_key_collisions(modroot) -> None:
    root, load = modroot
    write_module(root, "bad name", init="raise SystemExit('must not run')\n")
    write_module(root, "foo-bar", init="")
    write_module(root, "foo_bar", init="raise SystemExit('must not run')\n")
    write_module(root, "dotted.mod", init="")
    mods = load()
    assert mods["bad name"]["status"] == "error" and "Invalid module folder name" in mods["bad name"]["error"]
    assert mods["foo-bar"]["status"] == "loaded"
    assert mods["foo_bar"]["status"] == "error" and "same import name" in mods["foo_bar"]["error"]
    assert mods["dotted.mod"]["status"] == "loaded"
    assert "." not in cm.module_key_for("dotted.mod")


# ----------------------------------------------------------------------------- kill switches


def _marker_module(root: Path, folder: str) -> Path:
    marker = root.parent / f"{folder}.ran"
    write_module(
        root,
        folder,
        init=f"from pathlib import Path\nPath({str(marker)!r}).write_text('x')\n",
        files={"web/index.js": "export function setup() {}\n"},
    )
    return marker


def test_global_kill_switch(modroot, monkeypatch) -> None:
    root, load = modroot
    marker = _marker_module(root, "k_one")
    monkeypatch.setenv("LATENTFLOW_DISABLE_CUSTOM_MODULES", "true")
    mods = load()
    assert mods["k_one"]["status"] == "disabled" and mods["k_one"]["disabled_reason"]
    assert not marker.exists()
    assert cm.resolve_custom_module_web_file("k_one", "index.js") is None


def test_disabled_list_and_allowlist(modroot, monkeypatch) -> None:
    root, load = modroot
    m1, m2, m3 = (_marker_module(root, n) for n in ("k_a", "k_b", "k_c"))
    monkeypatch.setenv("LATENTFLOW_DISABLED_MODULES", "k_a, k_x")
    mods = load()
    assert mods["k_a"]["status"] == "disabled" and not m1.exists()
    assert mods["k_b"]["status"] == "loaded" and m2.exists()
    m2.unlink()
    m3.unlink()
    monkeypatch.delenv("LATENTFLOW_DISABLED_MODULES")
    monkeypatch.setenv("LATENTFLOW_MODULE_ALLOWLIST", "k_c")
    mods = load()
    assert mods["k_a"]["status"] == "disabled" and mods["k_b"]["status"] == "disabled"
    assert mods["k_c"]["status"] == "loaded" and m3.exists() and not m2.exists()
    assert cm.resolve_custom_module_web_file("k_b", "index.js") is None
    assert cm.resolve_custom_module_web_file("k_c", "index.js") is not None


def test_operator_settings_read_every_env_var(monkeypatch) -> None:
    for var, value in {
        "LATENTFLOW_DISABLE_CUSTOM_MODULES": "yes",
        "LATENTFLOW_DISABLED_MODULES": " a, b ,,",
        "LATENTFLOW_MODULE_ALLOWLIST": "c",
        "LATENTFLOW_AUTO_INSTALL_MODULES": "1",
        "LATENTFLOW_MODULE_REQUIRE_HASHES": "on",
        "LATENTFLOW_MODULE_ALLOW_PIP_OPTIONS": "TRUE",
    }.items():
        monkeypatch.setenv(var, value)
    s = cm.operator_settings()
    assert s.disable_all and s.auto_install and s.require_hashes and s.allow_pip_options
    assert s.disabled_modules == {"a", "b"} and s.allowlist == {"c"}
    monkeypatch.setenv("LATENTFLOW_DISABLE_CUSTOM_MODULES", "false")
    assert cm.operator_settings().disable_all is False


# ----------------------------------------------------------------------------- dependencies


def test_declared_dependencies_are_exposed(modroot) -> None:
    root, load = modroot
    write_module(
        root,
        "deps",
        pyproject='[project]\nname = "deps"\ndependencies = ["einops>=0.8"]\n',
        files={"requirements.txt": "# comment\n\nnumpy==2.0 --hash=sha256:abc\nrequests\n"},
    )
    rec = load()["deps"]
    assert rec["declared_dependencies"] == {
        "pyproject": ["einops>=0.8"],
        "requirements_txt": ["numpy==2.0 --hash=sha256:abc", "requests"],
    }
    assert rec["install"] is None


def test_failed_install_is_surfaced(modroot, monkeypatch) -> None:
    root, load = modroot
    write_module(root, "inst", init="", files={"requirements.txt": "nope-pkg\n"})
    calls: list[list[str]] = []

    def fake_run(cmd, **kw):
        calls.append(cmd)
        return subprocess.CompletedProcess(cmd, 1, stdout="", stderr="No matching distribution")

    monkeypatch.setattr(install.subprocess, "run", fake_run)
    monkeypatch.setenv("LATENTFLOW_AUTO_INSTALL_MODULES", "true")
    monkeypatch.setenv("LATENTFLOW_MODULE_REQUIRE_HASHES", "true")
    rec = load()["inst"]
    assert rec["status"] == "loaded"
    assert rec["install"]["ok"] is False and rec["install"]["returncode"] == 1
    assert "No matching distribution" in rec["install"]["error"]
    assert any("dependency install failed" in w for w in rec["warnings"])
    assert "--require-hashes" in calls[0]


def test_pip_options_are_refused_and_core_is_constrained(modroot, monkeypatch, tmp_path) -> None:
    root, load = modroot
    write_module(root, "inst_idx", init="", files={"requirements.txt": "--extra-index-url https://evil.example/simple\nrequests\n"})
    write_module(root, "inst_ok", init="", files={"requirements.txt": "requests==2.32.3 \\\n    --hash=sha256:abc\n"})
    calls: list[list[str]] = []

    def fake_run(cmd, **kw):
        calls.append(list(cmd))
        return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

    constraints = tmp_path / "core-constraints.txt"

    def fake_constraints() -> Path:
        constraints.write_text("fastapi==0.0.0\n")
        return constraints

    monkeypatch.setattr(install.subprocess, "run", fake_run)
    monkeypatch.setattr(install, "_write_core_constraints", fake_constraints)
    monkeypatch.setenv("LATENTFLOW_AUTO_INSTALL_MODULES", "true")
    mods = load()
    assert "--extra-index-url" in mods["inst_idx"]["install"]["error"]
    assert mods["inst_idx"]["status"] == "loaded"
    assert len(calls) == 1  # only inst_ok reached pip
    assert calls[0][calls[0].index("-c") + 1] == str(constraints)
    assert mods["inst_ok"]["install"]["ok"] is True
    assert not constraints.exists()  # temporary constraints file removed after the install


def test_install_timeout_and_crash_never_raise(modroot, monkeypatch) -> None:
    root, load = modroot
    write_module(root, "inst_t", init="", files={"requirements.txt": "x\n"})
    monkeypatch.setenv("LATENTFLOW_AUTO_INSTALL_MODULES", "true")

    def timeout(cmd, **kw):
        raise subprocess.TimeoutExpired(cmd, 300)

    monkeypatch.setattr(install.subprocess, "run", timeout)
    rec = load()["inst_t"]
    assert rec["status"] == "loaded" and "timed out" in rec["install"]["error"]

    def crash(cmd, **kw):
        raise OSError("no pip")

    monkeypatch.setattr(install.subprocess, "run", crash)
    rec = load()["inst_t"]
    assert rec["status"] == "loaded" and "no pip" in rec["install"]["error"]
    assert rec["install"]["require_hashes"] is False


# ----------------------------------------------------------------------------- versioning


@pytest.mark.parametrize(
    "tool,status",
    [
        ('api_version = "1"\nrequires_latentflow = ">=1.0"', "loaded"),
        ("api_version = 1", "loaded"),
        ('requires_latentflow = ">=999.0"', "incompatible"),
        ('requires_latentflow = ">=1.0,<1.0"', "incompatible"),
        ('requires_latentflow = "~=1.0"', "incompatible"),
        ('api_version = "2"', "incompatible"),
        ('api_version = "1.9"', "incompatible"),
    ],
)
def test_compatibility_gate(modroot, tool: str, status: str) -> None:
    root, load = modroot
    marker = root.parent / "compat.ran"
    write_module(
        root,
        "compat",
        init=f"from pathlib import Path\nPath({str(marker)!r}).write_text('x')\n",
        pyproject=f"[project]\nname = 'compat'\n\n[tool.latentflow]\n{tool}\n",
    )
    rec = load()["compat"]
    assert rec["status"] == status
    assert marker.exists() == (status == "loaded")
    if status == "incompatible":
        assert rec["error"]


def test_version_satisfies() -> None:
    assert cm.version_satisfies("1.0.20", ">=1.0.20")[0]
    assert cm.version_satisfies("1.0.20", ">1.0.3,<2")[0]
    assert not cm.version_satisfies("1.0.20", ">=1.0.21")[0]
    assert cm.version_satisfies("1.0.20", "==1.0.20")[0]
    assert not cm.version_satisfies("1.0.20", "!=1.0.20")[0]
    assert not cm.version_satisfies("1.0.20", "banana")[0]
    assert cm.version_satisfies("1.0", ">=1.0.0")[0]


# ----------------------------------------------------------------------------- reload


def test_repeated_force_reload_is_clean(modroot) -> None:
    root, load = modroot
    write_module(
        root,
        "reloader",
        init="",
        files={
            "templates/t.json": '{"nodes": []}',
            "locales/pt.json": '{"nodes": {"a": "b"}}',
            "assets/reload_node.svg": "<svg/>",
            "web/index.js": "export function setup() {}\n",
        },
    )

    def snapshot() -> tuple:
        return (
            len(cm.get_custom_module_templates()),
            dict(cm.get_custom_module_locales()),
            cm.get_custom_module_asset("reload_node"),
            len(cm.get_loaded_custom_modules()),
            cm.get_loaded_custom_modules()[0]["warnings"],
        )

    load()
    first = snapshot()
    first_module = sys.modules[cm.module_key_for("reloader")]
    for _ in range(3):
        load()
    assert snapshot() == first
    assert sys.modules[cm.module_key_for("reloader")] is not first_module
    (root / "reloader" / "__init__.py").write_text("raise RuntimeError('now broken')\n")
    load()
    assert cm.get_custom_module_templates() == [] and cm.get_custom_module_asset("reload_node") is None
    assert cm.module_key_for("reloader") not in sys.modules


def test_reset_state_leaves_an_empty_registry(modroot) -> None:
    root, load = modroot
    write_module(root, "one", init="", files={"templates/t.json": '{"nodes": []}'})
    load()
    cm._reset_state()
    assert cm.get_loaded_custom_modules() == [] and cm.get_custom_module_templates() == []
    # Not initialized any more: the next call discovers again instead of returning the empty list.
    assert [r["folder"] for r in cm.discover_and_load_custom_modules()] == ["one"]
