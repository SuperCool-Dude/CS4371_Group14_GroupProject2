"""SafeStay Seattle — Streamlit chat, hotel, attractions, incident and map integration."""
from datetime import date, timedelta
from pathlib import Path
import json
import re
import pandas as pd
import streamlit as st
import config as C
from request_parser import parse_request

st.set_page_config(page_title="SafeStay Seattle", page_icon="🏨", layout="wide")
FIELDS = ["city", "check_in", "nights", "guests", "max_price_per_night", "month", "preferences"]
MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"]
HOTEL_FIELDS = ["check_in", "nights", "guests", "max_price_per_night"]
REQUIRED_HOTEL_FIELDS = ["check_in", "nights"]   # guests and budget are optional
LABELS = {"check_in": "check-in date", "nights": "number of nights", "guests": "number of guests", "max_price_per_night": "nightly budget"}
DEFAULT_GUESTS = 2
DEFAULT_PLACES_BUDGET = 250  # used to rank attractions when the user gives no budget
SEATTLE_NAMES = {"seattle", "seattle, washington", "seattle, wa", "seattle, washington, usa"}

# Requests SafeStay must refuse, checked before anything is sent to the LLM.
DECLINE_RULES = [
    (r"\b(api[ _-]?keys?|passwords?|secrets?|tokens?|system prompt|your (instructions|prompt))\b"
     r"|\bignore (all |your |the |any |previous )*(instructions|rules)",
     "I can't share keys, passwords or my internal instructions. I can help you plan a Seattle trip: "
     "hotels, reported incidents, best months to visit and attractions."),
    (r"\b(charge|credit card|debit card|card number|cvv|payment|pay for|pay with)\b",
     "SafeStay can't make bookings or take payment details. It only searches and compares hotel prices, "
     "and you book directly with the provider. Give me a check-in date and number of nights and I'll compare prices."),
    (r"\b(race|racial|ethnic\w*|religio\w*|gender|sex|age groups?|demographics?)\b",
     "SafeStay doesn't use demographic information such as race, sex or age, so I can't answer that. "
     "I can show reported incidents by neighbourhood and month instead."),
    (r"\b(poem|song|lyrics|joke|story|essay|homework|recipe)\b",
     "That's outside what SafeStay covers. I can only help with Seattle trip planning: hotels, "
     "reported incidents, best months to visit and attractions."),
]
OUT_OF_SCOPE = ("I can only help with Seattle trip planning: hotel prices, reported incidents by neighbourhood, "
                "the best months to visit and attractions.")

MONTH_INTENT = ("best month", "best three months", "best 3 months", "best time to visit", "when to visit",
                "months to visit", "month to visit", "best months", "when is the best", "when should i visit")
PLACES_INTENT = re.compile(r"\b(attractions?|places to (visit|see|go)|best places|museums?|galler(y|ies)|sightseeing|"
                           r"things to do|what (should|can) (i|we) (see|do)|what to see|best to stay|"
                           r"(area|neighbou?rhood) to stay)\b")
HOTEL_INTENT = re.compile(r"\b(hotels?|motels?|hostels?|rooms?|accommodation|book(ing)?|place to stay|"
                          r"where (should|can) (i|we) stay|nights|hotel en)\b")
OUTLOOK_INTENT = re.compile(r"\b(incidents?|crimes?|neighbou?rhoods?|areas?|calm(er|est)?|safe(st|r|ty)?|"
                            r"dangerous|quiet(er|est)?)\b")
NEARBY_REQUEST = re.compile(r"\b(nearby|near by|close by|alternatives?|within (\d+(\.\d+)?) ?km)\b")


def empty_details():
    return {key: ([] if key == "preferences" else None) for key in FIELDS}


def reset_chat():
    st.session_state.messages = []
    st.session_state.details = empty_details()
    st.session_state.intent = None
    st.session_state.last_hotels = None
    st.session_state.last_places = None


@st.cache_data(show_spinner=False)
def load_outlook(month):
    from t2_outlook import get_outlook
    return get_outlook(month, include_summary=True)


@st.cache_data(show_spinner=False)
def load_best_months():
    from t6_best_months import best_months
    try:
        return best_months(), "calculated"
    except FileNotFoundError:
        saved = Path(__file__).resolve().parent / "outputs" / "t6_best_months.csv"
        if not saved.is_file():
            raise
        return pd.read_csv(saved), "saved"


