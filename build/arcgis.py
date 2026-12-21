# Download every feature of a DC GIS (ArcGIS REST) layer query, checked against the server's own count.
# Used by fetch_cameras.py and fetch_basemap.py. The count check exists because on 19 Dec 2026 the server answered a
# 13,833-row layer with 0 rows and no error.
import json, time, urllib.request, urllib.parse

PAGE = 1000   # rows asked per request; the server may send fewer (its maxRecordCount), paging carries on regardless


def get_json(url, tries=5):
    for i in range(tries):   # the DC GIS server drops connections now and then
        try:
            d = json.load(urllib.request.urlopen(url, timeout=120))
            break
        except Exception as e:
            if i == tries - 1: raise
            print(f'  retry {i + 1} after {type(e).__name__}'); time.sleep(2 ** (i + 1))
    if 'error' in d: raise RuntimeError(d['error'])
    return d


def query(layer_url, where, fields='*', geo=False, tries=3, **extra):
    """All features of `layer_url` matching `where`. Pages until the server's count is reached; an answer that falls short
    of (or overshoots) the count, such as an empty page, is fetched again, then raises. A count of 0 returns [], so callers
    must still judge whether an empty layer is plausible."""
    name = layer_url.split('/services/')[-1]
    for attempt in range(tries):
        n = get_json(layer_url + '/query?' + urllib.parse.urlencode(dict(where=where, returnCountOnly='true', f='json')))['count']
        feats = []
        while len(feats) < n:
            q = dict(where=where, outFields=fields, f='geojson' if geo else 'json', outSR=4326, resultOffset=len(feats),
                     resultRecordCount=PAGE, orderByFields='OBJECTID', **extra)
            fs = get_json(layer_url + '/query?' + urllib.parse.urlencode(q)).get('features', [])
            if not fs: break
            feats += fs
        if len(feats) == n: return feats
        print(f'  {name}: got {len(feats)} of {n} features (attempt {attempt + 1} of {tries})')
        if attempt < tries - 1: time.sleep(20)
    raise RuntimeError(f'{name}: got {len(feats)} of {n} features after {tries} attempts')
