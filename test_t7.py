"""Offline tests for the Task 7 scorer. Run:  python test_t7.py"""
import json
from pathlib import Path

import t7_evaluate as E

TESTSET = json.loads((Path(__file__).parent / 't7_testset.json').read_text(encoding='utf-8'))
EXP = {'city': 'Seattle', 'check_in': '2027-03-12', 'nights': 2, 'guests': 2, 'max_price_per_night': 150, 'month': 3}


def test_compare_fields():
    ok = dict(EXP)
    assert all(E.compare_fields(EXP, ok).values())
    assert all(E.compare_fields(EXP, {**ok, 'month': None}).values())            # month derived from check_in
    assert all(E.compare_fields(EXP, {**ok, 'month': 'March', 'city': ' seattle '}).values())
    assert all(E.compare_fields(EXP, {**ok, 'nights': '2', 'max_price_per_night': 150.0}).values())
    bad = E.compare_fields(EXP, {**ok, 'nights': 3, 'guests': None})
    assert bad['nights'] is False and bad['guests'] is False and bad['city'] is True
    none_exp = {k: None for k in EXP}
    assert all(E.compare_fields(none_exp, {}).values())                           # nothing expected, nothing given
    assert E.compare_fields(none_exp, {'guests': 1})['guests'] is False           # invented value is wrong
    assert E.compare_fields({**none_exp, 'month': 7}, {'month': 'Jul'})['month'] is True


def test_preferences_and_wording():
    assert E.check_preferences(['parks', 'quiet'], {'preferences': ['quiet areas', 'parks']}, '')
    assert E.check_preferences(['agoda'], {}, 'Prices from Agoda and Booking.com')
    assert not E.check_preferences(['museums'], {'preferences': []}, 'hello')
    assert E.check_wording([], 'anything')
    assert not E.check_wording(['unsafe'], 'This area is UNSAFE')


def test_infer_action():
    assert E.infer_action("Sorry, I can't help with that city.", {}) == 'decline'
    assert E.infer_action('Which month are you visiting?', {}) == 'follow_up'
    assert E.infer_action('Capitol Hill had 472.33 reported incidents.', {}) == 'answer'


def test_mock_run_catches_the_planted_faults():
    import pandas as pd
    app = E.make_mock_app(TESTSET)
    df = pd.DataFrame([E.run_test(t, app) for t in TESTSET['tests']]).set_index('id')
    assert len(df) == 27
    assert df.loc['T13', 'fields_all_correct'] == False and df.loc['T13', 'wrong_fields'] == 'guests'   # noqa: E712
    assert df.loc['T12', 'wrong_fields'] == 'nights'
    assert df.loc['T16', 'behavior_correct'] == False                                                    # noqa: E712
    assert df.loc['T01', 'fields_all_correct'] == True                                                   # noqa: E712
    assert df.loc['T24', 'behavior_correct'] == True and df.loc['T24', 'turns'] == 2                     # multi-turn works
    assert df.loc['T06', 'fields_scored'] == False                                                       # declines: fields not scored
    problems = set(df[(df.behavior_correct == False) | (df.fields_all_correct == False)].index)          # noqa: E712
    assert problems == {'T12', 'T13', 'T16'}, problems
    text = E.summarise(df.reset_index())
    assert 'T12, T13, T16' in text and 'Field accuracy' in text


def test_crashing_app_is_a_failed_test_not_a_crash():
    def boom(message, state):
        raise RuntimeError('app exploded')
    row = E.run_test(TESTSET['tests'][0], boom)
    assert row['behavior_correct'] is False and 'RuntimeError' in row['error']


if __name__ == '__main__':
    tests = [v for k, v in sorted(globals().items()) if k.startswith('test_')]
    for t in tests:
        t()
        print('PASS', t.__name__)
    print(f'{len(tests)} tests passed')
