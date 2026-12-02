"""Offline tests for llm.py. Run with:  python test_llm.py   (no network, no API keys needed)."""
import os
import tempfile
from pathlib import Path
from unittest import mock

import llm

ROWS = (Path(__file__).parent / 'outputs' / 't2_outlook_july.csv').read_text(encoding='utf-8')


def test_number_check():
    ok = 'Capitol Hill averaged 472.33 reported incidents in July, about 7.32% of the city total.'
    assert llm.number_check(ok, ROWS) is True
    assert llm.number_check('Capitol Hill averaged 480 incidents.', ROWS) is False        # invented
    assert llm.number_check('Capitol Hill averaged 472.3 incidents.', ROWS) is False       # rounded
    assert llm.number_check('Capitol Hill averaged 472.3 incidents.', ROWS, tolerance=1) is True
    assert llm.number_check('Counts cover 2022-2024.', ROWS) is False                      # year not in rows
    assert llm.number_check('Counts cover 2022-2024.', ROWS, allowed=(2022, 2024)) is True
    assert llm.number_check('No figures here at all.', ROWS) is True
    assert llm.number_check('Seasonal ratio of 1.23x in July.', ROWS) is True               # unit suffix
    assert llm.number_check('About 1,234 incidents.', 'x\n1234\n') is True                  # commas
    assert llm.number_check('About 1234.0 incidents.', 'x\n1234\n') is True                 # trailing zero
    assert llm.number_check('B2B', 'x') is True                                             # glued digit
    assert llm.number_check(None, ROWS) is False
    assert llm.find_unsupported_numbers('Values 472.33 and 999 and 1,000.', ROWS) == ['999', '1,000']


def test_validate_json():
    assert llm.validate_json('{"a": 1}') == {'a': 1}
    assert llm.validate_json('```json\n{"a": 1}\n```') == {'a': 1}
    assert llm.validate_json('Sure! Here you go: {"a": [1, 2]} Hope that helps.') == {'a': [1, 2]}
    assert llm.validate_json('[1, 2]') == [1, 2]
    fields = ['city', 'nights']
    types = {'city': (str, type(None)), 'nights': (int, type(None))}
    assert llm.validate_json('{"city": null, "nights": 3}', fields, types)['nights'] == 3
    for bad, why in [('', 'empty'), ('not json', 'no json'), ('{"city": "Seattle"}', 'missing'),
                     ('{"city": 5, "nights": 1}', 'wrong type'), ('{"city": "x", "nights": true}', 'bool'),
                     ('[1]', 'not object')]:
        try:
            llm.validate_json(bad, fields, types)
        except ValueError:
            continue
        raise AssertionError(f'validate_json accepted bad input ({why})')


def _reply(text, status=200, headers=None):
    r = mock.Mock(status_code=status, headers=headers or {})
    r.json.return_value = {'choices': [{'message': {'content': text}}]}
    return r


def _setup(tmp):
    llm.LLM_CACHE = Path(tmp) / 'llm'
    llm.MIN_SECONDS_BETWEEN_CALLS = 0
    llm.reset_stats()
    llm._last_live_call.clear()


def test_call_cache_and_request_shape():
    with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, {'GROQ_API_KEY': 'k-test'}):
        _setup(tmp)
        with mock.patch('llm.requests.post', return_value=_reply('hello')) as post:
            assert llm.call_llm('sys', 'usr') == 'hello'
            assert llm.call_llm('sys', 'usr') == 'hello'       # second call served from cache
            assert post.call_count == 1
            args, kwargs = post.call_args
            assert args[0] == 'https://api.groq.com/openai/v1/chat/completions'
            assert kwargs['json']['model'] == 'openai/gpt-oss-120b'
            assert kwargs['json']['temperature'] == 0
            assert [m['role'] for m in kwargs['json']['messages']] == ['system', 'user']
            assert kwargs['headers']['Authorization'] == 'Bearer k-test'
        assert llm.stats['api_calls'] == 1 and llm.stats['cache_hits'] == 1
        saved = next(llm.LLM_CACHE.glob('*.json')).read_text(encoding='utf-8')
        assert 'retrieved_at' in saved and 'k-test' not in saved       # timestamp saved, key never saved


