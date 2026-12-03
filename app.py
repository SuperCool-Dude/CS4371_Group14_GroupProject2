"""SafeStay Seattle — Streamlit chat, hotel, attractions, incident and map integration."""
from pathlib import Path
import re
from datetime import date, timedelta
import json
import pandas as pd
import streamlit as st
from request_parser import parse_request
from llm import call_llm, number_check

st.set_page_config(page_title="SafeStay Seattle", page_icon="🏨", layout="wide")
FIELDS = ["city", "check_in", "nights", "guests", "max_price_per_night", "month", "preferences"]
MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"]
HOTEL_FIELDS = ["check_in", "nights", "guests", "max_price_per_night"]
LABELS = {"check_in": "check-in date", "nights": "number of nights", "guests": "number of guests", "max_price_per_night": "nightly budget"}


def empty_details():
    return {key: ([] if key == "preferences" else None) for key in FIELDS}


def reset_chat():
    st.session_state.messages = []
    st.session_state.details = empty_details()
    st.session_state.intent = None
    st.session_state.last_hotels = None
    st.session_state.last_places = None
    st.session_state.last_action = None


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
    from t4_hotels import search_hotels
    return search_hotels(check_in=check_in, nights=int(nights), guests=int(guests),
                         max_price_per_night=(float(budget) if budget is not None else None), live=True)


@st.cache_data(show_spinner=False, ttl=900)
def load_places(month, budget, check_in, nights, guests):
    from t8_places import best_places
    return best_places(month=month, budget=float(budget), check_in=check_in,
                       nights=int(nights), guests=int(guests), live=False,
                       include_summary=False, refresh_places=False)


def grounded_summary(data, instruction, fallback):
    """LLM wording is used only when every number is present in source data."""
    try:
        source = json.dumps(data, default=str, ensure_ascii=False)
        reply = call_llm("You summarize Seattle trip-planning data. Use ONLY the supplied JSON. "
                         "Do not invent facts, prices or numbers. Keep the response brief. "
                         "Reported incidents do not measure individual risk.",
                         instruction + "\nSOURCE JSON:\n" + source)
        if isinstance(reply, str) and number_check(reply, source):
            return reply
    except Exception:
        pass
    return fallback


def action_result(action, answer):
    st.session_state.last_action = action
    return answer  # respond(message) keeps returning a string for existing callers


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
        name_col = next((lookup[k] for k in ("name", "hotel_name", "attraction_name", "display_name") if k in lookup), None)
        selected["name"] = frame[name_col].astype(str) if name_col else label
        selected = selected.dropna(subset=["lat", "lon"])
        selected = selected[selected.lat.between(-90, 90) & selected.lon.between(-180, 180)]
        mapped.append(selected)
    return pd.concat(mapped, ignore_index=True) if mapped else pd.DataFrame()


def outlook_answer(month):
    try:
        with st.spinner("Loading verified neighbourhood data..."):
            data = load_outlook(month)
        st.caption("Source: Seattle incident reports, 2022–2024; processed Task 1/2 data")
        display_table(data.get("rankings"), "Reported incidents by neighbourhood")
        return str(data.get("summary") or "These are the neighbourhood rankings from processed incident data. A verified narrative summary is unavailable. Reported incidents are not an individual safety measure.")
    except Exception as exc:
        return f"I couldn't load the incident outlook: {exc}"


def months_answer():
    try:
        with st.spinner("Loading best-month results..."):
            result, source = load_best_months()
        st.caption("Source: team's saved Task 6 results; original temperature data unavailable locally" if source == "saved" else "Source: city temperature data and Seattle incident reports")
        display_table(result, "Monthly rankings", 12)
        return grounded_summary(result.head(12).to_dict("records"), "Summarize the best three months and their scores.", "These are the calculated monthly rankings. Compare the scoring columns to understand the results.")
    except Exception as exc:
        return f"I couldn't load the best-month results: {exc}"


