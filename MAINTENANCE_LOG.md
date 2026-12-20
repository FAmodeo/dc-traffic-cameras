# Maintenance log

Incidents and fixes in the data refresh and the ward email, newest first. Each entry gives what happened, the cause,
the fix, the test that now guards against it, and what was learned. Add an entry for every failed refresh or wrong
email, and a test in `build/test_pipeline.py` for every new cause.

## 2026-12-19: refresh refused, empty street layer; ward email baseline lost changes

**What happened.** The scheduled retry of the monthly refresh (run 50491047083, 19 Dec 2026, 13:07 UTC) failed at
"Build page" with `build refused: fewer than 85% of cameras matched to a street`. The November data had arrived (DDOT:
335 cameras, 596 table rows, 15,133 monthly rows, last record 4 Dec), so the November map update and the November ward
email were held back. The site kept the 16 Dec version (October data). GitHub emailed the owner about the failed run.

**Cause 1: DC GIS answered the street layer with 0 features.** `Transportation_WebMercator/MapServer/48` returned an
empty collection with no error for both queries (`roads.geojson 0`, `streets_all.geojson 0`); the other layers were
normal. On 20 Dec the layer answered normally (same schema, 13,833 segments, byte-identical download). The cause on the
DC GIS side is unknown; it behaved like a temporary fault.

**Cause 2: the fetch scripts saved whatever arrived.** `fetch_basemap.py` overwrote the good street files with empty
ones, so one bad answer from a slow-changing layer blocked the whole refresh. Both fetch scripts also stopped paging at
the first page under 1,000 rows and never compared the result with the server's row count, so a short page or a lower
server page limit would have cut a layer silently.

**Cause 3, found while checking the fix: the ward email lost camera changes.** `letter.py` overwrote its baseline
snapshot (`data/letter_state.json`, key `cams`) on every rebuild within a data month. The baseline is meant to be the
camera list when the data month arrived, that is, what subscribers received. Rebuilds on 12 and 16 Dec absorbed 11
changes made after the October issue (15 Nov): 3 new cameras, 7 removed, 1 entering its warning period. The November
issue would have reported no changes in any ward. The bug dates from the first version of `letter.py` (9 Oct). It also
affected the October issue: 7 removals between 15 Oct and 12 Nov were never reported (the 7 warning-period starts of
that time did appear, as "Heads-up" lines). Those 7 were not backfilled, since they predate the October issue.

**Fix.**
- `build/arcgis.py` (new): one download routine for both fetch scripts. It asks the server for the row count, pages
  until the count is reached, fetches again when the answer is short, and raises if it stays short.
- `build/fetch_cameras.py`: writes nothing unless all three DDOT tables are complete and none has fallen below half of
  the last good snapshot; otherwise the job fails and the site keeps its last good version, as before.
- `build/fetch_basemap.py`: a layer that comes back empty, below half its last good size, or fails to download is
  fetched again, then its last good copy is kept. The refresh is published, and the workflow's last step fails the run
  (so the owner is emailed) naming the kept layers.
- `build/letter.py`: the baseline is taken only when a new data month arrives. `data/letter_state.json` was restored to
  its 15 Nov version (only `cams` differed), so the November issue reports the 11 changes.
- `build/build.py`: the street-match refusal now states matched cameras and the number of street segments.
- `.github/workflows/refresh.yml`: runs `build/test_pipeline.py` before fetching; 30-minute timeout to leave room for
  retries; final alert step for kept basemap layers.

**Tests.** `build/test_pipeline.py` (13 tests, offline, fake DC GIS server). Each fix was checked by putting the old
code back: every old behaviour makes at least one test fail. The new fetch scripts produce byte-identical files to the
old ones on live data (20 Dec).

**Learned.**
- A server answering "200 OK, 0 rows" is a failure mode distinct from a network error, and retries on exceptions do
  not catch it. Check every download against the server's count and against the last good copy.
- Decide per input what a bad download should do: camera data is the content, so stop and keep the last good site;
  the basemap is scenery, so keep the last good copy, publish, and alert.
- A guard that refuses to build also hides other bugs downstream: the email bug was only visible once the build ran.
  After fixing a refusal, inspect what the build would publish (here, the ward email's change counts).
- State files that define "since last time" (`letter_state.json`) must change only at the event they mark.

## Where to look when a refresh fails

- Runs: `gh api 'repos/famodeo/dc-traffic-cameras/actions/runs?per_page=10'`; log of a job:
  `gh api repos/famodeo/dc-traffic-cameras/actions/jobs/<job id>/logs`.
- The fetch step prints row counts per layer; the build prints the refusal reason.
- Reproduce locally with the commands in the README; `maps2.dcgis.dc.gov` must be reachable.
