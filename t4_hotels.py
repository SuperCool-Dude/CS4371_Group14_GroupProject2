"""Task 4: Seattle hotel search with per-site prices, budget picks and nearby
alternatives.

Source: Xotelo (free, keyless; TripAdvisor hotel list + one nightly rate per
booking site). Every response is cached with its retrieval time (cache.py) and
live calls are spaced ~1 s apart. If the API fails, the user is told and the
newest cached prices are used, labelled with their age; if nothing is cached
for the request, the last saved search (outputs/t4_hotels.csv) is the backup.

Public interface (Task 5 / map page):
    search_hotels(check_in, nights, guests, max_price_per_night, month, limit, live)
    nearby(hotel_id, radius_km=2.0)
"""
import argparse
import calendar
import json
from datetime import date, datetime, timedelta, timezone

import pandas as pd
import config as C
from cache import cached_get, describe_age, iter_cached
from geo import haversine, in_city, neighbourhood_of

_LAST_SEARCH = None  # most recent hotels DataFrame, used by nearby()


# ---------------------------------------------------------------- dates
def default_check_in(month=None, today=None):
    """First future check-in for a month (the 15th when possible), within
    MAX_DAYS_AHEAD. Without a month: 30 days from today."""
    today = today or date.today()
    if month is None:
        return today + timedelta(days=30)
    from t2_outlook import month_number
    m = month_number(month)
    limit = today + timedelta(days=C.MAX_DAYS_AHEAD)
    for year in (today.year, today.year + 1):
        for day in (15, 1, calendar.monthrange(year, m)[1]):
            candidate = date(year, m, day)
            if today + timedelta(days=2) <= candidate <= limit:
                return candidate
    # Current month, late in the month: the earliest valid date still in it.
    candidate = today + timedelta(days=2)
    if candidate.month == m:
        return candidate
    raise ValueError(f'No future check-in in {calendar.month_name[m]} within '
                     f'{C.MAX_DAYS_AHEAD} days of {today}.')


def check_dates(check_in, nights):
    if isinstance(check_in, str):
        check_in = date.fromisoformat(check_in)
    nights = int(nights)
    if nights < 1 or nights > 30:
        raise ValueError('Nights must be between 1 and 30.')
    today = date.today()
    if check_in <= today:
        raise ValueError(f'Check-in {check_in} must be in the future.')
    if check_in > today + timedelta(days=C.MAX_DAYS_AHEAD):
        raise ValueError(f'Check-in must be within about 11 months ({C.MAX_DAYS_AHEAD} days).')
    return check_in, check_in + timedelta(days=nights)


# ---------------------------------------------------------------- API calls
def list_hotels(limit=C.HOTEL_LIMIT, refresh=False):
    """Seattle hotels with coordinates inside city limits (TripAdvisor order)."""
    rows, offset, retrieved, warnings = [], 0, [], []
    while len(rows) < limit:
        params = {'location_key': C.TRIPADVISOR_LOCATION, 'offset': offset, 'limit': 100}
        record = cached_get(C.XOTELO_LIST_URL, params, namespace='role2/hotel_list', refresh=refresh)
        if record['stale']:
            warnings.append(f"Hotel list API failed ({record['error']}); using cached list "
                            f"({describe_age(record['retrieved_at'])}).")
        body = record['data']
        if body.get('error'):
            raise RuntimeError(f"Xotelo list error: {body['error']}")
        page = body['result']['list']
        retrieved.append(record['retrieved_at'])
        for h in page:
            geo = h.get('geo') or {}
            lat, lon = geo.get('latitude'), geo.get('longitude')
            if lat is None or lon is None or not in_city(lat, lon):
                continue
            review = h.get('review_summary') or {}
            rows.append({'hotel_id': h['key'], 'name': h['name'],
                         'accommodation_type': h.get('accommodation_type'),
                         'lat': float(lat), 'lon': float(lon),
                         'neighbourhood': neighbourhood_of(lat, lon),
                         'rating': review.get('rating'), 'review_count': review.get('count'),
                         'url': h.get('url')})
        offset += len(page)
        if not page or offset >= body['result'].get('total_count', 0):
            break
    return pd.DataFrame(rows[:limit]), warnings


