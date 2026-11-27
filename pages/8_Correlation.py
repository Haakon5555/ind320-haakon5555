"""Sliding weather correlations on the shared Norwegian reporting week."""
import pandas as pd
import plotly.express as px
import requests
import streamlit as st

from dashboard_weather import area_weather, available_end
from data_loader import load_data, select_analysis_area, select_data
from forecasting import WEATHER, rolling_correlation, weekly_weather

st.title("Weather and weekly filling changes")
selected, kind, start, end = select_data()
area, number, region = select_analysis_area(selected, kind)
if region is None:
    st.info("Select a price area or water region with a weather sample.")
    st.stop()
name = st.selectbox("Weather property", WEATHER)
lag = st.slider("Weather lead (weeks)", 0, 12, 0)
window = st.slider("Correlation window (weeks)", 4, 52, 8)
st.caption("A lead of two compares this week’s filling change with weather two weeks earlier. "
           "Weather represents one ERA5 grid location near the area's centre.")
try:
    stop = available_end(end)
    if stop <= start:
        raise ValueError("ERA5 is unavailable for this period.")
    # Include enough earlier weeks to evaluate the first visible window.
    earlier = start - pd.Timedelta(weeks=window + lag + 1)
    daily = area_weather(region, earlier.date(), stop.date())
    weekly = weekly_weather(daily)
    all_rows = load_data()
    mask = all_rows.area_type.eq(kind) & all_rows.area_number.eq(number) & all_rows.date.between(earlier, stop)
    filling = all_rows.loc[mask].set_index("date").filling_ratio * 100
    corr = rolling_correlation(filling, weekly[name], lag, window).loc[start:stop].rename("Pearson r")
    if corr.empty:
        raise ValueError("Select more months to fill the lag and correlation window.")
    fig = px.line(corr, labels={"value":"Pearson correlation", "index":"Week ending"})
    fig.update_yaxes(range=[-1.05, 1.05])
    fig.add_hline(y=0, line_dash="dot")
    st.plotly_chart(fig)
    st.caption(f"{len(corr)} windows. Median {corr.median():.2f}, range {corr.min():.2f} to {corr.max():.2f}.")
except (ValueError, requests.RequestException) as error:
    st.info(f"Correlation unavailable. {error}")
