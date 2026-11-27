"""Physical flows queried directly from the curated MongoDB collection."""

import calendar
import plotly.express as px
import pandas as pd
import streamlit as st
from pymongo.errors import PyMongoError

from data_loader import archived_transfers, transfer_choices, transfer_totals, transfer_months
from entsoe_loader import CONNECTIONS

st.set_page_config(page_title="IND320 - Transfers", layout="wide")
st.title("Cross-border electricity transfers")
st.caption("Import and export are seen from Norway. Dates and months use UTC.")

@st.cache_data(ttl=60, show_spinner="Connecting to the transfer database…")
def available_connections():
    # A short-lived fallback avoids retrying an unavailable server on each widget change.
    try:
        return transfer_choices(), False
    except (PyMongoError, ValueError):
        return [(f"{area} / {other}", year) for area, other in CONNECTIONS for year in (2024, 2025)], True


try:
    choices, from_archive = available_connections()
    if from_archive:
        st.warning("MongoDB is unavailable. Showing the original ENTSO-E API records saved in part 2.")
    if not choices:
        st.info("No transfer data has been uploaded to MongoDB yet.")
        st.stop()
    connections = sorted({connection for connection, year in choices})
    left, right = st.columns(2)
    with left:
        connection = st.radio(
            "Connection", connections,
            index=connections.index("NO2 / NL") if "NO2 / NL" in connections else 0,
            horizontal=True,
        )
        years = sorted({year for name, year in choices if name == connection})
        year = st.selectbox("Year", years, index=len(years) - 1)
        if from_archive:
            archive = archived_transfers(connection, year)
            # An hour at 1 MW transfers 1 MWh. Convert annual totals to TWh.
            totals = archive.groupby("direction").power_mw.sum().div(1_000_000)
        else:
            totals = transfer_totals(connection, year)
        amounts = [totals.get(direction, 0.0) for direction in ("Import", "Export")]
        if sum(amounts) > 0:
            fig = px.pie(names=["Import", "Export"], values=amounts, hole=0.35,
                         title=f"{connection}, {year}", labels={"values": "TWh"})
            st.plotly_chart(fig)
        else:
            st.info("No energy was transferred for this connection and year.")
        st.caption("Annual energy is the sum of power multiplied by interval duration.")
    with right:
        months = st.pills(
            "Months", list(range(1, 13)), selection_mode="multi", default=[1],
            format_func=lambda month: calendar.month_abbr[month],
            wrap=True,
        )
        if not months:
            st.info("Select at least one month.")
        else:
            if from_archive:
                data = archive.loc[archive.start_utc.dt.month.isin(months)]
            else:
                data = transfer_months(connection, year, tuple(sorted(months)))
            if data.empty:
                st.info("No measurements for the selected months.")
            else:
                # Empty hours remain gaps, so non-adjacent selected months are not joined.
                grid = pd.date_range(
                    data["start_utc"].min(), data["start_utc"].max(), freq="h"
                )
                frame = data.pivot(index="start_utc", columns="direction", values="power_mw")
                frame = frame.reindex(grid).rename_axis("UTC")
                st.plotly_chart(px.line(frame, labels={"value": "Physical flow (MW)"}))
                st.caption(f"{len(data):,} hourly observations across both directions.")
except (PyMongoError, ValueError, OSError):
    # Raw connection exceptions can contain hostnames or connection information.
    st.error("Transfer data could not be read. Check database access or the saved XML for the selected year.")
    st.stop()

with st.expander("Data source and preparation"):
    st.markdown(
        "Source is [ENTSO-E Transparency Platform]"
        "(https://transparency.entsoe.eu/transmission/physicalFlows), "
        "Cross-Border Physical Flows, TR12.1.G. The complete calendar years 2024 "
        "and 2025 are represented as hourly mean MW in UTC. "
        "Nine international connections are included."
    )
    st.write("The data are downloaded from the ENTSO-E REST API.")
    st.write(
        "The notebook checks coverage, duplicates and missing values, writes the "
        "data to Cassandra through Spark, reads it back and calculates interval energy. "
        "These prepared records are stored in MongoDB and queried directly by this page. "
        "Query results are cached for ten minutes. Physical flows describe electricity "
        "crossing a border, not electricity production."
    )
