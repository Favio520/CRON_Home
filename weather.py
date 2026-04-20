import re
from datetime import datetime, timedelta
from pathlib import Path
from typing import Callable

import pandas as pd
import requests


HEADERS = {
    "User-Agent": "weather-pipeline/1.0 (tu_correo@ejemplo.com)",
    "Accept": "application/geo+json",
}

LOCATIONS = {
    "Snyder": {
        "lat": 32.7162,
        "lon": -100.9172,
        "output": "TEMP-RH_Forcast_Snyder.xlsx",
    },
    "San": {
        "lat": 29.5338,
        "lon": -98.47,
        "output": "TEMP-RH_Forcast_San_Antonio.xlsx",
    },
    "Dallas": {
        "lat": 32.8975,
        "lon": -97.0444,
        "output": "TEMP-RH_Forcast_Dallas.xlsx",
    },
}

PROJECT_ROOT = Path(__file__).resolve().parent
TODAY_FOLDER = datetime.now().strftime("%Y%m%d")
DEFAULT_OUTPUT_DIR = PROJECT_ROOT / "Data_Preparation" / TODAY_FOLDER
LOCAL_TIMEZONE = "America/Chicago"

OUTPUT_COLUMNS = [
    "Hour (CST)",
    "Temperature (°F)",
    "Dewpoint (°F)",
    "Wind Chill (°F)",
    "Surface Wind (mph)",
    "Wind Dir",
    "Gust",
    "Sky Cover (%)",
    "Precipitation Potential (%)",
    "Relative Humidity (%)",
    "Rain",
    "Thunder",
    "Snow",
    "Freezing Rain",
    "Sleet",
    "Fog",
    "Mixing Height (x100ft)",
    "Haines Index",
    "Lightning Activity Level",
    "Transport Wind (mph)",
    "Transport Wind Dir",
    "20ft Wind (mph)",
    "20ft Wind Dir",
]

WEATHER_FLAG_TERMS = {
    "Rain": ("rain", "showers", "drizzle"),
    "Thunder": ("thunder", "tstm", "storm"),
    "Snow": ("snow", "flurries", "blowing snow"),
    "Freezing Rain": ("freezing rain",),
    "Sleet": ("sleet", "ice pellets"),
    "Fog": ("fog", "freezing fog"),
}


def c_to_f(value):
    if pd.isna(value):
        return value
    return (value * 9 / 5) + 32


def kmh_to_mph(value):
    if pd.isna(value):
        return value
    return value * 0.621371


def m_to_hundreds_of_feet(value):
    if pd.isna(value):
        return value
    return (value * 3.28084) / 100


def degrees_to_cardinal(value):
    if pd.isna(value):
        return value
    if isinstance(value, str):
        stripped = value.strip()
        if not stripped:
            return pd.NA
        try:
            value = float(stripped)
        except ValueError:
            return stripped

    directions = [
        "N", "NNE", "NE", "ENE",
        "E", "ESE", "SE", "SSE",
        "S", "SSW", "SW", "WSW",
        "W", "WNW", "NW", "NNW",
    ]
    index = int((float(value) % 360) / 22.5 + 0.5) % 16
    return directions[index]


def transform_temperature(value, uom: str | None):
    if value is None:
        return pd.NA
    if uom and "degF" in uom:
        return value
    return c_to_f(value)


def transform_speed(value, uom: str | None):
    if value is None:
        return pd.NA
    if uom:
        lowered = uom.lower()
        if "mile" in lowered or "mi_h-1" in lowered:
            return value
    return kmh_to_mph(value)


def transform_direction(value, uom: str | None):
    if value is None:
        return pd.NA
    return degrees_to_cardinal(value)


def transform_mixing_height(value, uom: str | None):
    if value is None:
        return pd.NA
    if uom:
        lowered = uom.lower()
        if "ft" in lowered or "foot" in lowered:
            return value / 100
    return m_to_hundreds_of_feet(value)


def normalize_value(value, uom: str | None, transform: Callable | None = None):
    if value is None:
        return pd.NA
    if transform:
        return transform(value, uom)
    return value


def get_points_metadata(lat: float, lon: float) -> dict:
    url = f"https://api.weather.gov/points/{lat},{lon}"
    response = requests.get(url, headers=HEADERS, timeout=30)
    response.raise_for_status()
    return response.json()


def get_grid_data(lat: float, lon: float) -> dict:
    points = get_points_metadata(lat, lon)
    grid_url = points["properties"]["forecastGridData"]
    response = requests.get(grid_url, headers=HEADERS, timeout=30)
    response.raise_for_status()
    return response.json()


def expand_valid_time(valid_time: str, value):
    start_str, duration = valid_time.split("/")
    start = datetime.fromisoformat(start_str.replace("Z", "+00:00"))

    match = re.fullmatch(r"P(?:(?P<days>\d+)D)?(?:T(?:(?P<hours>\d+)H)?)?", duration)
    days = int(match.group("days") or 0) if match else 0
    hours = int(match.group("hours") or 0) if match else 0
    total_hours = max(days * 24 + hours, 1)

    rows = []
    for i in range(total_hours):
        rows.append({"datetime_utc": start + timedelta(hours=i), "value": value})
    return rows


