from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.evaluation import run_v11_benchmarks

if __name__ == "__main__":
    print(json.dumps(run_v11_benchmarks(), indent=2))
