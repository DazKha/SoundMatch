from __future__ import annotations

import csv
import json
import random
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
    for votes in (4, 8, 12, 16, 24, 32, 48):
        for coverage in (0.005, 0.01, 0.02, 0.025, 0.04, 0.06, 0.08, 0.12):
            for margin_cutoff in (0.08, 0.15, 0.25, 0.30, 0.40):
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
    offsets = [candidate["offset_seconds"] for candidate in match.get("offset_alternatives", [])]
    error = min((abs(offset - timestamp_target) for offset in offsets), default=None) if timestamp_target is not None else None
    return {"condition": condition, "track_id": item["track"], "query_seconds": round(item["duration"], 3),
            "expected_id": expected_id or "unknown", "identified_id": identified or "unknown",
            "accepted": bool(result["matched"]), "correct": identified == expected_id if expected_id else not result["matched"],
            "timestamp_error_seconds": round(error, 3) if error is not None else "",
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
