import sys
import os
import io
import uuid
import glob
import re
import arcpy
import pandas as pd
import numpy as np
import matplotlib.pyplot as plt
import requests
import logger
from pathlib import Path
import zipfile
import requests

DATAPATH = os.environ["DATAPATH"]
GDB = os.environ["GDB"]
sScriptName = sys.argv[0]

arcpy.env.workspace = os.getcwd()
arcpy.management.ClearWorkspaceCache()
arcpy.env.overwriteOutput = True
arcpy.env.outputCoordinateSystem = arcpy.SpatialReference(4326)

"""Download FEMA NFHL Flood Hazard Zones (layer 28) for NYC via the REST service."""

FEMAPATH = Path("data/fema")

def DownloadBuildingFootprints():
    sDataUrl = "https://gis.fema.gov/USA_STRUCTURES/Zipped/NY_Structures_20260913.zip"
    sZipPath = FEMAPATH / Path(sDataUrl).name
    sExtractDir = FEMAPATH / sZipPath.stem
    prev_ws = arcpy.env.workspace
    try:
        if not sZipPath.exists():
            sTempPath = sZipPath.with_suffix(".part")
            with requests.get(sDataUrl, stream=True, timeout=60) as r:
                r.raise_for_status()
                with open(sTempPath, "wb") as f:
                    for chunk in r.iter_content(chunk_size=1 << 20):
                        f.write(chunk)
            sTempPath.rename(sZipPath)
        else:
            logger.SetupLogging(f"Using cached {sZipPath}")
        if not zipfile.is_zipfile(sZipPath):
            sZipPath.unlink()
            raise ValueError(f"{sZipPath} is corrupt; deleted it, re-run to download again")
        if not sExtractDir.exists():
            with zipfile.ZipFile(sZipPath) as zf:
                zf.extractall(sExtractDir)
        gdbs = glob.glob(str(sExtractDir / "**" / "*.gdb"), recursive=True)
        if not gdbs:
            raise FileNotFoundError(f"No .gdb found in {sExtractDir}")
        arcpy.env.workspace = gdbs[0]
        for fc in arcpy.ListFeatureClasses():
            out_fc = os.path.join(GDB, fc)
            if arcpy.Exists(out_fc):
                logger.SetupLogging(f"{out_fc} already exists, skipping")
                continue
            arcpy.conversion.ExportFeatures(fc, out_fc)
            logger.SetupLogging(f"Copied {fc} -> {out_fc}")
        return sExtractDir
    except Exception as e:
        logger.SetupLogging(f"Building footprint import failed: {e}")
        raise
    finally:
        arcpy.env.workspace = prev_ws

if __name__ == "__main__":
    DownloadBuildingFootprints()