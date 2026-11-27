"""Weekly data and recursive River forecasts for the reservoir dashboard."""
from io import BytesIO
import json
from pathlib import Path

import numpy as np
import pandas as pd
import requests
from river import linear_model, optim

DATA = Path(__file__).resolve().parent / "data"
WEATHER = ["Temperature", "Precipitation"]
CURRENCY = ["EUR", "USD"]


def exchange_rates(start, end):
    """Daily mid rates, in NOK per unit, on published business dates."""
    url = "https://data.norges-bank.no/api/data/EXR/B.EUR+USD.NOK.SP"
    response = requests.get(url, params={"format": "csv", "locale": "en",
                            "startPeriod": str(start)[:10], "endPeriod": str(end)[:10]}, timeout=30)
    response.raise_for_status()
    rows = pd.read_csv(BytesIO(response.content), sep=";")
    if rows.empty or not {"BASE_CUR", "TIME_PERIOD", "OBS_VALUE"}.issubset(rows):
        raise ValueError("No exchange rates are available for this period.")
    rows["TIME_PERIOD"] = pd.to_datetime(rows["TIME_PERIOD"])
    rates = rows.pivot(index="TIME_PERIOD", columns="BASE_CUR", values="OBS_VALUE")
    if not set(CURRENCY).issubset(rates) or rates[CURRENCY].isna().any().any():
        raise ValueError("Both daily exchange rates are required.")
    return rates[CURRENCY].sort_index().rename_axis("Date")


def daily_weather(region, start, end):
    """Use the sampled point nearest the median location for a small ERA5 request."""
    points = np.array(json.loads((DATA / "weather_locations.json").read_text())[region])
    # Scale longitude distances by latitude when locating the central sample.
    centre = np.median(points, axis=0)
    distance = (points - centre) * [np.cos(np.radians(centre[1])), 1]
    lon, lat = points[np.argmin((distance ** 2).sum(axis=1))]
    params = {"latitude": lat, "longitude": lon, "start_date": str(start)[:10],
              "end_date": str(end)[:10], "models": "era5", "timezone": "Europe/Oslo",
              "daily": "temperature_2m_mean,precipitation_sum"}
    response = requests.get("https://archive-api.open-meteo.com/v1/archive", params=params, timeout=40)
    response.raise_for_status()
    daily = pd.DataFrame(response.json()["daily"]).set_index("time")
    daily.index = pd.to_datetime(daily.index)
    daily = daily.rename(columns={"temperature_2m_mean": "Temperature", "precipitation_sum": "Precipitation"})
    if not set(WEATHER).issubset(daily) or daily.index.has_duplicates:
        raise ValueError("The weather response is missing daily observations.")
    return daily[WEATHER].astype(float).rename_axis("Date")


def weekly_weather(daily):
    """Keep only seven-day means and totals for complete Monday to Sunday weeks."""
    bins = daily.resample("W-SUN")
    weekly = bins.agg({"Temperature": "mean", "Precipitation": "sum"})
    return weekly.where(bins.count().eq(7))


def rolling_correlation(filling, weather, lag, window):
    """Positive lag pairs this week's filling change with earlier weather."""
    paired = pd.concat([filling.diff().rename("Filling change"), weather.rename("Weather")], axis=1)
    paired = paired.asfreq("W-SUN")
    return paired["Filling change"].rolling(window).corr(paired["Weather"].shift(lag)).dropna()


def predict_filling(weekly, history, horizon, lags=2, rate=0.025, sources=()):
    """Learn weekly changes in percentage points, then feed predicted levels back."""
    if history < lags + 12 or not 1 <= horizon <= 52 or lags < 1 or not 0 < rate < 1:
        raise ValueError("Choose a longer history or a supported model setting.")
    train = weekly.loc[:, ["Filling", *sources]].tail(history).astype(float)
    if len(train) < history or not train.index.equals(pd.date_range(train.index[0], periods=len(train), freq="W-SUN")):
        raise ValueError("The selected training period needs consecutive weekly measurements.")
    if not np.isfinite(train.to_numpy()).all():
        raise ValueError("A selected source has missing weeks. Shorten the period or deselect it.")
    model = linear_model.LinearRegression(optimizer=optim.SGD(rate), intercept_lr=rate)
    levels = train["Filling"].tolist()
    # Fixed feature scales keep the online updates stable without using future rows.
    scales = {"Temperature": 15., "Precipitation": 30., "EUR": 10., "USD": 10.}

    def features(date, past, external):
        phase = 2 * np.pi * date.dayofyear / 365.2425
        x = {"annual_sin": np.sin(phase), "annual_cos": np.cos(phase),
             "level": (past[-1] - 50) / 50}
        for lag in range(1, lags + 1):
            x[f"change_{lag}"] = (past[-lag] - past[-lag - 1]) / 5
        for name in sources:
            x[name] = external[name] / scales[name]
        return x

    rows = train.to_dict("records")
    for i in range(lags + 1, len(train)):
        # Week i uses external measurements through the end of week i-1.
        past = levels[i - lags - 1:i]
        x = features(train.index[i], past, rows[i - 1])
        model.learn_one(x, levels[i] - past[-1])

    dates = pd.date_range(train.index[-1] + pd.Timedelta(weeks=1), periods=horizon, freq="W-SUN")
    # Scenario: hold the last known external week fixed throughout the horizon.
    for date in dates:
        x = features(date, levels, rows[-1])
        levels.append(float(np.clip(levels[-1] + model.predict_one(x), 0, 100)))
    return pd.Series(levels[-horizon:], index=dates, name="Forecast")


def backtest(weekly, origins, settings, horizon=12):
    """Compare complete, fixed-origin paths on exactly the same unseen target weeks."""
    rows = []
    for origin in origins:
        past = weekly.loc[:origin]
        future = pd.date_range(past.index[-1] + pd.Timedelta(weeks=1), periods=horizon, freq="W-SUN")
        actual = weekly["Filling"].reindex(future)
        if actual.isna().any():
            raise ValueError("The evaluation period is incomplete.")
        for name, (history, lags, rate, sources) in settings.items():
            pred = predict_filling(past, history, horizon, lags, rate, sources)
            rows.append((origin, name, (pred - actual).abs().mean()))
        seasonal = weekly["Filling"].reindex(future - pd.Timedelta(weeks=52)).to_numpy()
        if not np.isfinite(seasonal).all():
            raise ValueError("Seasonal reference weeks are missing.")
        rows.append((origin, "Last level", (actual - past.Filling.iloc[-1]).abs().mean()))
        rows.append((origin, "Last year", abs(actual - seasonal).mean()))
    return pd.DataFrame(rows, columns=["Origin", "Setting", "MAE (pp)"])
