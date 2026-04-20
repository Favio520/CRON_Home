import re
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd
import requests


TIMEZONE = "America/Chicago"
USER_AGENT = "data-extraccion/1.0 (contact@example.com)"
FORECAST_HOURS = 24 * 7
PAST_HOURS_TO_KEEP = 4

PROJECT_ROOT = Path(__file__).resolve().parent
TODAY_FOLDER = datetime.now().strftime("%Y%m%d")
DEFAULT_OUTPUT_DIR = PROJECT_ROOT / "Data_Preparation" / TODAY_FOLDER

LOCATIONS = {
    "Snyder": {
        "name": "Snyder, TX",
        "station_name": None,
        "latitude": 32.72,
        "longitude": -100.92,
        "elevation_ft": 2411,
        "output_file_name": "nws_snyder_7day_hourly_compare.csv",
    },
    "San Antonio": {
        "name": "San Antonio, TX",
        "station_name": "San Antonio Intl Airport Station",
        "latitude": 29.55,
        "longitude": -98.5,
        "elevation_ft": None,
        "output_file_name": "nws_san-antonio_7day_hourly_compare.csv",
    },
    "Grapevine": {
        "name": "Grapevine, TX",
        "station_name": "Dallas Fort Worth Intl Airport Station",
        "latitude": 32.9,
        "longitude": -97.04,
        "elevation_ft": None,
        "output_file_name": "nws_grapevine_7day_hourly_compare.csv",
    },
}

OUTPUT_COLUMNS = [
    "Time",
    "Conditions",
    "Temp",
    "Feels Like",
    "Precip",
    "Amount",
    "Cloud Cover",
    "Dew Point",
    "Humidity",
    "Wind",
    "Pressure",
]


def c_to_f(value: float | int | None) -> float | None:
    if value is None or pd.isna(value):
        return None
    return (float(value) * 9 / 5) + 32


def kpa_to_hpa(value: float | int | None) -> float | None:
    if value is None or pd.isna(value):
        return None
    return float(value) / 100


def kmh_to_mph(value: float | int | None) -> float | None:
    if value is None or pd.isna(value):
        return None
    return float(value) * 0.621371


def mm_to_in(value: float | int | None) -> float | None:
    if value is None or pd.isna(value):
        return None
    return float(value) / 25.4


def degrees_to_cardinal(value: float | int | None) -> str:
    if value is None or pd.isna(value):
        return ""

    directions = [
        "N",
        "NNE",
        "NE",
        "ENE",
        "E",
        "ESE",
        "SE",
        "SSE",
        "S",
        "SSW",
        "SW",
        "WSW",
        "W",
        "WNW",
        "NW",
        "NNW",
    ]
    index = int((float(value) % 360) / 22.5 + 0.5) % 16
    return directions[index]


def normalize_value(value, transform=None):
    if value is None:
        return pd.NA
    if transform:
        converted = transform(value)
        return converted if converted is not None else pd.NA
    return value


def expand_valid_time(valid_time: str, value) -> list[dict]:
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


def series_to_df(series: list, colname: str, transform=None) -> pd.DataFrame:
    rows = []
    for item in series:
        value = normalize_value(item.get("value"), transform)
        rows.extend(expand_valid_time(item["validTime"], value))
    df = pd.DataFrame(rows)
    if df.empty:
        return df
    return df.rename(columns={"value": colname})


def weather_value_to_text(value) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    if isinstance(value, dict):
        parts = []
        for key in ("coverage", "weather", "intensity"):
            item = value.get(key)
            if isinstance(item, str) and item:
                parts.append(str(item))
        return " ".join(parts).strip()
    if isinstance(value, list):
        return ", ".join(weather_value_to_text(item) for item in value if item)
    return str(value)


def weather_series_to_df(series: list) -> pd.DataFrame:
    rows = []
    for item in series:
        rows.extend(
            expand_valid_time(item["validTime"], weather_value_to_text(item.get("value")))
        )
    df = pd.DataFrame(rows)
    if df.empty:
        return df
    return df.rename(columns={"value": "Conditions"})


def get_json(url: str) -> dict:
    headers = {
        "User-Agent": USER_AGENT,
        "Accept": "application/geo+json",
    }
    response = requests.get(url, headers=headers, timeout=60)
    response.raise_for_status()
    return response.json()


def get_points_url(latitude: float, longitude: float) -> str:
    return f"https://api.weather.gov/points/{latitude:.4f},{longitude:.4f}"


def get_grid_data(latitude: float, longitude: float) -> dict:
    points = get_json(get_points_url(latitude, longitude))
    grid_url = points["properties"]["forecastGridData"]
    return get_json(grid_url)


def get_hourly_forecast(latitude: float, longitude: float) -> dict:
    points = get_json(get_points_url(latitude, longitude))
    hourly_url = points["properties"]["forecastHourly"]
    return get_json(hourly_url)


def build_hourly_conditions_df(hourly_json: dict) -> pd.DataFrame:
    rows = []
    for period in hourly_json.get("properties", {}).get("periods", []):
        rows.append(
            {
                "datetime_utc": period["startTime"],
                "Conditions": period.get("shortForecast", ""),
            }
        )

    df = pd.DataFrame(rows)
    if df.empty:
        return df

    df["datetime_utc"] = pd.to_datetime(df["datetime_utc"], utc=True)
    return df


