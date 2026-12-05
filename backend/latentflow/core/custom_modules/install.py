"""Optional ``pip install -r requirements.txt`` for a module, off unless the operator sets
``LATENTFLOW_AUTO_INSTALL_MODULES=true``.

Lines that are pip options changing where packages come from are refused unless
``LATENTFLOW_MODULE_ALLOW_PIP_OPTIONS=true``; ``LATENTFLOW_MODULE_REQUIRE_HASHES=true`` adds
``--require-hashes``. A failed install never raises: it is returned for the module record and
logged, and the module is imported anyway (a missing package then shows as ``missing_dependency``).
"""

from __future__ import annotations

import logging
import subprocess
import sys
from pathlib import Path

from .policy import env_true

logger = logging.getLogger("latentflow.custom_modules")

# Options that change the package source or pull in other files. Per-requirement --hash stays allowed.
_BLOCKED_PIP_OPTIONS = frozenset({
    "-i", "--index-url", "--extra-index-url", "--no-index", "-f", "--find-links", "--trusted-host",
    "-e", "--editable", "-r", "--requirement", "-c", "--constraint", "--pre", "--use-feature",
})


def requirement_lines(mod_dir: Path) -> list[str]:
    """``requirements.txt`` lines (comments and blanks dropped), read as text for audit."""
    try:
        text = (mod_dir / "requirements.txt").read_text(encoding="utf-8", errors="replace")
    except OSError:
        return []
    lines = (raw.split(" #", 1)[0].strip() for raw in text.replace("\\\n", " ").splitlines())
    return [line for line in lines if line and not line.startswith("#")]


def blocked_options(lines: list[str]) -> list[str]:
    """Pip options, URLs and paths in ``lines`` that would bypass or redirect the package index."""
    found: list[str] = []
    for line in lines:
        tokens = line.split()
        opts = (t.split("=", 1)[0] if t.startswith("--") else t[:2] for t in tokens)  # "-fwheels" is "-f"
        hits = [o for o in opts if o in _BLOCKED_PIP_OPTIONS]
        # A URL (also ``name @ url``) or a local path in place of a package name bypasses the index.
        hits += [t[:80] for t in tokens if "://" in t] + ([tokens[0][:80]] if tokens[0].startswith((".", "/")) else [])
        found += [h for h in hits if h not in found]
    return found


def maybe_install_requirements(mod_dir: Path) -> str | None:
    """Pip-install ``requirements.txt`` when the operator enabled it. Returns an error or None."""
    req_file = mod_dir / "requirements.txt"
    if not env_true("LATENTFLOW_AUTO_INSTALL_MODULES") or not req_file.exists():
        return None
    blocked = blocked_options(requirement_lines(mod_dir))
    if blocked and not env_true("LATENTFLOW_MODULE_ALLOW_PIP_OPTIONS"):
        error = (f"requirements.txt not installed: it sets pip options that change where packages come from "
                 f"({', '.join(blocked[:5])}); allow with LATENTFLOW_MODULE_ALLOW_PIP_OPTIONS=true")
    else:
        cmd = [sys.executable, "-m", "pip", "install", "-q"]
        if env_true("LATENTFLOW_MODULE_REQUIRE_HASHES"):
            cmd.append("--require-hashes")
        logger.info("[custom_modules] Installing requirements for %s...", mod_dir.name)
        try:
            proc = subprocess.run([*cmd, "-r", str(req_file)], check=False, timeout=300, capture_output=True, text=True)
            if proc.returncode == 0:
                return None
            tail = (proc.stderr or proc.stdout or "").strip()[-2000:]
            error = f"pip install exited with code {proc.returncode}" + (f": {tail}" if tail else "")
        except subprocess.TimeoutExpired:
            error = "pip install timed out after 300 s"
        except OSError as exc:
            error = f"pip install could not run: {exc}"
    logger.warning("[custom_modules] %s: %s", mod_dir.name, error)
    return error