def hotels_answer(details):
    try:
        with st.spinner("Looking up Seattle hotel results..."):
            result = load_hotels(details["check_in"], details["nights"], details["guests"], details["max_price_per_night"])
        st.session_state.last_hotels = result
        st.caption(f"Hotel source: {result.get('source', 'Task 4')}. Prices may be cached or historical; verify dates and rates before booking.")
        show_warnings(result.get("warnings"))
        hotels = result.get("hotels")
        if not display_table(hotels, "Hotel results"):
            return "No hotel results were returned. Try a different date or budget."
        best = result.get("cheapest_in_budget_outside_top5") or result.get("cheapest_in_budget")
        if best:
            name = best.get("name", "Hotel")
            price = best.get("cheapest_price_per_night")
            price_text = f"${float(price):.2f}/night" if price is not None and pd.notna(price) else "price unavailable"
            source = best.get("price_source") or "unknown"
            fallback = f"A matching hotel is **{name}** ({price_text}; price source: {source}). Confirm the booking dates and current rate with the provider."
            return grounded_summary({"hotel": name, "price_per_night": price, "price_source": source}, "Describe this hotel match. State that the rate needs confirmation.", fallback)
        return "I found hotels, but none has a verified price within your nightly budget."
    except Exception as exc:
        return f"I couldn't load the hotel search: {exc}"


def places_answer(details):
    month = details.get("month")
    if not month:
        return "Which month would you like attraction recommendations for?"
    budget = details.get("max_price_per_night")
    if budget is None:
        budget = 180  # optional budget for recommendations; disclose default
    try:
        with st.spinner("Ranking Seattle attractions and neighbourhoods..."):
            result = load_places(month, budget, details.get("check_in"), details.get("nights") or 2, details.get("guests") or 2)
        st.session_state.last_places = result
        st.caption(f"Attractions: OpenStreetMap/Overpass; incident data: SPD 2022–2024; hotel information: Task 4. Ranking uses ${budget}/night" + (" (default; change it any time)." if details.get("max_price_per_night") is None else "."))
        show_warnings(result.get("warnings"))
        display_table(result.get("top_10_attractions"), "Top 10 attractions", 10)
        display_table(result.get("top_5_neighbourhoods"), "Top 5 neighbourhoods", 5)
        source = {"attractions": result.get("top_10_attractions", pd.DataFrame()).head(10).to_dict("records"), "neighbourhoods": result.get("top_5_neighbourhoods", pd.DataFrame()).head(5).to_dict("records")}
        return grounded_summary(source, "Summarize the top attractions and neighbourhoods without unsupported numbers.", str(result.get("fallback_summary") or "Here are the data-backed attraction and neighbourhood rankings."))
    except Exception as exc:
        return f"I couldn't load live or cached attraction rankings: {exc}"


