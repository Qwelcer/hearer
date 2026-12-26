import os
from pathlib import Path


PROJECT = Path(__file__).resolve().parent
ROOT = Path(os.environ["HEARER_DATA_DIR"]) if "HEARER_DATA_DIR" in os.environ else PROJECT
RESULTS = ROOT / "results"
MODEL_CACHE = ROOT / ".cache" / "gigaam"