def fetch_rates(hotel_id, chk_in, chk_out, guests=2, refresh=False):
    """Nightly price from every booking site for one hotel and stay."""
    params = {'hotel_key': hotel_id, 'chk_in': chk_in.isoformat(), 'chk_out': chk_out.isoformat(),
              'adults': int(guests), 'rooms': 1, 'currency': 'USD'}
    dates = f'{chk_in.isoformat()} to {chk_out.isoformat()}'
    try:
        record = cached_get(C.XOTELO_RATES_URL, params, namespace='role2/hotel_rates', refresh=refresh)
    except Exception as exc:
        # No live answer and nothing cached for this exact stay: use the
        # newest cached prices for this hotel from other dates, clearly labelled.
        older = [r for r in iter_cached('role2/hotel_rates')
                 if r['params'].get('hotel_key') == hotel_id
                 and r['params'].get('adults') == int(guests) and not r['data'].get('error')]
        if not older:
            return {'rates': [], 'retrieved_at': None, 'source': 'unavailable',
                    'price_dates': None, 'error': f'{type(exc).__name__}: {exc}'}
        record = {**max(older, key=lambda r: r['retrieved_at']), 'stale': True, 'from_cache': True,
                  'error': f'{type(exc).__name__}: {exc}'}
        p = record['params']
        dates = f"{p['chk_in']} to {p['chk_out']}"
    body = record['data']
    if body.get('error'):
        return {'rates': [], 'retrieved_at': record['retrieved_at'], 'source': 'unavailable',
                'price_dates': None, 'error': str(body['error'])}
    rates = [r for r in (body.get('result') or {}).get('rates') or []
             if isinstance(r.get('rate'), (int, float)) and r['rate'] > 0]
    if record['stale']:
        other = record['params'].get('chk_in') != chk_in.isoformat()
        source = 'cached, other dates (API failed)' if other else 'cached (API failed)'
    else:
        source = 'cached' if record['from_cache'] else 'live'
    return {'rates': rates, 'retrieved_at': record['retrieved_at'], 'source': source,
            'price_dates': dates, 'error': record['error']}


# ---------------------------------------------------------------- search
def _top5_neighbourhoods(month):
    from t2_outlook import get_outlook
    return get_outlook(month, include_summary=False)['top_5_most']


def _snapshot_fallback(warnings):
    """Last saved search: used only when the hotel list itself is unavailable."""
    if not C.HOTEL_SNAPSHOT.exists():
        raise RuntimeError('Hotel API unavailable and no saved hotel snapshot exists.')
    df = pd.read_csv(C.HOTEL_SNAPSHOT)
    df['price_source'] = 'saved snapshot (API failed)'
    df['price_age'] = df.retrieved_at.map(lambda t: describe_age(t) if isinstance(t, str) else 'unknown')
    warnings.append('Hotel API unavailable: showing the last saved search from '
                    f't4_hotels.csv (check-in {df.check_in.iloc[0]}); prices may be out of date.')
    return df


