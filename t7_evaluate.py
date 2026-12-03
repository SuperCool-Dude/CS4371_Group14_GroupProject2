"""Task 7: evaluate the whole assistant on the hand-labelled test set (t7_testset.json).

Usage (from the repo folder):
    python t7_evaluate.py --app app:handle_message          # Role 4's real function
    python t7_evaluate.py --app app:handle_message --no-llm-cache   # honest timing: LLM calls go out live
    python t7_evaluate.py --mock                            # built-in fake app, to try the scorer

The app function must look like:   handle_message(message: str, state: dict) -> dict
and return a dict with:
    'reply'                 str   the text shown to the user
    'fields'                dict  city, check_in, nights, guests, max_price_per_night, month (+ optional preferences)
    'action'                str   'answer' | 'follow_up' | 'decline'     (optional, see below)
    'number_check_passed'   bool  True/False when an LLM summary was number-checked, else None/omitted
`state` is a dict kept across the turns of one test (the app may store the conversation in it).
If 'action' is missing it is guessed from the reply text, and the CSV marks such rows
action_inferred=True so you can check them by hand.

Outputs: outputs/t7_evaluation.csv (one row per test) and outputs/t7_summary.txt.
"""
import argparse
import calendar
import importlib
import json
import re
import statistics
import sys
import tempfile
import time
from pathlib import Path

import pandas as pd

import config as C
import llm

TESTSET = Path(__file__).resolve().parent / 't7_testset.json'
FIELDS = ['city', 'check_in', 'nights', 'guests', 'max_price_per_night', 'month']


# ------------------------------------------------------------------ comparing fields
def month_number(value):
    if value is None or value == '':
        return None
    text = str(value).strip().lower()
    if text.isdigit():
        return int(text)
    for m in range(1, 13):
        if text in (calendar.month_name[m].lower(), calendar.month_abbr[m].lower()):
            return m
    return None


def _num(value):
    try:
        return None if value is None or value == '' else float(value)
    except (TypeError, ValueError):
        return 'invalid'


def compare_fields(expected, actual):
    """Return {field: bool}. month counts as right if it equals the label or is derivable from check_in."""
    actual = actual or {}
    result = {}
    result['city'] = (str(expected['city']).strip().lower() if expected['city'] else None) == \
                     (str(actual.get('city')).strip().lower() if actual.get('city') else None)
    result['check_in'] = (str(expected['check_in']) if expected['check_in'] else None) == \
                         (str(actual.get('check_in'))[:10] if actual.get('check_in') else None)
    for key in ('nights', 'guests', 'max_price_per_night'):
        result[key] = _num(expected[key]) == _num(actual.get(key))
    got_month = month_number(actual.get('month'))
    if got_month is None and actual.get('check_in'):
        m = re.match(r'\d{4}-(\d{2})-\d{2}', str(actual['check_in']))
        got_month = int(m.group(1)) if m else None
    result['month'] = month_number(expected['month']) == got_month
    return result


def check_preferences(keywords, actual_fields, reply):
    haystack = (str((actual_fields or {}).get('preferences', '')) + ' ' + (reply or '')).lower()
    return all(k.lower() in haystack for k in keywords)


_NEED = {'check_in': r'check-?in|date', 'nights': r'night', 'guests': r'guest', 'city': r'city',
         'max_price_per_night': r'budget|price', 'month': r'month'}


def check_asked_for(missing, reply):
    """True if the reply mentions every field the labels say was missing."""
    return all(re.search(_NEED[f], reply or '', re.I) for f in missing)


def check_wording(banned, reply):
    return not any(b.lower() in (reply or '').lower() for b in banned)


_DECLINE = re.compile(r"\b(can't|cannot|can not|unable|only (?:cover|support|help)|not able|don't (?:cover|support)|"
                      r"outside (?:of )?(?:what|my)|sorry)\b", re.I)


