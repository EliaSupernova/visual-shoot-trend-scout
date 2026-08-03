# Visual Shoot-Trend Scout

A local Codex plugin and Python CLI that converts permitted evidence into exactly three attributable shoot cards. The demo uses 50 fully synthetic observations. It performs no network access, collection, model upload, account connection, or publishing.

```sh
python3 -m scout demo --db /tmp/visual-scout.db --output /tmp/visual-scout-output
python3 -m scout package-check --root .
PYTHONDONTWRITEBYTECODE=1 python3 -m scout validate
```

Python 3.11+ and its standard library are the only requirements. Runtime data must stay outside this directory.

## Plugin source status

This folder is a validated local Codex plugin source. It is intentionally **not globally installed**, and no marketplace entry has been created. Run the safe local discoverability smoke check with:

```sh
cd visual-shoot-trend-scout
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=. python3 -m scout.plugin .
```

The bundled smoke command above is authoritative for this package. If the optional plugin-creator skill exists in another environment, its `scripts/validate_plugin.py <plugin-root>` may also be run from that skill’s root; that optional validator may require PyYAML. Future installation should use the plugin-creator personal-marketplace flow only after explicit authorization. No guessed install command is provided.

The single `validate` gate runs 21 tests, validates the plugin manifest and five skill frontmatters, validates every shipped JSON schema and synthetic example, proves the 50-fixture dry run and report, verifies exactly three distinct cards, scans every package path and required inventory item, and confirms collector/publisher capabilities remain empty. It also reports the known external limitations. From the workspace root, the focused test command is `PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s visual-shoot-trend-scout/tests -v`.
