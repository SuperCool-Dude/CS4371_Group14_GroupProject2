"""Shared LLM module (Role 3).

Public interface (agreed with the rest of the team):
    call_llm(system, user, provider='groq', model=None, fallback=True) -> str
    validate_json(text, required=None, types=None) -> dict | list
    number_check(summary, source_text, allowed=(), tolerance=None) -> bool
    find_unsupported_numbers(summary, source_text, ...) -> list[str]

Every provider is one HTTPS POST, temperature 0, key read from an environment
variable. Every live response is cached on disk with its retrieval time, and
live calls to the same provider are at least one second apart.
"""
import hashlib
import json
import os
import re
import time
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path

import requests

try:  # config.py loads .env for us; fall back gracefully if it is missing
    import config as _C
    _ROOT = _C.ROOT
except Exception:  # pragma: no cover
    _ROOT = Path(__file__).resolve().parent
    try:
        from dotenv import load_dotenv
        load_dotenv(_ROOT / '.env')
    except Exception:
        pass

LLM_CACHE = _ROOT / 'cache' / 'llm'
MIN_SECONDS_BETWEEN_CALLS = 1.0
REQUEST_TIMEOUT = 90
MAX_ATTEMPTS = 3


class LLMError(Exception):
    """Raised when no provider could give an answer."""


class EmptyAnswer(LLMError):
    """The provider answered with HTTP 200 but no text (e.g. a reasoning model ran out of tokens)."""


def _groq_extra():
    effort = os.getenv('GROQ_REASONING_EFFORT', 'low').strip()
    if not effort:
        return {}
    return {'reasoning_effort': effort,
            'max_completion_tokens': int(os.getenv('GROQ_MAX_TOKENS', '12000'))}


def _providers():
    # Read env vars at call time so tests and .env changes are picked up.
    return {
        # gpt-oss is a reasoning model: it can spend its whole token budget thinking and return an
        # empty answer. Low reasoning effort plus a generous cap avoids that. Set GROQ_REASONING_EFFORT=
        # (empty) to turn the extra parameters off.
        'groq': {'kind': 'openai', 'key_env': 'GROQ_API_KEY',
                 'url': 'https://api.groq.com/openai/v1/chat/completions',
                 'model': 'openai/gpt-oss-120b',
                 'extra': _groq_extra()},
        # Backup only (note in the report if it was used). Check the exact free
        # model id on openrouter.ai/models?q=gpt-oss and override with OPENROUTER_MODEL.
        'openrouter': {'kind': 'openai', 'key_env': 'OPENROUTER_API_KEY',
                       'url': 'https://openrouter.ai/api/v1/chat/completions',
                       'model': os.getenv('OPENROUTER_MODEL', 'openai/gpt-oss-120b:free')},
        # Task 3 second model, option A (no key needed).
        'ollama': {'kind': 'openai', 'key_env': None,
                   'url': os.getenv('OLLAMA_URL', 'http://localhost:11434/v1/chat/completions'),
                   'model': os.getenv('OLLAMA_MODEL', 'llama3.2')},
        # Task 3 second model, option B.
        'gemini': {'kind': 'gemini', 'key_env': 'GEMINI_API_KEY',
                   'url': 'https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent',
                   'model': os.getenv('GEMINI_MODEL', 'gemini-2.5-flash')},
    }


# Counters for Task 7 (time and API calls per request). Call reset_stats() before a request.
stats = {'api_calls': 0, 'cache_hits': 0, 'seconds': 0.0, 'providers_used': [], 'fallback_used': False}
_last_live_call = {}


def reset_stats():
    stats.update(api_calls=0, cache_hits=0, seconds=0.0, providers_used=[], fallback_used=False)


# ---------------------------------------------------------------- cache
def _cache_path(provider, model, system, user):
    blob = json.dumps([provider, model, system, user], ensure_ascii=False, sort_keys=True)
    return LLM_CACHE / (hashlib.sha256(blob.encode('utf-8')).hexdigest() + '.json')


def _cache_read(path):
    try:
        return json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return None


def _cache_write(path, provider, model, system, user, response):
    LLM_CACHE.mkdir(parents=True, exist_ok=True)
    record = {'retrieved_at': datetime.now(timezone.utc).isoformat(), 'provider': provider,
              'model': model, 'system': system, 'user': user, 'response': response}
    path.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding='utf-8')


