import logging
import sys
from pathlib import Path
import time

def SetupLogging(message):
    """
    Sets up logging for the process.
    """
    try:
        logger = logging.getLogger("process")
        start_time = time.perf_counter()
        if not logger.handlers:
            logger.setLevel(logging.INFO)
            logger.propagate = False

            formatter = logging.Formatter(
                fmt="%(asctime)s | %(levelname)s | %(message)s",
                datefmt="%H:%M:%S",
            )
            file_handler = logging.FileHandler(
                Path(__file__).with_name("process.log"),
                mode="a",
                encoding="utf-8",
            )
            file_handler.setFormatter(formatter)
            console_handler = logging.StreamHandler(sys.stdout)
            console_handler.setFormatter(formatter)

            logger.addHandler(file_handler)
            logger.addHandler(console_handler)

        logger.info("Process initiated: %s", message)

        end_time = time.perf_counter()
        runtime = end_time - start_time

        # logger.info(f"Total execution time: {runtime:.2f} seconds")

    except Exception as e:
        print(f"This is an error: {e}")

    return None
