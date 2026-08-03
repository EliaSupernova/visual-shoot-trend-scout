---
name: validate-package
description: Verify tests, fixture demo, privacy, disabled publishing, and distributable package safety.
---
# Validate package

Run `PYTHONDONTWRITEBYTECODE=1 python3 -m scout validate`. Confirm 50 observations and canonical sources, exactly three distinct cards, complete report fields, no collector or publisher capabilities, and no databases, logs, media, caches, credentials, private identifiers, unknown paths, or runtime output in the package.
