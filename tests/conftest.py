import os
import sys
from pathlib import Path

os.environ.setdefault("TRIAGE_MOCK", "1")      # tests never call the API
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
