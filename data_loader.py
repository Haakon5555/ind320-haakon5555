"""NVE data, shared period controls and MongoDB queries for the app."""

import os
import pandas as pd
import requests
import streamlit as st
from pymongo import MongoClient
from streamlit.errors import StreamlitSecretNotFoundError

NVE_URL = "https://biapi.nve.no/magasinstatistikk/api/Magasinstatistikk/HentOffentligData"

# Reuse one download across both pages for one hour.
@st.cache_data(ttl=3600)
def load_data():
    response = requests.get(NVE_URL, timeout=30)
    response.raise_for_status()
    data = pd.DataFrame(response.json())

    # Same English column names as in the notebook.
    column_names = {
        "dato_Id": "date",
        "omrType": "area_type",
        "omrnr": "area_number",
        "iso_aar": "iso_year",
        "iso_uke": "iso_week",
        "fyllingsgrad": "filling_ratio",
        "kapasitet_TWh": "capacity_twh",
        "fylling_TWh": "stored_energy_twh",
        "neste_Publiseringsdato": "next_publication_date",
        "fyllingsgrad_forrige_uke": "previous_week_filling_ratio",
        "endring_fyllingsgrad": "change_in_filling_ratio",
    }
    missing = set(column_names) - set(data.columns)
    if missing:
        raise ValueError(f"NVE response is missing columns {sorted(missing)}")
    data = data.rename(columns=column_names)

    # Keep the reported ISO year/week. A calendar year can differ from an ISO year.
    data["date"] = pd.to_datetime(data["date"])
    if data.empty or data["date"].isna().any():
        raise ValueError("NVE returned no usable measurement dates.")
    if data.duplicated(["date", "area_type", "area_number"]).any():
        raise ValueError("NVE returned duplicate dates for an area.")
    return data.sort_values(["date", "area_type", "area_number"]).reset_index(drop=True)


def _save_control(widget_key, saved_key):
    """Copy a changed widget value before a rerun or page transition."""
    st.session_state[saved_key] = st.session_state[widget_key]


def select_data():
    """Download once, then use the same area and period choices on both pages."""
    try:
        reservoirs = load_data()
    except (requests.RequestException, ValueError) as error:
        st.error(f"Could not load the NVE data. {error}")
        st.stop()

    # Store choices separately from widget keys so they survive page changes.
    area_types = sorted(reservoirs["area_type"].unique())
    chosen_type = st.session_state.get("chosen_area_type", "NO")
    if chosen_type not in area_types:
        chosen_type = area_types[0]
    if st.session_state.get("area_type_control") != chosen_type:
        st.session_state["area_type_control"] = chosen_type
    with st.sidebar:
        area_type = st.radio(
            "Area type", area_types, key="area_type_control",
            on_change=_save_control, args=("area_type_control", "chosen_area_type"),
            help="EL is electricity price areas, NO is Norway, VASS is water regions.",
        )
        months = reservoirs["date"].dt.strftime("%Y-%m").drop_duplicates().tolist()
        saved_months = st.session_state.get("chosen_months", (months[max(0, len(months) - 12)], months[-1]))
        # A refreshed API response can change the available dates.
        if any(month not in months for month in saved_months):
            saved_months = (months[0], months[-1])
        start_month, end_month = st.select_slider(
            "Months", options=months, value=saved_months, key="period_control",
            on_change=_save_control, args=("period_control", "chosen_months"),
            help="Both end months are included. NVE supplies the full history, then the app selects this period.",
        )
        st.caption(
            "NVE provides the full history without date parameters. "
            "The selected period is filtered after download."
        )
    st.session_state["chosen_area_type"] = area_type
    st.session_state["chosen_months"] = (start_month, end_month)
    start_date = pd.Period(start_month, freq="M").start_time
    end_date = pd.Period(end_month, freq="M").end_time
    selected = reservoirs.loc[
        reservoirs["area_type"].eq(area_type)
        & reservoirs["date"].between(start_date, end_date)
    ].copy()
    if selected.empty:
        st.info("There are no measurements for this area type and period.")
        st.stop()
    st.caption(
        f"{area_type}, {start_month} to {end_month}. "
        f"Latest available measurement {reservoirs['date'].max():%d %B %Y}."
    )
    if area_type == "VASS":
        st.caption(
            "The current area list includes VASS 4, but the measurement API "
            "currently returns only VASS 1, 2 and 3."
        )
    return selected, area_type, start_date, end_date


