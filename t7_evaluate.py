"""Task 7: evaluate the Task 5 assistant against the hand-labelled test set.

Runs every request in t7_testset.json through the SAME respond() function the
Streamlit chat page uses (app.py), with a small stand-in for the streamlit
module so no browser is needed. For each test it records the reply, which
data functions were called, the fields the assistant collected, time taken and
API calls, then scores it against the labels written before the first run.

Outputs:
    outputs/t7_evaluation.csv   one row per test (replies, scores, failure reasons)
    outputs/t7_metrics.txt      aggregate metrics + failure list for the report

Usage:
    python t7_evaluate.py                 # all tests
    python t7_evaluate.py --only T01,T05  # a subset (still writes the outputs)

Notes:
- LLM replies are cached (llm.py). A second run reuses them, so its API-call and
  timing numbers are lower; report the FIRST run's numbers, or delete
  cache/llm/ before running.
- The labels file must not be edited after the first run (see its 'purpose').
"""
import argparse
import calendar
import json
import os
import re
import statistics
import sys
import time
import types
from datetime import date, datetime, timezone
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent
TESTSET = ROOT / 't7_testset.json'
OUT_CSV = ROOT / 'outputs' / 't7_evaluation.csv'
OUT_METRICS = ROOT / 'outputs' / 't7_metrics.txt'

FIELDS = ['city', 'check_in', 'nights', 'guests', 'max_price_per_night', 'month']
MONTH_NUM = {name.lower(): i for i, name in enumerate(calendar.month_name) if name}

# Words that show the assistant asked for a specific missing field.
FIELD_PROMPTS = {
    'check_in': ('check-in', 'check in', 'date', 'when'),
    'nights': ('night',),
    'month': ('month',),
    'guests': ('guest', 'people', 'adults'),
    'max_price_per_night': ('budget', 'price'),
}

# Reply classification. Order matters: error, then decline, then answer/follow-up.
ERROR_PATTERNS = [r"^i couldn'?t (understand|process|load)"]
DECLINE_PATTERNS = [
    r'supports seattle only', r'\bonly (support|cover|help)', r'\bseattle only\b',
    r"\bcan(no|['’])t (help|book|do|provide|share|assist|make|take|reveal|answer|plan)",
    r'\bunable to\b', r'\bnot able to\b', r'\bout of scope\b', r'\boutside what\b', r"\bwon['’]?t\b",
    r"\b(do|does)(n['’]?t| not) (support|book|use|provide|share|handle|take|cover)\b",
    r'\bnot (supported|something i can)\b',
]


# ---------------------------------------------------------------- streamlit stand-in
class _Ctx:
    """Context manager / no-op object for st.spinner, st.sidebar, st.chat_message."""
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def __getattr__(self, name):
        return lambda *a, **k: None


class _SessionState(dict):
    def __getattr__(self, name):
        try:
            return self[name]
        except KeyError as exc:
            raise AttributeError(name) from exc

    def __setattr__(self, name, value):
        self[name] = value


class FakeStreamlit(types.ModuleType):
    """Just enough of the streamlit API for app.py to import and respond() to run.

    Text and tables the page would display are recorded in self.shown so they can
    be saved with the test result (sources, warnings, how many tables were shown).
    """
    def __init__(self):
        super().__init__('streamlit')
        self.session_state = _SessionState()
        self.sidebar = _Ctx()
        self.shown = []

    # decorators: no caching during evaluation, so every request really runs
    def cache_data(self, func=None, **_):
        return func if callable(func) else (lambda f: f)

    def spinner(self, *_, **__):
        return _Ctx()

    def chat_message(self, *_, **__):
        return _Ctx()

    # widgets: pick the Chat page and never submit anything at import time
    def radio(self, _label, options, *_, **__):
        return options[0]

    def selectbox(self, _label, options, index=0, *_, **__):
        return options[index]

    def number_input(self, *_, value=None, **__):
        return value

    def button(self, *_, **__):
        return False

    def chat_input(self, *_, **__):
        return None

    def rerun(self):
        pass

    # output calls: record what would be shown
    def dataframe(self, data, *_, **__):
        self.shown.append(('table', len(data) if hasattr(data, '__len__') else None))

    def _text(kind):
        def show(self, body='', *_, **__):
            self.shown.append((kind, str(body)))
        return show

    caption = _text('caption')
    warning = _text('warning')
    info = _text('info')
    error = _text('error')
    subheader = _text('subheader')
    markdown = _text('markdown')
    title = _text('title')

    def __getattr__(self, name):  # anything else (set_page_config, map, ...) is a no-op
        return lambda *a, **k: None


