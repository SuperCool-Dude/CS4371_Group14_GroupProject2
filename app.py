"""SafeStay Streamlit app: conversation state and integration-ready UI."""
import streamlit as st
from pathlib import Path
from request_parser import parse_request

st.set_page_config(page_title="SafeStay Seattle", page_icon="🏨", layout="wide")

FIELDS = ["city", "check_in", "nights", "guests", "max_price_per_night", "month", "preferences"]
MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"]
HOTEL_FIELDS = ["check_in", "nights", "guests", "max_price_per_night"]
LABELS = {"check_in": "check-in date", "nights": "number of nights", "guests": "number of guests", "max_price_per_night": "nightly budget"}



@st.cache_data(show_spinner=False)
def load_outlook(month):
    from t2_outlook import get_outlook
    return get_outlook(month, include_summary=True)


@st.cache_data(show_spinner=False)
def load_best_months():
    from t6_best_months import best_months
    return best_months()


def outlook_answer(month):
    try:
        with st.spinner("Loading verified neighbourhood data..."):
            data = load_outlook(month)
        st.caption("Source: Seattle incident reports, 2022–2024; processed Task 1/2 data")
        ranked = data.get("rankings")
        if ranked is not None and not ranked.empty:
            st.dataframe(ranked, use_container_width=True, hide_index=True)
        summary = data.get("summary")
        if summary:
            return str(summary)
        return "Here are the neighbourhood rankings from the processed incident data. A verified narrative summary is unavailable."
    except Exception as exc:
        return ("I can't load the verified incident outlook yet. "
                "Please check that Task 1's neighbourhood_month.parquet exists and the Task 2 dependencies are installed. "
                f"Details: {exc}")


def months_answer():
    try:
        with st.spinner("Calculating best months from real data..."):
            result = load_best_months()
        st.caption("Source: city_temperature.csv (2020–2024) and Seattle incident reports (2022–2024)")
        if result is None or result.empty:
            return "The best-month calculation returned no rows."
        st.dataframe(result, use_container_width=True, hide_index=True)
        return "These are the calculated monthly results. See the scoring columns to compare months; no rankings have been invented."
    except Exception as exc:
        return ("I can't calculate the best months yet. Check that city_temperature.csv "
                "and Task 1's processed incident data are available. "
                f"Details: {exc}")

def empty_details():
    return {key: ([] if key == "preferences" else None) for key in FIELDS}


def reset_chat():
    st.session_state.messages = []
    st.session_state.details = empty_details()
    st.session_state.intent = None


def respond(message):
    """Handle one message while preserving previously supplied travel fields and intent."""
    previous = st.session_state.details
    result = parse_request(message, previous=previous)
    city = result.get("city")
    if city and city.strip().lower() not in {"seattle", "seattle, washington", "seattle, wa", "seattle, washington, usa"}:
        return "Sorry, SafeStay currently supports Seattle only."

    # The LLM may return null for fields that were only mentioned earlier.
    for key in FIELDS:
        value = result.get(key)
        if value is not None and value != []:
            previous[key] = value

    # A follow-up such as 'December 15 for 2 guests' must retain hotel intent.
    lowered = message.lower()
    if any(word in lowered for word in ("hotel", "stay", "room", "accommodation", "booking")):
        st.session_state.intent = "hotels"
    elif any(word in lowered for word in ("incident", "crime", "neighbourhood", "neighborhood")) and not st.session_state.intent:
        st.session_state.intent = "outlook"
    elif any(word in lowered for word in ("best month", "when to visit")) and not st.session_state.intent:
        st.session_state.intent = "months"
    elif any(word in lowered for word in ("attraction", "places to visit", "museum")) and not st.session_state.intent:
        st.session_state.intent = "places"
    elif not st.session_state.intent and any(previous.get(k) is not None for k in HOTEL_FIELDS):
        st.session_state.intent = "hotels"

    if previous["city"] is None:
        # Seattle is the only supported city; general questions need not repeat it.
        if st.session_state.intent in {"outlook", "months", "places"}:
            previous["city"] = "Seattle"
        else:
            return "Which city are you visiting? SafeStay currently supports Seattle."

    if st.session_state.intent == "hotels":
        missing = [LABELS[key] for key in HOTEL_FIELDS if previous[key] is None]
        if missing:
            return "For a hotel search, please provide: " + ", ".join(missing) + "."
        return (f"I have your hotel search: Seattle, check-in {previous['check_in']}, "
                f"{previous['nights']} night(s), {previous['guests']} guest(s), "
                f"up to ${previous['max_price_per_night']} per night. "
                "The hotel pricing module is not connected yet, so I can't show verified hotels or prices.")
    if st.session_state.intent == "outlook":
        if previous.get("month") is None:
            return "Which month would you like the reported-incident outlook for?"
        return outlook_answer(previous["month"])
    if st.session_state.intent == "months":
        return months_answer()
    if st.session_state.intent == "places":
        return "Your attractions request is understood. Task 8 data integration is still pending."
    return "I can help with Seattle hotels, monthly reported incidents, best months, and attractions. What would you like to explore?"


if "messages" not in st.session_state:
    st.session_state.messages = []
if "details" not in st.session_state:
    st.session_state.details = empty_details()
if "intent" not in st.session_state:
    st.session_state.intent = None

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
    if prompt := st.chat_input("Ask about hotels, reported incidents, or places in Seattle..."):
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
    budget = st.number_input("Nightly hotel budget ($)", min_value=0, value=180)
    st.info("The map will show real hotels and attractions once the Task 4 and Task 8 modules are available. No hotel locations or prices are fabricated.")
    st.caption("Map data © OpenStreetMap contributors (when map data is displayed)")
