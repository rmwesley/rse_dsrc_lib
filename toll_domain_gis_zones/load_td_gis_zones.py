import json
import pathlib

import shapefile

from ..globals import DATA_DIR, SETTINGS_DIR, TD_ZONES_DIR

with ( SETTINGS_DIR / "td_gis_config.json" ).open('r') as json_file:
    td_gis_config = json.load(json_file)
    shapefiles_filename_stem = td_gis_config['shapefiles_filename_stem']
    td_zones_shp_path = DATA_DIR / shapefiles_filename_stem     # relative to the data folder

def convert_shapefiles_to_geojson(shapefile_reader:shapefile.Reader):
    geo_json_feature_list = []
    for shape_record in shapefile_reader.iterShapeRecords():
        geo_json_feature = {
            "type": "Feature",
            "geometry": shape_record.shape.__geo_interface__,
            "properties": shape_record.record.as_dict(),
        }
        geo_json_feature_list.append(geo_json_feature)

    geo_json_data = {
        "type": "FeatureCollection",
        "features": geo_json_feature_list
    }
    return geo_json_data

def read_shapefiles_from_config_and_convert_to_geojson():
    shapefile_reader = shapefile.Reader(td_zones_shp_path)

    return convert_shapefiles_to_geojson(shapefile_reader)

def regenerate_td_zones_geojson_file():
    td_zones_geojson_data = read_shapefiles_from_config_and_convert_to_geojson()

    with (TD_ZONES_DIR / "td_zones_geojson.json").open("w") as geo_json_file:
        json.dump(td_zones_geojson_data, geo_json_file, indent=2)

if __name__ == '__main__':
    regenerate_td_zones_geojson_file()