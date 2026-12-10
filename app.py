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

app = Dash(__name__, use_pages=True)

app.layout = html.Div([
    dash.page_container
])

if __name__ == "__main__":
    app.run(debug=True)