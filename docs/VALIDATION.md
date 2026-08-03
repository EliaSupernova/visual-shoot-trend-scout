# Validation

Run `PYTHONDONTWRITEBYTECODE=1 python3 -m scout validate` from the package root. It coordinates all 21 tests, checks the plugin manifest and five skill frontmatters, loads every JSON schema and synthetic example, recomputes sample-card hashes, runs a clean temporary demo, verifies exact observation/source/card counts, report completeness, required package inventory, and disabled collector/publisher capabilities. Expected: plugin manifest passed, five skills, source validated but not globally installed, 50 observations, 50 canonical sources, three distinct cards, no package errors, and an explicit list of known external limitations.

From the workspace root, the focused suite is `PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s visual-shoot-trend-scout/tests -v`. Bytecode caches are forbidden package paths rather than silently excluded.
