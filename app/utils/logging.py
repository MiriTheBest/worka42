# app/utils/logging.py
import logging
import sys

logger = logging.getLogger("mcp")
if not logger.handlers:
    handler = logging.StreamHandler(sys.stderr)  # ensure logs go to stderr
    formatter = logging.Formatter("%(levelname)s:%(name)s:%(message)s")
    handler.setFormatter(formatter)
    logger.addHandler(handler)

logger.setLevel(logging.WARNING)
logger.propagate = False