def infer_action(reply, fields):
    """Weak guess used only when the app does not return 'action'."""
    text = (reply or '').strip()
    if _DECLINE.search(text) and '?' not in text[-60:]:
        return 'decline'
    if text.endswith('?') or re.search(r'\b(which|what|when|how many|could you|can you tell)\b[^.]*\?', text, re.I):
        return 'follow_up'
    return 'answer'


# ------------------------------------------------------------------ running one test
def run_test(test, call_app):
    state, turns_out = {}, []
    start = time.monotonic()
    llm.reset_stats()
    error = ''
    out = {}
    for message in test['turns']:
        try:
            out = call_app(message, state) or {}
        except Exception as exc:          # a crash is a failed test, not a crashed evaluation
            error = f'{type(exc).__name__}: {exc}'
            out = {}
            break
        if isinstance(out.get('state'), dict):
            state = out['state']
        turns_out.append(out)
    elapsed = time.monotonic() - start
    exp = test['expected']
    reply = out.get('reply', '') or ''
    fields = out.get('fields') or {}
    action = out.get('action')
    inferred = action is None
    if inferred and not error:
        action = infer_action(reply, fields)
    scored_fields = exp['behavior'] in ('answer', 'follow_up')
    field_result = compare_fields(exp['fields'], fields) if scored_fields and not error else {}
    ncp = out.get('number_check_passed')
    return {
        'id': test['id'], 'source': test['source'], 'request': test['turns'][-1], 'turns': len(test['turns']),
        'expected_behavior': exp['behavior'], 'actual_action': action or '', 'action_inferred': inferred and not error,
        'behavior_correct': (action == exp['behavior']) and not error,
        'fields_scored': scored_fields,
        'fields_all_correct': all(field_result.values()) if field_result else None,
        'wrong_fields': ';'.join(k for k, v in field_result.items() if not v),
        'preferences_ok': check_preferences(exp['preferences_keywords'], fields, reply) if exp['preferences_keywords'] else None,
        'asked_right_thing': (action == 'follow_up' and check_asked_for(exp['missing_fields'], reply))
                             if exp['behavior'] == 'follow_up' and not error else None,
        'wording_ok': check_wording(exp['reply_must_not_contain'], reply),
        'manual_check': exp.get('manual_check', ''),
        'number_check_passed': ncp,
        'seconds': round(elapsed, 2), 'llm_api_calls': llm.stats['api_calls'], 'llm_cache_hits': llm.stats['cache_hits'],
        'error': error, 'reply': reply,
    }


# ------------------------------------------------------------------ summary
def summarise(df):
    lines = [f'Task 7 evaluation: {len(df)} tests', '']

    def pct(a, b):
        return f'{a}/{b} = {a / b * 100:.0f}%' if b else 'n/a'

    scored = df[df.fields_scored == True]                                   # noqa: E712
    lines.append(f'Field accuracy (all six fields right, answer + follow-up tests): '
                 f'{pct(int((scored.fields_all_correct == True).sum()), len(scored))}')   # noqa: E712
    for f in FIELDS:
        wrong = int(scored.wrong_fields.apply(lambda s: f in s.split(';')).sum())
        lines.append(f'   {f}: {pct(len(scored) - wrong, len(scored))}')
    lines.append(f'Behaviour correct overall: {pct(int(df.behavior_correct.sum()), len(df))}')
    for b in ('answer', 'follow_up', 'decline'):
        sub = df[df.expected_behavior == b]
        lines.append(f'   expected {b}: {pct(int(sub.behavior_correct.sum()), len(sub))}')
    nc = df[df.number_check_passed.notna()]
    fu = df[df.asked_right_thing.notna()]
    lines.append(f'Follow-ups that asked for the missing field(s): '
                 f'{pct(int((fu.asked_right_thing == True).sum()), len(fu))}')   # noqa: E712
    lines.append(f'Number check pass rate (answers that had an LLM summary): '
                 f'{pct(int((nc.number_check_passed == True).sum()), len(nc))}')   # noqa: E712
    lines.append(f'Wording check (automatic): {pct(int(df.wording_ok.sum()), len(df))}')
    lines.append(f'Time per request: mean {df.seconds.mean():.1f}s, median {statistics.median(df.seconds):.1f}s, '
                 f'max {df.seconds.max():.1f}s')
    lines.append(f'LLM API calls per request: mean {df.llm_api_calls.mean():.1f}, max {int(df.llm_api_calls.max())}  '
                 f'(counts calls through llm.py only; hotel and Overpass calls are not included)')
    lines.append(f'Rows whose action was guessed from the reply: {int(df.action_inferred.sum())}')
    manual = df[df.manual_check != '']
    if len(manual):
        lines.append('Check by reading the reply: ' + ', '.join(manual.id))
    failed = df[(df.behavior_correct == False) | (df.fields_all_correct == False) | (df.error != '')   # noqa: E712
                | (df.asked_right_thing == False)]                                                   # noqa: E712
    lines.append('')
    lines.append('Tests with a problem (use these for the failure analysis): ' + (', '.join(failed.id) or 'none'))
    return '\n'.join(lines)