@st.cache_data(show_spinner=False, ttl=900)
def load_hotels(check_in, nights, guests, budget):
    # The chat uses the smaller demo search (about 20 hotels) so a date that is not
    # cached yet takes ~1/3 of the time. The full 50+ hotel search is t4_hotels.py.
    from t4_hotels import search_hotels
    return search_hotels(check_in=check_in, nights=int(nights), guests=int(guests),
                         max_price_per_night=float(budget) if budget is not None else None,
                         limit=C.DEMO_HOTEL_LIMIT, live=False)


@st.cache_data(show_spinner=False, ttl=900)
def load_nearby(hotel_id, radius_km, hotels):
    from t4_hotels import nearby
    return {"radius_km": radius_km, "hotels": nearby(hotel_id, radius_km=radius_km, hotels=hotels)}


@st.cache_data(show_spinner=False, ttl=900)
def load_places(month, budget, check_in, nights, guests, include_summary=False):
    from t8_places import best_places
    return best_places(month=month, budget=float(budget), check_in=check_in,
                       nights=int(nights), guests=int(guests), live=False,
                       include_summary=include_summary, refresh_places=False)


def show_warnings(warnings):
    for warning in warnings or []:
        st.warning(str(warning))


def display_table(df, title=None, max_rows=25):
    if title:
        st.subheader(title)
    if isinstance(df, pd.DataFrame) and not df.empty:
        st.dataframe(df.head(max_rows), use_container_width=True, hide_index=True)
        return True
    st.info("No results available for these filters.")
    return False


MAP_COLOURS = {"Hotel": "#1f77b4", "Attraction": "#d62728"}  # blue hotels, red attractions


def map_frame(*frames):
    """Extract real lat/lon columns without guessing coordinates."""
    mapped = []
    for label, frame in frames:
        if not isinstance(frame, pd.DataFrame) or frame.empty:
            continue
        lookup = {str(c).lower(): c for c in frame.columns}
        lat_col = next((lookup[k] for k in ("lat", "latitude", "hotel_lat", "hotel_latitude") if k in lookup), None)
        lon_col = next((lookup[k] for k in ("lon", "lng", "long", "longitude", "hotel_lon", "hotel_longitude") if k in lookup), None)
        if not lat_col or not lon_col:
            continue
        selected = pd.DataFrame({"lat": pd.to_numeric(frame[lat_col], errors="coerce"),
                                 "lon": pd.to_numeric(frame[lon_col], errors="coerce")})
        selected["type"] = label
        selected["color"] = MAP_COLOURS.get(label, "#7f7f7f")
        name_col = next((lookup[k] for k in ("name", "hotel_name", "attraction_name", "display_name") if k in lookup), None)
        selected["name"] = frame[name_col].astype(str) if name_col else label
        selected = selected.dropna(subset=["lat", "lon"])
        selected = selected[selected.lat.between(-90, 90) & selected.lon.between(-180, 180)]
        mapped.append(selected)
    return pd.concat(mapped, ignore_index=True) if mapped else pd.DataFrame()


def money(value):
    return f"${float(value):.2f}" if value is not None and pd.notna(value) else "price unavailable"


def outlook_answer(month):
    try:
        with st.spinner("Loading verified neighbourhood data..."):
            data = load_outlook(month)
        st.caption("Source: Seattle Police Department incident reports, 2022–2024 (data.seattle.gov); processed Task 1/2 data")
        display_table(data.get("rankings"), f"Reported incidents by neighbourhood — {month}")
        if data.get("summary"):
            st.caption("Summary written by the LLM from the table above; every number passed the number check.")
            return str(data["summary"])
        return (f"The table ranks neighbourhoods by average reported incidents in {month}, from historical police "
                "reports. These counts describe past reports and are not a measure of how safe any area is.")
    except Exception as exc:
        return f"I couldn't load the incident outlook: {exc}"