def test_retry_then_success():
    with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, {'GROQ_API_KEY': 'k'}):
        _setup(tmp)
        with mock.patch('llm.requests.post', side_effect=[_reply('', 429), _reply('ok')]) as post, \
                mock.patch('llm.time.sleep'):
            assert llm.call_llm('s', 'u') == 'ok'
            assert post.call_count == 2


def test_fallback_to_openrouter():
    with tempfile.TemporaryDirectory() as tmp, \
            mock.patch.dict(os.environ, {'GROQ_API_KEY': 'k', 'OPENROUTER_API_KEY': 'k2'}):
        _setup(tmp)
        seen = []

        def fake_post(url, **kw):
            seen.append(url)
            return _reply('', 503) if 'groq' in url else _reply('from backup')

        with mock.patch('llm.requests.post', side_effect=fake_post), mock.patch('llm.time.sleep'):
            assert llm.call_llm('s', 'u') == 'from backup'
        assert llm.stats['fallback_used'] is True
        assert any('openrouter' in u for u in seen)


def test_all_providers_fail_and_missing_key():
    with tempfile.TemporaryDirectory() as tmp:
        _setup(tmp)
        with mock.patch.dict(os.environ, {}, clear=True):
            try:
                llm.call_llm('s', 'u')
            except llm.LLMError as exc:
                assert 'GROQ_API_KEY' in str(exc)
            else:
                raise AssertionError('expected LLMError')
        with mock.patch.dict(os.environ, {'GROQ_API_KEY': 'k'}), \
                mock.patch('llm.requests.post', return_value=_reply('', 400)):
            try:
                llm.call_llm('s', 'u')                       # 400 must not be retried
            except llm.LLMError:
                pass
            else:
                raise AssertionError('expected LLMError')


def test_gemini_request_shape():
    with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, {'GEMINI_API_KEY': 'g'}):
        _setup(tmp)
        reply = mock.Mock(status_code=200, headers={})
        reply.json.return_value = {'candidates': [{'content': {'parts': [{'text': 'hi '}, {'text': 'there'}]}}]}
        with mock.patch('llm.requests.post', return_value=reply) as post:
            assert llm.call_llm('s', 'u', provider='gemini') == 'hi there'
            args, kwargs = post.call_args
            assert ':generateContent' in args[0] and 'key=' not in args[0]   # key not in URL
            assert kwargs['headers']['x-goog-api-key'] == 'g'
            assert kwargs['json']['generationConfig']['temperature'] == 0


def test_empty_answer_is_retried_and_reported():
    with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, {'GROQ_API_KEY': 'k'}):
        _setup(tmp)
        empty = mock.Mock(status_code=200, headers={})
        empty.json.return_value = {'choices': [{'message': {'content': None}, 'finish_reason': 'length'}]}
        with mock.patch('llm.requests.post', side_effect=[empty, _reply('real answer')]) as post, \
                mock.patch('llm.time.sleep'):
            assert llm.call_llm('s', 'u', fallback=False) == 'real answer'
            assert post.call_count == 2
        with mock.patch('llm.requests.post', return_value=empty), mock.patch('llm.time.sleep'):
            llm.LLM_CACHE = Path(tmp) / 'other'
            try:
                llm.call_llm('s2', 'u2', fallback=False)
            except llm.LLMError as exc:
                assert 'finish_reason=length' in str(exc)
            else:
                raise AssertionError('expected LLMError')


def test_groq_extra_params_and_400_fallback():
    with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, {'GROQ_API_KEY': 'k'}):
        _setup(tmp)
        bodies = []

        def fake(url, **kw):
            bodies.append(dict(kw['json']))
            return _reply('', 400) if 'reasoning_effort' in kw['json'] else _reply('ok')

        with mock.patch('llm.requests.post', side_effect=fake), mock.patch('llm.time.sleep'):
            assert llm.call_llm('s', 'u', fallback=False) == 'ok'
        assert bodies[0]['reasoning_effort'] == 'low' and 'max_completion_tokens' in bodies[0]
        assert 'reasoning_effort' not in bodies[-1]


if __name__ == '__main__':
    tests = [v for k, v in sorted(globals().items()) if k.startswith('test_')]
    for t in tests:
        t()
        print('PASS', t.__name__)
    print(f'{len(tests)} tests passed')