@st.cache_resource
def transfer_collection():
    """Keep one MongoDB connection pool. Credentials never appear in page output."""
    uri = os.environ.get("MONGODB_URI")
    if not uri:
        try:
            uri = st.secrets["MONGODB_URI"]
        except (KeyError, StreamlitSecretNotFoundError):
            raise ValueError("MongoDB connection is not configured.") from None
    client = MongoClient(uri, tz_aware=True, serverSelectionTimeoutMS=15000)
    return client["ind320"]["physical_flow_months"]


@st.cache_data(ttl=600)
def transfer_choices():
    """Return the connection/year combinations actually stored in MongoDB."""
    rows = transfer_collection().aggregate([
        {"$group": {"_id": {"connection": "$connection", "year": "$year"}}}
    ])
    return sorted((row["_id"]["connection"], row["_id"]["year"]) for row in rows)


@st.cache_data(ttl=600)
def transfer_totals(connection, year):
    """Sum interval energy in MongoDB before sending the annual totals to the app."""
    rows = transfer_collection().aggregate([
        {"$match": {"connection": connection, "year": int(year)}},
        {"$unwind": "$values"},
        {"$group": {"_id": "$values.direction", "energy_mwh": {"$sum": "$values.energy_mwh"}}},
    ])
    return {row["_id"]: row["energy_mwh"] / 1_000_000 for row in rows}


@st.cache_data(ttl=600)
def transfer_months(connection, year, months):
    """Query only the selected months and the fields needed by the line plot."""
    rows = transfer_collection().aggregate([
        {"$match": {"connection": connection, "year": int(year), "month": {"$in": list(months)}}},
        {"$unwind": "$values"},
        {"$project": {"_id": 0, "start_utc": "$values.start_utc",
                      "direction": "$values.direction", "power_mw": "$values.power_mw"}},
        {"$sort": {"start_utc": 1}},
    ])
    data = pd.DataFrame(list(rows))
    if not data.empty:
        data["start_utc"] = pd.to_datetime(data["start_utc"], utc=True)
    return data


def _save_analysis_area(area_type, widget_key):
    st.session_state[f"chosen_number_{area_type}"] = st.session_state[widget_key]


def select_analysis_area(selected, area_type):
    """Share one area number between the reservoir and weather analysis pages."""
    numbers = sorted(int(number) for number in selected["area_number"].unique())
    default_number = 3 if area_type == "EL" else numbers[0]
    saved_number = st.session_state.get(f"chosen_number_{area_type}", default_number)
    number = saved_number if saved_number in numbers else numbers[0]
    widget_key = f"analysis_area_{area_type}"
    number = st.sidebar.selectbox(
        "Area", numbers, index=numbers.index(number),
        format_func=lambda value: f"NO{value}" if area_type == "EL" else f"{area_type} {value}",
        key=widget_key,
        on_change=_save_analysis_area, args=(area_type, widget_key),
    )
    st.session_state[f"chosen_number_{area_type}"] = number
    if area_type == "EL":
        region = f"NO{number}"
    elif area_type == "VASS":
        # The course uses the three historical reporting groups.
        region = {1: "East", 2: "West", 3: "North"}.get(number)
    else:
        region = None
    return selected.loc[selected["area_number"].eq(number)].copy(), number, region


@st.cache_data(max_entries=18)
def archived_transfers(connection, year):
    """Read the same checked part 2 API records if MongoDB is unavailable."""
    from pathlib import Path
    from entsoe_loader import parse_physical_flows

    norway, other = connection.split(" / ")
    start = pd.Timestamp(f"{year}-01-01", tz="UTC")
    end = pd.Timestamp(f"{year + 1}-01-01", tz="UTC")
    folder = Path(__file__).parent / "data" / "entsoe"
    frames = []
    for direction, source, target in [("Export", norway, other), ("Import", other, norway)]:
        path = folder / f"api_{source.lower()}_{target.lower()}_{year}.xml"
        frame = parse_physical_flows(path.read_bytes(), source, target, start, end)
        frames.append(frame.assign(direction=direction))
    return pd.concat(frames, ignore_index=True)


def forecast_horizon():
    """Keep the same horizon when moving between the map and the forecast."""
    horizon = st.sidebar.slider("Forecast horizon (weeks)", 1, 26,
                                st.session_state.get("chosen_horizon", 12), key="horizon_control",
                                on_change=_save_control, args=("horizon_control", "chosen_horizon"))
    st.session_state["chosen_horizon"] = horizon
    return horizon
