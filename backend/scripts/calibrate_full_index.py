from __future__ import annotations

import argparse
import csv
import hashlib
import json
import sys
from collections.abc import Sequence
from pathlib import Path
from time import perf_counter

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.audio import SAMPLE_RATE, decode_audio
from app.evaluation import _clip, _separated_starts, _start
from app.fingerprint import make_fingerprints
from app.library import DB_PATH, DATA_DIR, MATCHER_VERSION, active_thresholds, list_tracks, match_fingerprints

RESULT_DIR = DATA_DIR / "evaluation"
QUERY_SECONDS = 12.0


def _paths(values: list[Path], label: str) -> list[Path]:
    paths = [path.expanduser().resolve() for path in values]
    if not paths:
        raise ValueError(f"Provide at least one {label} recording")
    for path in paths:
        if not path.is_file():
            raise FileNotFoundError(f"{label} recording does not exist: {path}")
    digests = [hashlib.sha256(path.read_bytes()).hexdigest() for path in paths]
    if len(set(digests)) != len(digests):
        raise ValueError(f"The {label} set contains duplicate audio files")
    return paths


def _unknown_items(paths: list[Path], *, clips_per_file: int, seed: int,
                   group: str) -> list[dict]:
    items = []
    for index, path in enumerate(paths):
        samples = decode_audio(path)
        duration = samples.size / SAMPLE_RATE
        if duration < QUERY_SECONDS + 0.5:
            raise ValueError(f"Unknown recording must be at least {QUERY_SECONDS + 0.5:.1f} seconds: {path}")
        starts = _separated_starts(duration, QUERY_SECONDS, seed + index * 137,
                                   clips_per_file)
        if len(starts) != clips_per_file:
            raise ValueError(f"Could not select separated query excerpts from {path}")
        for clip_index, start in enumerate(starts):
            items.append({
                "samples": _clip(samples, start, QUERY_SECONDS),
                "target": None,
                "target_title": "unknown",
                "recording": path.name,
                "start_seconds": round(start, 3),
                "group": group,
                "clip_index": clip_index,
            })
    return items


def _known_items(database: Path, *, seed: int) -> tuple[list[dict], list[dict]]:
    tracks = list_tracks(db_path=database)
    if len(tracks) != 33:
        raise ValueError(f"Expected the 33-track application index, found {len(tracks)}")
    calibration, final = [], []
    for index, track in enumerate(tracks):
        samples = decode_audio(track["audio_path"])
        duration = samples.size / SAMPLE_RATE
        final_start = _start(duration, QUERY_SECONDS, seed + 80_000 + index * 109 + 3_000)
        starts = _separated_starts(duration, QUERY_SECONDS, seed + index * 101 + 301,
                                   4, [final_start])
        if len(starts) != 4:
            raise ValueError(f"Could not separate known calibration clips for {track['title']}")
        for clip_index, start in enumerate(starts):
            calibration.append({
                "samples": _clip(samples, start, QUERY_SECONDS),
                "target": track["id"],
                "target_title": track["title"],
                "recording": track["title"],
                "start_seconds": round(start, 3),
                "group": "known",
                "clip_index": clip_index,
            })
        final.append({
            "samples": _clip(samples, final_start, QUERY_SECONDS),
            "target": track["id"],
            "target_title": track["title"],
            "recording": track["title"],
            "start_seconds": round(final_start, 3),
            "group": "known",
            "clip_index": 0,
        })
    return calibration, final


def _evidence(items: list[dict], database: Path) -> list[dict]:
    results = []
    for item in items:
        started = perf_counter()
        fingerprints, _ = make_fingerprints(item["samples"])
        result = match_fingerprints(fingerprints, database, min_votes=0,
                                    min_coverage=0, min_margin=0)
        top = (result.get("candidates") or [None])[0]
        results.append({
            "target": item["target"],
            "target_title": item["target_title"],
            "recording": item["recording"],
            "start_seconds": item["start_seconds"],
            "group": item["group"],
            "clip_index": item["clip_index"],
            "top_id": top["track"]["id"] if top else None,
            "top_title": top["track"]["title"] if top else "",
            "votes": top["votes"] if top else 0,
            "distinct_query_fingerprints": top["distinct_query_fingerprints"] if top else 0,
            "query_fingerprints": len(fingerprints),
            "offset_seconds": top["offset_seconds"] if top else None,
            "latency_ms": round((perf_counter() - started) * 1000, 1),
            "coverage": top["coverage"] if top else 0.0,
            "vote_coverage": top["vote_coverage"] if top else 0.0,
            "margin": result.get("margin", 0.0),
            "runner_up_votes": result.get("runner_up_votes", 0),
        })
    return results