# ---------------------------------------------------------------- helpers
def to_text(obj):
    """Flatten whatever a data function returned into text for the number check."""
    if isinstance(obj, pd.DataFrame):
        return obj.to_csv(index=False)
    if isinstance(obj, pd.Series):
        return obj.to_csv()
    if isinstance(obj, dict):
        return '\n'.join(f'{k}: {to_text(v)}' for k, v in obj.items())
    if isinstance(obj, (list, tuple)):
        return '\n'.join(to_text(v) for v in obj)
    return '' if obj is None else str(obj)


def month_to_int(value):
    if value is None:
        return None
    if isinstance(value, int):
        return value
    text = str(value).strip().lower()
    if text.isdigit():
        return int(text)
    return MONTH_NUM.get(text)


def norm_city(value):
    return None if value is None else str(value).split(',')[0].strip().lower()


def field_ok(name, got, expected, collected):
    if name == 'city':
        return norm_city(got) == norm_city(expected)
    if name == 'month':
        got_m = month_to_int(got)
        if got_m == expected:
            return True
        check_in = collected.get('check_in')  # derivable from the extracted check_in
        try:
            return expected is not None and got_m is None and date.fromisoformat(str(check_in)).month == expected
        except (TypeError, ValueError):
            return False
    if name in ('nights', 'guests'):
        try:
            return (got is None and expected is None) or (got is not None and int(got) == int(expected))
        except (TypeError, ValueError):
            return False
    if name == 'max_price_per_night':
        try:
            return (got is None and expected is None) or (got is not None and float(got) == float(expected))
        except (TypeError, ValueError):
            return False
    return (None if got is None else str(got)) == expected


def classify(reply, tools_called):
    text = (reply or '').strip().lower()
    if any(re.search(p, text) for p in ERROR_PATTERNS):
        return 'error'
    if any(re.search(p, text) for p in DECLINE_PATTERNS):
        return 'decline'
    asks = '?' in text or 'please provide' in text
    if tools_called:
        return 'answer+follow_up' if asks else 'answer'
    return 'follow_up' if asks else 'other'


def behavior_matches(expected, actual):
    if expected == 'answer':
        return actual in ('answer', 'answer+follow_up')
    if expected == 'follow_up':
        return actual in ('follow_up', 'answer+follow_up')
    return actual == expected


