# Use

- `init --db PATH`: initialize SQLite.
- `ingest --db PATH --tenant ID --file JSON`: import permitted synthetic evidence.
- `run --db PATH --tenant ID --context JSON`: create exactly three context-ranked cards.
- `report --db PATH --tenant ID --output DIR`: write cards and Markdown.
- `rate`: capture `useful`, `wrong`, `already_done`, or `impossible` with a reason.
- `decide`: record a hash-bound Concept Decision or Final-Post Decision. Approval requires actor `human_reviewer`.
- `final-asset`: accept raw media identifier, caption, account, schedule, and disclosure values; the engine hashes each internally before a Final-Post Decision.
- `demo`: run the complete dry run.
- `package-check`: scan the distributable tree.
- `validate`: execute all local tests and acceptance gates in a clean temporary runtime.

Collector and publisher capability remains disabled. A future live adapter requires separate authorization and current legal/platform review.

The bundled creator context is explicitly generic and synthetic. Real creator context is tenant-private runtime input and must remain outside this package.
