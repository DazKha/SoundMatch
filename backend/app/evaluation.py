from __future__ import annotations

import csv
import json
import random
import sqlite3
import shutil
import subprocess
import tempfile
from pathlib import Path

import numpy as np

from .audio import SAMPLE_RATE, decode_audio
from .fingerprint import make_fingerprints
from .library import (DB_PATH, DATA_DIR, active_thresholds, list_tracks, library_stats,
                      match_fingerprints, recognize_samples)

HOLDOUT_AUDIO = DATA_DIR / "evaluation" / "rock_intense_10405.mp3"
RESULT_DIR = DATA_DIR / "evaluation"


def _clip(samples: np.ndarray, start_seconds: float, duration_seconds: float) -> np.ndarray:
    begin = round(start_seconds * SAMPLE_RATE)
    return samples[begin : begin + round(duration_seconds * SAMPLE_RATE)]


def _start(duration: float, length: float, seed: int) -> float:
    usable = max(0.0, duration - length - 0.5)
    # Integer arithmetic gives a stable, independent offset for each seed.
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


def _compress_mp3(samples: np.ndarray, bitrate: str = "64k") -> np.ndarray:
    with tempfile.TemporaryDirectory(prefix="soundmatch-mp3-") as directory:
        output = Path(directory) / "query.mp3"
        command = ["ffmpeg", "-v", "error", "-f", "f32le", "-ar", str(SAMPLE_RATE), "-ac", "1",
                   "-i", "pipe:0", "-b:a", bitrate, "-y", str(output)]
        subprocess.run(command, input=samples.astype("<f4").tobytes(), check=True, capture_output=True)
        return decode_audio(output)


def _speech_samples(text: str) -> np.ndarray | None:
    say = shutil.which("say")
    if not say:
        return None
    with tempfile.TemporaryDirectory(prefix="soundmatch-speech-") as directory:
        output = Path(directory) / "speech.aiff"
        subprocess.run([say, "-o", str(output), text], check=True, capture_output=True)
        return decode_audio(output)


def _environment_noise(seed: int) -> np.ndarray:
    rng = np.random.default_rng(seed)
    n = 6 * SAMPLE_RATE
    white = rng.normal(0, 0.12, n)
    brown = np.cumsum(white)
    brown = brown / max(float(np.max(np.abs(brown))), 1e-9) * 0.45
    time_axis = np.arange(n) / SAMPLE_RATE
    hum = 0.25 * np.sin(2 * np.pi * 60 * time_axis) + 0.1 * np.sin(2 * np.pi * 120 * time_axis)
    return (white * 0.45 + brown * 0.35 + hum).astype(np.float32)


def _known_and_unknown(db_path: Path, seed: int) -> tuple[list[dict], list[dict]]:
    tracks = list_tracks(db_path=db_path)
    known = []
    for index, track in enumerate(tracks):
        full = decode_audio(track["audio_path"])
        length = 5.0
        for repeat in range(2):
            start = _start(len(full) / SAMPLE_RATE, length, seed + index * 101 + repeat * 30_001)
            known.append({"samples": _clip(full, start, length), "target": track["id"],
                          "start": start, "duration": length, "track": track["id"]})
    if not HOLDOUT_AUDIO.exists():
        raise FileNotFoundError(f"Run python scripts/prepare_library.py to fetch the held-out song {HOLDOUT_AUDIO}")
    unknown_full = decode_audio(HOLDOUT_AUDIO)
    unknown = []
    usable = max(0.0, len(unknown_full) / SAMPLE_RATE - 6.5)
    for index in range(4):
        length = 6.0
        start = (index + 1) * usable / 5
        unknown.append({"samples": _clip(unknown_full, start, length), "target": None,
                        "start": start, "duration": length, "track": "rock_intense_10405"})
    return known, unknown


