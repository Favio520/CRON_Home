import json
from datetime import datetime
from pathlib import Path

import pandas as pd
import requests


URL = "https://www.ercot.com/api/1/services/read/dashboards/ancillary-services.json"
HEADERS = {
    "User-Agent": "mi-pipeline/1.0",
}


def ensure_output_dir() -> Path:
    today_folder = datetime.now().strftime("%Y%m%d")
    out_dir = Path("output") / today_folder
    out_dir.mkdir(parents=True, exist_ok=True)
    return out_dir


def fetch_ancillary_services_frequency() -> dict:
    response = requests.get(URL, headers=HEADERS, timeout=30)
    response.raise_for_status()
    return response.json()


def save_raw_json(data: dict, out_dir: Path) -> None:
    raw_path = out_dir / "ancillary-services.json"
    with open(raw_path, "w", encoding="utf-8") as file:
        json.dump(data, file, indent=2)
    print(f"JSON guardado en {raw_path}")


def flatten_frequency_series(data_rows: list[dict]) -> pd.DataFrame:
    rows: list[dict] = []

    for point in data_rows:
        timestamp = point.get("timestamp")
        if not timestamp:
            continue

        rows.append(
            {
                "DateTime": timestamp,
                "Current Frequency": point.get("currentFrequency"),
            }
        )

    if not rows:
        return pd.DataFrame(columns=["DateTime", "Current Frequency"])

    df = pd.DataFrame(rows)
    df["DateTime"] = pd.to_datetime(df["DateTime"], errors="coerce")
    df["Current Frequency"] = pd.to_numeric(df["Current Frequency"], errors="coerce").round(3)
    df = df.sort_values("DateTime").reset_index(drop=True)
    df["DateTime"] = df["DateTime"].dt.strftime("%Y-%m-%d %H:%M:%S")
    return df[["DateTime", "Current Frequency"]]


def export_frequency_csv(data: dict, out_dir: Path) -> None:
    data_rows = data.get("data", [])
    if not data_rows:
        print("No se encontro informacion de frecuencia en la respuesta.")
        return

    df = flatten_frequency_series(data_rows)
    output_path = out_dir / "ancillary-services-frequency.csv"
    df.to_csv(output_path, index=False)
    print(f"CSV exportado: {output_path}")


def main() -> None:
    out_dir = ensure_output_dir()
    data = fetch_ancillary_services_frequency()

    print("\nClaves principales:")
    for key, value in data.items():
        print(f"- {key}: {type(value).__name__}")

    save_raw_json(data, out_dir)
    export_frequency_csv(data, out_dir)


if __name__ == "__main__":
    main()