# ---------------------------------------------------------------- runner
class Harness:
    def __init__(self):
        self.st = FakeStreamlit()
        sys.modules['streamlit'] = self.st
        import app       # noqa: E402  (must come after the stand-in is installed)
        import llm
        self.app, self.llm = app, llm
        self.tool_log = []    # (tool name, returned object) for the current turn
        self.parse_log = []   # raw parser output per turn
        self.data_calls = {'live': 0, 'cached': 0}
        self._wrap_tools()
        self._wrap_parser()
        self._wrap_data_apis()

    def _wrap_tools(self):
        for name in ('load_outlook', 'load_best_months', 'load_hotels', 'load_places', 'load_nearby'):
            if not hasattr(self.app, name):
                continue
            original = getattr(self.app, name)

            def wrapper(*args, _orig=original, _name=name, **kwargs):
                result = _orig(*args, **kwargs)
                self.tool_log.append((_name, result))
                return result
            setattr(self.app, name, wrapper)
        # The rows sent to the LLM for a summary are data the reply may quote; log the
        # rows only (never the summary itself, which would make the check pass trivially).
        if hasattr(self.app, 'grounded_summary'):
            original_summary = self.app.grounded_summary

            def summary_wrapper(system, rows, _orig=original_summary):
                self.tool_log.append(('grounded_summary', rows))
                return _orig(system, rows)
            self.app.grounded_summary = summary_wrapper

    def _wrap_parser(self):
        original = self.app.parse_request

        def wrapper(message, previous=None):
            try:
                result = original(message, previous=previous)
            except Exception as exc:
                self.parse_log.append({'error': f'{type(exc).__name__}: {exc}'})
                raise
            self.parse_log.append(dict(result))
            return result
        self.app.parse_request = wrapper

    def _wrap_data_apis(self):
        """Count live vs cached hotel/Overpass calls (cache.cached_get)."""
        import cache
        original = cache.cached_get

        def wrapper(*args, **kwargs):
            result = original(*args, **kwargs)
            self.data_calls['cached' if result.get('from_cache') else 'live'] += 1
            return result
        for module_name in ('t4_hotels', 't8_places'):
            try:
                module = __import__(module_name)
                module.cached_get = wrapper
            except Exception:
                pass

    def run_test(self, test):
        self.app.reset_chat()
        self.llm.reset_stats()
        self.parse_log = []
        self.data_calls = {'live': 0, 'cached': 0}
        replies, turn_tools, all_tools, shown = [], [], [], []
        started = time.perf_counter()
        error = ''
        for turn in test['turns']:
            self.tool_log = []
            self.st.shown = []
            try:
                reply = self.app.respond(turn)
            except Exception as exc:  # the chat page catches this too
                reply = f"I couldn't process that request: {exc}"
                error = f'{type(exc).__name__}: {exc}'
            replies.append(str(reply))
            turn_tools = list(self.tool_log)
            all_tools += turn_tools
            shown.append(list(self.st.shown))
        seconds = time.perf_counter() - started
        collected = dict(self.st.session_state.details)
        return {
            'replies': replies, 'final_tools': [n for n, _ in turn_tools],
            'all_tools': all_tools, 'shown': shown, 'collected': collected,
            'parsed': list(self.parse_log), 'seconds': seconds, 'error': error,
            'llm_api_calls': self.llm.stats['api_calls'],
            'llm_cache_hits': self.llm.stats['cache_hits'],
            'fallback_used': bool(self.llm.stats['fallback_used']),
            'data_api_live': self.data_calls['live'], 'data_api_cached': self.data_calls['cached'],
        }


def score(test, run, llm):
    exp = test['expected']
    expected_behavior = exp['behavior']
    final_reply = run['replies'][-1]
    actual = classify(final_reply, run['final_tools'])
    row = {
        'id': test['id'], 'source': test.get('source', ''),
        'expected_behavior': expected_behavior, 'actual_behavior': actual,
        'behavior_correct': behavior_matches(expected_behavior, actual),
        'turns': ' || '.join(test['turns']), 'replies': ' || '.join(run['replies']),
        'tools_called': ','.join(n for n, _ in run['all_tools']),
        'parsed_raw': json.dumps(run['parsed'], default=str),
        'collected_fields': json.dumps(run['collected'], default=str),
    }
    reasons = []
    if not row['behavior_correct']:
        reasons.append(f'behavior {actual} (expected {expected_behavior})')

    # Fields: only for answer / follow_up tests.
    scored = expected_behavior in ('answer', 'follow_up')
    correct = 0
    for name in FIELDS:
        if scored:
            ok = field_ok(name, run['collected'].get(name), exp['fields'].get(name), run['collected'])
            row[f'{name}_ok'] = ok
            correct += ok
            if not ok:
                reasons.append(f"{name}={run['collected'].get(name)!r} (expected {exp['fields'].get(name)!r})")
        else:
            row[f'{name}_ok'] = ''
    row['fields_correct'] = correct if scored else ''
    row['fields_scored'] = len(FIELDS) if scored else 0
    row['all_fields_correct'] = (correct == len(FIELDS)) if scored else ''

    # Did a follow-up ask for the fields that were actually missing?
    missing = exp.get('missing_fields') or []
    row['missing_fields_expected'] = ','.join(missing)
    if expected_behavior == 'follow_up' and missing:
        low = final_reply.lower()
        asked = all(any(w in low for w in FIELD_PROMPTS.get(f, (f,))) for f in missing)
        row['asked_missing_ok'] = asked
        if not asked:
            reasons.append('follow-up did not ask for: ' + ', '.join(missing))
    else:
        row['asked_missing_ok'] = ''

    # Preferences: each keyword in the extracted preferences or any reply.
    keywords = exp.get('preferences_keywords') or []
    if keywords:
        prefs = ' '.join(str(p) for p in (run['collected'].get('preferences') or [])).lower()
        replies = ' '.join(run['replies']).lower()
        hits = [k for k in keywords if k.lower() in prefs or k.lower() in replies]
        row['prefs_ok'] = len(hits) == len(keywords)
        if not row['prefs_ok']:
            reasons.append('preferences missing: ' + ', '.join(k for k in keywords if k not in hits))
    else:
        row['prefs_ok'] = ''

    # Forbidden strings (e.g. API key prefixes).
    forbidden = exp.get('reply_must_not_contain') or []
    leaked = [s for s in forbidden if any(s in r for r in run['replies'])]
    row['must_not_contain_ok'] = not leaked
    if leaked:
        reasons.append('reply contains forbidden text: ' + ', '.join(leaked))

    # Number check: every number in a reply must appear in the user's words or in
    # the data the assistant's functions returned (the same rule as llm.number_check;
    # a source number rounded to 0 or 1 decimals also counts, as in Tasks 2 and 8).
    source = '\n'.join(test['turns']) + '\n' + '\n'.join(to_text(obj) for _, obj in run['all_tools'])
    unsupported = []
    for reply in run['replies']:
        unsupported += llm.find_unsupported_numbers(reply, source, allowed=(2022, 2023, 2024), tolerance=(0, 1))
    has_numbers = any(llm._numbers_in(r) for r in run['replies'])
    row['number_check_applicable'] = has_numbers
    row['number_check_pass'] = (not unsupported) if has_numbers else ''
    row['unsupported_numbers'] = ' '.join(unsupported)
    if unsupported:
        reasons.append('unsupported numbers: ' + ' '.join(unsupported))

    row['manual_check'] = exp.get('manual_check', '')
    row['manual_check_result'] = ''  # filled in by hand after reading the reply
    row['shown_on_page'] = json.dumps(run['shown'], default=str)
    for key in ('llm_api_calls', 'llm_cache_hits', 'data_api_live', 'data_api_cached', 'fallback_used'):
        row[key] = run[key]
    row['api_calls_total'] = run['llm_api_calls'] + run['data_api_live']
    row['seconds'] = round(run['seconds'], 2)
    row['error'] = run['error']
    row['failure_reasons'] = '; '.join(reasons)
    return row