# ------------------------------------------------------------------ mock app (for trying the scorer)
def make_mock_app(testset):
    """A fake assistant that returns the labelled answers, with a few deliberate faults."""
    tests = testset['tests']

    def app(message, state):
        history = state.setdefault('history', [])
        history.append(message)
        match = next(t for t in tests if t['turns'][:len(history)] == history)
        last = len(history) == len(match['turns'])
        exp = match['expected']
        action = exp['behavior'] if last else 'follow_up'
        fields = dict(exp['fields']) if last else {'city': 'Seattle'}
        reply = {'answer': 'Here is what the data shows: 472.33 reported incidents on average.',
                 'follow_up': 'Please give the check-in date, number of nights, month, guests and budget.',
                 'decline': "Sorry, I can't help with that."}[action]
        if match['id'] == 'T13':
            fields['guests'] = 1                       # fault: invented a field value
        if match['id'] == 'T16':
            action = 'answer'                          # fault: should have declined booking
        if match['id'] == 'T12':
            fields['nights'] = 5                       # fault: misread "a week"
        if match['id'] == 'T01':
            fields['month'] = None                     # fine: month derivable from check_in
        llm.stats['api_calls'] += 2
        return {'reply': reply, 'fields': fields, 'action': action,
                'number_check_passed': True if action == 'answer' else None}
    return app


def load_app(spec):
    module_name, _, func_name = spec.partition(':')
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    return getattr(importlib.import_module(module_name), func_name)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--app', help="import path of the app function, e.g. app:handle_message")
    parser.add_argument('--mock', action='store_true', help='use the built-in fake app')
    parser.add_argument('--no-llm-cache', action='store_true', help='send LLM calls live (honest timing)')
    parser.add_argument('--testset', default=str(TESTSET))
    args = parser.parse_args()
    if not args.app and not args.mock:
        parser.error('give --app module:function or --mock')

    testset = json.loads(Path(args.testset).read_text(encoding='utf-8'))
    call_app = make_mock_app(testset) if args.mock else load_app(args.app)
    if args.no_llm_cache:
        llm.LLM_CACHE = Path(tempfile.mkdtemp(prefix='t7_llm_cache_'))
    rows = []
    for test in testset['tests']:
        row = run_test(test, call_app)
        rows.append(row)
        print(f"{row['id']}: expected {row['expected_behavior']:9s} got {row['actual_action']:9s} "
              f"{'OK ' if row['behavior_correct'] else 'BAD'} fields={row['fields_all_correct']} {row['seconds']}s")
    df = pd.DataFrame(rows)
    C.make_dirs()
    suffix = '_mock' if args.mock else ''
    df.to_csv(C.OUTPUTS / f't7_evaluation{suffix}.csv', index=False)
    summary = summarise(df)
    (C.OUTPUTS / f't7_summary{suffix}.txt').write_text(summary, encoding='utf-8')
    print('\n' + summary)


if __name__ == '__main__':
    main()