def _tune(calibration: list[dict], db_path: Path) -> dict:
    # Look up each calibration excerpt once, then score the threshold grid in memory.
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
                    accepted = bool(top and top["votes"] >= votes and top["coverage"] >= coverage and margin >= margin_cutoff)
                    correct = accepted and top["track"]["id"] == row["target"]
                    if row["target"] is None:
                        fp += int(accepted)
                        tn += int(not accepted)
                    else:
                        tp += int(correct)
                        fn += int(not correct)
                tpr = tp / max(1, tp + fn)
                tnr = tn / max(1, tn + fp)
                score = (tpr + tnr) / 2
                candidate = {"min_votes": votes, "min_coverage": coverage, "min_margin": margin_cutoff,
                             "balanced_accuracy": score, "calibration_known": tp + fn,
                             "calibration_unknown": tn + fp, "known_correct": tp, "unknown_rejected": tn}
                # On a tie, prefer a stricter cutoff to reduce false accepts on unseen audio.
                if best is None or (score, votes, coverage, margin_cutoff) > (
                    best["balanced_accuracy"], best["min_votes"], best["min_coverage"], best["min_margin"]
                ):
                    best = candidate
    return best


def _row(condition: str, item: dict, result: dict, expected_id: str | None, timestamp_target: float | None) -> dict:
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
            "accepted": bool(result["matched"]), "correct": identified == expected_id if expected_id else not result["matched"],
            "top1_timestamp_error_seconds": round(top1_error, 3) if top1_error is not None else "",
            "alternative_timestamp_error_seconds": round(alternative_error, 3) if alternative_error is not None else "",
            "timestamp_error_seconds": round(alternative_error, 3) if alternative_error is not None else "",
            "latency_ms": result["latency_ms"], "fingerprint_count": result["fingerprint_count"],
            "match_votes": match.get("votes", 0), "coverage": round(match.get("coverage", 0), 4),
            "timestamp_ambiguous": match.get("timestamp_ambiguous", False)}


def _overlap_winner(samples: np.ndarray, db_path: Path) -> str | None:
    features, _ = make_fingerprints(samples)
    hashes = list({f.key for f in features})
    counts: dict[str, int] = {}
    import sqlite3
    with sqlite3.connect(db_path) as db:
        for start in range(0, len(hashes), 700):
            block = hashes[start:start + 700]
            if not block:
                continue
            marks = ",".join("?" for _ in block)
            for track_id, count in db.execute(
                f"SELECT track_id,COUNT(*) FROM fingerprints WHERE fingerprint_hash IN ({marks}) GROUP BY track_id", block
            ):
                counts[track_id] = counts.get(track_id, 0) + count
    return max(counts, key=counts.get) if counts else None


