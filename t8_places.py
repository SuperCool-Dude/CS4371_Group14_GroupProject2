"""Task 8: Seattle attractions and neighbourhoods for a month and budget.

Sources: OpenStreetMap via the Overpass API (attractions), Task 2 monthly
reported-incident averages, Task 4 hotel prices, SPD MCPP polygons (geo.py).

Public interface (Task 5 / map page):
    best_places(month, budget, check_in=None, nights=2, guests=2, live=False)

Scoring rules (documented for the report)
-----------------------------------------
Attraction score = 0.40 * notable + 0.20 * visitor_type
                   + 0.25 * hotel_access + 0.15 * lower_incidents
  notable          1 if the OSM object links to a Wikipedia article, 0.5 if it
                   only has a Wikidata item, else 0. OSM has no visitor counts;
                   an encyclopedia article is an objective, reproducible proxy
                   for significance. Many small Seattle parks carry a Wikidata
                   item from a bulk import, so Wikidata alone counts half.
  visitor_type     1 for museums, galleries, zoos, aquariums, theme parks and
                   tourism=attraction; 0.75 for viewpoints; 0.25 for parks.
                   Parks are 81% of the results; without this term small local
                   parks outrank landmarks such as the Space Needle.
  hotel_access     min(hotels within 1 km priced at or under the budget, 5) / 5.
                   Being able to stay nearby within budget is the core trip
                   need; capped at 5 so dense downtown blocks don't dominate.
  lower_incidents  1 - percentile rank of the neighbourhood's average reported
                   incidents for the chosen month (among all neighbourhoods).
                   Ranks, not raw counts, because counts are heavily skewed.
                   Lowest weight: counts reflect activity and population, not
                   personal risk.
Neighbourhood score = 0.30 * attractions + 0.30 * hotels_in_budget
                      + 0.25 * lower_incidents + 0.15 * affordability
  attractions      min-max of the sum of (notable + visitor_type) over the
                   neighbourhood's attractions, so landmarks weigh more than
                   pocket parks.
  hotels_in_budget min-max of hotels priced at or under the budget.
  lower_incidents  as above.
  affordability    1 - min-max of the median cheapest nightly price of the
                   neighbourhood's hotels; 0 if it has no priced hotels.
"""
import argparse
import calendar
import json
import re

import pandas as pd
import config as C
from cache import cached_get, iter_cached
from geo import haversine, in_city, neighbourhood_of
from t2_outlook import get_outlook, month_number
from t4_hotels import default_check_in, search_hotels

TOURISM = ['museum', 'gallery', 'viewpoint', 'zoo', 'aquarium', 'theme_park', 'attraction']
W_ATTRACTION = {'notable': 0.40, 'visitor_type': 0.20, 'hotel_access': 0.25,
                'lower_incidents': 0.15}
TYPE_VALUE = {'museum': 1.0, 'gallery': 1.0, 'zoo': 1.0, 'aquarium': 1.0, 'theme_park': 1.0,
              'attraction': 1.0, 'viewpoint': 0.75, 'park': 0.25}
W_NEIGHBOURHOOD = {'attractions': 0.30, 'hotels_in_budget': 0.30,
                   'lower_incidents': 0.25, 'affordability': 0.15}


# ---------------------------------------------------------------- attractions
def overpass_query():
    s, w, n, e = C.SEATTLE_BBOX
    box = f'({s},{w},{n},{e})'
    return (f'[out:json][timeout:120];('
            f'nwr["tourism"~"^({"|".join(TOURISM)})$"]["name"]{box};'
            f'nwr["leisure"="park"]["name"]{box};'
            f');out center tags;')


