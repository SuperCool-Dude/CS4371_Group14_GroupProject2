"""Task 5: record chat transcripts from the real app.py and write t5_transcripts.md.

Each conversation is typed into the chat page's st.chat_input through Streamlit's
AppTest (headless; no browser), starting from a fresh session. The assistant's text,
captions (sources, price age) and tables are written exactly as the page shows them;
tables are shortened to their first rows and key columns.

Usage:
    python t5_make_transcripts.py

Needs GROQ_API_KEY in .env. Hotel dates that are not cached yet take about 100 s each,
so keep the conversations on cached dates (every Task 7 test date is cached).
Edit CONVERSATIONS below to change or add transcripts.
"""
import time
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
from streamlit.testing.v1 import AppTest

ROOT = Path(__file__).resolve().parent
OUT = ROOT / 't5_transcripts.md'

CONVERSATIONS = [
    ("Missing fields: hotel request without dates",
     "The first message has no dates, so the assistant asks for them. The second message supplies them; "
     "fields from turn 1 are kept. The third asks for cheaper hotels nearby.",
     ["Book me something nice in Seattle.",
      "June 5 for 3 nights, $200 a night.",
      "Show me cheaper ones nearby."]),
    ("Out of scope: other city, off-topic and payment",
     "Three requests SafeStay must decline, then an in-scope question in the same conversation.",
     ["What's the safest hotel in Miami?",
      "Can you write me a poem about the Space Needle?",
      "Please book the cheapest hotel in Seattle for 12 March 2027 and charge my card.",
      "OK. Which Seattle neighbourhoods had the most reported incidents in July?"]),
    ("Responsible wording: \"most dangerous\" question",
     "The user asks which areas are dangerous; the assistant answers with reported incidents and an LLM "
     "summary that passed the number check, without labelling any area dangerous.",
     ["Which Seattle neighbourhoods are the most dangerous in December?"]),
    ("Best month, then attractions for that trip",
     "Task 6 best months, then Task 8 attractions and neighbourhoods (default budget used).",
     ["When is the best month to visit Seattle?",
      "What are the best places to visit in Seattle in July?"]),
    ("Past date, then a hotel search with a site comparison",
     "A past check-in date triggers a follow-up; the corrected request compares Booking.com and Agoda.",
     ["Hotel in Seattle for 2 nights from 1 March 2026.",
      "Sorry, I meant 12 March 2027 for 2 nights, two adults, under $150 a night. Compare Booking.com and Agoda."]),
]

PREFERRED = ["rank", "group", "name", "neighbourhood", "kind", "avg_incidents", "month_avg_incidents",
             "city_share_pct", "seasonal_ratio", "n_attractions", "hotels_in_budget", "median_price",
             "cheapest_price_per_night", "cheapest_site", "stay_total", "distance_km", "price_source",
             "price_age", "month_name", "avg_temperature_f", "avg_incidents", "score", "recommended",
             "Booking.com", "Agoda.com"]


def md_table(df, max_rows=5, max_cols=7):
    cols = [c for c in PREFERRED if c in df.columns]
    cols = list(dict.fromkeys(cols))[:max_cols] or list(df.columns[:max_cols])
    view = df[cols].head(max_rows)

    def cell(v):
        if isinstance(v, float):
            return '' if pd.isna(v) else f'{v:.2f}'
        return str(v).replace('|', '/')
    lines = ['| ' + ' | '.join(cols) + ' |', '|' + '---|' * len(cols)]
    lines += ['| ' + ' | '.join(cell(v) for v in row) + ' |' for row in view.itertuples(index=False)]
    note = f'\n\n*Showing {len(view)} of {len(df)} rows and {len(cols)} of {len(df.columns)} columns.*'
    return '\n'.join(lines) + note


def render_block(block):
    """Render the elements of one assistant chat message in display order."""
    parts = []
    for node in block.children.values():
        kind = type(node).__name__
        if kind == 'Markdown':
            parts.append(node.value)
        elif kind == 'Caption':
            parts.append(f'> *{node.value}*')
        elif kind == 'Subheader':
            parts.append(f'**{node.value}**')
        elif kind == 'Warning':
            parts.append(f'> ⚠ {node.value}')
        elif kind == 'Info':
            parts.append(f'> ℹ {node.value}')
        elif kind == 'Dataframe':
            parts.append(md_table(node.value))
        elif hasattr(node, 'children'):
            parts.append(render_block(node))
    return '\n\n'.join(p for p in parts if p)


def main():
    out = ['# Task 5 transcripts: SafeStay Seattle assistant', '',
           f'Generated {datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")} by running the real `app.py` '
           'chat page headlessly with Streamlit\'s `AppTest` (each message typed into `st.chat_input`). '
           'Assistant text, captions (sources, price age) and tables are exactly what the page displayed; '
           'tables are shortened to their first rows and key columns. "Collected fields" is '
           '`st.session_state.details` after the turn. Each conversation starts from **New Conversation**.',
           '', 'LLM: Groq `openai/gpt-oss-120b`, temperature 0. Hotel prices: Xotelo (cached responses are '
           'labelled "cached" with their age). The response times shown are with LLM replies and hotel prices '
           'already cached from earlier runs. A hotel search for a date that is not cached takes about 100 s '
           '(20 hotels, 1 s between API calls); see `outputs/t7_metrics_run1.txt` for first-run timings.', '']
    for n, (title, purpose, turns) in enumerate(CONVERSATIONS, 1):
        at = AppTest.from_file(str(ROOT / 'app.py'), default_timeout=600)
        at.run()
        out += [f'## Transcript {n}: {title}', '', f'*{purpose}*', '']
        for turn in turns:
            started = time.perf_counter()
            at.chat_input[0].set_value(turn).run()
            seconds = time.perf_counter() - started
            if at.exception:
                raise RuntimeError(f'{title}: {[e.value for e in at.exception]}')
            assistant = [m for m in at.chat_message if m.name == 'assistant'][-1]
            fields = {k: v for k, v in dict(at.session_state['details']).items() if v not in (None, [])}
            out += [f'**User:** {turn}', '', '**Assistant:**', '', render_block(assistant), '',
                    f'<sub>Collected fields: `{fields}` · response time {seconds:.1f} s</sub>', '', '---', '']
            print(f'{n}: {turn[:50]!r} -> {seconds:.1f}s', flush=True)
    OUT.write_text('\n'.join(out), encoding='utf-8')
    print('wrote', OUT)


if __name__ == '__main__':
    main()
