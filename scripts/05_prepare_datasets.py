import sys
import os
import uuid
import glob
import re
import arcpy
import pandas as pd
import numpy as np
import matplotlib.pyplot as plt
from pathlib import Path
import logger

DATAPATH = os.environ["DATAPATH"]
GDB = os.environ["GDB"]
sScriptName = sys.argv[0]

arcpy.env.workspace = DATAPATH
arcpy.env.overwriteOutput = True
arcpy.env.outputCoordinateSystem = arcpy.SpatialReference(2263)
arcpy.env.outputZFlag = "Disabled"

def ProcessCensusData():
    """
    Process census data.
    """
    try: 
        logger.SetupLogging("\tStarting census data processing.")
        for root, dirs, files in os.walk(DATAPATH):
                for dir in dirs:
                    data_path = os.path.join(root, dir)
                    sGeojsonPath = None
                    if dir.startswith("tiger_tracts"):
                        sDataPath = os.path.join(data_path, "tiger_tracts") 
                    elif dir.startswith("nycem"):
                        sDataPath = os.path.join(data_path, "nycem")
                    else:
                        continue
                    for file in glob.glob(os.path.join(sDataPath, "*.geojson")):
                        if "2020_Census_Tracts" in file:
                            sGeojsonPath = file
                            logger.SetupLogging(f"\t\tFound census geojson file: {sGeojsonPath}")
                        elif "Hurricane_Evacuation_Zones" in file:
                            sGeojsonPath = file
                            logger.SetupLogging(f"\t\tFound evacuation zones geojson file: {sGeojsonPath}")
                        elif "Hurricane_Evacuation_Centers" in file:
                            sGeojsonPath = file
                            logger.SetupLogging(f"\t\tFound evacuation centers geojson file: {sGeojsonPath}")
                        elif "New_York_City's_Flood_Vulnerability_Index" in file:
                            sGeojsonPath = file
                            logger.SetupLogging(f"\t\tFound flood vulnerability index geojson file: {sGeojsonPath}")
                        else:
                            continue
        def geojson_to_layer(sGeojsonPath, sOutputFCPath, sLayerName):
            logger.SetupLogging(f"\t\tCreating output feature class for {sLayerName}.")
            sGeomType = "POINT" if "Evacuation_Centers" in os.path.basename(str(sGeojsonPath)) else "POLYGON"
            arcpy.conversion.JSONToFeatures(str(sGeojsonPath), sOutputFCPath, sGeomType)
            arcpy.management.MakeFeatureLayer(sOutputFCPath, sLayerName)
            logger.SetupLogging(f"\t\tOutput feature class path: {sOutputFCPath}")
            return sLayerName

        dictDirectories = {
            "tiger_tracts": "NYC_Census_Tracts_Layer",
            "nycem": "NYC_Evacuation_Zones_Layer",
            "nycem": "NYC_Evacuation_Centers_Layer",
            "nycem": "NYC_Flood_Vulnerability_Index_Layer",
        }

        for sName, sLayerName in dictDirectories.items():
            listJson = glob.glob(os.path.join(DATAPATH, sName, "*.geojson"))
            if not listJson:
                raise FileNotFoundError(f"No .geojson found in {os.path.join(DATAPATH, sName)}")
            sFCPath = os.path.join(GDB, sName)
            geojson_to_layer(listJson[0], sFCPath, sLayerName)

        sCsvPath = os.path.join(DATAPATH, "census", "census_data.csv")
        sCensusTablePath = os.path.join(GDB, "Census_Data")
        logger.SetupLogging(f"\t\tCreating census data table from CSV: {sCsvPath}")
        arcpy.conversion.TableToTable(sCsvPath, GDB, "Census_Data")
        logger.SetupLogging(f"\t\tCensus data table created: {sCensusTablePath}")
        arcpy.management.AddField(sCensusTablePath, "GEOID_TEXT", "TEXT", field_length=11)
        arcpy.management.CalculateField(sCensusTablePath, "GEOID_TEXT", "str(!GEOID!).zfill(11)", "PYTHON3")
        logger.SetupLogging(f"\t\tAdded and calculated GEOID_TEXT field in census data table: {sCensusTablePath}")
        arcpy.management.AddJoin(
            in_layer_or_view="NYC_Census_Tracts_Layer",
            in_field="geoid",
            join_table=sCensusTablePath,
            join_field="GEOID_TEXT",
            join_type="KEEP_ALL"
        )
        sOutputJoinedFeatureClass = os.path.join(GDB, "Census_Tracts_Joined")
        arcpy.management.CopyFeatures("NYC_Census_Tracts_Layer", sOutputJoinedFeatureClass)
        logger.SetupLogging(f"\t\tJoined feature class created: {sOutputJoinedFeatureClass}")
    except Exception as e:
        logger.SetupLogging(f"\t ERROR: {e}")
        raise
    return None