def search_hotels(check_in=None, nights=2, guests=2, max_price_per_night=None, month=None,
                  limit=C.HOTEL_LIMIT, live=False):
    """Search Seattle hotels and price each one on every booking site.

    live=True fetches fresh prices (still cached); live=False reuses cached
    responses when they exist. Returns a dict with:
      hotels: one row per hotel (prices by site, cheapest site, stay total, ...)
      cheapest_in_budget, cheapest_in_budget_outside_top5: dict rows or None
      top5_neighbourhoods: Task 2's five most-reported neighbourhoods
      warnings: messages for the user (API failures, cached data age)
    """
    global _LAST_SEARCH
    if check_in is None:
        check_in = default_check_in(month)
    chk_in, chk_out = check_dates(check_in, nights)
    nights = (chk_out - chk_in).days
    warnings = []
    try:
        hotels, list_warnings = list_hotels(limit, refresh=live)
        warnings += list_warnings
    except Exception as exc:
        warnings.append(f'Hotel list API failed ({type(exc).__name__}).')
        hotels = None
    if hotels is None or hotels.empty:
        df = _snapshot_fallback(warnings)
    else:
        priced, failures = [], 0
        for h in hotels.to_dict('records'):
            info = fetch_rates(h['hotel_id'], chk_in, chk_out, guests, refresh=live)
            failures += info['source'] != 'live' and info['source'] != 'cached'
            by_site = {r['name']: float(r['rate']) for r in sorted(info['rates'], key=lambda r: r['rate'])}
            cheapest_site = next(iter(by_site), None)
            cheapest = by_site[cheapest_site] if cheapest_site else None
            priced.append({**h, 'check_in': chk_in.isoformat(), 'check_out': chk_out.isoformat(),
                           'nights': nights, 'guests': int(guests),
                           'prices_by_site': json.dumps(by_site), 'n_sites': len(by_site),
                           'cheapest_site': cheapest_site, 'cheapest_price_per_night': cheapest,
                           'stay_total': round(cheapest * nights, 2) if cheapest else None,
                           'price_source': info['source'], 'price_dates': info['price_dates'],
                           'retrieved_at': info['retrieved_at'],
                           'price_age': describe_age(info['retrieved_at']) if info['retrieved_at'] else None})
        df = pd.DataFrame(priced)
        if failures:
            warnings.append(f'Price API failed for {failures} of {len(df)} hotels; those show '
                            'cached prices labelled with their age (and their dates if they are '
                            'for a different stay), or no price if none was cached.')
    month_num = date.fromisoformat(str(df.check_in.iloc[0])).month
    top5 = _top5_neighbourhoods(month_num)
    df['in_top5_neighbourhood'] = df.neighbourhood.isin(top5)
    budget = float(max_price_per_night) if max_price_per_night else None
    df['within_budget'] = (df.cheapest_price_per_night <= budget) if budget else df.cheapest_price_per_night.notna()
    df = df.sort_values(['cheapest_price_per_night', 'name'], na_position='last').reset_index(drop=True)
    in_budget = df[df.within_budget]
    outside = in_budget[~in_budget.in_top5_neighbourhood]
    _LAST_SEARCH = df
    return {'hotels': df,
            'check_in': chk_in.isoformat(), 'check_out': chk_out.isoformat(), 'nights': nights,
            'guests': int(guests), 'max_price_per_night': budget,
            'cheapest_in_budget': in_budget.iloc[0].to_dict() if len(in_budget) else None,
            'cheapest_in_budget_outside_top5': outside.iloc[0].to_dict() if len(outside) else None,
            'top5_neighbourhoods': top5, 'warnings': warnings,
            'source': 'Xotelo hotel API (TripAdvisor data), https://xotelo.com',
            'searched_at': datetime.now(timezone.utc).isoformat()}


def nearby(hotel_id, radius_km=2.0, hotels=None):
    """All other hotels within radius_km of a hotel, cheapest first, with
    distance and neighbourhood. Uses the last search (or the saved snapshot)."""
    if hotels is None:
        hotels = _LAST_SEARCH if _LAST_SEARCH is not None else pd.read_csv(C.HOTEL_SNAPSHOT)
    match = hotels[hotels.hotel_id == hotel_id]
    if match.empty:
        raise KeyError(f'Unknown hotel_id {hotel_id!r}; run search_hotels() first.')
    base = match.iloc[0]
    out = hotels[hotels.hotel_id != hotel_id].copy()
    out['distance_km'] = [round(haversine(base.lat, base.lon, la, lo), 3) for la, lo in zip(out.lat, out.lon)]
    out = out[out.distance_km <= radius_km]
    out = out.sort_values(['cheapest_price_per_night', 'distance_km'], na_position='last')
    out.insert(0, 'picked_hotel_id', hotel_id)
    out.insert(1, 'picked_hotel', base['name'])
    cols = ['picked_hotel_id', 'picked_hotel', 'hotel_id', 'name', 'distance_km', 'neighbourhood',
            'cheapest_price_per_night', 'cheapest_site', 'stay_total', 'price_source', 'retrieved_at']
    return out[cols].reset_index(drop=True)


