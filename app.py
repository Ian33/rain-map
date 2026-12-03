# py -m streamlit run app.py

import requests
import pandas as pd
import os
from datetime import datetime, timedelta

import branca.colormap as cm
import folium
import geopandas as gpd
import numpy as np
import pandas as pd
import streamlit as st

from scipy.spatial import cKDTree
from shapely.geometry import Point

from folium.raster_layers import ImageOverlay
from streamlit_folium import st_folium

from helper_scripts import import_data

from pathlib import Path
from dotenv import load_dotenv
import configparser

# Directory containing this script
SCRIPT_DIR = Path(__file__).resolve().parent

# Parent directory (project root)
ROOT_DIR = SCRIPT_DIR.parent

# Load .env
load_dotenv(ROOT_DIR / ".env")

# Read ini
config = configparser.ConfigParser()

#print(os.path.abspath("gdata_config.ini"))

#print("loaded files:", config.read('gdata_config.ini'))
#print("sections:", config.sections())


#print("sections:", config.sections())
#print("has precipitation:", config.has_section("precipitation"))


# --------------------------------------------------
# NOAA TOKEN
# --------------------------------------------------
NOAA_TOKEN = os.getenv("noaa_api_token")

# ==================================================
# PAGE
# ==================================================

st.set_page_config(
    page_title="Monitoring Sites",
    layout="wide"
)

#st.title("Monitoring Sites")


# ==================================================
# SESSION STATE
# ==================================================

if "sites" not in st.session_state:

    sites = import_data.get_all_sites()

    sites = sites.dropna(
        subset=["latitude", "longitude"]
    )
    #noaa sites
    
    noaa_sites = pd.read_csv(r"data\noaa_stations.csv")
    # merge gdata sites and noaa sites
        
    sites = pd.concat(
        [sites, noaa_sites],
        ignore_index=True
    )
    sites.to_csv(r"data\all_sites.csv")
    st.write(sites)
    st.session_state.sites = sites

if "rainfall_df" not in st.session_state:
    st.session_state.rainfall_df = None

if "loaded_period" not in st.session_state:
    st.session_state.loaded_period = None


if "interpolation_surface" not in st.session_state:
    st.session_state.interpolation_surface = None

if "interpolation_period" not in st.session_state:
    st.session_state.interpolation_period = None


if "folium_map" not in st.session_state:
    st.session_state.folium_map = None


# ==================================================
# FUNCTIONS
# ==================================================

def get_period_range(period):

    now = datetime.now()

    if period == "Last Hour":
        return now - timedelta(hours=1), now

    if period == "Last 12 Hours":
        return now - timedelta(hours=12), now

    if period == "Last 24 Hours":
        return now - timedelta(hours=24), now

    if period == "Last 48 Hours":
        return now - timedelta(hours=48), now

    if period == "Last 72 Hours":
        return now - timedelta(hours=72), now

    if period == "Water Year To Date":

        start = (
            datetime(now.year, 10, 1)
            if now.month >= 10
            else datetime(now.year - 1, 10, 1)
        )

        return start, now

    if period.startswith("WY"):

        wy = int(period.replace("WY", ""))

        return (
            datetime(wy - 1, 10, 1),
            datetime(wy, 10, 1)
        )

    return None, None


def get_continuous_rainfall_totals(display_sites, period):
    # not in use queries individual sites for all data then summarizes
    start_date, end_date = get_period_range(period)

    results = []

    for _, site in display_sites.iterrows():

        df = import_data.sql_import(
            parameter="precipitation",
            site_sql_id=site["site_sql_id"],
            start_date=start_date,
            end_date=end_date,
            aggregate=True
        )

        rainfall = (
            float(df["data"].sum())
            if not df.empty
            else 0
        )

        results.append({
            "site_sql_id": site["site_sql_id"],
            "rainfall": rainfall
        })

    return pd.DataFrame(results)