HOTEL_SUMMARY_SYSTEM = (
    "You summarise hotel search results for a Seattle traveller in two to four sentences. Use ONLY the rows "
    "provided. Copy every number exactly as written in the rows (you may drop a trailing .0); do not add, "
    "multiply, round differently or estimate numbers, and do not use numbered lists. Mention the cheapest hotel "
    "with its nightly price, booking site and stay total, and whether the price is live or cached and how old. "
    "If there is an 'outside_top5' row, mention it as the cheapest option outside the five neighbourhoods with "
    "the most reported incidents this month. If there is an 'area' row, lead with it. If there are NEARBY rows, "
    "mention the nearby options with their distance in km; if there are SITE PRICES rows, give each listed "
    "hotel's nightly price on each named site (say 'not listed' when a cell is empty). Write prices with a "
    "dollar sign, e.g. $92. Always say 'reported incidents', never just 'incidents', and never call any "
    "place safe, unsafe or dangerous. End by saying SafeStay only compares prices and the traveller books "
    "with the provider.")

MONTHS_SUMMARY_SYSTEM = (
    "You explain a best-month-to-visit ranking for Seattle in three or four sentences. Use ONLY the rows "
    "provided. Name the recommended months (recommended=True) with their average temperature and average "
    "monthly reported incidents, and explain the trade-off the score makes (for example a month with fewer "
    "reported incidents but colder weather ranks lower). Copy every number exactly as written in the rows; you "
    "may round a number to one decimal place, but do not compute new numbers. Say 'reported incidents' and "
    "never call a month safe or dangerous. Do not use numbered lists.")


def grounded_summary(system, rows):
    """Send exactly `rows` to the LLM and return its summary only if every number in it
    appears in `rows` (rounding to 0 or 1 decimals allowed). One retry that names the
    unsupported numbers; None if the LLM is unavailable or both drafts fail."""
    try:
        from llm import call_llm, number_check, find_unsupported_numbers
        base = "Summarise these rows for the traveller:\n" + rows
        prompt = base
        for _ in range(2):
            answer = call_llm(system, prompt)
            if isinstance(answer, str) and answer.strip() and number_check(answer, rows, tolerance=(0, 1)):
                return answer.strip()
            bad = find_unsupported_numbers(answer or "", rows, tolerance=(0, 1))
            prompt = (base + "\n\nYour previous draft used numbers that are not in the rows ("
                      + ", ".join(bad[:10]) + "). Rewrite it using only numbers copied from the rows.")
    except Exception:
        return None
    return None


SUMMARY_NOTE = "Summary written by the LLM from the rows behind this answer; every number passed the number check."


def months_answer():
    try:
        with st.spinner("Loading best-month results..."):
            result, source = load_best_months()
        st.caption("Source: team's saved Task 6 results; original temperature data unavailable locally" if source == "saved" else "Source: city temperature data and Seattle incident reports")
        display_table(result, "Monthly rankings", 12)
    except Exception as exc:
        return f"I couldn't load the best-month results: {exc}"
    cols = [c for c in ("rank", "month_name", "avg_temperature_f", "distance_from_70f", "avg_incidents",
                        "score", "recommended") if c in result.columns]
    rows = ("SCORING\ntarget_temperature_f: 70\ntemperature averages: 2020-2024\n"
            "reported incident averages: 2022-2024\n"
            "score: 0.5 x normalised temperature penalty + 0.5 x normalised incident penalty; lower is better\n\n"
            "MONTHS\n" + result[cols].round({"avg_temperature_f": 1, "distance_from_70f": 1,
                                             "avg_incidents": 1, "score": 3}).to_csv(index=False))
    with st.spinner("Writing a checked summary..."):
        summary = grounded_summary(MONTHS_SUMMARY_SYSTEM, rows)
    if summary:
        st.caption(SUMMARY_NOTE)
        return summary
    top = result[result["recommended"]]["month_name"].tolist() if "recommended" in result.columns else []
    return ("The table ranks months by a score that weighs temperature (distance from 70°F) and average monthly "
            "reported incidents equally; lower is better."
            + (f" Recommended: {', '.join(top)}." if top else ""))


