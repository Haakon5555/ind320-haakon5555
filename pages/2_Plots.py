"""Inspect NVE measurements and their original date and area labels."""
import plotly.express as px
import streamlit as st

from data_loader import select_data

st.title("Reservoir plots")
selected, kind, start, end = select_data()
measures = {"filling_ratio": ("Filling (%)", 100), "capacity_twh": ("Capacity (TWh)", 1),
            "stored_energy_twh": ("Stored energy (TWh)", 1),
            "previous_week_filling_ratio": ("Previous filling (%)", 100),
            "change_in_filling_ratio": ("Weekly change (pp)", 100)}
choice = st.selectbox("Column", ["All columns together", *selected.columns],
                      index=list(selected.columns).index("filling_ratio") + 1)
columns = list(measures) if choice == "All columns together" else [choice]
for name in columns:
    if name in measures:
        # Separate axes preserve each measurement's unit.
        label, scale = measures[name]
        data = selected.assign(Area=kind + " " + selected.area_number.astype(str))
        data[label] = data[name] * scale
        st.plotly_chart(px.line(data, x="date", y=label, color="Area",
                                labels={"date": "Measurement date"}))
if choice == "All columns together" or choice not in measures:
    names = [n for n in selected if n not in measures] if choice == "All columns together" else list(dict.fromkeys(["date", "area_number", choice]))
    st.dataframe(selected[names].replace("0001-01-01T00:00:00", "Not reported"), hide_index=True)
