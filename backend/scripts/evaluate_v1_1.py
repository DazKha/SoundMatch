from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.evaluation import run_dataset_evaluation, run_v11_benchmarks
from app.library import DB_PATH


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Run seeded V1.1 collection benchmarks.")
    parser.add_argument("--dataset", choices=("generated", "real-world-licensed", "combined", "all"), default="all")
    parser.add_argument("--database", type=Path, default=DB_PATH)
    args = parser.parse_args()
    result = (run_v11_benchmarks(args.database) if args.dataset == "all"
              else run_dataset_evaluation(args.database, args.dataset))
    print(json.dumps(result, indent=2))
