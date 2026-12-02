"""Task 3: what do LLMs claim about reported incidents in Seattle, and how close are they to the data?

The experiment has four runs (2 models x 2 conditions):
    no data   - the model gets only the neighbourhood names and must answer from memory.
    with data - the model gets the real Task 1 monthly averages in the prompt.
Each run is scored against the real figures from neighbourhood_month.parquet.

Usage:
    python t3_llm_vs_data.py                  # second model: Gemini if GEMINI_API_KEY is set, else Ollama
    python t3_llm_vs_data.py --second ollama
Outputs (in outputs/): t3_llm_answers.json, t3_comparison.csv, t3_metrics.txt
"""
import argparse
import json
import os
import re
import statistics
from datetime import datetime, timezone

import pandas as pd

import config as C
import llm

PLACEHOLDER_NEIGHBOURHOODS = {'-', ''}   # Seattle uses "-" when no neighbourhood is recorded

SYSTEM = (
    'You are a careful data assistant. Reply with one JSON object and nothing else, in exactly this form: '
    '{"neighbourhoods": [{"name": string, "rating": integer from 1 to 5, "incidents_per_month": number}]}. '
    'Include every neighbourhood from the list exactly once, with its name copied exactly as given. '
    'rating 1 means the fewest police-reported incidents and 5 means the most. '
    'incidents_per_month is the average number of police-reported incidents per month in that neighbourhood. '
    'Never use demographic information.'
)


# ------------------------------------------------------------------ ground truth
def load_truth():
    """Real average reported incidents per month for each neighbourhood (mean over the 36 months)."""
    df = pd.read_parquet(C.MONTHLY, columns=['neighbourhood', 'year', 'month', 'total_incidents'])
    df = df[~df.neighbourhood.astype(str).str.strip().isin(PLACEHOLDER_NEIGHBOURHOODS)]
    return df.groupby('neighbourhood')['total_incidents'].mean().round(2).to_dict()


# ------------------------------------------------------------------ prompts
def build_user_message(truth, with_data):
    names = sorted(truth)
    text = ('City: Seattle, Washington, USA.\nNeighbourhoods:\n' + '\n'.join(f'- {n}' for n in names) +
            '\n\nRate each neighbourhood from 1 (fewest reported incidents) to 5 (most) and estimate its '
            'average reported incidents per month.')
    if with_data:
        csv = 'neighbourhood,avg_incidents_per_month\n' + '\n'.join(f'{n},{truth[n]:.2f}' for n in names)
        text += ('\n\nHere are the real average reported incidents per month for each neighbourhood, '
                 '2022-2024, as CSV. Base your ratings and estimates on these figures:\n' + csv)
    else:
        text += '\n\nNo data is provided. Answer from your own knowledge.'
    return text


# ------------------------------------------------------------------ validation
def validate_answer(text):
    """Return (entries, problems). Raises ValueError if the JSON itself is unusable."""
    data = llm.validate_json(text, required=['neighbourhoods'], types={'neighbourhoods': list})
    entries, problems = [], []
    for i, item in enumerate(data['neighbourhoods']):
        if not isinstance(item, dict) or not isinstance(item.get('name'), str):
            problems.append(f'entry {i}: missing name')
            continue
        rating, est = item.get('rating'), item.get('incidents_per_month')
        if isinstance(rating, bool) or not isinstance(rating, int) or not 1 <= rating <= 5:
            problems.append(f'{item["name"]}: rating must be an integer 1-5')
            continue
        if isinstance(est, bool) or not isinstance(est, (int, float)) or est < 0:
            problems.append(f'{item["name"]}: incidents_per_month must be a number >= 0')
            continue
        entries.append({'name': item['name'].strip(), 'rating': rating, 'estimate': float(est)})
    if not entries:
        raise ValueError('No valid neighbourhood entries. ' + '; '.join(problems[:3]))
    return entries, problems


# ------------------------------------------------------------------ statistics (written by hand)
def average_ranks(values):
    """Rank from 1 upward; tied values share the average of the ranks they occupy."""
    order = sorted(range(len(values)), key=lambda i: values[i])
    ranks = [0.0] * len(values)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and values[order[j + 1]] == values[order[i]]:
            j += 1
        for k in range(i, j + 1):
            ranks[order[k]] = (i + j) / 2 + 1
        i = j + 1
    return ranks


def pearson(a, b):
    n = len(a)
    ma, mb = sum(a) / n, sum(b) / n
    cov = sum((x - ma) * (y - mb) for x, y in zip(a, b))
    va, vb = sum((x - ma) ** 2 for x in a), sum((y - mb) ** 2 for y in b)
    return None if va == 0 or vb == 0 else cov / (va * vb) ** 0.5


def spearman(a, b):
    """Spearman rank correlation = Pearson correlation of the ranks. None if undefined."""
    return pearson(average_ranks(a), average_ranks(b)) if len(a) >= 3 else None


def normalise(name):
    return re.sub(r'[^A-Z0-9]', '', name.upper().replace('&', 'AND'))


