"""A module's data files: node artwork (``assets/``), static web files (``web/``) and node
translations (``locales/``), and how they are served.

Path checks: only directories and files whose resolved target stays inside the module are
used (symlinks that leave it are ignored), and a web file is resolved inside the module's own
``web/`` directory only while that module is loaded. Served files carry ``nosniff`` and, except
for scripts and styles, a sandboxing ``Content-Security-Policy``. Locale entries are
type-checked before the Studio sees them. Everything is staged per module and merged in load
order (first module wins), so a module can be rolled back without leaving anything behind.
"""

from __future__ import annotations

import json
import re
from pathlib import Path, PurePosixPath
from typing import Any

from .state import STATUS_LOADED, _record_for, _warn

WEB_URL_PREFIX = "/api/custom-modules/web/"
ASSET_URL_PREFIX = "/api/custom-modules/asset/"
# Content-Security-Policy for module assets (node artwork) and non-HTML web files: an SVG
# opened directly in a tab must not be able to run script on the Studio origin.
ASSET_CSP = "default-src 'none'; style-src 'unsafe-inline'; sandbox"
# HTML panels served from web/ run in an opaque origin (no allow-same-origin), so even a
# panel's own script cannot read Studio cookies, storage or the parent page.
WEB_HTML_CSP = "sandbox allow-scripts allow-forms"

_ASSET_EXTS = frozenset({".svg", ".gif", ".webp", ".png", ".jpg", ".jpeg"})
_HTML_EXTS = frozenset({".html", ".htm", ".xhtml"})
_SCRIPT_EXTS = frozenset({".js", ".mjs"})
_NO_CSP_WEB_EXTS = _SCRIPT_EXTS | {".css", ".map"}

_LOCALE_LANG_RE = re.compile(r"^[a-z]{2,3}(?:[-_][a-z0-9]{2,8})?$")
_LOCALE_MAX_ENTRIES = 2000
_LOCALE_KEY_MAX_LEN = 200
_LOCALE_VALUE_MAX_LEN = 2000
# "description" is accepted next to "desc" because existing modules ship it.
_LOCALE_NODE_FIELDS = frozenset({"title", "desc", "description"})
# Languages the Studio ships translations for (frontend/src/i18n/locales). A module may add
# core node titles for other languages, but not replace these.
_CORE_LOCALES = frozenset({"en", "pt", "es", "ru", "zh"})

_CUSTOM_LOCALES: dict[str, dict[str, Any]] = {}
_CUSTOM_ASSETS: dict[str, Path] = {}
_WEB_DIRS: dict[str, Path] = {}
_MODULE_LOCALES: dict[str, dict[str, dict[str, Any]]] = {}
_MODULE_ASSETS: dict[str, dict[str, Path]] = {}


# --------------------------------------------------------------------------- path checks


def _is_inside(child: Path, root: Path) -> bool:
    try:
        return child == root or child.is_relative_to(root)
    except (OSError, ValueError):
        return False


def _safe_subdir(mod_dir: Path, name: str) -> Path | None:
    """``mod_dir/name`` resolved, only if it is a directory that stays inside the module."""
    sub = mod_dir / name
    try:
        if not sub.is_dir():
            return None
        resolved = sub.resolve()
        return resolved if _is_inside(resolved, mod_dir.resolve()) else None
    except OSError:
        return None


def _safe_files(directory: Path, pattern: str) -> list[Path]:
    """Files matching ``pattern`` whose resolved target stays inside ``directory``
    (``directory`` must already be resolved). Symlinks leaving the directory are skipped."""
    out: list[Path] = []
    try:
        candidates = sorted(directory.glob(pattern))
    except OSError:
        return out
    for f in candidates:
        try:
            resolved = f.resolve()
            if resolved.is_file() and _is_inside(resolved, directory):
                out.append(resolved)
        except OSError:
            continue
    return out


# --------------------------------------------------------------------------- locales


def _is_core_node_type(node_type: str) -> bool:
    """True when ``node_type`` is registered by LatentFlow itself (not by a custom module)."""
    try:
        from latentflow.core.registry import NodeRegistry

        cls = NodeRegistry.get(node_type)
    except Exception:  # pragma: no cover - registry import never fails in practice
        return False
    return cls is not None and str(getattr(cls, "__module__", "")).startswith("latentflow.")