def _overpass(refresh=False):
    """Run the query on the first Overpass server that answers (all cached)."""
    form = {'data': overpass_query()}
    if not refresh:  # reuse a saved answer from whichever mirror produced it
        saved = [r for r in iter_cached('role2/overpass') if r.get('form') == form]
        if saved:
            return max(saved, key=lambda r: r['retrieved_at'])
    errors = []
    for url in C.OVERPASS_URLS:
        try:
            record = cached_get(url, form=form, namespace='role2/overpass',
                                refresh=refresh, timeout=180)
            if record['data'].get('elements') is not None:
                return record
        except Exception as exc:
            errors.append(f'{url}: {type(exc).__name__}')
    raise RuntimeError('All Overpass servers failed: ' + '; '.join(errors))


def _norm(name):
    return re.sub(r'[^a-z0-9]', '', name.lower())


def fetch_attractions(refresh=False):
    """Named attractions inside city limits with coordinates, type,
    Wikipedia/Wikidata flag and MCPP neighbourhood (ray-casting)."""
    record = _overpass(refresh)
    rows = []
    for el in record['data']['elements']:
        tags = el.get('tags', {})
        lat = el.get('lat', (el.get('center') or {}).get('lat'))
        lon = el.get('lon', (el.get('center') or {}).get('lon'))
        name = tags.get('name', '').strip()
        if not name or lat is None or lon is None or not in_city(lat, lon):
            continue
        kind = tags['tourism'] if tags.get('tourism') in TOURISM else 'park'
        rows.append({'osm_id': f"{el['type']}/{el['id']}", 'name': name, 'kind': kind,
                     'lat': float(lat), 'lon': float(lon),
                     'has_wiki': bool(tags.get('wikipedia') or tags.get('wikidata')),
                     'wikidata': tags.get('wikidata'), 'wikipedia': tags.get('wikipedia')})
    df = pd.DataFrame(rows)
    # One row per place: the same name within 500 m is the same attraction
    # (e.g. a park polygon and its attraction node). Keep the wiki-linked one.
    df = df.sort_values(['has_wiki', 'kind'], ascending=[False, True]).reset_index(drop=True)
    kept = []
    for r in df.itertuples():
        if not any(_norm(r.name) == _norm(k.name) and haversine(r.lat, r.lon, k.lat, k.lon) < 0.5
                   for k in kept):
            kept.append(r)
    df = pd.DataFrame([k._asdict() for k in kept]).drop(columns='Index')
    df['neighbourhood'] = [neighbourhood_of(la, lo) for la, lo in zip(df.lat, df.lon)]
    df['osm_retrieved_at'] = record['retrieved_at']
    return df


# ---------------------------------------------------------------- scoring
def _minmax(s):
    s = s.astype(float)
    span = s.max() - s.min()
    return (s - s.min()) / span if span else s * 0.0


def score_attractions(attr, hotels, incidents):
    """Add Task 2 incidents, nearby hotels and the attraction score."""
    attr = attr.merge(incidents[['neighbourhood', 'month_avg_incidents', 'lower_incidents']],
                      on='neighbourhood', how='left')
    priced = hotels[hotels.cheapest_price_per_night.notna()]
    within, in_budget, cheapest, price, dist = [], [], [], [], []
    for a in attr.itertuples():
        d = [haversine(a.lat, a.lon, h.lat, h.lon) for h in hotels.itertuples()]
        near = hotels.assign(distance_km=d)
        near = near[near.distance_km <= 1.0]
        near_priced = near[near.hotel_id.isin(priced.hotel_id)].sort_values('cheapest_price_per_night')
        within.append(len(near))
        in_budget.append(int(near.within_budget.sum()))
        if len(near_priced):
            best = near_priced.iloc[0]
            cheapest.append(best['name'])
            price.append(best.cheapest_price_per_night)
            dist.append(round(best.distance_km, 3))
        else:
            cheapest.append(None); price.append(None); dist.append(None)
    attr['hotels_within_1km'] = within
    attr['hotels_in_budget_1km'] = in_budget
    attr['cheapest_nearby_hotel'] = cheapest
    attr['cheapest_nearby_price'] = price
    attr['cheapest_nearby_km'] = dist
    attr['notable'] = [1.0 if isinstance(wp, str) and wp else (0.5 if isinstance(wd, str) and wd else 0.0)
                       for wp, wd in zip(attr.wikipedia, attr.wikidata)]
    attr['visitor_type'] = attr.kind.map(TYPE_VALUE).fillna(0.25)
    attr['hotel_access'] = attr.hotels_in_budget_1km.clip(upper=5) / 5
    attr['score'] = sum(w * attr[k] for k, w in W_ATTRACTION.items())
    # Without a neighbourhood (e.g. a pier over water) there is no incident
    # figure to show, so the place is listed but not ranked.
    attr.loc[attr.month_avg_incidents.isna(), 'score'] = float('nan')
    attr = attr.sort_values(['score', 'hotels_in_budget_1km', 'name'],
                            ascending=[False, False, True], na_position='last').reset_index(drop=True)
    attr['rank'] = range(1, len(attr) + 1)
    attr.loc[attr.score.isna(), 'rank'] = pd.NA
    return attr