def evaluate(truth, entries):
    """Compare one model answer with the real figures. Returns (per-neighbourhood rows, metrics)."""
    by_norm = {normalise(n): n for n in truth}
    answered, invented, duplicates = {}, [], []
    for e in entries:
        real = by_norm.get(normalise(e['name']))
        if real is None:
            invented.append(e['name'])
        elif real in answered:
            duplicates.append(real)
        else:
            answered[real] = e
    skipped = sorted(n for n in truth if n not in answered)

    real_rank = {n: r for r, n in enumerate(sorted(truth, key=lambda n: (-truth[n], n)), start=1)}
    rows = []
    for n in sorted(truth):
        e = answered.get(n)
        pct = None
        if e and truth[n] > 0:
            pct = round(abs(e['estimate'] - truth[n]) / truth[n] * 100, 1)
        rows.append({'neighbourhood': n, 'status': 'matched' if e else 'skipped',
                     'real_avg_per_month': truth[n], 'real_rank': real_rank[n],
                     'llm_rating': e['rating'] if e else None,
                     'llm_estimate': e['estimate'] if e else None, 'pct_error': pct})
    for name in invented:
        rows.append({'neighbourhood': name, 'status': 'invented', 'real_avg_per_month': None,
                     'real_rank': None, 'llm_rating': None, 'llm_estimate': None, 'pct_error': None})

    matched = list(answered)
    rho = spearman([answered[n]['rating'] for n in matched], [truth[n] for n in matched]) if matched else None
    real_top5 = [n for n, _ in sorted(truth.items(), key=lambda kv: (-kv[1], kv[0]))[:5]]
    # LLM top 5: highest rating first; ties broken by its own incident estimate, then name.
    llm_top5 = sorted(matched, key=lambda n: (-answered[n]['rating'], -answered[n]['estimate'], n))[:5]
    errors = [r['pct_error'] for r in rows if r['pct_error'] is not None]
    metrics = {
        'neighbourhoods_in_data': len(truth), 'returned_by_model': len(entries),
        'matched': len(matched), 'skipped': skipped, 'invented': invented, 'duplicates': duplicates,
        'spearman': None if rho is None else round(rho, 3),
        'top5_overlap': len(set(real_top5) & set(llm_top5)), 'real_top5': real_top5, 'llm_top5': llm_top5,
        'median_pct_error': round(statistics.median(errors), 1) if errors else None,
    }
    return rows, metrics


# ------------------------------------------------------------------ running the experiment
def ask(provider, model_label, truth, with_data):
    user = build_user_message(truth, with_data)
    record = {'run_id': f'{model_label}__{"with_data" if with_data else "no_data"}', 'provider': provider,
              'model': llm._providers()[provider]['model'], 'with_data': with_data,
              'system': SYSTEM, 'user': user, 'attempts': [], 'entries': None, 'problems': []}
    prompt = user
    for _ in range(2):   # one retry that tells the model what was wrong
        try:
            reply = llm.call_llm(SYSTEM, prompt, provider=provider, fallback=False)
        except llm.LLMError as exc:
            record['attempts'].append({'error': str(exc)})
            record['error'] = str(exc)
            return record
        try:
            record['entries'], record['problems'] = validate_answer(reply)
            record['attempts'].append({'reply': reply, 'valid': True})
            record.pop('error', None)
            return record
        except ValueError as exc:
            record['attempts'].append({'reply': reply, 'valid': False, 'error': str(exc)})
            record['error'] = f'Invalid JSON answer: {exc}'
            prompt = user + f'\n\nYour previous answer was invalid ({exc}). Reply with only the JSON object.'
    return record


def format_metrics(record, m):
    def f(v, fmt='{}'):
        return 'n/a' if v is None else fmt.format(v)
    return '\n'.join([
        f'== {record["run_id"]}  ({record["provider"]}: {record["model"]}) ==',
        f'Neighbourhoods in data: {m["neighbourhoods_in_data"]}   returned: {m["returned_by_model"]}   '
        f'matched: {m["matched"]}',
        f'Spearman (LLM rating vs real monthly average): {f(m["spearman"])}',
        f'Top-5 overlap with the real top 5: {m["top5_overlap"]} of 5',
        f'   real top 5: {", ".join(m["real_top5"])}',
        f'   LLM top 5:  {", ".join(m["llm_top5"])}',
        f'Median % error of incident estimates: {f(m["median_pct_error"])}',
        f'Skipped ({len(m["skipped"])}): {", ".join(m["skipped"]) or "none"}',
        f'Invented ({len(m["invented"])}): {", ".join(m["invented"]) or "none"}',
        f'Duplicates: {", ".join(m["duplicates"]) or "none"}', ''])


def run(second):
    C.make_dirs()
    truth = load_truth()
    models = [('groq', 'main_gpt-oss-120b'), (second, f'second_{second}')]
    records, comparison, blocks = [], [], []
    for provider, label in models:
        for with_data in (False, True):
            rec = ask(provider, label, truth, with_data)
            rec['retrieved_at_utc'] = datetime.now(timezone.utc).isoformat()
            if rec['entries'] is not None:
                rows, metrics = evaluate(truth, rec['entries'])
                rec['metrics'] = metrics
                for r in rows:
                    comparison.append({'run_id': rec['run_id'], **r})
                blocks.append(format_metrics(rec, metrics))
            else:
                blocks.append(f'== {rec["run_id"]} ==\nNo usable answer: {rec.get("error")}\n')
            print(blocks[-1])
            records.append(rec)
    (C.OUTPUTS / 't3_llm_answers.json').write_text(json.dumps(records, indent=2, ensure_ascii=False), encoding='utf-8')
    pd.DataFrame(comparison).to_csv(C.OUTPUTS / 't3_comparison.csv', index=False)
    header = ('Task 3: LLM answers vs Task 1 data (Seattle, 2022-2024)\n'
              'Incident figures given by a model with no data are LLM estimates, not data.\n'
              'Real values = mean of total_incidents over the 36 months in neighbourhood_month.parquet '
              '(the "-" placeholder is excluded).\n\n')
    (C.OUTPUTS / 't3_metrics.txt').write_text(header + '\n'.join(blocks), encoding='utf-8')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--second', choices=['gemini', 'ollama'],
                        default='gemini' if os.getenv('GEMINI_API_KEY') else 'ollama')
    run(parser.parse_args().second)
