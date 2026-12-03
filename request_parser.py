
from dotenv import load_dotenv
load_dotenv()
import json
from datetime import date

from llm import call_llm, validate_json

FIELDS = [
    "city", "check_in", "nights", "guests",
    "max_price_per_night", "month", "preferences"
]

SYSTEM_PROMPT = """
You extract travel requests for the SafeStay application.

Return ONLY a JSON object with exactly these fields:
city, check_in, nights, guests, max_price_per_night, month, preferences.

Rules:
- The supported city is Seattle, Washington.
- Extract information only if the user provides it.
- Missing information must be null, never guessed.
- Use YYYY-MM-DD for check_in.
- Use full English month names.
- nights and guests must be positive integers.
- max_price_per_night must be a nonnegative number.
- preferences must be a list of strings.
- If the request is about another city, preserve that city.
- Never invent hotel prices or incident statistics.
"""

def parse_request(message, previous=None):
    """Convert a travel request to validated JSON.

    previous: optional dictionary of fields collected in earlier turns.
    """
    context = {
        key: (previous or {}).get(key)
        for key in FIELDS
    }

    prompt = json.dumps({
        "today": date.today().isoformat(),
        "previous_fields": context,
        "message": message
    })

    reply = call_llm(SYSTEM_PROMPT, prompt)

    data = validate_json(
        reply,
        required=FIELDS,
        types={
            "city": (str, type(None)),
            "check_in": (str, type(None)),
            "nights": (int, type(None)),
            "guests": (int, type(None)),
            "max_price_per_night": (int, float, type(None)),
            "month": (str, type(None)),
            "preferences": list
        }
    )

    if data["nights"] is not None and data["nights"] <= 0:
        raise ValueError("Nights must be positive.")

    if data["guests"] is not None and data["guests"] <= 0:
        raise ValueError("Guests must be positive.")

    if (data["max_price_per_night"] is not None
            and data["max_price_per_night"] < 0):
        raise ValueError("Budget cannot be negative.")

    if not all(isinstance(p, str) for p in data["preferences"]):
        raise ValueError("Preferences must contain strings.")

    if data["check_in"] is not None:
        date.fromisoformat(data["check_in"])

    if data["month"] is not None:
        valid_months = [
            "January", "February", "March", "April",
            "May", "June", "July", "August",
            "September", "October", "November", "December"
        ]
        if data["month"] not in valid_months:
            raise ValueError("Invalid month.")

    return data
