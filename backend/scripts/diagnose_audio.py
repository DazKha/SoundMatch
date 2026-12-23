from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.audio import SAMPLE_RATE, decode_audio
from app.fingerprint import make_fingerprints
from app.library import DB_PATH, active_thresholds, match_fingerprints


def diagnose(path: Path, database: Path, start_seconds: float = 0.0,
             duration_seconds: float = 10.0) -> dict:
    samples = decode_audio(path)
    total_seconds = samples.size / SAMPLE_RATE
    if start_seconds < 0 or start_seconds >= total_seconds:
        raise ValueError(f"Start time must be between 0 and {total_seconds:.3f} seconds")
    if duration_seconds <= 0:
        raise ValueError("Duration must be greater than zero")
    start = round(start_seconds * SAMPLE_RATE)
    end = min(samples.size, start + round(duration_seconds * SAMPLE_RATE))
    query = samples[start:end]
    fingerprints, analysis = make_fingerprints(query)
    result = match_fingerprints(fingerprints, database)
    magnitude = analysis["magnitude"]
    frequencies = analysis["frequencies"]
    rms = float((sum(float(value) ** 2 for value in query) / max(1, len(query))) ** 0.5)
    mean_magnitude = magnitude.mean(axis=1)
    spectral_bands = {}
    for low, high in ((180, 500), (500, 1000), (1000, 2000), (2000, 5000)):
        mask = (frequencies >= low) & (frequencies < high)
        spectral_bands[f"{low}-{high}Hz"] = round(float(mean_magnitude[mask].mean()), 8)

    candidates = result.get("candidates", [])
    thresholds = active_thresholds()
    top = candidates[0] if candidates else None
    acceptance_checks = {
        "votes": {"observed": top["votes"] if top else 0,
                  "minimum": thresholds["min_votes"],
                  "passed": bool(top and top["votes"] >= thresholds["min_votes"])},
        "distinct_coverage": {"observed": top["coverage"] if top else 0.0,
                              "minimum": thresholds["min_coverage"],
                              "passed": bool(top and top["coverage"] >= thresholds["min_coverage"])},
        "top1_margin": {"observed": result.get("margin", 0.0),
                        "minimum": thresholds["min_margin"],
                        "passed": result.get("margin", 0.0) >= thresholds["min_margin"]},
    }
    detailed = []
    for index, candidate in enumerate(candidates):
        next_candidate = candidates[index + 1] if index + 1 < len(candidates) else None
        next_votes = next_candidate["votes"] if next_candidate else 0
        next_support = next_candidate["distinct_query_fingerprints"] if next_candidate else 0
        track = candidate["track"]
        detailed.append({
            "rank": index + 1,
            "track_id": track["id"],
            "title": track["title"],
            "artist": track["artist"],
            "indexed_file": track["audio_path"],
            "indexed_file_exists": Path(track["audio_path"]).is_file(),
            "indexed_file_sha256": track["audio_sha256"],
            "votes": candidate["votes"],
            "distinct_query_fingerprints": candidate["distinct_query_fingerprints"],
            "query_fingerprints": len(fingerprints),
            "coverage": candidate["coverage"],
            "vote_coverage": candidate["vote_coverage"],
            "margin_over_next_candidate": (
                (candidate["distinct_query_fingerprints"] - next_support)
                / max(candidate["distinct_query_fingerprints"], 1) if next_candidate else None
            ),
            "vote_margin_over_next_candidate": (
                (candidate["votes"] - next_votes) / max(candidate["votes"], 1) if next_candidate else None
            ),
            "offset_clusters": [
                {
                    "offset_seconds": cluster["offset_seconds"],
                    "span_seconds": cluster["span_seconds"],
                    "votes": cluster["votes"],
                    "distinct_query_fingerprints": cluster["distinct_query_fingerprints"],
                }
                for cluster in candidate["offset_histogram"][:5]
            ],
        })
    return {
        "recording": str(path.expanduser().resolve()),
        "recording_seconds": round(total_seconds, 3),
        "query_start_seconds": round(start / SAMPLE_RATE, 3),
        "query_seconds": round(len(query) / SAMPLE_RATE, 3),
        "query_fingerprints": len(fingerprints),
        "detected_peaks": len(analysis["peaks"]),
        "waveform": {
            "rms": round(rms, 8),
            "absolute_peak": round(float(abs(query).max()) if len(query) else 0.0, 8),
            "crest_factor": round(float(abs(query).max()) / max(rms, 1e-12), 4) if len(query) else 0.0,
        },
        "spectrogram": {
            "frequency_bins": int(magnitude.shape[0]),
            "time_frames": int(magnitude.shape[1]),
            "mean_magnitude_by_band": spectral_bands,
        },
        "database": str(database.expanduser().resolve()),
        "thresholds": thresholds,
        "acceptance_checks": acceptance_checks,
        "accepted": result["matched"],
        "reason": result["reason"],
        "top1_margin_over_runner_up": result.get("margin", 0.0),
        "top1_vote_margin_over_runner_up": result.get("vote_margin", 0.0),
        "runner_up_votes": result.get("runner_up_votes", 0),
        "runner_up_distinct_query_fingerprints": result.get("runner_up_distinct_query_fingerprints", 0),
        "candidates": detailed,
    }


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Inspect top recognition candidates and offset support for a local recording."
    )
    parser.add_argument("recording", type=Path)
    parser.add_argument("--database", type=Path, default=DB_PATH)
    parser.add_argument("--start-seconds", type=float, default=0.0)
    parser.add_argument("--duration-seconds", type=float, default=10.0)
    args = parser.parse_args()
    if not args.recording.is_file():
        parser.error(f"Recording not found: {args.recording}")
    print(json.dumps(diagnose(args.recording, args.database, args.start_seconds,
                              args.duration_seconds), indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
