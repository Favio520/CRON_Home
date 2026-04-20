import os
from datetime import datetime, timedelta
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
OUTPUT_FILE_NAME = "visual-crossing_snyder_7day_hourly_compare.csv"

VISUAL_CROSSING_API_URL = (
    "https://weather.visualcrossing.com/VisualCrossingWebServices/rest/services/timeline"
)
VISUAL_CROSSING_API_KEY_ENV = "VISUAL_CROSSING_API_KEY"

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


def get_api_key() -> str:
    api_key = os.getenv(VISUAL_CROSSING_API_KEY_ENV)
    if not api_key:
        raise RuntimeError(
            "Falta VISUAL_CROSSING_API_KEY en las variables de entorno."
        )
    return api_key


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


def build_request_url() -> str:
    start_date = datetime.now().date()
    end_date = start_date + timedelta(days=FORECAST_DAYS - 1)
    location = f"{LATITUDE},{LONGITUDE}"
    return f"{VISUAL_CROSSING_API_URL}/{location}/{start_date}/{end_date}"


def build_params() -> dict:
    return {
        "unitGroup": "us",
        "include": "hours",
        "elements": ",".join(
            [
                "datetime",
                "temp",
                "feelslike",
                "precipprob",
                "precip",
                "cloudcover",
                "dew",
                "humidity",
                "windspeed",
                "winddir",
                "pressure",
                "conditions",
            ]
        ),
        "timezone": TIMEZONE,
        "contentType": "json",
        "lang": "en",
        "key": get_api_key(),
    }


def fetch_forecast() -> dict:
    headers = {
        "User-Agent": USER_AGENT,
        "Accept": "application/json",
    }
    response = requests.get(
        build_request_url(),
        params=build_params(),
        headers=headers,
        timeout=60,
    )
    response.raise_for_status()
    return response.json()


def build_dataframe(payload: dict) -> pd.DataFrame:
    rows = []
    for day in payload.get("days", []):
        date_text = day.get("datetime")
        for hour in day.get("hours", []):
            time_text = hour.get("datetime")
            rows.append(
                {
                    "Time": f"{date_text} {time_text[:5]}",
                    "Conditions": hour.get("conditions", ""),
                    "Temp": hour.get("temp"),
                    "Feels Like": hour.get("feelslike"),
                    "Precip": hour.get("precipprob"),
                    "Amount": hour.get("precip"),
                    "Cloud Cover": hour.get("cloudcover"),
                    "Dew Point": hour.get("dew"),
                    "Humidity": hour.get("humidity"),
                    "Wind": (
                        f"{degrees_to_cardinal(hour.get('winddir'))} "
                        f"{float(hour.get('windspeed')):.1f} mph"
                    )
                    if hour.get("windspeed") is not None
                    else "",
                    "Pressure": (
                        f"{float(hour.get('pressure')):.1f} hPa"
                        if hour.get("pressure") is not None
                        else ""
                    ),
                }
            )

    df = pd.DataFrame(rows, columns=OUTPUT_COLUMNS)
    if df.empty:
        return df

    numeric_columns = [
        "Temp",
        "Feels Like",
        "Precip",
        "Amount",
        "Cloud Cover",
        "Dew Point",
        "Humidity",
    ]
    for column in numeric_columns:
        df[column] = pd.to_numeric(df[column], errors="coerce")

    df["Temp"] = df["Temp"].round(1)
    df["Feels Like"] = df["Feels Like"].round(1)
    df["Precip"] = df["Precip"].round(0)
    df["Amount"] = df["Amount"].round(2)
    df["Cloud Cover"] = df["Cloud Cover"].round(0)
    df["Dew Point"] = df["Dew Point"].round(1)
    df["Humidity"] = df["Humidity"].round(0)

    return df[OUTPUT_COLUMNS]


def save_csv(df: pd.DataFrame, output_dir: Path) -> Path:
    output_dir.mkdir(parents=True, exist_ok=True)
    output_path = output_dir / OUTPUT_FILE_NAME
    df.to_csv(output_path, index=False, encoding="utf-8")
    return output_path


def main() -> None:
    payload = fetch_forecast()
    df = build_dataframe(payload)
    output_path = save_csv(df, DEFAULT_OUTPUT_DIR)

    print(f"Ubicacion: {LOCATION_NAME}")
    print(f"Elevacion de referencia: {LOCATION_ELEVATION_FT} ft")
    print(f"Coordenadas: {LATITUDE}, {LONGITUDE}")
    print(f"Filas generadas: {len(df)}")
    print(f"Archivo: {output_path}")
    print(df.head(12).to_string(index=False))


if __name__ == "__main__":
    main()
