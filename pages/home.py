
import dash
from dash import html


# py app.py   ->  open http://127.0.0.1:8050
#
# Dash version of the Streamlit monitoring-sites rainfall map.
# Layout: sidebar controls on the left, dash-leaflet map on the right.
#
# Two callbacks:
#   1. query_rainfall : parameter / period / organizations change -> fetch totals + build IDW surface -> dcc.Store
#   2. update_map     : filters / store / checkbox -> update marker + overlay layers (map view is kept)
#
# Color scale: computed once per query (make_scale) from the data and stored in
# dcc.Store, so the markers, the interpolation surface and the colorbar all use
# the exact same range. Log vs. linear is chosen automatically from the spread.
#
# Requires: dash, dash-leaflet>=1.0, geopandas, shapely>=2.0, scipy, matplotlib,
#           pandas, numpy, requests, python-dotenv

import dash
from dash import Dash, html





import base64
import io
import os
from datetime import datetime, timedelta
from pathlib import Path

import dash_leaflet as dl
import geopandas as gpd
import matplotlib

matplotlib.use("Agg")  # no GUI backend, Dash runs callbacks in worker threads
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import requests
import shapely
from dash import Dash, Input, Output, dcc, html, page_container
from dotenv import load_dotenv
from matplotlib.colors import LinearSegmentedColormap, LogNorm, Normalize, to_hex
from scipy.spatial import cKDTree

from helper_scripts import import_data

#Dash.page_container
# --------------------------------------------------
# SETUP (runs once at startup)
# --------------------------------------------------

# --------------------------------------------------
# PATHS
# --------------------------------------------------
SCRIPT_DIR = Path(__file__).resolve().parent

# project root (rain-map/)
PROJECT_DIR = Path(__file__).resolve().parents[1]

DATA_DIR = PROJECT_DIR / "data"

# --------------------------------------------------
# ENVIRONMENT
# --------------------------------------------------
load_dotenv(PROJECT_DIR / ".env")
NOAA_TOKEN = os.getenv("noaa_api_token")

# --------------------------------------------------
# SITES
# --------------------------------------------------
sites = import_data.get_all_sites().dropna(
    subset=["latitude", "longitude"]
)

noaa_sites = pd.read_csv(DATA_DIR / "noaa_stations.csv")

sites = pd.concat(
    [sites, noaa_sites],
    ignore_index=True,
)

sites["site_sql_id"] = sites["site_sql_id"].astype(str)

# helpful for site_details pages
sites.to_csv(DATA_DIR / "all_sites.csv", index=False)

# --------------------------------------------------
# GIS LAYERS
# --------------------------------------------------
wria = gpd.read_file(
    DATA_DIR
    / "gis_data"
    / "WRIA_boundaries_derived_from_terrain_data.shp"
).to_crs(epsg=4326)

wtd = gpd.read_file(
    DATA_DIR
    / "gis_data"
    / "Wastewater_Treatment_Division_Service_Boundary.shp"
).to_crs(epsg=4326)

wria_union = wria.dissolve()
wtd_union = wtd.dissolve()
# Dropdown options
parameter_options = ["All"] + sorted(sites["parameter"].dropna().unique())
organization_options = sorted(sites["organization"].dropna().unique())

today = datetime.today()
current_wy = today.year + 1 if today.month >= 10 else today.year
period_options = [
    "Last Hour", "Last 12 Hours", "Last 24 Hours",
    "Last 48 Hours", "Last 72 Hours", "Water Year To Date",
] + [f"WY{wy}" for wy in range(current_wy, current_wy - 10, -1)]

NO_DATA_COLOR = "#bfbfbf"

RAIN_COLORS = [
    "#04e9e7",  # cyan
    "#019ff4",  # blue
    "#0300f4",  # dark blue
    "#02fd02",  # green
    "#01c501",  # dark green
    "#ffff00",  # yellow
    "#e5bc00",  # orange
    "#fd9500",  # dark orange
    "#fd0000",  # red
]
RAIN_CMAP = LinearSegmentedColormap.from_list("rain", RAIN_COLORS)

# --------------------------------------------------
# COLOR SCALE HELPERS
# --------------------------------------------------
LOG_RATIO = 10  # if p98/p2 exceeds this, use a log scale; otherwise linear
PCT_LOW, PCT_HIGH = 5, 95  # percentile range; try (5, 95) for more color spread


def make_scale(values):
    """Data-driven color range. Returns a JSON-safe dict (it goes in dcc.Store)."""
    v = pd.Series(values).dropna()
    v = v[v > 0]
    if v.empty:
        return None
    vmin, vmax = np.percentile(v, [PCT_LOW, PCT_HIGH])
    vmin = max(float(vmin), 0.01)
    vmax = max(float(vmax), vmin * 1.5, 0.1)
    return {"vmin": vmin, "vmax": vmax, "log": bool(vmax / vmin > LOG_RATIO)}