def run_evaluation(db_path: Path = DB_PATH, seed: int = 529232) -> dict:
    RESULT_DIR.mkdir(parents=True, exist_ok=True)
    evaluation_seed = seed + 80_000
    known, unknown = _known_and_unknown(db_path, evaluation_seed)
    calibration = []
    # Reserve these examples for threshold tuning; final queries use different start offsets.
    tracks = list_tracks(db_path=db_path)
    for index, track in enumerate(tracks):
        full = decode_audio(track["audio_path"])
        length = 5.0
        for repeat in range(2):
            start = _start(len(full) / SAMPLE_RATE, length, seed + 30_000 + index * 107 + repeat * 30_001)
            calibration.append({"samples": _clip(full, start, length), "target": track["id"],
                                "start": start, "duration": length, "track": track["id"]})
    unknown_full = decode_audio(HOLDOUT_AUDIO)
    unknown_usable = max(0.0, len(unknown_full) / SAMPLE_RATE - 5.5)
    for index in range(4):
        length = 5.0
        start = (index + 0.5) * unknown_usable / 5
        calibration.append({"samples": _clip(unknown_full, start, length), "target": None,
                            "start": start, "duration": length, "track": "rock_intense_10405"})
    for start in (7.13, 17.41):
        calibration.append({"samples": _clip(unknown_full, start, 6.0), "target": None,
                            "start": start, "duration": 6.0, "track": "rock_intense_10405"})
    calibration.append({"samples": _environment_noise(seed + 45_000), "target": None,
                        "start": 0.0, "duration": 6.0, "track": "synthetic-environment-noise"})
    calibration_speech = _speech_samples("SoundMatch is checking a spoken calibration sentence.")
    if calibration_speech is not None:
        calibration.append({"samples": calibration_speech, "target": None,
                            "start": 0.0, "duration": len(calibration_speech) / SAMPLE_RATE, "track": "speech-calibration"})
    if len(tracks) > 7:
        target = tracks[7]
        full = decode_audio(target["audio_path"])
        start = random.Random(529_007).uniform(0.4, len(full) / SAMPLE_RATE - 5.4)
        calibration.append({"samples": _clip(full, start, 5.0), "target": target["id"],
                            "start": start, "duration": 5.0, "track": target["id"]})
    thresholds = _tune(calibration, db_path)
    (RESULT_DIR / "thresholds.json").write_text(json.dumps(thresholds, indent=2) + "\n")

    rows = []
    clean_items = known + unknown
    for item in clean_items:
        result = recognize_samples(item["samples"], db_path, min_votes=thresholds["min_votes"],
                                   min_coverage=thresholds["min_coverage"], min_margin=thresholds["min_margin"])
        rows.append(_row("clean-6s", item, result, item["target"], item["start"] if item["target"] else None))

    condition_rows: dict[str, list[dict]] = {"clean-5s": rows.copy()}
    # Duration changes only; use five known tracks and keep their start point fixed.
    for length in (2.0, 3.0, 5.0, 10.0):
        values = []
        for index, track in enumerate(tracks[:5]):
            full = decode_audio(track["audio_path"])
            start = _start(len(full) / SAMPLE_RATE, length, evaluation_seed + 50_000 + index * 107)
            item = {"samples": _clip(full, start, length), "target": track["id"],
                    "start": start, "duration": length, "track": track["id"]}
            result = recognize_samples(item["samples"], db_path, min_votes=thresholds["min_votes"],
                                       min_coverage=thresholds["min_coverage"], min_margin=thresholds["min_margin"])
            values.append(_row(f"duration-{int(length)}s", item, result, track["id"], start))
        condition_rows[f"duration-{int(length)}s"] = values

    # Noise changes only signal-to-noise ratio, using a fixed 0 dB white-noise condition.
    noisy = []
    for index, item in enumerate(known):
        rng = np.random.default_rng(evaluation_seed + 60_000 + index)
        rms = float(np.sqrt(np.mean(item["samples"] ** 2)))
        corrupted = item["samples"] + rng.normal(0, rms, item["samples"].shape).astype(np.float32)
        result = recognize_samples(corrupted, db_path, min_votes=thresholds["min_votes"],
                                   min_coverage=thresholds["min_coverage"], min_margin=thresholds["min_margin"])
        noisy.append(_row("noise-0dB", item, result, item["target"], item["start"]))
    condition_rows["noise-0dB"] = noisy

    # One MP3 bitrate, separate from the noise and duration experiments.
    compressed = []
    for item in known:
        encoded = _compress_mp3(item["samples"], "64k")
        result = recognize_samples(encoded, db_path, min_votes=thresholds["min_votes"],
                                   min_coverage=thresholds["min_coverage"], min_margin=thresholds["min_margin"])
        compressed.append(_row("mp3-64k", item, result, item["target"], item["start"]))
    condition_rows["mp3-64k"] = compressed

    environmental = []
    noise_item = {"samples": _environment_noise(evaluation_seed + 70_000), "target": None, "start": 0.0,
                  "duration": 6.0, "track": "synthetic-environment-noise"}
    noise_result = recognize_samples(noise_item["samples"], db_path, min_votes=thresholds["min_votes"],
                                     min_coverage=thresholds["min_coverage"], min_margin=thresholds["min_margin"])
    environmental.append(_row("environment-noise", noise_item, noise_result, None, None))
    condition_rows["environment-noise"] = environmental
    speech_rows = []
    evaluation_speech = _speech_samples("Please recognize the music playing in the room now.")
    if evaluation_speech is not None:
        speech_item = {"samples": evaluation_speech, "target": None, "start": 0.0,
                       "duration": len(evaluation_speech) / SAMPLE_RATE, "track": "speech-evaluation"}
        speech_result = recognize_samples(evaluation_speech, db_path, min_votes=thresholds["min_votes"],
                                          min_coverage=thresholds["min_coverage"], min_margin=thresholds["min_margin"])
        speech_rows.append(_row("speech", speech_item, speech_result, None, None))
        condition_rows["speech"] = speech_rows

    known_clean = [item for item in clean_items if item["target"]]
    overlap = [(_overlap_winner(item["samples"], db_path) == item["target"]) for item in known_clean]
    voting = [bool((result := recognize_samples(item["samples"], db_path,
                                               min_votes=thresholds["min_votes"],
                                               min_coverage=thresholds["min_coverage"],
                                               min_margin=thresholds["min_margin"]))["matched"])
              and result["match"]["track"]["id"] == item["target"] for item in known_clean]
    all_rows = [row for values in condition_rows.values() for row in values]
    csv_path = RESULT_DIR / "results.csv"
    with csv_path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(all_rows[0]))
        writer.writeheader()
        writer.writerows(all_rows)

    known_rows = [row for row in rows if row["expected_id"] != "unknown"]
    unknown_rows = [row for row in rows if row["expected_id"] == "unknown"]
    errors = [row["timestamp_error_seconds"] for row in known_rows if row["correct"] and row["timestamp_error_seconds"] != ""]
    condition_summary = {name: {"count": len(values), "accuracy": sum(bool(v["correct"]) for v in values) / max(1, len(values)),
                               "false_accepts": sum(v["expected_id"] == "unknown" and v["accepted"] for v in values)}
                         for name, values in condition_rows.items()}
    summary = {
        "seed": seed,
        "calibration_seed": seed,
        "evaluation_seed": evaluation_seed,
        "indexed_tracks": len(tracks),
        "thresholds": thresholds,
        "calibration": {"known_count": thresholds["calibration_known"], "unknown_count": thresholds["calibration_unknown"],
                        "known_correct": thresholds["known_correct"], "unknown_rejected": thresholds["unknown_rejected"]},
        "final_clean": {"known_count": len(known_rows), "known_correct": sum(row["correct"] for row in known_rows),
                        "accuracy": sum(row["correct"] for row in known_rows) / max(1, len(known_rows)),
                        "unknown_count": len(unknown_rows), "unknown_rejected": sum(row["correct"] for row in unknown_rows),
                        "false_accept_rate": sum(row["accepted"] for row in unknown_rows) / max(1, len(unknown_rows)),
                        "mean_timestamp_error_seconds": sum(errors) / max(1, len(errors)),
                        "median_timestamp_error_seconds": float(np.median(errors)) if errors else None,
                        "p95_timestamp_error_seconds": float(np.percentile(errors, 95)) if errors else None,
                        "mean_latency_ms": round(sum(row["latency_ms"] for row in rows) / max(1, len(rows)), 1)},
        "conditions": condition_summary,
        "overlap_baseline": {"correct": sum(overlap), "count": len(overlap), "accuracy": sum(overlap) / max(1, len(overlap))},
        "time_offset_voting": {"correct": sum(voting), "count": len(voting), "accuracy": sum(voting) / max(1, len(voting))},
        "library_stats": library_stats(db_path),
        "csv_file": str(csv_path),
        "warning": "Generated CC0 music; speech and environmental noise are separate rejection tests. Timestamp error is the nearest supported offset when repeated sections create multiple candidates.",
    }
    (RESULT_DIR / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    return summary


V11_DATASETS = {"generated": "generated", "real-world-licensed": "real-world-licensed", "combined": None}
V11_RESULT_DIR = RESULT_DIR / "v1.1"
V11_UNKNOWN_MANIFEST = DATA_DIR / "real_world" / "licensed_artist_manifest.json"


def _dataset_database(db_path: Path, collection: str | None, directory: Path) -> Path:
    if collection is None:
        return db_path
    target = directory / "dataset.sqlite3"
    with sqlite3.connect(db_path) as source, sqlite3.connect(target) as destination:
        source.backup(destination)
    with sqlite3.connect(target) as db:
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("DELETE FROM tracks WHERE collection != ?", (collection,))
        db.commit()
        db.execute("VACUUM")
    return target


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


def run_dataset_evaluation(db_path: Path = DB_PATH, dataset: str = "generated", seed: int = 529232) -> dict:
    """Evaluate one isolated index with separate calibration and final audio excerpts."""
    if dataset not in V11_DATASETS:
        raise ValueError(f"Unknown dataset {dataset!r}; choose one of {', '.join(V11_DATASETS)}")
    if not V11_UNKNOWN_MANIFEST.exists():
        raise FileNotFoundError(f"Prepare the licensed real-world set first: {V11_UNKNOWN_MANIFEST}")
    manifest = json.loads(V11_UNKNOWN_MANIFEST.read_text(encoding="utf-8"))
    holdouts = [item for item in manifest["tracks"] if item["role"] == "unknown_holdout"]
    unknown_audio = [(item, DATA_DIR / "audio" / "real-world-licensed" / f"{item['source_id']}.mp3",
                      "licensed-real-world") for item in holdouts]
    if HOLDOUT_AUDIO.exists():
        unknown_audio.append(({"source_id": "keynata-rock_intense_10405", "title": "Keynata held-out track"},
                              HOLDOUT_AUDIO, "generated-holdout"))
    absent = [str(path) for _, path, _ in unknown_audio if not path.exists()]
    if absent:
        raise FileNotFoundError(f"Prepare all real-world unknown songs first; missing {len(absent)} files")

    V11_RESULT_DIR.mkdir(parents=True, exist_ok=True)
    evaluation_seed = seed + 80_000
    with tempfile.TemporaryDirectory(prefix=f"soundmatch-{dataset}-") as temporary:
        active_db = _dataset_database(Path(db_path), V11_DATASETS[dataset], Path(temporary))
        tracks = list_tracks(db_path=active_db)
        if not tracks:
            raise FileNotFoundError(f"No indexed tracks are available for the {dataset} dataset")
        full_audio = {track["id"]: decode_audio(track["audio_path"]) for track in tracks}
        unknown_samples = {item["source_id"]: decode_audio(path) for item, path, _ in unknown_audio}

        calibration: list[dict] = []
        for index, track in enumerate(tracks):
            samples = full_audio[track["id"]]
            start = _start(len(samples) / SAMPLE_RATE, 5.0, seed + index * 101 + 301)
            calibration.append({"samples": _clip(samples, start, 5.0), "target": track["id"],
                                "start": start, "duration": 5.0, "track": track["id"]})
        for index, (item, _, group) in enumerate(unknown_audio):
            samples = unknown_samples[item["source_id"]]
            duration = len(samples) / SAMPLE_RATE
            eval_start = _start(duration, 10.0, evaluation_seed + 60_000 + index * 149)
            reserved = [eval_start, eval_start + 5.0]
            if group == "generated-holdout":
                reserved.extend((7.13, 13.13))
            calibration_starts = _separated_starts(duration, 5.0, seed + 50_000 + index * 137, 4, reserved)
            for start in calibration_starts:
                calibration.append({"samples": _clip(samples, start, 5.0), "target": None,
                                    "start": start, "duration": 5.0, "track": item["source_id"],
                                    "unknown_group": group})
        thresholds = _tune(calibration, active_db)
        if dataset == "combined":
            (RESULT_DIR / "thresholds.json").write_text(json.dumps(thresholds, indent=2) + "\n", encoding="utf-8")

        final_items: list[dict] = []
        for index, track in enumerate(tracks):
            samples = full_audio[track["id"]]
            start = _start(len(samples) / SAMPLE_RATE, 10.0, evaluation_seed + index * 109 + 3_000)
            final_items.append({"samples": _clip(samples, start, 10.0), "target": track["id"],
                                "start": start, "duration": 10.0, "track": track["id"]})
        for index, (item, _, group) in enumerate(unknown_audio):
            samples = unknown_samples[item["source_id"]]
            start = _start(len(samples) / SAMPLE_RATE, 10.0, evaluation_seed + 60_000 + index * 149)
            final_items.append({"samples": _clip(samples, start, 10.0), "target": None,
                                "start": start, "duration": 10.0, "track": item["source_id"],
                                "unknown_group": group})

        def recognize(item: dict, condition: str, samples: np.ndarray | None = None) -> dict:
            query = item["samples"] if samples is None else samples
            result = recognize_samples(query, active_db, min_votes=thresholds["min_votes"],
                                       min_coverage=thresholds["min_coverage"], min_margin=thresholds["min_margin"])
            row = _row(condition, item, result, item["target"], item["start"] if item["target"] else None)
            row["dataset"] = dataset
            return row

        condition_rows: dict[str, list[dict]] = {}
        clean_rows = []
        duration_rows = {length: [] for length in (2, 3, 5, 10)}
        compressed_rows = {bitrate: [] for bitrate in ("32k", "64k", "128k")}
        noise_rows = {snr: [] for snr in (0, 10, 20)}
        for item in final_items:
            ten_second = item["samples"]
            clean_item = {**item, "samples": ten_second[: 5 * SAMPLE_RATE], "duration": 5.0}
            clean_rows.append(recognize(clean_item, "clean-5s"))
            for length in duration_rows:
                query_item = {**item, "samples": ten_second[: length * SAMPLE_RATE], "duration": float(length)}
                duration_rows[length].append(recognize(query_item, f"duration-{length}s"))
            for bitrate in compressed_rows:
                compressed = _compress_mp3(clean_item["samples"], bitrate)
                compressed_rows[bitrate].append(recognize({**clean_item, "duration": len(compressed) / SAMPLE_RATE},
                                                           f"mp3-{bitrate}", compressed))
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

        known_clean = [item for item in final_items if item["target"]]
        overlap = [_overlap_winner(item["samples"][: 5 * SAMPLE_RATE], active_db) == item["target"]
                   for item in known_clean]
        voting = [bool(row["correct"]) for row in clean_rows if row["expected_id"] != "unknown"]
        all_rows = [row for rows in condition_rows.values() for row in rows]
        csv_path = V11_RESULT_DIR / f"results-{dataset}.csv"
        with csv_path.open("w", newline="", encoding="utf-8") as stream:
            writer = csv.DictWriter(stream, fieldnames=list(all_rows[0]))
            writer.writeheader()
            writer.writerows(all_rows)

        clean = _condition_summary(clean_rows)
        good_matches = [row for row in clean_rows if row["expected_id"] != "unknown" and row["correct"]]
        top1_errors = [row["top1_timestamp_error_seconds"] for row in good_matches
                       if row["top1_timestamp_error_seconds"] != ""]
        alternative_errors = [row["alternative_timestamp_error_seconds"] for row in good_matches
                              if row["alternative_timestamp_error_seconds"] != ""]
        stats = library_stats(active_db)
        summary = {
            "ready": True, "dataset": dataset, "seed": seed, "evaluation_seed": evaluation_seed,
            "indexed_tracks": len(tracks), "unknown_recordings": len(unknown_audio),
            "licensed_real_world_unknown_recordings": len(holdouts),
            "thresholds": thresholds,
            "calibration": {"known_count": thresholds["calibration_known"],
                            "unknown_count": thresholds["calibration_unknown"],
                            "known_correct": thresholds["known_correct"],
                            "unknown_rejected": thresholds["unknown_rejected"]},
            "final_clean": {**clean, "overall_accuracy": clean["accuracy"], "accuracy": clean["known_accuracy"],
                            "unknown_false_accepts": clean["false_accepts"],
                            "mean_timestamp_error_seconds": (sum(alternative_errors) / len(alternative_errors)
                                                              if alternative_errors else None),
                            "median_timestamp_error_seconds": float(np.median(alternative_errors)) if alternative_errors else None,
                            "p95_timestamp_error_seconds": float(np.percentile(alternative_errors, 95)) if alternative_errors else None,
                            "mean_top1_timestamp_error_seconds": (sum(top1_errors) / len(top1_errors)
                                                                  if top1_errors else None),
                            "median_top1_timestamp_error_seconds": float(np.median(top1_errors)) if top1_errors else None},
            "conditions": {name: _condition_summary(rows) for name, rows in condition_rows.items()},
            "overlap_baseline": {"correct": sum(overlap), "count": len(overlap),
                                 "accuracy": sum(overlap) / max(1, len(overlap))},
            "time_offset_voting": {"correct": sum(voting), "count": len(voting),
                                   "accuracy": sum(voting) / max(1, len(voting))},
            "library_stats": stats, "index_size_bytes": stats["index_bytes"],
            "csv_file": str(csv_path),
            "warning": ("Calibration excerpts and final excerpts use different fixed positions. MP3 and noise variants "
                        "are synthesized from the final clips; noisy recordings are not field captures."),
        }
        summary_path = V11_RESULT_DIR / f"summary-{dataset}.json"
        summary_path.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
        return summary


def run_v11_benchmarks(db_path: Path = DB_PATH, seed: int = 529232) -> dict:
    results = {dataset: run_dataset_evaluation(db_path, dataset, seed) for dataset in V11_DATASETS}
    return {"seed": seed, "datasets": results}
