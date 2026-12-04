"""Shared fixtures for the custom-module tests: a temporary module root and a minimal app."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI

from latentflow.core import custom_modules as cm
from latentflow.core.custom_modules import discovery

ENV_VARS = (
    "LATENTFLOW_DISABLE_CUSTOM_MODULES",
    "LATENTFLOW_DISABLED_MODULES",
    "LATENTFLOW_MODULE_ALLOWLIST",
    "LATENTFLOW_ALLOW_EXTERNAL_PANELS",
    "LATENTFLOW_AUTO_INSTALL_MODULES",
    "LATENTFLOW_MODULE_REQUIRE_HASHES",
    "LATENTFLOW_MODULE_CORE_ROUTE_OVERRIDES",
    "LATENTFLOW_MODULE_ALLOW_PIP_OPTIONS",
)


def use_module_roots(monkeypatch: pytest.MonkeyPatch, *roots: Path) -> None:
    """The supported seam for tests: discovery reads its roots from discovery.get_custom_module_roots."""
    monkeypatch.setattr(discovery, "get_custom_module_roots", lambda: list(roots))


def reset_registry() -> None:
    """Leave an empty registry behind instead of importing the real repo custom_modules (which
    would run their startup side effects and monkeypatch core for the rest of the session)."""
    cm._reset_state()


def write_module(root: Path, folder: str, *, init: str | None = None, pyproject: str | None = None,
                 files: dict[str, str] | None = None) -> Path:
    mod = root / folder
    mod.mkdir(parents=True, exist_ok=True)
    if init is not None:
        (mod / "__init__.py").write_text(init, encoding="utf-8")
    if pyproject is not None:
        (mod / "pyproject.toml").write_text(pyproject, encoding="utf-8")
    for rel, content in (files or {}).items():
        target = mod / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
    return mod


@pytest.fixture
def modroot(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    root = tmp_path / "custom_modules"
    root.mkdir()
    for var in ENV_VARS:
        monkeypatch.delenv(var, raising=False)
    use_module_roots(monkeypatch, root)

    def load() -> dict[str, dict[str, Any]]:
        return {r["folder"]: r for r in cm.discover_and_load_custom_modules(force_reload=True)}

    yield root, load
    monkeypatch.undo()
    reset_registry()


def make_app() -> FastAPI:
    """The real core /api/custom-modules* endpoints plus two stand-ins for core routes."""
    app = FastAPI()
    app.include_router(cm.create_custom_modules_router())

    @app.post("/api/train/start")
    def core_train_start() -> dict:
        return {"core": True}

    @app.get("/api/runs/{run_id}")
    def core_run(run_id: str) -> dict:
        return {"core_run": run_id}

    return app
