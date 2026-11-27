"""Small shared weather and currency queries for the map, correlation and forecast."""
import pandas as pd
import streamlit as st

from forecasting import daily_weather, exchange_rates

# Cache the aggregated daily series. An area request uses one representative
# point from part 3. Weather quality keeps its original 1000-location method.
area_weather = st.cache_data(ttl=86400, max_entries=80)(daily_weather)
currencies = st.cache_data(ttl=3600, max_entries=24)(exchange_rates)


def available_end(end):
    """ERA5 is delayed. Keep requests within the conservatively available period."""
    return min(pd.Timestamp(end).normalize(),
               pd.Timestamp.now(tz="Europe/Oslo").tz_localize(None).normalize() - pd.Timedelta(days=7))
