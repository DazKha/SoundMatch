from __future__ import annotations

import csv
import json
import sqlite3
import subprocess
import tempfile
from pathlib import Path

import numpy as np

from .audio import SAMPLE_RATE, decode_audio
from .fingerprint import make_fingerprints
from .library import DB_PATH, DATA_DIR, library_stats, list_tracks, match_fingerprints, recognize_samples

V11_DATASETS = {"playlist": None}
RESULT_DIR = DATA_DIR / "evaluation"
V11_RESULT_DIR = RESULT_DIR
HOLDOUT_COUNT = 10


def _clip(samples: np.ndarray, start_seconds: float, duration_seconds: float) -> np.ndarray:
    begin = round(start_seconds * SAMPLE_RATE)
    return samples[begin : begin + round(duration_seconds * SAMPLE_RATE)]


def _start(duration: float, length: float, seed: int) -> float:
    usable = max(0.0, duration - length - 0.5)
    return 0.237 + (seed * 7919 % 10000) / 10000 * usable


def _separated_starts(duration: float, length: float, seed: int, count: int,
                      reserved: list[float] | None = None) -> list[float]:
    blocked = list(reserved or [])
    starts: list[float] = []
    minimum_gap = length + 0.5
    for attempt in range(1_000):
        candidate = _start(duration, length, seed + attempt * 9973)
        if all(abs(candidate - other) >= minimum_gap for other in blocked):
            starts.append(candidate)
            blocked.append(candidate)
            if len(starts) == count:
                break
    return starts


def _compress_mp3(samples: np.ndarray, bitrate: str) -> np.ndarray:
    with tempfile.TemporaryDirectory(prefix="soundmatch-mp3-") as directory:
        output = Path(directory) / "query.mp3"
        command = ["ffmpeg", "-v", "error", "-f", "f32le", "-ar", str(SAMPLE_RATE), "-ac", "1",
                   "-i", "pipe:0", "-b:a", bitrate, "-y", str(output)]
        subprocess.run(command, input=samples.astype("<f4").tobytes(), check=True, capture_output=True)
        return decode_audio(output)


def _tune(calibration: list[dict], db_path: Path) -> dict:
    cached = []
    for row in calibration:
        features, _ = make_fingerprints(row["samples"])
        evidence = match_fingerprints(features, db_path, min_votes=0, min_coverage=0, min_margin=0)
        top = (evidence.get("candidates") or [None])[0]
        cached.append((row, top, evidence.get("margin", 0.0)))
    best = None
    for votes in (8, 16, 24, 32, 48, 64, 96, 128, 192, 256, 384, 512):
        for coverage in (0.01, 0.02, 0.04, 0.06, 0.08, 0.10, 0.12, 0.16, 0.20, 0.25):
            for margin_cutoff in (0.08, 0.15, 0.25, 0.30, 0.40, 0.50, 0.60):
                tp = fp = tn = fn = 0
                for row, top, margin in cached:
                    accepted = bool(top and top["votes"] >= votes and top["coverage"] >= coverage
                                    and margin >= margin_cutoff)
                    correct = accepted and top["track"]["id"] == row["target"]
                    if row["target"] is None:
                        fp += int(accepted)
                        tn += int(not accepted)
                    else:
                        tp += int(correct)
                        fn += int(not correct)
                sensitivity = tp / max(1, tp + fn)
                specificity = tn / max(1, tn + fp)
                score = (sensitivity + specificity) / 2
                candidate = {"min_votes": votes, "min_coverage": coverage, "min_margin": margin_cutoff,
                             "balanced_accuracy": score, "calibration_known": tp + fn,
                             "calibration_unknown": tn + fp, "known_correct": tp, "unknown_rejected": tn}
                if best is None or (score, votes, coverage, margin_cutoff) > (
                    best["balanced_accuracy"], best["min_votes"], best["min_coverage"], best["min_margin"]
                ):
                    best = candidate
    return best


