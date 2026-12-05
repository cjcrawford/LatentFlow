"""Community ``custom_modules/`` loader, one concern per file:

- ``discovery.py``: finding and loading modules (roots, metadata, kill switches, Python, templates)
- ``install.py``: the optional, operator-enabled ``pip install`` of a module's ``requirements.txt``
- ``assets.py``: node artwork and locales, with the path checks
- ``policy.py``: the route policy for module routers and the operator settings
- ``routes.py``: the core ``/api/custom-modules*`` endpoints and module router mounting

A module's Python runs inside the backend with LatentFlow's privileges; the route policy keeps
well-behaved modules from colliding with core or each other, it is not a sandbox.
"""

from __future__ import annotations

from .assets import get_custom_module_asset, get_custom_module_locales
from .discovery import (
    discover_and_load_custom_modules,
    get_custom_module_roots,
    get_custom_module_templates,
    get_loaded_custom_modules,
)
from .routes import create_custom_modules_router, mount_custom_module_routers, register_module_router

__all__ = [
    "create_custom_modules_router",
    "discover_and_load_custom_modules",
    "get_custom_module_asset",
    "get_custom_module_locales",
    "get_custom_module_roots",
    "get_custom_module_templates",
    "get_loaded_custom_modules",
    "mount_custom_module_routers",
    "register_module_router",
]
