import dash
import dash_leaflet as dl
from dash import html
import pandas as pd
import rasterio

import rasterio
from rasterio.transform import array_bounds


from pathlib import Path

dash.register_page(
    __name__,
    path_template="/site_details/<site_id>"
)

PROJECT_DIR = Path(__file__).resolve().parents[1]
sites = pd.read_csv(PROJECT_DIR / "data" / "all_sites.csv")
DEM_PATH = PROJECT_DIR / "data" / "dem" / "wria_dem.tif"
HILLSHADE_PATH = PROJECT_DIR / "data" / "dem" / "hillshade.png"

# load dem metatdata
with rasterio.open(DEM_PATH) as src:

    DEM_BOUNDS = [
        [src.bounds.bottom, src.bounds.left],
        [src.bounds.top, src.bounds.right],
    ]

    DEM_CRS = src.crs


print("DEM CRS:", DEM_CRS)
def get_dem_elevation(lat, lon):

    try:

        with rasterio.open(DEM_PATH) as dem:

            value = next(dem.sample([(lon, lat)]))[0]

            if value is None or value <= -9999:
                return None

            return float(value) * 3.28084

    except Exception as e:
        print(e)
        return None

def layout(site_id=None, **kwargs):

    site = sites.loc[
        sites["site_id"].astype(str) == str(site_id)
    ]

    if site.empty:
        return html.H3("Site not found")

    site = site.iloc[0]

    lat = float(site["latitude"])
    lon = float(site["longitude"])
    dem_elevation = get_dem_elevation(lat, lon)
    return html.Div(
        [
            html.H1(site["site_id"]),

            dl.Map(
                center=[lat, lon],
                zoom=14,
                style={"height": "400px", "width": "100%"},
                children=[
                    #dl.TileLayer(),

                    #dl.ImageOverlay(
                    #    url="/assets/hillshade.png",
                    #    bounds=DEM_BOUNDS,
                    #    opacity=1,
                    #),
                    dl.TileLayer(
                        url="https://services.arcgisonline.com/ArcGIS/rest/services/Elevation/World_Hillshade/MapServer/tile/{z}/{y}/{x}",
                        attribution="Esri"
                    ),


                    dl.Marker(
    position=[lat, lon],
    children=[
        dl.Popup([
            html.B(site["site_id"]),
            html.Br(),
            f"Elevation: {dem_elevation:.0f} ft"
        ])
    ]
),
                ],
            ),

            html.Hr(),

            html.P(f"Organization: {site.get('organization')}"),
            html.P(f"Parameter: {site.get('parameter')}"),
            #html.P(f"Elevation: {site.get('elevation')} ft"),
            
            html.P(
                f"DEM Elevation: {dem_elevation:.0f} ft"
                if dem_elevation is not None
                else "DEM Elevation: No Data"
            ),

            html.P(f"Latitude: {lat}"),
            html.P(f"Longitude: {lon}"),

            html.H3("Metadata"),
            html.Pre(site.to_string())
        ],
        style={"padding": "20px"}
    )
