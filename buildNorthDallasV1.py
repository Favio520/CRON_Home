from __future__ import annotations

from buildWestSnyderV1 import V1BuildConfig, build_v1


NORTH_DALLAS_CONFIG = V1BuildConfig(
    region_name="North",
    location_name="Dallas",
    output_area_token="north_tx",
    weather_file_aliases=(
        "forecast_Dallas_.xlsx",
        "TEMP-RH_Forcast_Dallas.xlsx",
        "nws_grapevine_7day_hourly_compare.csv",
    ),
    outage_value_column="TotalResourceMWZoneNorth",
    wind_value_column="STWPF_LZ_NORTH",
    solar_value_column="STPPF_NorthWest",
    demand_value_column="North",
)


def main() -> None:
    build_v1(NORTH_DALLAS_CONFIG)


if __name__ == "__main__":
    main()
