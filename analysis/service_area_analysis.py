import sys
import os
import re
import arcpy
import numpy as np
from arcpy import env
from arcpy.sa import *
import logger

DATAPATH = os.environ["DATAPATH"]
GDB = os.environ["GDB"]
sScriptName = sys.argv[0]

# def CreateServiceAreaBuffers():
#     """
#     Creates service area buffers around each FloodNet sensor at 100m, 250m, and
#     500m distances.
#     """
#     try:
#         logger.info("\tCreating service area buffers around FloodNet sensors")
#         arcpy.env.workspace = GDB
#         sFloodNetSensors = os.path.join(GDB, "FloodNetMetadata")
#         for distance in [100, 250, 500]:
#             sBufferFC = os.path.join(GDB, f"FloodNet_Sensor_Buffer_{distance}m")
#             if arcpy.Exists(sBufferFC):
#                 logger.info(f"\t\t{distance}m buffer already exists; skipping")
#                 continue
#             arcpy.analysis.Buffer(sFloodNetSensors, sBufferFC, f"{distance} Meters", dissolve_option="ALL")
#             logger.info(f"\t\tCreated {distance}m buffer: {sBufferFC}")
#     except Exception as e:
#         logger.error(f"\tERROR in CreateServiceAreaBuffers: {e}")
#         raise