def _score(rows: Sequence[dict], thresholds: dict, *, coverage_field: str) -> dict:
    known = [row for row in rows if row["target"] is not None]
    unknown = [row for row in rows if row["target"] is None]
    top1 = sum(row["top_id"] == row["target"] for row in known)
    accepted = [row for row in rows if row["top_id"] is not None
                and row["votes"] >= thresholds["min_votes"]
                and row[coverage_field] >= thresholds["min_coverage"]
                and row["margin"] >= thresholds["min_margin"]]
    accepted_known = [row for row in accepted if row["target"] is not None]
    correct_known = sum(row["top_id"] == row["target"] for row in accepted_known)
    wrong_known = len(accepted_known) - correct_known
    false_accepts = sum(row["target"] is None for row in accepted)
    return {
        "known_count": len(known),
        "top1_correct": top1,
        "top1_ranking_accuracy": top1 / max(1, len(known)),
        "known_accepted": len(accepted_known),
        "known_correct_accepted": correct_known,
        "known_wrong_accepted": wrong_known,
        "rejected_known": len(known) - correct_known - wrong_known,
        "accepted_known_accuracy": correct_known / max(1, len(known)),
        "accepted_known_precision": correct_known / max(1, len(accepted_known)),
        "unknown_count": len(unknown),
        "accepted_unknown": false_accepts,
        "unknown_false_accepts": false_accepts,
        "unknown_false_accept_rate": false_accepts / max(1, len(unknown)),
        "unknown_rejected": len(unknown) - false_accepts,
        "rejected_unknown": len(unknown) - false_accepts,
    }


def _tune(rows: list[dict], microphone_rows: tuple[dict, ...] = ()) -> dict:
    best = None
    unknown_count = sum(row["target"] is None for row in rows)
    max_unknown_false_accepts = max(1, int(unknown_count * 0.05))
    for votes in (16, 24, 32, 48, 64, 96, 128, 160, 192, 256, 384, 512):
        for coverage_percent in range(1, 31):
            coverage = coverage_percent / 100
            for margin_percent in range(10, 81):
                margin = margin_percent / 100
                candidate = {"min_votes": votes, "min_coverage": coverage,
                             "min_margin": margin}
                score = _score(rows, candidate, coverage_field="coverage")
                mic = _score(microphone_rows, candidate, coverage_field="coverage")
                if (score["unknown_false_accepts"] > max_unknown_false_accepts
                        or score["known_wrong_accepted"] or mic["known_wrong_accepted"]):
                    continue
                key = (mic["known_correct_accepted"], score["known_correct_accepted"],
                       -score["unknown_false_accepts"], -votes, -coverage, -margin)
                if best is None or key > best[0]:
                    best = (key, {**candidate, **score,
                                  "calibration_known": score["known_count"],
                                  "calibration_unknown": score["unknown_count"],
                                  "development_microphone": mic,
                                  "selection_policy": ("Prioritize correct microphone accepts, then clean accepts, "
                                                       "with zero wrong known accepts and at most 5% "
                                                       "calibration unknown false accepts (minimum allowance one query)")})
    if best is None:
        raise ValueError("No threshold met the calibration limits for unknown and wrong-known accepts")
    return best[1]