def MosaicElevationData():
    """
    Mosaics elevation data from USGS DEM GeoTIFF files and calculates zonal statistics
    for census tracts.
    """
    try:
        logger.SetupLogging("\tStarting elevation data processing.")
        sUSGSDEMPath = os.path.join(DATAPATH, "usgs")
        listGeotiffs = glob.glob(os.path.join(sUSGSDEMPath, "*.tif"))
        if not arcpy.Exists(os.path.join(GDB, "USGS_DEM_Mosaic")):        
            arcpy.management.MosaicToNewRaster(
                input_rasters=listGeotiffs,
                output_location=GDB,
                raster_dataset_name_with_extension="USGS_DEM_Mosaic",
                coordinate_system_for_the_raster=arcpy.SpatialReference(2263),
                pixel_type="32_BIT_FLOAT",
                number_of_bands=1,
                mosaic_method="MEAN",
                mosaic_colormap_mode="FIRST"
            )
            logger.SetupLogging(f"\t\tMosaic raster created: {os.path.join(GDB, 'USGS_DEM_Mosaic.tif')}")
            arcpy.management.Clip(os.path.join(GDB, "USGS_DEM_Mosaic"), "#", os.path.join(GDB, "USGS_DEM_Clipped"), os.path.join(GDB, "Census_Tracts_Joined"), "#", "ClippingGeometry")
            logger.SetupLogging(f"\t\tClipped raster created: {os.path.join(GDB, 'USGS_DEM_Clipped.tif')}")
            arcpy.sa.ZonalStatisticsAsTable(in_zone_data=os.path.join(GDB, "Census_Tracts_Joined"), zone_field="GEOID", in_value_raster=os.path.join(GDB, "USGS_DEM_Clipped"), out_table=os.path.join(GDB, "Census_Tract_Elevation_Stats"), ignore_nodata="DATA", statistics_type="ALL")
            logger.SetupLogging(f"\t\tZonal statistics table created: {os.path.join(GDB, 'Census_Tract_Elevation_Stats')}")
            logger.SetupLogging(f"\tElevation data processing completed successfully.")
        else:
            logger.SetupLogging(f"\t\tMosaic raster already exists: {os.path.join(GDB, 'USGS_DEM_Mosaic.tif')}")
            logger.SetupLogging(f"\t\tClipped raster already exists: {os.path.join(GDB, 'USGS_DEM_Clipped.tif')}")
            logger.SetupLogging(f"\t\tZonal statistics table already exists: {os.path.join(GDB, 'Census_Tract_Elevation_Stats')}")
    except Exception as e:
        logger.SetupLogging(f"\t ERROR: {e}")
        raise
    return None

def ProcessEvacuationZones():
    """
    Processes evacuation zones data.
    """
    try:
        logger.SetupLogging("\tStarting evacuation zones processing.")
        sEvacuationZonesPath = os.path.join(GDB, "Evacuation_Zones")
        arcpy.management.MakeFeatureLayer(sEvacuationZonesPath, "Evacuation_Zones_Layer")
        sSqlExpression = "hurricane_ IN ('1', '2', '3', '4', '5', '6')"
        arcpy.management.SelectLayerByAttribute("Evacuation_Zones_Layer", "NEW_SELECTION", sSqlExpression)
        arcpy.management.CopyFeatures("Evacuation_Zones_Layer", os.path.join(GDB, "Valid_Evacuation_Zones"))
        logger.SetupLogging(f"\t\tValid evacuation zones created: {os.path.join(GDB, 'Valid_Evacuation_Zones')}")
    except Exception as e:
        logger.SetupLogging(f"\t ERROR: {e}")
        raise
    return None

def ProcessFloodHazardLayer():
    """
    Processes flood hazard layer data.
    """
    try:
        logger.SetupLogging("\tStarting flood hazard layer processing.")
        sFemaGdbs = glob.glob(os.path.join(DATAPATH, "fema", "*.gdb"))
        listFloodHazardPaths = [os.path.join(fema_gdb, "S_FLD_HAZ_AR") for fema_gdb in sFemaGdbs if arcpy.Exists(os.path.join(fema_gdb, "S_FLD_HAZ_AR"))]
        if len(listFloodHazardPaths) != 1:
            raise FileNotFoundError("Expected exactly one FEMA S_FLD_HAZ_AR feature class under " f"{os.path.join(DATAPATH, 'raw', 'fema')}; found {len(listFloodHazardPaths)}.")
        sFloodHazardPath = listFloodHazardPaths[0]
        sCensusTractsPath = os.path.join(GDB, "Census_Tracts_Joined")
        sClippedFloodHazardPath = os.path.join(GDB, "Flood_Hazard_Clipped")
        if not arcpy.Exists(sCensusTractsPath):
            raise FileNotFoundError(f"Census tract clip features not found: {sCensusTractsPath}")
        arcpy.analysis.Clip(in_features=sFloodHazardPath, clip_features=sCensusTractsPath, out_feature_class=sClippedFloodHazardPath)
        logger.SetupLogging(f"\t\tFlood hazard polygons clipped to census tracts: {sClippedFloodHazardPath}")
    except Exception as e:
        logger.SetupLogging(f"\t ERROR: {e}")
        raise
    return None

