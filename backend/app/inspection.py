from __future__ import annotations

from time import perf_counter

import numpy as np

from .audio import SAMPLE_RATE, waveform_envelope
from .fingerprint import MAX_FREQUENCY, MIN_FREQUENCY, make_fingerprints
from .library import match_fingerprints


def inspect_samples(samples: np.ndarray, db_path) -> dict:
    started = perf_counter()
    fingerprints, details = make_fingerprints(samples)
    frequencies = details["frequencies"]
    times = details["times"]
    magnitude = details["magnitude"]
    band = (frequencies >= MIN_FREQUENCY) & (frequencies <= MAX_FREQUENCY)
    db = 20 * np.log10(np.maximum(magnitude[band], 1e-9))
    db -= float(db.max())
    db = np.clip((db + 72) / 72, 0, 1)
    row_step = max(1, db.shape[0] // 120)
    col_step = max(1, db.shape[1] // 300)
    image = np.round(db[::row_step, ::col_step] * 255).astype(np.uint8)
    peaks = details["peaks"]
    match = match_fingerprints(fingerprints, db_path)
    match["latency_ms"] = round((perf_counter() - started) * 1000, 1)
    match["fingerprint_count"] = len(fingerprints)
    top_histogram = []
    if match.get("candidates"):
        top_histogram = match["candidates"][0]["offset_histogram"]
    return {
        "duration_seconds": round(samples.size / SAMPLE_RATE, 3),
        "waveform": waveform_envelope(samples),
        "spectrogram": image.tolist(),
        "spectrogram_times": [float(t) for t in times[::col_step]],
        "spectrogram_min_hz": MIN_FREQUENCY,
        "spectrogram_max_hz": MAX_FREQUENCY,
        "peaks": [{"time": p.frame * 256 / SAMPLE_RATE, "frequency": p.frequency_bin * SAMPLE_RATE / 2048}
                  for p in peaks[:1600]],
        "fingerprints": [{"time": f.time_seconds, "delta_seconds": f.delta_frames * 256 / SAMPLE_RATE,
                          "low_frequency_bin": f.low_frequency_bin, "high_frequency_bin": f.high_frequency_bin}
                         for f in fingerprints[:120]],
        "fingerprint_count": len(fingerprints),
        "votes": top_histogram,
        "match": match,
    }