def _clean_locale_section(section: str, entries: dict[str, Any], folder: str, lang: str) -> dict[str, Any]:
    """Keep only well-typed locale entries. The Studio renders these strings directly, so a
    non-string value would crash it. Core node titles in a language core ships cannot be
    relabelled by a module. Port and parameter labels are shared by core and modules and are
    not owner-checked (a module can change how a shared label reads, never crash the Studio)."""
    out: dict[str, Any] = {}
    dropped = 0
    for key, value in list(entries.items())[:_LOCALE_MAX_ENTRIES]:
        if not isinstance(key, str) or not key or len(key) > _LOCALE_KEY_MAX_LEN:
            dropped += 1
            continue
        if section == "nodes":
            if not isinstance(value, dict):
                dropped += 1
                continue
            if lang in _CORE_LOCALES and _is_core_node_type(key):
                _warn(folder, f"locale {lang}.nodes.{key[:80]} ignored: modules cannot relabel core nodes in a language core ships")
                continue
            fields = {
                k: v[:_LOCALE_VALUE_MAX_LEN]
                for k, v in value.items()
                if isinstance(k, str) and k in _LOCALE_NODE_FIELDS and isinstance(v, str)
            }
            if len(fields) != len(value):
                dropped += 1
            if fields:
                out[key] = fields
        elif isinstance(value, str):
            out[key] = value[:_LOCALE_VALUE_MAX_LEN]
        else:
            dropped += 1
    if len(entries) > _LOCALE_MAX_ENTRIES:
        dropped += len(entries) - _LOCALE_MAX_ENTRIES
    if dropped:
        _warn(folder, f"locale {lang}.{section}: {dropped} malformed entr{'y' if dropped == 1 else 'ies'} ignored (values must be strings)")
    return out


def _stage_locales(mod_dir: Path, folder: str) -> int:
    loc_dir = _safe_subdir(mod_dir, "locales")
    if loc_dir is None:
        return 0
    staged: dict[str, dict[str, Any]] = {}
    count = 0
    for lf in _safe_files(loc_dir, "*.json"):
        lang = lf.stem.lower()
        try:
            if not _LOCALE_LANG_RE.match(lang):
                _warn(folder, f"locale file {lf.name!r} ignored: name must be a language code such as pt.json")
                continue
            payload = json.loads(lf.read_text(encoding="utf-8"))
            if not isinstance(payload, dict):
                continue
            bucket = staged.setdefault(lang, {"nodes": {}, "ports": {}, "params": {}})
            for section in ("nodes", "ports", "params"):
                if isinstance(payload.get(section), dict):
                    bucket[section].update(_clean_locale_section(section, payload[section], folder, lang))
            count += 1
        except Exception as exc:
            _warn(folder, f"failed reading locale {lf.name}: {exc}")
    _MODULE_LOCALES[folder] = staged
    return count


# --------------------------------------------------------------------------- assets and web


def _stage_assets(mod_dir: Path, folder: str) -> list[str]:
    asset_dir = _safe_subdir(mod_dir, "assets")
    if asset_dir is None:
        return []
    staged: dict[str, Path] = {}
    try:
        entries = sorted(asset_dir.iterdir())
    except OSError:
        return []
    for af in entries:
        try:
            if af.suffix.lower() not in _ASSET_EXTS:
                continue
            resolved = af.resolve()
            if not resolved.is_file() or not _is_inside(resolved, asset_dir):
                if af.is_symlink():
                    _warn(folder, f"asset {af.name!r} is a symlink leaving assets/; ignored")
                continue
            staged.setdefault(af.stem, resolved)
        except OSError:
            continue
    _MODULE_ASSETS[folder] = staged
    return list(staged)


def _collect_web_dir(mod_dir: Path, folder: str) -> str:
    web_dir = _safe_subdir(mod_dir, "web")
    if web_dir is None:
        if (mod_dir / "web").is_symlink():
            _warn(folder, "web/ is a symlink leaving the module; ignored")
        return ""
    _WEB_DIRS[folder] = web_dir
    entry_js = web_dir / "index.js"
    try:
        if entry_js.is_file() and _is_inside(entry_js.resolve(), web_dir):
            return f"{WEB_URL_PREFIX}{folder}/index.js"
    except OSError:
        pass
    return ""


