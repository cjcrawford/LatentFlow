# LatentFlow `custom_modules/` (ComfyUI-Style Plugin Ecosystem)

Drop or `git clone` any community **Custom Node**, **Custom Model Adapter**, **Custom Loss**, or **Template Pack** right into this folder (or into `workspace/custom_modules/` when running inside Docker / RunPod / Vast.ai so your plugins persist across pod restarts!).

```bash
cd custom_modules
git clone https://github.com/someone/latentflow-my-custom-module.git
```

Restart LatentFlow — your new nodes, model adapters, templates, and optional translations are discovered and loaded **automatically**.

---

## How Dependencies Work (Like ComfyUI)
- If a custom module has a `requirements.txt`, install its dependencies into LatentFlow's venv:
  ```bash
  # Linux / WSL2 / RunPod
  backend/.venv/bin/pip install -r custom_modules/<module_name>/requirements.txt

  # Windows PowerShell
  .\backend\.venv\Scripts\pip install -r custom_modules\<module_name>\requirements.txt
  ```
- Or set `LATENTFLOW_AUTO_INSTALL_MODULES=true` to auto-install `requirements.txt` on startup.
- Broken modules or missing dependencies **never crash LatentFlow** — they are isolated, logged clearly, and reported at `GET /api/custom-modules`.

---

## Operator settings
Environment variables, all off or empty by default; they apply on the next start (or reload). Folder lists are comma-separated folder names.

| Variable | Effect |
|---|---|
| `LATENTFLOW_DISABLE_CUSTOM_MODULES=true` | Load no module at all. |
| `LATENTFLOW_DISABLED_MODULES=a,b` | Skip these folders. |
| `LATENTFLOW_MODULE_ALLOWLIST=a,b` | When set, load only these folders. |
| `LATENTFLOW_AUTO_INSTALL_MODULES=true` | `pip install -r requirements.txt` for each module before importing it. |
| `LATENTFLOW_MODULE_REQUIRE_HASHES=true` | Pass `--require-hashes` to that install (every requirement must be pinned with `--hash`). |
| `LATENTFLOW_MODULE_ALLOW_PIP_OPTIONS=true` | Allow `requirements.txt` lines that change where packages come from (`--index-url`, `--extra-index-url`, `-f/--find-links`, `--trusted-host`, `-e`, `-r`, `-c`, URLs, local paths). Refused by default. |
| `LATENTFLOW_MODULE_CORE_ROUTE_OVERRIDES=a,b` | Let these folders declare routes anywhere under `/api/`, replacing core routes (see HTTP Routes below). |

A skipped module is still listed at `GET /api/custom-modules` with `"status": "disabled"` and the reason in `error`; none of its Python, translations, artwork, templates or dependency install runs. Every record lists the module's `requirements` (its `requirements.txt` lines) for audit, and `install_error` holds the reason when an auto-install failed or was refused (the module is still imported).

---

## Folder Structure of a Custom Module
See [`_example_module/`](./_example_module/) for a complete, ready-to-copy starter template!  
*(Folders starting with `_` or `.` are skipped by the loader — rename `_example_module` to `my_module` to activate it!)*

```text
custom_modules/my_module/
├── pyproject.toml         # Optional metadata (name, version, description, dependencies)
├── requirements.txt       # Optional pip dependencies (ComfyUI-compatible)
├── __init__.py            # Registers @register_node and/or register_model_plugin(...)
├── assets/                # Optional: custom node artwork or animations (<node_type>.svg / .gif / .webp / .png)
│   └── my_node.svg
├── templates/             # Optional: *.json workflows auto-added to Template Gallery
│   └── my_workflow.json
└── locales/               # Optional: multi-language translations (English works automatically!)
    └── pt.json            # {"nodes": {...}, "ports": {...}, "params": {...}}
```

### HTTP Routes (optional)
A module can add FastAPI routes by calling `register_module_router(router)` from its `__init__.py` (see [`_example_module/`](./_example_module/__init__.py)):

```python
from fastapi import APIRouter
from latentflow.core.custom_modules import register_module_router

router = APIRouter(prefix="/api/custom-modules/my-module")  # folder my_module: "_" and "-" are interchangeable
register_module_router(router)
```

- Routes must live under `/api/custom-modules/<folder>/`; they require the same authentication as every other `/api/*` route.
- Core routes always win. A router that leaves its namespace, shadows a core route or overlaps a route of a module loaded earlier is refused as a whole: the module keeps its nodes and other features, and the reason appears in `route_errors` at `GET /api/custom-modules`.
- An operator can let trusted modules declare routes anywhere under `/api/`, including ones that replace a core route, by listing their folders in `LATENTFLOW_MODULE_CORE_ROUTE_OVERRIDES` (comma-separated). Auth-exempt paths (`/api/health`, `/api/auth/*`), paths outside `/api/` and websocket routes are refused even then.

### Custom Node Animations & Artwork
- By default, every custom node automatically gets a **looping 3D procedural wireframe diamond** tinted with your node's `accent` color (0 setup required).
- If you want a custom visual or looping animation for your node, drop `<node_type>.svg` (animated SVG), `<node_type>.webp`, `<node_type>.gif`, or `<node_type>.png` inside `custom_modules/my_module/assets/` — LatentFlow serves it automatically at `/api/custom-modules/asset/<node_type>`!

### Do I *have* to add translations?
**No!** English labels work automatically with zero extra files. If you want your custom module to also appear translated when users switch to Portuguese (`pt`), Spanish (`es`), Chinese (`zh`), or Russian (`ru`), just drop a `locales/<lang>.json` file inside your module — LatentFlow merges it automatically!
