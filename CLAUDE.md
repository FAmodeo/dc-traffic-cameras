# Notes for working on this repository

Static map of DC traffic cameras (`docs/`, GitHub Pages) rebuilt by `.github/workflows/refresh.yml` on the 12th, with
retries on the 15th, 19th and 22nd (DDOT's monthly data usually lands between the 15th and 19th). The build also writes
the monthly ward email (`docs/letter/latest.json`), which an Apps Script in the project's Google account sends; that
script is not in this repository.

## Pipeline

`build/fetch_cameras.py` and `build/fetch_basemap.py` download from `maps2.dcgis.dc.gov` through `build/arcgis.py`;
`build/build.py` builds the page, camera pages, sitemap and (via `build/letter.py`) the ward email; `build/check_accuracy.py`
writes `accuracy_check.csv`. Run `python build/test_pipeline.py` (offline, under a second) after any change to these
files. In a cloud session the DC GIS host must be allowed: the personal environment "dc-traffic-cameras" allows it.

## Rules learned from incidents (details in MAINTENANCE_LOG.md)

- Never save a downloaded layer unchecked. `arcgis.query` checks the server's row count; callers also compare with the
  last good copy. Camera data that looks wrong stops the job; a basemap layer that looks wrong keeps its last good copy,
  is published, and fails the run afterwards so the owner hears about it.
- `data/letter_state.json` holds the camera list as it was when the current data month arrived (`cams`) and the one
  before (`prev`). It changes only when a new data month arrives. Rebuilding within a month must leave it untouched; to
  repair it, restore a version from git history rather than editing it.
- After fixing a failed build, look at what it would publish, the ward email's change counts included, before calling
  it fixed.
- Every production failure gets an entry in `MAINTENANCE_LOG.md` and a test in `build/test_pipeline.py` that fails on
  the old code.
