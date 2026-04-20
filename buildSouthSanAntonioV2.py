from __future__ import annotations

from buildWestSnyderV2 import V2BuildConfig, build_v2


SOUTH_SAN_ANTONIO_CONFIG = V2BuildConfig(
    region_name="South",
    location_name="San Antonio",
    output_area_token="south_tx",
    weather_file_aliases=(
        "nws_san-antonio_7day_hourly_compare.csv",
        "forecast_San_Antonio_.xlsx",
        "TEMP-RH_Forcast_San_Antonio.xlsx",
    ),
    outage_value_column="TotalResourceMWZoneSouth",
    wind_value_column="STWPF_LZ_SOUTH_HOUSTON",
    solar_value_column="STPPF_SouthEast",
    demand_value_column="South",
)


def main() -> None:
    build_v2(SOUTH_SAN_ANTONIO_CONFIG)


if __name__ == "__main__":
    main()