# --------------------------------------------------------------------------- staging


def _rebuild(order: list[str]) -> None:
    """Merge staged assets and locales of the loaded folders in ``order``, first module wins."""
    _CUSTOM_ASSETS.clear()
    for f in order:
        for stem, path in _MODULE_ASSETS.get(f, {}).items():
            if stem in _CUSTOM_ASSETS:
                _warn(f, f"asset {stem!r} is already provided by another module; ignored")
                continue
            _CUSTOM_ASSETS[stem] = path
    _CUSTOM_LOCALES.clear()
    owners: dict[tuple[str, str, str], str] = {}
    for f in order:
        for lang, sections in _MODULE_LOCALES.get(f, {}).items():
            bucket = _CUSTOM_LOCALES.setdefault(lang, {"nodes": {}, "ports": {}, "params": {}})
            for section, entries in sections.items():
                for key, value in entries.items():
                    owner = owners.get((lang, section, key))
                    if owner is not None and owner != f:
                        _warn(f, f"locale key {lang}.{section}.{key} is already provided by module {owner!r}; ignored")
                        continue
                    owners[(lang, section, key)] = f
                    bucket[section][key] = value


def _owned_asset_types(folder: str) -> list[str]:
    """Asset names ``folder`` staged that it actually serves (not taken by an earlier module)."""
    staged = _MODULE_ASSETS.get(folder, {})
    return [a for a in staged if _CUSTOM_ASSETS.get(a) == staged[a]]


def _drop(folder: str) -> None:
    _WEB_DIRS.pop(folder, None)
    _MODULE_LOCALES.pop(folder, None)
    _MODULE_ASSETS.pop(folder, None)


def _clear() -> None:
    _CUSTOM_LOCALES.clear()
    _CUSTOM_ASSETS.clear()
    _WEB_DIRS.clear()
    _MODULE_LOCALES.clear()
    _MODULE_ASSETS.clear()


# --------------------------------------------------------------------------- serving


def get_custom_module_locales() -> dict[str, dict[str, Any]]:
    return _CUSTOM_LOCALES


def get_custom_module_asset(node_type: str) -> Path | None:
    return _CUSTOM_ASSETS.get(node_type)


def resolve_custom_module_web_file(module_folder: str, rel_path: str) -> Path | None:
    """Safely resolve a static file inside ``custom_modules/<module_folder>/web/``.

    Only modules that loaded successfully have a registered web dir; the resolved file must
    stay inside it (symlinks pointing outside are refused)."""
    web_root = _WEB_DIRS.get(module_folder)
    if web_root is None or not web_root.is_dir():
        return None
    rec = _record_for(module_folder)
    if rec is not None and rec.get("status") != STATUS_LOADED:
        return None
    clean = (rel_path or "").strip().lstrip("/")
    if not clean or "\\" in clean:
        return None
    parts = PurePosixPath(clean).parts
    if any(p in ("..", ".", "") for p in parts):
        return None
    try:
        candidate = web_root.joinpath(*parts).resolve()
    except OSError:
        return None
    if not candidate.is_file() or not candidate.is_relative_to(web_root):
        return None
    return candidate


def custom_module_static_headers(target: Path, kind: str) -> dict[str, str]:
    """Response headers for module static files. ``kind`` is ``"asset"`` or ``"web"``."""
    headers = {"X-Content-Type-Options": "nosniff", "Cache-Control": "no-cache, must-revalidate"}
    suffix = target.suffix.lower()
    if kind == "web" and suffix in _HTML_EXTS:
        headers["Content-Security-Policy"] = WEB_HTML_CSP
    elif kind == "asset" or suffix not in _NO_CSP_WEB_EXTS:
        headers["Content-Security-Policy"] = ASSET_CSP
    return headers


def custom_module_media_type(target: Path) -> str | None:
    suffix = target.suffix.lower()
    if suffix in _SCRIPT_EXTS:
        return "text/javascript"
    if suffix == ".svg":
        return "image/svg+xml"
    if suffix in _HTML_EXTS:
        return "text/html"
    return None
