import requests
import pandas as pd
import json
from pathlib import Path
from datetime import datetime

url = "https://www.ercot.com/api/1/services/read/dashboards/supply-demand.json"

headers = {
    "User-Agent": "mi-pipeline/1.0"
}

today_folder = datetime.now().strftime("%Y%m%d")
out_dir = Path("output") / today_folder
out_dir.mkdir(parents=True, exist_ok=True)

r = requests.get(url, headers=headers, timeout=30)
r.raise_for_status()
data = r.json()

# guardar el json bruto para inspección
with open(out_dir / "supply-demand.json", "w", encoding="utf-8") as f:
    json.dump(data, f, indent=2)

print(f"JSON guardado en {out_dir / 'supply-demand.json'}")

# explorar estructura
if isinstance(data, dict):
    print("\nClaves principales:")
    for k, v in data.items():
        print(f"- {k}: {type(v).__name__}")

    for k, v in data.items():
        if isinstance(v, list):
            print(f"\nProbando lista: {k}")
            if len(v) > 0 and isinstance(v[0], dict):
                df = pd.DataFrame(v)
                print(df.head())
                print(df.columns.tolist())
                if k == "forecast":
                    forecast_df = df.rename(
                        columns={
                            "deliveryDateHrBegin": "DateTime",
                            "forecastedDemand": "Demand Forecast",
                            "availCapGen": "Available Seasonal Capacity",
                        }
                    )[
                        [
                            "DateTime",
                            "Demand Forecast",
                            "Available Seasonal Capacity",
                        ]
                    ]
                    forecast_path = out_dir / "supply-and-demand-six-day_forecast.csv"
                    forecast_df.to_csv(forecast_path, index=False)
                    print(f"CSV exportado: {forecast_path}")
                elif k == "data":
                    current_df = df.rename(
                        columns={
                            "timestamp": "DateTime",
                            "demand": "Demand",
                            "capacity": "Committed Capacity",
                            "available": "Available Capacity",
                        }
                    )[
                        [
                            "DateTime",
                            "Demand",
                            "Committed Capacity",
                            "Available Capacity",
                        ]
                    ]
                    current_path = out_dir / "supply-and-demand-current.csv"
                    current_df.to_csv(current_path, index=False)
                    print(f"CSV exportado: {current_path}")
                else:
                    csv_path = out_dir / f"{k}.csv"
                    df.to_csv(csv_path, index=False)
                    print(f"CSV exportado: {csv_path}")