def get_noaa_total_precipitation(station_id, start_date, end_date):
    ## not used, individual stations queried
    start_date = pd.to_datetime(start_date).strftime("%Y-%m-%d")
    end_date = pd.to_datetime(end_date).strftime("%Y-%m-%d")

    url = (
        "https://www.ncei.noaa.gov/"
        "cdo-web/api/v2/data"
    )

    headers = {
        "token": NOAA_TOKEN
    }

    params = {
        "datasetid": "GHCND",
        "stationid": station_id,
        "datatypeid": "PRCP",
        "startdate": start_date,
        "enddate": end_date,
        "limit": 1000,
        "units": "standard"
    }

    response = requests.get(
        url,
        headers=headers,
        params=params
    )
    
    #print(response.url)
    #print(response.status_code)
    #print(response.text)
    
    #print(NOAA_TOKEN)
    #print(len(NOAA_TOKEN))

    if response.status_code != 200:
        return np.nan

    results = response.json().get(
        "results",
        []
    )

    if len(results) == 0:
        return np.nan

    rainfall = sum(
        record["value"]
        for record in results
    )
    
    


    return float(rainfall)

def get_rainfall_totals(display_sites, period):

    start_date, end_date = get_period_range(period)

    # King County totals
    kc_rainfall = import_data.sql_totals(start_date,end_date)

    # NOAA totals
    noaa_sites = display_sites[display_sites["organization"] == "NOAA"]
   
    
    noaa_results = []

    for _, site in noaa_sites.iterrows():


      

        
        rainfall = get_noaa_total_precipitation(
            station_id=site["site_sql_id"],
            start_date=start_date,
            end_date=end_date
        )



        noaa_results.append({
            "site_sql_id": site["site_sql_id"],
            "rainfall": rainfall
        })

    noaa_rainfall = pd.DataFrame(noaa_results)

    # Combine
    rainfall_df = pd.concat(
        [kc_rainfall, noaa_rainfall],
        ignore_index=True
    )

    return rainfall_df

def idw_interpolation(x,y,values,grid_x,grid_y,power=2):

    pts = np.column_stack((x, y))

    tree = cKDTree(pts)

    grid_points = np.column_stack(
        [
            grid_x.ravel(),
            grid_y.ravel()
        ]
    )

    distances, indices = tree.query(
        grid_points,
        k=min(6, len(values))
    )

    distances = np.maximum(
        distances,
        0.000001
    )

    weights = (
        1.0
        /
        (distances ** power)
    )

    result = (
        np.sum(
            weights * values[indices],
            axis=1
        )
        /
        np.sum(
            weights,
            axis=1
        )
    )

    return result.reshape(
        grid_x.shape
    )

def build_idw_surface(display_sites, wria_union):

    points = display_sites[
        display_sites["rainfall"] > 0
    ].copy()

    if len(points) < 3:
        return None

    gdf_points = gpd.GeoDataFrame(
        points,
        geometry=gpd.points_from_xy(
            points.longitude,
            points.latitude
        ),
        crs="EPSG:4326"
    ).to_crs("EPSG:3857")

    wria_projected = (
        wria_union
        .to_crs("EPSG:3857")
        .dissolve()
    )

    xmin, ymin, xmax, ymax = (
        wria_projected.total_bounds
    )

    nx = 250
    ny = 250

    grid_x, grid_y = np.meshgrid(
        np.linspace(xmin, xmax, nx),
        np.linspace(ymin, ymax, ny)
    )

    rain_surface = idw_interpolation(
        gdf_points.geometry.x.values,
        gdf_points.geometry.y.values,
        gdf_points["rainfall"].values,
        grid_x,
        grid_y
    )

    union_geom = wria_projected.geometry.iloc[0]

    mask = np.zeros(
        grid_x.shape,
        dtype=bool
    )

    for r in range(grid_x.shape[0]):
        for c in range(grid_x.shape[1]):

            mask[r, c] = union_geom.contains(
                Point(
                    grid_x[r, c],
                    grid_y[r, c]
                )
            )

    rain_surface = np.where(
        mask,
        rain_surface,
        np.nan
    )

    import matplotlib.pyplot as plt

    fig, ax = plt.subplots(figsize=(8, 8))

    ax.imshow(
        rain_surface,
        cmap="turbo",
        origin="lower"
    )

    ax.axis("off")

    os.makedirs(
        "data/interpolation",
        exist_ok=True
    )

    png_path = (
        "data/interpolation/"
        "rainfall_surface.png"
    )

    fig.savefig(
        png_path,
        bbox_inches="tight",
        transparent=True,
        pad_inches=0
    )

    plt.close(fig)

    west, south, east, north = (
        wria_union.total_bounds
    )

    return (
        png_path,
        west,
        south,
        east,
        north
    )
