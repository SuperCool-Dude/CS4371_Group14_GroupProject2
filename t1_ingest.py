"""Download Seattle incident records, with resumable cached paging."""
import hashlib
import json
import time
from datetime import datetime, timezone

import requests
import pyarrow as pa
import pyarrow.parquet as pq
import config as C


def cached_json(url, params=None, headers=None):
    """Temporary local cache; coordinate replacing with Member 4's cache.py."""
    C.make_dirs()
    key = hashlib.sha256(json.dumps([url, params or {}], sort_keys=True).encode()).hexdigest()
    path = C.CACHE / f'{key}.json'
    if path.exists():
        return json.loads(path.read_text(encoding='utf-8'))
    time.sleep(1.05)  # before every live request; cache hits need no delay
    response = requests.get(url, params=params, headers=headers, timeout=120)
    response.raise_for_status()
    record = {'url': url, 'params': params or {},
              'retrieved_at': datetime.now(timezone.utc).isoformat(),
              'data': response.json()}
    temp = path.with_suffix('.tmp')
    temp.write_text(json.dumps(record), encoding='utf-8')
    temp.replace(path)
    return record


def date_filter():
    # Include undated offences when their report date is within the window;
    # Task 1 cleaning will explicitly remove them. Other undated rows cannot
    # reliably be assigned to the requested years.
    return (f"(offense_date >= '{C.START}' AND offense_date < '{C.END}') OR "
            f"(offense_date IS NULL AND report_date_time >= '{C.START}' "
            f"AND report_date_time < '{C.END}')")


def download_incidents():
    C.make_dirs()
    if not C.TOKEN:
        raise RuntimeError('Set SOCRATA_APP_TOKEN in your local .env file first.')
    headers = {'X-App-Token': C.TOKEN}
    schema = pa.schema([(name, pa.string()) for name in C.FIELDS])
    temporary = C.RAW.with_suffix('.partial.parquet')
    offset = 0
    timestamps = []
    with pq.ParquetWriter(temporary, schema, compression='snappy') as writer:
        while True:
            params = {'$select': ','.join(C.FIELDS), '$where': date_filter(),
                      '$order': ':id ASC', '$limit': C.PAGE_SIZE, '$offset': offset}
            page = cached_json(C.INCIDENT_URL, params, headers)
            rows = page['data']
            if not isinstance(rows, list):
                raise ValueError('Expected a list of Socrata records.')
            timestamps.append(page['retrieved_at'])
            if not rows:
                break
            # Fixed schema prevents missing keys or type changes across pages.
            records = [{name: str(row[name]) if row.get(name) is not None else None
                        for name in C.FIELDS} for row in rows]
            writer.write_table(pa.Table.from_pylist(records, schema=schema))
            offset += len(rows)
            print(f'{offset:,} rows downloaded or read from cache')
            # Continue until an empty page, even if a server caps page sizes.
    if not offset:
        raise RuntimeError('No incident data returned; check the API filter.')
    temporary.replace(C.RAW)
    manifest = {'source': C.INCIDENT_URL, 'date_filter': date_filter(),
                'raw_rows': offset, 'earliest_retrieval_utc': min(timestamps),
                'latest_retrieval_utc': max(timestamps)}
    (C.DATA / 'incident_manifest.json').write_text(json.dumps(manifest, indent=2))
    print(f'Saved {C.RAW}')


def download_boundary():
    params = {
        "where": "CityName = 'Seattle'",
        "outFields": "CityName",
        "returnGeometry": "true",
        "outSR": 4326,
        "f": "geojson"
    }

    record = cached_json(C.CITY_LIMITS_URL, params)
    geojson = record["data"]

    if geojson.get("type") != "FeatureCollection":
        raise ValueError("Invalid GeoJSON response")

    features = geojson.get("features", [])

    if not features:
        raise ValueError("No Seattle boundaries found")

    for feature in features:
        geometry = feature.get("geometry") or {}

        if geometry.get("type") not in (
            "Polygon", "MultiPolygon"
        ):
            raise ValueError("Expected polygon geometry")

    C.BOUNDARY.write_text(
        json.dumps(geojson),
        encoding="utf-8"
    )

    (C.DATA / "boundary_manifest.json").write_text(
        json.dumps({
            "source": C.CITY_LIMITS_URL,
            "params": params,
            "retrieved_at": record["retrieved_at"]
        }, indent=2),
        encoding="utf-8"
    )

    print("Seattle boundary downloaded successfully")

if __name__ == '__main__':
    download_incidents()
    download_boundary()