def calibrate(database: Path, calibration_paths: list[Path], final_paths: list[Path],
              seed: int = 529232, *, output_dir: Path = RESULT_DIR,
              microphone: tuple[tuple[Path, str], ...] = ()) -> dict:
    calibration_paths = _paths(calibration_paths, "calibration unknown")
    final_paths = _paths(final_paths, "final unknown test")
    calibration_digests = {hashlib.sha256(path.read_bytes()).hexdigest() for path in calibration_paths}
    final_digests = {hashlib.sha256(path.read_bytes()).hexdigest() for path in final_paths}
    if calibration_digests & final_digests:
        raise ValueError("Calibration and final unknown recordings must be different files")
    indexed_hashes = {track["audio_sha256"] for track in list_tracks(db_path=database)}
    for path in calibration_paths + final_paths:
        if hashlib.sha256(path.read_bytes()).hexdigest() in indexed_hashes:
            raise ValueError(f"Unknown query file is also present in the app index: {path}")

    before_thresholds = active_thresholds()
    before_coverage_field = "coverage"
    known_calibration, known_final = _known_items(database, seed=seed)
    unknown_calibration = _unknown_items(calibration_paths, clips_per_file=4,
                                         seed=seed + 50_000, group="unknown-calibration")
    calibration_rows = _evidence(known_calibration + unknown_calibration, database)
    tracks_by_title = {track["title"]: track for track in list_tracks(db_path=database)}
    microphone_items = [
        {"samples": decode_audio(path), "target": tracks_by_title[title]["id"],
         "target_title": title, "recording": path.name, "start_seconds": None,
         "group": "microphone-development", "clip_index": 0}
        for path, title in microphone
    ]
    microphone_rows = _evidence(microphone_items, database)
    tuned = _tune(calibration_rows, tuple(microphone_rows))
    tuned["matcher_version"] = MATCHER_VERSION
    tuned["coverage_mode"] = "distinct_query_fingerprints"

    # Build and score held-out final queries only after threshold selection.
    unknown_final = _unknown_items(final_paths, clips_per_file=1,
                                   seed=seed + 160_000, group="unknown-final")
    final_rows = _evidence(known_final + unknown_final, database)
    before = _score(final_rows, before_thresholds, coverage_field=before_coverage_field)
    after_thresholds = {key: tuned[key] for key in ("min_votes", "min_coverage", "min_margin")}
    after = _score(final_rows, after_thresholds, coverage_field="coverage")

    output_dir.mkdir(parents=True, exist_ok=True)
    scores_path = output_dir / "scores-full-index.csv"
    score_fields = ["phase", "group", "recording", "start_seconds", "clip_index",
                    "target", "target_title", "top_title", "top_id", "top_id_correct",
                    "votes", "runner_up_votes",
                    "distinct_query_fingerprints", "query_fingerprints", "coverage",
                    "vote_coverage", "margin", "offset_seconds", "latency_ms"]
    with scores_path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=score_fields)
        writer.writeheader()
        for phase, rows in (("calibration", calibration_rows + microphone_rows), ("final", final_rows)):
            for row in rows:
                writer.writerow({"phase": phase, **row,
                                 "top_id_correct": row["target"] is not None
                                 and row["top_id"] == row["target"]})
    summary = {
        "ready": True,
        "dataset": "full-33-track-index",
        "seed": seed,
        "index_track_count": 33,
        "query_seconds": QUERY_SECONDS,
        "coverage_definition": "distinct query fingerprint instances supporting the winning offset cluster / query fingerprints",
        "ranking_definition": "top candidate by distinct query-fingerprint support at one offset; raw votes break ties",
        "calibration": {
            "known_count": len(known_calibration),
            "unknown_count": len(unknown_calibration),
            "known_recordings": 33,
            "unknown_recordings": [path.name for path in calibration_paths],
        },
        "final_test": {
            "known_count": len(known_final),
            "unknown_count": len(unknown_final),
            "known_recordings": 33,
            "unknown_recordings": [path.name for path in final_paths],
        },
        "before_thresholds": before_thresholds,
        "before_coverage_field": before_coverage_field,
        "before": before,
        "calibrated_thresholds": tuned,
        "after": after,
        "scores_csv_file": str(scores_path),
        "calibration_rows": calibration_rows,
        "final_rows": final_rows,
        "development_microphone_rows": microphone_rows,
        "note": "Unknown recordings are query-only local files. They were not imported into the app index.",
    }
    (output_dir / "summary-full-index.json").write_text(
        json.dumps(summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    (output_dir / "thresholds.json").write_text(
        json.dumps(tuned, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Calibrate acceptance on the full 33-track index with separate unknown recordings."
    )
    parser.add_argument("--database", type=Path, default=DB_PATH)
    parser.add_argument("--calibration-unknown-file", type=Path, action="append", required=True)
    parser.add_argument("--final-unknown-file", type=Path, action="append", required=True)
    parser.add_argument("--output-dir", type=Path, default=RESULT_DIR,
                        help="Use a separate directory to keep calibration thresholds out of the running app")
    parser.add_argument("--development-mic", nargs=2, action="append", default=[],
                        metavar=("FILE", "TRACK_TITLE"))
    args = parser.parse_args()
    print(json.dumps(calibrate(args.database, args.calibration_unknown_file,
                               args.final_unknown_file, output_dir=args.output_dir,
                               microphone=tuple((Path(path), title) for path, title in args.development_mic)),
                     indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
