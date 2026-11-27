"""Click a reservoir polygon to reuse that area on the other pages."""
import json

import pandas as pd
import numpy as np
import pydeck as pdk
import requests
import streamlit as st

from dashboard_weather import area_weather, available_end
from data_loader import forecast_horizon, select_analysis_area, select_data
from forecasting import DATA

st.title("Area map")
selected, kind, start, end = select_data()
if kind == "NO":
    st.info("Choose EL for the five price areas or VASS for the three water regions.")
    st.stop()
area, number, current = select_analysis_area(selected, kind)
horizon = forecast_horizon()
origin = area.date.max()
st.caption(f"Forecast for {current}: {horizon} weeks after {origin:%d %b %Y}, "
           f"ending {origin + pd.Timedelta(weeks=horizon):%d %b %Y}.")
metric = st.radio("Colour areas by", ["Mean reservoir filling (%)", "Mean temperature (°C)",
                                      "Total precipitation (mm)"], horizontal=True)
regions = {f"NO{i}": i for i in range(1, 6)} if kind == "EL" else {"East": 1, "West": 2, "North": 3}
st.caption("EL shows price areas. VASS uses the three course region groups as approximate water-region boundaries. "
           "The selected months set the averaging period. Click an area to carry it into the analyses.")
features = json.loads((DATA / "reservoir_areas.geojson").read_text())["features"]
values = {}
if metric.startswith("Mean reservoir"):
    means = selected.groupby("area_number").filling_ratio.mean() * 100
    values = {name: means.get(i, np.nan) for name, i in regions.items()}
else:
    st.caption("ERA5 at one representative sampled point per area. Grey means the full period is unavailable.")
    with st.spinner("Loading weather for the selected areas…"):
        for name in regions:
            try:
                if end.normalize() > available_end(end):
                    raise ValueError("Incomplete ERA5 period")
                frame = area_weather(name, start.date(), end.date())
                column = "Temperature" if metric.startswith("Mean temperature") else "Precipitation"
                series = frame[column]
                complete = len(series) == (end.normalize() - start).days + 1 and series.notna().all()
                values[name] = (series.mean() if column == "Temperature" else series.sum()) if complete else np.nan
            except (requests.RequestException, ValueError):
                values[name] = np.nan

finite = [v for v in values.values() if np.isfinite(v)]
low, high = (min(finite), max(finite)) if finite else (0, 1)
polygons = []
for feature in features:
    props = feature["properties"]
    if props["kind"] != kind:
        continue
    region = props["region"]
    value = values[region]
    fraction = (value - low) / max(high - low, 0.001)
    color = [160, 166, 166, 130]
    if np.isfinite(value):
        color = [int(195 - 175*fraction), int(229 - 122*fraction), int(222 - 108*fraction), 178]
    props.update(number=regions[region], fill=color, stroke=[156, 58, 30] if region == current else [37, 65, 70],
                 width=4 if region == current else 1, label=f"{value:.2f}" if np.isfinite(value) else "Unavailable")
    polygons.append(feature)


def pick_area():
    # Streamlit calls this before reconstructing the sidebar on the next run.
    objects = st.session_state.area_map.selection.objects.get("areas", [])
    if objects:
        props = objects[0]["properties"]
        st.session_state[f"chosen_number_{props['kind']}"] = props["number"]
        st.session_state[f"analysis_area_{props['kind']}"] = props["number"]


layer = pdk.Layer("GeoJsonLayer", id="areas", data=polygons, pickable=True,
                  filled=True, stroked=True, get_fill_color="properties.fill",
                  get_line_color="properties.stroke", get_line_width="properties.width", line_width_units="pixels",
                  line_width_scale=1, line_width_min_pixels=1, line_width_max_pixels=4)
deck = pdk.Deck(layers=[layer], initial_view_state=pdk.ViewState(latitude=65.7, longitude=16, zoom=2.95),
                map_provider="carto", map_style="light",
                tooltip={"text": "{region}: {label}"})
st.pydeck_chart(deck, key="area_map", on_select=pick_area, height=540)
st.caption(f"Selected area: {current}. Darker teal indicates a higher value within this map.")
st.dataframe([{"Area": key, metric: value} for key, value in values.items()], hide_index=True)