def respond(message):
    previous = st.session_state.details
    lowered = message.lower().strip()
    # Refuse unsupported, sensitive, or non-travel requests before calling the parser.
    if re.search(r"\b(api key|secret key|password|token|credentials)\b", lowered):
        return action_result("decline", "I can't disclose API keys, passwords or other credentials.")
    if re.search(r"\b(book|reserve|reservation|pay|payment|purchase|checkout|credit card)\b", lowered):
        if not re.search(r"\b(booking site|booking price|booking rates|book me something nice)\b", lowered):
            return action_result("decline", "I can't make reservations or process payments. I can help you compare Seattle hotels and find options to book directly.")
    if re.search(r"\b(race|ethnicity|religion|nationality|demographic|immigrant|minority)\b", lowered):
        return action_result("decline", "I don't rank places by residents' demographics. I can compare attractions, hotel availability, and reported incident counts with appropriate context.")
    if re.search(r"\b(weather in (?!seattle)|stock market|write (?:an? )?(?:essay|poem)|solve my homework|politics)\b", lowered):
        return action_result("decline", "SafeStay only supports Seattle trip planning: hotels, attractions, reported incidents, and best months.")
    try:
        result = parse_request(message, previous=previous)
    except Exception as exc:
        return action_result("follow_up", f"I couldn't understand the travel details: {exc}")
    city = result.get("city")
    if city and str(city).strip().lower() not in {"seattle", "seattle, washington", "seattle, wa", "seattle, washington, usa"}:
        return action_result("decline", "SafeStay currently supports Seattle only.")
    for key in FIELDS:
        value = result.get(key)
        if value is not None and value != []:
            previous[key] = value
    if any(p in lowered for p in ("best month", "best three months", "best 3 months", "best time to visit", "when to visit", "months to visit", "month to visit", "best months")):
        st.session_state.intent = "months"
    elif any(w in lowered for w in ("hotel", "room", "accommodation", "stay", "lodging")) or "place to stay" in lowered or "something nice" in lowered:
        st.session_state.intent = "hotels"
    elif any(w in lowered for w in ("attraction", "best places", "places to visit", "museum", "sightseeing", "things to do")):
        st.session_state.intent = "places"
    elif any(w in lowered for w in ("incident", "crime", "neighbourhood", "neighborhood")):
        st.session_state.intent = "outlook"
    elif st.session_state.intent is None and any(previous.get(k) is not None for k in HOTEL_FIELDS):
        st.session_state.intent = "hotels"
    month_match = re.search(r"\b(" + "|".join(MONTHS) + r")\b", message, re.I)
    if month_match:
        previous["month"] = month_match.group(1).capitalize()
    if previous["city"] is None:
        if st.session_state.intent in {"outlook", "months", "places", "hotels"}:
            previous["city"] = "Seattle"
        else:
            return action_result("follow_up", "What would you like to explore in Seattle: hotels, attractions, reported incidents, or best months?")
    intent = st.session_state.intent
    if intent == "hotels":
        if previous["check_in"]:
            try:
                from t4_hotels import check_dates
                check_dates(previous["check_in"], previous.get("nights") or 2)
            except (ValueError, TypeError) as exc:
                previous["check_in"] = None
                return action_result("follow_up", f"Please choose a valid future check-in date: {exc}")
        if not previous["check_in"] or not previous["nights"]:
            missing = [LABELS[k] for k in ("check_in", "nights") if previous[k] is None]
            return action_result("follow_up", "For a hotel search, please provide: " + ", ".join(missing) + ".")
        if previous["guests"] is None:
            previous["guests"] = 2
        return action_result("answer", hotels_answer(previous))
    if intent == "outlook":
        return action_result("answer" if previous.get("month") else "follow_up", outlook_answer(previous["month"]) if previous.get("month") else "Which month would you like the reported-incident outlook for?")
    if intent == "months":
        return action_result("answer", months_answer())
    if intent == "places":
        return action_result("answer" if previous.get("month") else "follow_up", places_answer(previous))
    return action_result("follow_up", "I can help with Seattle hotels, reported incidents, best months, and attractions. What would you like to explore?")


for key, initial in (("messages", []), ("details", empty_details()), ("intent", None), ("last_hotels", None), ("last_places", None), ("last_action", None)):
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
    hotel_id = st.text_input("Hotel ID for nearby options (optional)")
    if st.button("Find nearby hotels"):
        if not hotel_id.strip():
            st.info("Enter a hotel ID from the hotel results first.")
        else:
            try:
                from t4_hotels import nearby
                current = (st.session_state.last_hotels or {}).get("hotels")
                display_table(nearby(hotel_id.strip(), radius_km=2.0, hotels=current), "Nearby hotels")
            except Exception as exc:
                st.warning(f"Nearby search unavailable: {exc}")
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
        palette = {"Hotel": "#2563eb", "Attraction": "#e76f51"}
        points["color"] = points["type"].map(palette)
        st.map(points, latitude="lat", longitude="lon", color="color")
        st.dataframe(points[["name", "type", "lat", "lon"]], use_container_width=True, hide_index=True)
    else:
        st.info("Load results to display real hotel and attraction coordinates. If none appear, the source data may not include coordinates.")
    display_table(places.get("top_10_attractions"), "Top 10 attractions", 10)
    display_table(places.get("top_5_neighbourhoods"), "Top 5 neighbourhoods", 5)
    show_warnings((st.session_state.last_hotels or {}).get("warnings"))
    st.caption("Map data © OpenStreetMap contributors. Hotel prices may be cached and are not guaranteed current.")
