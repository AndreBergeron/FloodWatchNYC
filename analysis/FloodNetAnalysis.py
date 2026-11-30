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

def Calculate75thPercentileFloodNet():
    """
    Calculate 75th percentile flood depth values per sensor
    """
    try:
        logger.SetupLogging("\tBeginning percentile calculation")
        arcpy.env.workspace = GDB
        sFloodNetDataPath = os.path.join(GDB, "FloodNetDataCleaned")
        listFields = ["FloodNet_Street_Flooding_Events_Sensor_ID", "FloodNet_Street_Flooding_Events_Maximum_Flood_Depth__inches_"]
        dictSensorDepths = defaultdict(list)
        logger.SetupLogging("\t\tCreating 75th percentile field")
        with arcpy.da.SearchCursor(sFloodNetDataPath, listFields) as cursor:
            for sensor_id, depth in cursor:
                if sensor_id is not None and depth is not None:
                    try:
                        depth = float(depth)
                        if np.isfinite(depth):
                            dictSensorDepths[sensor_id].append(depth)
                    except (ValueError, TypeError):
                        continue
        # Calculate the 75th percentile for each sensor
        logger.SetupLogging("Calculating Statistics per sensor")
        dictSensorStatistics = {}
        for sensor_id, depths in dictSensorDepths.items():
            dictSensorStatistics[sensor_id] = {
                "Event_Count": len(depths),
                "Mean_Depth": np.mean(depths),
                "P50_Depth": np.percentile(depths, 50),
                "P75_Depth": np.percentile(depths, 75),
                "P90_Depth": np.percentile(depths, 90)
            }
        # Update the joined feature class
        sSensorStatsPath = os.path.join(GDB, "FloodNet_Sensor_Statistics")
        sTempProjectionPath = os.path.join(GDB, "FloodNet_Sensor_Statistics_Temp")
        logger.SetupLogging("\t\tCreating new table and adding fields")
        if not arcpy.Exists(sSensorStatsPath):
            arcpy.management.CopyFeatures(os.path.join(GDB, "FloodNetMetadata"), sSensorStatsPath)
        logger.SetupLogging("\t\tProjecting sensor statistics feature class")
        if arcpy.Exists(sTempProjectionPath):
            arcpy.management.Delete(sTempProjectionPath)
        arcpy.management.Project(
            in_dataset=sSensorStatsPath,
            out_dataset=sTempProjectionPath,
            out_coor_system=arcpy.SpatialReference(2263)
        )
        arcpy.management.Delete(sSensorStatsPath)
        arcpy.management.Rename(sTempProjectionPath, sSensorStatsPath)
        dictFields = {
            "Event_Count": "LONG",
            "Mean_Depth": "DOUBLE",
            "P50_Depth": "DOUBLE",
            "P75_Depth": "DOUBLE",
            "P90_Depth": "DOUBLE"
        }
        setExistingFields = {field.name for field in arcpy.ListFields(sSensorStatsPath)}
        for sFieldName, sFieldType in dictFields.items():
            if sFieldName not in setExistingFields:
                arcpy.management.AddField(sSensorStatsPath, sFieldName, sFieldType)
        logger.SetupLogging("\t\tPopulating field with statistics values")
        listUpdateFields = [
            "sensor_id",
            "Event_Count",
            "Mean_Depth",
            "P50_Depth",
            "P75_Depth",
            "P90_Depth"
        ]
        with arcpy.da.UpdateCursor(sSensorStatsPath, listUpdateFields) as cursor:
            for row in cursor:
                sensor_id = row[0]
                if sensor_id in dictSensorStatistics:
                    stats = dictSensorStatistics[sensor_id]
                    row[1] = stats["Event_Count"]
                    row[2] = stats["Mean_Depth"]
                    row[3] = stats["P50_Depth"]
                    row[4] = stats["P75_Depth"]
                    row[5] = stats["P90_Depth"]
                    cursor.updateRow(row)
        logger.SetupLogging("\t\tSensor statistics completed!")
    except Exception as e:
        logger.SetupLogging(f"\t ERROR: {e}")
        raise
    return None

def FloodNetSpatialKriging():
    sFloodDataStatisticsPath = os.path.join(GDB, "FloodNet_Sensor_Statistics")
    sOutputKrigingPath = os.path.join(GDB, "kriging_output")
    if arcpy.Describe(sFloodDataStatisticsPath).spatialReference.factoryCode != 2263:
        raise ValueError("FloodNet sensor statistics must be projected to WKID 2263 before kriging.")
    with arcpy.EnvManager(outputCoordinateSystem=arcpy.SpatialReference(2263), overwriteOutput=True):
        kModelOrdinary = arcpy.sa.KrigingModelOrdinary("SPHERICAL")
        sOutKriging = arcpy.sa.Kriging(sFloodDataStatisticsPath, "P75_Depth", kModelOrdinary, 100)
        sOutKriging.save(sOutputKrigingPath)
    return None