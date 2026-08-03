# Setup

Use Python 3.11 or newer. From this directory, run commands with `python3 -m scout`. Place runtime databases, reports, and real creator-context versions outside the package directory. No credentials are accepted or required. The bundled context is synthetic demonstration data only.

```sh
cd visual-shoot-trend-scout
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=. python3 -m scout.plugin .
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=. python3 -m scout validate
```

Run these commands from the plugin root regardless of where the source folder is stored. This validates the source folder; it does not install it globally. No marketplace file or global Codex state was changed. `README.md` describes the optional plugin-creator validator without assuming it is installed. With later explicit authorization, use the plugin-creator personal-marketplace workflow rather than inventing a direct install command.
