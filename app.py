"""Shared navigation and initial selection for the IND320 dashboard."""
import streamlit as st

st.set_page_config(page_title="IND320 | Norwegian reservoirs", layout="wide")
st.session_state.setdefault("chosen_area_type", "EL")
st.session_state.setdefault("chosen_months", ("2021-01", "2024-12"))


def overview():
    st.title("Norwegian reservoirs")
    st.write("Where are reservoirs filling up, and how much water might they hold in twelve weeks?")
    st.page_link("pages/7_Area_map.py", label="Explore the area map")
    st.page_link("pages/9_Forecast.py", label="Forecast reservoir filling")
    st.write("The sidebar keeps the area and months as you move between pages. "
             "NO3 has a complete hourly weather sample for 2024.")


pages = {
    "": [st.Page(overview, title="Overview", default=True)],
    "Explore": [st.Page("pages/7_Area_map.py", title="Area map"),
                st.Page("pages/1_Data.py", title="Reservoir data"),
                st.Page("pages/2_Plots.py", title="Reservoir plots"),
                st.Page("pages/3_Transfers.py", title="Transfers")],
    "Analyse": [st.Page("pages/5_Reservoir_analysis.py", title="Reservoir seasonality"),
                st.Page("pages/6_Weather_quality.py", title="Weather quality"),
                st.Page("pages/8_Correlation.py", title="Weather correlation")],
    "Forecast": [st.Page("pages/9_Forecast.py", title="Reservoir forecast")],
    "Project": [st.Page("pages/4_About.py", title="About")],
}
st.navigation(pages).run()