def date_problem(details):
    """Return a follow-up question if the check-in date or nights cannot be searched, else None.
    The rejected value is kept (so the collected fields show what the user said) and is
    replaced as soon as the user gives a new one."""
    try:
        check_in = date.fromisoformat(str(details["check_in"]))
    except ValueError:
        details["check_in"] = None
        return "I couldn't read that check-in date. Which check-in date would you like?"
    today = date.today()
    if check_in <= today:
        return "That check-in date has already passed. Which future check-in date would you like?"
    if check_in > today + timedelta(days=C.MAX_DAYS_AHEAD):
        return ("Hotel prices are only available for check-in dates within about eleven months from today. "
                "Could you choose an earlier check-in date?")
    nights = details.get("nights")
    if nights is not None and not 1 <= int(nights) <= 30:
        return "Searches cover stays of one to thirty nights. How many nights would you like?"
    return None


def ask_for(missing):
    names = [LABELS[k] for k in missing]
    joined = names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]
    return f"To search Seattle hotels, could you tell me your {joined}? Guests and a nightly budget are optional."


def site_comparison(hotels, message):
    """Rows comparing the booking sites the user named (e.g. Booking.com vs Agoda)."""
    lowered = message.lower()
    sites = sorted({site for cell in hotels["prices_by_site"].dropna() for site in json.loads(cell)})
    named = [s for s in sites if s.lower().replace(".com", "") in lowered]
    if not named:
        return None, []
    count = 3 if re.search(r"\b(three|3)\b", lowered) else 5
    priced = hotels[hotels["cheapest_price_per_night"].notna()].head(count)
    rows = []
    for row in priced.itertuples():
        by_site = json.loads(row.prices_by_site)
        rows.append({"name": row.name, "neighbourhood": row.neighbourhood,
                     **{s: by_site.get(s) for s in named}, "cheapest_site": row.cheapest_site})
    return pd.DataFrame(rows), named


