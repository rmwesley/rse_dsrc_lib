from fastapi import FastAPI, staticfiles

from ..toll_domain_gis_zones import load_td_gis_zones
from ..globals import TD_ZONES_DIR

td_zones_app = FastAPI(title="Toll Domain Zones Interface")

@td_zones_app.post("/regenerate_td_zones_geojson_file")
async def regenerate_td_zones_geojson_file():
    """Regenerate Toll Domain Zones geoJSON file from stored Shapefiles"""
    load_td_gis_zones.regenerate_td_zones_geojson_file()
    return 'Toll Domain Zones geoJSON file updated!!'

td_zones_app.mount("/td_zones_files", staticfiles.StaticFiles(directory=TD_ZONES_DIR))