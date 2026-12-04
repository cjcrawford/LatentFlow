"""HTTP side of custom modules.

The core ``/api/custom-modules*`` endpoints: module listing, locales, node artwork and web files.
"""

from __future__ import annotations

from typing import Any

from . import discovery, state
from .assets import (
    custom_module_media_type,
    custom_module_static_headers,
    get_custom_module_asset,
    get_custom_module_locales,
    resolve_custom_module_web_file,
)
from .state import STATUS_LOADED
from .versioning import PLUGIN_API_VERSION

# Keys of the GET /api/custom-modules payload; features add theirs with
# state._register_payload_key. Keys may be added, never removed.
BASE_PAYLOAD_KEYS = ("modules", "asset_types", "api_version")


def _payload_keys() -> tuple[str, ...]:
    return BASE_PAYLOAD_KEYS + tuple(k for k in state._PAYLOAD_BUILDERS if k not in BASE_PAYLOAD_KEYS)


def get_custom_modules_payload() -> dict[str, Any]:
    """Body of ``GET /api/custom-modules`` (keys listed in PAYLOAD_KEYS, additive only)."""
    mods = discovery.get_loaded_custom_modules()
    asset_types = [t for m in mods if m.get("status") == STATUS_LOADED for t in (m.get("asset_types") or [])]
    payload: dict[str, Any] = {
        "modules": mods,
        "asset_types": asset_types,
        "api_version": PLUGIN_API_VERSION,
    }
    payload.update({key: build() for key, build in state._PAYLOAD_BUILDERS.items()})
    return payload


def create_custom_modules_router() -> Any:
    """Core ``/api/custom-modules*`` endpoints (listing, locales, assets, web files).

    ``main.py`` includes this router; tests mount the same router so they exercise the real
    handlers."""
    from fastapi import APIRouter, HTTPException
    from fastapi.responses import FileResponse

    core = APIRouter(tags=["custom-modules"])

    @core.get("/api/custom-modules")
    def list_custom_modules() -> dict:
        return get_custom_modules_payload()

    @core.get("/api/custom-modules/locales")
    def list_custom_module_locales() -> dict:
        return get_custom_module_locales()

    @core.get("/api/custom-modules/asset/{node_type}")
    def get_custom_module_node_asset(node_type: str):
        asset = get_custom_module_asset(node_type)
        if not asset or not asset.is_file():
            raise HTTPException(status_code=404, detail="Custom node asset not found.")
        return FileResponse(
            str(asset),
            media_type=custom_module_media_type(asset),
            headers=custom_module_static_headers(asset, "asset"),
        )

    @core.get("/api/custom-modules/web/{module_folder}/{file_path:path}")
    def get_custom_module_web_asset(module_folder: str, file_path: str):
        target = resolve_custom_module_web_file(module_folder, file_path)
        if not target:
            raise HTTPException(status_code=404, detail="Custom module web asset not found.")
        return FileResponse(
            str(target),
            media_type=custom_module_media_type(target),
            headers=custom_module_static_headers(target, "web"),
        )

    return core