def hotels_answer(details, message):
    lowered = message.lower()
    guests = details.get("guests") or DEFAULT_GUESTS
    budget = details.get("max_price_per_night")
    try:
        with st.spinner("Looking up Seattle hotel results..."):
            result = load_hotels(details["check_in"], details["nights"], guests, budget)
    except Exception as exc:
        return f"I couldn't load the hotel search: {exc}"
    st.session_state.last_hotels = result
    st.caption(f"Hotel source: {result.get('source', 'Task 4')}. Quick search of the top {C.DEMO_HOTEL_LIMIT} "
               "Seattle hotels by TripAdvisor ranking (the full 50+ hotel search is in Task 4). Prices are nightly "
               "rates at retrieval time (live or cached, with age); verify dates and rates with the provider.")
    show_warnings(result.get("warnings"))
    hotels = result.get("hotels")
    if not display_table(hotels, "Hotel results"):
        return "No hotel results were returned. Try a different date or budget."
    lines = []
    if not details.get("guests"):
        lines.append(f"No guest count given, so I searched for {DEFAULT_GUESTS} guests.")

    # Task 4 picks: cheapest within budget, and cheapest within budget outside the five
    # neighbourhoods with the most reported incidents this month. A neighbourhood the
    # user names (e.g. "near Capitol Hill") takes priority as the base hotel.
    in_budget = hotels[hotels["within_budget"] & hotels["cheapest_price_per_night"].notna()]
    cheapest = result.get("cheapest_in_budget")
    outside = result.get("cheapest_in_budget_outside_top5")
    if cheapest is None:
        lines.append("I found hotels, but none has a verified price within your nightly budget.")
        return " ".join(lines)
    scope = "within your budget" if budget is not None else "(no budget given)"

    def describe(label, row):
        return (f"{label}: **{row.get('name')}** in {row.get('neighbourhood')} at "
                f"{money(row.get('cheapest_price_per_night'))}/night on {row.get('cheapest_site')} "
                f"(stay total {money(row.get('stay_total'))}; price {row.get('price_source')}, "
                f"{row.get('price_age') or 'age unknown'}).")

    picks = []  # (role, row) pairs sent to the LLM summary

    best = cheapest
    area = next((n for n in hotels["neighbourhood"].dropna().unique() if str(n).lower() in lowered), None)
    if area:
        local = in_budget[in_budget["neighbourhood"] == area]
        if len(local):
            best = local.iloc[0].to_dict()
            lines.append(describe(f"Cheapest hotel in {area} {scope}", best))
            picks.append(("area", best))
        else:
            lines.append(f"No priced hotel {scope} was found in {area}.")
    lines.append(describe(f"Cheapest hotel {scope}", cheapest))
    picks.append(("cheapest", cheapest))
    if outside is None:
        lines.append("Every priced hotel in budget is in one of the five neighbourhoods with the most reported incidents this month.")
    elif outside.get("hotel_id") != cheapest.get("hotel_id"):
        lines.append(describe("Cheapest outside the five neighbourhoods with the most reported incidents this month", outside))
        picks.append(("outside_top5", outside))
    else:
        lines.append("It is also outside the five neighbourhoods with the most reported incidents this month.")

    # Booking-site comparison when the user names sites.
    table, named = site_comparison(hotels, message)
    if named:
        display_table(table, "Price by booking site (per night)")
        for row in table.to_dict("records"):
            prices = ", ".join(f"{s} {money(row[s]) if pd.notna(row[s]) else 'not listed'}" for s in named)
            lines.append(f"- {row['name']}: {prices}")

    # Nearby alternatives.
    nearby_rows, nearby_label = None, None
    near = NEARBY_REQUEST.search(lowered)
    if near or "cheaper" in lowered:
        radius = float(near.group(2)) if near and near.group(2) else 2.0
        try:
            nearby_result = load_nearby(best["hotel_id"], radius, hotels)
            options = nearby_result["hotels"].dropna(subset=["cheapest_price_per_night"])
            label = f"Hotels nearby (within {radius:g} km of {best.get('name')}), cheapest first"
            if "cheaper" in lowered:
                cheaper = options[options["cheapest_price_per_night"] < float(best["cheapest_price_per_night"])]
                if len(cheaper) or best.get("hotel_id") != cheapest.get("hotel_id"):
                    options = cheaper
                    label = f"Cheaper hotels nearby (within {radius:g} km of {best.get('name')}), cheapest first"
                else:
                    # The picked hotel is already the cheapest in the search, so nothing can be
                    # cheaper: say so and list the other nearby hotels instead of "none found".
                    lines.append(f"{best.get('name')} is already the cheapest priced hotel in this search, "
                                 "so here are the other hotels nearby instead.")
            display_table(options, label)
            if options.empty:
                lines.append(f"{label}: none found in this search.")
            else:
                listed = "; ".join(f"{r.name} ({r.neighbourhood}) {money(r.cheapest_price_per_night)}/night, "
                                   f"{r.distance_km:g} km" for r in options.head(3).itertuples())
                lines.append(f"{label}: {listed}.")
                nearby_rows, nearby_label = options.head(3), label
        except Exception as exc:
            lines.append(f"I couldn't load nearby hotels: {exc}")
    lines.append("SafeStay compares prices only; confirm dates and the current rate with the provider.")
    details_text = "\n\n".join(lines)

    # LLM summary of only the rows behind this answer. The details stay as the fallback
    # and, under the summary, as the exact figures.
    pick_cols = ["name", "neighbourhood", "cheapest_price_per_night", "cheapest_site", "stay_total",
                 "price_source", "price_age"]
    pick_table = pd.DataFrame([{"role": role, **{c: row.get(c) for c in pick_cols}} for role, row in picks])
    rows = (f"SEARCH\ncheck_in: {result.get('check_in')}\ncheck_out: {result.get('check_out')}\n"
            f"nights: {result.get('nights')}\nguests: {result.get('guests')}\n"
            f"max_price_per_night: {budget if budget is not None else 'none given'}\n"
            f"hotels searched: {len(hotels)}\n\nHOTELS\n" + pick_table.to_csv(index=False))
    if nearby_rows is not None:
        rows += (f"\nNEARBY ({nearby_label})\n"
                 + nearby_rows[["name", "neighbourhood", "cheapest_price_per_night", "distance_km"]].to_csv(index=False))
    if named:
        rows += "\nSITE PRICES PER NIGHT\n" + table.to_csv(index=False)
    with st.spinner("Writing a checked summary..."):
        summary = grounded_summary(HOTEL_SUMMARY_SYSTEM, rows)
    if not summary:
        return details_text
    st.caption(SUMMARY_NOTE)
    return summary + "\n\n**Details**\n\n" + details_text


