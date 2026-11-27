"""STL and spectrogram of the same selected weekly reservoir filling series."""
import plotly.express as px
import pandas as pd
import streamlit as st

from data_loader import select_data, select_analysis_area
from data_quality import reservoir_stl, reservoir_spectrogram

st.set_page_config(page_title="IND320 - Reservoir analysis", layout="wide")
st.title("Reservoir seasonality")
st.session_state.setdefault("chosen_area_type", "EL")
st.session_state.setdefault("chosen_months", ("2015-01", "2024-12"))
if st.button("Use NO3, 2015–2024"):
    st.session_state["chosen_area_type"] = "EL"
    st.session_state["area_type_control"] = "EL"
    st.session_state["chosen_number_EL"] = 3
    st.session_state.pop("analysis_area_EL", None)
    st.session_state["chosen_months"] = ("2015-01", "2024-12")
    st.session_state.pop("period_control", None)
selected, area_type, start, end = select_data()
area, number, region = select_analysis_area(selected, area_type)
label = region or f"{area_type} {number}"
filling = area.set_index("date")["filling_ratio"] * 100
st.caption(f"{label}: {len(filling)} weekly measurements. Both tabs use the same series.")
if len(filling) < 104:
    st.info("Select at least two years in the sidebar. A longer period makes annual seasonality easier to assess.")
    st.stop()

stl_tab, spectrum_tab = st.tabs(["STL", "Spectrogram"])
with stl_tab:
    a, b, c = st.columns(3)
    seasonal = a.number_input("Seasonal smoother", min_value=7, max_value=53, value=7, step=2)
    trend = b.number_input("Trend smoother (weeks)", min_value=53, max_value=521, value=105, step=2)
    robust = c.checkbox("Robust fitting", value=True)
    try:
        components = reservoir_stl(filling, int(seasonal), int(trend), robust, values_only=True)
        long = components.rename_axis("Date").reset_index().melt("Date", var_name="Component")
        fig = px.line(long, x="Date", y="value", facet_row="Component",
                      labels={"value": "Filling / component (pp)"}, height=680)
        fig.update_yaxes(matches=None)
        st.plotly_chart(fig)
        st.caption(
            "Observed filling = trend + seasonal component + residual. The annual period is approximated by 52 weeks. "
            "Robust fitting downweights large residuals. Components near the ends of the series are less stable."
        )
        with st.expander("Decomposition values"):
            st.dataframe(components, width="stretch")
    except ValueError as error:
        st.error(str(error))
with spectrum_tab:
    a, b = st.columns(2)
    window = a.number_input("Window length (weeks)", min_value=8, max_value=len(filling), value=min(104, len(filling)), step=1)
    overlap = b.number_input("Window overlap (weeks)", min_value=0, max_value=int(window)-1, value=min(78, int(window)-1), step=1)
    try:
        dates, freq, magnitude = reservoir_spectrogram(filling, int(window), int(overlap), values_only=True)
        keep = freq <= 4
        fig = px.imshow(magnitude[keep], x=dates, y=freq[keep], aspect="auto", origin="lower",
                        labels={"x": "Window centre", "y": "Cycles/year", "color": "Magnitude (pp)"})
        fig.add_hline(y=1, line_dash="dash", line_color="white")
        st.plotly_chart(px.line(filling.rename("Filling (%)")))
        st.plotly_chart(fig)
        st.caption(
            f"Frequency resolution: {freq[1] - freq[0]:.3f} cycles/year. "
            "The dashed line marks annual variation. Colour is STFT magnitude in percentage points. "
            "Only complete windows are used, so the spectrogram does not cover the series endpoints."
        )
    except ValueError as error:
        st.error(str(error))