def series_to_df(series: list, colname: str, uom: str | None = None, transform: Callable | None = None) -> pd.DataFrame:
    rows = []
    for item in series:
        value = normalize_value(item.get("value"), uom, transform)
        rows.extend(expand_valid_time(item["validTime"], value))
    df = pd.DataFrame(rows)
    if df.empty:
        return df
    return df.rename(columns={"value": colname})


def get_first_available_property(props: dict, names: list[str]) -> dict:
    for name in names:
        prop = props.get(name)
        if isinstance(prop, dict):
            return prop
    return {}


def build_series_df(props: dict, property_names: list[str], colname: str, transform: Callable | None = None) -> pd.DataFrame:
    prop = get_first_available_property(props, property_names)
    return series_to_df(prop.get("values", []), colname, prop.get("uom"), transform)


def weather_value_to_text(value) -> str:
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return ""
    if isinstance(value, str):
        return value.lower()
    if isinstance(value, dict):
        parts = []
        for key in ("weather", "coverage", "intensity", "visibility"):
            item = value.get(key)
            if item:
                parts.append(str(item))
        attributes = value.get("attributes")
        if isinstance(attributes, list):
            parts.extend(str(attr) for attr in attributes if attr)
        return " ".join(parts).lower()
    if isinstance(value, list):
        return " ".join(weather_value_to_text(item) for item in value).lower()
    return str(value).lower()


def weather_flag(value, terms: tuple[str, ...]):
    text = weather_value_to_text(value)
    if not text:
        return pd.NA
    return "Yes" if any(term in text for term in terms) else pd.NA


def build_weather_flag_df(series: list, colname: str, terms: tuple[str, ...]) -> pd.DataFrame:
    rows = []
    for item in series:
        rows.extend(expand_valid_time(item["validTime"], weather_flag(item.get("value"), terms)))
    df = pd.DataFrame(rows)
    if df.empty:
        return df
    return df.rename(columns={"value": colname})


def build_weather_dataframe(grid_json: dict) -> pd.DataFrame:
    props = grid_json["properties"]

    data_frames = [
        build_series_df(props, ["temperature"], "Temperature (°F)", transform_temperature),
        build_series_df(props, ["dewpoint"], "Dewpoint (°F)", transform_temperature),
        build_series_df(props, ["windChill"], "Wind Chill (°F)", transform_temperature),
        build_series_df(props, ["windSpeed"], "Surface Wind (mph)", transform_speed),
        build_series_df(props, ["windDirection"], "Wind Dir", transform_direction),
        build_series_df(props, ["windGust"], "Gust", transform_speed),
        build_series_df(props, ["skyCover"], "Sky Cover (%)"),
        build_series_df(props, ["probabilityOfPrecipitation"], "Precipitation Potential (%)"),
        build_series_df(props, ["relativeHumidity"], "Relative Humidity (%)"),
        build_series_df(props, ["mixingHeight"], "Mixing Height (x100ft)", transform_mixing_height),
        build_series_df(props, ["hainesIndex"], "Haines Index"),
        build_series_df(props, ["lightningActivityLevel"], "Lightning Activity Level"),
        build_series_df(props, ["transportWindSpeed", "transportWind"], "Transport Wind (mph)", transform_speed),
        build_series_df(props, ["transportWindDirection"], "Transport Wind Dir", transform_direction),
        build_series_df(props, ["twentyFootWindSpeed", "twentyFootWind"], "20ft Wind (mph)", transform_speed),
        build_series_df(props, ["twentyFootWindDirection"], "20ft Wind Dir", transform_direction),
    ]

    weather_prop = get_first_available_property(props, ["weather"])
    weather_values = weather_prop.get("values", [])
    for colname, terms in WEATHER_FLAG_TERMS.items():
        data_frames.append(build_weather_flag_df(weather_values, colname, terms))

    dfs = [df for df in data_frames if not df.empty]
    if not dfs:
        return pd.DataFrame(columns=OUTPUT_COLUMNS)

    df = dfs[0]
    for other in dfs[1:]:
        df = df.merge(other, on="datetime_utc", how="outer")

    df = df.sort_values("datetime_utc").drop_duplicates("datetime_utc").reset_index(drop=True)
    df["datetime_local"] = df["datetime_utc"].dt.tz_convert(LOCAL_TIMEZONE)
    df["Hour (CST)"] = df["datetime_local"].dt.strftime("%Y-%m-%d %H:%M")

    for column in OUTPUT_COLUMNS:
        if column not in df.columns:
            df[column] = pd.NA

    return df[OUTPUT_COLUMNS]


def save_excel(df: pd.DataFrame, output_path: Path):
    output_path.parent.mkdir(parents=True, exist_ok=True)
    df.to_excel(output_path, index=False)


def run_for_location(name: str, lat: float, lon: float, out_dir: Path):
    grid_json = get_grid_data(lat, lon)
    df = build_weather_dataframe(grid_json)
    print(f"{name}: filas descargadas = {len(df)}")

    output_path = out_dir / LOCATIONS[name]["output"]
    save_excel(df, output_path)
    print(f"Guardado: {output_path}")


if __name__ == "__main__":
    out_dir = DEFAULT_OUTPUT_DIR

    for name, info in LOCATIONS.items():
        run_for_location(name, info["lat"], info["lon"], out_dir)
