# Offline tests for the refresh pipeline: a fake DC GIS server stands in for maps2.dcgis.dc.gov.
# Run: python build/test_pipeline.py   (exit code 1 if any test fails). The workflow runs it before fetching.
# Each test guards a failure seen in production; see MAINTENANCE_LOG.md.
import io, json, os, sys, time, shutil, tempfile, traceback, pathlib, datetime as dt, urllib.parse, urllib.request
from contextlib import redirect_stdout
import pandas as pd
import arcgis, fetch_basemap, fetch_cameras, letter

time.sleep = lambda s: None   # retries wait in production, not here


class FakeServer:
    """Answers ArcGIS REST queries. layers: {url suffix: dict(feats=[...], count=None, cap=1000, bad_attempts=0)}.
    count overrides the reported count; cap is the server's page limit; bad_attempts makes the first k attempts (each
    starts with a count request) return empty pages."""
    def __init__(self, layers):
        self.layers, self.attempts = layers, {k: 0 for k in layers}

    def __call__(self, url, timeout=None):
        base, qs = url.split('/query?'); q = dict(urllib.parse.parse_qsl(qs))
        k = next(k for k in self.layers if base.endswith(k)); L = self.layers[k]
        if q.get('returnCountOnly') == 'true':
            self.attempts[k] += 1
            return io.BytesIO(json.dumps({'count': L.get('count', len(L['feats']))}).encode())
        if self.attempts[k] <= L.get('bad_attempts', 0): page = []
        else:
            off, n = int(q['resultOffset']), min(int(q['resultRecordCount']), L.get('cap', 1000))
            page = L['feats'][off:off + n]
        return io.BytesIO(json.dumps({'features': page}).encode())


def serve(layers):
    urllib.request.urlopen = FakeServer(layers)
    return urllib.request.urlopen


def feats(n, geo=True):
    return [{'type': 'Feature', 'geometry': None, 'properties': {'OBJECTID': i}} if geo else {'attributes': {'OBJECTID': i}} for i in range(n)]


def quiet(f, *a):
    out = io.StringIO()
    with redirect_stdout(out): r = f(*a)
    return r, out.getvalue()


# ---------- arcgis.query ----------
def test_query_pages_past_a_smaller_server_page_limit():
    # the old loop stopped at the first page under 1,000 rows, so a server limit of 700 cut every layer to 700 rows
    serve({'L/0': dict(feats=feats(2500), cap=700)})
    got, _ = quiet(arcgis.query, 'https://x/services/L/0', '1=1')
    assert [f['properties']['OBJECTID'] for f in got] == list(range(2500))


def test_query_fetches_a_short_answer_again():
    serve({'L/0': dict(feats=feats(50), bad_attempts=1)})
    got, log = quiet(arcgis.query, 'https://x/services/L/0', '1=1')
    assert len(got) == 50 and 'got 0 of 50' in log


def test_query_raises_when_the_answer_stays_short():
    serve({'L/0': dict(feats=feats(50), bad_attempts=99)})
    try: quiet(arcgis.query, 'https://x/services/L/0', '1=1')
    except RuntimeError as e: assert 'got 0 of 50' in str(e); return
    raise AssertionError('no error raised')


# ---------- fetch_basemap ----------
def basemap_dir(n):
    d = pathlib.Path(tempfile.mkdtemp()); fetch_basemap.OUT = d; fetch_basemap.KEPT.clear()
    json.dump(dict(type='FeatureCollection', features=feats(n)), open(d / 'streets_all.geojson', 'w'))
    return d, (d / 'streets_all.geojson').read_bytes()


def test_basemap_keeps_last_good_copy_when_layer_comes_back_empty():
    # 19 Dec 2026: the street layer answered 0 features, the empty file replaced the good one and the build refused
    d, before = basemap_dir(40)
    serve({'MapServer/48': dict(feats=[])})
    ok, log = quiet(fetch_basemap.get, 'T/MapServer/48', '1=1', '*', 'streets_all.geojson')
    assert ok is False and (d / 'streets_all.geojson').read_bytes() == before
    assert fetch_basemap.KEPT == ['streets_all.geojson'] and '::warning::' in log


