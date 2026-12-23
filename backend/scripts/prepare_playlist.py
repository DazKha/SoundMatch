from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.library import DB_PATH, library_stats
from scripts.import_directory import import_directory


def reset_project_data(database: Path, source: Path) -> None:
    data_dir = Path(__file__).resolve().parents[1] / "data"
    target_dir = database.parent
    audio_dir = target_dir / "audio"
    source = source.resolve()
    for protected in (data_dir.resolve(), audio_dir.resolve()):
        if source == protected or protected in source.parents or source in protected.parents:
            raise ValueError(f"Refusing to remove project data because the source overlaps it: {source}")

    shutil.rmtree(audio_dir, ignore_errors=True)
    for suffix in ("", "-wal", "-shm"):
        Path(f"{database}{suffix}").unlink(missing_ok=True)
    # Evaluation may also contain original browser microphone recordings.
    evaluation_dir = target_dir / "evaluation"
    for pattern in ("summary-*.json", "results-*.csv", "scores-*.csv", "thresholds*.json"):
        for artifact in evaluation_dir.glob(pattern):
            if artifact.is_file():
                artifact.unlink()
    shutil.rmtree(target_dir / "import_reports", ignore_errors=True)


def main() -> int:
    parser = argparse.ArgumentParser(description="Replace local SoundMatch data with one supplied playlist folder.")
    parser.add_argument("--directory", type=Path, required=True, help="Folder containing the source audio files")
    parser.add_argument("--database", type=Path, default=DB_PATH)
    parser.add_argument("--reset", action="store_true", help="Delete old indexed audio, DB, and generated evaluation summaries first")
    args = parser.parse_args()
    source = args.directory.expanduser().resolve()
    if not source.is_dir():
        parser.error(f"Source directory not found: {source}")
    if args.reset:
        reset_project_data(args.database.expanduser().resolve(), source)
    report = import_directory(source, db_path=args.database.expanduser().resolve())
    result = {"import_report": report, "library_stats": library_stats(args.database.expanduser().resolve())}
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 1 if report["errors"] or report["unmatched_files"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
