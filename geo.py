"""Shared geo helpers (Tasks 4 and 8): ray-casting point-in-polygon on the
city GeoJSON, haversine distance, and neighbourhood lookup.

Coordinates follow GeoJSON order inside polygons: [longitude, latitude].
Public functions take (lat, lon) to match how hotels/attractions are stored.
"""
import json
import math
from functools import lru_cache

import config as C
from cache import cached_get

EARTH_RADIUS_KM = 6371.0088


def haversine(lat1, lon1, lat2, lon2):
    """Great-circle distance in kilometres between two WGS84 points."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * EARTH_RADIUS_KM * math.asin(math.sqrt(min(1.0, a)))


def _ring_contains(lon, lat, ring):
    """Ray casting: cast a ray east from the point and count edge crossings.
    An odd count means inside. Points exactly on an edge count as inside."""
    inside = False
    n = len(ring)
    for i in range(n):
        x1, y1 = ring[i][0], ring[i][1]
        x2, y2 = ring[(i + 1) % n][0], ring[(i + 1) % n][1]
        if min(x1, x2) <= lon <= max(x1, x2) and min(y1, y2) <= lat <= max(y1, y2):
            if abs((lon - x1) * (y2 - y1) - (lat - y1) * (x2 - x1)) < 1e-12:
                return True  # on the boundary
        if (y1 > lat) != (y2 > lat):  # edge straddles the ray's latitude
            x_cross = x1 + (lat - y1) * (x2 - x1) / (y2 - y1)
            if lon < x_cross:
                inside = not inside
    return inside


def point_in_polygon(lat, lon, geometry):
    """True if (lat, lon) is inside a GeoJSON Polygon or MultiPolygon geometry.
    The first ring of each polygon is the outer boundary; later rings are holes."""
    if lat is None or lon is None or not (math.isfinite(lat) and math.isfinite(lon)):
        return False
    if geometry['type'] == 'Polygon':
        polygons = [geometry['coordinates']]
    elif geometry['type'] == 'MultiPolygon':
        polygons = geometry['coordinates']
    else:
        raise ValueError(f"Unsupported geometry type: {geometry['type']}")
    for rings in polygons:
        if rings and _ring_contains(lon, lat, rings[0]) and not any(
                _ring_contains(lon, lat, hole) for hole in rings[1:]):
            return True
    return False


def _bbox(geometry):
    polygons = [geometry['coordinates']] if geometry['type'] == 'Polygon' else geometry['coordinates']
    xs = [p[0] for rings in polygons for p in rings[0]]
    ys = [p[1] for rings in polygons for p in rings[0]]
    return min(xs), min(ys), max(xs), max(ys)


def download_neighbourhoods(refresh=False):
    """Fetch SPD MCPP neighbourhood polygons (WGS84) and save them as GeoJSON."""
    params = {'where': '1=1', 'outFields': 'neighborhood,precinct',
              'returnGeometry': 'true', 'outSR': 4326, 'f': 'geojson'}
    record = cached_get(C.NEIGHBOURHOOD_URL, params, namespace='role2/geo', refresh=refresh)
    gj = record['data']
    if gj.get('type') != 'FeatureCollection' or not gj.get('features'):
        raise ValueError('Neighbourhood service did not return a FeatureCollection.')
    for f in gj['features']:
        f['properties']['neighbourhood'] = str(f['properties']['neighborhood']).strip().upper()
    gj['retrieved_at'] = record['retrieved_at']
    gj['source'] = C.NEIGHBOURHOOD_URL
    C.make_dirs()
    C.NEIGHBOURHOODS.write_text(json.dumps(gj), encoding='utf-8')
    return gj


@lru_cache(maxsize=1)
def load_neighbourhoods():
    """[(name, geometry, bbox)] for every MCPP neighbourhood."""
    if not C.NEIGHBOURHOODS.exists():
        download_neighbourhoods()
    gj = json.loads(C.NEIGHBOURHOODS.read_text(encoding='utf-8'))
    return [(f['properties']['neighbourhood'], f['geometry'], _bbox(f['geometry']))
            for f in gj['features'] if f.get('geometry')]


@lru_cache(maxsize=1)
def load_city():
    gj = json.loads(C.BOUNDARY.read_text(encoding='utf-8'))
    return [f['geometry'] for f in gj['features'] if f.get('geometry')]


def in_city(lat, lon):
    return any(point_in_polygon(lat, lon, g) for g in load_city())


def neighbourhood_of(lat, lon):
    """MCPP neighbourhood name containing the point, or None (e.g. on water)."""
    for name, geometry, (xmin, ymin, xmax, ymax) in load_neighbourhoods():
        if xmin <= lon <= xmax and ymin <= lat <= ymax and point_in_polygon(lat, lon, geometry):
            return name
    return None


if __name__ == '__main__':
    gj = download_neighbourhoods()
    print(f"Saved {len(gj['features'])} neighbourhoods to {C.NEIGHBOURHOODS}")
    # Self-checks: Pike Place Market, Space Needle, and a point in Elliott Bay.
    for label, lat, lon in [('Pike Place Market', 47.6097, -122.3422),
                            ('Space Needle', 47.6205, -122.3493),
                            ('Elliott Bay (water)', 47.6000, -122.3700)]:
        print(f'{label}: in_city={in_city(lat, lon)}, neighbourhood={neighbourhood_of(lat, lon)}')
    print('Pike Place -> Space Needle km:', round(haversine(47.6097, -122.3422, 47.6205, -122.3493), 3))
