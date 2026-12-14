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
from arcpy import env
from arcpy.sa import *
from pathlib import Path
import logger
from importlib import import_module
from collections import defaultdict

DATAPATH = os.environ["DATAPATH"]
GDB = os.environ["GDB"]
sScriptName = sys.argv[0]

def CalculateFloodNetSensorStatistics():
    """
    Calculate flood depth statistics per FloodNet sensor (event count, mean,
    50th, 75th and 90th percentile maximum depth) and write them to the
    FloodNet_Sensor_Statistics point feature class in EPSG:2263.

    Sensors with no recorded flood events get Event_Count = 0 and null depth
    statistics, so they can be excluded from kriging.
    """
    prev_ws = arcpy.env.workspace
    try:
        logger.SetupLogging("\tBeginning FloodNet sensor statistics")
        arcpy.env.workspace = GDB
        def NormalizeId(value):
            return str(value).strip().lower()

        sFloodNetDataPath = os.path.join(GDB, "FloodNetDataCleaned")
        listFields = ["FloodNet_Street_Flooding_Events_Sensor_ID",
                      "FloodNet_Street_Flooding_Events_Maximum_Flood_Depth__inches_"]
        dictSensorDepths = defaultdict(list)
        iSkipped = 0

        logger.SetupLogging("\t\tReading flood event depths")
        with arcpy.da.SearchCursor(sFloodNetDataPath, listFields) as cursor:
            for sensor_id, depth in cursor:
                if sensor_id is None or depth is None:
                    iSkipped += 1
                    continue
                try:
                    depth = float(depth)
                except (ValueError, TypeError):
                    iSkipped += 1
                    continue
                if np.isfinite(depth):
                    dictSensorDepths[NormalizeId(sensor_id)].append(depth)
                else:
                    iSkipped += 1
        logger.SetupLogging(f"\t\tSensors with events: {len(dictSensorDepths)}, rows skipped: {iSkipped}")

        # 2. Calculate statistics per sensor
        logger.SetupLogging("\t\tCalculating statistics per sensor")
        dictSensorStatistics = {}
        for sKey, listDepths in dictSensorDepths.items():
            arrDepths = np.array(listDepths)
            dictSensorStatistics[sKey] = [
                len(arrDepths),
                float(round(np.median(arrDepths), 2)),
                float(round(np.percentile(arrDepths, 50), 2)),
                float(round(np.percentile(arrDepths, 75), 2)),
                float(round(np.percentile(arrDepths, 90), 2)),
            ]

        # 3. Create the sensor point layer (once) and make sure it's in 2263
        sSensorStatsPath = os.path.join(GDB, "FloodNet_Sensor_Statistics")
        sTempProjectionPath = os.path.join(GDB, "FloodNet_Sensor_Statistics_Temp")
        if not arcpy.Exists(sSensorStatsPath):
            logger.SetupLogging("\t\tCreating sensor statistics feature class from metadata")
            arcpy.management.CopyFeatures(os.path.join(GDB, "FloodNetMetadata"), sSensorStatsPath)

        if arcpy.Describe(sSensorStatsPath).spatialReference.factoryCode != 2263:
            logger.SetupLogging("\t\tProjecting sensor statistics feature class to 2263")
            if arcpy.Exists(sTempProjectionPath):
                arcpy.management.Delete(sTempProjectionPath)
            arcpy.management.Project(sSensorStatsPath, sTempProjectionPath,
                                     arcpy.SpatialReference(2263))
            arcpy.management.Delete(sSensorStatsPath)
            arcpy.management.Rename(sTempProjectionPath, sSensorStatsPath)

        # 4. Add statistic fields if missing
        dictFields = {
            "Event_Count": "LONG",
            "Median_Depth": "DOUBLE",
            "P50_Depth": "DOUBLE",
            "P75_Depth": "DOUBLE",
            "P90_Depth": "DOUBLE",
        }
        setExistingFields = {f.name for f in arcpy.ListFields(sSensorStatsPath)}
        for sFieldName, sFieldType in dictFields.items():
            if sFieldName not in setExistingFields:
                arcpy.management.AddField(sSensorStatsPath, sFieldName, sFieldType)

        # 5. Write statistics; sensors without events get 0 events and null depths
        logger.SetupLogging("\t\tPopulating statistics fields")
        listUpdateFields = ["sensor_id"] + list(dictFields)
        iMatched, iUnmatched = 0, 0
        with arcpy.da.UpdateCursor(sSensorStatsPath, listUpdateFields) as cursor:
            for row in cursor:
                listStats = dictSensorStatistics.get(NormalizeId(row[0]))
                if listStats:
                    row[1:] = listStats
                    iMatched += 1
                else:
                    row[1:] = [0, None, None, None, None]
                    iUnmatched += 1
                cursor.updateRow(row)

        logger.SetupLogging(f"\t\tSensors matched: {iMatched}, without events: {iUnmatched}, "
                    f"stat keys: {len(dictSensorStatistics)}")
        if iMatched < len(dictSensorStatistics):
            logger.SetupLogging(f"\t\t{len(dictSensorStatistics) - iMatched} sensors with events "
                           f"did not match any sensor_id in the metadata; check the ID fields")
        logger.SetupLogging("\tSensor statistics completed")

    except Exception as e:
        logger.SetupLogging(f"\tERROR in CalculateFloodNetSensorStatistics: {e}")
        raise
    finally:
        arcpy.env.workspace = prev_ws

def FloodNetSpatialKriging():
    sFloodDataStatisticsPath = os.path.join(GDB, "FloodNet_Sensor_Statistics")
    sTractsPath = os.path.join(GDB, "Census_Tracts")
    sOutputKrigingPath = os.path.join(GDB, "kriging_output")
    if arcpy.Describe(sFloodDataStatisticsPath).spatialReference.factoryCode != 2263:
        raise ValueError("FloodNet sensor statistics must be projected to WKID 2263 before kriging.")
    arcpy.CheckOutExtension("Spatial")
    with arcpy.EnvManager(outputCoordinateSystem=arcpy.SpatialReference(2263),
                          overwriteOutput=True,
                          mask=sTractsPath,
                          extent=sTractsPath):
        kModelOrdinary = arcpy.sa.KrigingModelOrdinary("SPHERICAL")
        outKriging = arcpy.sa.Kriging(sFloodDataStatisticsPath, "Median_Depth", kModelOrdinary, 100)
        outKriging.save(sOutputKrigingPath)