def make_norm(scale):
    if scale["log"]:
        return LogNorm(vmin=scale["vmin"], vmax=scale["vmax"], clip=True)
    return Normalize(vmin=scale["vmin"], vmax=scale["vmax"], clip=True)


def colorbar_ticks(scale, n=5):
    """Tick positions on a 0-1 bar, labeled with real values (correct for log or linear)."""
    norm = make_norm(scale)
    pos = np.linspace(0, 1, n)
    vals = norm.inverse(pos)
    fmt = lambda x: f"{x:.2f}" if x < 1 else f"{x:.1f}" if x < 10 else f"{x:.0f}"
    return [float(p) for p in pos], [fmt(x) for x in vals]


# --------------------------------------------------
# LAYOUT
# --------------------------------------------------
import dash
from dash import html

dash.register_page(
    __name__,
    path="/"
)
layout = html.Div(
    
    style={"display": "flex", "height": "100vh", "fontFamily": "sans-serif"},
    children=[
       
        # ---- sidebar ----
        html.Div(
            style={"width": "280px", "padding": "16px", "overflowY": "auto", "borderRight": "1px solid #ccc"},
            children=[
                html.H3("Monitoring Sites"),
                html.Label("Parameter"),
                dcc.Dropdown(id="parameter", options=parameter_options, value="precipitation", clearable=False),
                html.Br(),
                html.Label("Rainfall Period"),
                dcc.Dropdown(id="period", options=period_options, value="Last 24 Hours", clearable=False),
                html.Br(),
                dcc.Loading(html.Div(id="status", style={"marginTop": "8px", "fontSize": "13px", "color": "#555"})),
                html.Br(),
                dcc.Checklist(
                    id="show-interp",
                    options=[{"label": " Show Interpolation", "value": "on"}],
                    value=[],
                ),
                html.Br(),
                html.Label("Organizations"),
                dcc.Dropdown(
                    id="organizations",
                    options=organization_options,
                    value=["King County Gaging"],
                    multi=True,
                ),
            ],
        ),
        # ---- map (built once; callbacks only change the layer groups) ----
        html.Div(
            style={"flex": "1"},
            children=dl.Map(
                id="map",
                center=[47.56, -122.22],
                zoom=10,
                style={"width": "100%", "height": "100vh"},
                children=[
                    dl.TileLayer(),
                    dl.GeoJSON(
                        data=wtd_union.__geo_interface__,
                        style={"color": "blue", "weight": 3, "fillOpacity": 0},
                    ),
                    dl.LayerGroup(id="interp-layer"),
                    dl.LayerGroup(id="marker-layer"),
                    # Bar is always 0-1; real values are supplied as tick labels
                    # (see colorbar_ticks) so log and linear scales both read correctly.
                    dl.Colorbar(
                        id="colorbar",
                        colorscale=RAIN_COLORS,
                        min=0,
                        max=1,
                        width=20,
                        height=150,
                        position="bottomright",
                        unit=" in",
                        style={"display": "none"},
                    ),
                ],
            ),
        ),
        # holds the rainfall results between callbacks (JSON only, no objects)
        dcc.Store(id="rain-store"),
    ],
)