# ---------------------------------------------------------------- HTTP
def _throttle(provider):
    wait = MIN_SECONDS_BETWEEN_CALLS - (time.monotonic() - _last_live_call.get(provider, -1e9))
    if wait > 0:
        time.sleep(wait)
    _last_live_call[provider] = time.monotonic()


def _build_request(cfg, model, system, user):
    key = os.getenv(cfg['key_env'], '') if cfg['key_env'] else ''
    if cfg['key_env'] and not key:
        raise LLMError(f"Environment variable {cfg['key_env']} is not set.")
    if cfg['kind'] == 'gemini':
        url = cfg['url'].format(model=model)
        headers = {'x-goog-api-key': key, 'Content-Type': 'application/json'}
        body = {'systemInstruction': {'parts': [{'text': system}]},
                'contents': [{'role': 'user', 'parts': [{'text': user}]}],
                'generationConfig': {'temperature': 0}}
    else:
        url = cfg['url']
        headers = {'Content-Type': 'application/json'}
        if key:
            headers['Authorization'] = f'Bearer {key}'
        body = {'model': model, 'temperature': 0,
                'messages': [{'role': 'system', 'content': system},
                             {'role': 'user', 'content': user}]}
        body.update(cfg.get('extra') or {})
    return url, headers, body


def _parse_reply(cfg, data):
    try:
        if cfg['kind'] == 'gemini':
            parts = data['candidates'][0]['content']['parts']
            text = ''.join(p.get('text', '') for p in parts)
        else:
            text = data['choices'][0]['message']['content']
    except (KeyError, IndexError, TypeError) as exc:
        raise LLMError(f'Unexpected response shape from provider: {type(exc).__name__}') from exc
    if not isinstance(text, str) or not text.strip():
        reason = ''
        try:
            reason = data['choices'][0].get('finish_reason') or ''
        except (KeyError, IndexError, TypeError, AttributeError):
            pass
        raise EmptyAnswer('Provider returned an empty answer' + (f' (finish_reason={reason}).' if reason else '.'))
    return text.strip()


def _live_call(provider, cfg, model, system, user):
    url, headers, body = _build_request(cfg, model, system, user)
    last_error = 'no attempt made'
    for attempt in range(MAX_ATTEMPTS):
        _throttle(provider)
        stats['api_calls'] += 1
        try:
            resp = requests.post(url, headers=headers, json=body, timeout=REQUEST_TIMEOUT)
        except requests.RequestException as exc:
            last_error = f'{type(exc).__name__}'
        else:
            if resp.status_code == 200:
                try:
                    return _parse_reply(cfg, resp.json())
                except EmptyAnswer as exc:
                    last_error = str(exc)
                except ValueError:
                    last_error = 'response was not JSON'
            elif resp.status_code == 429 or resp.status_code >= 500:
                last_error = f'HTTP {resp.status_code}'
                retry_after = resp.headers.get('Retry-After', '')
                if retry_after.replace('.', '', 1).isdigit():
                    time.sleep(min(float(retry_after), 30))
            elif resp.status_code == 400 and cfg.get('extra') and any(k in body for k in cfg['extra']):
                for key in cfg['extra']:      # provider rejected our extra parameters: drop them and retry
                    body.pop(key, None)
                last_error = 'HTTP 400 (retrying without extra parameters)'
                continue
            else:  # other 4xx: retrying will not help
                raise LLMError(f'{provider} returned HTTP {resp.status_code}.')
        if attempt < MAX_ATTEMPTS - 1:
            time.sleep(2 ** attempt)
    raise LLMError(f'{provider} failed after {MAX_ATTEMPTS} attempts ({last_error}).')


def call_llm(system, user, provider='groq', model=None, fallback=True):
    """Send one system + user message at temperature 0 and return the reply text.

    Cached answers are reused. If provider is 'groq' and it fails, the same request is
    sent to OpenRouter (when OPENROUTER_API_KEY is set); stats['fallback_used'] records it
    so the report can say so.
    """
    started = time.monotonic()
    providers = _providers()
    if provider not in providers:
        raise LLMError(f'Unknown provider {provider!r}.')
    chain = [(provider, model)]
    if fallback and provider == 'groq':
        chain.append(('openrouter', None))
    errors = []
    try:
        for i, (name, chosen_model) in enumerate(chain):
            cfg = providers[name]
            use_model = chosen_model or cfg['model']
            path = _cache_path(name, use_model, system, user)
            cached = _cache_read(path)
            if cached and isinstance(cached.get('response'), str) and cached['response'].strip():
                stats['cache_hits'] += 1
                return cached['response']
            try:
                answer = _live_call(name, cfg, use_model, system, user)
            except LLMError as exc:
                errors.append(str(exc))
                continue
            _cache_write(path, name, use_model, system, user, answer)
            stats['providers_used'].append(name)
            if i > 0:
                stats['fallback_used'] = True
            return answer
        raise LLMError(' | '.join(errors) or 'No provider available.')
    finally:
        stats['seconds'] += time.monotonic() - started


