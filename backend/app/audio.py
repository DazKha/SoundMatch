from __future__ import annotations

import subprocess
from pathlib import Path

import numpy as np

SAMPLE_RATE = 11_025


def decode_audio(source: str | Path | bytes, *, input_format: str | None = None) -> np.ndarray:
    """Decode with FFmpeg to normalized, mono float32 samples at 11.025 kHz."""
    if isinstance(source, bytes):
        command = ["ffmpeg", "-v", "error", "-i", "pipe:0"]
        if input_format:
            command[1:1] = ["-f", input_format]
        payload: bytes | None = source
    else:
        command = ["ffmpeg", "-v", "error", "-i", str(source)]
        payload = None
    command += ["-map", "0:a:0", "-ac", "1", "-ar", str(SAMPLE_RATE), "-f", "f32le", "pipe:1"]
    result = subprocess.run(command, input=payload, capture_output=True, check=False)
    if result.returncode or len(result.stdout) < 4:
        detail = result.stderr.decode("utf-8", "replace")[-500:]
        raise ValueError(f"FFmpeg could not decode audio: {detail.strip()}")
    samples = np.frombuffer(result.stdout, dtype="<f4").copy()
    if not np.all(np.isfinite(samples)):
        samples = np.nan_to_num(samples)
    samples -= samples.mean()
    peak = float(np.max(np.abs(samples)))
    if peak > 1e-8:
        samples *= 0.95 / peak
    return samples


def waveform_envelope(samples: np.ndarray, points: int = 1200) -> list[float]:
    if samples.size == 0:
        return []
    stride = max(1, int(np.ceil(samples.size / points)))
    return [float(np.sqrt(np.mean(samples[i : i + stride] ** 2))) for i in range(0, samples.size, stride)]
