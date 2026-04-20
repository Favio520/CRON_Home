from datetime import datetime
from pathlib import Path

import pandas as pd
import requests


URL = "https://www.ercot.com/api/1/services/read/dashboards/dc-tie-flows.json"
HEADERS = {
    "User-Agent": "mi-pipeline/1.0",
}
OUTPUT_COLUMNS = [
    "DateTime",
    "DC_E (East)",
    "DC_L (Laredo VFT)",
    "DC_N (North)",
    "DC_R (Railroad)",
]


def ensure_output_dir() -> Path:
    today_folder = datetime.now().strftime("%Y%m%d")
    out_dir = Path("Data_Preparation") / today_folder
    out_dir.mkdir(parents=True, exist_ok=True)
    return out_dir


def fetch_dc_tie_flows() -> dict:
    response = requests.get(URL, headers=HEADERS, timeout=30)
    response.raise_for_status()
    return response.json()


def flatten_dc_tie_flows(data: dict) -> pd.DataFrame:
    records = data.get("data", [])
    if not records:
        return pd.DataFrame(columns=OUTPUT_COLUMNS)

    df = pd.DataFrame(records)
    output_df = pd.DataFrame(
        {
            "DateTime": pd.to_datetime(df.get("timestamp"), errors="coerce").dt.strftime(
                "%Y-%m-%d %H:%M:%S"
            ),
            "DC_E (East)": pd.to_numeric(df.get("dcE"), errors="coerce"),
            "DC_L (Laredo VFT)": pd.to_numeric(df.get("dcL"), errors="coerce"),
            "DC_N (North)": pd.to_numeric(df.get("dcN"), errors="coerce"),
            "DC_R (Railroad)": pd.to_numeric(df.get("dcR"), errors="coerce"),
        }
    )
    output_df = output_df.sort_values("DateTime").reset_index(drop=True)
    return output_df[OUTPUT_COLUMNS]


def export_dc_tie_flows(data: dict, out_dir: Path) -> None:
    dc_tie_flows_df = flatten_dc_tie_flows(data)
    if dc_tie_flows_df.empty:
        print("No se encontro informacion de DC tie flow en la respuesta.")
        return

    output_path = out_dir / "dc-tie-flows.csv"
    dc_tie_flows_df.to_csv(output_path, index=False, sep=",")
    print(f"CSV exportado: {output_path}")


def main() -> None:
    out_dir = ensure_output_dir()
    data = fetch_dc_tie_flows()

    print("\nClaves principales:")
    for key, value in data.items():
        print(f"- {key}: {type(value).__name__}")

    export_dc_tie_flows(data, out_dir)


if __name__ == "__main__":
    main()
