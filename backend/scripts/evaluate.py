from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.evaluation import run_evaluation

if __name__ == "__main__":
    summary = run_evaluation()
    print(json.dumps(summary, indent=2))