def score_neighbourhoods(attr, hotels, incidents):
    a = (attr.assign(value=attr.notable + attr.visitor_type, is_notable=attr.notable == 1.0)
         .groupby('neighbourhood').agg(n_attractions=('name', 'size'),
                                       n_notable=('is_notable', 'sum'),
                                       attraction_value=('value', 'sum')))
    h = hotels.groupby('neighbourhood').agg(n_hotels=('hotel_id', 'size'),
                                            hotels_in_budget=('within_budget', 'sum'),
                                            median_price=('cheapest_price_per_night', 'median'))
    nb = incidents.set_index('neighbourhood')[['month_avg_incidents', 'avg_persons',
                                               'avg_property', 'lower_incidents']]
    nb = nb.join(a, how='left').join(h, how='left')
    nb = nb[nb.n_attractions.notna() | nb.n_hotels.notna()]  # places a visitor might go
    for col in ('n_attractions', 'n_notable', 'n_hotels', 'hotels_in_budget'):
        nb[col] = nb[col].fillna(0).astype(int)
    nb['attraction_value'] = nb.attraction_value.fillna(0.0)
    nb['attractions'] = _minmax(nb.attraction_value)
    nb['hotels_in_budget_score'] = _minmax(nb.hotels_in_budget)
    nb['affordability'] = (1 - _minmax(nb.median_price.dropna())).reindex(nb.index).fillna(0.0)
    nb['score'] = (W_NEIGHBOURHOOD['attractions'] * nb.attractions
                   + W_NEIGHBOURHOOD['hotels_in_budget'] * nb.hotels_in_budget_score
                   + W_NEIGHBOURHOOD['lower_incidents'] * nb.lower_incidents
                   + W_NEIGHBOURHOOD['affordability'] * nb.affordability)
    nb = nb.reset_index().sort_values(['score', 'neighbourhood'], ascending=[False, True])
    nb['rank'] = range(1, len(nb) + 1)
    return nb.reset_index(drop=True)


# ---------------------------------------------------------------- summary
SUMMARY_SYSTEM = (
    'You write short, factual travel summaries for Seattle. Use ONLY the rows '
    'provided. Every number you write must appear exactly as shown in the rows; '
    'do not calculate, round or invent numbers, and do not use numbered lists. '
    'Describe incident figures as "average reported incidents" for the month, '
    'based on 2022-2024 police reports. Never call a place safe, unsafe, '
    'dangerous or crime-ridden, and do not equate reported incidents with '
    'personal risk. Mention that hotel prices are nightly rates at retrieval time.')


def summary_rows(top10, top5):
    a = top10[['rank', 'name', 'kind', 'neighbourhood', 'month_avg_incidents',
               'hotels_in_budget_1km', 'cheapest_nearby_hotel', 'cheapest_nearby_price']]
    n = top5[['rank', 'neighbourhood', 'n_attractions', 'month_avg_incidents',
              'hotels_in_budget', 'median_price']]
    a = a.astype({'rank': int})
    return ('TOP ATTRACTIONS\n' + a.to_csv(index=False, float_format='%.2f')
            + '\nTOP NEIGHBOURHOODS\n' + n.to_csv(index=False, float_format='%.2f'))


