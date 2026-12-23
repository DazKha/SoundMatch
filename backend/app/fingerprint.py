from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from scipy import ndimage, signal

from .audio import SAMPLE_RATE

FFT_SIZE = 2048
HOP_SIZE = 256
MIN_FREQUENCY = 180
MAX_FREQUENCY = 5_000


@dataclass(frozen=True)
class Peak:
    frame: int
    frequency_bin: int
    magnitude: float


@dataclass(frozen=True)
class Fingerprint:
    key: int
    time_seconds: float
    low_frequency_bin: int
    high_frequency_bin: int
    delta_frames: int


def spectrogram(samples: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    if samples.size < FFT_SIZE:
        samples = np.pad(samples, (0, FFT_SIZE - samples.size))
    frequencies, times, values = signal.stft(
        samples,
        fs=SAMPLE_RATE,
        window="hann",
        nperseg=FFT_SIZE,
        noverlap=FFT_SIZE - HOP_SIZE,
        boundary="zeros",
        padded=True,
    )
    return frequencies, times, np.abs(values).astype(np.float32)


def detect_peaks(magnitude: np.ndarray) -> list[Peak]:
    frequency_bins = np.fft.rfftfreq(FFT_SIZE, 1 / SAMPLE_RATE)
    valid = (frequency_bins >= MIN_FREQUENCY) & (frequency_bins <= MAX_FREQUENCY)
    band = magnitude[valid]
    offset = int(np.flatnonzero(valid)[0])
    db = 20 * np.log10(np.maximum(band, 1e-10))
    floor = float(np.percentile(db, 65)) + 7.0
    local = db == ndimage.maximum_filter(db, size=(9, 3), mode="nearest")
    rows, cols = np.where(local & (db >= floor))
    peaks = [Peak(int(c), int(r + offset), float(db[r, c])) for r, c in zip(rows, cols)]
    # Keep strong local maxima spread across each short time region.
    peaks.sort(key=lambda p: -p.magnitude)
    kept: list[Peak] = []
    by_frame: dict[int, int] = {}
    for peak in peaks:
        bucket = peak.frame // 3
        if by_frame.get(bucket, 0) >= 6:
            continue
        by_frame[bucket] = by_frame.get(bucket, 0) + 1
        kept.append(peak)
    return sorted(kept, key=lambda p: (p.frame, p.frequency_bin))


def pair_peaks(peaks: list[Peak]) -> list[Fingerprint]:
    """Pair each anchor with a few future peaks and pack bins into a stable hash."""
    ordered = sorted(peaks, key=lambda p: (p.frame, p.frequency_bin))
    result: list[Fingerprint] = []
    min_delta = round(0.10 * SAMPLE_RATE / HOP_SIZE)
    max_delta = round(2.0 * SAMPLE_RATE / HOP_SIZE)
    for i, anchor in enumerate(ordered):
        targets: dict[int, Peak] = {}
        for target in ordered[i + 1 :]:
            delta = target.frame - anchor.frame
            if delta > max_delta:
                break
            if delta < min_delta:
                continue
            # Keep the strongest target in each subdivision to spread the fan-out.
            window = delta // 8
            previous = targets.get(window)
            if previous is None or target.magnitude > previous.magnitude:
                targets[window] = target
        for target in list(targets.values())[:5]:
            delta = target.frame - anchor.frame
            f1, f2 = anchor.frequency_bin, target.frequency_bin
            key = (f1 << 16) | (f2 << 6) | min(63, round(delta / 2))
            result.append(Fingerprint(key, anchor.frame * HOP_SIZE / SAMPLE_RATE, f1, f2, delta))
    return result


def make_fingerprints(samples: np.ndarray) -> tuple[list[Fingerprint], dict[str, object]]:
    frequencies, times, magnitude = spectrogram(samples)
    peaks = detect_peaks(magnitude)
    fingerprints = pair_peaks(peaks)
    return fingerprints, {
        "frequencies": frequencies,
        "times": times,
        "magnitude": magnitude,
        "peaks": peaks,
    }