def _row(condition: str, item: dict, result: dict, expected_id: str | None,
         timestamp_target: float | None) -> dict:
    match = result.get("match") or {}
    identified = (match.get("track") or {}).get("id")
    candidates = result.get("candidates", [])
    timing_candidate = next((candidate for candidate in candidates
                             if (candidate.get("track") or {}).get("id") == expected_id), match)
    offsets = [candidate["offset_seconds"] for candidate in timing_candidate.get("offset_alternatives", [])]
    alternative_error = (min((abs(offset - timestamp_target) for offset in offsets), default=None)
                         if timestamp_target is not None and expected_id else None)
    top1_error = (abs(match["offset_seconds"] - timestamp_target)
                  if timestamp_target is not None and identified == expected_id and "offset_seconds" in match else None)
    return {"condition": condition, "track_id": item["track"],
            "query_start_seconds": round(item.get("start", 0.0), 3),
            "query_seconds": round(item["duration"], 3),
            "expected_id": expected_id or "unknown", "identified_id": identified or "unknown",
            "unknown_group": item.get("unknown_group", "") if expected_id is None else "",
            "accepted": bool(result["matched"]),
            "correct": identified == expected_id if expected_id else not result["matched"],
            "top1_timestamp_error_seconds": round(top1_error, 3) if top1_error is not None else "",
            "alternative_timestamp_error_seconds": round(alternative_error, 3) if alternative_error is not None else "",
            "timestamp_error_seconds": round(alternative_error, 3) if alternative_error is not None else "",
            "latency_ms": result["latency_ms"], "fingerprint_count": result["fingerprint_count"],
            "match_votes": match.get("votes", 0), "coverage": round(match.get("coverage", 0), 4),
            "timestamp_ambiguous": match.get("timestamp_ambiguous", False)}


def _overlap_winner(samples: np.ndarray, db_path: Path) -> str | None:
    features, _ = make_fingerprints(samples)
    hashes = list({feature.key for feature in features})
    counts: dict[str, int] = {}
    with sqlite3.connect(db_path) as db:
        for start in range(0, len(hashes), 700):
            block = hashes[start : start + 700]
            if not block:
                continue
            marks = ",".join("?" for _ in block)
            for track_id, count in db.execute(
                f"SELECT track_id,COUNT(*) FROM fingerprints WHERE fingerprint_hash IN ({marks}) GROUP BY track_id",
                block,
            ):
                counts[track_id] = counts.get(track_id, 0) + count
    return max(counts, key=counts.get) if counts else None


def _offset_voting_winner(samples: np.ndarray, db_path: Path) -> str | None:
    features, _ = make_fingerprints(samples)
    evidence = match_fingerprints(features, db_path, min_votes=0, min_coverage=0, min_margin=0)
    candidates = evidence.get("candidates", [])
    return candidates[0]["track"]["id"] if candidates else None


def _condition_summary(rows: list[dict]) -> dict:
    known = [row for row in rows if row["expected_id"] != "unknown"]
    unknown = [row for row in rows if row["expected_id"] == "unknown"]
    correct = sum(bool(row["correct"]) for row in rows)
    rejected = sum(not row["accepted"] for row in unknown)
    unknown_by_group = {}
    for group in sorted({row.get("unknown_group", "unknown") for row in unknown}):
        group_rows = [row for row in unknown if row.get("unknown_group", "unknown") == group]
        rejected_group = sum(not row["accepted"] for row in group_rows)
        unknown_by_group[group] = {"count": len(group_rows), "rejected": rejected_group,
                                   "false_accepts": len(group_rows) - rejected_group,
                                   "rejection_rate": rejected_group / max(1, len(group_rows))}
    return {"count": len(rows), "correct": correct, "accuracy": correct / max(1, len(rows)),
            "known_count": len(known), "known_correct": sum(bool(row["correct"]) for row in known),
            "known_accuracy": sum(bool(row["correct"]) for row in known) / max(1, len(known)),
            "unknown_count": len(unknown), "unknown_rejected": rejected,
            "false_accepts": len(unknown) - rejected,
            "false_accept_rate": (len(unknown) - rejected) / max(1, len(unknown)),
            "unknown_by_group": unknown_by_group,
            "mean_latency_ms": round(sum(row["latency_ms"] for row in rows) / max(1, len(rows)), 1)}