def JoinFloodNetData():
    """
    Joins FloodNet data to FloodNet metadata and creates a cleaned feature class.
    """
    try:
        logger.SetupLogging("\tStarting FloodNet Data Processing")
        arcpy.env.workspace = GDB
        sFloodNetDataPath = os.path.join(GDB, "FloodNet_Street_Flooding_Events")
        sFloodNetMetaDataPath = os.path.join(GDB, "FloodNetMetadata")
        sOutputJoinPath = os.path.join(GDB, "FloodNet_Joined")
        arcpy.management.MakeFeatureLayer(sFloodNetMetaDataPath, "FloodNetMetadata_Layer")
        logger.SetupLogging("\tJoining Floodnet Data to FloodNet Metadata")
        arcpy.management.AddJoin(
            in_layer_or_view="FloodNetMetadata_Layer",
            in_field="sensor_id",
            join_table=sFloodNetDataPath,
            join_field="Sensor_ID",
            join_type="KEEP_ALL",
            index_join_fields="INDEX_JOIN_FIELDS",
            join_operation="JOIN_ONE_TO_MANY"
        )
        arcpy.management.CopyFeatures("FloodNetMetadata_Layer", sOutputJoinPath)
        logger.SetupLogging("\tFinished joining data to new feature class")
        logger.SetupLogging("\tCleaning FloodNet Data and creating new featureclass")
        arcpy.management.MakeFeatureLayer(sOutputJoinPath, "FloodNet_Layer")
        arcpy.management.SelectLayerByAttribute("FloodNet_Layer", "NEW_SELECTION", "FloodNet_Street_Flooding_Events_Maximum_Flood_Depth__inches_ IS NOT NULL")
        sCleanedFloodNetDataPath = os.path.join(GDB, "FloodNetDataCleaned")
        arcpy.management.CopyFeatures("FloodNet_Layer",sCleanedFloodNetDataPath)
        logger.SetupLogging("\tFinished cleaning data and creating new feature class")
    except Exception as e:
        logger.SetupLogging(f"\t ERROR: {e}")
        raise
    return None

def ClipBuildingFootprints():
    """
    Clips building footprints to census tracts.
    """
    try:
        logger.SetupLogging("\tStarting Building Footprint Data Processing")
        arcpy.env.workspace = GDB
        sCensusTractsPath = os.path.join(GDB, "Census_Tracts_Joined")
        sBuildingFootprintPath = os.path.join(GDB, "NY_Structures")
        sClippedBuildingFootprintPath = os.path.join(GDB, "NY_Structures_Clipped")
        logger.SetupLogging(f"\t\tNYC building footprints clipping to census tracts: {sClippedBuildingFootprintPath}")
        arcpy.analysis.PairwiseClip(in_features=sBuildingFootprintPath, clip_features=sCensusTractsPath, out_feature_class=sClippedBuildingFootprintPath)
        logger.SetupLogging("\tFinished clipping NYC building footprints")
    except Exception as e:
        logger.SetupLogging(f"\t ERROR: {e}")
        raise

def CheckLayerProjection():
    """
    Checks the projection of all layers in the geodatabase and logs any that are not in the expected projection (NAD_1983_StatePlane_New_York_Long_Island_FIPS_3104_Feet).
    """
    try:
        logger.SetupLogging("\tStarting layer projection check.")
        arcpy.env.workspace = GDB
        listLayers = arcpy.ListFeatureClasses()
        for fc in listLayers:
            sr = arcpy.Describe(fc).spatialReference
            if sr.name == "Unknown":
                logger.SetupLogging(f"\t\t{fc}: no CRS defined")
            elif sr.factoryCode != 2263:
                logger.SetupLogging(f"\t\t{fc}: {sr.name} ({sr.factoryCode}), reprojecting to 2263")
                tmp_fc = f"{fc}_2263"
                arcpy.management.Project(fc, tmp_fc, arcpy.SpatialReference(2263))
                arcpy.management.Delete(fc)
                arcpy.management.Rename(tmp_fc, fc)
                logger.SetupLogging(f"\t\t{fc}: reprojected")
            else:
                logger.SetupLogging(f"\t\t{fc}: OK")
        logger.SetupLogging("\tLayer projection check completed.")
    except Exception as e:
        logger.SetupLogging(f"\t ERROR: {e}")
        raise
    return

if __name__ == "__main__":
    ProcessCensusData()
    MosaicElevationData()
    ProcessEvacuationZones()
    ProcessFloodHazardLayer()
    JoinFloodNetData()
    CheckLayerProjection()