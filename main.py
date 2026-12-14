import sys
import os
import uuid
import glob
import re
import arcpy
import pandas as pd
import numpy as np
import matplotlib.pyplot as plt
import sqlite3
import requests
from pathlib import Path
import logger
from importlib import import_module

DATAPATH = os.environ["DATAPATH"]
GDB = os.environ["GDB"]
sScriptName = sys.argv[0]

arcpy.env.workspace = GDB
arcpy.env.overwriteOutput = True
arcpy.env.outputCoordinateSystem = arcpy.SpatialReference(2263)

if not DATAPATH or not os.path.isdir(DATAPATH):
    raise FileNotFoundError("DATAPATH is missing or invalid")

if not GDB or not arcpy.Exists(GDB):
    raise FileNotFoundError("GDB is missing or does not exist")

dictDataAPISources = {
    "Hurricane_Evacuation_Centers_20261122.geojson": "https://data.cityofnewyork.us/resource/p5md-weyf.geojson",
    "Hurricane_Evacuation_Zones_20261121.geojson": "https://data.cityofnewyork.us/resource/epne-qv9x.geojson",
    "New_York_City's_Flood_Vulnerability_Index_20261122.geojson": "https://data.cityofnewyork.us/resource/mrjc-v9pm.geojson",
    "FloodNetMetadata.geojson": "https://data.cityofnewyork.us/resource/kb2e-tjy3.geojson",
    "FloodNetData.csv": "https://data.cityofnewyork.us/resource/aq7i-eu5q.csv"
}

NYCEM_DATASETS = [
    ("FloodNetMetadata.geojson", "FloodNetMetadata", "POINT", ("FloodNetMetadata",)),
    ("FloodNetData.csv", "FloodNet_Street_Flooding_Events", None, ("FloodNetData", "FloodNet_Street_Flooding_Events"),),
    ("Hurricane_Evacuation_Centers_20261122.geojson", "Evacuation_Centers", "POINT", ("Hurricane_Evacuation_Centers",),),
    ("Hurricane_Evacuation_Zones_20261121.geojson", "Evacuation_Zones", "POLYGON", ("Hurricane_Evacuation_Zones",),),
    ("New_York_City's_Flood_Vulnerability_Index_20261122.geojson", "Flood_Vulnerability_Index", "POLYGON", ("Flood_Vulnerability_Index",),),
]

def NormalizeName(value):
    return re.sub(r"[^a-z0-9]", "", value.lower())

def InitiateProcess():
    """
    Ensures NYCEM source files and their geodatabase datasets are present.
    """
    try: 
        logger.info("""############### Starting the FloodWatchNYC process ###############\n""")
        fema_module = import_module("scripts.01_download_fema")
        usgs_module = import_module("scripts.02_download_usgs")
        nycem_module = import_module("scripts.03_download_nycem")
        census_module = import_module("scripts.04_download_census")
        prepare_datasets_module = import_module("scripts.05_prepare_datasets")
        # flood_analysis_module = import_module("scripts.06_run_flood_analysis")
        floodnet_analysis_module = import_module("analysis.FloodNetAnalysis")
        flood_exposure_module = import_module("analysis.flood_exposure")
        fema_module.DownloadBuildingFootprints()
        # usgs_module.download_usgs_dem()
        listAvailableSourceFiles = []
        for root, _, files in os.walk(DATAPATH):
            for file in files:
                if file.lower().endswith((".geojson", ".csv")):
                    listAvailableSourceFiles.append(os.path.join(root, file))
        for file_name, dataset_name, geometry_type, name_aliases in NYCEM_DATASETS:
            listMatchingSources = [path for path in listAvailableSourceFiles if any(NormalizeName(alias) in NormalizeName(os.path.basename(path)) for alias in name_aliases)]
            exact_source = next((path for path in listMatchingSources if os.path.basename(path).lower() == file_name.lower()),None)
            sFilePath = exact_source or (max(listMatchingSources, key=os.path.getmtime) if listMatchingSources else os.path.join(DATAPATH, "raw", "nycem", file_name))
            sGDBDatasetPath = os.path.join(GDB, dataset_name)
            source_exists = os.path.isfile(sFilePath)
            dataset_exists = arcpy.Exists(sGDBDatasetPath)
            if source_exists and dataset_exists:
                logger.info(f"\t\t{dataset_name}: source file and geodatabase dataset already exist; skipping.")
                continue
            logger.info(f"\t\t{dataset_name}: "f"source file {'exists' if source_exists else 'is missing'}; "f"geodatabase dataset {'exists' if dataset_exists else 'is missing'}.")
            nycem_module.ExtractNYCEMData(sFilePath, dataset_name, dictDataAPISources[file_name], geometry_type,)
            if not os.path.isfile(sFilePath):
                raise FileNotFoundError(f"NYCEM source file was not created: {sFilePath}")
            if not arcpy.Exists(sGDBDatasetPath):
                raise RuntimeError(f"NYCEM geodatabase dataset was not created: {sGDBDatasetPath}")
        logger.info("All NYCEM source files and geodatabase datasets are present.")
        census_module.DownloadCensusData()

        # Prepare datasets for analysis
        prepare_datasets_module.ProcessCensusData()
        prepare_datasets_module.MosaicElevationData()
        prepare_datasets_module.ProcessEvacuationZones()
        prepare_datasets_module.ProcessFloodHazardLayer()
        prepare_datasets_module.JoinFloodNetData()
        prepare_datasets_module.ClipBuildingFootprints()
        prepare_datasets_module.CheckLayerProjection()

        # Analysis
        floodnet_analysis_module.CalculateFloodNetSensorStatistics()
        floodnet_analysis_module.FloodNetSpatialKriging()

        flood_exposure_module.DissolveFEMAFloodZones()
        flood_exposure_module.ImportStormwaterLayers()
        flood_exposure_module.DetectStormwaterFloodingOutsideFEMA()
        logger.info("############### Finished the FloodWatchNYC process ###############")
    except Exception as e:
        logger.error(f"\t ERROR: {e}")
        raise
    return

if __name__ == "__main__":
    InitiateProcess()