# ---------------------------------------------------------------- CLI
def _describe(label, row):
    if row is None:
        return f'{label}: none found'
    return (f"{label}: {row['name']} ({row['neighbourhood']}) ${row['cheapest_price_per_night']:.0f}/night "
            f"on {row['cheapest_site']}, stay total ${row['stay_total']:.2f} "
            f"[{row['price_source']}, retrieved {row['retrieved_at']}]")


def main():
    p = argparse.ArgumentParser(description='Task 4: Seattle hotel search')
    p.add_argument('--check-in', help='YYYY-MM-DD (default: 30 days from today)')
    p.add_argument('--nights', type=int, default=2)
    p.add_argument('--guests', type=int, default=2)
    p.add_argument('--budget', type=float, default=250, help='max price per night (USD)')
    p.add_argument('--limit', type=int, default=C.HOTEL_LIMIT)
    p.add_argument('--live', action='store_true', help='fetch fresh prices instead of reusing the cache')
    p.add_argument('--demo', action='store_true', help=f'live search of {C.DEMO_HOTEL_LIMIT} hotels')
    args = p.parse_args()
    if args.demo:
        args.live, args.limit = True, C.DEMO_HOTEL_LIMIT
    C.make_dirs()
    res = search_hotels(args.check_in, args.nights, args.guests, args.budget, limit=args.limit, live=args.live)
    df = res['hotels']
    for w in res['warnings']:
        print('WARNING:', w)
    if not args.demo:  # the demo search must not overwrite the full snapshot
        df.to_csv(C.HOTEL_SNAPSHOT, index=False)
    priced = df.cheapest_price_per_night.notna().sum()
    lines = [f"Seattle hotels: {len(df)} retrieved, {priced} priced; check-in {res['check_in']}, "
             f"{res['nights']} nights, {res['guests']} guests, budget ${args.budget:.0f}/night",
             f"Task 2 top-5 neighbourhoods for that month: {', '.join(res['top5_neighbourhoods'])}",
             _describe('Cheapest within budget', res['cheapest_in_budget']),
             _describe('Cheapest within budget outside top-5', res['cheapest_in_budget_outside_top5'])]
    picks = [r['hotel_id'] for r in (res['cheapest_in_budget'], res['cheapest_in_budget_outside_top5']) if r]
    # Also show a central downtown hotel so the nearby file covers 2+ distinct hotels.
    central = df[df.neighbourhood == 'DOWNTOWN COMMERCIAL'].hotel_id.tolist()
    picks = list(dict.fromkeys(picks + central[:1] + df.hotel_id.tolist()[:2]))[:3]
    near = pd.concat([nearby(h) for h in picks], ignore_index=True)
    if not args.demo:
        near.to_csv(C.OUTPUTS / 't4_nearby.csv', index=False)
    for h in picks:
        sub = near[near.picked_hotel_id == h]
        lines.append(f"Within 2 km of {df.loc[df.hotel_id == h, 'name'].iloc[0]}: {len(sub)} hotels")
    text = '\n'.join(lines)
    if not args.demo:
        (C.OUTPUTS / 't4_results.txt').write_text(text + '\n', encoding='utf-8')
    print(df[['name', 'neighbourhood', 'cheapest_site', 'cheapest_price_per_night', 'stay_total',
              'n_sites', 'price_source']].head(20).to_string(index=False))
    print(text)


if __name__ == '__main__':
    main()
