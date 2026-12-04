"""Declarative UI extensions a module registers (top bar actions, settings and inspector panels).

A ``UIExtensionSpec`` is data only: it is validated (id, slot, colours, sizes) and its panel /
script URLs are normalised so they point inside the module's own ``web/`` directory (external
panels only with ``LATENTFLOW_ALLOW_EXTERNAL_PANELS=true``). An extension id is owned by the
module that registered it first; another module cannot replace it. Specs come from
``register_ui_extension``, a module-level ``UI_EXTENSIONS`` list, or ``[tool.latentflow.ui]``
in the module's pyproject.toml.
"""

from __future__ import annotations

import re
import urllib.parse
from dataclasses import asdict, dataclass, field
from typing import Any

from . import state
from .assets import WEB_URL_PREFIX
from .policy import operator_settings
from .state import _LoadContext, _warn

UI_SLOTS = frozenset({"topbar", "settings", "inspector"})
DEFAULT_ACCENT = "#38bdf8"
DEFAULT_MAX_WIDTH = "1040px"
DEFAULT_ICON = "plug"

_UI_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:-]*$")
_UI_ID_MAX_LEN = 64
_TITLE_MAX_LEN = 80
_SUBTITLE_MAX_LEN = 240
_ICON_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,39}$")
_HEX_RE = re.compile(r"^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6})$")
_CSS_LEN_RE = re.compile(r"^\d{1,4}(?:\.\d{1,3})?(?:px|rem|em|vw|vh|%)$")
_URL_MAX_LEN = 2048
_SCHEME_RE = re.compile(r"^[A-Za-z][A-Za-z0-9+.-]*:")
_NODE_TYPES_MAX = 64
_NODE_TYPE_MAX_LEN = 128


@dataclass
class UIExtensionSpec:
    """Declarative UI extension registered by a custom module."""

    id: str
    title: str
    subtitle: str = ""
    icon: str = "plug"
    accent: str = "#38bdf8"
    slot: str = "topbar"  # "topbar" | "settings" | "inspector"
    panel_url: str = ""
    script_url: str = ""
    node_types: list[str] = field(default_factory=list)
    max_width: str = "1040px"
    module_folder: str = ""


_UI_EXTENSIONS: list[UIExtensionSpec] = []


def _normalize_module_url(raw: Any, folder: str, *, allow_external: bool) -> tuple[str, str | None]:
    """Normalise a panel/script URL so it points inside the module's own web/ directory.

    Returns ``(url, error)``. Relative paths (``panel.html``, ``./panel.html``) are prefixed with
    ``/api/custom-modules/web/<folder>/``; absolute paths must already be inside that prefix."""
    url = str(raw or "").strip()
    if not url:
        return "", None
    if len(url) > _URL_MAX_LEN or "\\" in url or any(ord(ch) < 32 or ord(ch) == 127 for ch in url):
        return "", "URL is too long or contains invalid characters"
    lower = url.lower()
    if lower.startswith(("http://", "https://")):
        if allow_external and " " not in url:
            return url, None
        return "", "external URLs are disabled (operator can set LATENTFLOW_ALLOW_EXTERNAL_PANELS=true for panel_url)"
    if url.startswith("//"):
        return "", "protocol-relative URLs are not allowed"
    if _SCHEME_RE.match(url):
        return "", f"URL scheme not allowed: {url.split(':', 1)[0]}"
    cut = min([i for i in (url.find("?"), url.find("#")) if i >= 0], default=len(url))
    path, suffix = url[:cut], url[cut:]
    prefix = f"{WEB_URL_PREFIX}{folder}/"
    if path.startswith("/"):
        if not path.startswith(prefix):
            return "", f"URL must point inside this module's own {prefix}"
        rel = path[len(prefix):]
    else:
        rel = path[2:] if path.startswith("./") else path
    decoded = urllib.parse.unquote(rel)
    parts = decoded.split("/")
    if not rel or any(p in ("", ".", "..") for p in parts) or "\\" in decoded:
        return "", "URL path must be a plain relative file path without '.' or '..' segments"
    return prefix + rel + suffix, None


