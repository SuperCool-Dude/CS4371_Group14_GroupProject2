"""Offline tests for t3_llm_vs_data.py. Run:  python test_t3.py"""
import json

import t3_llm_vs_data as T

TRUTH = {'A': 100.0, 'B': 80.0, 'C': 60.0, 'D': 40.0, 'E': 20.0, 'F': 10.0, 'G/H': 5.0}


def answer(items):
    return json.dumps({'neighbourhoods': [{'name': n, 'rating': r, 'incidents_per_month': e} for n, r, e in items]})


def test_spearman_and_ranks():
    assert T.average_ranks([10, 20, 20, 30]) == [1.0, 2.5, 2.5, 4.0]
    assert abs(T.spearman([1, 2, 3, 4], [10, 20, 30, 40]) - 1.0) < 1e-9
    assert abs(T.spearman([4, 3, 2, 1], [10, 20, 30, 40]) + 1.0) < 1e-9
    assert T.spearman([3, 3, 3], [1, 2, 3]) is None        # constant ratings: undefined
    # known value: ranks (1,2,3,4,5) vs (2,1,4,3,5) -> rho = 0.8
    assert abs(T.spearman([1, 2, 3, 4, 5], [2, 1, 4, 3, 5]) - 0.8) < 1e-9


def test_perfect_answer():
    items = [('A', 5, 100), ('B', 4, 80), ('C', 3, 60), ('D', 2, 40), ('E', 1, 20), ('F', 1, 10), ('G/H', 1, 5)]
    entries, problems = T.validate_answer(answer(items))
    rows, m = T.evaluate(TRUTH, entries)
    assert m['spearman'] > 0.9 and m['top5_overlap'] == 5 and m['median_pct_error'] == 0.0
    assert m['skipped'] == [] and m['invented'] == []


def test_skipped_invented_and_name_matching():
    items = [('a', 5, 150), ('B', 4, 40), ('g / h', 1, 10), ('Atlantis', 3, 99), ('C', 3, 60)]
    entries, _ = T.validate_answer(answer(items))
    rows, m = T.evaluate(TRUTH, entries)
    assert m['invented'] == ['Atlantis']
    assert m['skipped'] == ['D', 'E', 'F']
    assert m['matched'] == 4                       # 'a' and 'g / h' matched despite case/punctuation
    errors = {r['neighbourhood']: r['pct_error'] for r in rows}
    assert errors['A'] == 50.0 and errors['B'] == 50.0 and errors['G/H'] == 100.0 and errors['C'] == 0.0
    assert m['median_pct_error'] == 50.0
    assert any(r['status'] == 'invented' for r in rows)


def test_validation_rejects_bad_entries():
    entries, problems = T.validate_answer(answer([('A', 6, 10), ('B', 3, -5), ('C', 3, 60)]))
    assert [e['name'] for e in entries] == ['C'] and len(problems) == 2
    for bad in ['not json', '{"neighbourhoods": []}', '{"x": 1}']:
        try:
            T.validate_answer(bad)
        except ValueError:
            continue
        raise AssertionError(f'accepted {bad!r}')


def test_prompts():
    no_data = T.build_user_message(TRUTH, False)
    with_data = T.build_user_message(TRUTH, True)
    assert 'No data is provided' in no_data and '100.00' not in no_data
    assert 'A,100.00' in with_data and 'G/H,5.00' in with_data


def test_retry_on_bad_json():
    calls = []
    good = answer([('A', 5, 100)])

    def fake(system, user, provider=None, fallback=True):
        calls.append(user)
        return 'oops' if len(calls) == 1 else good

    original = T.llm.call_llm
    T.llm.call_llm = fake
    try:
        rec = T.ask('groq', 'x', TRUTH, False)
    finally:
        T.llm.call_llm = original
    assert len(calls) == 2 and 'previous answer was invalid' in calls[1]
    assert rec['entries'] and 'error' not in rec


if __name__ == '__main__':
    tests = [v for k, v in sorted(globals().items()) if k.startswith('test_')]
    for t in tests:
        t()
        print('PASS', t.__name__)
    print(f'{len(tests)} tests passed')
