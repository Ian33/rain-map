import requests
import pandas as pd
import geopandas as gpd
from pathlib import Path
from dotenv import load_dotenv
import configparser
import os


# --------------------------------------------------
# CONFIG
# --------------------------------------------------

SCRIPT_DIR = Path(__file__).resolve().parent
ROOT_DIR = SCRIPT_DIR.parent

load_dotenv(ROOT_DIR / ".env")

TOKEN = os.getenv("noaa_api_token")

config = configparser.ConfigParser()
config.read("gdata_config.ini")

print("Token Loaded:", TOKEN is not None)


# --------------------------------------------------
# LOAD SERVICE AREA
# --------------------------------------------------

#wria = gpd.read_file( r"data\gis_data\Wastewater_Treatment_Division_Service_Boundary.shp")

wria = gpd.read_file(r'data\gis_data\WRIA_boundaries_derived_from_terrain_data.shp')

wria = wria.to_crs("EPSG:4326")

wria_union = wria.dissolve()

west, south, east, north = wria_union.total_bounds

print(
    f"Bounds: "
    f"{west}, {south}, "
    f"{east}, {north}"
)


# --------------------------------------------------
# NOAA STATIONS
# --------------------------------------------------

def get_noaa_stations():

    url = "https://www.ncei.noaa.gov/cdo-web/api/v2/stations"

    headers = {
        "token": TOKEN
    }

    stations = []
    offset = 1

    while True:

        params = {
            "extent": f"{south},{west},{north},{east}",
            "limit": 1000,
            "offset": offset
        }

        response = requests.get(
            url,
            headers=headers,
            params=params
        )

        response.raise_for_status()

        data = response.json()

        batch = data.get("results", [])

        if not batch:
            break

        stations.extend(batch)

        offset += len(batch)

        print(
            f"Downloaded {len(stations)} stations"
        )

    return pd.DataFrame(stations)


# --------------------------------------------------
# DOWNLOAD
# --------------------------------------------------

stations_df = get_noaa_stations()
print("stations_df")
print(stations_df)
print(stations_df.columns)
print(
    f"Downloaded "
    f"{len(stations_df)} stations"
)


# --------------------------------------------------
# CONVERT TO GEO DATAFRAME
# --------------------------------------------------

stations_gdf = gpd.GeoDataFrame(
    stations_df,
    geometry=gpd.points_from_xy(
        stations_df.longitude,
        stations_df.latitude
    ),
    crs="EPSG:4326"
)


# --------------------------------------------------
# BUFFER FILTER
# --------------------------------------------------

buffer_miles = 25

buffer_distance = (
    buffer_miles * 1609.34
)

wria_projected = wria_union.to_crs(
    "EPSG:3857"
)

stations_projected = stations_gdf.to_crs(
    "EPSG:3857"
)

wria_buffer = wria_projected.buffer(
    buffer_distance
)

stations_projected = stations_projected[
    stations_projected.geometry.within(
        wria_buffer.iloc[0]
    )
]

print(
    f"Stations within "
    f"{buffer_miles} miles: "
    f"{len(stations_projected)}"
)


# --------------------------------------------------
# BACK TO WGS84
# --------------------------------------------------

stations_filtered = (
    stations_projected.to_crs(
        "EPSG:4326"
    )
)

stations_df = pd.DataFrame(
    stations_filtered.drop(
        columns="geometry"
    )
)


# --------------------------------------------------
# ACTIVE STATIONS ONLY
# --------------------------------------------------

stations_df["maxdate"] = pd.to_datetime(
    stations_df["maxdate"]
)

active_cutoff = (
    pd.Timestamp.now()
    - pd.Timedelta(days=365)
)

stations_df = stations_df[
    stations_df["maxdate"] >= active_cutoff
]

print(
    f"Active stations: "
    f"{len(stations_df)}"
)


# --------------------------------------------------
# OPTIONAL COVERAGE FILTER
# --------------------------------------------------

stations_df = stations_df[
    stations_df["datacoverage"] >= 0.80
]

print(
    f"Coverage-filtered stations: "
    f"{len(stations_df)}"
)


# --------------------------------------------------
# KEEP COLUMNS
# --------------------------------------------------

stations_df = stations_df[
    [
        "name",
        "id",
        "elevation",
        "datacoverage",
        "latitude",
        "longitude"
    ]
]


# --------------------------------------------------
# MATCH KC SCHEMA
# --------------------------------------------------

stations_df = stations_df.rename(
    columns={
        "name": "site_id",
        "id": "site_sql_id"
    }
)

stations_df["organization"] = "NOAA"

stations_df["parameter"] = "precipitation"


# --------------------------------------------------
# SAVE
# --------------------------------------------------
print(stations_df)
exclude_sites = [
    "LAKELAND NORTH 0.5 ENE, WA US",
    "SEATTLE 6.3 S, WA US",
    "RENTON 0.5 SSW, WA US",
    "REDMOND 1.7 N, WA US",
    "REDMOND 1.0 N, WA US",
    "MATTHEWS BEACH 0.4 NW, WA US",
    "WEALLUP LAKE 1.9 WNW, WA US",
    "ARLINGTON 1.2 SE, WA US",
    "LYNNWOOD 0.7 WNW, WA US",
    "EVERETT, WA US",
    "STARTUP 1 E, WA US",
    "INDEX 7.5 NE, WA US",
    "FIRE TRAINING ACADEMY WASHINGT, WA US",
    "NORTH BEND 3.7 SSE, WA US",
    "CEDAR LAKE, WA US",
    "PALMER 3 ESE, WA US",
    "GREENWATER WASHINGTON, WA US",
    "TACOMA 1.1 NW, WA US",
    "CAYUSE PASS, WA US",
    "MORSE LAKE, WA US",
    "MOWICH, WA US",
    "TACOMA MCCHORD AFB, WA US",
    "MCMILLIN RESERVOIR, WA US",
    "SOUTH HILL 3.3 WSW, WA US",
    "PARKLAND 0.9 NE, WA US",
    "FISH LAKE, WA US",
    "EASTON, WA US",
    "STAMPEDE PASS, WA US",
    "HYAK, WA US",
    "RAINIER PARADISE RANGER STATION, WA US",
    "MUD MOUNTAIN DAM, WA US",
    "HUCKLEBERRY CREEK, WA US",
    "BUMPING RIDGE, WA US",
]

stations_df = stations_df[
    ~stations_df["site_id"].isin(exclude_sites)
]


stations_df.to_csv(
    r"data\noaa_stations.csv",
    index=False
)

print(
    f"Saved "
    f"{len(stations_df)} NOAA stations"
)