from __future__ import annotations

from buildWestSnyderV1 import V1BuildConfig, build_v1


SOUTH_SAN_ANTONIO_CONFIG = V1BuildConfig(
    region_name="South",
    location_name="San Antonio",
    output_area_token="south_tx",
    weather_file_aliases=(
        "forecast_San_Antonio_.xlsx",
        "TEMP-RH_Forcast_San_Antonio.xlsx",
        "nws_san-antonio_7day_hourly_compare.csv",
    ),
    outage_value_column="TotalResourceMWZoneSouth",
    wind_value_column="STWPF_LZ_SOUTH_HOUSTON",
    solar_value_column="STPPF_SouthEast",
    demand_value_column="South",
)


def main() -> None:
    build_v1(SOUTH_SAN_ANTONIO_CONFIG)


if __name__ == "__main__":
    main()