def _sanitize_ui_spec(spec: UIExtensionSpec, folder: str) -> tuple[UIExtensionSpec | None, list[str]]:
    """Validate a UIExtensionSpec. Returns ``(clean_spec | None, warnings)``."""
    notes: list[str] = []
    ext_id = str(getattr(spec, "id", "") or "").strip()
    if not ext_id or len(ext_id) > _UI_ID_MAX_LEN or not _UI_ID_RE.match(ext_id):
        return None, [f"UI extension id {ext_id[:80]!r} rejected: must match {_UI_ID_RE.pattern} and be <= {_UI_ID_MAX_LEN} chars"]
    title = str(getattr(spec, "title", "") or "").strip()
    if not title:
        return None, [f"UI extension {ext_id!r} rejected: empty title"]
    slot = str(getattr(spec, "slot", "") or "topbar").strip()
    if slot not in UI_SLOTS:
        return None, [f"UI extension {ext_id!r} rejected: slot {slot[:40]!r} not in {sorted(UI_SLOTS)}"]
    accent = str(getattr(spec, "accent", "") or DEFAULT_ACCENT).strip()
    if not _HEX_RE.match(accent):
        notes.append(f"UI extension {ext_id!r}: accent {accent[:40]!r} is not #rgb/#rrggbb, using default")
        accent = DEFAULT_ACCENT
    max_width = str(getattr(spec, "max_width", "") or DEFAULT_MAX_WIDTH).strip()
    if not _CSS_LEN_RE.match(max_width):
        notes.append(f"UI extension {ext_id!r}: max_width {max_width[:40]!r} is not a simple CSS length, using default")
        max_width = DEFAULT_MAX_WIDTH
    icon = str(getattr(spec, "icon", "") or DEFAULT_ICON).strip()
    if not _ICON_RE.match(icon):
        notes.append(f"UI extension {ext_id!r}: icon {icon[:40]!r} is invalid, using default")
        icon = DEFAULT_ICON
    allow_external = operator_settings().allow_external_panels
    panel_url, err = _normalize_module_url(getattr(spec, "panel_url", ""), folder, allow_external=allow_external)
    if err:
        return None, notes + [f"UI extension {ext_id!r} rejected: panel_url {err}"]
    script_url, err = _normalize_module_url(getattr(spec, "script_url", ""), folder, allow_external=False)
    if err:
        return None, notes + [f"UI extension {ext_id!r} rejected: script_url {err}"]
    raw_types = getattr(spec, "node_types", None)
    node_types = (
        [str(t)[:_NODE_TYPE_MAX_LEN] for t in list(raw_types)[:_NODE_TYPES_MAX] if isinstance(t, str) and t]
        if isinstance(raw_types, (list, tuple, set))
        else []
    )
    clean = UIExtensionSpec(
        id=ext_id,
        title=title[:_TITLE_MAX_LEN],
        subtitle=str(getattr(spec, "subtitle", "") or "")[:_SUBTITLE_MAX_LEN],
        icon=icon,
        accent=accent,
        slot=slot,
        panel_url=panel_url,
        script_url=script_url,
        node_types=node_types,
        max_width=max_width,
        module_folder=folder,
    )
    return clean, notes


