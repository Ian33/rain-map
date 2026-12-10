import requests
import geopandas as gpd
from pathlib import Path

# -----------------------------------
# INPUTS
# -----------------------------------
shapefile = r"data\gis_data\WRIA_boundaries_derived_from_terrain_data.shp"
output_dem = r"data\dem\wria_dem.tif"

# -----------------------------------
# LOAD WRIA
# -----------------------------------
gdf = gpd.read_file(shapefile)

if gdf.crs is None:
    raise ValueError("Shapefile has no CRS")

gdf = gdf.to_crs(4326)

# dissolve all WRIAs into one polygon
boundary = gdf.dissolve()

xmin, ymin, xmax, ymax = boundary.total_bounds

print("Extent:")
print(xmin, ymin, xmax, ymax)

# -----------------------------------
# USGS 3DEP DEM
# -----------------------------------
url = "https://elevation.nationalmap.gov/arcgis/rest/services/3DEPElevation/ImageServer/exportImage"

params = {
    "bbox": f"{xmin},{ymin},{xmax},{ymax}",
    "bboxSR": 4326,
    "imageSR": 4326,
    "format": "tiff",
    "pixelType": "F32",
    "f": "image",
}

Path(output_dem).parent.mkdir(parents=True, exist_ok=True)

r = requests.get(url, params=params, stream=True)
r.raise_for_status()

with open(output_dem, "wb") as f:
    for chunk in r.iter_content(65536):
        f.write(chunk)

print(f"Saved DEM: {output_dem}")


from matplotlib.colors import LightSource
import rasterio
import matplotlib.pyplot as plt

with rasterio.open(r"data\dem\wria_dem.tif") as src:

    dem = src.read(1)

    ls = LightSource(azdeg=315, altdeg=45)

    hillshade = ls.hillshade(
        dem,
        vert_exag=1,
        dx=10,
        dy=10
    )

    plt.imsave(
        "data/dem/hillshade.png",
        hillshade,
        cmap="gray"
    )