def build_dataframe(grid_json: dict) -> pd.DataFrame:
    props = grid_json["properties"]

    frames = [
        series_to_df(props.get("temperature", {}).get("values", []), "Temp", c_to_f),
        series_to_df(
            props.get("apparentTemperature", {}).get("values", []),
            "Feels Like",
            c_to_f,
        ),
        series_to_df(
            props.get("probabilityOfPrecipitation", {}).get("values", []),
            "Precip",
        ),
        series_to_df(
            props.get("quantitativePrecipitation", {}).get("values", []),
            "Amount",
            mm_to_in,
        ),
        series_to_df(props.get("skyCover", {}).get("values", []), "Cloud Cover"),
        series_to_df(props.get("dewpoint", {}).get("values", []), "Dew Point", c_to_f),
        series_to_df(props.get("relativeHumidity", {}).get("values", []), "Humidity"),
        series_to_df(props.get("windSpeed", {}).get("values", []), "Wind Speed", kmh_to_mph),
        series_to_df(props.get("windDirection", {}).get("values", []), "Wind Dir"),
        series_to_df(props.get("pressure", {}).get("values", []), "Pressure Value", kpa_to_hpa),
        weather_series_to_df(props.get("weather", {}).get("values", [])),
    ]

    usable_frames = [frame for frame in frames if not frame.empty]
    if not usable_frames:
        return pd.DataFrame(columns=OUTPUT_COLUMNS)

    df = usable_frames[0]
    for other in usable_frames[1:]:
        df = df.merge(other, on="datetime_utc", how="outer")

    df = df.sort_values("datetime_utc").drop_duplicates("datetime_utc").reset_index(drop=True)
    df["datetime_local"] = df["datetime_utc"].dt.tz_convert(TIMEZONE)
    current_time = datetime.now(ZoneInfo(TIMEZONE))
    start_time = current_time - timedelta(hours=PAST_HOURS_TO_KEEP)
    df = df[df["datetime_local"] >= start_time].copy()
    df["Time"] = df["datetime_local"].dt.strftime("%Y-%m-%d %H:%M")
    df["Wind"] = df.apply(
        lambda row: (
            f"{degrees_to_cardinal(row['Wind Dir'])} {float(row['Wind Speed']):.1f} mph"
            if pd.notna(row.get("Wind Speed"))
            else ""
        ),
        axis=1,
    )
    if "Pressure Value" in df.columns:
        df["Pressure"] = df["Pressure Value"].apply(
            lambda value: f"{float(value):.1f} hPa" if pd.notna(value) else ""
        )
    else:
        df["Pressure"] = pd.NA

    for column in ["Temp", "Feels Like", "Dew Point"]:
        if column in df.columns:
            df[column] = pd.to_numeric(df[column], errors="coerce").round(1)
    for column in ["Precip", "Cloud Cover", "Humidity"]:
        if column in df.columns:
            df[column] = pd.to_numeric(df[column], errors="coerce").round(0)
    if "Amount" in df.columns:
        df["Amount"] = pd.to_numeric(df["Amount"], errors="coerce").round(2)

    df = df.head(FORECAST_HOURS + PAST_HOURS_TO_KEEP).copy()

    return df


def finalize_output_dataframe(df: pd.DataFrame) -> pd.DataFrame:
    output_df = df.copy()

    for column in OUTPUT_COLUMNS:
        if column not in output_df.columns:
            output_df[column] = pd.NA

    return output_df[OUTPUT_COLUMNS]


def save_csv(df: pd.DataFrame, output_dir: Path, output_file_name: str) -> Path:
    output_dir.mkdir(parents=True, exist_ok=True)
    output_path = output_dir / output_file_name
    df.to_csv(output_path, index=False, encoding="utf-8")
    return output_path


def run_for_location(location: dict, output_dir: Path) -> None:
    grid_json = get_grid_data(location["latitude"], location["longitude"])
    df = build_dataframe(grid_json)
    hourly_json = get_hourly_forecast(location["latitude"], location["longitude"])
    conditions_df = build_hourly_conditions_df(hourly_json)
    if not conditions_df.empty:
        df = df.merge(
            conditions_df,
            on="datetime_utc",
            how="left",
            suffixes=("", "_hourly"),
        )
        df["Conditions"] = df["Conditions_hourly"].fillna(df["Conditions"])
        df = df.drop(columns=["Conditions_hourly"])

    output_df = finalize_output_dataframe(df)
    output_path = save_csv(output_df, output_dir, location["output_file_name"])

    print(f"Ubicacion: {location['name']}")
    if location.get("station_name"):
        print(f"Estacion: {location['station_name']}")
    if location.get("elevation_ft") is not None:
        print(f"Elevacion de referencia: {location['elevation_ft']} ft")
    print(f"Coordenadas: {location['latitude']}, {location['longitude']}")
    print(f"Filas generadas: {len(output_df)}")
    print(f"Archivo: {output_path}")
    print(output_df.head(12).to_string(index=False))
    print()


def main() -> None:
    for location in LOCATIONS.values():
        run_for_location(location, DEFAULT_OUTPUT_DIR)


if __name__ == "__main__":
    main()
