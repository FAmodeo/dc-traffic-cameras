# Fetch DC GIS basemap layers (boundary, roads, water, parks, full street network, neighbourhood labels)
import json, os, time, pathlib
from arcgis import query
OUT = pathlib.Path(__file__).resolve().parent.parent / 'data' / 'basemap'
R = 'https://maps2.dcgis.dc.gov/dcgis/rest/services/DCGIS_DATA/'


KEPT = []   # layers kept from the last good copy in this run; the workflow's last step reports them


def get(path, where, fields, out):
    """Write one layer to OUT/out; return False if the last good copy was kept.
    The server can answer a valid but empty or much smaller layer (19 Dec 2026: 0 street segments instead of 13,833).
    A layer under half its last good size, or one that fails to download, is fetched again, then the last good file is
    kept: the basemap changes slowly, and one bad layer would otherwise block the refresh, camera data and ward email
    included. Kept layers are listed in the step output `kept_layers`, and the workflow fails after publishing."""
    f = OUT / out
    prev = len(json.load(open(f))['features']) if f.exists() else 0
    for i in range(2):
        try:
            feats = query(R + path, where, fields, geo=True, maxAllowableOffset=0.00002)
            if feats and len(feats) >= 0.5 * prev: break
            why = f'DC GIS returned {len(feats)} features, last good copy has {prev}'
        except Exception as e:
            why = f'download failed ({type(e).__name__}: {e})'
        print(f'  {out}: {why}' + ('; fetching again' if i == 0 else ''))
        if i == 0: time.sleep(30)
    else:
        if not prev: raise RuntimeError(f'{out}: {why}; no previous copy to keep')
        print(f'::warning::{out}: {why}; keeping the last good copy')
        KEPT.append(out)
        return False
    json.dump(dict(type='FeatureCollection', features=feats), open(f, 'w')); print(out, len(feats))
    return True


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    get('Administrative_Other_Boundaries_WebMercator/MapServer/10', '1=1', '*', 'boundary.geojson')
    get('Transportation_WebMercator/MapServer/48', 'FHWAFUNCTIONALCLASS<=4',
        'STREETNAME,STREETTYPE,FHWAFUNCTIONALCLASS', 'roads.geojson')
    get('Environment_Water_WebMercator/MapServer/24', "DESCRIPTION IN ('River','Lake','Pond')", 'DESCRIPTION', 'water.geojson')
    get('Recreation_WebMercator/MapServer/10', '1=1', 'NAME', 'parks.geojson')
    # full street network (block segments) for snapping cameras and neighbourhood close-ups
    get('Transportation_WebMercator/MapServer/48', '1=1',
        'ROUTENAME,STREETNAME,STREETTYPE,FHWAFUNCTIONALCLASS,SUMMARYDIRECTION,SPEEDLIMITS_IB,SPEEDLIMITS_OB,BLOCK_NAME',
        'streets_all.geojson')
    get('Administrative_Other_Boundaries_WebMercator/MapServer/35', '1=1', '*', 'neighborhood_labels.geojson')
    if KEPT and os.environ.get('GITHUB_OUTPUT'):
        with open(os.environ['GITHUB_OUTPUT'], 'a') as g: g.write(f"kept_layers={' '.join(KEPT)}\n")


if __name__ == '__main__': main()