def test_basemap_keeps_last_good_copy_when_layer_shrinks_by_half():
    d, before = basemap_dir(40)
    serve({'MapServer/48': dict(feats=feats(19))})
    ok, _ = quiet(fetch_basemap.get, 'T/MapServer/48', '1=1', '*', 'streets_all.geojson')
    assert ok is False and (d / 'streets_all.geojson').read_bytes() == before


def test_basemap_keeps_last_good_copy_when_download_keeps_failing():
    d, before = basemap_dir(40)
    serve({'MapServer/48': dict(feats=feats(40), bad_attempts=99)})
    ok, log = quiet(fetch_basemap.get, 'T/MapServer/48', '1=1', '*', 'streets_all.geojson')
    assert ok is False and (d / 'streets_all.geojson').read_bytes() == before and 'download failed' in log


def test_basemap_writes_a_healthy_layer():
    d, _ = basemap_dir(40)
    serve({'MapServer/48': dict(feats=feats(42))})
    ok, _ = quiet(fetch_basemap.get, 'T/MapServer/48', '1=1', '*', 'streets_all.geojson')
    assert ok is True and len(json.load(open(d / 'streets_all.geojson'))['features']) == 42 and not fetch_basemap.KEPT


def test_basemap_without_previous_copy_fails_on_empty_layer():
    d = pathlib.Path(tempfile.mkdtemp()); fetch_basemap.OUT = d
    serve({'MapServer/48': dict(feats=[])})
    try: quiet(fetch_basemap.get, 'T/MapServer/48', '1=1', '*', 'streets_all.geojson')
    except RuntimeError: return
    raise AssertionError('no error raised')


def test_basemap_reports_kept_layers_to_the_workflow():
    d, _ = basemap_dir(40)
    for n in ('boundary', 'roads', 'water', 'parks', 'neighborhood_labels'):
        json.dump(dict(type='FeatureCollection', features=feats(5)), open(d / f'{n}.geojson', 'w'))
    serve({'MapServer/10': dict(feats=feats(5)), 'MapServer/24': dict(feats=feats(5)), 'MapServer/35': dict(feats=feats(5)),
           'MapServer/48': dict(feats=[])})
    out = d / 'github_output'; os.environ['GITHUB_OUTPUT'] = str(out)
    try: quiet(fetch_basemap.main)
    finally: del os.environ['GITHUB_OUTPUT']
    assert out.read_text() == 'kept_layers=roads.geojson streets_all.geojson\n'


