"""Shared API cache: save every response with its retrieval time, reuse it,
and wait about 1 s before every live call.

Interface agreed in the role split: cached_get(). Written by Role 2 so Tasks 4
and 8 could run; Role 4 owns this file and may extend it.
"""
import hashlib
import json
import time
from datetime import datetime, timezone

import requests
import config as C

USER_AGENT = 'SafeStay-CS4371-student-project/1.0'
CACHE_ROOT = C.ROOT / 'cache'


def _path(namespace, method, url, params, form):
    raw = json.dumps([method, url, params or {}, form or {}], sort_keys=True)
    folder = CACHE_ROOT / namespace
    folder.mkdir(parents=True, exist_ok=True)
    return folder / f'{hashlib.sha256(raw.encode()).hexdigest()}.json'


def age_hours(retrieved_at):
    """Hours since an ISO-8601 UTC retrieval timestamp."""
    then = datetime.fromisoformat(retrieved_at)
    return (datetime.now(timezone.utc) - then).total_seconds() / 3600


def describe_age(retrieved_at):
    hours = age_hours(retrieved_at)
    if hours < 1:
        return f'{max(1, round(hours * 60))} min old'
    if hours < 48:
        return f'{hours:.1f} h old'
    return f'{hours / 24:.1f} days old'


def cached_get(url, params=None, headers=None, *, form=None, namespace='default',
               refresh=False, timeout=60, delay=1.05):
    """Return {'data', 'retrieved_at', 'from_cache', 'stale', 'error', ...}.

    form: send a POST with this form body instead of a GET (Overpass).
    refresh: skip the cache read and make a live call (the response is still
    saved). If that call fails and an older copy exists, return the older copy
    with stale=True and the error, so the caller can tell the user its age.
    """
    method = 'POST' if form is not None else 'GET'
    path = _path(namespace, method, url, params, form)
    if path.exists() and not refresh:
        record = json.loads(path.read_text(encoding='utf-8'))
        return {**record, 'from_cache': True, 'stale': False, 'error': None}
    try:
        time.sleep(delay)  # polite delay before every live request
        hdrs = {'User-Agent': USER_AGENT, **(headers or {})}
        if form is not None:
            response = requests.post(url, data=form, headers=hdrs, timeout=timeout)
        else:
            response = requests.get(url, params=params, headers=hdrs, timeout=timeout)
        response.raise_for_status()
        payload = response.json()
    except (requests.RequestException, ValueError) as exc:
        if path.exists():
            record = json.loads(path.read_text(encoding='utf-8'))
            return {**record, 'from_cache': True, 'stale': True,
                    'error': f'{type(exc).__name__}: {exc}'}
        raise
    record = {'url': url, 'method': method, 'params': params or {}, 'form': form or {},
              'retrieved_at': datetime.now(timezone.utc).isoformat(), 'data': payload}
    temp = path.with_suffix('.tmp')
    temp.write_text(json.dumps(record), encoding='utf-8')
    temp.replace(path)
    return {**record, 'from_cache': False, 'stale': False, 'error': None}


def iter_cached(namespace):
    """Yield every saved record in a namespace (used for age-labelled fallbacks)."""
    folder = CACHE_ROOT / namespace
    if not folder.exists():
        return
    for path in folder.glob('*.json'):
        try:
            yield json.loads(path.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            continue
