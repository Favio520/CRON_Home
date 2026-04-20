import os
from datetime import datetime
from pathlib import Path

import pandas as pd
import requests


LATITUDE = 32.72
LONGITUDE = -100.92
LOCATION_NAME = "Snyder, TX"
LOCATION_ELEVATION_FT = 2411
FORECAST_DAYS = int(os.getenv("TOMORROW_FORECAST_DAYS", "7"))
MAX_FALLBACK_FORECAST_DAYS = 5
USER_AGENT = "data-extraccion/1.0 (contact@example.com)"

PROJECT_ROOT = Path(__file__).resolve().parent
TODAY_FOLDER = datetime.now().strftime("%Y%m%d")
DEFAULT_OUTPUT_DIR = PROJECT_ROOT / "Data_Preparation" / TODAY_FOLDER
OUTPUT_FILE_NAME = "tomorrow_snyder_7day_hourly_compare.csv"

TOMORROW_API_URL = "https://api.tomorrow.io/v4/timelines"
TOMORROW_API_KEY_ENV = "TOMORROW_API_KEY"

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

TOMORROW_WEATHER_CODE_MAP = {
    0: "Unknown",
    1000: "Clear",
    1001: "Cloudy",
    1100: "Mostly Clear",
    1101: "Partly Cloudy",
    1102: "Mostly Cloudy",
    2000: "Fog",
    2100: "Light Fog",
    3000: "Light Wind",
    3001: "Wind",
    3002: "Strong Wind",
    4000: "Drizzle",
    4001: "Rain",
    4200: "Light Rain",
    4201: "Heavy Rain",
    5000: "Snow",
    5001: "Flurries",
    5100: "Light Snow",
    5101: "Heavy Snow",
    6000: "Freezing Drizzle",
    6001: "Freezing Rain",
    6200: "Light Freezing Rain",
    6201: "Heavy Freezing Rain",
    7000: "Ice Pellets",
    7101: "Heavy Ice Pellets",
    7102: "Light Ice Pellets",
    8000: "Thunderstorm",
}


def get_api_key() -> str:
    api_key = os.getenv(TOMORROW_API_KEY_ENV)
    if not api_key:
        raise RuntimeError("Falta TOMORROW_API_KEY en las variables de entorno.")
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


def weather_code_to_text(code: float | int | None) -> str:
    if code is None or pd.isna(code):
        return ""
    return TOMORROW_WEATHER_CODE_MAP.get(int(code), f"Code {int(code)}")


def build_payload() -> dict:
    return build_payload_for_days(FORECAST_DAYS)


def build_payload_for_days(forecast_days: int) -> dict:
    return {
        "location": f"{LATITUDE},{LONGITUDE}",
        "fields": [
            "temperature",
            "temperatureApparent",
            "precipitationProbability",
            "precipitationIntensity",
            "cloudCover",
            "dewPoint",
            "humidity",
            "windSpeed",
            "windDirection",
            "pressureSurfaceLevel",
            "weatherCode",
        ],
        "units": "imperial",
        "timesteps": ["1h"],
        "startTime": "now",
        "endTime": f"nowPlus{forecast_days}d",
        "timezone": "America/Chicago",
    }


def fetch_forecast_for_days(forecast_days: int) -> dict:
    headers = {
        "User-Agent": USER_AGENT,
        "Accept": "application/json",
    }
    response = requests.post(
        TOMORROW_API_URL,
        params={"apikey": get_api_key()},
        json=build_payload_for_days(forecast_days),
        headers=headers,
        timeout=60,
    )
    response.raise_for_status()
    return response.json()


def fetch_forecast() -> tuple[dict, int]:
    try:
        return fetch_forecast_for_days(FORECAST_DAYS), FORECAST_DAYS
    except requests.HTTPError as exc:
        response = exc.response
        try:
            payload = response.json() if response is not None else {}
        except ValueError:
            payload = {"raw_response": response.text if response is not None else ""}

        error_code = payload.get("code")
        message = str(payload.get("message", ""))
        max_days_error = (
            response is not None
            and response.status_code == 403
            and error_code == 403003
            and "cannot be more than 5 days ahead" in message
        )

        if max_days_error and FORECAST_DAYS > MAX_FALLBACK_FORECAST_DAYS:
            print(
                "Tomorrow.io no permite "
                f"{FORECAST_DAYS} dias con tu plan. "
                f"Reintentando con {MAX_FALLBACK_FORECAST_DAYS} dias..."
            )
            return (
                fetch_forecast_for_days(MAX_FALLBACK_FORECAST_DAYS),
                MAX_FALLBACK_FORECAST_DAYS,
            )

        raise RuntimeError(
            "Tomorrow.io devolvio un error al consultar el forecast. "
            f"Respuesta: {payload}"
        ) from exc


def build_dataframe(payload: dict) -> pd.DataFrame:
    intervals = (
        payload.get("data", {})
        .get("timelines", [{}])[0]
        .get("intervals", [])
    )

    rows = []
    for item in intervals:
        values = item.get("values", {})
        rows.append(
            {
                "Time": item.get("startTime", "")[:16].replace("T", " "),
                "Conditions": weather_code_to_text(values.get("weatherCode")),
                "Temp": values.get("temperature"),
                "Feels Like": values.get("temperatureApparent"),
                "Precip": values.get("precipitationProbability"),
                "Amount": values.get("precipitationIntensity"),
                "Cloud Cover": values.get("cloudCover"),
                "Dew Point": values.get("dewPoint"),
                "Humidity": values.get("humidity"),
                "Wind": (
                    f"{degrees_to_cardinal(values.get('windDirection'))} "
                    f"{float(values.get('windSpeed')):.1f} mph"
                )
                if values.get("windSpeed") is not None
                else "",
                "Pressure": (
                    f"{float(values.get('pressureSurfaceLevel')):.1f} hPa"
                    if values.get("pressureSurfaceLevel") is not None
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
    payload, used_forecast_days = fetch_forecast()
    df = build_dataframe(payload)
    output_path = save_csv(df, DEFAULT_OUTPUT_DIR)

    print(f"Ubicacion: {LOCATION_NAME}")
    print(f"Elevacion de referencia: {LOCATION_ELEVATION_FT} ft")
    print(f"Coordenadas: {LATITUDE}, {LONGITUDE}")
    print(f"Dias solicitados: {FORECAST_DAYS}")
    print(f"Dias usados: {used_forecast_days}")
    print(f"Filas generadas: {len(df)}")
    print(f"Archivo: {output_path}")
    print(df.head(12).to_string(index=False))


if __name__ == "__main__":
    main()