# ==================================================
# DATA
# ==================================================

sites = st.session_state.sites

# ==================================================
# SHAPEFILES
# ==================================================

wria = gpd.read_file(
    r"data\gis_data\WRIA_boundaries_derived_from_terrain_data.shp"
).to_crs(epsg=4326)

wtd = gpd.read_file(
    r"data\gis_data\Wastewater_Treatment_Division_Service_Boundary.shp"
).to_crs(epsg=4326)

wria_union = wria.dissolve()
wtd_union = wtd.dissolve()



# ==================================================
# SIDEBAR
# ==================================================
st.sidebar.title("Monitoring Sites")
parameters = ["All"] + sorted(sites["parameter"].unique())

selected_parameter = st.sidebar.selectbox(
    "Parameter",
    parameters,
    index=parameters.index(
        "precipitation"
    )
)

period = None

if selected_parameter == "precipitation":

    today = datetime.today()

    current_wy = (
        today.year + 1
        if today.month >= 10
        else today.year
    )

    rain_periods = [
        "Last Hour",
        "Last 12 Hours",
        "Last 24 Hours",
        "Last 48 Hours",
        "Last 72 Hours",
        "Water Year To Date"
    ]

    rain_periods.extend(
        [
            f"WY{wy}"
            for wy in range(
                current_wy,
                current_wy - 10,
                -1
            )
        ]
    )

    period = st.sidebar.selectbox(
        "Rainfall Period",
        rain_periods,
        index=2
    )

run_query = st.sidebar.button(
    "Get Rainfall Data"
)

show_interpolation = st.sidebar.checkbox(
    "Show Interpolation",
    value=False
)

# ----------------------------------
# ORGANIZATION FILTER
# ----------------------------------


organizations = sorted(
    sites["organization"]
    .dropna()
    .unique()
)
DEFAULT = "King County Gaging"

selected_organizations = st.sidebar.multiselect(
    "Organizations",
    organizations,
    default=DEFAULT# all selected by default
)
# ==================================================
# FILTER SITES
# ==================================================
display_sites = sites.copy()

# Parameter filter
if selected_parameter != "All":
    display_sites = display_sites[
        display_sites["parameter"]
        == selected_parameter
    ]

# Organization filter
if selected_organizations:
    display_sites = display_sites[
        display_sites["organization"]
        .isin(selected_organizations)
    ]

display_sites = display_sites.copy()
# ==================================================
# QUERY DATA
# ==================================================

if (
    selected_parameter == "precipitation"
    and run_query
):

    with st.spinner(
        "Loading rainfall..."
    ):

        st.session_state.rainfall_df = (
            get_rainfall_totals(
                display_sites,
                period
            )
        )

        st.session_state.loaded_period = (
            period
        )
        rainfall_df = st.session_state.rainfall_df

        tmp_sites = display_sites.merge(
            rainfall_df,
            on="site_sql_id",
            how="left"
        )

        tmp_sites["rainfall"] = (
            tmp_sites["rainfall"]
            .fillna(0)
            .astype(float)
        )

        st.session_state.interpolation_surface = (
            build_idw_surface(
                tmp_sites,
                wria_union
            )
        )


        st.session_state.interpolation_period = period


rainfall_df = (
    st.session_state.rainfall_df
)

# ==================================================
# MERGE RESULTS
# ==================================================

if (
    selected_parameter == "precipitation"
    and rainfall_df is not None
):
    display_sites = display_sites.merge(
        rainfall_df,
        on="site_sql_id",
        how="left"
    )

# Always make sure the column exists (NaN = no data -> grey marker)
if "rainfall" not in display_sites.columns:
    display_sites["rainfall"] = np.nan

display_sites["rainfall"] = pd.to_numeric(
    display_sites["rainfall"],
    errors="coerce"
)


# ==================================================
# MAP
# ==================================================

m = folium.Map(
    location=[47.56, -122.22], # latitude (47.xxx) is north south
    zoom_start=10, # higher is more zoomed in
    tiles="OpenStreetMap"
)


