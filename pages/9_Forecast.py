"""Fit a River model at a chosen historical origin and animate its forecast."""
import pandas as pd
import plotly.express as px
import requests
import streamlit as st

from dashboard_weather import area_weather, available_end, currencies
from data_loader import forecast_horizon, select_analysis_area, select_data
from forecasting import CURRENCY, WEATHER, predict_filling, weekly_weather

st.title("Reservoir filling forecast")
selected, kind, start, end = select_data()
area, _, region = select_analysis_area(selected, kind)
series = (area.set_index("date").filling_ratio * 100).rename("Filling")
st.caption("The map and forecast use the same area and months. The last measured week in the selection "
           "is the forecast origin. The history control sets how many of those weeks to train on.")
if len(series) < 20:
    st.info("Select at least 20 weeks of reservoir measurements.")
    st.stop()
history = st.number_input("Training history (weeks)", 20, len(series), min(208, len(series)))
horizon = forecast_horizon()
lags = st.slider("Number of lagged changes", 1, 6, 2)
rate = st.selectbox("Learning rate", [0.01, 0.025, 0.05], index=1)
options = WEATHER + CURRENCY if region else CURRENCY
sources = st.multiselect("External variables", options, default=options)
weekly = series.tail(history).to_frame()
first = (weekly.index[0] - pd.Timedelta(days=6)).date()
last = weekly.index[-1].date()
try:
    with st.spinner("Preparing weekly sources and training River…"):
        if set(sources).intersection(WEATHER):
            if available_end(last).date() < last:
                raise ValueError("ERA5 is delayed. Choose an earlier ending month or deselect weather.")
            weather = weekly_weather(area_weather(region, first, last))
            weekly = weekly.join(weather)
        if set(sources).intersection(CURRENCY):
            fx = currencies(first, last)
            weekly = weekly.join(fx.resample("W-SUN").last())
        forecast = predict_filling(weekly, history, horizon, lags, rate, sources)
except (ValueError, requests.RequestException) as error:
    st.info(f"Forecast unavailable. {error}")
    st.stop()

# Each frame reveals one more step while the observed tail and axis ranges stay fixed.
observed = series.tail(26)
rows = []
for step in range(1, horizon + 1):
    future = pd.concat([observed.tail(1), forecast.iloc[:step]])
    for label, path in [("Observed", observed), ("Forecast", future)]:
        rows.extend((step, date, level, label) for date, level in path.items())
chart = pd.DataFrame(rows, columns=["Step", "Date", "Filling (%)", "Series"])
fig = px.line(chart, x="Date", y="Filling (%)", color="Series", animation_frame="Step",
              markers=True, range_x=[observed.index[0], forecast.index[-1]], range_y=[0, 100])
st.plotly_chart(fig)
st.caption("Future weather and exchange rates are held at their last observed weekly values. "
           "Each predicted filling level is fed back for the next step.")
st.dataframe(forecast.to_frame("Forecast (%)"), width="stretch")
if set(sources).intersection(CURRENCY):
    with st.expander("Weekly exchange rates used in training (NOK per unit)"):
        st.line_chart(weekly[[name for name in sources if name in CURRENCY]])
