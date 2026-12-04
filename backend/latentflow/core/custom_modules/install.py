"""Optional ``pip install -r requirements.txt`` for a module, off unless the operator sets
``LATENTFLOW_AUTO_INSTALL_MODULES=true``.

The install refuses pip options that change where or what pip installs, pins LatentFlow's own
dependencies with a constraints file, can require hashes, and never raises: the outcome is
stored on the module record so a failed or timed-out install is visible.
"""

from __future__ import annotations

import logging
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

from .policy import operator_settings

logger = logging.getLogger("latentflow.custom_modules")

# Global pip options that change the package source or pull in other files. Per-requirement
# options such as --hash stay allowed.
_BLOCKED_PIP_OPTIONS = (
    "-i", "--index-url", "--extra-index-url", "--no-index", "-f", "--find-links", "--trusted-host",
    "-e", "--editable", "-r", "--requirement", "-c", "--constraint", "--pre", "--use-feature",
)


def _maybe_install_requirements(mod_dir: Path) -> dict[str, Any] | None:
    """Optionally pip-install ``requirements.txt``.

    Returns ``None`` when nothing was attempted, else a summary dict for the module record."""
    settings = operator_settings()
    if not settings.auto_install:
        return None
    req_file = mod_dir / "requirements.txt"
    if not req_file.is_file():
        return None
    require_hashes = settings.require_hashes
    result: dict[str, Any] = {"attempted": True, "ok": False, "returncode": None, "require_hashes": require_hashes, "error": None}
    try:
        blocked = _blocked_requirement_options(req_file)
    except OSError as exc:
        result["error"] = f"could not read requirements.txt: {exc}"
        return result
    if blocked and not settings.allow_pip_options:
        result["error"] = (
            "requirements.txt contains pip options that change where or what pip installs ("
            + ", ".join(blocked[:5])
            + "); not installed (an operator can allow this with LATENTFLOW_MODULE_ALLOW_PIP_OPTIONS=true)"
        )
        return result
    cmd = [sys.executable, "-m", "pip", "install", "-q", "--disable-pip-version-check"]
    if require_hashes:
        cmd.append("--require-hashes")
    constraints = _write_core_constraints()
    if constraints is not None:
        cmd += ["-c", str(constraints)]
    cmd += ["-r", str(req_file)]
    logger.info("[custom_modules] Installing requirements for %s...", mod_dir.name)
    try:
        proc = subprocess.run(cmd, check=False, timeout=300, capture_output=True, text=True)
        result["returncode"] = proc.returncode
        result["ok"] = proc.returncode == 0
        if proc.returncode != 0:
            tail = (proc.stderr or proc.stdout or "").strip()[-2000:]
            result["error"] = f"pip exited with code {proc.returncode}: {tail}" if tail else f"pip exited with code {proc.returncode}"
    except subprocess.TimeoutExpired:
        result["error"] = "pip install timed out after 300 s"
    except Exception as exc:  # OSError, missing pip, ...
        result["error"] = f"pip install failed to run: {exc}"
    finally:
        if constraints is not None:
            try:
                constraints.unlink()
            except OSError:
                pass
    return result


def _blocked_requirement_options(req_file: Path) -> list[str]:
    """Global pip options found in ``requirements.txt`` (line continuations joined)."""
    text = req_file.read_text(encoding="utf-8", errors="replace").replace("\\\n", " ")
    found: list[str] = []
    for raw in text.splitlines():
        line = raw.split(" #", 1)[0].strip()
        if not line or line.startswith("#"):
            continue
        for token in line.split():
            opt = token.split("=", 1)[0]
            if opt in _BLOCKED_PIP_OPTIONS and opt not in found:
                found.append(opt)
        # A URL or path in place of a package name also bypasses the index.
        first = line.split()[0]
        if ("://" in first or first.startswith((".", "/"))) and first not in found:
            found.append(first[:80])
    return found


def _write_core_constraints() -> Path | None:
    """A pip constraints file pinning LatentFlow's own installed dependencies, so a module's
    requirements cannot upgrade, downgrade or replace packages core relies on. ``None`` when
    the installed metadata is unavailable (e.g. running from a source tree without install)."""
    import importlib.metadata as md
    import tempfile

    try:
        requires = md.requires("latentflow") or []
    except md.PackageNotFoundError:
        return None
    pins: list[str] = []
    for req in requires:
        marker = req.split(";", 1)[1] if ";" in req else ""
        if "extra" in marker:
            continue  # optional extras are not part of the base install
        m = re.match(r"^\s*([A-Za-z0-9][A-Za-z0-9._-]*)", req)
        if not m:
            continue
        try:
            pins.append(f"{m.group(1)}=={md.version(m.group(1))}")
        except md.PackageNotFoundError:
            continue
    if not pins:
        return None
    try:
        fd, name = tempfile.mkstemp(prefix="latentflow-core-constraints-", suffix=".txt")
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write("\n".join(pins) + "\n")
        return Path(name)
    except OSError:
        return None
