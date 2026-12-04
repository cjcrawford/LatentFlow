"""Operator settings and policy for custom modules.

Operator settings: every environment variable the custom-module loader reads is read here, by
``operator_settings()``. The values are read again on every call, so a change applies to the
next (re)load. They are all off or empty by default.
"""

from __future__ import annotations

import os
from dataclasses import dataclass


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


def operator_settings() -> OperatorSettings:
    return OperatorSettings(
        disable_all=_env_flag("LATENTFLOW_DISABLE_CUSTOM_MODULES"),
        disabled_modules=_env_set("LATENTFLOW_DISABLED_MODULES"),
        allowlist=_env_set("LATENTFLOW_MODULE_ALLOWLIST"),
        auto_install=_env_flag("LATENTFLOW_AUTO_INSTALL_MODULES"),
        require_hashes=_env_flag("LATENTFLOW_MODULE_REQUIRE_HASHES"),
        allow_pip_options=_env_flag("LATENTFLOW_MODULE_ALLOW_PIP_OPTIONS"),
    )