# --------------------------------------------------
# CALLBACK 1: query rainfall + build interpolation
# Runs on app start and whenever parameter / period / organizations change.
# --------------------------------------------------
@dash.callback(
    Output("rain-store", "data"),
    Output("status", "children"),
    Input("parameter", "value"),
    Input("period", "value"),
    Input("organizations", "value"),
)
def query_rainfall(parameter, period, selected_orgs):
    if parameter != "precipitation":
        return None, "Select the precipitation parameter to load rainfall."

    # ---------- helper: period -> (start, end) ----------
    def get_period_range(period):
        now = datetime.now()
        hours = {"Last Hour": 1, "Last 12 Hours": 12, "Last 24 Hours": 24,
                 "Last 48 Hours": 48, "Last 72 Hours": 72}
        if period in hours:
            return now - timedelta(hours=hours[period]), now
        if period == "Water Year To Date":
            start = datetime(now.year, 10, 1) if now.month >= 10 else datetime(now.year - 1, 10, 1)
            return start, now
        if period.startswith("WY"):
            wy = int(period.replace("WY", ""))
            return datetime(wy - 1, 10, 1), datetime(wy, 10, 1)
        return None, None

    # noaa station totals
    def get_noaa_total(station_id, start_date, end_date):
        response = requests.get(
            "https://www.ncei.noaa.gov/cdo-web/api/v2/data",
            headers={"token": NOAA_TOKEN},
            params={
                "datasetid": "GHCND",
                "stationid": station_id,
                "datatypeid": "PRCP",
                "startdate": pd.to_datetime(start_date).strftime("%Y-%m-%d"),
                "enddate": pd.to_datetime(end_date).strftime("%Y-%m-%d"),
                "limit": 1000,
                "units": "standard",
            },
            timeout=30,
        )
        if response.status_code != 200:
            print("NOAA error", station_id, response.status_code, response.text[:200])
            return np.nan
        results = response.json().get("results", [])
        if len(results) == 0:
            return np.nan
        return float(sum(r["value"] for r in results))

    # inverse distance weighting interpolation
    def idw(x, y, values, grid_x, grid_y, power=2):
        tree = cKDTree(np.column_stack((x, y)))
        grid_points = np.column_stack([grid_x.ravel(), grid_y.ravel()])
        distances, indices = tree.query(grid_points, k=min(6, len(values)))
        distances = np.maximum(distances, 1e-6)
        weights = 1.0 / (distances ** power)
        result = np.sum(weights * values[indices], axis=1) / np.sum(weights, axis=1)
        return result.reshape(grid_x.shape)

    # ---------- 1. get totals ----------
    start_date, end_date = get_period_range(period)

    # King County totals (SQL)
    kc_rainfall = import_data.sql_totals(start_date, end_date)

    # NOAA totals (one API call per station in the selected orgs)
    query_sites = sites[sites["parameter"] == "precipitation"]
    if selected_orgs:
        query_sites = query_sites[query_sites["organization"].isin(selected_orgs)]
    noaa_rows = []
    for _, site in query_sites[query_sites["organization"] == "NOAA"].iterrows():
        noaa_rows.append({
            "site_sql_id": site["site_sql_id"],
            "rainfall": get_noaa_total(site["site_sql_id"], start_date, end_date),
        })

    rainfall_df = pd.concat([kc_rainfall, pd.DataFrame(noaa_rows)], ignore_index=True)
    rainfall_df["site_sql_id"] = rainfall_df["site_sql_id"].astype(str)

    # ---------- 2. shared color scale + interpolation surface ----------
    surface = None
    tmp_sites = query_sites.merge(rainfall_df, on="site_sql_id", how="left")
    tmp_sites["rainfall"] = tmp_sites["rainfall"].fillna(0).astype(float)
    points = tmp_sites[tmp_sites["rainfall"] > 0]

    # One scale for markers, surface and colorbar (stored below)
    scale = make_scale(points["rainfall"])

    if len(points) >= 3 and scale is not None:
        gdf_points = gpd.GeoDataFrame(
            points,
            geometry=gpd.points_from_xy(points.longitude, points.latitude),
            crs="EPSG:4326",
        ).to_crs("EPSG:3857")

        wria_projected = wria_union.to_crs("EPSG:3857").dissolve()
        xmin, ymin, xmax, ymax = wria_projected.total_bounds
        grid_x, grid_y = np.meshgrid(np.linspace(xmin, xmax, 250), np.linspace(ymin, ymax, 250))

        rain_surface = idw(
            gdf_points.geometry.x.values,
            gdf_points.geometry.y.values,
            gdf_points["rainfall"].values,
            grid_x, grid_y,
        )

        # mask outside the WRIA boundary (vectorized, much faster than the old double loop)
        mask = shapely.contains_xy(
            wria_projected.geometry.iloc[0], grid_x.ravel(), grid_y.ravel()
        ).reshape(grid_x.shape)
        rain_surface = np.where(mask, rain_surface, np.nan)

        # render to PNG in memory and embed as a data URI (no file paths to break in the iframe)
        fig, ax = plt.subplots(figsize=(8, 8))
        ax.imshow(
            np.maximum(rain_surface, scale["vmin"]),
            cmap=RAIN_CMAP,
            norm=make_norm(scale),
            origin="lower",
        )
        ax.axis("off")

        buf = io.BytesIO()
        fig.savefig(buf, format="png", bbox_inches="tight", transparent=True, pad_inches=0)
        plt.close(fig)
        image_uri = "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()

        west, south, east, north = wria_union.total_bounds
        surface = {"image": image_uri, "bounds": [[south, west], [north, east]]}

    # ---------- 3. hand everything to the store ----------
    store = {
        "version": datetime.now().isoformat(),  # changes every load; used to key the markers
        "period": period,
        "rainfall": rainfall_df.to_json(orient="records"),
        "surface": surface,
        "scale": scale,
    }
    return store, f"Loaded {len(rainfall_df)} sites for {period}."


