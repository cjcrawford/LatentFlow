"""Plugin contract version and the version checks a module can declare in its pyproject.toml
(``[tool.latentflow] api_version`` and ``requires_latentflow``). No external dependency."""

from __future__ import annotations

import re
from typing import Any

# Version of the module-facing contract (registration API, pyproject keys, record and
# payload keys, served URL layout). Bump the minor for additive changes, the major for
# anything that can break an existing module.
PLUGIN_API_VERSION = "1.0"


def _version_tuple(text: str) -> tuple[int, ...] | None:
    m = re.match(r"^\s*v?(\d+(?:\.\d+)*)", str(text))
    if not m:
        return None
    return tuple(int(p) for p in m.group(1).split("."))


def _cmp_versions(a: tuple[int, ...], b: tuple[int, ...]) -> int:
    n = max(len(a), len(b))
    pa, pb = a + (0,) * (n - len(a)), b + (0,) * (n - len(b))
    return (pa > pb) - (pa < pb)


def version_satisfies(current: str, requirement: str) -> tuple[bool, str]:
    """Minimal specifier check (``>=1.0.20``, ``>=1.0,<2``, ``==1.0.20``, ``!=1.0.3``).

    Returns ``(ok, reason)``. No external dependency; pre-release suffixes are ignored."""
    cur = _version_tuple(current)
    if cur is None:
        return False, f"cannot parse LatentFlow version {current!r}"
    clauses = [c.strip() for c in str(requirement).split(",") if c.strip()]
    if not clauses:
        return False, f"empty requirement {requirement!r}"
    for clause in clauses:
        m = re.match(r"^(>=|<=|==|!=|>|<)?\s*(.+)$", clause)
        if not m:
            return False, f"cannot parse requirement {clause!r}"
        op = m.group(1) or "=="
        want = _version_tuple(m.group(2))
        if want is None or not re.match(r"^v?\d+(?:\.\d+)*\s*$", m.group(2).strip()):
            return False, f"cannot parse requirement {clause!r}"
        c = _cmp_versions(cur, want)
        ok = {
            ">=": c >= 0, "<=": c <= 0, ">": c > 0, "<": c < 0, "==": c == 0, "!=": c != 0,
        }[op]
        if not ok:
            return False, f"requires LatentFlow {requirement}, running {current}"
    return True, ""


def _latentflow_version() -> str:
    try:
        from latentflow import __version__

        return str(__version__)
    except Exception:  # pragma: no cover - package metadata always present in practice
        return "0"


def check_compatibility(meta: dict[str, Any]) -> str | None:
    """Return an error message if the module declares an unmet contract requirement."""
    api_version = meta.get("api_version")
    if api_version is not None:
        want = _version_tuple(api_version)
        have = _version_tuple(PLUGIN_API_VERSION)
        if want is None:
            return f"Unparseable [tool.latentflow] api_version {api_version!r}."
        if have is None or want[0] != have[0]:
            return (
                f"Module targets plugin API {api_version}, this LatentFlow provides "
                f"{PLUGIN_API_VERSION} (major versions differ)."
            )
        if _cmp_versions(want, have) > 0:
            return f"Module targets plugin API {api_version}, newer than this LatentFlow's {PLUGIN_API_VERSION}."
    requires = meta.get("requires_latentflow")
    if requires is not None:
        ok, reason = version_satisfies(_latentflow_version(), requires)
        if not ok:
            return f"Incompatible: {reason}."
    return None
