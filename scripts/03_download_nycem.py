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
import json

DATAPATH = os.environ["DATAPATH"]
GDB = os.environ["GDB"]
sScriptName = sys.argv[0]

arcpy.env.workspace = DATAPATH
arcpy.env.overwriteOutput = True
arcpy.env.outputCoordinateSystem = arcpy.SpatialReference(2263)
arcpy.env.outputZFlag = "Disabled"

def ExtractNYCEMData(sFileName, sName, data_url, geometry_type=None):
    """
    Downloads a missing NYCEM source file and creates its geodatabase dataset if needed.
    """
    try:
        logger.SetupLogging(f"\tStarting NYCEM data processing for {sName}.")
        sOutputPath = os.path.join(GDB, sName)
        file_extension = os.path.splitext(sFileName)[1].lower()
        if file_extension not in (".geojson", ".csv"):
            raise ValueError(f"Unsupported NYCEM source file type: {sFileName}")
        source_exists = os.path.isfile(sFileName)
        dataset_exists = arcpy.Exists(sOutputPath)
        if source_exists and dataset_exists:
            logger.SetupLogging(f"\t\tEverything is already present for {sName}; skipping.")
            return sOutputPath
        if not source_exists:
            if not data_url:
                raise ValueError(f"No download URL configured for {sFileName}")
            sSourceDirectory = os.path.dirname(os.path.abspath(sFileName))
            if not os.path.isdir(sSourceDirectory):
                raise FileNotFoundError(f"Existing NYCEM source directory not found: {sSourceDirectory}")
            response = requests.get(data_url, timeout=60)
            response.raise_for_status()
            if file_extension == ".csv":
                with open(sFileName, "wb") as output_file:
                    output_file.write(response.content)
            else:
                with open(sFileName, "w", encoding="utf-8") as output_file:
                    json.dump(response.json(), output_file, indent=4)
            logger.SetupLogging(f"\t\tNYCEM source downloaded to {sFileName}.")
        if not dataset_exists:
            if file_extension == ".csv":
                arcpy.conversion.TableToTable(sFileName, GDB, sName)
            else:
                if geometry_type not in ("POINT", "MULTIPOINT", "POLYLINE", "POLYGON"):
                    raise ValueError(f"Unsupported or missing geometry type for {sFileName}: {geometry_type}")
                arcpy.conversion.JSONToFeatures(sFileName, sOutputPath, geometry_type)
                arcpy.management.MakeFeatureLayer(sOutputPath, sName)
            logger.SetupLogging(f"\t\tOutput geodatabase dataset created: {sOutputPath}")
        return sOutputPath
    except Exception as e:
        logger.SetupLogging(f"\t ERROR: {e}")
        raise

if __name__ == "__main__":
    ExtractNYCEMData("FloodNetMetadata.geojson", "FloodNetMetadata", "https://data.cityofnewyork.us/resource/kb2e-tjy3.geojson", "POINT")