# --------------------------------------------------
# CALLBACK 2: update markers / overlay
# The map itself is NOT rebuilt, only the layer groups, so zoom and pan stay put.
# Each marker gets an id that includes the store version, so new data forces
# fresh markers (otherwise Leaflet can keep the old path colors).
# --------------------------------------------------
@dash.callback(
    Output("marker-layer", "children"),
    Output("interp-layer", "children"),
    Output("colorbar", "tickValues"),
    Output("colorbar", "tickText"),
    Output("colorbar", "style"),
    Input("rain-store", "data"),
    Input("parameter", "value"),
    Input("organizations", "value"),
    Input("show-interp", "value"),
)
def update_map(store, parameter, selected_orgs, show_interp):
    version = store.get("version", "none") if store else "none"

    # ---------- filter sites ----------
    display_sites = sites.copy()
    if parameter != "All":
        display_sites = display_sites[display_sites["parameter"] == parameter]
    if selected_orgs:
        display_sites = display_sites[display_sites["organization"].isin(selected_orgs)]
    display_sites = display_sites.copy()

    # ---------- merge rainfall (only meaningful for precipitation) ----------
    if parameter == "precipitation" and store and store.get("rainfall"):
        rainfall_df = pd.read_json(io.StringIO(store["rainfall"]), orient="records", dtype=False)
        rainfall_df["site_sql_id"] = rainfall_df["site_sql_id"].astype(str)
        display_sites = display_sites.merge(rainfall_df, on="site_sql_id", how="left")

    if "rainfall" not in display_sites.columns:
        display_sites["rainfall"] = np.nan
    display_sites["rainfall"] = pd.to_numeric(display_sites["rainfall"], errors="coerce")

    # ---------- interpolation overlay ----------
    interp_children = []
    if show_interp and parameter == "precipitation" and store and store.get("surface"):
        interp_children = [
            dl.ImageOverlay(
                url=store["surface"]["image"],
                bounds=store["surface"]["bounds"],
                opacity=0.5,
            )
        ]

    # ---------- color scale (shared with the interpolation surface) ----------
    scale = store.get("scale") if (store and parameter == "precipitation") else None
    norm = make_norm(scale) if scale else None

    def get_fill_color(rainfall):
        if pd.isna(rainfall) or norm is None:
            return NO_DATA_COLOR
        return to_hex(RAIN_CMAP(float(norm(max(float(rainfall), scale["vmin"])))))

    # ---------- markers ----------
    marker_children = []
    for _, row in display_sites.iterrows():
        rainfall = row["rainfall"]
        fill_color = get_fill_color(rainfall)
        marker_id = f"{row['site_sql_id']}|{version}"

        popup_lines = [
            html.B("Site: "), str(row["site_id"]), html.Br(),
            html.B("Organization: "), str(row.get("organization", "Unknown")), html.Br(),
        ]
        
        popup_lines += [
            html.Br(),
            html.A(
            "View Site Details",
            href=f"/site_details/{row['site_id']}",
            target="_blank",
        )
        ]

                
        if pd.notna(row.get("elevation")):
            popup_lines += [
                html.B("Elevation: "),
                f"{float(row['elevation']):.0f} ft",
                html.Br(),
            ]
        else:
            popup_lines += [
                html.B("Elevation: "),
                f"- no data -",
                html.Br(),
            ]
        if pd.isna(rainfall):
            popup_lines += [html.B("Rainfall: "), "No Data"]
        else:
            popup_lines += [html.B("Rainfall: "), f"{rainfall:.2f} in"]
            records = row.get("records")
            expected = row.get("expected_records")
            pct = row.get("pct_complete")
            if pd.notna(records) and pd.notna(expected) and pd.notna(pct):
                popup_lines += [
                    html.Br(), html.B("Records: "),
                    f"{int(records)} / {int(expected)} ({pct:.1f}%)",
                ]
        popup = dl.Popup(html.Div(popup_lines))
        location = [row["latitude"], row["longitude"]]

        if row.get("organization") == "NOAA":
            # square for NOAA
            size = 14
            marker_children.append(
                dl.DivMarker(
                    id=marker_id,
                    position=location,
                    iconOptions={
                        "className": "",
                        "html": (
                            f'<div style="width:{size}px;height:{size}px;background:{fill_color};'
                            f'border:2px solid #666666;box-sizing:border-box;"></div>'
                        ),
                        "iconSize": [size, size],
                        "iconAnchor": [size // 2, size // 2],
                    },
                    children=[popup],
                )
            )
        else:
            # circle for King County Gaging and anything else
            marker_children.append(
                dl.CircleMarker(
                    id=marker_id,
                    center=location,
                    radius=5,
                    color="#666666",
                    weight=2,
                    fillColor=fill_color,
                    fillOpacity=1,
                    children=[popup],
                )
            )

    # ---------- colorbar ----------
    if scale:
        tick_vals, tick_text = colorbar_ticks(scale)
        return marker_children, interp_children, tick_vals, tick_text, {}
    return marker_children, interp_children, [], [], {"display": "none"}


if __name__ == "__main__":
    app.run(debug=True) 