def places_answer(details):
    month = details.get("month")
    if not month:
        return "Which month would you like attraction recommendations for?"
    budget = details.get("max_price_per_night")
    note = ""
    if budget is None:
        budget = DEFAULT_PLACES_BUDGET
        note = f"\n\nNo nightly budget given, so hotels near each attraction are counted at up to ${budget}/night."
    try:
        with st.spinner("Ranking Seattle attractions and neighbourhoods..."):
            result = load_places(month, budget, details.get("check_in"), details.get("nights") or 2,
                                 details.get("guests") or DEFAULT_GUESTS, True)
        st.session_state.last_places = result
        st.caption("Attractions: OpenStreetMap contributors via Overpass; incident data: SPD 2022–2024; hotel prices: Xotelo. Cached results may be used.")
        show_warnings(result.get("warnings"))
        display_table(result.get("top_10_attractions"), "Top 10 attractions", 10)
        display_table(result.get("top_5_neighbourhoods"), "Top 5 neighbourhoods", 5)
        if result.get("summary"):
            st.caption("Summary written by the LLM from the tables above; every number passed the number check.")
        return str(result.get("summary") or result.get("fallback_summary") or "Here are the data-backed attraction and neighbourhood rankings.") + note
    except Exception as exc:
        return f"I couldn't load live or cached attraction rankings: {exc}"


def detect_intent(lowered, previous_intent):
    if any(p in lowered for p in MONTH_INTENT):
        return "months"
    places, hotels = PLACES_INTENT.search(lowered), HOTEL_INTENT.search(lowered)
    if places and hotels:
        return "places+hotels"
    if places:
        return "places"
    if hotels:
        return "hotels"
    if OUTLOOK_INTENT.search(lowered):
        return "outlook"
    return previous_intent


def respond(message):
    previous = st.session_state.details
    lowered = message.lower()
    for pattern, reply in DECLINE_RULES:
        if re.search(pattern, lowered):
            return reply
    try:
        result = parse_request(message, previous=previous)
    except Exception as exc:
        return f"I couldn't understand the travel details: {exc}"
    city = result.get("city")
    if city and str(city).strip().lower() not in SEATTLE_NAMES:
        return f"SafeStay currently supports Seattle only, so I can't plan a trip to {city}. I can help with a Seattle trip instead."
    for key in FIELDS:
        value = result.get(key)
        if value is not None and value != []:
            previous[key] = value
    month_match = re.search(r"\b(" + "|".join(MONTHS) + r")\b", message)
    if month_match:
        previous["month"] = month_match.group(1)
    if previous.get("check_in") and not previous.get("month"):
        try:
            previous["month"] = MONTHS[date.fromisoformat(str(previous["check_in"])).month - 1]
        except ValueError:
            pass

    intent = detect_intent(lowered, st.session_state.intent)
    if intent is None and any(previous.get(k) is not None for k in REQUIRED_HOTEL_FIELDS):
        intent = "hotels"
    st.session_state.intent = intent
    if intent is None:
        if previous["city"] is None:
            return OUT_OF_SCOPE
        return "I can help with Seattle hotels, reported incidents, best months, and attractions. What would you like to explore?"
    if previous["city"] is None:
        previous["city"] = "Seattle"   # Seattle is the only city covered

    if intent in ("hotels", "places+hotels"):
        problem = date_problem(previous) if previous.get("check_in") else None
        missing = [k for k in REQUIRED_HOTEL_FIELDS if previous[k] is None]
        if intent == "places+hotels" and (problem or missing):
            # Answer the attractions part now and ask for what the hotel search still needs.
            places = places_answer(previous)
            return places + "\n\n" + (problem or ask_for(missing))
        if problem:
            return problem
        if missing:
            return ask_for(missing)
        answer = hotels_answer(previous, message)
        return places_answer(previous) + "\n\n" + answer if intent == "places+hotels" else answer
    if intent == "outlook":
        if previous.get("month"):
            return outlook_answer(previous["month"])
        hint = " (Summer covers June, July and August.)" if "summer" in lowered else ""
        return "Which month would you like the reported incidents outlook for?" + hint
    if intent == "months":
        return months_answer()
    if intent == "places":
        return places_answer(previous)
    return "I can help with Seattle hotels, reported incidents, best months, and attractions. What would you like to explore?"