def fallback_summary(top10, top5, month_name, budget):
    """Template summary (no LLM): every number is copied from the rows."""
    lines = [f'Top attractions for {month_name} with a ${budget:.2f} nightly budget:']
    for r in top10.head(5).itertuples():
        hotel = (f'; cheapest hotel within 1 km is {r.cheapest_nearby_hotel} at '
                 f'${r.cheapest_nearby_price:.2f}/night') if r.cheapest_nearby_hotel else ''
        lines.append(f'- {r.name} ({r.kind}, {r.neighbourhood}): {r.hotels_in_budget_1km} hotels '
                     f'within 1 km at or under budget{hotel}.')
    lines.append('Top neighbourhoods:')
    for r in top5.itertuples():
        price = f'${r.median_price:.2f}' if pd.notna(r.median_price) else 'n/a'
        lines.append(f'- {r.neighbourhood}: {r.n_attractions} attractions, {r.hotels_in_budget} hotels '
                     f'in budget, median price {price}/night, {r.month_avg_incidents:.2f} average '
                     f'reported incidents in {month_name} (2022-2024).')
    return '\n'.join(lines)


def llm_summary(rows):
    """Grounded summary via Role 3's llm.py; None unless the number check passes."""
    try:
        from llm import call_llm, number_check, find_unsupported_numbers
    except ImportError:
        return None, 'Shared LLM module unavailable; showing the template summary.'
    base_user = 'Summarize these Seattle attractions and neighbourhoods for a visitor:\n' + rows
    user = base_user
    try:
        for _ in range(2):  # one retry with feedback, then fall back to the table
            answer = call_llm(SUMMARY_SYSTEM, user)
            # Rounding a source number to 0 or 1 decimals is accepted (e.g. 306.67 -> 306.7).
            if isinstance(answer, str) and answer.strip() and number_check(answer, rows, allowed=(2022, 2024), tolerance=(0, 1)) is True:
                return answer.strip(), 'passed'
            bad = find_unsupported_numbers(answer or '', rows, allowed=(2022, 2024), tolerance=(0, 1))
            user = (base_user + '\n\nYour previous draft used numbers that are not in the rows ('
                    + ', '.join(bad[:10]) + '). Rewrite it using only numbers copied from the rows, '
                    'and do not add up or derive new numbers.')
    except Exception as exc:
        return None, f'LLM unavailable ({type(exc).__name__}); showing the template summary.'
    return None, 'LLM summary failed the number check; showing the template summary.'


# ---------------------------------------------------------------- public API
def best_places(month, budget, check_in=None, nights=2, guests=2, live=False,
                include_summary=True, refresh_places=False):
    """Top 10 attractions and top 5 neighbourhoods for a month and nightly budget."""
    m = month_number(month)
    budget = float(budget)
    outlook = get_outlook(m, include_summary=False)
    incidents = outlook['all_neighbourhoods'].rename(columns={'avg_incidents': 'month_avg_incidents'})
    incidents['lower_incidents'] = 1 - incidents.month_avg_incidents.rank(pct=True)
    res = search_hotels(check_in or default_check_in(m), nights, guests, budget, live=live)
    hotels = res['hotels']
    attr = score_attractions(fetch_attractions(refresh_places), hotels, incidents)
    nbs = score_neighbourhoods(attr, hotels, incidents)
    top10 = attr[attr['rank'].notna()].head(10)
    top5 = nbs.head(5)
    rows = summary_rows(top10, top5)
    summary, status = llm_summary(rows) if include_summary else (None, 'Summary not requested.')
    return {'month': m, 'budget': budget, 'check_in': res['check_in'], 'nights': res['nights'],
            'attractions': attr, 'neighbourhoods': nbs, 'top_10_attractions': top10,
            'top_5_neighbourhoods': top5, 'hotels': hotels,
            'summary': summary, 'summary_status': status,
            'fallback_summary': fallback_summary(top10, top5, calendar.month_name[m], budget),
            'summary_rows': rows, 'warnings': res['warnings'],
            'sources': {'attractions': f"OpenStreetMap contributors via Overpass API "
                                       f"(retrieved {attr.osm_retrieved_at.iloc[0]})",
                        'incidents': 'Seattle Police Department, data.seattle.gov (2022-2024)',
                        'hotels': res['source'],
                        'neighbourhoods': 'SPD Micro-Community Policing Plan boundaries'}}


