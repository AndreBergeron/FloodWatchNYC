import sys
import os
import glob
import arcpy
from arcpy import env
from arcpy.sa import *
import logger

DATAPATH = os.environ["DATAPATH"]
GDB = os.environ["GDB"]
sScriptName = sys.argv[0]

def DissolveFEMAFloodZones():
    """
    Dissolves FEMA flood hazard zones to create a single footprint of all
    flood hazard areas.
    """
    try:
        logger.info("\tDissolving FEMA flood zones to create a single footprint")
        arcpy.env.workspace = GDB
        sFloodHazardLayer = os.path.join(GDB, "Flood_Hazard_Clipped")
        setZones = {(r[0], r[1]) for r in arcpy.da.SearchCursor(sFloodHazardLayer, ["FLD_ZONE", "ZONE_SUBTY"])}
        for z in sorted(setZones, key=str):
            logger.info(f"\t\t{z}")
        sFEMAFootprint = os.path.join(GDB, "FEMA_Footprint")
        arcpy.management.RepairGeometry(sFloodHazardLayer)
        fema_sel = arcpy.management.SelectLayerByAttribute(sFloodHazardLayer, "NEW_SELECTION", "SFHA_TF = 'T'")
        arcpy.analysis.PairwiseDissolve(fema_sel, sFEMAFootprint)
    except Exception as e:
        logger.error(f"\tERROR in DissolveFEMAFloodZones: {e}")
        raise

def ImportStormwaterLayers():
    """
    Finds the current-sea-level stormwater flood layers across all geodatabases
    in the nycem data folder and copies them into the project GDB
    (reprojected to EPSG:2263 via env settings).
    """
    prev_ws = arcpy.env.workspace
    try:
        listSourceGDBs = glob.glob(os.path.join(DATAPATH, "nycem", "**", "*.gdb"), recursive=True)
        if not listSourceGDBs:
            raise FileNotFoundError(f"No .gdb found under {os.path.join(DATAPATH, 'nycem')}")
        logger.info(f"\t\tSearching {len(listSourceGDBs)} geodatabases for stormwater layers")
        for sTag in ["1_77", "2_13"]:
            listMatches = []
            for sSourceGDB in listSourceGDBs:
                arcpy.env.workspace = sSourceGDB
                for sFC in arcpy.ListFeatureClasses(f"*Stormwater*{sTag}*Current*"):
                    listMatches.append(os.path.join(sSourceGDB, sFC))
            if len(listMatches) != 1:
                raise ValueError(f"{sTag}: expected 1 match across source GDBs, found {listMatches}")
            sSourcePath = listMatches[0]
            sStormFC = os.path.basename(sSourcePath)
            sOutFC = os.path.join(GDB, sStormFC)
            if arcpy.Exists(sOutFC):
                logger.info(f"\t\t{sTag}: {sStormFC} already in project GDB; skipping")
                continue
            arcpy.conversion.ExportFeatures(sSourcePath, sOutFC)
            logger.info(f"\t\t{sTag}: imported {sSourcePath} -> {sOutFC}")

    except Exception as e:
        logger.error(f"\tERROR in ImportStormwaterLayers: {e}")
        raise
    finally:
        arcpy.env.workspace = prev_ws

def DetectStormwaterFloodingOutsideFEMA():
    """
    Erases the FEMA flood footprint from each current-sea-level stormwater
    scenario (1.77 in/hr and 2.13 in/hr) to isolate stormwater flooding
    outside FEMA flood zones.
    """
    prev_ws = arcpy.env.workspace
    try:
        logger.info("\tDetecting stormwater flooding outside FEMA flood zones")
        arcpy.env.workspace = GDB
        sFEMAFootprint = os.path.join(GDB, "FEMA_Footprint")
        if not arcpy.Exists(sFEMAFootprint):
            raise FileNotFoundError(f"FEMA footprint not found: {sFEMAFootprint}")
        listTags = ["1_77", "2_13"]
        for sTag in listTags:
            listMatches = arcpy.ListFeatureClasses(f"*Stormwater*{sTag}*")
            if len(listMatches) == 0:
                raise FileNotFoundError(f"{sTag}: no stormwater layer found matching '*Stormwater*{sTag}*'")
            if len(listMatches) > 1:
                raise ValueError(f"{sTag}: multiple layers matched {listMatches}; make the pattern more specific")
            sStormFC = listMatches[0]
            sStormPath = os.path.join(GDB, sStormFC)
            sOutFC = os.path.join(GDB, f"Storm_Outside_FEMA_{sTag}")
            logger.info(f"\t\t{sTag}: found {sStormFC}")
            if arcpy.Exists(sOutFC):
                logger.info(f"\t\t{sTag}: {sOutFC} already exists; skipping")
                continue
            logger.info(f"\t\t{sTag}: erasing FEMA footprint from {sStormFC}")
            arcpy.analysis.PairwiseErase(sStormPath, sFEMAFootprint, sOutFC)
            logger.info(f"\t\t{sTag}: done -> {sOutFC}")
    except Exception as e:
        logger.error(f"\tERROR in DetectStormwaterFloodingOutsideFEMA: {e}")
        raise
    finally:
        arcpy.env.workspace = prev_ws

def CalculateExposedPopulation():
    """
    Calculates the population exposed to flooding by intersecting FEMA flood zones
    """
    try:
        arcpy.env.workspace = GDB
        sTractsPath = os.path.join(GDB, "Census_Tracts_Joined")
        for i in ["1_77", "2_13"]:
            sStormFC = os.path.join(GDB, f"Storm_Outside_FEMA_{i}")
            sOutFC = os.path.join(GDB, f"Tract_Exposure_{i}")
            logger.info(f"\t\tRunning Tabulate Intersection tool to calculate flood area for tracts outside of FEMA zones for {i}")
            arcpy.analysis.TabulateIntersection(sTractsPath, "GEOID_TEXT", sStormFC, sOutFC)
            dictTracts = {row[0]: row[1] for row in arcpy.da.SearchCursor(sOutFC, ["GEOID_TEXT", "PERCENTAGE"])}
            if f"Population_Exposure_{i}" not in [f.name for f in arcpy.ListFields(sTractsPath)]:
                arcpy.management.AddField(sTractsPath, f"Population_Exposure_{i}", "DOUBLE")
            if f"Percent_Flooded_{i}" not in [f.name for f in arcpy.ListFields(sTractsPath)]:
                arcpy.management.AddField(sTractsPath, f"Percent_Flooded_{i}", "DOUBLE")
            nCountRowsRead = 0
            nTotalExposedPopulation = 0
            nMatched = 0
            with arcpy.da.UpdateCursor(sTractsPath, ["GEOID_TEXT", "Total_Estimated_Population", f"Population_Exposure_{i}", f"Percent_Flooded_{i}"]) as cursor:
                for row in cursor:
                    geoid = row[0]
                    if geoid in dictTracts:
                        nMatched += 1
                    total_pop = row[1] or 0
                    percent_flooded = dictTracts.get(geoid, 0)
                    exposed_pop = total_pop * (percent_flooded / 100)
                    row[2] = exposed_pop
                    row[3] = percent_flooded
                    cursor.updateRow(row)
                    nCountRowsRead += 1
                    nTotalExposedPopulation += exposed_pop
            logger.info(f"\t\t{i}: Total rows read: {nCountRowsRead}, Matched rows: {nMatched} of {len(dictTracts)}, Total exposed population calculated: {nTotalExposedPopulation}")
            # arcpy.Delete(cursors=[cursor])

    except Exception as e:
        logger.error(f"\tERROR in CalculateExposedPopulation: {e}")
        raise
    

