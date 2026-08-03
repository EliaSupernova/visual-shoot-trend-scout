---
name: ingest-permitted-evidence
description: Validate and import attributable synthetic or separately permitted local evidence.
---
# Ingest permitted evidence

Inspect the local JSON against `schemas/evidence.schema.json`. Confirm explicit rights and tenant ownership. The packaged engine accepts synthetic provenance only. Run `python3 -m scout ingest` and report accepted, rejected, and duplicate counts.
