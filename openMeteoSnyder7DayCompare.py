from datetime import datetime
from pathlib import Path

import pandas as pd
import requests


LATITUDE = 32.72
LONGITUDE = -100.92
LOCATION_NAME = "Snyder, TX"
LOCATION_ELEVATION_FT = 2411
TIMEZONE = "America/Chicago"
FORECAST_DAYS = 7
USER_AGENT = "data-extraccion/1.0"

PROJECT_ROOT = Path(__file__).resolve().parent
TODAY_FOLDER = datetime.now().strftime("%Y%m%d")
DEFAULT_OUTPUT_DIR = PROJECT_ROOT / "Data_Preparation" / TODAY_FOLDER
OUTPUT_FILE_NAME = "open-meteo_snyder_7day_hourly_compare.csv"

OPEN_METEO_URL = "https://api.open-meteo.com/v1/forecast"

HOURLY_VARS = [
    "temperature_2m",
    "apparent_temperature",
    "precipitation_probability",
    "precipitation",
    "cloud_cover",
    "dew_point_2m",
    "relative_humidity_2m",
    "wind_speed_10m",
    "wind_direction_10m",
    "surface_pressure",
    "weather_code",
]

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

WEATHER_CODE_MAP = {
    0: "Clear",
    1: "Mainly Clear",
    2: "Partly Cloudy",
    3: "Overcast",
    45: "Fog",
    48: "Depositing Rime Fog",
    51: "Light Drizzle",
    53: "Moderate Drizzle",
    55: "Dense Drizzle",
    56: "Light Freezing Drizzle",
    57: "Dense Freezing Drizzle",
    61: "Slight Rain",
    63: "Moderate Rain",
    65: "Heavy Rain",
    66: "Light Freezing Rain",
    67: "Heavy Freezing Rain",
    71: "Slight Snow",
    73: "Moderate Snow",
    75: "Heavy Snow",
    77: "Snow Grains",
    80: "Slight Rain Showers",
    81: "Moderate Rain Showers",
    82: "Violent Rain Showers",
    85: "Slight Snow Showers",
    86: "Heavy Snow Showers",
    95: "Thunderstorm",
    96: "Thunderstorm With Slight Hail",
    99: "Thunderstorm With Heavy Hail",
}


def meters_to_feet(value: float | int | None) -> float | None:
    if value is None:
        return None
    return float(value) * 3.28084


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


def weather_code_to_text(code: float | int | None) -> str:
    if code is None or pd.isna(code):
        return ""
    return WEATHER_CODE_MAP.get(int(code), f"Code {int(code)}")


def build_params() -> dict:
    return {
        "latitude": LATITUDE,
        "longitude": LONGITUDE,
        "hourly": ",".join(HOURLY_VARS),
        "timezone": TIMEZONE,
        "temperature_unit": "fahrenheit",
        "wind_speed_unit": "mph",
        "precipitation_unit": "inch",
        "pressure_unit": "hPa",
        "forecast_days": FORECAST_DAYS,
    }


def fetch_forecast() -> dict:
    headers = {
        "User-Agent": USER_AGENT,
        "Accept": "application/json",
    }
    response = requests.get(OPEN_METEO_URL, params=build_params(), headers=headers, timeout=60)
    response.raise_for_status()
    return response.json()


def build_dataframe(payload: dict) -> pd.DataFrame:
    hourly = payload["hourly"]
    df = pd.DataFrame(hourly)

    df["Conditions"] = df["weather_code"].apply(weather_code_to_text)
    df["Wind"] = df.apply(
        lambda row: (
            f"{degrees_to_cardinal(row['wind_direction_10m'])} "
            f"{row['wind_speed_10m']:.1f} mph"
        )
        if pd.notna(row["wind_speed_10m"])
        else ""
        ,
        axis=1,
    )
    df["Pressure"] = df["surface_pressure"].apply(
        lambda value: f"{value:.1f} hPa" if pd.notna(value) else ""
    )

    renamed = df.rename(
        columns={
            "time": "Time",
            "temperature_2m": "Temp",
            "apparent_temperature": "Feels Like",
            "precipitation_probability": "Precip",
            "precipitation": "Amount",
            "cloud_cover": "Cloud Cover",
            "dew_point_2m": "Dew Point",
            "relative_humidity_2m": "Humidity",
        }
    )

    output = renamed[
        [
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
    ].copy()

    output["Time"] = pd.to_datetime(output["Time"]).dt.strftime("%Y-%m-%d %H:%M")
    output["Temp"] = output["Temp"].round(1)
    output["Feels Like"] = output["Feels Like"].round(1)
    output["Precip"] = output["Precip"].round(0)
    output["Amount"] = output["Amount"].round(2)
    output["Cloud Cover"] = output["Cloud Cover"].round(0)
    output["Dew Point"] = output["Dew Point"].round(1)
    output["Humidity"] = output["Humidity"].round(0)

    return output[OUTPUT_COLUMNS]


def save_csv(df: pd.DataFrame, output_dir: Path) -> Path:
    output_dir.mkdir(parents=True, exist_ok=True)
    output_path = output_dir / OUTPUT_FILE_NAME
    df.to_csv(output_path, index=False, encoding="utf-8")
    return output_path


def main() -> None:
    payload = fetch_forecast()
    df = build_dataframe(payload)
    output_path = save_csv(df, DEFAULT_OUTPUT_DIR)
    api_elevation_ft = meters_to_feet(payload.get("elevation"))

    print(f"Ubicacion: {LOCATION_NAME}")
    print(f"Elevacion de referencia: {LOCATION_ELEVATION_FT} ft")
    if api_elevation_ft is not None:
        print(f"Elevacion devuelta por Open-Meteo: {api_elevation_ft:.0f} ft")
    print(f"Coordenadas: {LATITUDE}, {LONGITUDE}")
    print(f"Filas generadas: {len(df)}")
    print(f"Archivo: {output_path}")
    print(df.head(12).to_string(index=False))


if __name__ == "__main__":
    main()