# Display WTD boundary

folium.GeoJson(
    wtd_union.__geo_interface__,
    style_function=lambda x: {
        "color": "blue",
        "weight": 3,
        "fillOpacity": 0
    },
    name="WTD Service Area"
).add_to(m)


# ==================================================
# INTERPOLATION
# ==================================================

if (
    show_interpolation
    and selected_parameter == "precipitation"
    and rainfall_df is not None
):

    surface = st.session_state.interpolation_surface

    if surface is not None:

        (
            png_path,
            west,
            south,
            east,
            north
        ) = surface

        ImageOverlay(
            image=png_path,
            bounds=[
                [south, west],
                [north, east]
            ],
            opacity=0.5
        ).add_to(m)


# ==================================================
# COLORMAP
# ==================================================

#print(display_sites["rainfall"].dtype)
#print(display_sites["rainfall"].describe())

rainfall_colormap = None

if (
    selected_parameter == "precipitation"
    and "rainfall" in display_sites.columns
):

    valid_rainfall = pd.to_numeric(
        display_sites["rainfall"],
        errors="coerce"
    ).dropna()

    #print(f"Valid rainfall records: {len(valid_rainfall)}")

    if len(valid_rainfall) > 0:

        max_rain = float(valid_rainfall.max())

        #print(f"Max rainfall: {max_rain}")

        rainfall_colormap = cm.LinearColormap(
            colors=["green", "yellow", "orange", "red"],
            vmin=0,
            vmax=max(max_rain, 0.1)
        )

        rainfall_colormap.caption = (
            "Rainfall Total (in)"
        )



# ==================================================
# MARKERS
# ==================================================

# ==================================================
# MARKERS
# ==================================================

NO_DATA_COLOR = "#bfbfbf"

def get_fill_color(rainfall):
    """Grey for missing data, otherwise the colormap color."""
    if pd.isna(rainfall) or rainfall_colormap is None:
        return NO_DATA_COLOR
    return rainfall_colormap(rainfall)


def make_square_icon(fill_color, size=14):
    return folium.DivIcon(
        html=(
            f'<div style="width:{size}px;height:{size}px;'
            f'background:{fill_color};'
            f'border:2px solid #666666;box-sizing:border-box;"></div>'
        ),
        icon_size=(size, size),
        icon_anchor=(size // 2, size // 2),
    )


for _, row in display_sites.iterrows():

    rainfall = pd.to_numeric(row.get("rainfall"), errors="coerce")
    fill_color = get_fill_color(rainfall)

    popup_html = (
        f"<b>Site:</b> {row['site_id']}"
        f"<br><b>Organization:</b> {row.get('organization', 'Unknown')}"
    )

   
    if pd.isna(rainfall):
        popup_html += "<br><b>Rainfall:</b> No Data"
    else:

        popup_html += f"<br><b>Rainfall:</b> {rainfall:.2f} in"

        records = row.get("records")
        expected = row.get("expected_records")
        pct = row.get("pct_complete")
        #print("row")
        #print(f"records {records} expected {expected} pct {pct}")
        if pd.notna(records) and pd.notna(expected) and pd.notna(pct):
            popup_html += (
                f"<br><b>Records:</b> {int(records)}"
                f" / {int(expected)}"
                f" ({pct:.1f}%)"
            )

    popup = folium.Popup(popup_html, max_width=300)
    location = [row["latitude"], row["longitude"]]

    if row.get("organization") == "NOAA":
        # Square for NOAA
        folium.Marker(
            location=location,
            icon=make_square_icon(fill_color),
            popup=popup,
        ).add_to(m)
    else:
        # Circle for King County Gaging (and anything else)
        folium.CircleMarker(
            location=location,
            radius=5,
            color="#666666",
            weight=2,
            fill=True,
            fill_color=fill_color,
            fill_opacity=1,
            popup=popup,
        ).add_to(m)

# Legend for the color scale
if rainfall_colormap is not None:
    rainfall_colormap.add_to(m)
# ==================================================
# DISPLAY
# ==================================================

map_data = st_folium(
    m,
    width=None,
    height=800
)

if map_data.get("last_clicked"):

    st.write(
        map_data["last_clicked"]
    )