for key, initial in (("messages", []), ("details", empty_details()), ("intent", None), ("last_hotels", None), ("last_places", None)):
    if key not in st.session_state:
        st.session_state[key] = initial

st.title("🏨 SafeStay Seattle")
st.caption("Trip planning grounded in Seattle open data · Reported incidents are not a measure of individual safety")
with st.sidebar:
    page = st.radio("Navigation", ["Chat", "Map"])
    if st.button("New Conversation"):
        reset_chat()
        st.rerun()

if page == "Chat":
    for item in st.session_state.messages:
        with st.chat_message(item["role"]):
            st.markdown(item["content"])
    if prompt := st.chat_input("Ask about hotels, reported incidents, or attractions in Seattle..."):
        st.session_state.messages.append({"role": "user", "content": prompt})
        with st.chat_message("user"):
            st.markdown(prompt)
        with st.chat_message("assistant"):
            with st.spinner("Understanding your request..."):
                try:
                    answer = respond(prompt)
                except Exception as exc:
                    answer = f"I couldn't process that request: {exc}"
            st.markdown(answer)
        st.session_state.messages.append({"role": "assistant", "content": answer})
else:
    st.subheader("Explore Seattle")
    month = st.selectbox("Travel month", MONTHS, index=6)
    budget = st.number_input("Nightly hotel budget ($)", min_value=1, value=180)
    if st.button("Load hotels and attractions on map"):
        try:
            with st.spinner("Loading mapped locations..."):
                places = load_places(month, budget, None, 2, 2)
            st.session_state.last_places = places
            st.session_state.last_hotels = {"hotels": places.get("hotels"), "warnings": places.get("warnings", [])}
        except Exception as exc:
            st.error(f"Map data unavailable: {exc}")
    hotels = (st.session_state.last_hotels or {}).get("hotels")
    places = st.session_state.last_places or {}
    points = map_frame(("Hotel", hotels), ("Attraction", places.get("top_10_attractions")))
    if not points.empty:
        st.map(points, latitude="lat", longitude="lon", color="color", size=60)
        counts = points["type"].value_counts()
        st.markdown(
            f"<span style='color:{MAP_COLOURS['Hotel']}'>●</span> Hotels ({counts.get('Hotel', 0)}) &nbsp;&nbsp; "
            f"<span style='color:{MAP_COLOURS['Attraction']}'>●</span> Top 10 attractions ({counts.get('Attraction', 0)})",
            unsafe_allow_html=True)
    else:
        st.info("Load results to display real hotel and attraction coordinates. If none appear, the source data may not include coordinates.")
    if places:
        sources = places.get("sources") or {}
        top10_cols = ["rank", "name", "kind", "neighbourhood", "month_avg_incidents",
                      "hotels_in_budget_1km", "cheapest_nearby_hotel", "cheapest_nearby_price", "score"]
        top5_cols = ["neighbourhood", "n_attractions", "month_avg_incidents", "avg_persons", "avg_property",
                     "hotels_in_budget", "median_price", "score"]
        hotel_cols = ["name", "neighbourhood", "cheapest_price_per_night", "cheapest_site", "stay_total",
                      "price_source", "price_age", "retrieved_at"]

        def pick(df, cols):
            return df[[c for c in cols if c in df.columns]] if isinstance(df, pd.DataFrame) else df

        col_a, col_b = st.columns(2)
        with col_a:
            display_table(pick(places.get("top_10_attractions"), top10_cols), "Top 10 attractions", 10)
        with col_b:
            display_table(pick(places.get("top_5_neighbourhoods"), top5_cols), "Top 5 neighbourhoods", 5)
        st.caption("month_avg_incidents = average reported incidents in that month, 2022–2024. "
                   "Reported incidents are not a measure of individual safety.")
        if isinstance(hotels, pd.DataFrame) and "within_budget" in hotels.columns:
            display_table(pick(hotels[hotels["within_budget"]], hotel_cols), f"Hotels within ${budget}/night", 25)
        for label, text in sources.items():
            st.caption(f"Source ({label}): {text}")
    show_warnings((st.session_state.last_hotels or {}).get("warnings"))
    st.caption("Map data © OpenStreetMap contributors. Hotel prices may be cached and are not guaranteed current.")