def register_ui_extension(spec: UIExtensionSpec) -> UIExtensionSpec:
    """Register a declarative UI action/panel from inside a custom module's ``__init__.py``.

    The extension is owned by the module being loaded (a caller-supplied ``module_folder``
    that differs is ignored). A module may replace its own extension by id; claiming an id
    owned by a different module is rejected and recorded as a warning on the claimant."""
    active = state._ACTIVE_LOADING_FOLDER
    folder = active or str(getattr(spec, "module_folder", "") or "custom")
    if not isinstance(spec, UIExtensionSpec):
        _warn(folder, f"register_ui_extension ignored a {type(spec).__name__} (expected UIExtensionSpec)")
        return spec
    claimed = str(spec.module_folder or "")
    if active and claimed and claimed != active:
        _warn(folder, f"UI extension {spec.id!r}: ignoring module_folder={claimed!r}; extensions belong to the module that registers them")
    clean, notes = _sanitize_ui_spec(spec, folder)
    for note in notes:
        _warn(folder, note)
    if clean is None:
        return spec
    for existing in _UI_EXTENSIONS:
        if existing.id == clean.id and existing.module_folder != folder:
            _warn(folder, f"UI extension id {clean.id!r} is already owned by module {existing.module_folder!r}; rejected")
            return spec
    _UI_EXTENSIONS[:] = [e for e in _UI_EXTENSIONS if e.id != clean.id]
    _UI_EXTENSIONS.append(clean)
    if not spec.module_folder:
        spec.module_folder = folder  # historical behaviour: callers saw the folder filled in
    return clean


def get_custom_module_ui_extensions() -> list[dict[str, Any]]:
    loaded = set(state._loaded_folders_in_order())
    return [asdict(ext) for ext in _UI_EXTENSIONS if ext.module_folder in loaded or ext.module_folder == "custom"]


def _pyproject_ui_step(ctx: _LoadContext) -> None:
    """Load step (before import): register ``[tool.latentflow.ui]`` entries."""
    folder = ctx.folder
    ui_cfg = (ctx.meta.get("tool") or {}).get("ui") or []
    if isinstance(ui_cfg, dict):
        items: list[Any] = [ui_cfg]
    elif isinstance(ui_cfg, list):
        items = ui_cfg
    else:
        if ui_cfg:
            _warn(folder, "[tool.latentflow.ui] must be a table or an array of tables; ignored")
        return
    for item in items:
        if not isinstance(item, dict) or not item.get("id") or not item.get("title"):
            _warn(folder, "[tool.latentflow.ui] entry without id/title ignored")
            continue
        raw_types = item.get("node_types")
        register_ui_extension(
            UIExtensionSpec(
                id=str(item["id"]),
                title=str(item["title"]),
                subtitle=str(item.get("subtitle") or ""),
                icon=str(item.get("icon") or DEFAULT_ICON),
                accent=str(item.get("accent") or DEFAULT_ACCENT),
                slot=str(item.get("slot") or "topbar"),
                panel_url=str(item.get("panel") or item.get("panel_url") or ""),
                script_url=str(item.get("script") or item.get("script_url") or ""),
                node_types=[str(x) for x in raw_types] if isinstance(raw_types, list) else [],
                max_width=str(item.get("max_width") or DEFAULT_MAX_WIDTH),
                module_folder=folder,
            )
        )


def _module_ui_step(ctx: _LoadContext) -> None:
    """Load step (after import): register the module's ``UI_EXTENSIONS`` list."""
    mod_ui = getattr(ctx.module, "UI_EXTENSIONS", None)
    if isinstance(mod_ui, (list, tuple)):
        for ui_item in mod_ui:
            if isinstance(ui_item, UIExtensionSpec):
                register_ui_extension(ui_item)
    elif mod_ui is not None:
        _warn(ctx.folder, "UI_EXTENSIONS must be a list of UIExtensionSpec; ignored")


def _refresh_record_ui(rec: dict[str, Any], loaded: bool) -> None:
    folder = rec["folder"]
    rec["ui_extensions"] = [asdict(e) for e in _UI_EXTENSIONS if e.module_folder == folder] if loaded else []


def _drop_ui(folder: str) -> None:
    _UI_EXTENSIONS[:] = [e for e in _UI_EXTENSIONS if e.module_folder != folder]


def _clear_ui() -> None:
    _UI_EXTENSIONS.clear()