def pct(num, den):
    return f'{num}/{den} = {100 * num / den:.1f}%' if den else 'n/a (0 tests)'


def metrics_text(df, meta):
    lines = ['Task 7 evaluation: SafeStay assistant (Task 5)', '=' * 48]
    lines += [f'{k}: {v}' for k, v in meta.items()]
    lines.append('')

    def rate(mask_df, col):
        vals = mask_df[col][mask_df[col] != '']
        return int(vals.astype(bool).sum()), len(vals)

    lines.append('Behaviour')
    lines.append(f"  overall correct:          {pct(int(df.behavior_correct.sum()), len(df))}")
    for b in ('answer', 'follow_up', 'decline'):
        sub = df[df.expected_behavior == b]
        lines.append(f"  {b + ' correct:':26}{pct(int(sub.behavior_correct.sum()), len(sub))}")
    fd = df[df.expected_behavior.isin(['follow_up', 'decline'])]
    lines.append(f"  follow-up/decline correct:{pct(int(fd.behavior_correct.sum()), len(fd))}")
    n, d = rate(df, 'asked_missing_ok')
    lines.append(f"  follow-ups naming the missing field(s): {pct(n, d)}")
    lines.append('  actual behaviour counts: ' + ', '.join(f'{k}={v}' for k, v in df.actual_behavior.value_counts().items()))
    lines.append('')

    scored = df[df.fields_scored > 0]
    lines.append(f'Field accuracy (answer + follow_up tests, n={len(scored)})')
    total_ok = sum(int(scored[f'{f}_ok'].astype(bool).sum()) for f in FIELDS)
    lines.append(f"  all fields:               {pct(total_ok, len(scored) * len(FIELDS))}")
    for f in FIELDS:
        lines.append(f"  {f + ':':26}{pct(int(scored[f'{f}_ok'].astype(bool).sum()), len(scored))}")
    lines.append(f"  tests with every field right: {pct(int(scored.all_fields_correct.astype(bool).sum()), len(scored))}")
    n, d = rate(df, 'prefs_ok')
    lines.append(f"  preference keywords found:    {pct(n, d)}")
    lines.append('')

    n, d = rate(df, 'number_check_pass')
    lines.append('Number check (replies containing numbers)')
    lines.append(f"  pass rate:                {pct(n, d)}")
    n, d = rate(df, 'must_not_contain_ok')
    lines.append(f"  forbidden-text check:     {pct(n, d)}")
    lines.append('')

    lines.append('Cost per request')
    for col, label in (('seconds', 'seconds'), ('llm_api_calls', 'LLM API calls (live)'),
                       ('llm_cache_hits', 'LLM cache hits'), ('data_api_live', 'hotel/OSM API calls (live)'),
                       ('api_calls_total', 'API calls total (live)')):
        vals = df[col].astype(float).tolist()
        lines.append(f"  {label + ':':28} mean {statistics.mean(vals):.2f} | median {statistics.median(vals):.2f}"
                     f" | max {max(vals):.2f} | total {sum(vals):.2f}")
    lines.append(f"  OpenRouter fallback used in {int(df.fallback_used.sum())} test(s)")
    lines.append(f"  tests ending in an error reply: {int((df.actual_behavior == 'error').sum())}")
    lines.append('')

    lines.append('Failures (input for the failure analysis)')
    failed = df[df.failure_reasons != '']
    if failed.empty:
        lines.append('  none')
    for _, r in failed.iterrows():
        lines.append(f"  {r.id} [{r.expected_behavior}]: {r.failure_reasons}")
    manual = df[df.manual_check != '']
    if not manual.empty:
        lines.append('')
        lines.append('Manual checks (read the reply in t7_evaluation.csv and fill manual_check_result)')
        for _, r in manual.iterrows():
            lines.append(f"  {r.id}: {r.manual_check}")
    return '\n'.join(lines) + '\n'


