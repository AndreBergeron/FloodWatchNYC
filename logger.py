import logging
import sys
from pathlib import Path

LOG_LEVEL = logging.INFO   

def _get_logger():
    """
    Returns the shared "process" logger, configuring it on first use
    (file handler to process.log and console handler to stdout).
    """
    logger = logging.getLogger("process")
    if not logger.handlers:
        logger.setLevel(LOG_LEVEL)
        logger.propagate = False
        formatter = logging.Formatter(
            fmt="%(asctime)s | %(levelname)s | %(message)s",
            datefmt="%H:%M:%S"
        )
        file_handler = logging.FileHandler(
            Path(__file__).with_name("process.log"), mode="a", encoding="utf-8")
        file_handler.setFormatter(formatter)
        console_handler = logging.StreamHandler(sys.stdout)
        console_handler.setFormatter(formatter)
        logger.addHandler(file_handler)
        logger.addHandler(console_handler)
    return logger

def debug(message):
    """Logs a debug message."""
    _get_logger().debug(message)

def info(message):
    """Logs an informational message."""
    _get_logger().info(message)

def warning(message):
    """Logs a warning message."""
    _get_logger().warning(message)

def error(message):
    """Logs an error message."""
    _get_logger().error(message)

def critical(message):
    """Logs a critical message."""
    _get_logger().critical(message)