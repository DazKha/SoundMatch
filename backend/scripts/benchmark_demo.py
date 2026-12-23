"""Run the same seeded robustness queries against a prepared playlist index."""
from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

import numpy as np
from scipy import signal

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.audio import SAMPLE_RATE, decode_audio
from app.evaluation import _clip, _compress_mp3, _start
from app.library import DATA_DIR, DB_PATH, list_tracks, recognize_audio, recognize_samples


def benchmark(database: Path, microphone: list[tuple[Path, str]], output: Path) -> dict:
    tracks = list_tracks(db_path=database)
    if len(tracks) != 33:
        raise ValueError(f"Expected 33 tracks, found {len(tracks)}")
    rows = []

    def record(condition, result, track, recording, start, seconds):
        candidate = next(iter(result.get("candidates", [])), None)
        best = candidate["track"]["title"] if candidate else None
        expected = track["title"] if track else None
        rows.append({
            "condition": condition, "recording": recording, "expected": expected,
            "start_seconds": start, "query_seconds": seconds,
            "top_title": best, "top1_correct": bool(expected and best == expected),
            "accepted": result["matched"], "latency_ms": result["latency_ms"],
            "top_offset_seconds": candidate["offset_seconds"] if candidate else None,
            "timestamp_error_seconds": abs(candidate["offset_seconds"] - start)
            if start is not None and expected and best == expected else None,
            "fingerprints_per_second": result["fingerprint_count"] / seconds,
            "distinct_support": candidate["distinct_query_fingerprints"] if candidate else 0,
            "coverage": candidate["coverage"] if candidate else 0, "margin": result.get("margin", 0),
        })

    for index, track in enumerate(tracks):
        samples = decode_audio(track["audio_path"])
        duration = samples.size / SAMPLE_RATE
        rng = np.random.default_rng(529232 + index)
        for seconds in (3, 5, 8, 12):
            positions = (("opening", 0.37), ("middle", (duration - seconds) / 2),
                         ("seeded", _start(duration, seconds, 732013 + index * 109)))
            for pos, start in positions:
                clip = _clip(samples, start, seconds)
                record(f"clean-{seconds}s-{pos}", recognize_samples(clip, database),
                       track, track["title"], start, seconds)
        # One seeded position per track for the one-condition-at-a-time sweep.
        start = _start(duration, 12, 732013 + index * 109)
        clip = _clip(samples, start, 12)
        for bitrate in (32, 64, 128):
            transformed = _compress_mp3(clip, f"{bitrate}k")
            record(f"mp3-{bitrate}k", recognize_samples(transformed, database),
                   track, track["title"], start, 12)
        noise = rng.standard_normal(clip.size).astype(np.float32)
        noise *= np.linalg.norm(clip) / np.linalg.norm(noise)
        for snr in (0, 10, 20):
            record(f"noise-{snr}dB", recognize_samples(clip + noise * 10 ** (-snr / 20), database),
                   track, track["title"], start, 12)
        band = signal.butter(2, (240, 3300), fs=SAMPLE_RATE, btype="bandpass", output="sos")
        transforms = {
            "mic-like-bandpass": signal.sosfilt(band, clip),
            "mic-like-low-shelf": clip - 0.65 * signal.sosfiltfilt(
                signal.butter(2, 500, fs=SAMPLE_RATE, output="sos"), clip),
            "mic-like-reflection": clip + 0.22 * np.pad(clip[:-441], (441, 0)),
            "mic-like-gain": clip * np.linspace(0.35, 1, clip.size),
            "mic-like-background": clip + noise * 0.12,
        }
        for condition, transformed in transforms.items():
            record(condition, recognize_samples(transformed, database), track, track["title"], start, 12)
        print(f"{index + 1}/33", track["title"], flush=True)

    for path, title in microphone:
        track = next(t for t in tracks if t["title"] == title)
        samples, result = recognize_audio(path, database)
        record("physical-microphone", result, track, path.name, None, samples.size / SAMPLE_RATE)

    silence = np.zeros(SAMPLE_RATE * 12, dtype=np.float32)
    record("silence", recognize_samples(silence, database), None, "silence", None, 12)

    summary = {}
    for condition in dict.fromkeys(row["condition"] for row in rows):
        subset = [row for row in rows if row["condition"] == condition]
        known = [row for row in subset if row["expected"] is not None]
        unknown = [row for row in subset if row["expected"] is None]
        offsets = [row["timestamp_error_seconds"] for row in known
                   if row["timestamp_error_seconds"] is not None]
        latencies = [row["latency_ms"] for row in subset]
        summary[condition] = {
            "known": len(known), "top1": sum(row["top1_correct"] for row in known),
            "correct_accepts": sum(row["accepted"] and row["top1_correct"] for row in known),
            "wrong_accepts": sum(row["accepted"] and not row["top1_correct"] for row in known),
            "known_rejected": sum(not row["accepted"] for row in known),
            "unknown": len(unknown), "unknown_rejected": sum(not row["accepted"] for row in unknown),
            "mean_ms": round(float(np.mean(latencies)), 1),
            "p95_ms": round(float(np.percentile(latencies, 95)), 1),
            "median_offset_error_s": round(float(np.median(offsets)), 3) if offsets else None,
            "p95_offset_error_s": round(float(np.percentile(offsets, 95)), 3) if offsets else None,
        }
    output.mkdir(parents=True, exist_ok=True)
    with (output / "robustness.csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    (output / "robustness.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", type=Path, default=DB_PATH)
    parser.add_argument("--output", type=Path, default=DATA_DIR / "evaluation" / "demo")
    parser.add_argument("--mic", nargs=2, action="append", metavar=("FILE", "TRACK_TITLE"), default=[])
    args = parser.parse_args()
    benchmark(args.database, [(Path(path), title) for path, title in args.mic], args.output)