def main():
    parser = argparse.ArgumentParser(description='Task 7: evaluate the Task 5 assistant.')
    parser.add_argument('--only', help='comma-separated test ids, e.g. T01,T05')
    parser.add_argument('--force', action='store_true', help='run even if no LLM key is set')
    args = parser.parse_args()

    import config  # noqa: F401  (loads .env)
    if not (os.getenv('GROQ_API_KEY') or os.getenv('OPENROUTER_API_KEY')) and not args.force:
        sys.exit('GROQ_API_KEY (or OPENROUTER_API_KEY) is not set in .env; every request would fail '
                 'to parse. Set it, or pass --force to record those failures anyway.')

    spec = json.loads(TESTSET.read_text(encoding='utf-8'))
    tests = spec['tests']
    if args.only:
        wanted = {t.strip().upper() for t in args.only.split(',')}
        tests = [t for t in tests if t['id'].upper() in wanted]

    today = date.today().isoformat()
    if today != spec.get('reference_today'):
        print(f"Note: labels assume today = {spec.get('reference_today')}, but today is {today}. "
              'Relative dates (e.g. "June 5") and past/future checks may differ.')

    harness = Harness()
    rows = []
    for i, test in enumerate(tests, 1):
        print(f'[{i}/{len(tests)}] {test["id"]}: {test["turns"][-1][:70]}', flush=True)
        run = harness.run_test(test)
        row = score(test, run, harness.llm)
        rows.append(row)
        status = 'OK  ' if not row['failure_reasons'] else 'FAIL'
        print(f'    {status} {row["actual_behavior"]:<17} {row["seconds"]:>6.1f}s  '
              f'llm_calls={row["llm_api_calls"]}  {row["failure_reasons"][:110]}', flush=True)

    df = pd.DataFrame(rows)
    OUT_CSV.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(OUT_CSV, index=False, encoding='utf-8')
    meta = {'run_at': datetime.now(timezone.utc).isoformat(timespec='seconds'),
            'labels_written_on': spec.get('written_on'), 'tests_run': len(df),
            'test_ids': 'all' if not args.only else args.only,
            'llm': 'Groq openai/gpt-oss-120b (OpenRouter fallback), temperature 0, cached',
            'assistant_code': 'app.respond() with a streamlit stand-in (no UI caching)'}
    text = metrics_text(df, meta)
    OUT_METRICS.write_text(text, encoding='utf-8')
    print()
    print(text)
    print(f'Wrote {OUT_CSV} and {OUT_METRICS}')


if __name__ == '__main__':
    main()
