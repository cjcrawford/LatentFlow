"""Community ``custom_modules/`` loader and the plugin integration contract.

Trust model (read this before installing a module)
--------------------------------------------------
* A module's Python code (``__init__.py`` and anything it imports) runs inside the
  LatentFlow backend process with the same privileges as LatentFlow itself.
* A module's ``web/index.js`` is ``import()``ed into the Studio page and runs with the
  same privileges as the Studio UI (it can call every authenticated ``/api/*`` route).
* Installing a module therefore means running its code. Nothing in this package sandboxes
  module code; only install modules you trust.

What this loader does guarantee (hardening targets):
  (a) data-only content (assets, templates, locales, HTML panels) never gains code
      execution on the Studio origin (``assets.py``, ``templates.py``). Caveat: a template is
      a workflow, and running a workflow runs its nodes with the parameters the template
      carries. Review a module's templates before running them;
  (b) one module cannot take over what another module or core provides by accident; what a
      module claims is owner-checked by the file that handles it:
        - asset names and locale keys (``assets.py``)
        - routes (``policy.py``, ``routes.py``)
        - UI extension ids (``ui.py``)
      Module Python runs with full privileges, so this is a contract for well-behaved modules,
      not a sandbox;
  (c) a broken module never crashes or blanks the Studio: every per-module step is isolated
      and a failure only marks that module ``error`` and rolls back what it registered
      (``discovery.py``);
  (d) operators have kill switches and other settings, all read in ``policy.py``;
  (e) the contract is versioned (``PLUGIN_API_VERSION``) and record / payload keys are only
      ever added, never removed, so core refactors do not silently break modules.

One concern per file:
  - finding and loading modules (roots, metadata, kill switches, version checks): ``discovery.py``
  - operator settings: ``policy.py``
  - route policy: ``policy.py``
  - core ``/api/custom-modules*`` endpoints: ``routes.py``
  - module router mounting: ``routes.py``
  - UI extension specs and URL normalisation: ``ui.py``
  - web, assets and locales, with the path checks: ``assets.py``
  - workflow templates: ``templates.py``
  - optional dependency install: ``install.py``
  - plugin API version and version checks: ``versioning.py``
  - shared registries and the internal extension points the optional features plug into
    (wired below): ``state.py``

Tests replace the module roots with ``monkeypatch.setattr(discovery, "get_custom_module_roots",
...)`` and leave an empty registry with ``_reset_state()``.
"""

from __future__ import annotations

from . import assets, discovery, install, policy, routes, state, templates, versioning
from .assets import (
    ASSET_CSP,
    ASSET_URL_PREFIX,
    WEB_HTML_CSP,
    WEB_URL_PREFIX,
    custom_module_media_type,
    custom_module_static_headers,
    get_custom_module_asset,
    get_custom_module_locales,
    resolve_custom_module_web_file,
)
from .discovery import (
    _reset_state,
    discover_and_load_custom_modules,
    get_custom_module_roots,
    get_loaded_custom_modules,
    module_key_for,
)
from .policy import OperatorSettings, operator_settings
from .routes import create_custom_modules_router, get_custom_modules_payload
from .state import (
    STATUS_DISABLED,
    STATUS_ERROR,
    STATUS_INCOMPATIBLE,
    STATUS_LOADED,
    STATUS_MISSING_DEPENDENCY,
)
from .templates import get_custom_module_templates
from .versioning import PLUGIN_API_VERSION, check_compatibility, version_satisfies
from .policy import MODULE_API_PREFIX, RESERVED_EXACT_PATHS, RESERVED_PREFIXES, ModulePolicyError, check_router_policy, route_keys
from .routes import get_custom_module_routers, mount_custom_module_routers, register_module_router
from . import ui
from .ui import DEFAULT_ACCENT, DEFAULT_ICON, DEFAULT_MAX_WIDTH, UI_SLOTS, UIExtensionSpec, get_custom_module_ui_extensions, register_ui_extension

# Module routers: collected after import, checked against the route policy before the module's
# data files are staged, rolled back with the module, listed in the record's "routes".
state._register_load_step("after_import", routes._collect_routers_step)
state._register_load_step("validate", routes._validate_routers_step)
state._register_store(rollback=routes._drop_routers, reset=routes._clear_routers)
state._register_record_key("routes", list)

# UI extensions: [tool.latentflow.ui] before import, UI_EXTENSIONS after import, rolled back with
# the module, listed in the record's and the payload's "ui_extensions".
state._register_load_step("before_import", ui._pyproject_ui_step)
state._register_load_step("after_import", ui._module_ui_step)
state._register_store(rollback=ui._drop_ui, reset=ui._clear_ui)
state._register_record_key("ui_extensions", list, refresh=ui._refresh_record_ui)
state._register_payload_key("ui_extensions", get_custom_module_ui_extensions)

# Stable keys of each module record and of the GET /api/custom-modules payload (core keys plus
# the keys the features above contribute). Keys may be added; removing one is a breaking change.
RECORD_KEYS = discovery._record_keys()
PAYLOAD_KEYS = routes._payload_keys()

__all__ = [
    "PLUGIN_API_VERSION",
    "discover_and_load_custom_modules",
    "create_custom_modules_router",
    "get_custom_modules_payload",
    "get_loaded_custom_modules",
    "get_custom_module_templates",
    "get_custom_module_locales",
    "get_custom_module_asset",
    "resolve_custom_module_web_file",
    "register_module_router",
    "mount_custom_module_routers",
    "get_custom_module_routers",
    "UIExtensionSpec",
    "register_ui_extension",
    "get_custom_module_ui_extensions",
]