def _playlist_holdouts(tracks: list[dict], count: int = HOLDOUT_COUNT) -> set[str]:
    ordered = sorted(tracks, key=lambda track: (track["title"].casefold(), track["artist"].casefold(), track["id"]))
    count = min(count, max(1, len(ordered) - 1))
    return {ordered[min(len(ordered) - 1, int((index + 0.5) * len(ordered) / count))]["id"]
            for index in range(count)}


def _evaluation_database(source_path: Path, destination: Path, holdout_ids: set[str]) -> Path:
    destination.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(source_path) as source, sqlite3.connect(destination) as target:
        source.backup(target)
    with sqlite3.connect(destination) as db:
        db.execute("PRAGMA foreign_keys=ON")
        placeholders = ",".join("?" for _ in holdout_ids)
        db.execute(f"DELETE FROM tracks WHERE id IN ({placeholders})", sorted(holdout_ids))
        db.commit()
        db.execute("VACUUM")
    return destination


def run_dataset_evaluation(db_path: Path = DB_PATH, dataset: str = "playlist", seed: int = 529232) -> dict:
    """Tune on playlist excerpts, then evaluate an indexed/held-out split of that same playlist."""
    if dataset not in V11_DATASETS:
        raise ValueError(f"Unknown dataset {dataset!r}; choose one of {', '.join(V11_DATASETS)}")
    source_db = Path(db_path)
    all_tracks = list_tracks(db_path=source_db)
    if len(all_tracks) < 2:
        raise FileNotFoundError("Import at least two playlist tracks before running the evaluation")
    holdout_ids = _playlist_holdouts(all_tracks)
    indexed_tracks = [track for track in all_tracks if track["id"] not in holdout_ids]
    holdout_tracks = [track for track in all_tracks if track["id"] in holdout_ids]
    if not indexed_tracks or not holdout_tracks:
        raise FileNotFoundError("The playlist needs indexed tracks and separate holdout tracks")

    RESULT_DIR.mkdir(parents=True, exist_ok=True)
    evaluation_seed = seed + 80_000
    decoded = {track["id"]: decode_audio(track["audio_path"]) for track in all_tracks}
    final_items = []
    for index, track in enumerate(all_tracks):
        samples = decoded[track["id"]]
        start = _start(len(samples) / SAMPLE_RATE, 10.0, evaluation_seed + index * 109 + 3_000)
        final_items.append({"samples": _clip(samples, start, 10.0), "target": track["id"],
                            "start": start, "duration": 10.0, "track": track["id"],
                            "unknown_group": "playlist-holdout" if track["id"] in holdout_ids else ""})

    calibration = []
    for index, track in enumerate(indexed_tracks):
        samples = decoded[track["id"]]
        final_start = next(item["start"] for item in final_items if item["track"] == track["id"])
        starts = _separated_starts(len(samples) / SAMPLE_RATE, 5.0,
                                   seed + index * 101 + 301, 2, [final_start])
        for start in starts:
            calibration.append({"samples": _clip(samples, start, 5.0), "target": track["id"],
                                "start": start, "duration": 5.0, "track": track["id"]})
    for index, track in enumerate(holdout_tracks):
        samples = decoded[track["id"]]
        final_start = next(item["start"] for item in final_items if item["track"] == track["id"])
        starts = _separated_starts(len(samples) / SAMPLE_RATE, 5.0,
                                   seed + 50_000 + index * 137, 4, [final_start])
        for start in starts:
            calibration.append({"samples": _clip(samples, start, 5.0), "target": None,
                                "start": start, "duration": 5.0, "track": track["id"],
                                "unknown_group": "playlist-holdout"})

    with tempfile.TemporaryDirectory(prefix="soundmatch-playlist-") as temporary:
        active_db = _evaluation_database(source_db, Path(temporary) / "playlist-evaluation.sqlite3", holdout_ids)
        thresholds = _tune(calibration, active_db)
        # This legacy split is diagnostic only; it must not replace the deployed
        # full-index thresholds used by the 33-track application.
        (RESULT_DIR / "thresholds-playlist-split.json").write_text(
            json.dumps(thresholds, indent=2) + "\n", encoding="utf-8")
        indexed_id_set = {track["id"] for track in indexed_tracks}

        def recognize(item: dict, condition: str, samples: np.ndarray | None = None,
                      expected_id: str | None = None, db: Path = active_db) -> dict:
            query = item["samples"] if samples is None else samples
            result = recognize_samples(query, db, min_votes=thresholds["min_votes"],
                                       min_coverage=thresholds["min_coverage"],
                                       min_margin=thresholds["min_margin"])
            target = expected_id if expected_id is not None else (
                item["target"] if item["target"] in indexed_id_set else None)
            timestamp = item["start"] if target else None
            row = _row(condition, item, result, target, timestamp)
            row["dataset"] = dataset
            return row

        condition_rows: dict[str, list[dict]] = {}
        clean_rows = []
        duration_rows = {length: [] for length in (2, 3, 5, 10)}
        compressed_rows = {bitrate: [] for bitrate in ("32k", "64k", "128k")}
        noise_rows = {snr: [] for snr in (0, 10, 20)}
        for item in final_items:
            target = item["target"] if item["target"] in indexed_id_set else None
            eval_item = {**item, "target": target}
            ten_second = item["samples"]
            clean_item = {**eval_item, "samples": ten_second[: 5 * SAMPLE_RATE], "duration": 5.0}
            clean_rows.append(recognize(clean_item, "clean-5s"))
            for length in duration_rows:
                query_item = {**eval_item, "samples": ten_second[: length * SAMPLE_RATE], "duration": float(length)}
                duration_rows[length].append(recognize(query_item, f"duration-{length}s"))
            for bitrate in compressed_rows:
                compressed = _compress_mp3(clean_item["samples"], bitrate)
                compressed_rows[bitrate].append(recognize(
                    {**clean_item, "duration": len(compressed) / SAMPLE_RATE}, f"mp3-{bitrate}", compressed))
            for snr in noise_rows:
                rng = np.random.default_rng(evaluation_seed + snr * 100_003 + len(noise_rows[snr]))
                signal_rms = float(np.sqrt(np.mean(clean_item["samples"] ** 2)))
                noise_rms = signal_rms / (10 ** (snr / 20))
                noisy = clean_item["samples"] + rng.normal(0, noise_rms, clean_item["samples"].shape).astype(np.float32)
                noise_rows[snr].append(recognize(clean_item, f"noise-{snr}dB", noisy))
        condition_rows["clean-5s"] = clean_rows
        condition_rows.update({f"duration-{length}s": rows for length, rows in duration_rows.items()})
        condition_rows.update({f"mp3-{bitrate}": rows for bitrate, rows in compressed_rows.items()})
        condition_rows.update({f"noise-{snr}dB": rows for snr, rows in noise_rows.items()})

        known_clean = [item for item in final_items if item["target"] in indexed_id_set]
        overlap = [_overlap_winner(item["samples"][: 5 * SAMPLE_RATE], active_db) == item["target"]
                   for item in known_clean]
        voting = [_offset_voting_winner(item["samples"][: 5 * SAMPLE_RATE], active_db) == item["target"]
                  for item in known_clean]
        full_items = [{**item, "samples": item["samples"][: 5 * SAMPLE_RATE], "duration": 5.0}
                      for item in final_items]
        full_rows = [recognize(item, "full-library-known", expected_id=item["target"], db=source_db)
                     for item in full_items]
        condition_rows["full-library-known"] = full_rows
        all_rows = [row for rows in condition_rows.values() for row in rows]
        csv_path = V11_RESULT_DIR / f"results-{dataset}.csv"
        with csv_path.open("w", newline="", encoding="utf-8") as stream:
            writer = csv.DictWriter(stream, fieldnames=list(all_rows[0]))
            writer.writeheader()
            writer.writerows(all_rows)

        clean = _condition_summary(clean_rows)
        known_errors = [row["alternative_timestamp_error_seconds"] for row in clean_rows
                        if row["expected_id"] != "unknown" and row["correct"]
                        and row["alternative_timestamp_error_seconds"] != ""]
        known_top1_errors = [row["top1_timestamp_error_seconds"] for row in clean_rows
                             if row["expected_id"] != "unknown" and row["correct"]
                             and row["top1_timestamp_error_seconds"] != ""]
        full_summary = _condition_summary(full_rows)
        full_errors = [row["alternative_timestamp_error_seconds"] for row in full_rows
                       if row["correct"] and row["alternative_timestamp_error_seconds"] != ""]
        eval_stats = library_stats(active_db)
        full_stats = library_stats(source_db)
        summary = {
            "ready": True, "dataset": dataset, "seed": seed, "evaluation_seed": evaluation_seed,
            "source": "User supplied playlist folder", "full_library_tracks": len(all_tracks),
            "indexed_tracks": len(indexed_tracks), "holdout_unknown_recordings": len(holdout_tracks),
            "calibration": {"known_count": thresholds["calibration_known"],
                            "unknown_count": thresholds["calibration_unknown"],
                            "known_correct": thresholds["known_correct"],
                            "unknown_rejected": thresholds["unknown_rejected"]},
            "thresholds": thresholds,
            "final_clean": {**clean, "overall_accuracy": clean["accuracy"], "accuracy": clean["known_accuracy"],
                            "unknown_false_accepts": clean["false_accepts"],
                            "mean_timestamp_error_seconds": (sum(known_errors) / len(known_errors)
                                                              if known_errors else None),
                            "median_timestamp_error_seconds": float(np.median(known_errors)) if known_errors else None,
                            "p95_timestamp_error_seconds": float(np.percentile(known_errors, 95)) if known_errors else None,
                            "mean_top1_timestamp_error_seconds": (sum(known_top1_errors) / len(known_top1_errors)
                                                                  if known_top1_errors else None),
                            "median_top1_timestamp_error_seconds": float(np.median(known_top1_errors))
                            if known_top1_errors else None},
            "full_library_known": {**full_summary, "mean_timestamp_error_seconds":
                                   sum(full_errors) / len(full_errors) if full_errors else None,
                                   "median_timestamp_error_seconds": float(np.median(full_errors)) if full_errors else None},
            "conditions": {name: _condition_summary(rows) for name, rows in condition_rows.items()},
            "overlap_baseline": {"correct": sum(overlap), "count": len(overlap),
                                 "accuracy": sum(overlap) / max(1, len(overlap))},
            "time_offset_voting": {"correct": sum(voting), "count": len(voting),
                                   "accuracy": sum(voting) / max(1, len(voting))},
            "library_stats": eval_stats, "index_size_bytes": eval_stats["index_bytes"],
            "full_library_stats": full_stats, "full_library_index_size_bytes": full_stats["index_bytes"],
            "csv_file": str(csv_path),
            "warning": ("Ten playlist tracks are excluded from the evaluation index and serve as unknown songs; "
                        "thresholds use separate excerpts from the same split. Full-library known accuracy is also "
                        "reported against all playlist tracks. MP3 and noise conditions are synthesized from the "
                        "final excerpts, not field recordings."),
        }
        summary_path = V11_RESULT_DIR / f"summary-{dataset}.json"
        summary_path.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
        return summary


def run_v11_benchmarks(db_path: Path = DB_PATH, seed: int = 529232) -> dict:
    return {"seed": seed, "datasets": {"playlist": run_dataset_evaluation(db_path, "playlist", seed)}}