# ---------- fetch_cameras ----------
def camera_layers(n_cams, n_tab, n_mon):
    ms = lambda d: int(pd.Timestamp(d).value // 10**6)
    mon = [{'attributes': {'OBJECTID': i, 'ENFORCEMENT_SPACE_CODE': f'ATE {i % 300:04d}', 'ENFORCEMENT_TYPE': 'Speed',
                           'YEAR_MONTH': ms('2026-10-01'), 'CAMERA_STATUS': 'Live', 'NUM_VIOLATIONS': 10, 'LAST_RECORD': ms('2026-11-27')}}
           for i in range(n_mon)]
    return {'MapServer/43': dict(feats=feats(n_cams)), 'MapServer/47': dict(feats=feats(n_tab, geo=False)), 'MapServer/46': dict(feats=mon)}


def test_cameras_refuse_a_shrunken_snapshot_and_write_nothing():
    d = pathlib.Path(tempfile.mkdtemp()); fetch_cameras.OUT = d
    serve(camera_layers(300, 500, 2000)); quiet(fetch_cameras.main)
    before = {p.name: p.read_bytes() for p in d.iterdir()}
    serve(camera_layers(300, 500, 900))   # monthly rows cut by more than half
    try: quiet(fetch_cameras.main)
    except RuntimeError as e: assert 'nothing written' in str(e)
    else: raise AssertionError('no error raised')
    assert {p.name: p.read_bytes() for p in d.iterdir()} == before


def test_cameras_write_a_complete_snapshot():
    d = pathlib.Path(tempfile.mkdtemp()); fetch_cameras.OUT = d
    serve(camera_layers(300, 500, 2000)); _, log = quiet(fetch_cameras.main)
    assert '300 cameras; 500 table rows; 2000 monthly rows' in log
    assert len(pd.read_csv(d / 'tickets_monthly.csv')) == 2000


# ---------- letter (monthly ward email) ----------
MONTHS = [str(pd.Period('2026-10') - i) for i in range(11, -1, -1)]
SITE = dict(site_url='https://example.org/', tip_amounts=[])
COR = pd.DataFrame(columns=['camera_id', 'action', 'credit', 'added'])


def cam(i, ward='1', s='live'):
    return dict(id=f'ATE {i:04d}', x=i * 10.0, y=0.0, s=s, ward=ward, loc=f'{i} block Test St NW', t='spd', m=[5] * 12, hood='Test')


def issue(recs, months, fetched, d):
    return quiet(letter.build, recs, COR, months, dt.date.fromisoformat(fetched), SITE, d, d,
                 lambda c: c['id'].replace(' ', '').lower())[0]


def test_letter_baseline_survives_rebuilds_in_the_same_month():
    # Nov-Dec 2026: every rebuild overwrote the baseline, so 11 camera changes made after the October issue went out
    # (3 new, 7 removed, 1 status) would never have reached subscribers
    d = pathlib.Path(tempfile.mkdtemp())
    october = [cam(i) for i in range(1, 6)]
    issue(october, MONTHS, '2026-11-15', d)                       # October data arrives: issue sent, baseline taken
    baseline = json.load(open(d / 'letter_state.json'))['cams']
    later = [c for c in october if c['id'] != 'ATE 0001'] + [cam(9)]
    issue(later, MONTHS, '2026-12-16', d)                         # rebuild, same data month, cameras changed
    assert json.load(open(d / 'letter_state.json'))['cams'] == baseline
    nov = MONTHS[1:] + ['2026-11']
    i, changes, _ = issue(later, nov, '2026-12-20', d)             # November data arrives
    st = json.load(open(d / 'letter_state.json'))
    assert st['month'] == '2026-11' and st['prev']['cams'] == baseline and changes['1'] == 2
    txt = i['wards']['1']['text']
    assert 'Removed: 1 block Test St NW' in txt and 'New: 9 block Test St NW' in txt


def test_letter_reports_status_change_since_the_issue_was_sent():
    d = pathlib.Path(tempfile.mkdtemp())
    issue([cam(1, s='soon'), cam(2)], MONTHS, '2026-11-15', d)
    issue([cam(1, s='warn'), cam(2)], MONTHS, '2026-12-16', d)
    i, _, _ = issue([cam(1, s='warn'), cam(2)], MONTHS[1:] + ['2026-11'], '2026-12-20', d)
    assert 'Warning period: 1 block Test St NW' in i['wards']['1']['text']


def test_letter_map_supporter_line_only_with_its_link():
    # the $0.99-a-month line must stay out of the email until site.json has its Stripe link, and must quote true numbers
    d = pathlib.Path(tempfile.mkdtemp())
    i, _, _ = issue([cam(1)], MONTHS, '2026-11-15', d)
    assert 'skip the coffee' not in i['wards']['1']['html'] and 'skip the coffee' not in i['wards']['1']['text']
    global SITE
    SITE, base = dict(SITE, map_monthly_url='https://buy.example/099', map_monthly_price='$0.99'), SITE
    try: i, _, _ = issue([cam(1)], MONTHS, '2026-11-15', d)
    finally: SITE = base
    h, t = i['wards']['1']['html'], i['wards']['1']['text']
    assert 'href="https://buy.example/099"' in h and 'Keep the map free · $0.99/month' in h
    assert 'A year costs $11.88: one $100 speed-camera ticket would pay for eight.' in t and 'https://buy.example/099' in t


if __name__ == '__main__':
    real = urllib.request.urlopen
    tests = [(n, f) for n, f in list(globals().items()) if n.startswith('test_')]
    failed = 0
    for n, f in tests:
        try: f(); print('ok  ', n)
        except Exception: failed += 1; print('FAIL', n); traceback.print_exc()
        finally: urllib.request.urlopen = real
    print(f'{len(tests) - failed} of {len(tests)} tests passed')
    sys.exit(1 if failed else 0)
