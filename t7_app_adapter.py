"""Lets t7_evaluate.py call SafeStay's real chat logic (app.respond) without starting a Streamlit server.

app.py keeps its chat logic in respond(), which is tangled up with Streamlit. This adapter puts a harmless
stand-in for the `streamlit` module in place, imports the real app.py, and calls the real respond().
Only the screen drawing (tables, captions, spinners) is faked; request parsing, routing, the LLM calls and
the Task 2/4/6/8 functions are the real code.

Run:  python t7_evaluate.py --app t7_app_adapter:handle_message
"""
import sys
import types
from pathlib import Path
from unittest.mock import MagicMock

import llm

_app = None
_number_checks = []


class _SessionState(dict):
    __getattr__ = dict.get

    def __setattr__(self, key, value):
        self[key] = value


def _fake_streamlit():
    st = MagicMock(name='streamlit')
    st.session_state = _SessionState()
    st.cache_data = lambda *a, **k: (a[0] if a and callable(a[0]) else (lambda f: f))
    st.chat_input = lambda *a, **k: None
    st.button = lambda *a, **k: False
    st.radio = lambda *a, **k: 'Chat'
    st.selectbox = lambda options, *a, **k: options[0]
    st.number_input = lambda *a, **k: k.get('value', 1)
    module = types.ModuleType('streamlit')
    module.__dict__.update({name: getattr(st, name) for name in dir(st) if not name.startswith('_')})
    module.session_state = st.session_state
    module.__getattr__ = lambda name: getattr(st, name)
    return module


def get_app():
    """Import the real app.py once, with the fake streamlit and a recorder on llm.number_check."""
    global _app
    if _app is None:
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        sys.modules['streamlit'] = _fake_streamlit()
        original = llm.number_check

        def recording_number_check(*args, **kwargs):
            result = original(*args, **kwargs)
            _number_checks.append(result)
            return result
        llm.number_check = recording_number_check
        import app
        _app = app
    return _app


def classify(reply):
    """Turn app.respond()'s text into answer / follow_up / decline, using the app's own fixed phrases."""
    text = (reply or '').strip()
    if text.startswith('SafeStay currently supports Seattle only'):
        return 'decline'
    if text.startswith(('For a hotel search, please provide', 'Which month would you like',
                        "What's your approximate nightly hotel budget", 'Which city are you visiting')):
        return 'follow_up'
    if text.startswith(("I couldn't", 'I can help with Seattle hotels')):
        return 'other'          # an error message, or the generic "what would you like to explore?" prompt
    return 'answer'


def handle_message(message, state):
    app = get_app()
    if not state:                       # first message of a test: start a fresh conversation
        app.reset_chat()
        state['started'] = True
    del _number_checks[:]
    reply = app.respond(message)
    details = dict(app.st.session_state.details)
    return {'reply': reply, 'fields': details, 'action': classify(reply),
            'number_check_passed': _number_checks[-1] if _number_checks else None}
