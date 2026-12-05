"""Operator settings: kill switches and the hardened optional dependency install. pip never runs."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from custom_modules_helpers import make_app, modroot, write_module  # noqa: F401  (modroot is a fixture)
from fastapi.testclient import TestClient
from latentflow.core import custom_modules as cm
from latentflow.core.custom_modules import install

_RAISE = "raise RuntimeError('must not run')\n"
_FILES = {
    "requirements.txt": "somepkg==1.0\n",
    "templates/t.json": '{"id": "t", "nodes": []}',
    "locales/pt.json": '{"nodes": {"x": {"title": "X"}}}',
    "assets/x_node.svg": "<svg/>",
}


@pytest.fixture
def pip_calls(monkeypatch: pytest.MonkeyPatch) -> list[list[str]]:
    """Records every subprocess.run the installer makes; answers with returncode 0."""
    calls: list[list[str]] = []

    def fake_run(cmd, **kwargs):
        calls.append(list(cmd))
        return subprocess.CompletedProcess(cmd, 0, "", "")

    monkeypatch.setattr(install.subprocess, "run", fake_run)
    return calls


def _assert_skipped(rec: dict, reason_part: str) -> None:
    assert rec["status"] == "disabled" and reason_part in rec["error"]
    assert (rec["templates_loaded"], rec["locales_loaded"], rec["assets_loaded"]) == (0, 0, 0)
    assert rec["install_error"] is None


def test_defaults_load_everything_and_never_install(modroot, pip_calls) -> None:
    root, load = modroot
    write_module(root, "aa", init="", files=_FILES)
    rec = load()["aa"]
    assert rec["status"] == "loaded" and rec["error"] is None
    assert (rec["templates_loaded"], rec["locales_loaded"], rec["assets_loaded"]) == (1, 1, 1)
    assert rec["requirements"] == ["somepkg==1.0"] and rec["install_error"] is None
    assert pip_calls == []


def test_disable_all_skips_every_module_but_lists_it(modroot, pip_calls, monkeypatch) -> None:
    root, load = modroot
    write_module(root, "aa", init=_RAISE, files=_FILES)
    write_module(root, "bb", init=_RAISE)
    monkeypatch.setenv("LATENTFLOW_AUTO_INSTALL_MODULES", "true")
    monkeypatch.setenv("LATENTFLOW_DISABLE_CUSTOM_MODULES", "true")
    mods = load()
    for folder in ("aa", "bb"):
        _assert_skipped(mods[folder], "LATENTFLOW_DISABLE_CUSTOM_MODULES")
    assert mods["aa"]["requirements"] == ["somepkg==1.0"]  # still listed for audit
    assert pip_calls == []
    assert cm.get_custom_module_templates() == [] and cm.get_custom_module_locales() == {}
    assert cm.get_custom_module_asset("x_node") is None
    body = TestClient(make_app()).get("/api/custom-modules").json()
    assert {m["folder"]: m["status"] for m in body["modules"]} == {"aa": "disabled", "bb": "disabled"}


def test_disabled_list_and_allowlist(modroot, monkeypatch) -> None:
    root, load = modroot
    write_module(root, "aa", init="")
    write_module(root, "bb", init=_RAISE, files=_FILES)
    write_module(root, "cc", init=_RAISE)
    monkeypatch.setenv("LATENTFLOW_DISABLED_MODULES", " bb ,zz")
    mods = load()
    assert mods["aa"]["status"] == "loaded" and mods["cc"]["status"] == "error"
    _assert_skipped(mods["bb"], "LATENTFLOW_DISABLED_MODULES")
    assert cm.get_custom_module_templates() == []

    monkeypatch.delenv("LATENTFLOW_DISABLED_MODULES")
    monkeypatch.setenv("LATENTFLOW_MODULE_ALLOWLIST", "aa")
    mods = load()
    assert mods["aa"]["status"] == "loaded"
    for folder in ("bb", "cc"):
        _assert_skipped(mods[folder], "LATENTFLOW_MODULE_ALLOWLIST")


def test_disabled_module_router_is_never_registered(modroot, monkeypatch) -> None:
    root, load = modroot
    write_module(root, "aa", init=(
        "from fastapi import APIRouter\nfrom latentflow.core.custom_modules import register_module_router\n"
        "r = APIRouter(prefix='/api/custom-modules/aa')\n@r.get('/ping')\ndef ping():\n    return {}\n"
        "register_module_router(r)\n"
    ))
    monkeypatch.setenv("LATENTFLOW_DISABLED_MODULES", "aa")
    load()
    app = make_app()
    cm.mount_custom_module_routers(app)
    assert TestClient(app).get("/api/custom-modules/aa/ping").status_code == 404


def test_auto_install_runs_the_same_pip_command(modroot, pip_calls, monkeypatch) -> None:
    root, load = modroot
    mod = write_module(root, "aa", init="", files={"requirements.txt": "somepkg==1.0 --hash=sha256:ab  # pinned\n"})
    write_module(root, "no_init", files={"requirements.txt": "x\n"})  # no __init__.py: never installed
    monkeypatch.setenv("LATENTFLOW_AUTO_INSTALL_MODULES", "true")
    rec = load()["aa"]
    assert rec["status"] == "loaded" and rec["install_error"] is None
    assert pip_calls == [[install.sys.executable, "-m", "pip", "install", "-q", "-r", str(mod / "requirements.txt")]]

    pip_calls.clear()
    monkeypatch.setenv("LATENTFLOW_MODULE_REQUIRE_HASHES", "true")
    load()
    assert pip_calls[0][:6] == [install.sys.executable, "-m", "pip", "install", "-q", "--require-hashes"]


def test_failed_install_is_recorded_and_the_module_still_imports(modroot, monkeypatch) -> None:
    root, load = modroot
    write_module(root, "aa", init="", files={"requirements.txt": "nope\n"})
    write_module(root, "bb", init="", files={"requirements.txt": "slow\n"})
    monkeypatch.setenv("LATENTFLOW_AUTO_INSTALL_MODULES", "true")

    def fake_run(cmd, **kwargs):
        if cmd[-1].endswith(str(Path("bb", "requirements.txt"))):
            raise subprocess.TimeoutExpired(cmd, 300)
        return subprocess.CompletedProcess(cmd, 1, "", "ERROR: No matching distribution found for nope")

    monkeypatch.setattr(install.subprocess, "run", fake_run)
    mods = load()
    assert mods["aa"]["status"] == "loaded"
    assert "code 1" in mods["aa"]["install_error"] and "No matching distribution" in mods["aa"]["install_error"]
    assert mods["bb"]["status"] == "loaded" and "timed out" in mods["bb"]["install_error"]


@pytest.mark.parametrize("line", [
    "--index-url https://evil.example/simple", "--extra-index-url=https://x", "-i https://x", "-f ./wheels",
    "--find-links https://x", "-e git+https://x/y.git", "--trusted-host x", "-r other.txt", "-fwheels",
    "git+https://x/y.git", "name @ https://x/y.whl", "./local_pkg",
])
def test_pip_option_lines_are_refused_unless_allowed(modroot, pip_calls, monkeypatch, line) -> None:
    root, load = modroot
    write_module(root, "aa", init="", files={"requirements.txt": f"ok==1\n{line}\n"})
    monkeypatch.setenv("LATENTFLOW_AUTO_INSTALL_MODULES", "true")
    rec = load()["aa"]
    assert pip_calls == [] and rec["status"] == "loaded"
    assert "LATENTFLOW_MODULE_ALLOW_PIP_OPTIONS" in rec["install_error"]
    assert rec["requirements"] == ["ok==1", line]

    monkeypatch.setenv("LATENTFLOW_MODULE_ALLOW_PIP_OPTIONS", "true")
    assert load()["aa"]["install_error"] is None and len(pip_calls) == 1


def test_plain_requirements_are_not_refused() -> None:
    lines = ["torch>=2.0", "pkg[extra]==1.0; python_version>'3.8'", "a==1 --hash=sha256:00"]
    assert install.blocked_options(lines) == []