def export(month, budget, **kw):
    C.make_dirs()
    r = best_places(month, budget, **kw)
    label = calendar.month_name[r['month']].lower()
    attr_cols = ['rank', 'name', 'kind', 'lat', 'lon', 'has_wiki', 'wikidata', 'wikipedia',
                 'neighbourhood', 'month_avg_incidents', 'hotels_within_1km', 'hotels_in_budget_1km',
                 'cheapest_nearby_hotel', 'cheapest_nearby_price', 'cheapest_nearby_km',
                 'notable', 'visitor_type', 'hotel_access', 'lower_incidents', 'score', 'osm_id',
                 'osm_retrieved_at']
    r['attractions'][attr_cols].to_csv(C.OUTPUTS / f't8_attractions_{label}.csv', index=False,
                                       float_format='%.4f')
    nb_cols = ['rank', 'neighbourhood', 'n_attractions', 'n_notable', 'month_avg_incidents',
               'avg_persons', 'avg_property', 'n_hotels', 'hotels_in_budget', 'median_price',
               'attraction_value', 'attractions', 'hotels_in_budget_score', 'lower_incidents', 'affordability', 'score']
    r['neighbourhoods'][nb_cols].to_csv(C.OUTPUTS / f't8_neighbourhoods_{label}.csv', index=False,
                                        float_format='%.4f')
    body = r['summary'] or r['fallback_summary']
    md = (f"# Seattle places and neighbourhoods: {label.title()}\n\n"
          f"Budget ${r['budget']:.0f}/night; hotel prices for check-in {r['check_in']} "
          f"({r['nights']} nights).\n\n"
          f"**Summary** ({'LLM, number check passed' if r['summary'] else r['summary_status']})\n\n"
          f"{body}\n\n## Rows used\n\n```\n{r['summary_rows']}```\n\n"
          f"Sources: {'; '.join(r['sources'].values())}. Map data (c) OpenStreetMap contributors.\n\n"
          "Incident figures are historical averages of reported incidents, not a measure "
          "of personal risk or a prediction.\n")
    (C.OUTPUTS / f't8_summary_{label}.md').write_text(md, encoding='utf-8')
    attr = r['attractions']
    print(f"{label.title()}: {len(attr)} attractions ({int(attr.has_wiki.sum())} with Wikipedia/"
          f"Wikidata), {len(r['neighbourhoods'])} neighbourhoods scored; {r['summary_status']}")
    print(r['top_10_attractions'][['rank', 'name', 'kind', 'neighbourhood', 'month_avg_incidents',
                                   'hotels_in_budget_1km', 'cheapest_nearby_price', 'score']].to_string(index=False))
    print(r['top_5_neighbourhoods'][['rank', 'neighbourhood', 'n_attractions', 'month_avg_incidents',
                                     'hotels_in_budget', 'median_price', 'score']].to_string(index=False))
    for w in r['warnings']:
        print('WARNING:', w)
    return r


if __name__ == '__main__':
    p = argparse.ArgumentParser(description='Task 8: places and neighbourhoods')
    p.add_argument('months', nargs='*', default=['July', 'December'])
    p.add_argument('--budget', type=float, default=250)
    p.add_argument('--nights', type=int, default=2)
    p.add_argument('--guests', type=int, default=2)
    p.add_argument('--live', action='store_true', help='fetch fresh hotel prices')
    args = p.parse_args()
    for month in args.months:
        export(month, args.budget, nights=args.nights, guests=args.guests, live=args.live)