# ---------------------------------------------------------------- JSON validation
def validate_json(text, required=None, types=None):
    """Parse an LLM reply as JSON and check it. Raises ValueError with a clear message.

    required: keys that must be present when the result is an object.
    types:    {key: type or tuple of types}; include type(None) to allow null.
    Handles ```json fences and short prose before/after the JSON.
    """
    if not isinstance(text, str) or not text.strip():
        raise ValueError('Empty reply, expected JSON.')
    cleaned = re.sub(r'^\s*```(?:json)?\s*|\s*```\s*$', '', text.strip(), flags=re.I)
    try:
        data = json.loads(cleaned)
    except ValueError:
        data = None
        decoder = json.JSONDecoder()
        for match in re.finditer(r'[\{\[]', cleaned):
            try:
                data, _ = decoder.raw_decode(cleaned[match.start():])
                break
            except ValueError:
                continue
        if data is None:
            raise ValueError('No valid JSON found in the reply.')
    if required or types:
        if not isinstance(data, dict):
            raise ValueError('Expected a JSON object.')
        missing = [k for k in (required or []) if k not in data]
        if missing:
            raise ValueError(f'Missing fields: {", ".join(missing)}.')
        for key, expected in (types or {}).items():
            if key not in data:
                continue
            allowed_types = expected if isinstance(expected, tuple) else (expected,)
            value = data[key]
            if isinstance(value, bool) and bool not in allowed_types:
                raise ValueError(f'Field {key!r} has the wrong type (bool).')
            if not isinstance(value, allowed_types):
                raise ValueError(f'Field {key!r} has the wrong type ({type(value).__name__}).')
    return data


# ---------------------------------------------------------------- number check
# A number is digits with optional thousands commas and decimals ("1,234.5", "7.32", "180").
# Digits glued to a preceding letter or dot (e.g. "B2B", "v2") are not treated as numbers.
_NUMBER = re.compile(r'(?<![\w.])(\d{1,3}(?:,\d{3})+|\d+)(\.\d+)?')


def _numbers_in(text):
    found = []
    for m in _NUMBER.finditer(text or ''):
        raw = (m.group(1) + (m.group(2) or '')).replace(',', '')
        try:
            found.append((m.group(0), Decimal(raw).normalize()))
        except InvalidOperation:
            continue
    return found


def find_unsupported_numbers(summary, source_text, allowed=(), tolerance=None):
    """Return the numbers in `summary` that do not appear in `source_text`.

    Numbers are compared by value, so "1,234", "1234" and "1234.0" match. Signs are ignored.
    allowed:   extra numbers that may appear without being in the source (e.g. (2022, 2024)).
    tolerance: None = exact match (default). An int n = also accept the source number
               rounded to n decimals (e.g. 472.33 -> 472.3 with n=1, 472 with n=0).
               A tuple such as (0, 1) accepts any of those roundings.
    """
    # Read the source twice: once with "1,234" as one number, once with commas as
    # separators, so CSV cells such as "31,310.00" count as 31 and 310.00 (not 31310).
    source = {value for _, value in _numbers_in(source_text)}
    source |= {value for _, value in _numbers_in((source_text or '').replace(',', ' '))}
    ok = set(source)
    if tolerance is not None:
        levels = tolerance if isinstance(tolerance, (tuple, list, set)) else (tolerance,)
        for value in source:
            for n in levels:
                ok.add(round(value, n).normalize())
    for extra in allowed:
        ok.add(Decimal(str(extra)).normalize())
    return [raw for raw, value in _numbers_in(summary) if value not in ok]


def number_check(summary, source_text, allowed=(), tolerance=None):
    """True only if every number in `summary` appears in `source_text` (the exact text sent
    to the model). Always returns a real bool. A summary with no numbers passes."""
    if not isinstance(summary, str) or not isinstance(source_text, str):
        return False
    return not find_unsupported_numbers(summary, source_text, allowed, tolerance)
