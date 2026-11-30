# IND320 · Norwegian reservoirs

A Streamlit dashboard for weekly NVE reservoir filling, regional weather, electricity transfers and forecasts. The four project notebooks are in `notebooks/`. Recordings for all four parts are in the [video folder](video/).

Run the app from this directory in the project’s Python environment:

```sh
streamlit run app.py
```

The app uses the packages in `requirements.txt`. The notebooks also use the local analysis dependencies in `requirements-local.txt` and Jupyter. Open `notebooks/prosjekt_del_4.ipynb` for the data preparation, validation and forecast results.

NVE, Norges Bank and Open-Meteo are public APIs. Transfers reads the existing MongoDB collection when a connection is available through `MONGODB_URI` in the environment or Streamlit secrets. It can also display the checked ENTSO-E XML saved in `data/entsoe/`. The worked hourly weather example uses the archived 1000-point sample for NO3 in 2024.
