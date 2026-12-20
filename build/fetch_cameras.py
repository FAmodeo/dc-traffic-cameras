# Snapshot DDOT automated-camera feeds (locations, start dates, monthly tickets)
# Writes nothing unless every download is complete (checked against the server's count) and none of the three tables
# has shrunk below half of the last good snapshot, so a failed or implausible run keeps the last good snapshot.
import json, time, datetime as dt, pandas as pd, pathlib
from arcgis import query
OUT = pathlib.Path(__file__).resolve().parent.parent / 'data'
B = 'https://maps2.dcgis.dc.gov/dcgis/rest/services/DCGIS_DATA/Public_Safety_WebMercator/MapServer/'


def last_good():
    """Row counts of the snapshot on disk: cameras, table rows, monthly rows (0 where a file is missing)."""
    n = lambda p, f: f(p) if p.exists() else 0
    return (n(OUT / 'cameras.geojson', lambda p: len(json.load(open(p))['features'])),
            n(OUT / 'cameras_table.csv', lambda p: len(pd.read_csv(p))),
            n(OUT / 'tickets_monthly.csv', lambda p: len(pd.read_csv(p))))


def main():
    since = (dt.date.today().replace(day=1) - dt.timedelta(days=640)).replace(day=1)   # ~21 months of monthly counts
    prev = last_good()
    for i in range(2):
        cams = query(B + '43', '1=1', geo=True)
        tab_f = query(B + '47', '1=1')
        v_f = query(B + '46', f"YEAR_MONTH >= DATE '{since:%Y-%m-%d}'")
        got = (len(cams), len(tab_f), len(v_f))
        if all(g and g >= 0.5 * p for g, p in zip(got, prev)): break
        print(f'  rows (cameras, table, monthly) {got}; last good snapshot {prev}' + ('; fetching again' if i == 0 else ''))
        if i == 0: time.sleep(60)
    else:
        raise RuntimeError(f'DDOT layers implausibly small: {got} rows vs {prev} in the last good snapshot; nothing written')
    tab = pd.DataFrame([f['attributes'] for f in tab_f])
    v = pd.DataFrame([f['attributes'] for f in v_f])
    v['YEAR_MONTH'] = pd.to_datetime(v.YEAR_MONTH, unit='ms').dt.strftime('%Y-%m')
    v['LAST_RECORD'] = pd.to_datetime(v.LAST_RECORD, unit='ms')

    json.dump(dict(type='FeatureCollection', features=cams), open(OUT / 'cameras.geojson', 'w'))
    tab.to_csv(OUT / 'cameras_table.csv', index=False)
    v[['ENFORCEMENT_SPACE_CODE', 'ENFORCEMENT_TYPE', 'YEAR_MONTH', 'CAMERA_STATUS', 'NUM_VIOLATIONS', 'LAST_RECORD']] \
        .sort_values(['ENFORCEMENT_SPACE_CODE', 'YEAR_MONTH']).to_csv(OUT / 'tickets_monthly.csv', index=False)
    json.dump({'fetched': dt.date.today().isoformat()}, open(OUT / 'fetched.json', 'w'))
    print(len(cams), 'cameras;', len(tab), 'table rows;', len(v), 'monthly rows; last record', v.LAST_RECORD.max())


if __name__ == '__main__': main()
